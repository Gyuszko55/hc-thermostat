// hc-system-view.js — 0.103.0 (M1): the "System" view – the system model (core/system.py): per house its heat sources →
// circuits / zones → rooms → heat emitters, and the notes on what looks incomplete. Mounted by hc-wizard-panel.js into
// a div of its own shadow root (the panel's styles) and by the HC panel's System tab (hc-views.js).
// 0.109.0 (M6b): an edit mode – a pencil on what can change (a heat source's kind, a circuit's emitters, who feeds a zone,
// a tank, a room heated / its heating types on the home plan); the edits gather in a list, the preview shows old → new
// per instance, what blocks it and the drawing after the save, and only then saves (core/system_edit.py, system_ha.py).
// An instance not in shadow mode is locked (decision A).
// 0.110.0 (M6c): in edit mode each house offers to add what the drawing misses (a drawn boiler / heat pump / AC, a heated
// room nobody controls, a circuit without a source) and any other heat source – the setup wizard opens, filled in.

const { esc } = await import(new URL(`./hc-common.js${new URL(import.meta.url).search}`, import.meta.url).href);  // 0.106.0: shared (hc-common.js)
export const VIEW_TXT = {
  hu: {
    tile: "Rendszer", tile_hint: "A ház fűtésének felépítése: hőtermelők, körök, helyiségek, hőleadók – megtekintés és szerkesztés.",
    add_title: "Új példány a rajzból", add_hint: "A HC varázslója nyílik meg a rajzból kitöltve (hőforrás, rendszer, név, ház, a helyiség hőmérője); a kimenetet ott választod ki, és árnyék módban indul.",
    offer_plan: "A terven van {what}, de nincs hozzá HC.", offer_room: "{room}: fűtött, de egyik HC sem vezérli.", offer_feed: "{circuit}: nincs hőforrása.",
    nk: { boiler: "Kazán", hp: "Hőszivattyú", ac: "Klíma", heater: "Elektromos fűtő", zone: "Zóna a pufferes rendszerben", feed: "Hőforrás kiválasztása" },
    nk_what: { boiler: "kazán", hp: "hőszivattyú", ac: "klíma" }, new_any: "Más hőtermelő", pick_kind: "Fajta", pick_room: "Helyiség", no_room: "(a ház referencia-helyisége)", go: "Tovább a varázslóba",
    edit: "Szerkesztés", edit_done: "Szerkesztés vége", edit_hint: "A ceruzás elemek módosíthatók (a lakatos élesen fut). A változtatások előbb egy listába kerülnek; mentés csak az előnézet után. Élesen futó példány itt nem módosítható.",
    locked: "Élesen fut – előbb állítsd árnyék módba, utána módosítható itt.", locked_lite: "HC Lite – a beállítása a Shellyn van.",
    f_source: "Hőtermelő fajtája", f_system: "Hőleadó-rendszer", f_ckind: "A keverőkör hőleadója", f_tank: "Tartály", f_feed: "Honnan kap hőt",
    f_heated: "Fűtött helyiség (otthon-terv)", f_types: "Hőleadók az otthon-terven", add: "Listára", cancel: "Mégse",
    pending: "Függő módosítások", preview: "Előnézet", discard: "Elvet", save: "Mentés", back_edit: "Vissza a szerkesztéshez",
    pv_title: "Előnézet", pv_settings: "Beállítások", pv_plan: "Otthon-terv", pv_blocks: "Nem menthető", pv_warns: "Nézd meg",
    pv_after: "A rajz mentés után", pv_none: "Nincs változás.", saved: "Elmentve – az érintett példányok újratöltődnek.",
    busy: "Most fűt vagy utómelegszik: {who} – próbáld pár perc múlva.", changed: "A beállítás közben változott – nézd meg újra az előnézetet.",
    keys: { heat_source: "hőtermelő", system: "hőleadó-rendszer", circuit_kind: "keverőkör hőleadója", zone_entities: "zónák", circuit_buffer: "tartály", hp_buffer: "tartály" },
    yes: "igen", no: "nem", none_sel: "(egyik sem)",
    systems: { radiator_single: "Radiátoros, egy zóna", radiator_trv: "Radiátoros, szelepfejekkel", radiator_zones: "Radiátoros, zónák",
      floor_single: "Padlófűtés, egy zóna", floor_zones: "Padlófűtés, zónák", mixed_no_circuit: "Vegyes, keverőkör nélkül",
      mixed_rtl: "Vegyes, RTL-szeleppel", mixed_mixing: "Vegyes, keverőkörrel", room_unit: "Helyiség saját egységgel", fan_coil: "Fan-coil" },

    title: "Rendszer", hint: "A HC a mai beállításokból és az otthon-tervből rakja össze. A rajz maga nem befolyásolja a fűtés döntéseit; a Szerkesztés gombbal a beállítások módosíthatók innen (előnézettel).",
    back: "Vissza", loading: "Betöltés…", failed: "Nem sikerült betölteni:", none: "Nincs HC-példány.",
    sources: "Hőtermelők", circuits: "Körök és zónák", rooms: "Helyiségek", notes: "Megjegyzések", no_notes: "Nincs megjegyzés – a leírás teljesnek látszik.",
    instances: "Példányok", live: "élő", shadow: "árnyék", by: "vezérli", charges: "tölti", in_room: "a helyiségben", drawn: "csak az otthon-terven", signal: "a HC csak a jelét figyeli",
    from: "hő innen", on: "ezen a körön", no_source: "nincs hőforrása", unheated: "nem fűtött", leading: "referencia", measured: "csak mér", zone_of: "külön zóna",
    m2: "m²", emitters: "hőleadó", not_controlled: "nem vezérelt", plan: "otthon-terv", no_plan: "nincs otthon-terv",
    kinds: { onoff_boiler: "Be-ki kazán", modulating_boiler: "Moduláló kazán", heat_pump: "Hőszivattyú", electric_boiler: "Elektromos kazán",
      air_conditioner: "Klíma", electric_heater: "Elektromos fűtő", storage_heater: "Hőtárolós kályha", district_heating: "Távhő",
      pellet_boiler: "Pelletkazán", external_heat: "Külső hőforrás", buffer_tank: "Puffertartály", wood_boiler: "Fatüzelésű kazán" },
    ckinds: { direct: "Saját kör", zone: "Zóna", mixing: "Keverőkör" },
    ekinds: { radiator: "radiátor", floor: "padló", wall: "fal", fan_coil: "fan-coil", air_conditioner: "klíma beltéri", electric: "elektromos",
      storage_heater: "hőtárolós", uncontrolled: "kályha / kandalló", other: "egyéb" },
    roles: { standalone: "önálló", zone: "zóna", central: "központi", buffer: "puffer", circuit: "keverőkör", hp_coord: "hőszivattyú", lite: "Lite" },
  },
  en: {
    tile: "System", tile_hint: "How the house's heating is built: heat sources, circuits, rooms, emitters – view and edit.",
    add_title: "A new instance from the drawing", add_hint: "HC's setup wizard opens, filled from the drawing (heat source, system, name, house, the room's thermometer); pick the output there – it starts in shadow mode.",
    offer_plan: "The plan shows a {what} that no HC drives.", offer_room: "{room}: heated, but no HC controls it.", offer_feed: "{circuit}: no heat source.",
    nk: { boiler: "Boiler", hp: "Heat pump", ac: "Air conditioner", heater: "Electric heater", zone: "Zone in the buffer system", feed: "Choose its heat source" },
    nk_what: { boiler: "boiler", hp: "heat pump", ac: "air conditioner" }, new_any: "Another heat source", pick_kind: "Kind", pick_room: "Room", no_room: "(the house's reference room)", go: "On to the wizard",
    edit: "Edit", edit_done: "Done editing", edit_hint: "Items with a pencil can be changed (a padlock: running live). The changes gather in a list first; they are saved only after the preview. An instance running live is not changed here.",
    locked: "Running live – switch it to shadow mode first, then it can be changed here.", locked_lite: "HC Lite – its settings live on the Shelly.",
    f_source: "Heat source kind", f_system: "Emitter system", f_ckind: "The mixing circuit's emitters", f_tank: "Tank", f_feed: "Where its heat comes from",
    f_heated: "Heated room (home plan)", f_types: "Emitters on the home plan", add: "Add to list", cancel: "Cancel",
    pending: "Pending changes", preview: "Preview", discard: "Discard", save: "Save", back_edit: "Back to editing",
    pv_title: "Preview", pv_settings: "Settings", pv_plan: "Home plan", pv_blocks: "Cannot be saved", pv_warns: "Look at",
    pv_after: "The drawing after the save", pv_none: "No change.", saved: "Saved – the instances changed reload.",
    busy: "Heating or after-heating now: {who} – try again in a few minutes.", changed: "The settings changed meanwhile – look at the preview again.",
    keys: { heat_source: "heat source", system: "emitter system", circuit_kind: "mixing circuit's emitters", zone_entities: "zones", circuit_buffer: "tank", hp_buffer: "tank" },
    yes: "yes", no: "no", none_sel: "(none)",
    systems: { radiator_single: "Radiators, one zone", radiator_trv: "Radiators with TRV heads", radiator_zones: "Radiators, zones",
      floor_single: "Floor heating, one zone", floor_zones: "Floor heating, zones", mixed_no_circuit: "Mixed, no circuit",
      mixed_rtl: "Mixed, RTL valve", mixed_mixing: "Mixed, mixing loop", room_unit: "Room unit", fan_coil: "Fan coil" },

    title: "System", hint: "HC puts it together from today's settings and the home plan. The drawing itself does not change how the heating decides; with Edit the settings can be changed from here (with a preview).",
    back: "Back", loading: "Loading…", failed: "Could not load:", none: "No HC instance.",
    sources: "Heat sources", circuits: "Circuits and zones", rooms: "Rooms", notes: "Notes", no_notes: "No notes – the description looks complete.",
    instances: "Instances", live: "live", shadow: "shadow", by: "driven by", charges: "charges", in_room: "in the room", drawn: "only on the home plan", signal: "HC only watches its signal",
    from: "heat from", on: "on", no_source: "no heat source", unheated: "unheated", leading: "reference", measured: "measured only", zone_of: "separate zone",
    m2: "m²", emitters: "emitters", not_controlled: "not controlled", plan: "home plan", no_plan: "no home plan",
    kinds: { onoff_boiler: "On/off boiler", modulating_boiler: "Modulating boiler", heat_pump: "Heat pump", electric_boiler: "Electric boiler",
      air_conditioner: "Air conditioner", electric_heater: "Electric heater", storage_heater: "Storage heater", district_heating: "District heating",
      pellet_boiler: "Pellet boiler", external_heat: "External heat source", buffer_tank: "Buffer tank", wood_boiler: "Wood boiler" },
    ckinds: { direct: "Own circuit", zone: "Zone", mixing: "Mixing circuit" },
    ekinds: { radiator: "radiator", floor: "floor", wall: "wall", fan_coil: "fan coil", air_conditioner: "AC indoor", electric: "electric",
      storage_heater: "storage", uncontrolled: "stove / fireplace", other: "other" },
    roles: { standalone: "standalone", zone: "zone", central: "central", buffer: "tank", circuit: "mixing circuit", hp_coord: "heat pump", lite: "Lite" },
  },
};

