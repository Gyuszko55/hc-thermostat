/* HC Thermostat – setup wizard (sidebar panel "HC setup").
 * Six steps: what to set up → heat source → system and control (with the matrix) → devices → worked-out
 * settings (each with its reason, editable) → summary and save. New instances always start in shadow mode.
 * Talks to the integration through hc_thermostat/wizard/{start,derive,rooms,apply}. 0.43.0: the "Rooms" card (single zone
 * TPI / PID): per room thermometers, TRV heads, leading room, target, presence, boiler demand.
 */
const T = {
  hu: {
    hm: { home: "Kezdőlap", homes: "Példányok", open: "Beállítások", info: "Megnyitás a HC info-ban", wizard: "Eszközök és rendszer",
      wizard_hint: "Hőforrás, rendszer, szabályozás, eszközök és helyiségek – a grafikus varázslóval, levezetett javaslatokkal",
      back: "Vissza", cancel: "Mégse", submit: "Küldés", saved: "Elmentve.", aborted: "A folyamat leállt:", loading: "Betöltés…",
      noflow: "A beállítás nem indult el:", roles: { standalone: "termosztát", zone: "zóna", central: "központi kazán", buffer: "puffer",
      circuit: "keverőkör", hp_coord: "hőszivattyú-koordináció", lite: "HC Lite (relén)" }, live: "élesen fut", tasks: "Mit szeretnél?",
      single: "Ennek a példánynak egy beállítási lapja van.",
      // 0.94.0: a home as one tile and one page
      house_n: "{n} példány", rooms_h: "Helyiségek", sources_h: "Hőforrások és rendszer", n_live: "éles", n_shadow: "árnyék",
      targets_all: "Milyen meleg legyen – az egész otthonban", targets_all_hint: "Az otthon helyiségeinek céljai és éjszakai sávja egy helyen; látod, melyik helyiség tér el.",
      sys_edit: "Pufferes rendszer módosítása", sys_edit_hint: "Puffer, hőszivattyú, fatüzelés, keverőkörök, helyiségek – a meglévő leírás kitöltve, onnan módosítható.",
      room_col: "Helyiség", apply_to: "Mentés ezekre a helyiségekre:", save_all: "Mentés a kijelölt helyiségekre", saved_n: "Elmentve: {n} helyiség.",
      save_err: "Nem sikerült:", differs: "Kiemelve: ebben az oszlopban a helyiségek értéke nem egyezik.", none_sel: "Jelölj ki legalább egy helyiséget.",
      only_changed: "Csak az itt átírt mezők kerülnek a kijelölt helyiségekbe; minden más értékük marad (az űrlap az első helyiség értékeivel indul).", no_change: "Nem írtál át semmit – nincs mit menteni." },
    title: "HC beállítás", steps: ["Mit állítunk be?", "Hőforrás", "Rendszer és szabályozás", "Eszközök", "Kiszámolt beállítások", "Összefoglaló"],
    new_inst: "Új HC-példány", new_hint: "Új termosztát felvétele. Árnyék módban indul: számol, de nem kapcsol, amíg élesre nem állítod.",
    existing: "Meglévő példány átállítása", mode: { shadow: "árnyék", active: "éles" },
    back: "Vissza", next: "Tovább", save: "Mentés", saving: "Mentés…", again: "Új beállítás",
    sources: {
      onoff_boiler: ["Be/ki kazán (relé)", "Gázkazán helyiségtermosztát-bemenettel; a HC a relén kapcsolja."],
      modulating_boiler: ["Moduláló kazán", "OpenTherm / eBUS: előremenő hőfok állítható (fűtési görbe)."],
      heat_pump: ["Hőszivattyú (levegő–víz)", "Hosszú, egyenletes futás, alacsony előremenő."],
      electric_boiler: ["Elektromos kazán", "Vizes rendszer, mágneskapcsolóval vagy relével; a HC kapcsolja."],
      air_conditioner: ["Klíma (levegő–levegő)", "Fűt és hűt; a HC a célját tolja a helyiséghőmérő szerint."],
      electric_heater: ["Elektromos fűtő", "Konvektor, olajradiátor, infrapanel: relén, okosdugaljon vagy wifis saját termosztáttal."],
      pellet_boiler: ["Pellet kazán", "Lassan gyújt és ég ki: hosszú futásokkal kapcsolja; puffertartállyal a puffer szerep tölti."],
      district_heating: ["Távfűtés", "Lakásonkénti zónaszeleppel vagy szelepfejekkel; nincs saját kazán."],
      external_heat: ["Külső vezérlésű hőtermelő", "A hőtermelőt és a szivattyút a saját vezérlése (PLC, hőszivattyú) indítja; a HC csak a helyiség zónaszelepét kapcsolja."],
      storage_heater: ["Hőtárolós kályha", "Vezérelt (éjszakai) árammal tölt, nappal adja le a hőt; a töltést és a kisütő ventilátort kapcsolja."],
    },
    systems: {
      radiator_single: "Radiátorok, egy kör", radiator_trv: "Radiátorok termosztátfejjel", radiator_zones: "Radiátor-zónák szeleppel",
      floor_single: "Padlófűtés, egy kör", floor_zones: "Padlófűtés zónákkal", mixed_no_circuit: "Vegyes, közös kör",
      mixed_rtl: "Vegyes, RTL-szeleppel", mixed_mixing: "Vegyes, keverőkörrel", room_unit: "Helyiség saját egységgel (klíma, elektromos fűtő)", fan_coil: "Fan-coil (vizes ventilátoros hőleadó)",
    },
    status: { recommended: "Ajánlott", possible: "Lehetséges", not_recommended: "Nem ajánlott" },
    control_title: "Szabályozás",
    controls: {
      tpi: ["TPI + PWM", "Arányos impulzusok a hiba és a hőigény szerint; a legtöbb relés kazánhoz."],
      pid: ["PID + PWM", "Integráló taggal: nem marad tartósan a cél alatt."],
      external: ["Külső termosztát", "Egy meglévő termosztátot (TRV, BT) állít; a hőt az szabályozza."],
      trv: ["Csak szelepfejek", "Panellakás, távfűtés: nincs zónaszelep, nincs kazán. Helyiségenként a szelepfejek kapják a célt, a helyiség hőmérője szerint (a fej külső hőmérő bemenetén, ha van)."],
      curve: ["Fűtési görbe (kísérleti)", "Előremenő hőfok a kinti hőmérséklet szerint, helyiségkorrekcióval."],
      ac: ["Klíma – virtuális i-Feel", "A klíma célját tolja el a helyiséghőmérő szerint; nem kapcsolgat."],
      onoff: ["On-off, hosszú futással", "A hőszivattyú termosztát-bemenetét kapcsolja: a cél alatt indul, fölötte áll le; nincs szaggatás."],
      storage: ["Hőtároló", "Éjjel a kinti napi átlag szerint tölt, az ablak végére időzítve; nappal a helyiség szerint süt ki."],
    },
    fields: {
      name: "Név", indoor_entity: "Helyiség-hőmérő (a fő hőmérő)", outdoor_entity: "Kinti hőmérő",
      actuator_entity: "Kazán reléje", external_climate: "Termosztát / klíma", flame_entity: "Égés jelzője (ha van)",
      boiler_power_entity: "Kazán áramfelvétele (W, ha van)", heat_energy_entity: "Gáz- vagy hőmennyiség-mérő (ha van)",
      flow_setpoint_entity: "Előremenő cél (number)", heat_enable_entity: "Fűtés engedélyező kapcsoló",
      window_entities: "Ablak- és ajtóérzékelők", presence_entities: "Jelenlét (személyek)", assist_climate: "Ház termosztátja, amit a klíma segít",
      floor_entity: "Padlóhőmérő (padlószenzor)", target_source_entity: "Célhő forrása (fali termosztát tekerője, ha van)",
      hp_defrost_entity: "Leolvasztás jelzője (ha van)", hp_dhw_entity: "Melegvíz-készítés jelzője (ha van)",
      power_available_entity: "Vezérelt áram jelzése (ha van)", discharge_entity: "Kisütő ventilátor / csappantyú (ha van)",
      fan_entity: "Fan-coil ventilátora (ha van)", coil_temp_entity: "Hőcserélő hőmérője (ha van)",
      return_temp_entity: "Visszatérő víz hőmérője (ha van)",
      demand_entity: "Vezetékes fali termosztát érintkezője (ha van; ezzel a helyiséghőmérő elhagyható)",
    },
    derived_hint: "Ezeket a választott hőforrásból, rendszerből és eszközökből számoltam. Mindegyik mellett ott az indok; bármelyik átírható.",
    rm: { title: "Helyiségek", hint_trv: "Csak szelepfejek: minden fűtött helyiségnek legyen hőmérője és legalább egy szelepfeje – a fejek a helyiség célját kapják, a helyiség hőmérője szerint (a fej külső hőmérő bemenetén, ha van; különben kalibrálva). Nincs kazán: a vezető helyiség csak a lakás fő hőmérőjét adja.", hint: "Egy helyiség = egy hőmérő vagy hőmérő-csoport (az elérhetők átlaga), nulla vagy több szelepfej, de egy kazán. A vezető helyiség (szelepfej nélkül, általában a nappali) hőmérője vezérli a kazánt; minden más helyiség saját HC termosztátot kap. Szelepfejes helyiség: a fejek a helyiség célját kapják, a helyiség hőmérőjéhez kalibrálva. Szelepfej nélküli helyiség: csak a kazánon át fűthető, a ház célját mutatja és radiátorszelep-tanácsot kap. A sorrend (↑ ↓) a HC info házrajzáé: alsó sor először, balról jobbra, aztán felfelé.",
      add: "Helyiség hozzáadása (terület)…", custom: "Egyéni helyiség (terület nélkül)", custom_name: "Új helyiség", empty: "Még nincs helyiség.", name: "Név", no_area: "nincs terület",
      leading: "Vezető helyiség", remove: "Levesz", up: "Előrébb", down: "Hátrébb", sensors: "Hőmérők", trvs: "Szelepfejek", add_sensor: "Másik hőmérő…", add_trv: "Másik szelepfej…",
      lead_hint_trv: "Ennek a hőmérője a lakás fő hőmérője (a lakás célja: menetrend, presetek, háztartás-jelenlét). A HC példány termosztátja ennek a helyiségnek a termosztátja.",
      lead_hint: "Ennek a hőmérője vezérli a kazánt (a ház célja: menetrend, presetek, háztartás-jelenlét). A HC példány termosztátja ennek a helyiségnek a termosztátja.",
      trv_hint: "Saját HC termosztát: a fejek a helyiség célját kapják.", notrv_hint: "Megfigyelt helyiség: saját HC termosztát, de csak a kazánon át fűthető – a ház célját követi, radiátorszelep-tanácsot kap.", unheated: "Nincs fűtőteste ennek a hőforrásnak – csak mérés", unheated_hint: "Csak mért helyiség: a házrajzon látszik a hőmérséklete, de nem kap célt, saját termosztátot és radiátorszelep-tanácsot (pl. előtér, kamra, vagy egy helyiség, amit egy másik HC-példány fűt).",
      head_hint: "Fejenként: mihez kalibrálja a HC.", head_room: "A helyiség hőmérő(i) – kalibrálás", head_room_none: "A helyiség hőmérője (nincs: a fej saját mérése)", head_own: "A fej saját hőmérője – nincs kalibrálás",
      target: "Cél", follow: "A ház célját követi", own: "Saját menetrend", offset: "Eltérés a ház céljától", target_home: "Otthon", target_night: "Éjszaka", target_away: "Háztartás távol", night: "Éjszaka",
      presence: "Jelenlét", presence_hint: "Helyiség-követő (állapota a helyiség területe, pl. Bermuda) vagy mozgásérzékelő. Senki: a megadott perc után a cél csökken (a fagyhatár alá soha); háztartás távol / szabadság: a háztartás célja.",
      tracker: "helyiség-követő", no_presence: "Nincs jelenlét-forrás.", absent_min: "Távollét ennyi perc után", setback: "Csökkentés", min: "perc",
      demand: "Kérhet rövid égést a kazántól, ha messze a célja alatt van (csak ha a ház nincs a célja fölött)", demand_short: "égést kérhet",
      follows_house: "a ház célját követi", n_sensors: "hőmérő", n_trvs: "fej", rooms_line: "Helyiségek",
      watched: "megfigyelt", n_presence: "jelenlét", n_windows: "ablak/ajtó", nothing: "nincs eszköz",
      home_name: "Az otthon neve", home_hint: "A HC info házrajzán jelenik meg (üresen: a példány neve).",
      single: "Egy helyiség – ez a termosztát (nincs több helyiség)", multi: "Több helyiség ezzel a hőtermelővel",
      areas: "Területek", areas_hint: "Pipáld be azokat a területeket, amelyek ennek a hőtermelőnek a helyiségei; a kivett pipa a helyiséget is leveszi. Később bármikor módosíthatod.",
      no_areas: "Nincs Home Assistant-terület.", windows: "Ablak / ajtó",
      win_own: "Szelepfejes helyiség: nyitáskor csak a saját fejei zárnak le.", win_boiler: "Nyitáskor a kazán leáll (mint a többi ablak).",
      warn_no_leading: "Nincs vezető helyiség kiválasztva: a kazánt a fő hőmérő vezérli, de jelöld meg, melyik helyiségben van.",
      warn_leading_trv: "A vezető helyiségben ({room}) szelepfej van: a fej és a kazán egymás ellen dolgozhat. A fej a ház célját kapja.",
      warn_indoor_trv: "A ház fő hőmérője a(z) {room} szelepfejes helyiségben van: a fej lezár, a kazán pedig a fej szerint áll le – válassz más vezető hőmérőt." },
    keys: {
      cycle_s: "Ciklusidő", min_on_s: "Minimális égés", min_off_s: "Minimális szünet", keep_alive_s: "Bekapcsolt állapot újraküldése",
      valve_delay_s: "Hasznos fűtés késése (szelepnyitás + szivattyú)",
      power_idle_w: "Kazán alapjárata", power_burn_w: "Kazán égése", boiler_power_kw: "Kazán teljesítménye", energy_factor: "Hő egységnyi mért mennyiségre",
      target_home: "Nappali cél", target_night: "Éjszakai cél", target_away: "Távolléti cél", target_cool: "Hűtési cél",
      night_start: "Éjszaka kezdete", night_end: "Éjszaka vége", curve_slope: "Görbe meredeksége", flow_max: "Előremenő maximum",
      flow_min: "Előremenő minimum", unit_step: "Klíma lépésköze", unit_range: "Klíma határai", ac_min_change_s: "Legritkább célváltás",
      floor_max: "Padlóhőfok-limit", hp_min_on_s: "Legrövidebb futás", hp_min_off_s: "Legrövidebb szünet", onoff_hysteresis: "Bekapcsolási hiszterézis",
      floor_temper: "Padlótemperálás", floor_temper_offset: "Padló célja a helyiség célja fölött", floor_temper_night: "Padló célja éjjel", floor_fallback: "Padló tartása hőmérő nélkül", floor_covering: "Padlóburkolat", floor_probe: "Padlószenzor helye",
    },
    summary_new: "Új példány jön létre árnyék módban: számol és naplóz, de nem kapcsol. Ha a döntései rendben vannak, élesíthető: Beállítások → Eszközök és szolgáltatások → HC Thermostat → Konfigurálás → Élesítés.",
    start_active: "Élesen indul: a HC azonnal kapcsolja a fűtést (csak ha semmi más nem vezérli ugyanazt a kimenetet)",
    start_active_on: "Élesen indul – azonnal kapcsol.",
    start_active_trv: "Élesen indul: a HC azonnal állítja a szelepfejeket (csak ha semmi más nem vezérli ugyanazokat a fejeket)",
    start_active_on_trv: "Élesen indul – azonnal állítja a fejeket.", name_taken: "Már van ilyen nevű példány.",
    from_drawing: "A Rendszer rajzáról: a hőforrás, a rendszer, a név, a ház és – ha van – a helyiség hőmérője előre kitöltve. A kimenetet neked kell kiválasztanod; a példány árnyék módban indul.",
    summary_edit: "A meglévő példány beállításai frissülnek; az üzemmódja (éles/árnyék) nem változik. A példány újratöltődik.",
    ready_hint: "Árnyék módban fut. Élesítés előtt a HC info panel „Élesíthető?” blokkja mutatja, mi hiányzik még – a próbafutással együtt.",
    done_new: "Elkészült az új példány.", done_edit: "A példány beállításai frissültek.", open_integration: "Megnyitás a beállításokban",
    load_error: "A varázsló nem tudott adatot kérni a HC Thermostattól.", missing: "Hiányzik:", trv_need: "Csak szelepfejek: legalább egy helyiségnek adj szelepfejet.", pick_need: "Válaszd ki, mit állítunk be.", source_need: "Válassz hőforrást.",
    system_need: "Válassz rendszert és vezérlést.", name_need: "Adj nevet a példánynak.",
    field_bug: "Belső hiba: ennél a kombinációnál ({combo}) nincs beviteli mező ehhez: {field}. Kérlek jelezd – addig a Beállítások → Eszközök és szolgáltatások → HC Thermostat → Integráció hozzáadása úton vehető fel.",
  },
  en: {
    hm: { home: "Home", homes: "Instances", open: "Settings", info: "Open in HC info", wizard: "Devices and system",
      wizard_hint: "Heat source, system, control, devices and rooms – with the graphical wizard and worked-out suggestions",
      back: "Back", cancel: "Cancel", submit: "Submit", saved: "Saved.", aborted: "The flow stopped:", loading: "Loading…",
      noflow: "The settings did not start:", roles: { standalone: "thermostat", zone: "zone", central: "central boiler", buffer: "buffer tank",
      circuit: "mixing circuit", hp_coord: "heat pump coordination", lite: "HC Lite (on the relay)" }, live: "running live", tasks: "What would you like to do?",
      single: "This instance has one settings page.",
      house_n: "{n} instances", rooms_h: "Rooms", sources_h: "Heat sources and system", n_live: "live", n_shadow: "shadow",
      targets_all: "How warm – in the whole home", targets_all_hint: "The targets and the night of every room of the home in one place; you see which room differs.",
      sys_edit: "Change the buffer system", sys_edit_hint: "Tank, heat pump, wood, mixing circuits, rooms – the existing description filled in, to change from there.",
      room_col: "Room", apply_to: "Save to these rooms:", save_all: "Save to the rooms ticked", saved_n: "Saved: {n} rooms.",
      save_err: "Failed:", differs: "Highlighted: the rooms do not agree in this column.", none_sel: "Tick at least one room.",
      only_changed: "Only the fields you change here go to the rooms ticked; every other value of theirs stays (the form starts with the first room's values).", no_change: "Nothing changed – nothing to save." },
    title: "HC setup", steps: ["What to set up", "Heat source", "System and control", "Devices", "Worked-out settings", "Summary"],
    new_inst: "New HC instance", new_hint: "Add a thermostat. It starts in shadow mode: it calculates but switches nothing until you make it live.",
    existing: "Change an existing instance", mode: { shadow: "shadow", active: "live" },
    back: "Back", next: "Next", save: "Save", saving: "Saving…", again: "Set up another",
    sources: {
      onoff_boiler: ["On/off boiler (relay)", "Gas boiler with a room thermostat input; the HC switches its relay."],
      modulating_boiler: ["Modulating boiler", "OpenTherm / eBUS: the flow temperature can be set (heating curve)."],
      heat_pump: ["Heat pump (air to water)", "Long, even runs, low flow temperature."],
      electric_boiler: ["Electric boiler", "Water system with a contactor or relay; the HC switches it."],
      air_conditioner: ["Air conditioner (air to air)", "Heats and cools; the HC moves its setpoint by the room thermometer."],
      electric_heater: ["Electric heater", "Convector, oil radiator, infrared panel: on a relay, a smart plug or Wi-Fi with its own thermostat."],
      pellet_boiler: ["Pellet boiler", "Ignites and burns out slowly: switched with long runs; with a buffer tank the buffer role charges it."],
      district_heating: ["District heating", "With a zone valve per flat or with TRV heads; no own boiler."],
      external_heat: ["Heat source with its own control", "The heat source and the pump are started by their own control (PLC, heat pump); HC only switches the room's zone valve."],
      storage_heater: ["Storage heater", "Charges on controlled (night) power, gives the heat off by day; switches the charge and the discharge fan."],
    },
    systems: {
      radiator_single: "Radiators, one loop", radiator_trv: "Radiators with TRVs", radiator_zones: "Radiator zones with valves",
      floor_single: "Floor heating, one loop", floor_zones: "Floor heating with zones", mixed_no_circuit: "Mixed, shared loop",
      mixed_rtl: "Mixed, with an RTL valve", mixed_mixing: "Mixed, with a mixing loop", room_unit: "Room with its own unit (AC, electric heater)", fan_coil: "Fan coil (water fed fan unit)",
    },
    status: { recommended: "Recommended", possible: "Possible", not_recommended: "Not recommended" },
    control_title: "Control",
    controls: {
      tpi: ["TPI + PWM", "Proportional pulses by the error and the heat need; fits most relay boilers."],
      pid: ["PID + PWM", "With an integral: does not stay below the target."],
      trv: ["TRV heads only", "A flat on district heating: no zone valve, no boiler. The heads of each room get its target, by the room's thermometer (on the head's external sensor input where it has one)."],
      external: ["External thermostat", "Sets an existing thermostat (TRV, BT); that one regulates the heat."],
      curve: ["Heating curve (experimental)", "Flow temperature by the outdoor temperature, with room correction."],
      ac: ["AC – virtual i-Feel", "Moves the unit's setpoint by the room thermometer; never switches it to regulate."],
      onoff: ["On/off, long runs", "Switches the heat pump's thermostat input: on below the target, off above it; no pulsing."],
      storage: ["Storage", "Charges at night by the outdoor daily average, timed to the end of the window; discharges by day by the room."],
    },
    fields: {
      name: "Name", indoor_entity: "Room thermometer (the main one)", outdoor_entity: "Outdoor thermometer",
      actuator_entity: "Boiler relay", external_climate: "Thermostat / AC", flame_entity: "Burner signal (if any)",
      boiler_power_entity: "Boiler power draw (W, if any)", heat_energy_entity: "Gas or heat meter (if any)",
      flow_setpoint_entity: "Flow setpoint (number)", heat_enable_entity: "Heating enable switch",
      window_entities: "Window and door sensors", presence_entities: "Presence (people)", assist_climate: "House thermostat the AC helps",
      floor_entity: "Floor thermometer (floor sensor)", target_source_entity: "Target source (a wall thermostat's knob, if any)",
      hp_defrost_entity: "Defrost signal (if any)", hp_dhw_entity: "Hot water signal (if any)",
      power_available_entity: "Controlled power signal (if any)", discharge_entity: "Discharge fan / damper (if any)",
      fan_entity: "Fan coil fan (if any)", coil_temp_entity: "Coil thermometer (if any)",
      return_temp_entity: "Return water thermometer (if any)",
      demand_entity: "Wired wall thermostat contact (if any; with it the room thermometer is optional)",
    },
    derived_hint: "Worked out from the chosen heat source, system and devices. Each shows its reason; any can be changed.",
    rm: { title: "Rooms", hint_trv: "TRV heads only: give every heated room a thermometer and at least one TRV head – the heads get the room's target, by the room's thermometer (on the head's external sensor input where it has one; calibrated otherwise). No boiler: the leading room only gives the flat's main thermometer.", hint: "One room = one thermometer or a group (the mean of the available ones), none or several TRV heads, but one boiler. The leading room's thermometer (no TRV head, usually the living room) runs the boiler; every other room gets its own HC thermostat. A TRV room: its heads get the room's target, calibrated to the room's thermometer. A room without a TRV: heated only through the boiler, shows the house target and gets radiator valve advice. The order (↑ ↓) is the order in the HC info house drawing: bottom row first, left to right, then upwards.",
      add: "Add a room (area)…", custom: "Custom room (no area)", custom_name: "New room", empty: "No rooms yet.", name: "Name", no_area: "no area",
      leading: "Leading room", remove: "Remove", up: "Move up", down: "Move down", sensors: "Thermometers", trvs: "TRV heads", add_sensor: "Another thermometer…", add_trv: "Another TRV head…",
      lead_hint_trv: "Its thermometer is the home's main thermometer (the home's target: schedule, presets, household presence). The HC instance's thermostat is this room's thermostat.",
      lead_hint: "Its thermometer runs the boiler (the house target: schedule, presets, household presence). The HC instance's thermostat is this room's thermostat.",
      trv_hint: "Its own HC thermostat: the heads get the room's target.", notrv_hint: "Watched room: its own HC thermostat, but heated only through the boiler – follows the house target, gets radiator valve advice.", unheated: "No heater of this heat source – measured only", unheated_hint: "Measured-only room: its temperature shows in the house drawing, but it gets no target, no thermostat of its own and no radiator valve advice (e.g. a hall, a store room, or a room another HC instance heats).",
      head_hint: "Per head: what HC calibrates it to.", head_room: "The room's thermometer(s) – calibrated", head_room_none: "The room's thermometer (none: the head's own reading)", head_own: "The head's own thermometer – no calibration",
      target: "Target", follow: "Follows the house target", own: "Own schedule", offset: "Offset to the house target", target_home: "Home", target_night: "Night", target_away: "Household away", night: "Night",
      presence: "Presence", presence_hint: "A room tracker (its state is the room's area, e.g. Bermuda) or a motion sensor. Nobody: after the given minutes the target is set back (never below the frost limit); household away / vacation: the household target.",
      tracker: "room tracker", no_presence: "No presence source.", absent_min: "Absent after", setback: "Setback", min: "min",
      demand: "May ask the boiler for short burns when far below its target (only while the house is not above its own)", demand_short: "may ask for burns",
      follows_house: "follows the house", n_sensors: "thermometer(s)", n_trvs: "head(s)", rooms_line: "Rooms",
      watched: "watched", n_presence: "presence", n_windows: "window/door", nothing: "no devices",
      home_name: "Home name", home_hint: "Shown in the HC info house drawing (empty: the instance's name).",
      single: "One room – this thermostat (no other rooms)", multi: "Several rooms with this heat source",
      areas: "Areas", areas_hint: "Tick the areas that are rooms of this heat source; unticking removes the room too. You can change it any time.",
      no_areas: "No Home Assistant areas.", windows: "Window / door",
      win_own: "TRV room: opened, only its own heads close.", win_boiler: "Opened: the boiler stops (like the other windows).",
      warn_no_leading: "No leading room chosen: the main thermometer runs the boiler, but mark which room it is in.",
      warn_leading_trv: "The leading room ({room}) has a TRV head: the head and the boiler may work against each other. The head gets the house target.",
      warn_indoor_trv: "The house's main thermometer is in the TRV room {room}: the head closes and the boiler stops by it – choose another leading thermometer." },
    keys: {
      cycle_s: "Cycle", min_on_s: "Minimum burn", min_off_s: "Minimum pause", keep_alive_s: "Resend on every",
      valve_delay_s: "Useful heat delay (valve opening + pump)",
      power_idle_w: "Boiler idle", power_burn_w: "Boiler burning", boiler_power_kw: "Boiler output", energy_factor: "Heat per metered unit",
      target_home: "Day target", target_night: "Night target", target_away: "Away target", target_cool: "Cooling target",
      night_start: "Night from", night_end: "Night until", curve_slope: "Curve slope", flow_max: "Flow maximum",
      flow_min: "Flow minimum", unit_step: "Unit step", unit_range: "Unit limits", ac_min_change_s: "Minimum time between changes",
      floor_max: "Floor limit", hp_min_on_s: "Shortest run", hp_min_off_s: "Shortest pause", onoff_hysteresis: "Switch-on hysteresis",
      floor_temper: "Floor tempering", floor_temper_offset: "Floor target above the room target", floor_temper_night: "Floor target at night", floor_fallback: "Keep the floor without a room thermometer", floor_covering: "Floor covering", floor_probe: "Floor sensor position",
    },
    summary_new: "A new instance is created in shadow mode: it calculates and logs, but switches nothing. When its decisions look right, make it live: Settings → Devices & services → HC Thermostat → Configure → Go live.",
    start_active: "Start live: HC switches the heating at once (only when nothing else controls the same output)",
    start_active_on: "Starts live – switches at once.",
    start_active_trv: "Start live: HC sets the TRV heads at once (only when nothing else controls the same heads)",
    start_active_on_trv: "Starts live – sets the heads at once.", name_taken: "An instance with this name exists already.",
    from_drawing: "From the System drawing: the heat source, the system, the name, the house and – when there is one – the room's thermometer are filled in. Pick the output yourself; the instance starts in shadow mode.",
    summary_edit: "The instance's settings are updated; its mode (live/shadow) stays. The instance reloads.",
    ready_hint: "It runs in shadow mode. Before going live, the HC info panel's \"Ready to go live?\" block shows what is still missing – with the shadow run.",
    done_new: "The new instance is ready.", done_edit: "The instance's settings are updated.", open_integration: "Open in settings",
    load_error: "The wizard could not get data from HC Thermostat.", missing: "Missing:", trv_need: "TRV heads only: give at least one room a TRV head.", pick_need: "Choose what to set up.", source_need: "Choose a heat source.",
    system_need: "Choose a system and a control.", name_need: "Give the instance a name.",
    field_bug: "Internal error: this combination ({combo}) has no input field for {field}. Please report it – until then add it under Settings → Devices & services → HC Thermostat → Add integration.",
  },
};
// 0.45.0: every name, title or server text goes into the HTML through esc()
const { esc } = await import(new URL(`./hc-common.js${new URL(import.meta.url).search}`, import.meta.url).href);  // 0.106.0: shared (hc-common.js)
const SOURCE_ICON = { onoff_boiler: "mdi:fire", modulating_boiler: "mdi:fire-circle", heat_pump: "mdi:heat-pump", electric_boiler: "mdi:water-boiler",
  air_conditioner: "mdi:air-conditioner", electric_heater: "mdi:radiator", storage_heater: "mdi:heat-wave", district_heating: "mdi:city", external_heat: "mdi:valve", pellet_boiler: "mdi:fire" };
