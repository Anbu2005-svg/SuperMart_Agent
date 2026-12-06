from datetime import datetime, timedelta
from typing import Dict, Any, List
from db.models import get_db_connection


def get_khata_aging_summary() -> Dict[str, Any]:
    """
    Generate an Accounts Receivable / Khata Credit Aging Report.
    Segments outstanding customer debt into 4 aging buckets:
      - 0-30 Days (Current / Normal)
      - 31-60 Days (Follow-up Recommended)
      - 61-90 Days (High Risk / Urgent Reminder)
      - 90+ Days (Critical / Delinquent Debt)
    """
    conn = get_db_connection()
    now = datetime.now()
    try:
        cur = conn.cursor()
        # Find all customers with positive khata balance
        cur.execute("""
            SELECT 
                c.customer_id,
                c.name,
                c.phone,
                c.khata_balance,
                c.credit_limit,
                MIN(kt.created_at) as oldest_unpaid_date,
                MAX(kt.created_at) as latest_tx_date
            FROM customers c
            LEFT JOIN khata_transactions kt ON c.customer_id = kt.customer_id AND kt.type = 'credit'
            WHERE c.khata_balance > 0
            GROUP BY c.customer_id, c.name, c.phone, c.khata_balance, c.credit_limit
            ORDER BY c.khata_balance DESC
        """)
        rows = cur.fetchall()
        cur.close()

        buckets = {
            "current_0_30_days": {"count": 0, "total_amount": 0.0, "customers": []},
            "overdue_31_60_days": {"count": 0, "total_amount": 0.0, "customers": []},
            "urgent_61_90_days": {"count": 0, "total_amount": 0.0, "customers": []},
            "critical_90_plus_days": {"count": 0, "total_amount": 0.0, "customers": []}
        }

        total_outstanding = 0.0

        for r in rows:
            balance = round(float(r["khata_balance"] or 0.0), 2)
            total_outstanding += balance
            oldest_dt = r["oldest_unpaid_date"] or r["latest_tx_date"] or now
            days_old = max(0, (now - oldest_dt).days)

            cust_entry = {
                "customer_id": r["customer_id"],
                "name": r["name"],
                "phone": r["phone"] or "N/A",
                "balance": balance,
                "credit_limit": float(r["credit_limit"] or 0.0),
                "days_outstanding": days_old,
                "oldest_credit_date": oldest_dt.strftime("%Y-%m-%d")
            }

            if days_old <= 30:
                b_key = "current_0_30_days"
                cust_entry["risk_tier"] = "LOW"
            elif days_old <= 60:
                b_key = "overdue_31_60_days"
                cust_entry["risk_tier"] = "MODERATE"
            elif days_old <= 90:
                b_key = "urgent_61_90_days"
                cust_entry["risk_tier"] = "HIGH"
            else:
                b_key = "critical_90_plus_days"
                cust_entry["risk_tier"] = "CRITICAL"

            buckets[b_key]["count"] += 1
            buckets[b_key]["total_amount"] = round(buckets[b_key]["total_amount"] + balance, 2)
            buckets[b_key]["customers"].append(cust_entry)

        return {
            "total_debtors": len(rows),
            "total_outstanding_khata": round(total_outstanding, 2),
            "aging_buckets": {
                "0_to_30_days": {
                    "count": buckets["current_0_30_days"]["count"],
                    "amount": buckets["current_0_30_days"]["total_amount"],
                    "pct_of_total": round((buckets["current_0_30_days"]["total_amount"] / total_outstanding * 100), 1) if total_outstanding > 0 else 0
                },
                "31_to_60_days": {
                    "count": buckets["overdue_31_60_days"]["count"],
                    "amount": buckets["overdue_31_60_days"]["total_amount"],
                    "pct_of_total": round((buckets["overdue_31_60_days"]["total_amount"] / total_outstanding * 100), 1) if total_outstanding > 0 else 0
                },
                "61_to_90_days": {
                    "count": buckets["urgent_61_90_days"]["count"],
                    "amount": buckets["urgent_61_90_days"]["total_amount"],
                    "pct_of_total": round((buckets["urgent_61_90_days"]["total_amount"] / total_outstanding * 100), 1) if total_outstanding > 0 else 0
                },
                "90_plus_days": {
                    "count": buckets["critical_90_plus_days"]["count"],
                    "amount": buckets["critical_90_plus_days"]["total_amount"],
                    "pct_of_total": round((buckets["critical_90_plus_days"]["total_amount"] / total_outstanding * 100), 1) if total_outstanding > 0 else 0
                }
            },
            "high_risk_customers": buckets["urgent_61_90_days"]["customers"] + buckets["critical_90_plus_days"]["customers"]
        }
    finally:
        conn.close()

