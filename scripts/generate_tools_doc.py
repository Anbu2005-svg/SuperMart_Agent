"""
Auto-generate comprehensive Markdown reference for all 137 SuperMart Agent Tools.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
import agent.harness as harness

def categorize_tool(name: str) -> str:
    if name in (
        "get_stock", "receive_stock", "add_product", "archive_product", "update_gst_slab",
        "populate_default_inventory", "list_low_stock", "list_all_products", "search_products",
        "clarify_product_match", "expiring_stock", "detect_dead_stock", "record_stock_wastage",
        "get_wastage_summary", "list_wastage_records", "reconcile_physical_stock",
        "parse_invoice_image", "intake_invoice_stock", "check_low_stock_reorder_alerts",
        "list_recent_reorder_notifications"
    ):
        return "📦 Inventory & Stock Management"
    elif name in (
        "start_bill", "add_item_to_bill", "quick_create_bill", "remove_item_from_bill",
        "finalize_bill", "void_bill", "search_bills", "get_bill_details", "process_return",
        "list_returns", "generate_upi_qr", "verify_upi_payment", "generate_invoice_pdf",
        "generate_whatsapp_bill_link", "generate_einvoice_qr"
    ):
        return "🧾 Billing, POS & Returns"
    elif name in (
        "get_khata_balance", "add_khata_credit", "record_khata_payment",
        "draft_payment_reminder", "create_installment_plan", "record_installment_payment",
        "list_customer_installments", "format_payment_receipt_notification",
        "send_khata_payment_receipt", "get_khata_aging_summary"
    ):
        return "💳 Khata (Customer Credit) & Settlements"
    elif name in (
        "open_cash_drawer", "record_petty_cash", "get_cash_drawer_status",
        "close_cash_drawer", "list_drawer_sessions"
    ):
        return "💵 Cash Drawer & Petty Cash Operations"
    elif name in (
        "get_daily_summary", "get_sales_trends", "download_sales_report_csv",
        "business_health_score", "daily_profit_dashboard", "customer_purchase_history",
        "customer_smart_suggestions", "category_sales_heatmap", "compute_abc_classification",
        "recommend_cross_sells", "get_top_market_baskets", "generate_end_of_day_report",
        "get_pnl_summary", "export_pnl_pdf", "get_customer_rfm_analysis",
        "get_seasonal_demand_insights", "get_upcoming_festival_projections",
        "detect_sales_anomalies", "get_dashboard_summary", "export_dashboard_html"
    ):
        return "📈 Analytics, P&L & Dashboards"
    elif name in (
        "export_gstr1_b2b_csv", "export_gstr1_b2cs_csv", "export_hsn_summary_csv",
        "export_gstr1_json", "get_gst_itc_summary"
    ):
        return "🏛️ GST Compliance & Tax Filing"
    elif name in (
        "register_supplier", "list_suppliers", "record_supplier_bill",
        "record_supplier_payment", "get_supplier_statement", "get_pending_payables",
        "create_purchase_order", "list_purchase_orders", "finalize_purchase_order",
        "export_purchase_order_pdf"
    ):
        return "🏭 Supplier & Purchase Orders"
    elif name in (
        "check_catalog_profit_margins", "validate_item_margin", "bulk_update_prices",
        "track_cost_inflation", "get_price_history"
    ):
        return "💰 Pricing & Margin Protection"
    elif name in (
        "get_daily_checklist", "update_checklist_task", "generate_barcode_labels_pdf",
        "scan_barcode_image", "lookup_barcode", "export_html_catalog"
    ):
        return "🛒 Daily Store Operations & Barcodes"
    elif name in (
        "assign_user_role", "get_user_role", "list_staff_roles",
        "log_staff_action", "get_staff_activity_summary", "get_audit_trail",
        "set_preference", "get_preference", "get_all_preferences"
    ):
        return "🛡️ Security, Staff Roles & System"
    else:
        return "⚙️ Automation & General Tools"

def generate_docs():
    tools = harness.TOOLS_SCHEMA
    by_category = {}
    for t in tools:
        fn = t["function"]
        cat = categorize_tool(fn["name"])
        by_category.setdefault(cat, []).append(fn)

    os.makedirs("docs", exist_ok=True)
    out_file = os.path.join("docs", "TOOLS_REFERENCE.md")

    lines = [
        "# 🛠️ SuperMart AI Ops Agent — Complete Tools Reference",
        "",
        f"> **Total Registered AI Agent Tools:** `{len(tools)} Tools` across `{len(by_category)} Categories`",
        "> Auto-generated from `agent/harness.py` schemas.",
        "",
        "## 📑 Table of Contents",
        ""
    ]

    for cat in sorted(by_category.keys()):
        anchor = cat.lower().replace(" ", "-").replace("📦-", "").replace("🧾-", "").replace("💳-", "").replace("💵-", "").replace("📈-", "").replace("🏛️-", "").replace("🏭-", "").replace("💰-", "").replace("🛒-", "").replace("🛡️-", "").replace("⚙️-", "")
        lines.append(f"- [{cat}](#{anchor}) (`{len(by_category[cat])}` tools)")
    lines.append("")

    for cat, fn_list in sorted(by_category.items()):
        anchor = cat.lower().replace(" ", "-").replace("📦-", "").replace("🧾-", "").replace("💳-", "").replace("💵-", "").replace("📈-", "").replace("🏛️-", "").replace("🏭-", "").replace("💰-", "").replace("🛒-", "").replace("🛡️-", "").replace("⚙️-", "")
        lines.append(f"## {cat}")
        lines.append("")
        for fn in sorted(fn_list, key=lambda x: x["name"]):
            name = fn["name"]
            desc = fn.get("description", "No description provided.")
            params = fn.get("parameters", {}).get("properties", {})
            required = set(fn.get("parameters", {}).get("required", []))

            lines.append(f"### `{name}`")
            lines.append(f"{desc}")
            lines.append("")
            if params:
                lines.append("| Parameter | Type | Required | Description |")
                lines.append("|---|---|---|---|")
                for p_name, p_info in params.items():
                    req_badge = "**Yes**" if p_name in required else "No"
                    p_type = p_info.get("type", "any")
                    p_desc = p_info.get("description", "-")
                    lines.append(f"| `{p_name}` | `{p_type}` | {req_badge} | {p_desc} |")
                lines.append("")
            else:
                lines.append("_Takes no arguments._\n")
        lines.append("---")
        lines.append("")

    with open(out_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"✅ Generated docs for {len(tools)} tools in {out_file}")

if __name__ == "__main__":
    generate_docs()
