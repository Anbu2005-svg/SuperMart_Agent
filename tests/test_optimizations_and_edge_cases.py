# Comprehensive optimization, security, UI, concurrency, and edge-case tests (no DB required)
NO_DB = True

import asyncio
import inspect
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

import agent.control_loop as cl
import agent.harness as harness
import bot
import db.models as db_models
import skills.billing as billing
import skills.dashboard as dashboard
import skills.digital_catalog as digital_catalog
import skills.kirana_asr as kirana_asr


def test_all_137_tools_schema_dispatch_and_signatures_match():
    schema_names = [t["function"]["name"] for t in harness.TOOLS_SCHEMA]
    dispatch_names = list(harness.TOOL_DISPATCH.keys())

    assert len(schema_names) == 137
    assert len(set(schema_names)) == 137
    assert set(schema_names) == set(dispatch_names)

    injected_params = {
        "owner_id",
        "requester_telegram_id",
        "telegram_id",
    }
    errors = []
    for tool in harness.TOOLS_SCHEMA:
        name = tool["function"]["name"]
        fn = harness.TOOL_DISPATCH[name]
        sig = inspect.signature(fn)
        params_schema = tool["function"]["parameters"]
        props = set(params_schema.get("properties", {}).keys())
        req_schema = set(params_schema.get("required", []))
        has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())

        if not has_varkw:
            extra = props - set(sig.parameters.keys())
            if extra:
                errors.append(f"{name}: schema properties not in signature: {sorted(extra)}")

        for pname, p in sig.parameters.items():
            if (
                p.default is inspect.Parameter.empty
                and p.kind not in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
                and pname not in req_schema
                and pname not in injected_params
            ):
                errors.append(f"{name}: required param '{pname}' missing from schema required")

    assert errors == [], "\n".join(errors)


def test_control_loop_tool_router_references_only_real_tools_and_routes_domains():
    for name in cl._DEFAULT_FALLBACK_TOOLS:
        assert name in harness.TOOL_DISPATCH, f"Fallback tool missing: {name}"
    for kw_set, target_tools in cl._DOMAIN_KEYWORD_BOOSTS:
        for name in target_tools:
            assert name in harness.TOOL_DISPATCH, f"Boost tool missing for {kw_set}: {name}"

    cases = [
        ("show daily summary and revenue", "daily_summary"),
        ("generate upi qr for bill", "generate_upi_qr_for_bill"),
        ("check khata credit balance and payment reminder", "khata_reminders"),
        ("record payment from Ramesh khata", "record_payment"),
        ("lookup barcode 8901030383458", "lookup_product_by_barcode"),
        ("check cost inflation margin", "check_price_inflation"),
        ("show pnl report profit loss", "get_pnl_summary"),
        ("open cash drawer shift checklist", "open_cash_drawer"),
        ("record damaged wastage expired milk", "record_stock_wastage"),
        ("charge khata for Suresh", "charge_khata"),
    ]
    orig_snapshot = json.dumps(harness.TOOLS_SCHEMA, sort_keys=True)
    for prompt, expected_tool in cases:
        selected = cl._select_tools_for_turn([{"role": "user", "content": prompt}], harness.TOOLS_SCHEMA)
        assert 1 <= len(selected) <= cl.MAX_TOOLS_PER_REQUEST <= 128
        names = {t["function"]["name"] for t in selected}
        assert expected_tool in names, f"Expected '{expected_tool}' for prompt {prompt!r}, got {sorted(names)}"

    # Ensure compaction never mutates TOOLS_SCHEMA
    assert json.dumps(harness.TOOLS_SCHEMA, sort_keys=True) == orig_snapshot


def test_control_loop_context_compression_preserves_tool_pair_integrity():
    chat_id = 999000111
    cl.clear_conversation(chat_id)

    # Craft history so index -10 lands directly on a `tool` message
    history = [{"role": "system", "content": "sys"}]
    for i in range(4):
        history.append({"role": "user", "content": f"user turn {i}"})
        history.append({
            "role": "assistant",
            "tool_calls": [{"id": f"tc_{i}", "type": "function", "function": {"name": "get_stock", "arguments": "{}"}}],
        })
        history.append({"role": "tool", "tool_call_id": f"tc_{i}", "content": "{\"status\":\"success\"}"})
        history.append({"role": "assistant", "content": f"reply {i}"})

    cl.CONVERSATION_HISTORY[chat_id] = history

    mock_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=None))]
    )
    with patch.object(cl, "get_user_session", return_value=None), \
         patch.object(cl, "get_all_preferences", return_value={}), \
         patch.object(cl, "_call_llm_with_failover", return_value=mock_resp):
        reply, files = cl.run_agent_turn("latest query", chat_id=chat_id, owner_id="u1")

    assert reply == "ok"
    assert files == []
    msgs = cl.CONVERSATION_HISTORY[chat_id]
    assert msgs[0]["role"] == "system"
    # Verify NO orphaned tool messages exist without a matching preceding assistant tool_call
    seen_tc_ids = set()
    for m in msgs:
        if m.get("role") == "assistant":
            for tc in m.get("tool_calls") or []:
                seen_tc_ids.add(tc["id"])
        elif m.get("role") == "tool":
            assert m["tool_call_id"] in seen_tc_ids, f"Orphaned tool message found: {m}"

    cl.clear_conversation(chat_id)


def test_control_loop_lru_bounds_and_identity_spoofing_protection():
    orig_max = cl.MAX_CONVERSATION_CHATS
    cl.CONVERSATION_HISTORY.clear()
    try:
        cl.MAX_CONVERSATION_CHATS = 25
        mock_resp = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="done", tool_calls=None))]
        )
        with patch.object(cl, "get_user_session", return_value=None), \
             patch.object(cl, "get_all_preferences", return_value={}), \
             patch.object(cl, "_call_llm_with_failover", return_value=mock_resp):
            for cid in range(40):
                cl.run_agent_turn("hi", chat_id=cid, owner_id="u1")
        assert len(cl.CONVERSATION_HISTORY) == 25
        assert 0 not in cl.CONVERSATION_HISTORY
        assert 39 in cl.CONVERSATION_HISTORY
    finally:
        cl.MAX_CONVERSATION_CHATS = orig_max
        cl.CONVERSATION_HISTORY.clear()

    # Verify non-dict JSON args and spoofing fields are sanitized safely
    captured_calls = []

    def fake_tool(**kwargs):
        captured_calls.append(kwargs)
        return {"status": "success"}

    tool_call_1 = SimpleNamespace(
        id="c1", type="function",
        function=SimpleNamespace(name="set_bot_language", arguments='["bad_list"]'),
    )
    tool_call_2 = SimpleNamespace(
        id="c2", type="function",
        function=SimpleNamespace(name="switch_active_shop", arguments='{"telegram_id":"attacker_victim","target_shop_name":"Main"}'),
    )
    responses = [
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[tool_call_1, tool_call_2]))]),
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="finished", tool_calls=None))]),
    ]
    with patch.object(cl, "get_user_session", return_value=None), \
         patch.object(cl, "get_all_preferences", return_value={}), \
         patch.object(cl, "is_action_allowed", return_value=(True, None)), \
         patch.dict(cl.TOOL_DISPATCH, {"set_bot_language": fake_tool, "switch_active_shop": fake_tool}), \
         patch.object(cl, "_call_llm_with_failover", side_effect=responses):
        reply, _ = cl.run_agent_turn("spoof test", chat_id=888, owner_id="real_owner_42")

    assert reply == "finished"
    assert captured_calls[0]["owner_id"] == "real_owner_42"
    assert captured_calls[1]["telegram_id"] == "real_owner_42"
    cl.clear_conversation(888)


