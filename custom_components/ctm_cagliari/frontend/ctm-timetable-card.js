/**
 * CTM Cagliari Bus — Split-Flap Timetable Lovelace Card (Solari style)
 *
 * Bundled and auto-registered by the `ctm_cagliari` Home Assistant integration.
 * Supports either a single stop board entity (`entity`) or multiple entities (`entities`).
 */

const CARD_TAG = "ctm-timetable-card";
const EDITOR_TAG = "ctm-timetable-card-editor";
const DEFAULT_MAX_ROWS = 6;
const DEFAULT_DEST_CHARS = 12;

const I18N = {
  it: {
    colLine: "Linea",
    colDest: "Destinazione",
    colTime: "Orario",
    colStatus: "Stato",
    colArrival: "Arrivo",
    empty: "NESSUNA CORSA IN PROGRAMMA NELLE PROSSIME 24 ORE",
    canceled: "CANC.",
    skipped: "SALT.",
    scheduled: "PROGR.",
    editorEntity: "Entità fermata (Prossima partenza) o linea",
    editorEntityPlaceholder: "-- Seleziona sensore fermata o linea --",
    editorTitle: "Titolo personalizzato (opzionale)",
    editorTitlePlaceholder: "Es. Fermata Diaz",
    editorMaxRows: "Numero massimo di righe",
    editorShowClock: "Mostra orologio live nell'intestazione",
    editorShowCanceled: "Mostra corse cancellate/saltate",
    editorAnimateFlaps: "Animazione meccanica 3D split-flap",
  },
  en: {
    colLine: "Line",
    colDest: "Destination",
    colTime: "Time",
    colStatus: "Status",
    colArrival: "Due",
    empty: "NO SCHEDULED DEPARTURES IN THE NEXT 24 HOURS",
    canceled: "CANC.",
    skipped: "SKIP.",
    scheduled: "SCHED.",
    editorEntity: "Stop (Next departure) or route entity",
    editorEntityPlaceholder: "-- Select stop or route sensor --",
    editorTitle: "Custom title (optional)",
    editorTitlePlaceholder: "e.g. Diaz Stop",
    editorMaxRows: "Maximum rows",
    editorShowClock: "Show live clock in header",
    editorShowCanceled: "Show canceled/skipped trips",
    editorAnimateFlaps: "3D mechanical split-flap animation",
  },
};

