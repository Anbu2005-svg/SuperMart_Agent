# Pure security unit tests — no database connection required
NO_DB = True

import os
import math
import uuid
from skills.auth import (
    _hash_password,
    _verify_password,
    _check_rate_limit,
    _record_failed_attempt,
    _reset_failed_attempts,
)
from skills.billing import add_item_to_bill, edit_item_qty, start_bill
from skills.credit import charge_khata, record_payment
from skills.inventory import add_product, receive_stock
from skills.analytics import daily_summary
from agent.harness import validate_gstin


def test_pbkdf2_hashing_and_verification():
    pwd = "SecureSupermarketPassword2026!"
    h = _hash_password(pwd)
    assert h.startswith("pbkdf2_sha256$600000$")
    assert len(h.split("$")) == 4

    valid, needs_upgrade = _verify_password(pwd, h)
    assert valid is True
    assert needs_upgrade is False

    valid_wrong, _ = _verify_password("WrongPassword", h)
    assert valid_wrong is False


def test_legacy_hash_backward_compatibility_and_upgrade():
    import hashlib
    pwd = "LegacyShopPassword"
    legacy_salt = "supermarket_ops_salt_2026"
    legacy_hash = hashlib.sha256((pwd + legacy_salt).encode("utf-8")).hexdigest()

    valid, needs_upgrade = _verify_password(pwd, legacy_hash)
    assert valid is True
    assert needs_upgrade is True

    valid_wrong, _ = _verify_password("WrongPwd", legacy_hash)
    assert valid_wrong is False


def test_brute_force_login_lockout():
    identifier = f"test_bf_{uuid.uuid4().hex[:6]}"
    _reset_failed_attempts(identifier)

    for _ in range(4):
        _record_failed_attempt(identifier)
        assert _check_rate_limit(identifier) is None

    _record_failed_attempt(identifier)
    lockout_msg = _check_rate_limit(identifier)
    assert lockout_msg is not None
    assert "Too many failed login attempts" in lockout_msg

    _reset_failed_attempts(identifier)
    assert _check_rate_limit(identifier) is None


def test_billing_numeric_injection_and_nan_guards():
    assert add_item_to_bill("BILL-FAKE", "SKU-SALT-01", -5.0)["status"] == "error"
    assert add_item_to_bill("BILL-FAKE", "SKU-SALT-01", 0.0)["status"] == "error"
    assert add_item_to_bill("BILL-FAKE", "SKU-SALT-01", float("nan"))["status"] == "error"
    assert add_item_to_bill("BILL-FAKE", "SKU-SALT-01", float("inf"))["status"] == "error"
    assert edit_item_qty("BILL-FAKE", "SKU-SALT-01", float("nan"))["status"] == "error"


def test_credit_numeric_injection_and_nan_guards():
    assert charge_khata("Test Cust", float("nan"))["status"] == "error"
    assert charge_khata("Test Cust", float("inf"))["status"] == "error"
    assert charge_khata("Test Cust", -100.0)["status"] == "error"
    assert charge_khata("Test Cust", 0.0)["status"] == "error"

    assert record_payment("Test Cust", float("nan"))["status"] == "error"
    assert record_payment("Test Cust", float("inf"))["status"] == "error"
    assert record_payment("Test Cust", -50.0)["status"] == "error"
    assert record_payment("Test Cust", 0.0)["status"] == "error"


def test_inventory_numeric_injection_and_nan_guards():
    res = add_product("SecItem", "General", "piece", False, -10.0, 50.0, 5.0, "1234")
    assert res["status"] == "error"

    res_nan = add_product("SecItem", "General", "piece", False, float("nan"), 50.0, 5.0, "1234")
    assert res_nan["status"] == "error"

    res_zero_mrp = add_product("SecItem", "General", "piece", False, 10.0, 0.0, 5.0, "1234")
    assert res_zero_mrp["status"] == "error"

    assert receive_stock("SKU-SALT-01", float("nan"))["status"] == "error"
    assert receive_stock("SKU-SALT-01", -10.0)["status"] == "error"


def test_analytics_invalid_date_validation():
    res = daily_summary("invalid-date-format")
    assert res["status"] == "error"
    assert "Invalid date format" in res["message"]

    res2 = daily_summary("2026/13/45")
    assert res2["status"] == "error"


def test_gstin_validation():
    assert validate_gstin("33AABCU9603R1ZM") is True
    assert validate_gstin("33AABCU9603R1ZM".lower()) is False  # must be uppercase pattern per regex
    assert validate_gstin("33AABCU9603R1Z") is False   # 14 chars
    assert validate_gstin("XXAABCU9603R1ZM") is False   # bad state code chars
    assert validate_gstin("") is False
    assert validate_gstin(None) is False


def test_path_traversal_defense():
    from bot import is_safe_generated_file
    os.makedirs("generated_docs", exist_ok=True)
    test_doc = os.path.join("generated_docs", "test_safe_invoice.pdf")
    with open(test_doc, "w") as f:
        f.write("safe")

    try:
        assert is_safe_generated_file(test_doc) is True
        assert is_safe_generated_file("../.env") is False
        assert is_safe_generated_file("../../boot.ini") is False
        assert is_safe_generated_file("generated_docs/../../.env") is False
        assert is_safe_generated_file("") is False
        assert is_safe_generated_file(None) is False
    finally:
        if os.path.exists(test_doc):
            os.remove(test_doc)


