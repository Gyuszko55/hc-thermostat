// hc-access.js — 0.114.0: two tabs of the HC panel.
//   Export  – one click: an instance's (or the whole house's) numbers as an Excel workbook or CSV files
//   Access  – who may see, export and change HC (owner / installer / service / resident); the owner edits it
// The server checks every request by the user's HC role (roles_ha.py); these tabs only show what the role allows.

const V = new URL(import.meta.url).search;
const C = await import(new URL(`./hc-common.js${V}`, import.meta.url).href);
const { esc, pick, COMMON_CSS } = C;
const ws = (hass, msg) => hass.callWS(msg);

const TXT = {
  hu: {
    exp: "Export", inst: "Példány", house: "Az egész ház (minden hőforrás)", period: "Időszak", fmt: "Formátum",
    p7: "Utolsó 7 nap", p30: "Utolsó 30 nap", pm: "Ez a hónap", plm: "Előző hónap", p365: "Utolsó 12 hónap", pc: "Egyéni",
    from: "Ettől", to: "Eddig", xlsx: "Excel (.xlsx)", csv: "CSV (ZIP)", go: "Letöltés", busy: "Készül…",
    expHelp: "A Részletes lap a recorder állapotaiból készül (31 napig, ameddig a recorder megőrzi őket), az Óránként és a Napi lap a hosszú távú statisztikából, egy évre visszamenőleg is.",
    noExp: "A szerepköröd nem enged exportot.", err: "Nem sikerült",
    acc: "Hozzáférés", you: "A te szerepköröd", until: "Lejár", none: "nincs", user: "Felhasználó", role: "Szerepkör",
    note: "Megjegyzés", save: "Mentés", saved: "Mentve", admin: "HA-adminisztrátor", inactive: "kikapcsolt fiók",
    expired: "lejárt", byDefault: "(alapból: adminisztrátor)", noRole: "– nincs –", log: "Változások",
    svcLink: "Szerviz- és szerelőlink (nem adminisztrátor felhasználóknak)",
    help: "Tulajdonos: minden, a hozzáférést is ő osztja. Szerelő: minden beállítás és kézi eszköz-próba. Szerviz: mindent lát, exportál, de semmit nem változtat. Lakó: csak a célhőmérsékletek (a termosztátokon), panel nélkül. Szerepkör nélkül egy HA-adminisztrátor tulajdonos, más felhasználó nem éri el a panelt. A lejárat napja után a szerepkör megszűnik. A HA beállítási ablakai (integráció-opciók) továbbra is HA-adminisztrátort kérnek.",
    roles: { owner: "Tulajdonos", installer: "Szerelő", service: "Szerviz", resident: "Lakó" },
  },
  en: {
    exp: "Export", inst: "Instance", house: "The whole house (every heat source)", period: "Period", fmt: "Format",
    p7: "Last 7 days", p30: "Last 30 days", pm: "This month", plm: "Last month", p365: "Last 12 months", pc: "Custom",
    from: "From", to: "To", xlsx: "Excel (.xlsx)", csv: "CSV (ZIP)", go: "Download", busy: "Working…",
    expHelp: "The Detailed sheet comes from the recorder's states (up to 31 days, as far back as the recorder keeps them), the Hourly and Daily sheets from the long-term statistics, up to a year back.",
    noExp: "Your role does not allow export.", err: "Failed",
    acc: "Access", you: "Your role", until: "Ends", none: "none", user: "User", role: "Role",
    note: "Note", save: "Save", saved: "Saved", admin: "HA administrator", inactive: "inactive account",
    expired: "ended", byDefault: "(by default: administrator)", noRole: "– none –", log: "Changes",
    svcLink: "Service and installer link (for users who are not administrators)",
    help: "Owner: everything, also who has access. Installer: every setting and manual device tests. Service: sees everything, exports, changes nothing. Resident: only the targets (on the thermostats), no panel. With no role a Home Assistant administrator is the owner; other users cannot reach the panel. After the end date the role is gone. Home Assistant's own settings dialogs (integration options) still need an administrator.",
    roles: { owner: "Owner", installer: "Installer", service: "Service", resident: "Resident" },
  },
};