const SETTING_KEYS = ["cycle_s", "min_on_s", "min_off_s", "keep_alive_s", "power_idle_w", "power_burn_w", "boiler_power_kw", "energy_factor",
  "target_home", "target_night", "target_away", "target_cool", "night_start", "night_end", "curve_slope", "flow_max", "flow_min",
  "room_tolerance", "ac_min_change_s", "floor_max", "hp_min_on_s", "hp_min_off_s", "onoff_hysteresis",
  "floor_temper", "floor_temper_offset", "floor_temper_night", "floor_fallback", "floor_covering", "floor_probe", "valve_delay_s"];
const CONTROL_DEVICE = { tpi: "actuator_entity", pid: "actuator_entity", onoff: "actuator_entity", storage: "actuator_entity", external: "external_climate", ac: "external_climate", curve: "flow_setpoint_entity", trv: "indoor_entity" };  // 0.81.0: trv – its heads are in the rooms

// Small line drawings of the systems (stroke = currentColor)
const rad = (x, y, w = 34, h = 26) => {
  let s = `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="3"/>`;
  for (let i = x + 6; i < x + w - 2; i += 6) s += `<line x1="${i}" y1="${y + 4}" x2="${i}" y2="${y + h - 4}"/>`;
  return s;
};
const coil = (x, y, w = 40, n = 4) => {
  let d = `M${x},${y}`;
  for (let i = 0; i < n; i++) d += ` h${w} a4,4 0 0 1 0,8 h-${w} a4,4 0 0 0 0,8`;
  return `<path d="${d}" fill="none"/>`;
};
const valve = (x, y) => `<path d="M${x - 5},${y - 4} L${x + 5},${y + 4} L${x + 5},${y - 4} L${x - 5},${y + 4} Z"/>`;
const DRAW = {
  radiator_single: () => rad(40, 22) + `<line x1="20" y1="58" x2="100" y2="58"/>`,
  radiator_trv: () => rad(36, 22) + `<circle cx="78" cy="30" r="5"/><line x1="20" y1="58" x2="100" y2="58"/>`,
  radiator_zones: () => rad(14, 20, 30, 24) + rad(70, 20, 30, 24) + valve(29, 54) + valve(85, 54) + `<line x1="8" y1="54" x2="112" y2="54"/>`,
  floor_single: () => coil(36, 16, 48, 3) + `<line x1="20" y1="62" x2="100" y2="62"/>`,
  floor_zones: () => coil(12, 16, 36, 3) + coil(68, 16, 36, 3),
  mixed_no_circuit: () => rad(14, 18, 30, 24) + coil(66, 16, 36, 3) + `<line x1="8" y1="58" x2="112" y2="58"/>`,
  mixed_rtl: () => rad(14, 18, 30, 24) + coil(66, 16, 36, 3) + `<rect x="52" y="50" width="16" height="12" rx="2"/>`,
  mixed_mixing: () => rad(14, 18, 30, 24) + coil(66, 16, 36, 3) + valve(60, 56) + `<circle cx="60" cy="56" r="9"/>`,
  heater_unit: () => `<rect x="24" y="16" width="72" height="40" rx="5"/><path d="M34,24 v24 M46,24 v24 M58,24 v24 M70,24 v24 M82,24 v24"/><line x1="30" y1="56" x2="30" y2="62"/><line x1="90" y1="56" x2="90" y2="62"/>`,
  fan_coil: () => `<rect x="20" y="16" width="80" height="34" rx="6"/><circle cx="45" cy="33" r="10" fill="none"/><path d="M45,23 v20 M35,33 h20" /><path d="M70,26 h22 M70,33 h22 M70,40 h22"/><path d="M40,56 q5,6 0,10 M60,56 q5,6 0,10 M80,56 q5,6 0,10" fill="none"/>`,
  room_unit: () => `<rect x="20" y="18" width="80" height="24" rx="8"/><line x1="30" y1="36" x2="90" y2="36"/><path d="M40,50 q5,6 0,12 M60,50 q5,6 0,12 M80,50 q5,6 0,12" fill="none"/>`,
};

