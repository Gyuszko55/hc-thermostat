// hc-views.js — 0.106.0 (M4b): the HC panel's own tabs – Rooms, System, Diagnostics. They read the state API
// (hc_thermostat/view, live through hc_thermostat/view/subscribe), the system model and the go-live checklist.

const V = new URL(import.meta.url).search;
const load = (f) => import(new URL(`./${f}${V}`, import.meta.url).href);
const C = await load("hc-common.js");
const { esc, pick, temp, ws, toneOf, COMMON_CSS } = C;

const TXT = {
  hu: {
    loading: "Betöltés…", failed: "Nem sikerült betölteni:", none: "Nincs HC-példány.", live: "élő", shadow: "árnyék",
    rooms_hint: "Minden helyiség most és a célja; melyik példány fűti. A példány nevére kattintva az Otthon fülön nyílik meg.",
    room: "Helyiség", now: "Most", target: "Cél", by: "Fűti", leading: "referencia", trv: "TRV", measured: "csak mér",
    heating: "fűt", house: "Ház",
    diag_hint: "Példányonként: miért fűt vagy miért nem, és az élesítési lista (mi hiányzik még).",
    why: "Miért?", ready: "Élesítési lista", open: "Megnyitás",
  },
  en: {
    loading: "Loading…", failed: "Could not load:", none: "No HC instance.", live: "live", shadow: "shadow",
    rooms_hint: "Every room now and its target; which instance heats it. Click an instance to open it on the Home tab.",
    room: "Room", now: "Now", target: "Target", by: "Heated by", leading: "reference", trv: "TRV", measured: "measured only",
    heating: "heating", house: "House",
    diag_hint: "Per instance: why it heats or not, and the go-live checklist (what is still missing).",
    why: "Why?", ready: "Go-live checklist", open: "Open",
  },
};

const BASE_CSS = `
  :host { display:block; padding: 16px max(16px, env(safe-area-inset-right,0px)) 32px max(16px, env(safe-area-inset-left,0px)); }
  .wrap { max-width: 1100px; margin: 0 auto; display:grid; gap: 14px; }
  h2 { margin: 6px 0 2px; font-size: 18px; font-weight: 500; }
  .hint { color: var(--secondary-text-color); margin: 0; }
  .tbl { overflow-x: auto; }
  table { border-collapse: collapse; width: 100%; font-size: 14px; }
  th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--divider-color); vertical-align: top; }
  th { color: var(--secondary-text-color); font-weight: 500; font-size: 12px; }
  td.n { font-variant-numeric: tabular-nums; white-space: nowrap; }
  a { color: var(--primary-color); cursor: pointer; }
  ${COMMON_CSS}
`;

// --- shared: the state API, live -----------------------------------------------------------------------------------
class ViewBase extends HTMLElement {
  constructor() { super(); this.attachShadow({ mode: "open" }); this._data = null; this._err = null; }
  set hass(h) { const first = !this._hass; this._hass = h; if (first) this._start(); }
  set narrow(n) { this._narrow = n; }
  set panel(p) { this._panel = p; }
  get T() { return pick(TXT, this._hass); }
  disconnectedCallback() { if (this._unsub) { this._unsub.then((u) => u && u()).catch(() => {}); this._unsub = null; } }
  async _start() { await this._load(); this._subscribe(); }
  async _load() {
    const [r, sm] = await Promise.all([ws(this._hass, { type: "hc_thermostat/view" }),
      this._names ? Promise.resolve(null) : ws(this._hass, { type: "hc_thermostat/system/get" })]);
    if (sm && sm.ok) {  // the houses' names as the system model has them (the home plan's name, else the home name)
      this._names = {};
      for (const h of sm.data.houses || []) for (const i of h.instances || []) this._names[i.entry_id] = h.name;
    }
    this._data = r.ok ? r.data : null; this._err = r.ok ? null : r.error; this._render();
  }
  _subscribe() {
    if (this._unsub || !this._hass?.connection) return;
    let pending = null;
    this._unsub = this._hass.connection.subscribeMessage(() => {  // a new decision somewhere: read again, at most every 5 s
      if (pending) return;
      pending = setTimeout(() => { pending = null; this._load(); }, 5000);
    }, { type: "hc_thermostat/view/subscribe" }).catch(() => null);
  }
  _who(i) { return `${i.title} (${i.mode === "active" ? this.T.live : this.T.shadow})`; }
  _houses() {  // instances grouped as the info panel groups them: a member under its house's host
    const all = this._data?.instances || [];
    const groups = new Map();
    for (const i of all) { const k = i.house || i.entry_id; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(i); }
    return [...groups.entries()].map(([host, ms]) => ({ host, name: (this._names || {})[host] || (all.find((i) => i.entry_id === host) || ms[0]).title,
      members: ms.sort((a, b) => (a.entry_id === host ? -1 : b.entry_id === host ? 1 : 0)) }));
  }
  _openHome(entityId) {  // the Home tab with this thermostat open (the info page reads ?entity=)
    if (!entityId) return;
    history.pushState(null, "", `${location.pathname}?entity=${encodeURIComponent(entityId)}#home`);
    window.dispatchEvent(new Event("location-changed")); window.dispatchEvent(new HashChangeEvent("hashchange"));
  }
  _frame(inner) {
    this.shadowRoot.innerHTML = `<style>${BASE_CSS}</style><div class="wrap">${inner}</div>`;
    this.shadowRoot.querySelectorAll("[data-open]").forEach((a) => a.addEventListener("click", () => this._openHome(a.dataset.open)));
  }
  _state() {
    if (this._err) return `<p class="hint">${esc(this.T.failed)} ${esc(this._err)}</p>`;
    if (!this._data) return `<p class="hint">${esc(this.T.loading)}</p>`;
    if (!(this._data.instances || []).length) return `<p class="hint">${esc(this.T.none)}</p>`;
    return null;
  }
}

