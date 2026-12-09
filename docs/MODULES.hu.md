# HC Thermostat – modulok (M0–M5, 2026-12-09)

A HC hét modulra válik szét egy közös rendszermodell köré (hőtermelők → körök / zónák → helyiségek → hőleadók). Az M0
csak besorolja a fájlokat és őrzi a határokat; **a futó kód nem változott**. A térkép:
[`modules.toml`](../modules.toml); a `tests/test_module_boundaries.py` a CI-ben ellenőrzi.

| Modul | Feladat | Ma |
|---|---|---|
| Közös alap | óra, alaptípusok, üzenetek, állapotszavak, heti program, a rendszermodell (`core/system.py`) | 7 py |
| 1 Hőtermelők | típusonként egy adapter: be-ki és moduláló kazán, hőszivattyú, klíma, elektromos fűtő, fatüzelés, puffer | 12 py |
| 2 Hőleadók | helyiségenként: radiátor (TRV-vel / nélkül), padló, fan-coil, zóna, szelepmozgatás | 7 py |
| 3 Vezérlő mag | egy döntési lánc: helyiség-igény → kör / zóna → hőforrás választása → kimenet; szabályozó, PWM, program, tanulás | 19 py |
| 4 Megjelenítés | entitások, panelek, kerek tárcsa – a mag állapotát mutatja, nem számol | 8 py, 3 js |
| 5 Diagnosztika | „Miért fűt?”, élesítési lista, mérések, napi és MI-jelentés, árnyék-összevetés | 13 py |
| 6 Beállítás | modulonként egy beállítás-séma, varázsló / opciók, előzmények, ellenőrzés | 11 py |
| 7 Rendszertervező | otthon-terv, ház, vezérlési mátrix, energetikai besorolás, varázsló, alaprajz, a rendszermodell felépítése és nézete | 10 py, 6 js |
| Ki- és bemenet | Home Assistant, MQTT / Z2M, Shelly; a futtatók: integráció-koordinátorok, hcd, HC Lite | 22 py, 3 js |
| Biztonsági réteg | helyi védő, életvédelmi retesz, failsafe – minden mástól független | 5 py, 1 js |

## Szabályok

- A **közös alap** semmit nem hív a HC-ből.
- A **hőtermelők** és a **hőleadók** csak a közös alapot hívják – egymást és a magot nem.
- A **vezérlő mag** az alapot, a hőtermelőket, a hőleadókat és a biztonságot hívja – a megjelenítést, a
  diagnosztikát, a beállítást és a tervezőt soha.
- A **megjelenítés, diagnosztika, beállítás, tervező** az alapot, a magot, a hőtermelőket, a hőleadókat, a biztonságot
  és az adaptereket hívja – egymást nem.
- A **ki- és bemenet** az alapot, a magot, a hőtermelőket, a hőleadókat és a biztonságot hívja.
- A **biztonság** csak az alapot és az adaptereket.
- A `core/` mappa HA-mentes marad (`homeassistant`, `aiohttp`, `voluptuous` nélkül), és nem hív ki a `core/`-ból –
  ez a `hc-core` csomag, a hcd is ezt használja.

## Kivételek

A 0.108.0 (M6a) óta **egyetlen áthívás sem sért szabályt** (az M0-nál 60); a `modules.toml` `[exceptions]` listája üres.
A teszt minden **új** határsértésre hibát jelez (és arra is, ha egy listázott már nem létezik – `python
tools/module_map.py --write`), így nulla marad.

## A rendszermodell (M1, 0.103.0)

A `core/system.py` (közös alap) egy házat ír le: **hőtermelők** (kazánok, hőszivattyú, klíma, elektromos, fatüzelés, a
puffertartály; `charges` = a tartály, amit tölt, `room` = a helyiség, amit egy helyiségi egység közvetlenül fűt) →
**körök** (`direct` saját kör, `zone` zóna, `mixing` keverőkör; `parents` = a keverőkörök, amelyeken egy zóna lóg) →
**helyiségek** (területek) → **hőleadók** (radiátor, padló, fan-coil, klíma beltéri, elektromos, nem vezérelt kályha).
A `core/system_build.py` (tervező) a példányok beállításaiból és az otthon-tervekből építi fel; a házak a core/house.py
házai, a csövek mentén összekötve. A megjegyzések a hiányosnak látszó részeket sorolják fel. A `system_ha.py` gyűjti a
bemenetet; a `hc_thermostat/system/get` websocket-parancs a HC beállítás panel csak olvasható **Rendszer** nézetét
szolgálja ki (`www/hc-system-view.js`), a diagnosztika nevek és entitás-azonosítók nélküli összefoglalót kap a
`hass.data`-n át (modulokon átnyúló import nélkül). A vezérlés semmit nem olvas a modellből.