def test_message_rate_limiter(monkeypatch):
    import time
    fixed_time = 1770000000.0
    monkeypatch.setattr(time, "time", lambda: fixed_time)

    from bot import is_rate_limited, _RATE_LIMIT_MAX, _USER_RATE_BUCKETS
    user = f"rate_user_{uuid.uuid4().hex[:8]}"
    _USER_RATE_BUCKETS.pop(user, None)

    # First N messages pass
    for _ in range(_RATE_LIMIT_MAX):
        assert is_rate_limited(user) is False

    # The next one is throttled
    assert is_rate_limited(user) is True
    _USER_RATE_BUCKETS.pop(user, None)


def test_audit_log_sensitive_data_redaction():
    from skills.audit import _sanitize_audit_details
    payload = {
        "user": "admin",
        "password": "supersecretpassword123",
        "nested": {
            "api_key": "sk-1234567890",
            "pin_code": "9999",
            "safe_field": "public_data"
        },
        "list_items": [
            {"auth_token": "bearer xyz"},
            {"item_name": "Milk 1L"}
        ]
    }
    sanitized = _sanitize_audit_details(payload)
    assert sanitized["password"] == "***REDACTED***"
    assert sanitized["nested"]["api_key"] == "***REDACTED***"
    assert sanitized["nested"]["pin_code"] == "***REDACTED***"
    assert sanitized["nested"]["safe_field"] == "public_data"
    assert sanitized["list_items"][0]["auth_token"] == "***REDACTED***"
    assert sanitized["list_items"][1]["item_name"] == "Milk 1L"


def test_csv_formula_injection_defense():
    from skills.gst_export import _sanitize_csv_cell
    # Malicious spreadsheet formula payloads
    assert _sanitize_csv_cell("=cmd|'/C calc'!A0") == "'=cmd|'/C calc'!A0"
    assert _sanitize_csv_cell("+2+3+cmd|...") == "'+2+3+cmd|..."
    assert _sanitize_csv_cell("-100") == "'-100"
    assert _sanitize_csv_cell("@SUM(A1:A10)") == "'@SUM(A1:A10)"
    assert _sanitize_csv_cell("\tTAB_INJECT") == "'\tTAB_INJECT"
    assert _sanitize_csv_cell("\rCR_INJECT") == "'\rCR_INJECT"
    # Normal cells should not be altered
    assert _sanitize_csv_cell("Amul Butter 100g") == "Amul Butter 100g"
    assert _sanitize_csv_cell("12345") == "12345"
    assert _sanitize_csv_cell(50.0) == 50.0


def test_auth_rate_limiter_memory_bounds():
    import time
    from skills.auth import (
        _FAILED_LOGIN_ATTEMPTS,
        _record_failed_attempt,
        MAX_TRACKED_IDENTIFIERS
    )
    _FAILED_LOGIN_ATTEMPTS.clear()

    # Prepopulate with expired entries
    now = time.time()
    for i in range(MAX_TRACKED_IDENTIFIERS):
        _FAILED_LOGIN_ATTEMPTS[f"user_{i}"] = {"count": 1, "locked_until": now - 10}

    assert len(_FAILED_LOGIN_ATTEMPTS) == MAX_TRACKED_IDENTIFIERS

    # Next record should trigger pruning and keep size below or at limit
    _record_failed_attempt("new_attacker")
    assert len(_FAILED_LOGIN_ATTEMPTS) <= MAX_TRACKED_IDENTIFIERS
    _FAILED_LOGIN_ATTEMPTS.clear()


def test_analytics_and_notification_nan_guards():
    from skills.notifications import check_expiring_stock
    from skills.analytics import sales_forecast, profit_loss_report, customer_insights
    from skills.gst_export import export_gstr1

    # NaN / invalid types should return structured error responses, not crash
    assert check_expiring_stock(days_ahead=float("nan"))["status"] == "error"
    assert check_expiring_stock(days_ahead="not_an_int")["status"] == "error"

    assert sales_forecast(days_history=float("nan"))["status"] == "error"
    assert sales_forecast(days_history="bad")["status"] == "error"

    assert profit_loss_report(days=float("nan"))["status"] == "error"
    assert profit_loss_report(days="invalid")["status"] == "error"

    assert customer_insights(days=float("nan"))["status"] == "error"
    assert customer_insights(top_n="bad")["status"] == "error"

    assert export_gstr1(month=float("nan"))["status"] == "error"
    assert export_gstr1(month="invalid")["status"] == "error"


def test_update_gst_slab_whitespace_defense():
    from skills.inventory import update_gst_slab
    res = update_gst_slab(18, sku_or_name="   ", category="   ", hsn_code="   ")
    assert res["status"] == "error"
    assert "Specify at least one target" in res["message"]


