// hc-energy-view.js — the HC info panel's Energy view: an instance's (and its house's) daily energy against the
// outdoor temperature, one point a day, with the least-squares line through the heating days (energy_curve.py).
// Vanilla custom element, no build step. Usage: el.hass = hass; el.entryId = "…"; el.lang = "hu" | "en".

const T = {
  hu: {
    title: "Energia a kinti hőmérséklet szerint", days: "Időszak", d: "nap", loading: "Betöltés…", none: "Ehhez a példányhoz nincs energiaadat.",
    err: "Nem sikerült betölteni:", perK: "minden 1 °C-kal hidegebb napon", limit: "alatt indul a fűtés (napi átlag)", loss: "hőveszteség-tényező",
    cop0: "COP 0 °C-on", house: "A ház hőigénye", hpHouse: "Leadott hő = a ház hőigénye (fa nélküli napok)", heat: "Leadott hő", el: "Villamos fogyasztás", input: "Felhasznált energia", cop: "COP (napi)",
    kwhd: "kWh/nap", perday: "/nap", fitted: "fűtési nap", wood: "fás nap (a fa hője nincs mérve – nincs az illesztésben)",
    est: "becsült (beállított COP-pal – nincs az illesztésben)", nohe: "nem fűtött nap", model: "ház-modell", line: "illesztett egyenes",
    tbl: "Várható napi érték", out: "Kint", r2: "R²", n: "nap", curve: "átlag 2 °C-os sávonként", avg: "átlag",
    outlier: "Kiugró, kizárva:", now: "most", nowAt: "kint", h: "óra", perday2: "nap",
    miss: { outdoor: "Nincs kinti hőmérő beállítva.", meter: "Nincs fogyasztásmérő (Hőmérők és ablakok → energia) – így nincs energiaadat.",
      heat_meter: "Nincs hőmennyiség-mérés (előremenő, visszatérő, átfolyás) – leadott hő és COP nélkül.",
      electricity: "Nincs villamos fogyasztásmérő vagy teljesítménymérő – villamos fogyasztás és COP nélkül.", role: "Ennek a szerepnek nincs saját energiája – nézd a hőtermelőt vagy a helyiséget.",
      external: "Ezt a helyiséget a központi rendszer fűti – az energiát a hőtermelőnél (pl. a hőszivattyúnál) nézd." },
    unmeasured: "Mérés nélkül (a ház igénye ennyivel több lehet):", members: "Összeadva:", estNote: "A leadott hő itt a villamos fogyasztás × COP {cop} – becslés.",
    houseEst: "A ház hőigényének kb. {p}%-a becsült ({who}) – a hőveszteség-tényező ezért csak a mért hőből számolt.", houseEstLow: "A ház hőigényének kb. {p}%-a becsült ({who}).",
    meterNote: "A mérő a melegvizet is számolhatja – akkor a fűtési igény ennyivel kisebb.",
  },
  en: {
    title: "Energy by outdoor temperature", days: "Period", d: "days", loading: "Loading…", none: "This instance has no energy data.",
    err: "Could not load:", perK: "for every 1 °C colder day", limit: "heating starts below (daily mean)", loss: "heat loss factor",
    cop0: "COP at 0 °C", house: "The house's heat demand", hpHouse: "Heat given off = the house's demand (days without wood)", heat: "Heat given off", el: "Electricity", input: "Energy used", cop: "COP (daily)",
    kwhd: "kWh/day", perday: "/day", fitted: "heating day", wood: "wood day (the wood's heat is not measured – not fitted)",
    est: "estimated (typed COP – not fitted)", nohe: "no heating", model: "house model", line: "fitted line",
    tbl: "Expected daily value", out: "Outdoor", r2: "R²", n: "days", curve: "mean per 2 °C band", avg: "mean",
    outlier: "Outlier, left out:", now: "now", nowAt: "outdoor", h: "h", perday2: "day",
    miss: { outdoor: "No outdoor thermometer set.", meter: "No energy meter (Thermometers and windows → energy) – so no energy data.",
      heat_meter: "No heat metering (flow, return, water flow) – no heat or COP.", electricity: "No electricity meter or power reading – no electricity or COP.",
      role: "This role has no energy of its own – see the heat source or the room.",
      external: "The central system heats this room – see the energy at the heat source (e.g. the heat pump)." },
    unmeasured: "Not measured (the house needs this much more):", members: "Added up:", estNote: "The heat here is the electricity × COP {cop} – an estimate.",
    houseEst: "About {p}% of the house's heat is estimated ({who}) – so the loss factor is from the measured heat only.", houseEstLow: "About {p}% of the house's heat is estimated ({who}).",
    meterNote: "The meter may count hot water too – the heating need is then that much less.",
  },
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

class HcEnergyView extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `<style>${CSS}</style><div class="ev"></div>`;
    this._root = this.shadowRoot.querySelector(".ev");
    this._days = +(localStorage.getItem("hc-energy:days") || 180) || 180;
    this._cache = {};
    this._root.addEventListener("change", (e) => {
      if (e.target?.dataset?.days == null) return;
      this._days = +e.target.value; try { localStorage.setItem("hc-energy:days", String(this._days)); } catch (er) { /* private */ }
      this._load(true);
    });
  }
  connectedCallback() {
    if (!this._ro && "ResizeObserver" in window) {
      this._ro = new ResizeObserver(() => this._refit());
      this._ro.observe(this);
    }
    this._load();
    requestAnimationFrame(() => this._refit());  // drawn while detached or not yet laid out: draw again at its width
  }
  _refit() {
    const w = this._root.clientWidth;
    if (w > 0 && this._d && Math.abs(w - (this._drawnW || 0)) > 4) this._draw();
  }
  disconnectedCallback() { this._ro?.disconnect(); this._ro = null; }
  set hass(h) {
    this._hass = h; this._load();
    // 0.113.4: the red line of the outdoor temperature now follows the reading (a redraw only on a real change)
    const n = this._nowT();
    if (!this._d || this._d.error || this._nowDrawn === undefined) return;  // nothing drawn with the data yet
    const o = this._nowDrawn;
    if ((n == null) !== (o == null) || (n != null && Math.abs(n - o) >= 0.3)) this._draw();
  }
  _nowT() {
    const id = this._d?.entities?.outdoor, st = id && this._hass?.states?.[id], v = st ? parseFloat(st.state) : NaN;
    return isFinite(v) ? v : null;
  }
  set entryId(id) { if (id !== this._id) { this._id = id; this._load(); } }
  get entryId() { return this._id; }
  set lang(l) { this._lang = l === "hu" ? "hu" : "en"; this._draw(); }
  get t() { return T[this._lang || "en"]; }

  async _load(force) {
    if (!this._hass || !this._id || !this.isConnected) return;
    const key = `${this._id}|${this._days}`, c = this._cache[key];
    if (!force && c && (c.busy || Date.now() - c.at < 600e3)) {
      if (this._d !== c.data || !this._root.firstChild) { this._d = c.data; this._draw(); }  // a hass update redraws nothing
      return;
    }
    this._cache[key] = { ...(c || {}), busy: true, at: c?.at || 0 };
    if (!c?.data) { this._d = null; this._draw(); }
    try {
      const data = await this._hass.callWS({ type: "hc_thermostat/energy_curve", entry_id: this._id, days: this._days });
      this._cache[key] = { data, at: Date.now(), busy: false };
      if (key === `${this._id}|${this._days}`) { this._d = data; this._err = null; }
    } catch (e) {
      this._cache[key] = { at: Date.now() - 540e3, busy: false };
      this._err = e?.message || String(e);
    }
    this._draw();
  }

  _draw() {
    const t = this.t, d = this._d, L = this._lang === "hu" ? "hu-HU" : "en-GB";
    const f = (v, n = 1) => (v == null || !isFinite(v) ? "–" : Number(v).toLocaleString(L, { minimumFractionDigits: n, maximumFractionDigits: n }));
    const sel = `<label class="days">${esc(t.days)} <select data-days>${[90, 180, 365, 730].map((n) => `<option value="${n}" ${n === this._days ? "selected" : ""}>${n} ${esc(t.d)}</option>`).join("")}</select></label>`;
    const head = `<div class="hd"><h3>${esc(t.title)}</h3>${sel}</div>`;
    if (this._err && !d) { this._root.innerHTML = `${head}<p class="msg err">${esc(t.err)} ${esc(this._err)}</p>`; return; }
    if (!d) { this._root.innerHTML = `${head}<p class="msg">${esc(t.loading)}</p>`; return; }
    if (d.error) { this._root.innerHTML = `${head}<p class="msg err">${esc(t.err)} ${esc(d.error)}</p>`; return; }
    this._drawnW = this._root.clientWidth;  // 0 while not laid out: _refit draws again
    const now = this._nowDrawn = this._nowT();  // 0.113.4: the outdoor temperature now – a thin red line
    const m = d.measures || {}, s = d.summary || {}, W = Math.max(280, this._root.clientWidth || 600);
    const unit = d.input_unit || "";
    // the charts: the house first, then the heat, the electricity, the used energy (its own unit), the COP
    const charts = [];
    if (d.house && (d.house.points?.length || d.house.other?.length)) charts.push(["house", t.house, d.house, t.kwhd, d.house.model]);
    if (m.heat_kwh && (m.heat_kwh.points.length || m.heat_kwh.other.length)) charts.push(["heat", d.hp_house ? t.hpHouse : t.heat, m.heat_kwh, t.kwhd, d.house ? null : d.model]);
    if (m.el_kwh && (m.el_kwh.points.length || m.el_kwh.other.length)) charts.push(["el", t.el, m.el_kwh, t.kwhd, null]);
    if (m.input && (m.input.points.length || m.input.other.length)) charts.push(["input", t.input, m.input, `${unit}${t.perday}`, null]);
    if (m.cop && (m.cop.points.length || m.cop.other.length)) charts.push(["cop", t.cop, m.cop, "", null]);
    // the headline numbers
    // the headline: the house's line while it is mostly measured, else this instance's own measured heat
    const houseOk = s.house && (d.house?.est_share || 0) <= 0.25;
    const base = (houseOk ? s.house : null) || (d.estimated ? null : s.heat) || s.input || s.el || s.house;
    const baseUnit = base === s.input ? unit : "kWh";
    const tiles = [];
    if (base) {
      const what = base === s.house ? t.house : base === s.heat ? (d.hp_house ? t.house : t.heat) : base === s.input ? t.input : t.el;
      tiles.push(`<div><b>+${f(base.per_k, baseUnit === "kWh" ? 1 : 2)} ${esc(baseUnit)}</b><span>${esc(what)}: ${esc(t.perK)}</span></div>`);
      if (base.zero_at != null) tiles.push(`<div><b>${f(base.zero_at, 0)} °C</b><span>${esc(t.limit)}</span></div>`);
    }
    if (s.loss_w_k != null) tiles.push(`<div><b>${f(s.loss_w_k, 0)} W/K</b><span>${esc(t.loss)}</span></div>`);
    const copFit = m.cop?.fit;
    if (copFit) tiles.push(`<div><b>${f(copFit.a, 2)}</b><span>${esc(t.cop0)}</span></div>`);
    // the table: every fitted measure at +10 / 0 / −5 / −10 °C
    const cols = charts.filter(([, , se]) => se.table?.length);
    const temps = (cols[0]?.[2].table || []).map((r) => r.t);
    const tbl = cols.length ? `<div class="tw"><table><thead><tr><th>${esc(t.out)}</th>${cols.map(([, name, , u]) => `<th>${esc(name)}${u ? ` (${esc(u)})` : ""}</th>`).join("")}</tr></thead><tbody>
      ${temps.map((tt, i) => `<tr><td>${tt > 0 ? "+" : ""}${tt} °C</td>${cols.map(([k, , se]) => `<td>${f(se.table[i]?.v, k === "cop" ? 2 : 1)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : "";
    const notes = [];
    (d.missing || []).forEach((k) => { if (t.miss[k]) notes.push(t.miss[k]); });
    if (d.house?.members?.length > 1) notes.push(`${t.members} ${d.house.members.join(", ")}`);
    if (d.house?.unmeasured?.length) notes.push(`${t.unmeasured} ${d.house.unmeasured.join(", ")}`);
    if (d.estimated) notes.push(t.estNote.replace("{cop}", f(d.cop_used, 1)));
    const es = d.house?.est_share || 0;
    if (es > 0.02) {
      const who = (d.house.estimated_members || []).map((m) => `${m.title}: COP ${f(m.cop, 1)}`).join(", ");
      notes.push((es > 0.25 ? t.houseEst : t.houseEstLow).replace("{p}", f(es * 100, 0)).replace("{who}", who));
    }
    if (d.input_unit && /m³|m3/.test(d.input_unit)) notes.push(t.meterNote);
    const body = charts.length ? charts.map(([k, name, se, u, model]) => this._chart(k, name, se, u, model, W, f, now)).join("") : `<p class="msg">${esc(t.none)}</p>`;
    this._root.innerHTML = `${head}${tiles.length ? `<div class="tiles">${tiles.join("")}</div>` : ""}${body}${tbl ? `<h4>${esc(t.tbl)}</h4>${tbl}` : ""}
      ${notes.length ? `<ul class="notes">${notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}
      <div class="foot">${esc(d.start || "")} – ${esc(d.end || "")}</div>`;
  }

  _chart(key, name, se, unit, model, W, f, now) {
    // 0.113.1: the days averaged in 2 °C bands – a curve instead of a point a day; the fitted line stays (the numbers)
    const t = this.t, fit = se.fit, B = se.bins || [], BO = se.bins_other || {};
    const curves = [["p", B], ...["wood", "estimated"].filter((k) => BO[k]?.length).map((k) => [k, BO[k]])];
    const allB = curves.flatMap(([, b]) => b);
    const cw = Math.min(W, 720), H = Math.round(Math.max(210, Math.min(300, cw * 0.55))), m = { t: 16, r: 12, b: 28, l: 40 };
    const xs = allB.map((b) => b.t);
    // warm days (summer hot water, an air conditioner cooling) do not stretch the axis: up to 25 °C
    let x0 = Math.floor(Math.min(...xs, 0, now ?? 0) / 5) * 5, x1 = Math.min(25, Math.ceil(Math.max(...B.map((b) => b.t), 15) / 5) * 5);
    if (fit?.zero_at != null && key !== "cop") x1 = Math.max(x1, Math.min(25, Math.ceil(fit.zero_at / 5) * 5));
    if (now != null) x1 = Math.max(x1, Math.min(25, Math.ceil(now / 5) * 5));
    if (x1 <= x0) x1 = x0 + 5;
    const inX = (p) => p.t >= x0 && p.t <= x1;
    const mv = (model || []).filter(inX).map((p) => p.v);
    const ymax = Math.max(...allB.filter(inX).map((b) => b.v), ...mv, fit ? fit.a + fit.b * x0 : 0, 0.1);
    const step = niceStep(ymax / 5), y1 = Math.ceil(ymax / step) * step;
    const X = (v) => m.l + (v - x0) / (x1 - x0) * (cw - m.l - m.r), Y = (v) => H - m.b - Math.min(v, y1) / y1 * (H - m.t - m.b);
    const g = [];
    for (let v = 0; v <= y1 + 1e-9; v += step) g.push(`<line x1="${m.l}" x2="${cw - m.r}" y1="${Y(v)}" y2="${Y(v)}" class="grid"/><text x="${m.l - 5}" y="${Y(v) + 4}" text-anchor="end">${f(v, step < 1 ? 1 : 0)}</text>`);
    for (let v = x0; v <= x1; v += 5) g.push(`<text x="${X(v)}" y="${H - m.b + 16}" text-anchor="middle">${v}°</text>`);
    if (model?.length) {
      const pts = model.filter(inX);
      if (pts.length > 1) g.push(`<polyline points="${pts.map((p) => `${X(p.t).toFixed(1)},${Y(p.v).toFixed(1)}`).join(" ")}" class="model"/>`);
    }
    if (fit) {
      const e = key === "cop" || fit.zero_at == null ? x1 : Math.min(x1, fit.zero_at);
      const ya = fit.a + fit.b * x0, yb = fit.a + fit.b * e;
      g.push(`<line x1="${X(x0)}" y1="${Y(Math.max(0, ya))}" x2="${X(e)}" y2="${Y(Math.max(0, yb))}" class="fit"/>`);
    }
    // the legend names the energy now: the fitted line's daily value at the outdoor temperature now, per hour (÷ 24)
    const nowIn = now != null && now >= x0 && now <= x1;
    let nowTxt = `${t.now} ${t.nowAt}: ${f(now, 1)} °C`, nowTip = nowTxt;
    if (nowIn && fit) {
      const vd = key === "cop" || fit.zero_at == null || now < fit.zero_at ? Math.max(0, fit.a + fit.b * now) : 0;
      const u0 = unit.replace(/\/.*$/, "");
      if (key === "cop") nowTxt = `${t.now}: COP ${f(vd, 2)}`;
      else nowTxt = `${t.now}: ${f(vd / 24, 2)} ${u0}/${t.h}`;
      nowTip = key === "cop" ? `${nowTxt} (${t.nowAt} ${f(now, 1)} °C)`
        : `${nowTxt} = ${f(vd, 1)} ${u0}/${t.perday2} ÷ 24 (${t.nowAt} ${f(now, 1)} °C)`;
    }
    if (nowIn) g.push(`<line x1="${X(now).toFixed(1)}" x2="${X(now).toFixed(1)}" y1="${m.t}" y2="${H - m.b}" class="now"><title>${esc(nowTip)}</title></line>`);
    const dig = key === "cop" ? 2 : 1;
    const tip = (b) => `${f(b.lo, 0)}…${f(b.hi, 0)} °C · ${b.n} ${t.n} · ${t.avg} ${f(b.v, dig)}${unit ? ` ${unit}` : ""}${b.n > 1 ? ` (${f(b.min, dig)}–${f(b.max, dig)})` : ""}`;
    for (const [cls, bs] of curves) {
      const pts = bs.filter(inX);
      if (pts.length > 1) g.push(`<polyline points="${pts.map((b) => `${X(b.t).toFixed(1)},${Y(b.v).toFixed(1)}`).join(" ")}" class="cv ${cls}"/>`);
      pts.forEach((b) => g.push(`<circle cx="${X(b.t).toFixed(1)}" cy="${Y(b.v).toFixed(1)}" r="${Math.min(7, 2.5 + Math.sqrt(b.n) * 1.2).toFixed(1)}" class="bp ${cls}${b.n < 2 ? " thin" : ""}"><title>${esc(tip(b))}</title></circle>`));
    }
    const nOf = (k) => se.other.filter((p) => p.why === k).length;
    const outl = se.other.filter((p) => p.why === "outlier");
    const legend = [B.length ? `<span><i class="sw p"></i>${esc(t.curve)} (${se.points.length} ${esc(t.n)})</span>` : "",
      fit ? `<span><i class="ln fit"></i>${esc(t.line)}${fit.r2 != null ? `, ${t.r2} ${f(fit.r2, 2)}` : ""}</span>` : "",
      model?.length ? `<span><i class="ln model"></i>${esc(t.model)}</span>` : "",
      BO.wood?.length ? `<span><i class="sw o wood"></i>${esc(t.wood)} (${nOf("wood")})</span>` : "",
      BO.estimated?.length ? `<span><i class="sw o estimated"></i>${esc(t.est)} (${nOf("estimated")})</span>` : "",
      nowIn ? `<span title="${esc(nowTip)}"><i class="ln now"></i>${esc(nowTxt)}</span>` : ""].filter(Boolean).join("");
    const outTxt = outl.length ? `<div class="outl">${esc(t.outlier)} ${outl.map((p) => `${p.day.slice(5).replace("-", ".")}. (${f(p.t, 1)} °C, ${f(p.v, dig)}${unit ? ` ${unit.replace(/\/.*$/, "")}` : ""})`).join(", ")}</div>` : "";
    return `<section class="ch"><h4>${esc(name)}${unit ? ` <small>${esc(unit)}</small>` : ""}${fit && key !== "cop" ? ` <small>· ${f(-fit.b, 2)} ${esc(unit.replace(/\/.*$/, "") || "")}/°C</small>` : ""}</h4>
      <svg viewBox="0 0 ${cw} ${H}" role="img" aria-label="${esc(name)}">${g.join("")}</svg><div class="lg">${legend}</div>${outTxt}</section>`;
  }
}

function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1e-6)))), r = raw / p;
  return (r <= 1 ? 1 : r <= 2 ? 2 : r <= 5 ? 5 : 10) * p;
}

