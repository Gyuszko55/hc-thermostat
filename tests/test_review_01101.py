"""0.110.1: the external review of v0.110.0 – each point that was true, with the case that showed it.

1. A System tab edit of an instance with two or more rooms failed (the rooms, a list of dicts, were sorted).
2. A value the System tab (or the options menu's control change) wrote into the options silently undid what the setup
   wizard wrote into the data later – the options win when the settings are read.
3. A mixing circuit's / heat pump's tank could be one of another house.
4. The info list showed the heat source and system of the data only.
5. A plan that does not pass its check was found only after the instances were saved.
"""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_system_edit_0109 as fx  # noqa: E402
import test_system_ha_0109 as fha  # noqa: E402
from custom_components.hc_thermostat.core import system_edit as se  # noqa: E402
from custom_components.hc_thermostat.core.system_build import InstanceIn, build  # noqa: E402

sh = importlib.import_module("hc_thermostat.system_ha")
wz = importlib.import_module("hc_thermostat.wizard")
info = importlib.import_module("hc_thermostat.info")


def _rooms(n):
    return [{"key": f"r{i}", "name": f"R{i}", "sensors": [f"sensor.t{i}"], "heated": True} for i in range(n)]


def test_1_an_instance_with_several_rooms_can_be_edited():
    ins, confs, ze, eo, model = fx._setup()
    for n in (1, 2, 5):
        c = {k: dict(v) for k, v in confs.items()}
        c["e3"]["rooms"] = _rooms(n)
        c["e3"]["presence_entities"] = ["person.b", "person.a"]
        res = se.plan_edits(model, c, ze, fx.FX["plans"], [{"op": "system", "entry": "e3", "value": "floor_single"}],
                            None, eo)
        assert res.ok and res.settings == {"e3": {"system": "floor_single"}}  # only what the edit set
    assert se._same(["a", "b"], ["b", "a"]) and not se._same(_rooms(2), list(reversed(_rooms(2))))


def test_3_a_tank_of_another_house_is_refused():
    ins = fx._instances() + [InstanceIn(entry_id="tb", title="Másik puffer", role="buffer")]
    model = build(ins, fx.FX["plans"])
    assert {h.id for h in model.houses if any(i.entry_id == "tb" for i in h.instances)} != \
           {h.id for h in model.houses if any(i.entry_id == "e11" for i in h.instances)}
    confs = {m.entry_id: fx._conf(m) for m in ins}
    res = se.plan_edits(model, confs, {}, fx.FX["plans"], [{"op": "tank", "entry": "e11", "value": "tb"}])
    assert [b["code"] for b in res.blocks] == ["other_house"] and res.settings == {}


def test_5_a_bad_plan_stops_the_save_before_anything_is_written(monkeypatch):
    hass, updated, pushed, plans_saved = fha._hass(monkeypatch, plan_check={"p1": "rooms"})
    pre = fha._call(sh.ws_system_preview, hass, {"edits": fha.EDITS})["r"]
    out = fha._call(sh.ws_system_apply, hass, {"edits": fha.EDITS, "token": pre["token"]})
    assert out["e"][0] == "invalid_plan" and not updated and not pushed and not plans_saved


def test_2_the_wizard_wins_over_an_older_option(monkeypatch):
    entry = SimpleNamespace(entry_id="e", domain="hc_thermostat", title="Boiler HC",
                            data={"name": "Boiler HC", "role": "standalone", "heat_source": "onoff_boiler",
                                  "system": "radiator_single", "control": "tpi", "mode": "shadow"},
                            options={"heat_source": "heat_pump", "system": "floor_single", "control": "pid",
                                     "cycle_s": 1200})
    updated = {}

    def update(e, **kw):
        updated.update(kw)
    monkeypatch.setattr(wz, "excluded_climates", lambda hass, *a: set())
    monkeypatch.setattr(wz, "wizard_rooms", lambda *a, **k: None)
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda e: None), config=SimpleNamespace(language="hu"),
                           config_entries=SimpleNamespace(async_entries=lambda d=None: [entry],
                                                          async_get_entry={"e": entry}.get, async_update_entry=update))
    out = fha._call(wz.ws_apply, hass, {"entry_id": "e", "name": "Boiler HC", "heat_source": "modulating_boiler",
                                        "system": "radiator_trv", "control": "tpi",
                                        "entities": {"indoor_entity": "sensor.t", "actuator_entity": "switch.b"},
                                        "settings": {}})
    assert out.get("r", {}).get("created") is False, out
    merged = {**updated["data"], **updated["options"]}
    assert (merged["heat_source"], merged["system"], merged["control"]) == ("modulating_boiler", "radiator_trv", "tpi")
    assert updated["options"]["cycle_s"] == 1200  # the other options stay


def test_4_the_info_list_reads_the_options_too(monkeypatch):
    e = SimpleNamespace(entry_id="e", title="Zóna", data={"role": "zone", "heat_source": "external_heat",
                                                          "system": "radiator_single"},
                        options={"system": "floor_single"})
    monkeypatch.setattr(info, "_loaded", lambda hass: [e])
    monkeypatch.setattr(info, "house_links", lambda hass: {})
    monkeypatch.setattr(info, "_trvs", lambda hass, e: [])
    monkeypatch.setattr(info, "_rooms_brief", lambda hass, e: [])
    monkeypatch.setattr(info, "_house_brief", lambda links, eid: {})
    out = {}
    conn = SimpleNamespace(send_result=lambda i, r: out.update(r=r))
    fha._raw(info.ws_info_list)(SimpleNamespace(), conn, {"id": 1})
    assert out["r"][0]["system"] == "floor_single" and out["r"][0]["heat_source"] == "external_heat"
