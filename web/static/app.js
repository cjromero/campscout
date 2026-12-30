/* CampScout Web Portal — Vanilla JS Client */

const state = {
  meta: { providers: [], equipment_types: [], presets: [], notification_methods: [] },
  searches: [],
  settings: {},
  secretsStatus: {},
  haInfo: { connected: false, notify_services: [] },
  filter: "active",
  inspectSearchId: null,
  logSource: null,
  rawLogLines: [],
  selectedParks: [],
  nameAutoFilled: false,
  calYear: new Date().getFullYear(),
  calMonth: new Date().getMonth(),
  previewDetails: null,
  selectedSiteIds: new Set(),
  previewMap: null,
  previewMapMode: null,
  previewMapFittedKey: "",
  previewBaseLayer: null,
  previewMarkersLayer: null,
  previewLayerKey: "sat",
  foundMap: null,
  foundBaseLayer: null,
  foundMarkersLayer: null,
  foundLayerKey: "sat",
  foundSitesData: [],
  foundSearchObj: null,
  locationLocked: false,
};

function $(id) { return document.getElementById(id); }

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      msg = body.detail || msg;
    } catch (_) {}
    throw new Error(msg);
  }
  return res.json();
}

function toast(msg, isError = false) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.toggle("error", isError);
  el.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.add("hidden"), 3500);
}

function escapeHtml(str) {
  return String(str ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function openModal(id) { $(id).classList.remove("hidden"); }
function closeModal(id) {
  $(id).classList.add("hidden");
  if (id === "inspect-modal") stopLogStream();
}

function setActiveArea(tabName) {
  document.body.classList.remove("area-discover", "area-searches", "area-settings");
  document.body.classList.add(`area-${tabName}`);
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${tabName}`));
  document.querySelectorAll(".watches-only").forEach((el) => el.classList.toggle("hidden", tabName !== "searches"));
  document.querySelectorAll(".settings-only").forEach((el) => el.classList.toggle("hidden", tabName !== "settings"));
}

/* ---------- Tabs ---------- */
function setupTabs() {
  setActiveArea("discover");
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tabName = btn.dataset.tab;
      setActiveArea(tabName);
      if (tabName === "settings") loadSettings();
    });
  });

  document.querySelectorAll(".fpill").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".fpill").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.filter = btn.dataset.filter;
      renderSearches();
    });
  });

  document.querySelectorAll("[data-close]").forEach((el) => {
    el.addEventListener("click", () => closeModal(el.dataset.close));
  });

  document.querySelectorAll(".tab-sm").forEach((btn) => {
    btn.addEventListener("click", () => switchInspectTab(btn.dataset.itab));
  });
}

/* ---------- Data loading ---------- */
async function loadMeta() {
  state.meta = await api("/api/meta");

  const provSel = $("f-provider");
  provSel.innerHTML = state.meta.providers
    .map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.label)}</option>`)
    .join("");

  const eqSel = $("f-eq-type");
  eqSel.innerHTML = state.meta.equipment_types
    .map((t) => `<option value="${escapeHtml(t)}">${t || "Any / None"}</option>`)
    .join("");

  renderPresetChips();
}

const PROVIDER_SHORT = {
  RecreationDotGov: "Federal",
  ColoradoStateParks: "CO State Park",
  LarimerCounty: "Larimer County",
  UtahStateParks: "UT State Park",
  MontanaStateParks: "MT State Park",
  OregonStateParks: "OR State Park",
  NewMexicoStateParks: "NM State Park",
  ArizonaStateParks: "AZ State Park",
  OregonMetro: "OR Metro",
  ReserveCalifornia: "CA State Park",
  ReserveNevada: "NV State Park",
  WyomingStateParks: "WY State Park",
  GoingToCamp: "GoingToCamp",
  ReserveAmerica: "ReserveAmerica",
  Yellowstone: "Yellowstone",
};

function renderPresetChips() {
  const wrap = $("preset-chips");
  if (!wrap) return;
  const featured = state.meta.presets.slice(0, 8);
  wrap.innerHTML = featured.map((p, i) => `
    <button type="button" class="preset-chip" data-idx="${i}">
      ${escapeHtml(p.label.replace(/ \(.*\)$/, ""))}
    </button>`).join("");
  wrap.querySelectorAll(".preset-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = featured[Number(btn.dataset.idx)];
      if (!p) return;
      addSelectedPark({
        id: p.campground_ids[0],
        name: p.label,
        provider: p.provider,
        provider_label: PROVIDER_SHORT[p.provider] || p.provider,
      });
    });
  });
}

function syncSelectedParksToInputs() {
  const ids = state.selectedParks.map((p) => p.id);
  $("f-campground-ids").value = ids.join(", ");
  if (state.selectedParks.length > 0) {
    $("f-provider").value = state.selectedParks[0].provider;
    loadParkPreview(state.selectedParks[0].provider, state.selectedParks[0].id);
  } else {
    hideParkPreview();
  }
}

function renderSelectedParks() {
  const wrap = $("selected-parks-wrap");
  const container = $("selected-parks");
  if (!state.selectedParks.length) {
    wrap.classList.add("hidden");
    container.innerHTML = "";
    return;
  }
  wrap.classList.remove("hidden");
  container.innerHTML = state.selectedParks.map((p, i) => `
    <span class="selected-chip">
      <span>${escapeHtml(p.name)}</span>
      <span class="chip-sub">${escapeHtml(p.provider_label || PROVIDER_SHORT[p.provider] || p.provider)} · #${p.id}</span>
      ${state.locationLocked ? "" : `<button type="button" aria-label="Remove" data-rm="${i}">×</button>`}
    </span>`).join("");
  container.querySelectorAll("[data-rm]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedParks.splice(Number(btn.dataset.rm), 1);
      syncSelectedParksToInputs();
      renderSelectedParks();
    });
  });
}

function addSelectedPark(park) {
  const existingProvider = state.selectedParks[0]?.provider;
  if (existingProvider && existingProvider !== park.provider) {
    state.selectedParks = [];
    toast(`Switched provider to ${park.provider_label || park.provider}`);
  }
  if (!state.selectedParks.some((p) => p.id === park.id && p.provider === park.provider)) {
    state.selectedParks.push(park);
  }
  syncSelectedParksToInputs();
  renderSelectedParks();

  const nameInput = $("f-name");
  if (!nameInput.value.trim() || state.nameAutoFilled) {
    nameInput.value = state.selectedParks.map((p) => p.name).join(" + ");
    state.nameAutoFilled = true;
  }
  $("lookup-query").value = "";
  $("lookup-results").classList.add("hidden");
}

function parkNameForId(provider, id) {
  const match = state.meta.presets.find((p) => p.provider === provider && (p.campground_ids || []).includes(id));
  return match ? match.label : `Campground #${id}`;
}

function openSettingsTab() {
  setActiveArea("settings");
  loadSettings();
}

function renderTopNotifPills() {
  const wrap = $("notif-status-pills");
  if (!wrap) return;
  const s = state.settings || {};
  const sec = state.secretsStatus || {};
  const active = Array.isArray(s.default_notifications) ? s.default_notifications : [];
  const enabled = active.map((x) => String(x).toLowerCase()).filter((x) => x && x !== "silent");

  if (!enabled.length) {
    wrap.innerHTML = active.includes("silent")
      ? `<button type="button" class="pill pill-muted pill-btn" onclick="openSettingsTab()" title="Open Settings">Alerts: silent</button>`
      : `<button type="button" class="pill pill-muted pill-btn" onclick="openSettingsTab()" title="Open Settings">Alerts: none</button>`;
    return;
  }

  const pills = enabled.map((ch) => {
    if (ch === "homeassistant") {
      const ok = Boolean(state.haInfo && state.haInfo.connected);
      return `<button type="button" class="pill ${ok ? "pill-pine" : "pill-danger"} pill-btn" onclick="openSettingsTab()" title="Home Assistant notifications">${ok ? "HA: running" : "HA: offline"}</button>`;
    }
    if (ch === "email") {
      const ok = Boolean(s.email_username && s.email_default_to && sec.has_email_password);
      return `<button type="button" class="pill ${ok ? "pill-pine" : "pill-danger"} pill-btn" onclick="openSettingsTab()" title="Email (SMTP) notifications">${ok ? "Email: running" : "Email: not set"}</button>`;
    }
    if (ch === "ntfy") {
      const ok = Boolean(sec.has_ntfy_topic);
      return `<button type="button" class="pill ${ok ? "pill-pine" : "pill-danger"} pill-btn" onclick="openSettingsTab()" title="ntfy notifications">${ok ? "ntfy: running" : "ntfy: not set"}</button>`;
    }
    if (ch === "pushover") {
      const ok = Boolean(sec.has_pushover_push_user && sec.has_pushover_push_token);
      return `<button type="button" class="pill ${ok ? "pill-pine" : "pill-danger"} pill-btn" onclick="openSettingsTab()" title="Pushover notifications">${ok ? "Pushover: running" : "Pushover: not set"}</button>`;
    }
    if (ch === "webhook") {
      const ok = Boolean(sec.has_webhook_url);
      return `<button type="button" class="pill ${ok ? "pill-pine" : "pill-danger"} pill-btn" onclick="openSettingsTab()" title="Webhook notifications">${ok ? "Webhook: running" : "Webhook: not set"}</button>`;
    }
    return `<button type="button" class="pill pill-muted pill-btn" onclick="openSettingsTab()">${escapeHtml(ch)}</button>`;
  });
  wrap.innerHTML = pills.join("");
}

async function loadHaServices() {
  try {
    state.haInfo = await api("/api/ha/services");
  } catch (err) {
    state.haInfo = { connected: false, error: err.message, notify_services: [] };
  }
  const badge = $("settings-ha-status");
  if (badge) {
    if (state.haInfo.connected) {
      badge.className = "badge badge-running";
      badge.textContent = "Connected";
    } else {
      badge.className = "badge badge-error";
      badge.textContent = "Disconnected";
    }
  }
  renderTopNotifPills();
}

function openWatchesTab() {
  setActiveArea("searches");
}