const CSS = `
:host { display:block; }
.ev { padding:4px 2px 10px; color:var(--primary-text-color); }
.hd { display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap; }
h3 { margin:4px 0; font-size:18px; font-weight:500; }
h4 { margin:14px 0 4px; font-size:14px; font-weight:500; } h4 small { color:var(--secondary-text-color); font-weight:400; }
.days { font-size:13px; color:var(--secondary-text-color); }
.days select { margin-left:4px; background:var(--card-background-color, transparent); color:var(--primary-text-color); border:1px solid var(--divider-color); border-radius:6px; padding:3px 6px; }
.msg { color:var(--secondary-text-color); } .msg.err { color:var(--error-color); }
.tiles { display:grid; grid-template-columns:repeat(auto-fit, minmax(140px, 1fr)); gap:8px; margin:8px 0 4px; }
.tiles div { background:var(--secondary-background-color, rgba(127,127,127,.08)); border-radius:10px; padding:8px 10px; display:flex; flex-direction:column; gap:2px; }
.tiles b { font-size:19px; font-weight:600; font-variant-numeric:tabular-nums; white-space:nowrap; }
.tiles span { font-size:12px; line-height:1.25; color:var(--secondary-text-color); }
.ch { max-width:720px; }
svg { display:block; width:100%; height:auto; }
svg text { fill:var(--secondary-text-color); font-size:11px; }
.grid { stroke:var(--divider-color, rgba(127,127,127,.25)); }
.fit { stroke:var(--accent-color, #ff9800); stroke-width:2; stroke-dasharray:6 4; }
.model { fill:none; stroke:var(--secondary-text-color); stroke-width:1.5; stroke-dasharray:2 3; }
.p { fill:var(--primary-color, #03a9f4); fill-opacity:.8; }
.cv { fill:none; stroke-width:2.5; stroke-linejoin:round; stroke-linecap:round; } .cv.p { stroke:var(--primary-color, #03a9f4); }
.cv.wood { stroke:#8d6e63; stroke-dasharray:5 3; } .cv.estimated { stroke:#ab47bc; stroke-dasharray:5 3; }
.bp { stroke:var(--card-background-color, #fff); stroke-width:1.5; } .bp.p { fill:var(--primary-color, #03a9f4); }
.bp.wood { fill:#8d6e63; } .bp.estimated { fill:#ab47bc; } .bp.thin { fill-opacity:.45; }
.outl { font-size:12px; color:var(--warning-color, #ff9800); margin-top:2px; }
.o { fill:var(--secondary-text-color); fill-opacity:.35; } .o.wood { fill:#8d6e63; fill-opacity:.8; } .o.estimated { fill:#ab47bc; fill-opacity:.6; }
.lg { display:flex; flex-wrap:wrap; gap:4px 14px; font-size:12px; color:var(--secondary-text-color); margin-top:2px; }
.sw { display:inline-block; width:9px; height:9px; border-radius:50%; margin-right:5px; vertical-align:middle; }
.sw.p { background:var(--primary-color, #03a9f4); } .sw.o { background:var(--secondary-text-color); opacity:.5; } .sw.o.wood { background:#8d6e63; opacity:1; } .sw.o.estimated { background:#ab47bc; opacity:.8; }
.ln { display:inline-block; width:18px; height:0; border-top:2px dashed var(--accent-color, #ff9800); margin-right:5px; vertical-align:middle; }
.ln.model { border-top:2px dotted var(--secondary-text-color); }
.now { stroke:var(--error-color, #db4437); stroke-width:1.2; } .ln.now { border-top:1.5px solid var(--error-color, #db4437); }
.tw { overflow-x:auto; max-width:720px; }
table { border-collapse:collapse; width:100%; font-size:13px; font-variant-numeric:tabular-nums; }
th, td { padding:4px 8px; text-align:right; border-bottom:1px solid var(--divider-color, rgba(127,127,127,.2)); white-space:nowrap; }
th:first-child, td:first-child { text-align:left; }
th { font-weight:500; color:var(--secondary-text-color); font-size:12px; }
.notes { margin:10px 0 0; padding-left:18px; font-size:12px; color:var(--secondary-text-color); line-height:1.4; }
.foot { font-size:11px; color:var(--secondary-text-color); margin-top:6px; }
`;

if (typeof customElements !== "undefined" && !customElements.get("hc-energy-view")) customElements.define("hc-energy-view", HcEnergyView);
export { HcEnergyView };
