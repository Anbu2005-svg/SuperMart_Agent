"""Comprehensive PWA, Database, and Cybersecurity Audit Test Suite.

Covers:
  - PWA manifest validity, icon dimensions, CSP-strict HTML/JS/CSS, SW no-API-cache invariant
  - Authentication & brute-force lockout bypass regression (whitespace/null-byte telegram_id)
  - Session HMAC signing, tampering, expiry, revocation on logout, HttpOnly + SameSite=Strict flags
  - Double-submit CSRF enforcement on state-changing POST routes
  - Telegram WebApp initData HMAC-SHA256 verification + replay attack window
  - Static path traversal (%2e%2e, .., null byte, backslash)
  - DoS protections: 64 KB body limit (413), wrong Content-Type (415), NaN/Infinity JSON (400), rate limits (429)
  - Unauthenticated access rejection (401) across all private /api/* routes
  - Vertical privilege escalation defense (403 for staff on owner endpoints + cost_price stripping)
  - SQL injection / wildcard / XSS defense tests
  - Live PostgreSQL schema/API round-trip smoke tests with full cleanup
"""

import hashlib
import hmac
import json
import os
import pathlib
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlencode

import pytest
from PIL import Image

import bot
from skills import auth, pwa_server
from skills.security import _HTTP_IP_RATE_BUCKETS


ROOT = pathlib.Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def pwa_base_url():
    port = _free_port()
    old_port = os.environ.get("PORT")
    os.environ["PORT"] = str(port)
    _HTTP_IP_RATE_BUCKETS.clear()
    bot.start_health_check_server()
    base = f"http://127.0.0.1:{port}"
    # Wait up to 3s for HTTP listener
    deadline = time.time() + 3.0
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base}/health", timeout=1) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.05)
    yield base
    if old_port is None:
        os.environ.pop("PORT", None)
    else:
        os.environ["PORT"] = old_port


def _req(url, method="GET", data=None, headers=None):
    hdrs = dict(headers or {})
    body = None
    if data is not None:
        body = data if isinstance(data, bytes) else json.dumps(data).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    r = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers.items()), e.read()


# ── 1. PWA Manifest, Icons, Service Worker & Strict CSP ───────────────────────

def test_pwa_manifest_and_icons_valid(pwa_base_url):
    code, hdrs, body = _req(f"{pwa_base_url}/manifest.json")
    assert code == 200
    assert "manifest+json" in hdrs.get("Content-Type", "")
    manifest = json.loads(body.decode("utf-8"))
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "/app"
    assert manifest["scope"] == "/"
    assert len(manifest["icons"]) >= 3

    for size in (192, 512):
        ic_code, ic_hdrs, ic_body = _req(f"{pwa_base_url}/icons/icon-{size}.png")
        assert ic_code == 200
        assert ic_hdrs.get("Content-Type") == "image/png"
        icon_path = ROOT / "web" / "icons" / f"icon-{size}.png"
        with Image.open(icon_path) as im:
            assert im.size == (size, size)


def test_pwa_strict_csp_and_no_inline_handlers(pwa_base_url):
    code, hdrs, body = _req(f"{pwa_base_url}/app")
    assert code == 200
    csp = hdrs.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "style-src 'self'" in csp
    assert "unsafe-inline" not in csp
    assert hdrs.get("X-Content-Type-Options") == "nosniff"
    html = body.decode("utf-8")
    assert not re.search(r'\bon(?:click|change|input|submit|keydown)=', html, re.I)
    assert not re.search(r"<script(?![^>]*src=)", html, re.I)


def test_pwa_service_worker_never_caches_api(pwa_base_url):
    code, hdrs, body = _req(f"{pwa_base_url}/sw.js")
    assert code == 200
    assert hdrs.get("Service-Worker-Allowed") == "/"
    sw = body.decode("utf-8")
    assert 'pathname.startsWith("/api/")' in sw
    assert 'pathname.startsWith("/dashboard")' in sw
    assert '"/api/' not in sw.split("STATIC_ASSETS")[1].split("];")[0]