function renderTopWatchPills(activeSearches) {
  const wrap = $("watch-status-pills");
  if (!wrap) return;
  const counts = { found: 0, running: 0, error: 0, stopped: 0, expired: 0 };
  for (const s of activeSearches) {
    if (counts[s.status] !== undefined) counts[s.status] += 1;
  }
  const defs = [
    { key: "found", label: "found", cls: "pill-found", always: false },
    { key: "running", label: "running", cls: "pill-blue", always: true },
    { key: "error", label: "error", cls: "pill-danger", always: false },
    { key: "stopped", label: "stopped", cls: "pill-muted", always: false },
    { key: "expired", label: "expired", cls: "pill-amber", always: false },
  ];
  wrap.innerHTML = defs
    .filter((d) => d.always || counts[d.key] > 0)
    .map((d) => `<button type="button" class="pill ${d.cls} pill-btn" onclick="openWatchesTab()" title="View watches">${counts[d.key]} ${d.label}</button>`)
    .join("");
}

async function loadSearches() {
  state.searches = await api("/api/searches?include_archived=true");
  const active = state.searches.filter((s) => !s.archived);
  const runningCount = active.filter((s) => s.is_running).length;
  renderTopWatchPills(active);
  const badge = $("tab-watch-count");
  if (badge) badge.textContent = String(runningCount);
  renderSearches();
}

function renderSearches() {
  const grid = $("searches-grid");
  const statusRank = { found: 0, running: 1, error: 2, stopped: 3, expired: 4 };
  const filtered = state.searches
    .filter((s) => (state.filter === "archived" ? s.archived : !s.archived))
    .sort((a, b) => (statusRank[a.status] ?? 9) - (statusRank[b.status] ?? 9) || a.name.localeCompare(b.name));

  $("search-count").textContent = `${filtered.length} watch${filtered.length === 1 ? "" : "es"}`;
  $("empty-state").classList.toggle("hidden", filtered.length > 0);

  grid.innerHTML = filtered.map((s) => {
    const eq = s.equipment_type ? `${s.equipment_type}${s.equipment_length ? ` ${s.equipment_length}ft` : ""}` : "Any";
    const isRunning = Boolean(s.is_running || s.enabled);
    const badgeCls = s.status === "running" ? "badge-watch-running" : `badge-${escapeHtml(s.status)}`;
    const badgeHtml = s.status === "found"
      ? `<button type="button" class="badge badge-found badge-click" onclick="openInspect(${s.id}, 'sites')" title="View found campsites and booking links">found (${s.found_count})</button>`
      : `<span class="badge ${badgeCls}">${escapeHtml(s.status)}</span>`;
    const lf = s.latest_found;
    const foundBoxHtml = (s.status === "found" && lf)
      ? `<button type="button" class="sc-found-box" onclick="openInspect(${s.id}, 'sites')">
           <span>
             <strong>Site ${escapeHtml(lf.site_name)}</strong> • ${escapeHtml(lf.booking_date)} → ${escapeHtml(lf.booking_end_date)}${lf.booking_nights ? ` (${lf.booking_nights}n)` : ""}${s.found_count > 1 ? ` <span class="muted">+${s.found_count - 1} more</span>` : ""}
           </span>
           <span class="sc-found-cta">View &amp; Book →</span>
         </button>`
      : "";
    const bookBtnHtml = (s.status === "found" && lf && lf.booking_url)
      ? `<a class="btn btn-primary btn-xs" href="${escapeHtml(lf.booking_url)}" target="_blank" rel="noopener">Book ↗</a>`
      : "";

    return `
      <div class="search-card status-${escapeHtml(s.status)}">
        <div class="sc-top">
          <div>
            <h3 class="sc-title">${escapeHtml(s.name)}</h3>
            <div class="sc-provider">${escapeHtml(s.provider)}</div>
          </div>
          ${badgeHtml}
        </div>

        <div class="sc-body">
          ${foundBoxHtml}
          <div class="sc-meta">
            <div><span class="lbl">Dates:</span> ${escapeHtml(s.start_date)} → ${escapeHtml(s.end_date)} (${s.nights}n${s.weekends_only ? ", wknd" : ""})</div>
            <div><span class="lbl">Equipment:</span> ${escapeHtml(eq)}</div>
            <div><span class="lbl">Polling:</span> every ${s.polling_interval}m${s.status === "found" ? (isRunning ? " (running)" : " (stopped)") : ""}</div>
            <div><span class="lbl">Last poll:</span> ${escapeHtml(s.last_poll_at || "—")}</div>
          </div>

          ${s.notes ? `<div class="sc-tags"><span class="tag">${escapeHtml(s.notes)}</span></div>` : ""}

          ${s.last_error && s.status === "error" ? `<div class="sc-error">${escapeHtml(s.last_error)}</div>` : ""}
        </div>

        <div class="sc-actions">
          ${bookBtnHtml}
          ${!s.archived ? (
            isRunning
              ? `<button class="btn btn-secondary btn-xs" onclick="actSearch(${s.id}, 'stop')">Stop</button>`
              : `<button class="btn btn-primary btn-xs" onclick="actSearch(${s.id}, 'start')">Start</button>`
          ) : `<button class="btn btn-primary btn-xs" onclick="archiveSearch(${s.id}, false)">Restore</button>`}
          ${s.found_count > 0 ? `<button class="btn btn-secondary btn-xs" onclick="openInspect(${s.id}, 'sites')">Sites (${s.found_count})</button>` : ""}
          <button class="btn btn-secondary btn-xs" onclick="openInspect(${s.id}, 'logs')">Logs</button>
          <button class="btn btn-ghost btn-xs" onclick="openEditSearch(${s.id})">Edit</button>
          <button class="btn btn-ghost btn-xs" onclick="cloneSearch(${s.id})">Clone</button>
          ${!s.archived
            ? `<button class="btn btn-ghost btn-xs" onclick="archiveSearch(${s.id}, true)">Archive</button>`
            : `<button class="btn btn-danger btn-xs" onclick="deleteSearch(${s.id})">Delete</button>`}
        </div>
      </div>`;
  }).join("");
}

/* ---------- Search Actions ---------- */
async function actSearch(id, action) {
  try {
    await api(`/api/searches/${id}/${action}`, { method: "POST" });
    toast(`Search ${action}ed`);
    await loadSearches();
  } catch (err) { toast(err.message, true); }
}

function checkLiveFromWatch(id) {
  const item = state.searches.find((s) => s.id === id);
  if (item && typeof prefillDiscoverFromWatch === "function") {
    prefillDiscoverFromWatch(item);
  }
}

async function cloneSearch(id) {
  try {
    await api(`/api/searches/${id}/clone`, { method: "POST" });
    toast("Search cloned");
    await loadSearches();
  } catch (err) { toast(err.message, true); }
}

async function archiveSearch(id, archived) {
  try {
    await api(`/api/searches/${id}/archive?archived=${archived}`, { method: "POST" });
    toast(archived ? "Search archived" : "Search restored");
    await loadSearches();
  } catch (err) { toast(err.message, true); }
}

async function deleteSearch(id) {
  if (!confirm("Permanently delete this search?")) return;
  try {
    await api(`/api/searches/${id}`, { method: "DELETE" });
    toast("Search deleted");
    await loadSearches();
  } catch (err) { toast(err.message, true); }
}

/* ---------- Chip helpers ---------- */
function renderChipChecks(containerId, options, selected) {
  const selSet = new Set((selected || []).map((v) => String(v).toLowerCase()));
  $(containerId).innerHTML = options.map((opt) => {
    const val = typeof opt === "string" ? opt : opt.id;
    const label = typeof opt === "string" ? opt : opt.label;
    const checked = selSet.has(String(val).toLowerCase()) ? "checked" : "";
    return `<label class="chip-check"><input type="checkbox" value="${escapeHtml(val)}" ${checked} /><span>${escapeHtml(label)}</span></label>`;
  }).join("");
}

function getCheckedValues(containerId) {
  return Array.from($(containerId).querySelectorAll("input:checked")).map((i) => i.value);
}

function parseIsoDate(str) {
  if (!str || !/^\d{4}-\d{2}-\d{2}$/.test(str)) return null;
  const [y, m, d] = str.split("-").map(Number);
  return new Date(y, m - 1, d);
}

function toIsoDate(dt) {
  const y = dt.getFullYear();
  const m = String(dt.getMonth() + 1).padStart(2, "0");
  const d = String(dt.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function nightsBetween(startStr, endStr) {
  const s = parseIsoDate(startStr);
  const e = parseIsoDate(endStr);
  if (!s || !e || e <= s) return 0;
  return Math.round((e - s) / 86400000);
}

function updateDateSummaryAndNights() {
  const startStr = $("f-start-date").value;
  const endStr = $("f-end-date").value;
  const flexible = $("f-flexible-window").checked;
  const totalNights = nightsBetween(startStr, endStr);
  const summary = $("date-range-summary");
  $("f-nights-wrap").classList.toggle("hidden", !flexible);

  if (!startStr && !endStr) {
    summary.textContent = "Select arrival and checkout dates below";
    return;
  }
  if (startStr && !endStr) {
    summary.textContent = `Check-in: ${startStr} — now pick a checkout date`;
    return;
  }
  if (totalNights <= 0) {
    summary.textContent = "Checkout date must be after arrival date";
    return;
  }
  if (!flexible) {
    $("f-nights").value = totalNights;
    summary.textContent = `Full stay: ${totalNights} night${totalNights === 1 ? "" : "s"} (${startStr} → ${endStr})`;
  } else {
    const minN = Math.max(1, Math.min(totalNights, Number($("f-nights").value || 1)));
    summary.textContent = `Flexible window: any ${minN}+ consecutive night${minN === 1 ? "" : "s"} within ${startStr} → ${endStr}`;
  }
}

function renderCalendar() {
  const titleEl = $("cal-title");
  const daysEl = $("cal-days");
  if (!titleEl || !daysEl) return;

  const first = new Date(state.calYear, state.calMonth, 1);
  const monthNames = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  titleEl.textContent = `${monthNames[state.calMonth]} ${state.calYear}`;

  const startStr = $("f-start-date").value;
  const endStr = $("f-end-date").value;
  const todayStr = toIsoDate(new Date());
  const daysInMonth = new Date(state.calYear, state.calMonth + 1, 0).getDate();
  const leadBlanks = first.getDay();

  let html = "";
  for (let i = 0; i < leadBlanks; i++) {
    html += `<span class="cal-day empty"></span>`;
  }
  for (let d = 1; d <= daysInMonth; d++) {
    const iso = toIsoDate(new Date(state.calYear, state.calMonth, d));
    const cls = ["cal-day"];
    if (iso < todayStr) cls.push("past");
    if (iso === todayStr) cls.push("today");
    if (startStr && iso === startStr) cls.push("start");
    if (endStr && iso === endStr) cls.push("end");
    if (startStr && endStr && iso > startStr && iso < endStr) cls.push("in-range");
    html += `<button type="button" class="${cls.join(" ")}" data-date="${iso}" ${iso < todayStr ? "disabled" : ""}>${d}</button>`;
  }
  daysEl.innerHTML = html;

  daysEl.querySelectorAll(".cal-day[data-date]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const picked = btn.dataset.date;
      const curStart = $("f-start-date").value;
      const curEnd = $("f-end-date").value;
      if (!curStart || (curStart && curEnd) || picked <= curStart) {
        $("f-start-date").value = picked;
        $("f-end-date").value = "";
      } else {
        $("f-end-date").value = picked;
      }
      updateDateSummaryAndNights();
      renderCalendar();
    });
  });
}

