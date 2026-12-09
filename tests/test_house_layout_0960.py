"""0.96.0: the house drawing from the home plan – one row per floor with widths by floor area, every room of the home
(the unheated ones too, the areas not part of it left out), honest readings ("no reading" / "not wired"), pipes that
show flowing water only when a measurement confirms the heat, and the info panel's full screen / details / scrolling."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))
BASE = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
VIEW = (BASE / "www" / "hc-house-view.js").as_posix()
PANEL = (BASE / "www" / "hc-info-panel.js").read_text(encoding="utf-8")

AREAS = [{"area_id": a, "name": n, "floor_id": f} for a, n, f in (
    ("nappali", "Nappali", None), ("konyha", "Konyha", None), ("halo", "Hálószoba", None), ("eloszoba", "Előszoba", None),
    ("kamra", "Kamra", None), ("wc", "WC", None), ("haz", "Ház", None))]
INFO = {
    "entry_id": "E", "title": "Boiler HC", "role": "standalone", "mode": "active", "heat_source": "onoff_boiler",
    "system": "radiator_single", "conf": {"power_burn_w": 80, "power_idle_w": 7},
    "decision": {"output": True, "target": 21, "indoor": 20.5, "demand": 0.4},
    "inputs": {"indoor": {"value": 20.5}, "actual_heating": True},
    "entities": {"actuator_entity": [{"entity_id": "switch.k", "state": "on", "name": "K"}],
                 "boiler_power_entity": [{"entity_id": "sensor.kp", "state": "9", "unit": "W", "name": "P"}],
                 "indoor_entity": [{"entity_id": "sensor.n", "state": "20.5", "name": "Nappali hőmérő"}]},
    "room_list": [{"key": "nappali", "name": "Nappali", "area": "nappali", "leading": True, "temperature": 20.5, "sensors": ["sensor.n"]},
                  {"key": "konyha", "name": "Konyha", "area": "konyha", "temperature": 21.0, "sensors": ["sensor.k"]},
                  {"key": "halo", "name": "Hálószoba", "area": "halo", "heated": False, "temperature": 19.0, "sensors": ["sensor.h"]}],
    "areas": AREAS, "floors": [],
}
PLAN = {"name": "Ház", "host": "E",
        "areas": {"nappali": "heated", "konyha": "heated", "halo": "unheated", "eloszoba": "heated", "kamra": "unheated",
                  "wc": "heated", "haz": "out"},
        "devices": {"sensor.n": "temperature", "sensor.k": "temperature", "sensor.wc": "temperature"},
        "rooms": {"nappali": {"types": ["radiator", "uncontrolled"], "area_m2": 20.7}, "konyha": {"types": ["radiator"], "area_m2": 13.9},
                  "halo": {"types": [], "area_m2": 8.6}, "eloszoba": {"types": ["radiator"], "area_m2": 2.6},
                  "kamra": {"types": [], "area_m2": 4.9}, "wc": {"types": ["radiator"], "area_m2": 2.1}}}


def _node(script: str) -> list:
    out = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True).stdout
    return [json.loads(line) for line in out.strip().splitlines()]


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def _vm(info, extras=None):
    js = f"""
import {{ fromInfo, renderHouse }} from "{VIEW}";
const vm = fromInfo({json.dumps(info)}, {json.dumps(extras or {"lang": "hu", "entityAreas": {"sensor.wc": "wc"}})});
const svg = renderHouse(vm, {{ width: 1200 }}).svg;
console.log(JSON.stringify({{ layout: vm.layout, pipeState: vm.pipeState,
  rooms: vm.rooms.map((r) => ({{ key: r.key, unheated: !!r.unheated, stove: !!r.stove, emitter: r.emitter, ds: r.dataState || null, heating: !!r.heating }})) }}));
console.log(JSON.stringify({{ cmd: (svg.match(/class="cmd"/g) || []).length, flow: (svg.match(/class="fl fl-[fru] a-fl"/g) || []).length, flame: svg.includes('flame a-flk'),
  unwired: svg.includes("nincs bekötve"), none: svg.includes("nincs adat"), flname: (svg.match(/class="flname"/g) || []).length,
  stove: svg.includes("nem vezérelt"), unheated: svg.includes("fűtetlen") }}));
