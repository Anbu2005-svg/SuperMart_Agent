"""
Interactive Web Dashboard & KPI Operations Hub for SuperMart AI Ops Agent.

Compiles real-time, read-only metrics on a SINGLE pooled database connection:
  - Today's Revenue, Bills Count, Average Basket Value, Tax Collected
  - Payment mode mix (Cash / UPI / Card / Khata)
  - Live Cash Drawer float and expected balance
  - Low stock warning alerts (pure SELECT — never inserts notification rows on view)
  - GST Net Tax Liability (Output GST vs Input ITC)
  - Top category velocity
  - Recent transactions table with interactive search & status filtering

Provides:
  - `get_dashboard_summary()` — structured JSON-ready metrics dict
  - `render_dashboard_html()` — in-memory standalone HTML5 string (used by HTTP server)
  - `export_dashboard_html()` — atomic safe file write to generated_docs/dashboard.html
"""

import html
import os
import tempfile
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from db.models import get_db_connection
from skills.security import validate_safe_workspace_path


def _now_store_tz() -> datetime:
    tz_name = os.getenv("TIMEZONE", "Asia/Kolkata")
    try:
        return datetime.now(ZoneInfo(tz_name))
    except (ZoneInfoNotFoundError, Exception):
        return datetime.now(timezone(timedelta(hours=5, minutes=30)))