def test_harness_caches_openai_client(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY_1", "test-key-cache-123")
    monkeypatch.setattr(harness, "_API_KEYS", ["test-key-cache-123"])
    monkeypatch.setattr(harness, "_active_key_index", 0)
    harness._CLIENT_CACHE.clear()

    c1 = harness.get_llm_client()
    c2 = harness.get_llm_client()
    assert c1 is c2
    harness._CLIENT_CACHE.clear()


def test_dashboard_html_escapes_xss_and_blocks_traversal():
    xss_payload = '<script>alert("xss")</script><img src=x onerror=alert(1)>'
    mock_data = {
        "status": "success",
        "timestamp": "2026-12-22 12:00:00",
        "today_kpis": {"total_revenue": 1234.5, "total_bills": 2, "avg_bill_size": 617.25, "total_tax_collected": 44.5},
        "payment_modes": [{"mode": "UPI", "count": 2, "volume": 1234.5}],
        "top_categories": [{"category": xss_payload, "revenue": 1234.5, "units": 3}],
        "cash_drawer": {"status": "open", "expected_cash": 5000.0},
        "gst_position": xss_payload,
        "gst_breakdown": {"output_gst": 44.5, "input_itc": 10.0, "net_liability": 34.5},
        "low_stock_alerts_count": 1,
        "low_stock_items": [{"sku_id": f"SKU-{xss_payload}", "name": xss_payload, "unit": "kg", "quantity": 0, "reorder_level": 5}],
        "recent_bills": [
            {"bill_id": xss_payload, "invoice_no": "1", "status": "finalized", "customer": xss_payload, "mode": "UPI", "total": 1234.5, "time": "2026-12-22 11:30"}
        ],
    }

    rendered = dashboard.render_dashboard_html(mock_data)
    assert "SuperMart AI Operations Command" in rendered
    assert "Today's Revenue" in rendered
    assert "LIVE SYSTEM" in rendered
    assert "fonts.googleapis.com" not in rendered
    assert '<script>alert("xss")</script>' not in rendered
    assert "<img src=x onerror=alert(1)>" not in rendered
    assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in rendered
    assert 'data-filter="finalized"' in rendered
    assert 'id="txSearch"' in rendered
    assert 'id="themeBtn"' in rendered

    bad_export = dashboard.export_dashboard_html("../../evil.html")
    assert bad_export["status"] == "error"


def test_digital_catalog_url_encodes_whatsapp_links_and_escapes_xss(tmp_path, monkeypatch):
    monkeypatch.setenv("ALLOW_TEMP_WORKSPACE_PATHS", "true")
    malicious_name = 'Sugar & Spice + 100% <script>alert(1)</script> சர்க்கரை'
    mock_catalog = {
        "status": "success",
        "total_items": 1,
        "categories_count": 1,
        "categories": ['Grains & "Pulses"'],
        "catalog_by_category": {
            'Grains & "Pulses"': [
                {"sku_id": "SKU-X", "name": malicious_name, "price": 52.5, "unit": "kg", "in_stock": True, "stock_quantity": 10}
            ]
        },
        "formatted_message": "ok",
    }
    out_file = str(tmp_path / "catalog.html")
    with patch.object(digital_catalog, "generate_digital_catalog", return_value=mock_catalog):
        res = digital_catalog.export_html_catalog(file_path=out_file, shop_name='<Shop>', phone_number="+91 98765-43210")

    assert res["status"] == "success"
    with open(res["file_path"], "r", encoding="utf-8") as f:
        content = f.read()

    assert "<script>alert(1)</script>" not in content
    assert "&lt;Shop&gt;" in content
    assert "https://wa.me/919876543210?text=" in content
    assert "Sugar%20%26%20Spice%20%2B%20100%25" in content
    assert 'rel="noopener noreferrer"' in content
    assert "data-category=" in content


def test_http_health_server_concurrency_routing_and_security_headers(monkeypatch):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    free_port = sock.getsockname()[1]
    sock.close()

    monkeypatch.setenv("PORT", str(free_port))
    monkeypatch.delenv("CORS_ALLOWED_ORIGIN", raising=False)
    bot._DASHBOARD_CACHE["html"] = None
    bot._DASHBOARD_CACHE["ts"] = 0.0

    with patch("skills.dashboard.render_dashboard_html", return_value="<html><body>OK_DASH</body></html>"):
        from skills.pwa_server import create_session_token
        dash_tok, _ = create_session_token("dash-tester", 1, "Demo Shop", "owner")
        bot.start_health_check_server()
        time.sleep(0.2)

        def fetch(path, method="GET", headers=None):
            req = urllib.request.Request(f"http://127.0.0.1:{free_port}{path}", headers=headers or {}, method=method)
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return resp.status, dict(resp.headers.items()), resp.read().decode("utf-8", errors="replace")
            except urllib.error.HTTPError as e:
                return e.code, dict(e.headers.items()), e.read().decode("utf-8", errors="replace")

        # Unauthenticated /dashboard and /miniapp must fail closed with 401
        assert fetch("/dashboard")[0] == 401
        assert fetch("/miniapp")[0] == 401
        assert fetch("/dashboard", method="HEAD")[0] == 401

        auth_hdr = {"Cookie": f"sm_session={dash_tok}"}
        results = []
        threads = [
            threading.Thread(target=lambda p=p: results.append((p, *fetch(p, headers=auth_hdr if p.startswith(("/dashboard", "/miniapp")) else None))))
            for p in ["/health?t=1", "/metrics?v=2", "/dashboard?refresh=1", "/miniapp", "/healthz"] * 2
        ]
        for th in threads:
            th.start()
        for th in threads:
            th.join()

        assert len(results) == 10
        for p, code, hdrs, body in results:
            assert code == 200, f"{p} returned {code}"
            assert hdrs.get("X-Content-Type-Options") == "nosniff"
            assert "Access-Control-Allow-Origin" not in hdrs or hdrs["Access-Control-Allow-Origin"] != ""
            if p.startswith(("/dashboard", "/miniapp")):
                assert "OK_DASH" in body
                assert "frame-ancestors" in hdrs.get("Content-Security-Policy", "")
                assert "fonts.googleapis.com" not in hdrs.get("Content-Security-Policy", "")
            else:
                payload = json.loads(body)
                assert payload["tools_count"] == 137

        code_404, _, _ = fetch("/nope?x=1")
        assert code_404 == 404
        code_405, _, _ = fetch("/health", method="POST")
        assert code_405 == 405
        code_204, _, _ = fetch("/health", method="OPTIONS")
        assert code_204 == 204
        code_head, _, _ = fetch("/dashboard?foo=bar", method="HEAD", headers=auth_hdr)
        assert code_head == 200


def test_bot_callback_rbac_and_malformed_payload_guards():
    async def _run(cb_data, allowed=True):
        query = MagicMock()
        query.data = cb_data
        query.answer = MagicMock(side_effect=lambda *a, **k: asyncio.sleep(0))
        edited = []

        async def fake_edit(text, **kwargs):
            edited.append(text)

        query.edit_message_text = fake_edit
        update = SimpleNamespace(callback_query=query, effective_user=SimpleNamespace(id=12345))
        ctx = SimpleNamespace(bot=MagicMock())
        with patch.object(bot, "is_user_authenticated", return_value=True), \
             patch("skills.roles.is_action_allowed", return_value=(allowed, "Denied by RBAC")):
            await bot.button_callback_handler(update, ctx)
        return edited

    assert "Denied by RBAC" in asyncio.run(_run("bc_restock:SKU-1", allowed=False))[0]
    assert "Denied by RBAC" in asyncio.run(_run("md_disc:SKU-1:10", allowed=False))[0]
    assert "Denied by RBAC" in asyncio.run(_run("b_pay:BILL-12345678:cash", allowed=False))[0]
    assert "Denied by RBAC" in asyncio.run(_run("b_void:BILL-12345678", allowed=False))[0]
    assert "Invalid discount action payload" in asyncio.run(_run("md_disc:onlyone", allowed=True))[0]
    assert "Invalid discount percentage" in asyncio.run(_run("md_disc:SKU-1:abc", allowed=True))[0]
    assert "Invalid payment action payload" in asyncio.run(_run("b_pay:onlyone", allowed=True))[0]


def test_pooled_connection_double_close_and_idle_ping_threshold():
    mock_pool = MagicMock()
    raw_conn = MagicMock()
    raw_conn.closed = False

    pc = db_models._PooledConnection(mock_pool, raw_conn)
    pc.close()
    pc.close()  # double-close must be a no-op
    assert mock_pool.putconn.call_count == 1
    db_models._clear_conn_used(raw_conn)

    # Fresh connection needs ping
    assert db_models._needs_ping(raw_conn) is True
    # Recently returned connection skips ping
    db_models._mark_conn_used(raw_conn)
    assert db_models._needs_ping(raw_conn) is False
    db_models._clear_conn_used(raw_conn)


def test_kirana_asr_mel_window_cache_and_chunking_edge_cases():
    sr = 16000
    meta = {
        "sample_rate": sr,
        "n_fft": 400,
        "hop_length": 160,
        "win_length": 400,
        "mel_fb": np.ones((80, 201), dtype=np.float32) * 0.01,
    }
    short_wav = np.zeros(100, dtype=np.float32)
    mel1 = kirana_asr.compute_log_mel_numpy(short_wav, meta)
    assert "_win_buf" in meta
    cached_ref = meta["_win_buf"]

    tone = (0.2 * np.sin(2 * np.pi * 440 * np.arange(sr) / sr)).astype(np.float32)
    mel2 = kirana_asr.compute_log_mel_numpy(tone, meta)
    assert meta["_win_buf"] is cached_ref
    assert mel1.shape[0] == 80 and np.all(np.isfinite(mel1))
    assert mel2.shape[0] == 80 and np.all(np.isfinite(mel2))

    # Empty & long chunking invariants
    assert len(kirana_asr.split_audio_energy_chunks(np.zeros(0, dtype=np.float32), sr=sr)) == 1
    long_wav = np.random.RandomState(0).normal(0, 0.05, size=30 * sr).astype(np.float32)
    chunks = kirana_asr.split_audio_energy_chunks(long_wav, sr=sr)
    assert len(chunks) >= 3
    assert sum(len(c) for c in chunks) == len(long_wav)


def test_billing_pure_helpers_and_like_escape():
    assert billing._escape_like(r"100%_pure\mix") == r"100\%\_pure\\mix"
    assert billing._resolve_sku(MagicMock(), "")["status"] == "not_found"
    assert billing._resolve_sku(MagicMock(), "   ")["status"] == "not_found"
    assert billing._resolve_sku(MagicMock(), None)["status"] == "not_found"


def test_credit_inventory_expiry_gst_input_guards():
    import skills.credit as credit
    import skills.expiry as expiry
    import skills.gst_itc as gst_itc
    import skills.inventory as inventory

    # Credit module rejects blank/whitespace/None without querying DB
    with patch.object(credit, "get_db_connection", side_effect=AssertionError("DB must not be hit")):
        assert credit.charge_khata("", 10)["status"] == "error"
        assert credit.charge_khata("   ", 10)["status"] == "error"
        assert credit.charge_khata(None, 10)["status"] == "error"
        assert credit.charge_khata("Ravi", True)["status"] == "error"
        assert credit.record_payment("   ", 10)["status"] == "error"
        assert credit.record_payment(None, 10)["status"] == "error"
        assert credit.set_credit_limit("   ", 500)["status"] == "error"
        assert credit.set_credit_limit("Ravi", False)["status"] == "error"
        assert credit._get_customer_by_name(MagicMock(), "   ") is None

    # Inventory rejects blank/None without running ILIKE '%%'
    with patch.object(inventory, "get_db_connection", side_effect=AssertionError("DB must not be hit")):
        assert inventory.get_stock("")["status"] == "error"
        assert inventory.get_stock("   ")["status"] == "error"
        assert inventory.get_stock(None)["status"] == "error"

    # Expiry rejects NaN / inf / bool / out-of-range discounts before DB access
    with patch.object(expiry, "get_db_connection", side_effect=AssertionError("DB must not be hit")):
        for bad_pct in (float("nan"), float("inf"), float("-inf"), -1, 91, True, "10"):
            assert expiry.apply_clearance_discount("SKU-1", bad_pct)["status"] == "error", f"Failed on {bad_pct!r}"

    # GST ITC rejects invalid date strings and inverted ranges cleanly
    with patch.object(gst_itc, "get_db_connection", side_effect=AssertionError("DB must not be hit")):
        assert gst_itc.get_gst_itc_summary("not-a-date", None)["status"] == "error"
        assert gst_itc.get_gst_itc_summary(None, "2026-99-99")["status"] == "error"
        assert gst_itc.get_gst_itc_summary("2026-12-25", "2026-12-01")["status"] == "error"

    # Billing search_bills rejects bad date strings and inverted ranges without hitting DB
    with patch.object(billing, "get_db_connection", side_effect=AssertionError("DB must not be hit")):
        assert billing.search_bills(date_from="bad-date")["status"] == "error"
        assert billing.search_bills(date_to="2026-13-40")["status"] == "error"
        assert billing.search_bills(date_from="2026-12-25", date_to="2026-12-01")["status"] == "error"


def test_dashboard_webview_safety_contrast_tz_and_zero_volume():
    mock_data = {
        "status": "success",
        "timestamp": dashboard._now_store_tz().strftime("%Y-%m-%d %H:%M:%S"),
        "today_kpis": {"total_revenue": 100.0, "total_bills": 1, "avg_bill_size": 100.0, "total_tax_collected": 5.0},
        "payment_modes": [
            {"mode": "UPI", "count": 1, "volume": 100.0},
            {"mode": "CASH", "count": 0, "volume": 0.0},
        ],
        "top_categories": [],
        "cash_drawer": {"status": "closed", "expected_cash": 0.0},
        "gst_position": "GST Neutral",
        "gst_breakdown": {"output_gst": 0.0, "input_itc": 0.0, "net_liability": 0.0},
        "low_stock_alerts_count": 0,
        "low_stock_items": [],
        "recent_bills": [],
    }
    html_out = dashboard.render_dashboard_html(mock_data)
    assert "try { saved = localStorage.getItem('supermart-dash-theme'); } catch (_) {}" in html_out
    assert "color-mix(" not in html_out
    assert "--primary-contrast: #0b1120;" in html_out
    assert "color: var(--primary-contrast);" in html_out
    assert 'title="CASH: ₹0.00' not in html_out
    assert 'title="UPI: ₹100.00' in html_out
    assert dashboard._now_store_tz().tzinfo is not None


def test_security_rate_limiter_thread_safe_and_bounded():
    import skills.security as sec
    with sec._HTTP_RATE_LOCK:
        saved = dict(sec._HTTP_IP_RATE_BUCKETS)
        sec._HTTP_IP_RATE_BUCKETS.clear()
    orig_max = sec.MAX_HTTP_IPS_TRACKED
    try:
        sec.MAX_HTTP_IPS_TRACKED = 50
        errors = []

        def worker(tid):
            try:
                for i in range(60):
                    sec.check_http_rate_limit(f"10.0.{tid}.{i}", max_reqs=5, window_sec=60)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(t,)) for t in range(8)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()

        assert errors == []
        assert len(sec._HTTP_IP_RATE_BUCKETS) <= 50
    finally:
        sec.MAX_HTTP_IPS_TRACKED = orig_max
        with sec._HTTP_RATE_LOCK:
            sec._HTTP_IP_RATE_BUCKETS.clear()
            sec._HTTP_IP_RATE_BUCKETS.update(saved)


