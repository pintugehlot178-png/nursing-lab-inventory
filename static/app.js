const state = {
  activeTab: "dashboard",
  user: window.CURRENT_USER || { role: "tutor", full_name: "", assigned_labs: [] },
  labs: [],
  allItems: [],
  filteredStockItems: [],
  stockInEntries: [],
  issues: [],
  damageLogs: [],
  auditSchedule: null,
  reportPresets: [],
  quickLabTargetSelectId: null,
};

const TODAY = new Date().toISOString().slice(0, 10);
const CURRENT_YEAR = new Date().getFullYear();

const REPORT_CONFIG = {
  consolidated_qty: {
    title: "Consolidated Equipment Summary (Clubbed Qty Only)",
    defaultCols: ["item_name", "total_qty"],
    columns: [
      { key: "item_name", label: "Equipment / Item Name" },
      { key: "total_qty", label: "Total Qty", num: true },
      { key: "record_count", label: "Entries Clubbed", num: true },
      { key: "labs", label: "Labs" },
      { key: "item_codes", label: "Item Codes" },
    ],
    statuses: [
      { value: "Available", label: "Available" },
      { value: "In_Use", label: "In_Use" },
      { value: "Damaged", label: "Damaged" },
      { value: "Condemned", label: "Condemned" },
    ],
    usesDates: false,
  },
  labels: {
    title: "Auto-Generated Lab Instrument Barcode Labels",
    defaultCols: [],
    columns: [],
    statuses: [
      { value: "Available", label: "Available" },
      { value: "In_Use", label: "In_Use" },
      { value: "Damaged", label: "Damaged" },
    ],
    usesDates: false,
  },
  stock: {
    title: "Custom Stock & Expiry Alert Report",
    defaultCols: ["item_code", "item_name", "lab_name", "available_qty", "min_qty", "status", "alert_flag"],
    columns: [
      { key: "item_code", label: "Item Code" },
      { key: "item_name", label: "Item Name" },
      { key: "lab_name", label: "Lab" },
      { key: "type_label", label: "Type" },
      { key: "available_qty", label: "Available Qty", num: true },
      { key: "min_qty", label: "Min Qty", num: true },
      { key: "status", label: "Status" },
      { key: "nearest_expiry", label: "Nearest Expiry" },
      { key: "alert_flag", label: "Alert Flag" },
      { key: "notes", label: "Notes" },
    ],
    statuses: [
      { value: "Available", label: "Available" },
      { value: "In_Use", label: "In_Use" },
      { value: "Damaged", label: "Damaged" },
      { value: "Condemned", label: "Condemned" },
    ],
    usesDates: false,
  },
  issues: {
    title: "Custom Issue & Return Register",
    defaultCols: ["issue_date", "lab_name", "course_batch", "item_code", "item_name", "qty_issued", "qty_returned", "return_status", "coordinator_name"],
    columns: [
      { key: "issue_date", label: "Date" },
      { key: "lab_name", label: "Lab" },
      { key: "course_batch", label: "Course / Batch" },
      { key: "faculty_or_group", label: "Faculty / Group" },
      { key: "item_code", label: "Item Code" },
      { key: "item_name", label: "Item Name" },
      { key: "qty_issued", label: "Issued", num: true },
      { key: "qty_returned", label: "Returned", num: true },
      { key: "qty_used", label: "Used", num: true },
      { key: "return_status", label: "Return Status" },
      { key: "coordinator_name", label: "Coordinator" },
    ],
    statuses: [
      { value: "Issued", label: "Issued" },
      { value: "Returned", label: "Returned" },
      { value: "Damaged/Missing", label: "Damaged/Missing" },
    ],
    usesDates: true,
  },
  damage_audit: {
    title: "Custom Damage & Bi-Annual Audit Report",
    defaultCols: ["log_date", "log_type", "audit_cycle", "lab_name", "item_code", "item_name", "qty_affected", "cost", "remarks", "logged_by"],
    columns: [
      { key: "log_date", label: "Date" },
      { key: "log_type", label: "Log Type" },
      { key: "audit_cycle", label: "Audit Cycle" },
      { key: "lab_name", label: "Lab" },
      { key: "item_code", label: "Item Code" },
      { key: "item_name", label: "Item Name" },
      { key: "qty_affected", label: "Qty Affected", num: true },
      { key: "cost", label: "Cost", num: true },
      { key: "remarks", label: "Remarks" },
      { key: "logged_by", label: "Logged By" },
    ],
    statuses: [
      { value: "Damage", label: "Damage" },
      { value: "Repair", label: "Repair" },
      { value: "Condemn", label: "Condemn" },
      { value: "Audit_Check", label: "Audit_Check" },
    ],
    usesDates: true,
  },
};

/* Offline Code 39 SVG Barcode Generator (Zero External Dependencies) */
const CODE39_MAP = {
  "0": "nnnwwnwnn", "1": "wnnwnnnnw", "2": "nnwwnnnnw", "3": "wnwwnnnnn",
  "4": "nnnwwnnnw", "5": "wnnwwnnnn", "6": "nnwwwnnnn", "7": "nnnwnnwnw",
  "8": "wnnwnnwnn", "9": "nnwwnnwnn", "A": "wnnnnwnnw", "B": "nnwnnwnnw",
  "C": "wnwnnwnnn", "D": "nnnnwwnnw", "E": "wnnnwwnnn", "F": "nnwnwwnnn",
  "G": "nnnnnwwnw", "H": "wnnnnwwnn", "I": "nnwnnwwnn", "J": "nnnnwwwnn",
  "K": "wnnnnnnww", "L": "nnwnnnnww", "M": "wnwnnnnwn", "N": "nnnnwnnww",
  "O": "wnnnwnnwn", "P": "nnwnwnnwn", "Q": "nnnnnnwww", "R": "wnnnnnwwn",
  "S": "nnwnnnwwn", "T": "nnnnwnwwn", "U": "wwnnnnnnw", "V": "nwwnnnnnw",
  "W": "wwwnnnnnn", "X": "nwnnwnnnw", "Y": "wwnnwnnnn", "Z": "nwwnwnnnn",
  "-": "nwnnnnwnw", ".": "wwnnnnwnn", " ": "nwwnnnwnn", "$": "nwnwnwnnn",
  "/": "nwnwnnnwn", "+": "nwnnnwnwn", "%": "nnnwnwnwn", "*": "nwnnwnwnn",
};

function generateBarcodeSvg(rawCode) {
  const clean = `*${String(rawCode || "").toUpperCase().replace(/[^0-9A-Z\-. $/+%]/g, "-")}*`;
  let x = 0;
  const rects = [];
  for (let i = 0; i < clean.length; i++) {
    const pattern = CODE39_MAP[clean[i]] || CODE39_MAP["-"];
    for (let j = 0; j < 9; j++) {
      const w = pattern[j] === "w" ? 3 : 1;
      if (j % 2 === 0) {
        rects.push(`<rect x="${x}" y="0" width="${w}" height="32" fill="#0f172a"/>`);
      }
      x += w;
    }
    x += 1; // inter-character gap
  }
  return `<svg class="barcode-svg" viewBox="0 0 ${x} 32" preserveAspectRatio="none" aria-label="${escapeHtml(rawCode)}">${rects.join("")}</svg>`;
}

function escapeHtml(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(msg, type = "success") {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = `toast show ${type}`;
  clearTimeout(el._timer);
  el._timer = setTimeout(() => {
    el.className = "toast";
  }, 3000);
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (res.status === 401) {
    window.location.href = "/login";
    throw new Error("Session expired. Redirecting to login...");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

function syncCoordinatorInputs() {
  const name = state.user?.full_name || localStorage.getItem("nursing_lab_coordinator") || "";
  if (!name) return;
  ["stockInBy", "issueCoordinator", "damageBy"].forEach((id) => {
    const el = document.getElementById(id);
    if (el && !el.value) el.value = name;
  });
}

function setDefaultDates() {
  ["stockInDate", "issueDate", "damageDate"].forEach((id) => {
    const el = document.getElementById(id);
    if (el && !el.value) el.value = TODAY;
  });
}

/* ==================== LABS REFRESH & (+) ADD LAB ==================== */

async function loadLabs() {
  const data = await apiFetch("/api/labs");
  state.labs = data.labs;
  populateAllLabDropdowns();
  renderTutorLabCheckboxes();
}

function populateAllLabDropdowns() {
  document.querySelectorAll("select.lab-dropdown").forEach((sel) => {
    const prev = sel.value;
    const allLabel = sel.dataset.allLabel;
    let html = allLabel ? `<option value="">${escapeHtml(allLabel)}</option>` : "";
    html += state.labs
      .map((l) => `<option value="${escapeHtml(l.lab_name)}">${escapeHtml(l.lab_name)}</option>`)
      .join("");
    sel.innerHTML = html;
    if (prev && [...sel.options].some((o) => o.value === prev)) {
      sel.value = prev;
    } else if (!allLabel && state.labs.length) {
      sel.value = state.labs[0].lab_name;
    }
  });
}

function openQuickAddLabModal(targetSelectId = null) {
  state.quickLabTargetSelectId = targetSelectId;
  document.getElementById("quickLabForm").reset();
  document.getElementById("quickLabModal").classList.remove("hidden");
  setTimeout(() => document.getElementById("quickLabName").focus(), 20);
}

function closeQuickAddLabModal() {
  document.getElementById("quickLabModal").classList.add("hidden");
}

/* ==================== TAB NAVIGATION ==================== */

function switchTab(tabName) {
  state.activeTab = tabName;
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    const active = btn.dataset.tab === tabName;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `tab-${tabName}`);
  });

  const focusMap = {
    stock: "stockSearch",
    "stock-in": "stockInItemSearch",
    issue: "issueItemSearch",
    damage: "damageItemSearch",
    reports: "reportSearchQ",
  };
  if (tabName === "reports") {
    initReportsTabIfNeeded();
  }
  const target = document.getElementById(focusMap[tabName]);
  if (target) setTimeout(() => target.focus(), 20);
}

