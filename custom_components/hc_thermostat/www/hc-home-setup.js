// hc-home-setup.js — 0.95.0: the home setup of the HC setup panel, three steps and a summary.
// 1. areas: every Home Assistant area is heated, unheated (drawn and counted, never controlled) or not part of the home;
//    an outdoor area may give the outside thermometer; an area another home has is taken.
// 2. devices: per area the heating-related entities, ticked as suggested, with their role and the reason when one is
//    left out (a fridge, a freezer, a plant sensor, a TRV's own thermometer, a thermometer on a radiator...).
// 3. rooms: heating types (several; "uncontrolled" is a tiled stove or a fireplace), the ceiling height and – 0.100.0 –
//    the size: one or more rectangular parts (width × length), the floor area worked out from them; or, when the sizes
//    are not known, only the floor area (metric or US customary as Home Assistant is set); and from them each room's
//    share of the home's heat loss.
// 4. floor plan (0.100.0): the parts as entered, laid out once, then dragged into place; the parts of a room stick
//    together and move together; between two rooms the wall's thickness (one for the home, 12 cm at first).
// 5. fixtures (0.101.0): doors and windows put on the walls of the plan (they stick to a wall, the room on the other
//    side – or outside – is found from the plan); 0.102.0: the heat sources – radiators, stoves, the boiler, AC units
//    indoors and outdoors, a heat pump – and the devices (TRV heads, switches, window sensors), the same markers the
//    picture shows; an outdoor unit may stand outside the house.
// The plan is saved with hc_thermostat/home/save; it is information only – no instance controls differently.
// Mounted by hc-wizard-panel.js (it uses the panel's styles).

// 0.97.0: the floor plan's shared drawing and first layout (loaded with this file's own ?v=)
const FPM = await import(new URL(`./hc-floorplan.js${new URL(import.meta.url).search}`, import.meta.url).href);
const { esc } = await import(new URL(`./hc-common.js${new URL(import.meta.url).search}`, import.meta.url).href);  // 0.106.0: shared (hc-common.js)
export const TYPES = ["radiator", "floor", "wall", "fan_coil", "air_conditioner", "electric", "storage_heater", "uncontrolled", "other"];
const ROLE_SETS = { temperature: ["temperature", "floor_temp", "radiator_temp"], floor_temp: ["temperature", "floor_temp", "radiator_temp"],
  radiator_temp: ["temperature", "floor_temp", "radiator_temp"] };
const M_PER_FT = 0.3048;
const DEFAULT_HEIGHT = 2.6;
const DEFAULT_WALL = 0.12;  // 0.100.0: m between two rooms on the plan
const MAX_PARTS = 6;  // = core/home_plan.MAX_RECTS
const INDOOR = 20;

export const HOME_TXT = {
  hu: {
    title: "Otthon", new_title: "Új otthon", edit_title: "Az otthon: területek, eszközök, helyiségek",
    tile_new: "Új otthon felvétele", tile_new_hint: "A Home Assistant területeiből: mi tartozik az otthonhoz, mely eszközök kellenek a fűtéshez, és a helyiségek adatai.",
    tile_edit_hint: "Fűtött és fűtetlen területek, a fűtéshez tartozó eszközök, fűtéstípusok, alapterület, belmagasság.",
    plan_tile: "{h} fűtött, {u} fűtetlen helyiség{a}", no_instance: "még nincs hozzá HC-példány",
    steps: ["Területek", "Eszközök", "Helyiségek", "Alaprajz", "Berendezés", "Házkép", "Összegzés"], back: "Vissza", next: "Tovább", exit: "Mégse", save: "Mentés", saving: "Mentés…",
    name: "Az otthon neve", loading: "A területek és eszközök beolvasása…",
    areas_hint: "Minden Home Assistant-terület itt van. Jelöld, melyik tartozik az otthonhoz. A fűtetlen helyiség (kamra, garázs) nem kap szabályozást, de látszik a rajzon, és beleszámít az alapterületbe és a hőveszteségbe. Később bővíthető.",
    st: { heated: "Fűtött", unheated: "Fűtetlen", out: "Nem tartozik" },
    outdoor_h: "Kültér", outdoor_hint: "A kültéri terület nem helyiség, de innen jöhet a kinti hőmérő.", outdoor_src: "A kinti hőmérő innen", outdoor_none: "nincs kijelölve",
    taken: "foglalt: {x}", n_dev: "{n} fűtési eszköz", no_dev: "nincs fűtési eszköz", floor_none: "Szint nélkül",
    dev_hint: "Területenként a fűtéshez kapcsolódó eszközök. Amit a HC javasol, az be van pipálva; amit kihagy, annál ott az ok. Pipáld át, ha másképp van.",
    dev_none: "Ezen a területen nincs fűtéshez kapcsolódó eszköz.",
    roles: { temperature: "helyiséghőmérő", humidity: "páratartalom", trv: "szelepfej / termosztát", switch: "kapcsoló / szelep", floor_temp: "padlóhőmérő",
      radiator_temp: "radiátor-felület hőmérője", power: "teljesítménymérő", window: "ablak / ajtó", presence: "jelenlét" },
    why: { fridge: "hűtőben van", freezer: "fagyasztóban van", plant: "növényszenzor", head: "a szelepfej saját hőmérője", outdoor: "kinti hőmérő",
      radiator_warm: "{v}: valószínűleg a radiátoron ül – felületi hőmérőnek ajánlva", radiator_named: "a nevéből radiátor-hőmérő",
      thermostat: "önálló termosztát vagy klíma, nem szelepfej", taken: "egy másik HC-példány vezérli: {x}", not_heating: "a nevéből nem fűtés – pipáld, ha mégis",
      used: "a HC most is ezt használja", pipe: "cső- vagy kazánhőmérő, nem a helyiség levegője", derived: "számított érték, nem mérés",
      cold: "{v}: lakott helyiségben ennyi nem lehet – hűtő, fagyasztó vagy kint van?" },
    more: "További {n} eszköz – a nevük alapján nem fűtés (lámpa, dugalj, ventilátor…)",
    rooms_hint: "Helyiségenként: mivel fűtik (több is lehet, nem kell, hogy összefüggjenek), a belmagasság és a méret: szélesség × hosszúság, belső méret, falak nélkül. Ha a helyiség nem téglalap alakú (L, T), bontsd téglalap alakú részekre, ezeket az alaprajzon kapcsolod össze. Az alapterületet a HC számolja. A cserépkályhát és a kandallót a HC nem kapcsolja, de tudnia kell róla, hogy a melegét ne a saját fűtésének tulajdonítsa.",
    types: { radiator: "Radiátor", floor: "Padlófűtés", wall: "Falfűtés", fan_coil: "Fan-coil", air_conditioner: "Klíma", electric: "Elektromos fűtő",
      storage_heater: "Hőtárolós kályha", uncontrolled: "Cserépkályha / kandalló (nem vezérelt)", other: "Egyéb" },
    area: "Alapterület", height: "Belmagasság", part: "{n}. rész", w: "Szélesség", l: "Hosszúság", add_part: "+ rész", del_part: "A rész törlése",
    area_calc: "Alapterület: {v}", area_none: "Alapterület: – (add meg a méreteket)", no_dims: "Nem tudom a méreteket – csak az alapterületet adom meg",
    to_dims: "Méretek megadása", area_only_note: "Csak alapterület: a helyiség nem kerül az alaprajzra, amíg nem adsz meg méretet.", unheated_note: "Fűtetlen: csak nem vezérelt hőforrás jelölhető.",
    demand_h: "Hőigény helyiségenként", demand_w_k: "W/K", design: "méretezési ({o} °C kint, {i} °C bent)", now: "most ({o} °C kint)",
    loss_learned: "A ház hővesztesége {v} W/K – ezt a HC tanulta meg; a helyiségek a térfogatuk arányában kapnak belőle.",
    loss_set: "A ház hővesztesége {v} W/K – a HC beállításaiból; a helyiségek a térfogatuk arányában kapnak belőle.",
    loss_none: "A ház hőveszteségét a HC még nem ismeri, ezért a hőigény még nem számolható. Néhány fűtési nap után megjelenik.",
    missing: "A hőveszteség csak akkor osztható szét, ha minden fűtött helyiségnek van alapterülete. Hiányzik: {x}.", total_area: "Az otthon alapterülete: {v}", rating_area: "(az energia-besorolásban most {v} szerepel)",
    sum_h: "Összegzés", sum_heated: "Fűtött helyiségek", sum_unheated: "Fűtetlen helyiségek", sum_dev: "Kijelölt eszközök", sum_out: "Kinti hőmérő",
    sum_note: "A mentés csak leírja az otthont: egyik HC-példány sem szabályoz másképp tőle. Erre épül majd a ház rajza.",
    saved: "Elmentve.", failed: "Nem sikerült menteni:", back_home: "Vissza a kezdőlapra", del: "Az otthon leírásának törlése",
    need: { no_heated: "Legalább egy fűtött terület kell.", no_name: "Adj nevet az otthonnak." },
    imperial: "angolszász", metric: "metrikus", units_note: "Mértékegység: {u} (a Home Assistant beállítása szerint).",
    fp: { hint: "A helyiségek a 3. lépésben megadott méretükkel vannak itt. Húzd őket a helyükre: a szomszéd helyiséghez a válaszfal vastagságával, egy helyiség saját részéhez fal nélkül illeszkednek (25 cm-en belül). Az összeillő részek együtt mozognak. A nyilakkal 5 cm-enként tolhatsz. Ha itt méretezel át, a 3. lépés mérete is változik.",
      need_dims: "Az alaprajzhoz előbb add meg legalább egy helyiség méretét (3. lépés). Kihagyható: alaprajz nélkül a HC info a metszetet rajzolja.",
      auto: "Elrendezés újra", auto_ask: "Minden helyiséget újra elrendezzek? A kézi elrendezés elvész.", wall: "Válaszfal", wall_unit: "cm",
      grid: "rács 0,5 m · illesztés 5 cm", add: "+ rész", del: "A rész törlése", x: "Bal (m)", y: "Fent (m)", w: "Szélesség (m)", d: "Hosszúság (m)",
      drawn: "{a} m²", part_of: "{n}. rész ({k} részből)", area_only: "csak alapterület ({a} m²) – nincs a rajzon", no_size: "nincs mérete – nincs a rajzon", guess: "Felrajzolás becsült mérettel",
      sum: "Alaprajz", sum_none: "nincs (a HC info a metszetet rajzolja)", sum_n: "{n} helyiség megrajzolva", nofloor: "Szint nélkül" },
    eq: { hint: "Az ajtók, az ablakok és a hőforrások helye. Válaszd ki fent, mit raksz le, majd kattints a helyére. Az ajtó és az ablak a falhoz tapad, és a HC megkeresi, melyik helyiség van a fal túloldalán (vagy kint); a radiátor, a kazán és a beltéri klíma a helyiség legközelebbi falához kerül; a kültéri egység és a hőszivattyú a házon kívül is állhat. A lerakott elemet húzhatod, a nyilakkal 5 cm-enként tolhatod. A kazánhoz és a klímákhoz eszközt is rendelhetsz: a HC info az állapotát mutatja rajta. Kihagyható.",
      need: "Ehhez előbb az alaprajz kell (4. lépés).", tools: { door: "Ajtó", window: "Ablak" }, kind: { door: "ajtó", window: "ablak" },
      armed: "Kattints a falra, ahová az {t} kerül. A gomb újbóli megnyomásával abbahagyod.", pick: "Válassz fent egy elemet, vagy kattints egy meglévőre.",
      none: "Ezen a szinten még nincs ajtó vagy ablak.", between: "{a} ↔ {b}", outside: "{a} – kint", w: "Szélesség (m)", h: "Magasság (m)", sill: "Parapet (m)",
      del: "Törlés", flip: "Nyíljon a másik helyiség felé", sum: "Ajtók, ablakok", sum_n: "{d} ajtó, {w} ablak",
      g_open: "Nyílászárók", g_heat: "Hőforrások", items: { rad: "Radiátor", stove: "Kályha / kandalló", boiler: "Kazán", acin: "Klíma, beltéri", acout: "Klíma, kültéri", hp: "Hőszivattyú" },
      armed_in: "Kattints a helyiségbe, ahová a(z) {t} kerül (falra szerelt elem a legközelebbi falhoz tapad). A gomb újbóli megnyomásával abbahagyod.",
      armed_out: "Kattints oda, ahol a(z) {t} áll – a házon kívül is lehet. A gomb újbóli megnyomásával abbahagyod.",
      devs: "Eszközök a rajzra", devs_hint: "A kijelölt szelepfejek, kapcsolók és ablakérzékelők. Kattints a nevére: a helyiségébe kerül, onnan húzd a helyére.",
      ent: "Melyik eszköz jelzi az állapotát", ent_none: "nincs (csak a helye)", len: "Hossz (m)", heat_sum: "Hőforrások és eszközök", heat_n: "{n} elhelyezve",
      no_room: "Ezt egy helyiségen belül kell lerakni." },
    pic: { hint: "A ház saját képe: AI-val készült babaház-kép, 3D-s render vagy alaprajz-fotó. A HC élő adatokat tesz rá: hőmérsékletet, hőtérképet, a kazán, a radiátorok, a szelepfejek és a cserépkályhák állapotát. Kihagyható.",
      need_plan: "A házképhez előbb az alaprajz kell (4. lépés): a kép és az alaprajz a ház négy sarkával kapcsolódik össze.",
      upload: "Kép feltöltése", replace: "Kép cseréje", remove: "Kép törlése", loading: "A kép betöltése…", bad: "Ezt a fájlt nem sikerült képként beolvasni.",
      tip: "Tipp: egy képkészítő AI (például Gemini vagy ChatGPT) az alaprajzod képernyőképéből is rajzol ilyen képet. Kérj felülnézeti, felirat nélküli babaház-képet.",
      t_corners: "1. Négy sarok", t_marks: "2. Jelölők",
      corners: "Húzd a négy pontot a ház sarkaira, ebben a sorrendben: 1 bal hátsó, 2 jobb hátsó, 3 jobb első, 4 bal első (az alaprajz szerint). A szaggatott vonal az alaprajzod: akkor jó, ha a falakra illik.",
      marks: "Húzd a jelölőket a helyükre. A pipával kiveheted, amelyik nem kell. A helyüket a HC méterben, az alaprajzon tárolja.",
      legend: "R radiátor · C cserépkályha · T szelepfej / termosztát · K kapcsoló / relé · A ablak / ajtó",
      sum: "Házkép", sum_none: "nincs", sum_yes: "van, {n} jelölővel", radiator: "Radiátor", stove: "Cserépkályha / kandalló",
      ai: "Kép készítése AI-val", ai_new: "Új kép AI-val", ai_title: "Kép készítése AI-val ({e})", ai_style: "Stílus",
      ai_styles: ["Nappali fény", "Esti, meleg fények", "Makett (fehér, tervszerű)"], ai_note: "Saját kiegészítés (nem kötelező)",
      ai_note_ph: "például: a konyhában fehér csempés cserépkályha, a nappaliban zöld",
      ai_send: "Elküldjük: az alaprajzodból rajzolt babaházat (csak a falak, felirat nélkül) és egy leírást (helyiségek fajtája és mérete, hőforrások). Nem küldünk nevet, címet, eszközneveket, méréseket.",
      ai_cost: "Minden kép egy fizetős AI-kérés (a Gemini képkészítése kb. 0,04 USD). Ma még {n} kép kérhető.",
      ai_none_left: "Mára elfogyott a napi {n} kép. Holnap újra kérhetsz.", ai_busy: "Az AI dolgozik… általában 10–40 másodperc.",
      ai_take: "Ezt kérem", ai_again: "Újat kérek", ai_cancel: "Mégse", ai_ref: "minta", ai_got: "az AI képe",
      ai_check: "Nézd meg, hogy megvan-e minden helyiség. Ha az AI összevont vagy kihagyott valamit, kérj újat.",
      ai_floor: "Több szint van: a minta a legnagyobb szintet mutatja ({f}).", ai_fail: "Nem sikerült a kép: {e}",
      ai_limited: "Mára elfogyott a napi képkeret.", ai_unsup: "Nincs képkészítésre képes AI Task a Home Assistantban." },
  },
  en: {
    title: "Home", new_title: "New home", edit_title: "The home: areas, devices, rooms",
    tile_new: "Add a home", tile_new_hint: "From the Home Assistant areas: what belongs to the home, which devices heating needs, and the rooms' data.",
    tile_edit_hint: "Heated and unheated areas, the devices heating uses, heating types, floor area, ceiling height.",
    plan_tile: "{h} heated, {u} unheated room{a}", no_instance: "no HC instance yet",
    steps: ["Areas", "Devices", "Rooms", "Floor plan", "Fixtures", "Picture", "Summary"], back: "Back", next: "Next", exit: "Cancel", save: "Save", saving: "Saving…",
    name: "Name of the home", loading: "Reading the areas and devices…",
    areas_hint: "Every Home Assistant area is here. Mark which belong to the home. An unheated room (store room, garage) gets no control, but it is drawn and counts in the floor area and the heat loss. You can add more later.",
    st: { heated: "Heated", unheated: "Unheated", out: "Not part" },
    outdoor_h: "Outdoors", outdoor_hint: "An outdoor area is no room, but the outside thermometer may come from it.", outdoor_src: "Outside thermometer from here", outdoor_none: "none chosen",
    taken: "taken: {x}", n_dev: "{n} heating devices", no_dev: "no heating device", floor_none: "No floor",
    dev_hint: "Per area the devices heating has to do with. What HC suggests is ticked; what it leaves out shows why. Tick it otherwise if it is otherwise.",
    dev_none: "No heating-related device in this area.",
    roles: { temperature: "room thermometer", humidity: "humidity", trv: "TRV head / thermostat", switch: "switch / valve", floor_temp: "floor thermometer",
      radiator_temp: "radiator surface thermometer", power: "power meter", window: "window / door", presence: "presence" },
    why: { fridge: "in a fridge", freezer: "in a freezer", plant: "plant sensor", head: "a TRV head's own thermometer", outdoor: "outside thermometer",
      radiator_warm: "{v}: probably on a radiator – suggested as a surface thermometer", radiator_named: "a radiator thermometer by its name",
      thermostat: "a thermostat or AC unit of its own, not a TRV head", taken: "another HC instance drives it: {x}", not_heating: "not heating by its name – tick it if it is",
      used: "HC uses it now", pipe: "a pipe or boiler thermometer, not the room's air", derived: "a calculated value, not a measurement",
      cold: "{v}: no lived-in room is this cold – a fridge, a freezer or outside?" },
    more: "{n} more devices – not heating by their names (lights, plugs, fans…)",
    rooms_hint: "Per room: what heats it (several may, they need not be connected), the ceiling height and the size: width × length, inside, without the walls. A room that is no rectangle (an L, a T) is split into rectangular parts; you join them on the floor plan. HC works out the floor area. HC never switches a tiled stove or a fireplace, but it has to know about one so as not to take its heat for its own.",
    types: { radiator: "Radiator", floor: "Floor heating", wall: "Wall heating", fan_coil: "Fan coil", air_conditioner: "Air conditioner", electric: "Electric heater",
      storage_heater: "Storage heater", uncontrolled: "Tiled stove / fireplace (not controlled)", other: "Other" },
    area: "Floor area", height: "Ceiling height", part: "Part {n}", w: "Width", l: "Length", add_part: "+ part", del_part: "Delete the part",
    area_calc: "Floor area: {v}", area_none: "Floor area: – (enter the sizes)", no_dims: "I do not know the sizes – only the floor area",
    to_dims: "Enter the sizes", area_only_note: "Floor area only: the room is not on the floor plan until it has a size.", unheated_note: "Unheated: only a heat source that is not controlled can be marked.",
    demand_h: "Heat demand per room", demand_w_k: "W/K", design: "design ({o} °C out, {i} °C in)", now: "now ({o} °C out)",
    loss_learned: "The home's heat loss is {v} W/K – learned by HC; each room gets its share by its volume.",
    loss_set: "The home's heat loss is {v} W/K – from HC's settings; each room gets its share by its volume.",
    loss_none: "HC does not know the home's heat loss yet, so the demand cannot be worked out. It shows after a few heating days.",
    missing: "The heat loss can only be shared out when every heated room has a floor area. Missing: {x}.", total_area: "The home's floor area: {v}", rating_area: "(the energy rating uses {v} now)",
    sum_h: "Summary", sum_heated: "Heated rooms", sum_unheated: "Unheated rooms", sum_dev: "Devices ticked", sum_out: "Outside thermometer",
    sum_note: "Saving only describes the home: no HC instance controls differently because of it. The house drawing will build on it.",
    saved: "Saved.", failed: "Could not save:", back_home: "Back to the start", del: "Delete the home's description",
    need: { no_heated: "At least one heated area is needed.", no_name: "Give the home a name." },
    imperial: "US customary", metric: "metric", units_note: "Units: {u} (as Home Assistant is set).",
    fp: { hint: "The rooms are here with the sizes entered in step 3. Drag them into place: to a neighbouring room they snap a wall's thickness apart, to a part of the same room with no wall (within 25 cm). Parts that fit together move together. The arrow keys move 5 cm at a time. Sizing here changes the size in step 3 too.",
      need_dims: "The floor plan needs the size of at least one room first (step 3). Optional: without a floor plan HC info draws the cutaway.",
      auto: "Lay out again", auto_ask: "Lay out every room again? The arrangement made by hand is lost.", wall: "Wall", wall_unit: "cm",
      grid: "grid 0.5 m · snap 5 cm", add: "+ part", del: "Delete the part", x: "Left (m)", y: "Top (m)", w: "Width (m)", d: "Length (m)",
      drawn: "{a} m²", part_of: "part {n} (of {k})", area_only: "floor area only ({a} m²) – not on the plan", no_size: "no size – not on the plan", guess: "Draw with a guessed size",
      sum: "Floor plan", sum_none: "none (HC info draws the cutaway)", sum_n: "{n} rooms drawn", nofloor: "No floor" },
    eq: { hint: "Where the doors, windows and heat sources are. Choose above what to put down, then click where it goes. A door or a window sticks to the wall and HC finds the room on the wall's other side (or outdoors); a radiator, the boiler and an AC indoor unit go to the room's nearest wall; an outdoor unit and a heat pump may stand outside the house. Drag what is put down; the arrow keys move it 5 cm at a time. A device can be tied to the boiler and the AC units: HC info shows its state on them. Optional.",
      need: "This needs the floor plan first (step 4).", tools: { door: "Door", window: "Window" }, kind: { door: "door", window: "window" },
      armed: "Click on the wall where the {t} goes. Press the button again to stop.", pick: "Choose an item above, or click one already placed.",
      none: "No door or window on this floor yet.", between: "{a} ↔ {b}", outside: "{a} – outdoors", w: "Width (m)", h: "Height (m)", sill: "Sill (m)",
      del: "Delete", flip: "Open into the other room", sum: "Doors, windows", sum_n: "{d} doors, {w} windows",
      g_open: "Openings", g_heat: "Heat sources", items: { rad: "Radiator", stove: "Stove / fireplace", boiler: "Boiler", acin: "AC, indoor", acout: "AC, outdoor", hp: "Heat pump" },
      armed_in: "Click in the room where the {t} goes (one that hangs on a wall sticks to the nearest wall). Press the button again to stop.",
      armed_out: "Click where the {t} stands – outside the house too. Press the button again to stop.",
      devs: "Devices to put on the plan", devs_hint: "The TRV heads, switches and window sensors ticked. Click a name: it goes into its room, then drag it into place.",
      ent: "The device that shows its state", ent_none: "none (only its place)", len: "Length (m)", heat_sum: "Heat sources and devices", heat_n: "{n} placed",
      no_room: "This has to go inside a room." },
    pic: { hint: "The house's own picture: an AI-made dollhouse picture, a 3D render or a photo of the plan. HC puts live data on it: temperatures, a heat map, the state of the boiler, radiators, TRV heads and stoves. Optional.",
      need_plan: "The picture needs the floor plan first (step 4): picture and plan are tied together by the house's four corners.",
      upload: "Upload a picture", replace: "Replace the picture", remove: "Remove the picture", loading: "Loading the picture…", bad: "This file could not be read as a picture.",
      tip: "Tip: an image AI (Gemini, ChatGPT) draws such a picture from a screenshot of your floor plan. Ask for a top-down dollhouse view without any text.",
      t_corners: "1. Four corners", t_marks: "2. Markers",
      corners: "Drag the four points onto the house's corners in this order: 1 back left, 2 back right, 3 front right, 4 front left (as on the plan). The dashed line is your plan: it fits when it lies on the walls.",
      marks: "Drag the markers into place; untick the ones not wanted. HC keeps their places in metres on the plan.",
      legend: "R radiator · C tiled stove · T TRV head / thermostat · K switch / relay · A window / door",
      sum: "Picture", sum_none: "none", sum_yes: "yes, with {n} markers", radiator: "Radiator", stove: "Tiled stove / fireplace",
      ai: "Make a picture with AI", ai_new: "New picture with AI", ai_title: "Make a picture with AI ({e})", ai_style: "Style",
      ai_styles: ["Daylight", "Evening, warm lights", "Scale model (white)"], ai_note: "Your own wish (optional)",
      ai_note_ph: "e.g. a white tiled stove in the kitchen, a green one in the living room",
      ai_send: "Sent: the dollhouse drawn from your floor plan (walls only, no text) and a description (the rooms' kind and size, heat sources). No names, address, device names or readings.",
      ai_cost: "Every picture is a paid AI request (Gemini's image making is about USD 0.04). {n} more today.",
      ai_none_left: "Today's {n} pictures are used up. You can ask again tomorrow.", ai_busy: "The AI is working… usually 10–40 seconds.",
      ai_take: "Use this one", ai_again: "Make another", ai_cancel: "Cancel", ai_ref: "drawing", ai_got: "the AI's picture",
      ai_check: "Check that every room is there. If the AI merged or left out a room, ask for another one.",
      ai_floor: "There are several floors: the drawing shows the largest one ({f}).", ai_fail: "The picture could not be made: {e}",
      ai_limited: "Today's pictures are used up.", ai_unsup: "No AI Task in Home Assistant can make pictures." },
  },
};

