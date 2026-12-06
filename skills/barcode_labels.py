import os
import time
from typing import Dict, Any, List, Union
from db.models import get_db_connection
from skills.security import is_safe_generated_file
from skills.billing import _resolve_sku


def generate_barcode_labels_pdf(
    items: Union[str, List[Dict[str, Any]]],
    copies_per_item: int = 4,
    shop_title: str = "SUPERMART"
) -> Dict[str, Any]:
    """
    Generate a printable PDF sheet of barcode labels/stickers for shelf display or packaging.
    items: list of product names/SKUs, or a single comma-separated string (e.g. 'Atta, Salt, Sugar')
           or list of dicts [{'query': 'Atta', 'copies': 6}]
    """
    os.makedirs("generated_reports", exist_ok=True)
    pdf_filename = f"barcode_labels_{int(time.time())}.pdf"
    pdf_path = os.path.abspath(os.path.join("generated_reports", pdf_filename))

    if not is_safe_generated_file(pdf_path):
        return {"error": "Invalid target output path for barcode labels."}

    # Normalize items input
    item_requests: List[Dict[str, Any]] = []
    if isinstance(items, str):
        parts = [p.strip() for p in items.split(",") if p.strip()]
        for p in parts:
            item_requests.append({"query": p, "copies": max(1, int(copies_per_item))})
    elif isinstance(items, list):
        for item in items:
            if isinstance(item, str):
                item_requests.append({"query": item.strip(), "copies": max(1, int(copies_per_item))})
            elif isinstance(item, dict):
                q = item.get("sku_id") or item.get("name") or item.get("query", "")
                c = int(item.get("copies", copies_per_item))
                item_requests.append({"query": q, "copies": max(1, c)})

    if not item_requests:
        return {"error": "No items provided for barcode label generation."}

    # Fetch product records from DB
    conn = get_db_connection()
    resolved_items = []
    try:
        cur = conn.cursor()
        for req in item_requests:
            sku_match = _resolve_sku(cur, req["query"])
            prod_row = sku_match.get("product")
            if not prod_row and sku_match.get("matches"):
                prod_row = sku_match["matches"][0]
            if not prod_row:
                continue
            sku_id = prod_row["sku_id"]
            cur.execute("""
                SELECT sku_id, name, mrp, barcode, unit
                FROM products
                WHERE sku_id = %s
            """, (sku_id,))
            p = cur.fetchone()
            if p:
                code_value = p["barcode"] if p.get("barcode") else p["sku_id"]
                resolved_items.append({
                    "sku_id": p["sku_id"],
                    "name": p["name"],
                    "mrp": float(p["mrp"] or 0.0),
                    "code_value": code_value,
                    "unit": p["unit"],
                    "copies": req["copies"]
                })
        cur.close()
    finally:
        conn.close()

    if not resolved_items:
        return {"error": "None of the specified items could be resolved in the database."}

    # Build PDF using ReportLab
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.graphics.barcode import createBarcodeDrawing

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=A4,
        leftMargin=20,
        rightMargin=20,
        topMargin=20,
        bottomMargin=20
    )

    styles = getSampleStyleSheet()
    shop_style = ParagraphStyle("Shop", parent=styles["Normal"], fontSize=7, leading=8, alignment=1, fontName="Helvetica-Bold", textColor=colors.HexColor("#334155"))
    name_style = ParagraphStyle("Name", parent=styles["Normal"], fontSize=8, leading=10, alignment=1, fontName="Helvetica-Bold")
    price_style = ParagraphStyle("Price", parent=styles["Normal"], fontSize=10, leading=12, alignment=1, fontName="Helvetica-Bold", textColor=colors.HexColor("#0f172a"))
    code_text_style = ParagraphStyle("CodeText", parent=styles["Normal"], fontSize=6, leading=7, alignment=1, textColor=colors.HexColor("#64748b"))

    # Flatten labels according to copies
    all_label_cells = []
    for it in resolved_items:
        for _ in range(it["copies"]):
            # Generate barcode drawing
            clean_code = it["code_value"].replace(" ", "").upper()[:20]
            try:
                drawing = createBarcodeDrawing(
                    "Code128",
                    value=clean_code,
                    width=130,
                    height=28,
                    humanReadable=False
                )
            except Exception:
                drawing = Paragraph(f"[{clean_code}]", code_text_style)

            # Assemble single label contents
            label_flowables = [
                Paragraph(shop_title.upper(), shop_style),
                Spacer(1, 2),
                Paragraph(it["name"][:30], name_style),
                Spacer(1, 2),
                drawing,
                Spacer(1, 1),
                Paragraph(clean_code, code_text_style),
                Spacer(1, 2),
                Paragraph(f"MRP: Rs. {it['mrp']:.2f}", price_style)
            ]
            all_label_cells.append(label_flowables)

    # Organize into a 3-column table
    cols = 3
    table_rows = []
    current_row = []
    for cell in all_label_cells:
        current_row.append(cell)
        if len(current_row) == cols:
            table_rows.append(current_row)
            current_row = []
    if current_row:
        while len(current_row) < cols:
            current_row.append("")
        table_rows.append(current_row)

    col_width = (A4[0] - 40) / cols
    row_height = 95

    t = Table(table_rows, colWidths=[col_width] * cols, rowHeights=[row_height] * len(table_rows))
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))

    doc.build([t])

    return {
        "success": True,
        "pdf_path": pdf_path,
        "filename": pdf_filename,
        "total_labels": len(all_label_cells),
        "products_included": len(resolved_items),
        "columns": cols,
        "rows": len(table_rows)
    }