function openLightbox(url, caption = "") {
  if (!url) return;
  $("lightbox-img").src = url;
  $("lightbox-caption").textContent = caption;
  openModal("lightbox");
}

function makeBaseLayer(key) {
  if (key === "sat") {
    return L.layerGroup([
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        { maxZoom: 19, pane: "tilePane", attribution: "Tiles © Esri" }
      ),
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}",
        { maxZoom: 19, pane: "tilePane" }
      ),
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
        { maxZoom: 19, pane: "tilePane" }
      ),
    ]);
  }
  return L.tileLayer(
    "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
    { maxZoom: 17, pane: "tilePane", attribution: "© OpenStreetMap, © OpenTopoMap" }
  );
}

function swapBaseLayer(map, oldLayer, key) {
  if (oldLayer && map) map.removeLayer(oldLayer);
  const next = makeBaseLayer(key).addTo(map);
  if (typeof next.bringToBack === "function") next.bringToBack();
  return next;
}

function _validCoord(val, min, max) {
  if (val == null || val === "") return null;
  const n = Number(val);
  if (!Number.isFinite(n) || n < min || n > max) return null;
  return n;
}

function distanceMilesFromHome(lat, lon) {
  const s = state.settings || {};
  const hLat = _validCoord(s.home_lat, -90, 90);
  const hLon = _validCoord(s.home_lon, -180, 180);
  const dLatDeg = _validCoord(lat, -90, 90);
  const dLonDeg = _validCoord(lon, -180, 180);
  if (hLat == null || hLon == null || dLatDeg == null || dLonDeg == null) {
    return null;
  }
  const R = 3958.8; // Earth radius in miles
  const toRad = (deg) => (deg * Math.PI) / 180;
  const dLat = toRad(dLatDeg - hLat);
  const dLon = toRad(dLonDeg - hLon);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(hLat)) * Math.cos(toRad(dLatDeg)) * Math.sin(dLon / 2) ** 2;
  const clamped = Math.min(1, Math.max(0, a));
  return R * 2 * Math.atan2(Math.sqrt(clamped), Math.sqrt(1 - clamped));
}

function directionsUrlFromHome(lat, lon) {
  const s = state.settings || {};
  const dLat = _validCoord(lat, -90, 90);
  const dLon = _validCoord(lon, -180, 180);
  if (dLat == null || dLon == null) return "";
  const hLat = _validCoord(s.home_lat, -90, 90);
  const hLon = _validCoord(s.home_lon, -180, 180);
  if (hLat != null && hLon != null) {
    return `https://www.google.com/maps/dir/?api=1&origin=${encodeURIComponent(hLat)},${encodeURIComponent(hLon)}&destination=${encodeURIComponent(dLat)},${encodeURIComponent(dLon)}&travelmode=driving`;
  }
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(dLat)},${encodeURIComponent(dLon)}`;
}

const CLIMATE_MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function renderAmenitiesStripHtml(details, slotPrefix = "") {
  const pills = [];
  const dist = distanceMilesFromHome(details?.lat, details?.lon);
  if (dist != null) {
    const dirUrl = directionsUrlFromHome(details.lat, details.lon);
    pills.push(
      `<a class="amenity-pill dist" href="${escapeHtml(dirUrl)}" target="_blank" rel="noopener" title="Straight-line distance — click for Google Maps driving directions">📍 ~${Math.round(dist)} mi from home ↗</a>`
    );
  }
  if (slotPrefix) {
    pills.push(`<span id="${escapeHtml(slotPrefix)}-temp-pill" class="hidden"></span>`);
  }
  const am = details?.amenities;
  if (am) {
    const defs = [
      { key: "electric", icon: "⚡", label: "Electric" },
      { key: "water", icon: "💧", label: "Fresh Water" },
      { key: "dump", icon: "🚰", label: "Dump" },
    ];
    for (const def of defs) {
      const info = am[def.key];
      if (!info) continue;
      const st = info.status || "unknown";
      pills.push(
        `<span class="amenity-pill ${escapeHtml(st)}">${def.icon} ${def.label}: ${escapeHtml(info.detail || st)}</span>`
      );
    }
  }
  const drawer = slotPrefix ? `<div id="${escapeHtml(slotPrefix)}-climate-drawer" class="climate-drawer hidden"></div>` : "";
  return pills.length ? `<div class="amenity-strip">${pills.join("")}</div>${drawer}` : "";
}

async function loadClimateIntoSlot(slotPrefix, lat, lon, startDate = "", endDate = "") {
  if (_validCoord(lat, -90, 90) == null || _validCoord(lon, -180, 180) == null) return;
  try {
    const params = new URLSearchParams({
      lat: String(lat),
      lon: String(lon),
      start_date: startDate || "",
      end_date: endDate || "",
    });
    const data = await api(`/api/climate?${params.toString()}`);
    const pillSlot = $(`${slotPrefix}-temp-pill`);
    const drawer = $(`${slotPrefix}-climate-drawer`);
    if (!pillSlot || !drawer || !data || !data.available) return;

    const elevStr = data.elevation_ft != null ? ` · ${Number(data.elevation_ft).toLocaleString()} ft` : "";
    const activeSet = new Set((data.trip_months || []).map(Number));
    const summaryTip = `Typical high / low (°F) — ${data.years || "5-yr avg"}${elevStr}. Click to show all 12 months.`;

    pillSlot.outerHTML = `<button type="button" id="${escapeHtml(slotPrefix)}-temp-pill" class="amenity-pill temp" title="${escapeHtml(summaryTip)}">🌡️ ${escapeHtml(data.label)}: ${data.high_f}° / ${data.low_f}°F ▾</button>`;

    const cells = [];
    for (let m = 1; m <= 12; m++) {
      const mm = data.months?.[String(m)];
      if (!mm) continue;
      cells.push(
        `<div class="climate-cell${activeSet.has(m) ? " active" : ""}">` +
        `<span class="cm-lbl">${CLIMATE_MONTHS[m]}</span>` +
        `<span class="cm-hi">${mm.high_f}°</span>` +
        `<span class="cm-lo">${mm.low_f}°</span></div>`
      );
    }
    drawer.innerHTML =
      `<div class="climate-drawer-head">` +
      `<span>Typical daily High / Low (°F)${elevStr}</span>` +
      `<span>${escapeHtml(data.source || "Open-Meteo")} · ${escapeHtml(data.years || "")}</span></div>` +
      `<div class="climate-months">${cells.join("")}</div>`;

    const btn = $(`${slotPrefix}-temp-pill`);
    if (btn) {
      btn.addEventListener("click", () => {
        drawer.classList.toggle("hidden");
      });
    }
  } catch (_) {
    // Climate pill is optional; ignore upstream timeouts silently.
  }
}

function renderCancellationHtml(policy) {
  if (!policy || (!policy.summary && !(policy.bullets || []).length)) return "";
  const link = policy.policy_url
    ? `<a class="cancel-link" href="${escapeHtml(policy.policy_url)}" target="_blank" rel="noopener">Official Policy ↗</a>`
    : "";
  const bullets = (policy.bullets || []).length
    ? `<ul class="cancel-list">${policy.bullets.map((b) => `<li>${escapeHtml(b)}</li>`).join("")}</ul>`
    : "";
  const facNote = policy.facility_note
    ? `<div class="cancel-note"><strong>Park note:</strong> ${escapeHtml(policy.facility_note)}</div>`
    : "";
  const note = policy.note
    ? `<div class="cancel-note">${escapeHtml(policy.note)}</div>`
    : "";
  return `
    <div class="cancel-box">
      <div class="cancel-head">
        <strong>Cancellation Policy</strong>
        ${link}
      </div>
      <div class="cancel-summary">${escapeHtml(policy.summary || "")}</div>
      ${bullets}
      ${facNote}
      ${note}
    </div>`;
}

function hideParkPreview() {
  $("park-preview-panel").classList.add("hidden");
  state.previewDetails = null;
}

function siteFitsEquipment(site) {
  const eqType = ($("f-eq-type").value || "").trim().toLowerCase();
  const eqLen = Number($("f-eq-len").value || 0);
  if (!eqType && !eqLen) return true;

  const perm = site.permitted_equipment || [];
  if (eqType && perm.length > 0) {
    const match = perm.find((e) => String(e.name || "").toLowerCase() === eqType);
    if (!match) return false;
    if (eqLen > 0 && match.max_length && match.max_length < eqLen) return false;
    return true;
  }
  if (eqLen > 0 && site.max_length && site.max_length < eqLen) return false;
  return true;
}

function syncSelectedSiteIdsToInput() {
  const arr = Array.from(state.selectedSiteIds).sort((a, b) => a - b);
  $("f-campsite-ids").value = arr.join(", ");
  $("sel-site-count").textContent = String(arr.length);
  $("mode-all-sites").classList.toggle("active", arr.length === 0);
  $("mode-sel-sites").classList.toggle("active", arr.length > 0);
}

function toggleSiteSelection(siteId) {
  const id = Number(siteId);
  if (state.selectedSiteIds.has(id)) {
    state.selectedSiteIds.delete(id);
  } else {
    state.selectedSiteIds.add(id);
  }
  syncSelectedSiteIdsToInput();
  renderSitePickerAndMarkers();
}

function getFilteredPreviewSites() {
  const d = state.previewDetails;
  if (!d || !d.campsites) return [];
  const q = ($("site-filter-q").value || "").trim().toLowerCase();
  const fitOnly = $("site-filter-fit").checked;
  return d.campsites.filter((s) => {
    if (fitOnly && !siteFitsEquipment(s)) return false;
    if (q) {
      const hay = `${s.name} ${s.loop} ${s.type} ${s.id}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function ensurePreviewMap(lat, lon, isSvgMode = false) {
  const desiredMode = isSvgMode ? "svg" : "geo";
  const mapEl = $("preview-map");
  if (mapEl) mapEl.classList.toggle("svg-mode", isSvgMode);
  const toggleEl = $("pv-layer-toggle");
  if (toggleEl) toggleEl.classList.toggle("hidden", isSvgMode);
  const svgBadge = $("pv-svg-badge");
  if (svgBadge) svgBadge.classList.toggle("hidden", !isSvgMode);

  if (state.previewMap && state.previewMapMode !== desiredMode) {
    state.previewMap.remove();
    state.previewMap = null;
    state.previewBaseLayer = null;
    state.previewMarkersLayer = null;
    state.previewMapFittedKey = "";
  }
  if (!state.previewMap) {
    if (isSvgMode) {
      state.previewMap = L.map("preview-map", {
        crs: L.CRS.Simple,
        zoomControl: true,
        minZoom: -2,
        maxZoom: 3,
        zoomSnap: 0.25,
      });
    } else {
      state.previewMap = L.map("preview-map", { zoomControl: true }).setView([lat ?? 39.55, lon ?? -105.78], 14);
      state.previewBaseLayer = makeBaseLayer(state.previewLayerKey).addTo(state.previewMap);
    }
    state.previewMapMode = desiredMode;
    state.previewMarkersLayer = L.layerGroup().addTo(state.previewMap);
  }
  if (!isSvgMode && lat != null && lon != null) {
    state.previewMap.setView([lat, lon], 14);
  }
  setTimeout(() => state.previewMap && state.previewMap.invalidateSize(), 120);
}

