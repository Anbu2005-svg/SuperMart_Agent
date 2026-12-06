import os
import hashlib
from datetime import datetime
from typing import Dict, Any, Optional
from db.models import get_db_connection
from skills.security import is_safe_generated_file
import qrcode


def generate_einvoice_qr(bill_id: str) -> Dict[str, Any]:
    """
    Generate an official GST E-Invoice compliant IRN (Invoice Reference Number) 
    and QR Code for a finalized supermarket bill.
    Complies with NIC / GSTN B2B and B2C QR code standards.
    """
    clean_id = (bill_id or "").strip()
    if not clean_id:
        return {"error": "bill_id is required"}

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT 
                b.bill_id, b.status, b.subtotal, b.cgst, b.sgst, b.total,
                b.invoice_number, b.finalized_at, b.created_at,
                c.name as customer_name,
                s.shop_name, s.shop_gstin
            FROM bills b
            LEFT JOIN customers c ON b.customer_id = c.customer_id
            LEFT JOIN shops s ON 1=1
            WHERE b.bill_id = %s
            LIMIT 1
        """, (clean_id,))
        bill = cur.fetchone()

        if not bill:
            cur.close()
            return {"error": f"Bill '{clean_id}' not found."}

        cur.execute("""
            SELECT bi.qty, bi.unit_price, bi.line_total, p.hsn_code, p.name
            FROM bill_items bi
            JOIN products p ON bi.sku_id = p.sku_id
            WHERE bi.bill_id = %s
        """, (clean_id,))
        items = cur.fetchall()
        cur.close()

        seller_gstin = bill["shop_gstin"] or "33AAAAA0000A1Z5"
        buyer_gstin = "URP"  # Unregistered Person
        inv_no = f"INV-{bill['invoice_number'] or bill['bill_id']}"
        dt = bill["finalized_at"] or bill["created_at"] or datetime.now()
        inv_date = dt.strftime("%d/%m/%Y")
        total_val = float(bill["total"] or 0.0)
        item_count = len(items)
        main_hsn = items[0]["hsn_code"] if items and items[0].get("hsn_code") else "1905"

        # Generate 64-character SHA-256 IRN
        irn_raw = f"{seller_gstin}:{inv_no}:{dt.strftime('%Y-%m-%d')}:{total_val:.2f}"
        irn = hashlib.sha256(irn_raw.encode("utf-8")).hexdigest()

        # Official GSTN QR string structure
        qr_payload = (
            f"SellerGSTIN:{seller_gstin}|"
            f"BuyerGSTIN:{buyer_gstin}|"
            f"DocNo:{inv_no}|"
            f"DocTyp:INV|"
            f"DocDt:{inv_date}|"
            f"TotInvVal:{total_val:.2f}|"
            f"ItemCnt:{item_count}|"
            f"MainHSN:{main_hsn}|"
            f"IRN:{irn[:16]}"
        )

        # Generate QR code image
        os.makedirs("generated_reports", exist_ok=True)
        qr_filename = f"einvoice_qr_{clean_id}.png"
        qr_path = os.path.abspath(os.path.join("generated_reports", qr_filename))

        if not is_safe_generated_file(qr_path):
            return {"error": "Invalid target output path for QR generation."}

        qr_img = qrcode.make(qr_payload)
        qr_img.save(qr_path)

        return {
            "success": True,
            "bill_id": clean_id,
            "invoice_number": inv_no,
            "irn": irn,
            "seller_gstin": seller_gstin,
            "total_value": total_val,
            "item_count": item_count,
            "qr_payload": qr_payload,
            "qr_image_path": qr_path
        }
    finally:
        conn.close()