// --- pure helpers (tested in node) ---------------------------------------------------------------------------------
export function toShown(v, kind, units) {
  if (v == null || v === "" || !Number.isFinite(+v)) return null;
  if (units !== "imperial") return Math.round(+v * 100) / 100;
  const f = kind === "area" ? M_PER_FT * M_PER_FT : M_PER_FT;
  return Math.round((+v / f) * 10) / 10;
}
export function fromShown(v, kind, units) {
  if (v == null || v === "" || !Number.isFinite(+v) || +v <= 0) return null;
  if (units !== "imperial") return Math.round(+v * 100) / 100;
  const f = kind === "area" ? M_PER_FT * M_PER_FT : M_PER_FT;
  return Math.round(+v * f * 100) / 100;
}
/** Each heated room's share of the home's heat loss by its volume, and its demand at the design and the current
 * outdoor temperature. rooms: area -> {area_m2, height_m}; states: area -> heated / unheated / out. */
export function demand(rooms, states, lossWK, targets, designOut, outNow) {
  const heated = Object.keys(states).filter((k) => states[k] === "heated");
  const missing = heated.filter((k) => !(rooms[k] && rooms[k].area_m2 > 0));
  const vol = {};
  for (const k of heated) if (!missing.includes(k)) vol[k] = rooms[k].area_m2 * (rooms[k].height_m || DEFAULT_HEIGHT);
  const sum = Object.values(vol).reduce((a, b) => a + b, 0);
  const out = { rooms: {}, missing, design_w: 0, now_w: 0 };
  if (!(lossWK > 0) || !(sum > 0) || missing.length) return out;  // a share of the whole home needs every room
  for (const [k, v] of Object.entries(vol)) {
    const wk = lossWK * v / sum, t = (targets && targets[k]) ?? INDOOR;
    const r = { w_k: Math.round(wk * 10) / 10, design_w: Math.round(wk * (t - designOut)) };
    if (outNow != null) r.now_w = Math.max(0, Math.round(wk * (t - outNow)));
    out.rooms[k] = r; out.design_w += r.design_w; out.now_w += r.now_w || 0;
  }
  return out;
}

/** 0.100.0: a part [x, y, w, d] has a size / a place (the setup keeps null until it is entered / laid out). */
export const sized = (q) => Array.isArray(q) && q[2] > 0 && q[3] > 0;
export const placed = (q) => sized(q) && Number.isFinite(q[0]) && Number.isFinite(q[1]);
/** 0.100.0: a room's floor area from its parts that have a size (m², 2 decimals); null when none has one. */
export function partsArea(rects) {
  const rs = (rects || []).filter(sized);
  return rs.length ? Math.round(rs.reduce((t, q) => t + q[2] * q[3], 0) * 100) / 100 : null;
}

const num = (v, hu) => (v == null ? "–" : String(v).replace(".", hu ? "," : "."));
const fill = (s, ph) => String(s || "").replace(/\{(\w+)\}/g, (m, k) => (ph && ph[k] != null ? String(ph[k]) : m));

export class HomeSetup {
  constructor(panel, { id = null, host = null } = {}) {
    this.p = panel; this.id = id; this.host = host; this.step = 0; this.scan = null; this.err = null; this.result = null;
  }
  get hu() { return String(this.p._lang || "").startsWith("hu"); }
  get T() { return HOME_TXT[this.hu ? "hu" : "en"]; }