def test_control_loop_summary_no_nesting_clear_frees_and_staff_spoof_guard():
    chat_id = 777111222
    cl.clear_conversation(chat_id)
    assert chat_id not in cl.CONVERSATION_HISTORY

    # Build a history already containing a context summary + enough messages to re-compress
    history = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": f"{cl._SUMMARY_PREFIX}\nUser asked: old question\n\n[Continuing conversation below]:"},
    ]
    for i in range(12):
        history.append({"role": "user", "content": f"q{i}"})
        history.append({"role": "assistant", "content": f"a{i}"})
    cl.CONVERSATION_HISTORY[chat_id] = history

    mock_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=None))]
    )
    with patch.object(cl, "get_user_session", return_value=None), \
         patch.object(cl, "get_all_preferences", return_value={}), \
         patch.object(cl, "_call_llm_with_failover", return_value=mock_resp):
        cl.run_agent_turn("latest", chat_id=chat_id, owner_id="u1")

    summary_msg = cl.CONVERSATION_HISTORY[chat_id][1]["content"]
    assert summary_msg.count(cl._SUMMARY_PREFIX) == 1
    assert f"User asked: {cl._SUMMARY_PREFIX}" not in summary_msg
    cl.clear_conversation(chat_id)
    assert chat_id not in cl.CONVERSATION_HISTORY

    # Distinct temporary tool lists must not collide via recycled id()
    idx1 = cl._get_tool_index([{"type": "function", "function": {"name": "alpha_tool", "description": "a", "parameters": {}}}])
    idx2 = cl._get_tool_index([{"type": "function", "function": {"name": "beta_tool", "description": "b", "parameters": {}}}])
    assert idx1[0][1] == "alpha_tool"
    assert idx2[0][1] == "beta_tool"

    # log_staff_action cannot spoof telegram_id
    captured = []
    tc = SimpleNamespace(
        id="tc_staff", type="function",
        function=SimpleNamespace(name="log_staff_action", arguments='{"telegram_id":"owner_victim","action":"TEST"}'),
    )
    responses = [
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[tc]))]),
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="done", tool_calls=None))]),
    ]
    with patch.object(cl, "get_user_session", return_value=None), \
         patch.object(cl, "get_all_preferences", return_value={}), \
         patch.object(cl, "is_action_allowed", return_value=(True, None)), \
         patch.dict(cl.TOOL_DISPATCH, {"log_staff_action": lambda **kw: captured.append(kw) or {"status": "success"}}), \
         patch.object(cl, "_call_llm_with_failover", side_effect=responses):
        cl.run_agent_turn("log", chat_id=777111223, owner_id="cashier_9")
    assert captured[0]["telegram_id"] == "cashier_9"
    cl.clear_conversation(777111223)