"""
    return _node(js)


@needs_node
def test_plan_rooms_layout_and_widths():
    vm, svg = _vm({**INFO, "home_plan": PLAN})
    keys = [r["key"] for r in vm["rooms"]]
    assert "haz" not in keys  # "not part of this home"
    assert {"eloszoba", "kamra", "wc"} <= set(keys)  # rooms only the plan knows are drawn
    floors = vm["layout"]["floors"]
    assert len(floors) == 1 and floors[0]["name"] == "" and floors[0]["rooms"][0] == "@util"  # one storey, plant room first
    w = floors[0]["w"]
    assert w["nappali"] > w["konyha"] > w["halo"] and w["wc"] == pytest.approx(0.55)  # widths by floor area (clamped)
    R = {r["key"]: r for r in vm["rooms"]}
    assert R["kamra"]["unheated"] and R["kamra"]["emitter"] == "none" and R["halo"]["unheated"]
    assert R["eloszoba"]["emitter"] == "radiator" and R["nappali"]["stove"]
    assert R["eloszoba"]["ds"] == "unwired" and R["kamra"]["ds"] == "unwired" and R["wc"]["ds"] == "none"
    assert svg["unwired"] and svg["none"] and svg["stove"] and svg["unheated"]
    assert svg["flname"] == 0  # no floor names on a single storey


@needs_node
def test_floors_one_row_each_lowest_first():
    areas = [{**a, "floor_id": "up" if a["area_id"] in ("halo", "wc") else "ground"} for a in AREAS]
    floors = [{"floor_id": "ground", "name": "Földszint", "level": 0}, {"floor_id": "up", "name": "Emelet", "level": 1}]
    vm, svg = _vm({**INFO, "areas": areas, "floors": floors, "home_plan": PLAN})
    fl = vm["layout"]["floors"]
    assert [f["name"] for f in fl] == ["Földszint", "Emelet"]
    assert fl[0]["rooms"][0] == "@util" and set(fl[1]["rooms"]) == {"halo", "wc"}
    assert svg["flname"] == 2


@needs_node
def test_no_plan_keeps_the_old_drawing():
    vm, _ = _vm(INFO)
    assert vm["layout"] is None and "eloszoba" not in [r["key"] for r in vm["rooms"]]


@needs_node
def test_pipes_flow_only_when_measured():
    # the relay is on but the boiler draws 9 W (idle): commanded, dashed – no flowing water, no glowing radiator
    vm, svg = _vm({**INFO, "home_plan": PLAN})
    assert vm["pipeState"] == "commanded" and svg["cmd"] > 0 and svg["flow"] == 0
    assert not svg["flame"]  # the relay is the command – no flame drawn while the power says idle
    burning = json.loads(json.dumps(INFO))
    burning["entities"]["boiler_power_entity"][0]["state"] = "95"
    vm, svg = _vm(burning)
    assert vm["pipeState"] == "flow" and svg["flow"] > 0 and svg["cmd"] == 0 and svg["flame"]
    flame = json.loads(json.dumps(INFO))
    flame["entities"]["flame_entity"] = [{"entity_id": "binary_sensor.f", "state": "on", "name": "F"}]
    flame["entities"].pop("boiler_power_entity")
    assert _vm(flame)[0]["pipeState"] == "flow"
    shadow = {**burning, "mode": "shadow"}
    vm, svg = _vm(shadow)
    assert vm["pipeState"] == "commanded" and svg["flow"] == 0  # shadow mode: never more than the command
    idle = {**INFO, "decision": {**INFO["decision"], "output": False}, "inputs": {"indoor": {"value": 20.5}, "actual_heating": False},
            "entities": {**INFO["entities"], "actuator_entity": [{"entity_id": "switch.k", "state": "off", "name": "K"}]}}
    assert _vm(idle)[0]["pipeState"] == "off"


def test_home_plan_in_the_info_payload():
    info = (BASE / "info.py").read_text(encoding="utf-8")
    assert 'result["home_plan"] = plan' in info and "home(hass, entry.entry_id)" in info  # 0.106.0: by the provider
    import importlib
    ha = importlib.import_module("hc_thermostat.home_ha")
    hass = SimpleNamespace(data={ha._DATA: (None, {"E": {"host": "E", "name": "Ház", "areas": {}}, "home_1": {"host": None}})})
    assert ha.plan_for(hass, "E")["name"] == "Ház"
    assert ha.plan_for(hass, "X") is None and ha.plan_for(SimpleNamespace(data={}), "E") is None
    wiz = (BASE / "wizard.py").read_text(encoding="utf-8")
    assert "await async_homes(hass)" in wiz  # read at start, so the payload has it without waiting


def test_info_panel_full_screen_details_and_scrolling():
    assert '"hc-info:side"' in PANEL and '|| "closed"' in PANEL  # closed at first, then as last left
    assert "data-fs" in PANEL and "mdi:fullscreen" in PANEL and 'class="draw ${fsOn ? "fs" : ""}"' in PANEL
    assert '"(orientation: landscape) and (max-height: 520px)"' in PANEL  # a phone on its side: full screen by itself
    assert 'el.toggleAttribute("scroll"' in PANEL  # upright: the drawing scrolls sideways
    assert ".draw.fs { position:fixed; inset:0;" in PANEL and ".grid.noside" in PANEL
    assert 'e.key === "Escape"' in PANEL
    view = Path(VIEW).read_text(encoding="utf-8")
    assert 'this.hasAttribute("scroll") && this._vm.layout' in view and ':host([scroll]) { overflow-x:auto;' in view
