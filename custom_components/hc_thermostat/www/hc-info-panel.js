// HC info – everything one HC Thermostat instance knows, drawn as its heating system. Read only.
// Left: the system as a line drawing (heat source by type, the HC controller, flow / return pipes, emitters, sensors),
// every part with its own data. Right: decision, presets and targets, inputs, outputs, inner values, health, every
// setting, the log. Data: websocket hc_thermostat/info_list and hc_thermostat/info (refreshed every 5 s).
// a standalone / zone instance is drawn as its house (hc-house-view.js: the rooms of its `rooms` list in their
// order, the heat source in the plant room, pipes, TRV heads, windows, outdoor, sun, today's gas / energy); a click on a
// part scrolls to its data card (rooms and TRV heads: the room's own card). Central / buffer roles keep the line drawing.

// the house view, loaded with this file's own ?v= (cache-busting with the integration's version)
const HOUSE = import(new URL(`./hc-house-view.js${new URL(import.meta.url).search}`, import.meta.url).href).catch((e) => {
  console.warn("HC info: house view not loaded", e); return null;
});

// the Energy view (0.113.0): energy against the outdoor temperature – loaded when first opened
let ENERGY = null;
const loadEnergy = () => ENERGY || (ENERGY = import(new URL(`./hc-energy-view.js${new URL(import.meta.url).search}`, import.meta.url).href).catch((e) => {
  console.warn("HC info: energy view not loaded", e); ENERGY = null; return null;
}));

// the overview, the hydraulic diagram and the heating curve
// the floor plan and the dollhouse (hc-floorplan.js, with this file's own ?v=)
let FP = null;
const FPP = import(new URL(`./hc-floorplan.js${new URL(import.meta.url).search}`, import.meta.url).href).then((m) => { FP = m; return m; }).catch((e) => {
  console.warn("HC info: floor plan not loaded", e); return null;
});
let OV = null;
const OVP = import(new URL(`./hc-overview.js${new URL(import.meta.url).search}`, import.meta.url).href).then((m) => { OV = m; return m; }).catch((e) => {
  console.warn("HC info: overview not loaded", e); return null;
});

const { esc } = await import(new URL(`./hc-common.js${new URL(import.meta.url).search}`, import.meta.url).href);  // shared (hc-common.js)
// a signed number ("+0.5", "-1"); a missing value is "–" (never "+null")
const sgn = (v) => (v == null || v === "" || Number.isNaN(Number(v)) ? "–" : `${Number(v) >= 0 ? "+" : ""}${v}`);

const T = {
  hu: {
    title: "HC info", pick: "Példány", live: "élő", shadow: "árnyék", refresh: "5 mp-enként frissül", none: "–",
    yes: "igen", no: "nem", on: "be", off: "ki", age: "kora", sec: "mp", min: "p",
    decision: "Döntés", presets: "Presetek és célok", inputs: "Bemenetek (amire döntött)", devices_in: "Bemeneti eszközök",
    devices_out: "Kimeneti eszközök", inner: "Belső értékek", health: "Kazán / hőforrás állapota", settings: "Beállítások",
    log: "Napló", rooms: "Helyiségek és szelepfejek", cost: "Költség-összevetés", zone: "Zóna", load: "Terheléskorlát",
    demand: "Igény", output: "Kimenet", limited: "Korlátozta", target: "Cél", indoor: "Bent", outdoor: "Kint",
    flow: "Előremenő", ret: "Visszatérő", source: "Hőforrás", emitter: "Hőleadó", controller: "HC vezérlő",
    current: "Most", manual: "Kézi cél", until: "Lejár", night: "Éjszaka", modes: "Választható",
    season: "Fűtési szezon", fault: "Hiba", reason: "Ok", text: "Magyarázat", actual: "Valós fűtés",
    zones: "Zónák", tank: "Puffertartály", top: "Teteje", bottom: "Alja", asking: "Igénylő", open: "Nyitott",
    pump: "Szivattyú", boiler: "Kazán", window: "Ablak", floor: "Padló", humidity: "Páratartalom", dew: "Harmatpont",
    fan: "Ventilátor", coil: "Hőcserélő", relay: "Relé", setpoint: "Alapjel", power: "Teljesítmény",
    charge: "Töltés", discharge: "Kisütés", trv: "Szelepfej", trvHead: "Szelepfej – a gazda példány adatai", unit: "Beltéri egység", outdoor_unit: "Kültéri egység",
    noinst: "Még nincs HC példány.", group_other: "Egyéb",
    room: "Helyiség", roomList: "Helyiségek (egy kazán)", roomTrv: "Helyiség – szelepfejes, saját céllal", roomBoiler: "Helyiség – csak a kazánon át", memberOf: "{src} · {host} házában", houseSrc: "Hőforrások a házban", houseHint: "Egy ház, több hőforrás: mindegyik a saját HC-példányával szabályoz, a rajz az egész házat mutatja. Kattints egy sorra a részleteiért.", houseSelf: "ez",
    r_temp: "Hőmérséklet", r_target: "Cél", r_reason: "Miért ez a cél", r_house: "A ház célja", r_mode: "Cél módja", r_presence: "Jelenlét",
    r_sensors: "Hőmérők", r_heads: "Szelepfejek", r_advice: "Tanács", r_demand: "Égést kérhet", r_entity: "Termosztát", r_lead: "Vezető helyiség (a kazánt vezérli)",
    r_role: "Szerepe", role_lead: "vezető helyiség (a hőmérője vezérli a kazánt)", role_trv: "szelepfejes helyiség (saját célja van)",
    role_watch: "megfigyelt helyiség (csak a kazánon át fűthető, szelep-tanácsot kap)", r_windows: "Ablak / ajtó", open_now: "most nyitva",
    win_own: "csak a helyiség szelepfejeit zárja le", win_boiler: "nyitáskor a kazán leáll",
    follow: "a ház célját követi", own: "saját menetrend", asking_now: "most kér",
    pump_ex: "Szivattyú-átmozgatás", pump_next: "Következő átmozgatás", pump_last: "Szivattyú utoljára ment",
    measures: "Mérések", r_radiator: "Radiátor", r_humidity: "Páratartalom",
  },
  en: {
    title: "HC info", pick: "Instance", live: "live", shadow: "shadow", refresh: "refreshes every 5 s", none: "–",
    yes: "yes", no: "no", on: "on", off: "off", age: "age", sec: "s", min: "min",
    decision: "Decision", presets: "Presets and targets", inputs: "Inputs (decided on)", devices_in: "Input devices",
    devices_out: "Output devices", inner: "Inner values", health: "Boiler / source health", settings: "Settings",
    log: "Log", rooms: "Rooms and TRV heads", cost: "Cost comparison", zone: "Zone", load: "Load limit",
    demand: "Demand", output: "Output", limited: "Limited by", target: "Target", indoor: "Indoor", outdoor: "Outdoor",
    flow: "Flow", ret: "Return", source: "Heat source", emitter: "Emitter", controller: "HC controller",
    current: "Now", manual: "Manual target", until: "Until", night: "Night", modes: "Offered",
    season: "Heating season", fault: "Fault", reason: "Reason", text: "Explanation", actual: "Actual heating",
    zones: "Zones", tank: "Buffer tank", top: "Top", bottom: "Bottom", asking: "Asking", open: "Open",
    pump: "Pump", boiler: "Boiler", window: "Window", floor: "Floor", humidity: "Humidity", dew: "Dew point",
    fan: "Fan", coil: "Coil", relay: "Relay", setpoint: "Setpoint", power: "Power",
    charge: "Charge", discharge: "Discharge", trv: "TRV head", trvHead: "TRV head – its host instance", unit: "Indoor unit", outdoor_unit: "Outdoor unit",
    noinst: "No HC instance yet.", group_other: "Other",
    room: "Room", roomList: "Rooms (one boiler)", roomTrv: "Room – TRV heads, own target", roomBoiler: "Room – through the boiler only", memberOf: "{src} · in {host}'s house", houseSrc: "Heat sources in the house", houseHint: "One house, several heat sources: each regulates with its own HC instance, the drawing shows the whole house. Click a row for its details.", houseSelf: "this one",
    r_temp: "Temperature", r_target: "Target", r_reason: "Why this target", r_house: "House target", r_mode: "Target mode", r_presence: "Presence",
    r_sensors: "Thermometers", r_heads: "TRV heads", r_advice: "Advice", r_demand: "May ask for burns", r_entity: "Thermostat", r_lead: "Leading room (runs the boiler)",
    r_role: "Role", role_lead: "leading room (its thermometer runs the boiler)", role_trv: "TRV room (its own target)",
    role_watch: "watched room (heated only through the boiler, gets valve advice)", r_windows: "Window / door", open_now: "open now",
    win_own: "closes only the room's TRV heads", win_boiler: "opened: the boiler stops",
    follow: "follows the house target", own: "own schedule", asking_now: "asking now",
    pump_ex: "Pump exercise", pump_next: "Next pump exercise", pump_last: "Pump last ran",
    measures: "Measurements", r_radiator: "Radiator", r_humidity: "Humidity",
  },
};

const REASON = {
  hu: { regulating: "Szabályoz", at_target: "Célon", boost: "Felfűtés", afterheat: "Utómelegedés", frost: "Fagyvédelem",
    disabled: "Kikapcsolva", sensor_lost: "Nincs hőmérő", window: "Ablak nyitva", season_off: "Nyári pihenő",
    restart_hold: "Újraindítás után vár", restart_burn: "Újraindítás utáni égés", external: "Külső termosztát",
    valve_exercise: "Szelepmozgatás", ac_heat: "Klíma fűt", ac_cool: "Klíma hűt", ac_pause: "Klíma szünetel",
    floor_limit: "Padlóhőfok-limit", floor_cool: "Padlóhűtés", dew_point: "Harmatpont-védelem",
    storage_charge: "Hőtároló tölt", storage_wait: "Hőtároló vár", floor_temper: "Padlótemperálás", thermostat_call: "Fali termosztát kér", thermostat_idle: "Fali termosztát nem kér", managed_off: "Kézzel kikapcsolva",
    no_demand: "Nincs igény", waiting_valves: "Szelepekre vár", heating: "Fűt", min_on: "Minimális futás",
    min_off: "Minimális szünet", valves_closed: "Szelepek zárva", charging: "Tölt", full: "Tele", ready: "Elég meleg",
    waiting_demand: "Igényre vár", no_sensor: "Nincs hőmérő",
    // the hold of a mixing circuit's target, the tank's trend
    start: "Első cél", changed: "Új cél kiadva", ramp: "Emelés lépésben", urgent: "Sürgős módosítás", limit: "Határra igazítva",
    charge_start: "Új töltés: azonnal a teljes cél", compressor_stopped: "Kompresszor leállt a cél alatt: teljes cél",
    deadband: "Kis eltérés: marad", confirming: "Tartósságra vár", min_interval: "Két módosítás közti idő", no_input: "Nincs bemenet: marad",
    emptying: "Merül", steady: "Állandó",
    // heat pump coordination
    fail_safe_on: "ON: nincs kinti mérés (biztonsági)", no_outdoor: "Nincs kinti mérés: változatlan", no_buffer: "Nincs pufferhőfok: változatlan",
    cold_on: "ON: hideg idő", low_charge: "Alacsony puffer-töltöttség", heat_needed: "Hő kell", wood: "Más hőforrás tölti a puffert",
    summer: "Nyári üzem: nem fűt", idle_off: "OFF: régóta nincs igény", standby: "Készenlét (ON, nem fűt)", off: "Nincs igény",
    // demand-based charging
    reserve_low: "Kevés a tartalék – tölt", reserve_low_kwh: "Kevés a hő-tartalék (kWh) – tölt", charging_reserve: "Tartalékot tölt",
    reserve_ok: "Van elég tartalék", reserve_full: "Feltöltve – megvan a tartalék", no_demand: "Nincs tartós hőigény",
    reserve_runs_out: "Hamarosan elfogy a tartalék – tölt",
    safety_stop: "ÉLETVÉDELMI LEÁLLÍTÁS",
    failsafe: "Hibatűrés: kikapcsolva" },
  en: {},
};

const ROLE_TXT = {
  hu: { circuit: "Keverőkör (pufferből)", hp_coord: "Hőszivattyú-koordináció (puffertöltés)", buffer: "Puffertartály", central: "Központi kazán a zónákhoz" },
  en: { circuit: "Mixing circuit (from the tank)", hp_coord: "Heat pump coordination (tank charging)", buffer: "Buffer tank", central: "Central boiler for the zones" },
};
const SOURCE = {
  hu: { onoff_boiler: "On-off gázkazán", modulating_boiler: "Moduláló kazán", heat_pump: "Hőszivattyú",
    electric_boiler: "Elektromos kazán", air_conditioner: "Klíma", electric_heater: "Elektromos fűtő",
    storage_heater: "Hőtárolós kályha", district_heating: "Távfűtés", pellet_boiler: "Pellet kazán", external_heat: "Külső vezérlésű hőtermelő" },
  en: { onoff_boiler: "On/off gas boiler", modulating_boiler: "Modulating boiler", heat_pump: "Heat pump",
    electric_boiler: "Electric boiler", air_conditioner: "Air conditioner", electric_heater: "Electric heater",
    storage_heater: "Storage heater", district_heating: "District heating", pellet_boiler: "Pellet boiler", external_heat: "Heat source with its own control" },
};
const SYSTEM = {
  hu: { radiator_single: "Radiátoros, egy zóna", radiator_trv: "Radiátoros, szelepfejekkel", radiator_zones: "Radiátoros, zónák",
    floor_single: "Padlófűtés, egy zóna", floor_zones: "Padlófűtés, zónák", mixed_no_circuit: "Vegyes, keverőkör nélkül",
    mixed_rtl: "Vegyes, RTL-szeleppel", mixed_mixing: "Vegyes, keverőkörrel", room_unit: "Helyiség saját egységgel", fan_coil: "Fan-coil" },
  en: { radiator_single: "Radiators, one zone", radiator_trv: "Radiators with TRV heads", radiator_zones: "Radiators, zones",
    floor_single: "Floor heating, one zone", floor_zones: "Floor heating, zones", mixed_no_circuit: "Mixed, no circuit",
    mixed_rtl: "Mixed, RTL valve", mixed_mixing: "Mixed, mixing loop", room_unit: "Room unit", fan_coil: "Fan coil" },
};
const CONTROL = { tpi: "TPI + PWM", pid: "PID + PWM", external: "Külső termosztát / external", curve: "Fűtési görbe / curve",
  onoff: "On-off", ac: "Klíma (i-Feel)", storage: "Hőtároló / storage" };

// Entity keys: which ones are read (inputs) and which are switched / written (outputs)
const OUT_KEYS = ["actuator_entity", "external_climate", "external_entity", "flow_setpoint_entity", "heat_enable_entity",
  "cool_mode_entity", "cool_flow_entity", "discharge_entity", "fan_entity", "boiler_entity", "pump_entity", "room_trvs"];

const KEY_HU = {
  indoor_entity: "Benti hőmérő", outdoor_entity: "Kinti hőmérő", reference_entity: "Referencia", floor_entity: "Padlóhőmérő",
  humidity_entity: "Páratartalom", window_entities: "Ablakok / ajtók", window_drop_entities: "Hőesés-figyelt hőmérők",
  presence_entities: "Jelenlét", coil_temp_entity: "Hőcserélő hőmérő", return_temp_entity: "Visszatérő hőmérő",
  power_available_entity: "Vezérelt áram", flame_entity: "Láng / égés", boiler_power_entity: "Kazán áramfelvétel",
  heat_energy_entity: "Hőmennyiség / gáz", extra_heat_entity: "Más hőforrás", zone_temp_entity: "Zóna hőmérő",
  zone_door_entities: "Zóna ajtók", target_source_entity: "Célhő forrás", hp_defrost_entity: "Leolvasztás",
  hp_dhw_entity: "Melegvíz-készítés", valve_feedback_entity: "Szelep visszajelzés", room_sensors: "Helyiséghőmérők",
  actuator_entity: "Kapcsolt relé", external_climate: "Külső termosztát", external_entity: "Külső termosztát",
  flow_setpoint_entity: "Előremenő-alapjel", heat_enable_entity: "Fűtés engedélyezés", cool_mode_entity: "Hűtés üzemmód",
  cool_flow_entity: "Hűtési előremenő", discharge_entity: "Kisütő ventilátor", fan_entity: "Fan-coil ventilátor",
  boiler_entity: "Kazán / hőforrás relé", pump_entity: "Szivattyú", room_trvs: "Szelepfejek", zone_entities: "Zónák",
  buffer_top_entity: "Tartály teteje", buffer_bottom_entity: "Tartály alja", assist_entity: "Segítő klíma",
  boiler_price_entity: "Kazán ár", other_price_entity: "Másik forrás ár", boiler_allowance_entity: "Kazán keret",
  other_allowance_entity: "Másik keret", demand_entity: "Fali termosztát érintkező",
  // decision / inner values (the generic rows)
  output: "Kimenet", actual: "Valós fűtés", limited_by: "Korlátozta", fault: "Hiba", manual: "Kézi cél", manual_until: "Kézi cél eddig",
  target: "Cél", indoor: "Bent", outdoor: "Kint", flow_setpoint: "Előremenő cél", external: "Külső termosztát",
  loss_kw_per_k: "Hőveszteség (kW/K)", heat_need_kw: "Hőigény (kW)", other_heat_kw: "Más hőforrás (kW)",
  reason: "Ok", demand: "Igény", season_on: "Fűtési szezon", fault_temp: "Hiba hőmérséklete", base_target: "Alapcél",
  preset: "Preset", preset_until: "Preset lejár", preset_until_home: "Preset után: otthon", manual_target: "Kézi cél",
  boost: "Felfűtés", pwm: "PWM", regulator: "Szabályozó", learner: "Tanulás", learned: "Tanult értékek", heat_need: "Hőigény",
  curve: "Fűtési görbe", exercise: "Szivattyú-átmozgatás", storage: "Hőtároló", ac: "Klíma", shadow: "Árnyék",
  floor_temper_on: "Padlótemperálás", floor_limit: "Padlóhőfok-limit", load: "Terhelés", details: "Részletek",
  pump: "Szivattyú", valve_open: "Szelep nyitva", wants_heat: "Hőt kér",
  // the circuit's and the heat pump coordination's decision rows
  now: "Időpont", enable: "ON kérés", heat_demand: "Hőigény", raw: "Nyers cél", hold_reason: "Visszatartás", need: "Körök igénye",
  wood: "Fatüzelés", cold_on: "Hidegidős ON", summer: "Nyári üzem", offset: "Korrekció", top: "Puffer teteje", charge: "Töltöttség (%)",
  trend_c_h: "Puffer trend (°C/h)", hp_running: "Fut a hőszivattyú", hp_running_age_s: "Futásjel kora (s)", charge_mode: "Töltési szabály",
  classic: "Klasszikus szabály", demand_charge: "Igény szerinti szabály", heat: "Tölt", why: "Ok", reserve_c: "Tartalék (°C)",
  reserve_kwh: "Tartalék (kWh)", start_below: "Indul, ha a teteje ez alá esik", stop_at: "Leáll, ha a réteg eléri", stop_layer: "Leállító réteg",
  stop_layer_temp: "A leállító réteg most", layers_seen: "Mért rétegek", hours_left: "Becsült idő a tartalék fogyásáig (h)",
  summer_since: "Nyári üzem óta", room_idle_hours: "Helyiségigény nélkül (h)", demand_held_s: "Igény tartama (s)", season_change: "Szezonváltás",
  idle_hours: "Igény nélkül (h)", next_allowed: "Következő módosítás legkorábban", last_change: "Utolsó módosítás", target_changed: "A cél most módosult",
  warm_since: "Enyhe idő óta", heat_reason: "A töltés oka", idle_overridden: "Hosszú leállítás felülírva", low_charge_waits: "Alacsony töltöttség, de nincs igény",
  charge_mode_fallback: "Klasszikus (nincs keverőkör)", lasting: "Tartós igényű zónák", asking: "Most kérő zónák", t_room: "Görbe helyiség-célja",
  deficit: "Helyiséghiány (°C)", correction: "Helyiség-korrekció (°C)", changed: "A cél most módosult", room_from: "Helyiség-cél forrása",
  no_outdoor: "Nincs kinti mérés", demand_target: "Igényelt előremenő", cap: "Puffer-korlát", cap_state: "Korlát állapota",
  shortfall: "Hiányzó hőmérséklet (°C)", exercise_due: "Átmozgatás esedékes", lead_min: "Előindítás a fogyás szerint (perc)",
};
// English labels of the same generic rows (entity keys stay as they are)
const KEY_EN = {
  output: "Output", actual: "Actual heating", limited_by: "Limited by", fault: "Fault", manual: "Manual target", manual_until: "Manual until",
  target: "Target", indoor: "Indoor", outdoor: "Outdoor", flow_setpoint: "Flow setpoint", external: "External thermostat",
  loss_kw_per_k: "Heat loss (kW/K)", heat_need_kw: "Heat need (kW)", other_heat_kw: "Other heat (kW)",
  reason: "Reason", demand: "Demand", season_on: "Heating season", fault_temp: "Fault temperature", base_target: "Base target",
  preset: "Preset", preset_until: "Preset until", preset_until_home: "After the preset: home", manual_target: "Manual target",
  boost: "Boost", pwm: "PWM", regulator: "Regulator", learner: "Learning", learned: "Learned values", heat_need: "Heat need",
  curve: "Heating curve", exercise: "Pump exercise", storage: "Storage heater", ac: "Air conditioner", shadow: "Shadow",
  floor_temper_on: "Floor tempering", floor_limit: "Floor limit", load: "Load", details: "Details",
  pump: "Pump", valve_open: "Valve open", wants_heat: "Wants heat",
  now: "Time", enable: "ON request", heat_demand: "Heat demand", raw: "Raw target", hold_reason: "Hold", need: "Circuits' need",
  wood: "Wood", cold_on: "Cold-weather ON", summer: "Summer mode", offset: "Offset", top: "Tank top", charge: "Charge (%)",
  trend_c_h: "Tank trend (°C/h)", hp_running: "Heat pump runs", hp_running_age_s: "Run signal age (s)", charge_mode: "Charging rule",
  classic: "Classic rule", demand_charge: "Demand rule", heat: "Charges", why: "Reason", reserve_c: "Reserve (°C)",
  reserve_kwh: "Reserve (kWh)", start_below: "Starts when the top drops under", stop_at: "Stops when the layer reaches", stop_layer: "Stop layer",
  stop_layer_temp: "The stop layer now", layers_seen: "Measured layers", hours_left: "Estimated time until the reserve is used (h)",
  summer_since: "Summer mode since", room_idle_hours: "No room demand for (h)", demand_held_s: "Demand lasted (s)", season_change: "Season change",
  idle_hours: "No demand for (h)", next_allowed: "Next change at the earliest", last_change: "Last change", target_changed: "Target just changed",
  warm_since: "Mild since", heat_reason: "Why it charges", idle_overridden: "Long stop overridden", low_charge_waits: "Low charge, but no demand",
  charge_mode_fallback: "Classic (no mixing circuit)", lasting: "Zones with lasting demand", asking: "Zones asking now", t_room: "Curve's room target",
  deficit: "Room deficit (°C)", correction: "Room correction (°C)", changed: "Target just changed", room_from: "Room target from",
  no_outdoor: "No outdoor reading", demand_target: "Demanded flow", cap: "Tank cap", cap_state: "Cap state",
  shortfall: "Shortfall (°C)", exercise_due: "Exercise due", lead_min: "Start ahead by the pace of use (min)",
};
// why the output was held (Decision.limited_by)
const LIMITED = {
  hu: { min_on: "minimális futás", min_off: "minimális szünet", load_limit: "terheléskorlát", return_limit: "visszatérő-korlát", no_power: "nincs vezérelt áram", pre_change: "célcsökkenés előtt", preheat_soon: "felfűtés előtt" },
  en: { min_on: "minimum run", min_off: "minimum pause", load_limit: "load limit", return_limit: "return limit", no_power: "no controlled power", pre_change: "before a lowering", preheat_soon: "before the morning rise" },
};
// values of the circuit's / heat pump coordination's decision rows in words
const VALS = {
  hu: { wood: { none: "nincs jel", possible: "lehet", likely: "valószínű", certain: "biztos (jelzés)" },
    cap_state: { off: "kikapcsolva", ok: "nem korlátoz", limited: "korlátoz", cold: "hideg a puffer", stale: "az utolsó jó érték szerint", no_data: "nincs pufferadat" },
    charge_mode: { classic: "klasszikus", demand: "igény szerinti" },
    stop_layer: { top: "teteje", upper: "felső közép", lower: "alsó közép", bottom: "alja" },
    room_from: { demand: "igénylő zónák", zones: "zónák célja (szünet)", default: "alapérték" } },
  en: { wood: { none: "no sign", possible: "possible", likely: "likely", certain: "certain (signal)" },
    cap_state: { off: "switched off", ok: "not limiting", limited: "limiting", cold: "tank too cold", stale: "by the last good reading", no_data: "no tank reading" },
    charge_mode: { classic: "classic", demand: "by demand" },
    stop_layer: { top: "top", upper: "upper middle", lower: "lower middle", bottom: "bottom" },
    room_from: { demand: "zones asking", zones: "zones' target (pause)", default: "fallback" } },
};
const REASON_KEYS = new Set(["reason", "why", "hold_reason", "heat_reason"]);
const NAME_LIST_KEYS = new Set(["lasting", "asking"]);
// keys whose true / false is a switch state (on / off), not yes / no
const ONOFF_KEYS = new Set(["output", "actual", "season_on", "pump", "floor_temper_on"]);

const GROUPS = [
  ["Célok és ütemezés / targets", /^(target_|night_|presets_|expiry_|hours_|frost_temp)/],
  ["Ciklus és szabályozó / cycle", /^(control|cycle_s|min_on_s|min_off_s|keep_alive|pid_|tpi_|yield_|shadow_regulator|onoff_|overshoot)/],
  ["Fűtési görbe / curve", /^(curve_|flow_|room_k)/],
  ["Hőszivattyú / heat pump", /^(hp_|heat_pump)/],
  ["Padló és hűtés / floor, cooling", /^(floor_|dew_|cool_|humidity_)/],
  ["Biztonság / safety", /^(sensor_|plaus_|restart_|failure_|frost|health_)/],
  ["Ablak / window", /^window_/],
  ["Szezon / season", /^season_/],
  ["Felfűtés / boost", /^(boost_|afterheat)/],
  ["Tanulás / learning", /^learning_/],
  ["Energia és költség / energy", /^(power_|boiler_|energy|extra_|cop_|price)/],
  ["Hőtároló, fan-coil, puffer, terhelés", /^(storage_|fan_|return_|load_|buffer_|trv_|central_|valve_|exercise_|zone_)/],
  ["Klíma / AC", /^ac_/],
];


