/* DAPUR-SWARM Open Fresh Daylight Studio Client
   Supports: Stock CRUD, Menu/Commission Editor, Iterative Gemini LP Tool-Calling SSE,
   Live FEFO Order Simulation, and Real HMAC-SHA256 Webhook Verification (No WhatsApp). */

const state = {
  viewMode: "simple",
  sideTab: "store",
  isCommitted: false,
  committedRunId: null,
  roundsTranscript: [],
  activeRoundIdx: 0,
  hub: null,
  batches: [],
  skus: [],
  presets: [],
  liveOrdersSummary: null,
  liveOrders: [],
  webhookDeliveries: [],
  parsedConstraints: null,
  agentParams: null,
  currentParams: {
    geprek_min_share_pct: 25,
    rescue_discount_pct: 15,
    max_fryer_orders_per_hr: 80,
    shrinkage_buffer_pct: 8,
    rain_courier_drop_pct: 25,
    enable_rescue_bundle: true,
  },
  currentResult: null,
  recalcTimer: null,
};

const SCENARIO_SHORT = {
  "kemang-rain-fryer": "Hujan + Fryer Error",
  "payday-surge": "Ramai Gajian",
  "extreme-storm-fryer-down": "Badai + Fryer Mati",
};

const AGENT_NAMES = {
  "Brand-Yield Agent": "Asisten Untung",
  "Perishability Guardian Agent": "Penjaga Bahan Basi",
  "Kitchen-SLA Agent": "Penjaga Kecepatan",
  "Perishability Guardian + Kitchen-SLA": "Penjaga Basi & Kecepatan",
};

const fmtIDR = (n) =>
  new Intl.NumberFormat("id-ID", {
    style: "currency",
    currency: "IDR",
    maximumFractionDigits: 0,
  }).format(Math.round(n || 0));

const fmtSignedIDR = (n) => {
  const v = Math.round(n || 0);
  return `${v >= 0 ? "+" : ""}${fmtIDR(v)}`;
};

function showGlobalError(msg) {
  document.getElementById("global-error-text").textContent = msg;
  document.getElementById("global-error-banner").hidden = false;
}

function clearGlobalError() {
  document.getElementById("global-error-banner").hidden = true;
}

function announce(msg) {
  const el = document.getElementById("live-announcer");
  if (!el) return;
  el.textContent = "";
  window.setTimeout(() => {
    el.textContent = msg;
  }, 40);
}

function syncSliderCSS(slider) {
  if (!slider) return;
  slider.style.setProperty("--attr-min", slider.min || 0);
  slider.style.setProperty("--attr-max", slider.max || 100);
  slider.style.setProperty("--control-value", slider.value);
}