/* ==================== SEARCHABLE ITEM PICKER ==================== */

function setupItemPicker(pickerId, searchInputId, hiddenIdInputId, nextFocusId, onSelectCallback) {
  const container = document.getElementById(pickerId);
  const input = document.getElementById(searchInputId);
  const hidden = document.getElementById(hiddenIdInputId);
  const menu = container.querySelector(".picker-menu");
  let highlightedIndex = 0;
  let currentMatches = [];

  function renderMenu(filterText = "") {
    const q = filterText.trim().toLowerCase();
    currentMatches = state.allItems.filter((it) => {
      if (!q) return true;
      return (
        it.item_code.toLowerCase().includes(q) ||
        it.item_name.toLowerCase().includes(q) ||
        it.lab_name.toLowerCase().includes(q)
      );
    });
    highlightedIndex = 0;

    if (currentMatches.length === 0) {
      menu.innerHTML = `<div class="picker-option muted-text">No matching items found</div>`;
      menu.classList.add("open");
      return;
    }

    menu.innerHTML = currentMatches
      .slice(0, 30)
      .map(
        (it, idx) => `
        <div class="picker-option ${idx === 0 ? "active" : ""}" data-idx="${idx}">
          <span><span class="picker-code">${escapeHtml(it.item_code)}</span> &mdash; ${escapeHtml(it.item_name)}</span>
          <span class="picker-meta">${escapeHtml(it.lab_name)} &middot; Avail: <strong>${it.available_qty}</strong></span>
        </div>`
      )
      .join("");
    menu.classList.add("open");

    menu.querySelectorAll(".picker-option[data-idx]").forEach((opt) => {
      opt.addEventListener("mousedown", (e) => {
        e.preventDefault();
        selectOption(Number(opt.dataset.idx));
      });
    });
  }

  function selectOption(idx) {
    const item = currentMatches[idx];
    if (!item) return;
    hidden.value = item.item_id;
    input.value = `${item.item_code} - ${item.item_name} (Avail: ${item.available_qty})`;
    menu.classList.remove("open");
    if (onSelectCallback) onSelectCallback(item);
    if (nextFocusId) {
      const nextEl = document.getElementById(nextFocusId);
      if (nextEl) {
        nextEl.focus();
        if (nextEl.select) nextEl.select();
      }
    }
  }

  input.addEventListener("focus", () => {
    if (hidden.value) input.select();
    renderMenu(hidden.value ? "" : input.value);
  });

  input.addEventListener("input", () => {
    hidden.value = "";
    renderMenu(input.value);
  });

  input.addEventListener("keydown", (e) => {
    if (!menu.classList.contains("open") && (e.key === "ArrowDown" || e.key === "Enter")) {
      renderMenu(input.value);
      return;
    }
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (currentMatches.length > 0) {
        highlightedIndex = (highlightedIndex + 1) % Math.min(currentMatches.length, 30);
        updateHighlight();
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (currentMatches.length > 0) {
        const len = Math.min(currentMatches.length, 30);
        highlightedIndex = (highlightedIndex - 1 + len) % len;
        updateHighlight();
      }
    } else if (e.key === "Enter") {
      if (menu.classList.contains("open") && currentMatches.length > 0) {
        e.preventDefault();
        const exact = currentMatches.findIndex(
          (it) => it.item_code.toLowerCase() === input.value.trim().toLowerCase()
        );
        selectOption(exact >= 0 ? exact : highlightedIndex);
      }
    } else if (e.key === "Escape") {
      menu.classList.remove("open");
    }
  });

  function updateHighlight() {
    menu.querySelectorAll(".picker-option[data-idx]").forEach((opt, i) => {
      opt.classList.toggle("active", i === highlightedIndex);
      if (i === highlightedIndex) opt.scrollIntoView({ block: "nearest" });
    });
  }

  document.addEventListener("click", (e) => {
    if (!container.contains(e.target)) menu.classList.remove("open");
  });
}

/* ==================== TAB 1: STOCK & DUMMIES ==================== */

async function loadMasterItems() {
  const data = await apiFetch("/api/items");
  state.allItems = data.items;
  updateSummaryCards(data.summary);
}

async function loadStockTable() {
  const params = new URLSearchParams({
    q: document.getElementById("stockSearch").value.trim(),
    lab: document.getElementById("stockLabFilter").value,
    status: document.getElementById("stockStatusFilter").value,
    alert_only: document.getElementById("stockAlertOnly").checked ? "1" : "0",
  });
  const data = await apiFetch(`/api/items?${params.toString()}`);
  state.filteredStockItems = data.items;
  updateSummaryCards(data.summary);
  renderStockTable(data.items);
}

function setTextIfExists(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val;
}

function updateSummaryCards(s) {
  setTextIfExists("statTotalItems", s.total_items);
  setTextIfExists("statTotalUnits", `${s.total_units} total units`);
  setTextIfExists("statIssuedOut", s.currently_issued_out);
  setTextIfExists("statIssuedQty", `${s.currently_issued_qty} units active`);
  setTextIfExists("statAlerts", s.low_stock_alerts);
  setTextIfExists("statAlertsSub", `${s.low_stock_count} low · ${s.expiring_count} expiring ≤60d`);
  setTextIfExists("statDamaged", s.damaged_under_repair);
  setTextIfExists("dashTotalItems", s.total_items);
  setTextIfExists("dashTotalUnits", `${s.total_units} total units`);
  setTextIfExists("dashIssuedOut", s.currently_issued_out);
  setTextIfExists("dashIssuedQty", `${s.currently_issued_qty} units active`);
  setTextIfExists("dashAlerts", s.low_stock_alerts);
  setTextIfExists("dashAlertsSub", `${s.low_stock_count} low · ${s.expiring_count} expiring ≤60d`);
  setTextIfExists("dashDamaged", s.damaged_under_repair);
}

function statusBadge(status) {
  if (status === "Available") return `<span class="badge badge-ok">Available</span>`;
  if (status === "In_Use") return `<span class="badge badge-info">In_Use</span>`;
  if (status === "Damaged") return `<span class="badge badge-danger">Damaged</span>`;
  if (status === "Condemned") return `<span class="badge badge-muted">Condemned</span>`;
  return `<span class="badge badge-muted">${escapeHtml(status)}</span>`;
}

function renderStockTable(items) {
  const tbody = document.getElementById("stockTableBody");
  if (!items.length) {
    tbody.innerHTML = `<tr><td colspan="10" class="muted-text">No items match the selected filters.</td></tr>`;
    return;
  }
  tbody.innerHTML = items
    .map((it) => {
      const rowClass =
        it.alert_level === "red"
          ? "row-alert-red"
          : it.alert_level === "yellow"
          ? "row-alert-yellow"
          : "";
      const alerts = [];
      if (it.is_low_stock) alerts.push(`<span class="badge badge-danger">LOW STOCK</span>`);
      if (it.is_expired) {
        alerts.push(`<span class="badge badge-danger">EXPIRED (${escapeHtml(it.nearest_expiry)})</span>`);
      } else if (it.is_expiring_soon) {
        alerts.push(`<span class="badge badge-warn">EXP ${it.days_to_expiry}d (${escapeHtml(it.nearest_expiry)})</span>`);
      } else if (it.nearest_expiry) {
        alerts.push(`<span class="muted-text">${escapeHtml(it.nearest_expiry)}</span>`);
      }

      return `
        <tr class="${rowClass}">
          <td class="code-cell">${escapeHtml(it.item_code)}</td>
          <td><strong>${escapeHtml(it.item_name)}</strong></td>
          <td>${escapeHtml(it.lab_name)}</td>
          <td>${it.is_dummy_or_asset ? "Dummy/Asset" : "Consumable"}</td>
          <td class="num"><strong>${it.available_qty}</strong></td>
          <td class="num muted-text">${it.min_qty}</td>
          <td>${statusBadge(it.status)}</td>
          <td>${alerts.length ? alerts.join(" ") : '<span class="muted-text">—</span>'}</td>
          <td class="muted-text">${escapeHtml(it.notes)}</td>
          <td class="no-print" style="white-space:nowrap">
            <button type="button" class="btn btn-outline btn-sm" onclick="openItemModal(${it.item_id})">Edit</button>
            <button type="button" class="btn btn-danger-outline btn-sm" onclick="deleteItem(${it.item_id}, '${escapeHtml(it.item_code)}', '${escapeHtml(it.item_name).replace(/'/g, "\\'")}')">Delete</button>
          </td>
        </tr>
      `;
    })
    .join("");
}