function renderSitePickerAndMarkers() {
  const d = state.previewDetails;
  if (!d) return;

  const eqType = $("f-eq-type").value || "Any";
  const eqLen = Number($("f-eq-len").value || 0);
  $("site-fit-label").textContent = eqType !== "Any" && eqLen > 0
    ? `Fits ${eqType} ${eqLen}ft`
    : (eqLen > 0 ? `Fits ${eqLen}ft` : "Fits setup");

  const hasSites = (d.campsites || []).length > 0;
  const isSvgMode = d.map_mode === "svg" && Boolean(d.svg_map_url) && d.svg_width > 0 && d.svg_height > 0;
  $("site-picker-box").classList.toggle("hidden", !hasSites);
  $("pv-legend").classList.toggle("hidden", !d.has_site_map);
  $("pv-no-sitemap").classList.toggle("hidden", d.has_site_map);

  ensurePreviewMap(d.lat, d.lon, isSvgMode);

  // Render map pins
  if (state.previewMap && state.previewMarkersLayer) {
    state.previewMarkersLayer.clearLayers();
    const fitKey = `${d.provider}:${d.facility_id}:${isSvgMode ? "svg" : "geo"}`;
    const shouldFit = state.previewMapFittedKey !== fitKey;
    const bounds = [];

    if (isSvgMode) {
      const W = Number(d.svg_width);
      const H = Number(d.svg_height);
      const svgBounds = [[0, 0], [H, W]];
      L.imageOverlay(d.svg_map_url, svgBounds).addTo(state.previewMarkersLayer);

      for (const am of (d.map_amenities || [])) {
        if (am.map_x == null || am.map_y == null) continue;
        L.circleMarker([H - Number(am.map_y), Number(am.map_x)], {
          radius: 3.5,
          color: "#1e293b",
          weight: 1,
          fillColor: "#f8fafc",
          fillOpacity: 0.85,
        }).bindTooltip(escapeHtml(am.label || "Amenity"), { direction: "top" })
          .addTo(state.previewMarkersLayer);
      }

      for (const site of d.campsites) {
        if (site.map_x == null || site.map_y == null) continue;
        const fit = siteFitsEquipment(site);
        const sel = state.selectedSiteIds.has(Number(site.id));
        const marker = L.circleMarker([H - Number(site.map_y), Number(site.map_x)], {
          radius: sel ? 9 : (fit ? 7 : 5),
          color: sel ? "#1d4ed8" : (fit ? "#065f46" : "#334155"),
          weight: sel ? 3 : 2,
          fillColor: sel ? "#3b82f6" : (fit ? "#10b981" : "#64748b"),
          fillOpacity: sel ? 0.96 : (fit ? 0.9 : 0.65),
        });
        const metaParts = [
          site.loop ? `Loop: ${escapeHtml(site.loop)}` : "",
          site.max_length ? `Max: ${site.max_length}ft` : "",
          site.driveway_entry ? escapeHtml(site.driveway_entry) : "",
          (site.hookups || []).length ? escapeHtml(site.hookups.join(", ")) : "",
        ].filter(Boolean).join(" • ");
        const imgHtml = site.photo_url
          ? `<img class="site-pop-img" src="${escapeHtml(site.photo_url)}" loading="lazy" onclick="openLightbox('${escapeHtml(site.photo_url)}', 'Site ${escapeHtml(site.name)}')" onerror="this.style.display='none'" />`
          : "";
        marker.bindTooltip(`Site ${escapeHtml(site.name)}`, { direction: "top" });
        marker.bindPopup(`
          <div>
            ${imgHtml}
            <div class="site-pop-title">Site ${escapeHtml(site.name)}</div>
            <div class="site-pop-meta">${escapeHtml(site.type || "")}${metaParts ? "<br/>" + metaParts : ""}</div>
            <div class="site-pop-actions">
              <button type="button" class="btn ${sel ? "btn-danger" : "btn-primary"} btn-xs" onclick="toggleSiteSelection(${site.id})">
                ${sel ? "Remove" : "Watch Site"}
              </button>
              <a class="btn btn-secondary btn-xs" href="${escapeHtml(site.booking_url)}" target="_blank" rel="noopener">Book ↗</a>
            </div>
          </div>`);
        marker.addTo(state.previewMarkersLayer);
      }
      if (shouldFit) {
        state.previewMap.fitBounds(svgBounds, { padding: [12, 12] });
        state.previewMapFittedKey = fitKey;
      }
    } else if (d.has_site_map) {
      for (const site of d.campsites) {
        if (site.lat == null || site.lon == null) continue;
        const fit = siteFitsEquipment(site);
        const sel = state.selectedSiteIds.has(Number(site.id));
        const marker = L.circleMarker([site.lat, site.lon], {
          radius: sel ? 9 : (fit ? 7 : 5.5),
          color: sel ? "#bfdbfe" : (fit ? "#6ee7b7" : "#94a3b8"),
          weight: sel ? 3 : 1.5,
          fillColor: sel ? "#3b82f6" : (fit ? "#2f9e6f" : "#475569"),
          fillOpacity: sel ? 0.95 : (fit ? 0.85 : 0.65),
        });
        const metaParts = [
          site.loop ? `Loop: ${escapeHtml(site.loop)}` : "",
          site.max_length ? `Max: ${site.max_length}ft` : "",
          site.driveway_entry ? escapeHtml(site.driveway_entry) : "",
        ].filter(Boolean).join(" • ");
        const imgHtml = site.photo_url
          ? `<img class="site-pop-img" src="${escapeHtml(site.photo_url)}" loading="lazy" onclick="openLightbox('${escapeHtml(site.photo_url)}', 'Site ${escapeHtml(site.name)}')" onerror="this.style.display='none'" />`
          : "";
        marker.bindPopup(`
          <div>
            ${imgHtml}
            <div class="site-pop-title">Site ${escapeHtml(site.name)}</div>
            <div class="site-pop-meta">${escapeHtml(site.type || "")}${metaParts ? "<br/>" + metaParts : ""}</div>
            <div class="site-pop-actions">
              <button type="button" class="btn ${sel ? "btn-danger" : "btn-primary"} btn-xs" onclick="toggleSiteSelection(${site.id})">
                ${sel ? "Remove" : "Watch Site"}
              </button>
              <a class="btn btn-secondary btn-xs" href="${escapeHtml(site.booking_url)}" target="_blank" rel="noopener">Book ↗</a>
            </div>
          </div>`);
        marker.addTo(state.previewMarkersLayer);
        bounds.push([site.lat, site.lon]);
      }
      if (shouldFit && bounds.length > 1) {
        state.previewMap.fitBounds(bounds, { padding: [26, 26], maxZoom: 17 });
        state.previewMapFittedKey = fitKey;
      }
    } else if (d.lat != null && d.lon != null) {
      L.circleMarker([d.lat, d.lon], {
        radius: 10,
        color: "#6ee7b7",
        weight: 2,
        fillColor: "#2f9e6f",
        fillOpacity: 0.9,
      }).bindPopup(`<strong>${escapeHtml(d.name)}</strong><br/><a href="${escapeHtml(d.official_url)}" target="_blank" rel="noopener">Open Official Map ↗</a>`)
        .addTo(state.previewMarkersLayer);
      if (shouldFit) {
        state.previewMap.setView([d.lat, d.lon], 13);
        state.previewMapFittedKey = fitKey;
      }
    }
  }

  // Render checklist
  if (hasSites) {
    const filtered = getFilteredPreviewSites();
    const listEl = $("site-picker-list");
    listEl.innerHTML = filtered.length
      ? filtered.map((site) => {
          const fit = siteFitsEquipment(site);
          const sel = state.selectedSiteIds.has(Number(site.id));
          const sub = [
            site.loop || "",
            site.max_length ? `${site.max_length}ft` : "",
            site.driveway_entry || "",
          ].filter(Boolean).join(" • ") || site.type;
          return `
            <label class="site-row ${sel ? "selected" : ""} ${fit ? "" : "nofit"}">
              <input type="checkbox" ${sel ? "checked" : ""} data-site-id="${site.id}" />
              <div class="site-row-info">
                <span class="site-row-title">Site ${escapeHtml(site.name)}</span>
                <span class="site-row-sub">${escapeHtml(sub)}</span>
              </div>
              ${site.photo_url ? `<img class="site-row-thumb" src="${escapeHtml(site.photo_url)}" loading="lazy" data-zoom="${escapeHtml(site.photo_url)}" data-cap="Site ${escapeHtml(site.name)}" onerror="this.style.display='none'" />` : ""}
            </label>`;
        }).join("")
      : `<div class="muted" style="padding:8px;">No sites match the current filter.</div>`;

    listEl.querySelectorAll("input[data-site-id]").forEach((cb) => {
      cb.addEventListener("change", () => toggleSiteSelection(cb.dataset.siteId));
    });
    listEl.querySelectorAll("img[data-zoom]").forEach((img) => {
      img.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        openLightbox(img.dataset.zoom, img.dataset.cap);
      });
    });
  }
}

