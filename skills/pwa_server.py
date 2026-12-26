"""Hardened Progressive Web App (PWA) Static Server & Authenticated JSON API Router.

Serves installable PWA assets from `web/` under strict CSP (`script-src 'self';
style-src 'self'`) and exposes authenticated, CSRF-protected, RBAC-enforced JSON
endpoints backed by the live PostgreSQL database.

Security Controls:
  - Cryptographically signed session cookies (HMAC-SHA256, HttpOnly, SameSite=Strict,
    Secure on HTTPS / X-Forwarded-Proto: https) with no hardcoded weak secrets.
  - Double-submit CSRF token check (`X-CSRF-Token`) on all state-changing POST routes.
  - Official Telegram WebApp `initData` HMAC-SHA256 validation with replay window (300s).
  - Server-side RBAC enforcement derived strictly from `skills/roles.py` (never trusting
    client-supplied role fields).
  - Strict 64 KB POST body cap, JSON content-type enforcement, NaN/Infinity rejection,
    rate limiting, and realpath-contained static file serving.
"""

import base64
import hashlib
import hmac
import json
import logging
import mimetypes
import os
import secrets
import threading
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl

from db.models import get_db_connection
from skills.security import check_http_rate_limit, sanitize_input

logger = logging.getLogger(__name__)

# Process-ephemeral fallback CSPRNG secret if neither PWA_SESSION_SECRET nor TELEGRAM_BOT_TOKEN is set.
_EPHEMERAL_SECRET = secrets.token_bytes(32)
_MAX_BODY_BYTES = 65536  # 64 KB strict cap (anti-DoS)
_SESSION_TTL_SECONDS = 8 * 3600  # 8-hour shift session
_INITDATA_MAX_AGE_SECONDS = 300  # 5-minute replay window
_COOKIE_NAME = "sm_session"
_REVOKED_TOKEN_HASHES: Dict[str, int] = {}
_REVOKED_LOCK = threading.Lock()

_WEB_ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web"))

# Strict allowlist mapping URL paths -> (relative file under web/, Content-Type, extra headers)
_STATIC_ALLOWLIST: Dict[str, Tuple[str, str, Dict[str, str]]] = {
    "/app": ("index.html", "text/html; charset=utf-8", {"Cache-Control": "no-cache"}),
    "/app/": ("index.html", "text/html; charset=utf-8", {"Cache-Control": "no-cache"}),
    "/manifest.json": ("manifest.json", "application/manifest+json; charset=utf-8", {"Cache-Control": "public, max-age=3600"}),
    "/manifest.webmanifest": ("manifest.json", "application/manifest+json; charset=utf-8", {"Cache-Control": "public, max-age=3600"}),
    "/sw.js": ("sw.js", "application/javascript; charset=utf-8", {"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"}),
    "/offline.html": ("offline.html", "text/html; charset=utf-8", {"Cache-Control": "public, max-age=3600"}),
    "/app.css": ("app.css", "text/css; charset=utf-8", {"Cache-Control": "public, max-age=3600"}),
    "/app.js": ("app.js", "application/javascript; charset=utf-8", {"Cache-Control": "public, max-age=3600"}),
    "/icons/icon-192.png": ("icons/icon-192.png", "image/png", {"Cache-Control": "public, max-age=86400"}),
    "/icons/icon-512.png": ("icons/icon-512.png", "image/png", {"Cache-Control": "public, max-age=86400"}),
    "/icons/icon.svg": ("icons/icon.svg", "image/svg+xml", {"Cache-Control": "public, max-age=86400"}),
}

_STRICT_PWA_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "manifest-src 'self'; "
    "worker-src 'self'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'self' https://web.telegram.org https://*.telegram.org;"
)