function toggleAlertFilter() {
  const cb = document.getElementById("stockAlertOnly");
  cb.checked = !cb.checked;
  loadStockTable();
}

function filterDamagedItems() {
  document.getElementById("stockStatusFilter").value = "Damaged";
  document.getElementById("stockAlertOnly").checked = false;
  loadStockTable();
}

function resetStockFilters() {
  document.getElementById("stockSearch").value = "";
  document.getElementById("stockLabFilter").value = "";
  document.getElementById("stockStatusFilter").value = "";
  document.getElementById("stockAlertOnly").checked = false;
  loadStockTable();
}

function getStockFilterSummary() {
  const lab = document.getElementById("stockLabFilter").value || "All Labs";
  const st = document.getElementById("stockStatusFilter").value || "All Statuses";
  const al = document.getElementById("stockAlertOnly").checked ? "Alerts Only" : "All Items";
  return `Lab: ${lab} | Status: ${st} | Scope: ${al}`;
}

function exportStockCSV() {
  const params = new URLSearchParams({
    q: document.getElementById("stockSearch").value.trim(),
    lab: document.getElementById("stockLabFilter").value,
    status: document.getElementById("stockStatusFilter").value,
    alert_only: document.getElementById("stockAlertOnly").checked ? "1" : "0",
  });
  window.location.href = `/api/export/stock.csv?${params.toString()}`;
}

/* Add / Edit Item Modal with Auto-Generated Code */
async function refreshAutoCode() {
  const lab = document.getElementById("modalLabName").value;
  if (!lab) return;
  try {
    const res = await apiFetch(`/api/items/next_code?lab_name=${encodeURIComponent(lab)}`);
    document.getElementById("modalItemCode").value = res.item_code;
  } catch (err) {
    // ignore if lab unavailable
  }
}

async function openItemModal(itemId = null) {
  const modal = document.getElementById("itemModal");
  const title = document.getElementById("itemModalTitle");
  if (itemId) {
    const it = state.allItems.find((x) => x.item_id === itemId);
    if (!it) return;
    title.textContent = `Edit Item (${it.item_code})`;
    document.getElementById("modalItemId").value = it.item_id;
    document.getElementById("modalLabName").value = it.lab_name;
    document.getElementById("modalItemCode").value = it.item_code;
    document.getElementById("modalItemName").value = it.item_name;
    document.getElementById("modalAvailQty").value = it.available_qty;
    document.getElementById("modalMinQty").value = it.min_qty;
    document.getElementById("modalStatus").value = it.status;
    document.getElementById("modalIsDummy").checked = !!it.is_dummy_or_asset;
    document.getElementById("modalNotes").value = it.notes || "";
    document.getElementById("modalDeleteItemBtn").classList.remove("hidden");
  } else {
    title.textContent = "+ Add New Item";
    document.getElementById("itemModalForm").reset();
    document.getElementById("modalItemId").value = "";
    if (state.labs.length) document.getElementById("modalLabName").value = state.labs[0].lab_name;
    document.getElementById("modalAvailQty").value = 1;
    document.getElementById("modalMinQty").value = 1;
    document.getElementById("modalStatus").value = "Available";
    document.getElementById("modalDeleteItemBtn").classList.add("hidden");
    await refreshAutoCode();
  }
  modal.classList.remove("hidden");
  setTimeout(() => document.getElementById("modalItemName").focus(), 20);
}

function closeItemModal() {
  document.getElementById("itemModal").classList.add("hidden");
}

async function deleteItem(itemId, itemCode, itemName) {
  const msg = `Delete item ${itemCode} (${itemName})?\nThis will also remove its stock-in, issue, and damage/audit history.`;
  if (!window.confirm(msg)) return false;
  try {
    const res = await apiFetch(`/api/items/${itemId}`, { method: "DELETE" });
    showToast(res.message);
    await refreshAll();
    return true;
  } catch (err) {
    showToast(err.message, "error");
    return false;
  }
}

async function deleteModalItem() {
  const id = Number(document.getElementById("modalItemId").value);
  const code = document.getElementById("modalItemCode").value;
  const name = document.getElementById("modalItemName").value;
  if (!id) return;
  const ok = await deleteItem(id, code, name);
  if (ok) closeItemModal();
}