async function loadParkPreview(provider, facilityId) {
  const panel = $("park-preview-panel");
  panel.classList.remove("hidden");
  $("pv-title").textContent = "Loading campground info…";
  $("pv-status").textContent = "";
  $("pv-photos").classList.add("hidden");
  $("pv-info").classList.add("hidden");
  $("pv-gmaps").classList.add("hidden");
  $("pv-official").classList.add("hidden");
  $("site-picker-box").classList.add("hidden");
  $("pv-no-sitemap").classList.add("hidden");

  try {
    const d = await api(`/api/campgrounds/${encodeURIComponent(provider)}/${facilityId}/details`);
    state.previewDetails = d;
    $("pv-title").textContent = `${d.name} (${d.provider_label || provider})`;
    $("pv-status").textContent = d.campsites.length ? `${d.campsites.length} campsites` : "";

    if (d.lat != null && d.lon != null) {
      $("pv-gmaps").href = `https://www.google.com/maps/search/?api=1&query=${d.lat},${d.lon}`;
      $("pv-gmaps").classList.remove("hidden");
    }
    ensurePreviewMap(d.lat, d.lon, d.map_mode === "svg");
    if (d.map_url || d.official_url) {
      $("pv-official").href = d.map_url || d.official_url;
      $("pv-official").classList.remove("hidden");
    }

    const photos = d.photos || [];
    if (photos.length) {
      const strip = $("pv-photos");
      strip.innerHTML = photos.map((p) =>
        `<img class="photo-thumb" src="${escapeHtml(p.url)}" alt="${escapeHtml(p.title || d.name)}" loading="lazy" data-cap="${escapeHtml(p.title || d.name)}" onerror="this.style.display='none'" />`
      ).join("");
      strip.querySelectorAll(".photo-thumb").forEach((img) => {
        img.addEventListener("click", () => openLightbox(img.src, img.dataset.cap));
      });
      strip.classList.remove("hidden");
    }

    const facts = [
      d.stay_limit ? `<strong>Stay limit:</strong> ${escapeHtml(d.stay_limit)}` : "",
      d.phone ? `<strong>Phone:</strong> ${escapeHtml(d.phone)}` : "",
      d.fees ? `<strong>Fees:</strong> ${escapeHtml(d.fees)}` : "",
    ].filter(Boolean);
    const cancelHtml = renderCancellationHtml(d.cancellation_policy);
    const amenitiesHtml = renderAmenitiesStripHtml(d, "pv");
    if (amenitiesHtml || d.description || facts.length || cancelHtml) {
      $("pv-info").innerHTML = `${amenitiesHtml}${d.description ? `<div>${escapeHtml(d.description)}</div>` : ""}${facts.length ? `<div class="pv-facts">${facts.map((f) => `<span>${f}</span>`).join("")}</div>` : ""}${cancelHtml}`;
      $("pv-info").classList.remove("hidden");
      loadClimateIntoSlot("pv", d.lat, d.lon, $("f-start-date")?.value || "", $("f-end-date")?.value || "");
    }

    syncSelectedSiteIdsToInput();
    renderSitePickerAndMarkers();
  } catch (err) {
    $("pv-title").textContent = "Preview unavailable";
    $("pv-status").textContent = err.message;
  }
}

function setLocationLocked(locked) {
  state.locationLocked = Boolean(locked);
  const badge = $("location-locked-badge");
  const box = $("modal-lookup-box");
  if (badge) badge.classList.toggle("hidden", !state.locationLocked);
  if (box) box.classList.toggle("hidden", state.locationLocked);
  ["f-provider", "f-campground-ids", "f-rec-area-ids"].forEach((id) => {
    const el = $(id);
    if (el) el.disabled = state.locationLocked;
  });
}

/* ---------- Add/Edit Search Modal ---------- */
function openNewSearch() {
  const s = state.settings;
  setLocationLocked(false);
  $("search-modal-title").textContent = "New Search";
  $("f-id").value = "";
  $("f-name").value = "";
  $("f-provider").value = "RecreationDotGov";
  $("f-campground-ids").value = "";
  $("f-rec-area-ids").value = "";
  $("f-campsite-ids").value = "";
  state.selectedParks = [];
  state.selectedSiteIds = new Set();
  syncSelectedSiteIdsToInput();
  state.nameAutoFilled = false;
  renderSelectedParks();
  hideParkPreview();
  $("lookup-query").value = "";
  $("lookup-all-states").checked = false;
  $("lookup-results").classList.add("hidden");
  $("advanced-location").open = false;
  $("f-start-date").value = "";
  $("f-end-date").value = "";
  $("f-flexible-window").checked = false;
  $("f-nights").value = 2;
  const now = new Date();
  state.calYear = now.getFullYear();
  state.calMonth = now.getMonth();
  updateDateSummaryAndNights();
  renderCalendar();
  $("f-eq-type").value = s.default_equipment_type ?? "Trailer";
  $("f-eq-len").value = s.default_equipment_length ?? 25;
  $("f-weekends").checked = false;
  $("f-days").value = "";
  $("f-poll").value = s.default_polling_interval ?? 10;
  $("f-forever").checked = true;
  $("f-auto-expire").checked = true;
  $("f-debug").checked = false;
  $("f-notes").value = "";
  $("f-start-now").checked = true;
  $("f-start-now-wrap").classList.remove("hidden");
  openModal("search-modal");
  setTimeout(() => $("lookup-query").focus(), 50);
}

function openEditSearch(id) {
  const item = state.searches.find((s) => s.id === id);
  if (!item) return;
  setLocationLocked(true);
  $("search-modal-title").textContent = `Edit: ${item.name}`;
  $("f-id").value = item.id;
  $("f-name").value = item.name;
  $("f-provider").value = item.provider;
  $("f-campground-ids").value = (item.campground_ids || []).join(", ");
  $("f-rec-area-ids").value = (item.rec_area_ids || []).join(", ");
  $("f-campsite-ids").value = (item.campsite_ids || []).join(", ");
  state.selectedSiteIds = new Set((item.campsite_ids || []).map(Number));
  syncSelectedSiteIdsToInput();
  state.selectedParks = (item.campground_ids || []).map((cgId) => ({
    id: cgId,
    name: parkNameForId(item.provider, cgId),
    provider: item.provider,
    provider_label: PROVIDER_SHORT[item.provider] || item.provider,
  }));
  state.nameAutoFilled = false;
  renderSelectedParks();
  $("lookup-query").value = "";
  $("lookup-results").classList.add("hidden");
  $("advanced-location").open = Boolean((item.rec_area_ids || []).length);
  $("f-start-date").value = item.start_date;
  $("f-end-date").value = item.end_date;
  const spanNights = nightsBetween(item.start_date, item.end_date);
  $("f-flexible-window").checked = spanNights > 0 && item.nights < spanNights;
  $("f-nights").value = item.nights;
  const startDt = parseIsoDate(item.start_date) || new Date();
  state.calYear = startDt.getFullYear();
  state.calMonth = startDt.getMonth();
  updateDateSummaryAndNights();
  renderCalendar();
  $("f-eq-type").value = item.equipment_type;
  $("f-eq-len").value = item.equipment_length;
  $("f-weekends").checked = !!item.weekends_only;
  $("f-days").value = (item.days_of_week || []).join(", ");
  $("f-poll").value = item.polling_interval ?? 10;
  $("f-forever").checked = !!item.search_forever;
  $("f-auto-expire").checked = !!item.auto_expire;
  $("f-debug").checked = !!item.debug;
  $("f-notes").value = item.notes || "";
  $("f-start-now-wrap").classList.add("hidden");
  openModal("search-modal");
  if ((item.campground_ids || []).length > 0) {
    loadParkPreview(item.provider, item.campground_ids[0]);
  } else {
    hideParkPreview();
  }
}

let _lookupTimer = null;
async function runUnifiedLookup() {
  const q = $("lookup-query").value.trim();
  const box = $("lookup-results");
  if (q.length < 2) {
    box.classList.add("hidden");
    return;
  }
  const allStates = $("lookup-all-states").checked;
  box.classList.remove("hidden");
  box.innerHTML = `<div class="muted" style="padding:4px 2px;">Searching Federal, CO State Parks &amp; Larimer County...</div>`;
  try {
    const data = await api(`/api/lookup/all?q=${encodeURIComponent(q)}&all_states=${allStates}`);
    if (!data.results.length) {
      box.innerHTML = `<div class="muted" style="padding:4px 2px;">No matches found${allStates ? "" : " in Colorado — try checking All US"}.</div>`;
      return;
    }
    box.innerHTML = data.results.map((r, idx) => `
      <div class="lookup-item" data-ridx="${idx}">
        <div><strong>${escapeHtml(r.name)}</strong>${r.recreation_area ? ` <span class="muted">${escapeHtml(r.recreation_area)}</span>` : ""}</div>
        <div class="lookup-badges">
          <span class="badge badge-info">${escapeHtml(r.provider_label || r.provider)}</span>
          <span class="badge badge-muted">#${r.id}</span>
        </div>
      </div>`).join("");
    box.querySelectorAll(".lookup-item").forEach((el) => {
      el.addEventListener("click", () => {
        const r = data.results[Number(el.dataset.ridx)];
        addSelectedPark({
          id: r.id,
          name: r.name,
          provider: r.provider,
          provider_label: r.provider_label || r.provider,
        });
      });
    });
  } catch (err) {
    box.innerHTML = `<div class="sc-error">${escapeHtml(err.message)}</div>`;
  }
}

