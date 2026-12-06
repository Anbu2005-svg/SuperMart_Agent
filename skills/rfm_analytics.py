from datetime import datetime, timedelta
from typing import Dict, Any, List
from db.models import get_db_connection


def get_customer_rfm_analysis() -> Dict[str, Any]:
    """
    Perform RFM (Recency, Frequency, Monetary) Customer Segmentation.
    Categorizes supermarket customers into actionable cohorts:
    - Champions (VIP frequent high-value shoppers)
    - Loyal Customers (Consistent repeat buyers)
    - Potential Loyalists (Recent buyers who can become regulars)
    - At Risk (Formerly active customers drifting away)
    - Inactive / Lost (No visits in >60 days)
    """
    conn = get_db_connection()
    now = datetime.now()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT 
                c.customer_id,
                c.name,
                c.phone,
                c.khata_balance,
                COUNT(b.bill_id) as frequency,
                COALESCE(SUM(b.total), 0.0) as monetary,
                MAX(b.finalized_at) as last_purchase_at
            FROM customers c
            LEFT JOIN bills b ON c.customer_id = b.customer_id AND b.status = 'finalized'
            GROUP BY c.customer_id, c.name, c.phone, c.khata_balance
            ORDER BY monetary DESC
        """)
        rows = cur.fetchall()
        cur.close()

        segmented: Dict[str, List[Dict[str, Any]]] = {
            "champions": [],
            "loyal_customers": [],
            "potential_loyalists": [],
            "at_risk": [],
            "inactive": []
        }

        all_customers = []

        for r in rows:
            freq = int(r["frequency"] or 0)
            monetary = round(float(r["monetary"] or 0.0), 2)
            last_date = r["last_purchase_at"]
            recency_days = (now - last_date).days if last_date else 999

            # Segmentation logic
            if freq >= 3 and recency_days <= 10 and monetary >= 1000:
                segment = "champions"
                action = "Offer exclusive festival perks & maintain VIP relationship"
            elif freq >= 2 and recency_days <= 21:
                segment = "loyal_customers"
                action = "Send personalized new stock updates"
            elif recency_days <= 14:
                segment = "potential_loyalists"
                action = "Follow up with greeting message & high-demand recommendations"
            elif recency_days <= 45:
                segment = "at_risk"
                action = "Send friendly check-in or special discount message"
            else:
                segment = "inactive"
                action = "Re-engagement campaign / review credit settlement"

            cust_entry = {
                "customer_id": r["customer_id"],
                "name": r["name"],
                "phone": r["phone"] or "N/A",
                "khata_balance": float(r["khata_balance"] or 0.0),
                "recency_days": recency_days if recency_days < 900 else "Never",
                "frequency_bills": freq,
                "monetary_spent": monetary,
                "segment": segment,
                "recommended_action": action
            }

            segmented[segment].append(cust_entry)
            all_customers.append(cust_entry)

        return {
            "total_customers_analyzed": len(all_customers),
            "segment_counts": {k: len(v) for k, v in segmented.items()},
            "champions": segmented["champions"][:10],
            "loyal_customers": segmented["loyal_customers"][:10],
            "at_risk_customers": segmented["at_risk"][:10],
            "inactive_customers": segmented["inactive"][:10],
            "summary_insight": f"{len(segmented['champions'])} Champions driving core revenue, {len(segmented['at_risk'])} at-risk customers needing follow-up."
        }
    finally:
        conn.close()

