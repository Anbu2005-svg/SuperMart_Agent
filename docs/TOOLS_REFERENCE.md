# 🛠️ SuperMart AI Ops Agent — Complete Tools Reference

> **Total Registered AI Agent Tools:** `137 Tools` across `11 Categories`
> Auto-generated from `agent/harness.py` schemas.

## 📑 Table of Contents

- [⚙️ Automation & General Tools](#automation-&-general-tools) (`60` tools)
- [🏛️ GST Compliance & Tax Filing](#gst-compliance-&-tax-filing) (`2` tools)
- [🏭 Supplier & Purchase Orders](#supplier-&-purchase-orders) (`5` tools)
- [💰 Pricing & Margin Protection](#pricing-&-margin-protection) (`3` tools)
- [💳 Khata (Customer Credit) & Settlements](#khata-(customer-credit)-&-settlements) (`6` tools)
- [💵 Cash Drawer & Petty Cash Operations](#cash-drawer-&-petty-cash-operations) (`5` tools)
- [📈 Analytics, P&L & Dashboards](#analytics,-p&l-&-dashboards) (`14` tools)
- [📦 Inventory & Stock Management](#inventory-&-stock-management) (`19` tools)
- [🛒 Daily Store Operations & Barcodes](#daily-store-operations-&-barcodes) (`4` tools)
- [🛡️ Security, Staff Roles & System](#security,-staff-roles-&-system) (`6` tools)
- [🧾 Billing, POS & Returns](#billing,-pos-&-returns) (`13` tools)

## ⚙️ Automation & General Tools

### `add_supplier`
Register a new goods supplier or wholesale distributor with phone, GSTIN, and company name.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `name` | `string` | **Yes** | Supplier contact or person name |
| `phone` | `string` | No | Phone or mobile number |
| `gstin` | `string` | No | Supplier GSTIN number |
| `company_name` | `string` | No | Distributor/enterprise name |
| `address` | `string` | No | Office or warehouse address |

### `apply_clearance_discount`
Apply an immediate promotional clearance discount percentage to a product's selling MRP.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `sku_id` | `string` | **Yes** | The product SKU ID (e.g. 'SKU-BUTTER-100') |
| `discount_pct` | `number` | **Yes** | Percentage discount to apply (e.g. 25 or 50) |

### `apply_stock_reconciliation`
Synchronize system inventory quantities to match audited physical counts.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `reconciled_items` | `array` | **Yes** | List of objects with sku_id and physical_count |
| `reason` | `string` | No | Audit reason note |

### `assign_barcode_to_product`
Map or link a barcode number to an existing product SKU in the inventory.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `sku_id` | `string` | **Yes** | The existing product SKU ID (e.g. 'SKU-SALT-01') |
| `barcode` | `string` | **Yes** | The barcode string to link (e.g. '8901030383458') |

### `audit_physical_stock`
Parse voice transcript or text stock counts and calculate inventory variance & financial loss/gain.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `counts_input` | `string` | **Yes** | Spoken or written count note (e.g. '12 Atta, 5 Sunlite oil') |

### `charge_khata`
Add a credit charge to a customer's khata ledger. Enforces credit limit if one is set.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | - |
| `amount` | `number` | **Yes** | - |
| `bill_id` | `string` | No | - |

### `check_expiring_stock`
Check for stock batches expiring within the next N days. Proactive expiry alert.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days_ahead` | `number` | No | Days ahead to check for expiry (default 7) |

### `check_low_stock_alerts`
Check for items where stock is at or below reorder level. Proactive low-stock warning.

_Takes no arguments._

### `check_price_inflation`
Scan inventory for wholesale cost price hikes over past N days and flag shrinking profit margins.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days` | `integer` | No | Lookback period in days (default 90) |
| `target_margin_pct` | `number` | No | Target supermarket margin percentage (default 20.0) |

### `close_day`
Close out day operations and generate closed daily summary report.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `date_str` | `string` | No | Optional date formatted as YYYY-MM-DD |

### `create_branch_shop`
Create a new branch shop with separate credentials and inventory.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `shop_name` | `string` | **Yes** | Unique name of the branch |
| `password` | `string` | **Yes** | Admin password for the branch |
| `shop_address` | `string` | No | Physical address of branch |
| `shop_gstin` | `string` | No | GSTIN of branch |

### `create_scheduled_alert`
Configure an automated scheduled notification for low stock, expiry, EOD summary, or pending payables.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `alert_type` | `string` | **Yes** | Alert type: 'low_stock', 'expiry_warning', 'eod_summary', or 'pending_payables' |
| `recipient_id` | `string` | **Yes** | Telegram user ID or chat ID |
| `channel` | `string` | No | Channel: 'telegram' or 'whatsapp' |
| `schedule_time` | `string` | No | Time in 24-hr format (e.g. '09:00', '21:30') |

### `customer_insights`
Top customers ranked by spend, visit frequency, average bill size, and loyalty tier (Gold/Silver/Bronze).

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days` | `number` | No | Period in days (default 30) |
| `top_n` | `number` | No | Number of top customers to return (default 10) |

### `daily_summary`
Get daily sales revenue, GST collected, payment mode breakdown, and top items for one day.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `date_str` | `string` | No | Optional date formatted as YYYY-MM-DD |

### `edit_item_qty`
Edit the quantity of an item in a draft bill.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | - |
| `sku_or_name` | `string` | **Yes** | - |
| `new_qty` | `number` | **Yes** | - |

### `export_catalog_csv`
Export the store inventory catalog into CSV format.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `file_path` | `string` | No | Optional file path to save CSV |

### `export_gstr1`
Generate GSTR-1 tax return data (B2C summary + HSN-wise summary) as downloadable CSV files for Indian GST compliance.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `month` | `number` | No | Month number 1-12 (default current month) |
| `year` | `number` | No | Year (default current year) |

### `generate_analysis_deck`
Generate a PowerPoint (.pptx) with real charts analysing sales, top items, payment mix, stock health, GST collected, and data-driven recommendations.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `period` | `string` | No | Period description e.g. 'Today', 'Weekly', 'August 2026' |
| `days` | `number` | No | Optional aggregation window in days (default 7) |

### `generate_digital_catalog`
Generate digital store catalog grouped by category with live prices and stock availability.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `category` | `string` | No | Optional category filter |
| `in_stock_only` | `boolean` | No | Only return in-stock items (default true) |
| `search_query` | `string` | No | Optional search term |

### `generate_digital_receipt`
Generate a beautifully formatted text receipt for a bill, designed for easy forwarding on WhatsApp or Telegram.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | Bill ID (e.g. 'BILL-7C9A41E2') |

### `generate_feedback_request_link`
Generate a WhatsApp link asking customer for rating and feedback.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | Customer name |
| `phone_number` | `string` | No | Customer phone number |

### `generate_installment_reminder_link`
Generate a WhatsApp payment reminder link for an upcoming or overdue installment.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `plan_id` | `integer` | **Yes** | Installment Plan ID |

### `generate_purchase_order`
Auto-calculate replenishment quantities for low-stock items, create a Purchase Order, and export a formatted PDF.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `supplier_name` | `string` | No | Optional supplier/distributor name |
| `cover_days` | `integer` | No | Target days of stock coverage (default 14) |

### `generate_upi_qr_code`
Generate an NPCI-compliant dynamic UPI QR Code image for any custom amount or payment note.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `amount` | `number` | **Yes** | The payment amount in INR (e.g. 250.0) |
| `note` | `string` | No | Optional payment note or reason (e.g. 'Khata clearance') |
| `bill_id` | `string` | No | Optional bill ID reference |
| `vpa` | `string` | No | Optional merchant UPI VPA |

### `generate_upi_qr_for_bill`
Generate an NPCI-compliant dynamic UPI QR Code image and payment URI for a finalized bill amount.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | Bill ID (e.g. 'BILL-7C9A41E2') |
| `vpa` | `string` | No | Optional merchant UPI VPA (defaults to configured shop VPA) |

### `generate_whatsapp_khata_reminder_link`
Generate a polite, professional WhatsApp Khata payment reminder with shop UPI ID and a one-tap wa.me link.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | The customer's name (e.g. 'Priya Sharma') |
| `phone` | `string` | No | Optional customer phone number |

### `get_active_shop`
Get current active supermarket shop profile and GSTIN.

_Takes no arguments._

### `get_all_customer_repurchase_alerts`
Scan store-wide customers to find who is overdue to replenish staple essentials (Atta, Rice, Oil, Dal, Sugar).

_Takes no arguments._

### `get_bot_language`
Get current preferred language code for user.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `owner_id` | `string` | **Yes** | User Telegram ID |

### `get_cross_sell_suggestions`
Recommend complementary items frequently bought together with the given products.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `items` | `string` | **Yes** | Product name(s) or SKU(s) separated by commas |
| `top_n` | `integer` | No | Number of recommendations to return (default 5) |

### `get_customer_details`
Get full customer details including credit limit, current khata balance, phone, and address.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | Customer name |

### `get_customer_purchase_history`
Retrieve comprehensive purchase history, lifetime spend, average bill value, and frequently bought products for a customer.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | Customer name to query |

### `get_customer_smart_suggestions`
Calculate customer purchase cycles and identify items overdue for restock/repurchase with tailored reminder recommendations.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | Customer name to analyze |

### `get_feedback_summary`
Get store customer satisfaction summary, average star rating, and recent feedback comments.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days` | `integer` | No | History days to analyze (default 30) |

### `get_product_price_history`
View chronological price change history for a product.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `sku_or_name` | `string` | **Yes** | Product name or SKU ID |

### `get_supplier_ledger`
Fetch complete vendor ledger containing bills, payments, and net balance due for a supplier.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `supplier` | `string` | **Yes** | Supplier name or supplier ID |

### `import_catalog_csv`
Bulk import or update inventory products from CSV content.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `csv_content` | `string` | No | Raw CSV string data |
| `file_path` | `string` | No | File path to CSV file on disk |
| `mode` | `string` | No | 'upsert' to overwrite or 'add_stock' to increment stock |

### `khata_reminders`
Generate khata payment reminder messages for customers with outstanding balances. The owner can forward these reminders to customers.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `min_balance` | `number` | No | Minimum outstanding balance to include (default 100) |

### `list_active_installments`
List active customer installment / EMI plans.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | No | Filter by customer name |

### `list_all_khata`
List all customers with non-zero credit balance.

_Takes no arguments._

### `list_scheduled_alerts`
List all configured recurring scheduled alert rules.

_Takes no arguments._

### `list_shops`
List all registered supermarket branch locations in the multi-shop network.

_Takes no arguments._

### `list_supported_languages`
List all supported bot localization languages.

_Takes no arguments._

### `list_user_roles`
List all configured user roles.

_Takes no arguments._

### `log_price_change`
Update product cost or selling price and log changes to price history audit log.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `sku_id` | `string` | **Yes** | Product SKU ID |
| `new_cost_price` | `number` | No | New purchase cost price |
| `new_selling_price` | `number` | No | New retail selling price |
| `source` | `string` | No | Reason or source (e.g. manual, vendor_hike, clearance) |

### `lookup_product_by_barcode`
Look up a supermarket product by its barcode string (EAN-13, UPC, Code 128, QR Code). Returns product name, price, stock, and nearest expiry date.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `barcode` | `string` | **Yes** | The scanned or typed barcode string (e.g. '8901030383458') |

### `period_summary`
Aggregate sales summary over the last N days (default 7 = weekly): revenue, tax, payment mix, top items, per-day trend.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days` | `number` | No | Number of days to aggregate (default 7, e.g. 30 for monthly) |

### `preview_bill`
Preview a bill showing subtotal, CGST, SGST, total GST, and grand total without committing.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | - |

### `profit_loss_report`
Generate Profit & Loss report: revenue, COGS, gross profit, gross margin %, GST collected, and per-product profitability.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days` | `number` | No | Number of days to report on (default 30) |

### `recommend_markdown_discounts`
Analyze stock batches approaching shelf-life expiry (within 1-15 days or already expired) and recommend dynamic tiered markdown clearance discounts (10% to 50% off) to prevent dead stock loss.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days_ahead` | `number` | No | Window in days to scan ahead for expiring batches (default 15) |

### `record_customer_feedback`
Record a customer rating (1-5 stars) and optional feedback comments.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | Customer name |
| `rating` | `integer` | **Yes** | Rating from 1 to 5 stars |
| `feedback_text` | `string` | No | Optional customer comments |

### `record_payment`
Record a credit repayment from a customer to lower their khata ledger balance. Blocks overpayment beyond outstanding balance.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | - |
| `amount` | `number` | **Yes** | - |

### `reorder_suggestions`
Data-driven reorder suggestions computed from sales velocity: items whose days-of-cover is low or that are at/below reorder level, with suggested reorder quantities.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `velocity_days` | `number` | No | Window for computing sales velocity (default 7 days) |
| `cover_days` | `number` | No | Target days of stock cover (default 7 days) |

### `sales_forecast`
AI-powered sales demand forecast: predict next N days demand per product using moving average velocity. Flags stockout risks.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days_history` | `number` | No | Days of sales history to analyze (default 30) |
| `forecast_days` | `number` | No | Days ahead to forecast demand (default 7) |

### `set_bot_language`
Change bot interface language to English ('en'), Tamil ('ta'), or Hindi ('hi').

| Parameter | Type | Required | Description |
|---|---|---|---|
| `owner_id` | `string` | **Yes** | User Telegram ID or username |
| `lang_code` | `string` | **Yes** | 'en' for English, 'ta' for Tamil, 'hi' for Hindi |

### `set_credit_limit`
Set or update a customer's credit limit. Use 0 for unlimited credit. Enforced on future khata charges.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | Customer name |
| `credit_limit` | `number` | **Yes** | Credit limit in rupees (0 = unlimited) |

### `set_user_role`
Assign role ('owner' or 'staff') to a Telegram user. Requires owner authority.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `target_telegram_id` | `string` | **Yes** | Telegram user ID to assign role to |
| `new_role` | `string` | **Yes** | Role to assign ('owner' or 'staff') |

### `switch_active_shop`
Switch the active operating supermarket context to another branch.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telegram_id` | `string` | **Yes** | User's telegram ID |
| `target_shop_name` | `string` | **Yes** | Target shop name to switch to |

### `toggle_scheduled_alert`
Activate or pause an existing scheduled alert rule.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `alert_id` | `integer` | **Yes** | Alert ID |
| `is_active` | `boolean` | **Yes** | True to activate, False to pause |

### `trigger_due_scheduled_alerts`
Evaluate and trigger scheduled notification payloads immediately.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `alert_type` | `string` | No | Optional filter for specific alert type |

---

## 🏛️ GST Compliance & Tax Filing

### `export_gstr1_json`
Generate government-compliant GSTR-1 JSON file for direct upload to the GST Offline Portal Tool.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `month` | `integer` | No | Month number (1-12) |
| `year` | `integer` | No | Year (e.g. 2026) |

### `get_gst_itc_summary`
Calculate GST Input Tax Credit (ITC) from purchases vs Output GST from sales, computing Net Tax Liability and GSTR-3B summary.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `date_from` | `string` | No | Start date YYYY-MM-DD |
| `date_to` | `string` | No | End date YYYY-MM-DD |

---

## 🏭 Supplier & Purchase Orders

### `get_pending_payables`
View all outstanding accounts payable owed to suppliers, split by overdue and upcoming deadlines.

_Takes no arguments._

### `list_purchase_orders`
List existing purchase orders with supplier and item details.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `supplier_name` | `string` | No | Filter by supplier name |

### `list_suppliers`
List all registered suppliers with their total billed, total paid, and net balance payable.

_Takes no arguments._

### `record_supplier_bill`
Record an incoming inventory purchase invoice/bill received from a supplier.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `supplier` | `string` | **Yes** | Supplier name or supplier ID |
| `total_amount` | `number` | **Yes** | Total invoice bill amount in INR |
| `vendor_bill_no` | `string` | No | Vendor invoice number |
| `due_date` | `string` | No | Payment due date in YYYY-MM-DD format |
| `notes` | `string` | No | Invoice notes or product remarks |

### `record_supplier_payment`
Record a payment disbursed to a supplier via Cash, UPI, Bank Transfer, or Cheque.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `supplier` | `string` | **Yes** | Supplier name or supplier ID |
| `amount` | `number` | **Yes** | Amount paid in INR |
| `payment_mode` | `string` | No | cash, upi, bank_transfer, or cheque |
| `reference_no` | `string` | No | Transaction reference or cheque number |
| `bill_id` | `integer` | No | Optional specific supplier bill ID being settled |
| `notes` | `string` | No | Payment remarks |

---

## 💰 Pricing & Margin Protection

### `bulk_update_prices`
Update selling price (MRP) and purchase cost across multiple products in one atomic transaction with audit logging.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `updates` | `string` | **Yes** | Formatted price lines (e.g. 'Atta: MRP 280, Cost 240\nSugar: MRP 48') or list of update objects |
| `source` | `string` | No | Update source tag (default 'bulk_update') |
| `updated_by` | `string` | No | Staff/Owner making updates |

### `check_catalog_profit_margins`
Audit catalog products for negative margins (selling below cost) and low profit margins below threshold.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `min_margin_pct` | `number` | No | Minimum acceptable gross margin percentage (default 5.0%) |

### `validate_item_margin`
Validate the profit margin of an individual product before updating price or making bulk sales.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `sku_or_name` | `string` | **Yes** | Product SKU ID or name |
| `proposed_mrp` | `number` | No | Optional proposed selling price / MRP |
| `proposed_cost` | `number` | No | Optional proposed purchase cost |

---

## 💳 Khata (Customer Credit) & Settlements

### `create_installment_plan`
Create a structured EMI / installment repayment plan for a customer.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | Customer name |
| `total_amount` | `number` | **Yes** | Total amount to be paid on EMI |
| `num_installments` | `integer` | No | Number of installments (e.g. 3) |
| `frequency_days` | `integer` | No | Days between installments (e.g. 15) |

### `format_payment_receipt_notification`
Format a polite customer payment confirmation receipt text in English, Tamil, or Hindi.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | Customer name |
| `amount_paid` | `number` | **Yes** | Payment amount received in INR |
| `payment_mode` | `string` | No | 'Cash', 'UPI', 'Bank', etc. |
| `new_balance` | `number` | No | Remaining Khata balance |
| `language` | `string` | No | 'en', 'ta' (Tamil), or 'hi' (Hindi) |

### `get_khata_aging_summary`
Generate an Accounts Receivable / Khata Credit Aging Report segmented into 0-30, 31-60, 61-90, and 90+ days aging buckets.

_Takes no arguments._

### `get_khata_balance`
Get current khata balance, credit limit, and recent credit transaction history for a customer.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | - |

### `record_installment_payment`
Record an installment EMI payment from a customer.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `plan_id` | `integer` | **Yes** | Installment Plan ID |
| `amount` | `number` | **Yes** | Amount paid |

### `send_khata_payment_receipt`
Generate payment confirmation details and direct WhatsApp receipt link for customer Khata settlement.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | **Yes** | Customer name |
| `amount_paid` | `number` | **Yes** | Amount paid |
| `payment_mode` | `string` | No | 'Cash', 'UPI', etc. |
| `phone` | `string` | No | Optional customer phone number |
| `language` | `string` | No | 'en', 'ta', or 'hi' |

---

## 💵 Cash Drawer & Petty Cash Operations

### `close_cash_drawer`
Close active cash drawer shift, compare physical counted cash with expected cash, and calculate variance.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `closing_cash_counted` | `number` | **Yes** | Actual physical cash counted in drawer |
| `closed_by` | `string` | No | Name of cashier closing shift |
| `notes` | `string` | No | Optional closing notes |

### `get_cash_drawer_status`
Get real-time balance reconciliation of the active cash drawer shift (float + cash sales - expenses = expected cash).

_Takes no arguments._

### `list_drawer_sessions`
View historical cash drawer shifts and variance reports.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `limit` | `integer` | No | Number of sessions to return (default 10) |

### `open_cash_drawer`
Open a new cash drawer shift session with an initial cash float balance.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `opening_cash` | `number` | **Yes** | Starting cash float amount in drawer (e.g. 2000.0) |
| `opened_by` | `string` | No | Name or identifier of cashier opening drawer |
| `notes` | `string` | No | Optional opening notes |

### `record_petty_cash`
Record petty cash expenses, cash additions, or owner withdrawals from the cash drawer.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `amount` | `number` | **Yes** | Amount in rupees |
| `category` | `string` | **Yes** | Category: 'tea_snacks', 'cleaning', 'stationery', 'courier', 'misc', 'owner_withdrawal' |
| `expense_type` | `string` | No | Type: 'expense' (cash out), 'cash_in' (cash in), or 'cash_drop' (bank drop) |
| `paid_to` | `string` | No | Recipient or vendor name |
| `recorded_by` | `string` | No | Staff member recording the transaction |
| `notes` | `string` | No | Additional remarks |

---

## 📈 Analytics, P&L & Dashboards

### `business_health_score`
Calculate composite 0-100 business health score across 4 pillars: Profitability, Stock Health, Khata Cash Flow, and Sales Momentum.

_Takes no arguments._

### `category_sales_heatmap`
Analyze category sales performance by day of week (Monday to Sunday) to discover peak sales days.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days` | `integer` | No | Number of history days to analyze (e.g. 30) |

### `compute_abc_classification`
Classify inventory into Class A (top 80% revenue), Class B (15%), and Class C (5% / dead stock).

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days` | `integer` | No | Sales analysis window in days (default 60) |

### `daily_profit_dashboard`
Get detailed daily profit analysis: Revenue, COGS, Gross Profit, Margin %, category profitability, and day-over-day trends.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `date_str` | `string` | No | Optional date in YYYY-MM-DD format (defaults to today) |

### `detect_sales_anomalies`
Detect statistical sales anomalies (Z-score demand surges, velocity dropouts, imminent stockout risks).

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days` | `integer` | No | Analysis window in days (default 14) |
| `z_threshold` | `number` | No | Z-score anomaly threshold (default 2.0) |

### `export_dashboard_html`
Generate an interactive, responsive HTML5 visual executive operations dashboard file.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `output_file` | `string` | No | Optional custom output HTML path |

### `export_pnl_pdf`
Generate and export a formal PDF Profit & Loss statement report.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `period` | `string` | No | Reporting period: 'today', 'this_week', 'this_month', 'last_month' |

### `generate_end_of_day_report`
Generate an executive end-of-day closing summary with sales, gross profit, drawer cash, UPI, and low stock.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `date_str` | `string` | No | Optional date in YYYY-MM-DD format (defaults to today) |

### `get_customer_rfm_analysis`
Perform RFM (Recency, Frequency, Monetary) Customer Segmentation to identify Champions, Loyal Customers, and At-Risk shoppers.

_Takes no arguments._

### `get_dashboard_summary`
Get live executive dashboard operations summary (today's revenue, bills, cash drawer, alerts, GST).

_Takes no arguments._

### `get_pnl_summary`
Calculate supermarket Profit & Loss (P&L) summary (Gross Sales, Net Revenue, Cost of Goods Sold, Gross Margin %, Petty Cash Expenses, Net Operating Profit).

| Parameter | Type | Required | Description |
|---|---|---|---|
| `period` | `string` | No | Reporting period: 'today', 'yesterday', 'this_week', 'this_month', 'last_month', or 'all' |

### `get_seasonal_demand_insights`
Analyze festival and seasonal demand trends (Diwali, Pongal, Summer, Monsoon) with category lift and stock recommendations.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `festival_or_season` | `string` | No | Season name: 'diwali', 'pongal', 'summer', 'monsoon', or 'year_end' |

### `get_top_market_baskets`
Find top product pairs most frequently purchased together in the supermarket.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `top_n` | `integer` | No | Number of top pairs to return (default 10) |

### `get_upcoming_festival_projections`
View full annual Indian festival retail calendar and historical demand lifts.

_Takes no arguments._

---

## 📦 Inventory & Stock Management

### `add_product`
Add a new product SKU to the catalog. Supports loose items (sugar/rice/dal) sold by weight via base_unit + price_per_base_unit.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `name` | `string` | **Yes** | Product name |
| `category` | `string` | **Yes** | Category (e.g., Grains, Dairy, Beverages) |
| `unit` | `string` | **Yes** | Unit of measure: kg, g, litre, ml, packet, piece, dozen |
| `base_unit` | `string` | No | Base pricing unit for loose items (defaults to unit): kg, g, litre, ml, piece |
| `conversion_factor` | `number` | No | Conversion from unit to base_unit (default 1.0) |
| `is_loose` | `boolean` | **Yes** | True if loose items sold by weight/volume |
| `cost_price` | `number` | **Yes** | Cost price per unit |
| `mrp` | `number` | **Yes** | MRP / selling price per unit |
| `price_per_base_unit` | `number` | No | Price per base unit for loose items (e.g. ₹48 per kg for sugar) |
| `gst_slab` | `number` | **Yes** | GST slab rate: 0, 5, 12, 18, or 28 |
| `hsn_code` | `string` | **Yes** | HSN tax code, 2-8 digits (e.g. '1701' sugar, '1006' rice) |
| `quantity` | `number` | No | Initial stock quantity (default 0) |
| `reorder_level` | `number` | No | Low stock reorder threshold (default 10) |

### `archive_product`
Soft-delete (archive) a product. Hides it from billing/search but preserves history and stock records. Requires owner confirmation first.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `sku_or_name` | `string` | **Yes** | SKU ID or product name to archive |

### `check_low_stock_reorder_alerts`
Scan inventory for low stock items and generate notifications with supplier contact details to reorder manually (NO automated reorders).

| Parameter | Type | Required | Description |
|---|---|---|---|
| `notify_recipient` | `string` | No | Name/role of recipient (default Store Owner) |

### `clarify_product_match`
MANDATORY when multiple products match a user's request: presents the options to the user and ends the turn awaiting their choice. NEVER guess the brand when multiple exist.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `matches` | `array` | **Yes** | Matching products from the earlier search result |
| `query` | `string` | **Yes** | The original query that returned multiple matches |

### `detect_dead_stock`
Find non-moving/dead stock products with zero sales in 30+ days and calculate locked working capital.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `no_sales_days` | `integer` | No | Inactivity threshold in days (default 30) |

### `expiring_stock`
FEFO intelligence: list batches expiring within N days (or already expired), soonest first. Also shows items with stock but no batch/expiry tracking.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `within_days` | `number` | No | Days ahead to check for expiry (default 30, max 365) |

### `get_stock`
Check current stock level, MRP, unit, GST slab, and loose-item pricing for a product by SKU ID or name.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `query` | `string` | **Yes** | SKU ID or product name (e.g. 'Aashirvaad Atta' or 'SKU-SALT-01') |

### `get_wastage_summary`
Get aggregated shrinkage and wastage analytics (total loss in INR, breakdown by reason, top damaged/expired products).

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days` | `integer` | No | Lookback window in days (default 30) |

### `intake_invoice_stock`
Receive products from a parsed vendor invoice into inventory and optionally record in Accounts Payable ledger.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `invoice_number` | `string` | **Yes** | Vendor invoice number |
| `vendor_name` | `string` | **Yes** | Name of supplier/distributor |
| `items` | `array` | **Yes** | List of items with matched_sku_id, intake_qty, and cost_price |
| `record_payable_bill` | `boolean` | No | Whether to create a record in supplier payables |

### `list_all_products`
List available products in inventory with stock levels, MRPs, units, and categories. Paginated.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `category` | `string` | No | Optional category filter (e.g. 'Dairy', 'Grains & Flour') |
| `limit` | `number` | No | Page size (default 100, max 200) |
| `offset` | `number` | No | Page offset (default 0) |

### `list_low_stock`
List all products where stock quantity is at or below the reorder level.

_Takes no arguments._

### `list_recent_reorder_notifications`
List audit history of low stock reorder alert notifications previously dispatched.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `limit` | `integer` | No | Number of notifications to return |

### `list_wastage_records`
List recent stock damage and shrinkage log records.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `limit` | `integer` | No | Max records to return (default 20) |

### `parse_invoice_image`
Extract tabular line items, vendor details, and prices from a photo of a vendor paper invoice / challan.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `image_bytes_or_path` | `string` | No | File path to invoice photo or receipt image |
| `raw_text_hint` | `string` | No | Optional raw invoice text transcript |

### `populate_default_inventory`
Auto-populate an empty shop inventory with the 12 standard problem statement sample stock items and sample customers.

_Takes no arguments._

### `receive_stock`
Receive new stock for a product (increments quantity). Optionally update cost/MRP/per-kg price. Optionally record a batch code + expiry date for FEFO tracking.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `sku_id` | `string` | **Yes** | SKU ID or product name |
| `qty` | `number` | **Yes** | Quantity received (e.g. 50) |
| `cost_price` | `number` | No | Optional purchase cost price per unit |
| `mrp` | `number` | No | Optional MRP selling price |
| `price_per_base_unit` | `number` | No | Optional price per kg/litre for loose items (e.g. 48 for sugar at ₹48/kg) |
| `batch_code` | `string` | No | Optional batch/lot code (e.g. 'B12') enabling expiry tracking |
| `expiry_date` | `string` | No | Optional expiry date YYYY-MM-DD for the batch (FEFO) |

### `record_stock_wastage`
Record inventory shrinkage, damage, spillage, or expired stock with automatic stock decrement, FEFO batch reduction, and financial cost tracking.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `sku_or_name` | `string` | **Yes** | Product SKU ID or name |
| `qty` | `number` | **Yes** | Quantity damaged or wasted |
| `reason` | `string` | **Yes** | Reason: 'expired', 'damaged', 'stolen', 'sampling', 'spillage', or 'other' |
| `recorded_by` | `string` | No | Staff username or role recording the wastage |
| `notes` | `string` | No | Optional details or notes |

### `search_products`
Search product catalog by name, category, or SKU. Paginated.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `query` | `string` | **Yes** | Search keyword |
| `limit` | `number` | No | Page size (default 50, max 200) |
| `offset` | `number` | No | Page offset (default 0) |

### `update_gst_slab`
Update GST slab (percentage) for products by product name/SKU, category, or HSN code when government updates GST slabs. Requires explicit owner confirmation first.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `new_gst_slab` | `number` | **Yes** | New GST slab percentage (0, 5, 12, 18, or 28) |
| `sku_or_name` | `string` | No | Optional product name or SKU to update (e.g. 'Sugar' or 'SKU-SUGAR-1K') |
| `category` | `string` | No | Optional category filter to update all products in that category |
| `hsn_code` | `string` | No | Optional HSN code to update all products with that HSN code (e.g. '1701') |

---

## 🛒 Daily Store Operations & Barcodes

### `export_html_catalog`
Export a responsive standalone HTML catalog file with instant search and WhatsApp order links.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `file_path` | `string` | No | Destination HTML path (default data/store_catalog.html) |

### `generate_barcode_labels_pdf`
Generate a printable PDF sheet of barcode labels/stickers with product name, barcode, and MRP.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `items` | `string` | **Yes** | Comma-separated product names/SKUs (e.g. 'Atta, Salt, Sugar') or JSON list |
| `copies_per_item` | `integer` | No | Number of label stickers per item (default 4) |
| `shop_title` | `string` | No | Supermarket header title on labels |

### `get_daily_checklist`
Get or initialize the daily opening or closing checklist for supermarket store staff.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `shift_type` | `string` | No | 'opening' (morning) or 'closing' (evening) |
| `target_date` | `string` | No | Optional YYYY-MM-DD date (defaults to today) |

### `update_checklist_task`
Mark a daily opening or closing checklist task as completed or incomplete.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `task_id_or_number` | `integer` | **Yes** | Task number (1-5) |
| `completed` | `boolean` | No | True to mark done, False for undone |
| `shift_type` | `string` | No | 'opening' or 'closing' |
| `completed_by` | `string` | No | Staff name marking the task |
| `notes` | `string` | No | Optional note |

---

## 🛡️ Security, Staff Roles & System

### `get_audit_trail`
Query the audit trail of past store operations (stock changes, bills, khata, preferences) to answer questions like 'why did Maggi stock decrease today?'.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `query` | `string` | No | Optional filter: product name, SKU, bill ID, or customer name |
| `event_type` | `string` | No | Optional event type filter, e.g. STOCK_DECREMENTED |
| `limit` | `number` | No | Max events to return (default 20) |

### `get_preference`
Get a persistent preference setting for the owner.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `key` | `string` | **Yes** | - |

### `get_staff_activity_summary`
View operational audit summary of staff activities over recent days.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `days` | `integer` | No | Lookback window in days (default 7) |

### `get_user_role`
Get effective role ('owner' or 'staff') of a user.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telegram_id` | `string` | **Yes** | Telegram user ID |

### `log_staff_action`
Log an operational staff action (billing, cash count, discount, stock adjustment) for auditing.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `telegram_id` | `string` | **Yes** | Staff Telegram ID |
| `action` | `string` | **Yes** | Action type name (e.g. 'BILL_CREATED', 'DRAWER_COUNT') |
| `details` | `string` | No | Description of action taken |
| `staff_name` | `string` | No | Staff member name |

### `set_preference`
Save or update a persistent preference setting for the owner (survives /new chat and restarts).

| Parameter | Type | Required | Description |
|---|---|---|---|
| `key` | `string` | **Yes** | Setting key (e.g. 'default_payment_mode', 'shop_name') |
| `value` | `string` | **Yes** | Setting value |

---

## 🧾 Billing, POS & Returns

### `add_item_to_bill`
Add an item and quantity to a draft bill.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | Draft bill ID (e.g. 'BILL-12345678') |
| `sku_or_name` | `string` | **Yes** | SKU ID or product name |
| `qty` | `number` | **Yes** | Quantity to add (weight for loose items) |

### `finalize_bill`
Finalize a draft bill atomically: locks stock rows, checks oversell, decrements inventory (FEFO across batches), assigns sequential invoice number, applies payment, and logs the transaction.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | - |
| `payment_mode` | `string` | **Yes** | Payment mode: 'cash', 'upi', 'card', or 'khata' |
| `payment_ref` | `string` | No | Optional transaction reference / UPI ID |

### `generate_einvoice_qr`
Generate official GST E-Invoice compliant IRN hash and QR Code image for a finalized bill.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | Finalized bill ID (e.g. 'BILL-XXXXXXXX') |

### `generate_invoice_pdf`
Generate a GST-compliant PDF tax invoice (with sequential invoice number, tax breakup, and totals in words) for a finalized or draft bill.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | Bill ID (e.g. 'BILL-7C9A41E2') |

### `generate_whatsapp_bill_link`
Generate an itemized digital receipt formatted for WhatsApp, along with a one-tap wa.me link to share directly with the customer.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | The bill ID (e.g. 'BILL-7C9A41E2') |
| `phone` | `string` | No | Optional customer phone number (e.g. '+919876543210') |

### `get_bill_details`
Retrieve comprehensive details for a specific bill, including item breakdown, GST slab breakup, and audit event history.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | The Bill ID to view (e.g. 'BILL-A1B2C3D4') |

### `list_returns`
List recent product returns, optionally filtered by bill ID.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | No | Optional bill ID to filter returns |
| `days` | `number` | No | Number of recent days to list (default 7) |

### `process_return`
Process a product return against a finalized bill. Reverses stock, records refund, and creates audit trail.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | Bill ID to return against (e.g. 'BILL-7C9A41E2') |
| `sku_or_name` | `string` | **Yes** | Product SKU or name to return |
| `qty` | `number` | **Yes** | Quantity to return |
| `reason` | `string` | No | Reason for return (e.g. 'Expired', 'Damaged', 'Customer changed mind') |

### `quick_create_bill`
ULTRAFAST single-turn bill generator. Pass all items, customer name, and payment mode to start, add items, and finalize a bill in 1 single call!

| Parameter | Type | Required | Description |
|---|---|---|---|
| `items` | `array` | **Yes** | List of objects with 'name' and 'qty', e.g. [{'name': 'sugar', 'qty': 2}, {'name': 'Maggi', 'qty': 4}] |
| `customer_name` | `string` | No | Optional customer name (required for khata payment) |
| `payment_mode` | `string` | No | Optional payment mode: 'upi', 'cash', 'card', 'khata' |

### `remove_item_from_bill`
Remove an item line from a draft bill.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | - |
| `sku_or_name` | `string` | **Yes** | - |

### `search_bills`
Search and filter past bills by bill ID, customer name/phone, payment mode, status, or date range.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `query` | `string` | No | Search text matching bill_id, customer name, or phone |
| `customer_name` | `string` | No | Filter specifically by customer name |
| `payment_mode` | `string` | No | Payment mode: 'cash', 'upi', 'card', or 'khata' |
| `status` | `string` | No | Bill status: 'draft', 'finalized', or 'voided' |
| `date_from` | `string` | No | Start date in YYYY-MM-DD format |
| `date_to` | `string` | No | End date in YYYY-MM-DD format |
| `limit` | `integer` | No | Max bills to return (default 20) |
| `offset` | `integer` | No | Pagination offset |

### `start_bill`
Create a new draft bill for a customer (or walk-in). Returns new draft bill_id.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `customer_name` | `string` | No | Optional customer name |

### `void_bill`
Cancel or void a draft or finalized bill. Restores inventory stock quantities, restores batches, reverses Khata balance if billed on credit, and logs audit trail.

| Parameter | Type | Required | Description |
|---|---|---|---|
| `bill_id` | `string` | **Yes** | The Bill ID to void (e.g. 'BILL-A1B2C3D4') |
| `reason` | `string` | No | Reason for cancellation/void |

---