// ------------------------------------------------------------------------------------------------------------------
// DATA MATRIX – what the drawing shows, where, and for which installation. One row per data point:
//   [id, part, label hu, label en, value(d), format, when]
// part: the element of the drawing the row belongs to (hc, outdoor, indoor, source, emitter, floor, fan, unit, storage)
// when: a list of tags; the row shows if EVERY tag holds for the instance (empty list = always). Tags: see WHEN.
// A row whose value is empty is left out. The "Adat-mátrix" section of the panel lists every row with its tags.
const g = (o, path) => path.split(".").reduce((a, k) => (a == null ? a : a[k]), o);
const CA = (d, k) => d.climate?.attributes?.[k];
const ENT = (d, k) => d.entities?.[k]?.[0];
const ENTS = (d, k) => d.entities?.[k];
// why a room has its target
const ROOM_REASON = {
  hu: { follow: "a ház célja + eltérés", home: "saját: otthon", night: "saját: éjszaka", household_away: "a háztartás távol", household_vacation: "a háztartás szabadságon",
    absent: "senki a helyiségben: csökkentve", manual: "kézi cél (a következő változásig)", preset_home: "preset: jelen van", preset_away: "preset: távol", off: "kikapcsolva (fagyvédelem)", window: "nyitva az ablak: a fejek fagyvédelmen",
    house: "a ház célja (csak a kazánon át fűthető)", leading: "vezető helyiség: a ház célja" },
  en: { follow: "house target + offset", home: "own: home", night: "own: night", household_away: "household away", household_vacation: "household on vacation",
    absent: "nobody in the room: set back", manual: "manual target (until the next change)", preset_home: "preset: present", preset_away: "preset: away", off: "off (frost protection)", window: "window open: the heads on frost protection",
    house: "house target (heated through the boiler only)", leading: "leading room: the house target" },
};
// measurements
const MEASURE = {
  hu: {
    pressure: ["Víznyomás", "bar"], flow_temp: ["Előremenő", "°C"], return_temp: ["Visszatérő", "°C"], delta_t: ["ΔT (előremenő − visszatérő)", "°C"],
    modulation: ["Moduláció / kompresszor", "%"], fault_code: ["Hibakód", ""], hot_water: ["Melegvizet készít", ""],
    flue_temp: ["Füstgáz", "°C"], fuel_level: ["Tüzelőanyag", "%"], core_temp: ["Maghőmérséklet", "°C"], source_state: ["A hőtermelő állapota", ""],
    starts: "Indítások", hours: "Üzemidő", today: "ma", week: "7 nap", season: "szezon", last_hour: "az elmúlt órában",
    cop: "COP (leadott hő ÷ villany)", heat: "leadott hő", powerin: "villany",
    humidity: "Páratartalom", dew: "harmatpont", risk: { low: "alacsony penész-kockázat", moderate: "közepes penész-kockázat", high: "magas penész-kockázat" },
    surface: "leghidegebb felület", limit: "penészmentes legfeljebb",
    warm: "kap meleget", cold: "hideg, pedig a helyiség fűtést kér", idle: "nem kell most fűtenie",
    problems: "Mérési jelzések", none: "Nincs mérés megadva. A beállítások „Mérések” részében adható meg.",
    p: { pressure_low: "alacsony víznyomás", pressure_high: "magas víznyomás", fuel_low: "kevés tüzelőanyag", short_cycling: "túl sűrű kapcsolgatás",
         fault_code: "a hőforrás hibakódot jelez", radiator_cold: "hideg radiátor" },
  },
  en: {
    pressure: ["Water pressure", "bar"], flow_temp: ["Flow", "°C"], return_temp: ["Return", "°C"], delta_t: ["ΔT (flow − return)", "°C"],
    modulation: ["Modulation / compressor", "%"], fault_code: ["Fault code", ""], hot_water: ["Making hot water", ""],
    flue_temp: ["Flue gas", "°C"], fuel_level: ["Fuel", "%"], core_temp: ["Core temperature", "°C"], source_state: ["Heat source state", ""],
    starts: "Starts", hours: "Run time", today: "today", week: "7 days", season: "season", last_hour: "in the last hour",
    cop: "COP (heat given off ÷ power)", heat: "heat", powerin: "power",
    humidity: "Humidity", dew: "dew point", risk: { low: "low mould risk", moderate: "moderate mould risk", high: "high mould risk" },
    surface: "coldest surface", limit: "mould-free up to",
    warm: "gets heat", cold: "cold while the room asks for heat", idle: "no heat needed now",
    problems: "Measurement alerts", none: "No measurement set. Add them in the settings' Measurements part.",
    p: { pressure_low: "low water pressure", pressure_high: "high water pressure", fuel_low: "little fuel left", short_cycling: "switching too often",
         fault_code: "the heat source reports a fault code", radiator_cold: "cold radiator" },
  },
};
const PRESENCE = { hu: { present: "jelen van", leaving: "épp kiment (vár)", absent: "távol" }, en: { present: "present", leaving: "just left (waiting)", absent: "absent" } };
const WATER = (c) => !["air_conditioner", "electric_heater", "storage_heater"].includes(c.src) || (c.src === "electric_heater" && c.sys.startsWith("floor"));
const WHEN = {
  relay: (c) => ["tpi", "pid", "onoff", "storage"].includes(c.ctl),
  pid: (c) => c.ctl === "pid", tpi: (c) => c.ctl === "tpi", onoff: (c) => c.ctl === "onoff", curve: (c) => c.ctl === "curve",
  external: (c) => ["external", "ac"].includes(c.ctl), ac: (c) => c.src === "air_conditioner",
  burner: (c) => ["onoff_boiler", "modulating_boiler", "pellet_boiler"].includes(c.src),
  heat_pump: (c) => c.src === "heat_pump", electric: (c) => ["electric_heater", "electric_boiler", "storage_heater"].includes(c.src),
  storage: (c) => c.src === "storage_heater", district: (c) => c.src === "district_heating", pellet: (c) => c.src === "pellet_boiler",
  water: WATER, floor: (c) => c.sys.startsWith("floor") || c.sys.startsWith("mixed"), radiator: (c) => c.sys.startsWith("radiator") || c.sys.startsWith("mixed"),
  fan_coil: (c) => c.sys === "fan_coil", zone: (c) => c.role === "zone", standalone: (c) => c.role === "standalone",
  trv: (c) => !!ENTS(c.d, "room_trvs") || c.sys === "radiator_trv", cooling: (c) => !!c.d.config?.floor_cooling,
  load: (c) => !!c.d.config?.load_limit_kw, power_signal: (c) => !!ENT(c.d, "power_available_entity"),
  rooms: (c) => !!ENTS(c.d, "room_sensors") || !!ENTS(c.d, "room_trvs"),
};
const LIMIT_FROM = { manual: "kézi / manual", covering: "burkolat és szenzor (mélyebb szenzornál becslés) / covering and probe (estimate for a deeper probe)", electric: "elektromos alapérték 27 °C / electric default", water: "vizes padló alapértéke 29 °C / water floor default" };
const INFO = [
  // HC controller
  ["reason", "hc", "Döntés", "Decision", (d) => d.decision?.reason, "reason", []],
  ["demand", "hc", "Igény", "Demand", (d) => d.decision?.demand, "pct", []],
  ["output", "hc", "Kimenet", "Output", (d) => d.decision?.output, "onoff", []],
  ["limited", "hc", "Korlátozta", "Limited by", (d) => d.decision?.limited_by, "limited", []],
  ["target", "hc", "Cél", "Target", (d) => d.decision?.target, "deg", []],
  ["preset", "hc", "Preset", "Preset", (d) => d.presets?.current, "text", []],
  ["manual", "hc", "Kézi cél eddig", "Manual until", (d) => (d.decision?.manual ? d.decision?.manual_until : null), "time", []],
  ["mode", "hc", "Üzemmód", "Mode", (d) => d.mode, "mode", []],
  ["season", "hc", "Fűtési szezon", "Heating season", (d) => d.live?.season_on, "onoff", []],
  ["fault", "hc", "Hiba", "Fault", (d) => (d.decision?.fault ? true : null), "bool", []],
  ["actual", "hc", "Valós fűtés", "Actual heating", (d) => d.actual, "onoff", ["relay"]],
  ["pid_k", "hc", "PID kp / ki / kd", "PID kp / ki / kd", (d) => (CA(d, "kp") != null ? `${CA(d, "kp")} / ${CA(d, "ki")} / ${CA(d, "kd")}` : null), "text", ["pid"]],
  ["pid_i", "hc", "PID integrál", "PID integral", (d) => CA(d, "pid_i"), "num", ["pid"]],
  ["tpi", "hc", "TPI belső / külső", "TPI int / ext", (d) => (CA(d, "tpi_coef_int") != null ? `${CA(d, "tpi_coef_int")} / ${CA(d, "tpi_coef_ext")}` : null), "text", ["tpi"]],
  ["tpi_off", "hc", "TPI eltolás", "TPI offset", (d) => CA(d, "tpi_offset"), "num", ["tpi"]],
  ["cycle", "hc", "Ciklus kezdete", "Cycle start", (d) => g(d, "state.pwm.cycle_start"), "time", ["relay"]],
  ["hyst", "hc", "Hiszterézis", "Hysteresis", (d) => CA(d, "onoff_hysteresis"), "deg", ["onoff"]],
  ["curve_i", "hc", "Görbe integrál", "Curve integral", (d) => g(d, "state.curve.integral"), "num", ["curve"]],
  ["learn", "hc", "Tanult utómelegedés", "Learned after-heat", (d) => g(d, "live.learned.afterheat"), "deg", ["relay"]],
  // the fast catch-up, the measured answer of the room, a timing suggestion
  ["catchup", "hc", "Gyors felzárkózás", "Fast catch-up", (d) => catchupText(d.decision?.details?.catchup), "text", ["relay"]],
  ["catchup_mode", "hc", "Felzárkózás köre", "Catch-up circuit", (d) => catchupModeText(d.decision?.details?.catchup_mode), "text", ["relay"]],
  ["guard", "hc", "Helyi védő", "Local guard", (d) => guardText(d.decision?.details?.guard), "text", ["relay"]],
  ["response", "hc", "Mért válasz a fűtésre", "Measured answer to heating", (d) => responseText(d.live?.response), "text", ["relay"]],
  ["timing", "hc", "Időzítési javaslat", "Timing suggestion", (d) => timingText(d.live?.timing), "text", ["relay"]],
  ["load", "hc", "Terhelés (kW)", "Load (kW)", (d) => (d.live?.load ? `${d.live.load.load_used_kw} / ${d.live.load.load_limit_kw}` : null), "text", ["load"]],
  // outside
  ["out", "outdoor", "Kint", "Outdoor", (d) => d.inputs?.outdoor?.value, "deg", []],
  ["out_age", "outdoor", "Mérés kora", "Reading age", (d) => (d.inputs?.outdoor?.value != null ? d.inputs.outdoor.age_s : null), "age", []],
  ["out_avg", "outdoor", "24 órás átlag", "24 h average", (d) => d.inputs?.outdoor_avg, "deg", []],
  ["need", "outdoor", "Hőigény", "Heat need", (d) => d.decision?.heat_need_kw, "kw", []],
  ["loss", "outdoor", "Hőveszteség", "Heat loss", (d) => d.live?.loss_kw_per_k, "kwk", []],
  // inside
  ["in", "indoor", "Bent", "Indoor", (d) => d.inputs?.indoor?.value ?? d.decision?.indoor, "deg", []],
  ["in_age", "indoor", "Mérés kora", "Reading age", (d) => (d.inputs?.indoor?.value != null ? d.inputs.indoor.age_s : null), "age", []],
  ["in_target", "indoor", "Cél", "Target", (d) => d.decision?.target, "deg", []],
  ["presence", "indoor", "Jelenlét", "Presence", (d) => d.inputs?.presence, "text", []],
  ["window", "indoor", "Ablak", "Window", (d) => d.inputs?.window_open, "open", []],
  ["hum", "indoor", "Páratartalom", "Humidity", (d) => d.inputs?.humidity?.value, "pctv", []],
  ["dew", "indoor", "Harmatpont", "Dew point", (d) => d.decision?.details?.dew_point, "deg", ["cooling"]],
  ["zone_door", "indoor", "Zóna ajtó", "Zone door", (d) => CA(d, "zone_door_open"), "open", []],
  ["call", "indoor", "Fali termosztát kér", "Wall thermostat asks", (d) => (ENT(d, "demand_entity") ? ({ true: "be / on", false: "ki / off" }[d.inputs?.call] ?? "ismeretlen / unknown") : null), "text", ["relay"]],
  ["contact_lost", "indoor", "Érintkező elveszett: helyiséghőmérő szerint", "Contact lost: by the room thermometer", (d) => d.decision?.details?.contact_lost || null, "bool", ["relay"]],
  ["tsource", "indoor", "Célhő forrás", "Target source", (d) => ENT(d, "target_source_entity")?.temperature ?? ENT(d, "target_source_entity")?.state, "text", []],
  // heat source
  ["relay", "source", "Relé", "Relay", (d) => ENT(d, "actuator_entity")?.state, "state", ["relay"]],
  ["flow_set", "source", "Előremenő cél", "Flow setpoint", (d) => d.decision?.flow_setpoint, "deg", ["curve"]],
  ["flow_ent", "source", "Alapjel entitás", "Setpoint entity", (d) => ENT(d, "flow_setpoint_entity")?.state, "state", ["curve"]],
  ["enable", "source", "Fűtés engedély", "Heat enable", (d) => ENT(d, "heat_enable_entity")?.state, "state", ["curve"]],
  ["ext", "source", "Külső termosztát", "External thermostat", (d) => { const e = ENT(d, "external_climate"); return e ? `${e.state} → ${e.temperature ?? "?"} °C` : null; }, "text", ["external"]],
  // the managed thermostat (external / AC control)
  ["managed", "source", "Kezelt termosztát (integráció)", "Managed thermostat (integration)", (d) => (d.managed ? `${d.managed.adapter_name} · ${d.managed.platform || "?"}` : null), "text", ["external"]],
  ["sup_paused", "source", "HC felügyelet szünetel", "HC supervision paused", (d) => d.managed?.paused, "onoff", ["external"]],
  ["managed_off", "source", "Kézzel kikapcsolva", "Switched off by hand", (d) => (d.managed?.managed_off ? true : null), "bool", ["external"]],
  ["adopted", "hc", "Átvett kézi cél", "Adopted manual target", (d) => d.managed?.adopted?.target, "deg", ["external"]],
  ["actual_ext", "source", "Valós fűtés (hvac_action)", "Actual heating (hvac_action)", (d) => d.actual, "onoff", ["external"]],
  ["flame", "source", "Láng", "Flame", (d) => ENT(d, "flame_entity")?.state, "state", []],
  ["power", "source", "Áramfelvétel", "Power draw", (d) => { const e = ENT(d, "boiler_power_entity"); return e ? `${e.state} ${e.unit || ""}` : null; }, "text", []],
  ["health", "source", "Állapot", "Health", (d) => d.health?.state, "text", ["relay"]],
  ["starts", "source", "Indítás / óra", "Starts / hour", (d) => d.health?.starts_last_hour, "num", ["relay"]],
  ["ign", "source", "Gyújtás ideje", "Ignition", (d) => d.health?.last_ignition_s, "sec", ["burner"]],
  ["burn", "source", "Átlagos futás", "Average run", (d) => d.health?.average_burn_min, "min", ["relay"]],
  ["uncmd", "source", "Futás parancs nélkül", "Run without command", (d) => d.health?.burn_without_relay_min || null, "min", ["relay"]],
  ["hp_mode", "source", "Leolvaszt / melegvíz", "Defrost / hot water", (d) => d.decision?.details?.hp_mode, "text", ["heat_pump"]],
  ["defrost", "source", "Leolvasztás jel", "Defrost signal", (d) => ENT(d, "hp_defrost_entity")?.state, "state", ["heat_pump"]],
  ["dhw", "source", "Melegvíz jel", "Hot water signal", (d) => ENT(d, "hp_dhw_entity")?.state, "state", ["heat_pump"]],
  ["ret", "source", "Visszatérő", "Return", (d) => d.inputs?.return_temp?.value, "deg", ["district"]],
  ["ret_max", "source", "Visszatérő-korlát", "Return limit", (d) => d.config?.return_max || null, "deg", ["district"]],
  ["pwr_av", "source", "Vezérelt áram", "Controlled power", (d) => d.inputs?.power_available, "onoff", ["power_signal"]],
  ["cool_mode", "source", "Hűtés üzemmód", "Cooling mode", (d) => ENT(d, "cool_mode_entity")?.state, "state", ["cooling"]],
  // storage heater (unit itself)
  ["ch_frac", "storage", "Töltés", "Charge", (d) => d.decision?.details?.charge_fraction, "pct", ["storage"]],
  ["ch_win", "storage", "Töltési ablak", "Charge window", (d) => (d.decision?.details?.charge_start ? `${d.decision.details.charge_start}–${d.decision.details.charge_end}` : null), "text", ["storage"]],
  ["ch_why", "storage", "Töltés állapota", "Charge state", (d) => d.decision?.details?.charge_why, "text", ["storage"]],
  ["disch", "storage", "Kisütés", "Discharge", (d) => d.decision?.details?.discharge, "onoff", ["storage"]],
  ["st_pwr", "storage", "Vezérelt áram", "Controlled power", (d) => d.inputs?.power_available, "onoff", ["storage", "power_signal"]],
  // AC / room unit
  ["ac_hvac", "unit", "Üzemmód", "HVAC", (d) => d.decision?.external?.hvac, "text", ["ac"]],
  ["ac_set", "unit", "Beállított cél", "Unit setpoint", (d) => d.decision?.external?.target, "deg", ["ac"]],
  ["ac_aim", "unit", "Valódi cél", "Aim", (d) => d.decision?.details?.aim, "deg", ["ac"]],
  ["ac_unit", "unit", "Beltéri mérés", "Unit reading", (d) => d.inputs?.unit_temp, "deg", ["ac"]],
  ["ac_off", "unit", "Eltolás", "Offset", (d) => d.decision?.details?.offset, "num", ["ac"]],
  ["ac_int", "unit", "Integrál", "Integral", (d) => d.decision?.details?.integral, "num", ["ac"]],
  ["ac_assist", "unit", "Segít a háznak", "Assists the house", (d) => d.decision?.details?.assist, "bool", ["ac"]],
  ["heater", "unit", "Relé", "Relay", (d) => ENT(d, "actuator_entity")?.state, "state", ["electric", "relay"]],
  ["heater_pw", "unit", "Áramfelvétel", "Power draw", (d) => { const e = ENT(d, "boiler_power_entity"); return e ? `${e.state} ${e.unit || ""}` : null; }, "text", ["electric"]],
  ["heater_load", "unit", "Terhelés (kW)", "Load (kW)", (d) => (d.live?.load ? `${d.live.load.load_used_kw} / ${d.live.load.load_limit_kw}` : null), "text", ["load"]],
  // emitters
  // a zone in mixing circuits gets their water – their given-out targets, not the zone's own flow request
  ["mix_targets", "emitter", "Keverőkör előremenő célja", "Mixing circuit flow target", (d) => (d.circuits || []).map((q) => `${q.title}: ${q.target != null ? `${Number(q.target).toFixed(1)} °C` : "–"}`).join("; ") || null, "text", ["zone"]],
  ["flow_req", "emitter", "Kért előremenő", "Flow request", (d) => ((d.circuits || []).length ? null : CA(d, "flow_request")), "deg", ["zone"]],
  ["valve_fb", "emitter", "Szelep visszajelzés", "Valve feedback", (d) => ENT(d, "valve_feedback_entity")?.state, "state", ["zone"]],
  ["exercise", "emitter", "Következő szelepmozgatás", "Next valve exercise", (d) => CA(d, "valve_exercise_next"), "time", ["zone"]],
  ["trv_heads", "emitter", "Szelepfej", "TRV head", (d) => (ENTS(d, "room_trvs") || []).map((e) => `${e.name}: ${e.current_temperature ?? "?"} → ${e.temperature ?? "?"} °C`).join("; ") || null, "text", ["trv"]],
  ["trv_src", "emitter", "Fej hőmérője", "Head thermometer", (d) => trvSources(d).join("; ") || null, "text", ["trv"]],
  ["trv_rooms", "emitter", "Helyiségek célja", "Room targets", (d) => Object.entries(d.rooms?.trv || {}).map(([r, v]) => `${r} ${v.target} (${sgn(v.offset)})`).join("; ") || null, "text", ["trv"]],
  ["trv_cal", "emitter", "Kalibrálás", "Calibration", (d) => Object.values(d.rooms?.trv || {}).flatMap((r) => Object.entries(r.heads || {}).map(([h, v]) => `${h.split(".")[1]} ${sgn(v.calibration)}`)).join("; ") || null, "text", ["trv"]],
  ["advice", "emitter", "Helyiségek eltérése", "Room deviation", (d) => (d.rooms?.advice || []).map((a) => `${a.room} ${sgn(a.deviation)} (${a.advice})`).join("; ") || null, "text", ["rooms"]],
  ["asking", "emitter", "Igénylő helyiségek", "Rooms asking", (d) => (d.rooms?.asking || []).join(", ") || null, "text", ["trv"]],
  // floor
  ["floor_t", "floor", "Padló", "Floor", (d) => d.inputs?.floor?.value ?? d.decision?.details?.floor, "deg", ["floor"]],
  ["floor_age", "floor", "Mérés kora", "Reading age", (d) => (d.inputs?.floor?.value != null ? d.inputs.floor.age_s : null), "age", ["floor"]],
  ["floor_max", "floor", "Padlóhőfok-limit", "Floor limit", (d) => d.live?.floor_limit?.value || d.config?.floor_max || null, "deg", ["floor"]],
  ["floor_limit_from", "floor", "Limit forrása", "Limit from", (d) => LIMIT_FROM[d.live?.floor_limit?.from] ?? null, "text", ["floor"]],
  ["floor_cover", "floor", "Burkolat / szenzor helye", "Covering / probe", (d) => (d.config?.floor_covering && d.config.floor_covering !== "none" ? `${d.config.floor_covering} / ${d.config.floor_probe}` : null), "text", ["floor"]],
  ["floor_why", "floor", "Limit oka", "Limit reason", (d) => d.decision?.details?.floor_why, "text", ["floor"]],
  ["floor_temper", "floor", "Padlótemperálás", "Floor tempering", (d) => d.live?.floor_temper_on, "onoff", ["floor", "relay"]],
  ["floor_target", "floor", "Padló célja", "Floor target", (d) => d.decision?.details?.floor_target, "deg", ["floor"]],
  ["temper_offset", "floor", "Temperálás eltérése", "Tempering offset", (d) => (d.config?.floor_temper ? d.live?.floor_limit?.temper_offset : null), "deg", ["floor", "relay"]],
  ["floor_fallback", "floor", "Hőmérő nélkül a padló szerint", "No room thermometer: by the floor", (d) => d.decision?.details?.floor_fallback || null, "bool", ["floor", "relay"]],
  ["safe", "floor", "Biztonságos víz", "Safe water", (d) => d.decision?.details?.safe_flow, "deg", ["floor", "cooling"]],
  ["cool_why", "floor", "Hűtés leállás oka", "Cooling stop", (d) => d.decision?.details?.why, "text", ["floor", "cooling"]],
  // fan coil
  ["fan_pct", "fan", "Ventilátor", "Fan", (d) => d.decision?.details?.fan_pct, "pctv", ["fan_coil"]],
  ["fan_why", "fan", "Ventilátor állapota", "Fan state", (d) => d.decision?.details?.fan_why, "text", ["fan_coil"]],
  ["coil", "fan", "Hőcserélő", "Coil", (d) => d.inputs?.coil?.value, "deg", ["fan_coil"]],
  ["fan_ent", "fan", "Ventilátor entitás", "Fan entity", (d) => { const e = ENT(d, "fan_entity"); return e ? `${e.state}${e.percentage != null ? " " + e.percentage + " %" : ""}` : null; }, "text", ["fan_coil"]],
];

// which thermometer each TRV head works by – its own one, or an external one (with its reading)
const TRV_HEAD_HU = { hu: "saját hőmérő (nincs kalibrálás)", en: "own thermometer (no calibration)" };
let PANEL_LANG = "en";  // set at every render (English until the viewer's language is known)