  async load() {
    try {
      const msg = { type: "hc_thermostat/home/scan" };
      if (this.id) msg.home_id = this.id;
      if (this.host) msg.host = this.host;
      const sc = await this.p._hass.callWS(msg);
      this.scan = sc; this.id = sc.id || this.id; this.host = sc.host || this.host;
      const plan = sc.plan || null;
      this.name = (plan && plan.name) || sc.name || "";
      this.states = {}; this.dev = {}; this.rooms = {};
      this.outdoor = plan ? plan.outdoor_area : sc.outdoor_suggest || (sc.areas.find((a) => a.outdoor && a.devices.some((d) => d.why === "outdoor")) || {}).area || null;
      for (const a of sc.areas) {
        this.states[a.area] = a.taken_by ? "out" : plan ? (plan.areas[a.area] || "out") : a.suggest;
        for (const d of a.devices) {
          const saved = plan ? plan.devices[d.id] : undefined;
          this.dev[d.id] = { on: plan ? saved !== undefined : d.on && !d.taken_by, role: saved || d.role };
        }
        const pr = plan && plan.rooms[a.area];
        // 0.100.0: "dims" – the size in parts (the floor area worked out); "area" – only a floor area (an older plan
        // without a drawing, or the sizes are not known)
        const rects = pr && Array.isArray(pr.rects) ? pr.rects.map((q) => q.slice()) : [];
        const mode = rects.length || !(pr && pr.area_m2 > 0) ? "dims" : "area";
        this.rooms[a.area] = pr ? { types: [...(pr.types || [])], area_m2: pr.area_m2 ?? null, height_m: pr.height_m ?? DEFAULT_HEIGHT, mode,
            rects: rects.length || mode === "area" ? rects : [[null, null, null, null]] }
          : { types: (sc.types_now || {})[a.area] ? [...sc.types_now[a.area]] : a.devices.some((d) => d.role === "trv" && d.on && d.why === "") ? ["radiator"] : [],
              area_m2: null, height_m: DEFAULT_HEIGHT, mode: "dims", rects: [[null, null, null, null]] };
        if (rects.length) this.rooms[a.area].area_m2 = partsArea(rects);  // the parts are the size
      }
      // a plan drawn before 0.100.0 has its rooms touching (no wall): it keeps 0 until the user sets one
      const drawn = plan && Object.values(plan.rooms || {}).some((r) => (r.rects || []).length);
      this.wall = plan && Number.isFinite(plan.wall_m) ? plan.wall_m : drawn ? 0 : DEFAULT_WALL;
      this.fp = { sel: null, part: 0, floor: null };
      // 0.101.0: the doors and windows
      this.ops = plan && Array.isArray(plan.openings) ? plan.openings.map((o) => ({ ...o })) : [];
      this.eq = { tool: null, sel: null, mk: null, msg: null };
      // 0.98.0: the picture (fetched when there is one) and its markers
      this.pic = null; this.ai = null; this.marks = plan && Array.isArray(plan.markers) ? plan.markers.map((m) => ({ ...m })) : null; this.picMode = "corners";
      if (plan && plan.image) {
        try {
          const im = await this.p._hass.callWS({ type: "hc_thermostat/home/image", ...(this.id ? { home_id: this.id } : { host: this.host }) });
          this.pic = { url: im.url, w: im.w, h: im.h, corners: im.corners, saved: true };
        } catch (e) { this.pic = null; }
      }
    } catch (e) { this.err = e.message || String(e); }
    this.p._render();
  }

  _areas(filter) { return (this.scan?.areas || []).filter(filter); }
  _inHome() { return this._areas((a) => !a.outdoor && ["heated", "unheated"].includes(this.states[a.area])); }
  _plan() {
    const areas = {}, devices = {}, rooms = {};
    for (const a of this.scan.areas) {
      const st = this.states[a.area];
      if (st === "heated" || st === "unheated") {
        areas[a.area] = st;
        for (const d of a.devices) if (this.dev[d.id]?.on) devices[d.id] = this.dev[d.id].role;
        const r = this.rooms[a.area];
        rooms[a.area] = { types: st === "unheated" ? r.types.filter((x) => x === "uncontrolled") : [...r.types] };
        const rr = r.mode === "dims" ? (r.rects || []).filter(placed) : [];
        if (rr.length) {  // 0.100.0: the parts are the floor plan and the floor area
          rooms[a.area].rects = rr.map((q) => q.map((v) => Math.round(v * 100) / 100));
          rooms[a.area].area_m2 = partsArea(rr);
        } else if (r.area_m2 > 0) rooms[a.area].area_m2 = r.area_m2;
        if (r.height_m > 0) rooms[a.area].height_m = r.height_m;
      }
    }
    if (this.outdoor && areas[this.outdoor] === undefined) areas[this.outdoor] = "out";
    const out = { name: (this.name || "").trim(), host: this.host || null, areas, outdoor_area: this.outdoor || null, devices, rooms };
    if (this._hasPlan()) {
      out.wall_m = Math.round(this.wall * 100) / 100;
      const ops = this._opsOut();
      if (ops.length) out.openings = ops;
    }
    if (this._hasPlan() && this.pic)  // 0.98.0: a new picture goes as data; a kept one only with its corners
      out.image = { corners: this.pic.corners, w: this.pic.w, h: this.pic.h, ...(this.pic.saved ? {} : { data: this.pic.url }) };
    if (this._hasPlan() && this.marks) {  // 0.102.0: the markers (heat sources, devices) belong to the plan, picture or not
      const r2 = (v) => Math.round(v * 100) / 100;
      out.markers = this.marks.filter((m) => m.on !== false).map((m) => ({ id: m.id, x: r2(m.x), y: r2(m.y), ...(m.entity ? { entity: m.entity } : {}), ...(m.w ? { w: r2(m.w) } : {}) }));
    }
    return out;
  }
  /** 0.100.0: is anything on the floor plan (a part with a size and a place)? */
  _hasPlan() { return this._inHome().some((a) => this.rooms[a.area].mode === "dims" && (this.rooms[a.area].rects || []).some(placed)); }
  /** 0.100.0: give a place to the parts that have a size but none yet: a part next to its room's placed ones, a new
   * room below what is placed on its floor. */
  _place() {
    const byFloor = {};
    for (const a of this._inHome()) {
      const r = this.rooms[a.area];
      if (r.mode !== "dims") continue;
      const done = r.rects.filter(placed), todo = r.rects.filter((q) => sized(q) && !placed(q));
      if (!todo.length) continue;
      if (done.length) {
        let x = Math.max(...done.map((q) => q[0] + q[2])); const y = done[done.length - 1][1];
        for (const q of todo) { q[0] = Math.round(x * 100) / 100; q[1] = y; x += q[2]; }
      } else (byFloor[a.floor || ""] = byFloor[a.floor || ""] || []).push({ key: a.area, rects: todo });
    }
    for (const [f, list] of Object.entries(byFloor)) {
      const fixed = this._inHome().filter((a) => (a.floor || "") === f).flatMap((a) => (this.rooms[a.area].rects || []).filter(placed));
      const lay = FPM.layoutParts(list, this.wall, fixed);
      for (const it of list) it.rects.forEach((q, i) => { q[0] = lay[it.key][i][0]; q[1] = lay[it.key][i][1]; });
    }
  }
  _missing() {
    if (this.step === 0 || this.step === 6) {
      if (!(this.name || "").trim()) return this.T.need.no_name;
      if (!Object.values(this.states).includes("heated")) return this.T.need.no_heated;
    }
    return "";
  }

  html() {
    const T = this.T, units = this.scan?.units || "metric";
    const head = `<div class="steps">${T.steps.map((n, i) => `<span class="${i === this.step ? "on" : i < this.step ? "done" : ""}">${i + 1}. ${esc(n)}</span>`).join("")}</div>
      <h1>${esc(this.host || this.id ? T.edit_title : T.new_title)} – ${esc(T.steps[this.step])}</h1>`;
    if (this.err) return `${head}<p class="err">${esc(this.err)}</p><div class="nav"><button class="btn ghost" id="hm_exit">${esc(T.exit)}</button></div>`;
    if (!this.scan) return `${head}<p class="hint">${esc(T.loading)}</p>`;
    if (this.result) {
      return `<div class="card"><h1>${esc(this.result.error ? T.failed + " " + this.result.error : T.saved)}</h1>
        ${this.result.error ? "" : `<p class="hint">${esc(T.sum_note)}</p>`}
        <div class="nav"><a class="btn ghost" href="/hc#home">HC info</a><button class="btn" id="hm_done">${esc(T.back_home)}</button></div></div>`;
    }
    let body = "";
    if (this.step === 0) body = this._htmlAreas(T);
    else if (this.step === 1) body = this._htmlDevices(T);
    else if (this.step === 2) body = this._htmlRooms(T, units);
    else if (this.step === 3) body = this._htmlFloor(T);
    else if (this.step === 4) body = this._htmlEquip(T);
    else if (this.step === 5) body = this._htmlPic(T);
    else body = this._htmlSummary(T, units);
    const last = this.step === 6;
    return `${head}${body}<p class="need">${esc(this._missing())}</p>
      <div class="nav"><button class="btn ghost" id="hm_back">${esc(this.step === 0 ? T.exit : T.back)}</button>
      <button class="btn" id="${last ? "hm_save" : "hm_next"}" ${this._missing() || this.busy ? "disabled" : ""}>${esc(last ? (this.busy ? T.saving : T.save) : T.next)}</button></div>`;
  }

