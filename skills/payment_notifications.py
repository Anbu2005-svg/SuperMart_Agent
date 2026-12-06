import logging
from typing import Dict, Any, Optional
from db.models import get_db_connection
from skills.whatsapp import generate_whatsapp_message_link

logger = logging.getLogger(__name__)


def format_payment_receipt_notification(
    customer_name: str,
    amount_paid: float,
    payment_mode: str = "Cash",
    new_balance: Optional[float] = None,
    language: str = "en"
) -> Dict[str, Any]:
    """
    Format a customer Khata payment receipt message in English, Tamil, or Hindi.
    """
    lang = (language or "en").strip().lower()
    amt_str = f"Rs. {amount_paid:,.2f}"
    bal_str = f"Rs. {new_balance:,.2f}" if new_balance is not None else "Rs. 0.00"

    if lang.startswith("ta"):
        text = (
            f"வணக்கம் {customer_name}! 🙏\n\n"
            f"உங்கள் கடனுக்கான தொகை {amt_str} ({payment_mode.upper()}) பெறப்பட்டது.\n"
            f"தற்போதைய நிலுவைத் தொகை: {bal_str}.\n\n"
            f"நன்றி! உங்கள் வரவை நாங்கள் எப்போதும் மதிக்கிறோம். - சூப்பர் மார்ட் 🛒"
        )
    elif lang.startswith("hi"):
        text = (
            f"नमस्ते {customer_name}! 🙏\n\n"
            f"आपके खाते का भुगतान {amt_str} ({payment_mode.upper()}) प्राप्त हुआ।\n"
            f"वर्तमान शेष राशि: {bal_str}।\n\n"
            f"धन्यवाद! फिर मिलेंगे। - सुपरमार्ट 🛒"
        )
    else:
        text = (
            f"Dear {customer_name}, 🙏\n\n"
            f"We have received your payment of {amt_str} via {payment_mode.upper()}.\n"
            f"Your remaining Khata balance is: {bal_str}.\n\n"
            f"Thank you for shopping with SuperMart! 🛒"
        )

    return {
        "customer_name": customer_name,
        "amount_paid": amount_paid,
        "payment_mode": payment_mode,
        "new_balance": new_balance,
        "language": lang,
        "message_text": text
    }


def send_khata_payment_receipt(
    customer_name: str,
    amount_paid: float,
    payment_mode: str = "Cash",
    phone: Optional[str] = None,
    language: str = "en"
) -> Dict[str, Any]:
    """
    Prepare and generate payment confirmation link for WhatsApp / SMS dispatch.
    Automatically fetches customer phone and current balance if not provided.
    """
    conn = get_db_connection()
    cust_phone = phone
    balance = 0.0
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT customer_id, name, phone, khata_balance
            FROM customers
            WHERE name ILIKE %s
            LIMIT 1
        """, (f"%{customer_name.strip()}%",))
        c = cur.fetchone()
        if c:
            customer_name = c["name"]
            balance = float(c["khata_balance"] or 0.0)
            if not cust_phone and c.get("phone"):
                cust_phone = c["phone"]
        cur.close()
    finally:
        conn.close()

    formatted = format_payment_receipt_notification(
        customer_name=customer_name,
        amount_paid=amount_paid,
        payment_mode=payment_mode,
        new_balance=balance,
        language=language
    )

    wa_link = None
    if cust_phone:
        wa_res = generate_whatsapp_message_link(cust_phone, formatted["message_text"])
        wa_link = wa_res.get("link")

    return {
        "success": True,
        "customer": customer_name,
        "phone": cust_phone,
        "amount_paid": amount_paid,
        "current_balance": balance,
        "message_text": formatted["message_text"],
        "whatsapp_link": wa_link or "Phone number not registered"
    }