// --- Rooms ----------------------------------------------------------------------------------------------------------
class HcRoomsView extends ViewBase {
  _render() {
    const T = this.T, st = this._state();
    if (st) return this._frame(`<p class="hint">${esc(T.rooms_hint)}</p>${st}`);
    const houses = this._houses().map((h) => {
      const rows = [];
      for (const i of h.members) {
        // a zone / single-room instance without a room list: its own thermostat is its room
        const rooms = (i.rooms || []).length ? i.rooms : i.thermostat ? [{ key: "main", name: i.title, leading: true, heated: true,
          trv: false, ...i.thermostat }] : [];
        for (const r of rooms) {
          const tags = [r.leading ? T.leading : "", r.trv ? T.trv : "", !r.heated ? T.measured : "",
            r.action === "heating" ? T.heating : ""].filter(Boolean).map((t) => `<span class="hc-pill${t === T.heating ? " heat" : ""}">${esc(t)}</span>`).join(" ");
          rows.push(`<tr><td>${esc(r.name)} ${tags}</td><td class="n">${esc(temp(r.current, this._hass))}</td>
            <td class="n">${r.heated ? esc(temp(r.target, this._hass)) : "–"}</td>
            <td><a data-open="${esc(r.entity_id || i.thermostat?.entity_id || "")}">${esc(this._who(i))}</a></td></tr>`);
        }
      }
      if (!rows.length) return "";
      return `<div class="hc-card"><h2>${esc(h.name)}</h2><div class="tbl"><table><tr><th>${esc(T.room)}</th><th>${esc(T.now)}</th>
        <th>${esc(T.target)}</th><th>${esc(T.by)}</th></tr>${rows.join("")}</table></div></div>`;
    }).join("");
    this._frame(`<p class="hint">${esc(T.rooms_hint)}</p>${houses}`);
  }
}