  _seg(area, disabled) {
    const T = this.T;
    return `<div class="seg" role="radiogroup" aria-label="${esc(area.name)}">${["heated", "unheated", "out"].map((s) =>
      `<button class="${this.states[area.area] === s ? "on" : ""}" role="radio" aria-checked="${this.states[area.area] === s}" data-hst="${esc(area.area)}" data-v="${s}" ${disabled ? "disabled" : ""}>${esc(T.st[s])}</button>`).join("")}</div>`;
  }
  _htmlAreas(T) {
    const indoor = this._areas((a) => !a.outdoor), outdoor = this._areas((a) => a.outdoor);
    const floors = new Map();
    for (const a of indoor) { const k = a.floor || ""; if (!floors.has(k)) floors.set(k, []); floors.get(k).push(a); }
    const row = (a) => {
      const n = a.devices.filter((d) => d.why !== "outdoor").length;
      const sub = a.taken_by ? fill(T.taken, { x: a.taken_by }) : n ? fill(T.n_dev, { n }) : T.no_dev;
      return `<div class="hrow ${a.taken_by ? "dim" : ""}"><div><b>${esc(a.name)}</b><small class="muted">${esc(sub)}</small></div>${this._seg(a, !!a.taken_by)}</div>`;
    };
    const blocks = [...floors.entries()].map(([f, as]) => `${floors.size > 1 || f ? `<h3>${esc(f || T.floor_none)}</h3>` : ""}${as.map(row).join("")}`).join("");
    const od = outdoor.length ? `<div class="card"><h3>${esc(T.outdoor_h)}</h3><p class="muted small">${esc(T.outdoor_hint)}</p>
      ${outdoor.map((a) => {
        const th = a.devices.filter((d) => d.why === "outdoor" && d.role === "temperature");
        const shown = th.slice(0, 2).map((d) => `${d.name} ${num(d.state, this.hu)} ${d.unit ?? ""}`).join(" · ") + (th.length > 2 ? ` · +${th.length - 2}` : "");
        return `<label class="odrow"><input type="radio" name="hm_od" data-od="${esc(a.area)}" ${this.outdoor === a.area ? "checked" : ""}><span><b>${esc(a.name)}</b> <span class="muted small">${esc(T.outdoor_src)}</span><br><small class="muted">${esc(shown)}</small></span></label>`;
      }).join("")}
      <label class="odrow"><input type="radio" name="hm_od" data-od="" ${!this.outdoor ? "checked" : ""}><span class="muted">${esc(T.outdoor_none)}</span></label></div>` : "";
    return `<div class="card"><label class="chk">${esc(T.name)} <input id="hm_name" style="flex:1;min-width:180px" value="${esc(this.name)}"></label></div>
      <p class="hint">${esc(T.areas_hint)}</p><div class="card hareas">${blocks}</div>${od}`;
  }
  _whyText(d, T) {
    if (!d.why) return "";
    const v = d.state != null && d.state !== "" ? `${num(d.state, this.hu)}${d.unit ? " " + d.unit : ""}` : "";
    return fill(T.why[d.why] || d.why, { v, x: d.taken_by || "" });
  }
  _htmlDevices(T) {
    const as = this._inHome();
    return `<p class="hint">${esc(T.dev_hint)}</p>` + as.map((a) => `<div class="card"><div class="hrow"><h3>${esc(a.name)}</h3><span class="chip ${this.states[a.area]}">${esc(T.st[this.states[a.area]])}</span></div>
      ${a.devices.length ? (() => { const row = (d) => {
        const st = this.dev[d.id] || { on: false, role: d.role }, roles = ROLE_SETS[d.role];
        const val = d.state != null && d.state !== "" && d.state !== "unknown" ? `${num(d.state, this.hu)}${d.unit ? " " + d.unit : ""}` : "";
        return `<div class="drow"><label class="chk"><input type="checkbox" data-dev="${esc(d.id)}" ${st.on ? "checked" : ""} ${d.taken_by ? "disabled" : ""}>
          <span><b>${esc(d.name)}</b>${val ? ` <span class="muted">${esc(val)}</span>` : ""}<br><small class="muted">${esc(d.id)}</small></span></label>
          <div class="drole">${roles ? `<select data-role="${esc(d.id)}" aria-label="${esc(d.name)}">${roles.map((r) => `<option value="${r}" ${st.role === r ? "selected" : ""}>${esc(T.roles[r])}</option>`).join("")}</select>`
            : `<span class="muted small">${esc(T.roles[st.role] || st.role)}</span>`}
          ${d.why ? `<small class="${d.on || d.why === "used" ? "muted" : "why"}">${esc(this._whyText(d, T))}</small>` : ""}</div></div>`;
      };
        const quiet = (d) => d.why === "not_heating" && !(this.dev[d.id] || {}).on;
        const main = a.devices.filter((d) => !quiet(d)), rest = a.devices.filter(quiet);
        return main.map(row).join("") + (rest.length ? `<details class="more"><summary>${esc(fill(T.more, { n: rest.length }))}</summary>${rest.map(row).join("")}</details>` : "");
      })() : `<p class="muted small">${esc(T.dev_none)}</p>`}</div>`).join("");
  }
  _demand() {
    const sc = this.scan, st = {};
    for (const a of this._inHome()) st[a.area] = this.states[a.area];
    return demand(this.rooms, st, sc.loss_w_k, null, sc.design_outdoor, sc.outdoor_now);
  }
  _htmlRooms(T, units) {
    const u = units === "imperial", aU = u ? "ft²" : "m²", lU = u ? "ft" : "m", d = this._demand(), sc = this.scan;
    const cards = this._inHome().map((a) => {
      const r = this.rooms[a.area], heated = this.states[a.area] === "heated", dm = d.rooms[a.area];
      const types = (heated ? TYPES : ["uncontrolled"]).map((t) => `<label class="tchip ${r.types.includes(t) ? "on" : ""}"><input type="checkbox" data-ty="${esc(a.area)}" data-t="${t}" ${r.types.includes(t) ? "checked" : ""}> ${esc(T.types[t])}</label>`).join("");
      return `<div class="card"><div class="hrow"><h3>${esc(a.name)}</h3><span class="chip ${this.states[a.area]}">${esc(T.st[this.states[a.area]])}</span></div>
        <div class="tchips">${types}</div>${heated ? "" : `<small class="muted">${esc(T.unheated_note)}</small>`}
        <div class="dims"><label>${esc(T.height)} <span class="unit"><input type="number" min="0" step="0.05" inputmode="decimal" data-height="${esc(a.area)}" value="${toShown(r.height_m, "len", units) ?? ""}"> ${lU}</span></label>
        ${r.mode === "area" ? `<label>${esc(T.area)} <span class="unit"><input type="number" min="0" step="0.1" inputmode="decimal" data-area="${esc(a.area)}" value="${toShown(r.area_m2, "area", units) ?? ""}"> ${aU}</span></label>` : ""}</div>
        ${r.mode === "area" ? `<small class="muted">${esc(T.area_only_note)}</small><div><button type="button" class="lnk" data-mode="${esc(a.area)}" data-v="dims">${esc(T.to_dims)}</button></div>`
          : `<div class="parts">${r.rects.map((q, j) => `<div class="prow"><span class="muted small">${esc(fill(T.part, { n: j + 1 }))}</span>
              <label class="unit"><span class="sr">${esc(T.w)}</span><input type="number" min="0" step="0.05" inputmode="decimal" placeholder="${esc(T.w)}" aria-label="${esc(fill(T.part, { n: j + 1 }))} – ${esc(T.w)}" data-pw="${esc(a.area)}" data-j="${j}" value="${toShown(q[2], "len", units) ?? ""}"></label>
              <span aria-hidden="true">×</span>
              <label class="unit"><span class="sr">${esc(T.l)}</span><input type="number" min="0" step="0.05" inputmode="decimal" placeholder="${esc(T.l)}" aria-label="${esc(fill(T.part, { n: j + 1 }))} – ${esc(T.l)}" data-pd="${esc(a.area)}" data-j="${j}" value="${toShown(q[3], "len", units) ?? ""}"> ${lU}</label>
              ${r.rects.length > 1 ? `<button type="button" class="pdel" data-pdel="${esc(a.area)}" data-j="${j}" title="${esc(T.del_part)}" aria-label="${esc(T.del_part)} (${j + 1})"><svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg></button>` : ""}</div>`).join("")}
            <div class="pfoot">${r.rects.length < MAX_PARTS ? `<button type="button" class="btn ghost small" data-padd="${esc(a.area)}">${esc(T.add_part)}</button>` : ""}
              <b>${esc(partsArea(r.rects) ? fill(T.area_calc, { v: `${num(toShown(partsArea(r.rects), "area", units), this.hu)} ${aU}` }) : T.area_none)}</b></div>
            <button type="button" class="lnk" data-mode="${esc(a.area)}" data-v="area">${esc(T.no_dims)}</button></div>`}
        ${dm ? `<div class="dem"><span><b>${num(dm.w_k, this.hu)}</b> ${T.demand_w_k}</span><span><b>${num((dm.design_w / 1000).toFixed(2), this.hu)} kW</b> <small class="muted">${esc(fill(T.design, { o: sc.design_outdoor, i: INDOOR }))}</small></span>
          ${dm.now_w != null ? `<span><b>${num((dm.now_w / 1000).toFixed(2), this.hu)} kW</b> <small class="muted">${esc(fill(T.now, { o: num(sc.outdoor_now, this.hu) }))}</small></span>` : ""}</div>` : ""}</div>`;
    }).join("");
    const total = this._inHome().reduce((s, a) => s + (this.rooms[a.area].area_m2 || 0), 0);
    const lossTxt = sc.loss_w_k ? fill(sc.loss_source === "learned" ? T.loss_learned : T.loss_set, { v: num(sc.loss_w_k, this.hu) }) : T.loss_none;
    const names = d.missing.map((k) => (sc.areas.find((a) => a.area === k) || {}).name || k);
    return `<p class="hint">${esc(T.rooms_hint)}</p><p class="muted small">${esc(fill(T.units_note, { u: u ? T.imperial : T.metric }))}</p>
      <div class="hgrid">${cards}</div>
      <div class="card"><h3>${esc(T.demand_h)}</h3><p class="hint">${esc(lossTxt)}</p>
      ${sc.loss_w_k && Object.keys(d.rooms).length ? `<p><b>${num((d.design_w / 1000).toFixed(2), this.hu)} kW</b> <span class="muted">${esc(fill(T.design, { o: sc.design_outdoor, i: INDOOR }))}</span>${sc.outdoor_now != null ? ` · <b>${num((d.now_w / 1000).toFixed(2), this.hu)} kW</b> <span class="muted">${esc(fill(T.now, { o: num(sc.outdoor_now, this.hu) }))}</span>` : ""}</p>` : ""}
      ${names.length ? `<p class="muted small">${esc(fill(T.missing, { x: names.join(", ") }))}</p>` : ""}
      <p class="muted small">${esc(fill(T.total_area, { v: `${num(toShown(total, "area", units), this.hu)} ${aU}` }))}${sc.rating_area_m2 ? " " + esc(fill(T.rating_area, { v: `${num(toShown(sc.rating_area_m2, "area", units), this.hu)} ${aU}` })) : ""}</p></div>`;
  }
  _htmlSummary(T, units) {
    const p = this._plan(), sc = this.scan, nm = (k) => (sc.areas.find((a) => a.area === k) || {}).name || k;
    const list = (st) => Object.entries(p.areas).filter(([, v]) => v === st).map(([k]) => {
      const r = p.rooms[k] || {}, ty = (r.types || []).map((t) => T.types[t]).join(", ");
      const ar = r.area_m2 ? ` · ${num(toShown(r.area_m2, "area", units), this.hu)} ${units === "imperial" ? "ft²" : "m²"}` : "";
      return `<li>${esc(nm(k))}${ty ? ` <span class="muted">(${esc(ty)})</span>` : ""}${esc(ar)}</li>`;
    }).join("");
    const roleN = {};
    for (const r of Object.values(p.devices)) roleN[r] = (roleN[r] || 0) + 1;
    return `<div class="card"><h3>${esc(p.name)}</h3>
      <b>${esc(T.sum_heated)}</b><ul>${list("heated") || "<li>–</li>"}</ul>
      ${Object.values(p.areas).includes("unheated") ? `<b>${esc(T.sum_unheated)}</b><ul>${list("unheated")}</ul>` : ""}
      <b>${esc(T.sum_dev)}: ${Object.keys(p.devices).length}</b><p class="muted small">${esc(Object.entries(roleN).map(([r, n]) => `${T.roles[r]} ${n}`).join(" · "))}</p>
      <b>${esc(T.sum_out)}</b><p class="muted small">${esc(p.outdoor_area ? nm(p.outdoor_area) : T.outdoor_none)}</p>
      <b>${esc(T.pic.sum)}</b><p class="muted small">${esc(p.image ? fill(T.pic.sum_yes, { n: (p.markers || []).length }) : T.pic.sum_none)}</p>
      <b>${esc(T.eq.sum)}</b><p class="muted small">${esc(fill(T.eq.sum_n, { d: (p.openings || []).filter((o) => o.kind === "door").length, w: (p.openings || []).filter((o) => o.kind === "window").length }))}</p>
      <b>${esc(T.eq.heat_sum)}</b><p class="muted small">${esc(fill(T.eq.heat_n, { n: (p.markers || []).length }))}</p>
      <b>${esc(T.fp.sum)}</b><p class="muted small">${esc((() => { const n = Object.values(p.rooms).filter((r) => (r.rects || []).length).length; return n ? fill(T.fp.sum_n, { n }) : T.fp.sum_none; })())}</p>
      <p class="hint">${esc(T.sum_note)}</p></div>`;
  }

  bind(root) {
    const re = () => this.p._render(), on = (id, ev, fn) => root.getElementById(id)?.addEventListener(ev, fn);
    on("hm_exit", "click", () => this.p._closeHome());
    on("hm_done", "click", () => this.p._closeHome(true));
    on("hm_back", "click", () => { if (this.step === 0) this.p._closeHome(); else { this.step -= 1; re(); } });
    on("hm_next", "click", () => { this.step += 1; if (this.step >= 3) this._place(); if (this.step === 4) this._fitOps(); re(); });
    on("hm_save", "click", () => this.save());
    on("hm_name", "input", (e) => { this.name = e.target.value; const b = root.getElementById("hm_next"), n = root.querySelector(".need"); if (b) b.disabled = !!this._missing(); if (n) n.textContent = this._missing(); });
    root.querySelectorAll("[data-hst]").forEach((b) => b.addEventListener("click", () => { this.states[b.dataset.hst] = b.dataset.v; re(); }));
    root.querySelectorAll("[data-od]").forEach((b) => b.addEventListener("change", () => { this.outdoor = b.dataset.od || null; }));
    root.querySelectorAll("[data-dev]").forEach((b) => b.addEventListener("change", () => { this.dev[b.dataset.dev].on = b.checked; }));
    root.querySelectorAll("[data-role]").forEach((b) => b.addEventListener("change", () => { this.dev[b.dataset.role].role = b.value; }));
    root.querySelectorAll("[data-ty]").forEach((b) => b.addEventListener("change", () => {
      const r = this.rooms[b.dataset.ty], t = b.dataset.t;
      r.types = b.checked ? [...new Set([...r.types, t])] : r.types.filter((x) => x !== t); re();
    }));
    const units = this.scan?.units || "metric";
    root.querySelectorAll("[data-area]").forEach((b) => b.addEventListener("change", () => { this.rooms[b.dataset.area].area_m2 = fromShown(b.value, "area", units); re(); }));
    root.querySelectorAll("[data-height]").forEach((b) => b.addEventListener("change", () => { this.rooms[b.dataset.height].height_m = fromShown(b.value, "len", units); re(); }));
    // 0.100.0: the parts' sizes (a part keeps its place on the plan); the floor area follows them
    const size = (b, i) => {
      const r = this.rooms[b.dataset[i === 2 ? "pw" : "pd"]], q = r.rects[+b.dataset.j], v = fromShown(b.value, "len", units);
      q[i] = v == null ? null : Math.max(0.3, v);
      if (!sized(q)) { q[0] = null; q[1] = null; }
      r.area_m2 = partsArea(r.rects) ?? r.area_m2; re();
    };
    root.querySelectorAll("[data-pw]").forEach((b) => b.addEventListener("change", () => size(b, 2)));
    root.querySelectorAll("[data-pd]").forEach((b) => b.addEventListener("change", () => size(b, 3)));
    root.querySelectorAll("[data-padd]").forEach((b) => b.addEventListener("click", () => { const r = this.rooms[b.dataset.padd]; if (r.rects.length < MAX_PARTS) r.rects.push([null, null, null, null]); re(); }));
    root.querySelectorAll("[data-pdel]").forEach((b) => b.addEventListener("click", () => {
      const r = this.rooms[b.dataset.pdel]; r.rects.splice(+b.dataset.j, 1); r.area_m2 = partsArea(r.rects) ?? r.area_m2; re();
    }));
    root.querySelectorAll("[data-mode]").forEach((b) => b.addEventListener("click", () => {
      const r = this.rooms[b.dataset.mode]; r.mode = b.dataset.v;
      r.rects = r.mode === "area" ? [] : [[null, null, null, null]]; re();
    }));
    if (this.step === 3) this._mountFloor(root);
    if (this.step === 4) this._mountEquip(root);
    if (this.step === 5) this._mountPic(root);
  }