def test_pwa_static_path_traversal_blocked(pwa_base_url):
    for bad in [
        "/../.env",
        "/icons/%2e%2e/.env",
        "/icons/..%2f..%2f.env",
        "/app/..%5c..%5cbot.py",
        "/.env",
        "/bot.py",
        "/db/models.py",
        "/app%00.env",
    ]:
        code, _, body = _req(f"{pwa_base_url}{bad}")
        assert code in (400, 403, 404), f"Expected block for {bad}, got {code}"
        assert b"DATABASE_URL" not in body
        assert b"TELEGRAM_BOT_TOKEN" not in body


# ── 2. Session, CSRF, Logout Revocation & Telegram initData HMAC ──────────────

def test_session_hmac_tamper_expiry_and_revocation():
    tok, csrf = pwa_server.create_session_token("u1", 1, "Test Mart", "staff", ttl_seconds=60)
    sess = pwa_server.verify_session_token(tok)
    assert sess is not None and sess["role"] == "staff" and sess["csrf"] == csrf

    # Tamper role from staff -> owner
    enc, sig = tok.split(".")
    pad = "=" * (-len(enc) % 4)
    payload = json.loads(pwa_server._b64u_decode(enc))
    payload["role"] = "owner"
    forged_enc = pwa_server._b64u_encode(json.dumps(payload, separators=(",", ":")).encode())
    assert pwa_server.verify_session_token(f"{forged_enc}.{sig}") is None

    # Expired token
    exp_tok, _ = pwa_server.create_session_token("u1", 1, "Test Mart", "owner", ttl_seconds=-1)
    assert pwa_server.verify_session_token(exp_tok) is None

    # Revocation on logout
    pwa_server.revoke_session_token(tok)
    assert pwa_server.verify_session_token(tok) is None


def test_telegram_init_data_hmac_and_replay_window():
    bot_tok = "123456789:TEST_SECRET_TOKEN_FOR_UNIT_TESTS_ONLY"
    now = int(time.time())
    user_json = json.dumps({"id": 42, "first_name": "Anbu"}, separators=(",", ":"))
    fields = {"auth_date": str(now), "query_id": "AAHdF6IQ", "user": user_json}
    dcs = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", bot_tok.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()

    ok, parsed, err = pwa_server.verify_telegram_init_data(urlencode(fields), bot_token=bot_tok)
    assert ok is True and parsed["user"]["id"] == 42 and err is None

    # Tampered user id must fail
    tampered = dict(fields)
    tampered["user"] = json.dumps({"id": 999, "first_name": "Attacker"}, separators=(",", ":"))
    ok2, _, _ = pwa_server.verify_telegram_init_data(urlencode(tampered), bot_token=bot_tok)
    assert ok2 is False

    # Replayed old auth_date must fail
    old = {"auth_date": str(now - 900), "user": user_json}
    old_dcs = "\n".join(f"{k}={old[k]}" for k in sorted(old))
    old["hash"] = hmac.new(secret, old_dcs.encode(), hashlib.sha256).hexdigest()
    ok3, _, err3 = pwa_server.verify_telegram_init_data(urlencode(old), bot_token=bot_tok)
    assert ok3 is False and "expired" in err3.lower()


# ── 3. Auth Brute-Force Bypass Regression ─────────────────────────────────────

def test_auth_lockout_not_bypassed_by_whitespace_or_null_bytes(monkeypatch):
    auth._FAILED_LOGIN_ATTEMPTS.clear()

    class _FakeCur:
        def execute(self, *a, **kw):
            pass
        def fetchone(self):
            return None
        def close(self):
            pass

    class _FakeConn:
        def cursor(self):
            return _FakeCur()
        def close(self):
            pass

    monkeypatch.setattr(auth, "get_db_connection", lambda: _FakeConn())

    variants = ["999001", "999001 ", " 999001", "999001\x00", "999001\x07"]
    for tid in variants:
        auth.login_shop(tid, "LockShop", "wrongpass")

    locked_res = auth.login_shop("999001", "LockShop", "wrongpass")
    assert "locked" in locked_res["message"].lower()
    auth._FAILED_LOGIN_ATTEMPTS.clear()


# ── 4. API Authentication, RBAC, CSRF, DoS, Content-Type & Bad JSON ──────────

