"""0.109.0 (M6b): editing the system on its drawing (core/system_edit.py) – on the anonymised live houses (the
developer's own house, the buffer reference house, the flat, the Lite trial): no edit changes nothing, each edit
changes only its own setting and the drawing rebuilt from the new settings shows exactly that edit; a live instance
or HC Lite is never changed (decision A); the home plan can be edited everywhere."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from custom_components.hc_thermostat.core import system_edit as se
from custom_components.hc_thermostat.core.system_build import InstanceIn, RoomIn, build

FX = json.loads((Path(__file__).parent / "data" / "system_m1_houses.json").read_text(encoding="utf-8"))


def _instances():
    return [InstanceIn(**{**i, "rooms": tuple(RoomIn(**{**r, "thermometers": tuple(r["thermometers"]),
                                                        "trvs": tuple(r["trvs"]), "windows": tuple(r["windows"])})
                                              for r in i["rooms"]),
                          "zone_entries": tuple(i["zone_entries"]), "feeds_from": tuple(i["feeds_from"])})
            for i in FX["instances"]]


def _conf(m: InstanceIn) -> dict:
    """The settings an instance of the fixture stands for (zone thermostats as climate.<entry id>)."""
    c = {"role": m.role, "mode": m.mode, "heat_source": m.heat_source, "system": m.system, "control": m.control}
    if m.role == "circuit":
        c["circuit_kind"] = m.circuit_kind
        c["circuit_buffer"] = m.feeds_from[0] if m.feeds_from else None
    if m.role == "hp_coord":
        c["hp_buffer"] = m.feeds_from[0] if m.feeds_from else None
    if m.role in ("central", "buffer", "circuit"):
        c["zone_entities"] = [f"climate.{z}" for z in m.zone_entries]
    if m.charger:
        c["boiler_entity"] = "switch.charger"
    return {k: v for k, v in c.items() if v is not None}


def _setup():
    ins = _instances()
    confs = {m.entry_id: _conf(m) for m in ins}
    zone_entity = {m.entry_id: f"climate.{m.entry_id}" for m in ins if m.role == "zone"}
    entry_of = {v: k for k, v in zone_entity.items()}
    return ins, confs, zone_entity, entry_of, build(ins, FX["plans"])


def _run(edits, confs=None):
    ins, c0, zone_entity, entry_of, model = _setup()
    confs = confs or c0
    res = se.plan_edits(model, confs, zone_entity, FX["plans"], edits, None, entry_of)
    after = build(se.instances_after(ins, res.settings, entry_of), {**FX["plans"], **res.plans})
    return res, model, after


def _house(model, name):
    return next(h for h in model.houses if h.name == name)


def _codes(items):
    return [b["code"] for b in items]


def test_no_edit_changes_nothing():
    res, model, after = _run([])
    assert res.ok and res.settings == {} and res.plans == {} and res.plan_rows == []
    assert asdict(model) == asdict(after)


def test_a_live_instance_or_lite_is_not_changed():
    res, *_ = _run([{"op": "source_kind", "entry": "e1", "value": "modulating_boiler"}])  # Boiler HC, live
    assert _codes(res.blocks) == ["live"] and res.settings == {}
    assert "árnyék módba" in res.blocks[0]["text_hu"]
    res, *_ = _run([{"op": "system", "entry": "e13", "value": "radiator_single"}])  # the flat, live
    assert _codes(res.blocks) == ["live"]
    res, *_ = _run([{"op": "source_kind", "entry": "e12", "value": "modulating_boiler"}])  # HC Lite
    assert _codes(res.blocks) == ["lite"]


def test_zone_system_changes_only_its_setting_and_the_drawing_shows_it():
    res, model, after = _run([{"op": "system", "entry": "e3", "value": "floor_single"}])
    assert res.ok and res.settings == {"e3": {"system": "floor_single"}} and res.before == {"e3": {"system": "radiator_single"}}
    b, a = _house(model, "Referenciaház"), _house(after, "Referenciaház")
    zb = next(c for c in b.circuits if c.id == "zone:e3")
    za = next(c for c in a.circuits if c.id == "zone:e3")
    assert zb.system == "radiator_single" and za.system == "floor_single"
    # everything else of the house is the same
    assert [asdict(c) for c in a.circuits if c.id != "zone:e3"] == [asdict(c) for c in b.circuits if c.id != "zone:e3"]
    assert [asdict(s) for s in a.sources] == [asdict(s) for s in b.sources]
    assert asdict(_house(after, "Családi ház")) == asdict(_house(model, "Családi ház"))


def test_a_control_that_would_not_work_blocks():
    ins, confs, *_ = _setup()
    confs = {**confs, "e3": {**confs["e3"], "control": "curve"}}
    res, *_ = _run([{"op": "system", "entry": "e3", "value": "floor_single"}], confs)
    assert _codes(res.blocks) == ["control"] and "beállításban válts vezérlést" in res.blocks[0]["text_hu"]


def test_mixing_circuit_kind():
    res, model, after = _run([{"op": "system", "entry": "e9", "value": "floor"}])
    assert res.settings == {"e9": {"circuit_kind": "floor"}}
    assert next(c for c in _house(after, "Referenciaház").circuits if c.id == "mix:e9").system == "floor"
    res, *_ = _run([{"op": "system", "entry": "e9", "value": "wall"}])
    assert _codes(res.blocks) == ["value"]


def test_moving_a_zone_from_one_mixing_circuit_to_the_other():
    # e3 hangs on the tank (e8) and the radiator circuit (e9); now: the tank and the floor circuit (e10)
    res, model, after = _run([{"op": "zone_feed", "entry": "e3", "value": ["e8", "e10"]}])
    assert res.ok
    assert set(res.settings) == {"e9", "e10"}
    assert "climate.e3" not in res.settings["e9"]["zone_entities"]
    assert res.settings["e10"]["zone_entities"] == ["climate.e6", "climate.e7", "climate.e3"]
    z = next(c for c in _house(after, "Referenciaház").circuits if c.id == "zone:e3")
    assert z.parents == ["mix:e10"]
    # taking it off every feeder leaves it without a source – the drawing says so
    res, model, after = _run([{"op": "zone_feed", "entry": "e3", "value": []}])
    assert set(res.settings) == {"e8", "e9"}
    assert "circuit_no_source" in [n.code for n in _house(after, "Referenciaház").notes
                                   if "zone:e3" in n.refs]


def test_a_zone_feeder_must_be_in_the_same_house_and_feed_zones():
    res, *_ = _run([{"op": "zone_feed", "entry": "e3", "value": ["e1"]}])  # a standalone boiler does not list zones
    assert _codes(res.blocks) == ["role"] and res.settings == {}


def test_heat_pump_tank_and_its_checks():
    res, *_ = _run([{"op": "tank", "entry": "e11", "value": "e3"}])  # a zone is no tank
    assert _codes(res.blocks) == ["value"]
    res, *_ = _run([{"op": "tank", "entry": "e11", "value": "e8"}])  # the same tank: nothing to do
    assert res.ok and res.settings == {}


def test_source_kind_needs_a_role_with_a_source():
    res, *_ = _run([{"op": "source_kind", "entry": "e8", "value": "pellet_boiler"}])  # a tank without a charger
    assert _codes(res.blocks) == ["role"]
    ins, confs, *_ = _setup()
    confs = {**confs, "e8": {**confs["e8"], "boiler_entity": "switch.charger"}}
    res, *_ = _run([{"op": "source_kind", "entry": "e8", "value": "pellet_boiler"}], confs)
    assert res.ok and res.settings == {"e8": {"heat_source": "pellet_boiler"}}
    assert "timing" in _codes(res.warns)


def test_the_home_plan_is_editable_on_a_live_house():
    res, model, after = _run([{"op": "room_heated", "plan": "p1", "area": "kamra", "value": True},
                              {"op": "room_types", "plan": "p1", "area": "kamra", "value": ["electric"]}])
    assert res.ok and res.settings == {} and list(res.plans) == ["p1"]
    assert [r["what"] for r in res.plan_rows] == ["heated", "types"]
    kamra = next(r for r in _house(after, "Családi ház").rooms if r.id == "kamra")
    assert kamra.heated and kamra.plan_types == ["electric"]
    assert FX["plans"]["p1"]["areas"]["kamra"] == "unheated"  # the stored plan is not touched by a preview
    # a room HC heats, marked unheated: allowed, with a word on it
    res, *_ = _run([{"op": "room_heated", "plan": "p1", "area": "nappali", "value": False}])
    assert res.ok and _codes(res.warns) == ["still_controlled"]
    res, *_ = _run([{"op": "room_types", "plan": "p1", "area": "nappali", "value": ["lava"]}])
    assert _codes(res.blocks) == ["value"]
    res, *_ = _run([{"op": "room_heated", "plan": "p1", "area": "courtyard", "value": True}])  # outdoors
    assert _codes(res.blocks) == ["no_area"]


def test_unknown_things_block():
    res, *_ = _run([{"op": "paint", "entry": "e3"}, {"op": "system", "entry": "nope", "value": "floor_single"},
                    {"op": "room_heated", "plan": "nope", "area": "x", "value": True}])
    assert _codes(res.blocks) == ["unknown_op", "unknown", "no_plan"]
