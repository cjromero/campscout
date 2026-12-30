/* Find & Book (Check-First Flow) — CampScout */

const disc = {
  park: null,           // {id, name, provider, provider_label, recreation_area_id}
  details: null,        // /api/campgrounds/{provider}/{id}/details
  availability: null,   // /api/availability/check
  openSiteIds: new Set(),
  selectedWatchSiteIds: new Set(),
  calYear: new Date().getFullYear(),
  calMonth: new Date().getMonth(),
  map: null,
  mapMode: null,        // "geo" or "svg"
  mapFittedKey: "",
  baseLayer: null,
  markersLayer: null,
  layerKey: "sat",
  regionMap: null,
  regionBaseLayer: null,
  regionMarkerLayer: null,
  regionLayerKey: "sat",
  lookupTimer: null,
  regionId: localStorage.getItem("camply_region") || "CO",
  category: "all",
  regionParks: [],
  parkListReqId: 0,
  comboActiveIdx: -1,
  comboFiltered: [],
};

function dCurrentRegion() {
  return (state.meta.regions || []).find((r) => r.id === disc.regionId) || null;
}

function dRenderRegions() {
  const sel = $("d-region");
  if (!sel) return;
  const regions = state.meta.regions || [];
  sel.innerHTML = regions
    .map((r) => `<option value="${escapeHtml(r.id)}">${escapeHtml(r.label)}${r.country === "CA" ? " (Canada)" : ""}</option>`)
    .join("");
  if (regions.some((r) => r.id === disc.regionId)) {
    sel.value = disc.regionId;
  } else if (regions.length) {
    disc.regionId = regions[0].id;
    sel.value = disc.regionId;
  }
  dRenderCategories();
  dUpdateRegionUI();
  dZoomToRegion();
  dLoadRegionParks();
}

function dRenderCategories() {
  const sel = $("d-category");
  if (!sel) return;
  const reg = dCurrentRegion();
  const availCats = new Set(((reg && reg.providers) || []).map((p) => p.category || "misc"));
  const cats = state.meta.park_categories || [
    { id: "national", label: "National (Federal / Parks Canada)" },
    { id: "state", label: "State / Provincial" },
    { id: "county", label: "County" },
    { id: "misc", label: "Misc / Other" },
  ];
  sel.innerHTML =
    `<option value="all">All Types</option>` +
    cats
      .map((c) => {
        const ok = availCats.has(c.id);
        return `<option value="${escapeHtml(c.id)}" ${ok ? "" : "disabled"}>${escapeHtml(c.label)}${ok ? "" : " (none)"}</option>`;
      })
      .join("");

  if (disc.category !== "all" && !availCats.has(disc.category)) {
    disc.category = "all";
  }
  sel.value = disc.category;
}

function dRenderComboList(filterText = "") {
  const dd = $("d-park-dropdown");
  if (!dd) return;
  const q = filterText.trim().toLowerCase();
  const list = q
    ? disc.regionParks.filter((p) => {
        const hay = `${p.name} ${p.recreation_area || ""}`.toLowerCase();
        return hay.includes(q);
      })
    : disc.regionParks;

  disc.comboFiltered = list;
  disc.comboActiveIdx = list.length ? 0 : -1;

  if (!list.length) {
    dd.innerHTML = `<div class="combo-empty">No parks match "${escapeHtml(filterText)}" — try the search box below for all types / All US.</div>`;
    return;
  }

  dd.innerHTML = list
    .map((p, i) => {
      const isSel = disc.park && disc.park.provider === p.provider && Number(disc.park.id) === Number(p.id);
      const meta = disc.category === "all" && p.provider_label
        ? `${escapeHtml(p.provider_label)} · #${p.id}`
        : `#${p.id}`;
      return `<button type="button" class="combo-item${isSel ? " selected" : ""}${i === 0 ? " active" : ""}" data-cidx="${i}">
        <span>${escapeHtml(p.name)}</span>
        <span class="muted" style="font-size:11px;white-space:nowrap;">${meta}</span>
      </button>`;
    })
    .join("");

  dd.querySelectorAll(".combo-item").forEach((el) => {
    el.addEventListener("mousedown", (e) => {
      e.preventDefault();
      const p = disc.comboFiltered[Number(el.dataset.cidx)];
      if (!p) return;
      dCloseCombo();
      dSetPark({
        id: p.id,
        name: p.name,
        provider: p.provider,
        provider_label: p.provider_label || p.provider,
        recreation_area_id: p.recreation_area_id ?? null,
      });
    });
  });
}

function dOpenCombo(filterText = "") {
  const dd = $("d-park-dropdown");
  const input = $("d-park-input");
  if (!dd || !input || input.disabled) return;
  dRenderComboList(filterText);
  dd.classList.remove("hidden");
}

function dCloseCombo(restoreSelected = true) {
  const dd = $("d-park-dropdown");
  const input = $("d-park-input");
  if (dd) dd.classList.add("hidden");
  if (restoreSelected && input) {
    input.value = disc.park ? disc.park.name : "";
    const clr = $("d-park-clear");
    if (clr) clr.classList.toggle("hidden", !disc.park);
  }
}

function dUpdateComboHighlight() {
  const dd = $("d-park-dropdown");
  if (!dd) return;
  const items = dd.querySelectorAll(".combo-item");
  items.forEach((el, i) => el.classList.toggle("active", i === disc.comboActiveIdx));
  const cur = items[disc.comboActiveIdx];
  if (cur) cur.scrollIntoView({ block: "nearest" });
}