const CSS = `
  :host { display:block; padding: 16px; max-width: 980px; margin: 0 auto; }
  ${COMMON_CSS}
  .hc-card { margin-bottom: 16px; }
  h2 { font-size: 18px; font-weight: 500; margin: 0 0 12px; }
  label { display:block; margin: 10px 0 4px; color: var(--secondary-text-color); font-size: 13px; }
  select, input { font: inherit; padding: 6px 8px; border-radius: 6px; border: 1px solid var(--divider-color);
    background: var(--card-background-color); color: var(--primary-text-color); }
  .row { display:flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; }
  .chips button { all: unset; cursor: pointer; padding: 4px 10px; border-radius: 14px; border: 1px solid var(--divider-color); margin: 2px; }
  .chips button.on { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
  button.go { all: unset; cursor: pointer; margin-top: 14px; padding: 8px 18px; border-radius: 8px;
    background: var(--primary-color); color: var(--text-primary-color, #fff); font-weight: 500; }
  button.go[disabled] { opacity: .5; cursor: default; }
  table { width: 100%; border-collapse: collapse; }
  th, td { text-align: left; padding: 6px 4px; border-bottom: 1px solid var(--divider-color); vertical-align: middle; }
  th { font-weight: 500; color: var(--secondary-text-color); font-size: 13px; }
  td input[type=date] { width: 140px; } td input[type=text] { width: 100%; box-sizing: border-box; }
  .msg { margin-top: 10px; } .err { color: var(--error-color, #db4437); }
  code { user-select: all; }
`;

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function period(key) {
  const now = new Date(); const t = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const back = (n) => { const d = new Date(t); d.setDate(d.getDate() - n); return d; };
  if (key === "p30") return [back(29), t];
  if (key === "pm") return [new Date(t.getFullYear(), t.getMonth(), 1), t];
  if (key === "plm") return [new Date(t.getFullYear(), t.getMonth() - 1, 1), new Date(t.getFullYear(), t.getMonth(), 0)];
  if (key === "p365") return [back(364), t];
  return [back(6), t];
}

class Base extends HTMLElement {
  constructor() { super(); this.attachShadow({ mode: "open" }); }
  set hass(h) { const first = !this._hass; this._hass = h; if (first) this._load(); }
  shown() { if (this._hass) this._load(); }
  T() { return pick(TXT, this._hass); }
}

class HcExportView extends Base {
  async _load() {
    if (this._loading) return; this._loading = true;
    try {
      const me = await ws(this._hass, { type: "hc_thermostat/roles/me" });
      this._can = (me.can || []).includes("export");
      this._list = this._can ? (await ws(this._hass, { type: "hc_thermostat/info_list" })).filter((e) => !e.house) : [];
    } catch (e) { this._list = []; this._err = String(e?.message || e); }
    this._loading = false;
    if (!this._p) { this._p = "p7"; [this._s, this._e] = period("p7").map(iso); this._f = "xlsx"; this._h = true; }
    this._render();
  }
  _render() {
    const T = this.T();
    if (!this._can) { this.shadowRoot.innerHTML = `<style>${CSS}</style><div class="hc-card">${esc(this._err || T.noExp)}</div>`; return; }
    const opts = (this._list || []).map((e) => `<option value="${esc(e.entry_id)}" ${e.entry_id === this._id ? "selected" : ""}>${esc(e.title)}</option>`).join("");
    if (!this._id && this._list?.length) this._id = this._list[0].entry_id;
    const cur = (this._list || []).find((e) => e.entry_id === this._id);
    const chips = ["p7", "p30", "pm", "plm", "p365", "pc"].map((k) => `<button data-p="${k}" class="${k === this._p ? "on" : ""}">${esc(T[k])}</button>`).join("");
    this.shadowRoot.innerHTML = `<style>${CSS}</style><div class="hc-card"><h2>${esc(T.exp)}</h2>
      <label>${esc(T.inst)}</label><select id="inst">${opts}</select>
      ${cur && (cur.house_members || []).length ? `<label class="row"><input type="checkbox" id="house" ${this._h ? "checked" : ""}> ${esc(T.house)}</label>` : ""}
      <label>${esc(T.period)}</label><div class="chips">${chips}</div>
      <div class="row" style="margin-top:6px">${esc(T.from)} <input type="date" id="s" value="${esc(this._s)}"> ${esc(T.to)} <input type="date" id="e" value="${esc(this._e)}"></div>
      <label>${esc(T.fmt)}</label><div class="row">
        <label class="row" style="margin:0"><input type="radio" name="f" value="xlsx" ${this._f === "xlsx" ? "checked" : ""}> ${esc(T.xlsx)}</label>
        <label class="row" style="margin:0"><input type="radio" name="f" value="csv" ${this._f === "csv" ? "checked" : ""}> ${esc(T.csv)}</label></div>
      <button class="go" id="go" ${this._busy || !this._id ? "disabled" : ""}>${esc(this._busy ? T.busy : T.go)}</button>
      <div class="msg ${this._msgErr ? "err" : "hc-muted"}">${esc(this._msg || "")}</div>
      <p class="hc-muted">${esc(T.expHelp)}</p></div>`;
    const r = this.shadowRoot;
    r.getElementById("inst")?.addEventListener("change", (ev) => { this._id = ev.target.value; this._render(); });
    r.getElementById("house")?.addEventListener("change", (ev) => { this._h = ev.target.checked; });
    r.querySelectorAll(".chips button").forEach((b) => b.addEventListener("click", () => {
      this._p = b.dataset.p; if (this._p !== "pc") [this._s, this._e] = period(this._p).map(iso); this._render();
    }));
    r.getElementById("s").addEventListener("change", (ev) => { this._s = ev.target.value; this._p = "pc"; this._render(); });
    r.getElementById("e").addEventListener("change", (ev) => { this._e = ev.target.value; this._p = "pc"; this._render(); });
    r.querySelectorAll("input[name=f]").forEach((i) => i.addEventListener("change", () => { this._f = i.value; }));
    r.getElementById("go")?.addEventListener("click", () => this._download());
  }
  async _download() {
    const T = this.T();
    this._busy = true; this._msg = ""; this._msgErr = false; this._render();
    try {
      const q = new URLSearchParams({ entry_id: this._id, start: this._s, end: this._e, format: this._f,
        house: this._h ? "1" : "0", lang: C.isHu(this._hass) ? "hu" : "en" });
      const res = await this._hass.fetchWithAuth(`/api/hc_thermostat/export?${q}`);
      if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
      const blob = await res.blob();
      const cd = res.headers.get("Content-Disposition") || "";
      const m = cd.match(/filename\*=UTF-8''([^;]+)/);
      const name = m ? decodeURIComponent(m[1]) : `hc_export.${this._f === "csv" ? "zip" : "xlsx"}`;
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name;
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 30000);
      this._msg = `${name} (${Math.max(1, Math.round(blob.size / 1024))} kB)`;
    } catch (e) { this._msg = `${T.err}: ${e?.message || e}`; this._msgErr = true; }
    this._busy = false; this._render();
  }
}