// --- Diagnostics (0.107.0, M5: state, inputs, events, hcd, go-live checklist – per instance, opened on demand) -------
const DTXT = {
  hu: { state: "Állapot", inputs: "Bemenetek", events: "Eseménynapló (24 óra)", hcd: "hcd-összevetés", health: "Kazán-egészség",
    safety: "Életvédelmi retesz", tripped: "MEGÁLLÍTVA", clear: "rendben", value: "Érték", age: "Kora", problem: "Gond",
    all: "Mind", decision: "Döntés", switch: "Kapcsolás", issue: "Figyelmeztetés", on: "be", off: "ki", none: "Nincs esemény.",
    hcd_off: "A hcd nem ezt a példányt követi.", hcd_err: "A hcd nem érhető el:", agree: "Mai eltérések", follows: "Követés",
    loadingd: "Betöltés…", s: "mp", m: "p", h: "ó" },
  en: { state: "State", inputs: "Inputs", events: "Event log (24 h)", hcd: "hcd comparison", health: "Boiler health",
    safety: "Life-safety latch", tripped: "STOPPED", clear: "clear", value: "Value", age: "Age", problem: "Problem",
    all: "All", decision: "Decision", switch: "Switching", issue: "Warning", on: "on", off: "off", none: "No events.",
    hcd_off: "hcd does not follow this instance.", hcd_err: "hcd not reachable:", agree: "Today's disagreements", follows: "Following",
    loadingd: "Loading…", s: "s", m: "min", h: "h" },
};
class HcDiagView extends ViewBase {
  constructor() { super(); this._open = new Set(); this._dg = {}; this._rd = {}; this._filter = {}; }
  get D() { return pick(DTXT, this._hass); }
  _hu() { return String(this._hass?.locale?.language || this._hass?.language || "").startsWith("hu"); }
  async _load() {
    await super._load();
    for (const id of this._open) this._fetch(id);
  }
  async _fetch(id) {
    const [dg, rd] = await Promise.all([ws(this._hass, { type: "hc_thermostat/diag", entry_id: id }),
      ws(this._hass, { type: "hc_thermostat/readiness", entry_id: id, language: this._hu() ? "hu" : "en" })]);
    this._dg[id] = dg.ok ? dg.data : { error: dg.error }; this._rd[id] = rd.ok ? rd.data : null; this._render();
  }
  _age(s) {
    const D = this.D; if (s === null || s === undefined) return "–";
    return s < 120 ? `${s} ${D.s}` : s < 7200 ? `${Math.round(s / 60)} ${D.m}` : `${Math.round(s / 3600)} ${D.h}`;
  }
  _instance(i) {
    const T = this.T, D = this.D, hu = this._hu(), dg = this._dg[i.entry_id], rd = this._rd[i.entry_id];
    const d = i.decision;
    const head = `<summary><b>${esc(this._who(i))}</b> ${d ? `<span class="hc-pill ${toneOf(d.reason)}">${d.output ? "●" : "○"}</span>
      <span class="hc-muted">${esc(hu ? d.text_hu : d.text_en)}</span>` : ""}</summary>`;
    if (!this._open.has(i.entry_id)) return `<details class="hc-card" data-id="${esc(i.entry_id)}">${head}</details>`;
    if (!dg) return `<details class="hc-card" open data-id="${esc(i.entry_id)}">${head}<p class="hint">${esc(D.loadingd)}</p></details>`;
    const st = dg.state || {}, h = st.health, sf = st.safety;
    const state = `<h3>${esc(D.state)}</h3>
      ${h ? `<p>${esc(D.health)}: <span class="hc-pill ${h.state === "ok" ? "" : "warn"}">${esc(h.state)}</span></p>` : ""}
      ${sf ? `<p>${esc(D.safety)}: <span class="hc-pill ${sf.tripped ? "fault" : ""}">${esc(sf.tripped ? D.tripped : D.clear)}</span></p>` : ""}`;
    const rows = (dg.inputs || []).map((x) => {
      const stale = x.age_s !== null && x.age_s > 3 * 3600;
      return `<tr><td>${esc(x.name)}<br><span class="hc-muted" style="font-size:12px">${esc(x.entity_id)}</span></td>
        <td class="n">${esc(x.state ?? "–")}${x.unit ? " " + esc(x.unit) : ""}</td>
        <td class="n"><span class="${stale ? "hc-pill warn" : ""}">${esc(this._age(x.age_s))}</span></td>
        <td>${x.problem ? `<span class="hc-pill fault">${esc(x.problem)}</span>` : ""}</td></tr>`;
    }).join("");
    const inputs = `<h3>${esc(D.inputs)}</h3><div class="tbl"><table><tr><th></th><th>${esc(D.value)}</th><th>${esc(D.age)}</th><th>${esc(D.problem)}</th></tr>${rows}</table></div>`;
    const f = this._filter[i.entry_id] || "all";
    const evs = (dg.events || []).filter((e) => f === "all" || e.kind === f || (f === "issue" && e.kind === "safety"));
    const evRows = evs.slice(0, 80).map((e) => {
      const t = new Date(e.t).toLocaleString(this._hass?.locale?.language || "hu", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
      const what = e.kind === "decision" ? (hu ? e.text_hu : e.text_en) || e.reason
        : e.kind === "switch" ? `${e.on ? D.on : D.off}${e.reason ? " – " + e.reason : ""}`
        : e.kind === "safety" ? `${D.safety}: ${(e.by || []).join(", ")}` : `${e.key || e.issue_id} (${e.severity || ""})`;
      const tone = e.kind === "issue" || e.kind === "safety" ? "warn" : e.kind === "switch" && e.on ? "heat" : "";
      return `<tr><td class="n">${esc(t)}</td><td><span class="hc-pill ${tone}">${esc(D[e.kind] || e.kind)}</span></td><td>${esc(what)}</td></tr>`;
    }).join("");
    const filt = ["all", "decision", "switch", "issue"].map((k) => `<button class="flt${k === f ? " on" : ""}" data-f="${k}" data-id="${esc(i.entry_id)}">${esc(D[k])}</button>`).join("");
    const events = `<h3>${esc(D.events)}</h3><div class="flts">${filt}</div>${evRows ? `<div class="tbl"><table>${evRows}</table></div>` : `<p class="hint">${esc(D.none)}</p>`}`;
    const hc = dg.hcd;
    const hcd = hc === null || hc === undefined ? "" : `<h3>${esc(D.hcd)}</h3>` + (hc.error ? `<p class="hint">${esc(D.hcd_err)} ${esc(hc.error)}</p>`
      : `<p>hcd ${esc(hc.version || "")} · core ${esc(hc.core || "")} · ${esc(D.follows)}: ${esc((hc.settings_from || {}).ok ? "✓" : "–")}</p>
         <p>${esc(D.agree)}: <b>${esc(hc.disagreements_n ?? 0)}</b>${hc.decision ? ` · hcd: ${esc(hu ? hc.decision.text_hu : hc.decision.text_en)}` : ""}</p>
         ${(hc.disagreements || []).slice(0, 5).map((x) => `<div class="hc-muted" style="font-size:13px">${esc(String(x.ts || "").slice(11, 16))} – hcd ${esc(x.hcd_reason)} / HA ${esc(x.ha_reason)}</div>`).join("")}`);
    const items = rd ? (rd.items || []).filter((x) => x.level !== "ok").map((x) =>
      `<li><span class="hc-pill ${x.level === "block" ? "fault" : x.level === "warn" ? "warn" : ""}">${esc((rd.levels || {})[x.level] || x.level)}</span>
       ${esc(x.title)}${x.fix ? ` <span class="hc-muted">– ${esc(x.fix)}</span>` : ""}</li>`).join("") : "";
    const ready = rd ? `<h3>${esc(T.ready)}</h3><p class="hc-muted">${esc(rd.head || "")}</p>${items ? `<ul>${items}</ul>` : ""}` : "";
    return `<details class="hc-card" open data-id="${esc(i.entry_id)}">${head}<div class="dg">${state}${inputs}${events}${hcd}${ready}</div></details>`;
  }
  _render() {
    const T = this.T, st = this._state();
    if (st) return this._frame(`<p class="hint">${esc(T.diag_hint)}</p>${st}`);
    const cards = this._houses().flatMap((h) => h.members).map((i) => this._instance(i)).join("");
    this._frame(`<style>details summary { cursor:pointer; list-style: revert; } details .dg { margin-top: 8px; }
      h3 { font-size: 15px; font-weight: 500; margin: 14px 0 4px; } .flts { display:flex; gap:6px; flex-wrap:wrap; margin-bottom:6px; }
      .flt { all: unset; cursor: pointer; padding: 2px 10px; border-radius: 10px; border: 1px solid var(--divider-color); font-size: 13px; }
      .flt.on { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: transparent; }</style>
      <p class="hint">${esc(T.diag_hint)}</p>${cards}`);
    this.shadowRoot.querySelectorAll("details[data-id]").forEach((el) => el.addEventListener("toggle", () => {
      const id = el.dataset.id;
      if (el.open && !this._open.has(id)) { this._open.add(id); this._fetch(id); this._render(); }
      else if (!el.open && this._open.has(id)) { this._open.delete(id); }
    }));
    this.shadowRoot.querySelectorAll(".flt").forEach((b) => b.addEventListener("click", () => { this._filter[b.dataset.id] = b.dataset.f; this._render(); }));
  }
}

// --- System: the system model view (hc-system-view.js), on its own ---------------------------------------------------
class HcSystemTab extends HTMLElement {
  constructor() { super(); this.attachShadow({ mode: "open" }); }
  set hass(h) { const first = !this._hass; this._hass = h; if (first) this._start(); }
  set narrow(n) { this._narrow = n; }
  set panel(p) { this._panel = p; }
  get _lang() { return String(this._hass?.locale?.language || this._hass?.language || "en"); }
  async _start() {
    const SV = await load("hc-system-view.js");
    this._css = SV.VIEW_CSS;
    this._sv = new SV.SystemView(this);
    this._render(); this._sv.load();
  }
  _render() {
    if (!this._sv) return;
    this.shadowRoot.innerHTML = `<style>${BASE_CSS}${COMMON_CSS}${this._css}
      .card { background: var(--card-background-color); border-radius: 12px; padding: 12px 16px; border: 1px solid var(--divider-color); }
      .crumb { display:none; } h1 { font-size: 20px; font-weight: 500; margin: 4px 0; } .muted { color: var(--secondary-text-color); }</style>
      <div class="wrap">${this._sv.html()}</div>`;
    this._sv.bind(this.shadowRoot);  // 0.109.0 (M6b): the editor's buttons
  }
}

for (const [name, cls] of [["hc-rooms-view", HcRoomsView], ["hc-diag-view", HcDiagView], ["hc-system-tab", HcSystemTab]]) {
  if (!customElements.get(name)) customElements.define(name, cls);
}