// 0.61.0: the buffer system path (loaded with this file's own ?v=)
let SYS = null;
const SYSP = import(new URL(`./hc-system-setup.js${new URL(import.meta.url).search}`, import.meta.url).href).then((m) => { SYS = m; return m; }).catch((e) => {
  console.warn("HC setup: buffer system path not loaded", e); return null;
});

// 0.95.0: the home setup (areas, devices, rooms)
let HOME = null;
const HOMEP = import(new URL(`./hc-home-setup.js${new URL(import.meta.url).search}`, import.meta.url).href).then((m) => { HOME = m; return m; }).catch((e) => {
  console.warn("HC setup: home setup not loaded", e); return null;
});

// 0.103.0 (M1): the system view (the system model, read only)
let SV = null;
const SVP = import(new URL(`./hc-system-view.js${new URL(import.meta.url).search}`, import.meta.url).href).then((m) => { SV = m; return m; }).catch((e) => {
  console.warn("HC setup: system view not loaded", e); return null;
});

class HcWizardPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._step = 0;
    this._s = { entry_id: null, name: "", heat_source: null, system: null, control: null, entities: {}, settings: {} };
    this._derived = null;
    this._done = null;
    this._view = "home";  // 0.91.0: home | inst | flow (the wizard is the step 1..5 pages)
    this._status = {};
  }
  set hass(h) {
    const first = !this._hass;
    this._hass = h;
    if (this._form) this._form.hass = h;
    if (first) this._load();
  }
  get hass() { return this._hass; }
  set narrow(n) { this._narrow = n; }
  get _lang() { return this._hass?.locale?.language || this._hass?.language || "en"; }
  get _t() { return T[this._lang.startsWith("hu") ? "hu" : "en"]; }

  async _load() {
    this._render();
    try {
      this._start = await this._hass.callWS({ type: "hc_thermostat/wizard/start" });
    } catch (e) {
      this._error = this._t.load_error + " " + (e.message || "");
    }
    await this._ensureForm();
    await SYSP;
    await HOMEP;
    await SVP;
    await this._loadHomes();
    this._render();
  }
  // ---------- 0.95.0: the home setup ----------
  async _loadHomes() {
    try { this._homes = await this._hass.callWS({ type: "hc_thermostat/home/list" }); } catch (e) { this._homes = []; }
  }
  _openHome(opts) {
    if (!HOME) return;
    this._home = new HOME.HomeSetup(this, opts); this._homeMode = true; this._render(); this._home.load();
  }
  async _closeHome(refresh) {
    this._homeMode = false; this._home = null;
    if (refresh) {
      try { this._start = await this._hass.callWS({ type: "hc_thermostat/wizard/start" }); } catch (e) { /* the old list stays */ }
      await this._loadHomes();
      this._status = {}; this._statusAsked = false;
    }
    this._render();
  }
  _homeTile(host) {
    if (!HOME) return "";
    const H = HOME.HOME_TXT[this._hu ? "hu" : "en"];
    return `<button class="opt" data-homeedit="${esc(host)}"><ha-icon icon="mdi:floor-plan"></ha-icon><b>${esc(H.edit_title)}</b><small>${esc(H.tile_edit_hint)}</small></button>`;
  }
  _planTiles() {
    if (!HOME) return "";
    const H = HOME.HOME_TXT[this._hu ? "hu" : "en"], ids = new Set((this._start?.entries || []).map((e) => e.entry_id));
    return (this._homes || []).filter((p) => !p.host || !ids.has(p.host)).map((p) => `<button class="opt inst" data-plan="${esc(p.id)}"><span class="mode">${esc(H.no_instance)}</span>
      <ha-icon icon="mdi:home-plus-outline"></ha-icon><b>${esc(p.name)}</b><small>${esc(this._fill(H.plan_tile, { h: p.heated, u: p.unheated, a: p.floor_area_m2 ? ` · ${String(p.floor_area_m2).replace(".", this._hu ? "," : ".")} m²` : "" }))}</small></button>`).join("");
  }
  async _ensureForm() {
    if (customElements.get("ha-form")) return;
    try {
      const helpers = await window.loadCardHelpers();
      const card = await helpers.createCardElement({ type: "entities", entities: [] });
      await card.constructor.getConfigElement();
    } catch (e) { /* the form below waits for it anyway */ }
    await Promise.race([customElements.whenDefined("ha-form"), new Promise((r) => setTimeout(r, 4000))]);
  }

  // ---------- navigation ----------
  // Why "next" is not allowed now (null: it is). Step 3: every required field of the form must be filled – the same
  // schema that draws the form decides, so a required device can never be missing from the form unnoticed; and the
  // device the chosen control drives must be in the form at all (otherwise an internal error is shown).
  _whyNot() {
    const s = this._s, t = this._t;
    switch (this._step) {
      case 0: return null;  // 0.45.0: nothing chosen yet is no error (Next stays disabled)
      case 1: return s.heat_source ? null : t.source_need;
      case 2: return s.system && s.control ? null : t.system_need;
      case 3: {
        const sc = this._schema();
        const need = CONTROL_DEVICE[s.control];
        if (!need || !sc.some((f) => f.name === need && f.required))
          return t.field_bug.replace("{combo}", `${s.heat_source} / ${s.system} / ${s.control}`).replace("{field}", need || s.control);
        const miss = sc.filter((f) => f.required && f.name !== "name" && !(Array.isArray(s.entities[f.name]) ? s.entities[f.name].length : s.entities[f.name]))
          .map((f) => this._label(f.name));
        if (!s.entry_id && !String(s.name || "").trim()) miss.unshift(t.fields.name);
        if (miss.length) return `${t.missing} ${miss.join(", ")}`;
        if (!s.entry_id && this._nameTaken(s.name)) return t.name_taken;  // 0.45.0: said here, not lost at the save
        return null;
      }
      case 4:  // 0.81.0: TRV heads only – at least one room with a head
        return s.control === "trv" && !(s.roomList || []).some((r) => (r.trvs || []).length) ? t.trv_need : null;
      default: return null;
    }
  }
  _nameTaken(name) {
    const n = String(name || "").trim().toLowerCase();
    return !!n && (this._start?.entries || []).some((e) => String(e.title || "").trim().toLowerCase() === n);
  }
  _updNext() {
    const r = this.shadowRoot, why = this._whyNot();
    const next = r?.getElementById("next");
    if (next) next.disabled = !!why || !this._canNext();
    const need = r?.getElementById("need");
    if (need) need.textContent = why || "";
  }
  _label(name) { return this._over?.[name] || this._t.fields[name] || name; }
  _canNext() {
    const s = this._s;
    switch (this._step) {
      case 0: return this._picked !== undefined;
      case 1: return !!s.heat_source;
      case 2: return !!s.system && !!s.control;
      case 3: return !this._whyNot();
      case 4: return !this._whyNot();
      default: return true;
    }
  }
  async _go(d) {
    if (d > 0 && !this._canNext()) return;
    this._step = Math.max(0, Math.min(5, this._step + d));
    if (this._step === 0) { this._view = "home"; this._render(); return; }  // 0.91.0: before the first page is home
    if (this._step === 4 && d > 0) await this._derive();
    this._render();
    this.shadowRoot.querySelector(".body")?.scrollTo?.({ top: 0 });
  }
  async _derive() {
    const s = this._s;
    // only the devices the chosen source and control use (a field left over from an earlier choice is dropped)
    const names = new Set(this._schema().map((x) => x.name));
    s.entities = Object.fromEntries(Object.entries(s.entities).filter(([k]) => names.has(k)));
    this._derived = await this._hass.callWS({ type: "hc_thermostat/wizard/derive", heat_source: s.heat_source, system: s.system,
      control: s.control, entities: s.entities, language: this._lang });
    // only what belongs to this choice; values the user already changed are kept
    const prev = s.settings;
    s.settings = {};
    for (const it of this._derived.items) if (it.editable) s.settings[it.key] = it.key in prev ? prev[it.key] : it.value;
    if (this._trvOk()) await this._loadRooms();
  }
  // ---------- rooms (0.43.0): single zone TPI / PID – one boiler, a leading room, every other room its own ----------
  _trvOk() { return ["tpi", "pid", "trv"].includes(this._s.control); }
  async _loadRooms() {
    const s = this._s;
    try {
      this._rc = await this._hass.callWS({ type: "hc_thermostat/wizard/rooms", indoor: s.entities.indoor_entity || null });
    } catch (e) { this._error = e.message || String(e); return; }
    if (!Array.isArray(s.roomList)) {
      const e = s.entry_id ? (this._start.entries || []).find((x) => x.entry_id === s.entry_id) : null;
      if (e && (e.rooms || []).length) { s.roomList = e.rooms.map((r) => ({ ...r })); s.leading = e.leading_room || null; }
      else { s.roomList = []; s.leading = null; }  // 0.46.0: nothing ticked – the areas are chosen in the check list
      if (s.control === "trv" && !s.roomList.length) {  // 0.81.0: TRV heads only – the areas with free heads, ticked
        const excl = new Set(this._excluded());
        for (const ar of this._rc.areas || [])
          if (!ar.outdoor && (ar.trvs || []).some((x) => x.head && !x.taken_by && !excl.has(x.id) && !this._usedHead(x.id))) this._newRoom(ar.area);
      }
      if (s.multi == null) s.multi = s.roomList.length > 0 || s.control === "trv";
      if (s.home_name == null) s.home_name = (e && e.home_name) || "";
    }
    if (s.leading && !s.roomList.some((r) => r.key === s.leading)) s.leading = null;
  }
  _area(key) { return (this._rc?.areas || []).find((a) => a.area === key) || null; }
  _room(key) { return (this._s.roomList || []).find((r) => r.key === key); }
  _newRoom(area) {
    // 0.46.0: filled from the area – its thermometers (several: their mean), real free heads, motion sensors, contacts
    const s = this._s, a = this._area(area), t = this._t.rm, excl = new Set(this._excluded());
    let key = area || `room_${Date.now().toString(36)}`;
    while (s.roomList.some((r) => r.key === key)) key += "_2";
    const trvs = a ? a.trvs.filter((x) => x.head && !x.taken_by && !excl.has(x.id) && !this._usedHead(x.id)).map((x) => x.id) : [];
    const lead = !!a && !s.leading && a.area === this._rc?.suggest_leading;
    const indoor = s.entities.indoor_entity;
    const sensors = a ? a.sensors.filter((x) => !x.head).map((x) => x.id) : [];
    if (lead && indoor && !sensors.includes(indoor)) sensors.unshift(indoor);
    s.roomList = [...s.roomList, { key, name: a ? a.name : t.custom_name, area: a ? a.area : null, sensors, trvs,
      mode: "follow", offset: 0, presence: trvs.length && a ? a.presence.filter((x) => x.id.startsWith("binary_sensor.")).map((x) => x.id) : [],
      absent_min: 15, setback: 2, demand: false, windows: a ? (a.windows || []).map((x) => x.id) : [] }];
    if (lead) s.leading = key;
    this._render();
  }
  _usedHead(h, except) { return (this._s.roomList || []).some((r) => r.key !== except && (r.trvs || []).includes(h)); }
  _roomWarnings() {
    const s = this._s, t = this._t.rm, out = [];
    if (!s.roomList?.length) return out;
    const lead = this._room(s.leading);
    if (s.control === "trv") return out;  // 0.81.0: no boiler – a leading room with heads is fine
    if (!lead) out.push(t.warn_no_leading);
    else if ((lead.trvs || []).length) out.push(t.warn_leading_trv.replace("{room}", lead.name));
    const indoor = s.entities.indoor_entity;
    const inTrv = indoor && s.roomList.find((r) => r.key !== s.leading && (r.trvs || []).length
      && ((r.sensors || []).includes(indoor) || (r.area && r.area === this._rc?.suggest_leading)));
    if (inTrv) out.push(t.warn_indoor_trv.replace("{room}", inTrv.name));
    return out;
  }
  _renderRooms() {
    const t = this._t.rm, s = this._s, rc = this._rc || { areas: [], tracking: [], temperature: [], climates: [] };
    const excl = new Set(this._excluded());  // 0.45.0: heads another instance drives are not offered
    const list = s.roomList || [];  // 0.44.0: in their order (= the HC info drawing: bottom row first, left to right, upwards)
    const item = (x) => `${esc(x.name)}${x.state != null && x.state !== "" ? ` <span class="muted">(${esc(x.state)}${x.unit ? " " + esc(x.unit) : ""})</span>` : ""}`;
    const checks = (room, field, cands, chosen) => {
      const ids = new Set(cands.map((c) => c.id));
      const extra = chosen.filter((id) => !ids.has(id)).map((id) => ({ id, name: this._name(id), state: this._hass.states[id]?.state }));
      return [...cands, ...extra].map((c) => `<label class="chk"><input type="checkbox" data-rm-list="${esc(room.key)}|${field}" value="${esc(c.id)}" ${chosen.includes(c.id) ? "checked" : ""}>${item(c)}</label>`).join("");
    };
    const adder = (room, field, cands, chosen, label) => {
      const rest = cands.filter((c) => !chosen.includes(c.id) && !(field === "trvs" && (this._usedHead(c.id, room.key) || c.id === s.entities.external_climate)));
      return rest.length ? `<select data-rm-add="${esc(room.key)}|${field}" aria-label="${esc(label)}"><option value="">${esc(label)}</option>${rest.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}${c.area_name ? " · " + esc(c.area_name) : ""}</option>`).join("")}</select>` : "";
    };
    const num = (room, k, v, min, max, step, unit) => `<div class="val"><span>${t[k]}</span><input type="number" min="${min}" max="${max}" step="${step}" data-rm-num="${esc(room.key)}|${k}" value="${v}"><span>${unit}</span></div>`;
    const cards = list.map((r, i) => {
      const a = this._area(r.area) || { sensors: [], trvs: [], presence: [] };
      const lead = r.key === s.leading, unheated = !lead && r.heated === false, trv = !unheated && (r.trvs || []).length > 0;
      const headSel = (h) => {
        const cur = (r.head_sensors || {})[h] || "room";
        const opts = [["room", (r.sensors || []).length ? t.head_room : t.head_room_none], ["head", t.head_own],
          ...a.sensors.filter((x) => !(r.sensors || []).includes(x.id)).map((x) => [x.id, x.name])];
        if (!opts.some(([v]) => v === cur)) opts.push([cur, this._name(cur)]);
        return `<div class="val"><span>${esc(this._name(h))}</span><select data-rm-head="${esc(r.key)}|${esc(h)}">${opts.map(([v, l]) => `<option value="${esc(v)}" ${v === cur ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></div>`;
      };
      const presC = [...rc.tracking.map((x) => ({ ...x, name: `${x.name} (${t.tracker})` })), ...a.presence];
      const own = r.mode === "own";
      return `<div class="room ${lead ? "lead" : ""}" data-room-key="${esc(r.key)}">
        <div class="trvtop"><input class="rname" data-rm-name="${esc(r.key)}" value="${esc(r.name)}" aria-label="${t.name}">
          <span class="muted">${esc(r.area ? (this._area(r.area)?.name || r.area) : t.no_area)}</span>
          <label class="chk"><input type="radio" name="leading" data-rm-lead="${esc(r.key)}" ${lead ? "checked" : ""}>${t.leading}</label>
          <span class="order"><button class="btn ghost small" data-rm-move="${esc(r.key)}|-1" ${i ? "" : "disabled"} title="${esc(t.up)}" aria-label="${esc(t.up)}">↑</button><button class="btn ghost small" data-rm-move="${esc(r.key)}|1" ${i < list.length - 1 ? "" : "disabled"} title="${esc(t.down)}" aria-label="${esc(t.down)}">↓</button></span>
          <button class="btn ghost small" data-rm-remove="${esc(r.key)}">${t.remove}</button></div>
        <div class="muted small">${lead ? (this._s.control === "trv" ? t.lead_hint_trv : t.lead_hint) : unheated ? t.unheated_hint : trv ? t.trv_hint : t.notrv_hint}</div>
        ${lead ? "" : `<label class="chk"><input type="checkbox" data-rm-unheated="${esc(r.key)}" ${unheated ? "checked" : ""}>${t.unheated}</label>`}
        <div class="sub"><b>${t.sensors}</b>${checks(r, "sensors", a.sensors, r.sensors || [])}${adder(r, "sensors", rc.temperature, r.sensors || [], t.add_sensor)}</div>
        ${unheated ? "" : `<div class="sub"><b>${t.trvs}</b>${checks(r, "trvs", a.trvs.filter((c) => !this._usedHead(c.id, r.key) && !excl.has(c.id)), r.trvs || [])}${adder(r, "trvs", rc.climates.filter((c) => !excl.has(c.id)), r.trvs || [], t.add_trv)}
          ${trv ? `<div class="muted small">${t.head_hint}</div>${r.trvs.map(headSel).join("")}` : ""}</div>`}
        ${(a.windows || []).length || (r.windows || []).length ? `<div class="sub"><b>${t.windows}</b>${checks(r, "windows", a.windows || [], r.windows || [])}
          <div class="muted small">${trv && !lead ? t.win_own : t.win_boiler}</div></div>` : ""}
        ${trv && !lead ? `<div class="sub"><b>${t.target}</b>
          <select data-rm-mode="${esc(r.key)}"><option value="follow" ${own ? "" : "selected"}>${t.follow}</option><option value="own" ${own ? "selected" : ""}>${t.own}</option></select>
          ${own ? num(r, "target_home", r.target_home ?? 21, 5, 30, 0.5, "°C") + num(r, "target_night", r.target_night ?? 19, 5, 30, 0.5, "°C") + num(r, "target_away", r.target_away ?? 17, 5, 30, 0.5, "°C")
            + `<div class="val"><span>${t.night}</span><input type="time" data-rm-time="${esc(r.key)}|night_start" value="${esc(r.night_start || "22:00")}"><span>–</span><input type="time" data-rm-time="${esc(r.key)}|night_end" value="${esc(r.night_end || "06:00")}"></div>`
            : num(r, "offset", r.offset ?? 0, -5, 5, 0.5, "°C")}</div>
        <div class="sub"><b>${t.presence}</b><div class="muted small">${t.presence_hint}</div>${presC.length || (r.presence || []).length ? checks(r, "presence", presC, r.presence || []) : `<span class="muted small">${t.no_presence}</span>`}
          ${(r.presence || []).length ? num(r, "absent_min", r.absent_min ?? 15, 1, 720, 1, t.min) + num(r, "setback", r.setback ?? 2, 0, 10, 0.5, "°C") : ""}</div>
        ${this._s.control === "trv" ? "" : `<label class="chk"><input type="checkbox" data-rm-demand="${esc(r.key)}" ${r.demand ? "checked" : ""}>${t.demand}</label>`}` : ""}
      </div>`;
    }).join("");
    const used = new Set(list.map((r) => r.area).filter(Boolean));
    const warn = s.multi ? this._roomWarnings().map((w) => `<div class="warn">⚠ ${esc(w)}</div>`).join("") : "";
    const count = (a) => [["sensors", t.n_sensors], ["trvs", t.n_trvs], ["presence", t.n_presence], ["windows", t.n_windows]]
      .filter(([k]) => (a[k] || []).length).map(([k, w]) => `${a[k].length} ${w}`).join(" · ") || t.nothing;
    const areaList = (rc.areas || []).filter((a) => !a.outdoor || used.has(a.area)).map((a) => `<label class="chk"><input type="checkbox" data-rm-area="${esc(a.area)}" ${used.has(a.area) ? "checked" : ""}>${esc(a.name)} <span class="muted">– ${esc(count(a))}</span></label>`).join("");
    const top = `<div class="sub"><b>${t.home_name}</b><input class="rname" id="rmhome" value="${esc(s.home_name || "")}" aria-label="${esc(t.home_name)}"><div class="muted small">${t.home_hint}</div></div>
      <div class="sub"><label class="chk"><input type="radio" name="rmmulti" data-rm-multi="0" ${s.multi ? "" : "checked"}>${t.single}</label>
        <label class="chk"><input type="radio" name="rmmulti" data-rm-multi="1" ${s.multi ? "checked" : ""}>${t.multi}</label></div>`;
    if (!s.multi) return `<div class="card trv rooms2"><b>${t.title}</b>${top}</div>`;
    return `<div class="card trv rooms2"><b>${t.title}</b><p class="hint">${s.control === "trv" ? t.hint_trv : t.hint}</p>${top}
      <div class="sub"><b>${t.areas}</b><div class="muted small">${t.areas_hint}</div>${areaList || `<span class="muted small">${t.no_areas}</span>`}</div>
      ${warn}${cards || `<p class="muted">${t.empty}</p>`}
      <button class="btn ghost small" id="rmcustom">${t.custom}</button></div>`;
  }
  _bindRooms() {
    const r = this.shadowRoot, s = this._s;
    const room = (k) => this._room(k);
    const split = (v) => { const i = v.indexOf("|"); return [v.slice(0, i), v.slice(i + 1)]; };
    // 0.46.0: the home's name, one room or several, the areas ticked in a list
    r.getElementById("rmcustom")?.addEventListener("click", () => this._newRoom(null));
    r.getElementById("rmhome")?.addEventListener("change", (e) => { s.home_name = e.target.value.trim(); });
    r.querySelectorAll("[data-rm-multi]").forEach((i) => i.addEventListener("change", () => { s.multi = i.dataset.rmMulti === "1"; this._render(); }));
    r.querySelectorAll("[data-rm-area]").forEach((i) => i.addEventListener("change", () => {
      const area = i.dataset.rmArea;
      if (i.checked) { if (!s.roomList.some((x) => x.area === area)) this._newRoom(area); return; }
      const gone = s.roomList.filter((x) => x.area === area).map((x) => x.key);
      s.roomList = s.roomList.filter((x) => x.area !== area);
      if (gone.includes(s.leading)) s.leading = null;
      this._render();
    }));
    r.querySelectorAll("[data-rm-remove]").forEach((b) => b.addEventListener("click", () => {
      s.roomList = s.roomList.filter((x) => x.key !== b.dataset.rmRemove);
      if (s.leading === b.dataset.rmRemove) s.leading = null;
      this._render();
    }));
    r.querySelectorAll("[data-rm-move]").forEach((b) => b.addEventListener("click", () => {  // 0.44.0: the room order
      const [k, d] = split(b.dataset.rmMove), i = s.roomList.findIndex((x) => x.key === k), j = i + Number(d);
      if (i < 0 || j < 0 || j >= s.roomList.length) return;
      const l = [...s.roomList];
      [l[i], l[j]] = [l[j], l[i]];
      s.roomList = l;
      this._render();
    }));
    r.querySelectorAll("[data-rm-lead]").forEach((i) => i.addEventListener("change", () => { s.leading = i.dataset.rmLead; this._render(); }));
    r.querySelectorAll("[data-rm-name]").forEach((i) => i.addEventListener("change", () => { const x = room(i.dataset.rmName); if (x && i.value.trim()) x.name = i.value.trim(); }));
    r.querySelectorAll("[data-rm-list]").forEach((i) => i.addEventListener("change", () => {
      const [k, f] = split(i.dataset.rmList), x = room(k);
      if (!x) return;
      const cur = x[f] || [];
      x[f] = i.checked ? [...new Set([...cur, i.value])] : cur.filter((v) => v !== i.value);
      if (f === "trvs" && !i.checked && x.head_sensors) delete x.head_sensors[i.value];
      if (f === "trvs" && !x.trvs.length) x.demand = false;
      this._render();
    }));
    r.querySelectorAll("[data-rm-add]").forEach((i) => i.addEventListener("change", () => {
      const [k, f] = split(i.dataset.rmAdd), x = room(k);
      if (x && i.value) { x[f] = [...new Set([...(x[f] || []), i.value])]; this._render(); }
    }));
    r.querySelectorAll("[data-rm-head]").forEach((i) => i.addEventListener("change", () => {
      const [k, h] = split(i.dataset.rmHead), x = room(k);
      if (!x) return;
      const hs = { ...(x.head_sensors || {}) };
      if (i.value === "room") delete hs[h]; else hs[h] = i.value;
      x.head_sensors = hs;
    }));
    r.querySelectorAll("[data-rm-mode]").forEach((i) => i.addEventListener("change", () => { const x = room(i.dataset.rmMode); if (x) { x.mode = i.value; this._render(); } }));
    r.querySelectorAll("[data-rm-num]").forEach((i) => i.addEventListener("change", () => {
      const [k, f] = split(i.dataset.rmNum), x = room(k), v = parseFloat(i.value);
      if (x && Number.isFinite(v)) { x[f] = Math.max(+i.min, Math.min(+i.max, v)); if (f === "absent_min" || f === "setback") return; }
    }));
    r.querySelectorAll("[data-rm-time]").forEach((i) => i.addEventListener("change", () => { const [k, f] = split(i.dataset.rmTime), x = room(k); if (x && i.value) x[f] = i.value; }));
    r.querySelectorAll("[data-rm-unheated]").forEach((i) => i.addEventListener("change", () => {  // 0.53.0: measured only
      const x = room(i.dataset.rmUnheated);
      if (!x) return;
      if (i.checked) { x.heated = false; x.trvs = []; x.head_sensors = {}; x.demand = false; } else delete x.heated;
      this._render();
    }));
    r.querySelectorAll("[data-rm-demand]").forEach((i) => i.addEventListener("change", () => { const x = room(i.dataset.rmDemand); if (x) x.demand = i.checked; }));
  }
  _roomsSummary() {
    const t = this._t.rm, s = this._s;
    return (s.roomList || []).map((r) => {
      const bits = [];
      if (r.key === s.leading) bits.push(t.leading);
      bits.push(`${(r.sensors || []).length} ${t.n_sensors}`);
      if ((r.trvs || []).length) {
        bits.push(`${r.trvs.length} ${t.n_trvs}`);
        if (r.key !== s.leading) bits.push(r.mode === "own" ? t.own : `${t.follow}${r.offset ? ` ${r.offset > 0 ? "+" : ""}${r.offset} °C` : ""}`);
        if ((r.presence || []).length && r.key !== s.leading) bits.push(`${t.presence}: ${r.presence.length}`);
        if (r.demand && r.key !== s.leading) bits.push(t.demand_short);
      } else if (r.key !== s.leading) bits.push(r.heated === false ? t.unheated : t.watched);
      return `${r.name} (${bits.join(", ")})`;  // plain text: line() escapes it
    }).join("; ");
  }
  async _save() {
    const s = this._s;
    this._saving = true;
    this._render();
    try {
      const ents = { ...s.entities };
      // 0.43.0: the rooms (the backend writes the legacy keys next to them)
      const rooms = this._trvOk() && Array.isArray(s.roomList)
        ? { rooms: s.multi ? s.roomList : [], leading_room: s.multi ? s.leading || null : null, home_name: s.home_name || "" } : {};
      const res = await this._hass.callWS({ type: "hc_thermostat/wizard/apply", entry_id: s.entry_id, name: s.name,
        heat_source: s.heat_source, system: s.system, control: s.control, entities: ents, settings: s.settings, ...rooms,
        ...(s.entry_id ? {} : { start_active: !!s.start_active && !s.from_drawing }),
        ...(!s.entry_id && s.house_link ? { house_link: s.house_link, from_drawing: true } : {}) });  // 0.110.0 (M6c)
      this._done = res;
    } catch (e) {
      if (e?.code === "name_taken") { this._step = 3; this._error = null; this._saving = false; this._render(); return; }
      this._error = e.message || String(e);
    }
    this._saving = false;
    this._render();
  }
  _pickEntry(id) {
    this._picked = id;
    const e = (this._start.entries || []).find((x) => x.entry_id === id);
    const keys = ["indoor_entity", "outdoor_entity", "actuator_entity", "external_climate", "flame_entity", "boiler_power_entity",
      "heat_energy_entity", "flow_setpoint_entity", "heat_enable_entity", "window_entities", "presence_entities", "assist_climate",
      "floor_entity", "target_source_entity", "hp_defrost_entity", "hp_dhw_entity", "demand_entity"];
    if (e) {
      const c = e.conf || {};
      this._s = { entry_id: id, name: e.title, heat_source: e.heat_source, system: e.system, control: e.control,
        entities: Object.fromEntries(keys.filter((k) => c[k]).map((k) => [k, c[k]])),
        settings: Object.fromEntries(SETTING_KEYS.filter((k) => c[k] !== undefined && c[k] !== null).map((k) => [k, c[k]])) };
    } else {
      const sug = this._start.suggest || {};
      this._s = { entry_id: null, name: this._start.default_name || "HC Thermostat", heat_source: null, system: null, control: null,
        entities: Object.fromEntries(Object.entries(sug).filter(([, v]) => v && (!Array.isArray(v) || v.length))), settings: {} };
    }
    this._render();
  }

  // ---------- rendering ----------
  _render() {
    const t = this._t;
    const css = `
      :host { display:block; background: var(--primary-background-color); color: var(--primary-text-color); min-height:100%; }
      .bar { display:flex; align-items:center; gap:8px; height:56px; padding: 0 max(12px, env(safe-area-inset-right,0px)) 0 max(4px, env(safe-area-inset-left,0px));
        background: var(--app-header-background-color, var(--primary-color)); color: var(--app-header-text-color, #fff); font-size:20px; }
      .wrap { max-width: 960px; margin: 0 auto; padding: 20px max(16px, env(safe-area-inset-right,0px)) 40px max(16px, env(safe-area-inset-left,0px)); display:grid; gap:18px; }
      .steps { display:flex; gap:6px; flex-wrap:wrap; }
      .steps span { font-size:12px; padding:4px 10px; border-radius:12px; background: var(--secondary-background-color); color: var(--secondary-text-color); }
      .steps span.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
      .steps span.done { color: var(--primary-color); }
      h1 { margin:0; font-size:24px; font-weight:500; }
      .hint { color: var(--secondary-text-color); margin:0; max-width:70ch; }
      .grid { display:grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap:12px; }
      .opt { position:relative; display:grid; gap:6px; align-content:start; text-align:left; padding:16px; border-radius: var(--ha-card-border-radius, 12px);
        background: var(--card-background-color); border: 2px solid var(--divider-color); cursor:pointer; color:inherit; font:inherit; }
      .opt:hover { border-color: var(--primary-color); }
      .opt:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
      .opt.sel { border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color) inset; }
      .opt.dim { opacity:.55; }
      .opt ha-icon { --mdc-icon-size: 34px; color: var(--primary-color); }
      .opt b { font-size:15px; font-weight:500; }
      .opt small { color: var(--secondary-text-color); font-size:12.5px; line-height:1.4; }
      .opt svg { width:100%; height:64px; stroke: var(--primary-color); stroke-width:2; fill:none; stroke-linecap:round; stroke-linejoin:round; }
      .badge { justify-self:start; font-size:11px; font-weight:600; letter-spacing:.04em; text-transform:uppercase; padding:2px 8px; border-radius:10px; color:#fff; }
      .badge.recommended { background: var(--success-color, #43a047); } .badge.possible { background: var(--warning-color, #ffa000); }
      .badge.not_recommended { background: var(--error-color, #db4437); }
      .mode { position:absolute; top:12px; right:12px; font-size:11px; padding:2px 8px; border-radius:10px; background: var(--secondary-background-color); }
      .card { background: var(--card-background-color); border-radius: var(--ha-card-border-radius, 12px); padding:16px; border:1px solid var(--divider-color); display:grid; gap:12px; min-width:0; }
      table { width:100%; border-collapse:collapse; } td { padding:8px 6px; border-bottom:1px solid var(--divider-color); vertical-align:top; }
      td.k { width:34%; font-weight:500; } td.why { color: var(--secondary-text-color); font-size:12.5px; }
      .val { display:flex; align-items:center; gap:6px; }
      select { padding:6px 8px; border-radius:6px; border:1px solid var(--divider-color); background: var(--primary-background-color); color: var(--primary-text-color); font:inherit; max-width:100%; }
      input { width:110px; padding:6px 8px; border-radius:6px; border:1px solid var(--divider-color); background: var(--primary-background-color); color: var(--primary-text-color); font:inherit; }
      input:focus-visible { outline:2px solid var(--primary-color); }
      .rooms label { display:flex; gap:8px; align-items:center; padding:4px 0; }
      .trvh { display:grid; gap:6px; padding:10px 0; border-bottom:1px solid var(--divider-color); }
      .trvtop { display:flex; gap:8px; align-items:baseline; flex-wrap:wrap; }
      .trvtop .order { display:inline-flex; gap:2px; margin-left:auto; } .trvtop .order .btn, .trvtop .order + .btn { margin-left:0; } .trvtop .order button[disabled] { opacity:.35; cursor:default; }
      .trvtop .btn { margin-left:auto; }
      .trv label.radio { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
      .trv input[type=radio] { width:auto; }
      .trvsel { padding-left:26px; display:grid; gap:4px; }
      .trvsel select, #trvadd { width:100%; }
      .muted { color: var(--secondary-text-color); } .small { font-size:12.5px; }
      .room { display:grid; gap:8px; padding:12px; border:1px solid var(--divider-color); border-radius:10px; }
      .room.lead { border-color: var(--primary-color); box-shadow: 0 0 0 1px var(--primary-color) inset; }
      .room .sub { display:grid; gap:4px; padding-left:4px; }
      .room input.rname { width:auto; min-width:0; flex:1 1 140px; font-weight:500; }
      .room label.chk, .rooms2 label.chk { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
      .room input[type=checkbox], .room input[type=radio] { width:auto; }
      .room .val { flex-wrap:wrap; } .room .val > span:first-child { min-width:140px; }
      .room select, #rmadd { max-width:100%; }
      .warn { color: var(--warning-color, #b26a00); font-size:13.5px; }
      .btn.small { padding:4px 12px; font-size:13px; }
      .nav { display:flex; justify-content:space-between; gap:10px; }
      .btn { font:inherit; padding:10px 20px; border-radius:22px; border:none; cursor:pointer; background: var(--primary-color); color: var(--text-primary-color, #fff); }
      .btn.ghost { background:transparent; color: var(--primary-color); border:1px solid var(--primary-color); }
      .btn[disabled] { opacity:.45; cursor:default; }
      .btn:focus-visible { outline:2px solid var(--primary-color); outline-offset:2px; }
      .err { color: var(--error-color, #db4437); }
      .ready { text-align:left; margin:12px auto; max-width:70ch; } .ready ul { margin:6px 0; padding-left:20px; } .ready li { margin:3px 0; }
      .need { color: var(--error-color, #db4437); margin:8px 0 0; text-align:right; min-height:1.2em; font-size:14px; }
      .sum div { display:flex; gap:10px; padding:6px 0; border-bottom:1px solid var(--divider-color); flex-wrap:wrap; }
      .sum > div > span:first-child { min-width:200px; color: var(--secondary-text-color); }
      label.live { display:flex; gap:8px; align-items:center; } label.live input { width:auto; }
      .opt .st { color: var(--secondary-text-color); font-size:12px; } .opt.inst b { padding-right:56px; }
      table.ht { border-collapse:collapse; width:100%; font-size:13px; } table.ht th, table.ht td { padding:6px 8px; border-bottom:1px solid var(--divider-color); text-align:left; white-space:nowrap; }
      table.ht th { font-weight:500; color: var(--secondary-text-color); white-space:normal; min-width:70px; } table.ht td.diff { color: var(--warning-color, #ff9800); font-weight:600; }
      .muted { color: var(--secondary-text-color); } .small { font-size:12px; }
      .crumb { display:flex; gap:8px; align-items:center; flex-wrap:wrap; } .crumb a { color: var(--primary-color); cursor:pointer; text-decoration:none; }
      .status { color: var(--secondary-text-color); } .fdesc { min-width:0; } .fbtn { display:flex; justify-content:flex-end; gap:10px; flex-wrap:wrap; }
      @media (max-width: 520px) { td.k { width:auto; } .sum > div > span:first-child { min-width:0; width:100%; } }
      @media (prefers-reduced-motion: reduce) { * { transition:none !important; } }${HOME ? HOME.HOME_CSS : ""}${SV ? SV.VIEW_CSS : ""}`;
    // 0.106.0: inside the HC panel (a tab) the panel's own bar is the header
    const head = this.hasAttribute("embedded") ? "" : `<div class="bar"><ha-menu-button></ha-menu-button><span>${t.title}</span></div>`;
    let body = "";
    if (this._error && !this._start) body = `<p class="err">${esc(this._error)}</p>`;
    else if (!this._start) body = `<p class="hint">…</p>`;
    else if (this._homeMode && this._home) body = `<div id="homeroot" style="display:grid;gap:18px">${this._home.html()}</div>`;
    else if (this._sysMode && this._sys) body = `<div id="sysroot" style="display:grid;gap:18px">${this._sys.html()}</div>`;
    else if (this._svMode && this._sv) body = `<div id="svroot" style="display:grid;gap:18px">${this._sv.html()}</div>`;
    else if (this._done) body = this._renderDone();
    else if (this._view === "inst") body = this._renderInst();
    else if (this._view === "house") body = this._renderHouse();
    else if (this._view === "htargets") body = this._renderHouseTargets();
    else if (this._view === "flow") body = this._renderFlow();
    else if (this._step === 0) body = this._renderHome();
    else body = this._renderStep();
    this.shadowRoot.innerHTML = `<style>${css}</style>${head}<div class="wrap body">${body}</div>`;
    const mb = this.shadowRoot.querySelector("ha-menu-button");
    if (mb) { mb.hass = this._hass; mb.narrow = this._narrow; }
    if (this._homeMode && this._home) { this._home.bind(this.shadowRoot); return; }
    if (this._sysMode && this._sys) { this._sys.bind(this.shadowRoot); return; }
    if (this._svMode && this._sv) { this._sv.bind(this.shadowRoot); return; }
    this._bind();
    this._bindHome();
  }

  // ---------- 0.91.0: one place – home, an instance's tasks, and the settings flow run inside the panel ----------
  get _hu() { return this._lang.startsWith("hu"); }
  _renderHome() {
    const t = this._t, h = t.hm, st = this._start, L = this._hu ? "hu" : "en";
    const entries = st.entries || [];
    if (!this._statusAsked) { this._statusAsked = true; this._loadStatus(entries); }
    const tile = (e) => {
      const sub = e.role === "standalone" || e.role === "zone"
        ? `${(t.sources[e.heat_source] || [e.heat_source || ""])[0]}${e.control ? ` · ${(t.controls[e.control] || [e.control])[0]}` : ""}`
        : (h.roles[e.role] || e.role);
      return `<button class="opt inst" data-inst="${esc(e.entry_id)}"><span class="mode">${esc(t.mode[e.mode] || e.mode)}</span>
        <ha-icon icon="${SOURCE_ICON[e.heat_source] || (e.role === "buffer" ? "mdi:storage-tank-outline" : e.role === "circuit" ? "mdi:valve" : e.role === "hp_coord" ? "mdi:heat-pump-outline" : "mdi:thermostat")}"></ha-icon>
        <b>${esc(e.title)}</b><small>${esc(sub)}</small><span class="st">${esc(this._status[e.entry_id] || (e.mode === "active" ? h.live : "…"))}</span></button>`;
    };
    // 0.94.0: one tile per home – the instances of one house (the info panel's house) open on the home's page
    const groups = new Map();
    for (const e of entries) { const k = e.house || e.entry_id; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(e); }
    const tiles = [...groups.entries()].map(([host, ms]) => (ms.length > 1 ? this._houseTile(host, ms) : tile(ms[0]))).join("");
    return `<h1>${esc(t.title)}</h1><div class="grid">
      <button class="opt" id="wiz-new"><ha-icon icon="mdi:plus-circle-outline"></ha-icon><b>${t.new_inst}</b><small>${t.new_hint}</small></button>
      ${HOME ? `<button class="opt" id="home-new"><ha-icon icon="mdi:home-plus-outline"></ha-icon><b>${esc(HOME.HOME_TXT[L].tile_new)}</b><small>${esc(HOME.HOME_TXT[L].tile_new_hint)}</small></button>` : ""}
      ${SYS ? `<button class="opt" id="sysopen"><ha-icon icon="mdi:water-boiler"></ha-icon><b>${esc(SYS.SYS_TXT[L].title)}</b><small>${esc(SYS.SYS_TXT[L].hint)}</small></button>` : ""}
      ${SV ? `<button class="opt" id="svopen"><ha-icon icon="mdi:sitemap-outline"></ha-icon><b>${esc(SV.VIEW_TXT[L].tile)}</b><small>${esc(SV.VIEW_TXT[L].tile_hint)}</small></button>` : ""}
      </div><h1 style="font-size:18px">${esc(h.homes)}</h1><div class="grid">${tiles}${this._planTiles()}</div>`;
  }
  _tileOf(e) {
    const t = this._t, h = t.hm;
    const sub = e.role === "standalone" || e.role === "zone"
      ? `${(t.sources[e.heat_source] || [e.heat_source || ""])[0]}${e.control ? ` · ${(t.controls[e.control] || [e.control])[0]}` : ""}`
      : (h.roles[e.role] || e.role);
    return `<button class="opt inst" data-inst="${esc(e.entry_id)}"><span class="mode">${esc(t.mode[e.mode] || e.mode)}</span>
      <ha-icon icon="${SOURCE_ICON[e.heat_source] || (e.role === "buffer" ? "mdi:storage-tank-outline" : e.role === "circuit" ? "mdi:valve" : e.role === "hp_coord" ? "mdi:heat-pump-outline" : "mdi:thermostat")}"></ha-icon>
      <b>${esc(e.title)}</b><small>${esc(sub)}</small><span class="st">${esc(this._status[e.entry_id] || (e.mode === "active" ? h.live : "…"))}</span></button>`;
  }
  // ---------- 0.94.0: the home – one tile, one page (rooms, heat sources, the whole home's targets, the system) ----------
  _members(host) {
    const all = this._start?.entries || [];
    const ms = all.filter((e) => (e.house || e.entry_id) === host);
    return ms.sort((a, b) => (a.entry_id === host ? -1 : b.entry_id === host ? 1 : 0));
  }
  _houseName(host) {
    const ms = this._members(host), first = ms.find((e) => e.entry_id === host) || ms[0];
    return (first && first.home_name) || ms.map((e) => e.home_name).find(Boolean) || (first && first.title) || "";
  }
  _isRoom(e) { return e.role === "standalone" || e.role === "zone" || e.role === "lite"; }
  _houseTile(host, ms) {
    const t = this._t, h = t.hm, live = ms.filter((e) => e.mode === "active").length;
    const roles = {};
    for (const e of ms) { const k = this._isRoom(e) ? "room" : e.role; roles[k] = (roles[k] || 0) + 1; }
    const parts = Object.entries(roles).map(([k, n]) => k === "room" ? `${n} ${this._hu ? "helyiség-példány" : "room instance" + (n > 1 ? "s" : "")}` : `${n > 1 ? n + " " : ""}${h.roles[k] || k}`);
    const modeTxt = live === ms.length ? h.n_live : live ? `${live} ${h.n_live}, ${ms.length - live} ${h.n_shadow}` : h.n_shadow;
    const icon = ms.some((e) => e.role === "buffer") ? "mdi:home-thermometer-outline" : "mdi:home-outline";
    return `<button class="opt inst" data-house="${esc(host)}"><span class="mode">${esc(modeTxt)}</span><ha-icon icon="${icon}"></ha-icon>
      <b>${esc(this._houseName(host))}</b><small>${esc(this._fill(h.house_n, { n: ms.length }))}: ${esc(parts.join(" · "))}</small>
      <span class="st">${esc(ms.map((e) => e.title).join(", "))}</span></button>`;
  }
  _crumb(last, linkLast = false) {
    const h = this._t.hm, host = this._house;
    const hs = host && this._members(host).length > 1 ? `<a id="tohouse">${esc(this._houseName(host))}</a><span>›</span>` : "";
    const tail = last == null ? "" : linkLast ? `<a id="toinst">${esc(last)}</a>` : `<b>${esc(last)}</b>`;
    return `<div class="crumb"><a id="home">${esc(h.home)}</a><span>›</span>${hs}${tail}</div>`;
  }
  _openHouse(host) {
    this._house = host; this._view = "house"; this._flow = null; this._render();
  }
  _renderHouse() {
    const t = this._t, h = t.hm, host = this._house, ms = this._members(host), L = this._hu ? "hu" : "en";
    const name = this._houseName(host);
    const crumb = `<div class="crumb"><a id="home">${esc(h.home)}</a><span>›</span><b>${esc(name)}</b></div>`;
    const rooms = ms.filter((e) => this._isRoom(e)), others = ms.filter((e) => !this._isRoom(e));
    const tank = ms.find((e) => e.role === "buffer"), hostE = ms.find((e) => e.entry_id === host);
    const tasks = [
      rooms.some((e) => e.role !== "lite") ? `<button class="opt" id="htargets"><ha-icon icon="mdi:thermometer"></ha-icon><b>${esc(h.targets_all)}</b><small>${esc(h.targets_all_hint)}</small></button>` : "",
      tank && SYS ? `<button class="opt" id="sysedit" data-buffer="${esc(tank.entry_id)}"><ha-icon icon="mdi:water-boiler"></ha-icon><b>${esc(h.sys_edit)}</b><small>${esc(h.sys_edit_hint)}</small></button>` : "",
      this._homeTile(host),
      !tank && hostE && hostE.role === "standalone" ? `<button class="opt" id="wiz-house" data-host="${esc(host)}"><ha-icon icon="mdi:auto-fix"></ha-icon><b>${esc(h.wizard)} – ${esc(hostE.title)}</b><small>${esc(h.wizard_hint)}</small></button>` : "",
    ].join("");
    return crumb + `<h1>${esc(name)}</h1><p class="hint">${esc(this._fill(h.house_n, { n: ms.length }))}</p>
      <div class="nav" style="justify-content:flex-start"><a class="btn ghost" href="/hc#home">${esc(h.info)}</a></div>
      <h1 style="font-size:18px">${esc(h.tasks)}</h1><div class="grid">${tasks}</div>
      <h1 style="font-size:18px">${esc(h.rooms_h)}</h1><div class="grid">${rooms.map((e) => this._tileOf(e)).join("")}</div>
      ${others.length ? `<h1 style="font-size:18px">${esc(h.sources_h)}</h1><div class="grid">${others.map((e) => this._tileOf(e)).join("")}</div>` : ""}`;
  }
  // the whole home's targets: every room's "targets" page read, one form, saved to the rooms ticked
  async _openHouseTargets() {
    this._view = "htargets"; this._ht = { loading: true, rows: [], sel: {}, msg: null }; this._render();
    await this._tr();
    const rooms = this._members(this._house).filter((e) => e.role === "standalone" || e.role === "zone");
    const rows = [];
    for (const e of rooms) {
      try {
        const r0 = await this._flowStart(e.entry_id);
        const r = r0.type === "menu" ? await this._hass.callApi("POST", `config/config_entries/options/flow/${r0.flow_id}`, { next_step_id: "targets" }) : r0;
        if (r.type === "form" && r.step_id === "targets") rows.push({ e, schema: r.data_schema, data: this._defaults(r.data_schema) });
        if (r.flow_id) await this._flowDrop(r.flow_id);
      } catch (err) { /* a room without the page is left out */ }
    }
    const first = rows[0];
    this._ht = { loading: false, rows, sel: Object.fromEntries(rows.map((x) => [x.e.entry_id, true])), schema: first ? first.schema : [],
      data: first ? { ...first.data } : {}, base: first ? { ...first.data } : {}, msg: null };
    this._render();
  }
  _renderHouseTargets() {
    const t = this._t, h = t.hm, ht = this._ht || {}, R = this._R || {};
    const crumb = `<div class="crumb"><a id="home">${esc(h.home)}</a><span>›</span><a id="tohouse">${esc(this._houseName(this._house))}</a><span>›</span><b>${esc(h.targets_all)}</b></div>`;
    if (ht.loading) return crumb + `<p class="hint">${esc(h.loading)}</p>`;
    const keys = (ht.schema || []).map((f) => f.name);
    const lab = (k) => R[`component.hc_thermostat.options.step.targets.data.${k}`] || k;
    const fmt = (v) => v == null || v === "" ? "–" : typeof v === "number" ? String(v).replace(".", this._hu ? "," : ".") : (/^\d{1,2}:\d{2}(:\d{2})?$/.test(String(v)) ? String(v).slice(0, String(v).indexOf(":") + 3) : String(v));
    const mixed = {};  // a column whose rooms do not agree is highlighted as a whole
    for (const k of keys) mixed[k] = new Set(ht.rows.map((x) => fmt(x.data[k]))).size > 1;
    const table = `<div class="card" style="overflow-x:auto"><table class="ht"><tr><th>${esc(h.room_col)}</th>${keys.map((k) => `<th>${esc(lab(k))}</th>`).join("")}</tr>
      ${ht.rows.map((x) => `<tr><td><label class="live"><input type="checkbox" data-hsel="${esc(x.e.entry_id)}" ${ht.sel[x.e.entry_id] ? "checked" : ""}> ${esc(x.e.title)}</label></td>${keys.map((k) => { const v = fmt(x.data[k]); return `<td class="${mixed[k] ? "diff" : ""}">${esc(v)}</td>`; }).join("")}</tr>`).join("")}
      </table>${Object.values(mixed).some(Boolean) ? `<p class="muted small">${esc(h.differs)}</p>` : ""}</div>`;
    const nsel = Object.values(ht.sel || {}).filter(Boolean).length;
    return crumb + `<h1>${esc(h.targets_all)}</h1><p class="hint">${esc(h.targets_all_hint)}</p>${table}
      <div class="card"><p class="hint">${esc(h.only_changed)}</p><b>${esc(h.apply_to)}</b> <span class="muted">${esc(ht.rows.filter((x) => ht.sel[x.e.entry_id]).map((x) => x.e.title).join(", ") || h.none_sel)}</span><div id="htform"></div>
      ${ht.msg ? `<p class="${ht.err ? "err" : "hint"}">${esc(ht.msg)}</p>` : ""}
      <div class="fbtn"><button class="btn ghost" id="tohouse2">${esc(h.back)}</button><button class="btn" id="htsave" ${ht.busy || !nsel ? "disabled" : ""}>${esc(h.save_all)}</button></div></div>`;
  }
  _mountHouseTargets() {
    const r = this.shadowRoot, ht = this._ht, R = this._R || {}, host = r.getElementById("htform");
    if (!host || !ht || !(ht.schema || []).length) return;
    const base = "component.hc_thermostat.options.step.targets";
    const form = document.createElement("ha-form");
    form.hass = this._hass; form.schema = ht.schema; form.data = ht.data;
    form.computeLabel = (sch) => R[`${base}.data.${sch.name}`] || sch.name;
    form.computeHelper = (sch) => String(R[`${base}.data_description.${sch.name}`] || "").replace(/\*\*(.+?)\*\*/g, "$1");
    form.addEventListener("value-changed", (ev) => { ht.data = ev.detail.value; form.data = ht.data; });
    host.appendChild(form);
    r.querySelectorAll("[data-hsel]").forEach((b) => b.addEventListener("change", () => { ht.sel[b.dataset.hsel] = b.checked; this._render(); }));
    r.getElementById("htsave")?.addEventListener("click", () => this._saveHouseTargets());
  }
  async _saveHouseTargets() {
    const ht = this._ht, h = this._t.hm;
    // only the fields changed on the form go to the rooms ticked; every room keeps its own other values
    const changed = {};
    for (const [k, v] of Object.entries(ht.data || {})) if (JSON.stringify(v ?? null) !== JSON.stringify(ht.base?.[k] ?? null)) changed[k] = v;
    if (!Object.keys(changed).length) { ht.msg = h.no_change; ht.err = false; this._render(); return; }
    ht.busy = true; ht.msg = null; ht.err = false; this._render();
    let ok = 0; const bad = [];
    for (const x of ht.rows.filter((x) => ht.sel[x.e.entry_id])) {
      try {
        const r0 = await this._flowStart(x.e.entry_id);
        const r1 = r0.type === "menu" ? await this._hass.callApi("POST", `config/config_entries/options/flow/${r0.flow_id}`, { next_step_id: "targets" }) : r0;
        const data = {};
        for (const [k, v] of Object.entries({ ...x.data, ...changed })) if (v !== undefined && v !== null && v !== "") data[k] = v;
        const r = await this._hass.callApi("POST", `config/config_entries/options/flow/${r1.flow_id}`, data);
        if (r.type === "create_entry") ok += 1;
        else { bad.push(x.e.title); if (r.flow_id) await this._flowDrop(r.flow_id); }
      } catch (e) { bad.push(`${x.e.title} (${e.message || e})`); }
    }
    ht.busy = false;
    await this._openHouseTargets();
    this._ht.msg = this._fill(h.saved_n, { n: ok }) + (bad.length ? ` ${h.save_err} ${bad.join(", ")}` : "");
    this._ht.err = bad.length > 0;
    this._render();
  }
  // 0.110.0 (M6c): a new instance drawn on the System tab – the wizard (or the buffer system setup for a zone), filled
  // from the drawing (core/system_draft.py). Nothing is saved until the wizard's own save.
  async openDraft(d) {
    for (let i = 0; i < 50 && !this._start; i++) await new Promise((r) => setTimeout(r, 200));
    if (!this._start || !d) return;
    this._svMode = false; this._homeMode = false; this._home = null; this._done = null; this._error = null;
    if (d.kind === "zone") {
      await this._openSysEdit(d.tank);
      if (this._sysMode && this._sys) {
        this._sys.s.rooms.push({ name: d.room || "", rad: !!d.rad, floor: !!d.floor });
        this._sys.s.step = 2; this._render();
      }
      return;
    }
    this._sysMode = false; this._view = "wizard";
    this._pickEntry(null);
    const s = this._s;
    Object.assign(s, { name: d.name || s.name, heat_source: d.heat_source, system: d.system, control: null,
      entities: { ...s.entities, ...(d.entities || {}) }, house_link: d.house_link || null, from_drawing: true, start_active: false });
    this._step = 1; this._render();
  }
  async _openSysEdit(tank) {
    try {
      const d = await this._hass.callWS({ type: "hc_thermostat/wizard/system_read", buffer: tank });
      this._sys = new SYS.SystemSetup(this);
      this._sys.s = { ...SYS.emptySystem(), ...d, dev: { ...SYS.emptySystem().dev, ...(d.dev || {}) }, orig: (d.rooms || []).map((x) => x.entry_id) };
      this._sysMode = true;
    } catch (e) { this._flowErr = e.message || String(e); }
    this._render();
  }
  async _loadStatus(entries) {
    for (const e of entries) {
      if (e.mode === "active" || e.role === "lite") continue;
      try {
        const r = await this._hass.callWS({ type: "hc_thermostat/readiness", entry_id: e.entry_id, language: this._hu ? "hu" : "en" });
        if (r && r.head) { this._status[e.entry_id] = r.head; if (this._view === "home" && this._step === 0 && !this._done) this._render(); }
      } catch (err) { /* a status line never stops the page */ }
    }
  }
  async _tr() {
    if (this._R) return this._R;
    const R = {};
    for (const category of ["options", "selector"]) {
      try {
        const res = await this._hass.callWS({ type: "frontend/get_translations", language: this._lang, category, integration: ["hc_thermostat"] });
        Object.assign(R, res.resources || {});
      } catch (e) { /* labels fall back to the field names */ }
    }
    this._R = R;
    return R;
  }
  _fill(text, ph) { return String(text || "").replace(/\{(\w+)\}/g, (m, k) => (ph && ph[k] != null ? String(ph[k]) : m)); }
  _entry(id) { return (this._start?.entries || []).find((e) => e.entry_id === id) || null; }
  _adv() { return !!this._hass?.userData?.showAdvanced; }
  async _flowStart(id) {
    return this._hass.callApi("POST", "config/config_entries/options/flow", { handler: id, show_advanced_options: this._adv() });
  }
  async _flowDrop(fid) { try { await this._hass.callApi("DELETE", `config/config_entries/options/flow/${fid}`); } catch (e) { /* gone already */ } }
  async _openInst(id) {
    this._view = "inst"; this._inst = id; this._tiles = null; this._instStatus = ""; this._flowErr = null; this._render();
    await this._tr();
    try {
      const r = await this._flowStart(id);
      if (r.type === "menu") {
        this._tiles = r.menu_options || [];
        this._instStatus = (r.description_placeholders || {}).status || "";
        await this._flowDrop(r.flow_id);
      } else { this._setFlow(r); return; }  // an instance without a menu: its one settings page at once
    } catch (e) { this._flowErr = e.message || String(e); }
    this._render();
  }
  async _openTile(step) {
    this._flowErr = null;
    try {
      const r0 = await this._flowStart(this._inst);
      const r = r0.type === "menu" ? await this._hass.callApi("POST", `config/config_entries/options/flow/${r0.flow_id}`, { next_step_id: step }) : r0;
      this._setFlow(r);
    } catch (e) { this._flowErr = e.message || String(e); this._render(); }
  }
  _defaults(schema) {
    const out = {};
    for (const f of schema || []) {
      if (f.type === "expandable") { out[f.name] = this._defaults(f.schema); continue; }
      if (f.default !== undefined) out[f.name] = f.default;
      else if (f.description && f.description.suggested_value !== undefined && f.description.suggested_value !== null) out[f.name] = f.description.suggested_value;
    }
    return out;
  }
  _setFlow(r) {
    if (r.type === "menu") { this._flowDrop(r.flow_id); this._openInst(this._inst); return; }  // a read-only page went back to the menu
    this._flow = r;
    if (r.type === "form") this._flowData = this._defaults(r.data_schema);
    this._view = "flow";
    this._render();
  }
  _renderInst() {
    const t = this._t, h = t.hm, e = this._entry(this._inst), R = this._R || {};
    const base = "component.hc_thermostat.options.step.init.menu_options.";
    const crumb = this._crumb(e?.title || "");
    if (this._flowErr) return crumb + `<p class="err">${esc(h.noflow)} ${esc(this._flowErr)}</p>`;
    if (!this._tiles) return crumb + `<p class="hint">${esc(h.loading)}</p>`;
    const status = this._instStatus ? `<div class="card status"><ha-markdown breaks id="istatus"></ha-markdown></div>` : "";
    const wiz = e && e.role === "standalone" ? `<button class="opt" id="wiz-edit"><ha-icon icon="mdi:auto-fix"></ha-icon><b>${esc(h.wizard)}</b><small>${esc(h.wizard_hint)}</small></button>` : "";
    const homeT = e && (e.role === "standalone" || e.role === "zone") && this._members(e.house || e.entry_id).length < 2 ? this._homeTile(e.house || e.entry_id) : "";
    return crumb + `<h1>${esc(e?.title || "")}</h1>${status}<div class="nav" style="justify-content:flex-start"><a class="btn ghost" href="/hc#home">${esc(h.info)}</a></div>
      <h1 style="font-size:18px">${esc(h.tasks)}</h1><div class="grid">${this._tiles.map((k) => `<button class="opt" data-tile="${esc(k)}"><b>${esc(R[base + k] || k)}</b></button>`).join("")}${wiz}${homeT}</div>`;
  }
  _renderFlow() {
    const t = this._t, h = t.hm, f = this._flow || {}, e = this._entry(this._inst), R = this._R || {};
    const base = `component.hc_thermostat.options.step.${f.step_id}`;
    const crumb = this._crumb(e?.title || "", true);
    if (f.type === "create_entry") return crumb + `<div class="card"><ha-icon icon="mdi:check-circle" style="--mdc-icon-size:40px;color:var(--success-color,#43a047)"></ha-icon><h1>${esc(h.saved)}</h1><div class="fbtn"><button class="btn" id="toinst2">${esc(h.back)}</button></div></div>`;
    if (f.type === "abort") return crumb + `<div class="card"><p class="err">${esc(h.aborted)} ${esc(R[`component.hc_thermostat.options.abort.${f.reason}`] || f.reason || "")}</p><div class="fbtn"><button class="btn" id="toinst2">${esc(h.back)}</button></div></div>`;
    const title = this._fill(R[`${base}.title`] || "", f.description_placeholders) || (e?.title || "");
    const baseErr = f.errors && f.errors.base ? `<p class="err">${esc(this._fill(R[`component.hc_thermostat.options.error.${f.errors.base}`] || f.errors.base, f.description_placeholders))}</p>` : "";
    return crumb + `<div class="card"><h1>${esc(title)}</h1><div class="fdesc"><ha-markdown breaks id="fdesc"></ha-markdown></div><div id="fform"></div>${baseErr}
      <div class="fbtn"><button class="btn ghost" id="fcancel">${esc(h.cancel)}</button><button class="btn" id="fsubmit" ${this._fbusy ? "disabled" : ""}>${esc(h.submit)}</button></div></div>`;
  }
  _mountFlow() {
    const r = this.shadowRoot, f = this._flow, R = this._R || {};
    if (!f || f.type !== "form") return;
    const base = `component.hc_thermostat.options.step.${f.step_id}`;
    const d = r.getElementById("fdesc");
    if (d) d.content = this._fill(R[`${base}.description`] || "", f.description_placeholders);
    const host = r.getElementById("fform");
    if (!host || !(f.data_schema || []).length) return;
    const form = document.createElement("ha-form");
    form.hass = this._hass;
    form.schema = f.data_schema;
    form.data = this._flowData || {};
    const errs = {};
    for (const [k, v] of Object.entries(f.errors || {})) if (k !== "base") errs[k] = this._fill(R[`component.hc_thermostat.options.error.${v}`] || v, f.description_placeholders);
    form.error = errs;
    form.computeLabel = (sch, _data, opt) => {
      const path = opt?.path || [];
      if (sch.type === "expandable") return R[`${base}.sections.${sch.name}.name`] || sch.name;
      return (path.length ? R[`${base}.sections.${path[0]}.data.${sch.name}`] : R[`${base}.data.${sch.name}`]) || sch.name;
    };
    const plain = (x) => String(x || "").replace(/\*\*(.+?)\*\*/g, "$1").replace(/\*(.+?)\*/g, "$1");  // the helper line is plain text
    form.computeHelper = (sch, opt) => {
      const path = opt?.path || [];
      if (sch.type === "expandable") return plain(R[`${base}.sections.${sch.name}.description`]);
      return plain(path.length ? R[`${base}.sections.${path[0]}.data_description.${sch.name}`] : R[`${base}.data_description.${sch.name}`]);
    };
    form.localizeValue = (key) => R[`component.hc_thermostat.selector.${key}`] || "";
    form.addEventListener("value-changed", (ev) => { this._flowData = ev.detail.value; form.data = this._flowData; });
    host.appendChild(form);
    this._flowForm = form;
  }
  async _flowSubmit() {
    const f = this._flow;
    if (!f || this._fbusy) return;
    this._fbusy = true; this._render();
    try {
      const r = await this._hass.callApi("POST", `config/config_entries/options/flow/${f.flow_id}`, this._flowData || {});
      this._fbusy = false;
      if (r.type === "create_entry") { this._start = await this._hass.callWS({ type: "hc_thermostat/wizard/start" }).catch(() => this._start); this._status = {}; this._statusAsked = false; }
      this._setFlow(r);
    } catch (e) { this._fbusy = false; this._flow = { ...f, errors: { base: e.message || String(e) } }; this._render(); }
  }
  _bindHome() {
    const r = this.shadowRoot;
    r.getElementById("svopen")?.addEventListener("click", () => { this._sv = new SV.SystemView(this); this._svMode = true; this._render(); this._sv.load(); });
    r.querySelectorAll("[data-inst]").forEach((b) => b.addEventListener("click", () => {
      const e = this._entry(b.dataset.inst);
      if (this._view === "home") this._house = e && this._members(e.house || e.entry_id).length > 1 ? e.house : null;
      this._openInst(b.dataset.inst);
    }));
    r.querySelectorAll("[data-house]").forEach((b) => b.addEventListener("click", () => this._openHouse(b.dataset.house)));
    r.getElementById("home-new")?.addEventListener("click", () => this._openHome({}));  // 0.95.0
    r.querySelectorAll("[data-homeedit]").forEach((b) => b.addEventListener("click", () => this._openHome({ host: b.dataset.homeedit })));
    r.querySelectorAll("[data-plan]").forEach((b) => b.addEventListener("click", () => this._openHome({ id: b.dataset.plan })));
    const toHouse = () => { if (this._flow?.flow_id && this._flow.type === "form") this._flowDrop(this._flow.flow_id); this._flow = null; this._openHouse(this._house); };
    r.getElementById("tohouse")?.addEventListener("click", toHouse);
    r.getElementById("tohouse2")?.addEventListener("click", toHouse);
    r.getElementById("htargets")?.addEventListener("click", () => this._openHouseTargets());
    r.getElementById("sysedit")?.addEventListener("click", (ev) => this._openSysEdit(ev.currentTarget.dataset.buffer));
    r.getElementById("wiz-house")?.addEventListener("click", (ev) => { this._inst = ev.currentTarget.dataset.host; this._view = "wizard"; this._pickEntry(this._inst); this._step = 1; this._render(); });
    if (this._view === "htargets") this._mountHouseTargets();
    r.querySelectorAll("[data-tile]").forEach((b) => b.addEventListener("click", () => this._openTile(b.dataset.tile)));
    r.getElementById("wiz-new")?.addEventListener("click", () => { this._view = "wizard"; this._pickEntry(null); this._step = 1; this._render(); });
    r.getElementById("wiz-edit")?.addEventListener("click", () => { this._view = "wizard"; this._pickEntry(this._inst); this._step = 1; this._render(); });
    r.getElementById("home")?.addEventListener("click", () => { if (this._flow?.flow_id && this._flow.type === "form") this._flowDrop(this._flow.flow_id); this._flow = null; this._house = null; this._view = "home"; this._step = 0; this._render(); });
    const toInst = () => { if (this._flow?.flow_id && this._flow.type === "form") this._flowDrop(this._flow.flow_id); this._flow = null; this._openInst(this._inst); };
    r.getElementById("toinst")?.addEventListener("click", toInst);
    r.getElementById("toinst2")?.addEventListener("click", toInst);
    r.getElementById("fcancel")?.addEventListener("click", toInst);
    r.getElementById("fsubmit")?.addEventListener("click", () => this._flowSubmit());
    const st = r.getElementById("istatus");
    if (st) st.content = this._instStatus;
    if (this._view === "flow") this._mountFlow();
  }
  _stepsBar() {
    return `<div class="steps">${this._t.steps.map((n, i) => `<span class="${i === this._step ? "on" : i < this._step ? "done" : ""}">${i + 1}. ${n}</span>`).join("")}</div>`;
  }
  _nav(last = false) {
    const t = this._t;
    return `<div class="nav"><button class="btn ghost" id="back" ${this._step === 0 ? "disabled" : ""}>${t.back}</button>
      ${last ? `<button class="btn" id="save" ${this._saving ? "disabled" : ""}>${this._saving ? t.saving : t.save}</button>`
        : `<button class="btn" id="next" ${this._canNext() ? "" : "disabled"}>${t.next}</button>`}</div>
      ${last ? "" : `<p class="need" id="need">${this._whyNot() || ""}</p>`}`;
  }
  _renderStep() {
    const t = this._t, s = this._s, st = this._start;
    const top = this._stepsBar() + `<h1>${t.steps[this._step]}</h1>`
      + (s.from_drawing && this._step > 0 ? `<div class="card"><p class="muted small" style="margin:0">${esc(t.from_drawing)}</p></div>` : "");
    if (this._step === 0) {
      const entries = (st.entries || []).filter((e) => e.role === "standalone");
      return top + `<div class="grid">
        <button class="opt ${this._picked === null ? "sel" : ""}" data-entry=""><ha-icon icon="mdi:plus-circle-outline"></ha-icon><b>${t.new_inst}</b><small>${t.new_hint}</small></button>
        ${SYS ? `<button class="opt" id="sysopen"><ha-icon icon="mdi:water-boiler"></ha-icon><b>${esc(SYS.SYS_TXT[this._lang.startsWith("hu") ? "hu" : "en"].title)}</b><small>${esc(SYS.SYS_TXT[this._lang.startsWith("hu") ? "hu" : "en"].hint)}</small></button>` : ""}
        ${entries.map((e) => `<button class="opt ${this._picked === e.entry_id ? "sel" : ""}" data-entry="${esc(e.entry_id)}">
          <span class="mode">${esc(t.mode[e.mode] || e.mode)}</span><ha-icon icon="${SOURCE_ICON[e.heat_source] || "mdi:thermostat"}"></ha-icon>
          <b>${esc(e.title)}</b><small>${t.existing} · ${esc((t.sources[e.heat_source] || [e.heat_source])[0])} · ${esc((t.controls[e.control] || [e.control])[0])}</small></button>`).join("")}
        </div>` + this._nav();
    }
    if (this._step === 1) {
      return top + `<div class="grid">${st.sources.map((k) => `<button class="opt ${s.heat_source === k ? "sel" : ""}" data-source="${k}">
        <ha-icon icon="${SOURCE_ICON[k]}"></ha-icon><b>${t.sources[k][0]}</b><small>${t.sources[k][1]}</small></button>`).join("")}</div>` + this._nav();
    }
    if (this._step === 2) {
      const lang = t === T.hu ? "hu" : "en";
      // only what fits: a not recommended system is shown only if an existing instance uses it now
      const sys = st.systems.filter((k) => (st.matrix[`${k}|${s.heat_source}`] || {}).status !== "not_recommended" || s.system === k).map((k) => {
        const m = st.matrix[`${k}|${s.heat_source}`] || { status: "possible", hu: "", en: "" };
        return `<button class="opt ${s.system === k ? "sel" : ""} ${m.status === "not_recommended" ? "dim" : ""}" data-system="${k}">
          <svg viewBox="0 0 120 72" aria-hidden="true">${(k === "room_unit" && ["electric_heater", "storage_heater"].includes(s.heat_source) ? DRAW.heater_unit : DRAW[k])?.() || ""}</svg><b>${t.systems[k] || k}</b>
          <span class="badge ${esc(m.status)}">${t.status[m.status]}</span><small>${esc(m[lang])}</small></button>`;
      }).join("");
      const ctl = s.system ? `<h1 style="font-size:18px">${t.control_title}</h1><div class="grid">${((s.system === "fan_coil" ? st.controls_fan_coil : st.controls)?.[s.heat_source] || []).filter((k) => k !== "trv" || !String(s.system).startsWith("floor")).map((k) =>
        `<button class="opt ${s.control === k ? "sel" : ""}" data-control="${k}"><b>${t.controls[k][0]}</b><small>${t.controls[k][1]}</small></button>`).join("")}</div>` : "";
      return top + `<div class="grid">${sys}</div>${ctl}` + this._nav();
    }
    if (this._step === 3) {
      return top + `<div class="card"><div id="form"></div></div>` + this._nav();
    }
    if (this._step === 4) {
      const d = this._derived || { items: [], rooms: [] };
      const rows = d.items.map((it) => {
        const v = it.editable ? s.settings[it.key] : it.value;
        const isTime = typeof v === "string" && /^\d\d:\d\d/.test(v);
        // a switch (boolean), a choice (options: [value, label hu, label en]), a time or a number
        const input = !it.editable ? `<span>${esc(v)}</span>` : typeof v === "boolean"
          ? `<input type="checkbox" data-set="${it.key}" ${v ? "checked" : ""} style="width:auto">`
          : it.options ? `<select data-set="${it.key}">${it.options.map((o) => `<option value="${o[0]}" ${o[0] === v ? "selected" : ""}>${t === T.hu ? o[1] : o[2]}</option>`).join("")}</select>`
          : isTime
          ? `<input type="time" data-set="${it.key}" value="${String(v).slice(0, 5)}">`
          : `<input type="number" step="any" data-set="${it.key}" value="${esc(v)}">`;
        return `<tr><td class="k">${esc(this._keyLabel(it.key))}</td><td><div class="val">${input}<span>${esc(it.unit || "")}</span></div></td><td class="why">${esc(it.why)}</td></tr>`;
      }).join("");
      return top + `<p class="hint">${t.derived_hint}</p><div class="card" style="overflow-x:auto"><table>${rows}</table></div>${this._trvOk() && this._rc ? this._renderRooms() : ""}` + this._nav();
    }
    const m = this._derived?.matrix;
    // a, b are plain texts (escaped here); raw: b is HTML built from escaped parts
    const line = (a, b, raw = false) => `<div><span>${esc(a)}</span><span>${raw ? b : esc(b)}</span></div>`;
    const ents = Object.entries(s.entities).filter(([, v]) => v && (!Array.isArray(v) || v.length))
      .map(([k, v]) => line(t.fields[k] || k, [].concat(v).map((x) => this._name(x)).join(", "))).join("");
    const yes = t === T.hu ? ["igen", "nem"] : ["yes", "no"];
    const shown = (k, v) => (typeof v === "boolean" ? yes[v ? 0 : 1] : ((this._derived?.items || []).find((x) => x.key === k)?.options || [])
      .map((o) => (o[0] === v ? (t === T.hu ? o[1] : o[2]) : null)).find((x) => x) ?? v);
    // 0.45.0: with its unit (s, min, °C, %, W …)
    const unitOf = (k) => (this._derived?.items || []).find((x) => x.key === k)?.unit || "";
    const sets = Object.entries(s.settings).map(([k, v]) => {
      const u = typeof v === "boolean" || typeof v === "string" ? "" : unitOf(k);
      return line(this._keyLabel(k), `${shown(k, v)}${u ? " " + u : ""}`);
    }).join("");
    const live = s.entry_id || s.from_drawing ? "" : `<label class="chk live"><input type="checkbox" id="start_active" ${s.start_active ? "checked" : ""}>${esc(s.control === "trv" ? t.start_active_trv : t.start_active)}</label>`;
    return top + `<div class="card sum">
      ${line(t.fields.name, s.name || "–")}${line(t.steps[1], t.sources[s.heat_source][0])}${line(t.steps[2], `${t.systems[s.system]} · ${t.controls[s.control][0]}`)}
      ${m ? line("", `<span class="badge ${esc(m.status)}">${t.status[m.status]}</span> ${esc(m.text)}`, true) : ""}${ents}${sets}
      ${this._trvOk() && (s.roomList || []).length ? line(t.rm.rooms_line, this._roomsSummary()) : ""}
      </div><p class="hint">${s.entry_id ? t.summary_edit : t.summary_new}</p>${live}${s.start_active && !s.entry_id ? `<p class="warn">⚠ ${esc(s.control === "trv" ? t.start_active_on_trv : t.start_active_on)}</p>` : ""}${this._error ? `<p class="err">${esc(this._error)}</p>` : ""}` + this._nav(true);
  }
  _renderDone() {
    const t = this._t;
    return `<div class="card"><ha-icon icon="mdi:check-circle" style="--mdc-icon-size:40px;color:var(--success-color,#43a047)"></ha-icon>
      <h1>${this._done.created ? t.done_new : t.done_edit}</h1>${this._readiness()}
      <div class="nav"><a class="btn ghost" href="/config/integrations/integration/hc_thermostat">${t.open_integration}</a>
      <button class="btn" id="again">${t.hm.home}</button></div></div>`;
  }
  // 0.83.0: the go-live checklist from the settings alone – what a new instance still lacks
  _readiness() {
    const r = this._done?.readiness, t = this._t;
    if (!r || !this._done.created) return "";
    const list = (r.items || []).filter((i) => i.level !== "ok");
    const mark = { block: "⛔", warn: "⚠️", info: "💡" };
    return `<div class="ready"><b>${esc(r.head)}</b>${list.length ? `<ul>${list.map((i) => `<li>${mark[i.level] || ""} ${esc(i.title)}${i.fix ? ` <span class="hint">– ${esc(i.fix)}</span>` : ""}</li>`).join("")}</ul>` : ""}
      ${this._s.start_active ? "" : `<p class="hint">${esc(t.ready_hint)}</p>`}</div>`;
  }
  _keyLabel(k) {
    const hu = this._t === T.hu, src = this._s.heat_source;
    if (src === "electric_heater") {
      const o = { power_idle_w: hu ? "A fűtő készenléti fogyasztása" : "Heater standby draw", power_burn_w: hu ? "A fűtő fűtési fogyasztása" : "Heater heating draw" };
      if (o[k]) return o[k];
    }
    if (src === "electric_boiler") {
      const o = { power_idle_w: hu ? "Kazán készenléti fogyasztása" : "Boiler standby draw", power_burn_w: hu ? "Kazán fűtési fogyasztása" : "Boiler heating draw" };
      if (o[k]) return o[k];
    }
    if (k === "min_on_s" && String(src).startsWith("electric")) return hu ? "Minimális bekapcsolt idő" : "Minimum on time";
    return this._t.keys[k] || k;
  }
  _name(id) { return this._hass.states[id]?.attributes?.friendly_name || id; }
  // 0.45.0: climates no picker offers: HC's own, and those another instance drives
  _excluded() {
    const st = this._start || {};
    return [...new Set([...(st.hc_climates || []), ...((st.taken_climates || {})[this._s.entry_id || ""] || [])])];
  }

  // an electric heating mat / cable under the floor: the floor sensor is required (floor limit)
  _floorNeeded() {
    const s = this._s;
    return s.heat_source === "electric_heater" && String(s.system || "").startsWith("floor") && ["tpi", "pid"].includes(s.control);
  }
  _schema() {
    const s = this._s, c = s.control;
    // entity pickers narrowed to what fits: a list of {domain, device_class} filters per field
    const f = (domain, device_class) => (device_class ? { domain, device_class } : { domain });
    const ent = (name, filters, multiple = false) => ({ name, selector: { entity: { filter: [].concat(filters), ...(multiple ? { multiple: true } : {}) } } });
    const TEMP = f("sensor", "temperature");
    const sc = [];
    if (!s.entry_id) sc.push({ name: "name", required: true, selector: { text: {} } });
    // 0.38.0: a relay control may take its demand from a wired wall thermostat – then the room thermometer is optional
    const relay = ["tpi", "pid", "onoff"].includes(c);
    sc.push({ ...ent("indoor_entity", TEMP), required: !(relay && s.entities.demand_entity) });
    if (relay) sc.push(ent("demand_entity", [f("binary_sensor"), f("input_boolean"), f("switch")]));
    sc.push(ent("outdoor_entity", [TEMP, f("weather")]));
    if (c === "tpi" || c === "pid" || c === "onoff" || c === "storage") {
      sc.push({ ...ent("actuator_entity", [f("switch"), f("input_boolean")]), required: true });
      if (["onoff_boiler", "modulating_boiler", "pellet_boiler"].includes(s.heat_source))  // only a burner has a flame
        sc.push(ent("flame_entity", [f("binary_sensor", "heat"), f("binary_sensor", "running"), f("binary_sensor", "power"), f("binary_sensor")]));
      if (s.heat_source !== "external_heat")  // 0.47.0: HC does not drive that heat source – no boiler power to watch
        sc.push(ent("boiler_power_entity", f("sensor", "power")));
      sc.push(ent("heat_energy_entity", [f("sensor", "gas"), f("sensor", "energy"), f("sensor", "volume")]));
      if (String(s.system || "").startsWith("floor"))
        sc.push({ ...ent("floor_entity", TEMP), required: this._floorNeeded() });
    } else if (c === "trv") {  // 0.81.0: no relay, no boiler – a heat meter (the flat's sum) may still be given
      sc.push(ent("heat_energy_entity", [f("sensor", "energy")]));
    } else if (c === "external" || c === "ac") {
      // 0.45.0: not an HC thermostat, nor a climate another instance drives
      sc.push({ name: "external_climate", required: true, selector: { entity: { filter: [f("climate")], exclude_entities: this._excluded() } } });
      if (c === "ac") sc.push(ent("assist_climate", f("climate")));
    } else if (c === "curve") {
      sc.push({ ...ent("flow_setpoint_entity", [f("number"), f("input_number")]), required: true },
        ent("heat_enable_entity", [f("switch"), f("input_boolean")]), ent("heat_energy_entity", [f("sensor", "gas"), f("sensor", "energy"), f("sensor", "volume")]));
      if (String(s.system || "").startsWith("floor")) sc.push(ent("floor_entity", TEMP));
    }
    // 0.31–0.32: the storage heater's discharge fan, controlled power, fan coil, district heating return
    if (c === "storage") sc.push(ent("discharge_entity", [f("switch"), f("input_boolean"), f("fan")]));
    if (["electric_heater", "electric_boiler", "storage_heater"].includes(s.heat_source) && c !== "external")
      sc.push(ent("power_available_entity", [f("binary_sensor"), f("switch"), f("input_boolean")]));
    if (s.system === "fan_coil" && c !== "external") sc.push(ent("fan_entity", f("fan")), ent("coil_temp_entity", TEMP));
    if (s.heat_source === "district_heating" && c !== "external" && c !== "trv") sc.push(ent("return_temp_entity", TEMP));
    if (s.heat_source === "heat_pump" && (c === "onoff" || c === "curve"))
      sc.push(ent("hp_defrost_entity", [f("binary_sensor"), f("sensor"), f("switch"), f("input_boolean")]),
        ent("hp_dhw_entity", [f("binary_sensor"), f("sensor"), f("switch"), f("input_boolean")]));
    if (c !== "ac") sc.push(ent("target_source_entity", [f("climate"), f("number"), f("input_number")]));
    sc.push(ent("window_entities", ["window", "door", "opening", "garage_door"].map((dc) => f("binary_sensor", dc)), true),
      ent("presence_entities", [f("person"), f("binary_sensor", "presence"), f("binary_sensor", "occupancy"), f("sensor"), f("input_select")], true));
    return sc;
  }
  _bind() {
    const r = this.shadowRoot, s = this._s;
    r.getElementById("back")?.addEventListener("click", () => this._go(-1));
    r.getElementById("next")?.addEventListener("click", () => this._go(1));
    r.getElementById("save")?.addEventListener("click", () => this._save());
    r.getElementById("sysopen")?.addEventListener("click", () => { this._sys = this._sys && !this._sys.s.edit ? this._sys : new SYS.SystemSetup(this); this._sysMode = true; this._render(); });
    r.getElementById("start_active")?.addEventListener("change", (e) => { s.start_active = e.target.checked; this._render(); });
    r.getElementById("again")?.addEventListener("click", () => { this._done = null; this._step = 0; this._view = "home"; this._picked = undefined; this._status = {}; this._load(); });
    r.querySelectorAll("[data-entry]").forEach((b) => b.addEventListener("click", () => this._pickEntry(b.dataset.entry || null)));
    r.querySelectorAll("[data-source]").forEach((b) => b.addEventListener("click", () => {
      if (s.heat_source !== b.dataset.source) { s.system = null; s.control = null; }
      s.heat_source = b.dataset.source;
      if (s.heat_source === "air_conditioner") { s.system = "room_unit"; s.control = "ac"; }
      if (s.heat_source === "electric_heater") { s.system = "room_unit"; s.control = "tpi"; }
      if (s.heat_source === "storage_heater") { s.system = "room_unit"; s.control = "storage"; }
      this._render();
    }));
    r.querySelectorAll("[data-system]").forEach((b) => b.addEventListener("click", () => {
      s.system = b.dataset.system;
      const ctl = ((s.system === "fan_coil" ? this._start.controls_fan_coil : this._start.controls)?.[s.heat_source] || [])
        .filter((k) => k !== "trv" || !String(s.system).startsWith("floor"));  // 0.81.0: no TRV heads on a floor
      if (!ctl.includes(s.control)) s.control = ctl[0];
      if (s.system === "radiator_trv" && ctl.includes("trv")) s.control = "trv";  // 0.81.0: a flat with TRV heads
      this._render();
    }));
    r.querySelectorAll("[data-control]").forEach((b) => b.addEventListener("click", () => { s.control = b.dataset.control; this._render(); }));
    r.querySelectorAll("[data-set]").forEach((i) => i.addEventListener("change", () => {
      if (i.type === "checkbox") { s.settings[i.dataset.set] = i.checked; return; }
      if (i.tagName === "SELECT") { s.settings[i.dataset.set] = i.value; return; }
      const v = i.type === "time" ? `${i.value}:00` : parseFloat(i.value);
      if (i.type === "time" || Number.isFinite(v)) s.settings[i.dataset.set] = v;
    }));
    this._bindRooms();  // 0.43.0
    const host = r.getElementById("form");
    if (host) {
      const f = document.createElement("ha-form");
      f.hass = this._hass;
      f.data = { name: s.name, ...s.entities };
      f.schema = this._schema();
      const heater = s.heat_source === "electric_heater", eb = s.heat_source === "electric_boiler";
    const hu = this._t === T.hu;
    const over = heater ? { actuator_entity: hu ? "A fűtő kapcsolója (relé vagy okosdugalj)" : "Heater switch (relay or smart plug)",
        external_climate: hu ? "A fűtő termosztátja (wifis fűtő)" : "Heater thermostat (Wi-Fi heater)",
        boiler_power_entity: hu ? "A fűtő áramfelvétele (W, ha van)" : "Heater power draw (W, if any)",
        heat_energy_entity: hu ? "A fűtő fogyasztásmérője (kWh, ha van)" : "Heater energy meter (kWh, if any)", flame_entity: hu ? "Fűtés jelzője (ha van)" : "Heating signal (if any)" }
      : eb ? { actuator_entity: hu ? "A kazán mágneskapcsolója / reléje" : "Boiler contactor / relay", heat_energy_entity: hu ? "Fogyasztásmérő (kWh, ha van)" : "Energy meter (kWh, if any)" } : {};
    this._over = over;
    f.computeLabel = (sch) => over[sch.name] || this._t.fields[sch.name] || sch.name;
      f.addEventListener("value-changed", (e) => {
        const v = e.detail.value || {};
        s.name = v.name ?? s.name;
        const { name, ...rest } = v;
        const had = !!s.entities.demand_entity;
        s.entities = rest;
        f.data = v;
        if (had !== !!rest.demand_entity) f.schema = this._schema();  // the room thermometer becomes (not) required
        this._updNext();
      });
      host.appendChild(f);
      this._form = f;
    } else {
      this._form = null;
    }
    this._updNext();
  }
}
customElements.define("hc-wizard-panel", HcWizardPanel);
