import os
import time
from datetime import datetime, date, timedelta
from typing import Dict, Any, Optional
from db.models import get_db_connection, immediate_transaction
from skills.security import is_safe_generated_file


def _get_date_range(period: str) -> tuple[datetime, datetime]:
    """Calculate start and end datetime for a named period."""
    now = datetime.now()
    p = (period or "this_month").strip().lower()

    if p == "today":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = now
    elif p == "yesterday":
        y = now - timedelta(days=1)
        start = y.replace(hour=0, minute=0, second=0, microsecond=0)
        end = y.replace(hour=23, minute=59, second=59, microsecond=999999)
    elif p in ("this_week", "week"):
        start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        end = now
    elif p in ("last_month", "prev_month"):
        first_this_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        last_day_prev = first_this_month - timedelta(days=1)
        start = last_day_prev.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end = last_day_prev.replace(hour=23, minute=59, second=59, microsecond=999999)
    elif p in ("all", "lifetime"):
        start = datetime(2020, 1, 1)
        end = now
    else:  # 'this_month' default
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end = now

    return start, end


def get_pnl_summary(period: str = "this_month") -> Dict[str, Any]:
    """
    Generate a complete Profit and Loss (P&L) summary for a supermarket operating period.
    Calculates:
      - Gross Sales Revenue (finalized bills)
      - Output GST
      - Net Sales Revenue (excluding GST)
      - Cost of Goods Sold (COGS)
      - Gross Profit & Gross Margin %
      - Operating & Petty Cash Expenses
      - Net Profit & Net Margin %
    """
    start_dt, end_dt = _get_date_range(period)
    conn = get_db_connection()
    try:
        cur = conn.cursor()

        # 1. Fetch finalized bills within window
        cur.execute("""
            SELECT 
                COUNT(*) as bill_count,
                COALESCE(SUM(total), 0.0) as gross_revenue,
                COALESCE(SUM(subtotal), 0.0) as net_subtotal,
                COALESCE(SUM(cgst), 0.0) as total_cgst,
                COALESCE(SUM(sgst), 0.0) as total_sgst
            FROM bills
            WHERE status = 'finalized'
              AND finalized_at >= %s AND finalized_at <= %s
        """, (start_dt, end_dt))
        sales_row = cur.fetchone() or {}

        gross_revenue = float(sales_row.get("gross_revenue") or 0.0)
        net_subtotal = float(sales_row.get("net_subtotal") or 0.0)
        total_cgst = float(sales_row.get("total_cgst") or 0.0)
        total_sgst = float(sales_row.get("total_sgst") or 0.0)
        total_gst = round(total_cgst + total_sgst, 2)
        bill_count = int(sales_row.get("bill_count") or 0)

        # 2. Cost of Goods Sold (COGS)
        # Sum of (bill_items.qty * products.cost_price)
        cur.execute("""
            SELECT COALESCE(SUM(bi.qty * p.cost_price), 0.0) as cogs
            FROM bill_items bi
            JOIN bills b ON bi.bill_id = b.bill_id
            JOIN products p ON bi.sku_id = p.sku_id
            WHERE b.status = 'finalized'
              AND b.finalized_at >= %s AND b.finalized_at <= %s
        """, (start_dt, end_dt))
        cogs_row = cur.fetchone() or {}
        cogs = round(float(cogs_row.get("cogs") or 0.0), 2)

        # Gross Profit = Net Revenue (excluding GST) - COGS
        gross_profit = round(net_subtotal - cogs, 2)
        gross_margin_pct = round((gross_profit / net_subtotal * 100.0), 2) if net_subtotal > 0 else 0.0

        # 3. Operating & Petty Cash Expenses
        cur.execute("""
            SELECT 
                COALESCE(SUM(amount), 0.0) as total_petty_cash,
                COUNT(*) as expense_count
            FROM petty_cash_expenses
            WHERE created_at >= %s AND created_at <= %s
              AND expense_type IN ('expense', 'owner_withdrawal')
        """, (start_dt, end_dt))
        exp_row = cur.fetchone() or {}
        operating_expenses = round(float(exp_row.get("total_petty_cash") or 0.0), 2)
        expense_count = int(exp_row.get("expense_count") or 0)

        # Net Profit = Gross Profit - Operating Expenses
        net_profit = round(gross_profit - operating_expenses, 2)
        net_margin_pct = round((net_profit / net_subtotal * 100.0), 2) if net_subtotal > 0 else 0.0

        # 4. Top expense categories
        cur.execute("""
            SELECT category, COALESCE(SUM(amount), 0.0) as cat_total
            FROM petty_cash_expenses
            WHERE created_at >= %s AND created_at <= %s
              AND expense_type IN ('expense', 'owner_withdrawal')
            GROUP BY category
            ORDER BY cat_total DESC
            LIMIT 5
        """, (start_dt, end_dt))
        top_expenses = [
            {"category": row["category"], "amount": round(float(row["cat_total"]), 2)}
            for row in cur.fetchall()
        ]

        cur.close()

        return {
            "period": period,
            "start_date": start_dt.strftime("%Y-%m-%d %H:%M"),
            "end_date": end_dt.strftime("%Y-%m-%d %H:%M"),
            "bill_count": bill_count,
            "gross_revenue": round(gross_revenue, 2),
            "gst_collected": total_gst,
            "net_revenue": round(net_subtotal, 2),
            "cost_of_goods_sold": cogs,
            "gross_profit": gross_profit,
            "gross_margin_pct": gross_margin_pct,
            "operating_expenses": operating_expenses,
            "expense_count": expense_count,
            "net_profit": net_profit,
            "net_margin_pct": net_margin_pct,
            "top_expense_categories": top_expenses,
            "is_profitable": net_profit >= 0
        }
    finally:
        conn.close()