const _n = (v, p = 1) => (v == null ? "–" : (PANEL_LANG === "hu" ? Number(v).toFixed(p).replace(".", ",") : Number(v).toFixed(p)));
function catchupText(c) {
  if (!c) return null;
  return PANEL_LANG === "hu"
    ? `teljes ciklus – ${c.since_min} perce ${_n(c.gap, 2)} °C-kal a cél alatt (vége ${_n(c.release, 2)} °C-nál)`
    : `whole cycle – ${_n(c.gap, 2)} °C below the target for ${c.since_min} min (ends at ${_n(c.release, 2)} °C)`;
}
// the local guard next to the relay
function guardText(g) {
  if (!g) return null;
  const hu = PANEL_LANG === "hu";
  const m = { normal: hu ? "a HC vezérel" : "HC controls", grace: hu ? "türelmi idő (nincs bérlet)" : "grace (no lease)",
    fallback: hu ? "A VÉDŐ VEZÉREL" : "THE GUARD CONTROLS", nosensor: hu ? "A VÉDŐ VEZÉREL, hőmérő nélkül" : "THE GUARD CONTROLS, no thermometer",
    handback: hu ? "visszaadás folyamatban" : "handing back", safety: hu ? "ÉLETVÉDELMI LÁNC NYITVA – KI" : "LIFE-SAFETY CHAIN OPEN – OFF", unreachable: hu ? "NEM ÉRHETŐ EL" : "UNREACHABLE" }[g.mode] || (hu ? "még nincs válasz" : "no answer yet");
  const parts = [m];
  if (g.temp != null) parts.push(`${hu ? "helyi hőmérő" : "local thermometer"} ${_n(g.temp, 1)} °C`);
  if (g.fallback_sp != null) parts.push(`${hu ? "tartalék cél" : "fallback target"} ${_n(g.fallback_sp, 1)} °C`);
  if (g.lease_left_s != null) parts.push(`${hu ? "bérlet" : "lease"} ${Math.round(g.lease_left_s / 60)} ${hu ? "perc" : "min"}`);
  if (g.error) parts.push(`${hu ? "hiba" : "error"}: ${g.error}`);
  return parts.join(" · ");
}
// the low-temperature catch-up – circuit, classification, thresholds in use, wait, last exit
function catchupModeText(m) {
  if (!m) return null;
  const hu = PANEL_LANG === "hu";
  const kind = m.kind === "floor" ? (hu ? "padló" : "floor") : m.kind === "radiator" ? (hu ? "radiátor" : "radiators") : null;
  const mode = m.mode === "low" ? (hu ? "alacsony hőfokú" : "low-temperature")
    : m.mode === "normal" ? (hu ? "normál" : "normal") : (hu ? "nincs köradat" : "no circuit data");
  const flow = m.flow != null ? `, ${hu ? "kért" : "asks"} ${_n(m.flow, 1)} °C` : "";
  const parts = [`${mode}${kind ? ` (${kind}${flow})` : ""}`];
  if (m.pending) parts.push(hu ? `→ ${m.pending === "low" ? "alacsony hőfokú" : "normál"} ${m.pending_min} perce` : `→ ${m.pending} for ${m.pending_min} min`);
  parts.push(hu ? `küszöb ${_n(m.gap, 1)} °C, ${m.after_min} perc után, vége ${_n(m.release, 2)} °C`
               : `threshold ${_n(m.gap, 1)} °C after ${m.after_min} min, ends at ${_n(m.release, 2)} °C`);
  parts.push(m.active ? (hu ? "felzárkózás aktív" : "catch-up on")
    : m.waiting_min != null ? (hu ? `várakozik ${m.waiting_min} perce` : `waiting for ${m.waiting_min} min`)
    : (hu ? "nem aktív" : "off"));
  if (m.last_exit) {
    const why = { release: hu ? "elérte" : "reached", target: hu ? "célváltás" : "new target", yield: hu ? "más forrás" : "other source", paused: hu ? "szünet" : "paused" }[m.last_exit.why] || m.last_exit.why;
    const at = (m.last_exit.at || "").slice(11, 16);
    parts.push(hu ? `utolsó kilépés ${at}: ${why}` : `last exit ${at}: ${why}`);
  }
  return parts.join(" · ");
}
function responseText(r) {
  const v = r?.values || {};
  if (!Object.keys(v).length) return PANEL_LANG === "hu" ? "még nincs tiszta futás (≥ 10 perc)" : "no clean run yet (≥ 10 min)";
  const hu = PANEL_LANG === "hu", parts = [];
  if (v.delay_min != null) parts.push(hu ? `melegedés ${_n(v.delay_min, 0)} perc után` : `warms after ${_n(v.delay_min, 0)} min`);
  if (v.rise_c_h != null) parts.push(`+${_n(v.rise_c_h, 2)} °C/h`);
  if (v.afterheat_c != null) parts.push(hu ? `utánfűtés +${_n(v.afterheat_c, 2)} °C (${_n(v.afterheat_min, 0)} perc)` : `after-heat +${_n(v.afterheat_c, 2)} °C (${_n(v.afterheat_min, 0)} min)`);
  if (v.cool_c_h != null) parts.push(hu ? `hűlés ${_n(v.cool_c_h, 2)} °C/h` : `cooling ${_n(v.cool_c_h, 2)} °C/h`);
  const n = Math.max(0, ...Object.values(r.samples || {}));
  return `${parts.join(" · ")} (${n} ${hu ? "mérés" : "samples"})`;
}
function timingText(t) {
  if (!t) return null;
  const hu = PANEL_LANG === "hu";
  return hu
    ? `a szelepnyitás a ciklus ${t.lost_pct}%-a – javasolt ciklus ${_n(t.cycle_s / 60, 0)} perc, minimális futás ${_n(t.min_on_s / 60, 0)} perc${t.floor ? " (padló)" : ""}`
    : `the valve opening is ${t.lost_pct} % of the cycle – suggested cycle ${_n(t.cycle_s / 60, 0)} min, minimum run ${_n(t.min_on_s / 60, 0)} min${t.floor ? " (floor)" : ""}`;
}
function trvSources(d, lang) {
  const hu = (lang || PANEL_LANG) === "hu";
  const names = Object.fromEntries((ENTS(d, "room_trvs") || []).map((e) => [e.entity_id, e.name]));
  return Object.values(d?.rooms?.trv || {}).flatMap((r) => Object.entries(r.heads || {}).map(([h, v]) => {
    const src = v.sensor;
    const own = !src || src === "head";
    const label = own ? TRV_HEAD_HU[hu ? "hu" : "en"] : (v.sensor_name || [].concat(src).join(", ")) + (v.sensor_temp != null ? ` (${v.sensor_temp} °C)` : "");
    return `${names[h] || h}: ${label}`;
  }));
}