function setupSearchForm() {
  $("f-name").addEventListener("input", () => { state.nameAutoFilled = false; });

  // Calendar & date range wiring
  $("cal-prev").addEventListener("click", () => {
    state.calMonth -= 1;
    if (state.calMonth < 0) { state.calMonth = 11; state.calYear -= 1; }
    renderCalendar();
  });
  $("cal-next").addEventListener("click", () => {
    state.calMonth += 1;
    if (state.calMonth > 11) { state.calMonth = 0; state.calYear += 1; }
    renderCalendar();
  });
  ["f-start-date", "f-end-date"].forEach((id) => {
    $(id).addEventListener("change", () => {
      const dt = parseIsoDate($(id).value);
      if (dt) { state.calYear = dt.getFullYear(); state.calMonth = dt.getMonth(); }
      updateDateSummaryAndNights();
      renderCalendar();
    });
  });
  $("f-flexible-window").addEventListener("change", updateDateSummaryAndNights);
  $("f-nights").addEventListener("input", updateDateSummaryAndNights);

  // Prevent clicking a (?) icon inside a <label> from toggling its checkbox
  document.addEventListener("click", (e) => {
    if (e.target.classList && e.target.classList.contains("help-dot")) {
      e.preventDefault();
      e.stopPropagation();
      e.target.focus();
    }
  });

  // Lightbox close handlers
  $("lightbox-close").addEventListener("click", () => closeModal("lightbox"));
  $("lightbox-close-bg").addEventListener("click", () => closeModal("lightbox"));

  // Preview map layer toggle (Topo / Satellite)
  document.querySelectorAll("[data-layer]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-layer]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.previewLayerKey = btn.dataset.layer;
      if (state.previewMap) {
        state.previewBaseLayer = swapBaseLayer(state.previewMap, state.previewBaseLayer, state.previewLayerKey);
      }
    });
  });

  // Site picker controls
  $("mode-all-sites").addEventListener("click", () => {
    state.selectedSiteIds.clear();
    syncSelectedSiteIdsToInput();
    renderSitePickerAndMarkers();
  });
  $("mode-sel-sites").addEventListener("click", () => {
    $("site-picker-list").scrollIntoView({ behavior: "smooth", block: "nearest" });
  });
  $("site-filter-q").addEventListener("input", renderSitePickerAndMarkers);
  $("site-filter-fit").addEventListener("change", renderSitePickerAndMarkers);
  $("btn-sites-select-all").addEventListener("click", () => {
    getFilteredPreviewSites().forEach((s) => state.selectedSiteIds.add(Number(s.id)));
    syncSelectedSiteIdsToInput();
    renderSitePickerAndMarkers();
  });
  $("btn-sites-clear").addEventListener("click", () => {
    state.selectedSiteIds.clear();
    syncSelectedSiteIdsToInput();
    renderSitePickerAndMarkers();
  });
  ["f-eq-type", "f-eq-len"].forEach((id) => {
    $(id).addEventListener("change", () => {
      if (state.previewDetails) renderSitePickerAndMarkers();
    });
  });
  $("f-campsite-ids").addEventListener("change", () => {
    const ids = $("f-campsite-ids").value.split(",").map((x) => x.trim()).filter((x) => /^\d+$/.test(x)).map(Number);
    state.selectedSiteIds = new Set(ids);
    syncSelectedSiteIdsToInput();
    if (state.previewDetails) renderSitePickerAndMarkers();
  });

  $("btn-lookup").addEventListener("click", runUnifiedLookup);
  $("lookup-all-states").addEventListener("change", () => {
    if ($("lookup-query").value.trim().length >= 2) runUnifiedLookup();
  });
  $("lookup-query").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      runUnifiedLookup();
    }
  });
  $("lookup-query").addEventListener("input", () => {
    clearTimeout(_lookupTimer);
    if ($("lookup-query").value.trim().length < 2) {
      $("lookup-results").classList.add("hidden");
      return;
    }
    _lookupTimer = setTimeout(runUnifiedLookup, 350);
  });

  // Keep chips in sync when user edits manual IDs under Advanced
  $("f-campground-ids").addEventListener("change", () => {
    const prov = $("f-provider").value;
    const ids = $("f-campground-ids").value.split(",").map((x) => x.trim()).filter((x) => /^\d+$/.test(x)).map(Number);
    state.selectedParks = ids.map((cgId) => ({
      id: cgId,
      name: parkNameForId(prov, cgId),
      provider: prov,
      provider_label: PROVIDER_SHORT[prov] || prov,
    }));
    renderSelectedParks();
  });

  $("search-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = $("f-id").value;
    const cgIds = $("f-campground-ids").value.trim();
    const raIds = $("f-rec-area-ids").value.trim();
    const csIds = $("f-campsite-ids").value.trim();
    if (!cgIds && !raIds && !csIds) {
      toast("Pick a campground (or enter an ID under Advanced).", true);
      return;
    }
    const autoName = state.selectedParks.length
      ? state.selectedParks.map((p) => p.name).join(" + ")
      : `Search #${cgIds || raIds || csIds}`;
    const startDate = $("f-start-date").value;
    const endDate = $("f-end-date").value;
    const totalNights = nightsBetween(startDate, endDate);
    if (totalNights <= 0) {
      toast("Checkout date must be after arrival date.", true);
      return;
    }
    const nights = $("f-flexible-window").checked
      ? Math.max(1, Math.min(totalNights, Number($("f-nights").value || 1)))
      : totalNights;
    const payload = {
      name: $("f-name").value.trim() || autoName,
      provider: $("f-provider").value,
      campground_ids: cgIds,
      rec_area_ids: raIds,
      campsite_ids: csIds,
      start_date: startDate,
      end_date: endDate,
      nights,
      equipment_type: $("f-eq-type").value,
      equipment_length: Number($("f-eq-len").value),
      weekends_only: $("f-weekends").checked,
      days_of_week: $("f-days").value,
      polling_interval: Math.max(5, Number($("f-poll").value || 10)),
      continuous: true,
      search_forever: $("f-forever").checked,
      auto_expire: $("f-auto-expire").checked,
      debug: $("f-debug").checked,
      notes: $("f-notes").value.trim(),
    };
    try {
      if (id) {
        await api(`/api/searches/${id}`, { method: "PUT", body: JSON.stringify(payload) });
        toast("Search updated");
      } else {
        payload.start_now = $("f-start-now").checked;
        await api("/api/searches", { method: "POST", body: JSON.stringify(payload) });
        toast("Search created");
      }
      closeModal("search-modal");
      await loadSearches();
    } catch (err) { toast(err.message, true); }
  });
}

/* ---------- Inspect (Sites & Live Logs) ---------- */
async function openInspect(searchId, tab = "sites") {
  state.inspectSearchId = searchId;
  const item = state.searches.find((s) => s.id === searchId);
  state.foundSearchObj = item || null;
  $("inspect-title").textContent = item ? item.name : "Search Details";
  $("log-download").href = `/api/searches/${searchId}/logs/download`;
  // Default to table view on open
  $("btn-found-view-table").classList.add("active");
  $("btn-found-view-map").classList.remove("active");
  $("found-sites-table-wrap").classList.remove("hidden");
  $("found-sites-map-wrap").classList.add("hidden");
  openModal("inspect-modal");
  switchInspectTab(tab);
}

async function renderFoundSitesMap() {
  const s = state.foundSearchObj;
  if (!s || !(s.campground_ids || []).length) return;
  try {
    const d = await api(`/api/campgrounds/${encodeURIComponent(s.provider)}/${s.campground_ids[0]}/details`);
    const lat = d.lat ?? 39.55;
    const lon = d.lon ?? -105.78;
    if (!state.foundMap) {
      state.foundMap = L.map("found-map", { zoomControl: true }).setView([lat, lon], 14);
      state.foundBaseLayer = makeBaseLayer(state.foundLayerKey).addTo(state.foundMap);
      state.foundMarkersLayer = L.layerGroup().addTo(state.foundMap);
    }
    state.foundMarkersLayer.clearLayers();
    setTimeout(() => state.foundMap && state.foundMap.invalidateSize(), 120);

    const byId = new Map((d.campsites || []).map((c) => [Number(c.id), c]));
    const bounds = [];
    for (const fs of state.foundSitesData) {
      const meta = byId.get(Number(fs.campsite_id));
      if (!meta || meta.lat == null || meta.lon == null) continue;
      const m = L.circleMarker([meta.lat, meta.lon], {
        radius: 9,
        color: "#6ee7b7",
        weight: 2.5,
        fillColor: "#2f9e6f",
        fillOpacity: 0.92,
      });
      const imgHtml = meta.photo_url
        ? `<img class="site-pop-img" src="${escapeHtml(meta.photo_url)}" loading="lazy" onclick="openLightbox('${escapeHtml(meta.photo_url)}', 'Site ${escapeHtml(fs.site_name || meta.name)}')" onerror="this.style.display='none'" />`
        : "";
      m.bindPopup(`
        <div>
          ${imgHtml}
          <div class="site-pop-title">Site ${escapeHtml(fs.site_name || meta.name)}</div>
          <div class="site-pop-meta">${escapeHtml(fs.booking_date)} → ${escapeHtml(fs.booking_end_date)} (${fs.booking_nights}n)<br/>${escapeHtml(fs.loop_name || "")}${fs.max_length ? ` • ${fs.max_length}ft` : ""}</div>
          ${fs.booking_url ? `<a class="btn btn-primary btn-xs" href="${escapeHtml(fs.booking_url)}" target="_blank" rel="noopener">Book ↗</a>` : ""}
        </div>`);
      m.addTo(state.foundMarkersLayer);
      bounds.push([meta.lat, meta.lon]);
    }
    if (bounds.length > 1) {
      state.foundMap.fitBounds(bounds, { padding: [30, 30], maxZoom: 17 });
    } else if (bounds.length === 1) {
      state.foundMap.setView(bounds[0], 16);
    } else {
      L.circleMarker([lat, lon], {
        radius: 10, color: "#6ee7b7", weight: 2, fillColor: "#2f9e6f", fillOpacity: 0.9,
      }).bindPopup(`<strong>${escapeHtml(d.name)}</strong><br/>${d.official_url ? `<a href="${escapeHtml(d.official_url)}" target="_blank" rel="noopener">Official Map ↗</a>` : ""}`)
        .addTo(state.foundMarkersLayer);
      state.foundMap.setView([lat, lon], 13);
    }
  } catch (err) {
    toast(`Map load failed: ${err.message}`, true);
  }
}

function switchInspectTab(tab) {
  document.querySelectorAll(".tab-sm").forEach((b) => b.classList.toggle("active", b.dataset.itab === tab));
  $("itab-sites").classList.toggle("hidden", tab !== "sites");
  $("itab-logs").classList.toggle("hidden", tab !== "logs");
  if (tab === "sites") {
    stopLogStream();
    loadSites(state.inspectSearchId);
  } else {
    startLogStream(state.inspectSearchId);
  }
}

