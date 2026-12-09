"""0.103.0 (M1): the system model's Home Assistant side (system_ha.py) – instances and home plans in, the model out;
the websocket command, the summary for the diagnostics, the hand-over through hass.data."""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

RoomSpec = importlib.import_module("hc_thermostat.core.room_model").RoomSpec
sh = importlib.import_module("hc_thermostat.system_ha")
const = importlib.import_module("hc_thermostat.const")


def _raw(f):
    while hasattr(f, "__wrapped__"):
        f = f.__wrapped__
    return f


def _setup(monkeypatch, entries, plans=None, areas=None, climate=None):
    climate = climate or {}
    reg = SimpleNamespace(async_get=lambda eid: (SimpleNamespace(config_entry_id=climate[eid], platform="hc_thermostat")
                                                 if eid in climate else None))
    monkeypatch.setattr(sh, "er", SimpleNamespace(async_get=lambda hass: reg))
    monkeypatch.setattr(sh, "ar", SimpleNamespace(async_get=lambda hass: SimpleNamespace(
        async_list_areas=lambda: [SimpleNamespace(id=k, name=v) for k, v in (areas or {}).items()])))
    rooms_ha = importlib.import_module("hc_thermostat.rooms_ha")
    monkeypatch.setattr(rooms_ha, "area_id_of", lambda hass, eid: {"sensor.lite": "garage"}.get(eid))
    home_ha = importlib.import_module("hc_thermostat.home_ha")

    async def homes(hass):
        return dict(plans or {})
    monkeypatch.setattr(home_ha, "async_homes", homes)
    return SimpleNamespace(data={}, config_entries=SimpleNamespace(async_entries=lambda d=None: list(entries)))


def _entry(eid, title, data, specs=None, leading=None, loaded=True):
    rd = SimpleNamespace(room_specs=lambda: (specs or [], leading)) if specs is not None else (SimpleNamespace() if loaded else None)
    return SimpleNamespace(entry_id=eid, title=title, data=data, options={}, runtime_data=rd)


def test_model_from_entries_and_plan(monkeypatch):
    boiler = _entry("B", "Boiler HC", {"role": "standalone", "heat_source": "onoff_boiler", "system": "radiator_single",
                                      "mode": "active"},
                    [RoomSpec(key="n", name="Nappali", area="nappali", sensors=["sensor.t"], trvs=[]),
                     RoomSpec(key="h", name="Háló", area="halo", sensors=["sensor.t2"], trvs=["climate.trv"])], "n")
    lite = _entry("L", "Lite", {"role": "lite", "indoor_entity": "sensor.lite"}, loaded=False)
    hidden = _entry("X", "Not loaded", {"role": "standalone"}, loaded=False)
    plan = {"B": {"name": "Ház", "host": "B", "areas": {"nappali": "heated", "halo": "heated"},
                  "rooms": {"nappali": {"types": ["radiator"], "area_m2": 20.0}, "halo": {"types": ["radiator"]}}}}
    hass = _setup(monkeypatch, [boiler, lite, hidden], plan, {"nappali": "Nappali", "halo": "Hálószoba"})
    m = asyncio.run(sh.async_model(hass))
    names = sorted(h.name for h in m.houses)
    assert names == ["Ház", "Lite"]  # a not loaded instance (no coordinator) is left out, a Lite one is not
    h = m.house_of("B")
    assert [r.name for r in h.rooms] == ["Nappali", "Hálószoba"]
    assert next(e for e in h.emitters if e.room == "halo").trvs == ["climate.trv"]
    lite_house = m.house_of("L")
    assert lite_house.rooms[0].area == "garage" and lite_house.sources[0].kind == "onoff_boiler"


def test_lite_without_thermometer_gets_one_room(monkeypatch):
    lite = _entry("L", "Lite próba", {"role": "lite", "lite_url": "http://x/script/1/lite"}, loaded=False)
    hass = _setup(monkeypatch, [lite])
    (h,) = asyncio.run(sh.async_model(hass)).houses
    assert [r.name for r in h.rooms] == ["Lite próba"] and h.circuits[0].rooms == [h.rooms[0].id]


def test_central_zones_by_climate_entity(monkeypatch):
    central = _entry("C", "Kazán", {"role": "central", "heat_source": "onoff_boiler",
                                    "zone_entities": ["climate.z1", "climate.unknown"]}, [], None)
    z1 = _entry("Z1", "Zóna 1", {"role": "zone", "system": "floor_zones"},
                [RoomSpec(key="r", name="Fürdő", area="furdo", sensors=["sensor.f"])], "r")
    hass = _setup(monkeypatch, [central, z1], climate={"climate.z1": "Z1"})
    m = asyncio.run(sh.async_model(hass))
    (h,) = m.houses
    zc = next(c for c in h.circuits if c.entry_id == "Z1")
    assert zc.sources == ["src:C"]
    assert [e.kind for e in h.emitters] == ["floor"]


def test_ws_summary_and_handover(monkeypatch):
    boiler = _entry("B", "Boiler HC", {"role": "standalone", "heat_source": "onoff_boiler", "system": "radiator_single"},
                    [RoomSpec(key="n", name="Nappali", area="nappali", sensors=["sensor.secret_thermometer"])], "n")
    hass = _setup(monkeypatch, [boiler])
    registered = []
    monkeypatch.setattr(sh.websocket_api, "async_register_command", lambda hass, cmd: registered.append(cmd))
    sh.async_setup_system_model(hass)
    assert registered == [sh.ws_system_get, sh.ws_system_preview, sh.ws_system_apply, sh.ws_system_draft]  # 0.109.0 (M6b): + the editor; 0.110.0: + the draft
    assert hass.data[const.SYSTEM_MODEL_KEY] is sh.async_model
    out = {}
    conn = SimpleNamespace(send_result=lambda i, r: out.update(r=r))
    asyncio.run(_raw(sh.ws_system_get)(hass, conn, {"id": 1, "type": "hc_thermostat/system/get"}))
    assert out["r"]["version"] == 1 and out["r"]["houses"][0]["sources"][0]["kind"] == "onoff_boiler"
    brief = hass.data[f"{const.SYSTEM_MODEL_KEY}_summary"](asyncio.run(sh.async_model(hass)), "B")
    assert brief["sources"] == [{"kind": "onoff_boiler", "driven": True, "charges": False, "room_unit": False}]
    assert brief["circuits"][0]["kind"] == "direct" and brief["rooms"] == 1
    text = str(brief)
    assert "Nappali" not in text and "secret" not in text and "Boiler" not in text  # no names, no entity ids
    assert hass.data[f"{const.SYSTEM_MODEL_KEY}_summary"](asyncio.run(sh.async_model(hass)), "nope") is None


def test_model_never_raises(monkeypatch):
    hass = _setup(monkeypatch, [])
    monkeypatch.setattr(sh, "build", lambda *a, **k: 1 / 0)
    assert asyncio.run(sh.async_model(hass)).houses == []
