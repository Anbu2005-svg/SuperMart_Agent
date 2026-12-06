import logging
from typing import Dict, Any, List, Union
from db.models import get_db_connection, immediate_transaction
from skills.audit import _log_event
from skills.billing import _resolve_sku

logger = logging.getLogger(__name__)


def bulk_update_prices(
    updates: Union[str, List[Dict[str, Any]]],
    source: str = "bulk_update",
    updated_by: str = "owner"
) -> Dict[str, Any]:
    """
    Mass update MRP and/or Cost Price across multiple products in one atomic transaction.
    Records historical changes in price_history table and audit_log.
    
    updates: List of dicts: [{'query': 'Atta', 'new_mrp': 275.0, 'new_cost_price': 235.0}, ...]
             or formatted string with one product per line: 'Atta: MRP 275, Cost 235'
    """
    parsed_updates: List[Dict[str, Any]] = []

    if isinstance(updates, str):
        # Parse multiline string
        lines = [line.strip() for line in updates.strip().split("\n") if line.strip()]
        for line in lines:
            # Pattern: Name: MRP 250, Cost 210
            import re
            m = re.match(r"^([^:]+):\s*(?:mrp\s*[:=]?\s*([0-9\.]+))?\s*(?:,?\s*cost\s*[:=]?\s*([0-9\.]+))?", line, re.I)
            if m:
                p_name = m.group(1).strip()
                mrp_val = float(m.group(2)) if m.group(2) else None
                cost_val = float(m.group(3)) if m.group(3) else None
                parsed_updates.append({"query": p_name, "new_mrp": mrp_val, "new_cost_price": cost_val})
            else:
                # Simple comma-separated: Name, MRP, Cost
                parts = [p.strip() for p in line.split(",") if p.strip()]
                if len(parts) >= 2:
                    try:
                        p_name = parts[0]
                        mrp_val = float(parts[1])
                        cost_val = float(parts[2]) if len(parts) > 2 else None
                        parsed_updates.append({"query": p_name, "new_mrp": mrp_val, "new_cost_price": cost_val})
                    except ValueError:
                        continue
    elif isinstance(updates, list):
        for u in updates:
            if isinstance(u, dict):
                q = u.get("query") or u.get("name") or u.get("sku_id")
                if q:
                    parsed_updates.append({
                        "query": str(q),
                        "new_mrp": float(u["new_mrp"]) if "new_mrp" in u and u["new_mrp"] is not None else None,
                        "new_cost_price": float(u["new_cost_price"]) if "new_cost_price" in u and u["new_cost_price"] is not None else None
                    })

    if not parsed_updates:
        return {"error": "No valid price updates provided. Format: [{'query': 'Atta', 'new_mrp': 280, 'new_cost_price': 240}]"}

    conn = get_db_connection()
    applied = []
    failed = []

    try:
        with immediate_transaction(conn):
            cur = conn.cursor()
            for item in parsed_updates:
                sku_match = _resolve_sku(cur, item["query"])
                prod_row = sku_match.get("product")
                if not prod_row and sku_match.get("matches"):
                    prod_row = sku_match["matches"][0]
                if not prod_row:
                    failed.append({"query": item["query"], "reason": "Product not found"})
                    continue
                sku_id = prod_row["sku_id"]

                cur.execute("""
                    SELECT sku_id, name, cost_price, mrp
                    FROM products
                    WHERE sku_id = %s
                    FOR UPDATE
                """, (sku_id,))
                prod = cur.fetchone()
                if not prod:
                    failed.append({"query": item["query"], "reason": "SKU not found"})
                    continue

                old_cost = float(prod["cost_price"] or 0.0)
                old_mrp = float(prod["mrp"] or 0.0)

                new_cost = item["new_cost_price"] if item["new_cost_price"] is not None else old_cost
                new_mrp = item["new_mrp"] if item["new_mrp"] is not None else old_mrp

                # Profit margin check warning
                margin_warning = None
                if new_mrp < new_cost:
                    margin_warning = f"Selling below cost! (Cost: {new_cost}, MRP: {new_mrp})"

                # Update product
                cur.execute("""
                    UPDATE products
                    SET mrp = %s, cost_price = %s, updated_at = CURRENT_TIMESTAMP
                    WHERE sku_id = %s
                """, (new_mrp, new_cost, sku_id))

                # Insert price history
                cur.execute("""
                    INSERT INTO price_history (
                        sku_id, old_cost_price, new_cost_price, old_selling_price, new_selling_price, source
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                """, (sku_id, old_cost, new_cost, old_mrp, new_mrp, source))

                # Audit log
                _log_event(
                    conn,
                    event_type="BULK_PRICE_UPDATE",
                    entity_type="PRODUCT",
                    entity_id=sku_id,
                    details=f"Price updated by {updated_by}. MRP: {old_mrp} -> {new_mrp}, Cost: {old_cost} -> {new_cost}",
                    old_value=old_mrp,
                    new_value=new_mrp
                )

                applied.append({
                    "sku_id": sku_id,
                    "name": prod["name"],
                    "old_mrp": old_mrp,
                    "new_mrp": new_mrp,
                    "old_cost": old_cost,
                    "new_cost": new_cost,
                    "warning": margin_warning
                })

            cur.close()

        return {
            "success": True,
            "total_requested": len(parsed_updates),
            "updated_count": len(applied),
            "failed_count": len(failed),
            "updated_items": applied,
            "failed_items": failed
        }
    finally:
        conn.close()