  // ---------- 0.98.0: step 5 – the house's picture: four corners, then the markers ----------
  _picRooms() {
    return this._fpRooms().filter((r) => r.rects.length).map((r) => ({ key: r.key, name: r.name, state: r.state, rects: r.rects, temp: null, wired: true }));
  }
  _catalog() {
    const P = this.T.pic, out = [];
    for (const a of this._inHome()) {
      const r = this.rooms[a.area];
      if (r.mode !== "dims" || !(r.rects || []).some(placed)) continue;  // 0.100.0: only a room on the plan
      if (r.types.includes("radiator")) out.push({ id: `rad:${a.area}:1`, area: a.area, ic: "R", title: `${P.radiator} – ${a.name}` });
      if (r.types.includes("uncontrolled")) out.push({ id: `stove:${a.area}`, area: a.area, ic: "C", title: `${P.stove} – ${a.name}` });
      // 0.102.0: the heat sources put down in the fixtures step (more radiators, a second stove)
      for (const m of this.marks || []) {
        const { kind, room } = FPM.itemKind(m.id);
        if (room === a.area && (kind === "rad" || kind === "stove") && !out.some((c) => c.id === m.id)) out.push({ id: m.id, area: a.area, ic: kind === "rad" ? "R" : "C", title: `${kind === "rad" ? P.radiator : P.stove} – ${a.name}` });
      }
      for (const d of a.devices) {
        const st = this.dev[d.id];
        if (!st?.on || !["trv", "switch", "window"].includes(st.role)) continue;
        out.push({ id: `dev:${d.id}`, area: a.area, ic: st.role === "trv" ? "T" : st.role === "switch" ? "K" : "A", title: `${d.name} – ${a.name}` });
      }
    }
    for (const m of this.marks || []) {  // boiler, AC units, heat pump: no room of their own
      const { kind } = FPM.itemKind(m.id), K = FPM.ITEM_KINDS[kind];
      if (K && kind !== "rad" && kind !== "stove") out.push({ id: m.id, area: null, ic: K.ic[this.hu ? "hu" : "en"], title: this.T.eq.items[kind] });
    }
    return out;
  }
  _defaultMarks() {
    // a first place for every marker: along the back of its room, spread out
    const cat = this._catalog(), byArea = {};
    for (const c of cat) (byArea[c.area] = byArea[c.area] || []).push(c);
    const out = [];
    for (const [area, cs] of Object.entries(byArea)) {
      if (!this.rooms[area]) continue;  // 0.102.0: one with no room is already placed
      const rs = this.rooms[area].rects.filter(placed), q = rs.reduce((a, b) => (b[2] * b[3] > a[2] * a[3] ? b : a));
      cs.forEach((c, i) => out.push({ id: c.id, x: q[0] + q[2] * (i + 1) / (cs.length + 1), y: q[1] + Math.min(0.5, q[3] / 3), on: true }));
    }
    return out;
  }
  _htmlPic(T) {
    const P = T.pic;
    if (!this._hasPlan()) return `<p class="hint">${esc(P.hint)}</p><div class="card"><p class="hint">${esc(P.need_plan)}</p></div>`;
    const file = `<label class="btn ${this.pic ? "ghost small" : ""}" style="cursor:pointer">${esc(this.pic ? P.replace : P.upload)}<input type="file" id="pic_file" accept="image/png,image/jpeg,image/webp" hidden></label>`;
    const can = !!this.scan?.ai_image;
    if (!this.pic) return `<p class="hint">${esc(P.hint)}</p><div class="card"><div class="fptb">${file}${can && !this.ai ? `<button class="btn" id="pic_ai">${esc(P.ai)}</button>` : ""}</div>${this.picErr ? `<p class="err">${esc(this.picErr)}</p>` : ""}${can ? "" : `<p class="muted small">${esc(P.tip)}</p>`}</div>${this._htmlAi(P)}`;
    if (this.ai) return `<p class="hint">${esc(P.hint)}</p>${this._htmlAi(P)}`;
    if (!this.marks) this.marks = this._defaultMarks();
    else for (const c of this._catalog()) if (!this.marks.some((m) => m.id === c.id)) this.marks.push({ ...this._defaultMarks().find((m) => m.id === c.id), on: false });
    const cm = this.picMode === "corners";
    const list = cm ? "" : `<div class="piclist">${this._catalog().map((c) => { const m = this.marks.find((x) => x.id === c.id); return `<label class="chk"><input type="checkbox" data-mkon="${esc(c.id)}" ${m && m.on !== false ? "checked" : ""}> <b>${esc(c.ic)}</b> ${esc(c.title)}</label>`; }).join("")}</div>`;
    return `<p class="hint">${esc(P.hint)}</p>
      <div class="fptb"><button class="btn ${cm ? "" : "ghost"} small" id="pic_c">${esc(P.t_corners)}</button><button class="btn ${cm ? "ghost" : ""} small" id="pic_m">${esc(P.t_marks)}</button>
        <span style="flex:1"></span>${file}${can ? `<button class="btn ghost small" id="pic_ai">${esc(P.ai_new)}</button>` : ""}<button class="btn ghost small" id="pic_rm">${esc(P.remove)}</button></div>
      <p class="muted small">${esc(cm ? P.corners : `${P.marks} ${P.legend}`)}</p>
      <div class="piccv" id="piccv"></div>${list}`;
  }
  // ---------- 0.99.0: the picture made by the AI Task from the plan (a button press, at most a few a day) ----------
  _htmlAi(P) {
    const a = this.ai;
    if (!a) return "";
    const left = this.scan?.ai_left ?? 0;
    const styles = P.ai_styles.map((t, i) => `<button class="btn ${i === a.style ? "" : "ghost"} small" data-aist="${i}" ${a.busy ? "disabled" : ""}>${esc(t)}</button>`).join("");
    const res = a.res ? `<div class="aires"><figure><img src="${a.ref.png}" alt=""><figcaption>${esc(P.ai_ref)}</figcaption></figure><figure><img src="${a.res.url}" alt=""><figcaption>${esc(P.ai_got)}</figcaption></figure></div>
        <p class="muted small">${esc(P.ai_check)}</p>` : "";
    const go = a.res
      ? `<button class="btn" id="ai_take" ${a.busy ? "disabled" : ""}>${esc(P.ai_take)}</button><button class="btn ghost" id="ai_go" ${a.busy || left <= 0 ? "disabled" : ""}>${esc(P.ai_again)}</button>`
      : `<button class="btn" id="ai_go" ${a.busy || left <= 0 ? "disabled" : ""}>${esc(P.ai)}</button>`;
    return `<div class="card aicard"><b>${esc(fill(P.ai_title, { e: this.scan?.ai_entity_name || "Gemini" }))}</b>
      <div class="muted small">${esc(P.ai_style)}</div><div class="fptb">${styles}</div>
      <label class="muted small" for="ai_note">${esc(P.ai_note)}</label>
      <textarea id="ai_note" rows="2" maxlength="300" placeholder="${esc(P.ai_note_ph)}" ${a.busy ? "disabled" : ""}>${esc(a.note || "")}</textarea>
      ${a.floor ? `<p class="muted small">${esc(fill(P.ai_floor, { f: a.floor }))}</p>` : ""}
      <p class="muted small">${esc(P.ai_send)}</p>
      <p class="muted small">${esc(left > 0 ? fill(P.ai_cost, { n: left }) : fill(P.ai_none_left, { n: 5 }))}</p>
      ${a.busy ? `<p class="aibusy"><span class="aispin"></span>${esc(P.ai_busy)}</p>` : ""}
      ${a.err ? `<p class="err">${esc(a.err)}</p>` : ""}
      ${res}
      <div class="fptb">${go}<button class="btn ghost" id="ai_cancel" ${a.busy ? "disabled" : ""}>${esc(P.ai_cancel)}</button></div></div>`;
  }
  /** The drawing for the AI: the largest floor's dollhouse as a PNG, with the plan box's corners on it (0–1). */
  async _aiRef() {
    const all = this._fpRooms().filter((r) => r.rects.length), byFloor = {};
    for (const r of all) byFloor[r.floor] = (byFloor[r.floor] || 0) + FPM.roomArea(r);
    const floors = Object.keys(byFloor), floor = floors.sort((x, y) => byFloor[y] - byFloor[x])[0];
    const rooms = all.filter((r) => r.floor === floor);
    const ref = FPM.renderRef(rooms, FPM.planBox(this._picRooms()), this._opsOut(), this.wall);
    const W = 1536, H = Math.round(W * ref.h / ref.w);
    const img = new Image();
    await new Promise((ok, bad) => { img.onload = ok; img.onerror = bad; img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(ref.svg.replace("<svg ", `<svg width="${W}" height="${H}" `)); });
    const cv = document.createElement("canvas"); cv.width = W; cv.height = H;
    const g = cv.getContext("2d"); g.fillStyle = "#ffffff"; g.fillRect(0, 0, W, H); g.drawImage(img, 0, 0, W, H);
    return { png: cv.toDataURL("image/png"), corners: ref.corners, rooms, floor: floors.length > 1 ? (floor || this.T.fp.nofloor) : null };
  }
  async _aiGo() {
    const a = this.ai, P = this.T.pic;
    a.busy = true; a.err = null; this.p._render();
    try {
      if (!a.ref) { a.ref = await this._aiRef(); a.floor = a.ref.floor; }
      const msg = { type: "hc_thermostat/home/ai_image", ...(this.host ? { host: this.host } : this.id ? { home_id: this.id } : {}),
        rooms: a.ref.rooms.map((r) => ({ key: r.key, state: r.state, types: [...(this.rooms[r.key]?.types || [])], rects: r.rects.map((q) => q.map((v) => Math.round(v * 100) / 100)) })),
        openings: this._opsOut().filter((o) => a.ref.rooms.some((r) => r.key === o.room)),
        style: a.style, note: (a.note || "").trim(), ref: a.ref.png };
      const r = await this.p._hass.callWS(msg);
      a.res = { url: r.url };
      if (this.scan) this.scan.ai_left = r.left;
    } catch (e) {
      const code = e && e.code;
      a.err = code === "limited" ? P.ai_limited : code === "not_supported" ? P.ai_unsup : fill(P.ai_fail, { e: (e && (e.message || e.code)) || String(e) });
      if (code === "limited" && this.scan) this.scan.ai_left = 0;
    }
    a.busy = false; this.p._render();
  }
  /** A picture into the saved form: at most 2000 px wide, WebP (JPEG where the browser has no WebP). */
  _toPic(src, corners, done, fail) {
    const img = new Image();
    img.onload = () => {
      const k = Math.min(1, 2000 / img.naturalWidth), w = Math.round(img.naturalWidth * k), h = Math.round(img.naturalHeight * k);
      const cv = document.createElement("canvas"); cv.width = w; cv.height = h;
      cv.getContext("2d").drawImage(img, 0, 0, w, h);
      let url = cv.toDataURL("image/webp", 0.85);
      if (!url.startsWith("data:image/webp")) url = cv.toDataURL("image/jpeg", 0.85);
      this.pic = { url, w, h, corners: corners.map((c) => c.map((v) => Math.round(Math.max(-0.5, Math.min(1.5, v)) * 10000) / 10000)), saved: false };
      this.picMode = "corners"; this.picErr = null; done();
    };
    img.onerror = fail;
    img.src = src;
  }
  _mountPic(root) {
    const re = () => this.p._render(), P = this.T.pic;
    root.getElementById("pic_file")?.addEventListener("change", (e) => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      const rd = new FileReader();
      rd.onload = () => { this.ai = null; this._toPic(rd.result, [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]], re, () => { this.picErr = P.bad; re(); }); };
      rd.readAsDataURL(f);
    });
    root.getElementById("pic_rm")?.addEventListener("click", () => { this.pic = null; re(); });
    root.getElementById("pic_ai")?.addEventListener("click", () => { this.ai = { style: 0, note: "", busy: false, res: null, ref: null, err: null }; re(); });
    root.getElementById("ai_cancel")?.addEventListener("click", () => { this.ai = null; re(); });
    root.getElementById("ai_note")?.addEventListener("input", (e) => { if (this.ai) this.ai.note = e.target.value; });
    root.querySelectorAll("[data-aist]").forEach((b) => b.addEventListener("click", () => { if (this.ai) { this.ai.style = +b.dataset.aist; re(); } }));
    root.getElementById("ai_go")?.addEventListener("click", () => this._aiGo());
    root.getElementById("ai_take")?.addEventListener("click", () => {
      const a = this.ai;
      if (!a?.res) return;
      this._toPic(a.res.url, a.ref.corners, () => { this.ai = null; re(); }, () => { a.err = P.bad; re(); });
    });
    root.getElementById("pic_c")?.addEventListener("click", () => { this.picMode = "corners"; re(); });
    root.getElementById("pic_m")?.addEventListener("click", () => { this.picMode = "marks"; re(); });
    root.querySelectorAll("[data-mkon]").forEach((b) => b.addEventListener("change", () => { const m = this.marks.find((x) => x.id === b.dataset.mkon); if (m) { m.on = b.checked; draw(); } }));
    const cv = root.getElementById("piccv");
    if (!cv || !this.pic) return;
    const cat = Object.fromEntries(this._catalog().map((c) => [c.id, c]));
    const rooms = this._picRooms(), box = FPM.planBox(rooms);
    let H = null, drag = null;
    const draw = () => {
      const cm = this.picMode === "corners";
      const marks = cm ? [] : (this.marks || []).filter((m) => m.on !== false && cat[m.id]).map((m) => ({ ...m, ic: cat[m.id].ic, title: cat[m.id].title, col: "#37474f" }));
      cv.innerHTML = FPM.renderPicture(rooms, this.pic, { lang: this.hu ? "hu" : "en", markers: marks,
        layers: { temps: false, marks: !cm, outline: cm, handles: cm } });
      H = FPM.homography(this.pic.corners.map(([u, v]) => [u * this.pic.w, v * this.pic.h]), box.W, box.D);
    };
    const pt = (e) => { const svg = cv.querySelector("svg"), p = svg.createSVGPoint(); p.x = e.clientX; p.y = e.clientY; return p.matrixTransform(svg.getScreenCTM().inverse()); };
    cv.addEventListener("pointerdown", (e) => {
      const h = e.target.closest("[data-corner]"), m = e.target.closest("[data-mk]");
      if (!h && !m) return;
      e.preventDefault();
      drag = h ? { c: +h.dataset.corner } : { m: this.marks.find((x) => x.id === m.dataset.mk) };
      cv.setPointerCapture?.(e.pointerId);
    });
    cv.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const p = pt(e);
      if (drag.c != null) this.pic.corners[drag.c] = [Math.round(p.x / this.pic.w * 10000) / 10000, Math.round(p.y / this.pic.h * 10000) / 10000];
      else if (drag.m && H) { const [x, y] = FPM.unproject(H, p.x, p.y); drag.m.x = Math.max(0, Math.min(box.W, x)); drag.m.y = Math.max(0, Math.min(box.D, y)); }
      draw();
    });
    const end = () => { drag = null; };
    cv.addEventListener("pointerup", end); cv.addEventListener("pointercancel", end);
    draw();
  }

  // ---------- 0.97.0: step 4 – the floor plan editor (rectangles in metres, per Home Assistant floor) ----------
  _fpRooms() {
    // rects: the parts on the plan (the same arrays as in this.rooms, so a drag changes them there)
    return this._inHome().map((a) => { const r = this.rooms[a.area]; return { key: a.area, name: a.name, floor: a.floor || "", state: this.states[a.area],
      m2: r.area_m2, h: r.height_m, mode: r.mode, rects: r.mode === "dims" ? (r.rects || []).filter(placed) : [] }; });
  }
  _fpFloors() { return [...new Set(this._fpRooms().map((r) => r.floor))]; }
  _htmlFloor(T) {
    const F = T.fp, imp = (this.scan?.units || "metric") === "imperial";
    if (!this._hasPlan()) return `<p class="hint">${esc(F.hint)}</p><div class="card"><p class="hint">${esc(F.need_dims)}</p></div>`;
    const floors = this._fpFloors();
    if (this.fp.floor == null || !floors.includes(this.fp.floor)) this.fp.floor = floors[0];
    const tabs = floors.length > 1 ? floors.map((f) => `<button class="btn ${f === this.fp.floor ? "" : "ghost"} small" data-fpfloor="${esc(f)}">${esc(f || F.nofloor)}</button>`).join("") : "";
    const wv = imp ? Math.round(this.wall / 0.0254 * 10) / 10 : Math.round(this.wall * 100);
    return `<p class="hint">${esc(F.hint)}</p>
      <div class="fptb">${tabs}<label class="fpwall">${esc(F.wall)} <input type="number" id="fp_wall" min="0" max="${imp ? 24 : 60}" step="1" inputmode="numeric" value="${wv}"> ${imp ? "in" : esc(F.wall_unit)}</label>
        <span style="flex:1"></span><button class="btn ghost small" id="fp_auto">${esc(F.auto)}</button></div>
      <div class="fped"><div class="fprl" id="fprl"></div><div class="fpmain"><div class="fpcv" id="fpcv"></div><div class="fpinsp" id="fpinsp"></div></div></div>`;
  }
  _fpStatus(r) {
    const F = this.T.fp, n = (v) => num(Math.round(v * 100) / 100, this.hu);
    if (r.rects.length) return { c: "ok", t: fill(F.drawn, { a: n(FPM.roomArea(r)) }) };
    return r.m2 > 0 ? { c: "n", t: fill(F.area_only, { a: n(r.m2) }) } : { c: "n", t: F.no_size };
  }
  _mountFloor(root) {
    const F = this.T.fp, re = () => this.p._render(), imp = (this.scan?.units || "metric") === "imperial";
    const syncArea = (key) => { const r = this.rooms[key]; r.area_m2 = partsArea(r.rects) ?? r.area_m2; };
    root.getElementById("fp_wall")?.addEventListener("change", (e) => {
      const v = parseFloat(e.target.value);
      if (Number.isFinite(v) && v >= 0) this.wall = Math.min(0.6, Math.round((imp ? v * 0.0254 : v / 100) * 100) / 100);
      re();
    });
    root.getElementById("fp_auto")?.addEventListener("click", () => {
      if (!confirm(F.auto_ask)) return;
      for (const r of here()) for (const q of this.rooms[r.key].rects || []) { q[0] = null; q[1] = null; }
      this._place(); draw();
    });
    root.querySelectorAll("[data-fpfloor]").forEach((b) => b.addEventListener("click", () => { this.fp.floor = b.dataset.fpfloor; this.fp.sel = null; re(); }));
    const cv = root.getElementById("fpcv"), rl = root.getElementById("fprl"), insp = root.getElementById("fpinsp");
    if (!cv) return;
    const S = 52, O = 26, SNAP = 0.05, snap = (v) => Math.round(v / SNAP) * SNAP, r2 = (v) => Math.round(v * 100) / 100;
    const here = () => this._fpRooms().filter((r) => r.floor === this.fp.floor);
    if (!this.fp.sel || !here().some((r) => r.key === this.fp.sel)) this.fp.sel = (here().find((r) => r.rects.length) || here()[0] || {}).key || null;
    let drag = null;
    const draw = () => {
      const rooms = here();
      let mx = 10, my = 6;
      for (const r of rooms) for (const q of r.rects) { mx = Math.max(mx, q[0] + q[2]); my = Math.max(my, q[1] + q[3]); }
      mx += 1; my += 1;
      const W = O * 2 + mx * S, H = O * 2 + my * S, g = [];
      for (let x = 0; x <= mx + 1e-6; x += 0.5) g.push(`<line x1="${O + x * S}" y1="${O}" x2="${O + x * S}" y2="${O + my * S}" class="${Math.abs(x % 1) < 1e-6 ? "g1" : "g2"}"/>`);
      for (let y = 0; y <= my + 1e-6; y += 0.5) g.push(`<line x1="${O}" y1="${O + y * S}" x2="${O + mx * S}" y2="${O + y * S}" class="${Math.abs(y % 1) < 1e-6 ? "g1" : "g2"}"/>`);
      const rs = [], ls = [];
      for (const r of rooms) {
        const on = r.key === this.fp.sel;
        r.rects.forEach((q, j) => {
          const cur = on && j === this.fp.part;
          rs.push(`<rect x="${O + q[0] * S}" y="${O + q[1] * S}" width="${q[2] * S}" height="${q[3] * S}" class="rm ${r.state === "unheated" ? "un" : ""} ${on ? "on" : ""} ${cur ? "cur" : ""}" data-r="${esc(r.key)}" data-j="${j}" tabindex="0" role="button" aria-label="${esc(r.name)} ${j + 1}"/>`);
          if (cur) rs.push(`<rect x="${O + (q[0] + q[2]) * S - 8}" y="${O + (q[1] + q[3]) * S - 8}" width="16" height="16" rx="3" class="hd" data-r="${esc(r.key)}" data-j="${j}" data-size="1"/>`);
        });
        if (r.rects.length) {
          const q0 = r.rects.reduce((a, q) => (q[2] * q[3] > a[2] * a[3] ? q : a)), cx = O + (q0[0] + q0[2] / 2) * S, cy = O + (q0[1] + q0[3] / 2) * S, sm = q0[2] < 1.6;
          ls.push(`<text x="${cx}" y="${cy - 2}" class="ln ${sm ? "sm" : ""}">${esc(r.name)}</text><text x="${cx}" y="${cy + 15}" class="la">${esc(num(r2(FPM.roomArea(r)), this.hu))} m²</text>`);
        }
      }
      cv.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="fpsvg"><text x="${O}" y="${O - 9}" class="gl">${esc(F.grid)}</text>${g.join("")}${rs.join("")}${ls.join("")}</svg>`;
      rl.innerHTML = rooms.map((r) => { const st = this._fpStatus(r); return `<button type="button" class="${r.key === this.fp.sel ? "sel" : ""}" data-pick="${esc(r.key)}"><b>${esc(r.name)}</b><small class="${st.c}">${esc(st.t)}</small></button>`; }).join("");
      rl.querySelectorAll("[data-pick]").forEach((b) => b.addEventListener("click", () => { this.fp.sel = b.dataset.pick; this.fp.part = 0; draw(); }));
      inspector();
    };
    const inspector = () => {
      const r = here().find((x) => x.key === this.fp.sel);
      if (!r) { insp.innerHTML = ""; return; }
      const st = this._fpStatus(r);
      if (!r.rects.length) {  // on no part of the plan: only a floor area, or no size yet
        insp.innerHTML = `<div class="msg"><b>${esc(r.name)}</b> <span class="muted">${esc(st.t)}</span></div><div class="btns"><button class="btn ghost small" id="fp_guess">${esc(F.guess)}</button></div>`;
        insp.querySelector("#fp_guess").addEventListener("click", () => {
          const side = Math.max(0.6, snap(Math.sqrt(r.m2 > 0 ? r.m2 : 9))), room = this.rooms[r.key];
          room.mode = "dims"; room.rects = [[null, null, side, side]]; this._place(); syncArea(r.key); this.fp.part = 0; draw();
        });
        return;
      }
      if (this.fp.part >= r.rects.length) this.fp.part = 0;
      const q = r.rects[this.fp.part], all = this.rooms[r.key].rects;
      const fields = [["x", 0, F.x], ["y", 1, F.y], ["w", 2, F.w], ["d", 3, F.d]].map(([k, i, l]) => `<label>${esc(l)}<input type="number" step="0.05" id="fpi_${k}" data-i="${i}" value="${q[i].toFixed(2)}"></label>`).join("");
      insp.innerHTML = `${fields}<div class="msg"><b>${esc(r.name)}</b>${r.rects.length > 1 ? ` · ${esc(fill(F.part_of, { n: this.fp.part + 1, k: r.rects.length }))}` : ""} <span class="ok">${esc(st.t)}</span></div>
        <div class="btns">${all.length < MAX_PARTS ? `<button class="btn ghost small" id="fp_add">${esc(F.add)}</button>` : ""}${r.rects.length > 1 ? `<button class="btn ghost small" id="fp_del">${esc(F.del)}</button>` : ""}</div>`;
      insp.querySelectorAll("[data-i]").forEach((inp) => inp.addEventListener("change", () => {
        const v = parseFloat(inp.value), i = +inp.dataset.i;
        if (Number.isFinite(v) && (i < 2 ? v >= 0 : v >= 0.3)) { q[i] = r2(snap(v)); if (i >= 2) syncArea(r.key); draw(); }
      }));
      insp.querySelector("#fp_add")?.addEventListener("click", () => {
        all.push([r2(q[0] + q[2]), q[1], 1, 1]); syncArea(r.key); this.fp.part = r.rects.length; draw();
      });
      insp.querySelector("#fp_del")?.addEventListener("click", () => { all.splice(all.indexOf(q), 1); syncArea(r.key); this.fp.part = 0; draw(); });
    };
    const pt = (e) => { const svg = cv.querySelector("svg"), p = svg.createSVGPoint(); p.x = e.clientX; p.y = e.clientY; const c = p.matrixTransform(svg.getScreenCTM().inverse()); return { x: (c.x - O) / S, y: (c.y - O) / S }; };
    // what an edge may snap to: every other part on the floor; a part of the same room across no wall
    const others = (key, group) => here().flatMap((r) => r.rects.filter((q) => !group.includes(q)).map((q) => ({ q, same: r.key === key })));
    const move = (group, q0s, dx, dy) => {
      const minX = Math.min(...q0s.map((q) => q[0])), minY = Math.min(...q0s.map((q) => q[1]));
      dx = Math.max(-minX, dx); dy = Math.max(-minY, dy);
      group.forEach((q, i) => { q[0] = r2(q0s[i][0] + dx); q[1] = r2(q0s[i][1] + dy); });
    };
    cv.addEventListener("pointerdown", (e) => {
      const t = e.target.closest("[data-r]"); if (!t) return;
      e.preventDefault();
      const r = here().find((x) => x.key === t.dataset.r), j = +t.dataset.j, size = !!t.dataset.size;
      // a drag moves the part with the parts of its room it fits together with; the corner handle sizes one part
      const group = size ? [r.rects[j]] : FPM.joined(r.rects, j).map((i) => r.rects[i]);
      this.fp.sel = r.key; this.fp.part = j;
      // 0.101.0: when the whole room moves, its doors and windows go with it
      const ops = !size && group.length === r.rects.length ? (this.ops || []).filter((o) => o.room === r.key).map((o) => ({ o, x: o.x, y: o.y })) : [];
      drag = { r, q: r.rects[j], size, p: pt(e), q0: r.rects[j].slice(), group, q0s: group.map((q) => q.slice()), list: others(r.key, group), ops };
      cv.setPointerCapture?.(e.pointerId);
      draw();
    });
    cv.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const p = pt(e), q = drag.q, dx = p.x - drag.p.x, dy = p.y - drag.p.y, L = drag.list, w = this.wall;
      if (!drag.size) {
        const nx = snap(drag.q0[0] + dx), ny = snap(drag.q0[1] + dy);
        const a = FPM.snapEdge(nx, L, "x", "lo", w), b = FPM.snapEdge(nx + q[2], L, "x", "hi", w) - q[2];
        const c = FPM.snapEdge(ny, L, "y", "lo", w), d = FPM.snapEdge(ny + q[3], L, "y", "hi", w) - q[3];
        const fx = Math.abs(a - nx) <= Math.abs(b - nx) ? a : b, fy = Math.abs(c - ny) <= Math.abs(d - ny) ? c : d;
        move(drag.group, drag.q0s, fx - drag.q0[0], fy - drag.q0[1]);
        const ddx = drag.q[0] - drag.q0[0], ddy = drag.q[1] - drag.q0[1];
        for (const it of drag.ops) { it.o.x = r2(it.x + ddx); it.o.y = r2(it.y + ddy); }
      } else {
        q[2] = r2(Math.max(0.3, FPM.snapEdge(snap(drag.q0[0] + drag.q0[2] + dx), L, "x", "hi", w) - q[0]));
        q[3] = r2(Math.max(0.3, FPM.snapEdge(snap(drag.q0[1] + drag.q0[3] + dy), L, "y", "hi", w) - q[1]));
        syncArea(drag.r.key);
      }
      draw();
    });
    const end = () => { drag = null; };
    cv.addEventListener("pointerup", end); cv.addEventListener("pointercancel", end);
    cv.addEventListener("keydown", (e) => {
      const t = e.target.closest("[data-r]"), d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (!t || !d || t.dataset.size) return;
      e.preventDefault();
      const r = here().find((x) => x.key === t.dataset.r), j = +t.dataset.j, group = FPM.joined(r.rects, j).map((i) => r.rects[i]);
      move(group, group.map((q) => q.slice()), d[0] * SNAP, d[1] * SNAP); this.fp.sel = r.key; this.fp.part = j; draw();
      cv.querySelector(`[data-r="${CSS.escape(r.key)}"][data-j="${j}"]:not([data-size])`)?.focus();
    });
    draw();
  }

  // ---------- 0.101.0: step 5 – fixtures: the doors and windows on the walls ----------
  /** The openings as saved: of a room on the plan, on a wall, with the room on the other side found from the plan. */
  _opsOut() {
    const rooms = this._fpRooms().filter((r) => r.rects.length), keys = new Set(rooms.map((r) => r.key)), r2 = (v) => Math.round(v * 100) / 100;
    return (this.ops || []).filter((o) => keys.has(o.room)).map((o) => {
      const fl = rooms.find((r) => r.key === o.room).floor, same = rooms.filter((r) => r.floor === fl);
      const out = { kind: o.kind, room: o.room, to: FPM.otherSide(o, same, this.wall), ori: o.ori, dir: o.dir, x: r2(o.x), y: r2(o.y), w: r2(o.w), h: r2(o.h) };
      if (o.kind === "window") out.sill = r2(o.sill ?? FPM.OPENING_DEF.window.sill);
      return out;
    });
  }
  /** Put every opening back on a wall of its own room (the plan may have changed since); one that has no room on the
   * plan any more is dropped. */
  _fitOps() {
    const rooms = this._fpRooms().filter((r) => r.rects.length);
    this.ops = (this.ops || []).filter((o) => {
      const r = rooms.find((x) => x.key === o.room);
      if (!r) return false;
      const at = FPM.snapOpening(o.x, o.y, FPM.wallSegs([r]), o.w, 1.5);
      if (!at) return false;
      Object.assign(o, at);
      return true;
    });
  }
  /** 0.102.0: a heat source marker's letter and name for the setup (devices: from the catalog). */
  _mkInfo(m) {
    const E = this.T.eq, { kind, room } = FPM.itemKind(m.id), K = FPM.ITEM_KINDS[kind], nm = (k) => (this.scan.areas.find((a) => a.area === k) || {}).name || k;
    if (K) {
      const where = room || FPM.roomAt(this._fpRooms().filter((r) => r.rects.length), m.x, m.y);
      return { ic: K.ic[this.hu ? "hu" : "en"], title: `${E.items[kind]}${where ? ` – ${nm(where)}` : ""}`, col: "#8a4b2a", kind };
    }
    const c = this._catalog().find((x) => x.id === m.id);
    return { ic: c ? c.ic : "?", title: c ? c.title : m.id, col: "#37474f", kind };
  }
  _htmlEquip(T) {
    const E = T.eq;
    if (!this._hasPlan()) return `<p class="hint">${esc(E.hint)}</p><div class="card"><p class="hint">${esc(E.need)}</p></div>`;
    const floors = this._fpFloors().filter((f) => this._fpRooms().some((r) => r.floor === f && r.rects.length));
    if (this.fp.floor == null || !floors.includes(this.fp.floor)) this.fp.floor = floors[0];
    const tabs = floors.length > 1 ? floors.map((f) => `<button class="btn ${f === this.fp.floor ? "" : "ghost"} small" data-eqfloor="${esc(f)}">${esc(f || T.fp.nofloor)}</button>`).join("") : "";
    const tb = (k, label, sw) => `<button class="btn ${this.eq.tool === k ? "" : "ghost"} small eqtool" data-tool="${k}" aria-pressed="${this.eq.tool === k}">${sw}${esc(label)}</button>`;
    const L = this.hu ? "hu" : "en";
    const open = ["door", "window"].map((k) => tb(k, E.tools[k], `<span class="eqsw ${k}"></span>`)).join("");
    const heat = Object.keys(FPM.ITEM_KINDS).map((k) => tb(k, E.items[k], `<span class="eqic">${esc(FPM.ITEM_KINDS[k].ic[L])}</span>`)).join("");
    const t = this.eq.tool, msg = this.eq.msg || (!t ? E.pick : E.tools[t] ? fill(E.armed, { t: E.kind[t] }) : fill(FPM.ITEM_KINDS[t].out ? E.armed_out : E.armed_in, { t: E.items[t].toLowerCase() }));
    return `<p class="hint">${esc(E.hint)}</p>
      <div class="eqbar"><span class="muted small">${esc(E.g_open)}</span>${open}<span class="muted small">${esc(E.g_heat)}</span>${heat}<span style="flex:1"></span>${tabs}</div>
      <p class="muted small" id="eqmsg">${esc(msg)}</p>
      <div class="fped"><div class="fprl" id="eqrl"></div><div class="fpmain"><div class="fpcv ${t ? "arm" : ""}" id="eqcv"></div><div class="fpinsp" id="eqinsp"></div></div></div>`;
  }
  _mountEquip(root) {
    const T = this.T, E = T.eq, re = () => this.p._render(), r2 = (v) => Math.round(v * 100) / 100;
    if (!this.marks) this.marks = [];
    root.querySelectorAll("[data-tool]").forEach((b) => b.addEventListener("click", () => { this.eq.tool = this.eq.tool === b.dataset.tool ? null : b.dataset.tool; this.eq.msg = null; re(); }));
    root.querySelectorAll("[data-eqfloor]").forEach((b) => b.addEventListener("click", () => { this.fp.floor = b.dataset.eqfloor; this.eq.sel = null; this.eq.mk = null; re(); }));
    const cv = root.getElementById("eqcv"), rl = root.getElementById("eqrl"), insp = root.getElementById("eqinsp");
    if (!cv) return;
    const S = 52, O = 26, M = 2.5, X = (v) => O + (v + M) * S;  // M: a strip round the house for the outdoor units
    const here = () => this._fpRooms().filter((r) => r.floor === this.fp.floor && r.rects.length);
    const lowest = () => this.fp.floor === this._fpFloors().filter((f) => this._fpRooms().some((r) => r.floor === f && r.rects.length))[0];
    const name = (k) => (this.scan.areas.find((a) => a.area === k) || {}).name || k;
    const mine = () => { const keys = new Set(here().map((r) => r.key)); return this.ops.filter((o) => keys.has(o.room)); };
    // the markers of this floor: of a room on it, or – with no room – on the lowest floor
    const marks = () => { const hs = here(), keys = new Set(hs.map((r) => r.key)); return this.marks.filter((m) => m.on !== false && (() => {
      const k = FPM.itemKind(m.id).room || (m.id.startsWith("dev:") ? (this._catalog().find((c) => c.id === m.id) || {}).area : null) || FPM.roomAt(hs, m.x, m.y);
      return k ? keys.has(k) : lowest(); })()); };
    const where = (o) => { const to = FPM.otherSide(o, here(), this.wall); return to ? fill(E.between, { a: name(o.room), b: name(to) }) : fill(E.outside, { a: name(o.room) }); };
    const nextN = (pre) => 1 + Math.max(0, ...this.marks.filter((m) => m.id.startsWith(pre)).map((m) => +(m.id.slice(pre.length).split(":")[0]) || 1));
    const wallAt = (key, x, y) => {  // a point just inside the nearest wall of the room
      const r = here().find((q) => q.key === key), at = r && FPM.snapOpening(x, y, FPM.wallSegs([r]), 0.3, 3);
      if (!at) return { x, y };
      return at.ori === "h" ? { x: at.x, y: r2(at.y + at.dir * 0.15) } : { x: r2(at.x + at.dir * 0.15), y: at.y };
    };
    let drag = null;
    const draw = () => {
      const rooms = here(), ops = mine(), mks = marks();
      let mx = 10, my = 6;
      for (const r of rooms) for (const q of r.rects) { mx = Math.max(mx, q[0] + q[2]); my = Math.max(my, q[1] + q[3]); }
      mx += M; my += M;
      const rs = [], ls = [], os = [], is = [];
      for (const r of rooms) {
        for (const q of r.rects) rs.push(`<rect x="${X(q[0])}" y="${X(q[1])}" width="${q[2] * S}" height="${q[3] * S}" class="rm ${r.state === "unheated" ? "un" : ""}"/>`);
        const q0 = r.rects.reduce((a, q) => (q[2] * q[3] > a[2] * a[3] ? q : a));
        ls.push(`<text x="${X(q0[0] + q0[2] / 2)}" y="${X(q0[1] + q0[3] / 2) + 5}" class="ln ${q0[2] < 1.6 ? "sm" : ""}">${esc(r.name)}</text>`);
      }
      ops.forEach((o) => {
        const i = this.ops.indexOf(o), m = o.ori === "h" ? o.x : o.y, c = o.ori === "h" ? o.y : o.x;
        const [x1, y1, x2, y2] = o.ori === "h" ? [X(m - o.w / 2), X(c), X(m + o.w / 2), X(c)] : [X(c), X(m - o.w / 2), X(c), X(m + o.w / 2)];
        os.push(`<g class="eqop ${this.eq.sel === i ? "sel" : ""}" data-op="${i}" tabindex="0" role="button" aria-label="${esc(E.tools[o.kind])}: ${esc(where(o))}">${FPM.openingSvg(o, X, X, S, this.wall)}<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" class="ophit"/></g>`);
      });
      for (const m of mks) {
        const inf = this._mkInfo(m);
        if (m.id.startsWith("rad:")) {  // a radiator as long as it is, along its wall
          const r = here().find((q) => q.key === FPM.itemKind(m.id).room), at = r && FPM.snapOpening(m.x, m.y, FPM.wallSegs([r]), m.w || 0.8, 0.5);
          if (at) { const h = (m.w || 0.8) / 2; is.push(at.ori === "h" ? `<line x1="${X(m.x - h)}" y1="${X(m.y)}" x2="${X(m.x + h)}" y2="${X(m.y)}" class="radbar"/>` : `<line x1="${X(m.x)}" y1="${X(m.y - h)}" x2="${X(m.x)}" y2="${X(m.y + h)}" class="radbar"/>`); }
        }
        is.push(FPM.itemSvg({ ...m, ...inf, sel: this.eq.mk === m.id }, X(m.x), X(m.y), 12).replace("<g ", `<g tabindex="0" role="button" aria-label="${esc(inf.title)}" `));
      }
      cv.innerHTML = `<svg viewBox="0 0 ${O * 2 + (mx + M) * S} ${O * 2 + (my + M) * S}" class="fpsvg fp"><rect x="${O}" y="${O}" width="${(mx + M) * S}" height="${(my + M) * S}" class="yard"/>${rs.join("")}${ls.join("")}${os.join("")}${is.join("")}</svg>`;
      const cat = this._catalog().filter((c) => c.id.startsWith("dev:") && here().some((r) => r.key === c.area));
      const todo = cat.filter((c) => !this.marks.some((m) => m.id === c.id && m.on !== false));
      rl.innerHTML = (ops.length ? ops.map((o) => { const i = this.ops.indexOf(o); return `<button type="button" class="${this.eq.sel === i ? "sel" : ""}" data-pick="${i}"><b><span class="eqsw ${o.kind}"></span>${esc(E.tools[o.kind])} · ${esc(num(o.w, this.hu))} m</b><small>${esc(where(o))}</small></button>`; }).join("") : `<p class="muted small">${esc(E.none)}</p>`)
        + mks.map((m) => { const inf = this._mkInfo(m); return `<button type="button" class="${this.eq.mk === m.id ? "sel" : ""}" data-pickm="${esc(m.id)}"><b><span class="eqic">${esc(inf.ic)}</span>${esc(inf.title)}</b></button>`; }).join("")
        + (todo.length ? `<h4>${esc(E.devs)}</h4><p class="muted small">${esc(E.devs_hint)}</p>${todo.map((c) => `<button type="button" class="todo" data-putm="${esc(c.id)}"><b><span class="eqic">${esc(c.ic)}</span>${esc(c.title)}</b></button>`).join("")}` : "");
      rl.querySelectorAll("[data-pick]").forEach((b) => b.addEventListener("click", () => { this.eq.sel = +b.dataset.pick; this.eq.mk = null; draw(); }));
      rl.querySelectorAll("[data-pickm]").forEach((b) => b.addEventListener("click", () => { this.eq.mk = b.dataset.pickm; this.eq.sel = null; draw(); }));
      rl.querySelectorAll("[data-putm]").forEach((b) => b.addEventListener("click", () => {
        const id = b.dataset.putm, at = this._defaultMarks().find((m) => m.id === id) || { x: 0.5, y: 0.5 }, ex = this.marks.find((m) => m.id === id);
        if (ex) Object.assign(ex, { x: at.x, y: at.y, on: true }); else this.marks.push({ id, x: at.x, y: at.y, on: true });
        this.eq.mk = id; this.eq.sel = null; draw();
      }));
      inspector();
    };
    const inspector = () => {
      const o = this.ops[this.eq.sel], m = this.eq.mk && this.marks.find((x) => x.id === this.eq.mk && x.on !== false);
      if (m) return markInsp(m);
      if (!o || !mine().includes(o)) { insp.innerHTML = ""; insp.hidden = true; return; }
      insp.hidden = false;
      const to = FPM.otherSide(o, here(), this.wall), f = [["w", E.w, 0.3, 6], ["h", E.h, 0.3, 4]].concat(o.kind === "window" ? [["sill", E.sill, 0, 3]] : []);
      insp.innerHTML = f.map(([k, l, lo, hi]) => `<label>${esc(l)}<input type="number" step="0.05" min="${lo}" max="${hi}" data-k="${k}" value="${(o[k] ?? 0).toFixed(2)}"></label>`).join("")
        + `<div class="msg"><b>${esc(E.tools[o.kind])}</b> · ${esc(where(o))}</div><div class="btns">${o.kind === "door" && to ? `<button class="btn ghost small" id="eq_flip">${esc(E.flip)}</button>` : ""}<button class="btn ghost small" id="eq_del">${esc(E.del)}</button></div>`;
      insp.querySelector("#eq_flip")?.addEventListener("click", () => {  // the door belongs to – opens into – the room across the wall
        const k = o.ori === "h" ? "y" : "x";
        o[k] = r2(o[k] - o.dir * this.wall); o.dir = -o.dir; o.room = to; draw();
      });
      insp.querySelectorAll("[data-k]").forEach((inp) => inp.addEventListener("change", () => {
        const v = parseFloat(inp.value), k = inp.dataset.k, lo = +inp.min, hi = +inp.max;
        if (!Number.isFinite(v)) return;
        o[k] = r2(Math.min(hi, Math.max(lo, v)));
        if (k === "w") { const r = here().find((x) => x.key === o.room), at = r && FPM.snapOpening(o.x, o.y, FPM.wallSegs([r]), o.w, 1.5); if (at) Object.assign(o, at); }
        draw();
      }));
      insp.querySelector("#eq_del").addEventListener("click", () => { this.ops.splice(this.eq.sel, 1); this.eq.sel = null; draw(); });
    };
    const markInsp = (m) => {
      insp.hidden = false;
      const inf = this._mkInfo(m), K = FPM.ITEM_KINDS[inf.kind];
      const ents = [...new Map(this.scan.areas.flatMap((a) => a.devices).filter((d) => /^(climate|switch|water_heater|binary_sensor)\./.test(d.id)).map((d) => [d.id, d])).values()];
      const sel = K && inf.kind !== "rad" && inf.kind !== "stove" ? `<label style="grid-column:1/-1">${esc(E.ent)}<select data-ent>${[`<option value="">${esc(E.ent_none)}</option>`].concat(ents.map((d) => `<option value="${esc(d.id)}" ${m.entity === d.id ? "selected" : ""}>${esc(d.name)} (${esc(d.id)})</option>`)).join("")}</select></label>` : "";
      const len = inf.kind === "rad" ? `<label>${esc(E.len)}<input type="number" step="0.05" min="0.2" max="5" data-len value="${(m.w || 0.8).toFixed(2)}"></label>` : "";
      insp.innerHTML = `${len}${sel}<div class="msg"><b>${esc(inf.title)}</b></div><div class="btns"><button class="btn ghost small" id="eq_mdel">${esc(E.del)}</button></div>`;
      insp.querySelector("[data-ent]")?.addEventListener("change", (e) => { if (e.target.value) m.entity = e.target.value; else delete m.entity; draw(); });
      insp.querySelector("[data-len]")?.addEventListener("change", (e) => { const v = parseFloat(e.target.value); if (Number.isFinite(v)) m.w = r2(Math.min(5, Math.max(0.2, v))); draw(); });
      insp.querySelector("#eq_mdel").addEventListener("click", () => { delMark(m); draw(); });
    };
    const delMark = (m) => {  // a device keeps its line (taken off the plan); a heat source put down here goes
      if (m.id.startsWith("dev:")) m.on = false; else this.marks.splice(this.marks.indexOf(m), 1);
      this.eq.mk = null;
    };
    const rekey = (m) => {  // a radiator or a stove dragged into another room belongs to that room
      const { kind, room } = FPM.itemKind(m.id);
      if (kind !== "rad" && kind !== "stove") return;
      const now = FPM.roomAt(here(), m.x, m.y);
      if (!now || now === room) return;
      const id = kind === "rad" ? `rad:${now}:${nextN(`rad:${now}:`)}` : this.marks.some((x) => x.id === `stove:${now}`) ? `stove:${now}:${Math.max(2, nextN(`stove:${now}:`))}`  /* the first one has no number */ : `stove:${now}`;
      if (this.eq.mk === m.id) this.eq.mk = id;
      m.id = id;
    };
    const pt = (e) => { const svg = cv.querySelector("svg"), p = svg.createSVGPoint(); p.x = e.clientX; p.y = e.clientY; const c = p.matrixTransform(svg.getScreenCTM().inverse()); return { x: (c.x - O) / S - M, y: (c.y - O) / S - M }; };
    const place = (k, p) => {
      const K = FPM.ITEM_KINDS[k], room = FPM.roomAt(here(), p.x, p.y);
      if (!K.out && !room) { this.eq.msg = E.no_room; re(); return; }
      if (this.eq.msg) { this.eq.msg = null; root.getElementById("eqmsg").textContent = fill(K.out ? E.armed_out : E.armed_in, { t: E.items[k].toLowerCase() }); }
      const at = K.wall ? wallAt(room, p.x, p.y) : { x: r2(p.x), y: r2(p.y) };
      const id = k === "rad" ? `rad:${room}:${nextN(`rad:${room}:`)}` : k === "stove" ? (this.marks.some((m) => m.id === `stove:${room}`) ? `stove:${room}:${Math.max(2, nextN(`stove:${room}:`))}` : `stove:${room}`) : `${k}:${nextN(`${k}:`)}`;
      if (this.marks.length >= 120) return;
      this.marks.push({ id, ...at, on: true, ...(k === "rad" ? { w: 0.8 } : {}) });
      this.eq.mk = id; this.eq.sel = null; draw();
    };
    cv.addEventListener("pointerdown", (e) => {
      const t = e.target.closest("[data-op]"), tm = e.target.closest("[data-mk]"), p = pt(e);
      if (tm) {
        e.preventDefault();
        this.eq.mk = tm.dataset.mk; this.eq.sel = null; drag = { m: this.marks.find((x) => x.id === tm.dataset.mk) };
        cv.setPointerCapture?.(e.pointerId); draw(); return;
      }
      if (t) {
        e.preventDefault();
        this.eq.sel = +t.dataset.op; this.eq.mk = null; drag = { o: this.ops[this.eq.sel] };
        cv.setPointerCapture?.(e.pointerId); draw(); return;
      }
      const k = this.eq.tool;
      if (!k) return;
      e.preventDefault();
      if (FPM.ITEM_KINDS[k]) { place(k, p); return; }
      const d = FPM.OPENING_DEF[k], at = FPM.snapOpening(p.x, p.y, FPM.wallSegs(here()), d.w);
      if (!at) return;
      this.ops.push({ kind: k, ...at, w: d.w, h: d.h, ...(k === "window" ? { sill: d.sill } : {}) });
      this.eq.sel = this.ops.length - 1; this.eq.mk = null; draw();
    });
    cv.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const p = pt(e);
      if (drag.o) { const at = FPM.snapOpening(p.x, p.y, FPM.wallSegs(here()), drag.o.w); if (at) Object.assign(drag.o, at); }
      else {
        const m = drag.m, K = FPM.ITEM_KINDS[FPM.itemKind(m.id).kind], room = FPM.roomAt(here(), p.x, p.y);
        const at = K && K.wall && room ? wallAt(room, p.x, p.y) : { x: r2(p.x), y: r2(p.y) };
        const lo = K && K.out ? -M + 0.2 : 0;  // only an outdoor unit may stand before the house
        m.x = Math.max(lo, at.x); m.y = Math.max(lo, at.y);
      }
      draw();
    });
    const end = () => { if (drag?.m) { rekey(drag.m); draw(); } drag = null; };
    cv.addEventListener("pointerup", end); cv.addEventListener("pointercancel", end);
    cv.addEventListener("keydown", (e) => {
      const t = e.target.closest("[data-op]"), tm = e.target.closest("[data-mk]"), d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (tm) {
        const m = this.marks.find((x) => x.id === tm.dataset.mk);
        if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); delMark(m); draw(); return; }
        if (!d) return;
        e.preventDefault(); m.x = r2(m.x + d[0] * 0.05); m.y = r2(m.y + d[1] * 0.05); rekey(m); this.eq.mk = m.id; draw();
        cv.querySelector(`[data-mk="${CSS.escape(m.id)}"]`)?.focus(); return;
      }
      if (!t) return;
      const i = +t.dataset.op, o = this.ops[i];
      if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); this.ops.splice(i, 1); this.eq.sel = null; draw(); return; }
      if (!d) return;
      e.preventDefault();
      const r = here().find((x) => x.key === o.room), at = r && FPM.snapOpening(o.x + d[0] * 0.05, o.y + d[1] * 0.05, FPM.wallSegs([r]), o.w);
      if (at) Object.assign(o, at);
      this.eq.sel = i; draw();
      cv.querySelector(`[data-op="${i}"]`)?.focus();
    });
    draw();
  }

  async save() {
    this.busy = true; this._place(); this.p._render();
    try {
      const msg = { type: "hc_thermostat/home/save", plan: this._plan() };
      if (this.id) msg.home_id = this.id;
      const r = await this.p._hass.callWS(msg);
      this.id = r.id; this.result = { ok: true };
    } catch (e) { this.result = { error: e.message || String(e) }; }
    this.busy = false; this.p._render();
  }
}

