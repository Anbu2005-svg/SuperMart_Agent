import os
import pytest
from skills import (
    pnl_report, wastage, profit_margin, barcode_labels,
    daily_checklist, payment_notifications, bulk_price,
    einvoice, rfm_analytics, bill_aging, staff_activity,
    billing
)


def test_pnl_summary_and_pdf():
    """Verify P&L summary calculation and ReportLab PDF export."""
    summary = pnl_report.get_pnl_summary("this_month")
    assert "gross_revenue" in summary
    assert "cost_of_goods_sold" in summary
    assert "gross_profit" in summary
    assert "operating_expenses" in summary
    assert "net_profit" in summary
    assert "is_profitable" in summary

    pdf_res = pnl_report.export_pnl_pdf("this_month")
    assert pdf_res.get("success") is True
    pdf_path = pdf_res.get("pdf_path")
    assert pdf_path and os.path.exists(pdf_path)
    assert os.path.getsize(pdf_path) > 1000


def test_stock_wastage_and_analytics():
    """Verify inventory wastage decrement, financial loss calculation, and summary."""
    res = wastage.record_stock_wastage(
        sku_or_name="Atta",
        qty=1.0,
        reason="damaged",
        recorded_by="test_cashier",
        notes="Packet punctured during unboxing"
    )
    assert res.get("success") is True
    assert res.get("cost_loss") > 0
    assert res.get("reason") == "damaged"
    assert res.get("new_stock") <= res.get("previous_stock")

    summary = wastage.get_wastage_summary(days=30)
    assert summary.get("total_records") >= 1
    assert summary.get("total_financial_loss") > 0

    records = wastage.list_wastage_records(limit=10)
    assert records.get("count") >= 1


def test_profit_margin_audit_and_validation():
    """Verify margin health check and negative margin warning."""
    catalog_audit = profit_margin.check_catalog_profit_margins(min_margin_pct=5.0)
    assert "total_active_products" in catalog_audit
    assert "healthy_products_count" in catalog_audit
    assert "negative_margin_count" in catalog_audit

    val_normal = profit_margin.validate_item_margin("Atta")
    assert "profit_per_unit" in val_normal
    assert "margin_pct" in val_normal

    # Negative margin simulated
    val_loss = profit_margin.validate_item_margin("Atta", proposed_mrp=10.0, proposed_cost=50.0)
    assert val_loss.get("is_profitable") is False
    assert "DANGER" in str(val_loss.get("warning"))


def test_barcode_labels_pdf_generation():
    """Verify printable barcode sticker sheet PDF generation."""
    res = barcode_labels.generate_barcode_labels_pdf("Atta, Salt", copies_per_item=2)
    assert res.get("success") is True
    assert res.get("total_labels") >= 2
    pdf_path = res.get("pdf_path")
    assert pdf_path and os.path.exists(pdf_path)
    assert os.path.getsize(pdf_path) > 500


def test_daily_checklists_lifecycle():
    """Verify opening and closing checklists."""
    chk = daily_checklist.get_daily_checklist("opening")
    assert chk.get("shift_type") == "opening"
    assert len(chk.get("tasks")) == 5

    update_res = daily_checklist.update_checklist_task(
        task_id_or_number=1,
        completed=True,
        shift_type="opening",
        completed_by="Ramesh Cashier"
    )
    assert update_res.get("success") is True
    assert update_res.get("task_completed") is True

    chk_after = daily_checklist.get_daily_checklist("opening")
    assert chk_after["tasks"][0]["completed"] is True


def test_payment_notifications_multilingual():
    """Verify customer payment notification formatting and receipt generation."""
    for lang in ("en", "ta", "hi"):
        fmt = payment_notifications.format_payment_receipt_notification(
            customer_name="Ramesh",
            amount_paid=350.0,
            payment_mode="UPI",
            new_balance=150.0,
            language=lang
        )
        assert "350.00" in fmt["message_text"]

    receipt = payment_notifications.send_khata_payment_receipt(
        customer_name="Ramesh",
        amount_paid=200.0,
        payment_mode="Cash"
    )
    assert receipt.get("success") is True
    assert "200.0" in str(receipt.get("amount_paid"))


def test_bulk_price_updates():
    """Verify atomic bulk price update and price history logging."""
    res = bulk_price.bulk_update_prices([
        {"query": "Atta", "new_mrp": 290.0, "new_cost_price": 245.0}
    ])
    assert res.get("success") is True
    assert res.get("updated_count") >= 1
    item = res["updated_items"][0]
    assert item["new_mrp"] == 290.0
    assert item["new_cost"] == 245.0


def test_einvoice_qr_generation():
    """Verify GST E-invoice IRN and QR code image creation."""
    # Create and finalize a bill for e-invoice
    draft = billing.start_bill("Ramesh")
    bill_id = draft["bill_id"]
    billing.add_item_to_bill(bill_id, "Atta", 1)
    billing.finalize_bill(bill_id, payment_mode="upi")

    res = einvoice.generate_einvoice_qr(bill_id)
    assert res.get("success") is True
    assert "irn" in res
    assert len(res["irn"]) == 64  # SHA-256
    qr_path = res.get("qr_image_path")
    assert qr_path and os.path.exists(qr_path)
    assert os.path.getsize(qr_path) > 100


def test_rfm_and_khata_aging_analytics():
    """Verify RFM customer cohorts and Khata aging buckets."""
    rfm = rfm_analytics.get_customer_rfm_analysis()
    assert "total_customers_analyzed" in rfm
    assert "segment_counts" in rfm
    assert "champions" in rfm

    aging = bill_aging.get_khata_aging_summary()
    assert "aging_buckets" in aging
    assert "0_to_30_days" in aging["aging_buckets"]
    assert "90_plus_days" in aging["aging_buckets"]


def test_staff_activity_logging():
    """Verify staff audit trail logging and aggregation."""
    log_res = staff_activity.log_staff_action(
        telegram_id="998877",
        action="DRAWER_OPENED",
        details="Morning shift opening float verified",
        staff_name="Suresh Staff"
    )
    assert log_res.get("success") is True

    summary = staff_activity.get_staff_activity_summary(days=7)
    assert summary.get("total_actions") >= 1
    assert any(a["action"] == "DRAWER_OPENED" for a in summary["by_action"])