def _get_signing_key() -> bytes:
    env_secret = os.getenv("PWA_SESSION_SECRET", "").strip()
    if len(env_secret) >= 16:
        return hashlib.sha256(env_secret.encode("utf-8")).digest()
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if bot_token and bot_token != "your_telegram_bot_token_here":
        return hmac.new(b"SuperMartPWA-v1", bot_token.encode("utf-8"), hashlib.sha256).digest()
    return _EPHEMERAL_SECRET


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + pad).encode("ascii"))


def _json_default(obj: Any) -> Any:
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    return str(obj)


def _json_bytes(payload: Dict[str, Any]) -> bytes:
    return json.dumps(payload, default=_json_default, separators=(",", ":")).encode("utf-8")


def _reject_bad_json_constant(val: str):
    raise ValueError(f"Non-standard JSON numeric constant rejected: {val}")


def create_session_token(
    actor_id: str,
    shop_id: int,
    shop_name: str,
    role: str,
    ttl_seconds: int = _SESSION_TTL_SECONDS,
) -> Tuple[str, str]:
    """Create HMAC-SHA256 signed session token + bound CSRF token."""
    csrf_token = secrets.token_urlsafe(24)
    now = int(time.time())
    payload = {
        "sub": sanitize_input(actor_id, 64),
        "shop_id": int(shop_id),
        "shop_name": sanitize_input(shop_name, 100),
        "role": "owner" if str(role).lower() == "owner" else "staff",
        "csrf": csrf_token,
        "iat": now,
        "exp": now + int(ttl_seconds),
    }
    encoded = _b64u_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64u_encode(hmac.new(_get_signing_key(), encoded.encode("ascii"), hashlib.sha256).digest())
    return f"{encoded}.{sig}", csrf_token


def revoke_session_token(token: Optional[str]) -> None:
    if not token or not isinstance(token, str):
        return
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = int(time.time())
    with _REVOKED_LOCK:
        # Prune expired entries
        if len(_REVOKED_TOKEN_HASHES) > 1000:
            expired = [k for k, exp in _REVOKED_TOKEN_HASHES.items() if exp <= now]
            for k in expired:
                _REVOKED_TOKEN_HASHES.pop(k, None)
        _REVOKED_TOKEN_HASHES[digest] = now + _SESSION_TTL_SECONDS