class HcAccessView extends Base {
  async _load() {
    try {
      this._me = await ws(this._hass, { type: "hc_thermostat/roles/me" });
      this._data = (this._me.can || []).includes("manage") ? await ws(this._hass, { type: "hc_thermostat/roles/get" }) : null;
    } catch (e) { this._err = String(e?.message || e); }
    this._render();
  }
  _render() {
    const T = this.T(); const me = this._me || {};
    const myRole = me.role ? T.roles[me.role] : T.none;
    let html = `<style>${CSS}</style><div class="hc-card"><h2>${esc(T.acc)}</h2>
      <div>${esc(T.you)}: <b>${esc(myRole)}</b>${me.role && !me.assigned ? ` <span class="hc-muted">${esc(T.byDefault)}</span>` : ""}${me.until ? ` · ${esc(T.until)}: ${esc(me.until.slice(0, 10))}` : ""}</div>
      <p class="hc-muted">${esc(T.help)}</p>`;
    if (this._data) {
      const roleOpts = (sel) => [`<option value="">${esc(T.noRole)}</option>`, ...this._data.roles.map((r) => `<option value="${r}" ${r === sel ? "selected" : ""}>${esc(T.roles[r])}</option>`)].join("");
      html += `<table><tr><th>${esc(T.user)}</th><th>${esc(T.role)}</th><th>${esc(T.until)}</th><th>${esc(T.note)}</th><th></th></tr>` +
        this._data.users.map((u) => `<tr data-id="${esc(u.id)}"><td>${esc(u.name)}<div class="hc-muted" style="font-size:12px">${[u.admin ? T.admin : "", u.active ? "" : T.inactive, u.expired ? T.expired : ""].filter(Boolean).map(esc).join(" · ")}</div></td>
          <td><select class="r">${roleOpts(u.assigned_role || "")}</select>${!u.assigned && u.role ? `<div class="hc-muted" style="font-size:12px">${esc(T.roles[u.role])} ${esc(T.byDefault)}</div>` : ""}</td>
          <td><input type="date" class="u" value="${esc((u.until || "").slice(0, 10))}"></td>
          <td><input type="text" class="n" maxlength="120" value="${esc(u.note || "")}"></td>
          <td><button class="go s" style="margin:0;padding:4px 12px">${esc(T.save)}</button><div class="msg hc-muted" style="margin:2px 0 0;font-size:12px"></div></td></tr>`).join("") + `</table>`;
      html += `<label>${esc(T.svcLink)}</label><code>${esc(location.origin)}/hc-service</code>`;
      if ((this._data.log || []).length) {
        html += `<label>${esc(T.log)}</label><table>${this._data.log.map((l) => `<tr><td class="hc-muted">${esc((l.at || "").slice(0, 16).replace("T", " "))}</td><td>${esc(l.by)}</td><td>${esc(l.user)}</td><td>${esc(l.role ? T.roles[l.role] : T.noRole)}${l.until ? ` · ${esc(l.until)}` : ""}</td></tr>`).join("")}</table>`;
      }
    }
    if (this._err) html += `<div class="msg err">${esc(this._err)}</div>`;
    this.shadowRoot.innerHTML = html + `</div>`;
    this.shadowRoot.querySelectorAll("button.s").forEach((b) => b.addEventListener("click", async () => {
      const tr = b.closest("tr"); const out = tr.querySelector(".msg");
      try {
        await ws(this._hass, { type: "hc_thermostat/roles/set", user_id: tr.dataset.id, role: tr.querySelector(".r").value || null,
          until: tr.querySelector(".u").value || null, note: tr.querySelector(".n").value || null });
        out.textContent = T.saved; out.className = "msg hc-muted";
        setTimeout(() => this._load(), 600);
      } catch (e) { out.textContent = `${T.err}: ${e?.message || e}`; out.className = "msg err"; }
    }));
  }
}

if (!customElements.get("hc-export-view")) customElements.define("hc-export-view", HcExportView);
if (!customElements.get("hc-access-view")) customElements.define("hc-access-view", HcAccessView);