async function dLoadRegionParks() {
  const input = $("d-park-input");
  const toggle = $("d-park-toggle");
  const clr = $("d-park-clear");
  const label = $("d-park-select-label");
  if (!input) return;

  const reqId = ++disc.parkListReqId;
  input.disabled = true;
  if (toggle) toggle.disabled = true;
  input.value = "";
  input.placeholder = "Loading parks…";
  if (clr) clr.classList.add("hidden");
  dCloseCombo(false);
  if (label) label.textContent = "Park / Campground";

  try {
    const data = await api(
      `/api/region/parks?region=${encodeURIComponent(disc.regionId)}&category=${encodeURIComponent(disc.category)}`
    );
    if (reqId !== disc.parkListReqId) return;
    disc.regionParks = data.parks || [];

    if (!disc.regionParks.length) {
      input.placeholder = "No parks available for this selection";
      if (label) label.textContent = "Park / Campground (0)";
      return;
    }

    if (label) label.textContent = `Park / Campground (${disc.regionParks.length})`;
    input.placeholder = `Browse or type to filter ${disc.regionParks.length} parks…`;
    input.disabled = false;
    if (toggle) toggle.disabled = false;

    if (disc.park) {
      input.value = disc.park.name;
      if (clr) clr.classList.remove("hidden");
    }
  } catch (err) {
    if (reqId !== disc.parkListReqId) return;
    input.placeholder = "Failed to load parks";
    if (label) label.textContent = "Park / Campground";
    toast(`Park list failed: ${err.message}`, true);
  }
}

function dEnsureRegionMap() {
  const container = $("d-region-map");
  if (!container) return null;
  if (!disc.regionMap) {
    const reg = dCurrentRegion();
    const center = (reg && reg.center) || [39.5501, -105.7821];
    disc.regionMap = L.map("d-region-map", { zoomControl: true }).setView(center, 6);
    disc.regionBaseLayer = makeBaseLayer(disc.regionLayerKey).addTo(disc.regionMap);
    disc.regionMarkerLayer = L.layerGroup().addTo(disc.regionMap);
  }
  setTimeout(() => disc.regionMap && disc.regionMap.invalidateSize(), 120);
  return disc.regionMap;
}

function dZoomToRegion() {
  const map = dEnsureRegionMap();
  if (!map) return;
  const reg = dCurrentRegion();
  const center = (reg && reg.center) || [39.5501, -105.7821];
  const zoom = reg && reg.country === "CA" ? 5 : 6;
  map.setView(center, zoom);
  const status = $("d-region-map-status");
  if (status && !disc.park) {
    status.textContent = reg ? `${reg.label} — select a park to pin it` : "Region map";
  }
}

async function dShowParkOnRegionMap(park) {
  const map = dEnsureRegionMap();
  if (!map || !disc.regionMarkerLayer) return;
  disc.regionMarkerLayer.clearLayers();
  const status = $("d-region-map-status");

  if (!park) {
    dZoomToRegion();
    return;
  }

  if (status) status.textContent = `Locating ${park.name}…`;
  try {
    const d = await api(`/api/campgrounds/${encodeURIComponent(park.provider)}/${park.id}/details`);
    // Guard against stale selection
    if (!disc.park || disc.park.provider !== park.provider || Number(disc.park.id) !== Number(park.id)) return;
    if (d.lat != null && d.lon != null) {
      const marker = L.circleMarker([d.lat, d.lon], {
        radius: 10,
        color: "#bbf7d0",
        weight: 2.5,
        fillColor: "#2f9e6f",
        fillOpacity: 0.92,
      });
      const dist = distanceMilesFromHome(d.lat, d.lon);
      const distStr = dist != null ? ` (~${Math.round(dist)} mi from home)` : "";
      const linkUrl = dist != null ? directionsUrlFromHome(d.lat, d.lon) : (d.map_url || d.official_url);
      const linkLabel = dist != null ? "Directions from Home ↗" : "Official Park Page ↗";
      const linkHtml = linkUrl
        ? `<div style="margin-top:4px;"><a href="${escapeHtml(linkUrl)}" target="_blank" rel="noopener">${linkLabel}</a></div>`
        : "";
      marker.bindPopup(`<strong>${escapeHtml(d.name || park.name)}</strong><br/><span style="color:#93aba0;">${escapeHtml(park.provider_label || park.provider)}${distStr}</span>${linkHtml}`);
      marker.addTo(disc.regionMarkerLayer);
      map.flyTo([d.lat, d.lon], 11, { duration: 0.5 });
      marker.openPopup();
      if (status) status.textContent = `${d.name || park.name}${distStr}`;
    } else if (status) {
      status.textContent = `${park.name} — coordinates unavailable`;
    }
  } catch (_) {
    if (status) status.textContent = `Could not load coordinates for ${park.name}`;
  }
}

function dUpdateRegionUI() {
  const reg = dCurrentRegion();
  const noteEl = $("d-region-note");
  if (reg && reg.note) {
    noteEl.textContent = reg.note;
    noteEl.classList.remove("hidden");
  } else {
    noteEl.classList.add("hidden");
  }
  const presetsWrap = $("d-presets-wrap");
  if (presetsWrap) presetsWrap.classList.toggle("hidden", disc.regionId !== "CO");
}

function dSetPark(park) {
  disc.park = park;
  disc.selectedWatchSiteIds.clear();
  const wrap = $("d-selected-wrap");
  const box = $("d-selected-park");
  const parkInput = $("d-park-input");
  const parkClr = $("d-park-clear");
  if (!park) {
    wrap.classList.add("hidden");
    box.innerHTML = "";
    if (parkInput) parkInput.value = "";
    if (parkClr) parkClr.classList.add("hidden");
    dShowParkOnRegionMap(null);
    return;
  }
  wrap.classList.remove("hidden");
  box.innerHTML = `
    <span class="selected-chip">
      <span>${escapeHtml(park.name)}</span>
      <span class="chip-sub">${escapeHtml(park.provider_label || PROVIDER_SHORT[park.provider] || park.provider)} · #${park.id}</span>
      <button type="button" id="d-rm-park" aria-label="Remove">×</button>
    </span>`;
  $("d-rm-park").addEventListener("click", () => {
    dSetPark(null);
    $("d-results-panel").classList.add("hidden");
  });
  if (parkInput) parkInput.value = park.name;
  if (parkClr) parkClr.classList.remove("hidden");
  $("d-lookup-query").value = "";
  $("d-lookup-results").classList.add("hidden");
  if (!$("d-watch-name").value.trim()) {
    $("d-watch-name").placeholder = `${park.name} (auto)`;
  }
  dShowParkOnRegionMap(park);
}

