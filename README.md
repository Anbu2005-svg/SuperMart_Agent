# SuperMart AI Ops Agent 🛒🤖

> **Autonomous Supermarket Operations AI Agent for Telegram**  
> An enterprise-grade, autonomous Telegram AI Operations Agent designed for Indian Kirana & Modern Supermarkets. Built with **100% Free & Open-Source Tools**, Prisma Cloud PostgreSQL, Groq Free-Tier LLM (`qwen/qwen3.8-27b`), offline **KiranaSpeech ONNX** voice transcription (12 Indic languages + English, zero Whisper API), FEFO batch inventory, POS billing with inline keyboards, Khata credit controls, P&L & GST compliance, and ReportLab / python-pptx document generation.

---

## 📌 Project & Repository Details
* **GitHub Repository:** [https://github.com/Anbu2005-svg/SuperMart_Agent](https://github.com/Anbu2005-svg/SuperMart_Agent)
* **Telegram Bot:** [@SuperMart_Ops_Agent_bot](https://t.me/SuperMart_Ops_Agent_bot)
* **Live Deployment:** **Deployed Live on Render** 🚀 ([Render Web Service](https://render.com))
* **Project Demo Video:** [Watch Full Demo Video on Google Drive 🎥](https://drive.google.com/file/d/1pdQ5xrjZ3hvjJYbu41JMtpRS_JPcJHjR/view?usp=sharing)
* **Author / Contributor:** `Anbu2005-svg`
* **Core Tech Stack:** Python 3.9+, Telegram Bot API (`python-telegram-bot`), Groq Free LLM (`qwen/qwen3.8-27b`), Offline KiranaSpeech ONNX (`onnxruntime` + `soundfile`, 57.7 MB FP32), Prisma Cloud PostgreSQL (`psycopg2-binary`), ReportLab (PDF Invoices, P&L, Barcode Sheets), `python-pptx` & Matplotlib, `qrcode`, `pytest`, Docker.
* **Total AI Agent Tools:** **137 Registered Tools** across 11 functional categories. See the complete auto-generated reference in [docs/TOOLS_REFERENCE.md](docs/TOOLS_REFERENCE.md).

---

## 🌟 Complete Features & Capabilities (Old + New)

### 1. 🎙️ Trilingual Voice Note & Chat Support (English, Tamil & Hindi)
* **Voice-First Store Ops:** Shop owners can record Telegram voice notes or audio clips instead of typing.
* **Offline CPU Transcription (`skills/kirana_asr.py`):** Powered by **KiranaSpeech 55MB ONNX** (zero Whisper API cost, `~215 MB` total app RAM on Render 512 MB Free Tier) supporting 12 Indic languages + English (`auto`, `en`, `ta`, `hi`, etc.):
  * **English:** *"Add 2 packets of Maggi, bill to Suresh on UPI"*
  * **Tamil (தமிழ் / Tanglish):** *"இரண்டு பாக்கெட் மேகி, ஒரு கிலோ சர்க்கரை பில் போடுங்க"* / *"2 packet Maggi bill podunga"*
  * **Hindi (हिंदी / Hinglish):** *"दो पैकेट मैगी और एक किलो चीनी का बिल बनाओ"* / *"2 packet Maggi aur 1kg chini ka bill bana do"*
* **Multi-Language Bot UI (`skills/i18n.py`):** Localized system/bot responses in English (`en`), Tamil (`ta`), and Hindi (`hi`).

### 2. 🧾 Smart POS Billing, Inline Keyboards, Voiding & Returns
* **Draft & Quick Multi-Item Billing:** Create drafts (`start_bill`, `add_item_to_bill`) or finalize in a single turn (`quick_create_bill`) with sticky payment preferences.
* **Loose & Packaged Unit Math:** Automatic conversion between `kg ↔ g` and `litre ↔ ml` for loose goods alongside packaged MRP pricing.
* **Telegram Inline Action Keyboards:** Every generated `BILL-XXXXXXXX` attaches one-tap buttons for **Finalize Cash / UPI / Khata**, **PDF Invoice**, **Receipt**, and **Void Bill**.
* **Bill Search & Atomic Voiding:** Search historical bills and void draft or finalized bills (`void_bill`) with full stock restoration, Khata credit reversal, and audit trail logging.
* **Returns & Refunds (`skills/returns.py`):** Process item returns with automatic inventory adjustment and refund accounting.
* **Dynamic UPI QR Codes (`skills/upi.py`):** Generate scannable UPI payment QR images for exact bill amounts.

### 3. 📦 FEFO Inventory, Barcode Labels, OCR Intake & Reorder Alerts
* **FEFO Batch Tracking (`skills/inventory.py`, `skills/expiry.py`):** Tracks batch codes and expiry dates, automatically deducting earliest-expiring stock first at billing, plus 30-day near-expiry & clearance alerts.
* **Camera Barcode Scanning & Printable Label Sheets:** Decode barcode photos sent in Telegram (`skills/barcode.py`) and export printable Code128 A4 sticker sheets with product name and ₹ MRP (`skills/barcode_labels.py`).
* **Vendor Invoice OCR Intake (`skills/invoice_ocr.py`):** Parse text or supplier invoice images (with vision fallback) to verify and intake received stock.
* **Bulk Catalog & Physical Reconciliation:** Bulk product onboarding (`skills/catalog_bulk.py`), physical-vs-system stock reconciliation (`skills/stock_reconcile.py`), and dead-stock detection.
* **Notification-Only Reorder Alerts (`skills/reorder_alerts.py`):** Proactive low-stock alerts with supplier phone/contact details — strictly notification-only with **no automated reordering**.

### 4. 📊 Executive P&L, Wastage Tracking & Profit Margin Protection
* **Profit & Loss (P&L) Statement (`skills/pnl_report.py`):** Computes Gross Sales, Output GST, Net Revenue, Cost of Goods Sold (COGS), Gross Profit %, Petty Cash Operating Expenses, and Net Operating Profit, with `/pnl` ReportLab PDF export.
* **Wastage & Shrinkage Accounting (`skills/wastage.py`):** Logs `expired`, `damaged`, `stolen`, `sampling`, or `spillage` losses with automatic stock + FEFO batch deduction and ₹ cost loss reports.
* **Profit Margin Alerts (`skills/profit_margin.py`):** Audits the catalog for negative-margin (`MRP < Cost`) or thin-margin (`< 5%`) SKUs and validates proposed price changes before saving.
* **Bulk Price Updates & Cost Inflation Tracker (`skills/bulk_price.py`, `skills/price_tracker.py`):** Atomic multi-SKU MRP/cost updates recorded in `price_history` with margin warnings.

### 5. 💳 Customer Khata Credit, EMI Plans, Aging & RFM Cohorts
* **Hard Credit Caps (`skills/credit.py`):** Enforces per-customer `credit_limit`, rejecting over-limit charges and logging repayments.
* **Khata Aging Report (`skills/bill_aging.py`):** Segments outstanding receivables into `0–30`, `31–60`, `61–90`, and `90+` days buckets.
* **Khata Installments / EMI (`skills/installments.py`):** Create scheduled installment plans and track repayments.
* **RFM Customer Segmentation & History (`skills/rfm_analytics.py`, `skills/customer_history.py`):** Clusters shoppers into Champions, Loyal, Potential Loyalists, At Risk, and Inactive cohorts, plus smart repurchase suggestions.

### 6. 💬 100% Free WhatsApp Deep-Link Workflows (`wa.me`)
No paid WhatsApp Business API or Meta verification required — the bot generates one-tap `https://wa.me/` links pre-filled with customer details:
* **Digital GST Bill Receipts (`skills/whatsapp.py`)**
* **Polite Khata Payment Reminders with Shop UPI ID (`skills/whatsapp.py`)**
* **Multilingual Khata Payment Confirmations in EN / TA / HI (`skills/payment_notifications.py`)**
* **HTML Store Catalog with 1-Click WhatsApp Ordering (`skills/digital_catalog.py`)**
* **EMI Installment Reminders (`skills/installments.py`) & Feedback Surveys (`skills/feedback.py`)**

### 7. 💵 Cash Drawer, Petty Cash, Checklists & Supplier Ledger
* **Cash Drawer & Petty Cash (`skills/cash_drawer.py`):** Shift opening cash float, petty cash expenses/withdrawals, closing count, expected cash, and variance tracking.
* **Daily Opening & Closing Checklists (`skills/daily_checklist.py`):** Interactive `/checklist` workflows for morning opening and evening closing store routines.
* **Supplier Ledger & Purchase Orders (`skills/supplier_ledger.py`, `skills/purchase_orders.py`):** Vendor directory, supplier bills, payment vouchers, overdue payables alerts, and PDF Purchase Orders.

### 8. 🏛️ GST Compliance, E-Invoicing & Input Tax Credit (ITC)
* **GST Tax Invoices (`docgen/invoice_template.py`):** Official ReportLab PDF invoices with HSN codes, CGST/SGST slab breakup, Place of Supply, sequential invoice numbers, and Indian-style amount in words.
* **E-Invoice IRN & QR Code (`skills/einvoice.py`):** Generates GSTN-style 64-char SHA-256 IRN hashes and scannable QR code PNGs.
* **GST ITC Summary (`skills/gst_itc.py`):** Compares Output GST from sales vs. Input Tax Credit from supplier bills for net GST liability.
* **GSTR-1 Exports (`skills/gst_export.py`):** B2B, B2CS, HSN CSVs, and government-portal-ready GSTR-1 JSON (`/gstr1_json`).

### 9. 📈 Advanced Analytics, Forecasting, Mini App & Presentations
* **Telegram Mini App & HTML5 Dashboard (`skills/dashboard.py`, `bot.py`):** Live `/dashboard` / `/miniapp` WebApp dashboard + HTTP `/dashboard` route with today's KPIs, recent bills, and category velocity.
* **Forecasting & Anomaly Detection (`skills/seasonal_demand.py`, `skills/demand_anomaly.py`):** Indian festival demand profiles (Diwali, Pongal, Summer, Monsoon) and Z-score sales surge / velocity dropout / stockout risk alerts.
* **ABC Classification, Cross-Sell & Heatmaps (`skills/abc_analysis.py`, `skills/cross_sell.py`, `skills/analytics.py`):** Revenue ABC tiers, market-basket recommendations, day-of-week heatmaps, sales velocity / days-of-cover, EOD summaries, and 0–100 Business Health Score.
* **PowerPoint Executive Decks (`docgen/deck_builder.py`):** 4-slide `.pptx` performance decks with Matplotlib charts via `/analysis`.
* **Scheduled Alerts (`skills/scheduled_alerts.py`):** Configurable schedules for low stock, EOD summary, payables, and overdue Khata checks.

### 10. 🛡️ Multi-Shop RBAC, Security, Staff Audit & Monitoring
* **Authentication & Multi-Tenant Shops (`skills/auth.py`, `skills/shop_manager.py`):** PBKDF2-HMAC-SHA256 password hashing (100k rounds + per-user random salt), 5-attempt brute-force lockout, multi-shop switching (`/shop`), and daily 04:30 AM IST auto-logout.
* **Role-Based Access Control & Staff Audit (`skills/roles.py`, `skills/staff_activity.py`, `skills/audit.py`):** Owner vs. staff permissions, staff action audit log, and immutable financial/stock `audit_log`.
* **Hardening & Concurrency (`skills/security.py`):** PostgreSQL-persisted token-bucket rate limiter, `FOR UPDATE` row-level oversell prevention, atomic Telegram `update_id` idempotency, GSTIN validation, XML escaping, and path-traversal guards.
* **HTTP Health & Metrics Server (`bot.py`):** Built-in `/health`, `/healthz`, and `/metrics` JSON endpoints reporting uptime, DB connectivity, active LLM provider/model, and registered tool count.

---

## 📱 Complete Telegram Bot Command Menu

| Command | Description | Example Usage |
|---|---|---|
| `/start` | Start bot session, register or log into your shop | `/start` |
| `/stock` | List full inventory catalog with SKUs, MRP, GST slabs & stock | `/stock` |
| `/lowstock` | List items at or below reorder level | `/lowstock` |
| `/bill <items>` | Create & finalize a multi-item bill with GST & stock decrement | `/bill 2 sugar, 4 maggi, UPI` |
| `/khata` | View customer credit ledger & balances | `/khata` |
| `/summary` | View daily sales revenue, GST collected & payment breakdown | `/summary` |
| `/barcode <code\|photo>` | Look up product by barcode or scan barcode photo | `/barcode 8901058000290` |
| `/invoice <bill_id>` | Download official PDF GST Tax Invoice | `/invoice BILL-7C9A41E2` |
| `/analysis [period]` | Download 4-slide executive PowerPoint (`.pptx`) deck | `/analysis Today` |
| `/upi <amount>` | Generate dynamic UPI payment QR code | `/upi 450` |
| `/expiry` | Near-expiry alerts & clearance discount suggestions | `/expiry` |
| `/profit` | Daily gross profit breakdown & margins | `/profit` |
| `/pnl [period]` | Profit & Loss summary + formal PDF statement | `/pnl this_month` |
| `/dashboard` / `/miniapp` | Launch interactive WebApp operations dashboard | `/dashboard` |
| `/checklist [shift]` | View daily opening or closing store checklist | `/checklist opening` |
| `/history <customer>` | Customer purchase profile & top bought items | `/history Ravi Kumar` |
| `/suggestions [customer]` | Smart repurchase reminders for essentials | `/suggestions` |
| `/heatmap` | Category sales heatmap by day of week | `/heatmap` |
| `/po [supplier]` | Auto-generate Purchase Order PDF | `/po Metro Wholesale` |
| `/gstr1_json` | Export government-ready GSTR-1 JSON | `/gstr1_json` |
| `/deadstock` | Audit slow-moving / dead stock items | `/deadstock` |
| `/health` | 0–100 Supermarket Business Health Score | `/health` |
| `/eod` | End-of-day executive closing summary | `/eod` |
| `/shop [name]` | Multi-shop manager & branch switcher | `/shop` |
| `/suppliers` | Supplier directory & pending vendor payables | `/suppliers` |
| `/inflation` | Cost inflation & margin shrinkage audit | `/inflation` |
| `/catalog` | View & export mobile HTML digital catalog | `/catalog` |
| `/abc` | ABC inventory revenue classification | `/abc` |
| `/crosssell` | Frequently bought together market baskets | `/crosssell` |
| `/new` / `/reset` / `/clear` | Clear in-memory chat session (DB & preferences persist) | `/new` |
| `/help` | Display interactive command menu and guide | `/help` |
| `/logout` | Log out of current shop session | `/logout` |

---

## 🏗️ System Architecture

```
Telegram Voice Note / Text Message / Barcode or Invoice Photo (update_id)
       │
       ▼
 1. Atomic Idempotency Check (PostgreSQL) ──(If duplicate)──► Return Cached Reply
       │
       ▼
 2. Transcribe Audio Locally on CPU (KiranaSpeech 55MB ONNX: EN / TA / HI + 9 Indic langs)
       │
       ▼
 3. Load Active Shop Session, RBAC Role & Standing Preferences (PostgreSQL)
       │
       ▼
 4. Grounded System Prompt + Dynamic Tool Routing (`_select_tools_for_turn`)
    ├── Compacts & ranks top 14 domain-matched tools from all 137 tools
    └── Stays within OpenAI/Groq 128-tool cap & 7,000 ITPM free-tier budget
       │
       ▼
 5. Autonomous Function-Calling Loop (Groq `qwen/qwen3.8-27b` + Failover & Self-Repair):
    ├── Execute Target Tool across 39 skill modules (with RBAC guard)
    ├── Atomic Transactions (`FOR UPDATE` locks, FEFO batch deduction)
    └── Audit Trail & Staff Activity Logging
       │
       ▼
 6. Context Compression & Multi-Modal Delivery:
    ├── Localized reply (EN / TA / HI) + inline POS action keyboards
    └── Deliver ReportLab PDFs, Barcode Sheets, PPTX Decks, HTML Dashboards & QR PNGs
```

---

## 🧪 Automated Test Suite (201 Tests)

The codebase includes **201 automated tests** across 22 test files running against PostgreSQL and unit/mock harnesses:

```bash
pytest tests/ -v
```

### Test Suite Breakdown:
* **[tests/test_phase5_features.py](tests/test_phase5_features.py)** (10 tests): P&L summary & PDF export, stock wastage & FEFO deduction, profit margin audit, barcode sticker PDFs, opening/closing checklists, multilingual payment receipts, bulk price updates, E-Invoice IRN/QR, RFM & Khata aging, staff activity audit.
* **[tests/test_billing_features.py](tests/test_billing_features.py)** (3 tests): Bill search, draft/finalized bill voiding with stock & Khata credit reversal.
* **[tests/test_cash_and_tax_features.py](tests/test_cash_and_tax_features.py)** (3 tests): Cash drawer lifecycle & petty cash, GST ITC net liability, notification-only low-stock reorder alerts.
* **[tests/test_automation_and_visual_features.py](tests/test_automation_and_visual_features.py)** (3 tests): Scheduled alerts daemon, vendor invoice OCR stock intake, trilingual i18n localization.
* **[tests/test_analytics_and_dashboard_features.py](tests/test_analytics_and_dashboard_features.py)** (3 tests): Festival seasonal demand projections, Z-score anomaly detection, HTML5 dashboard export.
* **[tests/test_security_hardening.py](tests/test_security_hardening.py)** (26 tests): Token-bucket rate limiting, brute-force lockouts, GSTIN validation, XML escaping, path-traversal defense.
* **[tests/test_optimizations_and_edge_cases.py](tests/test_optimizations_and_edge_cases.py)** (25 tests): All 137 tool schema/dispatch parity checks, dynamic tool routing, context-compression integrity, same-chat concurrency lock, LRU & identity-spoofing guards, RBAC owner-only enforcement across tools & slash commands, invoice OCR path/JSON/empty guards, token-AND product lookup, billing savepoint fallback, HTTP server concurrency/headers, connection pool ping/close, ASR mel cache & chunking, dashboard/catalog XSS, mobile CSS, JS runtime & WCAG AA contrast checks.
* **[tests/test_enterprise_suite.py](tests/test_enterprise_suite.py)** (16 tests): Customer feedback, Khata EMI installment plans, purchase orders, RBAC roles.
* **[tests/test_new_features.py](tests/test_new_features.py)** (17 tests): Offline KiranaSpeech ONNX voice billing (WAV + OGG/Opus + private HF download), UPI QR, expiry markdown, WhatsApp links, supplier ledger, ABC classification.
* **[tests/test_inventory_edge_cases.py](tests/test_inventory_edge_cases.py)** (12 tests): FEFO batch expiry ordering, loose goods decimal quantities, low-stock warnings.
* **[tests/test_barcode.py](tests/test_barcode.py)** (12 tests): Barcode photo decoding, catalog lookup, and unknown barcode handling.
* **[tests/test_billing_edge_cases.py](tests/test_billing_edge_cases.py)** (10 tests): Multi-item bills, credit limit rejection, discount caps.
* **[tests/test_agent_flow.py](tests/test_agent_flow.py)** (9 tests): System prompt rules, full billing flow, Khata reminders, PPTX deck generation.
* **[tests/test_gst_calc.py](tests/test_gst_calc.py)** (9 tests): Deterministic CGST/SGST/IGST math and rounding accuracy.
* **[tests/test_tier3_tier4_suite.py](tests/test_tier3_tier4_suite.py)** (8 tests): Cross-sell recommendations, digital catalog export, physical stock reconciliation.
* **[tests/test_docgen_and_harness.py](tests/test_docgen_and_harness.py)** (7 tests): PDF invoices, PPTX decks, tool dispatch/schema parity, dynamic tool routing limits.
* **[tests/test_auth.py](tests/test_auth.py)** (6 tests): PBKDF2 password hashing, multi-tenant session isolation, auto-logout daemon.
* **[tests/test_oversell.py](tests/test_oversell.py)** (6 tests): Concurrent multi-cashier row locking and oversell prevention.
* **[tests/test_audit_trail.py](tests/test_audit_trail.py)** (5 tests): Immutable financial, Khata, and stock audit logging.
* **[tests/test_analytics_and_concurrency.py](tests/test_analytics_and_concurrency.py)** (5 tests): Sales velocity, days of cover, reorder calculation.
* **[tests/test_idempotency.py](tests/test_idempotency.py)** (3 tests): Atomic Telegram `update_id` claim and cached replay.
* **[tests/test_ollama_cloud_config.py](tests/test_ollama_cloud_config.py)** (3 tests): LLM provider URL normalization and API key loading.

---

## 🚀 Quickstart & Deployment Guide

### 1. Local Setup
```bash
# Clone repository
git clone https://github.com/Anbu2005-svg/SuperMart_Agent.git
cd SuperMart_Agent

# Create and activate virtual environment
python -m venv venv
.\venv\Scripts\activate   # Windows (or source venv/bin/activate on Linux/macOS)

# Install dependencies
pip install -r requirements.txt

# Configure environment variables
cp .env.example .env
# Fill in TELEGRAM_BOT_TOKEN, DATABASE_URL, LLM_API_KEY_1 (and optional private ASR_HF_REPO + ASR_AUTH_TOKEN)

# Run full test suite
pytest tests/ -v

# Launch Telegram bot locally
python bot.py
```

### 2. 🐳 Docker & Docker Compose Setup
```bash
# Run both SuperMart Agent & PostgreSQL container in one command:
docker-compose up --build -d

# Check health & metrics status:
curl http://localhost:8080/health
curl http://localhost:8080/metrics
```

### 3. 🌐 Render Cloud Web Service Deployment
1. Connect repository `Anbu2005-svg/SuperMart_Agent` on [Render.com](https://render.com).
2. Configure settings:
   * **Runtime**: Python 3
   * **Build Command**: `pip install -r requirements.txt`
   * **Start Command**: `python bot.py`
3. Add Environment Variables:
   * `TELEGRAM_BOT_TOKEN`: Telegram bot token from `@BotFather`
   * `DATABASE_URL`: PostgreSQL connection string (Prisma / Supabase / Neon)
   * `ASR_HF_REPO` & `ASR_AUTH_TOKEN`: *(Optional, keeps model weights private outside public GitHub)* Private Hugging Face repo + read-only token so Render downloads `kirana_asr_indic12_fp32.onnx` (or `ASR_MODEL_FILENAME`) & `tokens.json` on demand (or set `ASR_MODEL_URL` & `ASR_TOKENS_URL`)
   * `LLM_API_KEY_1`: Primary Groq LLM API key
   * `PORT`: `8080` (binds automatically to built-in health, metrics & dashboard HTTP server)
4. Deploy and enjoy 24/7 automated Supermarket operations!