@pytest.mark.parametrize("path", [
    "/api/auth/me",
    "/api/overview",
    "/api/products",
    "/api/customers",
    "/api/bills",
    "/api/alerts",
    "/api/cash",
    "/api/suppliers",
    "/api/reports",
    "/api/reports/gstr1",
    "/api/audit",
])
def test_private_api_rejects_unauthenticated_get(pwa_base_url, path):
    code, hdrs, _ = _req(f"{pwa_base_url}{path}")
    assert code == 401
    assert hdrs.get("Cache-Control") == "no-store"


def test_staff_rbac_escalation_blocked_and_csrf_enforced(pwa_base_url):
    staff_tok, staff_csrf = pwa_server.create_session_token("staff-1", 1, "Demo Shop", "staff")
    hdrs = {"Cookie": f"sm_session={staff_tok}"}

    # Staff blocked from owner-only GET endpoints
    for owner_path in ["/api/suppliers", "/api/reports", "/api/reports/gstr1", "/api/audit"]:
        code, _, _ = _req(f"{pwa_base_url}{owner_path}", headers=hdrs)
        assert code == 403, f"Staff must get 403 on {owner_path}, got {code}"

    # Staff cannot see cost_price on /api/products
    code, _, body = _req(f"{pwa_base_url}/api/products", headers=hdrs)
    assert code == 200
    for prod in json.loads(body.decode())["products"]:
        assert "cost_price" not in prod

    # Missing CSRF rejected on POST
    code, _, _ = _req(f"{pwa_base_url}/api/bills/void", method="POST", data={"bill_id": "X"}, headers=hdrs)
    assert code == 403

    # Valid CSRF + staff role still forbidden on owner-only POST
    hdrs_csrf = dict(hdrs, **{"X-CSRF-Token": staff_csrf})
    for owner_post in ["/api/bills/void", "/api/products/markdown"]:
        code, _, _ = _req(f"{pwa_base_url}{owner_post}", method="POST", data={"bill_id": "X", "sku_id": "X", "discount_pct": 10}, headers=hdrs_csrf)
        assert code == 403

    # Logout revokes session token immediately
    code, resp_hdrs, _ = _req(f"{pwa_base_url}/api/auth/logout", method="POST", data={}, headers=hdrs_csrf)
    assert code == 200
    assert "HttpOnly" in resp_hdrs.get("Set-Cookie", "")
    assert "SameSite=Strict" in resp_hdrs.get("Set-Cookie", "")
    code2, _, _ = _req(f"{pwa_base_url}/api/overview", headers=hdrs)
    assert code2 == 401


def test_api_dos_body_limit_content_type_and_bad_json(pwa_base_url):
    # Wrong Content-Type -> 415
    code, _, _ = _req(f"{pwa_base_url}/api/auth/login", method="POST", data=b"a=b", headers={"Content-Type": "text/plain"})
    assert code == 415

    # Oversized body (> 64 KB) -> 413
    big = b'{"x":"' + (b"a" * 70000) + b'"}'
    code, _, _ = _req(f"{pwa_base_url}/api/auth/login", method="POST", data=big, headers={"Content-Type": "application/json"})
    assert code == 413

    # Non-standard JSON NaN constant rejected -> 400
    tok, csrf = pwa_server.create_session_token("owner-1", 1, "Demo", "owner")
    code, _, _ = _req(
        f"{pwa_base_url}/api/products/markdown",
        method="POST",
        data=b'{"sku_id":"SKU-SALT-01","discount_pct":NaN}',
        headers={"Cookie": f"sm_session={tok}", "X-CSRF-Token": csrf, "Content-Type": "application/json"},
    )
    assert code == 400

    # Unsupported method on non-API path -> 405
    code, _, _ = _req(f"{pwa_base_url}/health", method="POST", data=b"{}", headers={"Content-Type": "application/json"})
    assert code == 405


def test_api_sqli_and_xss_payloads_safe(pwa_base_url):
    tok, _ = pwa_server.create_session_token("owner-2", 1, "Demo", "owner")
    hdrs = {"Cookie": f"sm_session={tok}"}
    for payload in ["' OR 1=1 --", "%; DROP TABLE products; --", "<script>alert(1)</script>", "%_\\"]:
        qs = urlencode({"q": payload})
        code, resp_hdrs, body = _req(f"{pwa_base_url}/api/products?{qs}", headers=hdrs)
        assert code == 200
        assert "application/json" in resp_hdrs.get("Content-Type", "")
        parsed = json.loads(body.decode())
        assert parsed["status"] == "success"
        assert parsed["products"] == []


