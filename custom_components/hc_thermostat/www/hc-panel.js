// hc-panel.js — M4b: the one HC sidebar entry (the System tab hands a drawn instance to Setup). Tabs:
//   Home        – the house, its instances, the drawing and the overview (the HC info page, as it was)
//   Rooms       – every room of every house: now, target, which instance heats it (the state API, live)
//   System      – the system model, read only
//   Setup       – new instances, the home, the buffer system (the HC setup page, as it was)
//   Diagnostics – per instance: why it heats or not, and the go-live checklist
//   Export      – 0.114.0: one click, Excel or CSV (hc-access.js)
//   Access      – 0.114.0: who may see, export and change HC; the tabs shown are the ones the user's HC role allows
//                 (the server checks every command anyway). /hc-service opens this same panel for users who are not
//                 administrators (a service partner, an installer).
// The tab is in the address (#rooms …), so a link or a bookmark opens it. The old addresses /hc-info and /hc-wizard
// still open the old pages (hidden from the sidebar). Read the code of the tabs in their own files.

const V = new URL(import.meta.url).search;
const load = (f) => import(new URL(`./${f}${V}`, import.meta.url).href);
const C = await load("hc-common.js");
const { esc, pick, COMMON_CSS } = C;

const TXT = {
  hu: { title: "HC", tabs: { home: "Otthon", rooms: "Helyiségek", system: "Rendszer", setup: "Beállítás", diag: "Diagnosztika", export: "Export", access: "Hozzáférés" },
    denied: "Ehhez a HC-panelhez nincs hozzáférésed. A tulajdonos adhat szerepkört (HC → Hozzáférés)." },
  en: { title: "HC", tabs: { home: "Home", rooms: "Rooms", system: "System", setup: "Setup", diag: "Diagnostics", export: "Export", access: "Access" },
    denied: "You have no access to this HC panel. The owner can give you a role (HC → Access)." },
};
const TABS = ["home", "rooms", "system", "setup", "diag", "export", "access"];
const NEEDS = { setup: "settings", export: "export" };  // the rest: "view"
const TAB_ELEMENT = { home: "hc-info-panel", rooms: "hc-rooms-view", system: "hc-system-tab", setup: "hc-wizard-panel", diag: "hc-diag-view", export: "hc-export-view", access: "hc-access-view" };
const TAB_FILE = { home: "hc-info-panel.js", rooms: "hc-views.js", system: "hc-views.js", setup: "hc-wizard-panel.js", diag: "hc-views.js", export: "hc-access.js", access: "hc-access.js" };

class HcPanel extends HTMLElement {
  constructor() { super(); this.attachShadow({ mode: "open" }); this._els = {}; }
  set hass(h) { this._hass = h; for (const el of Object.values(this._els)) el.hass = h; if (!this._drawn) this._draw(); }
  set narrow(n) { this._narrow = n; for (const el of Object.values(this._els)) el.narrow = n; this._bar(); }
  set route(r) { this._route = r; if (this._els.home) this._els.home.route = r; }
  set panel(p) { this._panel = p; for (const el of Object.values(this._els)) el.panel = p; }
  connectedCallback() {
    // properties Home Assistant set before this element was defined (the module loads its parts first) shadow the
    // setters – take them over (the usual custom element upgrade)
    for (const k of ["panel", "narrow", "route", "hass"]) {
      if (Object.prototype.hasOwnProperty.call(this, k)) { const v = this[k]; delete this[k]; this[k] = v; }
    }
    this._onHash = () => this._show(this._tabFromHash());
    window.addEventListener("hashchange", this._onHash);
    // M6c: a new instance drawn on the System tab opens in the Setup tab's wizard, filled from the drawing
    if (!this._onDraft) {
      this._onDraft = async (ev) => {
        if (location.hash !== "#setup") history.replaceState(null, "", `${location.pathname}${location.search}#setup`);
        await this._show("setup");
        this._els.setup?.openDraft?.(ev.detail);
      };
      this.addEventListener("hc-draft", this._onDraft);
    }
    if (this._hass && !this._drawn) this._draw();
  }
  disconnectedCallback() { window.removeEventListener("hashchange", this._onHash); }
  _tabs() { const can = this._can || []; return TABS.filter((t) => can.includes(NEEDS[t] || "view")); }
  _tabFromHash() { const t = (location.hash || "").replace("#", ""); return this._tabs().includes(t) ? t : "home"; }

