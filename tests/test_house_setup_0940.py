"""0.94.0: the HC setup panel shows a home as one tile and one page; an existing buffer system is opened again and
saved back (the tank, circuits and heat pump coordination changed in place, new parts created, nothing deleted)."""

import asyncio
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))
BASE = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
ss = importlib.import_module("hc_thermostat.system_setup")


def _entries():
    zone = lambda eid, title, system: {"entry_id": eid, "title": title, "conf": {"role": "zone", "system": system,  # noqa: E731
                                                                               "outdoor_entity": "sensor.kint", "home_name": "Ház"}}
    return [
        zone("z1", "PSz Hálószoba", "radiator_single"), zone("z2", "PSz Fürdő", "mixed_mixing"), zone("z3", "PSz Nappali", "floor_single"),
        {"entry_id": "b", "title": "PSz Puffer", "conf": {"role": "buffer", "buffer_top_entity": "sensor.p1", "buffer_bottom_entity": "sensor.p4",
                                                         "buffer_volume_l": 1000.0, "zone_entities": ["climate.z1", "climate.z2", "climate.z3"],
                                                         "home_name": "Ház", "dhw_pump_entity": "input_boolean.hmv"}},
        {"entry_id": "r", "title": "PSz Radiátoros kör", "conf": {"role": "circuit", "circuit_kind": "radiator", "circuit_buffer": "b",
                                                                 "zone_entities": ["climate.z1", "climate.z2"], "outdoor_entity": "sensor.kint",
                                                                 "circuit_output_entity": "number.plc_rad"}},
        {"entry_id": "f", "title": "PSz Padlófűtési kör", "conf": {"role": "circuit", "circuit_kind": "floor", "circuit_buffer": "b",
                                                                  "zone_entities": ["climate.z2", "climate.z3"]}},
        {"entry_id": "h", "title": "PSz Hőszivattyú koordináció", "conf": {"role": "hp_coord", "hp_buffer": "b", "hp_running_entity": "sensor.hp_w",
                                                                         "wood_temp_entity": "sensor.kazan", "wood_on_above": 65.0}},
        {"entry_id": "c", "title": "Boiler HC", "conf": {"role": "standalone"}},
    ]


CLIMATE = {"z1": "climate.z1", "z2": "climate.z2", "z3": "climate.z3", "b": "climate.b", "c": "climate.c"}


def test_describe_an_existing_system():
    d = ss.describe("b", _entries(), CLIMATE, "hu")
    assert d["edit"] == "b" and d["prefix"] == "PSz" and d["home_name"] == "Ház"
    assert d["hp"] is True and d["wood"] == "temp" and d["radiator"] and d["floor"]
    assert [(r["entry_id"], r["rad"], r["floor"]) for r in d["rooms"]] == [("z1", True, False), ("z2", True, True), ("z3", False, True)]
    assert d["dev"]["outdoor"] == "sensor.kint" and d["dev"]["top"] == "sensor.p1" and d["dev"]["bottom"] == "sensor.p4"
    assert d["dev"]["rad_output"] == "number.plc_rad" and "floor_output" not in d["dev"] and d["dev"]["wood_temp"] == "sensor.kazan"
    assert d["ids"] == {"buffer": "b", "radiator": "r", "floor": "f", "hp": "h"}
    assert ss.describe("c", _entries(), CLIMATE) is None and ss.describe("x", _entries(), CLIMATE) is None


def _req(**kw):
    req = {"edit": "b", "home_name": "Ház", "prefix": "PSz", "outdoor": "sensor.kint",
           "buffer": {"top": "sensor.p1", "upper": "sensor.p2", "bottom": None, "volume_l": 1200},
           "heat_pump": {"enabled": True, "running": "sensor.hp_w"}, "wood": {"signal": "binary_sensor.fust"},
           "circuits": [{"kind": "radiator", "output": "number.plc_rad"}],
           "rooms": [{"entry_id": "z1", "circuits": ["radiator"]}, {"entry_id": "z2", "circuits": ["radiator"]},
                     {"name": "Iroda", "indoor": "sensor.iroda", "actuator": "switch.iroda", "circuits": ["radiator"]}]}
    req.update(kw)
    return req


def test_edit_changes_clear_what_was_taken_out():
    ch = ss.edit_changes(_req())
    assert ch["buffer"]["buffer_upper_entity"] == "sensor.p2" and ch["buffer"]["buffer_bottom_entity"] is None
    assert ch["buffer"]["buffer_volume_l"] == 1200.0 and "dhw_pump_entity" not in ch["buffer"]  # not the form's: kept
    assert ch["hp"]["wood_entity"] == "binary_sensor.fust" and ch["hp"]["wood_temp_entity"] is None  # temp → signal
    assert ch["circuits"]["radiator"]["circuit_output_entity"] == "number.plc_rad"


class _Entry:
    def __init__(self, d):
        self.entry_id, self.title, self.data, self.options, self.domain = d["entry_id"], d["title"], dict(d["conf"]), {}, "hc_thermostat"


def _hass(entries, made, fail_on=None):
    objs = {e["entry_id"]: _Entry(e) for e in entries}

    def update(entry, options):
        if fail_on and entry.entry_id == fail_on and options.get("zone_entities") is not None:
            raise RuntimeError("boom")
        entry.options = options

    class Flow:
        async def async_init(self, domain, context, data):
            eid = f"n{len(made)}"
            made.append((eid, data))
            return {"result": SimpleNamespace(entry_id=eid)}

    removed = []

    async def remove(eid):
        removed.append(eid)
    ce = SimpleNamespace(flow=Flow(), async_get_entry=objs.get, async_update_entry=update, async_remove=remove,
                         async_entries=lambda d: list(objs.values()))
    return SimpleNamespace(config=SimpleNamespace(language="hu"), config_entries=ce), objs, removed