export const HOME_CSS = FPM.FP_CSS + FPM.PIC_CSS + `
  .hareas h3, .card h3 { margin:6px 0 2px; font-size:15px; font-weight:600; }
  .hrow { display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap; padding:6px 0; border-bottom:1px solid var(--divider-color); }
  .hrow > div:first-child { display:grid; min-width:140px; } .hrow.dim { opacity:.55; }
  .seg { display:inline-flex; border:1px solid var(--divider-color); border-radius:18px; overflow:hidden; }
  .seg button { font:inherit; font-size:13px; padding:6px 12px; border:none; background:transparent; color: var(--primary-text-color); cursor:pointer; }
  .seg button + button { border-left:1px solid var(--divider-color); }
  .seg button.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .seg button[disabled] { cursor:default; }
  .seg button:focus-visible { outline:2px solid var(--primary-color); outline-offset:-2px; }
  .chip { font-size:12px; padding:2px 10px; border-radius:10px; background: var(--secondary-background-color); color: var(--secondary-text-color); }
  .chip.heated { background: rgba(255,152,0,.16); color: var(--warning-color, #b26a00); }
  .drow { display:grid; grid-template-columns: minmax(0,1fr) minmax(180px, 40%); gap:10px; padding:8px 0; border-bottom:1px solid var(--divider-color); align-items:start; }
  .drow label.chk { display:flex; gap:8px; align-items:flex-start; } .drow small { word-break:break-all; }
  .drole { display:grid; gap:4px; } .drole select { font:inherit; padding:4px; max-width:100%; }
  .why { color: var(--warning-color, #b26a00); }
  .odrow { display:flex; gap:10px; align-items:flex-start; padding:6px 0; cursor:pointer; } .odrow input { margin-top:3px; }
  details.more { padding-top:6px; } details.more summary { cursor:pointer; color: var(--secondary-text-color); font-size:13px; padding:6px 0; }
  .hgrid { display:grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap:12px; }
  .tchips { display:flex; flex-wrap:wrap; gap:6px; }
  #homeroot input[type=checkbox], #homeroot input[type=radio] { width:auto; flex:none; margin:0; }
  .hgrid .card { align-content:start; }
  .tchip { display:inline-flex; width:auto; justify-content:flex-start; gap:6px; align-items:center; font-size:13px; padding:4px 10px; border:1px solid var(--divider-color); border-radius:14px; cursor:pointer; }
  .tchip.on { border-color: var(--primary-color); color: var(--primary-color); } .tchip input { margin:0; }
  .dims { display:flex; gap:14px; flex-wrap:wrap; } .dims label { display:grid; gap:4px; font-size:13px; color: var(--secondary-text-color); }
  .dims .unit { display:flex; gap:6px; align-items:center; color: var(--primary-text-color); } .dims input { width:90px; font:inherit; padding:6px; }
  .parts { display:grid; gap:6px; }
  .prow { display:grid; grid-template-columns: 46px minmax(0,1fr) auto minmax(0,1fr) 30px; gap:6px; align-items:center; }
  .prow .unit { display:flex; gap:5px; align-items:center; min-width:0; } .prow input { width:100%; min-width:0; box-sizing:border-box; font:inherit; padding:6px; }
  .pdel { display:inline-grid; place-items:center; font:inherit; border:none; background:transparent; color: var(--secondary-text-color); cursor:pointer; padding:4px 8px; border-radius:6px; }
  .pdel:hover, .pdel:focus-visible { color: var(--error-color, #c62828); outline:1px solid currentColor; }
  .pfoot { display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between; }
  .lnk { all:unset; cursor:pointer; font-size:12.5px; color: var(--primary-color); text-decoration:underline; justify-self:start; } .lnk:focus-visible { outline:2px solid var(--primary-color); }
  .sr { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); white-space:nowrap; }
  .dem { display:flex; flex-wrap:wrap; gap:6px 16px; font-size:13px; padding-top:6px; border-top:1px dashed var(--divider-color); }
  /* 0.98.0: the picture */
  .piccv { border-radius:10px; overflow:auto; background:#2a2f33; touch-action:none; } .piccv svg { display:block; width:100%; min-width:520px; height:auto; }
  .aicard { display:grid; gap:8px; } .aicard textarea { font:inherit; font-size:13px; width:100%; box-sizing:border-box; padding:8px 10px; border-radius:8px; border:1px solid var(--divider-color, #444); background:var(--card-background-color, #1c1c1c); color:var(--primary-text-color); resize:vertical; }
  .aires { display:grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap:10px; } .aires figure { margin:0; display:grid; gap:4px; } .aires img { width:100%; height:auto; border-radius:8px; background:#fff; } .aires figcaption { font-size:12px; color:var(--secondary-text-color); }
  .aibusy { display:flex; gap:10px; align-items:center; margin:0; color:var(--secondary-text-color); } .aispin { width:16px; height:16px; border-radius:50%; border:2px solid var(--divider-color, #555); border-top-color:var(--primary-color, #03a9f4); animation:aisp .9s linear infinite; }
  @keyframes aisp { to { transform:rotate(360deg); } } @media (prefers-reduced-motion: reduce) { .aispin { animation:none; } }
  .piclist { display:grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap:6px; } .piclist .chk { font-size:13px; }
  /* 0.101.0: fixtures */
  .eqtool { display:inline-flex; gap:6px; align-items:center; } .eqsw { display:inline-block; width:14px; height:5px; border-radius:2px; vertical-align:middle; margin-right:4px; }
  .eqsw.door { background:#c8955c; } .eqsw.window { background:#9fd6f5; outline:1px solid #2f6f99; }
  .fpcv.arm { cursor:crosshair; } .fpcv.arm .fpsvg .rm { cursor:crosshair; }
  .fpsvg .eqop { cursor:grab; } .fpsvg .eqop .ophit { stroke:transparent; stroke-width:22; }
  .fpsvg .eqop.sel .ophit, .fpsvg .eqop:focus-visible .ophit { stroke: var(--primary-color); stroke-opacity:.35; } .fpsvg .eqop:focus { outline:none; }
  #eqrl p { margin:4px 2px; } #eqrl h4 { margin:10px 2px 0; font-size:13px; } #eqrl button.todo { border-style:dashed; }
  .eqbar { display:flex; flex-wrap:wrap; gap:6px; align-items:center; } .eqbar > .muted { margin-left:4px; }
  .eqic { display:inline-grid; place-items:center; min-width:18px; height:18px; padding:0 3px; box-sizing:border-box; border-radius:9px; background:#8a4b2a; color:#fff; font-size:10.5px; font-weight:700; margin-right:5px; }
  .fpsvg .yard { fill: color-mix(in srgb, #4caf50 7%, transparent); stroke: var(--divider-color); stroke-dasharray:4 4; }
  .fpsvg .fp-item { cursor:grab; } .fpsvg .fp-item:focus { outline:none; } .fpsvg .fp-item:focus-visible circle { stroke: var(--primary-color); stroke-width:3; }
  .fpsvg .radbar { stroke:#e8590c; stroke-width:7; stroke-linecap:round; opacity:.75; }
  .fpinsp select { font:inherit; padding:5px 7px; width:100%; box-sizing:border-box; } #eqcv .rm { cursor:default; } #eqcv.arm .rm { cursor:crosshair; }
  /* 0.97.0: the floor plan editor */
  .fptb { display:flex; flex-wrap:wrap; gap:6px; align-items:center; }
  .fped { display:grid; grid-template-columns: 220px minmax(0,1fr); gap:12px; align-items:start; }
  .fprl { display:grid; gap:6px; } .fprl button { all:unset; box-sizing:border-box; display:grid; gap:2px; padding:7px 9px; border-radius:8px; border:1px solid var(--divider-color); background: var(--card-background-color); cursor:pointer; }
  .fprl button.sel { border-color: var(--primary-color); } .fprl button:focus-visible { outline:2px solid var(--primary-color); }
  .fprl small { font-size:11.5px; color: var(--secondary-text-color); } .fprl small.ok, .fpinsp .ok { color: var(--success-color, #2e7d32); } .fprl small.w, .fpinsp .w { color: var(--warning-color, #b26a00); }
  .fpmain { display:grid; gap:10px; min-width:0; }
  .fpcv { overflow:auto; border:1px solid var(--divider-color); border-radius:10px; background: var(--secondary-background-color); touch-action:none; }
  .fpsvg { display:block; width:100%; min-width:520px; height:auto; user-select:none; -webkit-user-select:none; }
  .fpsvg .g1 { stroke: var(--divider-color); stroke-width:1.2; } .fpsvg .g2 { stroke: var(--divider-color); stroke-width:.5; opacity:.6; }
  .fpsvg .gl { font-size:12px; fill: var(--secondary-text-color); }
  .fpsvg .rm { fill: var(--card-background-color); stroke: var(--primary-text-color); stroke-width:2; cursor:move; }
  .fpsvg .rm.un { fill: var(--secondary-background-color); stroke-dasharray:6 4; } .fpsvg .rm.w { stroke: var(--warning-color, #b26a00); }
  .fpsvg .rm.on { stroke: var(--primary-color); stroke-width:3; fill: color-mix(in srgb, var(--primary-color) 14%, var(--card-background-color)); }
  .fpsvg .rm.cur { fill: color-mix(in srgb, var(--primary-color) 26%, var(--card-background-color)); }
  .fpwall { display:inline-flex; gap:6px; align-items:center; font-size:13px; color: var(--secondary-text-color); } .fpwall input { width:64px; font:inherit; padding:4px 6px; }
  .fpsvg .rm:focus-visible { outline:none; stroke: var(--primary-color); stroke-width:3.5; }
  .fpsvg .hd { fill: var(--primary-color); cursor:nwse-resize; }
  .fpsvg .ln { font-size:14px; font-weight:600; fill: var(--primary-text-color); text-anchor:middle; pointer-events:none; } .fpsvg .ln.sm { font-size:11px; }
  .fpsvg .la { font-size:11px; fill: var(--secondary-text-color); text-anchor:middle; pointer-events:none; } .fpsvg .la.ok { fill: var(--success-color, #2e7d32); } .fpsvg .la.w { fill: var(--warning-color, #b26a00); }
  .fpinsp { display:grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap:8px; padding:10px; border-radius:8px; background: var(--secondary-background-color); }
  .fpinsp label { display:grid; gap:3px; font-size:12px; color: var(--secondary-text-color); } .fpinsp input { font:inherit; padding:5px 7px; width:100%; box-sizing:border-box; }
  .fpinsp .msg, .fpinsp .btns { grid-column: 1 / -1; } .fpinsp .btns { display:flex; flex-wrap:wrap; gap:6px; }
  @media (max-width: 760px) { .fped { grid-template-columns: 1fr; } .fprl { grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); } }
  @media (max-width: 520px) { .drow { grid-template-columns: 1fr; } .hgrid { grid-template-columns: 1fr; } }`;