function setViewMode(mode) {
  state.viewMode = mode;
  document.body.dataset.viewMode = mode;
  document.querySelectorAll(".seg-btn").forEach((btn) => {
    const active = btn.dataset.mode === mode;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
}

function setSideTab(tabName) {
  state.sideTab = tabName;
  document.querySelectorAll(".u-tab").forEach((btn) => {
    const active = btn.dataset.sideTab === tabName;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  document.getElementById("panel-store").hidden = tabName !== "store";
  document.getElementById("panel-debate").hidden = tabName !== "debate";
}

function initDialogLightDismissFallback() {
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e, dialog) => {
      const r = dialog.getBoundingClientRect();
      return (
        e.clientX < r.left ||
        e.clientX > r.right ||
        e.clientY < r.top ||
        e.clientY > r.bottom
      );
    };
    for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
      let pressedOutside = false;
      dialog.addEventListener("pointerdown", (e) => {
        pressedOutside = outside(e, dialog);
      });
      dialog.addEventListener("pointerup", (e) => {
        if (pressedOutside && outside(e, dialog)) dialog.close();
      });
    }
  }
}

function applyStateSnapshot(data) {
  state.hub = data.hub;
  state.batches = data.batches || [];
  state.skus = data.skus || [];
  state.liveOrdersSummary = data.live_orders_summary || {
    total_orders: 0,
    total_units: 0,
    total_revenue_idr: 0,
    total_profit_idr: 0,
    total_chicken_kg: 0,
  };
  state.liveOrders = data.live_orders || [];
  state.webhookDeliveries = data.webhook_deliveries || [];

  const totalKg = state.batches.reduce((s, b) => s + b.qty_kg, 0);
  document.getElementById("hub-shrinkage-chip").textContent =
    `Total ${totalKg.toFixed(1)} kg · Susut ${data.hub.shrinkage_buffer_pct.toFixed(0)}%`;

  renderChillerStrip(state.batches);
  renderLiveOrdersFeed();
  renderLatestWebhookDelivery();
  renderAuditHistory(data.recent_runs || []);
}

async function fetchState() {
  try {
    const res = await fetch("/api/state");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    clearGlobalError();
    applyStateSnapshot(data);
  } catch (err) {
    showGlobalError(`Gagal memuat data dapur (${err.message}).`);
  }
}

async function fetchPresets() {
  try {
    const res = await fetch("/api/presets");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.presets = data.presets;
    const container = document.getElementById("preset-buttons");
    container.innerHTML = "";

    data.presets.forEach((preset, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip-btn" + (idx === 0 ? " is-selected" : "");
      btn.textContent = SCENARIO_SHORT[preset.id] || preset.title;
      btn.addEventListener("click", () => applyPreset(preset.id));
      container.appendChild(btn);
    });

    if (data.presets.length > 0) {
      applyPreset(data.presets[0].id);
    }
  } catch (err) {
    showGlobalError(`Gagal memuat skenario (${err.message}).`);
  }
}

function autoResizeShiftNote() {
  const ta = document.getElementById("shift-note-input");
  if (!ta) return;
  ta.style.height = "auto";
  ta.style.height = `${Math.min(Math.max(ta.scrollHeight, 92), 220)}px`;
}

function applyPreset(presetId) {
  const preset = state.presets.find((p) => p.id === presetId);
  if (!preset) return;
  document.getElementById("weather-input").value = preset.weather;
  document.getElementById("rain-drop-input").value = preset.rain_drop_pct;
  document.getElementById("shift-note-input").value = preset.note;
  autoResizeShiftNote();
  document.getElementById("weather-badge").textContent =
    preset.rain_drop_pct > 0 ? `Hujan · Kurir -${preset.rain_drop_pct}%` : "Cuaca cerah";

  state.currentParams.rain_courier_drop_pct = preset.rain_drop_pct;
  document.querySelectorAll(".chip-btn").forEach((b, i) => {
    b.classList.toggle("is-selected", state.presets[i]?.id === presetId);
  });
  triggerRecalculate();
}

function renderChillerStrip(batches) {
  const el = document.getElementById("chiller-tanks");
  el.innerHTML = "";
  if (!batches.length) {
    el.innerHTML = `<p class="muted">Chiller kosong. Klik + Stok Masuk untuk menambahkan batch baru.</p>`;
    return;
  }

  batches.forEach((b) => {
    const isUrgent = b.hours_to_expiry <= 18 && b.qty_kg > 0;
    const isEmpty = b.qty_kg <= 0.01;
    const locked = b.status === "LOCKED_FIFO" && b.reserved_kg > 0;

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `chiller-item${isUrgent ? " is-urgent" : ""}${isEmpty ? " is-empty" : ""}`;
    btn.setAttribute("aria-label", `Edit stok ${b.ingredient_name}, ${b.qty_kg.toFixed(1)} kg`);
    btn.innerHTML = `
      <div class="ch-top">
        <span class="ch-name">${b.ingredient_name.replace("Paha Ayam Fillet ", "Ayam ")}</span>
        <span class="ch-kg mono">${b.qty_kg.toFixed(1)} kg</span>
      </div>
      <div class="ch-foot">
        <span>tahan ${b.hours_to_expiry} jam</span>
        <span class="mono">${isEmpty ? "Habis" : locked ? `Kunci ${b.reserved_kg} kg` : isUrgent ? "Prioritas 1" : "Edit"}</span>
      </div>
    `;
    btn.addEventListener("click", () => openEditBatchDialog(b));
    el.appendChild(btn);
  });
}

function openEditBatchDialog(batch) {
  document.getElementById("edit-batch-id").value = batch.batch_id;
  document.getElementById("batch-edit-title").textContent = `Koreksi ${batch.ingredient_name.replace("Paha Ayam Fillet ", "Ayam ")}`;
  document.getElementById("batch-edit-meta").textContent = `${batch.batch_id} · ${batch.ingredient_code} · Rp ${batch.unit_cost_idr_per_kg.toLocaleString("id-ID")}/kg`;
  document.getElementById("edit-batch-qty").value = batch.qty_kg;
  document.getElementById("edit-batch-hours").value = batch.hours_to_expiry;
  document.getElementById("edit-batch-waste").value = 0;
  document.getElementById("batch-edit-feedback").textContent = "";
  document.getElementById("batch-edit-dialog").showModal();
}

function openMenuDialog(selectedSkuCode = null) {
  if (!state.skus.length) return;
  const tabsEl = document.getElementById("menu-sku-tabs");
  tabsEl.innerHTML = "";
  const activeCode = selectedSkuCode || state.skus[0].sku_code;

  state.skus.forEach((sku) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.role = "tab";
    btn.className = "chip-btn" + (sku.sku_code === activeCode ? " is-selected" : "");
    btn.textContent = sku.is_rescue_bundle ? "Hujan Hemat 2-Pack" : sku.brand_name;
    btn.setAttribute("aria-selected", String(sku.sku_code === activeCode));
    btn.addEventListener("click", () => populateMenuForm(sku.sku_code));
    tabsEl.appendChild(btn);
  });

  populateMenuForm(activeCode);
  document.getElementById("menu-edit-feedback").textContent = "";
  document.getElementById("menu-dialog").showModal();
}

function populateMenuForm(skuCode) {
  const sku = state.skus.find((s) => s.sku_code === skuCode);
  if (!sku) return;
  document.getElementById("menu-sku-code").value = sku.sku_code;
  document.getElementById("menu-price").value = sku.gross_price_idr;
  document.getElementById("menu-comm").value = sku.commission_pct;
  document.getElementById("menu-pack").value = sku.packaging_and_other_idr;
  document.getElementById("menu-demand").value = sku.base_demand_units;
  document.getElementById("menu-chicken-kg").value = sku.chicken_kg_per_unit;
  document.getElementById("menu-sambal-kg").value = sku.sambal_kg_per_unit;

  document.querySelectorAll("#menu-sku-tabs .chip-btn").forEach((b, i) => {
    const active = state.skus[i]?.sku_code === skuCode;
    b.classList.toggle("is-selected", active);
    b.setAttribute("aria-selected", String(active));
  });
}