## Hőforrás-meghajtók és hőleadó-profilok (M2, 0.104.0)

`core/drives.py` (hőtermelők): mit tud egy vezérléstípus – relé / PWM-ciklus / saját termosztát / pontos mód /
előremenő / hűthet / saját igény / kapcsol-e – és melyik döntési lépés zárja a lépést; a mag és a HA futásidejű része a
meghajtót kérdezi, nem a vezérlés nevét. `core/emitter_profiles.py` (hőleadók): rendszerenként a hőleadók és egy példány
padlószabályai. `tools/replay.py` + `tests/test_replay_golden.py`: az aranyminta – 16 szimulált nap (minden vezérlés
és hőleadó) és a felvett valódi napok minden döntésének változatlannak kell maradnia.

## Egy beállítás-séma (M3, 0.105.0)

`core/settings_schema.py`: a `build_config` minden futtatónak (integráció, hcd, visszajátszó) ugyanúgy építi fel egy
példány HcConfig-ját; a `DECISION_KEYS` az, amit a döntési mag olvas; a `follow` átveszi egy másik futtató döntési
beállításait. A hcd 0.1.8 az integráció diagnosztikájából követi a beállításokat (`follow_settings`, `settings_keep`).
A `core/defaults.py` (közös alap) tartja a hőforrás és rendszer szerinti alapértékeket.

## Egy panel (M4, 0.106.0)

A „HC” oldalmenü-bejegyzés (`www/hc-panel.js`) Otthon / Helyiségek / Rendszer / Beállítás / Diagnosztika fülekkel; az
állapot-API `hc_thermostat/view` + `/view/subscribe` (`view_ha.py`); a közös frontend-alap `www/hc-common.js`. A modulok
importálás helyett a `providers.py`-on (hass.data) át adnak egymásnak függvényt.

## Diagnosztika (M5, 0.107.0)

`diag_ha.py` + `hc_thermostat/diag`: állapot, bemenetek a korukkal, 24 órás eseménynapló, hcd-összevetés. Két új
modulszerep: „diagnosztikai számítások” (a tiszta fájlok, amelyeket a futtató lépésenként táplál – a ki- és bemenet
hívhatja őket) és az „összeállítás” (`__init__.py`, amely minden modult beállít).

## Kivétel nélkül (M6a, 0.108.0)

Az utolsó 15 így szűnt meg: a `core/matrix.py` (a hőtermelők, rendszerek és vezérlések közös, tiszta táblázata) a
közös alapba került; a `wizard_check.py` (a tervező bemenetét ellenőrzi) a tervezőbe; a `core/energy_rating.py` a
diagnosztikai számítások közé; az AI-jelentés és a hangolási tanács előzményolvasása ki- és bemeneti adapter lett
(`recorder_read.py`); a tervező használhatja a beállítást (az ellenőrzéseit – az M6b-től írja is), fordítva soha. Az
info oldal, az élesítési lista és a hangolási tanács parancsait a belépési pont regisztrálja, és ő kínálja az
élesítési listát is (`readiness_check`, `static_check`, `outputs_of`) – ha nincs felkínálva, az ellenőrzés zárva
bukik. Az „Integráció hozzáadása” varázsló-indítása a HA-val állíttatja be az integrációt, a tervező importálása helyett.

## A tervező szerkeszt (M6b, 0.109.0)

A `core/system_edit.py` a rajzon tett módosításokat beállítás- és otthonterv-változássá alakítja (egy módosítás – egy
beállítás), a tiltókkal együtt; a `system_ha.py` mutatja az előnézetet (régi → új, a rajz mentés után, egy token), és
menti (ugyanazzal a tokennel, ha semmi nem fűt fel vagy ég, az előző beállítás a beállítás-előzményekbe kerül). Az
árnyék módon kívüli példányok és a HC Lite nem módosíthatók (A döntés).

## Új példány a rajzból (M6c, 0.110.0)

A `core/system_draft.py` összegyűjti, mi hiányzik egy ház rajzáról, és vázlatot készít az új példányhoz; a Rendszer fül
ezt a beállítás-varázslónak (zónánál a pufferes rendszer beállításának) adja át, amely a szokott módon menti –
árnyék módban, a házhoz kötve.

## Lépések

M0 térkép és határteszt (ez) → M1 rendszermodell a mai beállításból, csak megjelenik → M2 hőtermelők és hőleadók
adapter mögött (újrajátszott napokon 100 % egyezés) → M3 egy beállítás-séma a HA-nak, a hcd-nek és a Lite-nak → M4 egy
megjelenítési csomag → M5 egy diagnosztikai hely → M6 a tervező szerkeszt. Nyilvános kiadás az M3 után.