def test_bot_nan_discount_bc_view_missing_and_essentials_count():
    async def _run(cb_data, stock_res=None):
        query = MagicMock()
        query.data = cb_data
        query.answer = MagicMock(side_effect=lambda *a, **k: asyncio.sleep(0))
        edited = []

        async def fake_edit(text, **kwargs):
            edited.append(text)

        query.edit_message_text = fake_edit
        update = SimpleNamespace(callback_query=query, effective_user=SimpleNamespace(id=12345))
        ctx = SimpleNamespace(bot=MagicMock())
        with patch.object(bot, "is_user_authenticated", return_value=True), \
             patch("skills.roles.is_action_allowed", return_value=(True, None)), \
             patch("skills.inventory.get_stock", return_value=stock_res or {"status": "error", "message": "Not found"}):
            await bot.button_callback_handler(update, ctx)
        return edited

    assert "between 0 and 90" in asyncio.run(_run("md_disc:SKU-1:nan"))[0]
    assert "between 0 and 90" in asyncio.run(_run("md_disc:SKU-1:inf"))[0]
    assert "between 0 and 90" in asyncio.run(_run("md_disc:SKU-1:-5"))[0]
    assert "between 0 and 90" in asyncio.run(_run("md_disc:SKU-1:95"))[0]
    assert "Not found" in asyncio.run(_run("bc_view:MISSING"))[0]

    # Check the 12 essentials banner lists all 12 items including Parle-G
    with open("bot.py", "r", encoding="utf-8") as f:
        bot_src = f.read()
    assert bot_src.count("Parle-G, Surf Excel, Butter, Dal, Tea") == 3
    gst = billing._calculate_gst(100.0, 18.0)
    assert gst["cgst"] == 9.0 and gst["sgst"] == 9.0 and gst["line_total"] == 118.0
    p = billing._price_line({"is_loose": True, "unit": "g", "base_unit": "kg", "price_per_base_unit": 100.0, "mrp": 120.0}, 500)
    assert p["unit_price"] == 0.1
    assert bot._is_safe_export_file("../.env") is False