def export_pnl_pdf(period: str = "this_month") -> Dict[str, Any]:
    """
    Generate and export a clean, executive PDF Profit and Loss report.
    Returns dictionary with pdf_path and summary metrics.
    """
    summary = get_pnl_summary(period)
    os.makedirs("generated_reports", exist_ok=True)
    pdf_filename = f"pnl_statement_{period}_{int(time.time())}.pdf"
    pdf_path = os.path.abspath(os.path.join("generated_reports", pdf_filename))

    if not is_safe_generated_file(pdf_path):
        return {"error": "Invalid target output path for P&L export."}

    from reportlab.lib.pagesizes import letter
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=letter,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PNLTitle",
        parent=styles["Heading1"],
        fontSize=20,
        leading=24,
        textColor=colors.HexColor("#1e293b"),
        alignment=1
    )
    subtitle_style = ParagraphStyle(
        "PNLSubtitle",
        parent=styles["Normal"],
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#64748b"),
        alignment=1
    )
    cell_style = ParagraphStyle("Cell", parent=styles["Normal"], fontSize=9, leading=12)
    bold_cell = ParagraphStyle("BoldCell", parent=styles["Normal"], fontSize=9, leading=12, fontName="Helvetica-Bold")
    header_cell = ParagraphStyle("HeaderCell", parent=styles["Normal"], fontSize=9, leading=12, fontName="Helvetica-Bold", textColor=colors.white)

    story = []

    # Header
    story.append(Paragraph("SUPERMART AI OPS — PROFIT & LOSS STATEMENT", title_style))
    story.append(Spacer(1, 4))
    story.append(Paragraph(f"Period: {summary['period'].upper()} ({summary['start_date']} to {summary['end_date']})", subtitle_style))
    story.append(Spacer(1, 14))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#3b82f6"), spaceAfter=14))

    # Financial Data Table
    table_data = [
        [Paragraph("P&L Metric / Line Item", header_cell), Paragraph("Amount (INR)", header_cell), Paragraph("% of Net Sales", header_cell)],
        [Paragraph("Gross Sales Revenue", bold_cell), Paragraph(f"Rs. {summary['gross_revenue']:,.2f}", cell_style), Paragraph("-", cell_style)],
        [Paragraph("Less: Output GST Collected", cell_style), Paragraph(f"Rs. {summary['gst_collected']:,.2f}", cell_style), Paragraph("-", cell_style)],
        [Paragraph("<b>Net Sales Revenue</b>", bold_cell), Paragraph(f"<b>Rs. {summary['net_revenue']:,.2f}</b>", bold_cell), Paragraph("100.0%", bold_cell)],
        [Paragraph("Less: Cost of Goods Sold (COGS)", cell_style), Paragraph(f"Rs. {summary['cost_of_goods_sold']:,.2f}", cell_style), Paragraph(f"{(summary['cost_of_goods_sold']/summary['net_revenue']*100 if summary['net_revenue']>0 else 0):.1f}%", cell_style)],
        [Paragraph("<b>Gross Profit</b>", bold_cell), Paragraph(f"<b>Rs. {summary['gross_profit']:,.2f}</b>", bold_cell), Paragraph(f"<b>{summary['gross_margin_pct']:.1f}%</b>", bold_cell)],
        [Paragraph("Less: Operational & Petty Cash Expenses", cell_style), Paragraph(f"Rs. {summary['operating_expenses']:,.2f}", cell_style), Paragraph(f"{(summary['operating_expenses']/summary['net_revenue']*100 if summary['net_revenue']>0 else 0):.1f}%", cell_style)],
        [Paragraph("<b>Net Operating Profit</b>", bold_cell), Paragraph(f"<b>Rs. {summary['net_profit']:,.2f}</b>", bold_cell), Paragraph(f"<b>{summary['net_margin_pct']:.1f}%</b>", bold_cell)],
    ]

    profit_color = colors.HexColor("#10b981") if summary["is_profitable"] else colors.HexColor("#ef4444")

    t = Table(table_data, colWidths=[240, 160, 140])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
        ("BACKGROUND", (0, 3), (-1, 3), colors.HexColor("#f8fafc")),
        ("BACKGROUND", (0, 5), (-1, 5), colors.HexColor("#eff6ff")),
        ("BACKGROUND", (0, 7), (-1, 7), colors.HexColor("#f0fdf4") if summary["is_profitable"] else colors.HexColor("#fef2f2")),
        ("TEXTCOLOR", (0, 7), (-1, 7), profit_color),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(t)
    story.append(Spacer(1, 16))

    # Expense breakdown if any
    if summary["top_expense_categories"]:
        story.append(Paragraph("<b>Top Operating Expense Categories:</b>", bold_cell))
        story.append(Spacer(1, 6))
        exp_table_data = [[Paragraph("Category", header_cell), Paragraph("Amount (INR)", header_cell)]]
        for ec in summary["top_expense_categories"]:
            exp_table_data.append([
                Paragraph(ec["category"].replace("_", " ").title(), cell_style),
                Paragraph(f"Rs. {ec['amount']:,.2f}", cell_style)
            ])
        exp_t = Table(exp_table_data, colWidths=[280, 260])
        exp_t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#475569")),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(exp_t)
        story.append(Spacer(1, 16))

    story.append(Paragraph(f"<i>Report generated automatically on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} by SuperMart AI Ops Agent</i>", subtitle_style))

    doc.build(story)
    return {
        "success": True,
        "pdf_path": pdf_path,
        "filename": pdf_filename,
        "summary": summary
    }