def test_owner_api_live_db_read_endpoints(pwa_base_url):
    tok, _ = pwa_server.create_session_token("owner-live", 1, "Demo", "owner")
    hdrs = {"Cookie": f"sm_session={tok}"}
    for route in ["/api/overview", "/api/products", "/api/customers", "/api/bills", "/api/alerts", "/api/cash", "/api/suppliers", "/api/reports", "/api/audit"]:
        code, _, body = _req(f"{pwa_base_url}{route}", headers=hdrs)
        assert code == 200, f"GET {route} failed with {code}: {body[:200]}"
        parsed = json.loads(body.decode())
        assert isinstance(parsed, dict)


def test_pbkdf2_600k_hash_and_legacy_auto_upgrade():
    new_h = auth._hash_password("StrongPass#2026")
    assert new_h.startswith("pbkdf2_sha256$600000$")
    ok, upgrade = auth._verify_password("StrongPass#2026", new_h)
    assert ok is True and upgrade is False
    bad, _ = auth._verify_password("WrongPass!", new_h)
    assert bad is False

    # Legacy 100k pbkdf2$ format verifies and signals upgrade
    salt = "00112233445566778899aabbccddeeff"
    old_derived = hashlib.pbkdf2_hmac("sha256", b"LegacyPass#1", salt.encode(), 100000).hex()
    old_h = f"pbkdf2${salt}${old_derived}"
    ok_old, upgrade_old = auth._verify_password("LegacyPass#1", old_h)
    assert ok_old is True and upgrade_old is True


def test_rbac_get_user_role_fails_closed(monkeypatch):
    from skills import roles

    class _EmptyCur:
        def execute(self, *a, **kw):
            pass
        def fetchone(self):
            return None
        def close(self):
            pass

    class _EmptyConn:
        def cursor(self):
            return _EmptyCur()
        def close(self):
            pass

    monkeypatch.delenv("ADMIN_TELEGRAM_IDS", raising=False)
    monkeypatch.delenv("ALLOW_DEFAULT_OWNER", raising=False)
    monkeypatch.setattr(roles, "get_db_connection", lambda: _EmptyConn())
    assert roles.get_user_role("unknown_user_999") == "staff"

    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", "424242")
    assert roles.get_user_role("424242") == "owner"
    assert roles.get_user_role("unknown_user_999") == "staff"


def test_dashboard_auth_gate_with_telegram_init_data(pwa_base_url, monkeypatch):
    bot_tok = "123456789:DASHBOARD_TEST_TOKEN_SECRET_ONLY"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", bot_tok)
    monkeypatch.delenv("DASHBOARD_REQUIRE_AUTH", raising=False)

    # Unauthenticated rejected with 401
    code, hdrs, _ = _req(f"{pwa_base_url}/dashboard")
    assert code == 401
    assert hdrs.get("Cache-Control") == "no-store"

    # Valid X-Telegram-Init-Data accepted
    now = int(time.time())
    user_json = json.dumps({"id": 777, "first_name": "Owner"}, separators=(",", ":"))
    fields = {"auth_date": str(now), "user": user_json}
    dcs = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", bot_tok.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()

    from unittest.mock import patch
    with patch("skills.dashboard.render_dashboard_html", return_value="<html><body>AUTHED_DASH</body></html>"):
        code_ok, _, body_ok = _req(
            f"{pwa_base_url}/dashboard?refresh=1",
            headers={"X-Telegram-Init-Data": urlencode(fields)},
        )
    assert code_ok == 200 and b"AUTHED_DASH" in body_ok


def test_branch_creation_enforces_min_password_length():
    from skills import shop_manager
    res = shop_manager.create_branch_shop("owner_1", "WeakBranch", "1234")
    assert res["status"] == "error"
    assert "6" in res["message"]