function dRenderPresets() {
  const wrap = $("d-preset-chips");
  if (!wrap || !state.meta.presets.length) return;
  const featured = state.meta.presets.slice(0, 8);
  wrap.innerHTML = featured.map((p, i) => `
    <button type="button" class="preset-chip" data-didx="${i}">
      ${escapeHtml(p.label.replace(/ \(.*\)$/, ""))}
    </button>`).join("");
  wrap.querySelectorAll(".preset-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = featured[Number(btn.dataset.didx)];
      if (!p) return;
      dSetPark({
        id: p.campground_ids[0],
        name: p.label,
        provider: p.provider,
        provider_label: PROVIDER_SHORT[p.provider] || p.provider,
      });
    });
  });
}

function dUpdateDateSummary() {
  const startStr = $("d-start-date").value;
  const endStr = $("d-end-date").value;
  const flexible = $("d-flexible").checked;
  const total = nightsBetween(startStr, endStr);
  const el = $("d-date-summary");
  $("d-nights-wrap").classList.toggle("hidden", !flexible);

  if (!startStr && !endStr) {
    el.textContent = "Select arrival and checkout dates below";
    return;
  }
  if (startStr && !endStr) {
    el.textContent = `Check-in: ${startStr} — now pick a checkout date`;
    return;
  }
  if (total <= 0) {
    el.textContent = "Checkout date must be after arrival date";
    return;
  }
  if (!flexible) {
    $("d-nights").value = total;
    el.textContent = `Full stay: ${total} night${total === 1 ? "" : "s"} (${startStr} → ${endStr})`;
  } else {
    const minN = Math.max(1, Math.min(total, Number($("d-nights").value || 1)));
    el.textContent = `Flexible window: any ${minN}+ consecutive night${minN === 1 ? "" : "s"} within ${startStr} → ${endStr}`;
  }
}

function dRenderCalendar() {
  const titleEl = $("d-cal-title");
  const daysEl = $("d-cal-days");
  if (!titleEl || !daysEl) return;

  const monthNames = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  titleEl.textContent = `${monthNames[disc.calMonth]} ${disc.calYear}`;

  const startStr = $("d-start-date").value;
  const endStr = $("d-end-date").value;
  const todayStr = toIsoDate(new Date());
  const first = new Date(disc.calYear, disc.calMonth, 1);
  const daysInMonth = new Date(disc.calYear, disc.calMonth + 1, 0).getDate();

  let html = "";
  for (let i = 0; i < first.getDay(); i++) html += `<span class="cal-day empty"></span>`;
  for (let d = 1; d <= daysInMonth; d++) {
    const iso = toIsoDate(new Date(disc.calYear, disc.calMonth, d));
    const cls = ["cal-day"];
    if (iso < todayStr) cls.push("past");
    if (iso === todayStr) cls.push("today");
    if (startStr && iso === startStr) cls.push("start");
    if (endStr && iso === endStr) cls.push("end");
    if (startStr && endStr && iso > startStr && iso < endStr) cls.push("in-range");
    html += `<button type="button" class="${cls.join(" ")}" data-ddate="${iso}" ${iso < todayStr ? "disabled" : ""}>${d}</button>`;
  }
  daysEl.innerHTML = html;

  daysEl.querySelectorAll(".cal-day[data-ddate]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const picked = btn.dataset.ddate;
      const cs = $("d-start-date").value;
      const ce = $("d-end-date").value;
      if (!cs || (cs && ce) || picked <= cs) {
        $("d-start-date").value = picked;
        $("d-end-date").value = "";
      } else {
        $("d-end-date").value = picked;
      }
      dUpdateDateSummary();
      dRenderCalendar();
    });
  });
}

async function dRunLookup() {
  const q = $("d-lookup-query").value.trim();
  const box = $("d-lookup-results");
  if (q.length < 2) {
    box.classList.add("hidden");
    return;
  }
  const allStates = $("d-lookup-all-states").checked;
  box.classList.remove("hidden");
  const regObj = (state.meta.regions || []).find((r) => r.id === disc.regionId);
  const regLabel = allStates ? "All US Federal & CO" : (regObj ? regObj.label : disc.regionId);
  box.innerHTML = `<div class="muted" style="padding:4px 2px;">Searching ${escapeHtml(regLabel)}...</div>`;
  try {
    const data = await api(`/api/lookup/region?region=${encodeURIComponent(disc.regionId)}&q=${encodeURIComponent(q)}&all_states=${allStates}`);
    if (!data.results.length) {
      box.innerHTML = `<div class="muted" style="padding:4px 2px;">No matches found in ${escapeHtml(regLabel)}.</div>`;
      return;
    }
    box.innerHTML = data.results.map((r, idx) => `
      <div class="lookup-item" data-dridx="${idx}">
        <div><strong>${escapeHtml(r.name)}</strong>${r.recreation_area ? ` <span class="muted">${escapeHtml(r.recreation_area)}</span>` : ""}</div>
        <div class="lookup-badges">
          <span class="badge badge-info">${escapeHtml(r.provider_label || r.provider)}</span>
          <span class="badge badge-muted">#${r.id}</span>
        </div>
      </div>`).join("");
    box.querySelectorAll(".lookup-item").forEach((el) => {
      el.addEventListener("click", () => {
        const r = data.results[Number(el.dataset.dridx)];
        dSetPark({
          id: r.id,
          name: r.name,
          provider: r.provider,
          provider_label: r.provider_label || r.provider,
          recreation_area_id: r.recreation_area_id ?? null,
        });
      });
    });
  } catch (err) {
    box.innerHTML = `<div class="sc-error">${escapeHtml(err.message)}</div>`;
  }
}