def get_dashboard_summary() -> Dict[str, Any]:
    """Retrieve unified read-only executive dashboard summary on one DB connection."""
    conn = get_db_connection()
    try:
        cur = conn.cursor()

        # 1. Today's sales performance (sargable half-open range uses idx_bills_finalized_at)
        cur.execute("""
            SELECT
                COUNT(*) AS total_bills,
                COALESCE(SUM(total), 0) AS total_revenue,
                COALESCE(SUM(cgst + sgst), 0) AS total_tax,
                COALESCE(AVG(total), 0) AS avg_bill_size
            FROM bills
            WHERE status = 'finalized'
              AND finalized_at >= CURRENT_DATE
              AND finalized_at < CURRENT_DATE + INTERVAL '1 day'
        """)
        today_row = cur.fetchone()

        # 2. Payment mode breakdown today
        cur.execute("""
            SELECT COALESCE(payment_mode, 'cash') AS payment_mode,
                   COUNT(*) AS count,
                   COALESCE(SUM(total), 0) AS volume
            FROM bills
            WHERE status = 'finalized'
              AND finalized_at >= CURRENT_DATE
              AND finalized_at < CURRENT_DATE + INTERVAL '1 day'
            GROUP BY COALESCE(payment_mode, 'cash')
            ORDER BY volume DESC
        """)
        pmode_rows = cur.fetchall()

        # 3. Category distribution today
        cur.execute("""
            SELECT p.category,
                   COALESCE(SUM(bi.line_total), 0) AS revenue,
                   COALESCE(SUM(bi.qty), 0) AS units_sold
            FROM bill_items bi
            JOIN bills b ON bi.bill_id = b.bill_id
            JOIN products p ON bi.sku_id = p.sku_id
            WHERE b.status = 'finalized'
              AND b.finalized_at >= CURRENT_DATE
              AND b.finalized_at < CURRENT_DATE + INTERVAL '1 day'
            GROUP BY p.category
            ORDER BY revenue DESC
            LIMIT 6
        """)
        cat_rows = cur.fetchall()

        # 4. Recent 15 transactions
        cur.execute("""
            SELECT b.bill_id, b.invoice_number, b.status, b.payment_mode, b.total,
                   COALESCE(c.name, 'Walk-in') AS customer_name,
                   COALESCE(b.finalized_at, b.created_at) AS event_time
            FROM bills b
            LEFT JOIN customers c ON b.customer_id = c.customer_id
            ORDER BY COALESCE(b.finalized_at, b.created_at) DESC
            LIMIT 15
        """)
        recent_bills = cur.fetchall()

        # 5. Read-only low stock summary (NEVER mutates low_stock_notifications / audit_log)
        cur.execute("""
            SELECT COUNT(*) AS total_low
            FROM products
            WHERE is_active = TRUE AND quantity <= reorder_level
        """)
        low_count = int((cur.fetchone() or {}).get("total_low") or 0)

        low_items: List[Dict[str, Any]] = []
        if low_count > 0:
            cur.execute("""
                SELECT sku_id, name, unit, quantity, reorder_level
                FROM products
                WHERE is_active = TRUE AND quantity <= reorder_level
                ORDER BY (quantity / GREATEST(reorder_level, 1)) ASC, name ASC
                LIMIT 8
            """)
            low_items = [
                {
                    "sku_id": r["sku_id"],
                    "name": r["name"],
                    "unit": r["unit"],
                    "quantity": round(float(r["quantity"] or 0), 2),
                    "reorder_level": round(float(r["reorder_level"] or 0), 2),
                }
                for r in cur.fetchall()
            ]

        # 6. Read-only cash drawer status (same connection)
        cur.execute("""
            SELECT session_id, opened_at, opening_cash, opened_by
            FROM cash_drawer_sessions
            WHERE status = 'open'
            ORDER BY session_id DESC
            LIMIT 1
        """)
        drawer_row = cur.fetchone()
        drawer_status = "closed"
        expected_cash = 0.0
        if drawer_row:
            drawer_status = "open"
            sess_id = drawer_row["session_id"]
            opening_cash = float(drawer_row["opening_cash"] or 0.0)
            cur.execute("""
                SELECT COALESCE(SUM(total), 0) AS cash_sales
                FROM bills
                WHERE status = 'finalized'
                  AND payment_mode = 'cash'
                  AND finalized_at >= %s
            """, (drawer_row["opened_at"],))
            cash_sales = float((cur.fetchone() or {}).get("cash_sales") or 0.0)
            cur.execute("""
                SELECT
                    COALESCE(SUM(CASE WHEN expense_type = 'expense' THEN amount ELSE 0 END), 0) AS total_expenses,
                    COALESCE(SUM(CASE WHEN expense_type = 'cash_in' THEN amount ELSE 0 END), 0) AS total_cash_in,
                    COALESCE(SUM(CASE WHEN expense_type = 'cash_drop' THEN amount ELSE 0 END), 0) AS total_cash_drop
                FROM petty_cash_expenses
                WHERE session_id = %s
            """, (sess_id,))
            petty = cur.fetchone() or {}
            expected_cash = round(
                opening_cash
                + cash_sales
                + float(petty.get("total_cash_in") or 0.0)
                - float(petty.get("total_expenses") or 0.0)
                - float(petty.get("total_cash_drop") or 0.0),
                2,
            )

        # 7. Read-only GST net tax position (same connection)
        cur.execute("""
            SELECT COALESCE(SUM(cgst + sgst), 0) AS output_gst
            FROM bills
            WHERE status = 'finalized'
        """)
        output_gst = float((cur.fetchone() or {}).get("output_gst") or 0.0)
        cur.execute("""
            SELECT COALESCE(SUM(COALESCE(cgst, 0) + COALESCE(sgst, 0) + COALESCE(igst, 0)), 0) AS input_itc
            FROM supplier_bills
        """)
        input_itc = float((cur.fetchone() or {}).get("input_itc") or 0.0)
        cur.close()

        net_gst = round(output_gst - input_itc, 2)
        if net_gst > 0:
            gst_position = f"Net GST Payable: ₹{net_gst:.2f}"
        elif net_gst < 0:
            gst_position = f"ITC Credit Available: ₹{abs(net_gst):.2f}"
        else:
            gst_position = "GST Neutral (₹0.00)"

        return {
            "status": "success",
            "timestamp": _now_store_tz().strftime("%Y-%m-%d %H:%M:%S"),
            "today_kpis": {
                "total_revenue": round(float(today_row["total_revenue"] or 0), 2),
                "total_bills": int(today_row["total_bills"] or 0),
                "avg_bill_size": round(float(today_row["avg_bill_size"] or 0), 2),
                "total_tax_collected": round(float(today_row["total_tax"] or 0), 2),
            },
            "payment_modes": [
                {
                    "mode": (r["payment_mode"] or "cash").upper(),
                    "count": int(r["count"] or 0),
                    "volume": round(float(r["volume"] or 0), 2),
                }
                for r in pmode_rows
            ],
            "top_categories": [
                {
                    "category": r["category"] or "General",
                    "revenue": round(float(r["revenue"] or 0), 2),
                    "units": round(float(r["units_sold"] or 0), 2),
                }
                for r in cat_rows
            ],
            "cash_drawer": {
                "status": drawer_status,
                "expected_cash": expected_cash,
            },
            "gst_position": gst_position,
            "gst_breakdown": {
                "output_gst": round(output_gst, 2),
                "input_itc": round(input_itc, 2),
                "net_liability": net_gst,
            },
            "low_stock_alerts_count": low_count,
            "low_stock_items": low_items,
            "recent_bills": [
                {
                    "bill_id": b["bill_id"],
                    "invoice_no": str(b["invoice_number"]) if b["invoice_number"] is not None else "-",
                    "status": b["status"] or "draft",
                    "customer": b["customer_name"] or "Walk-in",
                    "mode": (b["payment_mode"] or "pending").upper(),
                    "total": round(float(b["total"] or 0), 2),
                    "time": str(b["event_time"])[:16] if b["event_time"] else "-",
                }
                for b in recent_bills
            ],
        }
    finally:
        conn.close()