export const VIEW_CSS = `
  .sv-house { display:grid; gap:12px; }
  .sv-cols { display:grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap:12px; }
  .sv-col { min-width:0; }
  .sv-col h2 { font-size:15px; margin:0 0 6px; font-weight:600; }
  .sv-item { border:1px solid var(--divider-color); border-radius:8px; padding:8px 10px; margin-bottom:8px; background: var(--card-background-color); }
  .sv-item b { display:block; }
  .sv-item small { color: var(--secondary-text-color); display:block; }
  .sv-tag { display:inline-block; font-size:11px; padding:1px 6px; border-radius:8px; background: var(--secondary-background-color); margin:2px 4px 0 0; }
  .sv-note { padding:6px 10px; border-radius:6px; margin-bottom:6px; background: var(--secondary-background-color); }
  .sv-note.warn { border-left:3px solid var(--warning-color, #ff9800); }
  .sv-note.info { border-left:3px solid var(--info-color, #039be5); }
  .sv-note.err { border-left:3px solid var(--error-color, #db4437); }
  .sv-ed { all:unset; cursor:pointer; float:right; padding:0 4px; border-radius:4px; color: var(--primary-color); }
  .sv-ed:focus-visible { outline:2px solid var(--primary-color); }
  .sv-lock { float:right; font-size:12px; color: var(--secondary-text-color); }
  .sv-form { margin-top:8px; padding-top:8px; border-top:1px dashed var(--divider-color); display:grid; gap:6px; }
  .sv-form label { display:flex; gap:6px; align-items:center; flex-wrap:wrap; }
  .sv-form select { max-width:100%; font:inherit; padding:4px; }
  .sv-row { display:flex; gap:8px; flex-wrap:wrap; }
  .sv-btn { font:inherit; padding:6px 12px; border-radius:8px; border:1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color); cursor:pointer; }
  .sv-btn.pri { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: var(--primary-color); }
  .sv-btn[disabled] { opacity:.5; cursor:default; }
  .sv-bar { position:sticky; bottom:0; z-index:3; margin-top:12px; padding:10px 12px; border-radius:12px; background: var(--card-background-color); border:1px solid var(--primary-color); display:grid; gap:6px; }
  .sv-bar ul, .sv-pv ul { margin:0; padding-left:18px; }
  .sv-pv { display:grid; gap:10px; margin-bottom:12px; }
  .sv-pv h3 { font-size:14px; margin:0 0 4px; }
  .sv-ch { padding:6px 0; border-bottom:1px solid var(--divider-color); }
  .sv-ch .old { color: var(--secondary-text-color); text-decoration: line-through; }
  .sv-ch .new { font-weight:600; }
  .sv-ed ha-icon, .sv-lock ha-icon { --mdc-icon-size:18px; }
  .sv-pend { outline:2px dashed var(--primary-color); outline-offset:2px; }
`;