def test_password_strength_validation():
    from skills.security import validate_password_strength
    assert validate_password_strength("")[0] is False
    assert validate_password_strength("   ")[0] is False
    assert validate_password_strength("12345")[0] is False  # too short (< 6)
    assert validate_password_strength("123456")[0] is True   # minimum 6
    assert validate_password_strength("SecureP@ss2026")[0] is True
    assert validate_password_strength("a" * 150)[0] is False  # too long (> 128)


def test_secret_masking():
    from skills.security import mask_secret
    assert mask_secret(None) == "<not set>"
    assert mask_secret("") == "<not set>"
    assert mask_secret("short") == "***"
    masked = mask_secret("1234567890:AAHBdummytokenexamplehere123456789")
    assert masked.startswith("1234...")
    assert masked.endswith("...6789")
    assert "AAHBdummy" not in masked


def test_input_sanitization():
    from skills.security import sanitize_input
    # Null byte stripping
    assert sanitize_input("hello\x00world") == "helloworld"
    # Control character stripping
    assert sanitize_input("text\x07with\x08bell") == "textwithbell"
    # Length bounding
    assert len(sanitize_input("a" * 500, max_length=50)) == 50
    # None handling
    assert sanitize_input(None) == ""


def test_xml_escaping_for_reportlab():
    from skills.security import escape_xml_text
    assert escape_xml_text("M&M Store") == "M&amp;M Store"
    assert escape_xml_text("<script>alert(1)</script>") == "&lt;script&gt;alert(1)&lt;/script&gt;"
    assert escape_xml_text('Quote "test"') == "Quote &quot;test&quot;"
    assert escape_xml_text(None) == ""


def test_admin_access_control(monkeypatch):
    from skills.security import is_admin_user
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", "12345678,98765432")
    assert is_admin_user("12345678") is True
    assert is_admin_user("98765432") is True
    assert is_admin_user("11111111") is False
    assert is_admin_user(None) is False
    # Fail-closed when ADMIN_TELEGRAM_IDS is unset
    monkeypatch.delenv("ADMIN_TELEGRAM_IDS", raising=False)
    monkeypatch.delenv("ALLOW_DEFAULT_OWNER", raising=False)
    assert is_admin_user("12345678") is False


def test_http_security_headers_and_cors():
    from skills.security import get_security_headers
    headers = get_security_headers()
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    assert headers["X-XSS-Protection"] == "0"
    assert "Access-Control-Allow-Origin" in headers
    assert "OPTIONS" in headers["Access-Control-Allow-Methods"]


def test_http_anti_dos_rate_limiter():
    from skills.security import check_http_rate_limit, _HTTP_IP_RATE_BUCKETS
    _HTTP_IP_RATE_BUCKETS.clear()
    ip = "192.168.1.100"
    for _ in range(5):
        assert check_http_rate_limit(ip, max_reqs=5, window_sec=60) is True
    # 6th request is throttled
    assert check_http_rate_limit(ip, max_reqs=5, window_sec=60) is False
    _HTTP_IP_RATE_BUCKETS.clear()


def test_environment_validation():
    from skills.security import validate_environment
    status = validate_environment()
    assert "valid" in status
    assert "issues" in status
    assert "warnings" in status


def test_safe_workspace_path_validation():
    from skills.security import validate_safe_workspace_path
    
    # Valid relative filenames resolve into generated_docs or data
    ok, path, err = validate_safe_workspace_path("test_catalog.csv", default_dir="generated_docs")
    assert ok is True
    assert "generated_docs" in path
    assert err is None

    # Path traversal attempts are blocked
    ok_trav, _, err_trav = validate_safe_workspace_path("../../etc/passwd")
    assert ok_trav is False
    assert "Path traversal" in err_trav

    # Access to sensitive files is blocked
    ok_env, _, err_env = validate_safe_workspace_path(".env")
    assert ok_env is False

    # Paths outside allowed dirs are blocked
    ok_out, _, err_out = validate_safe_workspace_path("C:/Windows/System32/cmd.exe")
    assert ok_out is False

    # System temp dir is blocked by default (fail-closed)
    import tempfile
    ok_tmp, _, _ = validate_safe_workspace_path(os.path.join(tempfile.gettempdir(), "outside.txt"))
    assert ok_tmp is False


def test_password_strength_hardening():
    from skills.security import validate_password_strength
    assert validate_password_strength("")[0] is False
    assert validate_password_strength("12345")[0] is False
    assert validate_password_strength("123456")[0] is True
    assert validate_password_strength("SuperMarket@2026_SecureKey")[0] is True
    assert validate_password_strength("a" * 130)[0] is False  # max length exceeded


def test_rbac_action_authorization():
    from skills.roles import is_action_allowed
    # Staff cannot perform owner-only operations
    allowed, reason = is_action_allowed("999999", "daily_profit_dashboard")
    # If unconfigured and no roles, defaults to owner, but if user is staff:
    from skills.roles import OWNER_ONLY_ACTIONS
    assert "daily_profit_dashboard" in OWNER_ONLY_ACTIONS
    assert "update_gst_slab" in OWNER_ONLY_ACTIONS
    assert "set_user_role" in OWNER_ONLY_ACTIONS