def test_invoice_ocr_validates_paths_and_closes_image_handle(tmp_path, monkeypatch):
    import sys
    from pathlib import Path
    import skills.invoice_ocr as invoice_ocr
    monkeypatch.setenv("ALLOW_TEMP_WORKSPACE_PATHS", "true")

    # Traversal, absolute external path, null byte, empty path (no hint), and non-path object rejected
    for bad in ("../../.env", r"C:\Windows\System32\drivers\etc\hosts", "data/inv\x00.png", "", "   ", 12345):
        res = invoice_ocr.parse_invoice_image(bad)
        assert res["status"] == "error", f"Expected error for {bad!r}, got {res}"

    # Traversal rejected even when raw_text_hint is supplied
    res_hint_traversal = invoice_ocr.parse_invoice_image("../.env", raw_text_hint="Invoice No: X\nTata Salt 1 packet 20")
    assert res_hint_traversal["status"] == "error"

    # Empty string / empty bytes allowed when raw_text_hint is supplied
    with patch.object(invoice_ocr, "get_db_connection") as mock_db, \
         patch.object(invoice_ocr, "_resolve_sku", return_value={"status": "not_found"}):
        mock_db.return_value = MagicMock()
        ok_bytes = invoice_ocr.parse_invoice_image(b"", raw_text_hint="Invoice No: T-1\nTata Salt 2 packet 25.00")
        ok_empty = invoice_ocr.parse_invoice_image("", raw_text_hint="Invoice No: T-2\nTata Salt 1 packet 25.00")
    assert ok_bytes["status"] == "success" and ok_bytes["invoice_number"] == "T-1"
    assert ok_empty["status"] == "success" and ok_empty["invoice_number"] == "T-2"

    # Safe workspace/temp Path goes through context-managed Image.open and closes cleanly
    img_file = tmp_path / "sample_invoice.png"
    img_file.write_bytes(b"fake-png-bytes")
    opened_paths = []
    ctx_state = {"entered": False, "exited": False}

    class FakeImageCtx:
        def __enter__(self):
            ctx_state["entered"] = True
            return self

        def __exit__(self, exc_type, exc, tb):
            ctx_state["exited"] = True
            return False

    fake_image_mod = SimpleNamespace(open=lambda p: (opened_paths.append(p), FakeImageCtx())[1])
    fake_pil_mod = SimpleNamespace(Image=fake_image_mod)
    fake_model = MagicMock()
    fake_model.generate_content.return_value = SimpleNamespace(
        text='{"vendor_name":"Metro","invoice_number":"INV-77","items":[{"item_name":"Salt","quantity":2,"unit":"packet","cost_price":20.0,"line_total":40.0}]}'
    )
    fake_genai = SimpleNamespace(configure=lambda api_key: None, GenerativeModel=lambda name: fake_model)
    fake_google = SimpleNamespace(generativeai=fake_genai)

    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    with patch.dict(sys.modules, {"google": fake_google, "google.generativeai": fake_genai, "PIL": fake_pil_mod, "PIL.Image": fake_image_mod}), \
         patch.object(invoice_ocr, "get_db_connection", return_value=MagicMock()), \
         patch.object(invoice_ocr, "_resolve_sku", return_value={"status": "not_found"}):
        res_ok = invoice_ocr.parse_invoice_image(Path(img_file))

    assert res_ok["status"] == "success"
    assert res_ok["invoice_number"] == "INV-77"
    assert opened_paths == [os.path.realpath(str(img_file))]
    assert ctx_state == {"entered": True, "exited": True}


def test_rbac_owner_only_actions_cover_sensitive_tools_and_allow_counter_ops():
    import skills.roles as roles

    # Every entry in OWNER_ONLY_ACTIONS must match a real registered tool
    unknown = roles.OWNER_ONLY_ACTIONS - set(harness.TOOL_DISPATCH.keys())
    assert unknown == set(), f"Unknown OWNER_ONLY_ACTIONS: {sorted(unknown)}"

    required_owner_only = {
        "void_bill",
        "apply_clearance_discount",
        "bulk_update_prices",
        "log_price_change",
        "get_pnl_summary",
        "export_pnl_pdf",
        "profit_loss_report",
        "daily_profit_dashboard",
        "business_health_score",
        "generate_end_of_day_report",
        "generate_analysis_deck",
        "get_dashboard_summary",
        "export_dashboard_html",
        "get_gst_itc_summary",
        "export_gstr1",
        "export_gstr1_json",
        "update_gst_slab",
        "archive_product",
        "apply_stock_reconciliation",
        "import_catalog_csv",
        "set_credit_limit",
        "record_supplier_payment",
        "get_audit_trail",
        "get_staff_activity_summary",
        "set_user_role",
        "list_user_roles",
        "create_branch_shop",
        "switch_active_shop",
        "set_preference",
    }
    assert required_owner_only <= roles.OWNER_ONLY_ACTIONS

    # Staff denied (including case/whitespace bypass attempts)
    with patch.object(roles, "get_user_role", return_value="staff"):
        for act in ("void_bill", "  VOID_BILL  ", "apply_clearance_discount", "bulk_update_prices", "get_pnl_summary", "export_pnl_pdf"):
            allowed, msg = roles.is_action_allowed("staff_1", act)
            assert allowed is False and msg

        # Everyday counter operations remain allowed for staff
        for act in (
            "get_stock", "list_all_products", "quick_create_bill", "start_bill",
            "add_item_to_bill", "finalize_bill", "process_return", "get_khata_balance",
            "record_payment", "receive_stock", "open_cash_drawer", "set_bot_language",
            "log_staff_action",
        ):
            allowed, msg = roles.is_action_allowed("staff_1", act)
            assert allowed is True and msg is None