  async _draw() {
    this._drawn = true;
    try { this._can = (await this._hass.callWS({ type: "hc_thermostat/roles/me" })).can || []; }
    catch (e) { this._can = this._hass?.user?.is_admin ? ["view", "export", "settings", "manage"] : []; }  // an older server
    this.shadowRoot.innerHTML = `<style>
      :host { display:block; height:100%; background: var(--primary-background-color); }
      .top { position: sticky; top: 0; z-index: 4; background: var(--app-header-background-color, var(--primary-color));
        color: var(--app-header-text-color, #fff); }
      .bar { display:flex; align-items:center; gap:8px; height:56px; padding: 0 max(12px, env(safe-area-inset-right,0px)) 0 max(4px, env(safe-area-inset-left,0px)); }
      .bar span { font-size: 20px; }
      nav { display:flex; gap:4px; overflow-x:auto; padding: 0 max(8px, env(safe-area-inset-left,0px)); }
      nav button { all: unset; cursor: pointer; padding: 10px 14px; border-bottom: 3px solid transparent; white-space: nowrap; opacity: .8; }
      nav button.on { border-bottom-color: currentColor; opacity: 1; font-weight: 500; }
      nav button:focus-visible { outline: 2px solid currentColor; }
      .body { min-height: calc(100% - 100px); }
      ${COMMON_CSS}
    </style><div class="top"><div class="bar"><ha-menu-button></ha-menu-button><span></span></div><nav></nav></div><div class="body"></div>`;
    this._bar();
    if (!this._can.includes("view")) {
      this.shadowRoot.querySelector(".body").innerHTML = `<div class="hc-card" style="margin:16px">${esc(pick(TXT, this._hass).denied)}</div>`;
      return;
    }
    this._show(this._tabFromHash());
  }
  _bar() {
    const r = this.shadowRoot; if (!r.querySelector(".bar")) return;
    const T = pick(TXT, this._hass);
    r.querySelector(".bar span").textContent = T.title;
    const mb = r.querySelector("ha-menu-button"); if (mb) { mb.hass = this._hass; mb.narrow = this._narrow; }
    r.querySelector("nav").innerHTML = (this._can ? this._tabs() : []).map((k) => `<button data-tab="${k}" class="${k === this._tab ? "on" : ""}">${esc(T.tabs[k])}</button>`).join("");
    r.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => {
      if (location.hash !== `#${b.dataset.tab}`) history.replaceState(null, "", `${location.pathname}${location.search}#${b.dataset.tab}`);
      this._show(b.dataset.tab);
    }));
  }
  async _show(tab) {
    this._tab = tab; this._bar();
    const body = this.shadowRoot.querySelector(".body"); if (!body) return;
    for (const [k, el] of Object.entries(this._els)) el.style.display = k === tab ? "" : "none";
    if (!this._els[tab]) {
      await load(TAB_FILE[tab]);
      const el = document.createElement(TAB_ELEMENT[tab]);
      el.setAttribute("embedded", "");
      el.panel = this._panel; el.narrow = this._narrow; if (tab === "home") el.route = this._route;
      this._els[tab] = el; body.appendChild(el);
      el.hass = this._hass;
    }
    this._els[tab].style.display = "";
    if (this._els[tab].shown) this._els[tab].shown();
  }
}
if (!customElements.get("hc-panel")) customElements.define("hc-panel", HcPanel);