async function deleteLab(labId, labName, itemCount = 0) {
  if (itemCount > 0) {
    const okForce = window.confirm(
      `Lab "${labName}" has ${itemCount} item(s). Deleting this lab will also permanently delete all ${itemCount} item(s) and unassign tutors. Continue?`
    );
    if (!okForce) return;
  } else {
    if (!window.confirm(`Delete lab "${labName}"?`)) return;
  }
  try {
    const res = await apiFetch(`/api/labs/${labId}?force=${itemCount > 0 ? "1" : "0"}`, {
      method: "DELETE",
    });
    showToast(res.message);
    await refreshAll();
    if (!document.getElementById("adminModal")?.classList.contains("hidden")) {
      await loadAdminTutors();
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function deleteSelectedStockLab() {
  const selectedName = document.getElementById("stockLabFilter").value;
  if (!selectedName) {
    openAdminModal();
    return;
  }
  const labObj = state.labs.find((l) => l.lab_name === selectedName);
  if (!labObj) return;
  const itemCount = state.allItems.filter((it) => it.lab_name === selectedName).length;
  await deleteLab(labObj.lab_id, labObj.lab_name, itemCount);
}

/* ==================== TAB 2: STOCK IN ==================== */

async function loadStockInTable() {
  const params = new URLSearchParams({
    q: document.getElementById("stockInFilterQ").value.trim(),
    lab: document.getElementById("stockInFilterLab").value,
    from_date: document.getElementById("stockInFrom").value,
    to_date: document.getElementById("stockInTo").value,
  });
  const data = await apiFetch(`/api/stock_in?${params.toString()}`);
  state.stockInEntries = data.entries;
  const tbody = document.getElementById("stockInTableBody");
  if (!data.entries.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="muted-text">No stock-in records found.</td></tr>`;
    return;
  }
  tbody.innerHTML = data.entries
    .map(
      (e) => `
      <tr>
        <td class="muted-text">#${e.stock_in_id}</td>
        <td>${escapeHtml(e.date_received)}</td>
        <td class="code-cell">${escapeHtml(e.item_code)}</td>
        <td><strong>${escapeHtml(e.item_name)}</strong></td>
        <td>${escapeHtml(e.lab_name)}</td>
        <td class="num"><span class="badge badge-ok">+${e.qty_added}</span></td>
        <td>${escapeHtml(e.invoice_or_po) || '<span class="muted-text">—</span>'}</td>
        <td>${e.expiry_date ? escapeHtml(e.expiry_date) : '<span class="muted-text">—</span>'}</td>
        <td>${escapeHtml(e.entered_by)}</td>
      </tr>`
    )
    .join("");

  const labsBody = document.getElementById("adminLabsBody");
  if (labsBody) {
    if (!data.labs.length) {
      labsBody.innerHTML = `<tr><td colspan="5" class="muted-text">No labs found.</td></tr>`;
    } else {
      labsBody.innerHTML = data.labs
        .map(
          (l) => `
          <tr>
            <td><strong>${escapeHtml(l.lab_name)}</strong></td>
            <td class="code-cell">${escapeHtml(l.lab_code_prefix)}</td>
            <td class="num">${l.item_count ?? 0}</td>
            <td class="muted-text">${escapeHtml(l.created_at || "")}</td>
            <td>
              <button type="button" class="btn btn-danger-outline btn-sm" onclick="deleteLab(${l.lab_id}, '${escapeHtml(l.lab_name).replace(/'/g, "\\'")}', ${l.item_count ?? 0})">Delete</button>
            </td>
          </tr>`
        )
        .join("");
    }
  }
}

function resetStockInFilters() {
  document.getElementById("stockInFilterQ").value = "";
  document.getElementById("stockInFilterLab").value = "";
  document.getElementById("stockInFrom").value = "";
  document.getElementById("stockInTo").value = "";
  loadStockInTable();
}

/* ==================== TAB 3: ISSUE & RETURN ==================== */

async function loadIssuesTable() {
  const params = new URLSearchParams({
    q: document.getElementById("issueFilterQ").value.trim(),
    lab: document.getElementById("issueFilterLab").value,
    status: document.getElementById("issueFilterStatus").value,
    from_date: document.getElementById("issueFrom").value,
    to_date: document.getElementById("issueTo").value,
  });
  const data = await apiFetch(`/api/issues?${params.toString()}`);
  state.issues = data.issues;
  const tbody = document.getElementById("issueTableBody");
  if (!data.issues.length) {
    tbody.innerHTML = `<tr><td colspan="12" class="muted-text">No issue/return entries match filters.</td></tr>`;
    return;
  }
  tbody.innerHTML = data.issues
    .map((r) => {
      const isActive = r.return_status === "Issued";
      let badge = `<span class="badge badge-ok">Returned</span>`;
      if (isActive) badge = `<span class="badge badge-info">Issued</span>`;
      else if (r.return_status === "Damaged/Missing") {
        badge = `<span class="badge badge-danger">Damaged/Missing</span>`;
      }

      return `
        <tr class="${isActive ? "row-active-issue" : ""}">
          <td class="muted-text">#${r.issue_id}</td>
          <td>${escapeHtml(r.issue_date)}</td>
          <td>${escapeHtml(r.lab_name)}</td>
          <td><strong>${escapeHtml(r.course_batch)}</strong></td>
          <td>${escapeHtml(r.faculty_or_group)}</td>
          <td><span class="code-cell">${escapeHtml(r.item_code)}</span> &middot; ${escapeHtml(r.item_name)}</td>
          <td class="num"><strong>${r.qty_issued}</strong></td>
          <td class="num">${r.qty_returned}</td>
          <td class="num">${r.qty_used}</td>
          <td>${badge}</td>
          <td>${escapeHtml(r.coordinator_name)}</td>
          <td class="no-print">
            ${
              isActive
                ? `<button type="button" class="btn btn-primary btn-sm" onclick="openReturnModal(${r.issue_id})">Return / Close</button>`
                : `<span class="muted-text">Closed</span>`
            }
          </td>
        </tr>
      `;
    })
    .join("");
}

function openReturnModal(issueId) {
  const issue = state.issues.find((x) => x.issue_id === issueId);
  if (!issue) return;

  document.getElementById("retIssueId").value = issue.issue_id;
  document.getElementById("retQtyIssued").value = issue.qty_issued;
  document.getElementById("retIsDummy").value = issue.is_dummy_or_asset ? "1" : "0";

  document.getElementById("returnItemSummary").innerHTML = `
    <div><strong>${escapeHtml(issue.item_code)}</strong> &mdash; ${escapeHtml(issue.item_name)}</div>
    <div class="muted-text">Issued: <strong>${issue.qty_issued}</strong> &middot; ${escapeHtml(issue.course_batch)} (${escapeHtml(issue.faculty_or_group)})</div>
  `;

  const retInput = document.getElementById("retQtyReturned");
  const usedInput = document.getElementById("retQtyUsed");
  if (issue.is_dummy_or_asset) {
    retInput.value = issue.qty_issued;
    usedInput.value = 0;
  } else {
    retInput.value = 0;
    usedInput.value = issue.qty_issued;
  }
  document.getElementById("retDamagedMissing").checked = false;
  document.getElementById("returnModal").classList.remove("hidden");
  setTimeout(() => {
    retInput.focus();
    retInput.select();
  }, 20);
}

function closeReturnModal() {
  document.getElementById("returnModal").classList.add("hidden");
}

function resetIssueFilters() {
  document.getElementById("issueFilterQ").value = "";
  document.getElementById("issueFilterLab").value = "";
  document.getElementById("issueFilterStatus").value = "";
  document.getElementById("issueFrom").value = "";
  document.getElementById("issueTo").value = "";
  loadIssuesTable();
}

function getIssueFilterSummary() {
  const from = document.getElementById("issueFrom").value || "Start";
  const to = document.getElementById("issueTo").value || "Today";
  const lab = document.getElementById("issueFilterLab").value || "All Labs";
  const st = document.getElementById("issueFilterStatus").value || "All Statuses";
  return `Date: ${from} to ${to} | Lab: ${lab} | Status: ${st}`;
}

function exportIssuesCSV() {
  const params = new URLSearchParams({
    q: document.getElementById("issueFilterQ").value.trim(),
    lab: document.getElementById("issueFilterLab").value,
    status: document.getElementById("issueFilterStatus").value,
    from_date: document.getElementById("issueFrom").value,
    to_date: document.getElementById("issueTo").value,
  });
  window.location.href = `/api/export/issues.csv?${params.toString()}`;
}

/* ==================== TAB 4: DAMAGE & BI-ANNUAL AUDIT (MAY & NOV) ==================== */

function populateAuditCycleSelects() {
  const yearSel = document.getElementById("auditYearSelect");
  if (!yearSel.options.length) {
    for (let y = CURRENT_YEAR - 1; y <= CURRENT_YEAR + 1; y++) {
      yearSel.innerHTML += `<option value="${y}" ${y === CURRENT_YEAR ? "selected" : ""}>${y}</option>`;
    }
  }
  const monthNow = new Date().getMonth() + 1;
  const defaultCycle = monthNow <= 6 ? `${CURRENT_YEAR}-05` : `${CURRENT_YEAR}-11`;

  const formCycle = document.getElementById("damageAuditCycle");
  formCycle.innerHTML = `
    <option value="${CURRENT_YEAR}-05">May ${CURRENT_YEAR} (1st Bi-Annual Audit)</option>
    <option value="${CURRENT_YEAR}-11">November ${CURRENT_YEAR} (2nd Bi-Annual Audit)</option>
    <option value="">Ad-hoc / Routine Check</option>
  `;
  formCycle.value = defaultCycle;

  const filterCycle = document.getElementById("damageFilterCycle");
  const prevFilter = filterCycle.value;
  filterCycle.innerHTML = `
    <option value="">All Cycles</option>
    <option value="${CURRENT_YEAR}-05">May ${CURRENT_YEAR}</option>
    <option value="${CURRENT_YEAR}-11">Nov ${CURRENT_YEAR}</option>
    <option value="${CURRENT_YEAR - 1}-05">May ${CURRENT_YEAR - 1}</option>
    <option value="${CURRENT_YEAR - 1}-11">Nov ${CURRENT_YEAR - 1}</option>
  `;
  if (prevFilter) filterCycle.value = prevFilter;
}

function cycleBadge(info) {
  if (info.status === "Completed") return `<span class="badge badge-ok">Completed (${escapeHtml(info.last_date || "")})</span>`;
  if (info.status === "Overdue") return `<span class="badge badge-danger">Overdue</span>`;
  if (info.status === "Due Now") return `<span class="badge badge-warn">Due Now</span>`;
  return `<span class="badge badge-muted">Upcoming</span>`;
}

async function loadBiAnnualAuditSchedule() {
  const year = document.getElementById("auditYearSelect").value || CURRENT_YEAR;
  const data = await apiFetch(`/api/audit_schedule?year=${year}`);
  state.auditSchedule = data;

  const grid = document.getElementById("biannualGrid");
  grid.innerHTML = data.schedule
    .map(
      (row) => `
      <div class="biannual-lab-card">
        <div class="biannual-lab-head">
          <span>${escapeHtml(row.lab_name)}</span>
          <span class="muted-text">${row.item_count} items</span>
        </div>
        <div class="biannual-cycle-row">
          <span><strong>May ${data.year}:</strong> ${cycleBadge(row.may)}</span>
          ${
            row.may.status !== "Completed" && row.item_count > 0
              ? `<button type="button" class="btn btn-outline btn-sm" onclick="completeLabAudit('${escapeHtml(row.lab_name)}','${data.may_cycle}')">Verify May</button>`
              : ""
          }
        </div>
        <div class="biannual-cycle-row">
          <span><strong>Nov ${data.year}:</strong> ${cycleBadge(row.november)}</span>
          ${
            row.november.status !== "Completed" && row.item_count > 0
              ? `<button type="button" class="btn btn-outline btn-sm" onclick="completeLabAudit('${escapeHtml(row.lab_name)}','${data.nov_cycle}')">Verify Nov</button>`
              : ""
          }
        </div>
      </div>`
    )
    .join("");

  const banner = document.getElementById("auditBanner");
  if (banner) {
    if (data.pending_current > 0) {
      banner.innerHTML = `
        <span><strong>Bi-Annual Audit Alert:</strong> ${data.pending_current} May/November physical audit cycle(s) currently due or overdue for your lab(s).</span>
        <button type="button" class="btn btn-outline btn-sm" onclick="switchTab('damage')">Open Audit Schedule</button>
      `;
      banner.classList.remove("hidden");
    } else {
      banner.classList.add("hidden");
    }
  }
}

async function completeLabAudit(labName, auditCycle) {
  try {
    const res = await apiFetch("/api/audit_schedule/complete_lab", {
      method: "POST",
      body: JSON.stringify({
        lab_name: labName,
        audit_cycle: auditCycle,
        logged_by: state.user?.full_name || "",
      }),
    });
    showToast(res.message);
    await refreshAll();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function loadDamageTable() {
  const params = new URLSearchParams({
    q: document.getElementById("damageFilterQ").value.trim(),
    lab: document.getElementById("damageFilterLab").value,
    log_type: document.getElementById("damageFilterType").value,
    audit_cycle: document.getElementById("damageFilterCycle").value,
    from_date: document.getElementById("damageFrom").value,
    to_date: document.getElementById("damageTo").value,
  });
  const data = await apiFetch(`/api/damage_audit?${params.toString()}`);
  state.damageLogs = data.logs;
  const tbody = document.getElementById("damageTableBody");
  if (!data.logs.length) {
    tbody.innerHTML = `<tr><td colspan="10" class="muted-text">No damage or audit records found.</td></tr>`;
    return;
  }
  tbody.innerHTML = data.logs
    .map((d) => {
      let badge = `<span class="badge badge-muted">${escapeHtml(d.log_type)}</span>`;
      if (d.log_type === "Damage") badge = `<span class="badge badge-danger">Damage</span>`;
      else if (d.log_type === "Repair") badge = `<span class="badge badge-ok">Repair</span>`;
      else if (d.log_type === "Condemn") badge = `<span class="badge badge-warn">Condemn</span>`;
      else if (d.log_type === "Audit_Check") badge = `<span class="badge badge-info">Audit_Check</span>`;

      return `
        <tr>
          <td class="muted-text">#${d.log_id}</td>
          <td>${escapeHtml(d.log_date)}</td>
          <td>${badge}</td>
          <td>${d.audit_cycle ? `<span class="badge badge-muted">${escapeHtml(d.audit_cycle)}</span>` : '<span class="muted-text">—</span>'}</td>
          <td>${escapeHtml(d.lab_name)}</td>
          <td><span class="code-cell">${escapeHtml(d.item_code)}</span> &middot; ${escapeHtml(d.item_name)}</td>
          <td class="num"><strong>${d.qty_affected}</strong></td>
          <td class="num">${Number(d.cost || 0).toFixed(2)}</td>
          <td>${escapeHtml(d.remarks) || '<span class="muted-text">—</span>'}</td>
          <td>${escapeHtml(d.logged_by)}</td>
        </tr>
      `;
    })
    .join("");
}

function resetDamageFilters() {
  document.getElementById("damageFilterQ").value = "";
  document.getElementById("damageFilterLab").value = "";
  document.getElementById("damageFilterType").value = "";
  document.getElementById("damageFilterCycle").value = "";
  document.getElementById("damageFrom").value = "";
  document.getElementById("damageTo").value = "";
  loadDamageTable();
}

function getDamageFilterSummary() {
  const from = document.getElementById("damageFrom").value || "Start";
  const to = document.getElementById("damageTo").value || "Today";
  const lab = document.getElementById("damageFilterLab").value || "All Labs";
  const lt = document.getElementById("damageFilterType").value || "All Types";
  return `Date: ${from} to ${to} | Lab: ${lab} | Log Type: ${lt}`;
}

function exportDamageCSV() {
  const params = new URLSearchParams({
    q: document.getElementById("damageFilterQ").value.trim(),
    lab: document.getElementById("damageFilterLab").value,
    log_type: document.getElementById("damageFilterType").value,
    audit_cycle: document.getElementById("damageFilterCycle").value,
    from_date: document.getElementById("damageFrom").value,
    to_date: document.getElementById("damageTo").value,
  });
  window.location.href = `/api/export/damage.csv?${params.toString()}`;
}

/* ==================== DEDICATED REPORTS TAB & BARCODE LABELS ==================== */

async function selectReportType(rtype, selectedCols = null) {
  document.getElementById("reportTypeSelect").value = rtype;
  document.querySelectorAll(".report-pill").forEach((pill) => {
    pill.classList.toggle("active", pill.dataset.rtype === rtype);
  });
  syncReportControlsForType(rtype, selectedCols);
  await renderReportPreview();
}

async function openReportType(initialType = "consolidated_qty") {
  switchTab("reports");
  await loadReportPresets();
  await selectReportType(initialType);
}

async function initReportsTabIfNeeded() {
  if (!state.reportPresets.length) {
    await loadReportPresets();
  }
  const currentType = document.getElementById("reportTypeSelect").value || "consolidated_qty";
  await selectReportType(currentType);
}

async function loadReportPresets() {
  const data = await apiFetch("/api/reports/presets");
  state.reportPresets = data.presets;
  const sel = document.getElementById("reportPresetSelect");
  sel.innerHTML = `<option value="">-- Load Saved Preset --</option>` +
    data.presets
      .map((p) => `<option value="${p.preset_id}">${escapeHtml(p.preset_name)}</option>`)
      .join("");
}

function syncReportControlsForType(type, selectedCols = null) {
  const cfg = REPORT_CONFIG[type];
  const stSel = document.getElementById("reportStatusFilter");
  stSel.innerHTML = `<option value="">All</option>` +
    cfg.statuses.map((s) => `<option value="${s.value}">${escapeHtml(s.label)}</option>`).join("");

  document.getElementById("reportDateFromWrap").classList.toggle("hidden", !cfg.usesDates);
  document.getElementById("reportDateToWrap").classList.toggle("hidden", !cfg.usesDates);

  const isLabels = type === "labels";
  document.getElementById("reportColumnsBar").classList.toggle("hidden", isLabels);
  document.getElementById("labelOptionsBar").classList.toggle("hidden", !isLabels);
  document.getElementById("reportExportCsvBtn").classList.toggle("hidden", isLabels);

  if (!isLabels) {
    const activeCols = selectedCols || cfg.defaultCols;
    document.getElementById("reportColumnChecks").innerHTML = cfg.columns
      .map(
        (c) => `
        <label class="checkbox-inline">
          <input type="checkbox" class="report-col-cb" value="${c.key}" ${activeCols.includes(c.key) ? "checked" : ""} />
          <span>${escapeHtml(c.label)}</span>
        </label>`
      )
      .join("");
    document.querySelectorAll(".report-col-cb").forEach((cb) => {
      cb.addEventListener("change", renderReportPreview);
    });
  }
}

function getSelectedReportColumns() {
  const checked = [...document.querySelectorAll(".report-col-cb:checked")].map((c) => c.value);
  if (checked.length > 0) return checked;
  const type = document.getElementById("reportTypeSelect").value;
  return REPORT_CONFIG[type].defaultCols;
}

async function fetchReportData() {
  const type = document.getElementById("reportTypeSelect").value;
  const lab = document.getElementById("reportLabFilter").value;
  const status = document.getElementById("reportStatusFilter").value;
  const fromDate = document.getElementById("reportFromDate").value;
  const toDate = document.getElementById("reportToDate").value;
  const q = document.getElementById("reportSearchQ").value.trim();

  if (type === "consolidated_qty") {
    const p = new URLSearchParams({ lab, status, q });
    const res = await apiFetch(`/api/reports/consolidated_qty?${p.toString()}`);
    return res.rows;
  }
  if (type === "stock" || type === "labels") {
    const p = new URLSearchParams({ lab, status, q });
    const res = await apiFetch(`/api/items?${p.toString()}`);
    return res.items;
  }
  if (type === "issues") {
    const p = new URLSearchParams({ lab, status, from_date: fromDate, to_date: toDate, q });
    const res = await apiFetch(`/api/issues?${p.toString()}`);
    return res.issues;
  }
  if (type === "damage_audit") {
    const p = new URLSearchParams({ lab, log_type: status, from_date: fromDate, to_date: toDate, q });
    const res = await apiFetch(`/api/damage_audit?${p.toString()}`);
    return res.logs;
  }
  return [];
}

function buildReportHtml(type, rows) {
  const cfg = REPORT_CONFIG[type];
  if (type === "labels") {
    const mode = document.querySelector("input[name='labelCountMode']:checked")?.value || "per_item";
    const cols = document.getElementById("labelGridCols").value || "3";
    const expanded = [];
    rows.forEach((it) => {
      const copies = mode === "per_qty" ? Math.max(1, Math.min(it.available_qty || 1, 100)) : 1;
      for (let i = 0; i < copies; i++) {
        expanded.push({ ...it, copyNum: i + 1, totalCopies: copies });
      }
    });
    if (!expanded.length) {
      return `<p class="muted-text">No instruments match the current filter.</p>`;
    }
    return `
      <div class="labels-grid cols-${cols}">
        ${expanded
          .map(
            (it) => `
          <div class="instrument-label">
            <div class="label-top">
              <span>${escapeHtml(it.lab_name)}</span>
              <span>${it.is_dummy_or_asset ? "ASSET / DUMMY" : "CONSUMABLE"}${mode === "per_qty" ? ` (${it.copyNum}/${it.totalCopies})` : ""}</span>
            </div>
            <div class="label-name">${escapeHtml(it.item_name)}</div>
            ${generateBarcodeSvg(it.item_code)}
            <div class="label-code">${escapeHtml(it.item_code)}</div>
          </div>`
          )
          .join("")}
      </div>
    `;
  }

  const selectedKeys = getSelectedReportColumns();
  const cols = cfg.columns.filter((c) => selectedKeys.includes(c.key));
  if (!rows.length) {
    return `<p class="muted-text">No matching rows found for this report.</p>`;
  }
  return `
    <table class="data-table">
      <thead>
        <tr>
          ${cols.map((c) => `<th class="${c.num ? "num" : ""}">${escapeHtml(c.label)}</th>`).join("")}
        </tr>
      </thead>
      <tbody>
        ${rows
          .map(
            (r) => `
          <tr>
            ${cols
              .map((c) => {
                let val = r[c.key] ?? "—";
                if (c.key === "cost") val = Number(val || 0).toFixed(2);
                return `<td class="${c.num ? "num" : ""}">${c.key === "total_qty" ? `<strong>${escapeHtml(val)}</strong>` : escapeHtml(val)}</td>`;
              })
              .join("")}
          </tr>`
          )
          .join("")}
      </tbody>
    </table>
  `;
}

async function renderReportPreview() {
  const type = document.getElementById("reportTypeSelect").value;
  const rows = await fetchReportData();
  document.getElementById("reportPreviewContainer").innerHTML = buildReportHtml(type, rows);
}

async function saveCurrentReportPreset() {
  const type = document.getElementById("reportTypeSelect").value;
  if (type === "labels") {
    showToast("Presets apply to tabular custom reports.", "error");
    return;
  }
  const presetName = window.prompt("Enter a name for this custom report preset:");
  if (!presetName || !presetName.trim()) return;
  try {
    await apiFetch("/api/reports/presets", {
      method: "POST",
      body: JSON.stringify({
        preset_name: presetName.trim(),
        report_type: type,
        columns: getSelectedReportColumns(),
      }),
    });
    showToast(`Saved preset '${presetName.trim()}'.`);
    await loadReportPresets();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function exportCustomReportCSV() {
  const type = document.getElementById("reportTypeSelect").value;
  if (type === "labels") return;
  const params = new URLSearchParams({
    report_type: type,
    columns: getSelectedReportColumns().join(","),
    lab: document.getElementById("reportLabFilter").value,
    status: document.getElementById("reportStatusFilter").value,
    from_date: document.getElementById("reportFromDate").value,
    to_date: document.getElementById("reportToDate").value,
    q: document.getElementById("reportSearchQ").value.trim(),
  });
  window.location.href = `/api/export/custom.csv?${params.toString()}`;
}

async function printCustomReport() {
  const type = document.getElementById("reportTypeSelect").value;
  const rows = await fetchReportData();
  const cfg = REPORT_CONFIG[type];
  const lab = document.getElementById("reportLabFilter").value || "All Labs";

  document.getElementById("printReportTitle").textContent = `J & D Institute of Nursing Lab Inventory — ${cfg.title}`;
  document.getElementById("printReportMeta").textContent = `Lab: ${lab}`;
  document.getElementById("printTimestamp").textContent = `Printed: ${new Date().toLocaleString()}`;
  document.getElementById("customPrintArea").innerHTML = buildReportHtml(type, rows);

  document.body.classList.add("printing-custom");
  window.print();
  setTimeout(() => document.body.classList.remove("printing-custom"), 300);
}

/* ==================== ADMIN CONSOLE (TUTORS & LABS) ==================== */

function renderTutorLabCheckboxes(selectedLabs = []) {
  const box = document.getElementById("tutorLabCheckboxes");
  if (!box) return;
  box.innerHTML = state.labs
    .map(
      (l) => `
      <label class="checkbox-inline">
        <input type="checkbox" class="tutor-lab-cb" value="${escapeHtml(l.lab_name)}" ${selectedLabs.includes(l.lab_name) ? "checked" : ""} />
        <span>${escapeHtml(l.lab_name)}</span>
      </label>`
    )
    .join("");
}

async function openAdminModal() {
  if (state.user?.role !== "admin") return;
  document.getElementById("createdCredBanner").classList.add("hidden");
  resetAdminTutorForm();
  await loadAdminTutors();
  document.getElementById("adminModal").classList.remove("hidden");
}

function closeAdminModal() {
  document.getElementById("adminModal")?.classList.add("hidden");
}

async function loadAdminTutors() {
  const data = await apiFetch("/api/admin/tutors");
  state.labs = data.labs;
  populateAllLabDropdowns();
  const tbody = document.getElementById("adminTutorsBody");
  if (!data.tutors.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="muted-text">No tutors added yet.</td></tr>`;
    return;
  }
  tbody.innerHTML = data.tutors
    .map(
      (t) => `
      <tr>
        <td><strong>${escapeHtml(t.full_name)}</strong></td>
        <td class="code-cell">${escapeHtml(t.username)}</td>
        <td>${t.assigned_labs.length ? t.assigned_labs.map((l) => `<span class="badge badge-info">${escapeHtml(l)}</span>`).join(" ") : '<span class="muted-text">Unassigned</span>'}</td>
        <td>${t.is_active ? '<span class="badge badge-ok">Active</span>' : '<span class="badge badge-muted">Disabled</span>'}</td>
        <td class="muted-text">${escapeHtml(t.created_at)}</td>
        <td>
          <button type="button" class="btn btn-outline btn-sm" onclick='editTutorRow(${JSON.stringify(t)})'>Edit / Assign</button>
          <button type="button" class="btn btn-ghost btn-sm" onclick="toggleTutorActive(${t.user_id}, ${t.is_active ? 0 : 1})">${t.is_active ? "Disable" : "Enable"}</button>
        </td>
      </tr>`
    )
    .join("");

  const labsBody = document.getElementById("adminLabsBody");
  if (labsBody) {
    if (!data.labs.length) {
      labsBody.innerHTML = `<tr><td colspan="5" class="muted-text">No labs found.</td></tr>`;
    } else {
      labsBody.innerHTML = data.labs
        .map(
          (l) => `
          <tr>
            <td><strong>${escapeHtml(l.lab_name)}</strong></td>
            <td class="code-cell">${escapeHtml(l.lab_code_prefix)}</td>
            <td class="num">${l.item_count ?? 0}</td>
            <td class="muted-text">${escapeHtml(l.created_at || "")}</td>
            <td>
              <button type="button" class="btn btn-danger-outline btn-sm" onclick="deleteLab(${l.lab_id}, '${escapeHtml(l.lab_name).replace(/'/g, "\\'")}', ${l.item_count ?? 0})">Delete</button>
            </td>
          </tr>`
        )
        .join("");
    }
  }
}

function editTutorRow(t) {
  document.getElementById("editTutorId").value = t.user_id;
  document.getElementById("tutorFormHeading").textContent = `Edit Tutor: ${t.full_name}`;
  document.getElementById("tutorFullName").value = t.full_name;
  document.getElementById("tutorUsername").value = t.username;
  document.getElementById("tutorUsername").disabled = true;
  document.getElementById("tutorPassword").value = "";
  document.getElementById("tutorPassHint").textContent = "(leave blank to keep current)";
  document.getElementById("tutorSaveBtn").textContent = "Update Tutor";
  document.getElementById("tutorCancelEditRow").classList.remove("hidden");
  renderTutorLabCheckboxes(t.assigned_labs || []);
}

function resetAdminTutorForm() {
  const form = document.getElementById("adminTutorForm");
  if (!form) return;
  form.reset();
  document.getElementById("editTutorId").value = "";
  document.getElementById("tutorFormHeading").textContent = "Add New Tutor & Assign Lab";
  document.getElementById("tutorUsername").disabled = false;
  document.getElementById("tutorPassHint").textContent = "(auto if blank)";
  document.getElementById("tutorSaveBtn").textContent = "Add Tutor";
  document.getElementById("tutorCancelEditRow").classList.add("hidden");
  renderTutorLabCheckboxes([]);
}

function genRandomTutorPass() {
  const num = Math.floor(1000 + Math.random() * 9000);
  document.getElementById("tutorPassword").value = `lab${num}`;
}

async function toggleTutorActive(userId, activeFlag) {
  try {
    await apiFetch(`/api/admin/tutors/${userId}`, {
      method: "PUT",
      body: JSON.stringify({ is_active: !!activeFlag }),
    });
    showToast(activeFlag ? "Tutor enabled." : "Tutor disabled.");
    await loadAdminTutors();
  } catch (err) {
    showToast(err.message, "error");
  }
}

/* ==================== STANDARD PRINT HELPER ==================== */

function printRegister(title, filterSummary) {
  document.body.classList.remove("printing-custom");
  document.getElementById("printReportTitle").textContent = `J & D Institute of Nursing Lab Inventory — ${title}`;
  document.getElementById("printReportMeta").textContent = filterSummary;
  document.getElementById("printTimestamp").textContent = `Printed: ${new Date().toLocaleString()}`;
  window.print();
}

/* ==================== DASHBOARD ==================== */

async function loadDashboard() {
  const data = await apiFetch("/api/dashboard");
  const s = data.summary;

  const scopeText =
    state.user?.role === "admin"
      ? "All Labs (Admin)"
      : `Assigned Lab(s): ${(state.user?.assigned_labs || []).join(", ") || "None"}`;
  document.getElementById("dashDateSub").textContent =
    `${new Date().toLocaleDateString(undefined, { weekday: "short", year: "numeric", month: "short", day: "numeric" })} · ${scopeText}`;

  document.getElementById("dashTotalItems").textContent = s.total_items;
  document.getElementById("dashTotalUnits").textContent = `${s.total_units} total units`;
  document.getElementById("dashIssuedOut").textContent = s.currently_issued_out;
  document.getElementById("dashIssuedQty").textContent = `${s.currently_issued_qty} units active`;
  document.getElementById("dashAlerts").textContent = s.low_stock_alerts;
  document.getElementById("dashAlertsSub").textContent = `${s.low_stock_count} low · ${s.expiring_count} expiring ≤60d`;
  document.getElementById("dashDamaged").textContent = s.damaged_under_repair;

  // Alerts list
  const alertsEl = document.getElementById("dashAlertsList");
  if (!data.alerts.length) {
    alertsEl.innerHTML = `<div class="dash-empty">All stock levels and expiry dates are healthy.</div>`;
  } else {
    alertsEl.innerHTML = data.alerts
      .slice(0, 6)
      .map(
        (it) => `
        <div class="dash-row">
          <div class="dash-row-main">
            <div class="dash-row-title"><span class="code-cell">${escapeHtml(it.item_code)}</span> &middot; ${escapeHtml(it.item_name)}</div>
            <div class="dash-row-meta">${escapeHtml(it.lab_name)} &middot; Avail: <strong>${it.available_qty}</strong> (Min: ${it.min_qty})</div>
          </div>
          <div class="dash-row-right">
            <span class="badge ${it.alert_level === "red" ? "badge-danger" : "badge-warn"}">${escapeHtml(it.alert_flag)}</span>
            <button type="button" class="btn btn-outline btn-sm" onclick="quickRestockFromDash(${it.item_id})">Restock</button>
          </div>
        </div>`
      )
      .join("");
  }

  // Active issues list
  const issuesEl = document.getElementById("dashIssuesList");
  if (!data.active_issues.length) {
    issuesEl.innerHTML = `<div class="dash-empty">No items currently issued out.</div>`;
  } else {
    issuesEl.innerHTML = data.active_issues
      .slice(0, 6)
      .map(
        (r) => `
        <div class="dash-row">
          <div class="dash-row-main">
            <div class="dash-row-title"><span class="code-cell">${escapeHtml(r.item_code)}</span> &middot; ${escapeHtml(r.item_name)}</div>
            <div class="dash-row-meta">${escapeHtml(r.lab_name)} &middot; ${escapeHtml(r.course_batch)} &middot; ${escapeHtml(r.faculty_or_group)}</div>
          </div>
          <div class="dash-row-right">
            <span class="badge badge-info">Qty: ${r.qty_issued}</span>
            <button type="button" class="btn btn-primary btn-sm" onclick="openReturnModal(${r.issue_id})">Return</button>
          </div>
        </div>`
      )
      .join("");
  }

  // Labs overview
  const labsEl = document.getElementById("dashLabsList");
  if (!data.lab_breakdown.length) {
    labsEl.innerHTML = `<div class="dash-empty">No labs assigned yet.</div>`;
  } else {
    labsEl.innerHTML = data.lab_breakdown
      .map(
        (l) => `
        <div class="dash-row dash-row-clickable" onclick="jumpToLabStock('${escapeHtml(l.lab_name)}')">
          <div class="dash-row-main">
            <div class="dash-row-title">${escapeHtml(l.lab_name)}</div>
            <div class="dash-row-meta">${l.item_count} items &middot; ${l.total_units} units</div>
          </div>
          <div class="dash-row-right">
            ${l.alert_count > 0 ? `<span class="badge badge-warn">${l.alert_count} alerts</span>` : `<span class="badge badge-ok">Healthy</span>`}
            ${l.damaged_count > 0 ? `<span class="badge badge-danger">${l.damaged_count} dmg</span>` : ""}
          </div>
        </div>`
      )
      .join("");
  }

  // Bi-annual audit summary
  document.getElementById("dashAuditYearLabel").textContent = `(${data.audit_year}: May & Nov)`;
  const auditEl = document.getElementById("dashAuditList");
  if (!data.audit_summary.length) {
    auditEl.innerHTML = `<div class="dash-empty">No labs assigned.</div>`;
  } else {
    auditEl.innerHTML = data.audit_summary
      .map(
        (a) => `
        <div class="dash-row">
          <div class="dash-row-main">
            <div class="dash-row-title">${escapeHtml(a.lab_name)}</div>
          </div>
          <div class="dash-row-right">
            <span class="muted-text">May:</span> ${cycleBadge(a.may)}
            <span class="muted-text">Nov:</span> ${cycleBadge(a.november)}
          </div>
        </div>`
      )
      .join("");
  }
}

function jumpToStockAlerts() {
  document.getElementById("stockSearch").value = "";
  document.getElementById("stockLabFilter").value = "";
  document.getElementById("stockStatusFilter").value = "";
  document.getElementById("stockAlertOnly").checked = true;
  loadStockTable();
  switchTab("stock");
}

function jumpToDamagedStock() {
  document.getElementById("stockSearch").value = "";
  document.getElementById("stockLabFilter").value = "";
  document.getElementById("stockStatusFilter").value = "Damaged";
  document.getElementById("stockAlertOnly").checked = false;
  loadStockTable();
  switchTab("stock");
}

function jumpToLabStock(labName) {
  document.getElementById("stockSearch").value = "";
  document.getElementById("stockLabFilter").value = labName;
  document.getElementById("stockStatusFilter").value = "";
  document.getElementById("stockAlertOnly").checked = false;
  loadStockTable();
  switchTab("stock");
}

function quickRestockFromDash(itemId) {
  const item = state.allItems.find((it) => it.item_id === itemId);
  switchTab("stock-in");
  if (item) {
    document.getElementById("stockInItemId").value = item.item_id;
    document.getElementById("stockInItemSearch").value = `${item.item_code} - ${item.item_name} (Avail: ${item.available_qty})`;
    setTimeout(() => document.getElementById("stockInQty").focus(), 40);
  }
}

/* ==================== REFRESH ALL ==================== */

async function refreshAll() {
  try {
    await loadLabs();
    await loadMasterItems();
    const hasStockFilters =
      document.getElementById("stockSearch").value.trim() ||
      document.getElementById("stockLabFilter").value ||
      document.getElementById("stockStatusFilter").value ||
      document.getElementById("stockAlertOnly").checked;
    await Promise.all([
      hasStockFilters
        ? loadStockTable()
        : Promise.resolve().then(() => {
            state.filteredStockItems = state.allItems;
            renderStockTable(state.allItems);
          }),
      loadDashboard(),
      loadStockInTable(),
      loadIssuesTable(),
      loadBiAnnualAuditSchedule(),
      loadDamageTable(),
      state.activeTab === "reports" ? renderReportPreview() : Promise.resolve(),
    ]);
  } catch (err) {
    console.error("refreshAll failed:", err);
    showToast(err.message || "Failed to load portal data.", "error");
  }
}

/* ==================== EVENT BINDINGS ==================== */

document.addEventListener("DOMContentLoaded", async () => {
  setDefaultDates();
  syncCoordinatorInputs();
  populateAuditCycleSelects();

  // Tab navigation
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // Global keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeItemModal();
      closeReturnModal();
      closeQuickAddLabModal();
      closeAdminModal();
      return;
    }
    if (e.altKey && ["0", "1", "2", "3", "4", "5"].includes(e.key)) {
      e.preventDefault();
      const map = { "0": "dashboard", "1": "stock", "2": "stock-in", "3": "issue", "4": "damage", "5": "reports" };
      switchTab(map[e.key]);
      return;
    }
    if (
      e.key === "/" &&
      !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)
    ) {
      e.preventDefault();
      const focusMap = {
        stock: "stockSearch",
        "stock-in": "stockInItemSearch",
        issue: "issueItemSearch",
        damage: "damageItemSearch",
      };
      document.getElementById(focusMap[state.activeTab])?.focus();
    }
  });

  // Searchable Pickers
  setupItemPicker("stockInPicker", "stockInItemSearch", "stockInItemId", "stockInQty");
  setupItemPicker("issuePicker", "issueItemSearch", "issueItemId", "issueQty", (item) => {
    document.getElementById("issueLab").value = item.lab_name;
  });
  setupItemPicker("damagePicker", "damageItemSearch", "damageItemId", "damageQty");

  // Auto-generate code when Lab changes in Add New Item modal
  document.getElementById("modalLabName").addEventListener("change", () => {
    if (!document.getElementById("modalItemId").value) {
      refreshAutoCode();
    }
  });

  // Stock Tab filters
  ["stockSearch", "stockLabFilter", "stockStatusFilter", "stockAlertOnly"].forEach((id) => {
    document.getElementById(id).addEventListener("input", loadStockTable);
    document.getElementById(id).addEventListener("change", loadStockTable);
  });

  // Stock In Tab filters
  ["stockInFilterQ", "stockInFilterLab", "stockInFrom", "stockInTo"].forEach((id) => {
    document.getElementById(id).addEventListener("input", loadStockInTable);
    document.getElementById(id).addEventListener("change", loadStockInTable);
  });

  // Issue Tab filters
  ["issueFilterQ", "issueFilterLab", "issueFilterStatus", "issueFrom", "issueTo"].forEach((id) => {
    document.getElementById(id).addEventListener("input", loadIssuesTable);
    document.getElementById(id).addEventListener("change", loadIssuesTable);
  });

  // Damage Tab filters & Audit Year
  ["damageFilterQ", "damageFilterLab", "damageFilterType", "damageFilterCycle", "damageFrom", "damageTo"].forEach((id) => {
    document.getElementById(id).addEventListener("input", loadDamageTable);
    document.getElementById(id).addEventListener("change", loadDamageTable);
  });
  document.getElementById("auditYearSelect").addEventListener("change", loadBiAnnualAuditSchedule);

  // Damage log_type toggle for Repair & Audit_Check
  document.getElementById("damageType").addEventListener("change", (e) => {
    document.getElementById("repairOptionRow").classList.toggle("hidden", e.target.value !== "Repair");
    document.getElementById("auditCycleRow").classList.toggle("hidden", e.target.value !== "Audit_Check");
  });

  // Auto-flag Damaged/Missing if returned+used < issued
  function syncReturnShortageFlag() {
    const issued = Number(document.getElementById("retQtyIssued").value || 0);
    const ret = Number(document.getElementById("retQtyReturned").value || 0);
    const used = Number(document.getElementById("retQtyUsed").value || 0);
    if (ret + used < issued) {
      document.getElementById("retDamagedMissing").checked = true;
    }
  }
  document.getElementById("retQtyReturned").addEventListener("input", syncReturnShortageFlag);
  document.getElementById("retQtyUsed").addEventListener("input", syncReturnShortageFlag);

  // Reports tab controls
  document.querySelectorAll(".report-pill").forEach((pill) => {
    pill.addEventListener("click", () => selectReportType(pill.dataset.rtype));
  });
  document.getElementById("reportPresetSelect").addEventListener("change", (e) => {
    const pid = Number(e.target.value);
    const preset = state.reportPresets.find((p) => p.preset_id === pid);
    if (!preset) return;
    selectReportType(preset.report_type, preset.columns);
  });
  ["reportLabFilter", "reportStatusFilter", "reportFromDate", "reportToDate", "reportSearchQ", "labelGridCols"].forEach((id) => {
    document.getElementById(id).addEventListener("input", renderReportPreview);
    document.getElementById(id).addEventListener("change", renderReportPreview);
  });
  document.querySelectorAll("input[name='labelCountMode']").forEach((r) => {
    r.addEventListener("change", renderReportPreview);
  });

  // Form: Quick Add Lab (+)
  document.getElementById("quickLabForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const labName = document.getElementById("quickLabName").value.trim();
    const prefix = document.getElementById("quickLabPrefix").value.trim();
    try {
      const res = await apiFetch("/api/labs", {
        method: "POST",
        body: JSON.stringify({ lab_name: labName, lab_code_prefix: prefix }),
      });
      showToast(res.message);
      closeQuickAddLabModal();
      await loadLabs();
      if (state.quickLabTargetSelectId) {
        const sel = document.getElementById(state.quickLabTargetSelectId);
        if (sel) {
          sel.value = res.lab.lab_name;
          sel.dispatchEvent(new Event("change"));
        }
      }
      if (!document.getElementById("adminModal")?.classList.contains("hidden")) {
        await loadAdminTutors();
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Form: Add/Edit Item Modal
  document.getElementById("itemModalForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("modalItemId").value;
    const payload = {
      item_code: document.getElementById("modalItemCode").value.trim(),
      item_name: document.getElementById("modalItemName").value.trim(),
      lab_name: document.getElementById("modalLabName").value,
      available_qty: Number(document.getElementById("modalAvailQty").value),
      min_qty: Number(document.getElementById("modalMinQty").value),
      status: document.getElementById("modalStatus").value,
      is_dummy_or_asset: document.getElementById("modalIsDummy").checked,
      notes: document.getElementById("modalNotes").value.trim(),
    };
    try {
      if (id) {
        await apiFetch(`/api/items/${id}`, { method: "PUT", body: JSON.stringify(payload) });
        showToast("Item updated.");
      } else {
        const res = await apiFetch("/api/items", { method: "POST", body: JSON.stringify(payload) });
        showToast(res.message);
      }
      closeItemModal();
      await refreshAll();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Form: Stock In
  document.getElementById("stockInForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const itemId = Number(document.getElementById("stockInItemId").value);
    if (!itemId) {
      showToast("Please select a valid item from the dropdown.", "error");
      document.getElementById("stockInItemSearch").focus();
      return;
    }
    const enteredBy = document.getElementById("stockInBy").value.trim();
    const payload = {
      item_id: itemId,
      qty_added: Number(document.getElementById("stockInQty").value),
      invoice_or_po: document.getElementById("stockInInvoice").value.trim(),
      expiry_date: document.getElementById("stockInExpiry").value || null,
      date_received: document.getElementById("stockInDate").value || TODAY,
      entered_by: enteredBy,
    };
    try {
      const res = await apiFetch("/api/stock_in", { method: "POST", body: JSON.stringify(payload) });
      showToast(res.message);
      document.getElementById("stockInItemSearch").value = "";
      document.getElementById("stockInItemId").value = "";
      document.getElementById("stockInQty").value = "";
      document.getElementById("stockInInvoice").value = "";
      document.getElementById("stockInExpiry").value = "";
      await refreshAll();
      document.getElementById("stockInItemSearch").focus();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Form: Quick Issue
  document.getElementById("issueForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const itemId = Number(document.getElementById("issueItemId").value);
    if (!itemId) {
      showToast("Please select a valid item from the dropdown.", "error");
      document.getElementById("issueItemSearch").focus();
      return;
    }
    const coord = document.getElementById("issueCoordinator").value.trim();
    const payload = {
      item_id: itemId,
      qty_issued: Number(document.getElementById("issueQty").value),
      lab_name: document.getElementById("issueLab").value,
      course_batch: document.getElementById("issueBatch").value.trim(),
      faculty_or_group: document.getElementById("issueFaculty").value.trim(),
      coordinator_name: coord,
      issue_date: document.getElementById("issueDate").value || TODAY,
    };
    try {
      const res = await apiFetch("/api/issues", { method: "POST", body: JSON.stringify(payload) });
      showToast(res.message);
      document.getElementById("issueItemSearch").value = "";
      document.getElementById("issueItemId").value = "";
      document.getElementById("issueQty").value = 1;
      await refreshAll();
      document.getElementById("issueItemSearch").focus();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Form: Return / Close Issue Modal
  document.getElementById("returnModalForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const issueId = Number(document.getElementById("retIssueId").value);
    const payload = {
      qty_returned: Number(document.getElementById("retQtyReturned").value),
      qty_used: Number(document.getElementById("retQtyUsed").value),
      damaged_or_missing: document.getElementById("retDamagedMissing").checked,
    };
    try {
      const res = await apiFetch(`/api/issues/${issueId}/return`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      showToast(res.message);
      closeReturnModal();
      await refreshAll();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Form: Damage & Audit
  document.getElementById("damageForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const itemId = Number(document.getElementById("damageItemId").value);
    if (!itemId) {
      showToast("Please select a valid item from the dropdown.", "error");
      document.getElementById("damageItemSearch").focus();
      return;
    }
    const logType = document.getElementById("damageType").value;
    const loggedBy = document.getElementById("damageBy").value.trim();
    const payload = {
      item_id: itemId,
      log_type: logType,
      qty_affected: Number(document.getElementById("damageQty").value),
      cost: Number(document.getElementById("damageCost").value || 0),
      log_date: document.getElementById("damageDate").value || TODAY,
      logged_by: loggedBy,
      remarks: document.getElementById("damageRemarks").value.trim(),
      restore_qty_on_repair: document.getElementById("restoreQtyOnRepair").checked,
      audit_cycle: logType === "Audit_Check" ? document.getElementById("damageAuditCycle").value : "",
    };
    try {
      const res = await apiFetch("/api/damage_audit", { method: "POST", body: JSON.stringify(payload) });
      showToast(res.message);
      document.getElementById("damageItemSearch").value = "";
      document.getElementById("damageItemId").value = "";
      document.getElementById("damageQty").value = 1;
      document.getElementById("damageCost").value = 0;
      document.getElementById("damageRemarks").value = "";
      await refreshAll();
      document.getElementById("damageItemSearch").focus();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Form: Admin Tutor Add/Edit
  const adminForm = document.getElementById("adminTutorForm");
  if (adminForm) {
    adminForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const editId = document.getElementById("editTutorId").value;
      const assignedLabs = [...document.querySelectorAll(".tutor-lab-cb:checked")].map((c) => c.value);
      const payload = {
        full_name: document.getElementById("tutorFullName").value.trim(),
        username: document.getElementById("tutorUsername").value.trim().toLowerCase(),
        password: document.getElementById("tutorPassword").value.trim(),
        assigned_labs: assignedLabs,
      };
      try {
        if (editId) {
          const res = await apiFetch(`/api/admin/tutors/${editId}`, {
            method: "PUT",
            body: JSON.stringify(payload),
          });
          showToast(res.message);
          if (payload.password) {
            const banner = document.getElementById("createdCredBanner");
            banner.innerHTML = `<span><strong>Updated Credentials:</strong> Login ID: <code>${escapeHtml(payload.username)}</code> &middot; Password: <code>${escapeHtml(payload.password)}</code> &middot; Lab(s): ${escapeHtml(assignedLabs.join(", ") || "None")}</span>`;
            banner.classList.remove("hidden");
          }
        } else {
          const res = await apiFetch("/api/admin/tutors", {
            method: "POST",
            body: JSON.stringify(payload),
          });
          showToast(res.message);
          const banner = document.getElementById("createdCredBanner");
          banner.innerHTML = `<span><strong>Share with Tutor:</strong> Name: <strong>${escapeHtml(res.full_name)}</strong> &middot; Login ID: <code>${escapeHtml(res.username)}</code> &middot; Password: <code>${escapeHtml(res.password)}</code> &middot; Lab(s): ${escapeHtml(res.assigned_labs.join(", ") || "None")}</span>`;
          banner.classList.remove("hidden");
        }
        resetAdminTutorForm();
        await loadAdminTutors();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }

  await refreshAll();
});