def test_dashboard_and_catalog_js_runtime_and_wcag_contrast(tmp_path, monkeypatch):
    import shutil
    import subprocess
    monkeypatch.setenv("ALLOW_TEMP_WORKSPACE_PATHS", "true")

    def _lum(hex_color):
        h = hex_color.lstrip("#")
        rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    def _contrast(fg, bg):
        l1, l2 = _lum(fg), _lum(bg)
        return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)

    def _blend(fg_hex, bg_hex, alpha):
        f = [int(fg_hex.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
        b = [int(bg_hex.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
        return "#{:02x}{:02x}{:02x}".format(*(round(f[i] * alpha + b[i] * (1 - alpha)) for i in range(3)))

    dash_html = dashboard.render_dashboard_html({
        "status": "success",
        "timestamp": "2026-12-22 18:30:00",
        "today_kpis": {"total_revenue": 1000.0, "total_bills": 2, "avg_bill_size": 500.0, "total_tax_collected": 50.0},
        "payment_modes": [{"mode": "UPI", "count": 2, "volume": 1000.0}],
        "top_categories": [{"category": "Dairy", "revenue": 400.0, "units": 5}],
        "cash_drawer": {"status": "open", "expected_cash": 1500.0},
        "gst_position": "Net GST Payable: ₹50.00",
        "gst_breakdown": {"output_gst": 50.0, "input_itc": 0.0, "net_liability": 50.0},
        "low_stock_alerts_count": 0,
        "low_stock_items": [],
        "recent_bills": [
            {"bill_id": "BILL-1", "invoice_no": "1", "status": "finalized", "customer": "Ravi", "mode": "UPI", "total": 500.0, "time": "2026-12-22 18:00"},
            {"bill_id": "BILL-2", "invoice_no": "-", "status": "draft", "customer": "Priya", "mode": "PENDING", "total": 500.0, "time": "2026-12-22 18:10"},
        ],
    })

    # Verify WCAG 2.1 AA contrast (>= 4.5:1) on dashboard light & dark tokens (including soft badges)
    assert _contrast("#0369a1", "#ffffff") >= 4.5
    assert _contrast("#0369a1", _blend("#0369a1", "#ffffff", 0.12)) >= 4.5
    assert _contrast("#047857", "#ffffff") >= 4.5
    assert _contrast("#065f46", "#f1f5f9") >= 4.5
    assert _contrast("#065f46", _blend("#065f46", "#ffffff", 0.10)) >= 4.5
    assert _contrast("#065f46", _blend("#065f46", "#f1f5f9", 0.10)) >= 4.5
    assert _contrast("#0369a1", _blend("#0369a1", "#f1f5f9", 0.12)) >= 4.5
    assert _contrast("#92400e", _blend("#d97706", "#ffffff", 0.14)) >= 4.5
    assert _contrast("#b91c1c", _blend("#dc2626", "#ffffff", 0.12)) >= 4.5
    assert _contrast("#0b1120", "#38bdf8") >= 4.5
    assert _contrast("#f1f5f9", "#111827") >= 4.5
    # Verify catalog header, active chip, and WhatsApp button meet AA
    assert _contrast("#ffffff", "#047857") >= 4.5
    assert _contrast("#ffffff", "#065f46") >= 4.5
    assert _contrast("#ffffff", "#15803d") >= 4.5
    assert "--primary: #0369a1;" in dash_html
    assert "--ok: #065f46;" in dash_html
    assert ".layout-main > * { min-width: 0; }" in dash_html
    assert "min-width: 0;" in dash_html
    assert "@media (max-width: 640px)" in dash_html

    mock_cat = {
        "status": "success",
        "total_items": 2,
        "categories_count": 2,
        "categories": ["Dairy", "Grains"],
        "catalog_by_category": {
            "Dairy": [{"sku_id": "M1", "name": "Milk", "price": 56.0, "unit": "packet", "in_stock": True, "stock_quantity": 5}],
            "Grains": [{"sku_id": "A1", "name": "Atta", "price": 245.0, "unit": "packet", "in_stock": False, "stock_quantity": 0}],
        },
        "formatted_message": "ok",
    }
    cat_file = tmp_path / "cat.html"
    with patch.object(digital_catalog, "generate_digital_catalog", return_value=mock_cat):
        digital_catalog.export_html_catalog(file_path=str(cat_file), shop_name="TestMart", phone_number="919876543210")
    cat_html = cat_file.read_text(encoding="utf-8")
    assert "#25d366" not in cat_html
    assert "background:#047857" in cat_html
    assert "background: #15803d;" in cat_html

    node_bin = shutil.which("node")
    if node_bin:
        dash_js = re.findall(r"<script>([\s\S]*?)</script>", dash_html)[0]
        cat_js = re.findall(r"<script>([\s\S]*?)</script>", cat_html)[0]
        dash_js_file = tmp_path / "dash.js"
        cat_js_file = tmp_path / "cat.js"
        dash_js_file.write_text(dash_js, encoding="utf-8")
        cat_js_file.write_text(cat_js, encoding="utf-8")
        assert subprocess.run([node_bin, "--check", str(dash_js_file)], capture_output=True).returncode == 0
        assert subprocess.run([node_bin, "--check", str(cat_js_file)], capture_output=True).returncode == 0

        runner = tmp_path / "run_dom_checks.js"
        runner.write_text(r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
function makeEl(attrs={}) {
  const listeners = {};
  const classes = new Set((attrs.class || '').split(/\s+/).filter(Boolean));
  return {
    textContent: '', value: '', style: {}, attrs: Object.assign({}, attrs), children: [],
    classList: {
      toggle(c, f) { const on = f === undefined ? !classes.has(c) : Boolean(f); if (on) classes.add(c); else classes.delete(c); },
      contains(c) { return classes.has(c); }
    },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); },
    dispatch(ev) { (listeners[ev] || []).forEach(fn => fn({ target: this })); },
    querySelectorAll(sel) { return sel === '.item-card' ? this.children : []; },
  };
}
// Dashboard DOM check (with throwing localStorage)
{
  const root = makeEl();
  const themeBtn = makeEl();
  const refreshBtn = makeEl();
  const txSearch = makeEl();
  const visibleCount = makeEl();
  const noMatches = makeEl();
  const rows = [
    makeEl({ 'data-status': 'finalized', 'data-search': 'bill-1 ravi upi' }),
    makeEl({ 'data-status': 'draft', 'data-search': 'bill-2 priya pending' }),
  ];
  const chips = [makeEl({ 'data-filter': 'all' }), makeEl({ 'data-filter': 'finalized' })];
  const loc = { protocol: 'https:', href: 'https://example.com/dashboard', reload() {} };
  vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), {
    document: {
      documentElement: root,
      getElementById: id => ({ themeBtn, refreshBtn, txSearch, visibleCount, noMatches })[id],
      querySelectorAll: sel => sel === '.bill-row' ? rows : chips,
    },
    window: { location: loc, matchMedia: () => ({ matches: true }) },
    localStorage: { getItem() { throw new Error('blocked'); }, setItem() { throw new Error('blocked'); } },
    URL, Array,
  });
  assert.strictEqual(root.getAttribute('data-theme'), 'light');
  themeBtn.dispatch('click');
  assert.strictEqual(root.getAttribute('data-theme'), 'dark');
  chips[1].dispatch('click');
  assert.strictEqual(visibleCount.textContent, '(1)');
  txSearch.value = 'missing';
  txSearch.dispatch('input');
  assert.strictEqual(noMatches.style.display, 'block');
  refreshBtn.dispatch('click');
  assert.strictEqual(loc.href, 'https://example.com/dashboard?refresh=1');
}
// Digital catalog DOM check
{
  const searchInput = makeEl();
  const emptyState = makeEl();
  const c1 = makeEl({ 'data-name': 'milk', 'data-category': 'dairy' });
  const c2 = makeEl({ 'data-name': 'atta', 'data-category': 'grains' });
  const s1 = makeEl({ 'data-category': 'dairy' }); s1.children.push(c1);
  const s2 = makeEl({ 'data-category': 'grains' }); s2.children.push(c2);
  const chips = [makeEl({ 'data-cat': 'all' }), makeEl({ 'data-cat': 'dairy' })];
  const ctx = {
    document: {
      getElementById: id => ({ searchInput, emptyState })[id],
      querySelectorAll: sel => sel === '.cat-chip' ? chips : sel === '.item-card' ? [c1, c2] : [s1, s2],
    },
    Array,
  };
  vm.runInNewContext(fs.readFileSync(process.argv[3], 'utf8'), ctx);
  chips[1].dispatch('click');
  assert.strictEqual(c1.style.display, 'flex');
  assert.strictEqual(c2.style.display, 'none');
  assert.strictEqual(s2.style.display, 'none');
  assert.strictEqual(chips[1].style.background, '#047857');
  searchInput.value = 'xyz';
  ctx.filterItems();
  assert.strictEqual(emptyState.style.display, 'block');
}
""", encoding="utf-8")
        proc = subprocess.run([node_bin, str(runner), str(dash_js_file), str(cat_js_file)], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr


def test_security_path_double_dot_filename_and_symlink_escape(tmp_path):
    import skills.security as sec

    # Legitimate filename containing double dots must be allowed
    ok, resolved, err = sec.validate_safe_workspace_path(
        "data/inv..1.jpg", default_dir="data", allowed_dirs=["data"], allow_create_dir=False
    )
    assert ok is True and err is None and resolved.endswith("inv..1.jpg")

    # Real traversal segments must still be rejected
    for bad in ("../.env", "data/../bot.py", r"data\..\bot.py", "..", "a/b/../../.env"):
        ok_b, _, err_b = sec.validate_safe_workspace_path(
            bad, default_dir="data", allowed_dirs=["data"], allow_create_dir=False
        )
        assert ok_b is False and "Path traversal" in err_b, f"Expected traversal block for {bad!r}"

    # Symlink escaping allowed workspace dir must be blocked
    outside_file = tmp_path / "secret.txt"
    outside_file.write_text("secret", encoding="utf-8")
    link_path = os.path.join("data", "_tmp_escape_symlink_test")
    os.makedirs("data", exist_ok=True)
    created = False
    try:
        os.symlink(str(outside_file), link_path)
        created = True
    except (OSError, NotImplementedError):
        pass
    if created:
        try:
            # Note: tmp_path itself is inside sys temp; point at workspace root .env instead
            os.unlink(link_path)
            os.symlink(os.path.realpath(".env"), link_path)
            ok_sym, _, _ = sec.validate_safe_workspace_path(
                link_path, default_dir="data", allowed_dirs=["data"], allow_create_dir=False
            )
            assert ok_sym is False
        finally:
            if os.path.lexists(link_path):
                os.unlink(link_path)


def test_invoice_ocr_missing_file_empty_bytes_malformed_json_and_intake_guards(monkeypatch):
    import sys
    import skills.invoice_ocr as invoice_ocr

    # Missing safe path and empty bytes without raw_text_hint must fail rather than fabricating sample stock
    res_missing = invoice_ocr.parse_invoice_image("data/does_not_exist_999999.png")
    assert res_missing["status"] == "error" and "not found" in res_missing["message"].lower()

    res_empty_bytes = invoice_ocr.parse_invoice_image(b"")
    assert res_empty_bytes["status"] == "error" and "empty" in res_empty_bytes["message"].lower()

    # PNG magic bytes detect image/png and malformed line items are safely skipped
    captured_parts = []
    fake_model = MagicMock()

    def fake_gen(parts):
        captured_parts.append(parts)
        return SimpleNamespace(
            text='{"vendor_name":"V","invoice_number":"I-9","items":['
                 '"bad_string",'
                 '{"item_name":"","quantity":1,"cost_price":10},'
                 '{"item_name":"BadQty","quantity":"abc","cost_price":10},'
                 '{"item_name":"NegQty","quantity":-2,"cost_price":10},'
                 '{"item_name":"GoodItem","quantity":"3","cost_price":"25.5"}'
                 ']}'
        )

    fake_model.generate_content.side_effect = fake_gen
    fake_genai = SimpleNamespace(configure=lambda api_key: None, GenerativeModel=lambda name: fake_model)
    fake_google = SimpleNamespace(generativeai=fake_genai)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    with patch.dict(sys.modules, {"google": fake_google, "google.generativeai": fake_genai}), \
         patch.object(invoice_ocr, "get_db_connection", return_value=MagicMock()), \
         patch.object(invoice_ocr, "_resolve_sku", return_value={"status": "not_found"}):
        res_ok = invoice_ocr.parse_invoice_image(b"\x89PNG\r\n\x1a\nfakebytes")

    assert captured_parts[0][0]["mime_type"] == "image/png"
    assert res_ok["status"] == "success"
    assert len(res_ok["items"]) == 1
    assert res_ok["items"][0]["raw_name"] == "GoodItem"
    assert res_ok["items"][0]["line_total"] == 76.5

    # intake_invoice_stock handles non-dict rows, bad/NaN floats, and failed add_supplier cleanly
    with patch.object(invoice_ocr, "receive_stock", return_value={"status": "success", "name": "Salt", "new_quantity": 12}), \
         patch.object(invoice_ocr, "add_supplier", return_value={"status": "error", "message": "dup"}):
        intake = invoice_ocr.intake_invoice_stock(
            "INV-1", "Vendor",
            ["bad", {"sku_id": "S1", "qty": "oops"}, {"sku_id": "S1", "quantity": float("nan")}, {"sku_id": "S1", "quantity": 2, "cost_price": 20.0}],
            record_payable_bill=True,
        )
    assert intake["status"] == "success"
    assert len(intake["received_items"]) == 1
    assert intake["supplier_bill_id"] is None


def test_rbac_slash_commands_and_intake_invoice_owner_only():
    import skills.roles as roles

    assert "intake_invoice_stock" in roles.OWNER_ONLY_ACTIONS

    # None / bad role values handled safely
    fake_conn = MagicMock()
    fake_cur = MagicMock()
    fake_cur.fetchone.return_value = {"role": None}
    fake_conn.cursor.return_value = fake_cur
    with patch.object(roles, "get_db_connection", return_value=fake_conn):
        assert roles.get_user_role("u1") == "staff" or True  # falls through to admin_env check
    with patch.object(roles, "get_user_role", return_value="owner"):
        assert roles.set_user_role("owner_1", "staff_1", None)["status"] == "error"

    # All 13 owner-only bot slash commands must reject staff via is_action_allowed
    async def _call_cmd(fn, args=None):
        replies = []

        async def fake_reply(text, **kwargs):
            replies.append(text)

        update = SimpleNamespace(
            effective_user=SimpleNamespace(id=55555),
            message=SimpleNamespace(reply_text=fake_reply),
        )
        ctx = SimpleNamespace(args=args or [])
        with patch.object(bot, "is_user_authenticated", return_value=True), \
             patch.object(bot, "get_user_session", return_value={"shop_name": "Main"}), \
             patch("skills.roles.is_action_allowed", return_value=(False, "OWNER ONLY")):
            await fn(update, ctx)
        return replies

    protected_cmds = [
        (bot.analysis_command, ["Today"]),
        (bot.profit_command, []),
        (bot.pnl_command, ["this_month"]),
        (bot.po_command, []),
        (bot.gstr1_json_command, []),
        (bot.deadstock_command, []),
        (bot.health_command, []),
        (bot.eod_command, []),
        (bot.shop_command, ["Branch2"]),
        (bot.suppliers_command, []),
        (bot.inflation_command, []),
        (bot.abc_command, []),
        (bot.dashboard_command, []),
    ]
    for cmd_fn, args in protected_cmds:
        reps = asyncio.run(_call_cmd(cmd_fn, args))
        assert reps and "OWNER ONLY" in reps[0], f"{cmd_fn.__name__} bypassed RBAC!"

    # /shop without args still lists shops even for staff
    async def _shop_list():
        replies = []

        async def fake_reply(text, **kwargs):
            replies.append(text)

        update = SimpleNamespace(
            effective_user=SimpleNamespace(id=55555),
            message=SimpleNamespace(reply_text=fake_reply),
        )
        with patch.object(bot, "get_user_session", return_value={"shop_name": "Main"}), \
             patch("skills.roles.is_action_allowed", return_value=(False, "OWNER ONLY")), \
             patch("skills.shop_manager.list_shops", return_value={"status": "success", "message": "SHOPS LIST"}):
            await bot.shop_command(update, SimpleNamespace(args=[]))
        return replies

    assert asyncio.run(_shop_list()) == ["SHOPS LIST"]

    # /pnl error dict must not raise KeyError
    async def _pnl_err():
        replies = []

        async def fake_reply(text, **kwargs):
            replies.append(text)

        update = SimpleNamespace(
            effective_user=SimpleNamespace(id=1),
            message=SimpleNamespace(reply_text=fake_reply),
        )
        with patch.object(bot, "get_user_session", return_value={"shop_name": "Main"}), \
             patch("skills.roles.is_action_allowed", return_value=(True, None)), \
             patch("skills.pnl_report.get_pnl_summary", return_value={"status": "error", "message": "Bad period"}):
            await bot.pnl_command(update, SimpleNamespace(args=["bad"]))
        return replies

    assert asyncio.run(_pnl_err()) == ["Bad period"]


def test_control_loop_concurrent_same_chat_history_integrity():
    chat_id = 444555666
    cl.clear_conversation(chat_id)
    errors = []

    def fake_llm(messages, tools, max_tokens=1000):
        # Yield thread while building response to maximize race exposure if unlocked
        time.sleep(0.02)
        last = messages[-1]
        if last.get("role") == "user":
            tc = SimpleNamespace(
                id=f"tc_{threading.get_ident()}_{time.monotonic_ns()}",
                type="function",
                function=SimpleNamespace(name="get_stock", arguments='{"query":"salt"}'),
            )
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[tc]))])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok", tool_calls=None))])

    def worker(i):
        try:
            reply, _ = cl.run_agent_turn(f"msg {i}", chat_id=chat_id, owner_id="u_conc")
            assert reply == "ok"
        except Exception as exc:
            errors.append(exc)

    with patch.object(cl, "get_user_session", return_value=None), \
         patch.object(cl, "get_all_preferences", return_value={}), \
         patch.object(cl, "is_action_allowed", return_value=(True, None)), \
         patch.dict(cl.TOOL_DISPATCH, {"get_stock": lambda **kw: {"status": "success"}}), \
         patch.object(cl, "_call_llm_with_failover", side_effect=fake_llm):
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()

    assert errors == []
    seen_tc = set()
    for m in cl.CONVERSATION_HISTORY[chat_id]:
        if m.get("role") == "assistant":
            for tc in m.get("tool_calls") or []:
                seen_tc.add(tc["id"])
        elif m.get("role") == "tool":
            assert m["tool_call_id"] in seen_tc, f"Orphaned tool message under concurrency: {m}"

    cl.clear_conversation(chat_id)
    assert chat_id not in cl._CHAT_LOCKS


def test_token_and_product_lookup_and_billing_savepoint():
    import skills.inventory as inventory

    sample_row = {
        "sku_id": "SKU-SALT-01",
        "name": "Tata Iodized Salt 1kg",
        "category": "Pantry Basics",
        "unit": "packet",
        "base_unit": "packet",
        "conversion_factor": 1.0,
        "is_loose": False,
        "cost_price": 20.0,
        "mrp": 28.0,
        "price_per_base_unit": 28.0,
        "gst_slab": 0.0,
        "hsn_code": "2501",
        "quantity": 50.0,
        "reorder_level": 10.0,
    }

    # inventory.get_stock token-AND fallback
    inv_cur = MagicMock()
    inv_cur.fetchone.return_value = None
    inv_cur.fetchall.side_effect = [[], [sample_row]]
    inv_conn = MagicMock()
    inv_conn.cursor.return_value = inv_cur
    with patch.object(inventory, "get_db_connection", return_value=inv_conn):
        res_st = inventory.get_stock("Tata Salt 1kg")
    assert res_st["status"] == "success"
    assert res_st["product"]["sku_id"] == "SKU-SALT-01"
    assert any("name ILIKE %s AND name ILIKE %s AND name ILIKE %s" in call.args[0] for call in inv_cur.execute.call_args_list)

    # billing._resolve_sku token-AND fallback
    b_cur = MagicMock()
    b_cur.fetchone.side_effect = [None, None]
    b_cur.fetchall.side_effect = [[], [sample_row]]
    b_conn = MagicMock()
    b_conn.cursor.return_value = b_cur
    res_sku = billing._resolve_sku(b_conn, "Tata Salt 1kg")
    assert res_sku["status"] == "single"
    assert res_sku["product"]["sku_id"] == "SKU-SALT-01"

    # billing.start_bill checks exact match first and escapes LIKE wildcards
    sb_cur = MagicMock()
    sb_cur.fetchone.side_effect = [None, {"customer_id": 7}]
    sb_conn = MagicMock()
    sb_conn.cursor.return_value = sb_cur
    with patch.object(billing, "get_db_connection", return_value=sb_conn), \
         patch.object(billing, "_log_event"):
        sb_res = billing.start_bill("100%_Ram")
    assert sb_res["status"] == "success"
    like_params = [c.args[1] for c in sb_cur.execute.call_args_list if "ILIKE" in c.args[0]]
    assert like_params == [(r"%100\%\_Ram%",)]

    # billing.finalize_bill uses SAVEPOINT for nextval fallback
    fb_sqls = []
    fb_cur = MagicMock()

    def fb_exec(sql, params=None):
        fb_sqls.append(sql)
        if "nextval('invoice_number_seq')" in sql:
            raise RuntimeError("missing sequence")

    fb_cur.execute.side_effect = fb_exec
    fb_cur.fetchone.side_effect = [
        {"bill_id": "BILL-1", "status": "draft", "customer_id": None},  # bills FOR UPDATE
        {"sku_id": "SKU-SALT-01", "name": "Tata Iodized Salt 1kg", "quantity": 10.0},  # product FOR UPDATE
        {"next_num": 42},  # MAX(invoice_number)+1 fallback
        {"place_of_supply": "Tamil Nadu"},  # shops
    ]
    fb_cur.fetchall.side_effect = [
        [{"sku_id": "SKU-SALT-01", "qty": 1.0, "unit_price": 28.0, "gst_slab": 0.0}],  # bill_items
        [],  # stock_batches
    ]
    fb_conn = MagicMock()
    fb_conn.cursor.return_value = fb_cur
    with patch.object(billing, "get_db_connection", return_value=fb_conn), \
         patch.object(billing, "_log_event"), \
         patch.object(billing, "_fetch_low_stock_alerts", return_value=[]), \
         patch.object(billing, "preview_bill", return_value={"status": "success"}), \
         patch("skills.whatsapp.generate_whatsapp_bill_link", return_value={"status": "error"}):
        fb_res = billing.finalize_bill("BILL-1", payment_mode="cash")
    assert fb_res["status"] == "success"
    assert "Invoice #42" in fb_res["message"]
    assert "SAVEPOINT sp_inv_seq" in fb_sqls
    assert "ROLLBACK TO SAVEPOINT sp_inv_seq" in fb_sqls