def render_dashboard_html(data: Optional[Dict[str, Any]] = None) -> str:
    """Render standalone, XSS-safe, offline-fast HTML5 executive operations dashboard."""
    if data is None:
        data = get_dashboard_summary()

    kpis = data["today_kpis"]
    drawer = data["cash_drawer"]
    bills = data["recent_bills"]
    categories = data["top_categories"]
    payment_modes = data["payment_modes"]
    low_items = data.get("low_stock_items", [])
    gst_info = data.get("gst_breakdown", {"output_gst": 0.0, "input_itc": 0.0, "net_liability": 0.0})

    total_rev_denom = max(float(kpis["total_revenue"]), 1.0)
    pm_total = max(sum(float(pm["volume"]) for pm in payment_modes), 1.0)
    pm_colors = {"UPI": "#3b82f6", "CASH": "#10b981", "CARD": "#8b5cf6", "KHATA": "#f59e0b"}

    pm_positive = [pm for pm in payment_modes if float(pm.get("volume", 0) or 0) > 0]
    pm_segment_html = "".join(
        f'<div title="{html.escape(pm["mode"])}: ₹{pm["volume"]:,.2f} ({pm["count"]} bills)" '
        f'style="flex:{max(0.02, float(pm["volume"]) / pm_total):.4f};background:{pm_colors.get(pm["mode"], "#64748b")};height:100%;"></div>'
        for pm in pm_positive
    ) if pm_positive else '<div style="width:100%;background:var(--surface-3);height:100%;"></div>'

    pm_legend_html = "".join(
        f'<div class="pm-pill">'
        f'<span class="pm-dot" style="background:{pm_colors.get(pm["mode"], "#64748b")};"></span>'
        f'<span class="pm-name">{html.escape(pm["mode"])}</span>'
        f'<span class="pm-val num">₹{pm["volume"]:,.2f}</span>'
        f'<span class="pm-cnt">{pm["count"]}</span>'
        f'</div>'
        for pm in payment_modes
    ) or '<p class="empty-msg">No finalized payments recorded today.</p>'

    cat_bars_html = "".join(
        f'<div class="bar-row">'
        f'<div class="bar-meta">'
        f'<span class="bar-label">{html.escape(str(c["category"]))}</span>'
        f'<span class="bar-val num">₹{c["revenue"]:,.2f} <span class="muted">({c["units"]:g} units)</span></span>'
        f'</div>'
        f'<div class="bar-track"><div class="bar-fill" style="width:{min(100.0, (float(c["revenue"]) / total_rev_denom) * 100):.2f}%;"></div></div>'
        f'</div>'
        for c in categories
    ) or '<p class="empty-msg">No category sales recorded today yet.</p>'

    low_items_html = "".join(
        f'<div class="alert-row">'
        f'<div class="alert-main">'
        f'<span class="alert-name">{html.escape(str(it["name"]))}</span>'
        f'<span class="sku-tag">{html.escape(str(it["sku_id"]))}</span>'
        f'</div>'
        f'<div class="alert-qty num">'
        f'<span class="badge {"badge-danger" if it["quantity"] <= 0 else "badge-warn"}">{it["quantity"]:g} / {it["reorder_level"]:g} {html.escape(str(it["unit"]))}</span>'
        f'</div>'
        f'</div>'
        for it in low_items
    ) or '<p class="empty-msg ok-msg">All active SKUs are above reorder level.</p>'

    bills_rows_html = "".join(
        f'<tr class="bill-row" data-status="{html.escape(str(b["status"]).lower())}" '
        f'data-search="{html.escape((str(b["bill_id"]) + " " + str(b["invoice_no"]) + " " + str(b["customer"]) + " " + str(b["mode"])).lower())}">'
        f'<td class="mono bill-id">{html.escape(str(b["bill_id"]))}</td>'
        f'<td class="muted mono">{html.escape(str(b["invoice_no"]))}</td>'
        f'<td>{html.escape(str(b["customer"]))}</td>'
        f'<td><span class="chip chip-mode">{html.escape(str(b["mode"]))}</span></td>'
        f'<td class="num strong">₹{b["total"]:,.2f}</td>'
        f'<td><span class="badge {"badge-ok" if b["status"] == "finalized" else ("badge-warn" if b["status"] == "draft" else "badge-danger")}">{html.escape(str(b["status"]).upper())}</span></td>'
        f'<td class="muted mono">{html.escape(str(b["time"]))}</td>'
        f'</tr>'
        for b in bills
    ) or '<tr><td colspan="7" class="empty-cell">No checkout transactions recorded yet.</td></tr>'

    drawer_exp = float(drawer.get("expected_cash", 0.0))
    drawer_is_open = drawer.get("status") == "open"
    drawer_display = f"₹{drawer_exp:,.2f}" if drawer_is_open else "CLOSED"
    drawer_status_esc = html.escape(str(drawer.get("status", "closed")).upper())
    low_stock_cls = "accent-danger" if data["low_stock_alerts_count"] > 0 else "accent-ok"
    gst_pos_esc = html.escape(str(data["gst_position"]))
    timestamp_esc = html.escape(str(data["timestamp"]))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>SuperMart AI Operations Command</title>
    <style>
        :root {{
            --bg: #0b1120;
            --surface: #111827;
            --surface-2: #172033;
            --surface-3: #223049;
            --border: rgba(148, 163, 184, 0.16);
            --text: #f1f5f9;
            --muted: #94a3b8;
            --primary: #38bdf8;
            --primary-contrast: #0b1120;
            --primary-soft: rgba(56, 189, 248, 0.14);
            --indigo: #818cf8;
            --ok: #34d399;
            --ok-soft: rgba(52, 211, 153, 0.15);
            --ok-border: rgba(52, 211, 153, 0.35);
            --warn: #fbbf24;
            --warn-soft: rgba(251, 191, 36, 0.16);
            --danger: #f87171;
            --danger-soft: rgba(248, 113, 113, 0.15);
            --shadow: 0 12px 32px rgba(2, 6, 23, 0.36);
        }}
        html[data-theme="light"] {{
            --bg: #f1f5f9;
            --surface: #ffffff;
            --surface-2: #f8fafc;
            --surface-3: #e2e8f0;
            --border: rgba(15, 23, 42, 0.12);
            --text: #0f172a;
            --muted: #475569;
            --primary: #0369a1;
            --primary-contrast: #ffffff;
            --primary-soft: rgba(3, 105, 161, 0.12);
            --indigo: #4f46e5;
            --ok: #065f46;
            --ok-soft: rgba(6, 95, 70, 0.10);
            --ok-border: rgba(6, 95, 70, 0.30);
            --warn: #92400e;
            --warn-soft: rgba(217, 119, 6, 0.14);
            --danger: #b91c1c;
            --danger-soft: rgba(220, 38, 38, 0.12);
            --shadow: 0 8px 24px rgba(15, 23, 42, 0.08);
        }}
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            background: var(--bg);
            color: var(--text);
            padding: 20px;
            min-height: 100vh;
            line-height: 1.45;
        }}
        .container {{ max-width: 1280px; margin: 0 auto; }}
        .num {{ font-variant-numeric: tabular-nums; }}
        .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12px; }}
        .muted {{ color: var(--muted); }}
        .strong {{ font-weight: 700; }}
        .header {{
            display: flex;
            flex-wrap: wrap;
            justify-content: space-between;
            align-items: center;
            gap: 14px;
            padding-bottom: 18px;
            margin-bottom: 22px;
            border-bottom: 1px solid var(--border);
        }}
        .brand h1 {{
            font-size: 22px;
            font-weight: 800;
            letter-spacing: -0.02em;
            color: var(--text);
        }}
        .brand h1 span {{ color: var(--primary); }}
        .subtitle {{ font-size: 13px; color: var(--muted); margin-top: 3px; }}
        .header-actions {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }}
        .live-tag {{
            background: var(--ok-soft);
            color: var(--ok);
            border: 1px solid var(--ok-border);
            padding: 5px 12px;
            border-radius: 999px;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.04em;
            display: inline-flex;
            align-items: center;
            gap: 7px;
        }}
        .live-dot {{ width: 7px; height: 7px; border-radius: 50%; background: var(--ok); }}
        .ctrl-btn {{
            background: var(--surface);
            color: var(--text);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 6px 12px;
            font-size: 12px;
            font-weight: 600;
            cursor: pointer;
            transition: border-color 0.15s ease, background 0.15s ease;
        }}
        .ctrl-btn:hover {{ border-color: var(--primary); }}
        .ctrl-btn.active {{ background: var(--primary); color: var(--primary-contrast); border-color: var(--primary); }}
        .grid-kpi {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
            gap: 14px;
            margin-bottom: 18px;
        }}
        .card {{
            background: var(--surface);
            border: 1px solid var(--border);
            border-radius: 14px;
            padding: 18px;
            box-shadow: var(--shadow);
            min-width: 0;
        }}
        .card-label {{
            font-size: 11px;
            color: var(--muted);
            text-transform: uppercase;
            letter-spacing: 0.06em;
            font-weight: 700;
            margin-bottom: 8px;
        }}
        .card-val {{ font-size: 26px; font-weight: 800; letter-spacing: -0.02em; }}
        .card-val.compact {{ font-size: 16px; line-height: 1.35; }}
        .card-sub {{ font-size: 12px; color: var(--muted); margin-top: 6px; }}
        .accent-primary {{ color: var(--primary); }}
        .accent-indigo {{ color: var(--indigo); }}
        .accent-ok {{ color: var(--ok); }}
        .accent-danger {{ color: var(--danger); }}
        .layout-main {{
            display: grid;
            grid-template-columns: minmax(0, 1.8fr) minmax(0, 1fr);
            gap: 16px;
            margin-bottom: 16px;
        }}
        .layout-main > * {{ min-width: 0; }}
        .panel-head {{
            display: flex;
            flex-wrap: wrap;
            justify-content: space-between;
            align-items: center;
            gap: 10px;
            margin-bottom: 14px;
        }}
        .panel-title {{ font-size: 15px; font-weight: 700; }}
        .toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
        .search-input {{
            background: var(--surface-2);
            color: var(--text);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 7px 11px;
            font-size: 12px;
            min-width: 230px;
            outline: none;
        }}
        .search-input:focus {{ border-color: var(--primary); }}
        .filter-row {{ display: flex; flex-wrap: wrap; gap: 5px; }}
        .filter-chip {{
            background: var(--surface-2);
            color: var(--muted);
            border: 1px solid var(--border);
            border-radius: 999px;
            padding: 4px 10px;
            font-size: 11px;
            font-weight: 600;
            cursor: pointer;
        }}
        .filter-chip.active {{ background: var(--primary); color: var(--primary-contrast); border-color: var(--primary); }}
        .table-wrap {{ width: 100%; max-width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }}
        table {{ width: 100%; border-collapse: collapse; text-align: left; min-width: 620px; }}
        th {{
            background: var(--surface-2);
            color: var(--muted);
            font-size: 11px;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            padding: 10px 12px;
            border-bottom: 1px solid var(--border);
        }}
        td {{ padding: 10px 12px; font-size: 13px; border-bottom: 1px solid var(--border); vertical-align: middle; }}
        tr.bill-row:hover {{ background: var(--surface-2); }}
        .bill-id {{ color: var(--primary); font-weight: 600; }}
        .chip {{ display: inline-block; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 700; }}
        .chip-mode {{
            background: var(--primary-soft);
            color: var(--primary);
        }}
        .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; white-space: nowrap; }}
        .badge-ok {{ background: var(--ok-soft); color: var(--ok); }}
        .badge-warn {{ background: var(--warn-soft); color: var(--warn); }}
        .badge-danger {{ background: var(--danger-soft); color: var(--danger); }}
        .stack-col {{ display: flex; flex-direction: column; gap: 16px; min-width: 0; }}
        .pm-bar {{ display: flex; width: 100%; height: 10px; border-radius: 999px; overflow: hidden; background: var(--surface-3); margin-bottom: 12px; }}
        .pm-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 8px; }}
        .pm-pill {{
            background: var(--surface-2);
            border: 1px solid var(--border);
            border-radius: 10px;
            padding: 8px 10px;
            display: flex;
            align-items: center;
            gap: 7px;
            font-size: 12px;
        }}
        .pm-dot {{ width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }}
        .pm-name {{ font-weight: 700; }}
        .pm-val {{ margin-left: auto; font-weight: 700; }}
        .pm-cnt {{ color: var(--muted); font-size: 11px; }}
        .bar-row {{ margin-bottom: 12px; }}
        .bar-row:last-child {{ margin-bottom: 0; }}
        .bar-meta {{ display: flex; justify-content: space-between; gap: 8px; font-size: 13px; margin-bottom: 5px; }}
        .bar-label {{ font-weight: 600; }}
        .bar-val {{ font-weight: 700; white-space: nowrap; }}
        .bar-track {{ background: var(--surface-3); border-radius: 999px; height: 8px; overflow: hidden; }}
        .bar-fill {{ background: linear-gradient(90deg, var(--primary), var(--indigo)); height: 100%; border-radius: 999px; }}
        .alert-row {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 10px;
            padding: 8px 0;
            border-bottom: 1px solid var(--border);
        }}
        .alert-row:last-child {{ border-bottom: none; }}
        .alert-main {{ display: flex; flex-direction: column; min-width: 0; }}
        .alert-name {{ font-size: 13px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
        .sku-tag {{ font-family: ui-monospace, monospace; font-size: 11px; color: var(--muted); }}
        .empty-msg, .empty-cell {{ color: var(--muted); font-size: 13px; padding: 12px 0; text-align: center; }}
        .ok-msg {{ color: var(--ok); font-weight: 600; }}
        .gst-row {{ display: flex; justify-content: space-between; font-size: 12px; margin-top: 6px; }}
        .footer-note {{ text-align: center; color: var(--muted); font-size: 11px; margin-top: 18px; }}
        @media (max-width: 960px) {{ .layout-main {{ grid-template-columns: 1fr; }} }}
        @media (max-width: 640px) {{
            body {{ padding: 12px; }}
            .toolbar, .search-input {{ width: 100%; min-width: 0; }}
        }}
    </style>
</head>
<body>
    <div class="container">
        <header class="header">
            <div class="brand">
                <h1>SuperMart AI Operations Command <span>•</span></h1>
                <p class="subtitle">Read-only live operations &amp; financial snapshot • Updated {timestamp_esc} IST</p>
            </div>
            <div class="header-actions">
                <button type="button" id="themeBtn" class="ctrl-btn" aria-label="Toggle light or dark theme">Light Mode</button>
                <button type="button" id="refreshBtn" class="ctrl-btn" aria-label="Refresh dashboard">Refresh</button>
                <div class="live-tag"><span class="live-dot"></span> LIVE SYSTEM</div>
            </div>
        </header>

        <section class="grid-kpi" aria-label="Key Performance Indicators">
            <div class="card">
                <div class="card-label">Today's Revenue</div>
                <div class="card-val accent-primary num">₹{kpis['total_revenue']:,.2f}</div>
                <div class="card-sub num">{kpis['total_bills']} finalized bill(s) • Tax ₹{kpis['total_tax_collected']:,.2f}</div>
            </div>
            <div class="card">
                <div class="card-label">Avg Bill Value</div>
                <div class="card-val accent-indigo num">₹{kpis['avg_bill_size']:,.2f}</div>
                <div class="card-sub">Per finalized ticket</div>
            </div>
            <div class="card">
                <div class="card-label">Cash Drawer Status</div>
                <div class="card-val {'accent-ok' if drawer_is_open else 'muted'} num">{drawer_display}</div>
                <div class="card-sub">Shift State: <strong>{drawer_status_esc}</strong></div>
            </div>
            <div class="card">
                <div class="card-label">Low Stock Alerts</div>
                <div class="card-val {low_stock_cls} num">{data['low_stock_alerts_count']}</div>
                <div class="card-sub">Notification-only · no auto-reorder</div>
            </div>
            <div class="card">
                <div class="card-label">Net GST Position</div>
                <div class="card-val compact">{gst_pos_esc}</div>
                <div class="gst-row"><span class="muted">Output GST</span><span class="num">₹{gst_info['output_gst']:,.2f}</span></div>
                <div class="gst-row"><span class="muted">Input ITC</span><span class="num">₹{gst_info['input_itc']:,.2f}</span></div>
            </div>
        </section>

        <div class="layout-main">
            <section class="card" aria-label="Recent Checkout Transactions">
                <div class="panel-head">
                    <h2 class="panel-title">Recent Checkout Transactions <span id="visibleCount" class="muted mono">({len(bills)})</span></h2>
                    <div class="toolbar">
                        <input type="search" id="txSearch" class="search-input" placeholder="Search bill ID, customer, mode..." aria-label="Search transactions">
                        <div class="filter-row" role="group" aria-label="Filter transactions by status">
                            <button type="button" class="filter-chip active" data-filter="all">All</button>
                            <button type="button" class="filter-chip" data-filter="finalized">Finalized</button>
                            <button type="button" class="filter-chip" data-filter="draft">Draft</button>
                            <button type="button" class="filter-chip" data-filter="voided">Voided</button>
                        </div>
                    </div>
                </div>
                <div class="table-wrap">
                    <table>
                        <thead>
                            <tr>
                                <th>Bill ID</th>
                                <th>Inv #</th>
                                <th>Customer</th>
                                <th>Mode</th>
                                <th>Total</th>
                                <th>Status</th>
                                <th>Timestamp</th>
                            </tr>
                        </thead>
                        <tbody id="txBody">
                            {bills_rows_html}
                        </tbody>
                    </table>
                </div>
                <p id="noMatches" class="empty-msg" style="display:none;">No transactions match the current search or filter.</p>
            </section>

            <div class="stack-col">
                <section class="card" aria-label="Payment Mode Split">
                    <div class="panel-head"><h2 class="panel-title">Today's Payment Mix</h2></div>
                    <div class="pm-bar" role="img" aria-label="Payment mode proportion bar">{pm_segment_html}</div>
                    <div class="pm-grid">{pm_legend_html}</div>
                </section>

                <section class="card" aria-label="Category Sales Velocity">
                    <div class="panel-head"><h2 class="panel-title">Category Sales Velocity</h2></div>
                    {cat_bars_html}
                </section>

                <section class="card" aria-label="Low Stock Watchlist">
                    <div class="panel-head"><h2 class="panel-title">Low Stock Watchlist</h2></div>
                    {low_items_html}
                </section>
            </div>
        </div>

        <p class="footer-note">SuperMart AI Ops Agent • Offline-first Telegram Mini App Dashboard • Free wa.me receipts &amp; notification-only reorder alerts</p>
    </div>

    <script>
        (function () {{
            const root = document.documentElement;
            const themeBtn = document.getElementById('themeBtn');
            let saved = null;
            try {{ saved = localStorage.getItem('supermart-dash-theme'); }} catch (_) {{}}
            const preferred = saved || (window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');
            function applyTheme(t) {{
                root.setAttribute('data-theme', t);
                themeBtn.textContent = t === 'light' ? 'Dark Mode' : 'Light Mode';
                try {{ localStorage.setItem('supermart-dash-theme', t); }} catch (_) {{}}
            }}
            applyTheme(preferred);
            themeBtn.addEventListener('click', () => applyTheme(root.getAttribute('data-theme') === 'light' ? 'dark' : 'light'));

            document.getElementById('refreshBtn').addEventListener('click', () => {{
                try {{
                    if (window.location.protocol === 'file:') {{
                        window.location.reload();
                        return;
                    }}
                    const url = new URL(window.location.href);
                    url.searchParams.set('refresh', '1');
                    window.location.href = url.toString();
                }} catch (_) {{
                    window.location.reload();
                }}
            }});

            const searchInput = document.getElementById('txSearch');
            const rows = Array.from(document.querySelectorAll('.bill-row'));
            const chips = Array.from(document.querySelectorAll('.filter-chip'));
            const countEl = document.getElementById('visibleCount');
            const noMatches = document.getElementById('noMatches');
            let statusFilter = 'all';

            function applyFilters() {{
                const q = (searchInput.value || '').trim().toLowerCase();
                let visible = 0;
                rows.forEach((row) => {{
                    const st = row.getAttribute('data-status') || '';
                    const hay = row.getAttribute('data-search') || '';
                    const okStatus = statusFilter === 'all' || st === statusFilter;
                    const okQuery = !q || hay.includes(q);
                    const show = okStatus && okQuery;
                    row.style.display = show ? '' : 'none';
                    if (show) visible += 1;
                }});
                countEl.textContent = '(' + visible + ')';
                noMatches.style.display = (rows.length > 0 && visible === 0) ? 'block' : 'none';
            }}

            searchInput.addEventListener('input', applyFilters);
            chips.forEach((chip) => {{
                chip.addEventListener('click', () => {{
                    statusFilter = chip.getAttribute('data-filter') || 'all';
                    chips.forEach((c) => c.classList.toggle('active', c === chip));
                    applyFilters();
                }});
            }});
        }})();
    </script>
</body>
</html>
"""


def export_dashboard_html(output_file: Optional[str] = None) -> Dict[str, Any]:
    """
    Generate an interactive, responsive HTML5 executive dashboard file atomically.
    Saved to generated_docs/dashboard.html by default.
    """
    requested_path = output_file or os.path.join("generated_docs", "dashboard.html")
    ok, out_path, err_msg = validate_safe_workspace_path(
        requested_path,
        default_dir="generated_docs",
        allowed_dirs=["generated_docs", "data"],
    )
    if not ok:
        return {"status": "error", "message": f"Unauthorized dashboard export path: {err_msg}"}

    data = get_dashboard_summary()
    html_content = render_dashboard_html(data)

    out_dir = os.path.dirname(out_path)
    os.makedirs(out_dir, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".dash_", suffix=".tmp", dir=out_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(html_content)
        os.replace(tmp_path, out_path)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise

    return {
        "status": "success",
        "message": f"Interactive Web Dashboard exported to {out_path}.",
        "file_path": out_path,
        "kpis": data["today_kpis"],
    }