export class SystemView {
  constructor(panel) { this.p = panel; this.data = null; this.error = null; this.editing = false; this.edits = []; this.open = null; this.pv = null; this.msg = null; this.busy = false; }
  get L() { return String(this.p._lang || "").startsWith("hu") ? "hu" : "en"; }
  get T() { return VIEW_TXT[this.L]; }

  async load() {
    try { this.data = await this.p._hass.callWS({ type: "hc_thermostat/system/get" }); this.error = null; }
    catch (e) { this.error = (e && e.message) || String(e); }
    this.p._render();
  }

  html() {
    const T = this.T;
    const btn = this.data && !this.pv ? `<button class="sv-btn" data-act="toggle">${esc(this.editing ? T.edit_done : T.edit)}</button>` : "";
    const head = `<div class="crumb"><a id="sv_back">${esc(T.back)}</a></div><h1>${esc(T.title)}</h1><p class="hint">${esc(this.editing ? T.edit_hint : T.hint)}</p>
      <div class="sv-row">${btn}</div>${this.msg ? `<div class="sv-note ${esc(this.msg.level)}">${esc(this.msg.text)}</div>` : ""}`;
    if (this.error) return head + `<p class="err">${esc(T.failed)} ${esc(this.error)}</p>`;
    if (!this.data) return head + `<p class="hint">${esc(T.loading)}</p>`;
    const houses = this.data.houses || [];
    if (!houses.length) return head + `<p class="hint">${esc(T.none)}</p>`;
    if (this.pv) return head + this._preview();
    return head + houses.map((h) => this._house(h, this.editing)).join("") + (this.editing && this.edits.length ? this._bar() : "");
  }

