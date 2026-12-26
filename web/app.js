/* SuperMart Ops Console — CSP-strict Progressive Web App client
 * Zero inline scripts/styles/handlers; strict escaping; Service Worker offline shell;
 * Supports Live PostgreSQL API (HttpOnly HMAC session + CSRF) AND explicit Offline Demo mode.
 */
(() => {
  "use strict";

  const THEME_KEY = "sm_pwa_theme";
  const DEMO_KEY = "sm_pwa_demo_v1";

  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const inr = (n) => "₹" + (Number.isFinite(Number(n)) ? Number(n) : 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const round2 = (n) => Math.round((Number(n) + Number.EPSILON) * 100) / 100;
  const safeWa = (phone, text) => {
    const d = String(phone || "").replace(/\D/g, "");
    const intl = d.length === 10 ? "91" + d : d;
    return intl ? `https://wa.me/${intl}?text=${encodeURIComponent(text)}` : `https://wa.me/?text=${encodeURIComponent(text)}`;
  };

  const NAV_ITEMS = [
    { id: "overview", label: "Overview" },
    { id: "pos", label: "POS Billing" },
    { id: "inventory", label: "Inventory & FEFO" },
    { id: "khata", label: "Khata & Customers" },
    { id: "suppliers", label: "Suppliers & Payables", ownerOnly: true },
    { id: "cash", label: "Cash & Shifts" },
    { id: "reports", label: "GST, P&L & Reports", ownerOnly: true },
    { id: "audit", label: "Audit Trail", ownerOnly: true },
  ];

  const DEMO_PRODUCTS = [
    { sku_id: "SKU-ATTA-5K", name: "Aashirvaad Whole Wheat Atta 5kg", category: "Grains & Flour", unit: "packet", is_loose: false, cost_price: 210, mrp: 245, gst_slab: 5, hsn_code: "1101", quantity: 30, reorder_level: 5, barcode: "8901725131234" },
    { sku_id: "SKU-SALT-01", name: "Tata Iodized Salt 1kg", category: "Pantry Basics", unit: "packet", is_loose: false, cost_price: 20, mrp: 28, gst_slab: 0, hsn_code: "2501", quantity: 50, reorder_level: 10, barcode: "8901030383458" },
    { sku_id: "SKU-BUTTER-100", name: "Amul Pasteurised Butter 100g", category: "Dairy", unit: "packet", is_loose: false, cost_price: 52, mrp: 62, gst_slab: 12, hsn_code: "0405", quantity: 4, reorder_level: 5, barcode: "8901262010207" },
    { sku_id: "SKU-OIL-1L", name: "Fortune Sunlite Sunflower Oil 1L", category: "Edible Oils", unit: "litre", is_loose: false, cost_price: 125, mrp: 155, gst_slab: 5, hsn_code: "1512", quantity: 40, reorder_level: 8, barcode: "8906007280013" },
    { sku_id: "SKU-MILK-1L", name: "Amul Taaza Toned Milk 1L", category: "Dairy", unit: "packet", is_loose: false, cost_price: 54, mrp: 56, gst_slab: 0, hsn_code: "0401", quantity: 8, reorder_level: 10, barcode: "8901262010054" },
    { sku_id: "SKU-SUGAR-1K", name: "Refined White Sugar 1kg (Loose)", category: "Pantry Basics", unit: "kg", is_loose: true, cost_price: 40, mrp: 48, gst_slab: 0, hsn_code: "1701", quantity: 60, reorder_level: 15, barcode: "8901000000019" },
    { sku_id: "SKU-RICE-1K", name: "Basmati Rice 1kg (Loose)", category: "Grains & Flour", unit: "kg", is_loose: true, cost_price: 65, mrp: 80, gst_slab: 0, hsn_code: "1006", quantity: 50, reorder_level: 10, barcode: "8901000000026" },
    { sku_id: "SKU-DAL-1K", name: "Toor Dal 1kg (Loose)", category: "Grains & Flour", unit: "kg", is_loose: true, cost_price: 110, mrp: 135, gst_slab: 0, hsn_code: "0713", quantity: 40, reorder_level: 10, barcode: "8901000000033" },
    { sku_id: "SKU-SURF-1K", name: "Surf Excel Easy Wash 1kg", category: "Household Care", unit: "packet", is_loose: false, cost_price: 115, mrp: 140, gst_slab: 18, hsn_code: "3402", quantity: 25, reorder_level: 5, barcode: "8901030015014" },
    { sku_id: "SKU-PARLEG-80", name: "Parle-G Gold Biscuits 80g", category: "Snacks", unit: "packet", is_loose: false, cost_price: 8, mrp: 10, gst_slab: 18, hsn_code: "1905", quantity: 80, reorder_level: 15, barcode: "8901719101014" },
    { sku_id: "SKU-TEA-250", name: "Brooke Bond Red Label Tea 250g", category: "Beverages", unit: "packet", is_loose: false, cost_price: 110, mrp: 140, gst_slab: 5, hsn_code: "0902", quantity: 15, reorder_level: 5, barcode: "8901030825019" },
    { sku_id: "SKU-MAGGI-70", name: "Maggi Instant Noodles 70g", category: "Snacks", unit: "packet", is_loose: false, cost_price: 12, mrp: 14, gst_slab: 18, hsn_code: "1902", quantity: 100, reorder_level: 20, barcode: "8901058852301" },
  ];

  const appState = {
    mode: "auth", // "auth" | "live" | "demo"
    shopName: "SuperMart Demo Store",
    role: "owner",
    csrf: "",
    view: "overview",
    products: [],
    customers: [],
    bills: [],
    overview: null,
    alerts: { low: [], exp: [] },
    cash: null,
    suppliers: null,
    reports: null,
    audit: [],
    cart: [],
    cartCustomer: "",
    cartMode: "upi",
    posQuery: "",
    invQuery: "",
    deferredInstall: null,
    waitingWorker: null,
  };

  function toast(msg, kind = "ok") {
    const stack = document.getElementById("toast-stack");
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = msg;
    stack.appendChild(el);
    setTimeout(() => el.remove(), 3600);
  }

  function applyTheme(theme) {
    const t = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", t);
    try { localStorage.setItem(THEME_KEY, t); } catch (_) {}
    const btn = document.getElementById("theme-btn");
    if (btn) btn.textContent = t === "light" ? "Dark Mode" : "Light Mode";
  }

  function updateNetworkPill() {
    const pill = document.getElementById("net-pill");
    if (!pill) return;
    const online = navigator.onLine;
    pill.textContent = online ? "Online" : "Offline";
    pill.className = `pill ${online ? "pill-ok" : "pill-warn"}`;
  }

  function initDemoStore() {
    try {
      const saved = JSON.parse(localStorage.getItem(DEMO_KEY) || "null");
      if (saved && Array.isArray(saved.products)) return saved;
    } catch (_) {}
    return {
      products: DEMO_PRODUCTS.map((p) => ({ ...p })),
      customers: [
        { name: "Ravi Kumar", khata_balance: 320, credit_limit: 2000, phone: "9840112201" },
        { name: "Priya Sharma", khata_balance: 420, credit_limit: 500, phone: "9840112202" },
        { name: "Suresh Patel", khata_balance: 0, credit_limit: 1000, phone: "9840112203" },
      ],
      bills: [
        { bill_id: "INV-2601", customer_name: "Ravi Kumar", payment_mode: "upi", status: "finalized", total: 555, cgst: 13.21, sgst: 13.22 },
      ],
      audit: [
        { event_type: "DEMO_READY", entity_id: "LOCAL", details: "Offline browser sandbox initialized" },
      ],
    };
  }
  function saveDemoStore() {
    if (appState.mode !== "demo") return;
    try {
      localStorage.setItem(DEMO_KEY, JSON.stringify({
        products: appState.products,
        customers: appState.customers,
        bills: appState.bills,
        audit: appState.audit,
      }));
    } catch (_) {}
  }

  async function apiGet(path) {
    const res = await fetch(path, { credentials: "same-origin", headers: { Accept: "application/json" } });
    const data = await res.json().catch(() => ({}));
    if (res.status === 401) {
      appState.mode = "auth";
      renderAppChrome();
      throw new Error("Session expired. Please sign in again.");
    }
    if (!res.ok) throw new Error(data.message || `HTTP ${res.status}`);
    return data;
  }

  async function apiPost(path, payload) {
    const res = await fetch(path, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": appState.csrf || "",
      },
      body: JSON.stringify(payload || {}),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.message || `HTTP ${res.status}`);
    return data;
  }

  async function loadLiveData() {
    const [ov, prods, custs, bills, alerts, cash] = await Promise.all([
      apiGet("/api/overview"),
      apiGet("/api/products"),
      apiGet("/api/customers"),
      apiGet("/api/bills"),
      apiGet("/api/alerts"),
      apiGet("/api/cash"),
    ]);
    appState.overview = ov.data || null;
    appState.products = prods.products || [];
    appState.customers = custs.accounts || custs.customers || [];
    appState.bills = bills.bills || [];
    appState.alerts = {
      low: (alerts.low_stock && alerts.low_stock.alerts) || [],
      exp: (alerts.expiring && alerts.expiring.batches) || [],
    };
    appState.cash = cash;
    if (appState.role === "owner") {
      const [sup, rep, aud] = await Promise.all([
        apiGet("/api/suppliers").catch(() => null),
        apiGet("/api/reports").catch(() => null),
        apiGet("/api/audit").catch(() => ({ logs: [] })),
      ]);
      appState.suppliers = sup;
      appState.reports = rep;
      appState.audit = (aud && (aud.events || aud.logs)) || [];
    }
  }

  function enterDemoMode() {
    const demo = initDemoStore();
    appState.mode = "demo";
    appState.role = "owner";
    appState.shopName = "SuperMart Offline Demo";
    appState.products = demo.products;
    appState.customers = demo.customers;
    appState.bills = demo.bills;
    appState.audit = demo.audit;
    appState.alerts = {
      low: appState.products.filter((p) => p.quantity <= p.reorder_level),
      exp: [],
    };
    renderAppChrome();
    renderView();
    toast("Opened offline demo workspace (stored locally).");
  }

  function renderAppChrome() {
    const authEl = document.getElementById("auth-screen");
    const shellEl = document.getElementById("app-shell");
    if (appState.mode === "auth") {
      authEl.classList.remove("hidden");
      shellEl.classList.add("hidden");
      return;
    }
    authEl.classList.add("hidden");
    shellEl.classList.remove("hidden");
    document.getElementById("sidebar-shop").textContent = appState.shopName;
    const mp = document.getElementById("mode-pill");
    mp.textContent = appState.mode === "live" ? "Live DB" : "Offline Demo";
    mp.className = `pill ${appState.mode === "live" ? "pill-ok" : "pill-warn"}`;
    document.getElementById("role-pill").textContent = appState.role === "owner" ? "Owner" : "Cashier";
    updateNetworkPill();

    const nav = document.getElementById("sidebar-nav");
    nav.innerHTML = NAV_ITEMS.map((it) => {
      const locked = it.ownerOnly && appState.role !== "owner";
      return `<button class="nav-btn ${appState.view === it.id ? "active" : ""}" data-nav="${esc(it.id)}">
        <span>${esc(it.label)}</span>
        ${locked ? `<span class="pill">Lock</span>` : it.id === "pos" && appState.cart.length ? `<span class="pill">${appState.cart.length}</span>` : ""}
      </button>`;
    }).join("");

    const mnav = document.getElementById("mobile-nav");
    mnav.innerHTML = ["overview", "pos", "inventory", "khata", "cash"].map((id) => {
      const lbl = { overview: "Home", pos: "POS", inventory: "Stock", khata: "Khata", cash: "Drawer" }[id];
      return `<button class="${appState.view === id ? "active" : ""}" data-nav="${id}">${lbl}</button>`;
    }).join("");
  }

  function calcCart() {
    let total = 0, taxable = 0, cgst = 0, sgst = 0;
    for (const it of appState.cart) {
      const g = round2(it.qty * it.mrp);
      const r = Number(it.gst_slab || 0);
      const t = r > 0 ? round2(g / (1 + r / 100)) : g;
      const gst = round2(g - t);
      total += g; taxable += t; cgst += round2(gst / 2); sgst += round2(gst - round2(gst / 2));
    }
    return { total: round2(total), taxable: round2(taxable), cgst: round2(cgst), sgst: round2(sgst) };
  }

  function renderView() {
    renderAppChrome();
    const main = document.getElementById("main-view");
    if (appState.view === "overview") main.innerHTML = viewOverview();
    else if (appState.view === "pos") main.innerHTML = viewPOS();
    else if (appState.view === "inventory") main.innerHTML = viewInventory();
    else if (appState.view === "khata") main.innerHTML = viewKhata();
    else if (appState.view === "suppliers") main.innerHTML = appState.role === "owner" ? viewSuppliers() : viewLocked("Suppliers & Payables");
    else if (appState.view === "cash") main.innerHTML = viewCash();
    else if (appState.view === "reports") main.innerHTML = appState.role === "owner" ? viewReports() : viewLocked("GST, P&L & Reports");
    else if (appState.view === "audit") main.innerHTML = appState.role === "owner" ? viewAudit() : viewLocked("Audit Trail");
    else main.innerHTML = viewOverview();
  }

  function viewLocked(title) {
    return `<div class="card stack-sm"><h2>${esc(title)} (Owner Only)</h2><p class="muted">Switch to an Owner account to view financial, supplier, or audit data.</p></div>`;
  }

  function viewOverview() {
    const rev = appState.overview ? (appState.overview.today_kpis || {}).total_revenue || 0 : appState.bills.filter((b) => b.status === "finalized").reduce((s, b) => s + Number(b.total || 0), 0);
    const billsCount = appState.overview ? (appState.overview.today_kpis || {}).total_bills || 0 : appState.bills.filter((b) => b.status === "finalized").length;
    const lowCount = appState.alerts.low.length || appState.products.filter((p) => p.quantity <= p.reorder_level).length;
    const expCount = appState.alerts.exp.length;
    return `
      <div class="view-head row-between">
        <div><h1>${esc(appState.shopName)}</h1><p class="muted">${appState.mode === "live" ? "Connected to live PostgreSQL backend" : "Offline browser demo mode"} &middot; Notification-only reorder alerts</p></div>
        <button class="btn btn-primary btn-sm" data-nav="pos">+ Start Bill</button>
      </div>
      <div class="kpi-grid">
        <div class="card"><div class="kpi-label">Today&rsquo;s Revenue</div><div class="kpi-val">${inr(rev)}</div></div>
        <div class="card"><div class="kpi-label">Finalized Bills</div><div class="kpi-val">${billsCount}</div></div>
        <div class="card"><div class="kpi-label">Active SKUs</div><div class="kpi-val">${appState.products.length}</div></div>
        <div class="card"><div class="kpi-label">Alerts (Alert-Only)</div><div class="kpi-val ${lowCount + expCount > 0 ? "warn-txt" : "ok-txt"}">${lowCount + expCount}</div></div>
      </div>
      <div class="card stack-sm">
        <div class="row-between"><strong>Recent Invoices</strong><button class="btn btn-sm" data-nav="pos">Open POS</button></div>
        <div class="table-wrap"><table class="ops">
          <thead><tr><th>Invoice</th><th>Customer</th><th>Mode</th><th>Total</th><th>Status</th><th class="text-right">Action</th></tr></thead>
          <tbody>
            ${appState.bills.slice(0, 10).map((b) => `<tr>
              <td class="mono">${esc(b.bill_id)}</td>
              <td>${esc(b.customer_name || "Walk-in")}</td>
              <td><span class="pill">${esc(String(b.payment_mode || "").toUpperCase())}</span></td>
              <td class="mono">${inr(b.total)}</td>
              <td><span class="pill ${b.status === "finalized" ? "pill-ok" : "pill-err"}">${esc(b.status)}</span></td>
              <td class="text-right">${b.status === "finalized" && appState.role === "owner" ? `<button class="btn btn-sm" data-action="void-bill" data-id="${esc(b.bill_id)}">Void</button>` : ""}</td>
            </tr>`).join("") || `<tr><td colspan="6" class="muted">No invoices yet.</td></tr>`}
          </tbody>
        </table></div>
      </div>`;
  }

  function viewPOS() {
    const q = appState.posQuery.trim().toLowerCase();
    const list = appState.products.filter((p) => !q || `${p.name} ${p.sku_id} ${p.barcode || ""}`.toLowerCase().includes(q));
    const totals = calcCart();
    return `
      <div class="view-head"><h1>POS Billing</h1><p class="muted">Tap products or scan EAN-13 barcode &middot; Tax-inclusive CGST/SGST auto-split</p></div>
      <div class="pos-layout">
        <div class="stack-sm">
          <div class="card"><input id="pos-q" class="field" placeholder="Search name, SKU, or barcode..." value="${esc(appState.posQuery)}" /></div>
          <div class="pos-grid">
            ${list.slice(0, 24).map((p) => `<button class="pos-card" data-action="add-cart" data-sku="${esc(p.sku_id)}" ${Number(p.quantity) <= 0 ? "disabled" : ""}>
              <div class="row-between"><span class="mono muted">${esc(p.sku_id)}</span><span class="pill ${p.quantity <= p.reorder_level ? "pill-warn" : ""}">${esc(p.quantity)}</span></div>
              <div class="pos-name">${esc(p.name)}</div>
              <div class="row-between"><span class="pos-price mono">${inr(p.mrp)}</span><span class="muted">GST ${esc(p.gst_slab)}%</span></div>
            </button>`).join("")}
          </div>
        </div>
        <div class="card stack-md">
          <div class="row-between"><strong>Current Bill (${appState.cart.length})</strong><button class="btn btn-sm" data-action="clear-cart">Clear</button></div>
          <select id="cart-customer" class="field">
            <option value="">Walk-in Customer</option>
            ${appState.customers.map((c) => `<option value="${esc(c.name)}" ${appState.cartCustomer === c.name ? "selected" : ""}>${esc(c.name)} (Due ${inr(c.khata_balance || 0)})</option>`).join("")}
          </select>
          <div class="stack-sm">
            ${appState.cart.map((it) => `<div class="sub-card row-between">
              <div class="min-w-0"><div class="truncate"><strong>${esc(it.name)}</strong></div><div class="muted mono">${inr(it.mrp)} &times; ${it.qty}</div></div>
              <div class="row-gap">
                <button class="btn btn-sm" data-action="cart-step" data-sku="${esc(it.sku_id)}" data-delta="-1">&minus;</button>
                <span class="mono">${it.qty}</span>
                <button class="btn btn-sm" data-action="cart-step" data-sku="${esc(it.sku_id)}" data-delta="1">+</button>
              </div>
            </div>`).join("") || `<p class="muted">Cart is empty.</p>`}
          </div>
          <div class="stack-sm mono">
            <div class="row-between"><span>Taxable</span><span>${inr(totals.taxable)}</span></div>
            <div class="row-between"><span>CGST + SGST</span><span>${inr(totals.cgst + totals.sgst)}</span></div>
            <div class="row-between"><strong>Grand Total</strong><strong>${inr(totals.total)}</strong></div>
          </div>
          <div class="row-gap">
            ${["upi", "cash", "card", "khata"].map((m) => `<button class="chip flex-1 ${appState.cartMode === m ? "active" : ""}" data-action="pay-mode" data-mode="${m}">${m.toUpperCase()}</button>`).join("")}
          </div>
          <button class="btn btn-primary btn-block" data-action="finalize-bill" ${!appState.cart.length ? "disabled" : ""}>Finalize Bill &middot; ${inr(totals.total)}</button>
        </div>
      </div>`;
  }

  function viewInventory() {
    const q = appState.invQuery.trim().toLowerCase();
    const list = appState.products.filter((p) => !q || `${p.name} ${p.sku_id} ${p.barcode || ""} ${p.category || ""}`.toLowerCase().includes(q));
    return `
      <div class="view-head"><h1>Inventory &amp; FEFO</h1><p class="muted">Low-stock alerts are notification-only (no automatic reorder)</p></div>
      <div class="card"><input id="inv-q" class="field" placeholder="Search SKU, product, barcode, category..." value="${esc(appState.invQuery)}" /></div>
      <div class="card table-wrap"><table class="ops">
        <thead><tr><th>Product</th><th>Stock</th><th>MRP</th><th>GST</th><th class="text-right">Actions</th></tr></thead>
        <tbody>
          ${list.map((p) => `<tr>
            <td><strong>${esc(p.name)}</strong><div class="muted mono">${esc(p.sku_id)} &middot; ${esc(p.barcode || "")}</div></td>
            <td class="mono ${p.quantity <= p.reorder_level ? "warn-txt" : ""}">${esc(p.quantity)} ${esc(p.unit)}</td>
            <td class="mono">${inr(p.mrp)}</td>
            <td class="mono">${esc(p.gst_slab)}%</td>
            <td class="text-right row-gap">
              <button class="btn btn-sm" data-action="receive-modal" data-sku="${esc(p.sku_id)}">+ Stock</button>
              <button class="btn btn-sm" data-action="waste-modal" data-sku="${esc(p.sku_id)}">Waste</button>
              ${appState.role === "owner" ? `<button class="btn btn-sm" data-action="md-modal" data-sku="${esc(p.sku_id)}">Markdown</button>` : ""}
            </td>
          </tr>`).join("")}
        </tbody>
      </table></div>`;
  }

  function viewKhata() {
    return `
      <div class="view-head"><h1>Khata &amp; Customers</h1><p class="muted">Free ₹0 wa.me reminder deep links &middot; No loyalty points</p></div>
      <div class="grid-2">
        ${appState.customers.map((c) => {
          const msg = `Namaste ${c.name}, gentle reminder for pending Khata balance of ${inr(c.khata_balance || 0)} at ${appState.shopName}. Thank you!`;
          return `<div class="card stack-sm">
            <div class="row-between"><strong>${esc(c.name)}</strong><span class="pill ${(c.khata_balance || 0) > 0 ? "pill-warn" : "pill-ok"} mono">${inr(c.khata_balance || 0)}</span></div>
            <div class="muted mono">Limit: ${inr(c.credit_limit || 0)} &middot; ${esc(c.phone || "No phone")}</div>
            <div class="row-gap">
              <button class="btn btn-primary btn-sm" data-action="khata-pay-modal" data-name="${esc(c.name)}" data-due="${esc(c.khata_balance || 0)}" ${(c.khata_balance || 0) <= 0 ? "disabled" : ""}>Record Payment</button>
              <a class="btn btn-sm" href="${esc(safeWa(c.phone, msg))}" target="_blank" rel="noopener noreferrer">₹0 wa.me</a>
            </div>
          </div>`;
        }).join("") || `<div class="card muted">No Khata accounts found.</div>`}
      </div>`;
  }

  function viewSuppliers() {
    const payables = (appState.suppliers && appState.suppliers.payables) || [];
    return `
      <div class="view-head"><h1>Suppliers &amp; Payables</h1><p class="muted">Pending distributor balances (owner-only)</p></div>
      <div class="card table-wrap"><table class="ops">
        <thead><tr><th>Supplier</th><th>Balance Due</th><th>Notes</th></tr></thead>
        <tbody>
          ${payables.map((s) => `<tr><td><strong>${esc(s.supplier_name || s.name)}</strong></td><td class="mono warn-txt">${inr(s.pending_amount || s.balance || 0)}</td><td class="muted">${esc(s.phone || "")}</td></tr>`).join("") || `<tr><td colspan="3" class="muted">No pending supplier payables.</td></tr>`}
        </tbody>
      </table></div>`;
  }

  function viewCash() {
    const d = appState.cash && appState.cash.drawer;
    const cl = appState.cash && appState.cash.checklist;
    const tasks = (cl && cl.tasks) || [];
    return `
      <div class="view-head"><h1>Cash Drawer &amp; Shift Checklist</h1><p class="muted">Live counter float and daily operational tasks</p></div>
      <div class="grid-2">
        <div class="card stack-sm"><strong>Cash Drawer Status</strong><p class="muted mono">${d ? esc(JSON.stringify({ status: d.status, expected: d.expected_cash || d.expected_balance || 0 })) : "Open Demo Mode uses local tracking."}</p></div>
        <div class="card stack-sm"><strong>Daily Checklist</strong>
          ${tasks.map((t) => `<label class="sub-card row-gap"><input type="checkbox" data-action="check-task" data-id="${esc(t.task_id || t.id)}" ${t.completed ? "checked" : ""} /><span>${esc(t.task_name || t.title || t.label)}</span></label>`).join("") || `<p class="muted">Connect live DB to sync shift tasks.</p>`}
        </div>
      </div>`;
  }

  function viewReports() {
    const pnl = appState.reports && appState.reports.pnl;
    const gst = appState.reports && appState.reports.gst_itc;
    return `
      <div class="view-head row-between">
        <div><h1>GST, P&amp;L &amp; Reports</h1><p class="muted">Owner-only financial liability and GSTR-1 JSON export</p></div>
        <button class="btn btn-primary btn-sm" data-action="download-gstr1">Download GSTR-1 JSON</button>
      </div>
      <div class="grid-2">
        <div class="card stack-sm"><strong>P&amp;L Summary</strong><div class="mono muted">${pnl ? esc(`Revenue: ${inr(pnl.revenue || pnl.total_revenue || 0)} · Gross Profit: ${inr(pnl.gross_profit || 0)} · Net: ${inr(pnl.net_profit || 0)}`) : "Connect live DB for full P&L breakdown."}</div></div>
        <div class="card stack-sm"><strong>GST Output vs Input ITC</strong><div class="mono muted">${gst ? esc(`Output GST: ${inr(gst.total_output_gst || 0)} · Input ITC: ${inr(gst.total_input_gst || 0)}`) : "Connect live DB for GST reconciliation."}</div></div>
      </div>`;
  }

  function viewAudit() {
    return `
      <div class="view-head"><h1>Immutable Audit Trail</h1><p class="muted">Owner-only security &amp; operations ledger</p></div>
      <div class="card table-wrap"><table class="ops">
        <thead><tr><th>Event</th><th>Entity</th><th>Details</th></tr></thead>
        <tbody>
          ${appState.audit.map((a) => `<tr><td class="mono">${esc(a.event_type || a.action)}</td><td class="mono">${esc(a.entity_id || "")}</td><td>${esc(a.details || "")}</td></tr>`).join("") || `<tr><td colspan="3" class="muted">No audit events recorded.</td></tr>`}
        </tbody>
      </table></div>`;
  }

  function openModal(html) {
    document.getElementById("action-modal-body").innerHTML = html;
    document.getElementById("action-modal").classList.remove("hidden");
  }
  function closeModal() {
    document.getElementById("action-modal").classList.add("hidden");
  }

  function openCmd() {
    const m = document.getElementById("cmd-modal");
    m.classList.remove("hidden");
    const chips = ["low stock", "expiring", "stock atta", "2 Tata Salt", "open drawer", "p&l"];
    document.getElementById("cmd-chips").innerHTML = chips.map((c) => `<button class="chip" data-cmd="${esc(c)}">${esc(c)}</button>`).join("");
    document.getElementById("cmd-input").focus();
  }
  function runCmd(text) {
    const raw = String(text || "").trim();
    const low = raw.toLowerCase();
    document.getElementById("cmd-modal").classList.add("hidden");
    if (!raw) return;
    if (low.includes("low stock")) { appState.view = "inventory"; renderView(); toast("Opened Inventory (alert-only low stock)."); return; }
    if (low.includes("expir")) { appState.view = "inventory"; renderView(); toast("Opened Inventory FEFO view."); return; }
    if (low.includes("drawer")) { appState.view = "cash"; renderView(); return; }
    if (low.includes("p&l") || low.includes("gst")) { appState.view = "reports"; renderView(); return; }
    if (low.startsWith("stock ")) { appState.invQuery = raw.slice(6).trim(); appState.view = "inventory"; renderView(); return; }
    const m = low.match(/^(\d+(?:\.\d+)?)\s+(.+)/);
    if (m) {
      const qty = Number(m[1]);
      const term = m[2].trim();
      const prod = appState.products.find((p) => p.name.toLowerCase().includes(term) || term.split(/\s+/).every((t) => p.name.toLowerCase().includes(t)));
      if (prod && qty > 0) {
        const cur = appState.cart.find((c) => c.sku_id === prod.sku_id);
        if (cur) cur.qty = round2(cur.qty + qty);
        else appState.cart.push({ sku_id: prod.sku_id, name: prod.name, mrp: prod.mrp, gst_slab: prod.gst_slab, qty });
        appState.view = "pos";
        renderView();
        toast(`Added ${qty} × ${prod.name} to POS cart.`);
        return;
      }
    }
    toast(`No matching action for "${raw}".`, "warn");
  }

  async function finalizeBill() {
    if (!appState.cart.length) return;
    if (appState.mode === "live") {
      try {
        const res = await apiPost("/api/bills", {
          customer_name: appState.cartCustomer || null,
          payment_mode: appState.cartMode,
          items: appState.cart.map((c) => ({ sku_id: c.sku_id, qty: c.qty })),
        });
        appState.cart = [];
        toast(res.message || "Bill finalized!");
        await loadLiveData();
        renderView();
      } catch (e) { toast(e.message, "err"); }
      return;
    }
    const totals = calcCart();
    for (const it of appState.cart) {
      const p = appState.products.find((x) => x.sku_id === it.sku_id);
      if (p) p.quantity = round2(Math.max(0, p.quantity - it.qty));
    }
    const id = `INV-${Math.floor(3000 + Math.random() * 6000)}`;
    appState.bills.unshift({ bill_id: id, customer_name: appState.cartCustomer || "Walk-in", payment_mode: appState.cartMode, status: "finalized", total: totals.total, cgst: totals.cgst, sgst: totals.sgst });
    appState.audit.unshift({ event_type: "BILL_FINALIZED", entity_id: id, details: `${appState.cartMode.toUpperCase()} ${inr(totals.total)}` });
    appState.cart = [];
    saveDemoStore();
    renderView();
    toast(`Demo bill ${id} finalized (${inr(totals.total)}).`);
  }

  function downloadJson(filename, obj) {
    const blob = new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = filename; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // Event delegation (ZERO inline onclick handlers — strict CSP!)
  document.addEventListener("click", async (e) => {
    const navBtn = e.target.closest("[data-nav]");
    if (navBtn) {
      appState.view = navBtn.dataset.nav;
      document.getElementById("sidebar").classList.remove("open");
      document.getElementById("drawer-backdrop").classList.remove("open");
      renderView();
      return;
    }
    const cmdChip = e.target.closest("[data-cmd]");
    if (cmdChip) { runCmd(cmdChip.dataset.cmd); return; }

    const actBtn = e.target.closest("[data-action]");
    if (!actBtn) return;
    const act = actBtn.dataset.action;
    if (act === "add-cart") {
      const p = appState.products.find((x) => x.sku_id === actBtn.dataset.sku);
      if (!p) return;
      const cur = appState.cart.find((c) => c.sku_id === p.sku_id);
      if (cur) cur.qty = round2(Math.min(p.quantity, cur.qty + 1));
      else appState.cart.push({ sku_id: p.sku_id, name: p.name, mrp: p.mrp, gst_slab: p.gst_slab, qty: 1 });
      renderView();
    } else if (act === "cart-step") {
      const it = appState.cart.find((c) => c.sku_id === actBtn.dataset.sku);
      if (!it) return;
      it.qty = round2(it.qty + Number(actBtn.dataset.delta));
      if (it.qty <= 0) appState.cart = appState.cart.filter((c) => c.sku_id !== it.sku_id);
      renderView();
    } else if (act === "clear-cart") { appState.cart = []; renderView(); }
    else if (act === "pay-mode") { appState.cartMode = actBtn.dataset.mode; renderView(); }
    else if (act === "finalize-bill") { await finalizeBill(); }
    else if (act === "void-bill") {
      if (appState.mode === "live") {
        try { await apiPost("/api/bills/void", { bill_id: actBtn.dataset.id }); await loadLiveData(); renderView(); toast("Bill voided."); }
        catch (err) { toast(err.message, "err"); }
      } else {
        const b = appState.bills.find((x) => x.bill_id === actBtn.dataset.id);
        if (b) { b.status = "voided"; saveDemoStore(); renderView(); toast("Demo bill voided.", "warn"); }
      }
    } else if (act === "receive-modal") {
      openModal(`<h3>Receive Stock</h3><p class="muted mono">${esc(actBtn.dataset.sku)}</p><input id="m-qty" type="number" min="0.5" step="0.5" value="10" class="field mono" /><div class="row-gap"><button id="m-save" class="btn btn-primary">Save</button><button id="m-cancel" class="btn">Cancel</button></div>`);
      document.getElementById("m-cancel").onclick = closeModal;
      document.getElementById("m-save").onclick = async () => {
        const qty = Number(document.getElementById("m-qty").value);
        if (appState.mode === "live") {
          try { await apiPost("/api/products/receive", { sku_id: actBtn.dataset.sku, qty }); await loadLiveData(); closeModal(); renderView(); toast("Stock updated."); }
          catch (err) { toast(err.message, "err"); }
        } else {
          const p = appState.products.find((x) => x.sku_id === actBtn.dataset.sku);
          if (p && qty > 0) { p.quantity = round2(p.quantity + qty); saveDemoStore(); }
          closeModal(); renderView(); toast("Demo stock updated.");
        }
      };
    } else if (act === "waste-modal") {
      openModal(`<h3>Log Wastage</h3><p class="muted mono">${esc(actBtn.dataset.sku)}</p><input id="m-qty" type="number" min="0.5" step="0.5" value="1" class="field mono" /><input id="m-reason" class="field" value="Damaged pack" /><div class="row-gap"><button id="m-save" class="btn btn-danger">Log</button><button id="m-cancel" class="btn">Cancel</button></div>`);
      document.getElementById("m-cancel").onclick = closeModal;
      document.getElementById("m-save").onclick = async () => {
        const qty = Number(document.getElementById("m-qty").value);
        const reason = document.getElementById("m-reason").value;
        if (appState.mode === "live") {
          try { await apiPost("/api/products/wastage", { sku_id: actBtn.dataset.sku, qty, reason }); await loadLiveData(); closeModal(); renderView(); toast("Wastage logged.", "warn"); }
          catch (err) { toast(err.message, "err"); }
        } else {
          const p = appState.products.find((x) => x.sku_id === actBtn.dataset.sku);
          if (p && qty > 0) { p.quantity = round2(Math.max(0, p.quantity - qty)); saveDemoStore(); }
          closeModal(); renderView(); toast("Demo wastage logged.", "warn");
        }
      };
    } else if (act === "md-modal") {
      openModal(`<h3>Clearance Markdown</h3><p class="muted mono">${esc(actBtn.dataset.sku)}</p><input id="m-pct" type="number" min="1" max="90" value="15" class="field mono" /><div class="row-gap"><button id="m-save" class="btn btn-primary">Apply</button><button id="m-cancel" class="btn">Cancel</button></div>`);
      document.getElementById("m-cancel").onclick = closeModal;
      document.getElementById("m-save").onclick = async () => {
        const discount_pct = Number(document.getElementById("m-pct").value);
        if (appState.mode === "live") {
          try { await apiPost("/api/products/markdown", { sku_id: actBtn.dataset.sku, discount_pct }); await loadLiveData(); closeModal(); renderView(); toast("Markdown applied."); }
          catch (err) { toast(err.message, "err"); }
        } else {
          const p = appState.products.find((x) => x.sku_id === actBtn.dataset.sku);
          if (p && discount_pct > 0 && discount_pct <= 90) { p.mrp = round2(p.mrp * (1 - discount_pct / 100)); saveDemoStore(); }
          closeModal(); renderView(); toast("Demo markdown applied.");
        }
      };
    } else if (act === "khata-pay-modal") {
      openModal(`<h3>Record Khata Payment</h3><p class="muted">${esc(actBtn.dataset.name)}</p><input id="m-amt" type="number" min="1" value="${esc(actBtn.dataset.due)}" class="field mono" /><div class="row-gap"><button id="m-save" class="btn btn-primary">Save</button><button id="m-cancel" class="btn">Cancel</button></div>`);
      document.getElementById("m-cancel").onclick = closeModal;
      document.getElementById("m-save").onclick = async () => {
        const amount = Number(document.getElementById("m-amt").value);
        if (appState.mode === "live") {
          try { await apiPost("/api/khata/payment", { customer_name: actBtn.dataset.name, amount }); await loadLiveData(); closeModal(); renderView(); toast("Payment recorded."); }
          catch (err) { toast(err.message, "err"); }
        } else {
          const c = appState.customers.find((x) => x.name === actBtn.dataset.name);
          if (c && amount > 0) { c.khata_balance = round2(Math.max(0, c.khata_balance - amount)); saveDemoStore(); }
          closeModal(); renderView(); toast("Demo payment recorded.");
        }
      };
    } else if (act === "download-gstr1") {
      if (appState.mode === "live") {
        try { const res = await apiGet("/api/reports/gstr1"); downloadJson("GSTR1_live.json", res); toast("Downloaded GSTR-1 JSON."); }
        catch (err) { toast(err.message, "err"); }
      } else {
        downloadJson("GSTR1_demo.json", { mode: "demo", b2cs: appState.bills });
        toast("Downloaded demo GSTR-1 JSON.");
      }
    }
  });

  document.addEventListener("input", (e) => {
    if (e.target.id === "pos-q") { appState.posQuery = e.target.value; renderView(); const n = document.getElementById("pos-q"); if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); } }
    if (e.target.id === "inv-q") { appState.invQuery = e.target.value; renderView(); const n = document.getElementById("inv-q"); if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); } }
  });
  document.addEventListener("change", async (e) => {
    if (e.target.id === "cart-customer") appState.cartCustomer = e.target.value;
    if (e.target.dataset.action === "check-task" && appState.mode === "live") {
      try { await apiPost("/api/checklist/toggle", { task_id: Number(e.target.dataset.id), completed: e.target.checked }); toast("Checklist updated."); }
      catch (err) { toast(err.message, "err"); }
    }
  });

  // Auth tab switching (Log In vs Sign Up — unified with Telegram shops table)
  function setAuthTab(tab) {
    const isSignup = tab === "signup";
    const loginForm = document.getElementById("login-form");
    const signupForm = document.getElementById("signup-form");
    const tabLogin = document.getElementById("tab-login");
    const tabSignup = document.getElementById("tab-signup");
    if (!loginForm || !signupForm) return;
    loginForm.classList.toggle("hidden", isSignup);
    signupForm.classList.toggle("hidden", !isSignup);
    tabLogin.classList.toggle("active", !isSignup);
    tabSignup.classList.toggle("active", isSignup);
    tabLogin.setAttribute("aria-selected", String(!isSignup));
    tabSignup.setAttribute("aria-selected", String(isSignup));
    document.getElementById("login-error").classList.add("hidden");
    document.getElementById("signup-error").classList.add("hidden");
    const focusEl = document.getElementById(isSignup ? "signup-shop" : "login-shop");
    if (focusEl) focusEl.focus();
  }

  document.addEventListener("click", (e) => {
    const tabBtn = e.target.closest("[data-auth-tab]");
    if (tabBtn) {
      setAuthTab(tabBtn.dataset.authTab);
    }
  });

  // Static shell bindings
  document.getElementById("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("login-error");
    errEl.classList.add("hidden");
    try {
      const data = await apiPost("/api/auth/login", {
        shop_name: document.getElementById("login-shop").value.trim(),
        password: document.getElementById("login-pwd").value,
      });
      appState.mode = "live";
      appState.shopName = data.shop_name;
      appState.role = data.role;
      appState.csrf = data.csrf_token;
      document.getElementById("login-pwd").value = "";
      await loadLiveData();
      renderView();
      toast(`Signed into ${data.shop_name}. Same login works on Telegram!`);
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    }
  });

  document.getElementById("signup-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("signup-error");
    errEl.classList.add("hidden");
    const shopName = document.getElementById("signup-shop").value.trim();
    const password = document.getElementById("signup-pwd").value;
    const confirmPassword = document.getElementById("signup-pwd-confirm").value;
    const shopAddress = document.getElementById("signup-addr").value.trim();
    const shopGstin = document.getElementById("signup-gstin").value.trim().toUpperCase();

    if (password.length < 6) {
      errEl.textContent = "Password must be at least 6 characters long.";
      errEl.classList.remove("hidden");
      return;
    }
    if (password !== confirmPassword) {
      errEl.textContent = "Passwords do not match.";
      errEl.classList.remove("hidden");
      return;
    }
    try {
      const data = await apiPost("/api/auth/signup", {
        shop_name: shopName,
        password,
        confirm_password: confirmPassword,
        shop_address: shopAddress || null,
        shop_gstin: shopGstin || null,
      });
      appState.mode = "live";
      appState.shopName = data.shop_name;
      appState.role = data.role;
      appState.csrf = data.csrf_token;
      document.getElementById("signup-pwd").value = "";
      document.getElementById("signup-pwd-confirm").value = "";
      await loadLiveData();
      renderView();
      toast(`Shop "${data.shop_name}" created! Use the same login in Telegram too.`);
    } catch (err) {
      if (String(err.message || "").toLowerCase().includes("already exists")) {
        document.getElementById("login-shop").value = shopName;
      }
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    }
  });
  document.getElementById("demo-mode-btn").addEventListener("click", enterDemoMode);
  document.getElementById("drawer-open").addEventListener("click", () => { document.getElementById("sidebar").classList.add("open"); document.getElementById("drawer-backdrop").classList.add("open"); });
  document.getElementById("drawer-close").addEventListener("click", () => { document.getElementById("sidebar").classList.remove("open"); document.getElementById("drawer-backdrop").classList.remove("open"); });
  document.getElementById("drawer-backdrop").addEventListener("click", () => { document.getElementById("sidebar").classList.remove("open"); document.getElementById("drawer-backdrop").classList.remove("open"); });
  document.getElementById("theme-btn").addEventListener("click", () => applyTheme(document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light"));
  document.getElementById("logout-btn").addEventListener("click", async () => {
    if (appState.mode === "live") await apiPost("/api/auth/logout", {}).catch(() => {});
    appState.mode = "auth"; appState.csrf = ""; appState.cart = []; renderAppChrome();
  });
  document.getElementById("refresh-btn").addEventListener("click", async () => {
    if (appState.mode === "live") { try { await loadLiveData(); renderView(); toast("Synced with live DB."); } catch (err) { toast(err.message, "err"); } }
    else renderView();
  });
  document.getElementById("quick-pos-btn").addEventListener("click", () => { appState.view = "pos"; renderView(); });
  document.getElementById("cmd-open-btn").addEventListener("click", openCmd);
  document.getElementById("cmd-close-btn").addEventListener("click", () => document.getElementById("cmd-modal").classList.add("hidden"));
  document.getElementById("cmd-run-btn").addEventListener("click", () => runCmd(document.getElementById("cmd-input").value));
  document.getElementById("cmd-input").addEventListener("keydown", (e) => { if (e.key === "Enter") runCmd(e.target.value); });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); if (appState.mode !== "auth") openCmd(); }
    else if (e.key === "Escape") { document.getElementById("cmd-modal").classList.add("hidden"); closeModal(); }
  });
  document.getElementById("install-btn").addEventListener("click", async () => {
    if (!appState.deferredInstall) return;
    appState.deferredInstall.prompt();
    await appState.deferredInstall.userChoice.catch(() => {});
    appState.deferredInstall = null;
    document.getElementById("install-btn").classList.add("hidden");
  });
  document.getElementById("sw-reload-btn").addEventListener("click", () => {
    if (appState.waitingWorker) appState.waitingWorker.postMessage({ type: "SKIP_WAITING" });
  });

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    appState.deferredInstall = e;
    document.getElementById("install-btn").classList.remove("hidden");
  });
  window.addEventListener("online", updateNetworkPill);
  window.addEventListener("offline", updateNetworkPill);

  // Register Service Worker cleanly
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).then((reg) => {
        if (reg.waiting) {
          appState.waitingWorker = reg.waiting;
          document.getElementById("sw-update-banner").classList.remove("hidden");
        }
        reg.addEventListener("updatefound", () => {
          const nw = reg.installing;
          if (!nw) return;
          nw.addEventListener("statechange", () => {
            if (nw.state === "installed" && navigator.serviceWorker.controller) {
              appState.waitingWorker = nw;
              document.getElementById("sw-update-banner").classList.remove("hidden");
            }
          });
        });
      }).catch(() => {});
      let refreshed = false;
      navigator.serviceWorker.addEventListener("controllerchange", () => {
        if (!refreshed) { refreshed = true; window.location.reload(); }
      });
    });
  }

  // Boot: restore theme, hash route, and existing server session if present
  try { applyTheme(localStorage.getItem(THEME_KEY) || "dark"); } catch (_) { applyTheme("dark"); }
  const initialHash = (window.location.hash || "").replace(/^#/, "");
  if (NAV_ITEMS.some((i) => i.id === initialHash)) appState.view = initialHash;
  if (initialHash === "signup") setAuthTab("signup");

  fetch("/api/auth/me", { credentials: "same-origin" })
    .then((r) => (r.ok ? r.json() : null))
    .then(async (me) => {
      if (me && me.authenticated) {
        appState.mode = "live";
        appState.shopName = me.shop_name;
        appState.role = me.role;
        appState.csrf = me.csrf_token;
        await loadLiveData();
        renderView();
      } else {
        renderAppChrome();
      }
    })
    .catch(() => renderAppChrome());
})();