function renderBrandList(result) {
  const el = document.getElementById("brand-grid");
  if (!result || !result.feasible) {
    el.innerHTML = `<p class="muted">Aturan terlalu ketat atau stok tidak mencukupi. Longgarkan batas goreng/jatah minimum atau tambah stok chiller.</p>`;
    return;
  }

  const totalUnits = result.allocations.reduce((s, r) => s + r.allocated_units, 0);
  document.getElementById("alloc-totals-meta").textContent =
    `${totalUnits} porsi/paket · ${result.kpis.chicken_allocated_kg} kg ayam`;

  el.innerHTML = "";
  result.allocations.forEach((row) => {
    const div = document.createElement("div");
    div.className = `brand-row${row.is_rescue_bundle ? " is-rescue" : ""}`;

    let sliderHtml = "";
    if (row.sku_code === "GEPREK-KILAT") {
      sliderHtml = `
        <div class="inline-slider">
          <label for="row-slider-geprek">Jatah minimal ShopeeFood</label>
          <input type="range" id="row-slider-geprek" min="10" max="40" step="5" value="${state.currentParams.geprek_min_share_pct}" aria-valuetext="${state.currentParams.geprek_min_share_pct} persen">
          <output for="row-slider-geprek" id="row-val-geprek" class="mono">${state.currentParams.geprek_min_share_pct}%</output>
        </div>
      `;
    } else if (row.sku_code === "HUJAN-HEMAT-2PACK") {
      sliderHtml = `
        <div class="inline-slider">
          <label for="row-slider-discount">Diskon paket penyelamatan</label>
          <input type="range" id="row-slider-discount" min="5" max="25" step="5" value="${state.currentParams.rescue_discount_pct}" aria-valuetext="${state.currentParams.rescue_discount_pct} persen">
          <output for="row-slider-discount" id="row-val-discount" class="mono">-${state.currentParams.rescue_discount_pct}%</output>
        </div>
      `;
    }

    div.innerHTML = `
      <div class="brand-main">
        <div>
          <p class="brand-title">${row.is_rescue_bundle ? "Hujan Hemat 2-Pack" : row.brand_name}</p>
          <p class="brand-ch">${row.channel_name} · komisi ${row.commission_pct}% · ${row.chicken_share_pct}% stok</p>
        </div>
        <div class="brand-qty-col">
          <span class="brand-qty mono">${row.allocated_units} ${row.is_rescue_bundle ? "paket" : "porsi"}</span>
          <span class="brand-kg mono">${row.chicken_kg.toFixed(1)} kg</span>
        </div>
        <div class="brand-profit-col">
          <span class="brand-profit mono">${fmtIDR(row.total_contribution_idr)}</span>
          <span class="brand-unit mono">${fmtIDR(row.net_margin_per_unit_idr)} / unit</span>
        </div>
      </div>
      ${sliderHtml}
    `;
    el.appendChild(div);
  });

  const sGeprek = document.getElementById("row-slider-geprek");
  if (sGeprek) {
    syncSliderCSS(sGeprek);
    sGeprek.addEventListener("input", () => {
      syncSliderCSS(sGeprek);
      state.currentParams.geprek_min_share_pct = Number(sGeprek.value);
      document.getElementById("row-val-geprek").textContent = `${sGeprek.value}%`;
      sGeprek.setAttribute("aria-valuetext", `${sGeprek.value} persen`);
      scheduleRecalc();
    });
  }

  const sDisc = document.getElementById("row-slider-discount");
  if (sDisc) {
    syncSliderCSS(sDisc);
    sDisc.addEventListener("input", () => {
      syncSliderCSS(sDisc);
      state.currentParams.rescue_discount_pct = Number(sDisc.value);
      document.getElementById("row-val-discount").textContent = `-${sDisc.value}%`;
      sDisc.setAttribute("aria-valuetext", `${sDisc.value} persen`);
      scheduleRecalc();
    });
  }
}

function renderStorefront(result) {
  if (!result || !result.feasible) return;
  const rescue = result.allocations.find((a) => a.sku_code === "HUJAN-HEMAT-2PACK");
  const regulars = result.allocations.filter((a) => !a.is_rescue_bundle);

  const badge = document.getElementById("store-live-badge");
  const promoCard = document.getElementById("store-rescue-card");
  const promoTag = document.getElementById("promo-status-tag");
  const simBtn = document.getElementById("btn-sim-rescue-order");

  const expiringLeft = state.batches
    .filter((b) => b.ingredient_code === "CHICKEN_THIGH" && b.hours_to_expiry <= 18)
    .reduce((s, b) => s + b.qty_kg, 0);
  const soldOut = expiringLeft < 0.3 || !rescue || rescue.allocated_units <= 0;

  if (soldOut) {
    promoCard.className = "promo-card is-soldout";
    promoTag.textContent = "Habis Terjual";
    promoTag.className = "pill pill-neutral mono";
    simBtn.disabled = true;
  } else if (state.isCommitted) {
    badge.textContent = "Live di Toko";
    badge.className = "pill pill-emerald";
    promoCard.className = "promo-card is-live";
    promoTag.className = "pill pill-amber-solid mono";
    promoTag.textContent = `Live · Diskon -${state.currentParams.rescue_discount_pct}%`;
    simBtn.disabled = false;
  } else {
    badge.textContent = "Pratinjau";
    badge.className = "pill pill-neutral";
    promoCard.className = "promo-card";
    promoTag.className = "pill pill-amber-solid mono";
    promoTag.textContent = `Promo Hujan -${state.currentParams.rescue_discount_pct}%`;
    simBtn.disabled = false;
  }

  if (rescue) {
    const skuDef = state.skus.find((s) => s.sku_code === "HUJAN-HEMAT-2PACK");
    document.getElementById("promo-price-now").textContent = fmtIDR(rescue.effective_price_idr);
    if (skuDef) {
      document.getElementById("promo-price-old").textContent = fmtIDR(skuDef.gross_price_idr);
    }
    document.getElementById("promo-stock-txt").textContent = soldOut
      ? "Stok kritis habis"
      : `Tersisa ${rescue.allocated_units} paket`;
  }

  document.getElementById("quota-summary-txt").textContent =
    `${regulars.map((r) => r.allocated_units).join(" / ")} porsi`;

  const list = document.getElementById("store-channel-list");
  list.innerHTML = "";
  regulars.forEach((r) => {
    const li = document.createElement("li");
    li.className = "kv-row";
    li.innerHTML = `
      <span>${r.brand_name} <span class="muted">(${r.channel_name})</span></span>
      <span class="kv-actions">
        <span class="kv-val mono ${r.sku_code === "DAPUR-DIRECT" ? "text-emerald" : ""}">${state.isCommitted ? "Cap " : ""}${r.allocated_units} porsi</span>
        <button type="button" class="order-mini-btn" data-sim-sku="${r.sku_code}" aria-label="Simulasikan 1 order ${r.brand_name}">+1 Order</button>
      </span>
    `;
    list.appendChild(li);
  });

  list.querySelectorAll("[data-sim-sku]").forEach((btn) => {
    btn.addEventListener("click", () => simulateIncomingOrder(btn.dataset.simSku, btn));
  });
}