  // ---- helpers ---------------------------------------------------------------------------------------------------
  _insts() { return Object.fromEntries((this.data.houses || []).flatMap((h) => h.instances || []).map((i) => [i.entry_id, i])); }
  _lock(eid) {
    const i = this._insts()[eid];
    if (!i) return this.T.locked;
    if (i.role === "lite") return this.T.locked_lite;
    return i.mode === "shadow" ? null : this.T.locked;
  }
  _key(ed) { return [ed.op, ed.entry || "", ed.plan || "", ed.area || ""].join("|"); }
  _edBtn(id, lock) {
    if (!this.editing) return "";
    return lock ? `<span class="sv-lock" title="${esc(lock)}" role="img" aria-label="${esc(lock)}"><ha-icon icon="mdi:lock-outline"></ha-icon></span>`
      : `<button class="sv-ed" data-act="open" data-id="${esc(id)}" aria-label="${esc(this.T.edit)}"><ha-icon icon="mdi:pencil"></ha-icon></button>`;
  }
  _sel(name, opts, cur) {
    return `<select data-f="${esc(name)}">${opts.map(([v, t]) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
  }
  _fmt(key, v, pv) {
    const T = this.T, titles = (pv && pv.titles) || {}, names = (pv && pv.names) || {};
    if (v === undefined || v === null || v === "") return "–";
    if (key === "heat_source") return T.kinds[v] || v;
    if (key === "system") return T.systems[v] || v;
    if (key === "circuit_kind") return T.ekinds[v] || v;
    if (key === "zone_entities") return (v || []).map((z) => names[z] || z).join(", ") || T.none_sel;
    if (key === "circuit_buffer" || key === "hp_buffer") return titles[v] || v;
    return String(v);
  }
  _describe(ed) {
    const T = this.T, I = this._insts(), who = (e) => (I[e] ? I[e].title : e);
    const room = (a) => ((this.data.houses || []).flatMap((h) => h.rooms || []).find((r) => r.id === a) || {}).name || a;
    if (ed.op === "source_kind") return `${who(ed.entry)}: ${T.f_source} → ${T.kinds[ed.value] || ed.value}`;
    if (ed.op === "system") return `${who(ed.entry)}: ${T.f_system} → ${T.systems[ed.value] || T.ekinds[ed.value] || ed.value}`;
    if (ed.op === "zone_feed") return `${who(ed.entry)}: ${T.f_feed} → ${(ed.value || []).map(who).join(", ") || T.none_sel}`;
    if (ed.op === "tank") return `${who(ed.entry)}: ${T.f_tank} → ${who(ed.value)}`;
    if (ed.op === "room_heated") return `${room(ed.area)}: ${T.f_heated} → ${ed.value ? T.yes : T.no}`;
    if (ed.op === "room_types") return `${room(ed.area)}: ${T.f_types} → ${(ed.value || []).map((t) => T.ekinds[t] || t).join(", ") || T.none_sel}`;
    return ed.op;
  }

  // ---- the editors ----------------------------------------------------------------------------------------------
  _form(id, h) {
    const T = this.T, C = this.data.choices || {}, I = this._insts();
    const [kind, ...rest] = id.split("|"); const ref = rest.join("|");
    const tanks = Object.values(I).filter((i) => i.role === "buffer").map((i) => [i.entry_id, i.title]);
    const btns = `<div class="sv-row"><button class="sv-btn pri" data-act="add" data-id="${esc(id)}">${esc(T.add)}</button><button class="sv-btn" data-act="close">${esc(T.cancel)}</button></div>`;
    let body = "";
    if (kind === "src") {
      const s = (h.sources || []).find((x) => x.id === ref); if (!s) return "";
      if (s.id.startsWith("hp:")) body = `<label>${esc(T.f_tank)} ${this._sel("tank", tanks, (s.charges || "").split(":")[1])}</label>`;
      else body = `<label>${esc(T.f_source)} ${this._sel("source_kind", (C.sources || []).map((k) => [k, T.kinds[k] || k]), s.kind)}</label>`;
    } else if (kind === "circ") {
      const c = (h.circuits || []).find((x) => x.id === ref); if (!c) return "";
      if (c.kind === "mixing") {
        body = `<label>${esc(T.f_ckind)} ${this._sel("system", (C.circuit_kinds || []).map((k) => [k, T.ekinds[k] || k]), c.system)}</label>
          <label>${esc(T.f_tank)} ${this._sel("tank", tanks, (c.sources[0] || "").split(":")[1])}</label>`;
      } else {
        body = `<label>${esc(T.f_system)} ${this._sel("system", (C.systems || []).map((k) => [k, T.systems[k] || k]), c.system)}</label>`;
        if (c.kind === "zone") {
          const now = (this.data.feeders || {})[c.entry_id] || [];
          const cands = (h.instances || []).filter((i) => ["central", "buffer", "circuit"].includes(i.role));
          body += `<div>${esc(T.f_feed)}:</div>` + cands.map((i) => `<label><input type="checkbox" data-f="feed" value="${esc(i.entry_id)}" ${now.includes(i.entry_id) ? "checked" : ""}> ${esc(i.title)} (${esc(T.roles[i.role] || i.role)})</label>`).join("");
        }
      }
    } else if (kind === "room") {
      const r = (h.rooms || []).find((x) => x.id === ref); if (!r) return "";
      body = `<label><input type="checkbox" data-f="heated" ${r.heated ? "checked" : ""}> ${esc(T.f_heated)}</label><div>${esc(T.f_types)}:</div>`
        + (C.heating_types || []).map((t) => `<label><input type="checkbox" data-f="types" value="${esc(t)}" ${(r.plan_types || []).includes(t) ? "checked" : ""}> ${esc(T.ekinds[t] || t)}</label>`).join("");
    }
    return `<div class="sv-form" data-form="${esc(id)}">${body}${btns}</div>`;
  }

  _collect(root, id) {
    const form = root.querySelector(`[data-form="${CSS.escape(id)}"]`); if (!form) return [];
    const h = (this.data.houses || []).find((x) => [...(x.sources || []), ...(x.circuits || []), ...(x.rooms || [])].some((o) => id.endsWith(`|${o.id}`)));
    const [kind, ...rest] = id.split("|"); const ref = rest.join("|");
    const val = (f) => form.querySelector(`[data-f="${f}"]`)?.value;
    const out = [];
    if (kind === "src") {
      const s = (h.sources || []).find((x) => x.id === ref);
      if (s.id.startsWith("hp:")) { if (val("tank") && val("tank") !== (s.charges || "").split(":")[1]) out.push({ op: "tank", entry: s.entry_id, value: val("tank") }); }
      else if (val("source_kind") !== s.kind) out.push({ op: "source_kind", entry: s.entry_id, value: val("source_kind") });
    } else if (kind === "circ") {
      const c = (h.circuits || []).find((x) => x.id === ref);
      if (val("system") && val("system") !== c.system) out.push({ op: "system", entry: c.entry_id, value: val("system") });
      if (c.kind === "mixing" && val("tank") && val("tank") !== (c.sources[0] || "").split(":")[1]) out.push({ op: "tank", entry: c.entry_id, value: val("tank") });
      if (c.kind === "zone") {
        const want = [...form.querySelectorAll('[data-f="feed"]')].filter((x) => x.checked).map((x) => x.value);
        const now = (this.data.feeders || {})[c.entry_id] || [];
        if (want.slice().sort().join() !== now.slice().sort().join()) out.push({ op: "zone_feed", entry: c.entry_id, value: want });
      }
    } else if (kind === "room") {
      const r = (h.rooms || []).find((x) => x.id === ref);
      const heated = !!form.querySelector('[data-f="heated"]')?.checked;
      const types = [...form.querySelectorAll('[data-f="types"]')].filter((x) => x.checked).map((x) => x.value);
      if (heated !== !!r.heated) out.push({ op: "room_heated", plan: h.plan, area: r.id, value: heated });
      if (types.slice().sort().join() !== (r.plan_types || []).slice().sort().join()) out.push({ op: "room_types", plan: h.plan, area: r.id, value: types });
    }
    return out;
  }

  _bar() {
    const T = this.T;
    return `<div class="sv-bar"><b>${esc(T.pending)} (${this.edits.length})</b>
      <ul>${this.edits.map((e, i) => `<li>${esc(this._describe(e))} <button class="sv-ed" data-act="drop" data-i="${i}" aria-label="${esc(T.discard)}"><ha-icon icon="mdi:close"></ha-icon></button></li>`).join("")}</ul>
      <div class="sv-row"><button class="sv-btn pri" data-act="preview" ${this.busy ? "disabled" : ""}>${esc(T.preview)}</button><button class="sv-btn" data-act="discard">${esc(T.discard)}</button></div></div>`;
  }

  _preview() {
    const T = this.T, L = this.L, pv = this.pv;
    const rooms = Object.fromEntries((this.data.houses || []).flatMap((h) => h.rooms || []).map((r) => [r.id, r.name]));
    const rows = Object.entries(pv.settings || {}).flatMap(([eid, diff]) => Object.entries(diff).map(([k, v]) =>
      `<div class="sv-ch"><b>${esc((pv.titles || {})[eid] || eid)}</b> · ${esc(T.keys[k] || k)}<div><span class="old">${esc(this._fmt(k, (pv.before[eid] || {})[k], pv))}</span> → <span class="new">${esc(this._fmt(k, v, pv))}</span></div></div>`)).join("");
    const prow = (pv.plan_rows || []).map((r) => `<div class="sv-ch"><b>${esc(rooms[r.area] || r.area)}</b> · ${esc(r.what === "heated" ? T.f_heated : T.f_types)}
      <div><span class="old">${esc(r.what === "heated" ? (r.old ? T.yes : T.no) : (r.old || []).map((t) => T.ekinds[t] || t).join(", ") || "–")}</span>
      → <span class="new">${esc(r.what === "heated" ? (r.new ? T.yes : T.no) : (r.new || []).map((t) => T.ekinds[t] || t).join(", ") || "–")}</span></div></div>`).join("");
    const list = (items, cls) => items.map((b) => `<div class="sv-note ${cls}">${esc(L === "hu" ? b.text_hu : b.text_en)}</div>`).join("");
    const touched = new Set([...Object.keys(pv.settings || {})]);
    const houses = ((pv.after || {}).houses || []).filter((h) => (h.instances || []).some((i) => touched.has(i.entry_id)) || (pv.plans || []).includes(h.plan));
    return `<div class="card sv-pv"><h1 style="font-size:18px">${esc(T.pv_title)}</h1>
      ${rows ? `<div><h3>${esc(T.pv_settings)}</h3>${rows}</div>` : ""}
      ${prow ? `<div><h3>${esc(T.pv_plan)}</h3>${prow}</div>` : ""}
      ${!rows && !prow && !(pv.blocks || []).length ? `<p class="hint">${esc(T.pv_none)}</p>` : ""}
      ${(pv.blocks || []).length ? `<div><b>${esc(T.pv_blocks)}</b>${list(pv.blocks, "err")}</div>` : ""}
      ${(pv.warns || []).length ? `<div><b>${esc(T.pv_warns)}</b>${list(pv.warns, "warn")}</div>` : ""}
      <div class="sv-row"><button class="sv-btn pri" data-act="save" ${pv.ok && (rows || prow) && !this.busy ? "" : "disabled"}>${esc(T.save)}</button>
        <button class="sv-btn" data-act="unpreview">${esc(T.back_edit)}</button></div></div>
      ${houses.length ? `<h2 style="font-size:16px;margin:4px 0">${esc(T.pv_after)}</h2>` + houses.map((h) => this._house(h, false)).join("") : ""}`;
  }

  // ---- the drawing ----------------------------------------------------------------------------------------------
  _house(h, editing = false) {
    const T = this.T, L = this.L;
    const inst = Object.fromEntries((h.instances || []).map((i) => [i.entry_id, i]));
    const room = Object.fromEntries((h.rooms || []).map((r) => [r.id, r]));
    const circ = Object.fromEntries((h.circuits || []).map((c) => [c.id, c]));
    const src = Object.fromEntries((h.sources || []).map((s) => [s.id, s]));
    const who = (id) => (inst[id] ? `${inst[id].title} (${inst[id].mode === "active" ? T.live : T.shadow})` : "");
    const kind = (k) => T.kinds[k] || k;
    const on = editing;
    const touched = (pred) => on && this.edits.some(pred);
    const item = (id, editable, lock, inner, pend) => {
      const btn = on && editable ? this._edBtn(id, lock) : "";
      const form = on && this.open === id ? this._form(id, h) : "";
      return `<div class="sv-item ${pend ? "sv-pend" : ""}">${btn}${inner}${form}</div>`;
    };
    const sources = (h.sources || []).map((s) => {
      const inner = `<b>${esc(kind(s.kind))}</b>
      <small>${s.entry_id ? `${esc(T.by)}: ${esc(who(s.entry_id))}` : esc(s.from_plan ? T.drawn : T.signal)}</small>
      ${s.charges && src[s.charges] ? `<small>${esc(T.charges)}: ${esc(kind(src[s.charges].kind))}</small>` : ""}
      ${s.room && room[s.room] ? `<small>${esc(T.in_room)}: ${esc(room[s.room].name)}</small>` : ""}`;
      const ed = !!s.entry_id && (s.id.startsWith("src:") || s.id.startsWith("chg:") || s.id.startsWith("hp:"));
      return item(`src|${s.id}`, ed, ed ? this._lock(s.entry_id) : null, inner,
        ed && touched((e) => e.entry === s.entry_id && (s.id.startsWith("hp:") ? e.op === "tank" : e.op === "source_kind")));
    }).join("") || `<p class="hint">–</p>`;
    const circuits = (h.circuits || []).map((c) => {
      const from = [...(c.sources || []).map((id) => src[id] ? kind(src[id].kind) : id), ...(c.parents || []).map((id) => circ[id] ? circ[id].name : id)];
      const sys = c.kind === "mixing" ? (T.ekinds[c.system] || c.system) : (T.systems[c.system] || c.system || "");
      const inner = `<b>${esc(T.ckinds[c.kind] || c.kind)}: ${esc(c.name)}</b>
        ${on && sys ? `<small>${esc(sys)}</small>` : ""}
        <small>${from.length ? `${esc(T.from)}: ${esc(from.join(", "))}` : `⚠ ${esc(T.no_source)}`}</small>
        <small>${esc((c.rooms || []).map((r) => room[r] ? room[r].name : r).join(", "))}</small>`;
      return item(`circ|${c.id}`, !!c.entry_id, c.entry_id ? this._lock(c.entry_id) : null, inner,
        !!c.entry_id && touched((e) => e.entry === c.entry_id && ["system", "zone_feed", "tank"].includes(e.op)));
    }).join("") || `<p class="hint">–</p>`;
    const rooms = (h.rooms || []).map((r) => {
      const em = (h.emitters || []).filter((e) => e.room === r.id);
      const tags = [
        !r.heated ? T.unheated : "", (r.leading_for || []).length ? T.leading : "", (r.zone_of || []).length ? T.zone_of : "",
        !(r.controlled_by || []).length && (r.measured_by || []).length ? T.measured : "",
      ].filter(Boolean).map((t) => `<span class="sv-tag">${esc(t)}</span>`).join("");
      const size = r.area_m2 ? ` · ${String(r.area_m2).replace(".", L === "hu" ? "," : ".")} ${T.m2}` : "";
      const ems = em.map((e) => `${T.ekinds[e.kind] || e.kind}${e.controlled ? "" : ` (${T.not_controlled})`}${(e.trvs || []).length ? ` + ${e.trvs.length} TRV` : ""}`).join(", ");
      const inner = `<b>${esc(r.name)}${esc(size)}</b>${tags}
        <small>${esc(ems || "–")}</small>
        ${(r.controlled_by || []).length ? `<small>${esc(T.by)}: ${esc(r.controlled_by.map(who).join(", "))}</small>` : ""}`;
      return item(`room|${r.id}`, !!(h.plan && r.area), null, inner, touched((e) => e.area === r.id && e.plan === h.plan));
    }).join("") || `<p class="hint">–</p>`;
    const notes = (h.notes || []).map((n) => `<div class="sv-note ${esc(n.level)}">${esc(L === "hu" ? n.text_hu : n.text_en)}</div>`).join("")
      || `<p class="hint">${esc(T.no_notes)}</p>`;
    const insts = (h.instances || []).map((i) => `<span class="sv-tag">${esc(i.title)} · ${esc(T.roles[i.role] || i.role)} · ${esc(i.mode === "active" ? T.live : T.shadow)}</span>`).join("");
    return `<div class="card sv-house"><h1 style="font-size:18px">${esc(h.name)}</h1>
      <div><small class="muted">${esc(T.instances)}:</small> ${insts} <span class="sv-tag">${esc(h.plan ? T.plan : T.no_plan)}</span></div>
      <div class="sv-cols"><div class="sv-col"><h2>${esc(T.sources)}</h2>${sources}</div>
      <div class="sv-col"><h2>${esc(T.circuits)}</h2>${circuits}</div>
      <div class="sv-col"><h2>${esc(T.rooms)}</h2>${rooms}</div></div>
      <div><h2 style="font-size:15px;margin:4px 0 6px">${esc(T.notes)}</h2>${notes}</div>${on ? this._adds(h) : ""}</div>`;
  }

  // 0.110.0 (M6c): what the house offers to add, and any other heat source – handed to the setup wizard
  _adds(h) {
    const T = this.T, circ = Object.fromEntries((h.circuits || []).map((c) => [c.id, c]));
    const offers = ((this.data.offers || {})[h.id] || []).filter((o) => o.offer !== "feed" || !this._lock(o.entry));
    const why = (o) => o.offer === "plan_marker" ? T.offer_plan.replace("{what}", T.nk_what[o.kind] || o.kind)
      : o.offer === "room" ? T.offer_room.replace("{room}", o.room || o.area) : T.offer_feed.replace("{circuit}", (circ[o.circuit] || {}).name || o.circuit);
    const btn = (o, k) => k === "feed"
      ? `<button class="sv-btn" data-act="open" data-id="${esc(`circ|${o.circuit}`)}">${esc(T.nk.feed)}</button>`
      : `<button class="sv-btn" data-act="draft" data-house="${esc(h.id)}" data-kind="${esc(k)}" data-area="${esc(o.area || "")}">${esc(T.nk[k] || k)}</button>`;
    const list = offers.map((o) => `<div class="sv-note info">${esc(why(o))}<div class="sv-row" style="margin-top:6px">${o.choices.map((k) => btn(o, k)).join("")}</div></div>`).join("");
    const rooms = (h.rooms || []).filter((r) => r.area);
    const any = `<div class="sv-form" data-new="${esc(h.id)}" style="border-top:none;padding-top:0">
      <label>${esc(T.pick_kind)} ${this._sel("kind", ["boiler", "hp", "ac", "heater"].map((k) => [k, T.nk[k]]), "boiler")}</label>
      <label>${esc(T.pick_room)} ${this._sel("area", [["", T.no_room], ...rooms.map((r) => [r.id, r.name])], "")}</label>
      <div class="sv-row"><button class="sv-btn" data-act="draft-any" data-house="${esc(h.id)}">${esc(T.go)}</button></div></div>`;
    return `<div><h2 style="font-size:15px;margin:8px 0 6px">${esc(T.add_title)}</h2><p class="hint" style="margin:0 0 6px">${esc(T.add_hint)}</p>
      ${list}<details><summary>${esc(T.new_any)}</summary>${any}</details></div>`;
  }

  async _draft(house, kind, area) {
    this.msg = null;
    try {
      const d = await this.p._hass.callWS({ type: "hc_thermostat/system/draft", house, kind, ...(area ? { area } : {}) });
      if (typeof this.p.openDraft === "function") return this.p.openDraft(d);  // the setup page itself
      this.p.dispatchEvent(new CustomEvent("hc-draft", { detail: d, bubbles: true, composed: true }));  // the HC panel
    } catch (e) {
      this.msg = { level: "err", text: (e && e.message) || String(e) }; this.p._render();
    }
  }

  // ---- actions --------------------------------------------------------------------------------------------------
  async _doPreview() {
    this.busy = true; this.msg = null; this.p._render();
    try { this.pv = await this.p._hass.callWS({ type: "hc_thermostat/system/preview", edits: this.edits }); }
    catch (e) { this.msg = { level: "err", text: (e && e.message) || String(e) }; }
    this.busy = false; this.p._render();
  }
  async _doSave() {
    const T = this.T;
    this.busy = true; this.p._render();
    try {
      await this.p._hass.callWS({ type: "hc_thermostat/system/apply", edits: this.edits, token: this.pv.token });
      this.msg = { level: "info", text: T.saved }; this.edits = []; this.pv = null; this.editing = false; this.open = null;
      this.busy = false; await this.load(); return;
    } catch (e) {
      const code = e && e.code, m = (e && e.message) || String(e);
      this.msg = { level: "err", text: code === "busy" ? T.busy.replace("{who}", m) : code === "changed" ? T.changed : m };
      if (code === "changed") this.pv = null;
    }
    this.busy = false; this.p._render();
  }

  bind(root) {
    root.getElementById("sv_back")?.addEventListener("click", () => { this.p._svMode = false; this.p._sv = null; this.p._render(); });
    root.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", (ev) => {
      ev.preventDefault();
      const act = b.dataset.act;
      if (act === "toggle") { this.editing = !this.editing; this.open = null; this.msg = null; }
      else if (act === "open") this.open = this.open === b.dataset.id ? null : b.dataset.id;
      else if (act === "close") this.open = null;
      else if (act === "add") {
        for (const ed of this._collect(root, b.dataset.id)) {
          this.edits = this.edits.filter((e) => this._key(e) !== this._key(ed)); this.edits.push(ed);
        }
        this.open = null;
      } else if (act === "drop") this.edits.splice(Number(b.dataset.i), 1);
      else if (act === "discard") { this.edits = []; this.open = null; }
      else if (act === "preview") return this._doPreview();
      else if (act === "unpreview") { this.pv = null; }
      else if (act === "save") return this._doSave();
      else if (act === "draft") return this._draft(b.dataset.house, b.dataset.kind, b.dataset.area || null);
      else if (act === "draft-any") {
        const f = root.querySelector(`[data-new="${CSS.escape(b.dataset.house)}"]`);
        return this._draft(b.dataset.house, f?.querySelector('[data-f="kind"]')?.value || "boiler", f?.querySelector('[data-f="area"]')?.value || null);
      }
      this.p._render();
    }));
  }
}