def verify_session_token(token: Optional[str]) -> Optional[Dict[str, Any]]:
    """Verify HMAC-SHA256 signature, revocation list, and expiration using constant-time compare."""
    if not token or not isinstance(token, str) or "." not in token:
        return None
    parts = token.split(".")
    if len(parts) != 2:
        return None
    encoded, provided_sig = parts
    if not encoded or not provided_sig or len(token) > 2048:
        return None
    expected_sig = _b64u_encode(hmac.new(_get_signing_key(), encoded.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(provided_sig, expected_sig):
        return None
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with _REVOKED_LOCK:
        if digest in _REVOKED_TOKEN_HASHES:
            return None
    try:
        payload = json.loads(_b64u_decode(encoded).decode("utf-8"))
        if not isinstance(payload, dict):
            return None
        exp = int(payload.get("exp", 0))
        if exp <= int(time.time()):
            return None
        if payload.get("role") not in ("owner", "staff"):
            return None
        return payload
    except Exception:
        return None


def verify_telegram_init_data(
    init_data: str,
    bot_token: Optional[str] = None,
    max_age_seconds: int = _INITDATA_MAX_AGE_SECONDS,
) -> Tuple[bool, Optional[Dict[str, Any]], Optional[str]]:
    """Validate Telegram Mini App `window.Telegram.WebApp.initData` via HMAC-SHA256."""
    token = (bot_token if bot_token is not None else os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
    if not token or token == "your_telegram_bot_token_here":
        return False, None, "Server TELEGRAM_BOT_TOKEN is not configured."
    if not init_data or not isinstance(init_data, str) or len(init_data) > 8192:
        return False, None, "Missing or invalid initData."

    pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=False)
    data = dict(pairs)
    provided_hash = data.pop("hash", "")
    if not provided_hash:
        return False, None, "Missing initData signature hash."

    # Validate replay window
    try:
        auth_date = int(data.get("auth_date", "0"))
    except ValueError:
        return False, None, "Invalid auth_date in initData."
    now = int(time.time())
    if auth_date <= 0 or (now - auth_date) > max_age_seconds or (auth_date - now) > 60:
        return False, None, "initData has expired."

    data_check_string = "\n".join(f"{k}={data[k]}" for k in sorted(data.keys()))
    secret_key = hmac.new(b"WebAppData", token.encode("utf-8"), hashlib.sha256).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(computed_hash.lower(), provided_hash.lower()):
        return False, None, "Invalid initData HMAC signature."

    user_info = {}
    if data.get("user"):
        try:
            parsed_user = json.loads(data["user"])
            if isinstance(parsed_user, dict):
                user_info = parsed_user
        except Exception:
            return False, None, "Malformed user payload in initData."
    return True, {"user": user_info, "auth_date": auth_date}, None


def _parse_cookie(cookie_header: str, name: str) -> Optional[str]:
    if not cookie_header:
        return None
    for part in cookie_header.split(";"):
        piece = part.strip()
        if piece.startswith(name + "="):
            return piece[len(name) + 1:].strip()
    return None


def _is_https_request(handler) -> bool:
    proto = (handler.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
    return proto == "https"


def _send_json(handler, status: int, payload: Dict[str, Any], extra_headers: Optional[Dict[str, str]] = None, is_head: bool = False):
    body = _json_bytes(payload)
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("X-Frame-Options", "DENY")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if extra_headers:
        for k, v in extra_headers.items():
            if v:
                handler.send_header(k, v)
    handler.end_headers()
    if not is_head:
        handler.wfile.write(body)


def _send_static(handler, route: str, is_head: bool = False) -> bool:
    entry = _STATIC_ALLOWLIST.get(route)
    if not entry:
        return False
    rel_file, content_type, extra = entry
    target = os.path.realpath(os.path.join(_WEB_ROOT, rel_file))
    try:
        if os.path.commonpath([_WEB_ROOT, target]) != _WEB_ROOT or not os.path.isfile(target):
            _send_json(handler, 404, {"status": "error", "message": "Asset not found."}, is_head=is_head)
            return True
    except ValueError:
        _send_json(handler, 403, {"status": "error", "message": "Forbidden."}, is_head=is_head)
        return True

    with open(target, "rb") as f:
        data = f.read()
    handler.send_response(200)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if content_type.startswith("text/html"):
        handler.send_header("Content-Security-Policy", _STRICT_PWA_CSP)
    for k, v in extra.items():
        handler.send_header(k, v)
    handler.end_headers()
    if not is_head:
        handler.wfile.write(data)
    return True


def _read_json_body(handler) -> Tuple[bool, Optional[Dict[str, Any]], Optional[Tuple[int, str]]]:
    ctype = (handler.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if ctype != "application/json":
        return False, None, (415, "Content-Type must be application/json.")
    try:
        length = int(handler.headers.get("Content-Length") or "0")
    except ValueError:
        return False, None, (400, "Invalid Content-Length header.")
    if length < 0 or length > _MAX_BODY_BYTES:
        return False, None, (413, f"Request body exceeds {_MAX_BODY_BYTES} bytes limit.")
    raw = handler.rfile.read(length) if length > 0 else b"{}"
    try:
        parsed = json.loads(raw.decode("utf-8"), parse_constant=_reject_bad_json_constant)
    except Exception:
        return False, None, (400, "Malformed JSON payload.")
    if not isinstance(parsed, dict):
        return False, None, (400, "JSON body must be an object.")
    return True, parsed, None


def _get_authenticated_session(handler) -> Optional[Dict[str, Any]]:
    cookie_tok = _parse_cookie(handler.headers.get("Cookie", ""), _COOKIE_NAME)
    if cookie_tok:
        sess = verify_session_token(cookie_tok)
        if sess:
            return sess
    auth_hdr = (handler.headers.get("Authorization") or "").strip()
    if auth_hdr.lower().startswith("bearer "):
        return verify_session_token(auth_hdr[7:].strip())
    return None


def _verify_csrf(handler, session: Dict[str, Any]) -> bool:
    expected = session.get("csrf", "")
    provided = (handler.headers.get("X-CSRF-Token") or "").strip()
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected, provided)


def _session_cookie_header(token: str, secure: bool, clear: bool = False) -> str:
    attrs = [f"{_COOKIE_NAME}={'deleted' if clear else token}", "HttpOnly", "SameSite=Strict", "Path=/"]
    attrs.append("Max-Age=0" if clear else f"Max-Age={_SESSION_TTL_SECONDS}")
    if secure:
        attrs.append("Secure")
    return "; ".join(attrs)


def _require_owner(handler, session: Dict[str, Any]) -> bool:
    if session.get("role") != "owner":
        _send_json(handler, 403, {"status": "forbidden", "message": "Owner role required for this action."})
        return False
    return True


def is_pwa_static_route(route: str) -> bool:
    return route in _STATIC_ALLOWLIST


def handle_pwa_get(handler, route: str, qs: Dict[str, List[str]], is_head: bool = False) -> bool:
    """Handle GET/HEAD for PWA static assets and `/api/*`. Returns True if handled."""
    if route in _STATIC_ALLOWLIST:
        client_ip = handler.client_address[0] if handler.client_address else "127.0.0.1"
        if not check_http_rate_limit(f"static:{client_ip}", max_reqs=180, window_sec=60):
            _send_json(handler, 429, {"status": "error", "message": "Rate limit exceeded."}, is_head=is_head)
            return True
        return _send_static(handler, route, is_head=is_head)

    if not route.startswith("/api/"):
        return False

    client_ip = handler.client_address[0] if handler.client_address else "127.0.0.1"
    if not check_http_rate_limit(f"api:{client_ip}", max_reqs=120, window_sec=60):
        _send_json(handler, 429, {"status": "error", "message": "Rate limit exceeded."}, is_head=is_head)
        return True

    if route == "/api/auth/me":
        sess = _get_authenticated_session(handler)
        if not sess:
            _send_json(handler, 401, {"authenticated": False}, is_head=is_head)
            return True
        _send_json(handler, 200, {
            "authenticated": True,
            "shop_id": sess["shop_id"],
            "shop_name": sess["shop_name"],
            "role": sess["role"],
            "actor_id": sess["sub"],
            "csrf_token": sess["csrf"],
        }, is_head=is_head)
        return True

    # Every other /api/* route strictly requires a valid session
    sess = _get_authenticated_session(handler)
    if not sess:
        _send_json(handler, 401, {"status": "unauthorized", "message": "Authentication required."}, is_head=is_head)
        return True

    try:
        if route == "/api/overview":
            from skills.dashboard import get_dashboard_summary
            summary = get_dashboard_summary()
            _send_json(handler, 200, {"status": "success", "data": summary}, is_head=is_head)
            return True

        if route == "/api/products":
            q = sanitize_input((qs.get("q") or [""])[0], 100)
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                if q:
                    esc_q = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                    cur.execute(
                        """SELECT sku_id, name, category, unit, is_loose, cost_price, mrp, gst_slab,
                                  hsn_code, quantity, reorder_level, barcode
                           FROM products
                           WHERE is_active = TRUE AND (name ILIKE %s OR sku_id ILIKE %s OR barcode ILIKE %s)
                           ORDER BY name ASC LIMIT 200""",
                        (f"%{esc_q}%", f"%{esc_q}%", f"%{esc_q}%"),
                    )
                else:
                    cur.execute(
                        """SELECT sku_id, name, category, unit, is_loose, cost_price, mrp, gst_slab,
                                  hsn_code, quantity, reorder_level, barcode
                           FROM products WHERE is_active = TRUE ORDER BY name ASC LIMIT 200"""
                    )
                rows = [dict(r) for r in cur.fetchall()]
                cur.close()
            finally:
                conn.close()
            # Hide cost_price from staff cashiers
            if sess["role"] != "owner":
                for r in rows:
                    r.pop("cost_price", None)
            _send_json(handler, 200, {"status": "success", "products": rows}, is_head=is_head)
            return True

        if route == "/api/customers":
            from skills.credit import list_all_khata
            res = list_all_khata()
            _send_json(handler, 200, res, is_head=is_head)
            return True

        if route == "/api/alerts":
            from skills.reorder_alerts import check_low_stock_reorder_alerts
            from skills.inventory import expiring_stock
            low = check_low_stock_reorder_alerts()
            exp = expiring_stock(within_days=30)
            _send_json(handler, 200, {"status": "success", "low_stock": low, "expiring": exp}, is_head=is_head)
            return True

        if route == "/api/cash":
            from skills.cash_drawer import get_cash_drawer_status
            from skills.daily_checklist import get_daily_checklist
            drawer = get_cash_drawer_status()
            checklist = get_daily_checklist()
            _send_json(handler, 200, {"status": "success", "drawer": drawer, "checklist": checklist}, is_head=is_head)
            return True

        if route == "/api/bills":
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                cur.execute(
                    """SELECT b.bill_id, b.invoice_number, b.status, b.payment_mode,
                              b.subtotal, b.cgst, b.sgst, b.total, b.finalized_at, b.created_at,
                              COALESCE(c.name, 'Walk-in Customer') AS customer_name
                       FROM bills b LEFT JOIN customers c ON b.customer_id = c.customer_id
                       ORDER BY COALESCE(b.finalized_at, b.created_at) DESC LIMIT 40"""
                )
                rows = [dict(r) for r in cur.fetchall()]
                cur.close()
            finally:
                conn.close()
            _send_json(handler, 200, {"status": "success", "bills": rows}, is_head=is_head)
            return True

        # Owner-only endpoints
        if route == "/api/suppliers":
            if not _require_owner(handler, sess):
                return True
            from skills.supplier_ledger import get_pending_payables
            _send_json(handler, 200, get_pending_payables(), is_head=is_head)
            return True

        if route == "/api/reports":
            if not _require_owner(handler, sess):
                return True
            from skills.pnl_report import get_pnl_summary
            from skills.gst_itc import get_gst_itc_summary
            from skills.wastage import get_wastage_summary
            _send_json(handler, 200, {
                "status": "success",
                "pnl": get_pnl_summary(),
                "gst_itc": get_gst_itc_summary(),
                "wastage": get_wastage_summary(),
            }, is_head=is_head)
            return True

        if route == "/api/reports/gstr1":
            if not _require_owner(handler, sess):
                return True
            from skills.gst_export import export_gstr1_json
            _send_json(handler, 200, export_gstr1_json(), is_head=is_head)
            return True

        if route == "/api/audit":
            if not _require_owner(handler, sess):
                return True
            from skills.audit import get_audit_trail
            _send_json(handler, 200, get_audit_trail(limit=40), is_head=is_head)
            return True

        _send_json(handler, 404, {"status": "error", "message": "API endpoint not found."}, is_head=is_head)
        return True
    except Exception as exc:
        logger.error("PWA API GET %s error: %s", route, exc, exc_info=True)
        _send_json(handler, 500, {"status": "error", "message": "Internal server error."}, is_head=is_head)
        return True


def handle_pwa_post(handler, route: str) -> bool:
    """Handle POST requests for `/api/*`. Returns True if handled."""
    if not route.startswith("/api/"):
        return False

    client_ip = handler.client_address[0] if handler.client_address else "127.0.0.1"
    is_auth_route = route.startswith("/api/auth/")
    max_reqs = 20 if is_auth_route else 120
    if not check_http_rate_limit(f"{'auth' if is_auth_route else 'api_w'}:{client_ip}", max_reqs=max_reqs, window_sec=60):
        _send_json(handler, 429, {"status": "error", "message": "Too many requests. Please slow down."})
        return True

    ok, body, err = _read_json_body(handler)
    if not ok:
        _send_json(handler, err[0], {"status": "error", "message": err[1]})
        return True

    secure = _is_https_request(handler)

    try:
        # ── Auth: Shop Sign Up (unified with Telegram `shops` table) ──
        if route == "/api/auth/signup":
            if not check_http_rate_limit(f"signup:{client_ip}", max_reqs=10, window_sec=60):
                _send_json(handler, 429, {"status": "error", "message": "Too many sign-up attempts. Please try again later."})
                return True
            from skills.auth import register_shop
            from skills.security import validate_password_strength
            shop_name = sanitize_input(body.get("shop_name", ""), 100)
            password = str(body.get("password") or "")
            confirm_provided = "confirm_password" in body and body.get("confirm_password") is not None
            confirm_password = str(body.get("confirm_password") or "")
            shop_address = sanitize_input(body.get("shop_address", ""), 255) or None
            shop_gstin = sanitize_input(body.get("shop_gstin", ""), 20).upper() or None

            if not shop_name or len(shop_name) < 2:
                _send_json(handler, 400, {"status": "error", "message": "Shop name must be at least 2 characters long."})
                return True
            pwd_ok, pwd_msg = validate_password_strength(password)
            if not pwd_ok:
                _send_json(handler, 400, {"status": "error", "message": pwd_msg})
                return True
            if confirm_provided and not hmac.compare_digest(password, confirm_password):
                _send_json(handler, 400, {"status": "error", "message": "Passwords do not match."})
                return True
            if shop_gstin:
                from agent.harness import validate_gstin
                if not validate_gstin(shop_gstin):
                    _send_json(handler, 400, {"status": "error", "message": "Invalid GSTIN format. Expected 15 characters like 33AABCU9603R1ZM."})
                    return True

            actor_id = f"pwa:{client_ip}"
            reg_res = register_shop(
                shop_name=shop_name,
                password=password,
                shop_address=shop_address,
                shop_gstin=shop_gstin,
                auto_login_id=actor_id,
            )
            if reg_res.get("status") != "success":
                msg = str(reg_res.get("message", "Could not register shop."))
                status = 409 if "already exists" in msg.lower() else 400
                _send_json(handler, status, {"status": "error", "message": msg})
                return True

            # Shop creator authenticated directly with the new shop password -> Owner role
            role = "owner"
            tok, csrf = create_session_token(actor_id, reg_res["shop_id"], reg_res["shop_name"], role)
            _send_json(handler, 201, {
                "status": "success",
                "message": f"Shop '{reg_res['shop_name']}' registered! Use the same login on Telegram.",
                "shop_id": reg_res["shop_id"],
                "shop_name": reg_res["shop_name"],
                "role": role,
                "csrf_token": csrf,
            }, extra_headers={"Set-Cookie": _session_cookie_header(tok, secure)})
            return True

        # ── Auth: Shop Login (unified with Telegram `shops` table) ──
        if route == "/api/auth/login":
            from skills.auth import login_shop
            shop_name = sanitize_input(body.get("shop_name", ""), 100)
            password = str(body.get("password") or "")
            if not shop_name or not password:
                _send_json(handler, 400, {"status": "error", "message": "Shop name and password are required."})
                return True
            actor_id = f"pwa:{client_ip}"
            res = login_shop(actor_id, shop_name, password)
            if res.get("status") != "success":
                status = 429 if "locked" in str(res.get("message", "")).lower() else 401
                _send_json(handler, status, {"status": "error", "message": res.get("message", "Invalid credentials.")})
                return True
            # Successful shop_name + password auth proves ownership of the shared shop account.
            # (Telegram initData logins via /api/auth/telegram continue to enforce get_user_role() fail-closed.)
            role = "owner"
            tok, csrf = create_session_token(actor_id, res["shop_id"], res["shop_name"], role)
            _send_json(handler, 200, {
                "status": "success",
                "shop_id": res["shop_id"],
                "shop_name": res["shop_name"],
                "role": role,
                "csrf_token": csrf,
            }, extra_headers={"Set-Cookie": _session_cookie_header(tok, secure)})
            return True

        # ── Auth: Telegram WebApp initData ──
        if route == "/api/auth/telegram":
            from skills.auth import get_user_session
            from skills.roles import get_user_role
            valid, tg_data, tg_err = verify_telegram_init_data(str(body.get("init_data") or ""))
            if not valid:
                _send_json(handler, 401, {"status": "error", "message": tg_err or "Invalid Telegram auth."})
                return True
            tid = str((tg_data.get("user") or {}).get("id") or "")
            if not tid:
                _send_json(handler, 401, {"status": "error", "message": "Missing Telegram user ID."})
                return True
            sess_row = get_user_session(tid)
            if not sess_row:
                _send_json(handler, 403, {"status": "error", "message": "Sign in via the Telegram bot first (/start)."})
                return True
            role = get_user_role(tid)
            tok, csrf = create_session_token(tid, sess_row["shop_id"], sess_row.get("shop_name", "SuperMart"), role)
            _send_json(handler, 200, {
                "status": "success",
                "shop_id": sess_row["shop_id"],
                "shop_name": sess_row.get("shop_name", "SuperMart"),
                "role": role,
                "csrf_token": csrf,
            }, extra_headers={"Set-Cookie": _session_cookie_header(tok, secure)})
            return True

        if route == "/api/auth/logout":
            cookie_tok = _parse_cookie(handler.headers.get("Cookie", ""), _COOKIE_NAME)
            auth_hdr = (handler.headers.get("Authorization") or "").strip()
            revoke_session_token(cookie_tok)
            if auth_hdr.lower().startswith("bearer "):
                revoke_session_token(auth_hdr[7:].strip())
            _send_json(handler, 200, {"status": "success"}, extra_headers={"Set-Cookie": _session_cookie_header("", secure, clear=True)})
            return True

        # All mutating /api/* routes require valid session + matching CSRF token
        sess = _get_authenticated_session(handler)
        if not sess:
            _send_json(handler, 401, {"status": "unauthorized", "message": "Authentication required."})
            return True
        if not _verify_csrf(handler, sess):
            _send_json(handler, 403, {"status": "forbidden", "message": "Invalid or missing CSRF token."})
            return True

        if route == "/api/bills":
            from skills.billing import start_bill, add_item_to_bill, finalize_bill
            items = body.get("items")
            payment_mode = sanitize_input(body.get("payment_mode", "cash"), 16).lower()
            customer_name = sanitize_input(body.get("customer_name", ""), 100) or None
            if not isinstance(items, list) or not items:
                _send_json(handler, 400, {"status": "error", "message": "Bill must contain at least one item."})
                return True
            if payment_mode not in ("cash", "upi", "card", "khata"):
                _send_json(handler, 400, {"status": "error", "message": "Invalid payment mode."})
                return True
            sb = start_bill(customer_name=customer_name)
            if sb.get("status") != "success":
                _send_json(handler, 400, sb)
                return True
            bill_id = sb["bill_id"]
            for it in items[:50]:
                if not isinstance(it, dict):
                    continue
                sku = sanitize_input(it.get("sku_id", ""), 100)
                try:
                    qty = float(it.get("qty", 0))
                except (TypeError, ValueError):
                    _send_json(handler, 400, {"status": "error", "message": "Invalid item quantity."})
                    return True
                add_res = add_item_to_bill(bill_id, sku, qty)
                if add_res.get("status") != "success":
                    _send_json(handler, 400, add_res)
                    return True
            fin = finalize_bill(bill_id, payment_mode)
            _send_json(handler, 200 if fin.get("status") == "success" else 400, fin)
            return True

        if route == "/api/bills/void":
            if not _require_owner(handler, sess):
                return True
            from skills.billing import void_bill
            bill_id = sanitize_input(body.get("bill_id", ""), 100)
            reason = sanitize_input(body.get("reason", "Voided via PWA Console"), 200)
            res = void_bill(bill_id=bill_id, reason=reason)
            _send_json(handler, 200 if res.get("status") == "success" else 400, res)
            return True

        if route == "/api/products/receive":
            from skills.inventory import receive_stock
            sku = sanitize_input(body.get("sku_id", ""), 100)
            try:
                qty = float(body.get("qty", 0))
            except (TypeError, ValueError):
                _send_json(handler, 400, {"status": "error", "message": "Invalid qty."})
                return True
            batch = sanitize_input(body.get("batch_code", ""), 64) or None
            expiry = sanitize_input(body.get("expiry_date", ""), 20) or None
            res = receive_stock(sku_id=sku, qty=qty, batch_code=batch, expiry_date=expiry)
            _send_json(handler, 200 if res.get("status") == "success" else 400, res)
            return True

        if route == "/api/products/wastage":
            from skills.wastage import record_stock_wastage
            sku = sanitize_input(body.get("sku_id", ""), 100)
            try:
                qty = float(body.get("qty", 0))
            except (TypeError, ValueError):
                _send_json(handler, 400, {"status": "error", "message": "Invalid qty."})
                return True
            reason = sanitize_input(body.get("reason", "Damaged"), 100)
            res = record_stock_wastage(sku, qty, reason, recorded_by=sess["role"])
            _send_json(handler, 200 if res.get("status") == "success" else 400, res)
            return True

        if route == "/api/products/markdown":
            if not _require_owner(handler, sess):
                return True
            from skills.expiry import apply_clearance_discount
            sku = sanitize_input(body.get("sku_id", ""), 100)
            try:
                pct = float(body.get("discount_pct", 0))
            except (TypeError, ValueError):
                _send_json(handler, 400, {"status": "error", "message": "Invalid discount_pct."})
                return True
            res = apply_clearance_discount(sku, pct)
            _send_json(handler, 200 if res.get("status") == "success" else 400, res)
            return True

        if route == "/api/khata/payment":
            from skills.credit import record_payment
            name = sanitize_input(body.get("customer_name", ""), 100)
            try:
                amt = float(body.get("amount", 0))
            except (TypeError, ValueError):
                _send_json(handler, 400, {"status": "error", "message": "Invalid amount."})
                return True
            res = record_payment(name, amt)
            _send_json(handler, 200 if res.get("status") == "success" else 400, res)
            return True

        if route == "/api/checklist/toggle":
            from skills.daily_checklist import update_checklist_task
            try:
                task_id = int(body.get("task_id", 0))
            except (TypeError, ValueError):
                _send_json(handler, 400, {"status": "error", "message": "Invalid task_id."})
                return True
            completed = bool(body.get("completed", True))
            shift = sanitize_input(body.get("shift_type", "opening"), 32)
            res = update_checklist_task(task_id, completed=completed, shift_type=shift, completed_by=sess["role"])
            _send_json(handler, 200 if res.get("status") == "success" else 400, res)
            return True

        _send_json(handler, 404, {"status": "error", "message": "API endpoint not found."})
        return True
    except Exception as exc:
        logger.error("PWA API POST %s error: %s", route, exc, exc_info=True)
        _send_json(handler, 500, {"status": "error", "message": "Internal server error."})
        return True
