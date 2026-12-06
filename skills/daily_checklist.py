import json
from datetime import date, datetime
from typing import Dict, Any, List, Optional
from db.models import get_db_connection, immediate_transaction

DEFAULT_OPENING_TASKS = [
    "Open cash drawer and count opening cash float",
    "Inspect dairy & cold storage temperatures",
    "Review near-expiry alerts (30-day window)",
    "Check low stock reorder notifications",
    "Test billing printer and barcode scanner"
]

DEFAULT_CLOSING_TASKS = [
    "Count closing cash & record drawer variance",
    "Log all day-end petty cash expense vouchers",
    "Reconcile daily UPI & Khata collections",
    "Lock cash drawer and secure physical cashbox",
    "Generate and verify End-of-Day (EOD) report"
]


def _init_tasks(shift_type: str) -> List[Dict[str, Any]]:
    tasks = DEFAULT_OPENING_TASKS if shift_type == "opening" else DEFAULT_CLOSING_TASKS
    return [
        {"id": i + 1, "task": t, "completed": False, "completed_at": None, "completed_by": None}
        for i, t in enumerate(tasks)
    ]


def get_daily_checklist(
    shift_type: str = "opening",
    target_date: Optional[str] = None
) -> Dict[str, Any]:
    """
    Get or initialize the daily opening or closing checklist for supermarket staff.
    shift_type: 'opening' or 'closing'
    target_date: YYYY-MM-DD (defaults to today)
    """
    shift = (shift_type or "opening").strip().lower()
    if shift not in ("opening", "closing"):
        shift = "opening"

    today_str = target_date or date.today().strftime("%Y-%m-%d")

    conn = get_db_connection()
    try:
        with immediate_transaction(conn):
            cur = conn.cursor()
            cur.execute("""
                SELECT id, date, shift_type, completed_by, checklist_json, is_completed, notes
                FROM daily_checklists
                WHERE date = %s AND shift_type = %s
            """, (today_str, shift))
            row = cur.fetchone()

            if not row:
                initial_tasks = _init_tasks(shift)
                cur.execute("""
                    INSERT INTO daily_checklists (
                        date, shift_type, completed_by, checklist_json, is_completed
                    ) VALUES (%s, %s, %s, %s, %s)
                    RETURNING id, date, shift_type, completed_by, checklist_json, is_completed, notes
                """, (today_str, shift, "unassigned", json.dumps(initial_tasks), False))
                row = cur.fetchone()

            cur.close()

            tasks = json.loads(row["checklist_json"])
            completed_count = sum(1 for t in tasks if t.get("completed"))
            total_count = len(tasks)
            progress_pct = round((completed_count / total_count * 100), 1) if total_count > 0 else 0.0

            return {
                "checklist_id": row["id"],
                "date": str(row["date"]),
                "shift_type": row["shift_type"],
                "is_completed": bool(row["is_completed"]),
                "completed_count": completed_count,
                "total_tasks": total_count,
                "progress_pct": progress_pct,
                "tasks": tasks,
                "notes": row["notes"] or ""
            }
    finally:
        conn.close()


def update_checklist_task(
    task_id_or_number: int,
    completed: bool = True,
    shift_type: str = "opening",
    completed_by: str = "staff",
    notes: str = ""
) -> Dict[str, Any]:
    """
    Mark a checklist task as completed (or incomplete).
    task_id_or_number: 1-5 (the task number from the checklist)
    shift_type: 'opening' or 'closing'
    """
    shift = (shift_type or "opening").strip().lower()
    today_str = date.today().strftime("%Y-%m-%d")

    # Ensure checklist exists
    current = get_daily_checklist(shift, today_str)
    tasks = current["tasks"]

    target_idx = None
    for i, t in enumerate(tasks):
        if t["id"] == int(task_id_or_number):
            target_idx = i
            break

    if target_idx is None:
        return {"error": f"Task #{task_id_or_number} not found in {shift} checklist (valid range: 1-{len(tasks)})."}

    tasks[target_idx]["completed"] = bool(completed)
    tasks[target_idx]["completed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S") if completed else None
    tasks[target_idx]["completed_by"] = completed_by if completed else None

    all_done = all(t["completed"] for t in tasks)

    conn = get_db_connection()
    try:
        with immediate_transaction(conn):
            cur = conn.cursor()
            cur.execute("""
                UPDATE daily_checklists
                SET checklist_json = %s,
                    is_completed = %s,
                    completed_by = %s,
                    notes = COALESCE(NULLIF(%s, ''), notes),
                    updated_at = CURRENT_TIMESTAMP
                WHERE date = %s AND shift_type = %s
            """, (json.dumps(tasks), all_done, completed_by, notes.strip(), today_str, shift))
            cur.close()

        completed_count = sum(1 for t in tasks if t.get("completed"))
        return {
            "success": True,
            "shift_type": shift,
            "date": today_str,
            "updated_task": tasks[target_idx]["task"],
            "task_completed": bool(completed),
            "completed_by": completed_by,
            "overall_completed": all_done,
            "progress": f"{completed_count}/{len(tasks)} tasks finished"
        }
    finally:
        conn.close()

