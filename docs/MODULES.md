# HC Thermostat – modules (M0–M5, 2026-12-09)

HC is being split into seven modules around one shared system model (heat sources → circuits / zones → rooms → heat
emitters). M0 only maps the files and guards the boundaries; **no running code changed**. The map is
[`modules.toml`](../modules.toml); `tests/test_module_boundaries.py` checks it in CI.

| Module | Job | Today |
|---|---|---|
| Common base | clock, model types, messages, states, week, the system model (`core/system.py`) | 7 py |
| 1 Heat sources | one adapter per source type: on/off and modulating boilers, heat pump, AC, electric heater, wood, buffer | 12 py |
| 2 Heat emitters | per room: radiator (with / without TRV), floor, fan coil, zone, valve exercise | 7 py |
| 3 Control core | one decision chain: room demand → circuit / zone → source choice → output; regulator, PWM, schedule, learning | 19 py |
| 4 Display | entities, panels, dial card – reads the core's state, computes nothing | 8 py, 3 js |
| 5 Diagnostics | “why heating”, readiness, measurements, day report, AI report, shadow comparison | 13 py |
| 6 Settings | one settings schema per module, config / options flow, history, validation | 11 py |
| 7 System designer | home plan, house, control matrix, energy rating, wizard, floor plan, the system model's builder and its view | 10 py, 6 js |
| Inputs and outputs | Home Assistant, MQTT / Z2M, Shelly; the bodies: integration coordinators, hcd, HC Lite | 22 py, 3 js |
| Safety layer | local guard, life-safety latch, failsafe – independent of everything else | 5 py, 1 js |

## Rules

- **Common base** imports nothing of HC.
- **Heat sources** and **heat emitters** import only the common base – never each other or the core.
- **Control core** imports the base, sources, emitters and safety – never display, diagnostics, settings or the
  designer.
- **Display, diagnostics, settings, designer** import the base, core, sources, emitters, safety and the adapters –
  not each other.
- **Inputs and outputs** import the base, core, sources, emitters and safety.
- **Safety** imports only the base and the adapters.
- Everything in `core/` stays free of Home Assistant (`homeassistant`, `aiohttp`, `voluptuous`) and of files outside
  `core/` – it is the `hc-core` package used by hcd too.

## Exceptions

Since 0.108.0 (M6a) **no import breaks a rule** (60 at M0); the `[exceptions]` list in `modules.toml` is empty. The test
fails on any **new** crossing (and on a listed one that no longer happens – `python tools/module_map.py --write`), so
it stays at zero.

    python tools/module_map.py          # files and exceptions per module
    python tools/module_map.py --list   # every exception

## The system model (M1, 0.103.0)

`core/system.py` (common base) describes one house: **sources** (boilers, heat pump, AC, electric, wood, the buffer
tank; `charges` = the tank a source heats, `room` = the room a room unit heats) → **circuits** (`direct`, `zone`,
`mixing`; `parents` = the mixing circuits a zone hangs on) → **rooms** (areas) → **emitters** (radiator, floor, fan
coil, AC indoor, electric, a stove HC never switches). `core/system_build.py` (designer) builds it from the instances'
settings and the home plans; the houses are core/house.py's, joined along the pipes (a zone listed by a central
boiler / tank / mixing circuit, a circuit or heat pump on its tank). Notes list what looks incomplete (a heated room
without an emitter, a circuit without a source, a plan room no instance heats, two live instances leading one room, a
unit drawn on the plan without an instance, no plan). `system_ha.py` gathers the inputs; the websocket command
`hc_thermostat/system/get` serves the HC setup panel's read-only **System** view (`www/hc-system-view.js`), and the
diagnostics get a summary without names or entity ids through `hass.data` (no import across modules). Nothing reads
the model to decide or switch.

## Heat source drivers and emitter profiles (M2, 0.104.0)

`core/drives.py` (heat sources): what each control can do – relay / PWM cycle / managed thermostat / exact mode / flow
/ may cool / own demand / switches – and the decision step that ends the supervisor's step; the core and the Home
Assistant runtime ask the driver, not the control's name. `core/emitter_profiles.py` (heat emitters): the emitters of
each hydraulic system and the floor rules of an instance. `tools/replay.py` + `tests/test_replay_golden.py`: the golden
master – every decision of 16 simulated days (every control and emitter) and of recorded real days must stay the same.

## One settings schema (M3, 0.105.0)

`core/settings_schema.py`: `build_config` builds an instance's HcConfig for every body (integration, hcd, replay);
`DECISION_KEYS` are what the decision core reads; `follow` takes another body's decision settings. hcd 0.1.8 follows
the integration's settings from its diagnostics (`follow_settings`, `settings_keep`). `core/defaults.py` (common base)
holds the defaults by heat source and system.

## One panel (M4, 0.106.0)

The sidebar entry "HC" (`www/hc-panel.js`) with tabs Home / Rooms / System / Setup / Diagnostics; the state API
`hc_thermostat/view` + `/view/subscribe` (`view_ha.py`); the shared frontend base `www/hc-common.js`. Modules offer
each other functions through `providers.py` (hass.data) instead of imports.

## Diagnostics (M5, 0.107.0)

`diag_ha.py` + `hc_thermostat/diag`: state, inputs with their age, a 24-hour event timeline, the hcd comparison. Two
module roles added: "diagnostic calculations" (the pure files the runner feeds every step – inputs / outputs may call
them) and the "assembly" (`__init__.py`, which sets every module up).

## No exceptions (M6a, 0.108.0)

The last 15 went this way: `core/matrix.py` (the shared table of sources, systems and controls, pure) is in the common
base; `wizard_check.py` (it checks the designer's input) is in the designer; `core/energy_rating.py` is a diagnostic
calculation; the recorder reading of the AI report and the tuning advice is an input adapter (`recorder_read.py`); the
designer may use the settings (their checks – from M6b it writes them), never the other way. The commands of the
info page, the go-live checklist and the tuning advice are registered by the entry point, which also offers the
go-live checklist (`readiness_check`, `static_check`, `outputs_of`) – without the offer the checks fail closed. The
setup wizard of "Add integration" has Home Assistant set the integration up instead of importing the designer.

## The designer edits (M6b, 0.109.0)

`core/system_edit.py` turns edits on the drawing into settings and home-plan changes (one edit – one setting), with
what blocks them; `system_ha.py` shows the preview (old → new, the drawing after the save, a token) and saves it
(same token, nothing heating up or burning, the settings before into the settings history). Instances not in shadow
mode and HC Lite are not changed (decision A).

## A new instance from the drawing (M6c, 0.110.0)

`core/system_draft.py` lists what a house's drawing misses and drafts the new instance; the System tab hands the draft
to the setup wizard (or the buffer system setup for a zone), which saves it as before – in shadow mode, linked to the
house.

## Steps

M0 map and boundary test (this) → M1 system model, built from today's settings, only shown → M2 sources and emitters
behind adapters (replayed days must decide the same, 100 %) → M3 one settings schema for HA, hcd and Lite → M4 one
display package → M5 one diagnostics place → M6 the designer edits the system. Public release after M3.