async function loadSites(searchId) {
  const data = await api(`/api/searches/${searchId}/sites`);
  state.foundSitesData = data.sites || [];
  $("sites-summary").textContent = `${data.sites.length} unique site/date match(es) recorded`;
  $("sites-tbody").innerHTML = data.sites.length
    ? data.sites.map((s) => `
      <tr>
        <td><strong>${escapeHtml(s.site_name || s.campsite_id)}</strong></td>
        <td>${escapeHtml(s.loop_name || "—")}</td>
        <td>${escapeHtml(s.booking_date)} → ${escapeHtml(s.booking_end_date)}</td>
        <td>${s.booking_nights ?? "—"}</td>
        <td>${escapeHtml(s.campsite_type || "—")}</td>
        <td>${s.max_length ? `${escapeHtml(s.max_length)} ft` : "—"}</td>
        <td>${s.booking_url ? `<a href="${escapeHtml(s.booking_url)}" target="_blank" rel="noopener">Book ↗</a>` : "—"}</td>
      </tr>`).join("")
    : `<tr><td colspan="7" class="muted" style="text-align:center;padding:24px;">No matching campsites recorded yet.</td></tr>`;
}

function renderLogView() {
  const filter = $("log-filter").value.trim().toLowerCase();
  const lines = filter ? state.rawLogLines.filter((l) => l.toLowerCase().includes(filter)) : state.rawLogLines;
  const out = $("log-output");
  out.textContent = lines.join("\n");
  if ($("log-autoscroll").checked) out.scrollTop = out.scrollHeight;
}

function startLogStream(searchId) {
  stopLogStream();
  state.rawLogLines = [];
  $("log-output").textContent = "Connecting to log stream...";
  const es = new EventSource(`/api/searches/${searchId}/logs/stream`);
  state.logSource = es;
  es.onmessage = (evt) => {
    state.rawLogLines.push(evt.data);
    if (state.rawLogLines.length > 1500) state.rawLogLines.shift();
    renderLogView();
  };
  es.onerror = () => {
    // Keep silent during normal reconnects
  };
}

function stopLogStream() {
  if (state.logSource) {
    state.logSource.close();
    state.logSource = null;
  }
}

function formatHaTargetLabel(id) {
  if (id === "persistent_notification") return "Web Portal";
  if (id === "notify") return "All";
  if (id.startsWith("mobile_app_")) {
    return id
      .slice("mobile_app_".length)
      .split("_")
      .map((w) => (w ? w[0].toUpperCase() + w.slice(1) : ""))
      .join(" ");
  }
  return id;
}

function getSelectedHaTargets() {
  const checked = getCheckedValues("s-ha-services-list");
  // Avoid double-notifying phones: `All` (`notify`) is a select-all UI toggle when specific targets are checked
  const specific = checked.filter((v) => v !== "notify");
  return specific.length ? specific : checked;
}

function wireHaTargetSelectAll() {
  const wrap = $("s-ha-services-list");
  if (!wrap) return;
  const allBox = wrap.querySelector('input[value="notify"]');
  const others = Array.from(wrap.querySelectorAll('input[type="checkbox"]')).filter((cb) => cb.value !== "notify");
  if (!allBox) return;
  // Reflect "All" checked when every specific target is selected
  if (others.length && others.every((cb) => cb.checked)) {
    allBox.checked = true;
  }
  allBox.addEventListener("change", () => {
    others.forEach((cb) => { cb.checked = allBox.checked; });
  });
  others.forEach((cb) => {
    cb.addEventListener("change", () => {
      allBox.checked = others.length > 0 && others.every((o) => o.checked);
    });
  });
}