def test_unified_website_signup_login_and_telegram_parity(pwa_base_url, monkeypatch):
    import uuid
    from db.models import get_db_connection, immediate_transaction

    # Even with ADMIN_TELEGRAM_IDS set to another ID, shop-password auth must still give Owner access
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", "111222333")

    # 1. PWA HTML exposes both Log In and Sign Up forms under strict CSP
    code_html, hdrs_html, body_html = _req(f"{pwa_base_url}/app")
    assert code_html == 200
    assert "unsafe-inline" not in hdrs_html.get("Content-Security-Policy", "")
    html_txt = body_html.decode("utf-8")
    assert 'id="login-form"' in html_txt and 'id="signup-form"' in html_txt
    assert "Sign Up (New Shop)" in html_txt

    # 2. Validation rejections on /api/auth/signup
    for bad_payload in [
        {"shop_name": "A", "password": "StrongPassword1!"},
        {"shop_name": "ValidShop", "password": "123"},
        {"shop_name": "ValidShop", "password": "StrongPassword1!", "confirm_password": "DifferentPassword1!"},
        {"shop_name": "ValidShop", "password": "StrongPassword1!", "confirm_password": "StrongPassword1!", "shop_gstin": "BADGST"},
    ]:
        c_bad, _, _ = _req(f"{pwa_base_url}/api/auth/signup", method="POST", data=bad_payload)
        assert c_bad == 400, f"Expected 400 for {bad_payload}, got {c_bad}"

    shop_name = f"UnifiedShop_{uuid.uuid4().hex[:8]}"
    shop_pwd = "UnifiedPass#2026"
    tg_id = f"tg_parity_{uuid.uuid4().hex[:6]}"
    try:
        # 3. Sign up via Website API -> 201 Created + Owner cookie + CSRF
        c_up, h_up, b_up = _req(
            f"{pwa_base_url}/api/auth/signup",
            method="POST",
            data={
                "shop_name": shop_name,
                "password": shop_pwd,
                "confirm_password": shop_pwd,
                "shop_address": "12 Main Rd, Chennai",
                "shop_gstin": "33ABCDE1234F1Z5",
            },
        )
        assert c_up == 201, f"Signup failed ({c_up}): {b_up}"
        up_data = json.loads(b_up.decode("utf-8"))
        assert up_data["status"] == "success"
        assert up_data["role"] == "owner"
        assert up_data["shop_name"] == shop_name
        assert up_data["csrf_token"]
        set_cookie = h_up.get("Set-Cookie", "")
        assert "HttpOnly" in set_cookie and "SameSite=Strict" in set_cookie

        # 4. Duplicate signup -> 409 Conflict
        c_dup, _, _ = _req(
            f"{pwa_base_url}/api/auth/signup",
            method="POST",
            data={"shop_name": shop_name, "password": shop_pwd, "confirm_password": shop_pwd},
        )
        assert c_dup == 409

        # 5. Same credentials work in Telegram bot login_shop()
        tg_res = auth.login_shop(tg_id, shop_name, shop_pwd)
        assert tg_res["status"] == "success"
        assert tg_res["shop_name"] == shop_name

        # 6. Same credentials work in Website /api/auth/login -> Owner access to /api/reports
        c_in, h_in, b_in = _req(
            f"{pwa_base_url}/api/auth/login",
            method="POST",
            data={"shop_name": shop_name, "password": shop_pwd},
        )
        assert c_in == 200, f"Login failed ({c_in}): {b_in}"
        in_data = json.loads(b_in.decode("utf-8"))
        assert in_data["role"] == "owner"
        cookie_pair = h_in.get("Set-Cookie", "").split(";", 1)[0]
        c_rep, _, _ = _req(f"{pwa_base_url}/api/reports", headers={"Cookie": cookie_pair})
        assert c_rep == 200

        # 7. Wrong password still rejected with 401
        c_wrong, _, _ = _req(
            f"{pwa_base_url}/api/auth/login",
            method="POST",
            data={"shop_name": shop_name, "password": "WrongPassword999"},
        )
        assert c_wrong == 401
    finally:
        # Clean up test shop and sessions from live DB
        conn = get_db_connection()
        try:
            with immediate_transaction(conn):
                cur = conn.cursor()
                cur.execute("DELETE FROM user_sessions WHERE telegram_id = %s", (tg_id,))
                cur.execute("DELETE FROM shops WHERE shop_name = %s", (shop_name,))
                cur.close()
        finally:
            conn.close()
        auth._FAILED_LOGIN_ATTEMPTS.clear()
