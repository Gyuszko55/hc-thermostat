"""M2a (2026-12-09): replay – the decision core stepped through recorded or simulated inputs, every decision kept.

The recordings made with today's code are the golden master: a later change of the core (M2: heat source drivers,
emitter profiles) must give the very same decision at every step. tests/test_replay_golden.py compares.

    python tools/replay.py synth                 # write tests/data/replay/<scenario>.jsonl.gz (all scenarios)
    python tools/replay.py synth --check         # exit 1 when a scenario differs from its golden file
    python tools/replay.py real  [DIR]           # record the real days in DIR (default /share/hc-replay)
    python tools/replay.py real  [DIR] --check
    python tools/replay.py fetch DAY [DAYS] [DIR] # HA history → DIR/real/<day>.json.gz (HA_URL, HA_TOKEN; hcd.yaml)

Synthetic scenarios: tests/sim.py's houses (radiator / slab / light) under every control (TPI, PID, on/off, curve,
external thermostat, AC, storage heater, TRV only) and emitter (radiator, floor, fan coil, floor cooling, district
heating's return), 48 h each with a window, presence, a lost sensor, a cold front, a preset, a manual target and a
restart (state saved and restored).

Real days: <DIR>/real/<day>.json.gz – the hcd settings (`hc`) and Home Assistant's history of their entities for the
day; replayed through hcd's engine (the same input building as the live shadow service), golden decisions in
<DIR>/golden/<day>.jsonl.gz. They stay out of the repository (private recordings of a home).
"""

from __future__ import annotations

import dataclasses
import enum
import gzip
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "custom_components" / "hc_thermostat"
SYNTH_DIR = ROOT / "tests" / "data" / "replay"
REAL_DIR = Path("/share/hc-replay")
STEP_S = 30.0
DIGITS = 6  # floats are kept to 6 decimals: a reordered sum may differ in the last bit, a real change does not

sys.path.insert(0, str(PKG))
sys.path.insert(0, str(ROOT / "tests"))

from core.matrix import default_timing, floor_system, source_defaults  # noqa: E402
from core.model import HcConfig, Inputs, Presence, Reading  # noqa: E402
from core.supervisor import Supervisor  # noqa: E402


# --- one decision as plain, stable data --------------------------------------------------------------------------
def plain(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, float):
        return round(value, DIGITS)
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = [plain(v) for v in value]
        return sorted(items, key=repr) if isinstance(value, (set, frozenset)) else items
    return value


