import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from db.models import get_db_connection, immediate_transaction

logger = logging.getLogger(__name__)


def log_staff_action(
    telegram_id: str,
    action: str,
    details: str = "",
    staff_name: Optional[str] = None
) -> Dict[str, Any]:
    """
    Log an operational action performed by a staff member or cashier.
    Provides accountability for billing, drawer operations, wastage, and discounts.
    """
    clean_tg = str(telegram_id).strip()
    clean_action = str(action).strip().upper()

    conn = get_db_connection()
    try:
        with immediate_transaction(conn):
            cur = conn.cursor()
            # If name not provided, lookup from user_roles
            if not staff_name:
                cur.execute("SELECT role FROM user_roles WHERE telegram_id = %s", (clean_tg,))
                r = cur.fetchone()
                role_label = r["role"] if r else "cashier"
                staff_name = f"Staff ({role_label})"

            cur.execute("""
                INSERT INTO staff_activity_log (telegram_id, staff_name, action, details)
                VALUES (%s, %s, %s, %s)
                RETURNING id, created_at
            """, (clean_tg, staff_name, clean_action, details.strip()))
            row = cur.fetchone()
            cur.close()

            return {
                "success": True,
                "log_id": row["id"],
                "telegram_id": clean_tg,
                "staff_name": staff_name,
                "action": clean_action,
                "created_at": row["created_at"].strftime("%Y-%m-%d %H:%M:%S")
            }
    finally:
        conn.close()


def get_staff_activity_summary(days: int = 7) -> Dict[str, Any]:
    """
    Generate an operational audit summary of staff activities over the given timeframe.
    """
    since_dt = datetime.now() - timedelta(days=max(1, int(days)))
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        # Activity count by action type
        cur.execute("""
            SELECT action, COUNT(*) as count
            FROM staff_activity_log
            WHERE created_at >= %s
            GROUP BY action
            ORDER BY count DESC
        """, (since_dt,))
        action_breakdown = [
            {"action": r["action"], "count": int(r["count"])}
            for r in cur.fetchall()
        ]

        # Activity count by staff
        cur.execute("""
            SELECT staff_name, COUNT(*) as count
            FROM staff_activity_log
            WHERE created_at >= %s
            GROUP BY staff_name
            ORDER BY count DESC
        """, (since_dt,))
        staff_breakdown = [
            {"staff": r["staff_name"] or "Unknown", "actions_performed": int(r["count"])}
            for r in cur.fetchall()
        ]

        # Recent activities
        cur.execute("""
            SELECT id, telegram_id, staff_name, action, details, created_at
            FROM staff_activity_log
            WHERE created_at >= %s
            ORDER BY created_at DESC
            LIMIT 20
        """, (since_dt,))
        recent = [
            {
                "id": r["id"],
                "staff": r["staff_name"],
                "action": r["action"],
                "details": r["details"],
                "timestamp": r["created_at"].strftime("%Y-%m-%d %H:%M:%S")
            }
            for r in cur.fetchall()
        ]
        cur.close()

        return {
            "period_days": days,
            "total_actions": sum(a["count"] for a in action_breakdown),
            "by_action": action_breakdown,
            "by_staff": staff_breakdown,
            "recent_actions": recent
        }
    finally:
        conn.close()