function dSiteFits(site) {
  const eqType = ($("d-eq-type").value || "").trim().toLowerCase();
  const eqLen = Number($("d-eq-len").value || 0);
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

function dToggleWatchSite(siteId) {
  const id = Number(siteId);
  if (disc.selectedWatchSiteIds.has(id)) disc.selectedWatchSiteIds.delete(id);
  else disc.selectedWatchSiteIds.add(id);
  dRenderWatchScope();
  dRenderMapAndSiteList();
}

function dRenderWatchScope() {
  const count = disc.selectedWatchSiteIds.size;
  const scope = $("d-watch-scope");
  const summary = $("d-watch-summary");
  const start = $("d-start-date").value;
  const end = $("d-end-date").value;
  const nights = $("d-flexible").checked ? Number($("d-nights").value || 1) : nightsBetween(start, end);
  const eqType = $("d-eq-type").value || "Any";
  const eqLen = Number($("d-eq-len").value || 0);
  const eqLabel = eqType !== "Any" ? `${eqType}${eqLen > 0 ? ` ${eqLen}ft` : ""}` : "Any equipment";

  scope.textContent = count > 0 ? `Only ${count} selected site(s)` : "All matching sites";
  if (disc.park) {
    summary.textContent = `${disc.park.name} • ${start} → ${end} (${nights}n) • ${eqLabel} • ${count > 0 ? `${count} specific site(s)` : "all matching sites"}`;
  }
}

function dGetFilteredSites() {
  const sites = disc.details?.campsites || [];
  const q = ($("d-site-filter-q").value || "").trim().toLowerCase();
  const onlyOpen = $("d-site-only-open").checked;
  const onlyFit = $("d-site-only-fit").checked;
  return sites.filter((s) => {
    if (onlyOpen && !disc.openSiteIds.has(Number(s.id))) return false;
    if (onlyFit && !dSiteFits(s)) return false;
    if (q && !`${s.name} ${s.loop} ${s.type} ${s.id}`.toLowerCase().includes(q)) return false;
    return true;
  });
}

function dRenderMapAndSiteList() {
  const d = disc.details;
  if (!d) return;

  const hasSites = (d.campsites || []).length > 0;
  $("d-site-picker").classList.toggle("hidden", !hasSites);
  $("d-legend").classList.toggle("hidden", !d.has_site_map);
  $("d-no-sitemap").classList.toggle("hidden", d.has_site_map);

  const isSvgMode = d.map_mode === "svg" && Boolean(d.svg_map_url) && d.svg_width > 0 && d.svg_height > 0;
  const desiredMode = isSvgMode ? "svg" : "geo";
  const mapEl = $("d-map");
  if (mapEl) mapEl.classList.toggle("svg-mode", isSvgMode);
  const toggleEl = $("d-layer-toggle");
  if (toggleEl) toggleEl.classList.toggle("hidden", isSvgMode);
  const svgBadge = $("d-svg-badge");
  if (svgBadge) svgBadge.classList.toggle("hidden", !isSvgMode);

  const lat = d.lat ?? 39.55;
  const lon = d.lon ?? -105.78;
  if (disc.map && disc.mapMode !== desiredMode) {
    disc.map.remove();
    disc.map = null;
    disc.baseLayer = null;
    disc.markersLayer = null;
    disc.mapFittedKey = "";
  }
  if (!disc.map) {
    if (isSvgMode) {
      disc.map = L.map("d-map", {
        crs: L.CRS.Simple,
        zoomControl: true,
        minZoom: -2,
        maxZoom: 3,
        zoomSnap: 0.25,
      });
    } else {
      disc.map = L.map("d-map", { zoomControl: true }).setView([lat, lon], 14);
      disc.baseLayer = makeBaseLayer(disc.layerKey).addTo(disc.map);
    }
    disc.mapMode = desiredMode;
    disc.markersLayer = L.layerGroup().addTo(disc.map);
  }
  disc.markersLayer.clearLayers();
  setTimeout(() => disc.map && disc.map.invalidateSize(), 150);

  const availById = new Map();
  for (const a of (disc.availability?.available_sites || [])) {
    if (!availById.has(Number(a.campsite_id))) availById.set(Number(a.campsite_id), a);
  }

  const fitKey = `${d.provider}:${d.facility_id}:${desiredMode}`;
  const shouldFit = disc.mapFittedKey !== fitKey;
  const bounds = [];

  if (isSvgMode) {
    const W = Number(d.svg_width);
    const H = Number(d.svg_height);
    const svgBounds = [[0, 0], [H, W]];
    L.imageOverlay(d.svg_map_url, svgBounds).addTo(disc.markersLayer);

    // Subtle amenity pins (restrooms, comfort stations, amphitheater, etc.)
    for (const am of (d.map_amenities || [])) {
      if (am.map_x == null || am.map_y == null) continue;
      L.circleMarker([H - Number(am.map_y), Number(am.map_x)], {
        radius: 3.5,
        color: "#1e293b",
        weight: 1,
        fillColor: "#f8fafc",
        fillOpacity: 0.85,
      }).bindTooltip(escapeHtml(am.label || "Amenity"), { direction: "top" })
        .addTo(disc.markersLayer);
    }

    for (const site of d.campsites) {
      if (site.map_x == null || site.map_y == null) continue;
      const isOpen = disc.openSiteIds.has(Number(site.id));
      const isSel = disc.selectedWatchSiteIds.has(Number(site.id));
      const pin = [H - Number(site.map_y), Number(site.map_x)];
      const marker = L.circleMarker(pin, {
        radius: isSel ? 9 : (isOpen ? 7.5 : 5),
        color: isSel ? "#1d4ed8" : (isOpen ? "#065f46" : "#334155"),
        weight: isSel ? 3 : 2,
        fillColor: isSel ? "#3b82f6" : (isOpen ? "#10b981" : "#64748b"),
        fillOpacity: isSel ? 0.96 : (isOpen ? 0.94 : 0.72),
      });
      const av = availById.get(Number(site.id));
      const metaParts = [
        site.loop ? `Loop: ${escapeHtml(site.loop)}` : "",
        site.max_length ? `Max: ${site.max_length}ft` : "",
        site.driveway_entry ? escapeHtml(site.driveway_entry) : "",
        (site.hookups || []).length ? escapeHtml(site.hookups.join(", ")) : "",
      ].filter(Boolean).join(" • ");
      const imgHtml = site.photo_url
        ? `<img class="site-pop-img" src="${escapeHtml(site.photo_url)}" loading="lazy" onclick="openLightbox('${escapeHtml(site.photo_url)}', 'Site ${escapeHtml(site.name)}')" onerror="this.style.display='none'" />`
        : "";
      const bookUrl = av?.booking_url || site.booking_url || "";
      marker.bindTooltip(`Site ${escapeHtml(site.name)}${isOpen ? " (OPEN)" : ""}`, { direction: "top" });
      marker.bindPopup(`
        <div>
          ${imgHtml}
          <div class="site-pop-title">Site ${escapeHtml(site.name)} ${isOpen ? '<span class="badge badge-running" style="margin-left:4px;">OPEN</span>' : '<span class="badge badge-stopped" style="margin-left:4px;">Booked</span>'}</div>
          <div class="site-pop-meta">${escapeHtml(site.type || "")}${metaParts ? "<br/>" + metaParts : ""}${av ? `<br/>${escapeHtml(av.booking_date)} → ${escapeHtml(av.booking_end_date)} (${av.booking_nights}n)` : ""}</div>
          <div class="site-pop-actions">
            ${isOpen && bookUrl ? `<a class="btn btn-primary btn-xs" href="${escapeHtml(bookUrl)}" target="_blank" rel="noopener">Book Now ↗</a>` : ""}
            <button type="button" class="btn ${isSel ? "btn-danger" : "btn-secondary"} btn-xs" onclick="dToggleWatchSite(${site.id})">
              ${isSel ? "Unwatch" : "Watch Site"}
            </button>
          </div>
        </div>`);
      marker.addTo(disc.markersLayer);
    }
    if (shouldFit) {
      disc.map.fitBounds(svgBounds, { padding: [12, 12] });
      disc.mapFittedKey = fitKey;
    }
  } else if (d.has_site_map) {
    for (const site of d.campsites) {
      if (site.lat == null || site.lon == null) continue;
      const isOpen = disc.openSiteIds.has(Number(site.id));
      const isSel = disc.selectedWatchSiteIds.has(Number(site.id));
      const marker = L.circleMarker([site.lat, site.lon], {
        radius: isSel ? 9.5 : (isOpen ? 8.5 : 5.5),
        color: isSel ? "#bfdbfe" : (isOpen ? "#6ee7b7" : "#94a3b8"),
        weight: isSel ? 3 : (isOpen ? 2.5 : 1.5),
        fillColor: isSel ? "#3b82f6" : (isOpen ? "#2f9e6f" : "#475569"),
        fillOpacity: isSel ? 0.95 : (isOpen ? 0.92 : 0.6),
      });
      const av = availById.get(Number(site.id));
      const metaParts = [
        site.loop ? `Loop: ${escapeHtml(site.loop)}` : "",
        site.max_length ? `Max: ${site.max_length}ft` : "",
        site.driveway_entry ? escapeHtml(site.driveway_entry) : "",
      ].filter(Boolean).join(" • ");
      const imgHtml = site.photo_url
        ? `<img class="site-pop-img" src="${escapeHtml(site.photo_url)}" loading="lazy" onclick="openLightbox('${escapeHtml(site.photo_url)}', 'Site ${escapeHtml(site.name)}')" onerror="this.style.display='none'" />`
        : "";
      const bookUrl = av?.booking_url || site.booking_url || "";
      marker.bindPopup(`
        <div>
          ${imgHtml}
          <div class="site-pop-title">Site ${escapeHtml(site.name)} ${isOpen ? '<span class="badge badge-running" style="margin-left:4px;">OPEN</span>' : '<span class="badge badge-stopped" style="margin-left:4px;">Booked</span>'}</div>
          <div class="site-pop-meta">${escapeHtml(site.type || "")}${metaParts ? "<br/>" + metaParts : ""}${av ? `<br/>${escapeHtml(av.booking_date)} → ${escapeHtml(av.booking_end_date)} (${av.booking_nights}n)` : ""}</div>
          <div class="site-pop-actions">
            ${isOpen && bookUrl ? `<a class="btn btn-primary btn-xs" href="${escapeHtml(bookUrl)}" target="_blank" rel="noopener">Book Now ↗</a>` : ""}
            <button type="button" class="btn ${isSel ? "btn-danger" : "btn-secondary"} btn-xs" onclick="dToggleWatchSite(${site.id})">
              ${isSel ? "Unwatch" : "Watch Site"}
            </button>
          </div>
        </div>`);
      marker.addTo(disc.markersLayer);
      bounds.push([site.lat, site.lon]);
    }
    if (shouldFit && bounds.length > 1) {
      disc.map.fitBounds(bounds, { padding: [26, 26], maxZoom: 17 });
      disc.mapFittedKey = fitKey;
    }
  } else if (d.lat != null && d.lon != null) {
    const hasOpen = (disc.availability?.total_open_sites || 0) > 0;
    L.circleMarker([d.lat, d.lon], {
      radius: 11,
      color: hasOpen ? "#6ee7b7" : "#fcd34d",
      weight: 2.5,
      fillColor: hasOpen ? "#2f9e6f" : "#d97706",
      fillOpacity: 0.9,
    }).bindPopup(`<strong>${escapeHtml(d.name)}</strong><br/>${hasOpen ? `${disc.availability.total_open_sites} site(s) open!` : "Currently sold out"}<br/><a href="${escapeHtml(d.official_url)}" target="_blank" rel="noopener">Official Park Map ↗</a>`)
      .addTo(disc.markersLayer);
    if (shouldFit) {
      disc.map.setView([d.lat, d.lon], 13);
      disc.mapFittedKey = fitKey;
    }
  }

  // Checklist
  if (hasSites) {
    const filtered = dGetFilteredSites();
    const listEl = $("d-site-list");
    listEl.innerHTML = filtered.length
      ? filtered.map((site) => {
          const isOpen = disc.openSiteIds.has(Number(site.id));
          const isSel = disc.selectedWatchSiteIds.has(Number(site.id));
          const sub = [
            isOpen ? "OPEN" : "Booked",
            site.loop || "",
            site.max_length ? `${site.max_length}ft` : "",
          ].filter(Boolean).join(" • ");
          return `
            <label class="site-row ${isSel ? "selected" : ""} ${isOpen ? "" : "nofit"}">
              <input type="checkbox" ${isSel ? "checked" : ""} data-dsite-id="${site.id}" />
              <div class="site-row-info">
                <span class="site-row-title">Site ${escapeHtml(site.name)}</span>
                <span class="site-row-sub">${escapeHtml(sub)}</span>
              </div>
              ${site.photo_url ? `<img class="site-row-thumb" src="${escapeHtml(site.photo_url)}" loading="lazy" data-dzoom="${escapeHtml(site.photo_url)}" data-dcap="Site ${escapeHtml(site.name)}" onerror="this.style.display='none'" />` : ""}
            </label>`;
        }).join("")
      : `<div class="muted" style="padding:8px;">No sites match the current filter.</div>`;

    listEl.querySelectorAll("input[data-dsite-id]").forEach((cb) => {
      cb.addEventListener("change", () => dToggleWatchSite(cb.dataset.dsiteId));
    });
    listEl.querySelectorAll("img[data-dzoom]").forEach((img) => {
      img.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        openLightbox(img.dataset.dzoom, img.dataset.dcap);
      });
    });
  }
}