def write(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8", compresslevel=9) as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def read(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def first_difference(a: list[dict], b: list[dict]) -> str | None:
    """None when equal; else where and what differs first."""
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            keys = sorted(k for k in set(x) | set(y) if x.get(k) != y.get(k))
            return f"step {i} ({x.get('_t', '?')}): {', '.join(keys[:8])}"
    if len(a) != len(b):
        return f"length {len(a)} != {len(b)}"
    return None


# --- synthetic scenarios -----------------------------------------------------------------------------------------
def make_config(conf: dict) -> HcConfig:
    """As the integration does (coordinator) and hcd (engine.make_config)."""
    system, source = conf.get("system"), conf.get("heat_source")
    return HcConfig.from_mapping({**default_timing(system or "radiator_single", source), **source_defaults(system, source),
                                  **conf, "floor_system": floor_system(system)})


START = datetime(2026, 11, 9, 6, 0, tzinfo=timezone.utc)  # a Monday, 07:00 local in winter

SCENARIOS: dict[str, dict] = {
    "tpi_radiator_boiler": {"house": "radiator", "conf": {"control": "tpi", "heat_source": "onoff_boiler", "system": "radiator_single"}},
    "pid_radiator_boiler": {"house": "radiator", "conf": {"control": "pid", "heat_source": "onoff_boiler", "system": "radiator_single"}},
    "tpi_boost_learning": {"house": "radiator", "conf": {"control": "tpi", "heat_source": "onoff_boiler", "system": "radiator_single",
                                                         "boost_enabled": True, "target_home": 22.5, "target_night": 21.0}},
    "onoff_slab_heat_pump": {"house": "slab", "conf": {"control": "onoff", "heat_source": "heat_pump", "system": "floor_single"}},
    "curve_modulating_boiler": {"house": "radiator", "conf": {"control": "curve", "heat_source": "modulating_boiler", "system": "radiator_single"}},
    "curve_floor_heat_pump": {"house": "slab", "conf": {"control": "curve", "heat_source": "heat_pump", "system": "floor_single"}},
    "external_thermostat": {"house": "radiator", "conf": {"control": "external", "heat_source": "modulating_boiler", "system": "radiator_single"}},
    "ac_room_unit": {"house": "light", "conf": {"control": "ac", "heat_source": "air_conditioner", "system": "room_unit"}},
    "storage_heater": {"house": "light", "conf": {"control": "storage", "heat_source": "storage_heater", "system": "room_unit"}},
    "trv_only": {"house": "radiator", "conf": {"control": "trv", "heat_source": "external_heat", "system": "radiator_trv"}},
    "tpi_fan_coil": {"house": "light", "conf": {"control": "tpi", "heat_source": "heat_pump", "system": "fan_coil"}},
    "tpi_floor_boiler": {"house": "slab", "conf": {"control": "tpi", "heat_source": "onoff_boiler", "system": "floor_single"}},
    "tpi_electric_floor": {"house": "slab", "conf": {"control": "tpi", "heat_source": "electric_heater", "system": "floor_single"}},
    "tpi_electric_heater": {"house": "light", "conf": {"control": "tpi", "heat_source": "electric_heater", "system": "room_unit"}},
    "tpi_district_heating": {"house": "radiator", "conf": {"control": "tpi", "heat_source": "district_heating", "system": "radiator_single"}},
    "onoff_floor_cooling_summer": {"house": "slab", "outdoor": 30.0, "indoor": 26.0,
                                   "conf": {"control": "onoff", "heat_source": "heat_pump", "system": "floor_single",
                                            "floor_cooling": True}},
}

# (hour, event) – the same 48 h for every scenario
EVENTS = [
    (5.0, "window_open"), (5.4, "window_close"),
    (9.0, "away"), (13.0, "home"),
    (17.0, "sensor_lost"), (17.3, "sensor_back"),
    (20.0, "cold_front"),
    (26.0, "preset_comfort"), (29.0, "preset_auto"),
    (31.0, "manual_23"), (33.0, "manual_off"),
    (36.0, "restart"),
    (40.0, "preset_boost"),
]
HOURS = 48.0


def run_scenario(name: str) -> list[dict]:
    import sim  # tests/sim.py
    sc = SCENARIOS[name]
    cfg = make_config(sc["conf"])
    house = sim.HOUSES[sc["house"]](indoor=sc.get("indoor", 19.5), outdoor=sc.get("outdoor", 2.0))
    sup = Supervisor(cfg)
    now, uptime = START, 1e9
    presence, indoor_ok = Presence.HOME, True
    events = sorted(EVENTS)
    rows: list[dict] = []
    steps = int(HOURS * 3600 / STEP_S)
    burner = False
    for i in range(steps):
        hour = i * STEP_S / 3600
        while events and events[0][0] <= hour:
            _, ev = events.pop(0)
            if ev == "window_open":
                house.window_open = True
            elif ev == "window_close":
                house.window_open = False
            elif ev == "away":
                presence = Presence.AWAY
            elif ev == "home":
                presence = Presence.HOME
            elif ev == "sensor_lost":
                indoor_ok = False
            elif ev == "sensor_back":
                indoor_ok = True
            elif ev == "cold_front":
                house.outdoor -= 10.0
            elif ev.startswith("preset_"):
                p = ev.split("_", 1)[1]
                sup.set_preset(None if p == "auto" else p, now)
            elif ev == "manual_23":
                sup.manual_target = 23.0
            elif ev == "manual_off":
                sup.manual_target = None
            elif ev == "restart":
                saved = json.loads(json.dumps(sup.state(), default=str))
                sup = Supervisor(cfg)
                sup.restore(saved)
                uptime = 0.0
        indoor = round(round(house.indoor / 0.1) * 0.1, 3)
        local_h = (now.hour + 1) % 24
        inputs = Inputs(
            now=now,
            indoor=Reading(indoor if indoor_ok else None, 0.0 if indoor_ok else 3600.0),
            outdoor=Reading(round(house.outdoor, 1), 0.0),
            outdoor_avg=round(house.outdoor, 1),
            presence=presence,
            window_open=house.window_open,
            uptime_s=uptime,
            actual_heating=burner,
            unit_temp=round(indoor + 0.5, 1) if sc["conf"]["control"] == "ac" else None,
            unit_step=0.5 if sc["conf"]["control"] == "ac" else None,
            unit_min=16.0 if sc["conf"]["control"] == "ac" else None,
            unit_max=30.0 if sc["conf"]["control"] == "ac" else None,
            floor=Reading(round(house.indoor + house.radiator * 8.0, 1), 0.0) if floor_system(sc["conf"]["system"]) else Reading(),
            humidity=Reading(55.0, 0.0),
            coil=Reading(round(20.0 + house.radiator * 25.0, 1), 0.0) if sc["conf"]["system"] == "fan_coil" else Reading(),
            return_temp=Reading(round(25.0 + house.radiator * 20.0, 1), 0.0) if sc["conf"]["heat_source"] == "district_heating" else Reading(),
            power_available=(local_h >= 22 or local_h < 6) if sc["conf"]["control"] == "storage" else None,
        )
        d = sup.step(inputs)
        row = plain(d)
        row["_t"] = now.isoformat()
        rows.append(row)
        ext = d.external
        if ext is not None:
            burner = ext.hvac == "heat" and indoor < float(ext.target or 0)
        elif d.flow_setpoint is not None:
            burner = True
        else:
            burner = bool(d.output)
        house.advance(burner, STEP_S)
        now += timedelta(seconds=STEP_S)
        uptime += STEP_S
    rows.append({"_t": "end", "_state": plain(sup.state())})
    return rows


# --- real days (hcd's engine) ------------------------------------------------------------------------------------
def run_real(day_file: Path) -> list[dict]:
    """One recorded day: {"hc": settings, "start": iso, "end": iso, "events": [[iso, entity, state, attrs], …]}."""
    sys.path.insert(0, str(ROOT / "hcd"))
    _alias_core()
    from hc_core.inputs import SampleTable
    from hcd.engine import Engine
    with gzip.open(day_file, "rt", encoding="utf-8") as fh:
        day = json.load(fh)
    start = datetime.fromisoformat(day["start"])
    end = datetime.fromisoformat(day["end"])
    events = sorted(((datetime.fromisoformat(t), e, s, a or {}) for t, e, s, a in day["events"]), key=lambda x: x[0])
    table = SampleTable()
    eng = Engine(day["hc"], table, None, start - timedelta(hours=1))
    rows: list[dict] = []
    now, k = start, 0
    while now < end:
        while k < len(events) and events[k][0] <= now:
            t, e, s, a = events[k]
            table.put(e, s, t, a)
            k += 1
        d = eng.step(now)
        row = plain(d)
        row["_t"] = now.isoformat()
        rows.append(row)
        now += timedelta(seconds=STEP_S)
    rows.append({"_t": "end", "_state": plain(eng.sup.state())})
    return rows


# --- recording real days from Home Assistant's history -----------------------------------------------------------
def fetch(day: str, days: int = 1, base: Path = REAL_DIR, hcd_yaml: Path = Path("/share/hcd/hcd.yaml")) -> list[Path]:
    """Read only: the hcd instance's settings and HA's history of the entities its engine reads, one file per local
    day (Europe/Budapest midnight to midnight). Needs HA_URL and HA_TOKEN in the environment."""
    import os
    import urllib.parse
    import urllib.request
    from zoneinfo import ZoneInfo

    import yaml
    sys.path.insert(0, str(ROOT / "hcd"))
    _alias_core()
    from hc_core.inputs import SampleTable
    from hcd.engine import Engine
    hc = (yaml.safe_load(hcd_yaml.read_text(encoding="utf-8")) or {}).get("hc") or {}
    ents = sorted(Engine(hc, SampleTable(), None, datetime.now(timezone.utc)).entities())
    url, tok = os.environ["HA_URL"].rstrip("/"), os.environ["HA_TOKEN"]
    tz = ZoneInfo("Europe/Budapest")
    out = []
    for n in range(days):
        d0 = datetime.fromisoformat(day).replace(tzinfo=tz) + timedelta(days=n)
        start, end = d0.astimezone(timezone.utc), (d0 + timedelta(days=1)).astimezone(timezone.utc)
        # an hour before the day, so every reading has a value at the start
        q = urllib.parse.urlencode({"filter_entity_id": ",".join(ents), "end_time": end.isoformat(),
                                    "significant_changes_only": "0"})
        req = urllib.request.Request(f"{url}/api/history/period/{(start - timedelta(hours=1)).isoformat()}?{q}",
                                     headers={"Authorization": f"Bearer {tok}"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            hist = json.load(resp)
        events = []
        for series in hist:
            for st in series:
                t = st.get("last_reported") or st.get("last_updated") or st.get("last_changed")
                events.append([t, st["entity_id"], st.get("state"), st.get("attributes") or {}])
        path = base / "real" / f"{d0.date().isoformat()}.json.gz"
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump({"hc": hc, "start": start.isoformat(), "end": end.isoformat(), "events": events}, fh)
        out.append(path)
    return out


def _alias_core() -> None:
    import importlib.util
    if "hc_core" not in sys.modules:  # hcd imports the core as hc_core (the hc-core package)
        spec = importlib.util.spec_from_file_location("hc_core", PKG / "core" / "__init__.py",
                                                      submodule_search_locations=[str(PKG / "core")])
        mod = importlib.util.module_from_spec(spec)
        sys.modules["hc_core"] = mod
        spec.loader.exec_module(mod)


# --- command line -------------------------------------------------------------------------------------------------
def main(argv: list[str]) -> int:
    check = "--check" in argv
    args = [a for a in argv if not a.startswith("--")]
    what = args[0] if args else "synth"
    bad = 0
    if what == "synth":
        for name in SCENARIOS:
            rows = run_scenario(name)
            path = SYNTH_DIR / f"{name}.jsonl.gz"
            if check:
                diff = first_difference(read(path), rows) if path.exists() else "no golden file"
                print(f"{name:<32} {'OK' if diff is None else diff}")
                bad += diff is not None
            else:
                write(path, rows)
                print(f"{name:<32} {len(rows) - 1} steps")
    elif what == "fetch":
        day = args[1]
        days = int(args[2]) if len(args) > 2 else 1
        base = Path(args[3]) if len(args) > 3 else REAL_DIR
        for p in fetch(day, days, base):
            print(p)
    elif what == "real":
        base = Path(args[1]) if len(args) > 1 else REAL_DIR
        for day in sorted((base / "real").glob("*.json.gz")):
            rows = run_real(day)
            path = base / "golden" / day.name.replace(".json.gz", ".jsonl.gz")
            if check:
                diff = first_difference(read(path), rows) if path.exists() else "no golden file"
                print(f"{day.name:<32} {'OK' if diff is None else diff}")
                bad += diff is not None
            else:
                write(path, rows)
                print(f"{day.name:<32} {len(rows) - 1} steps")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