function renderLiveOrdersFeed() {
  const sum = state.liveOrdersSummary || { total_orders: 0, total_revenue_idr: 0, total_chicken_kg: 0 };
  document.getElementById("live-orders-meta").textContent =
    `${sum.total_orders} order · ${fmtIDR(sum.total_revenue_idr)} · -${sum.total_chicken_kg} kg`;

  const el = document.getElementById("live-orders-list");
  if (!state.liveOrders.length) {
    el.innerHTML = `<p class="muted">Belum ada order masuk. Klik Simulasi 1 Order Masuk di atas untuk melihat stok batch kritis terpotong FEFO otomatis.</p>`;
    return;
  }

  el.innerHTML = state.liveOrders
    .slice(0, 4)
    .map((o) => {
      const chBatch = (o.fefo_batches_used || []).find((b) => b.ingredient === "Ayam");
      const batchNote = chBatch ? `${chBatch.batch_id} (-${chBatch.deducted_kg} kg)` : `-${o.chicken_used_kg} kg`;
      return `
        <div class="order-feed-row">
          <span><strong>${o.brand_name}</strong> <span class="muted mono">${batchNote}</span></span>
          <span class="mono text-emerald">+${fmtIDR(o.net_profit_idr)}</span>
        </div>
      `;
    })
    .join("");
}

function renderLatestWebhookDelivery() {
  const badge = document.getElementById("webhook-verify-badge");
  const detail = document.getElementById("webhook-verify-detail");
  if (!state.webhookDeliveries.length) {
    badge.textContent = "Siap Uji";
    badge.className = "pill pill-neutral mono";
    detail.textContent = "";
    return;
  }
  const latest = state.webhookDeliveries[0];
  badge.textContent = latest.hmac_verified ? `HTTP ${latest.http_status} · VALID` : `HTTP ${latest.http_status}`;
  badge.className = `pill ${latest.hmac_verified ? "pill-emerald" : "pill-amber"} mono`;
  detail.textContent = `${latest.delivery_id} · ${latest.latency_ms} ms · ${latest.target_url} · ${latest.hmac_signature.slice(0, 22)}...`;
}