// ------------------------------------------------------------------------------------------------------------------
class HcInfoPanel extends HTMLElement {
  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (this._house) this._theme();
    if (first) this._start();
  }
  set narrow(v) { this._narrow = v; }
  // opened as /hc-info?entity=climate.x (the dial card's "i" button): show that thermostat's instance
  set route(r) { this._route = r; if (this._list) this._fromUrl(); }
  async _fromUrl() {
    const entity = new URLSearchParams(location.search).get("entity");
    if (!entity || entity === this._urlEntity || !this._hass) return false;
    this._urlEntity = entity;
    try {
      const d = await this._hass.callWS({ type: "hc_thermostat/info", entity_id: entity });
      this._sel = d.entry_id; this._trv = d.via_trv || null; this._room = d.via_room || null; this._d = d; this._scrollPick = true;
      this._selKey = this._trv ? `trv:${this._trv}` : this._room ? `room:${this._room}` : null;
      if (this._room) this._open.room = true;
      await this._load();  // with its house (host and members)
      return true;
    } catch (e) { return false; }
  }
  set panel(v) { this._panel = v; }
  // the running HC version in the header – from the panel's config, else the module's ?v=
  _ver() {
    const v = this._panel?.config?.version;
    if (v) return String(v);
    try { return new URL(import.meta.url).searchParams.get("v") || ""; } catch (e) { return ""; }
  }

  // the viewer's language (profile setting first); unknown -> English
  get _t() { return String(this._hass?.locale?.language || this._hass?.language || "en").startsWith("hu") ? T.hu : T.en; }
  get _hu() { return this._t === T.hu; }

  // own font: Home Assistant's bundled Roboto under a name of its own (a phone-wide font cannot swap it); @font-face
  // does not work inside a shadow root, hence the document head
  static _fonts() {
    if (document.getElementById("hc-info-fonts")) return;
    const st = document.createElement("style");
    st.id = "hc-info-fonts";
    st.textContent = [[300, "Light"], [400, "Regular"], [500, "Medium"], [700, "Bold"]].map(([w, n]) =>
      `@font-face{font-family:"HC Info Roboto";font-style:normal;font-weight:${w};font-display:swap;src:url("/static/fonts/roboto/Roboto-${n}.woff2") format("woff2");}`).join("");
    document.head.appendChild(st);
  }

  connectedCallback() {
    HcInfoPanel._fonts();
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._timer = setInterval(() => this._load(), 5000);
    // a phone held upright scrolls the drawing sideways; turned on its side the drawing fills the screen
    if (!this._mq && window.matchMedia) {
      this._mq = { up: window.matchMedia("(max-width: 1000px) and (orientation: portrait)"),
        side: window.matchMedia("(orientation: landscape) and (max-height: 520px)") };
      this._mqOn = () => this._render();
      for (const m of Object.values(this._mq)) m.addEventListener?.("change", this._mqOn);
    }
    if (!this._esc) {
      this._esc = (e) => { if (e.key === "Escape" && this._fs) { this._fs = false; this._render(); } };
      window.addEventListener("keydown", this._esc);
    }
    if (this._hass) this._start();
  }
  disconnectedCallback() {
    clearInterval(this._timer);
    if (this._mq) for (const m of Object.values(this._mq)) m.removeEventListener?.("change", this._mqOn);
    this._mq = null;
    if (this._esc) window.removeEventListener("keydown", this._esc);
    this._esc = null;
  }
  // the details beside the drawing (wide screens) – closed at first, then as last left
  get _sideOpen() {
    if (this._side == null) { try { this._side = localStorage.getItem("hc-info:side") || "closed"; } catch (e) { this._side = "closed"; } }
    return this._side === "open";
  }
  get _fsOn() { return !!this._fs || !!this._mq?.side?.matches; }

  async _start() {
    if (this._started) return;  // set hass and connectedCallback may both start it
    this._started = true;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    try {
      this._list = await this._hass.callWS({ type: "hc_thermostat/info_list" });
    } catch (e) { this._err = String(e?.message || e); this._list = []; }
    let saved = null;
    try { saved = localStorage.getItem("hc-info:entry"); } catch (e) { /* private mode */ }
    this._sel = (this._list.find((x) => x.entry_id === saved) || this._list[0])?.entry_id;
    this._open = this._open || { decision: true, presets: true, devices_in: true, devices_out: true, house_src: true, curve: true, hp_chart: true };
    try { this._view = localStorage.getItem("hc-info:view") || "house"; } catch (e) { this._view = "house"; }
    await OVP;
    await FPP;
    if (await this._fromUrl()) return;
    await this._load();
  }

  async _load() {
    if (!this._hass || !this._sel) { this._render(); return; }
    try {
      const d = await this._hass.callWS({ type: "hc_thermostat/info", entry_id: this._sel });
      // one house, several heat sources – the drawing is the host's, with every member of the house in it
      const hostId = d.house || ((d.house_members || []).length ? d.entry_id : null);
      let hd = null, members = [];
      if (hostId) {
        const info = (id) => (id === d.entry_id ? Promise.resolve(d) : this._hass.callWS({ type: "hc_thermostat/info", entry_id: id }).catch(() => null));
        hd = await info(hostId);
        members = (await Promise.all((hd?.house_members || []).map(info))).filter(Boolean);
      }
      // the heat pump target chart – the recorder's history, fetched at most every 5 minutes
      if (d.role === "hp_coord" && (this._hphId !== d.entry_id || !this._hphAt || Date.now() - this._hphAt > 300e3)) {
        this._hphId = d.entry_id; this._hphAt = Date.now();
        this._hph = await this._hass.callWS({ type: "hc_thermostat/hp_history", entry_id: d.entry_id, hours: 24 }).catch(() => null);
      }
      // the go-live checklist – asked at most once a minute (the local guard itself at most every 5 min)
      if (d.role !== "lite" && (this._rdId !== d.entry_id || !this._rdAt || Date.now() - this._rdAt > 60e3)) {
        this._rdId = d.entry_id; this._rdAt = Date.now();
        this._rd = await this._hass.callWS({ type: "hc_thermostat/readiness", entry_id: d.entry_id, language: this._hu ? "hu" : "en" }).catch(() => null);
      }
      // advice from the last days' numbers – asked at most every 30 minutes (the server caches it as well)
      if (d.role !== "lite" && (this._adId !== d.entry_id || !this._adAt || Date.now() - this._adAt > 1800e3)) {
        this._adId = d.entry_id; this._adAt = Date.now();
        this._ad = await this._hass.callWS({ type: "hc_thermostat/advice", entry_id: d.entry_id, language: this._hu ? "hu" : "en" }).catch(() => null);
      }
      this._d = d; this._hd = hd; this._members = members;
      this._err = null;
    } catch (e) { this._err = String(e?.message || e); }
    if (this._wk) return;  // the weekly editor is open – no refresh under the painting hand
    this._render();
    if (this._pendingKey) { const k = this._pendingKey; this._pendingKey = null; this._pickPart(k); }
  }

  // ---------------------------------------------------------------- formatting
  // a heat / energy quantity in kWh with its MJ beside it (1 kWh = 3.6 MJ; gas bills count in MJ)
  _kwh(v, dig = 1) {
    return v == null || Number.isNaN(Number(v)) ? "–" : `${this._num(v, dig)} kWh (${this._num(Number(v) * 3.6, 0)} MJ)`;
  }

  _num(v, dig = 1) {
    if (v == null || v === "" || Number.isNaN(Number(v))) return this._t.none;
    return Number(v).toLocaleString(this._hu ? "hu-HU" : "en-GB", { maximumFractionDigits: dig });
  }
  _deg(v) { return v == null ? this._t.none : `${this._num(v)} °C`; }
  _val(v) {
    const t = this._t;
    if (v === true) return t.yes;
    if (v === false) return t.no;
    if (v == null) return t.none;
    if (typeof v === "number") return this._num(v, 3);
    if (typeof v === "string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d/.test(v)) {
      const d = new Date(v);
      const today = new Date().toDateString() === d.toDateString();
      return today ? d.toLocaleTimeString(this._hu ? "hu-HU" : "en-GB") : d.toLocaleString(this._hu ? "hu-HU" : "en-GB");
    }
    if (Array.isArray(v)) return v.length ? v.map((x) => (typeof x === "object" ? JSON.stringify(x) : this._val(x))).join(", ") : t.none;
    if (typeof v === "object") return JSON.stringify(v);
    return String(v);
  }
  _age(s) {
    if (s == null) return "";
    return s < 90 ? `${Math.round(s)} ${this._t.sec}` : `${Math.round(s / 60)} ${this._t.min}`;
  }
  // the hydraulic diagram's depth – user | maint (only how much it tells; remembered per browser)
  _schDepth() {
    if (!this._depth) { try { this._depth = localStorage.getItem("hc-info:depth"); } catch (e) { /* private mode */ } }
    return this._depth === "maint" ? "maint" : "user";
  }
  _reason(r) {
    if (!r) return this._t.none;
    return (this._hu ? REASON.hu[r] : null) || (r.charAt(0).toUpperCase() + r.slice(1).replace(/_/g, " "));
  }
  _ent(key) { return this._d?.entities?.[key] || []; }
  // an entity's friendly name from the instance's configured entities (else the id)
  _ename(id) {
    for (const items of Object.values(this._d?.entities || {})) for (const it of items || []) if (it.entity_id === id) return it.name || id;
    return id;
  }
  // ---------------------------------------------------------------- rooms
  _roomKey() {
    if (this._room) return this._room;
    if (this._trv) return (this._d?.room_list || []).find((r) => (r.trvs || []).includes(this._trv))?.key || null;
    return null;
  }
  _roomData() { const k = this._roomKey(); return k ? (this._d?.room_list || []).find((r) => r.key === k) || null : null; }
  _roomRows(r) {
    const t = this._t, L = this._hu ? "hu" : "en", n = (id) => r.names?.[id] || id;
    const rows = [];
    const add = (k, v) => { if (v !== null && v !== undefined && v !== "") rows.push(`<tr><td class="k">${esc(k)}</td><td class="v">${v}</td></tr>`); };
    // the room's role – leading, TRV room, or watched (heated only through the boiler)
    add(t.r_role, esc(r.leading ? t.role_lead : r.trv ? t.role_trv : t.role_watch));
    add(t.r_temp, esc(this._deg(r.temperature)));
    add(t.r_target, `<b>${esc(this._deg(r.target))}</b>`);
    add(t.r_reason, esc(ROOM_REASON[L][r.reason] || r.reason || ""));
    if (!r.leading) add(t.r_house, esc(this._deg(r.house_target)));
    if (r.trv && !r.leading) add(t.r_mode, esc(r.mode === "own" ? `${t.own}: ${this._deg(r.own?.home)} / ${this._deg(r.own?.night)} (${r.own?.night_start}–${r.own?.night_end}) / ${this._deg(r.own?.away)}`
      : `${t.follow}${r.offset ? ` ${r.offset > 0 ? "+" : ""}${r.offset} °C` : ""}`));
    if ((r.presence_sources || []).length) add(t.r_presence, `${esc(PRESENCE[L][r.presence] || r.presence || "–")}${r.absent_since ? ` · ${esc(this._val(r.absent_since))}` : ""}
      <div class="eid">${esc(r.presence_sources.map(n).join(", "))} · ${esc(r.absent_min)} ${esc(t.min)} / −${esc(r.setback)} °C</div>`);
    add(t.r_sensors, esc((r.sensors || []).map(n).join(", ") || t.none));
    if ((r.windows || []).length) add(t.r_windows, `${esc(r.windows.map(n).join(", "))}${r.window ? ` · <b>${esc(t.open_now)}</b>` : ""}
      <div class="eid">${esc(r.trv && !r.leading ? t.win_own : t.win_boiler)}</div>`);
    if ((r.trvs || []).length) add(t.r_heads, r.trvs.map((h) => {
      const v = (r.heads || {})[h] || {};
      return `<div>${esc(n(h))}: ${esc(this._deg(v.head_temp))} → ${esc(this._deg(v.head_target))} · ${this._hu ? "kalibrálás" : "calibration"} ${esc(sgn(v.calibration))} (${esc(v.sensor === "head" ? (this._hu ? "saját" : "own") : Array.isArray(v.sensor) ? v.sensor.map(n).join(" + ") : (v.sensor_name || v.sensor || ""))})${v.plan ? ` · ${esc(v.plan)}` : ""}</div>`;
    }).join(""));
    const rm = r.measures || {}, M = MEASURE[L];
    if (rm.radiator) add(t.r_radiator, `${esc(this._deg(rm.radiator.temp))} · ${esc(M[rm.radiator.status] || rm.radiator.status || "")}${rm.radiator.cold_min ? ` (${esc(rm.radiator.cold_min)} ${esc(t.min)})` : ""}
      <div class="eid">${esc((r.radiators || []).map(n).join(", "))}</div>`);
    if (rm.humidity) add(t.r_humidity, `${this._hum(rm.humidity, M)}
      <div class="eid">${esc((r.humidity || []).map(n).join(", "))}</div>`);
    if (r.advice) add(t.r_advice, esc(r.advice.deviation == null ? `${r.advice.advice} (${r.advice.hours} h)`
      : `${r.advice.advice} (${sgn(r.advice.deviation)} °C, ${r.advice.hours} h)`));
    if (r.trv && !r.leading) add(t.r_demand, esc((r.demand_allowed ? t.yes : t.no) + (r.asking ? ` · ${t.asking_now}` : "")));
    if (r.entity_id) add(t.r_entity, `<span class="eid">${esc(r.entity_id)}</span>`);
    return `<table>${rows.join("")}</table>`;
  }
  _roomTable() {
    const t = this._t, L = this._hu ? "hu" : "en";
    return `<table>${(this._d.room_list || []).map((r) => `<tr><td class="k">${esc(r.name)}${r.leading ? " ★" : ""}</td>
      <td class="v">${esc(this._deg(r.temperature))} → <b>${esc(this._deg(r.target))}</b> · ${esc(ROOM_REASON[L][r.reason] || r.reason || "")}
      ${r.presence ? ` · ${esc(PRESENCE[L][r.presence] || r.presence)}` : ""}${(r.trvs || []).length ? ` · ${r.trvs.length} ${esc(t.trv)}` : ""}</td></tr>`).join("")}</table>`;
  }
  _st(key) {
    const e = this._ent(key)[0];
    if (!e) return null;
    const n = parseFloat(e.state);
    return { ...e, num: Number.isFinite(n) ? n : null };
  }

  // ---------------------------------------------------------------- generic tables
  _rows(obj, skip = []) {
    if (!obj || typeof obj !== "object") return `<div class="muted">${this._t.none}</div>`;
    const keys = Object.keys(obj).filter((k) => !skip.includes(k));
    if (!keys.length) return `<div class="muted">${this._t.none}</div>`;
    return `<table>${keys.map((k) => {
      const v = obj[k];
      if (v && typeof v === "object" && !Array.isArray(v) && Object.keys(v).length && Object.keys(v).length <= 40)
        return `<tr><th colspan="2" class="sub">${esc(this._key(k))}</th></tr><tr><td colspan="2" class="nest">${this._rows(v)}</td></tr>`;
      return `<tr><td class="k">${esc(this._key(k))}</td><td class="v">${esc(this._rowVal(k, v))}</td></tr>`;
    }).join("")}</table>`;
  }
  // a row label in the viewer's language (raw key when there is none)
  _key(k) { return (this._hu ? KEY_HU[k] : KEY_EN[k]) || k; }
  _rowVal(k, v) {
    // reasons, levels and modes in words; zone entity ids as their names
    if (REASON_KEYS.has(k) && typeof v === "string") return this._reason(v);
    const vm = VALS[this._hu ? "hu" : "en"][k];
    if (vm && typeof v === "string") return vm[v] || v;
    if (k === "layers_seen" && Array.isArray(v)) return v.map((x) => VALS[this._hu ? "hu" : "en"].stop_layer[x] || x).join(", ");
    if (NAME_LIST_KEYS.has(k) && Array.isArray(v)) return v.map((x) => this._ename(x)).join(", ") || this._t.none;
    if (k === "limited_by" && typeof v === "string") return LIMITED[this._hu ? "hu" : "en"][v] || v;
    if (ONOFF_KEYS.has(k) && typeof v === "boolean") return v ? this._t.on : this._t.off;
    return this._val(v);
  }
  // an entity state: on / off in the viewer's language, anything else as it is
  _state(s) { return s === "on" ? this._t.on : s === "off" ? this._t.off : s; }

  _section(id, title, body, icon) {
    const open = this._open[id];
    return `<details class="sec" data-sec="${id}" ${open ? "open" : ""}><summary><ha-icon icon="${icon}"></ha-icon>${esc(title)}</summary><div class="body">${body}</div></details>`;
  }

  // "why heating / why not" – a few plain lines above the technical decision (a TRV room: its own)
  _plain(rd) {
    const L = this._hu ? "hu" : "en";
    const s = (rd && rd[`summary_${L}`]) || (!rd ? this._d?.[`summary_${L}`] : null);
    if (!s) return "";
    const icon = { heating: "mdi:fire", idle: "mdi:fire-off", paused: "mdi:pause-circle-outline", waiting: "mdi:timer-sand",
                   fault: "mdi:alert-circle-outline", off: "mdi:power", cooling: "mdi:snowflake" }[s.state] || "mdi:information-outline";
    const title = this._hu ? "Miért fűt / miért nem?" : "Why heating / why not?";
    return `<div class="plain ${esc(s.state)}"><div class="plain-t">${esc(title)}</div>
      <div class="plain-h"><ha-icon icon="${icon}"></ha-icon>${esc(s.headline)}</div>
      ${s.note ? `<div class="plain-n">${esc(s.note)}</div>` : ""}
      <ul>${(s.lines || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`;
  }

  // the go-live checklist, the blockers first; nothing here switches or goes live
  _advice() {
    const lines = String(this._ad?.text || "").split("\n").filter((l) => l.trim()).map((l) => `<li>${esc(l.replace(/^- /, ""))}</li>`).join("");
    const note = this._hu ? "Csak javaslat – a HC magától semmit nem állít át. Átvenni: Beállítás → „Mire törekedjen a fűtés?” vagy „Ajánlott beállítások”."
                          : "Advice only – HC changes nothing by itself. To adopt: Configure → \"What should the heating aim for?\" or \"Recommended settings\".";
    return `<ul>${lines}</ul><div class="muted">${esc(note)}</div>`;
  }

  _ready() {
    const r = this._rd || {}, L = r.levels || {};
    const mark = { block: "⛔", warn: "⚠️", info: "💡", ok: "✅" };
    const rows = (r.items || []).map((i) => `<tr class="rd ${esc(i.level)}"><td class="k">${mark[i.level] || ""} ${esc(L[i.level] || i.level)}</td>
      <td class="v"><b>${esc(i.title)}</b>${i.fix ? `<div class="eid">${esc(i.fix)}</div>` : ""}</td></tr>`).join("");
    const note = this._d?.mode === "active"
      ? (this._hu ? "Élesen fut – a lista csak tájékoztat, semmit nem kapcsol vissza." : "Live – the list only informs, it switches nothing back.")
      : (this._hu ? "Élesítés: Beállítások → Eszközök és szolgáltatások → HC Thermostat → Beállítás → Élesítés. Akadály esetén az élesítés nem megy át."
                  : "Going live: Settings → Devices & services → HC Thermostat → Configure → Go live. A blocker stops it.");
    return `<table>${rows}</table><div class="muted">${esc(note)}</div>`;
  }

  _devices(out) {
    const ents = this._d?.entities || {};
    const keys = Object.keys(ents).filter((k) => OUT_KEYS.includes(k) === out);
    if (!keys.length) return `<div class="muted">${this._t.none}</div>`;
    return `<table>${keys.map((k) => ents[k].map((e, i) => `<tr><td class="k">${i ? "" : esc(this._hu ? (KEY_HU[k] || k) : k)}</td>
      <td class="v"><b>${esc(this._state(e.state) ?? "?")}${e.unit ? " " + esc(e.unit) : ""}</b>
      ${e.current_temperature != null ? ` · ${esc(this._deg(e.current_temperature))}` : ""}${e.temperature != null ? ` → ${esc(this._deg(e.temperature))}` : ""}
      ${e.hvac_action ? ` · ${esc(e.hvac_action)}` : ""}${e.percentage != null ? ` · ${esc(e.percentage)} %` : ""}
      <div class="eid">${esc(e.name)} · ${esc(e.entity_id)}</div></td></tr>`).join("")).join("")}</table>`;
  }

  // what the measurements give
  _measures() {
    const d = this._d, m = d.measures || {}, L = this._hu ? "hu" : "en", M = MEASURE[L], t = this._t;
    const rows = [];
    const add = (k, v) => rows.push(`<tr><td class="k">${esc(k)}</td><td class="v">${v}</td></tr>`);
    for (const key of ["pressure", "flow_temp", "return_temp", "delta_t", "modulation", "flue_temp", "fuel_level", "core_temp", "fault_code", "source_state", "hot_water"]) {
      if (!(key in m)) continue;
      const [label, unit] = M[key], v = m[key];
      add(label, esc(typeof v === "boolean" ? (v ? t.yes : t.no) : typeof v === "number" ? `${this._num(v)}${unit ? " " + unit : ""}` : (v ?? t.none)));
    }
    if (m.runs) {
      const r = m.runs;
      add(M.starts, esc(`${M.today} ${r.starts_today} · ${M.week} ${r.starts_week} · ${M.season} ${r.starts_season} · ${M.last_hour} ${r.starts_last_hour}`));
      add(M.hours, esc(`${M.today} ${this._num(r.hours_today, 2)} h · ${M.week} ${this._num(r.hours_week)} h · ${M.season} ${this._num(r.hours_season)} h`));
    }
    if (m.cop) {
      const c = m.cop;
      add(M.cop, `<b>${esc(this._num(c.cop_today, 2))}</b> ${esc(M.today)} · ${esc(this._num(c.cop_week, 2))} ${esc(M.week)} · ${esc(this._num(c.cop_season, 2))} ${esc(M.season)}
        <div class="eid">${esc(M.today)}: ${esc(M.heat)} ${esc(this._kwh(c.heat_today_kwh))}, ${esc(M.powerin)} ${esc(this._kwh(c.power_today_kwh))}</div>`);
    }
    if (m.humidity) add(M.humidity, this._hum(m.humidity, M));
    const probs = d.measure_problems || [];
    if (probs.length) add(M.problems, probs.map((p) => {
      const [code, room] = p.split(":");
      return `<b>${esc(M.p[code] || code)}${room ? ` – ${esc(room)}` : ""}</b>`;
    }).join("<br>"));
    for (const r of d.room_list || []) {
      const rm = r.measures;
      if (!rm) continue;
      const bits = [];
      if (rm.radiator) bits.push(`${t.r_radiator} ${this._deg(rm.radiator.temp)} (${M[rm.radiator.status] || rm.radiator.status || "–"})`);
      if (rm.humidity) bits.push(`${this._num(rm.humidity.value)} %${rm.humidity.surface_rh != null ? ` (${M.surface} ${this._num(rm.humidity.surface_rh)} %)` : ""}${rm.humidity.risk ? `, ${M.risk[rm.humidity.risk]}` : ""}`);
      add(r.name, esc(bits.join(" · ")));
    }
    return rows.length ? `<table>${rows.join("")}</table>` : `<div class="muted">${esc(M.none)}</div>`;
  }

  // humidity, dew point, the coldest surface and the mould risk
  _hum(h, M) {
    const surf = h.surface_rh != null
      ? ` · ${esc(M.surface)} ${esc(this._deg(h.surface_temp))} / ${esc(this._num(h.surface_rh))} % · ${esc(M.limit)} ${esc(this._num(h.rh_limit))} %`
      : "";
    return `${esc(this._num(h.value))} % · ${esc(M.dew)} ${esc(this._deg(h.dew_point))}${surf}${h.risk ? ` · <b>${esc(M.risk[h.risk])}</b>` : ""}`;
  }

  // the house model – loss factor, free heat, time constant and what uses them
  _houseModel() {
    const d = this._d || {}, h = d.live?.house, c = d.config || {}, hu = this._hu;
    if (!h) return `<div class="muted">${esc(this._t.none)}</div>`;
    const T = hu
      ? { loss: "Hőveszteség-tényező (H)", gains: "Szabad hő", balance: "Egyensúlyi pont", fit: "Illesztett egyenes", tau: "Időállandó (τ)",
          cap: "Tárolt hő fokonként (τ × H)", opt: "Optimális indítás", hold: "Kivárás célcsökkenés előtt", frsi: "Penész: fRsi",
          src: { fit: "tanult egyenes", manual: "kézi", ratio: "egyszerű arány (még kevés vagy egyforma nap)", learned: "tanult" },
          days: "nap", stretches: "szakasz", on: "be", off: "ki", running: "fut", until: "eddig", need: "kell", up: "legfeljebb", before: "korábban",
          noBal: "kint e fölött nem kell fűteni", ahead: "előrejelzéssel legfeljebb", sag: "a cél alá legfeljebb", fixed: "csak a fix idő (τ nélkül)" }
      : { loss: "Loss factor (H)", gains: "Free heat", balance: "Balance point", fit: "Fitted line", tau: "Time constant (τ)",
          cap: "Heat stored per degree (τ × H)", opt: "Optimal start", hold: "Hold before a lowering", frsi: "Mould: fRsi",
          src: { fit: "learned line", manual: "by hand", ratio: "plain ratio (few or similar days yet)", learned: "learned" },
          days: "days", stretches: "stretches", on: "on", off: "off", running: "running", until: "until", need: "needs", up: "at most", before: "earlier",
          noBal: "no heat needed above this outdoor temperature", ahead: "with the forecast at most", sag: "under the target at most", fixed: "the fixed time only (no τ)" };
    const rows = [];
    const add = (k, v) => rows.push(`<tr><td class="k">${esc(k)}</td><td class="v">${v}</td></tr>`);
    const home = d.presets?.targets?.target_home;
    add(T.loss, h.loss_w_k == null ? esc(this._t.none) : `<b>${esc(this._num(h.loss_w_k))} W/K</b> <span class="muted">(${esc(T.src[h.source] || h.source || "")})</span>`);
    if (h.loss_w_k != null) {
      add(T.gains, esc(`${this._num(h.gains_kw, 2)} kW`));
      if (home != null && h.loss_w_k > 0)
        add(T.balance, `${esc(this._deg(home - (h.gains_kw * 1000) / h.loss_w_k))} <span class="muted">(${esc(T.noBal)})</span>`);
    }
    if (h.fit) add(T.fit, esc(`H ${this._num(h.fit.loss * 1000)} W/K · ${this._num(h.fit.gains, 2)} kW · r ${this._num(h.fit.r, 2)} · ${h.fit.days} ${T.days}`));
    add(T.tau, h.tau_h == null ? esc(this._t.none)
      : `<b>${esc(this._num(h.tau_h))} h</b> <span class="muted">(${esc(T.src[h.tau_source] || h.tau_source || "")}, ${esc(h.tau_stretches)} ${esc(T.stretches)})</span>`);
    if (h.tau_h != null && h.loss_w_k != null) add(T.cap, esc(`${this._num((h.tau_h * h.loss_w_k) / 1000, 1)} kWh/K`));
    const o = h.optimal_start;
    add(T.opt, o ? `<b>${esc(T.running)}</b> · ${esc(T.until)} ${esc(this._val(o.until))} · ${esc(T.need)} ${esc(o.needed_min)} min`
      : esc(`${c.optimal_start ? T.on : T.off} · ${T.up} ${this._num(c.optimal_start_max_min)} min ${T.before}`));
    if (c.pre_change_s) add(T.hold, esc(h.tau_h != null && c.pre_change_max_s > c.pre_change_s
      ? `${T.ahead} ${this._num(c.pre_change_max_s / 60)} min · ${T.sag} ${this._num(c.pre_change_sag)} °C`
      : `${this._num(c.pre_change_s / 60)} min · ${T.fixed}`));
    if (c.mould_frsi != null) add(T.frsi, esc(this._num(c.mould_frsi, 2)));
    // the energy rating estimate (9/2023 ÉKM scale)
    const r = h.rating;
    if (r) add(hu ? "Energetikai besorolás (becslés)" : "Energy rating (estimate)",
      `<b>${esc(r.grade)}</b> · ~${esc(this._num(r.ep, 0))} kWh/m²·${hu ? "év" : "year"} (${esc(r.percent)} %)`
      + ` · ${hu ? "sáv" : "band"} ${esc(r.grade_low)}–${esc(r.grade_high)} (${esc(this._num(r.ep_low, 0))}–${esc(this._num(r.ep_high, 0))})`
      + `<div class="eid">${esc(hu
        ? `${r.area_m2} m², primer tényező ${this._num(r.primary_factor, 2)}, ${r.climate === "measured" ? `a kinti hőmérő elmúlt éve (${r.measured_days ?? r.days} mért nap)` : r.climate === "mixed" ? `${r.measured_days} mért nap, a többi szabványos magyar év` : "szabványos magyar év (közelítés)"}; 9/2023 ÉKM skála – nem tanúsítvány`
        : `${r.area_m2} m², primary factor ${this._num(r.primary_factor, 2)}, ${r.climate === "measured" ? `the outdoor sensor's last year (${r.measured_days ?? r.days} measured days)` : r.climate === "mixed" ? `${r.measured_days} measured days, the rest a standard Hungarian year` : "a standard Hungarian year (approximate)"}; 9/2023 ÉKM scale – not a certificate`)}</div>`);
    // the envelope alone (as if heated by a perfect system) and the design heat load
    if (r && r.envelope_grade) add(hu ? "Épületburok önmagában" : "The envelope alone",
      `<b>${esc(r.envelope_grade)}</b> · ~${esc(this._num(r.envelope_kwh_m2, 0))} kWh/m²·${hu ? "év" : "year"}`
      + ` (${esc(this._num(r.envelope_low, 0))}–${esc(this._num(r.envelope_high, 0))})`
      + `<div class="eid">${esc(hu
        ? `a ház hasznos hőigénye, mintha tökéletes fűtés melegítené (primer tényező 1, melegvíz és segédenergia nélkül)${r.system_share_pct != null ? ` – a teljes besorolásból kb. ${r.system_share_pct} % a fűtési rendszeré és a melegvízé` : ""}`
        : `the house's useful heat need, as if heated by a perfect system (primary factor 1, no hot water, no auxiliaries)${r.system_share_pct != null ? ` – about ${r.system_share_pct} % of the full rating is the heating system's and the hot water's` : ""}`)}</div>`);
    if (r && r.design_kw != null) add(hu ? "Méretezési hőveszteség" : "Design heat load",
      `<b>~${esc(this._num(r.design_kw, 1))} kW</b> (${esc(this._num(r.design_kw_low, 1))}–${esc(this._num(r.design_kw_high, 1))})`
      + `<div class="eid">${esc(hu
        ? `a tanult hőveszteség ${this._num(r.design_outdoor, 0)} °C külső és 20 °C belső hőmérsékletnél – ekkora teljesítmény kell a leghidegebb napon (a hőtermelő méretezéséhez)`
        : `the learned loss at ${this._num(r.design_outdoor, 0)} °C outdoor and 20 °C indoor – the power the coldest day needs (to size a heat source)`)}</div>`);
    return `<table>${rows.join("")}</table>`;
  }

  _inputs() {
    const i = this._d?.inputs;
    if (!i) return `<div class="muted">${this._t.none}</div>`;
    const rows = Object.entries(i).filter(([, v]) => v != null && !(Array.isArray(v) && !v.length)).map(([k, v]) => {
      if (v && typeof v === "object" && "value" in v && "age_s" in v)
        return `<tr><td class="k">${esc(this._key(k))}</td><td class="v"><b>${esc(this._val(v.value))}</b> <span class="muted">${v.value != null ? `(${this._t.age} ${this._age(v.age_s)})` : ""}</span></td></tr>`;
      return `<tr><td class="k">${esc(this._key(k))}</td><td class="v">${esc(this._val(v))}</td></tr>`;
    });
    return `<table>${rows.join("")}</table>`;
  }

  _settings() {
    const cfg = this._d?.config;
    if (!cfg) return "";
    const used = new Set();
    const parts = GROUPS.map(([title, re]) => {
      const keys = Object.keys(cfg).filter((k) => !used.has(k) && re.test(k));
      keys.forEach((k) => used.add(k));
      if (!keys.length) return "";
      return `<div class="grp">${esc(title)}</div><table>${keys.map((k) => `<tr><td class="k">${esc(k)}</td><td class="v">${esc(this._val(cfg[k]))}</td></tr>`).join("")}</table>`;
    });
    const rest = Object.keys(cfg).filter((k) => !used.has(k));
    if (rest.length) parts.push(`<div class="grp">${esc(this._t.group_other)}</div><table>${rest.map((k) => `<tr><td class="k">${esc(k)}</td><td class="v">${esc(this._val(cfg[k]))}</td></tr>`).join("")}</table>`);
    return parts.join("");
  }

  _presets() {
    const p = this._d?.presets;
    if (!p) return "";
    const t = this._t;
    const targets = Object.entries(p.targets || {}).map(([k, v]) => `<div class="chip ${(p.current === k.replace("target_", "") || (p.current === "auto" && k === "target_home")) ? "sel" : ""}"><span>${esc(k.replace("target_", ""))}</span><b>${esc(this._deg(v))}</b></div>`).join("");
    return `<div class="kv"><span>${t.current}</span><b>${esc(p.current)}${p.boosting ? " · boost" : ""}</b></div>
      <div class="kv"><span>${t.modes}</span><b>${esc((p.modes || []).join(", "))}</b></div>
      <div class="kv"><span>${t.manual}</span><b>${esc(p.manual_target != null ? this._deg(p.manual_target) : t.none)}</b></div>
      <div class="kv"><span>${t.until}</span><b>${esc(this._val(p.preset_until))}</b></div>
      <div class="kv"><span>${t.night}</span><b>${esc((p.night || []).join("–"))}</b></div>
      <div class="chips">${targets}</div>`;
  }

  _log() {
    const log = (this._d?.log || []).slice().reverse();
    if (!log.length) return `<div class="muted">${this._t.none}</div>`;
    return `<table class="log">${log.map((e) => `<tr><td class="k">${esc(this._val(e.time))}</td><td class="v"><b>${esc(this._reason(e.reason))}</b>
      · ${esc(e.demand)} % · ${e.output ? "▲" : "▽"}<div class="eid">${esc(this._hu ? e.text_hu : e.text_en)}</div></td></tr>`).join("")}</table>`;
  }

  // ---------------------------------------------------------------- the data matrix
  _ctx() {
    const d = this._d || {};
    return { d, src: d.heat_source || "", sys: d.system || "", ctl: d.control || "", role: d.role || "standalone" };
  }
  _applies(row, c) { return row[6].every((tag) => WHEN[tag]?.(c)); }
  _fmt(v, f) {
    const t = this._t;
    if (v == null || v === "") return null;
    switch (f) {
      case "deg": return this._deg(v);
      case "pct": return `${this._num(v * 100, 0)} %`;
      case "pctv": return `${this._num(v, 0)} %`;
      case "onoff": return v ? t.on : t.off;
      case "open": return v ? t.open : (this._hu ? "zárva" : "closed");
      case "bool": return v ? t.yes : t.no;
      case "reason": return this._reason(v);
      case "mode": return v === "active" ? t.live : t.shadow;
      case "time": return this._val(v);
      case "age": return this._age(v);
      case "sec": return `${this._num(v, 0)} ${t.sec}`;
      case "min": return `${this._num(v, 1)} ${t.min}`;
      case "kw": return `${this._num(v, 2)} kW`;
      case "kwk": return `${this._num(v, 3)} kW/K`;
      case "num": return this._num(v, 3);
      case "state": return String(this._state(v));
      case "limited": return LIMITED[this._hu ? "hu" : "en"][v] || String(v);
      default: return String(v);
    }
  }
  _partRows(part) {
    const c = this._ctx();
    return INFO.filter((r) => r[1] === part && this._applies(r, c)).map((r) => {
      let v = null;
      try { v = this._fmt(r[4](c.d), r[5]); } catch (e) { v = null; }
      const hot = ["reason", "output", "relay", "in", "out", "floor_t", "ch_frac", "fan_pct", "ac_set", "heater"].includes(r[0]);
      return [this._hu ? r[2] : r[3], v, hot && v != null];
    }).filter((r) => r[1] != null);
  }
  _part(x, y, title, part, mark) { return this._card(x, y, title, this._partRows(part), "", mark, part); }

  _matrix() {
    const c = this._ctx(), t = this._t;
    const parts = { hc: t.controller, outdoor: t.outdoor, indoor: t.indoor, source: t.source, storage: t.charge, unit: t.unit,
      emitter: t.emitter, floor: t.floor, fan: t.fan };
    return `<div class="muted" style="margin-bottom:6px">${this._hu ? "Minden adatpont: melyik rajzelemhez tartozik, mikor jelenik meg (címkék), és most mennyi. Halvány = ennél a példánynál nem érvényes." : "Every data point: its part of the drawing, when it shows (tags) and its value now. Faded = not for this instance."}</div>
      <table class="mx"><tr><th>${this._hu ? "Elem" : "Part"}</th><th>${this._hu ? "Adat" : "Data"}</th><th>${this._hu ? "Feltétel" : "When"}</th><th>${this._hu ? "Érték" : "Value"}</th></tr>
      ${INFO.map((r) => {
        const ok = this._applies(r, c);
        let v = null;
        try { v = ok ? this._fmt(r[4](c.d), r[5]) : null; } catch (e) { v = null; }
        return `<tr class="${ok ? "" : "off"}"><td>${esc(parts[r[1]] || r[1])}</td><td>${esc(this._hu ? r[2] : r[3])}<div class="eid">${esc(r[0])}</div></td>
          <td>${r[6].length ? r[6].map((x) => `<span class="tag">${esc(x)}</span>`).join("") : `<span class="tag all">${this._hu ? "mindig" : "always"}</span>`}</td><td>${esc(v ?? t.none)}</td></tr>`;
      }).join("")}</table>`;
  }

  // ---------------------------------------------------------------- the drawing
  // a data card: on a wide screen laid over the drawing at (x, y) in drawing units; on a phone listed under it.
  // Each card gets a number, also drawn at `mark` (the part it belongs to) so the two can be matched.
  _card(x, y, title, rows, cls = "", mark = null, part = null) {
    const body = rows.filter((r) => r && r[1] != null && r[1] !== "").map(([k, v, hot]) =>
      `<div class="r"><span>${esc(k)}</span><b class="${hot ? "hot" : ""}">${esc(v)}</b></div>`).join("");
    if (!body) return "";
    const attr = part ? ` data-part="${esc(part)}"` : "";
    if (this._houseMode) return `<div class="card ${cls}"${attr}><div class="ct">${esc(title)}</div>${body}</div>`;  // no numbers
    const n = ++this._n;
    this._marks.push([n, mark || this._nextMark || [x + 12, y + 12]]);
    this._nextMark = null;
    return `<div class="card ${cls}"${attr}><div class="ct"><i class="no">${n}</i>${esc(title)}</div>${body}</div>`;
  }
  _markSvg() {
    return this._marks.map(([n, [x, y]]) => `<g class="num"><circle cx="${x}" cy="${y}" r="17"/><text x="${x}" y="${y + 6}">${n}</text></g>`).join("");
  }

  _drawing() {
    this._n = 0; this._marks = []; this._houseMode = false;
    // drawing units: viewBox 0 0 1000 700; the cards are placed in the same units (see _card)
    const d = this._d;
    if (!d) return { svg: "", cards: "" };
    if (d.role === "central") return this._drawCentral();
    if (d.role === "buffer") return this._drawBuffer();
    if (d.role === "circuit") return this._drawCircuit();
    if (d.role === "hp_coord") return this._drawHpCoord();
    // the house view draws it (see _houseView); the data cards stay, each one the target of a hotspot
    this._houseMode = true;
    const t = this._t, src = d.heat_source, sys = d.system || "", L = this._hu ? "hu" : "en";
    const efloor = src === "electric_heater" && sys.startsWith("floor");
    const roomUnit = !efloor && (sys === "room_unit" || ["air_conditioner", "electric_heater", "storage_heater"].includes(src));
    const floor = sys.startsWith("floor") || sys.startsWith("mixed");
    const fan = sys === "fan_coil";
    const cards = [this._part(0, 0, t.outdoor, "outdoor"), this._part(0, 0, t.controller, "hc"), this._part(0, 0, t.indoor, "indoor")];
    if (roomUnit) {
      if (src === "air_conditioner") cards.push(this._part(0, 0, t.outdoor_unit, "source"));
      if (src === "storage_heater") cards.push(this._part(0, 0, t.charge, "storage"));
      cards.push(this._part(0, 0, src === "air_conditioner" ? t.unit : (SOURCE[L][src] || src), "unit"));
    } else {
      cards.push(this._part(0, 0, `${t.source}: ${SOURCE[L][src] || src || ""}`, "source"));
      if (fan) cards.push(this._part(0, 0, t.fan, "fan"));
      else if (floor || efloor) cards.push(this._part(0, 0, `${t.floor}${efloor ? (this._hu ? " (elektromos)" : " (electric)") : ""}`, "floor"));
    }
    cards.push(this._part(0, 0, `${t.emitter}: ${SYSTEM[L][sys] || sys}`, "emitter"));
    return { house: true, svg: "", cards: cards.join("") };
  }

  // ---------------------------------------------------------------- the house view
  _houseEl() {
    if (this._house) return this._house;
    const el = document.createElement("hc-house-view");
    el.addEventListener("hc-house-select", (e) => this._pickPart(e.detail?.key));
    this._house = el;
    this._theme();
    return el;
  }
  _theme() {
    const dark = this._hass?.themes?.darkMode;
    if (typeof dark !== "boolean" || !this._house) return;
    this._house.toggleAttribute("dark", dark);
    this._house.toggleAttribute("light", !dark);
  }
  // entity -> area: the backend's list, else the entity's own area or its device's (hass.entities / hass.devices)
  _entityAreas(d) {
    const out = { ...(d.entity_areas || {}) }, ents = this._hass?.entities || {}, devs = this._hass?.devices || {};
    const ids = [...Object.values(d.entities || {}).flat().map((e) => e.entity_id), ...(d.room_list || []).flatMap((r) => [...(r.sensors || []), ...(r.trvs || [])])];
    for (const id of ids) {
      if (!id || out[id]) continue;
      const e = ents[id], a = e?.area_id || (e?.device_id ? devs[e.device_id]?.area_id : null);
      if (a) out[id] = a;
    }
    return out;
  }
  _houseUpdate() {
    const el = this._house, d = this._d;
    if (!el || !d) return;
    const areas = (d.areas || []).length ? d.areas : Object.values(this._hass?.areas || {}).map((a) => ({ area_id: a.area_id, name: a.name, floor_id: a.floor_id ?? null, icon: a.icon ?? null }));
    const floors = (d.floors || []).length ? d.floors : Object.values(this._hass?.floors || {}).map((f) => ({ floor_id: f.floor_id, name: f.name, level: f.level ?? 0 }));
    const lang = this._hu ? "hu" : "en";
    el.setAttribute("lang", lang);
    const hd = this._hd || d;  // the house's host draws, its members join
    el.extras = { areas, floors, entityAreas: this._entityAreas(hd), sun: hd.sun?.state ?? this._hass?.states?.["sun.sun"]?.state ?? null, lang,
      members: this._hd ? (this._members || []) : [] };
    el.info = hd;
    el.selected = this._selKey || (this._hd && this._hd.entry_id !== d.entry_id ? `member:${d.entry_id}` : null);
  }
  // ---------------------------------------------------------------- the floor plan views
  get _hview() {
    // a home with its own picture opens on it, unless another view was chosen before
    if (this._hv == null) { try { this._hv = localStorage.getItem("hc-info:hview") || ""; } catch (e) { this._hv = ""; } }
    if (!this._hv) return (this._hd || this._d)?.home_plan?.image ? "pic" : "cut";
    return ["pic", "cut", "plan", "iso"].includes(this._hv) ? this._hv : "cut";
  }
  // ---------------------------------------------------------------- the home's own picture
  _picView(rooms) {
    const hd = this._hd || this._d, img = hd.home_plan.image, L = this._hu ? "hu" : "en";
    if (!this._picUrl || this._picUrl.file !== img.file) {
      if (!this._picAsk) this._picLoad(hd.entry_id, img.file);
      return `<div class="empty">${esc(this._hu ? "A kép betöltése…" : "Loading the picture…")}</div>`;
    }
    if (!this._picUrl.url) return `<div class="empty">${esc(this._hu ? "A kép nem érhető el." : "The picture is not available.")}</div>`;
    const lay = this._picL || (this._picL = { temps: true, heat: false, marks: true });
    const marks = (hd.home_plan.markers || []).map((m) => ({ ...m, ...this._mkState(m, rooms), sel: this._picSel === m.id }));
    const svg = FP.renderPicture(rooms, { url: this._picUrl.url, w: img.w, h: img.h, corners: img.corners }, { lang: L, markers: marks, layers: { temps: lay.temps, heat: lay.heat, marks: lay.marks } });
    const tg = (k, n) => `<button class="${lay[k] ? "sel" : ""}" data-picl="${k}" aria-pressed="${!!lay[k]}">${esc(n)}</button>`;
    const h = this._fpHist && this._fpHist.host === hd.entry_id ? this._fpHist.data : null;
    if (!h && !this._fpAsk) this._fpLoad(hd.entry_id);
    const n = h ? h.n : 0, idx = this._fpIdx;
    const at = (i) => new Date((h.start + i * h.step_s) * 1000).toLocaleTimeString(this._hu ? "hu-HU" : "en-GB", { hour: "2-digit", minute: "2-digit" });
    const bar = h && n > 1 ? `<div class="fpbar"><button class="dbtn" data-fpplay>${this._fpTimer ? "❚❚" : "▶"} ${esc(this._fpTimer ? (this._hu ? "Megállítás" : "Pause") : (this._hu ? "Elmúlt 24 óra" : "Last 24 h"))}</button>
      <input type="range" min="0" max="${n}" value="${idx == null ? n : idx}" data-fpslide aria-label="${esc(this._hu ? "Időpont" : "Time")}"><span class="muted">${esc(idx == null ? (this._hu ? "most" : "now") : at(idx))}</span></div>` : "";
    return `<div class="hvsw piclay">${tg("temps", this._hu ? "Hőmérsékletek" : "Temperatures")}${tg("heat", this._hu ? "Hőtérkép" : "Heat map")}${tg("marks", this._hu ? "Eszközök" : "Devices")}</div>
      <div class="fpwrap picwrap">${svg}</div>${bar}${this._picMsg ? `<div class="picmsg">${esc(this._picMsg)}</div>` : ""}`;
  }
  async _picLoad(host, file) {
    this._picAsk = true;
    try { const r = await this._hass.callWS({ type: "hc_thermostat/home/image", host }); this._picUrl = { file, url: r.url }; }
    catch (e) { this._picUrl = { file, url: null }; }
    this._picAsk = false;
    this._render();
  }
  // a marker's look and words: a device by its own state, a radiator by whether its room gets warm water (measured),
  // a stove as what it is – never controlled
  _mkState(m, rooms) {
    const hu = this._hu, st = this._hass?.states || {}, [kind, rest] = [m.id.slice(0, m.id.indexOf(":")), m.id.slice(m.id.indexOf(":") + 1)];
    const off = "#5b6770", on = "#e8590c";
    if (["boiler", "acin", "acout", "hp"].includes(kind)) {  // by the entity tied to it, if any
      const L = hu ? "hu" : "en", nm = { boiler: hu ? "Kazán" : "Boiler", acin: hu ? "Klíma, beltéri egység" : "AC indoor unit",
        acout: hu ? "Klíma, kültéri egység" : "AC outdoor unit", hp: hu ? "Hőszivattyú" : "Heat pump" }[kind], ic = FP.ITEM_KINDS[kind].ic[L];
      const e = m.entity && st[m.entity];
      if (!m.entity) return { ic, col: off, title: nm };
      if (!e) return { ic, col: off, title: `${nm}: ${hu ? "nem elérhető" : "not available"}` };
      const a = e.attributes || {}, act = a.hvac_action;
      const busy = act ? ["heating", "preheating", "defrosting"].includes(act) : e.state === "on" || e.state === "heat";
      return { ic, col: busy ? on : off, title: `${nm} – ${a.friendly_name || m.entity}: ${e.state}${act ? ` · ${act}` : ""}${a.current_temperature != null ? ` · ${a.current_temperature} °C` : ""}` };
    }
    if (kind === "stove") { const r = rooms.find((x) => x.key === rest.split(":")[0]); return { ic: "C", col: "#2f7d4f", title: `${hu ? "Cserépkályha / kandalló" : "Tiled stove / fireplace"}${r ? ` – ${r.name}` : ""}: ${hu ? "nem vezérelt hőforrás" : "a heat source HC does not control"}` }; }
    if (kind === "rad") {
      const area = rest.split(":")[0], r = rooms.find((x) => x.key === area), vr = (this._house?._vm?.rooms || []).find((x) => x.area_id === area), flow = this._house?._vm?.pipeState === "flow";
      const warm = !!(vr && vr.heating && flow);
      return { ic: "R", col: warm ? on : off, title: `${hu ? "Radiátor" : "Radiator"}${r ? ` – ${r.name}` : ""}: ${warm ? (hu ? "meleg vizet kap (mért)" : "gets warm water (measured)") : (hu ? "most nem kap meleg vizet" : "no warm water now")}` };
    }
    const s = st[rest], name = s?.attributes?.friendly_name || rest, dom = rest.split(".")[0];
    if (!s) return { ic: "?", col: off, title: `${name}: ${hu ? "nem elérhető" : "not available"}` };
    if (dom === "climate") {
      const a = s.attributes || {}, act = a.hvac_action, busy = act === "heating" || act === "preheating";
      return { ic: "T", col: busy ? on : off, title: `${name}: ${s.state}${act ? ` · ${act}` : ""}${a.current_temperature != null ? ` · ${a.current_temperature} °C` : ""}${a.temperature != null ? ` → ${a.temperature} °C` : ""}` };
    }
    if (dom === "binary_sensor") return { ic: "A", col: s.state === "on" ? "#c62828" : off, title: `${name}: ${s.state === "on" ? (hu ? "nyitva" : "open") : (hu ? "zárva" : "closed")}` };
    return { ic: "K", col: s.state === "on" ? on : off, title: `${name}: ${s.state === "on" ? (hu ? "be" : "on") : s.state === "off" ? (hu ? "ki" : "off") : s.state}` };
  }
  _fpRooms() {
    const hd = this._hd || this._d, plan = hd?.home_plan;
    if (!FP || !plan || !plan.rooms || !Object.values(plan.rooms).some((r) => (r.rects || []).length)) return null;
    if (!this._house?._vm && this._d) { this._houseEl(); this._houseUpdate(); }  // the room readings come from its model
    const areas = Object.fromEntries((hd.areas || []).map((a) => [a.area_id, a]));
    const floors = Object.fromEntries((hd.floors || []).map((f) => [f.floor_id, f]));
    const vmRooms = this._house?._vm?.rooms || [];
    const hist = this._fpHist && this._fpHist.host === hd.entry_id ? this._fpHist.data : null, idx = this._fpIdx;
    const out = [];
    for (const [aid, st] of Object.entries(plan.areas || {})) {
      if (st !== "heated" && st !== "unheated") continue;
      const pr = plan.rooms[aid] || {}, a = areas[aid], vr = vmRooms.find((r) => r.area_id === aid);
      if (!(pr.rects || []).length) continue;
      let temp = vr ? (vr.thermostat?.temp ?? vr.temp ?? null) : null;
      if (hist && idx != null) temp = (hist.rooms?.[aid] || [])[idx] ?? null;
      const f = a?.floor_id != null ? floors[a.floor_id] : null;
      out.push({ key: aid, vmKey: vr?.key || null, name: a?.name || aid, state: st, h: pr.height_m || 2.6, rects: pr.rects, temp,
        wired: vr ? vr.dataState !== "unwired" : false, floor: f ? { id: f.floor_id, name: f.name, level: f.level ?? 0 } : null });
    }
    return out.length ? out : null;
  }
  _fpView(rooms, hv) {
    const L = this._hu ? "hu" : "en", hd = this._hd || this._d, h = this._fpHist && this._fpHist.host === hd.entry_id ? this._fpHist.data : null;
    if (!h && !this._fpAsk) this._fpLoad(hd.entry_id);
    const n = h ? h.n : 0, idx = this._fpIdx;
    const at = (i) => { const d = new Date((h.start + i * h.step_s) * 1000); return d.toLocaleTimeString(this._hu ? "hu-HU" : "en-GB", { hour: "2-digit", minute: "2-digit" }); };
    const out = h && idx != null ? (h.outdoor || [])[idx] : null;
    const cap = idx != null && h ? `${at(idx)}${out != null ? ` · ${this._hu ? "kint" : "outdoor"} ${String(out.toFixed(1)).replace(".", this._hu ? "," : ".")} °C` : ""}` : (this._hu ? "most" : "now");
    const plan = hd?.home_plan || {};  // the doors and windows, the wall between two rooms
    // the heat sources on the plan view, with their live state
    const items = hv === "iso" ? [] : (plan.markers || []).filter((m) => FP.ITEM_KINDS[FP.itemKind(m.id).kind]).map((m) => ({ ...m, ...this._mkState(m, rooms),
      room: FP.itemKind(m.id).room || FP.roomAt(rooms, m.x, m.y) }));
    const opts = { lang: L, selected: this._fpSel || null, caption: cap, rot: this._fpRot || 0, openings: plan.openings || [], wall: plan.wall_m || 0, items };
    const svg = hv === "iso" ? FP.renderIso(rooms, opts) : FP.renderPlan(rooms, opts);
    const bar = h && n > 1 ? `<div class="fpbar"><button class="dbtn" data-fpplay>${this._fpTimer ? "❚❚" : "▶"} ${esc(this._fpTimer ? (this._hu ? "Megállítás" : "Pause") : (this._hu ? "Elmúlt 24 óra" : "Last 24 h"))}</button>
      <input type="range" min="0" max="${n}" value="${idx == null ? n : idx}" data-fpslide aria-label="${esc(this._hu ? "Időpont" : "Time")}"><span class="muted">${esc(idx == null ? (this._hu ? "most" : "now") : at(idx))}</span></div>` : "";
    return `<div class="fpwrap">${svg}</div>${bar}<div class="fpleg muted"><span>17 °C</span><i class="fpramp"></i><span>25 °C</span></div>`;
  }
  async _fpLoad(host) {
    this._fpAsk = true;
    try {
      const data = await this._hass.callWS({ type: "hc_thermostat/home/history", host, hours: 24 });
      this._fpHist = { host, data, at: Date.now() };
    } catch (e) { this._fpHist = { host, data: null, at: Date.now() }; }
    setTimeout(() => { this._fpAsk = false; }, 300000);  // asked again at most every 5 minutes
    this._render();
  }
  _fpBind() {
    const r = this.shadowRoot;
    r.querySelectorAll("[data-hview]").forEach((b) => b.addEventListener("click", () => {
      this._hv = b.dataset.hview;
      try { localStorage.setItem("hc-info:hview", this._hv); } catch (e) { /* private mode */ }
      this._render();
    }));
    r.querySelectorAll("[data-picl]").forEach((b) => b.addEventListener("click", () => { this._picL[b.dataset.picl] = !this._picL[b.dataset.picl]; this._render(); }));
    r.querySelectorAll(".picwrap [data-mk]").forEach((g) => {
      const go = () => { this._picSel = this._picSel === g.dataset.mk ? null : g.dataset.mk; this._picMsg = this._picSel ? g.querySelector("title")?.textContent || "" : ""; this._render(); };
      g.addEventListener("click", go);
      g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
    r.querySelector("[data-fprot]")?.addEventListener("click", () => { this._fpRot = ((this._fpRot || 0) + 1) % 4; this._render(); });
    const sl = r.querySelector("[data-fpslide]");
    sl?.addEventListener("input", () => { const n = +sl.max; this._fpIdx = +sl.value >= n ? null : +sl.value; this._render(); });
    r.querySelector("[data-fpplay]")?.addEventListener("click", () => {
      if (this._fpTimer) { clearInterval(this._fpTimer); this._fpTimer = null; this._render(); return; }
      const n = this._fpHist?.data?.n || 0;
      if (!n) return;
      if (this._fpIdx == null || this._fpIdx >= n - 1) this._fpIdx = 0;
      this._fpTimer = setInterval(() => {
        this._fpIdx = (this._fpIdx ?? 0) + 1;
        if (this._fpIdx >= n) { this._fpIdx = null; clearInterval(this._fpTimer); this._fpTimer = null; }
        this._render();
      }, 400);
      this._render();
    });
    r.querySelectorAll(".fpwrap [data-key]").forEach((g) => {
      const go = () => {
        const aid = g.dataset.key.slice(5), room = (this._fpRooms() || []).find((x) => x.key === aid);
        this._fpSel = aid;
        if (room?.vmKey) this._pickPart(`room:${room.vmKey}`); else this._render();
      };
      g.addEventListener("click", go);
      g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
  }
  // a click on the drawing: the matching data card (a room or a head: the room's own card), scrolled into view
  _pickPart(key) {
    if (!key || !this._d) return;
    // a member of the house: show that instance; a part of the host while a member is shown: the host first
    if (key.startsWith("member:")) {
      const id = key.slice(7);
      if (id && id !== this._sel) this._choose(id);
      else { this._selKey = key; this._house && (this._house.selected = key); }
      return;
    }
    if (this._hd && this._hd.entry_id !== this._sel && key !== "outdoor") {
      this._pendingKey = key;
      this._choose(this._hd.entry_id);
      return;
    }
    const d = this._d, list = d.room_list || [];
    let target = null;
    this._selKey = key;
    if (key.startsWith("trv:")) {
      const head = key.slice(4), room = list.find((r) => (r.trvs || []).includes(head));
      if (room) { this._trv = head; this._room = room.key; this._open.room = true; target = '[data-sec="room"]'; }
      else target = '[data-part="emitter"]';
    } else if (key.startsWith("room:")) {
      const k = key.slice(5), room = list.find((r) => r.key === k);
      const zoneRoom = !room && this._house?.model?.rooms?.find((r) => r.key === k)?.zone;
      if (room && room.leading) { this._room = null; this._trv = null; target = '[data-part="indoor"]'; }
      else if (room) { this._room = room.key; this._trv = null; this._open.room = true; target = '[data-sec="room"]'; }
      else if (zoneRoom && d.zone && Object.keys(d.zone).length) { this._open.zone = true; target = '[data-sec="zone"]'; }
      else if (!list.length && this._house?.model?.rooms?.find((r) => r.key === k)?.leading) target = '[data-part="indoor"]';
      else if (d.rooms && (d.rooms.advice?.length || Object.keys(d.rooms.trv || {}).length)) { this._open.rooms = true; target = '[data-sec="rooms"]'; }
      else target = '[data-part="emitter"]';
    } else {
      this._room = null; this._trv = null;
      target = { outdoor: '[data-part="outdoor"]', hc: '[data-part="hc"]', source: '[data-part="source"],[data-part="unit"],[data-part="storage"]',
        gas: '[data-part="source"],[data-part="unit"]' }[key] || null;
    }
    this._render();
    const el = target && this.shadowRoot.querySelector(target);
    if (el) {
      if (el.tagName === "DETAILS") el.open = true;
      const motion = !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      el.scrollIntoView({ behavior: motion ? "smooth" : "auto", block: "nearest" });
      el.classList.add("flash");
      setTimeout(() => el.classList.remove("flash"), 1600);
    }
  }

  _choose(entry, trv = null, room = null) {
    this._sel = entry; this._trv = trv || null; this._room = room || null; this._d = null;
    this._selKey = this._trv ? `trv:${this._trv}` : this._room ? `room:${this._room}` : null;
    if (this._room || this._trv) this._open.room = true;
    try { localStorage.setItem("hc-info:entry", this._sel); } catch (e) { /* private mode */ }
    this._load();
  }

  // every heat source of the house, one row each (the instance shown is marked)
  _houseSources() {
    const t = this._t, L = this._hu ? "hu" : "en";
    const all = [this._hd, ...(this._members || [])].filter(Boolean);
    const rows = all.map((x) => {
      const dec = x.decision || {}, me = x.entry_id === this._d?.entry_id;
      const temp = dec.indoor ?? x.inputs?.indoor?.value, tgt = dec.target;
      const st = `${SOURCE[L][x.heat_source] || x.heat_source || ""} · ${this._reason(dec.reason)}${temp != null ? ` · ${this._deg(temp)}` : ""}${tgt != null ? ` → ${this._deg(tgt)}` : ""}`;
      return `<button class="hsrc ${me ? "sel" : ""}" data-entry="${esc(x.entry_id)}"><b>${esc(x.title)}${me ? ` (${esc(t.houseSelf)})` : ""}</b><small>${esc(st)}</small></button>`;
    }).join("");
    return `<div class="muted" style="margin-bottom:6px">${esc(t.houseHint)}</div>${rows}`;
  }

  _drawCentral() {
    this._n = 0; this._marks = [];
    const d = this._d, t = this._t, dec = d.decision || {}, zones = d.zones || [];
    const svg = [], cards = [];
    svg.push(`<g class="dev ${dec.output ? "on" : ""}"><rect x="60" y="250" width="180" height="200" rx="10"/><path class="lang ${dec.output ? "eg" : ""}" d="M140,400 c-6,-18 18,-26 10,-46 c18,10 24,28 16,46 z"/></g>`);
    this._nextMark = [62, 252];
    cards.push(this._card(20, 20, t.boiler, [[t.reason, this._reason(dec.reason), true], [t.output, dec.output ? t.on : t.off, dec.output],
      [t.pump, dec.pump ? t.on : t.off], [t.pump_ex, dec.details?.pump_exercise ? `${t.on} → ${this._val(dec.details.pump_exercise_until)}` : null, true],
      [t.pump_next, d.state?.pump_exercise_next ? this._val(d.state.pump_exercise_next) : null], [t.pump_last, d.state?.pump_last_run ? this._val(d.state.pump_last_run) : null],
      [t.flow, dec.flow_setpoint != null ? this._deg(dec.flow_setpoint) : null],
      ["flow by", dec.details?.flow_by], [t.demand, this._num(dec.demand, 2)], ["stuck", (dec.details?.stuck || []).join(", ") || null, true]]));
    const n = Math.max(zones.length, 1);
    zones.forEach((z, i) => {
      const y = 120 + (i * 420) / n;
      svg.push(`<path class="cso" stroke="#e53935" d="M240,300 L420,300 L420,${y + 30} L640,${y + 30}"/><g class="dev ${z.wants_heat ? "on" : ""}"><rect x="640" y="${y}" width="140" height="60" rx="8"/></g>
        <circle cx="600" cy="${y + 30}" r="12" class="${z.valve_open ? "nyit" : "zar"}"/>`);
      this._nextMark = [782, y + 2];
      cards.push(this._card(800, Math.min(600, 20 + (i * 620) / n), z.name, [["asking", z.wants_heat ? t.yes : t.no, z.wants_heat],
        [t.demand, `${this._num((z.demand || 0) * 100, 0)} %`], ["valve", z.valve_open == null ? (z.valve_on_since ? "opening" : t.none) : (z.valve_open ? t.open : "zárva")],
        [t.flow, z.flow_request != null ? this._deg(z.flow_request) : null], ["fault", z.fault ? t.yes : null, true], ["TRV", z.trv ? t.yes : null]]));
    });
    return { svg: svg.join(""), cards: cards.join("") };
  }

  _drawBuffer() {
    this._n = 0; this._marks = [];
    const d = this._d, t = this._t, dec = d.decision || {}, cfg = d.config || {};
    const svg = [], cards = [];
    const top = dec.top, bot = dec.bottom, hi = cfg.buffer_off || 65, lo = cfg.buffer_on || 45;
    const fill = Math.max(0, Math.min(1, ((bot ?? top ?? 0) - 20) / (hi - 20)));
    svg.push(`<g class="dev ${dec.output ? "on" : ""}"><rect x="60" y="280" width="180" height="200" rx="10"/><path class="lang ${dec.output ? "eg" : ""}" d="M140,430 c-6,-18 18,-26 10,-46 c18,10 24,28 16,46 z"/></g>
      <path class="cso" stroke="#e53935" d="M240,320 H420"/><path class="cso" stroke="#1e88e5" d="M420,460 H240"/>
      <defs><linearGradient id="tank" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="#1e88e5"/><stop offset="1" stop-color="#e53935"/></linearGradient></defs>
      <clipPath id="tankclip"><rect x="420" y="120" width="160" height="400" rx="70"/></clipPath>
      <rect x="420" y="${120 + 400 * (1 - fill)}" width="160" height="${400 * fill}" fill="url(#tank)" opacity=".35" clip-path="url(#tankclip)"/>
      <g class="dev"><rect x="420" y="120" width="160" height="400" rx="70"/></g>
      <path class="cso" stroke="#e53935" d="M580,170 H760"/><path class="cso" stroke="#1e88e5" d="M760,470 H580"/>
      <g class="dev"><rect x="760" y="150" width="160" height="340" rx="12"/></g>`);
    this._nextMark = [62, 282];
    cards.push(this._card(20, 20, t.source, [[t.reason, this._reason(dec.reason), true], [t.output, dec.output ? t.on : t.off, dec.output],
      ["entity", this._st("boiler_entity")?.entity_id], ["state", this._state(this._st("boiler_entity")?.state)]]));
    this._nextMark = [578, 128];
    cards.push(this._card(400, 545, t.tank, [[t.top, this._deg(top), true], [t.bottom, this._deg(bot)], ["start ≤", this._deg(lo)], ["stop ≥", this._deg(hi)],
      ["frost", this._deg(cfg.buffer_frost)], ["demand-led", cfg.buffer_demand_led ? t.yes : t.no]]));
    this._nextMark = [918, 152];
    cards.push(this._card(780, 20, t.zones, (this._ent("zone_entities")).map((z) => [z.name, `${z.hvac_action || z.state}${z.current_temperature != null ? " · " + this._deg(z.current_temperature) : ""}`, z.hvac_action === "heating"])));
    // the stratified tank – the layers in the tank, the stock and what each circuit can use
    const s = d.stock, hu = this._hu;
    if (s && (s.layers || []).length) {
      const n = s.layers.length;
      s.layers.forEach((l, i) => {
        const y = 140 + (i + 0.5) * (360 / n);
        svg.push(`<text x="500" y="${y + 6}" text-anchor="middle" class="lbl">${esc(l.temp == null ? "–" : this._deg(l.temp))}${l.measured ? "" : " *"}</text>`);
      });
      const L = { top: hu ? "felső" : "top", upper: hu ? "felső-középső" : "upper", lower: hu ? "alsó-középső" : "lower", bottom: hu ? "alsó" : "bottom" };
      this._nextMark = [418, 128];
      cards.push(this._card(20, 300, hu ? "Rétegek" : "Layers", [
        ...s.layers.map((l) => [`${L[l.name] || l.name} (${this._num(l.share * 100, 0)} %)`, `${l.temp == null ? t.none : this._deg(l.temp)}${l.measured ? "" : (hu ? " (becsült)" : " (estimated)")}`]),
        [hu ? "Tárolt hő" : "Stored heat", s.stored_kwh != null ? `${this._kwh(s.stored_kwh)} / ${this._kwh(s.capacity_kwh)}` : null, true],
        [hu ? "Töltöttség" : "Charge", s.charge != null ? `${this._num(s.charge, 1)} % (${s.charge_method === "external" ? (hu ? "átvett" : "taken over") : (hu ? "rétegekből" : "from the layers")})` : null],
        [hu ? "Trend" : "Trend", d.trend?.state ? `${this._reason(d.trend.state === "charging" ? "charging" : d.trend.state)}${d.trend.c_per_h != null ? ` · ${this._num(d.trend.c_per_h, 1)} °C/h` : ""}${d.trend.kwh_per_h != null ? ` · ${this._num(d.trend.kwh_per_h, 1)} kWh/h` : ""}` : null],
      ]));
    }
    if ((d.circuits || []).length) {
      cards.push(this._card(780, 380, hu ? "Keverőkörök" : "Mixing circuits", d.circuits.map((c) => [c.title,
        `${c.target != null ? this._deg(c.target) : t.none}${c.satisfied == null ? "" : c.satisfied ? (hu ? " · elég meleg" : " · warm enough") : (hu ? " · NEM elég meleg" : " · NOT warm enough")}${c.usable_kwh != null ? ` · ${this._num(c.usable_kwh, 1)} kWh` : ""}`,
        c.satisfied === false])));
    }
    return { svg: svg.join(""), cards: cards.join("") };
  }

  // the writing state of a circuit / heat pump coordination and what was written where
  _writeRows(d) {
    const hu = this._hu, w = d.write || {}, outs = d.outputs || {};
    const ST = { shadow: hu ? "árnyék – nem ír" : "shadow – writes nothing", trial: hu ? "felügyelt próba – ír" : "supervised trial – writing",
      active: hu ? "éles – ír" : "active – writing", paused: hu ? "szüneteltetve – nem ír" : "paused – writes nothing", trial_over: hu ? "a próba lejárt" : "trial over" };
    const OS = { none: hu ? "nincs megadva" : "not set", shadow: hu ? "nem ír" : "not writing", write: hu ? "írt" : "written", keepalive: hu ? "újraküldve" : "re-sent",
      in_sync: hu ? "egyezik" : "in sync", no_value: hu ? "nincs érték" : "no value", unavailable: hu ? "nem elérhető" : "unavailable",
      grace: hu ? "indulás utáni várakozás" : "waiting after a start", conflict: hu ? "ÜTKÖZÉS – más is írja, a HC nem ír bele" : "CONFLICT – someone else writes it, HC stays out",
      confirming: hu ? "visszaigazolásra vár" : "waiting for the device to confirm", not_accepted: hu ? "NEM FOGADTA EL – a HC nem írja tovább" : "NOT ACCEPTED – HC stops writing it", error: hu ? "HIBA" : "ERROR" };
    const rows = [[hu ? "Írás" : "Writing", `${ST[w.write_status] || w.write_status || "–"}${w.trial_end ? ` (${hu ? "vége" : "ends"} ${this._val(w.trial_end)})` : ""}`, w.write_status === "trial" || w.write_status === "active"]];
    for (const [k, o] of Object.entries(outs)) {
      if (!o || !o.entity) continue;
      rows.push([`${hu ? "Kimenet" : "Output"} (${k})`, `${o.entity} · ${OS[o.status] || o.status}${o.last_value != null ? ` · ${hu ? "utoljára" : "last"} ${this._num(o.last_value, 1)}` : ""}${o.error ? ` · ${o.error}` : ""}`, o.status === "conflict" || o.status === "not_accepted" || o.status === "error"]);
    }
    return rows;
  }

  // heat pump coordination: the ON/OFF request, the heat demand and the given-out target
  _drawHpCoord() {
    this._n = 0; this._marks = [];
    const d = this._d, t = this._t, dec = d.decision || {}, cfg = d.config || {}, hu = this._hu, det = dec.details || {}, inp = d.inputs || {};
    const svg = [], cards = [];
    svg.push(`<g class="dev ${dec.enable ? "on" : ""}"><rect x="60" y="260" width="200" height="160" rx="14"/></g>
      <path class="cso" stroke="#e53935" d="M260,300 H440"/><path class="cso" stroke="#1e88e5" d="M440,400 H260"/>
      <g class="dev"><rect x="440" y="140" width="160" height="380" rx="70"/></g>
      <text x="160" y="346" text-anchor="middle" class="lbl">${esc(dec.enable ? "ON" : "OFF")}</text>
      <text x="520" y="336" text-anchor="middle" class="lbl">${esc(det.top != null ? this._deg(det.top) : "–")}</text>`);
    this._nextMark = [62, 262];
    const woodTxt = { none: hu ? "nincs jel" : "no sign", possible: hu ? "lehet (nem tudni, fut-e a hőszivattyú)" : "possible (not known whether the heat pump runs)", likely: hu ? "valószínű" : "likely", certain: hu ? "biztos (jelzés)" : "certain (signal)" };
    cards.push(this._card(20, 20, hu ? "Hőszivattyú-koordináció" : "Heat pump coordination", [
      ...this._writeRows(d),
      [hu ? "Döntés" : "Decision", this._reason(dec.reason), true],
      // the charging reason on its own line when the ON has another reason (a tester's request: "cold-weather ON"
      // hid "charging the reserve"), with the stop layer it charges to
      ...(dec.heat_demand && det.heat_reason && det.heat_reason !== dec.reason ? [[hu ? "Puffertöltés oka" : "Why it charges",
        `${this._reason(det.heat_reason)}${det.demand_charge?.stop_at != null && det.charge_mode === "demand" ? ` · ${({ top: hu ? "teteje" : "top", upper: hu ? "felső közép" : "upper middle", lower: hu ? "alsó közép" : "lower middle", bottom: hu ? "alja" : "bottom" })[det.demand_charge.stop_layer] || det.demand_charge.stop_layer} ${this._deg(det.demand_charge.stop_layer_temp)} → ${this._deg(det.demand_charge.stop_at)}` : ""}`, true]] : []),
      [hu ? "ON kérés (nem visszajelzés)" : "ON request (not a confirmation)", dec.enable ? "ON" : "OFF", dec.enable],
      [hu ? "Hőigény" : "Heat demand", dec.heat_demand ? t.yes : t.no, dec.heat_demand],
      [hu ? "Kiadott cél" : "Given-out target", this._deg(dec.target), true],
      // what was really written (rounded as set) and what the unit reports back
      ...(() => { const o = (d.outputs || {}).target || {}; if (!o.entity) return [];
        const rnd = { device: hu ? "a készülék lépésköze" : "the device's step", half_up: hu ? "0,5 °C-ra felfelé" : "up to 0.5 °C", whole_up: hu ? "egész fokra felfelé" : "up to whole °C" }[o.round] || o.round;
        const rep = (d.entities?.hp_target_entity || [])[0]; const repV = rep ? (rep.entity_id.startsWith("climate.") ? rep.temperature : rep.state) : null;
        return [[hu ? "Kiküldve" : "Sent", o.sent != null ? `${this._deg(o.sent)} · ${rnd}` : `– · ${rnd}`],
          [hu ? "A hőszivattyú beállítása" : "The unit's setpoint", repV != null && repV !== "" ? this._deg(repV) : null],
          // does the unit use what HC asks for? (a lasting difference while HC writes)
          ...(det.target_check ? [[hu ? "Egyezés a kérttel" : "Matches the asked one", !det.target_check.writing ? (hu ? "árnyék – a HC nem ír, csak mutatja" : "shadow – HC does not write, only shows it")
            : det.target_check.diff == null ? null : det.target_check.mismatch ? `${hu ? "ELTÉR" : "DIFFERS"} ${det.target_check.diff > 0 ? "+" : ""}${this._num(det.target_check.diff, 1)} °C${det.target_check.mismatch_min != null ? ` · ${det.target_check.mismatch_min} ${hu ? "perce" : "min"}` : ""}`
            : (Math.abs(det.target_check.diff) > 0.4 ? (hu ? "eltér, még vár" : "differs, waiting") : (hu ? "egyezik" : "matches")), det.target_check.mismatch]] : []),
          // the supervised restore (when it is on)
          ...(det.target_check?.restore ? [[hu ? "Visszaállítás" : "Restore", det.target_check.restore.failed
            ? (hu ? `NEM KÖVETI – ${det.target_check.restore.count} próba után feladva` : `DOES NOT FOLLOW – given up after ${det.target_check.restore.count} tries`)
            : det.target_check.restore.count ? `${det.target_check.restore.count}/${det.target_check.restore.tries}` : (hu ? "be, nem kellett" : "on, not needed"), det.target_check.restore.failed]] : [])]; })(),
      [hu ? "Mért víz (hőszivattyú)" : "Measured water (heat pump)", d.water != null ? this._deg(d.water) : null],
      // the two charging rules side by side and the reserve over the need
      ...(() => { const mode = det.charge_mode || "classic", dc = det.demand_charge || {}, cl = det.classic || {};
        const mn = { classic: hu ? "klasszikus" : "classic", demand: hu ? "igény szerinti" : "by demand" };
        const onoff = (x) => (x && x.why ? `${x.heat ? (hu ? "tölt" : "charges") : (hu ? "nem tölt" : "no charge")} – ${this._reason(x.why)}` : null);
        return [[hu ? "Töltési szabály (vezérel)" : "Charging rule (driving)", mn[mode] || mode, true],
          [`${hu ? "Klasszikus" : "Classic"}${mode === "classic" ? " ●" : ""}`, onoff(cl), mode === "classic" && !!cl.heat],
          [`${hu ? "Igény szerinti" : "By demand"}${mode === "demand" ? " ●" : ""}`, onoff(dc), mode === "demand" && !!dc.heat],
          [hu ? "Tartalék az igény fölött" : "Reserve above the need", dc.reserve_c != null ? `${this._num(dc.reserve_c, 1)} °C${dc.reserve_kwh != null ? ` · ${this._kwh(dc.reserve_kwh)}` : ""}` : null],
          [hu ? "Indul, ha a teteje alá esik" : "Starts when the top drops under", dc.start_below != null ? `${this._deg(dc.start_below)}${cfg.hp_start_kwh > 0 ? ` ${hu ? "vagy" : "or"} < ${this._kwh(cfg.hp_start_kwh)}` : ""}` : null],
          [hu ? "Leáll, ha a réteg eléri" : "Stops when the layer reaches", dc.stop_at != null ? `${({ top: hu ? "teteje" : "top", upper: hu ? "felső közép" : "upper middle", lower: hu ? "alsó közép" : "lower middle", bottom: hu ? "alja" : "bottom" })[dc.stop_layer] || dc.stop_layer} ${this._deg(dc.stop_layer_temp)} → ${this._deg(dc.stop_at)}` : null],
          [hu ? "Becsült idő a tartalék fogyásáig" : "Estimated time until the reserve is used", dc.hours_left != null ? `~${this._num(dc.hours_left, 1)} ${hu ? "óra (a puffer trendjéből)" : "h (from the tank trend)"}${dc.lead_min ? ` · ${hu ? "indít, ha" : "starts under"} ${this._num(dc.lead_min / 60, 1)} ${hu ? "óra alá esik" : "h"}` : ""}` : null]]; })(),
      [hu ? "Nyers cél" : "Raw target", dec.raw != null ? this._deg(Math.round(dec.raw * 10) / 10) : null],
      [hu ? "Visszatartás" : "Hold", this._reason(dec.hold_reason)],
      [hu ? "Körök igénye (+ ráhagyás)" : "Circuits' need (+ margin)", dec.need != null ? this._deg(dec.need) : null],
      [hu ? "Tartalék / korrekció" : "Reserve / offset", `+${this._num(cfg.hp_reserve, 1)} °C / ${det.offset >= 0 ? "+" : ""}${this._num(det.offset, 1)} °C`
        // where the correction in use comes from – the number entity set apart from the form, or the form
        + (det.offset_source === "entity"
          ? (hu ? ` (a Korrekció entitásból; űrlap: ${det.offset_form >= 0 ? "+" : ""}${this._num(det.offset_form, 1)} °C)`
                : ` (from the Offset entity; form: ${det.offset_form >= 0 ? "+" : ""}${this._num(det.offset_form, 1)} °C)`)
          : (hu ? " (beállításból)" : " (from the settings)"))],
      [hu ? "Határok" : "Limits", `${this._deg(cfg.hp_flow_min)} – ${this._deg(cfg.hp_flow_max)}`],
      [hu ? "Fatüzelés" : "Wood", woodTxt[dec.wood] || dec.wood],
      [hu ? "Hidegben-ON" : "Cold-weather ON", cfg.hp_cold_on ? (dec.cold_on ? (hu ? "aktív" : "active") : (hu ? "bekapcsolva, nem aktív" : "enabled, not active")) : (hu ? "kikapcsolva" : "off"), dec.cold_on],
      [hu ? "Igény nélkül (óra)" : "Without demand (h)", det.idle_hours != null ? this._num(det.idle_hours, 1) : null],
      [hu ? "Nyári/téli üzem" : "Summer / winter mode", !cfg.hp_auto_summer ? (hu ? "kikapcsolva" : "off") : dec.summer
        ? `${hu ? "NYÁRI – nem fűt" : "SUMMER – no heating"}${det.summer_since ? ` (${this._val(det.summer_since)})` : ""}`
        : `${hu ? "téli" : "winter"} · ${hu ? "helyiség-igény nélkül" : "no room demand for"} ${this._num(det.room_idle_hours ?? 0, 1)} / ${this._num(cfg.hp_summer_after_h, 0)} h`, dec.summer],
      ...(cfg.hp_auto_summer && dec.summer && det.demand_held_s != null ? [[hu ? "Visszatérés: igény tart" : "Back to winter: demand held", `${Math.round(det.demand_held_s / 60)} / ${Math.round(cfg.hp_winter_after_s / 60)} ${hu ? "perc" : "min"}`, true]] : []),
      ...(cfg.hp_exercise ? [[hu ? "Megjáratás jel" : "Exercise signal", dec.exercise ? (hu ? "ESEDÉKES" : "DUE") : `${(hu ? ["H", "K", "Sze", "Cs", "P", "Szo", "V"] : ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])[cfg.hp_exercise_weekday] || "?"} ${cfg.hp_exercise_hour}:00, ${cfg.hp_exercise_min} ${hu ? "perc" : "min"}`, dec.exercise]] : []),
      [hu ? "Felülírt 24 órás leállás" : "Long stop overridden", det.idle_overridden ? (hu ? "igen – a hidegben-ON nyer" : "yes – cold-weather ON wins") : null, true],
    ]));
    this._nextMark = [598, 142];
    cards.push(this._card(640, 20, hu ? "Bemenetek" : "Inputs", [
      [t.outdoor, inp.outdoor != null ? this._deg(inp.outdoor) : (hu ? "nincs" : "none"), inp.outdoor == null],
      [hu ? "Puffer teteje" : "Tank top", inp.top != null ? this._deg(inp.top) : t.none],
      [hu ? "Töltöttség" : "Charge", inp.charge != null ? `${this._num(inp.charge, 1)} %` : null],
      [hu ? "Puffer trend" : "Tank trend", inp.trend_c_h != null ? `${this._num(inp.trend_c_h, 1)} °C/h` : null],
      [hu ? "Fut a hőszivattyú" : "Heat pump runs", inp.hp_running == null ? (hu ? "nem tudni" : "not known") : inp.hp_running ? t.yes : t.no],
      // heating / standby / stopped / unknown, with the power and its age
      ...(inp.hp_state ? [[hu ? "Állapot" : "State", `${({ heating: hu ? "fűt (a kompresszor fut)" : "heating (the compressor runs)", standby: hu ? "készenlét (bekapcsolva, a kompresszor áll)" : "standby (on, the compressor stands)", stopped: hu ? "áll" : "stands", unknown: hu ? "nem ismert (nincs friss visszajelzés)" : "not known (no fresh reading)" })[inp.hp_state] || inp.hp_state}${inp.hp_power_w != null ? ` · ${this._num(inp.hp_power_w, 0)} W` : ""}${inp.hp_running_age_s != null ? ` · ${inp.hp_running_age_s < 120 ? `${Math.round(inp.hp_running_age_s)} ${hu ? "mp" : "s"}` : `${Math.round(inp.hp_running_age_s / 60)} ${hu ? "perce" : "min ago"}`}` : ""} · ${hu ? "küszöb" : "threshold"} ${this._num(cfg.hp_standby_w ?? 10, 0)} / ${this._num(cfg.hp_running_w ?? 100, 0)} W`, inp.hp_state === "heating"]] : []),
      ...(inp.circuits || []).map((c) => [c.name, `${c.target != null ? this._deg(c.target) : t.none}${c.demand ? (hu ? " · tartós igény" : " · lasting demand") : ""}`, c.demand]),
    ]));
    if (d.heat) cards.push(this._card(640, 300, hu ? "Hőmennyiségmérés és COP" : "Heat meter and COP", this._heatRows(d.heat)));
    return { svg: svg.join(""), cards: cards.join("") };
  }

  // the COP curve on the heat pump chart – shown unless switched off in this browser
  _copCurve() {
    try { return localStorage.getItem("hc-info:cop") !== "off"; } catch (e) { return true; }
  }
  _copToggle() {
    if (!(this._hph?.series?.cop || []).length) return "";
    const on = this._copCurve();
    return `<label class="muted" style="display:inline-flex;gap:6px;align-items:center;cursor:pointer"><input type="checkbox" data-cop ${on ? "checked" : ""}>${esc(this._hu ? "COP-görbe" : "COP curve")}</label>`;
  }
  // the water-side heat meter and the COP
  _heatRows(h) {
    const hu = this._hu;
    if (!h) return [];
    const why = { missing: hu ? "hiányzó / állott / lehetetlen mérés" : "missing / stale / impossible reading",
      no_power_meter: hu ? "nincs villamos teljesítménymérő" : "no electric power meter", stale_power: hu ? "nincs friss villamos mérés" : "no fresh electric reading",
      stale_compressor: hu ? "nincs friss kompresszorfrekvencia" : "no fresh compressor frequency",
      no_flow: hu ? "nincs vízáram" : "no water flow", defrost: hu ? "leolvasztás" : "defrost", negative_dt: hu ? "ΔT ≤ 0" : "ΔT ≤ 0",
      not_running: hu ? "a kompresszor áll" : "the compressor stands", warming_up: hu ? "futás eleje (gyűjt)" : "start of a run (collecting)",
      implausible: hu ? "valószínűtlen érték" : "implausible value" };
    const scope = h.scope === "compressor" ? (hu ? "csak kompresszor" : "compressor only") : (hu ? "teljes egység" : "whole unit");
    return [
      [hu ? "Hőteljesítmény (víz)" : "Heat output (water)", h.valid ? `${this._num(h.power_kw, 2)} kW` : (hu ? "nem elérhető – " : "unavailable – ") + (why[h.reason] || h.reason || ""), h.valid && h.power_kw > 0],
      [hu ? "Hőtermelés engedélyezése" : "Heat production gate", `${h.heat_gate === "compressor_hz" ? (hu ? "kompresszor Hz" : "compressor Hz") : h.heat_gate === "none" ? (hu ? "nincs üzemjel – a termelés nem igazolt" : "no running signal – production unconfirmed") : `${this._num(h.heat_min_power_w ?? 200, 0)} W`}${h.heat_reason ? ` · ${why[h.heat_reason] || h.heat_reason}` : ` · ${hu ? "termel" : "producing"}`}`],
      [hu ? "Előremenő / visszatérő" : "Flow / return", h.valid ? `${this._deg(h.t_out)} / ${this._deg(h.t_in)} · ΔT ${this._num(h.dt, 1)} °C${h.uncertainty_pct != null ? ` (± ${h.uncertainty_pct} %, ${hu ? "becslés" : "estimate"})` : ""}` : null],
      [hu ? "Vízáram" : "Water flow", h.valid ? `${this._num(h.flow, 1)} ${hu ? "l/perc" : "l/min"}` : null],
      [hu ? "Villamos teljesítmény" : "Electric power", h.p_el_kw != null ? `${this._num(h.p_el_kw, 2)} kW (${scope})` : (h.power_entity ? (hu ? "nincs friss mérés" : "no fresh reading") : (hu ? "nincs megadva" : "not given"))],
      [hu ? "Aktuális COP" : "Current COP", h.cop != null ? `${this._num(h.cop, 2)}${h.cop_raw != null ? ` (${hu ? "pillanatnyi" : "momentary"} ${this._num(h.cop_raw, 2)})` : ""}` : `– ${why[h.cop_reason] || h.cop_reason || ""}`, h.cop != null],
      [hu ? "Hőenergia ma / összes" : "Heat today / total", `${this._num(h.today_kwh, 2)} / ${this._num(h.total_kwh, 1)} kWh`],
      [hu ? "COP ma / összes" : "COP today / total", `${h.cop_today != null ? this._num(h.cop_today, 2) : "–"} / ${h.cop_total != null ? this._num(h.cop_total, 2) : "–"}${h.coverage_pct != null ? ` · ${hu ? "lefedettség" : "coverage"} ${h.coverage_pct} %` : ""}`],
      ...this._phaseRows(h.phases),
    ];
  }

  // the phases, the frost loss, the SPF and the tank balance (diagnostics only)
  _phaseRows(p) {
    const hu = this._hu;
    if (!p) return [];
    const names = hu ? { heating: "fűt", defrost: "leolvaszt", circulation: "keringet (fagyvédelem)", standby: "készenlét", unknown: "ismeretlen" }
                     : { heating: "heating", defrost: "defrost", circulation: "circulation (frost protection)", standby: "standby", unknown: "unknown" };
    const d = p.day || {}, m = p.month || {}, se = p.season || {};
    const spf = (x) => x && x.spf != null ? this._num(x.spf, 2) : "–";
    const ph = d.phases || {};
    const mins = Object.keys(names).filter((k) => ph[k] && ph[k].min > 0).map((k) => `${names[k]} ${ph[k].min} ${hu ? "p" : "min"}${ph[k].el_kwh > 0 ? ` / ${this._num(ph[k].el_kwh, 2)} kWh` : ""}`).join(" · ");
    const rows = [
      [hu ? "Üzemszakasz most" : "Phase now", names[p.phase] || p.phase || "–"],
      [hu ? "Ma szakaszonként" : "Today by phase", mins || "–"],
      [hu ? "Fagyvédelmi veszteség ma / hó / szezon" : "Frost loss today / month / season", `${this._num(d.frost_loss_kwh, 2)} / ${this._num(m.frost_loss_kwh, 1)} / ${this._num(se.frost_loss_kwh, 1)} kWh`],
      [hu ? "SPF ma / hó / szezon" : "SPF today / month / season", `${spf(d)} / ${spf(m)} / ${spf(se)}${se.coverage_pct != null ? ` · ${hu ? "lefedettség" : "coverage"} ${se.coverage_pct} %` : ""}`],
    ];
    if (se.gap_frost_pct != null) rows.push([hu ? "COP → SPF különbség" : "COP → SPF gap", hu ? `${se.gap_frost_pct} %-a keringetés és leolvasztás` : `${se.gap_frost_pct} % of it circulation and defrost`]);
    if (d.tank) rows.push([hu ? "Puffermérleg ma" : "Tank balance today", hu
      ? `be ${this._num(d.tank.heat_in_kwh, 1)} − fagyvédelem ${this._num(d.tank.frost_loss_kwh, 1)} − tárolt változás ${this._num(d.tank.stored_change_kwh, 1)} = házba + tároló/cső veszteség ${this._num(d.tank.to_house_and_losses_kwh, 1)} kWh`
      : `in ${this._num(d.tank.heat_in_kwh, 1)} − frost ${this._num(d.tank.frost_loss_kwh, 1)} − stored change ${this._num(d.tank.stored_change_kwh, 1)} = house + tank/pipe losses ${this._num(d.tank.to_house_and_losses_kwh, 1)} kWh`]);
    return rows;
  }

  // a mixing circuit from a buffer tank (shadow): the raw and the given-out flow target, the hold, its zones
  _drawCircuit() {
    this._n = 0; this._marks = [];
    const d = this._d, t = this._t, dec = d.decision || {}, cfg = d.config || {}, hu = this._hu, buf = d.buffer || {};
    const det = dec.details || {};
    const svg = [], cards = [];
    svg.push(`<g class="dev"><rect x="60" y="200" width="140" height="300" rx="60"/></g>
      <path class="cso" stroke="#e53935" d="M200,260 H360"/><path class="cso" stroke="#1e88e5" d="M360,440 H200"/>
      <g class="dev ${dec.demand ? "on" : ""}"><rect x="355" y="305" width="90" height="90" rx="45"/></g>
      <path class="cso" stroke="#e53935" d="M440,330 H640"/><path class="cso" stroke="#1e88e5" d="M640,370 H440"/>
      <text x="400" y="356" text-anchor="middle" class="lbl">${esc(dec.target != null ? this._deg(dec.target) : "–")}</text>`);
    const zones = d.zones || [], n = Math.max(zones.length, 1);
    zones.forEach((z, i) => {
      const y = 120 + (i * 420) / n;
      svg.push(`<path class="cso" stroke="#e53935" d="M640,330 L640,${y + 30} L700,${y + 30}"/><g class="dev ${z.asking ? "on" : ""}"><rect x="700" y="${y}" width="120" height="56" rx="8"/></g>
        <text x="760" y="${y + 34}" text-anchor="middle" class="sm">${esc(String(this._ename(z.name)).replace(/^PSz\s+/, "").slice(0, 14))}</text>`);
    });
    this._nextMark = [362, 312];
    const kind = cfg.circuit_kind === "floor" ? (hu ? "padlófűtés" : "floor heating") : (hu ? "radiátoros" : "radiators");
    cards.push(this._card(20, 20, `${hu ? "Keverőkör" : "Mixing circuit"} (${kind})`, [
      ...this._writeRows(d),
      [hu ? "Keverőnek kiadott cél" : "Target given to the mixer", this._deg(dec.target), true],
      // 0.117.0: the output's step / limits move it – the internal and the landed target are two values
      ...(det.landed != null && dec.target != null && Math.abs(det.landed - dec.target) > 0.01
        ? [[hu ? "Kimenetre kerül (lépésköz, határ)" : "Lands on the output (step, limit)", this._deg(det.landed)]] : []),
      ...(det.need_target != null && dec.demand_target != null && Math.abs(det.need_target - dec.demand_target) > 0.01
        ? [[hu ? "Pufferigény alapja" : "Tank need from", `${this._deg(det.need_target)} (${hu ? "a kimenetre kerülő cél" : "the landed target"})`]] : []),
      ...(det.output_range?.issue ? [[hu ? "Kimenet tartománya" : "Output range",
        `${hu ? "ELTÉR" : "DIFFERS"}: ${hu ? "kör" : "circuit"} ${this._num(cfg.circuit_flow_min, 1)}–${this._num(cfg.circuit_flow_max, 1)} °C, ${hu ? "kimenet" : "output"} ${det.output_range.min != null ? this._num(det.output_range.min, 1) : "–"}–${det.output_range.max != null ? this._num(det.output_range.max, 1) : "–"} °C`, true]] : []),
      // the tank cap – the demanded target goes to the heat pump, the mixer gets at most top − margin
      [hu ? "Igényelt előremenő" : "Demanded flow", dec.demand_target != null ? this._deg(dec.demand_target) : null],
      [hu ? "Puffer-korlát" : "Tank cap", dec.cap != null ? `${this._deg(dec.cap)} (${hu ? "teteje" : "top"} − ${this._num(cfg.circuit_margin, 1)} °C)` : null],
      [hu ? "Korlát állapota" : "Cap state", ({ off: d.conf?.circuit_buffer && d.conf.circuit_buffer !== "none" ? (hu ? "kikapcsolva (a kör beállításaiban kapcsolható be)" : "switched off (on in the circuit's settings)") : (hu ? "nincs puffer a körhöz kötve" : "no tank linked to the circuit"), ok: hu ? "nem korlátoz" : "not limiting", limited: hu ? "KORLÁTOZ – a puffer nem elég meleg" : "LIMITING – the tank is not warm enough", cold: hu ? "HIDEG A PUFFER – a minimum sem jön ki" : "TANK TOO COLD – not even the minimum", stale: hu ? "az utolsó jó pufferérték szerint" : "by the last good tank reading", no_data: hu ? "nincs pufferadat – nem korlátoz" : "no tank reading – not limiting" })[dec.cap_state] || dec.cap_state || null, ["limited", "cold", "no_data"].includes(dec.cap_state)],
      [hu ? "Hiányzó hőmérséklet" : "Shortfall", dec.shortfall ? `${this._num(dec.shortfall, 1)} °C` : null],
      [hu ? "Nyers cél" : "Raw target", dec.raw != null ? this._deg(Math.round(dec.raw * 10) / 10) : null],
      [hu ? "Miért" : "Why", this._reason(dec.reason)],
      [hu ? "Következő módosítás legkorábban" : "Next change at the earliest", det.next_allowed ? this._val(det.next_allowed) : null],
      [hu ? "Utolsó módosítás" : "Last change", det.last_change ? this._val(det.last_change) : null],
      [t.outdoor, dec.outdoor != null ? this._deg(dec.outdoor) : (hu ? "nincs – a cél marad" : "none – the target stays")],
      [hu ? "Görbe" : "Curve", det.curve != null ? `${this._deg(det.curve)} (${this._num(cfg.circuit_slope, 2)} × , ${this._deg(dec.t_room)})` : null],
      // the circulation (pump enable) and the target are two values
      [hu ? "Keringetés engedélye" : "Pump enable", dec.demand ? (hu ? "igen – van tartós igény" : "yes – lasting demand") : (hu ? "nem – szünet" : "no – pause"), !!dec.demand],
      [hu ? "Görbe helyiség-célja" : "Curve's room target", det.room_from ? `${this._deg(dec.t_room)} · ${({ demand: hu ? "igénylő zónák" : "zones asking", zones: hu ? "zónák célja (szünet, nem esik)" : "zones' target (pause, kept)", default: hu ? "alapérték" : "fallback" })[det.room_from] || det.room_from}` : null],
      [hu ? "Helyiség-korrekció" : "Room correction", det.correction ? `+${this._num(det.correction, 1)} °C` : null],
      [hu ? "Határok" : "Limits", `${this._deg(cfg.circuit_flow_min)} – ${this._deg(cfg.circuit_flow_max)}`],
      // the slow room feedback
      // the chain demand → pump → flow (watching only)
      ...(() => { const w = det.watch; if (!w || w.state === "not_watched") return [[hu ? "Kör felügyelete" : "Circuit watch", cfg.circuit_watch === false ? (hu ? "kikapcsolva" : "off") : (hu ? "nincs szivattyú/előremenő megadva" : "no pump / flow entity given")]];
        const st = { idle: hu ? "nincs hőigény" : "no heat demand", wait_pump: hu ? "a szivattyú indulására vár" : "waiting for the pump", no_pump: hu ? "HIBA: a szivattyú nem indult el" : "PROBLEM: the pump did not start", wait_flow: hu ? "az előremenő változására vár" : "waiting for the flow to move", no_flow: hu ? "HIBA: fut a szivattyú, de az előremenő nem változik" : "PROBLEM: the pump runs but the flow does not move", ok: hu ? "rendben" : "fine", pump_only: hu ? "a szivattyú fut (előremenő nincs megadva)" : "the pump runs (no flow thermometer)" }[w.state] || w.state;
        const tm = ["wait_pump", "no_pump"].includes(w.state) && w.demand_min != null ? ` · ${this._num(w.demand_min, 0)} / ${Math.round(w.pump_s / 60)} ${hu ? "perc" : "min"}` : ["wait_flow", "no_flow"].includes(w.state) && w.pump_min != null ? ` · ${this._num(w.pump_min, 0)} / ${Math.round(w.flow_s / 60)} ${hu ? "perc" : "min"}${w.base != null ? ` · ${hu ? "induláskor" : "at the start"} ${this._deg(w.base)}` : ""}` : "";
        return [[hu ? "Kör felügyelete" : "Circuit watch", `${st}${tm}${w.pump_unknown ? (hu ? " · a szivattyú állapota nem ismert" : " · the pump's state is not known") : ""}`, w.problem]]; })(),
      [hu ? "Tartós igazítás" : "Lasting adjustment", cfg.circuit_room_trim ? `${det.trim >= 0 ? "+" : ""}${this._num(det.trim ?? 0, 1)} °C${det.trim_why ? ` (${({ rooms_short: hu ? "a helyiségek elmaradtak" : "rooms fell short", rooms_easy: hu ? "a helyiségek könnyen tartották" : "rooms held easily" })[det.trim_why] || det.trim_why})` : ""} · ${hu ? "most" : "now"}: ${hu ? "éhes" : "hungry"} ${det.trim_hungry_pct ?? "–"}%, ${hu ? "tartja" : "holding"} ${det.trim_easy_pct ?? "–"}%, ${hu ? "fűt" : "heating"} ${det.trim_duty_pct ?? "–"}%` : (hu ? "kikapcsolva" : "off")],
      [hu ? "Ritkítás" : "Hold", `±${this._num(cfg.circuit_deadband, 1)} °C · ${this._num((cfg.circuit_confirm_s || 0) / 60, 0)} / ${this._num((cfg.circuit_min_interval_s || 0) / 60, 0)} perc · ≤ +${this._num(cfg.circuit_max_rise, 1)} °C`],
    ]));
    if (buf && buf.flow != null) {
      this._nextMark = [62, 202];
      cards.push(this._card(20, 520, hu ? "Puffer ennek a körnek" : "Tank for this circuit", [
        [hu ? "Kell legalább (teteje)" : "Needs at the top", this._deg(buf.need)],
        [hu ? "Elég meleg" : "Warm enough", buf.satisfied == null ? null : buf.satisfied ? t.yes : t.no, buf.satisfied === false],
        [hu ? "Használható hő (becslés)" : "Usable heat (estimate)", buf.usable_kwh != null ? this._kwh(buf.usable_kwh) : null],
      ]));
    }
    this._nextMark = [822, 122];
    cards.push(this._card(840, 20, t.zones, zones.map((z) => [this._ename(z.name), `${z.asking ? (hu ? "kér" : "asks") : (dec.lasting || []).includes(z.name) ? (hu ? "tartós igény" : "lasting demand") : "–"}${z.indoor != null ? " · " + this._deg(z.indoor) : ""}${z.target != null ? " → " + this._deg(z.target) : ""}${z.fault ? " · fault" : ""}`, z.asking])));
    return { svg: svg.join(""), cards: cards.join("") };
  }

  // ---------------------------------------------------------------- page
  _render() {
    if (!this.shadowRoot) return;
    const t = this._t, d = this._d;
    PANEL_LANG = this._hu ? "hu" : "en";
    const list = this._list || [];
    // one tab per home – the rooms, TRV heads and the other heat sources of a house are picked on its
    // drawing and in "Heat sources in the house" (listed every one of them up here as well)
    const byHost = {};
    for (const e of list) if (e.house && list.some((h) => h.entry_id === e.house)) (byHost[e.house] = byHost[e.house] || []).push(e);
    const pick = list.filter((e) => !(e.house && byHost[e.house]?.includes(e))).map((e) => {
      const mine = e.entry_id === this._sel || (byHost[e.entry_id] || []).some((m) => m.entry_id === this._sel);
      return `<button class="pick ${mine ? "sel" : ""}" data-entry="${esc(e.entry_id)}">
      <b>${esc(e.title)}</b><small>${esc((SOURCE[this._hu ? "hu" : "en"][e.heat_source] || e.role || "") + (e.mode === "active" ? " · " + t.live : " · " + t.shadow))}</small></button>`;
    }).join("");
    let main = "";
    if (!list.length) main = `<div class="empty">${esc(this._err || t.noinst)}</div>`;
    else if (d) {
      const dr = this._drawing();
      const dec = d.decision || {};
      // the circuit / tank / heat pump coordination have no source, system or control – their role in words
      const roleTxt = (ROLE_TXT[this._hu ? "hu" : "en"] || {})[d.role];
      const headSub = roleTxt && !d.heat_source ? roleTxt
        : [SOURCE[this._hu ? "hu" : "en"][d.heat_source] || d.role, SYSTEM[this._hu ? "hu" : "en"][d.system] || d.system || "", CONTROL[d.control] || d.control || ""].filter(Boolean).join(" · ");
      const head = `<div class="head"><h2>${esc(d.title)}</h2><span>${esc(headSub)}</span>
        <span class="badge ${d.mode === "active" ? "live" : ""}">${d.mode === "active" ? t.live : t.shadow}</span>
        ${this._roomKey() ? `<span class="badge room">${esc(t.room)}: ${esc(this._roomData()?.name || this._roomKey())}</span>` : ""}
        ${this._trv ? `<span class="badge">${esc(t.trv)}: ${esc(((list.find((x) => x.entry_id === d.entry_id) || {}).trvs || []).find((h) => h.entity_id === this._trv)?.name || this._trv)} · ${esc(trvSources(d).find((x) => x.startsWith((ENTS(d, "room_trvs") || []).find((e) => e.entity_id === this._trv)?.name + ":"))?.split(": ").slice(1).join(": ") || "")}</span>` : ""}</div>`;
      const decision = d.role === "standalone" || d.role === "zone"
        ? `<div class="reason">${esc(this._reason(dec.reason))}</div><div class="txt">${esc(this._hu ? d.text_hu : d.text_en)}</div>
          <div class="bar"><i style="width:${Math.round((dec.demand || 0) * 100)}%"></i></div>
          ${this._rows({ output: dec.output, actual: d.actual, limited_by: dec.limited_by, fault: dec.fault, manual: dec.manual, manual_until: dec.manual_until, target: dec.target, indoor: dec.indoor, outdoor: dec.outdoor, flow_setpoint: dec.flow_setpoint, external: dec.external, loss_kw_per_k: dec.loss_kw_per_k, heat_need_kw: dec.heat_need_kw, other_heat_kw: dec.other_heat_kw })}
          ${dec.details && Object.keys(dec.details).length ? `<div class="grp">${esc(this._key("details"))}</div>${this._rows(dec.details)}` : ""}
          ${dec.shadow ? `<div class="grp">${esc(this._key("shadow"))}</div>${this._rows(dec.shadow)}` : ""}`
        : this._rows(dec);
      const rd = this._roomData();
      const side = [
        this._plain(rd),
        rd ? this._section("room", `${t.room}: ${rd.name}`, this._roomRows(rd) + this._wkButton(rd), "mdi:door-open") : "",
        this._hd ? this._section("house_src", t.houseSrc, this._houseSources(), "mdi:home-lightning-bolt-outline") : "",
        this._section("decision", t.decision, decision, "mdi:head-cog-outline"),
        this._rd && this._rdId === d.entry_id && this._rd.ready != null ? this._section("ready", `${this._hu ? "Élesíthető?" : "Ready to go live?"} – ${this._rd.head}`, this._ready(), this._rd.ready ? (this._rd.warns ? "mdi:check-circle-outline" : "mdi:check-circle") : "mdi:alert-octagon-outline") : "",
        this._ad && this._adId === d.entry_id && (this._ad.items || []).length ? this._section("advice", this._hu ? "Tanácsok az elmúlt napok adataiból" : "Advice from the last days", this._advice(), "mdi:lightbulb-on-outline") : "",
        d.role === "circuit" && OV ? this._section("curve", this._hu ? "Fűtési görbe" : "Heating curve", OV.curveSvg(d.config || {}, { ...(d.decision || {}), plc: (() => { const e = (d.entities?.circuit_output_entity || [])[0]; return e ? Number(e.state) : null; })() }, { lang: this._hu ? "hu" : "en" })
          + `<div class="muted">${esc(this._hu ? "Kék: a görbe a helyiség céljánál; narancs szaggatott: helyiséghiánnyal korrigálva; szürke: a korlátok; kör: számított, zöld négyzet: kiadott cél, lila háromszög: a PLC célja most." : "Blue: the curve at the room target; orange dashed: corrected by the room deficit; grey: the limits; dot: worked out, green square: given out, purple triangle: the PLC's target now.")}</div>`, "mdi:chart-bell-curve-cumulative") : "",
        d.role === "hp_coord" && OV && OV.hpChartSvg ? this._section("hp_chart", this._hu ? "Hőszivattyú célja – 24 óra" : "Heat pump target – 24 h", OV.hpChartSvg(this._hph, { lang: this._hu ? "hu" : "en", cop: this._copCurve() }) + this._copToggle()
          + `<div class="muted">${esc(this._hu ? "Nyers: amit a HC most számol; kiadott: ritkítva; kiküldve: a beállított kerekítéssel ténylegesen írt érték; a hőszivattyú beállítása: amit a készülék visszajelez; mért víz: a hőszivattyú vízhőmérője (ha meg van adva); COP (jobb tengely): az aktív futás utolsó perceinek hőenergiája / villamos energiája, ahol nem fűt, megszakad." : "Raw: what HC works out now; given out: after the hold; sent: the value really written, rounded as set; the unit's setpoint: what the device reports back; measured water: the unit's water thermometer (when given); COP (right axis): heat over electricity of the last minutes of active running, broken where it does not heat.")}</div>`, "mdi:chart-line") : "",
        d.presets ? this._section("presets", t.presets, this._presets() + this._wkButton(null), "mdi:calendar-clock") : "",
        this._section("devices_in", t.devices_in, this._devices(false), "mdi:thermometer-lines"),
        this._section("devices_out", t.devices_out, this._devices(true), "mdi:electric-switch"),
        d.inputs ? this._section("inputs", t.inputs, this._inputs(), "mdi:import") : "",
        this._section("inner", t.inner, d.state ? this._rows({ ...(d.live || {}), ...d.state }) : this._rows({ state: d.state, zones: d.zones }), "mdi:memory"),
        d.health ? this._section("health", t.health, this._rows(d.health), "mdi:heart-pulse") : "",
        d.drift ? this._section("drift", this._hu ? "Hőmérő-ellenőrzés (tanúk)" : "Thermometer check (witnesses)", this._rows(d.drift), "mdi:thermometer-check") : "",
        d.role === "standalone" || d.role === "zone" ? this._section("measures", t.measures, this._measures(), "mdi:gauge") : "",
        d.live?.house ? this._section("house_model", this._hu ? "Ház-modell" : "House model", this._houseModel(), "mdi:home-thermometer-outline") : "",
        (d.room_list || []).length ? this._section("room_list", t.roomList, this._roomTable(), "mdi:home-group") : "",
        d.rooms && (d.rooms.advice?.length || Object.keys(d.rooms.trv || {}).length) ? this._section("rooms", t.rooms, this._rows(d.rooms), "mdi:floor-plan") : "",
        d.zone && Object.keys(d.zone).length ? this._section("zone", t.zone, this._rows(d.zone), "mdi:texture-box") : "",
        d.cost ? this._section("cost", t.cost, this._rows(d.cost), "mdi:cash") : "",
        d.role === "standalone" || d.role === "zone" ? this._section("matrix", this._hu ? "Adat-mátrix" : "Data matrix", this._matrix(), "mdi:table") : "",
        this._section("settings", t.settings, d.role === "standalone" || d.role === "zone" ? this._settings() : this._rows(d.config), "mdi:tune"),
        d.log ? this._section("log", t.log, this._log(), "mdi:history") : "",
      ].join("");
      // house drawing | overview | hydraulic diagram – the latter two for the whole house
      const all = [this._hd || d, ...(this._hd ? (this._members || []) : [])].filter(Boolean);
      const multi = OV && (all.length > 1 || ["circuit", "buffer", "hp_coord"].includes(d.role));
      const hasEnergy = d.role !== "lite";  // 0.113.0: every heat source's energy against the outdoor temperature
      const tabList = [["house", this._hu ? "Rajz" : "Drawing"], ...(multi ? [["overview", this._hu ? "Áttekintés" : "Overview"], ["schematic", this._hu ? "Rendszerrajz" : "Hydraulic diagram"]] : []),
        ...(hasEnergy ? [["energy", this._hu ? "Energia" : "Energy"]] : [])];
      const view = tabList.some(([k]) => k === this._view) ? this._view : "house";
      const L2 = this._hu ? "hu" : "en";
      const tabs = tabList.length > 1 ? `<div class="ovtabs">${tabList
        .map(([k, n]) => `<button data-view="${k}" class="${view === k ? "sel" : ""}">${esc(n)}</button>`).join("")}</div>` : "";
      let pic = dr.house ? `<div class="houseslot"></div>` : `<svg viewBox="0 0 1000 700">${dr.svg}${this._markSvg()}</svg>`, dcards = dr.cards;
      // a home with a floor plan – the cutaway, the plan from above or the dollhouse, with the last hours' replay
      const fpRooms = view === "house" && dr.house ? this._fpRooms() : null, hasPic = !!(fpRooms && (this._hd || this._d)?.home_plan?.image);
      let hv = fpRooms ? this._hview : "cut";
      if (hv === "pic" && !hasPic) hv = "cut";
      const hvsw = fpRooms ? `<div class="hvsw">${[...(hasPic ? [["pic", this._hu ? "Kép" : "Picture"]] : []), ["cut", this._hu ? "Metszet" : "Cutaway"], ["plan", this._hu ? "Alaprajz" : "Floor plan"], ["iso", this._hu ? "Babaház" : "Dollhouse"]]
        .map(([k, n]) => `<button data-hview="${k}" class="${hv === k ? "sel" : ""}">${esc(n)}</button>`).join("")}${hv === "iso" ? `<button data-fprot title="${esc(this._hu ? "Forgatás 90°" : "Rotate 90°")}"><ha-icon icon="mdi:rotate-right"></ha-icon></button>` : ""}</div>` : "";
      if (fpRooms && hv !== "cut") { pic = hv === "pic" ? this._picView(fpRooms) : this._fpView(fpRooms, hv); }
      if (view === "energy") { pic = `<div class="enslot"></div>`; dcards = ""; }
      else if (view === "overview") { pic = `<div class="ovwrap">${OV.renderOverview(all, { lang: L2 })}</div>`; dcards = ""; }
      else if (view === "schematic") {  // two depths and an info-first part panel beside the drawing
        const depth = this._schDepth(), part = this._schKey && OV.partInfo ? OV.partInfo(all, this._schKey, { lang: L2, depth, reason: (r) => this._reason(r) }) : "";
        if (!part) this._schKey = null;
        pic = `${OV.depthSwitch ? OV.depthSwitch(depth, { lang: L2 }) : ""}<div class="schlay"><div class="schwrap">${OV.renderSchematic(all, { lang: L2, depth })}</div>${part}</div>`; dcards = "";
      }
      const aiHost = this._hd || d;  // the house's AI analysis – a button on the drawing, the report on a tap
      const aiBtn = view === "house" && hv === "cut" && aiHost.ai_report ? this._aiButton(aiHost.ai_report) : "";  // on the cutaway only
      // full screen (the button, or a phone on its side) and the details opened / closed beside the drawing
      const fsOn = this._fsOn, sideOpen = this._sideOpen;
      const fsT = fsOn ? (this._hu ? "Kilépés a teljes képernyőből" : "Leave full screen") : (this._hu ? "Teljes képernyő" : "Full screen");
      const ctl = `<div class="dctl">${!fsOn ? `<button class="dbtn sidebtn" data-side aria-pressed="${sideOpen}"><ha-icon icon="${sideOpen ? "mdi:dock-right" : "mdi:page-layout-sidebar-right"}"></ha-icon>${esc(this._hu ? (sideOpen ? "Részletek elrejtése" : "Részletek") : (sideOpen ? "Hide details" : "Details"))}</button>` : ""}
        <button class="dbtn" data-fs title="${esc(fsT)}" aria-label="${esc(fsT)}"><ha-icon icon="${fsOn ? "mdi:fullscreen-exit" : "mdi:fullscreen"}"></ha-icon></button></div>`;
      main = `${head}<div class="grid ${sideOpen ? "" : "noside"}"><div class="draw ${fsOn ? "fs" : ""}"><div class="dhead"><div class="dleft">${tabs}${hvsw}</div>${ctl}</div><div class="stage">${aiBtn}${pic}<div class="cards">${fsOn ? "" : dcards}</div></div></div>
        <div class="side">${side}</div></div>`;
    } else main = `<div class="empty">${esc(this._err || "…")}</div>`;

    const scroll = this.shadowRoot.querySelector(".side")?.scrollTop || 0;
    const aiScroll = this.shadowRoot.querySelector(".aibox")?.scrollTop || 0;  // the refresh keeps it
    const pickScroll = this.shadowRoot.querySelector(".picks")?.scrollLeft || 0;
    this.shadowRoot.innerHTML = `<style>${CSS}${OV ? OV.OV_CSS : ""}${FP ? FP.FP_CSS + FP.PIC_CSS : ""}</style>
      <div class="top"><ha-icon icon="mdi:information-outline"></ha-icon><h1>${t.title}</h1>${this._ver() ? `<span class="ver" title="HC Thermostat">v${esc(this._ver())}</span>` : ""}<div class="picks">${pick}</div><span class="muted">${t.refresh}</span></div>
      <div class="main">${main}</div>${this._aiOpen && (this._hd || this._d)?.ai_report ? this._aiModal((this._hd || this._d).ai_report) : ""}${this._wk ? this._wkModal() : ""}`;
    this._fpBind();
    const enSlot = this.shadowRoot.querySelector(".enslot");
    if (enSlot) {  // the Energy view: one element kept across refreshes (it caches its own data)
      if (!this._energy) {
        loadEnergy().then((m) => { if (m && !this._energy) { this._energy = document.createElement("hc-energy-view"); this._render(); } });
        enSlot.textContent = "…";
      } else {
        this._energy.lang = this._hu ? "hu" : "en";
        this._energy.entryId = this._sel;
        enSlot.appendChild(this._energy);
        this._energy.hass = this._hass;
      }
    }
    const slot = this.shadowRoot.querySelector(".houseslot");
    if (!slot && this._d) this._houseUpdate();  // the plan views read the cutaway's model (room readings)
    if (slot) {  // one element kept across refreshes
      const el = this._houseEl();
      el.toggleAttribute("scroll", !!this._mq?.up?.matches && !this._fsOn);
      slot.appendChild(el); this._houseUpdate();
    }
    this.shadowRoot.querySelector("[data-fs]")?.addEventListener("click", () => {
      if (this._mq?.side?.matches && !this._fs) return;  // on its side the phone stays full screen
      this._fs = !this._fs; this._render();
    });
    this.shadowRoot.querySelector("[data-side]")?.addEventListener("click", () => {
      this._side = this._sideOpen ? "closed" : "open";
      try { localStorage.setItem("hc-info:side", this._side); } catch (e) { /* private mode */ }
      this._render();
    });
    const side = this.shadowRoot.querySelector(".side");
    if (side) side.scrollTop = scroll;
    const aiBox = this.shadowRoot.querySelector(".aibox");
    if (aiBox) aiBox.scrollTop = aiScroll;
    const picks = this.shadowRoot.querySelector(".picks"), selPick = this.shadowRoot.querySelector(".pick.sel");
    if (picks) picks.scrollLeft = pickScroll;  // the refresh keeps the picker where it was
    if (this._scrollPick && picks && selPick) {  // opened by a URL: show the chosen instance (or TRV head)
      this._scrollPick = false;
      picks.scrollLeft = selPick.offsetLeft - picks.offsetLeft - 8;
    }
    this.shadowRoot.querySelectorAll("[data-entry]").forEach((b) => b.addEventListener("click", () => this._choose(b.dataset.entry, b.dataset.trv, b.dataset.room)));
    this.shadowRoot.querySelectorAll("[data-view]").forEach((b) => b.addEventListener("click", () => {
      this._view = b.dataset.view;
      try { localStorage.setItem("hc-info:view", this._view); } catch (e) { /* private mode */ }
      this._render();
    }));
    this.shadowRoot.querySelectorAll(".ovwrap [data-key]").forEach((b) => b.addEventListener("click", (ev) => { ev.stopPropagation(); this._pickPart(b.dataset.key); }));
    // on the hydraulic diagram a tap first tells about the part; "Open" goes to the instance as before
    this.shadowRoot.querySelectorAll(".schwrap [data-key]").forEach((b) => {
      if (this._schKey && b.dataset.key === this._schKey) b.classList.add("ssel");
      b.addEventListener("click", (ev) => { ev.stopPropagation(); this._schKey = this._schKey === b.dataset.key ? null : b.dataset.key; this._render(); });
    });
    this.shadowRoot.querySelectorAll("[data-sch-open]").forEach((b) => b.addEventListener("click", (ev) => { ev.stopPropagation(); const k = b.dataset.schOpen; this._schKey = null; this._pickPart(k); }));
    this.shadowRoot.querySelectorAll("[data-sch-close]").forEach((b) => b.addEventListener("click", (ev) => { ev.stopPropagation(); this._schKey = null; this._render(); }));
    this.shadowRoot.querySelectorAll("[data-sch-depth]").forEach((b) => b.addEventListener("click", () => {
      try { localStorage.setItem("hc-info:depth", b.dataset.schDepth); } catch (e) { /* private mode */ }
      this._depth = b.dataset.schDepth;
      this._render();
    }));
    this.shadowRoot.querySelectorAll("details[data-sec]").forEach((el) => el.addEventListener("toggle", () => { this._open[el.dataset.sec] = el.open; }));
    // the AI analysis – open / close / make now
    this.shadowRoot.querySelectorAll("[data-ai]").forEach((b) => b.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const act = b.dataset.ai;
      if (act === "open") { this._aiOpen = true; this._render(); }
      else if (act === "close") { if (ev.target === b) { this._aiOpen = false; this._render(); } }
      else if (act === "run") this._aiRun();
    }));
    this._wkBind();
    this.shadowRoot.querySelectorAll("[data-cop]").forEach((b) => b.addEventListener("change", () => {
      try { localStorage.setItem("hc-info:cop", b.checked ? "on" : "off"); } catch (e) { /* private mode */ }
      this._render();
    }));
  }

  // --- the weekly program editor ------------------------------------------------------------------------------
  _wkButton(room) {
    const d = this._d, hu = this._hu;
    if (!d || !(d.role === "standalone" || d.role === "zone") || !d.presets) return "";
    if (room && !(room.trv && room.heated !== false)) return "";
    const prog = room ? room.own?.week : d.presets.week;
    const on = !!(prog && Object.values(prog).some((x) => x && x.length));
    const label = on ? (hu ? "Heti program – szerkesztés" : "Weekly program – edit") : (hu ? "Heti program beállítása" : "Set a weekly program");
    const note = room && room.mode !== "own" ? `<div class="muted">${esc(hu ? "Most a ház célját követi; mentéskor saját időzítésre vált (a ház céljaiból indulva)." : "It follows the house now; saving gives it its own schedule (starting from the house's targets).")}</div>` : "";
    return `<div class="wkrow"><button class="wkbtn ${on ? "on" : ""}" data-wk="open" data-wkroom="${esc(room ? room.key : "")}"><ha-icon icon="mdi:calendar-week"></ha-icon>${esc(label)}</button>
      <span class="muted">${esc(on ? (hu ? "aktív" : "active") : room && room.mode !== "own" ? (hu ? "most: a házat követi" : "now: follows the house") : (hu ? "most: éjszakai sáv" : "now: night window"))}</span></div>${note}`;
  }

  _wkOpen(roomKey) {
    const d = this._d, room = roomKey ? (d.room_list || []).find((r) => r.key === roomKey) : null;
    const p = d.presets || {}, lv = p.levels || {};
    const own = room?.own, off = room ? Number(room.offset || 0) : 0;
    const targets = room ? (own ? { comfort: own.comfort, home: own.home, sleep: own.night, eco: own.eco }
      : { comfort: lv.comfort + off, home: lv.home + off, sleep: lv.sleep + off, eco: lv.eco + off }) : { ...lv };
    const prog = room ? own?.week : p.week;
    const night = room && own ? [own.night_start, own.night_end] : (p.night || ["22:00", "06:00"]);
    this._wk = { room: roomKey || null, title: room ? room.name : d.title, entry: d.entry_id, brush: "home",
      grid: WK.grid(prog, night), targets, busy: false, err: null };
    this._render();
  }

  _wkModal() {
    const w = this._wk, hu = this._hu;
    const days = hu ? ["H", "K", "Sze", "Cs", "P", "Szo", "V"] : ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    const names = WK.NAMES[hu ? "hu" : "en"];
    const brushes = WK.LEVELS.map((lv) => `<label class="wkbrush ${w.brush === lv ? "sel" : ""}" data-wkbrush="${lv}"><i class="wkc-${lv}"></i>${esc(names[lv])}
      <input type="number" step="0.5" min="5" max="30" data-wkt="${lv}" value="${w.targets[lv] != null ? Number(w.targets[lv]).toFixed(1) : ""}"> °C</label>`).join("");
    const hours = Array.from({ length: 9 }, (_, i) => `<span style="left:${(i * 3 / 24) * 100}%">${i * 3}</span>`).join("");
    const rows = w.grid.map((row, di) => `<div class="wkday"><b>${esc(days[di])}</b><div class="wkcells" data-wkday="${di}">${row.map((lv, ci) => `<i class="wkc-${lv}" data-c="${ci}"></i>`).join("")}</div></div>`).join("");
    return `<div class="aimodal wkmodal" data-wk="close"><div class="aibox wkbox">
      <div class="aihead"><ha-icon icon="mdi:calendar-week"></ha-icon><b>${esc(hu ? "Heti program" : "Weekly program")} – ${esc(w.title)}</b>
        <button class="aix" data-wk="close"><ha-icon icon="mdi:close" style="pointer-events:none"></ha-icon></button></div>
      <div class="muted">${esc(hu ? "Válassz szintet, majd húzással fesd át a sávokat (15 perces lépés). A szint hőmérséklete itt is átírható – minden sáva követi. Jelenlét (távol, szabadság), kézi cél és mód továbbra is felülírja."
        : "Pick a level and paint the slots by dragging (15-minute steps). A level's temperature can be changed here too – all its slots follow. Presence (away, vacation), a manual target and a preset still win.")}</div>
      <div class="wkbrushes">${brushes}</div>
      <div class="wkgrid"><div class="wkhours">${hours}</div>${rows}</div>
      <div class="wktools">
        <button data-wk="copy_wd">${esc(hu ? "Hétfő → K–P" : "Monday → Tue–Fri")}</button>
        <button data-wk="copy_we">${esc(hu ? "Szombat → V" : "Saturday → Sun")}</button>
        <button data-wk="template">${esc(hu ? "Minta" : "Template")}</button>
        <button data-wk="clear">${esc(hu ? "Program törlése (vissza az éjszakai sávra)" : "Remove the program (back to the night window)")}</button>
      </div>
      ${w.err ? `<div class="aiwarn">${esc(w.err)}</div>` : ""}
      <div class="aifoot"><span class="muted">${esc(hu ? "Mentéskor a példány újratölt (pár másodperc)." : "Saving reloads the instance (a few seconds).")}</span>
        <button class="airun" data-wk="save" ${w.busy ? "disabled" : ""}>${esc(w.busy ? (hu ? "Mentés…" : "Saving…") : (hu ? "Mentés" : "Save"))}</button></div>
    </div></div>`;
  }

  _wkBind() {
    const root = this.shadowRoot;
    root.querySelectorAll("[data-wk]").forEach((b) => b.addEventListener("click", (ev) => {
      const act = b.dataset.wk;
      if (act === "open") { ev.stopPropagation(); this._wkOpen(b.dataset.wkroom || null); return; }
      if (!this._wk) return;
      if (act === "close") { if (ev.target === b) { this._wk = null; this._render(); } return; }
      ev.stopPropagation();
      const g = this._wk.grid;
      if (act === "copy_wd") for (let d = 1; d <= 4; d++) g[d] = g[0].slice();
      else if (act === "copy_we") g[6] = g[5].slice();
      else if (act === "template") this._wk.grid = WK.template();
      else if (act === "clear") { this._wkSave(true); return; }
      else if (act === "save") { this._wkSave(false); return; }
      this._render();
    }));
    if (!this._wk) return;
    root.querySelectorAll("[data-wkbrush]").forEach((el) => el.addEventListener("click", (ev) => {
      if (ev.target.tagName === "INPUT") return;
      this._wk.brush = el.dataset.wkbrush;
      root.querySelectorAll("[data-wkbrush]").forEach((x) => x.classList.toggle("sel", x === el));
    }));
    root.querySelectorAll("[data-wkt]").forEach((inp) => inp.addEventListener("change", () => {
      const v = Number(inp.value);
      if (Number.isFinite(v)) this._wk.targets[inp.dataset.wkt] = Math.min(30, Math.max(5, v));
    }));
    const grid = root.querySelector(".wkgrid");
    if (!grid) return;
    let painting = false;
    const paint = (x, y) => {
      const el = root.elementFromPoint ? root.elementFromPoint(x, y) : null;
      const cell = el && el.dataset && el.dataset.c != null ? el : null;
      const day = cell?.parentElement?.dataset.wkday;
      if (!cell || day == null) return;
      const lv = this._wk.brush;
      if (this._wk.grid[day][cell.dataset.c] === lv) return;
      this._wk.grid[day][cell.dataset.c] = lv;
      cell.className = `wkc-${lv}`;
    };
    grid.addEventListener("pointerdown", (ev) => { painting = true; ev.preventDefault(); paint(ev.clientX, ev.clientY); });
    grid.addEventListener("pointermove", (ev) => { if (painting) paint(ev.clientX, ev.clientY); });
    const stop = () => { painting = false; };
    grid.addEventListener("pointerup", stop); grid.addEventListener("pointerleave", stop); grid.addEventListener("pointercancel", stop);
  }

  async _wkSave(clear) {
    const w = this._wk;
    if (!w || w.busy) return;
    w.busy = true; w.err = null; this._render();
    try {
      await this._hass.callWS({ type: "hc_thermostat/week_set", entry_id: w.entry, room: w.room,
        program: clear ? null : WK.raw(w.grid), targets: w.targets });
      this._wk = null;
      setTimeout(() => this._load(), 3000);  // the instance reloads with it
      this._render();
    } catch (e) {
      w.busy = false; w.err = String(e?.message || e); this._render();
    }
  }

  // --- the house's AI analysis ------------------------------------------------------------------------------
  _aiButton(r) {
    const hu = this._hu, ai = r.ai || {}, todos = (ai.todos || []).length;
    const label = ai.score != null ? `AI ${Math.round(ai.score)}/10${todos ? ` · ${todos} ${hu ? "teendő" : todos === 1 ? "to do" : "to do"}` : ""}`
      : r.day ? (hu ? "AI – csak számok" : "AI – numbers only") : (hu ? "AI-elemzés" : "AI analysis");
    const cls = ai.score == null ? "" : ai.score >= 8 ? "good" : ai.score >= 5 ? "mid" : "bad";
    return `<button class="aibtn ${cls}" data-ai="open" title="${esc(hu ? "A ház előző napi fűtésének AI-elemzése" : "AI analysis of the house's heating yesterday")}"><ha-icon icon="mdi:robot-outline"></ha-icon>${esc(label)}</button>`;
  }

  _aiModal(r) {
    const hu = this._hu, ai = r.ai || {}, f = r.facts || {};
    const list = (xs) => (xs && xs.length ? `<ul>${xs.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : `<div class="muted">${esc(hu ? "nincs" : "none")}</div>`);
    const n = (v, d = 1) => (v == null ? "–" : this._num(v, d));
    const rows = (f.members || []).map((m) => {
      const th = m.thermostat || {}, room = th.room || {}, tg = th.target || {}, e = m.energy || {};
      const energy = e.fuel != null ? `${n(e.fuel, 2)} ${e.unit || (hu ? "egység" : "units")}${e.heat_kwh != null ? ` = ${this._kwh(e.heat_kwh)}` : ""}`
        : e.electric_kwh != null ? this._kwh(e.electric_kwh) : "–";
      return `<tr><td>${esc(m.name)}</td><td>${room.mean != null ? `${n(room.mean)} (${n(room.min)}–${n(room.max)})` : "–"}</td>
        <td>${tg.mean != null ? n(tg.mean) : "–"}</td><td>${th.cold_h != null ? n(th.cold_h) : "–"} / ${th.overheated_h != null ? n(th.overheated_h) : "–"}</td>
        <td>${th.heating ? `${n(th.heating.hours)} h · ${th.heating.starts}×` : m.hp_enable ? `${n(m.hp_enable.hours)} h · ${m.hp_enable.starts}×` : "–"}</td>
        <td>${esc(energy)}${e.how ? ` <small>(${esc(hu ? (e.how === "measured" ? "mért" : "becsült") : e.how)})</small>` : ""}${e.cost != null ? `<br>${n(e.cost, 0)} ${esc(e.currency || "")}` : ""}</td></tr>`;
    }).join("");
    const busy = this._aiBusy || r.running;
    return `<div class="aimodal" data-ai="close"><div class="aibox">
      <div class="aihead"><ha-icon icon="mdi:robot-outline"></ha-icon><b>${esc(hu ? "AI-elemzés" : "AI analysis")} – ${esc(f.house || "")}</b>
        <span class="muted">${esc(r.day || "")}</span><button class="aix" data-ai="close"><ha-icon icon="mdi:close" style="pointer-events:none"></ha-icon></button></div>
      ${!r.configured ? `<div class="aiwarn">${esc(hu ? "Nincs AI Task entitás megadva (Beállítások → Funkciók): csak a számok készülnek el, és nincs napi elemzés." : "No AI Task entity is set (Settings → Functions): only the numbers are made, and there is no daily analysis.")}</div>` : ""}
      ${r.error ? `<div class="aiwarn">${esc(hu ? "Az AI nem válaszolt: " : "The AI did not answer: ")}${esc(r.error)}</div>` : ""}
      ${ai.score != null ? `<div class="aiscore">${esc(hu ? "Pontszám" : "Score")}: <b>${Math.round(ai.score)}/10</b></div>` : ""}
      ${ai.summary ? `<p>${esc(ai.summary)}</p>` : ""}
      ${r.ai ? `<h4>${esc(hu ? "Megfigyelések" : "Observations")}</h4>${list(ai.observations)}<h4>${esc(hu ? "Teendők (csak javaslat, a HC semmit nem állít át)" : "Things to do (advice only – HC changes nothing)")}</h4>${list(ai.todos)}` : ""}
      ${f.members ? `<h4>${esc(hu ? "A HC számai (a naplóból)" : "HC's numbers (from the recorder)")}</h4>
        ${f.outdoor ? `<div class="muted">${esc(hu ? "Kint" : "Outdoor")}: ${n(f.outdoor.mean)} °C (${n(f.outdoor.min)}–${n(f.outdoor.max)})</div>` : ""}
        <div class="aitab"><table><tr><th>${esc(hu ? "Példány" : "Instance")}</th><th>${esc(hu ? "Bent °C" : "Room °C")}</th><th>${esc(hu ? "Cél" : "Target")}</th>
        <th>${esc(hu ? "Hideg / túlfűtött h" : "Cold / overheated h")}</th><th>${esc(hu ? "Fűtés" : "Heating")}</th><th>${esc(hu ? "Energia · költség" : "Energy · cost")}</th></tr>${rows}</table></div>` : ""}
      <div class="aifoot"><span class="muted">${r.made ? esc(`${hu ? "Készült" : "Made"}: ${this._val(r.made)}`) : ""}</span>
        <button class="airun" data-ai="run" ${busy ? "disabled" : ""}>${esc(busy ? (hu ? "Készül…" : "Working…") : (hu ? "Elemzés most" : "Analyse now"))}</button></div>
    </div></div>`;
  }

  async _aiRun() {
    const host = this._hd || this._d;
    if (!host || this._aiBusy) return;
    this._aiBusy = true; this._render();
    try {
      host.ai_report = await this._hass.callWS({ type: "hc_thermostat/ai_report_run", entry_id: host.entry_id });
    } catch (e) {
      host.ai_report = { ...(host.ai_report || {}), error: String(e?.message || e) };
    } finally {
      this._aiBusy = false; this._render();
    }
  }
}

// the weekly program's grid – 7 days × 96 quarter hours of a level; the stored form is the changes per day
const WK = {
  LEVELS: ["comfort", "home", "sleep", "eco"],
  NAMES: { hu: { comfort: "Komfort", home: "Otthon", sleep: "Éjszaka", eco: "Eco" }, en: { comfort: "Comfort", home: "Home", sleep: "Night", eco: "Eco" } },
  q(text) { const [h, m] = String(text || "0:0").split(":").map(Number); return Math.max(0, Math.min(95, Math.round(((h || 0) * 60 + (m || 0)) / 15))); },
  grid(prog, night) {
    const has = prog && Object.values(prog).some((x) => x && x.length);
    if (!has) {  // from the night window: sleep inside it, home outside
      const s = WK.q(night?.[0] || "22:00"), e = WK.q(night?.[1] || "06:00");
      const row = Array.from({ length: 96 }, (_, i) => ((s < e ? i >= s && i < e : i >= s || i < e) && s !== e ? "sleep" : "home"));
      return Array.from({ length: 7 }, () => row.slice());
    }
    const days = Array.from({ length: 7 }, (_, d) => (prog[String(d)] || []).map(([tm, lv]) => [WK.q(tm), lv]).sort((a, b) => a[0] - b[0]));
    const lastBefore = (d) => { for (let k = 1; k <= 7; k++) { const p = days[(d - k + 7) % 7]; if (p.length) return p[p.length - 1][1]; } return "home"; };
    return days.map((pts, d) => {
      let lv = lastBefore(d), j = 0;
      return Array.from({ length: 96 }, (_, i) => { while (j < pts.length && pts[j][0] <= i) lv = pts[j++][1]; return lv; });
    });
  },
  raw(grid) {
    const out = {};
    grid.forEach((row, d) => {
      const pts = [];
      row.forEach((lv, i) => { if (i === 0 || lv !== row[i - 1]) pts.push([`${String(Math.floor(i / 4)).padStart(2, "0")}:${String((i % 4) * 15).padStart(2, "0")}`, lv]); });
      out[String(d)] = pts;
    });
    return out;
  },
  template() {  // weekdays: up 6:00, out 8–16 (eco), evening home, night 22:00; weekend: 7:30–23:00 home
    const wd = Array.from({ length: 96 }, (_, i) => (i < 24 || i >= 88 ? "sleep" : i >= 32 && i < 64 ? "eco" : "home"));
    const we = Array.from({ length: 96 }, (_, i) => (i < 30 || i >= 92 ? "sleep" : "home"));
    return [0, 1, 2, 3, 4].map(() => wd.slice()).concat([we.slice(), we.slice()]);
  },
};

const CSS = `
:host { display:block; height:100%; background:var(--primary-background-color); color:var(--primary-text-color); font-family:"HC Info Roboto", Roboto, "Segoe UI", "Helvetica Neue", Arial, sans-serif; }
svg text { font-family:"HC Info Roboto", Roboto, Arial, sans-serif; }
svg text.lbl { fill:var(--primary-text-color); font-size:20px; font-weight:600; }
table.mx td { font-size:12px; } table.mx th { text-align:left; font-weight:500; padding:3px 4px; border-bottom:2px solid var(--divider-color); }
table.mx tr.off td { opacity:.38; }
.tag { display:inline-block; border-radius:6px; padding:0 5px; margin:1px 2px 1px 0; font-size:11px; background:color-mix(in srgb, var(--primary-color) 15%, transparent); }
.tag.all { background:var(--secondary-background-color); }
.top .ver { font-size:12px; font-variant-numeric:tabular-nums; padding:2px 8px; border-radius:10px; background:rgba(255,255,255,.18); white-space:nowrap; flex:none; }
.top { display:flex; align-items:center; gap:12px; padding:10px 16px; background:var(--app-header-background-color, var(--primary-color)); color:var(--app-header-text-color, #fff); flex-wrap:nowrap; }
.top h1 { font-size:20px; margin:0 8px 0 0; font-weight:500; }
.top .muted { color:inherit; opacity:.7; margin-left:auto; font-size:12px; }
.picks { display:flex; gap:6px; flex-wrap:nowrap; overflow-x:auto; min-width:0; flex:1; scrollbar-width:thin; }
.pick { flex:none; }
.top h1 { flex:none; } .top .muted { flex:none; }
.pick { border:1px solid rgba(255,255,255,.4); background:transparent; color:inherit; border-radius:10px; padding:4px 10px; cursor:pointer; text-align:left; }
.pick small { display:block; opacity:.75; font-size:11px; }
.pick.sel { background:rgba(255,255,255,.22); border-color:#fff; }
.hsrc { display:block; width:100%; text-align:left; background:transparent; color:inherit; border:1px solid var(--divider-color); border-radius:8px; padding:5px 8px; margin:0 0 5px; cursor:pointer; font:inherit; }
.hsrc small { display:block; opacity:.75; font-size:12px; }
.hsrc.sel { border-color:var(--primary-color); background:color-mix(in srgb, var(--primary-color) 12%, transparent); }
.badge.room { background:color-mix(in srgb, var(--primary-color) 22%, transparent); }
.main { height:calc(100vh - 64px); box-sizing:border-box; padding:10px 14px; display:flex; flex-direction:column; }
.head { display:flex; align-items:baseline; gap:12px; flex-wrap:wrap; margin-bottom:6px; }
.head h2 { margin:0; font-size:22px; font-weight:500; }
.head span { color:var(--secondary-text-color); }
.badge { border-radius:8px; padding:1px 8px; font-size:12px; background:var(--secondary-background-color); }
.badge.live { background:#2e7d32; color:#fff; }
.grid { flex:1; min-height:0; display:grid; grid-template-columns:minmax(0,2.3fr) minmax(360px,1fr); gap:14px; }
/* the drawing alone on top (numbered parts), the numbered data cards listed under it – nothing overlaps */
.draw { position:relative; min-height:0; background:var(--card-background-color); border-radius:16px; overflow:auto; padding:10px 12px; box-sizing:border-box; }
.stage { position:relative; }
.aibtn { position:absolute; top:10px; left:96px; z-index:3; display:flex; align-items:center; gap:6px; padding:6px 12px; border-radius:18px; border:1px solid var(--divider-color); background:var(--card-background-color); color:var(--primary-text-color); font:inherit; font-weight:600; cursor:pointer; box-shadow:0 1px 4px rgba(0,0,0,.2); }
.aibtn ha-icon { --mdc-icon-size:18px; } .aibtn.good { border-color:#2e7d32; color:#2e7d32; } .aibtn.mid { border-color:#f9a825; color:#e65100; } .aibtn.bad { border-color:#c62828; color:#c62828; }
.wkrow { display:flex; align-items:center; gap:10px; margin-top:10px; flex-wrap:wrap; }
.wkbtn { display:inline-flex; align-items:center; gap:6px; border:1px solid var(--divider-color); background:var(--secondary-background-color); color:var(--primary-text-color); border-radius:16px; padding:5px 12px; cursor:pointer; font:inherit; }
.wkbtn.on { border-color:var(--primary-color); color:var(--primary-color); }
.wkbtn ha-icon { --mdc-icon-size:18px; }
.wkbox { max-width:980px; }
.wkbrushes { display:flex; flex-wrap:wrap; gap:8px; margin:10px 0; }
.wkbrush { display:inline-flex; align-items:center; gap:6px; padding:4px 8px; border:2px solid transparent; border-radius:10px; background:var(--secondary-background-color); cursor:pointer; }
.wkbrush.sel { border-color:var(--primary-color); }
.wkbrush i { width:14px; height:14px; border-radius:3px; display:inline-block; }
.wkbrush input { width:58px; font:inherit; padding:2px 4px; background:var(--card-background-color); color:var(--primary-text-color); border:1px solid var(--divider-color); border-radius:6px; }
.wkgrid { touch-action:none; user-select:none; -webkit-user-select:none; }
.wkhours { position:relative; height:16px; margin-left:38px; font-size:11px; color:var(--secondary-text-color); }
.wkhours span { position:absolute; transform:translateX(-50%); }
.wkday { display:flex; align-items:center; gap:6px; margin:3px 0; }
.wkday b { width:32px; font-size:12px; text-align:right; }
.wkcells { flex:1; display:grid; grid-template-columns:repeat(96, 1fr); height:28px; border-radius:6px; overflow:hidden; cursor:crosshair; }
.wkcells i { display:block; border-right:1px solid rgba(255,255,255,.10); }
.wkcells i:nth-child(4n) { border-right:1px solid rgba(0,0,0,.18); }
.wkc-comfort { background:#e8833a; } .wkc-home { background:#4caf50; } .wkc-sleep { background:#5c6bc0; } .wkc-eco { background:#26a69a; }
.wktools { display:flex; flex-wrap:wrap; gap:8px; margin-top:12px; }
.wktools button { border:1px solid var(--divider-color); background:var(--secondary-background-color); color:var(--primary-text-color); border-radius:8px; padding:5px 10px; cursor:pointer; font:inherit; }
.aimodal { position:fixed; inset:0; z-index:20; background:rgba(0,0,0,.45); display:flex; align-items:center; justify-content:center; padding:16px; }
.aibox { background:var(--card-background-color); color:var(--primary-text-color); border-radius:12px; max-width:760px; width:100%; max-height:88vh; overflow:auto; padding:16px 18px; box-shadow:0 6px 24px rgba(0,0,0,.35); }
.aihead { display:flex; align-items:center; gap:8px; margin-bottom:8px; } .aihead b { flex:1; } .aix { border:none; background:none; color:inherit; font-size:18px; cursor:pointer; }
.aibox h4 { margin:14px 0 4px; } .aibox ul { margin:0; padding-left:20px; } .aibox li { margin:3px 0; }
.aiscore { font-size:1.05em; margin:4px 0 6px; } .aiwarn { background:color-mix(in srgb, #f9a825 18%, transparent); border-radius:6px; padding:6px 10px; margin:6px 0; }
.aitab { overflow-x:auto; } .aitab table { border-collapse:collapse; width:100%; font-size:.85em; } .aitab th, .aitab td { border-bottom:1px solid var(--divider-color); padding:4px 6px; text-align:left; vertical-align:top; }
.aifoot { display:flex; justify-content:space-between; align-items:center; margin-top:12px; gap:8px; }
.airun { padding:6px 14px; border-radius:16px; border:none; background:var(--primary-color); color:var(--text-primary-color, #fff); font:inherit; cursor:pointer; } .airun[disabled] { opacity:.6; cursor:default; }
.houseslot { display:block; width:100%; }
.enslot { display:block; width:100%; padding:4px 8px; box-sizing:border-box; }
/* 0.96.0: the drawing's own buttons, full screen, the details closed */
.dleft { display:flex; flex-wrap:wrap; gap:6px 12px; align-items:center; min-width:0; } .dleft .ovtabs { margin:0; }
.hvsw { display:flex; gap:4px; flex-wrap:wrap; }
.hvsw button { border:1px solid var(--divider-color); background:transparent; color:var(--primary-text-color); border-radius:14px; padding:3px 11px; font:inherit; font-size:12.5px; cursor:pointer; display:inline-flex; align-items:center; }
.hvsw button.sel { border-color:var(--primary-color); color:var(--primary-color); } .hvsw ha-icon { --mdc-icon-size:16px; }
.picwrap { background:#2a2f33; padding:0; } .picwrap .fp { max-height:none; }
.piclay { margin:0 0 8px; } .picmsg { margin-top:8px; padding:8px 12px; border-radius:8px; background:var(--secondary-background-color); font-size:13px; }
.fpwrap { background:#1a1f23; border-radius:12px; padding:8px; overflow-x:auto; }
.fpwrap .fp { min-width:520px; max-height:62vh; }
.draw.fs .fpwrap .fp { max-height:none; }
.fpbar { display:grid; grid-template-columns:auto minmax(0,1fr) auto; gap:10px; align-items:center; margin-top:8px; }
.fpbar input { width:100%; accent-color:var(--primary-color); }
.fpleg { display:flex; gap:8px; align-items:center; font-size:12px; margin-top:6px; }
.dhead { display:flex; justify-content:space-between; align-items:flex-start; gap:8px; margin:0 0 8px; } .dhead .ovtabs { margin:0; }
.dctl { display:flex; gap:6px; flex:none; }
.dbtn { display:inline-flex; align-items:center; gap:4px; border:1px solid var(--divider-color); background:var(--card-background-color); color:var(--primary-text-color); border-radius:16px; padding:4px 10px; font:inherit; font-size:13px; cursor:pointer; box-shadow:0 1px 3px rgba(0,0,0,.18); }
.dbtn ha-icon { --mdc-icon-size:18px; }
.dbtn:focus-visible { outline:2px solid var(--primary-color); outline-offset:2px; }
.grid.noside { grid-template-columns:minmax(0,1fr); } .grid.noside .side { display:none; }
.draw.fs { position:fixed; inset:0; z-index:15; border-radius:0; padding:10px 12px; overflow:auto; }
.draw.fs .stage svg { max-height:none; }

.houseslot hc-house-view { display:block; width:100%; }
.card.flash, details.sec.flash { outline:2px solid var(--primary-color); outline-offset:2px; transition:outline-color .3s; }
@media (prefers-reduced-motion: reduce) { .card.flash, details.sec.flash { transition:none; } }
.stage svg { display:block; width:100%; max-height:52vh; height:auto; margin:0 auto; overflow:visible; }
svg .jel { fill:none; stroke:var(--primary-color); stroke-width:2.5; stroke-dasharray:6 7; opacity:.6; }
svg .jel.akt { opacity:1; animation:folyik 1s linear infinite; }
svg .mid { text-anchor:middle; font-size:14px; fill:var(--secondary-text-color); font-weight:400; }
svg .ventil { fill:var(--card-background-color); stroke:var(--primary-text-color); stroke-width:2.2; }
svg .tolcser { fill:var(--card-background-color); stroke:var(--primary-text-color); stroke-width:3; }
.side { overflow:auto; min-height:0; padding-right:4px; }
svg .dev rect, svg .dev path:not(.vek):not(.bolt), svg .hc rect { fill:var(--card-background-color); stroke:var(--primary-text-color); stroke-width:3; opacity:.9; }
svg .dev.on rect { fill:color-mix(in srgb, #ff8100 12%, var(--card-background-color)); }
svg .vek { fill:none; stroke:var(--primary-text-color); stroke-width:2.2; opacity:.7; stroke-linecap:round; }
svg .hc rect { stroke:var(--primary-color); stroke-width:3.5; }
svg .hc text { fill:var(--primary-text-color); text-anchor:middle; }
svg .big { font-size:28px; font-weight:700; } svg .sm { font-size:14px; opacity:.75; }
svg .lab { font-size:16px; font-weight:600; }
svg .sens circle { fill:var(--card-background-color); stroke:var(--primary-text-color); stroke-width:2.5; }
svg .sens path { stroke:var(--primary-text-color); stroke-width:5; stroke-linecap:round; }
svg .sens .bulb { fill:#e53935; stroke:none; }
svg .cso { fill:none; stroke-width:7; stroke-linecap:round; stroke-linejoin:round; opacity:.45; }
svg .cso.viz { stroke-dasharray:8 14; opacity:1; animation:folyik 1s linear infinite; }
svg .cso.kabel { stroke-dasharray:none; stroke-width:4; opacity:.8; }
@keyframes folyik { to { stroke-dashoffset:-22; } }
svg .lang { fill:#ff8100; opacity:.15; }
svg .lang.eg { opacity:1; transform-box:fill-box; transform-origin:50% 100%; animation:lobog 1.1s ease-in-out infinite alternate; }
@keyframes lobog { from { transform:scaleY(.85); } to { transform:scaleY(1.12); } }
svg .bolt { fill:#f2a20c; stroke:none; }
svg .padlo { fill:color-mix(in srgb, var(--primary-text-color) 6%, transparent); stroke:var(--primary-text-color); stroke-width:2; opacity:.7; }
svg .forog { transform-box:fill-box; transform-origin:50% 50%; animation:forog 1.2s linear infinite; }
@keyframes forog { to { transform:rotate(360deg); } }
svg .nyit { fill:#43a047; } svg .zar { fill:#9e9e9e; }
.card { position:static !important; box-sizing:border-box; display:block; width:100%; break-inside:avoid; margin:0; background:var(--card-background-color); border:1px solid var(--divider-color); border-radius:10px; padding:7px 10px; font-size:13px; }
.card .ct { font-weight:600; font-size:1.08em; margin-bottom:3px; color:var(--primary-color); }
.card .r { display:flex; justify-content:space-between; gap:8px; line-height:1.45; }
.card .r span { color:var(--secondary-text-color); }
.card .r b { font-weight:500; text-align:right; word-break:normal; overflow-wrap:break-word; }
.hot { color:#ff8100; }
details.sec { background:var(--card-background-color); border-radius:12px; margin-bottom:8px; }
details.sec summary { cursor:pointer; padding:10px 12px; font-weight:500; display:flex; gap:8px; align-items:center; }
details.sec .body { padding:0 12px 10px; font-size:13px; }
.plain { background:var(--card-background-color); border-radius:12px; margin-bottom:8px; padding:10px 12px; border-left:4px solid var(--secondary-text-color); }
.plain.heating { border-left-color:#e65100; } .plain.cooling { border-left-color:#0288d1; } .plain.fault { border-left-color:var(--error-color,#db4437); }
.plain.paused, .plain.waiting { border-left-color:var(--warning-color,#ffa600); } .plain.idle { border-left-color:#2e7d32; }
.plain-t { font-size:12px; color:var(--secondary-text-color); text-transform:uppercase; letter-spacing:.04em; }
.plain-h { font-size:20px; font-weight:600; display:flex; gap:8px; align-items:center; margin:2px 0 4px; }
.plain-n { font-size:12px; color:var(--secondary-text-color); font-style:italic; }
.plain ul { margin:4px 0 0; padding-left:18px; font-size:13px; } .plain li { margin:2px 0; }
tr.rd.block td.k { color:var(--error-color,#db4437); } tr.rd.warn td.k { color:var(--warning-color,#ffa600); }
table { width:100%; border-collapse:collapse; }
td { padding:3px 4px; vertical-align:top; border-bottom:1px solid var(--divider-color); }
td.k { color:var(--secondary-text-color); width:42%; word-break:break-word; }
td.v { word-break:break-word; }
td.nest { padding-left:12px; }
th.sub { text-align:left; padding-top:6px; font-weight:500; color:var(--primary-color); }
.eid { color:var(--secondary-text-color); font-size:11px; }
.grp { margin:10px 0 4px; font-weight:600; color:var(--primary-color); }
.reason { font-size:20px; font-weight:600; }
.txt { margin:4px 0 8px; }
.bar { height:8px; border-radius:4px; background:var(--divider-color); overflow:hidden; margin-bottom:8px; }
.bar i { display:block; height:100%; background:#ff8100; }
.kv { display:flex; justify-content:space-between; padding:3px 0; border-bottom:1px solid var(--divider-color); }
.kv span { color:var(--secondary-text-color); }
.chips { display:flex; flex-wrap:wrap; gap:6px; margin-top:8px; }
.chip { border:1px solid var(--divider-color); border-radius:10px; padding:4px 8px; display:flex; flex-direction:column; min-width:70px; }
.chip span { font-size:11px; color:var(--secondary-text-color); }
.chip.sel { border-color:var(--primary-color); background:color-mix(in srgb, var(--primary-color) 12%, transparent); }
.muted { color:var(--secondary-text-color); }
.empty { padding:40px; text-align:center; color:var(--secondary-text-color); }
table.log td.k { width:28%; }
.cards { display:grid; grid-template-columns:repeat(auto-fill, minmax(270px, 1fr)); gap:10px; align-items:start; margin-top:12px; }
.card .no { display:inline-flex; align-items:center; justify-content:center; width:1.5em; height:1.5em; border-radius:50%;
  background:var(--primary-color); color:var(--text-primary-color, #fff); font-style:normal; font-size:.8em; margin-right:5px; vertical-align:1px; }
svg .num circle { fill:var(--primary-color); }
svg .num text { fill:var(--text-primary-color, #fff); font-size:19px; font-weight:700; text-anchor:middle; }
/* phone / narrow: the drawing alone at full width, the cards listed under it (no overlap) */
@media (max-width: 1000px) {
  .sidebtn { display:none; }
  .grid.noside .side { display:block; }
  .schwrap { overflow-x:auto; } .schwrap > svg { min-width:760px; }
  .main { height:auto; padding:8px; }
  .grid { grid-template-columns:1fr; gap:10px; }
  .draw { padding:6px; overflow:visible; }
  .stage svg { max-height:none; }
  .cards { display:block; columns:2 165px; column-gap:8px; margin-top:8px; }
  .card { display:inline-block; margin:0 0 8px; }
  svg .lab { font-size:30px; } svg .mid { font-size:28px; } svg .sm { font-size:24px; } svg .big { font-size:40px; }
  svg .num circle { r:27px; } svg .num text { font-size:30px; }
  .side { overflow:visible; }
  .top { padding:8px 10px; }
  .picks { width:100%; overflow-x:auto; flex-wrap:nowrap; }
  .pick { flex:none; }
  .top .muted { display:none; }
}
`;

customElements.define("hc-info-panel", HcInfoPanel);
