import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from db.models import get_db_connection, immediate_transaction
from skills.audit import _log_event
from skills.billing import _resolve_sku

logger = logging.getLogger(__name__)

VALID_REASONS = {"expired", "damaged", "stolen", "sampling", "spillage", "other"}


def record_stock_wastage(
    sku_or_name: str,
    qty: float,
    reason: str,
    recorded_by: str = "staff",
    notes: str = ""
) -> Dict[str, Any]:
    """
    Record inventory shrinkage, damage, or expiry.
    Decrements product inventory (and batch if applicable), calculates financial loss,
    and records an immutable audit log.
    
    reasons: 'expired', 'damaged', 'stolen', 'sampling', 'spillage', 'other'
    """
    clean_reason = (reason or "").strip().lower()
    if clean_reason not in VALID_REASONS:
        return {
            "error": f"Invalid reason '{reason}'. Allowed reasons: {', '.join(sorted(VALID_REASONS))}"
        }

    try:
        qty = float(qty)
        if qty <= 0:
            return {"error": "Quantity must be greater than zero"}
    except (ValueError, TypeError):
        return {"error": "Invalid quantity value"}

    conn = get_db_connection()
    try:
        with immediate_transaction(conn):
            cur = conn.cursor()
            sku_match = _resolve_sku(cur, sku_or_name)
            prod_row = sku_match.get("product")
            if not prod_row and sku_match.get("matches"):
                prod_row = sku_match["matches"][0]
            if not prod_row:
                cur.close()
                return {"error": f"Product '{sku_or_name}' not found in catalog."}
            sku_id = prod_row["sku_id"]

            # Fetch product details with row lock
            cur.execute("""
                SELECT sku_id, name, quantity, cost_price, mrp, unit
                FROM products
                WHERE sku_id = %s
                FOR UPDATE
            """, (sku_id,))
            prod = cur.fetchone()
            if not prod:
                cur.close()
                return {"error": f"Product '{sku_id}' not found."}

            current_qty = float(prod["quantity"])
            cost_price = float(prod["cost_price"])
            prod_name = prod["name"]
            unit = prod["unit"]

            if current_qty < qty:
                logger.warning(f"Recording wastage {qty} exceeding current stock {current_qty} for {prod_name}")

            new_qty = max(0.0, round(current_qty - qty, 3))
            cost_loss = round(qty * cost_price, 2)

            # Update product stock
            cur.execute("""
                UPDATE products
                SET quantity = %s, updated_at = CURRENT_TIMESTAMP
                WHERE sku_id = %s
            """, (new_qty, sku_id))

            # Deduct from earliest expiring batch if batch records exist (FEFO)
            cur.execute("""
                SELECT batch_id, qty_remaining
                FROM stock_batches
                WHERE sku_id = %s AND qty_remaining > 0
                ORDER BY expiry_date ASC NULLS LAST, received_at ASC
                FOR UPDATE
            """, (sku_id,))
            batches = cur.fetchall()
            remaining_to_deduct = qty
            for b in batches:
                if remaining_to_deduct <= 0:
                    break
                b_qty = float(b["qty_remaining"])
                deduct_b = min(b_qty, remaining_to_deduct)
                cur.execute("""
                    UPDATE stock_batches
                    SET qty_remaining = qty_remaining - %s
                    WHERE batch_id = %s
                """, (deduct_b, b["batch_id"]))
                remaining_to_deduct -= deduct_b

            # Insert wastage entry
            cur.execute("""
                INSERT INTO stock_wastage (
                    sku_id, product_name, qty, cost_loss, reason, recorded_by, notes
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id, created_at
            """, (sku_id, prod_name, qty, cost_loss, clean_reason, str(recorded_by), notes.strip()))
            wastage_row = cur.fetchone()

            # Audit event
            _log_event(
                conn,
                event_type="STOCK_WASTAGE",
                entity_type="PRODUCT",
                entity_id=sku_id,
                details=f"Wastage recorded: {qty} {unit} of {prod_name}. Reason: {clean_reason}. Loss: Rs.{cost_loss}. Notes: {notes}",
                old_value=current_qty,
                new_value=new_qty
            )
            cur.close()

            return {
                "success": True,
                "wastage_id": wastage_row["id"],
                "sku_id": sku_id,
                "product_name": prod_name,
                "qty_wasted": qty,
                "unit": unit,
                "previous_stock": current_qty,
                "new_stock": new_qty,
                "cost_loss": cost_loss,
                "reason": clean_reason,
                "recorded_by": recorded_by,
                "created_at": wastage_row["created_at"].strftime("%Y-%m-%d %H:%M:%S")
            }
    finally:
        conn.close()