function getStrings(hass) {
  const lang = String(hass?.language || "it").toLowerCase();
  return lang.startsWith("it") ? I18N.it : I18N.en;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function normalizeHexColor(raw, fallback) {
  if (!raw || typeof raw !== "string") return fallback;
  const clean = raw.trim().replace(/^#/, "");
  if (/^[0-9a-fA-F]{6}$/.test(clean) || /^[0-9a-fA-F]{3}$/.test(clean)) {
    return `#${clean}`;
  }
  return fallback;
}

function padStr(str, len) {
  return String(str || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toUpperCase()
    .slice(0, len)
    .padEnd(len, " ");
}

function formatTimeHHMM(isoStr) {
  if (!isoStr) return "--:--";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return "--:--";
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

function formatCountdown(secs) {
  const clamped = Math.max(0, Math.floor(secs));
  if (clamped < 60) {
    return `${String(clamped).padStart(2, "0")}S`;
  }
  const mins = Math.min(99, Math.floor(clamped / 60));
  return `${String(mins).padStart(2, "0")}M`;
}

function statusBadgeInfo(row, tr) {
  if (row.status === "canceled") return { cls: "pill-canc", text: tr.canceled };
  if (row.status === "skipped") return { cls: "pill-canc", text: tr.skipped };
  if (!row.is_realtime) return { cls: "pill-static", text: tr.scheduled };
  const delayMin =
    row.delay_minutes != null
      ? Number(row.delay_minutes)
      : row.delay_seconds != null
        ? Math.round(Number(row.delay_seconds) / 60)
        : 0;
  if (delayMin > 0) return { cls: "pill-late", text: `+${delayMin}'` };
  if (delayMin < 0) return { cls: "pill-early", text: `${delayMin}'` };
  return null; // On-time RT: keep status column empty
}

const CARD_STYLES = `
  :host {
    display: block;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  }

  ha-card {
    background: transparent;
    border: none;
    box-shadow: none;
    overflow: hidden;
  }

  .board {
    container-type: inline-size;
    background: linear-gradient(180deg, #141a24 0%, #0d121a 100%);
    border: 1px solid #263143;
    border-radius: var(--ha-card-border-radius, 14px);
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.36), inset 0 1px 0 rgba(255, 255, 255, 0.06);
    color: #f8fafc;
    overflow: hidden;
  }

  .board-header {
    background: linear-gradient(180deg, #1b2433 0%, #141b26 100%);
    border-bottom: 2px solid #090d14;
    padding: 10px 14px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }

  .header-left {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }

  .stop-code {
    font-size: 11px;
    font-weight: 700;
    padding: 2px 6px;
    border-radius: 4px;
    background: #0b2c5d;
    color: #38bdf8;
    border: 1px solid rgba(56, 189, 248, 0.32);
    flex-shrink: 0;
  }

  .stop-title {
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .header-right {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-shrink: 0;
  }

  .source-badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.05em;
  }

  .source-live { color: #4ade80; }
  .source-fallback { color: #fbbf24; }
  .source-static { color: #94a3b8; }

  .live-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
    box-shadow: 0 0 8px currentColor;
  }

  .source-live .live-dot {
    animation: pulse-dot 1.8s ease-in-out infinite;
  }

  @keyframes pulse-dot {
    0%, 100% { opacity: 1; transform: scale(1); }
    50% { opacity: 0.4; transform: scale(0.85); }
  }

  .clock {
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.1em;
    color: #fcd34d;
    font-variant-numeric: tabular-nums;
  }

  .board-scroll {
    overflow: hidden;
  }

  .col-head {
    display: grid;
    grid-template-columns: 48px minmax(0, 1fr) 88px 54px 52px;
    gap: 8px;
    padding: 7px 12px 6px;
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.06em;
    color: #94a3b8;
    text-transform: uppercase;
    border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  }

  .board-row {
    display: grid;
    grid-template-columns: 48px minmax(0, 1fr) 88px 54px 52px;
    gap: 8px;
    align-items: center;
    padding: 5px 12px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.045);
  }

  .board-row:last-child {
    border-bottom: none;
  }

  .board-row.canceled {
    opacity: 0.48;
  }

  .board-row.canceled .dest-wrap {
    text-decoration: line-through;
    text-decoration-color: #ef4444;
  }

  /* Compact uniform 21px height & 16px width flaps across all columns (14px font) */
  .route-plate {
    height: 21px;
    line-height: 21px;
    border-radius: 3px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 800;
    font-size: 14px;
    letter-spacing: 0.02em;
    position: relative;
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.22), 0 1px 2px rgba(0, 0, 0, 0.65);
    overflow: hidden;
  }

  .route-plate::after {
    content: "";
    position: absolute;
    left: 0;
    right: 0;
    top: 50%;
    height: 1px;
    background: rgba(0, 0, 0, 0.34);
  }

  .dest-wrap {
    overflow: hidden;
    display: flex;
    align-items: center;
  }

  .flap-strip {
    display: inline-flex;
    gap: 2px;
    align-items: center;
  }

  .flap {
    position: relative;
    display: inline-block;
    width: 16px;
    height: 21px;
    line-height: 21px;
    text-align: center;
    font-size: 14px;
    font-weight: 700;
    border-radius: 3px;
    background: linear-gradient(180deg, #212a38 0%, #171e2a 49%, #0a0e14 50%, #1c2432 51%, #141a24 100%);
    color: #f8fafc;
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08), 0 1px 2px rgba(0, 0, 0, 0.65);
    perspective: 150px;
    transform-style: preserve-3d;
    overflow: hidden;
    flex-shrink: 0;
  }

  .flap.amber { color: #fbbf24; }
  .flap.green { color: #4ade80; }
  .flap.red { color: #f87171; }

  .flap::after {
    content: "";
    position: absolute;
    left: 0;
    right: 0;
    top: 50%;
    height: 1px;
    background: rgba(0, 0, 0, 0.72);
    box-shadow: 0 1px 0 rgba(255, 255, 255, 0.05);
    pointer-events: none;
  }

  .flap-leaf {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    backface-visibility: hidden;
  }

  .flap.flipping .flap-top-anim {
    position: absolute;
    inset: 0;
    background: linear-gradient(180deg, #273244 0%, #19212e 100%);
    clip-path: inset(0 0 50% 0);
    transform-origin: center 50%;
    animation: flap-down 0.22s cubic-bezier(0.4, 0, 0.2, 1) forwards;
    z-index: 3;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .flap.flipping .flap-bot-anim {
    position: absolute;
    inset: 0;
    background: linear-gradient(180deg, #1d2635 0%, #141a24 100%);
    clip-path: inset(50% 0 0 0);
    transform-origin: center 50%;
    transform: rotateX(90deg);
    animation: flap-up 0.22s cubic-bezier(0.2, 0.8, 0.4, 1) 0.13s forwards;
    z-index: 4;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  @keyframes flap-down {
    0% { transform: rotateX(0deg); filter: brightness(1.1); }
    100% { transform: rotateX(-92deg); filter: brightness(0.45); }
  }

  @keyframes flap-up {
    0% { transform: rotateX(92deg); filter: brightness(0.5); }
    100% { transform: rotateX(0deg); filter: brightness(1); }
  }

  .time-cell {
    display: flex;
    align-items: center;
  }

  .arr-cell {
    display: flex;
    justify-content: flex-end;
    align-items: center;
  }

  .text-right {
    text-align: right;
  }

  .status-pill {
    font-size: 10px;
    font-weight: 700;
    padding: 2px 6px;
    border-radius: 4px;
    text-align: center;
    letter-spacing: 0.04em;
    white-space: nowrap;
  }

  .pill-late { background: rgba(245, 158, 11, 0.18); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.4); }
  .pill-early { background: rgba(56, 189, 248, 0.16); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.35); }
  .pill-static { background: rgba(148, 163, 184, 0.14); color: #94a3b8; border: 1px solid rgba(148, 163, 184, 0.25); }
  .pill-canc { background: rgba(239, 68, 68, 0.18); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.4); }

  .empty-state {
    padding: 20px 14px;
    text-align: center;
    font-size: 12px;
    color: #94a3b8;
    letter-spacing: 0.04em;
  }

  @container (max-width: 410px) {
    .col-head, .board-row {
      grid-template-columns: 46px minmax(0, 1fr) 88px 52px;
    }
    .col-status { display: none; }
  }
`;

class CtmTimetableCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = null;
    this._hass = null;
    this._timer = null;
    this._resizeObserver = null;
    this._fittedDestChars = null;
    this._prevSnapshot = null;
    this._lastRows = [];
    this._lastSig = "";
  }

  static getConfigElement() {
    return document.createElement(EDITOR_TAG);
  }

  static getStubConfig(hass) {
    let entity = "";
    if (hass && hass.states) {
      const ids = Object.keys(hass.states);
      entity =
        ids.find((id) => {
          const st = hass.states[id];
          return id.startsWith("sensor.") && Array.isArray(st?.attributes?.departures);
        }) ||
        ids.find((id) => {
          const st = hass.states[id];
          return id.startsWith("sensor.") && Array.isArray(st?.attributes?.upcoming);
        }) ||
        "";
    }
    return {
      entity,
      max_rows: DEFAULT_MAX_ROWS,
      show_clock: true,
      show_canceled: true,
      animate_flaps: true,
    };
  }

  setConfig(config) {
    if (!config || (!config.entity && !Array.isArray(config.entities))) {
      throw new Error("Configure 'entity' or 'entities' for ctm-timetable-card.");
    }
    this._config = {
      max_rows: DEFAULT_MAX_ROWS,
      show_clock: true,
      show_canceled: true,
      animate_flaps: true,
      ...config,
    };
    this._lastSig = "";
    this._renderBoard(false);
  }

  set hass(hass) {
    this._hass = hass;
    this._syncFromHass();
  }

  getCardSize() {
    const rows = this._config?.max_rows || DEFAULT_MAX_ROWS;
    return Math.max(3, Math.ceil((rows * 44 + 72) / 50));
  }

  connectedCallback() {
    if (!this._timer) {
      this._timer = window.setInterval(() => this._tick(), 1000);
    }
    if (!this._resizeObserver && typeof ResizeObserver !== "undefined") {
      this._resizeObserver = new ResizeObserver(() => {
        const nextChars = this._computeDestChars();
        if (nextChars !== this._fittedDestChars) {
          this._fittedDestChars = nextChars;
          this._renderBoard(false);
        }
      });
      this._resizeObserver.observe(this);
    }
    this._syncFromHass();
  }

  disconnectedCallback() {
    if (this._timer) {
      window.clearInterval(this._timer);
      this._timer = null;
    }
    if (this._resizeObserver) {
      this._resizeObserver.disconnect();
      this._resizeObserver = null;
    }
  }

  _computeDestChars() {
    const configured = Number(this._config?.dest_chars);
    if (configured > 0) {
      return Math.max(4, Math.min(24, configured));
    }
    // Measure actual destination column width if already rendered (16px flap + 2px gap = 18px)
    const destCol = this.shadowRoot?.querySelector(".col-dest");
    const measured = destCol ? destCol.getBoundingClientRect().width : 0;
    if (measured > 0) {
      return Math.max(4, Math.min(22, Math.floor((measured + 2) / 18)));
    }
    const width = this.clientWidth || 0;
    if (width <= 0) return DEFAULT_DEST_CHARS;
    const hideStatus = width <= 412;
    const reserved = hideStatus ? 234 : 298;
    const available = Math.max(72, width - reserved);
    return Math.max(4, Math.min(22, Math.floor((available + 2) / 18)));
  }

  _getEntityIds() {
    if (!this._config) return [];
    if (Array.isArray(this._config.entities) && this._config.entities.length > 0) {
      return this._config.entities;
    }
    return this._config.entity ? [this._config.entity] : [];
  }

  _collectRows() {
    if (!this._hass || !this._config) {
      return { rows: [], stopCode: "", stopName: "", dataSource: "static_only" };
    }

    const entityIds = this._getEntityIds();
    const routeFilter =
      Array.isArray(this._config.routes) && this._config.routes.length > 0
        ? new Set(this._config.routes.map((r) => String(r).trim().toUpperCase()))
        : null;

    const nowMs = Date.now();
    let stopCode = "";
    let stopName = "";
    let dataSource = "static_only";
    const collected = [];

    for (const eid of entityIds) {
      const stateObj = this._hass.states[eid];
      if (!stateObj) continue;
      const attrs = stateObj.attributes || {};
      if (!stopCode && attrs.stop_code) stopCode = String(attrs.stop_code);
      if (!stopName && attrs.stop_name) stopName = String(attrs.stop_name);
      if (attrs.data_source === "realtime") {
        dataSource = "realtime";
      } else if (attrs.data_source === "static_fallback" && dataSource !== "realtime") {
        dataSource = "static_fallback";
      }

      if (Array.isArray(attrs.departures)) {
        for (const dep of attrs.departures) {
          collected.push({
            route: String(dep.route_short_name || dep.route_id || "?"),
            color: normalizeHexColor(dep.route_color, "#1D4ED8"),
            textColor: normalizeHexColor(dep.route_text_color, "#FFFFFF"),
            headsign: String(dep.headsign || ""),
            timeIso: dep.time,
            scheduledIso: dep.scheduled_time || dep.time,
            timeMs: Date.parse(dep.time || ""),
            is_realtime: Boolean(dep.is_realtime),
            delay_seconds: dep.delay_seconds ?? null,
            delay_minutes: dep.delay_minutes ?? null,
            status: dep.status || "scheduled",
          });
        }
      } else if (Array.isArray(attrs.upcoming)) {
        if (attrs.is_realtime) dataSource = "realtime";
        for (const dep of attrs.upcoming) {
          collected.push({
            route: String(attrs.route_short_name || attrs.route_id || "?"),
            color: normalizeHexColor(attrs.route_color, "#1D4ED8"),
            textColor: normalizeHexColor(attrs.route_text_color, "#FFFFFF"),
            headsign: String(dep.headsign || attrs.headsign || ""),
            timeIso: dep.time,
            scheduledIso: dep.scheduled_time || dep.time,
            timeMs: Date.parse(dep.time || ""),
            is_realtime: Boolean(dep.is_realtime),
            delay_seconds: dep.delay_seconds ?? null,
            delay_minutes: dep.delay_minutes ?? null,
            status: dep.status || "scheduled",
          });
        }
      }
    }

    // Deduplicate identical trips (preferring real-time over static)
    const dedupMap = new Map();
    for (const row of collected) {
      if (Number.isNaN(row.timeMs)) continue;
      if (row.timeMs < nowMs - 15000) continue;
      if (!this._config.show_canceled && row.status !== "scheduled") continue;
      if (routeFilter && !routeFilter.has(row.route.toUpperCase())) continue;

      const key = `${row.route}|${row.scheduledIso || row.timeIso}|${row.headsign}`;
      const existing = dedupMap.get(key);
      if (!existing || (!existing.is_realtime && row.is_realtime)) {
        dedupMap.set(key, row);
      }
    }
    const filtered = Array.from(dedupMap.values());

    filtered.sort((a, b) => a.timeMs - b.timeMs);

    const maxRows = Math.max(1, Number(this._config.max_rows) || DEFAULT_MAX_ROWS);
    return {
      rows: filtered.slice(0, maxRows),
      stopCode,
      stopName,
      dataSource,
    };
  }

  _syncFromHass() {
    if (!this._config || !this._hass) return;
    const { rows, stopCode, stopName, dataSource } = this._collectRows();
    const sig = JSON.stringify({
      stopCode,
      stopName,
      dataSource,
      rows: rows.map((r) => [
        r.route,
        r.headsign,
        r.timeIso,
        r.is_realtime,
        r.delay_minutes,
        r.status,
      ]),
    });

    if (sig !== this._lastSig) {
      this._lastSig = sig;
      this._lastRows = rows;
      this._headerMeta = { stopCode, stopName, dataSource };
      this._renderBoard(Boolean(this._config.animate_flaps));
    }
  }

  _animateCell(cell, prevCh, newCh, delayMs) {
    const leaf = cell.querySelector(".flap-leaf");
    if (leaf) leaf.textContent = newCh;
    if (!this._config?.animate_flaps) return;

    cell.querySelectorAll(".flap-top-anim, .flap-bot-anim").forEach((n) => n.remove());
    const topAnim = document.createElement("span");
    topAnim.className = "flap-top-anim";
    topAnim.textContent = prevCh;

    const botAnim = document.createElement("span");
    botAnim.className = "flap-bot-anim";
    botAnim.textContent = newCh;

    cell.appendChild(topAnim);
    cell.appendChild(botAnim);

    window.setTimeout(() => {
      cell.classList.add("flipping");
      window.setTimeout(() => {
        cell.classList.remove("flipping");
        topAnim.remove();
        botAnim.remove();
      }, 390);
    }, delayMs);
  }

  _createFlapStrip(text, prevText, opts = {}) {
    const { len = text.length, colorClass = "", animate = true, baseDelay = 0 } = opts;
    const cur = padStr(text, len);
    const old = prevText != null ? padStr(prevText, len) : null;
    const wrap = document.createElement("span");
    wrap.className = "flap-strip";

    for (let i = 0; i < len; i++) {
      const ch = cur[i];
      const prevCh = old ? old[i] : " ";
      const changed = animate && (old === null ? ch !== " " : ch !== prevCh);

      const cell = document.createElement("span");
      cell.className = `flap${colorClass ? ` ${colorClass}` : ""}`;

      const leaf = document.createElement("span");
      leaf.className = "flap-leaf";
      leaf.textContent = ch;
      cell.appendChild(leaf);

      if (changed) {
        this._animateCell(cell, prevCh, ch, baseDelay + i * 22);
      }
      wrap.appendChild(cell);
    }
    return wrap;
  }

  _renderBoard(animate) {
    if (!this.shadowRoot || !this._config) return;
    const meta = this._headerMeta || { stopCode: "", stopName: "", dataSource: "static_only" };
    const title =
      this._config.title || meta.stopName || "CTM CAGLIARI";
    const destChars = this._computeDestChars();
    this._fittedDestChars = destChars;
    const nowMs = Date.now();

    let sourceClass = "source-static";
    let sourceLabel = "GTFS";
    if (meta.dataSource === "realtime") {
      sourceClass = "source-live";
      sourceLabel = "LIVE";
    } else if (meta.dataSource === "static_fallback") {
      sourceClass = "source-fallback";
      sourceLabel = "STATIC";
    }

    const tr = getStrings(this._hass);
    const clockLocale = String(this._hass?.language || "it").toLowerCase().startsWith("it")
      ? "it-IT"
      : "en-GB";
    const clockStr = new Date().toLocaleTimeString(clockLocale, {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });

    this.shadowRoot.innerHTML = `
      <style>${CARD_STYLES}</style>
      <ha-card>
        <div class="board">
          <div class="board-header">
            <div class="header-left">
              ${meta.stopCode ? `<span class="stop-code">${escapeHtml(meta.stopCode)}</span>` : ""}
              <span class="stop-title">${escapeHtml(title)}</span>
            </div>
            <div class="header-right">
              <span class="source-badge ${sourceClass}">
                <span class="live-dot"></span>${escapeHtml(sourceLabel)}
              </span>
              ${this._config.show_clock ? `<span class="clock" id="clock">${escapeHtml(clockStr)}</span>` : ""}
            </div>
          </div>
          <div class="board-scroll">
            <div class="col-head">
              <div>${escapeHtml(tr.colLine)}</div>
              <div class="col-dest">${escapeHtml(tr.colDest)}</div>
              <div>${escapeHtml(tr.colTime)}</div>
              <div class="col-status">${escapeHtml(tr.colStatus)}</div>
              <div class="text-right">${escapeHtml(tr.colArrival)}</div>
            </div>
            <div id="rows"></div>
          </div>
        </div>
      </ha-card>
    `;

    const rowsContainer = this.shadowRoot.getElementById("rows");
    if (!rowsContainer) return;

    if (!this._lastRows || this._lastRows.length === 0) {
      const emptyEl = document.createElement("div");
      emptyEl.className = "empty-state";
      emptyEl.textContent = tr.empty;
      rowsContainer.appendChild(emptyEl);
      this._prevSnapshot = [];
      return;
    }

    const nextSnapshot = [];

    this._lastRows.forEach((row, rIdx) => {
      const prev = this._prevSnapshot ? this._prevSnapshot[rIdx] : null;
      const secsLeft = Math.max(0, Math.floor((row.timeMs - nowMs) / 1000));
      const hhmm = formatTimeHHMM(row.timeIso);
      const cdStr = formatCountdown(secsLeft);
      const isCanceled = row.status !== "scheduled";

      const rowDiv = document.createElement("div");
      rowDiv.className = `board-row${isCanceled ? " canceled" : ""}`;
      rowDiv.dataset.rowIdx = String(rIdx);

      // 1. Route plate (28px height)
      const plate = document.createElement("div");
      plate.className = "route-plate";
      plate.style.background = row.color;
      plate.style.color = row.textColor;
      plate.textContent = row.route;
      rowDiv.appendChild(plate);

      // 2. Destination split-flap (18x28px cells)
      const destDiv = document.createElement("div");
      destDiv.className = "dest-wrap";
      destDiv.appendChild(
        this._createFlapStrip(row.headsign, prev ? prev.headsign : null, {
          len: destChars,
          animate,
          baseDelay: rIdx * 40,
        })
      );
      rowDiv.appendChild(destDiv);

      // 3. Real/expected time only (18x28px cells)
      const timeDiv = document.createElement("div");
      timeDiv.className = "time-cell";
      const delayMin = row.delay_minutes ?? 0;
      const timeColor = isCanceled ? "red" : delayMin > 0 ? "amber" : "";
      timeDiv.appendChild(
        this._createFlapStrip(hhmm, prev ? prev.hhmm : null, {
          len: 5,
          colorClass: timeColor,
          animate,
          baseDelay: rIdx * 40 + 100,
        })
      );
      rowDiv.appendChild(timeDiv);

      // 4. Status pill (empty when on-time RT)
      const stDiv = document.createElement("div");
      stDiv.className = "col-status";
      const badge = statusBadgeInfo(row, tr);
      if (badge) {
        const pill = document.createElement("div");
        pill.className = `status-pill ${badge.cls}`;
        pill.textContent = badge.text;
        stDiv.appendChild(pill);
      }
      rowDiv.appendChild(stDiv);

      // 5. Countdown arrival flap (18x28px cells, switches to 59S..00S under 1m)
      const arrDiv = document.createElement("div");
      arrDiv.className = "arr-cell";
      const arrColor = isCanceled ? "red" : secsLeft < 60 ? "green" : "amber";
      arrDiv.appendChild(
        this._createFlapStrip(cdStr, prev ? prev.cdStr : null, {
          len: 3,
          colorClass: arrColor,
          animate,
          baseDelay: rIdx * 40 + 160,
        })
      );
      rowDiv.appendChild(arrDiv);

      rowsContainer.appendChild(rowDiv);
      nextSnapshot.push({ headsign: row.headsign, hhmm, cdStr });
    });

    this._prevSnapshot = nextSnapshot;
  }

  _tick() {
    if (!this.shadowRoot || !this._config) return;

    if (this._config.show_clock) {
      const clockEl = this.shadowRoot.getElementById("clock");
      if (clockEl) {
        clockEl.textContent = new Date().toLocaleTimeString("it-IT", {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        });
      }
    }

    if (!this._lastRows || this._lastRows.length === 0) return;
    const nowMs = Date.now();

    this._lastRows.forEach((row, rIdx) => {
      const secsLeft = Math.max(0, Math.floor((row.timeMs - nowMs) / 1000));
      const newStr = formatCountdown(secsLeft);
      const prev = this._prevSnapshot ? this._prevSnapshot[rIdx] : null;
      const oldStr = prev ? prev.cdStr : newStr;

      if (newStr !== oldStr) {
        const rowEl = this.shadowRoot.querySelector(`[data-row-idx="${rIdx}"]`);
        if (!rowEl) return;
        const flaps = rowEl.querySelectorAll(".arr-cell .flap");
        const isCanceled = row.status !== "scheduled";
        const colorClass = isCanceled ? "red" : secsLeft < 60 ? "green" : "amber";
        for (let i = 0; i < 3; i++) {
          const cell = flaps[i];
          if (!cell) continue;
          cell.classList.remove("amber", "green", "red");
          cell.classList.add(colorClass);
          if (oldStr[i] !== newStr[i]) {
            this._animateCell(cell, oldStr[i], newStr[i], i * 25);
          }
        }
        if (prev) prev.cdStr = newStr;
      }
    });
  }
}

class CtmTimetableCardEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
  }

  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _emitChange(updates) {
    const next = { ...this._config, ...updates };
    this._config = next;
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config: next },
        bubbles: true,
        composed: true,
      })
    );
  }

  _getCandidateEntities() {
    if (!this._hass || !this._hass.states) return [];
    return Object.keys(this._hass.states)
      .filter((id) => {
        if (!id.startsWith("sensor.")) return false;
        const attrs = this._hass.states[id]?.attributes || {};
        return Array.isArray(attrs.departures) || Array.isArray(attrs.upcoming);
      })
      .sort();
  }

  _render() {
    if (!this.shadowRoot) return;
    const tr = getStrings(this._hass);
    const candidates = this._getCandidateEntities();
    const currentEntity = this._config.entity || "";
    const title = this._config.title || "";
    const maxRows = this._config.max_rows ?? DEFAULT_MAX_ROWS;
    const showClock = this._config.show_clock !== false;
    const showCanceled = this._config.show_canceled !== false;
    const animateFlaps = this._config.animate_flaps !== false;

    const optionsHtml = [
      `<option value="">${escapeHtml(tr.editorEntityPlaceholder)}</option>`,
      ...candidates.map((id) => {
        const name = this._hass?.states[id]?.attributes?.friendly_name || id;
        const sel = id === currentEntity ? "selected" : "";
        return `<option value="${escapeHtml(id)}" ${sel}>${escapeHtml(name)} (${escapeHtml(id)})</option>`;
      }),
    ].join("");

    this.shadowRoot.innerHTML = `
      <style>
        .editor {
          display: flex;
          flex-direction: column;
          gap: 12px;
          padding: 8px 0;
          font-family: var(--primary-font-family, sans-serif);
        }
        .field {
          display: flex;
          flex-direction: column;
          gap: 4px;
        }
        label {
          font-size: 12px;
          font-weight: 600;
          color: var(--primary-text-color);
        }
        input[type="text"], input[type="number"], select {
          padding: 8px 10px;
          border-radius: 6px;
          border: 1px solid var(--divider-color, #444);
          background: var(--card-background-color, #1c1c1c);
          color: var(--primary-text-color, #fff);
          font-size: 14px;
        }
        .toggles {
          display: flex;
          flex-direction: column;
          gap: 8px;
          padding-top: 4px;
        }
        .toggle-row {
          display: flex;
          align-items: center;
          gap: 8px;
          font-size: 14px;
          cursor: pointer;
        }
      </style>
      <div class="editor">
        <div class="field">
          <label for="entity">${escapeHtml(tr.editorEntity)}</label>
          <select id="entity">${optionsHtml}</select>
        </div>
        <div class="field">
          <label for="title">${escapeHtml(tr.editorTitle)}</label>
          <input id="title" type="text" value="${escapeHtml(title)}" placeholder="${escapeHtml(tr.editorTitlePlaceholder)}" />
        </div>
        <div class="field">
          <label for="max_rows">${escapeHtml(tr.editorMaxRows)}</label>
          <input id="max_rows" type="number" min="1" max="20" value="${escapeHtml(maxRows)}" />
        </div>
        <div class="toggles">
          <label class="toggle-row">
            <input id="show_clock" type="checkbox" ${showClock ? "checked" : ""} />
            ${escapeHtml(tr.editorShowClock)}
          </label>
          <label class="toggle-row">
            <input id="show_canceled" type="checkbox" ${showCanceled ? "checked" : ""} />
            ${escapeHtml(tr.editorShowCanceled)}
          </label>
          <label class="toggle-row">
            <input id="animate_flaps" type="checkbox" ${animateFlaps ? "checked" : ""} />
            ${escapeHtml(tr.editorAnimateFlaps)}
          </label>
        </div>
      </div>
    `;

    this.shadowRoot.getElementById("entity")?.addEventListener("change", (ev) => {
      this._emitChange({ entity: ev.target.value });
    });
    this.shadowRoot.getElementById("title")?.addEventListener("change", (ev) => {
      const val = ev.target.value.trim();
      const next = { ...this._config };
      if (val) next.title = val;
      else delete next.title;
      this._config = next;
      this.dispatchEvent(
        new CustomEvent("config-changed", { detail: { config: next }, bubbles: true, composed: true })
      );
    });
    this.shadowRoot.getElementById("max_rows")?.addEventListener("change", (ev) => {
      const n = Math.max(1, Math.min(20, Number(ev.target.value) || DEFAULT_MAX_ROWS));
      this._emitChange({ max_rows: n });
    });
    this.shadowRoot.getElementById("show_clock")?.addEventListener("change", (ev) => {
      this._emitChange({ show_clock: ev.target.checked });
    });
    this.shadowRoot.getElementById("show_canceled")?.addEventListener("change", (ev) => {
      this._emitChange({ show_canceled: ev.target.checked });
    });
    this.shadowRoot.getElementById("animate_flaps")?.addEventListener("change", (ev) => {
      this._emitChange({ animate_flaps: ev.target.checked });
    });
  }
}

if (!customElements.get(CARD_TAG)) {
  customElements.define(CARD_TAG, CtmTimetableCard);
}
if (!customElements.get(EDITOR_TAG)) {
  customElements.define(EDITOR_TAG, CtmTimetableCardEditor);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === CARD_TAG)) {
  window.customCards.push({
    type: CARD_TAG,
    name: "CTM Cagliari Split-Flap Timetable",
    description: "Tabellone partenze bus CTM Cagliari in stile split-flap Solari con countdown live.",
    preview: true,
  });
}