/* ---------- Settings ---------- */
function updateHomeVerifyLink() {
  const lat = _validCoord($("s-home-lat")?.value, -90, 90);
  const lon = _validCoord($("s-home-lon")?.value, -180, 180);
  const ok = lat != null && lon != null;
  const badge = $("settings-home-status");
  if (badge) {
    badge.className = `badge ${ok ? "badge-running" : "badge-muted"}`;
    badge.textContent = ok ? "Configured" : "Not set";
  }
  const link = $("s-home-verify-link");
  if (link) {
    if (ok) {
      link.href = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(lat)},${encodeURIComponent(lon)}`;
      link.classList.remove("hidden");
    } else {
      link.classList.add("hidden");
    }
  }
}

async function loadSettings() {
  const data = await api("/api/settings");
  state.settings = data.settings;
  state.secretsStatus = data.secrets_status;
  await loadHaServices();

  const s = state.settings;
  const sec = state.secretsStatus;
  $("s-ha-url").value = s.ha_url || "";
  $("s-ha-token").value = "";
  $("ha-token-badge").textContent = sec.has_ha_token ? "(Saved)" : "(Not set)";
  $("s-global-prefix").value = s.ha_title_prefix || s.email_title_prefix || "CampScout";
  $("s-global-priority").value = s.ha_mobile_priority || s.email_priority || "high";
  $("s-global-buttons").checked = s.ha_action_buttons !== false && s.email_action_buttons !== false;
  $("s-global-grouped").checked = s.ha_grouped_alerts !== false && s.email_grouped_alerts !== false;

  $("s-ha-channel").value = s.ha_mobile_channel || "CampScout";
  const isPersistent = s.ha_mobile_sticky !== false;
  $("s-ha-persist-on").checked = isPersistent;
  $("s-ha-persist-off").checked = !isPersistent;
  $("s-ha-notify-errors").checked = s.ha_notify_errors !== false;
  $("s-ha-notify-health").checked = s.ha_notify_health !== false;
  $("s-ha-fire-event").checked = !!s.ha_fire_event;
  $("s-ha-ssl").checked = !!s.ha_verify_ssl;

  const connBox = $("ha-connection-details");
  if (connBox) connBox.open = !state.haInfo.connected || !sec.has_ha_token;

  const selectedHa = String(s.ha_default_services || "").split(",").map((x) => x.trim()).filter(Boolean);
  const haOpts = (state.haInfo.notify_services || []).map((svc) => ({
    id: svc.id,
    label: formatHaTargetLabel(svc.id),
  }));
  selectedHa.forEach((t) => {
    if (!haOpts.find((o) => o.id === t)) haOpts.push({ id: t, label: formatHaTargetLabel(t) });
  });
  // Ensure Web Portal and All are easy to find (All first, Web Portal included)
  haOpts.sort((a, b) => {
    if (a.id === "notify") return -1;
    if (b.id === "notify") return 1;
    if (a.id === "persistent_notification") return 1;
    if (b.id === "persistent_notification") return -1;
    return a.label.localeCompare(b.label);
  });
  const effectiveSelected = selectedHa.includes("notify")
    ? haOpts.map((o) => o.id)
    : selectedHa;
  renderChipChecks("s-ha-services-list", haOpts, effectiveSelected);
  wireHaTargetSelectAll();

  $("s-email-server").value = s.email_smtp_server || "smtp.gmail.com";
  $("s-email-port").value = s.email_smtp_port || 465;
  $("s-email-starttls").checked = !!s.email_use_starttls;
  $("s-email-user").value = s.email_username || "";
  $("s-email-pass").value = "";
  $("email-pw-badge").textContent = sec.has_email_password ? "(Saved)" : "(Not set)";
  $("s-email-from").value = s.email_from_address || "";
  $("s-email-to").value = s.email_default_to || "";
  $("s-email-subject").value = s.email_subject_line || "CampScout Notification";
  $("s-email-html").checked = s.email_html_format !== false;

  const emailOk = Boolean(s.email_username && s.email_default_to && sec.has_email_password);
  const emailBadge = $("settings-email-status");
  if (emailBadge) {
    emailBadge.className = `badge ${emailOk ? "badge-running" : "badge-muted"}`;
    emailBadge.textContent = emailOk ? "Configured" : "Not configured";
  }
  const emailConn = $("email-connection-details");
  if (emailConn) emailConn.open = !emailOk;

  $("s-def-eq-type").value = s.default_equipment_type ?? "Trailer";
  $("s-def-eq-len").value = s.default_equipment_length ?? 25;
  $("s-def-poll").value = s.default_polling_interval ?? 10;
  $("s-realert").value = s.global_realert_hours ?? 0;
  $("s-global-first-try").checked = s.global_notify_first_try !== false;
  $("s-global-offline").checked = s.global_offline_search !== false;
  $("s-quiet-enabled").checked = !!s.quiet_hours_enabled;
  $("s-quiet-start").value = s.quiet_hours_start || "22:00";
  $("s-quiet-end").value = s.quiet_hours_end || "07:00";
  renderChipChecks("s-def-notifs", state.meta.notification_methods, s.default_notifications || ["homeassistant", "email"]);

  $("ntfy-badge").textContent = sec.has_ntfy_topic ? "(Saved)" : "";
  $("pushover-user-badge").textContent = sec.has_pushover_push_user ? "(Saved)" : "";
  $("pushover-token-badge").textContent = sec.has_pushover_push_token ? "(Saved)" : "";
  $("webhook-badge").textContent = sec.has_webhook_url ? "(Saved)" : "";

  $("s-home-lat").value = s.home_lat ?? "";
  $("s-home-lon").value = s.home_lon ?? "";
  updateHomeVerifyLink();

  await loadPortalHealthStatus();
}

function renderPortalHealthTable(data) {
  const summary = $("portal-check-summary");
  const tbody = $("portal-check-tbody");
  const meta = $("portal-check-meta");
  const results = data.results || [];
  if (!data.checked_at) {
    summary.className = "badge badge-muted";
    summary.textContent = "Pending daily check";
  } else {
    const allOk = data.passed === data.total;
    summary.className = `badge ${allOk ? "badge-running" : "badge-error"}`;
    summary.textContent = `${data.passed}/${data.total} OK`;
    meta.innerHTML = `Last checked at ${escapeHtml(data.checked_at)} (auto-runs daily) • Offline unit tests: <code>scripts/run_tests.sh</code>`;
  }
  tbody.innerHTML = results.map((r) => {
    const isPending = r.status === "pending";
    const isOk = r.ok === true;
    const dotCls = isPending ? "pending" : (isOk ? "ok" : "error");
    const badgeCls = isPending ? "badge-muted" : (isOk ? "badge-running" : "badge-error");
    const label = isPending ? "PENDING" : (isOk ? "OK" : "FAIL");
    const detail = isPending
      ? `<span class="muted">Waiting for first check</span>`
      : (isOk ? escapeHtml(r.sample) : `<span style="color:#fca5a5;">${escapeHtml(r.error)}</span>`);
    return `
      <tr>
        <td><span class="status-dot ${dotCls}"></span><strong>${escapeHtml(r.label)}</strong><div class="muted">${escapeHtml(r.provider)}</div></td>
        <td><span class="badge ${badgeCls}">${label}</span></td>
        <td>${isPending ? "—" : r.count}</td>
        <td>${isPending ? "—" : `${r.elapsed_ms} ms`}</td>
        <td>${detail}</td>
      </tr>`;
  }).join("");
}

async function loadPortalHealthStatus() {
  try {
    const data = await api("/api/health/portals");
    renderPortalHealthTable(data);
  } catch (err) {
    $("portal-check-summary").textContent = "Load failed";
  }
}

function setupSettingsHandlers() {
  $("btn-gmail-ssl").addEventListener("click", () => {
    $("s-email-server").value = "smtp.gmail.com";
    $("s-email-port").value = 465;
    $("s-email-starttls").checked = false;
  });
  $("btn-gmail-tls").addEventListener("click", () => {
    $("s-email-server").value = "smtp.gmail.com";
    $("s-email-port").value = 587;
    $("s-email-starttls").checked = true;
  });

  $("btn-save-settings").addEventListener("click", async () => {
    const sharedPrefix = $("s-global-prefix").value.trim() || "CampScout";
    const sharedPriority = $("s-global-priority").value || "high";
    const sharedEmailPriority = sharedPriority === "high" ? "high" : "normal";
    const sharedButtons = $("s-global-buttons").checked;
    const sharedGrouped = $("s-global-grouped").checked;
    const payload = {
      settings: {
        ha_url: $("s-ha-url").value.trim(),
        ha_verify_ssl: $("s-ha-ssl").checked,
        ha_default_services: getSelectedHaTargets().join(",") || "notify",
        ha_grouped_alerts: sharedGrouped,
        ha_title_prefix: sharedPrefix,
        ha_mobile_priority: sharedPriority,
        ha_mobile_channel: $("s-ha-channel").value.trim() || "CampScout",
        ha_mobile_sticky: $("s-ha-persist-on").checked,
        ha_action_buttons: sharedButtons,
        ha_notify_errors: $("s-ha-notify-errors").checked,
        ha_notify_health: $("s-ha-notify-health").checked,
        ha_fire_event: $("s-ha-fire-event").checked,
        email_smtp_server: $("s-email-server").value.trim(),
        email_smtp_port: Number($("s-email-port").value || 465),
        email_use_starttls: $("s-email-starttls").checked,
        email_username: $("s-email-user").value.trim(),
        email_from_address: $("s-email-from").value.trim(),
        email_default_to: $("s-email-to").value.trim(),
        email_subject_line: $("s-email-subject").value.trim() || "CampScout Notification",
        email_title_prefix: sharedPrefix,
        email_priority: sharedEmailPriority,
        email_action_buttons: sharedButtons,
        email_grouped_alerts: sharedGrouped,
        email_html_format: $("s-email-html").checked,
        default_equipment_type: $("s-def-eq-type").value,
        default_equipment_length: Number($("s-def-eq-len").value || 0),
        default_polling_interval: Math.max(5, Number($("s-def-poll").value || 10)),
        global_realert_hours: Math.max(0, Number($("s-realert").value || 0)),
        global_notify_first_try: $("s-global-first-try").checked,
        global_offline_search: $("s-global-offline").checked,
        quiet_hours_enabled: $("s-quiet-enabled").checked,
        quiet_hours_start: $("s-quiet-start").value || "22:00",
        quiet_hours_end: $("s-quiet-end").value || "07:00",
        default_notifications: getCheckedValues("s-def-notifs"),
        home_lat: $("s-home-lat").value.trim() !== "" ? Number($("s-home-lat").value) : null,
        home_lon: $("s-home-lon").value.trim() !== "" ? Number($("s-home-lon").value) : null,
      },
      restart_running: true,
      secrets: {
        HA_TOKEN: $("s-ha-token").value.trim(),
        EMAIL_PASSWORD: $("s-email-pass").value.trim(),
        NTFY_TOPIC: $("s-ntfy-topic").value.trim(),
        PUSHOVER_PUSH_USER: $("s-pushover-user").value.trim(),
        PUSHOVER_PUSH_TOKEN: $("s-pushover-token").value.trim(),
        WEBHOOK_URL: $("s-webhook-url").value.trim(),
      },
    };
    try {
      const res = await api("/api/settings", { method: "PUT", body: JSON.stringify(payload) });
      const restarted = res.restarted_searches || 0;
      $("settings-save-msg").textContent = restarted
        ? `Saved! Restarted ${restarted} running search(es).`
        : "Settings saved!";
      toast(restarted ? `Settings saved & restarted ${restarted} search(es)` : "Settings saved!");
      await loadSettings();
    } catch (err) { toast(err.message, true); }
  });

  async function sendHaTest(targetList, label) {
    const msgEl = $("ha-test-msg");
    msgEl.textContent = `Sending ${label}...`;
    try {
      const target = targetList.join(",");
      const res = await api("/api/test/homeassistant", { method: "POST", body: JSON.stringify({ target }) });
      const failed = res.failed_targets || [];
      if (failed.length) {
        const sentTxt = (res.targets || []).length ? `Sent to ${res.targets.join(", ")} — ` : "";
        msgEl.textContent = `${sentTxt}Failed: ${failed.join("; ")}`;
        toast(`HA test partial failure (${failed.length} failed)`, true);
      } else {
        msgEl.textContent = `Sent ${label} to ${(res.targets || []).join(", ")}`;
        toast(`Test Home Assistant ${label} sent!`);
      }
    } catch (err) {
      msgEl.textContent = `Error: ${err.message}`;
      toast(err.message, true);
    }
  }

  $("btn-test-ha").addEventListener("click", () => sendHaTest(getSelectedHaTargets(), "alert"));

  $("s-home-lat").addEventListener("input", updateHomeVerifyLink);
  $("s-home-lon").addEventListener("input", updateHomeVerifyLink);
  $("s-home-lat").addEventListener("paste", (ev) => {
    const txt = (ev.clipboardData || window.clipboardData)?.getData("text") || "";
    const m = txt.trim().match(/^(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)$/);
    if (!m) return;
    const lat = _validCoord(m[1], -90, 90);
    const lon = _validCoord(m[2], -180, 180);
    if (lat == null || lon == null) return;
    ev.preventDefault();
    $("s-home-lat").value = lat;
    $("s-home-lon").value = lon;
    updateHomeVerifyLink();
    toast("Split pasted coordinates into Latitude & Longitude!");
  });

  $("btn-test-email").addEventListener("click", async () => {
    const msgEl = $("email-test-msg");
    msgEl.textContent = "Sending...";
    try {
      const target = $("s-email-to").value.trim();
      const res = await api("/api/test/email", { method: "POST", body: JSON.stringify({ target }) });
      msgEl.textContent = `Sent to ${res.recipients.join(", ")}`;
      toast("Test email sent!");
    } catch (err) {
      msgEl.textContent = `Error: ${err.message}`;
      toast(err.message, true);
    }
  });

  $("btn-verify-portals").addEventListener("click", async () => {
    const btn = $("btn-verify-portals");
    const summary = $("portal-check-summary");
    const wrap = $("portal-check-results");
    const tbody = $("portal-check-tbody");
    const meta = $("portal-check-meta");

    btn.disabled = true;
    btn.textContent = "Checking portals…";
    summary.className = "badge badge-info";
    summary.textContent = "Checking…";
    wrap.classList.remove("hidden");
    tbody.innerHTML = `<tr><td colspan="5" class="muted" style="text-align:center;padding:18px;">Testing all integrated campground portals in parallel…</td></tr>`;

    try {
      const data = await api("/api/health/portals", { method: "POST" });
      renderPortalHealthTable(data);
      const allOk = data.passed === data.total;
      toast(allOk ? `All ${data.total} portals healthy!` : `${data.passed}/${data.total} portals passed`, !allOk);
    } catch (err) {
      summary.className = "badge badge-error";
      summary.textContent = "Error";
      tbody.innerHTML = `<tr><td colspan="5" class="sc-error">${escapeHtml(err.message)}</td></tr>`;
      toast(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = "Verify All Portals";
    }
  });
}

/* ---------- Boot ---------- */
async function init() {
  setupTabs();
  setupSearchForm();
  setupSettingsHandlers();

  $("btn-new-search").addEventListener("click", openNewSearch);

  $("btn-start-all").addEventListener("click", async () => {
    const res = await api("/api/searches/start-all", { method: "POST" });
    toast(`Started ${res.started} search(es)`);
    await loadSearches();
  });
  $("btn-stop-all").addEventListener("click", async () => {
    await api("/api/searches/stop-all", { method: "POST" });
    toast("All searches stopped");
    await loadSearches();
  });

  $("log-filter").addEventListener("input", renderLogView);
  $("btn-clear-logs").addEventListener("click", async () => {
    if (!state.inspectSearchId) return;
    await api(`/api/searches/${state.inspectSearchId}/logs`, { method: "DELETE" });
    state.rawLogLines = [];
    renderLogView();
    toast("Logs cleared");
  });
  $("btn-reset-sites").addEventListener("click", async () => {
    if (!state.inspectSearchId || !confirm("Clear recorded seen campsites so Camply can re-alert?")) return;
    await api(`/api/searches/${state.inspectSearchId}/sites/reset?restart=true`, { method: "POST" });
    await loadSites(state.inspectSearchId);
    await loadSearches();
    toast("Seen state reset");
  });

  $("btn-found-view-table").addEventListener("click", () => {
    $("btn-found-view-table").classList.add("active");
    $("btn-found-view-map").classList.remove("active");
    $("found-sites-table-wrap").classList.remove("hidden");
    $("found-sites-map-wrap").classList.add("hidden");
  });
  $("btn-found-view-map").addEventListener("click", () => {
    $("btn-found-view-map").classList.add("active");
    $("btn-found-view-table").classList.remove("active");
    $("found-sites-table-wrap").classList.add("hidden");
    $("found-sites-map-wrap").classList.remove("hidden");
    renderFoundSitesMap();
  });
  document.querySelectorAll("[data-flayer]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-flayer]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.foundLayerKey = btn.dataset.flayer;
      if (state.foundMap) {
        state.foundBaseLayer = swapBaseLayer(state.foundMap, state.foundBaseLayer, state.foundLayerKey);
      }
    });
  });

  await loadMeta();
  await Promise.all([loadHaServices(), loadSearches()]);
  // Cache settings silently for default values in New Search modal & top alert pills
  try {
    const data = await api("/api/settings");
    state.settings = data.settings;
    state.secretsStatus = data.secrets_status;
    renderTopNotifPills();
  } catch (_) {}

  // Light background refresh every 15s
  setInterval(loadSearches, 15000);
  window.dispatchEvent(new Event("camply:ready"));
}

init();