async function dCheckAvailability() {
  if (!disc.park) {
    toast("Pick a campground first!", true);
    return;
  }
  const start = $("d-start-date").value;
  const end = $("d-end-date").value;
  const span = nightsBetween(start, end);
  if (span <= 0) {
    toast("Pick valid arrival and checkout dates.", true);
    return;
  }
  const nights = $("d-flexible").checked ? Math.max(1, Math.min(span, Number($("d-nights").value || 1))) : span;
  const eqType = $("d-eq-type").value;
  const eqLen = Number($("d-eq-len").value || 0);

  const btn = $("d-btn-check");
  const msg = $("d-check-msg");
  btn.disabled = true;
  btn.textContent = "Checking…";
  msg.textContent = `Checking live availability at ${disc.park.name}…`;

  try {
    const raIds = disc.park.recreation_area_id != null ? [Number(disc.park.recreation_area_id)] : [];
    const [avail, details] = await Promise.all([
      api("/api/availability/check", {
        method: "POST",
        body: JSON.stringify({
          provider: disc.park.provider,
          campground_ids: [disc.park.id],
          rec_area_ids: disc.park.provider === "GoingToCamp" ? raIds : [],
          start_date: start,
          end_date: end,
          nights,
          equipment_type: eqType,
          equipment_length: eqLen,
          force_refresh: true,
        }),
      }),
      api(`/api/campgrounds/${encodeURIComponent(disc.park.provider)}/${disc.park.id}/details`),
    ]);

    disc.availability = avail;
    disc.details = details;
    disc.openSiteIds = new Set((avail.open_site_ids || []).map(Number));
    disc.selectedWatchSiteIds.clear();

    const panel = $("d-results-panel");
    panel.classList.remove("hidden");

    // Status banner
    const banner = $("d-status-banner");
    const hasOpen = avail.total_matches > 0;
    banner.className = `status-banner ${hasOpen ? "open" : "full"}`;
    if (hasOpen) {
      banner.innerHTML = `
        <span>🎉 ${avail.total_open_sites} campsite${avail.total_open_sites === 1 ? "" : "s"} available (${avail.total_matches} matching date option${avail.total_matches === 1 ? "" : "s"}) for ${escapeHtml(start)} → ${escapeHtml(end)}!</span>
        <button type="button" class="btn btn-secondary btn-xs" onclick="document.getElementById('d-watch-card').scrollIntoView({behavior:'smooth'})">Watch for Other Openings</button>`;
      $("d-watch-title").textContent = "Want a Different Site? Watch for Cancellations";
    } else {
      banner.innerHTML = `
        <span>Currently sold out for ${escapeHtml(start)} → ${escapeHtml(end)} (${nights} night${nights === 1 ? "" : "s"}) — set up a cancellation watch below!</span>
        <button type="button" class="btn btn-primary btn-xs" onclick="document.getElementById('d-watch-card').scrollIntoView({behavior:'smooth'})">Watch for Cancellations ↓</button>`;
      $("d-watch-title").textContent = "Watch for Cancellations";
    }

    // Park overview & photos
    $("d-park-card").classList.remove("hidden");
    $("d-park-name").textContent = `${details.name} (${details.provider_label || disc.park.provider})`;
    $("d-checked-at").textContent = `Checked live at ${avail.checked_at}`;
    if (details.lat != null && details.lon != null) {
      $("d-gmaps").href = `https://www.google.com/maps/search/?api=1&query=${details.lat},${details.lon}`;
      $("d-gmaps").classList.remove("hidden");
    } else $("d-gmaps").classList.add("hidden");
    if (details.map_url || details.official_url) {
      $("d-official").href = details.map_url || details.official_url;
      $("d-official").classList.remove("hidden");
    } else $("d-official").classList.add("hidden");

    const photos = details.photos || [];
    const strip = $("d-photos");
    if (photos.length) {
      strip.innerHTML = photos.map((p) =>
        `<img class="photo-thumb" src="${escapeHtml(p.url)}" alt="${escapeHtml(p.title || details.name)}" loading="lazy" data-dcap="${escapeHtml(p.title || details.name)}" onerror="this.style.display='none'" />`
      ).join("");
      strip.querySelectorAll(".photo-thumb").forEach((img) => {
        img.addEventListener("click", () => openLightbox(img.src, img.dataset.dcap));
      });
      strip.classList.remove("hidden");
    } else strip.classList.add("hidden");

    const facts = [
      details.stay_limit ? `<strong>Stay limit:</strong> ${escapeHtml(details.stay_limit)}` : "",
      details.phone ? `<strong>Phone:</strong> ${escapeHtml(details.phone)}` : "",
      details.fees ? `<strong>Fees:</strong> ${escapeHtml(details.fees)}` : "",
    ].filter(Boolean);
    const cancelHtml = renderCancellationHtml(details.cancellation_policy);
    const amenitiesHtml = renderAmenitiesStripHtml(details, "d");
    if (amenitiesHtml || details.description || facts.length || cancelHtml) {
      $("d-park-info").innerHTML = `${amenitiesHtml}${details.description ? `<div>${escapeHtml(details.description)}</div>` : ""}${facts.length ? `<div class="pv-facts">${facts.map((f) => `<span>${f}</span>`).join("")}</div>` : ""}${cancelHtml}`;
      $("d-park-info").classList.remove("hidden");
      loadClimateIntoSlot("d", details.lat, details.lon, start, end);
    } else $("d-park-info").classList.add("hidden");

    // Open Now Cards
    const byId = new Map((details.campsites || []).map((c) => [Number(c.id), c]));
    const openWrap = $("d-open-cards-wrap");
    if (hasOpen) {
      openWrap.classList.remove("hidden");
      $("d-open-heading").textContent = `Available Right Now (${avail.total_matches})`;
      $("d-open-cards").innerHTML = avail.available_sites.slice(0, 24).map((s) => {
        const meta = byId.get(Number(s.campsite_id));
        const photo = meta?.photo_url || details.photos?.[0]?.url || "";
        const sub = [
          s.loop_name ? `Loop: ${s.loop_name}` : "",
          s.max_length ? `Max ${s.max_length}ft` : "",
          s.driveway_entry || "",
        ].filter(Boolean).join(" • ");
        return `
          <div class="open-site-card">
            ${photo ? `<img class="open-site-img" src="${escapeHtml(photo)}" loading="lazy" data-open-zoom="${escapeHtml(photo)}" data-open-cap="Site ${escapeHtml(s.site_name)}" onerror="this.style.display='none'" />` : ""}
            <div class="open-site-body">
              <div class="open-site-title">Site ${escapeHtml(s.site_name)}</div>
              <div class="open-site-meta">${escapeHtml(s.booking_date)} → ${escapeHtml(s.booking_end_date)} (${s.booking_nights}n)</div>
              ${sub ? `<div class="open-site-meta">${escapeHtml(sub)}</div>` : ""}
              <div class="open-site-actions">
                <a class="btn btn-primary btn-xs" href="${escapeHtml(s.booking_url)}" target="_blank" rel="noopener">Book Now ↗</a>
                <button type="button" class="btn btn-ghost btn-xs" onclick="dToggleWatchSite(${s.campsite_id})">Watch</button>
              </div>
            </div>
          </div>`;
      }).join("");
      $("d-open-cards").querySelectorAll("img[data-open-zoom]").forEach((img) => {
        img.addEventListener("click", () => openLightbox(img.dataset.openZoom, img.dataset.openCap));
      });
    } else {
      openWrap.classList.add("hidden");
    }

    $("d-watch-poll").value = state.settings.default_polling_interval ?? 10;
    dRenderWatchScope();
    dRenderMapAndSiteList();
    msg.textContent = "";
    panel.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    msg.textContent = "";
    toast(`Check failed: ${err.message}`, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Check Availability Now";
  }
}

async function dStartWatch() {
  if (!disc.park) return;
  const start = $("d-start-date").value;
  const end = $("d-end-date").value;
  const span = nightsBetween(start, end);
  if (span <= 0) {
    toast("Pick valid dates first.", true);
    return;
  }
  const nights = $("d-flexible").checked ? Math.max(1, Math.min(span, Number($("d-nights").value || 1))) : span;
  const watchName = $("d-watch-name").value.trim() || `${disc.park.name} (${start})`;
  const payload = {
    name: watchName,
    provider: disc.park.provider,
    campground_ids: [disc.park.id],
    rec_area_ids: (disc.park.provider === "GoingToCamp" && disc.park.recreation_area_id != null) ? [Number(disc.park.recreation_area_id)] : [],
    campsite_ids: Array.from(disc.selectedWatchSiteIds).sort((a, b) => a - b),
    start_date: start,
    end_date: end,
    nights,
    equipment_type: $("d-eq-type").value,
    equipment_length: Number($("d-eq-len").value || 0),
    polling_interval: Math.max(5, Number($("d-watch-poll").value || 10)),
    continuous: true,
    search_forever: $("d-watch-forever").checked,
    auto_expire: $("d-watch-auto-expire").checked,
    start_now: true,
  };
  try {
    await api("/api/searches", { method: "POST", body: JSON.stringify(payload) });
    toast(`Watching ${disc.park.name}!`);
    await loadSearches();
    // Switch to Active Watches tab so user sees it running
    document.querySelector('.tab[data-tab="searches"]').click();
  } catch (err) {
    toast(err.message, true);
  }
}

function prefillDiscoverFromWatch(search) {
  dSetPark({
    id: (search.campground_ids || [])[0],
    name: search.name,
    provider: search.provider,
    provider_label: PROVIDER_SHORT[search.provider] || search.provider,
    recreation_area_id: (search.rec_area_ids || [])[0] ?? null,
  });
  $("d-start-date").value = search.start_date;
  $("d-end-date").value = search.end_date;
  const span = nightsBetween(search.start_date, search.end_date);
  $("d-flexible").checked = span > 0 && search.nights < span;
  $("d-nights").value = search.nights;
  $("d-eq-type").value = search.equipment_type ?? "";
  $("d-eq-len").value = search.equipment_length ?? 0;
  const dt = parseIsoDate(search.start_date) || new Date();
  disc.calYear = dt.getFullYear();
  disc.calMonth = dt.getMonth();
  dUpdateDateSummary();
  dRenderCalendar();
  document.querySelector('.tab[data-tab="discover"]').click();
  dCheckAvailability();
}

function initDiscover() {
  // Mirror equipment options from metadata
  $("d-eq-type").innerHTML = $("f-eq-type").innerHTML;
  $("d-eq-type").value = state.settings.default_equipment_type ?? "Trailer";
  $("d-eq-len").value = state.settings.default_equipment_length ?? 25;
  dRenderRegions();
  dRenderPresets();
  dUpdateDateSummary();
  dRenderCalendar();

  $("d-region").addEventListener("change", (e) => {
    disc.regionId = e.target.value;
    localStorage.setItem("camply_region", disc.regionId);
    dSetPark(null);
    $("d-results-panel").classList.add("hidden");
    dRenderCategories();
    dUpdateRegionUI();
    dZoomToRegion();
    dLoadRegionParks();
    $("d-lookup-results").classList.add("hidden");
    if ($("d-lookup-query").value.trim().length >= 2) dRunLookup();
  });

  $("d-category").addEventListener("change", (e) => {
    disc.category = e.target.value;
    dLoadRegionParks();
  });

  const parkInput = $("d-park-input");
  const parkToggle = $("d-park-toggle");
  const parkClr = $("d-park-clear");
  if (parkInput) {
    parkInput.addEventListener("focus", () => {
      // Select text so user can immediately type to filter, while showing full list
      parkInput.select();
      dOpenCombo("");
    });
    parkInput.addEventListener("input", () => {
      if (parkClr) parkClr.classList.toggle("hidden", !parkInput.value);
      dOpenCombo(parkInput.value);
    });
    parkInput.addEventListener("keydown", (e) => {
      const dd = $("d-park-dropdown");
      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (dd.classList.contains("hidden")) dOpenCombo(parkInput.value);
        else if (disc.comboFiltered.length) {
          disc.comboActiveIdx = Math.min(disc.comboFiltered.length - 1, disc.comboActiveIdx + 1);
          dUpdateComboHighlight();
        }
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        if (disc.comboFiltered.length) {
          disc.comboActiveIdx = Math.max(0, disc.comboActiveIdx - 1);
          dUpdateComboHighlight();
        }
      } else if (e.key === "Enter") {
        if (!dd.classList.contains("hidden") && disc.comboActiveIdx >= 0 && disc.comboFiltered[disc.comboActiveIdx]) {
          e.preventDefault();
          const p = disc.comboFiltered[disc.comboActiveIdx];
          dCloseCombo(false);
          dSetPark({
            id: p.id,
            name: p.name,
            provider: p.provider,
            provider_label: p.provider_label || p.provider,
            recreation_area_id: p.recreation_area_id ?? null,
          });
        }
      } else if (e.key === "Escape") {
        dCloseCombo(true);
        parkInput.blur();
      }
    });
    parkInput.addEventListener("blur", () => {
      setTimeout(() => dCloseCombo(true), 120);
    });
  }
  if (parkToggle) {
    parkToggle.addEventListener("mousedown", (e) => {
      e.preventDefault();
      const dd = $("d-park-dropdown");
      if (dd.classList.contains("hidden")) {
        parkInput.focus();
        dOpenCombo("");
      } else {
        dCloseCombo(true);
      }
    });
  }
  if (parkClr) {
    parkClr.addEventListener("mousedown", (e) => {
      e.preventDefault();
      dSetPark(null);
      $("d-results-panel").classList.add("hidden");
      parkInput.focus();
      dOpenCombo("");
    });
  }
  document.addEventListener("click", (e) => {
    const combo = $("d-park-combo");
    if (combo && !combo.contains(e.target)) dCloseCombo(true);
  });

  $("d-btn-zoom-region").addEventListener("click", dZoomToRegion);

  document.querySelectorAll("[data-rlayer]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-rlayer]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      disc.regionLayerKey = btn.dataset.rlayer;
      if (disc.regionMap) {
        disc.regionBaseLayer = swapBaseLayer(disc.regionMap, disc.regionBaseLayer, disc.regionLayerKey);
      }
    });
  });

  // Re-measure Leaflet maps when returning to Find & Book
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.tab === "discover") {
        if (disc.regionMap) setTimeout(() => disc.regionMap.invalidateSize(), 120);
        if (disc.map) setTimeout(() => disc.map.invalidateSize(), 120);
      }
    });
  });

  $("d-btn-lookup").addEventListener("click", dRunLookup);
  $("d-lookup-all-states").addEventListener("change", () => {
    if ($("d-lookup-query").value.trim().length >= 2) dRunLookup();
  });
  $("d-lookup-query").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); dRunLookup(); }
  });
  $("d-lookup-query").addEventListener("input", () => {
    clearTimeout(disc.lookupTimer);
    if ($("d-lookup-query").value.trim().length < 2) {
      $("d-lookup-results").classList.add("hidden");
      return;
    }
    disc.lookupTimer = setTimeout(dRunLookup, 350);
  });

  $("d-cal-prev").addEventListener("click", () => {
    disc.calMonth -= 1;
    if (disc.calMonth < 0) { disc.calMonth = 11; disc.calYear -= 1; }
    dRenderCalendar();
  });
  $("d-cal-next").addEventListener("click", () => {
    disc.calMonth += 1;
    if (disc.calMonth > 11) { disc.calMonth = 0; disc.calYear += 1; }
    dRenderCalendar();
  });
  ["d-start-date", "d-end-date"].forEach((id) => {
    $(id).addEventListener("change", () => {
      const dt = parseIsoDate($(id).value);
      if (dt) { disc.calYear = dt.getFullYear(); disc.calMonth = dt.getMonth(); }
      dUpdateDateSummary();
      dRenderCalendar();
    });
  });
  $("d-flexible").addEventListener("change", dUpdateDateSummary);
  $("d-nights").addEventListener("input", dUpdateDateSummary);

  $("d-btn-check").addEventListener("click", dCheckAvailability);
  $("d-btn-start-watch").addEventListener("click", dStartWatch);

  document.querySelectorAll("[data-dlayer]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-dlayer]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      disc.layerKey = btn.dataset.dlayer;
      if (disc.map) {
        disc.baseLayer = swapBaseLayer(disc.map, disc.baseLayer, disc.layerKey);
      }
    });
  });

  ["d-site-filter-q", "d-site-only-open", "d-site-only-fit"].forEach((id) => {
    $(id).addEventListener(id === "d-site-filter-q" ? "input" : "change", dRenderMapAndSiteList);
  });
  $("d-sites-select-all").addEventListener("click", () => {
    dGetFilteredSites().forEach((s) => disc.selectedWatchSiteIds.add(Number(s.id)));
    dRenderWatchScope();
    dRenderMapAndSiteList();
  });
  $("d-sites-clear").addEventListener("click", () => {
    disc.selectedWatchSiteIds.clear();
    dRenderWatchScope();
    dRenderMapAndSiteList();
  });
}

// Initialize after app.js finishes loading meta/settings
window.addEventListener("camply:ready", initDiscover);
