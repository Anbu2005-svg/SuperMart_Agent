import logging
from typing import Dict, Any, List, Optional
from db.models import get_db_connection
from skills.billing import _resolve_sku

logger = logging.getLogger(__name__)


def check_catalog_profit_margins(min_margin_pct: float = 5.0) -> Dict[str, Any]:
    """
    Audit entire supermarket product catalog for negative margins (selling below cost)
    or critically low profit margins (below min_margin_pct).
    Protects supermarket profitability from pricing errors or wholesale cost inflation.
    """
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT sku_id, name, category, cost_price, mrp, is_loose, base_unit, quantity
            FROM products
            WHERE is_active = TRUE
            ORDER BY category ASC, name ASC
        """)
        products = cur.fetchall()
        cur.close()

        negative_margins: List[Dict[str, Any]] = []
        low_margins: List[Dict[str, Any]] = []
        healthy_count = 0

        for p in products:
            cost = float(p["cost_price"] or 0.0)
            mrp = float(p["mrp"] or 0.0)
            sku = p["sku_id"]
            name = p["name"]
            qty = float(p["quantity"] or 0.0)

            if mrp <= 0:
                continue

            profit = mrp - cost
            margin_pct = (profit / mrp) * 100.0

            item_info = {
                "sku_id": sku,
                "name": name,
                "category": p["category"],
                "cost_price": cost,
                "mrp": mrp,
                "profit_per_unit": round(profit, 2),
                "margin_pct": round(margin_pct, 2),
                "stock_quantity": qty,
                "potential_loss_total": round(abs(profit) * qty, 2) if profit < 0 else 0.0
            }

            if profit < 0:
                item_info["risk_level"] = "CRITICAL_LOSS"
                negative_margins.append(item_info)
            elif margin_pct < min_margin_pct:
                item_info["risk_level"] = "LOW_MARGIN"
                low_margins.append(item_info)
            else:
                healthy_count += 1

        negative_margins.sort(key=lambda x: x["profit_per_unit"])
        low_margins.sort(key=lambda x: x["margin_pct"])

        total_critical_loss_exposure = sum(item["potential_loss_total"] for item in negative_margins)

        return {
            "total_active_products": len(products),
            "healthy_products_count": healthy_count,
            "negative_margin_count": len(negative_margins),
            "low_margin_count": len(low_margins),
            "total_loss_exposure": round(total_critical_loss_exposure, 2),
            "negative_margin_items": negative_margins,
            "low_margin_items": low_margins,
            "alert": "WARNING: Negative margin items detected! Supermarket is losing money on sales." if negative_margins else "Healthy catalog margins."
        }
    finally:
        conn.close()


def validate_item_margin(
    sku_or_name: str,
    proposed_mrp: Optional[float] = None,
    proposed_cost: Optional[float] = None
) -> Dict[str, Any]:
    """
    Check the profit margin health of an individual product before updating prices or finalizing orders.
    """
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        sku_match = _resolve_sku(cur, sku_or_name)
        prod_row = sku_match.get("product")
        if not prod_row and sku_match.get("matches"):
            prod_row = sku_match["matches"][0]
        if not prod_row:
            cur.close()
            return {"error": f"Product '{sku_or_name}' not found."}
        sku_id = prod_row["sku_id"]

        cur.execute("SELECT sku_id, name, cost_price, mrp FROM products WHERE sku_id = %s", (sku_id,))
        prod = cur.fetchone()
        cur.close()

        if not prod:
            return {"error": f"Product '{sku_id}' not found."}

        cost = float(proposed_cost if proposed_cost is not None else prod["cost_price"])
        mrp = float(proposed_mrp if proposed_mrp is not None else prod["mrp"])

        if mrp <= 0:
            return {"error": "MRP must be greater than zero"}

        profit = mrp - cost
        margin_pct = (profit / mrp) * 100.0

        is_safe = profit >= 0
        warning = None
        if profit < 0:
            warning = f"DANGER: Selling price (Rs.{mrp}) is LESS than cost price (Rs.{cost}). Loss of Rs.{abs(profit):.2f} per unit!"
        elif margin_pct < 5.0:
            warning = f"CAUTION: Profit margin is very thin ({margin_pct:.1f}%). Minimum recommended is 5.0%."

        return {
            "sku_id": sku_id,
            "product_name": prod["name"],
            "cost_price": cost,
            "mrp": mrp,
            "profit_per_unit": round(profit, 2),
            "margin_pct": round(margin_pct, 2),
            "is_profitable": is_safe,
            "warning": warning
        }
    finally:
        conn.close()