def _call(fn, hass, conn, msg):
    f = fn
    while hasattr(f, "__wrapped__"):
        f = f.__wrapped__
    return f(hass, conn, msg)


def _run(monkeypatch, req, fail_on=None):
    made = []
    hass, objs, removed = _hass(_entries(), made, fail_on)
    monkeypatch.setattr(ss, "_all", lambda h: ([{"entry_id": o.entry_id, "title": o.title, "conf": {**o.data, **o.options}} for o in objs.values()], dict(CLIMATE)))

    async def climate_of(h, entry_id, timeout=0):
        return f"climate.{entry_id}"
    monkeypatch.setattr(ss, "_climate_of", climate_of)
    out = {}
    conn = SimpleNamespace(send_result=lambda i, r: out.update(r=r), send_error=lambda i, c, m: out.update(e=(c, m)))
    asyncio.run(_call(ss.ws_system, hass, conn, {"id": 1, **req}))
    return out, objs, made, removed


def test_edit_updates_in_place_creates_new_and_deletes_nothing(monkeypatch):
    out, objs, made, removed = _run(monkeypatch, _req())
    assert "e" not in out, out
    r = out["r"]
    assert r["error"] is None and [d["role"] for _, d in made] == ["zone"] and made[0][1]["name"] == "PSz Iroda"
    tank = {**objs["b"].data, **objs["b"].options}
    assert tank["zone_entities"] == ["climate.z1", "climate.z2", "climate.n0"] and tank["buffer_volume_l"] == 1200.0
    assert tank["buffer_bottom_entity"] is None and tank["dhw_pump_entity"] == "input_boolean.hmv"
    assert objs["r"].options["zone_entities"] == ["climate.z1", "climate.z2", "climate.n0"]
    assert objs["z2"].options["system"] == "radiator_single"  # the bathroom left the floor circuit
    assert objs["h"].options["wood_entity"] == "binary_sensor.fust" and objs["h"].options["wood_temp_entity"] is None
    assert objs["f"].options == {}  # the floor circuit unticked: not touched, not deleted, reported
    assert [x["entry_id"] for x in r["detached"]] == ["z3"] and [x["entry_id"] for x in r["kept"]] == ["f"]
    assert removed == []


def test_edit_failure_puts_everything_back(monkeypatch):
    out, objs, made, removed = _run(monkeypatch, _req(), fail_on="r")
    r = out["r"]
    assert r["error"] and r["rolled_back"] == 1 and removed == ["n0"]
    assert objs["b"].options == {} and objs["z2"].options == {}  # the tank and the zone put back as they were


def test_edit_name_clash_only_for_new_parts(monkeypatch):
    out, *_ = _run(monkeypatch, _req(rooms=[{"name": "Hálószoba", "indoor": "sensor.x", "actuator": "switch.x", "circuits": ["radiator"]}]))
    assert out["e"][0] == "name_taken" and "PSz Hálószoba" in out["e"][1]
    out, *_ = _run(monkeypatch, {**_req(), "dry_run": True})
    assert "e" not in out and out["r"]["created"] == []


def test_wiring_and_panel():
    wz = (BASE / "wizard.py").read_text()
    assert "websocket_api.async_register_command(hass, ws_system_read)" in wz and '"house": getattr(links.get(e.entry_id), "host", None)' in wz
    wp = (BASE / "www" / "hc-wizard-panel.js").read_text(encoding="utf-8")
    for needle in ("_renderHouse()", "_openHouseTargets()", "hc_thermostat/wizard/system_read", 'data-house="', "_crumb("):
        assert needle in wp


def test_system_setup_request_in_node():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    path = (BASE / "www" / "hc-system-setup.js").as_uri()
    script = f"""
import * as S from {json.dumps(path)};
const s = {{ ...S.emptySystem(), edit: "b", ids: {{ buffer: "b", radiator: "r" }}, radiator: true, floor: false, orig: ["z1", "z2"],
  dev: {{ outdoor: "sensor.kint", top: "sensor.p1", wood_temp: "sensor.k", volume_l: 1000, base_temp: 30, wood_on_above: 65, wood_off_below: 60, wood_confirm_s: 300 }},
  rooms: [{{ entry_id: "z1", rad: true }}] }};
const r = S.request(s);
const html = new S.SystemSetup({{ _lang: "hu", _start: {{ entries: [{{ entry_id: "z1", title: "PSz Hálószoba" }}, {{ entry_id: "z2", title: "PSz Fürdő" }}, {{ entry_id: "b", title: "PSz Puffer" }}, {{ entry_id: "r", title: "PSz Radiátoros kör" }}] }} }});
html.s = {{ ...s, step: 3 }};
const sum = html.html();
html.s = {{ ...s, step: 0 }};
const st0 = html.html();
console.log(JSON.stringify({{ edit: r.edit, rooms: r.rooms, sum, st0 }}));
"""
    res = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    o = json.loads(res.stdout.strip().splitlines()[-1])
    assert o["edit"] == "b" and o["rooms"] == [{"entry_id": "z1", "name": "", "circuits": ["radiator"]}] or o["rooms"][0]["entry_id"] == "z1"
    assert "Kikerül a rendszerből" in o["sum"] and "PSz Fürdő" in o["sum"] and "Meglévő példányok" in o["sum"] and "PSz Puffer" in o["sum"]
    assert "Pufferes rendszer módosítása" in o["st0"] and 'id="sys_rad" checked disabled' in o["st0"]