async function simulateIncomingOrder(skuCode, triggerBtn = null) {
  if (triggerBtn) triggerBtn.disabled = true;
  const fb = document.getElementById("order-feedback-line");
  try {
    const res = await fetch("/api/orders/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        sku_code: skuCode,
        qty_units: 1,
        rescue_discount_pct: state.currentParams.rescue_discount_pct,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

    applyStateSnapshot(data.state);
    await triggerRecalculate();

    const chUsed = (data.order.fefo_batches_used || []).find((b) => b.ingredient === "Ayam");
    fb.className = "promo-feedback is-ok";
    fb.textContent =
      `Order ${data.order.order_id} masuk (${data.order.brand_name}): potong ${chUsed ? chUsed.deducted_kg : data.order.chicken_used_kg} kg dari ${chUsed ? chUsed.batch_id : "chiller"} (FEFO).`;
    announce(fb.textContent);
  } catch (err) {
    fb.className = "promo-feedback";
    fb.textContent = err.message;
  } finally {
    if (triggerBtn) triggerBtn.disabled = false;
  }
}

async function fireWebhookTest(e) {
  e.preventDefault();
  const btn = document.getElementById("btn-fire-webhook");
  const detail = document.getElementById("webhook-verify-detail");
  const pre = document.getElementById("webhook-live-pre");
  btn.disabled = true;
  detail.textContent = "Mengirim payload bertanda tangan HMAC-SHA256...";
  try {
    const targetUrl = document.getElementById("webhook-target-input").value.trim();
    const res = await fetch("/api/webhooks/test-fire", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        run_id: state.committedRunId,
        target_url: targetUrl,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

    applyStateSnapshot(data.state);
    pre.hidden = false;
    pre.textContent = JSON.stringify(
      {
        delivery_id: data.delivery_id,
        http_status: data.http_status,
        hmac_verified: data.hmac_verified,
        latency_ms: data.latency_ms,
        hmac_signature: data.hmac_signature,
        receiver_response: data.response_snippet,
      },
      null,
      2
    );
    announce(`Webhook terkirim: HTTP ${data.http_status}, verifikasi HMAC ${data.hmac_verified ? "valid" : "gagal"}.`);
  } catch (err) {
    detail.textContent = `Gagal kirim webhook: ${err.message}`;
  } finally {
    btn.disabled = false;
  }
}

function renderSummary(result) {
  if (!result || !result.feasible) {
    document.getElementById("solver-pill").textContent = "Aturan terlalu ketat";
    renderBrandList(result);
    return;
  }

  state.currentResult = result;
  const k = result.kpis;

  document.getElementById("kpi-net-profit").textContent = fmtIDR(k.projected_net_profit_idr);
  document.getElementById("kpi-profit-lift").textContent = `${fmtSignedIDR(k.profit_lift_idr)} vs manual`;
  document.getElementById("kpi-monthly-lift").textContent = `${fmtSignedIDR(k.monthly_profit_lift_idr)} / bulan per dapur`;

  document.getElementById("kpi-spoilage").textContent = `${k.projected_spoilage_kg} kg`;
  document.getElementById("kpi-spoilage-pct").textContent = `-${k.spoilage_reduction_pct}%`;
  document.getElementById("kpi-co2e").textContent = `${k.co2e_avoided_kg} kg CO2e dicegah malam ini`;

  document.getElementById("kpi-fryer").textContent = `${k.orders_per_hr_projected} / jam`;
  document.getElementById("kpi-fryer-pill").textContent = `${k.fryer_utilization_pct}%`;
  document.getElementById("kpi-fryer-bar").style.width = `${Math.min(100, k.fryer_utilization_pct)}%`;
  document.getElementById("kpi-fryer-util").textContent = `batas ${state.currentParams.max_fryer_orders_per_hr} / jam`;

  document.getElementById("solver-pill").textContent = `Optimal · ${result.compute_ms} ms`;

  document.getElementById("lp-shadow-summary").textContent =
    `HiGHS LP (${result.compute_ms} ms) · Shadow price ayam: ${fmtIDR(k.shadow_price_chicken_idr_per_kg)}/kg · ` +
    `Shadow price fryer: ${fmtIDR(k.shadow_price_fryer_idr_per_order)}/order · Komisi + PPN 11%: ${fmtIDR(k.platform_fees_idr)}.`;

  renderBrandList(result);
  renderStorefront(result);
}

function scheduleRecalc() {
  window.clearTimeout(state.recalcTimer);
  state.recalcTimer = window.setTimeout(triggerRecalculate, 30);
}

async function triggerRecalculate() {
  try {
    const res = await fetch("/api/recalculate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(state.currentParams),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const result = await res.json();
    clearGlobalError();
    renderSummary(result);
  } catch (err) {
    showGlobalError(`Gagal menghitung alokasi (${err.message}).`);
  }
}

function syncGlobalSliders() {
  const sFryer = document.getElementById("slider-fryer");
  const sShrink = document.getElementById("slider-shrinkage");
  sFryer.value = state.currentParams.max_fryer_orders_per_hr;
  sShrink.value = Math.round(state.currentParams.shrinkage_buffer_pct);
  syncSliderCSS(sFryer);
  syncSliderCSS(sShrink);
  document.getElementById("val-fryer").textContent = `${sFryer.value} / jam`;
  document.getElementById("val-shrinkage").textContent = `${sShrink.value}%`;
}

function renderActiveRound(idx) {
  state.activeRoundIdx = idx;
  const r = state.roundsTranscript[idx];
  if (!r) return;

  document.querySelectorAll(".round-pill").forEach((btn, i) => {
    const active = i === idx;
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-selected", String(active));
  });

  const stage = document.getElementById("round-stage");
  let toolHtml = "";
  if (r.tool_call) {
    const tc = r.tool_call;
    const args = tc.arguments || {};
    toolHtml = `
      <div class="tool-trace">
        <span class="tool-trace-head mono">Tool Call: ${tc.tool}(geprek=${args.geprek_min_share_pct}%, diskon=${args.rescue_discount_pct}%, fryer=${args.max_fryer_orders_per_hr}/jam, rescue=${args.enable_rescue_bundle})</span>
        <span class="mono">HiGHS LP ${tc.lp_compute_ms} ms -> Untung ${fmtIDR(tc.lp_result.net_profit_idr)} · Basi ${tc.lp_result.spoilage_kg} kg · ${tc.mode}</span>
      </div>
    `;
  }

  const entries = r.messages
    .map((m) => {
      const label = AGENT_NAMES[m.agent] || m.agent;
      return `
        <div class="agent-entry">
          <div class="agent-top">
            <span class="agent-name">${label}</span>
            <span class="agent-role">${m.role_tag}</span>
          </div>
          <p class="agent-msg">${m.rationale}</p>
          <pre class="code-box tech-only">${JSON.stringify(m.proposal_json, null, 2)}</pre>
        </div>
      `;
    })
    .join("");
  stage.innerHTML = `${toolHtml}<div class="debate-stream">${entries}</div>`;
}

async function runNegotiationStream(e) {
  e.preventDefault();
  const btn = document.getElementById("btn-run-negotiation");
  btn.disabled = true;
  state.isCommitted = false;
  state.roundsTranscript = [];
  clearGlobalError();

  setSideTab("debate");

  const stamp = document.getElementById("debate-verdict-stamp");
  stamp.textContent = "Rapat Berjalan";
  stamp.className = "pill pill-amber";
  document.getElementById("debate-count-badge").textContent = "0/3";
  document.getElementById("rounds-tabs").innerHTML = "";
  document.getElementById("rounds-tabs").hidden = false;
  document.getElementById("round-stage").innerHTML = `<p class="muted">Memanggil Gemini API &amp; tool solver HiGHS LP babak demi babak...</p>`;

  const payload = {
    shift_note: document.getElementById("shift-note-input").value.trim(),
    weather_condition: document.getElementById("weather-input").value.trim(),
    rain_courier_drop_pct: Number(document.getElementById("rain-drop-input").value),
  };

  try {
    const response = await fetch("/api/negotiate/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!response.ok || !response.body) throw new Error(`HTTP ${response.status}`);

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const chunks = buffer.split("\n\n");
      buffer = chunks.pop() || "";

      for (const chunk of chunks) {
        const lines = chunk.split("\n");
        let eventType = "message";
        let dataStr = "";
        for (const line of lines) {
          if (line.startsWith("event:")) eventType = line.slice(6).trim();
          if (line.startsWith("data:")) dataStr += line.slice(5).trim();
        }
        if (!dataStr) continue;
        const parsedData = JSON.parse(dataStr);

        if (eventType === "parsed") {
          state.parsedConstraints = parsedData;
          document.getElementById("parsed-bar").hidden = false;
          document.getElementById("parser-mode-badge").textContent = parsedData.parser_mode || "";
          document.getElementById("parsed-signals-list").innerHTML = (parsedData.signals || [])
            .map((s) => `<li>${s.constraint_applied}</li>`)
            .join("");
        } else if (eventType === "round") {
          const idx = state.roundsTranscript.length;
          state.roundsTranscript.push(parsedData);
          document.getElementById("debate-count-badge").textContent = `${parsedData.round}/3`;

          const pill = document.createElement("button");
          pill.type = "button";
          pill.role = "tab";
          pill.className = "round-pill";
          pill.textContent = `Babak ${parsedData.round} (${parsedData.snapshot.projected_spoilage_kg} kg)`;
          pill.addEventListener("click", () => renderActiveRound(idx));
          document.getElementById("rounds-tabs").appendChild(pill);
          renderActiveRound(idx);
        } else if (eventType === "hitl_ready") {
          state.agentParams = { ...parsedData.recommended_params };
          state.currentParams = { ...parsedData.recommended_params };
          syncGlobalSliders();
          renderSummary(parsedData.recommended_result);

          stamp.textContent = "Sepakat";
          stamp.className = "pill pill-emerald";
          document.getElementById("btn-reset-to-agent").hidden = false;
          announce("Rapat 3 asisten AI selesai lewat tool calling LP. Pembagian 4 merek diperbarui.");
        }
      }
    }
  } catch (err) {
    stamp.textContent = "Gagal";
    showGlobalError(`Rapat AI terhenti (${err.message}).`);
  } finally {
    btn.disabled = false;
  }
}

function openCommitDialog() {
  if (!state.currentResult) return;
  const k = state.currentResult.kpis;
  const p = state.currentParams;
  document.getElementById("dialog-summary-list").innerHTML = `
    <dt>Untung malam ini</dt><dd>${fmtIDR(k.projected_net_profit_idr)} (${fmtSignedIDR(k.profit_lift_idr)})</dd>
    <dt>Ayam terbuang</dt><dd>${k.projected_spoilage_kg} kg (hemat ${k.co2e_avoided_kg} kg CO2e)</dd>
    <dt>Jatah Geprek / Diskon</dt><dd>${p.geprek_min_share_pct}% / -${p.rescue_discount_pct}%</dd>
    <dt>Batas penggorengan</dt><dd>${p.max_fryer_orders_per_hr} pesanan/jam</dd>
  `;
  document.getElementById("commit-dialog").showModal();
}

async function executeCommit() {
  const btn = document.getElementById("btn-open-commit-dialog");
  btn.disabled = true;
  clearGlobalError();
  try {
    const payload = {
      shift_note: document.getElementById("shift-note-input").value.trim(),
      weather_condition: document.getElementById("weather-input").value.trim(),
      parsed_constraints: state.parsedConstraints || {},
      rounds_transcript: state.roundsTranscript || [],
      agent_params: state.agentParams || state.currentParams,
      human_params: state.currentParams,
    };
    const res = await fetch("/api/commit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    state.isCommitted = true;
    state.committedRunId = data.run_id;
    document.getElementById("hub-status-pill").textContent = "Shift Terkunci";
    setSideTab("store");
    renderSummary(data.result);

    const outBox = document.getElementById("commit-output-box");
    outBox.hidden = false;
    document.getElementById("committed-run-id").textContent = data.run_id;
    document.getElementById("btn-download-csv").href = data.prep_sheet_url;

    const overrides = Object.entries(data.override_diff || {});
    document.getElementById("override-human-summary").textContent = overrides.length
      ? `Diterapkan dengan ${overrides.length} penyesuaian manual manajer.`
      : "Diterapkan sesuai rekomendasi 3 asisten AI.";

    document.getElementById("webhook-meta-line").textContent =
      `${data.webhook.webhook_id} · ${data.webhook.delivery_status} · ${data.webhook.hmac_signature.slice(0, 22)}...`;
    document.getElementById("webhook-json-pre").textContent = JSON.stringify(data.webhook.payload, null, 2);

    await fetchState();
    announce(`Rencana shift ${data.run_id} berhasil diterapkan ke toko online dan dapur.`);
  } catch (err) {
    showGlobalError(`Gagal menerapkan rencana (${err.message}).`);
  } finally {
    btn.disabled = false;
  }
}

async function submitVariance(e) {
  e.preventDefault();
  const fb = document.getElementById("variance-feedback");
  fb.textContent = "Menyimpan...";
  try {
    const res = await fetch("/api/variance", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        expected_remaining_kg: Number(document.getElementById("var-expected").value),
        actual_remaining_kg: Number(document.getElementById("var-actual").value),
        note: document.getElementById("var-note").value.trim(),
      }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    fb.textContent = data.message;
    state.currentParams.shrinkage_buffer_pct = Math.round(data.new_shrinkage_pct);
    syncGlobalSliders();
    await fetchState();
    await triggerRecalculate();
  } catch (err) {
    fb.textContent = `Gagal menyimpan (${err.message}).`;
  }
}

async function submitAddBatch(e) {
  e.preventDefault();
  const fb = document.getElementById("batch-add-feedback");
  fb.textContent = "Menyimpan...";
  try {
    const res = await fetch("/api/batches", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ingredient_code: document.getElementById("add-batch-ingredient").value,
        ingredient_name: document.getElementById("add-batch-name").value.trim(),
        qty_kg: Number(document.getElementById("add-batch-qty").value),
        hours_to_expiry: Number(document.getElementById("add-batch-hours").value),
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    applyStateSnapshot(data.state);
    await triggerRecalculate();
    fb.textContent = `Batch ${data.batch_id} tersimpan dan alokasi LP diperbarui.`;
    document.getElementById("add-batch-name").value = "";
    window.setTimeout(() => document.getElementById("batch-add-dialog").close(), 500);
  } catch (err) {
    fb.textContent = err.message;
  }
}

async function submitEditBatch(e) {
  e.preventDefault();
  const fb = document.getElementById("batch-edit-feedback");
  const batchId = document.getElementById("edit-batch-id").value;
  fb.textContent = "Menyimpan...";
  try {
    const waste = Number(document.getElementById("edit-batch-waste").value || 0);
    const body = {
      qty_kg: Number(document.getElementById("edit-batch-qty").value),
      hours_to_expiry: Number(document.getElementById("edit-batch-hours").value),
    };
    if (waste > 0) body.waste_kg = waste;

    const res = await fetch(`/api/batches/${encodeURIComponent(batchId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    applyStateSnapshot(data.state);
    await triggerRecalculate();
    fb.textContent = `Batch ${batchId} diperbarui.`;
    window.setTimeout(() => document.getElementById("batch-edit-dialog").close(), 450);
  } catch (err) {
    fb.textContent = err.message;
  }
}

async function handleDeleteBatch() {
  const fb = document.getElementById("batch-edit-feedback");
  const batchId = document.getElementById("edit-batch-id").value;
  try {
    const res = await fetch(`/api/batches/${encodeURIComponent(batchId)}`, { method: "DELETE" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    applyStateSnapshot(data.state);
    await triggerRecalculate();
    document.getElementById("batch-edit-dialog").close();
  } catch (err) {
    fb.textContent = err.message;
  }
}

async function submitMenuEdit(e) {
  e.preventDefault();
  const fb = document.getElementById("menu-edit-feedback");
  const skuCode = document.getElementById("menu-sku-code").value;
  fb.textContent = "Menyimpan...";
  try {
    const res = await fetch(`/api/skus/${encodeURIComponent(skuCode)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        gross_price_idr: Number(document.getElementById("menu-price").value),
        commission_pct: Number(document.getElementById("menu-comm").value),
        packaging_and_other_idr: Number(document.getElementById("menu-pack").value),
        base_demand_units: Number(document.getElementById("menu-demand").value),
        chicken_kg_per_unit: Number(document.getElementById("menu-chicken-kg").value),
        sambal_kg_per_unit: Number(document.getElementById("menu-sambal-kg").value),
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    applyStateSnapshot(data.state);
    await triggerRecalculate();
    fb.textContent = `Menu ${skuCode} tersimpan. Margin & alokasi LP diperbarui.`;
  } catch (err) {
    fb.textContent = err.message;
  }
}

function renderAuditHistory(runs) {
  const el = document.getElementById("audit-history-list");
  if (!runs || !runs.length) {
    el.innerHTML = `<p class="muted">Belum ada shift yang diterapkan.</p>`;
    return;
  }
  el.innerHTML = runs
    .map(
      (r) => `
      <div class="history-row">
        <div>
          <strong class="mono">${r.run_id}</strong>
          <div class="muted">${fmtIDR(r.projected_net_profit_idr)} · ${r.spoilage_kg} kg terbuang</div>
        </div>
        <a href="/api/runs/${r.run_id}/prep-sheet.csv" class="link-btn" download>CSV</a>
      </div>
    `
    )
    .join("");
}

async function resetDemo() {
  const btn = document.getElementById("btn-reset-demo");
  btn.disabled = true;
  try {
    const res = await fetch("/api/reset", { method: "POST" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.isCommitted = false;
    state.committedRunId = null;
    state.roundsTranscript = [];
    state.agentParams = null;
    state.currentParams = {
      geprek_min_share_pct: 25,
      rescue_discount_pct: 15,
      max_fryer_orders_per_hr: 80,
      shrinkage_buffer_pct: 8,
      rain_courier_drop_pct: 25,
      enable_rescue_bundle: true,
    };
    document.getElementById("hub-status-pill").textContent = "Siap Dinner Rush";
    document.getElementById("commit-output-box").hidden = true;
    document.getElementById("btn-reset-to-agent").hidden = true;
    document.getElementById("parsed-bar").hidden = true;
    document.getElementById("rounds-tabs").hidden = true;
    document.getElementById("debate-count-badge").textContent = "0/3";
    document.getElementById("debate-verdict-stamp").textContent = "Belum Rapat";
    document.getElementById("debate-verdict-stamp").className = "pill pill-neutral";
    document.getElementById("order-feedback-line").textContent = "";
    document.getElementById("round-stage").innerHTML =
      `<p class="muted">Belum ada rapat berjalan. Klik <strong>Jalankan Rapat 3 Asisten AI</strong> di sebelah kiri untuk melihat negosiasi 3 babak secara langsung.</p>`;
    setSideTab("store");
    syncGlobalSliders();
    applyStateSnapshot(data.state);
    await fetchPresets();
    announce("Demo direset ke kondisi awal 14:30 WIB.");
  } catch (err) {
    showGlobalError(`Gagal reset demo (${err.message}).`);
  } finally {
    btn.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  initDialogLightDismissFallback();
  syncGlobalSliders();
  await fetchState();
  await fetchPresets();

  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => setViewMode(btn.dataset.mode));
  });

  document.querySelectorAll(".u-tab").forEach((btn) => {
    btn.addEventListener("click", () => setSideTab(btn.dataset.sideTab));
  });

  document.getElementById("negotiate-form").addEventListener("submit", runNegotiationStream);
  document.getElementById("btn-open-commit-dialog").addEventListener("click", openCommitDialog);
  document.getElementById("btn-open-menu").addEventListener("click", () => openMenuDialog());
  document.getElementById("btn-open-add-batch").addEventListener("click", () => {
    document.getElementById("batch-add-feedback").textContent = "";
    document.getElementById("batch-add-dialog").showModal();
  });
  document.getElementById("btn-open-variance").addEventListener("click", () => {
    document.getElementById("variance-feedback").textContent = "";
    document.getElementById("variance-dialog").showModal();
  });
  document.getElementById("variance-form").addEventListener("submit", submitVariance);
  document.getElementById("batch-add-form").addEventListener("submit", submitAddBatch);
  document.getElementById("batch-edit-form").addEventListener("submit", submitEditBatch);
  document.getElementById("btn-delete-batch").addEventListener("click", handleDeleteBatch);
  document.getElementById("menu-edit-form").addEventListener("submit", submitMenuEdit);
  document.getElementById("btn-sim-rescue-order").addEventListener("click", (e) =>
    simulateIncomingOrder("HUJAN-HEMAT-2PACK", e.currentTarget)
  );
  document.getElementById("webhook-test-form").addEventListener("submit", fireWebhookTest);
  document.getElementById("btn-reset-demo").addEventListener("click", resetDemo);
  document.getElementById("btn-retry-load").addEventListener("click", () => {
    fetchState();
    fetchPresets();
  });

  const commitDialog = document.getElementById("commit-dialog");
  commitDialog.addEventListener("close", async () => {
    const choice = commitDialog.returnValue;
    commitDialog.returnValue = "";
    if (choice === "confirm") {
      await executeCommit();
    }
  });

  document.getElementById("btn-apply-demo-override").addEventListener("click", () => {
    state.currentParams.geprek_min_share_pct = 25;
    state.currentParams.rescue_discount_pct = 15;
    state.currentParams.max_fryer_orders_per_hr = 80;
    syncGlobalSliders();
    triggerRecalculate();
    announce("Parameter demo diterapkan: Geprek 25%, Diskon -15%, Fryer 80/jam.");
  });

  document.getElementById("btn-reset-to-agent").addEventListener("click", () => {
    if (!state.agentParams) return;
    state.currentParams = { ...state.agentParams };
    syncGlobalSliders();
    triggerRecalculate();
  });

  const sFryer = document.getElementById("slider-fryer");
  sFryer.addEventListener("input", () => {
    syncSliderCSS(sFryer);
    state.currentParams.max_fryer_orders_per_hr = Number(sFryer.value);
    document.getElementById("val-fryer").textContent = `${sFryer.value} / jam`;
    sFryer.setAttribute("aria-valuetext", `${sFryer.value} pesanan per jam`);
    scheduleRecalc();
  });

  const sShrink = document.getElementById("slider-shrinkage");
  sShrink.addEventListener("input", () => {
    syncSliderCSS(sShrink);
    state.currentParams.shrinkage_buffer_pct = Number(sShrink.value);
    document.getElementById("val-shrinkage").textContent = `${sShrink.value}%`;
    sShrink.setAttribute("aria-valuetext", `${sShrink.value} persen`);
    scheduleRecalc();
  });

  document.getElementById("rain-drop-input").addEventListener("change", (e) => {
    const v = Number(e.target.value);
    state.currentParams.rain_courier_drop_pct = v;
    document.getElementById("weather-badge").textContent = v > 0 ? `Hujan · Kurir -${v}%` : "Cuaca cerah";
    scheduleRecalc();
  });

  document.getElementById("shift-note-input").addEventListener("input", autoResizeShiftNote);
  window.addEventListener("resize", autoResizeShiftNote);
});