def get_wastage_summary(days: int = 30) -> Dict[str, Any]:
    """
    Get aggregated shrinkage and wastage analytics over the specified number of days.
    """
    since_dt = datetime.now() - timedelta(days=max(1, int(days)))
    conn = get_db_connection()
    try:
        cur = conn.cursor()

        # Overall totals
        cur.execute("""
            SELECT 
                COUNT(*) as total_records,
                COALESCE(SUM(qty), 0.0) as total_units_lost,
                COALESCE(SUM(cost_loss), 0.0) as total_financial_loss
            FROM stock_wastage
            WHERE created_at >= %s
        """, (since_dt,))
        tot = cur.fetchone() or {}

        # Breakdown by reason
        cur.execute("""
            SELECT 
                reason,
                COUNT(*) as count,
                COALESCE(SUM(qty), 0.0) as units_lost,
                COALESCE(SUM(cost_loss), 0.0) as total_loss
            FROM stock_wastage
            WHERE created_at >= %s
            GROUP BY reason
            ORDER BY total_loss DESC
        """, (since_dt,))
        by_reason = [
            {
                "reason": r["reason"],
                "count": int(r["count"]),
                "units_lost": round(float(r["units_lost"]), 2),
                "financial_loss": round(float(r["total_loss"]), 2)
            }
            for r in cur.fetchall()
        ]

        # Top 5 most wasted products
        cur.execute("""
            SELECT 
                product_name,
                COALESCE(SUM(qty), 0.0) as units,
                COALESCE(SUM(cost_loss), 0.0) as loss
            FROM stock_wastage
            WHERE created_at >= %s
            GROUP BY product_name
            ORDER BY loss DESC
            LIMIT 5
        """, (since_dt,))
        top_products = [
            {
                "product": r["product_name"],
                "units_lost": round(float(r["units"]), 2),
                "financial_loss": round(float(r["loss"]), 2)
            }
            for r in cur.fetchall()
        ]

        cur.close()
        return {
            "period_days": days,
            "since": since_dt.strftime("%Y-%m-%d"),
            "total_records": int(tot.get("total_records") or 0),
            "total_units_lost": round(float(tot.get("total_units_lost") or 0.0), 2),
            "total_financial_loss": round(float(tot.get("total_financial_loss") or 0.0), 2),
            "by_reason": by_reason,
            "top_wasted_products": top_products
        }
    finally:
        conn.close()


def list_wastage_records(limit: int = 20) -> Dict[str, Any]:
    """List recent stock wastage records."""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT id, sku_id, product_name, qty, cost_loss, reason, recorded_by, notes, created_at
            FROM stock_wastage
            ORDER BY created_at DESC
            LIMIT %s
        """, (max(1, min(limit, 100)),))
        records = [
            {
                "id": r["id"],
                "sku_id": r["sku_id"],
                "product_name": r["product_name"],
                "qty": float(r["qty"]),
                "cost_loss": float(r["cost_loss"]),
                "reason": r["reason"],
                "recorded_by": r["recorded_by"],
                "notes": r["notes"] or "",
                "created_at": r["created_at"].strftime("%Y-%m-%d %H:%M")
            }
            for r in cur.fetchall()
        ]
        cur.close()
        return {"count": len(records), "records": records}
    finally:
        conn.close()
