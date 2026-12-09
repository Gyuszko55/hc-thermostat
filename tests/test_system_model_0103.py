"""0.103.0 (M1): the system model (core/system.py, core/system_build.py) – one test per role template, the home
plan, the notes. Pure core, no Home Assistant."""

from __future__ import annotations

import json

from custom_components.hc_thermostat.core.system import BUFFER_TANK, WOOD_BOILER
from custom_components.hc_thermostat.core.system_build import InstanceIn, RoomIn, build


def _one(model):
    assert len(model.houses) == 1
    return model.houses[0]


def _codes(h):
    return sorted(n.code for n in h.notes)


def _ems(h, room):
    return sorted(e.kind for e in h.emitters if e.room == room)


PLAN = {"p1": {"name": "Ház", "host": "boiler", "areas": {"living": "heated", "bed": "heated", "store": "unheated"},
               "rooms": {"living": {"types": ["radiator"], "area_m2": 25.0, "height_m": 2.7},
                         "bed": {"types": ["radiator"], "area_m2": 14.0}, "store": {"types": ["uncontrolled"]}},
               "markers": [{"id": "boiler:0", "x": 1, "y": 1}]}}


def _boiler(**kw):
    base = dict(entry_id="boiler", title="Boiler", role="standalone", mode="active", heat_source="onoff_boiler",
                system="radiator_single", control="tpi", leading="living",
                rooms=(RoomIn("living", "Nappali", "living", thermometers=("sensor.t1",)),
                       RoomIn("bed", "Háló", "bed", thermometers=("sensor.t2",), trvs=("climate.trv_bed",))))
    base.update(kw)
    return InstanceIn(**base)


def test_standalone_boiler_with_plan():
    h = _one(build([_boiler()], PLAN, {"living": "Nappali", "bed": "Hálószoba", "store": "Kamra"}))
    assert h.name == "Ház" and h.plan == "p1"
    assert [(s.kind, s.entry_id) for s in h.sources] == [("onoff_boiler", "boiler")]
    (c,) = h.circuits
    assert c.kind == "direct" and c.sources == ["src:boiler"] and c.rooms == ["living", "bed"]
    assert _ems(h, "living") == ["radiator"] and _ems(h, "bed") == ["radiator"]
    assert next(e for e in h.emitters if e.room == "bed").trvs == ["climate.trv_bed"]
    store = next(r for r in h.rooms if r.id == "store")
    assert not store.heated and store.name == "Kamra"
    assert [(e.kind, e.controlled) for e in h.emitters if e.room == "store"] == [("uncontrolled", False)]
    living = next(r for r in h.rooms if r.id == "living")
    assert living.area_m2 == 25.0 and living.height_m == 2.7 and living.leading_for == ["boiler"]
    assert _codes(h) == []


def test_ac_in_the_terrace_zone_joins_the_house():
    boiler = _boiler(zone_area="terrace")
    ac = InstanceIn(entry_id="ac", title="Terrace AC", role="standalone", mode="active", heat_source="air_conditioner",
                    system="room_unit", leading="t", rooms=(RoomIn("t", "Terasz", "terrace"),))
    h = _one(build([boiler, ac], PLAN))
    s = next(s for s in h.sources if s.kind == "air_conditioner")
    assert s.room == "terrace" and s.entry_id == "ac"
    assert not any(c.entry_id == "ac" for c in h.circuits)  # a room unit has no water loop
    assert [(e.kind, e.source) for e in h.emitters if e.room == "terrace"] == [("air_conditioner", s.id)]
    terrace = next(r for r in h.rooms if r.id == "terrace")
    assert terrace.zone_of == ["boiler"] and terrace.controlled_by == ["ac"]


def test_central_boiler_with_floor_zones():
    zones = [InstanceIn(entry_id=f"z{i}", title=f"Zóna {i}", role="zone", system="floor_zones",
                        heat_source="external_heat", leading="r", rooms=(RoomIn("r", f"Szoba {i}", f"a{i}"),))
             for i in (1, 2)]
    central = InstanceIn(entry_id="c", title="Kazán", role="central", heat_source="onoff_boiler",
                         zone_entries=("z1", "z2"))
    h = _one(build([central, *zones]))
    assert h.id == "c"
    zc = [c for c in h.circuits if c.kind == "zone"]
    assert sorted(c.entry_id for c in zc) == ["z1", "z2"] and all(c.sources == ["src:c"] for c in zc)
    assert _ems(h, "a1") == ["floor"] and _ems(h, "a2") == ["floor"]
    assert _codes(h) == ["no_plan"]


def test_buffer_system_with_mixing_circuits_heat_pump_and_wood():
    zone = lambda k: InstanceIn(entry_id=k, title=k, role="zone", heat_source="external_heat", system="radiator_zones",
                                leading="r", rooms=(RoomIn("r", k, f"area_{k}"),), home_name="PSz")
    tank = InstanceIn(entry_id="tank", title="Puffer", role="buffer", zone_entries=("bath", "kid", "kitchen"),
                      home_name="PSz")
    rad = InstanceIn(entry_id="rad", title="Radiátoros kör", role="circuit", circuit_kind="radiator",
                     feeds_from=("tank",), zone_entries=("bath", "kid"), home_name="PSz")
    floor = InstanceIn(entry_id="floor", title="Padlófűtési kör", role="circuit", circuit_kind="floor",
                       feeds_from=("tank",), zone_entries=("bath", "kitchen"), home_name="PSz")
    hp = InstanceIn(entry_id="hp", title="Hőszivattyú", role="hp_coord", feeds_from=("tank",), wood=True,
                    home_name="PSz")
    h = _one(build([zone("bath"), zone("kid"), zone("kitchen"), tank, rad, floor, hp]))
    kinds = {s.kind: s for s in h.sources}
    assert set(kinds) == {BUFFER_TANK, "heat_pump", WOOD_BOILER}
    assert kinds["heat_pump"].charges == "tank:tank" and kinds[WOOD_BOILER].charges == "tank:tank"
    assert kinds[WOOD_BOILER].entry_id is None
    mix = {c.entry_id: c for c in h.circuits if c.kind == "mixing"}
    assert mix["rad"].sources == ["tank:tank"] and sorted(mix["floor"].rooms) == ["area_bath", "area_kitchen"]
    bath = next(c for c in h.circuits if c.entry_id == "bath")
    assert bath.sources == [] and sorted(bath.parents) == ["mix:floor", "mix:rad"]  # its heat comes through them
    assert _ems(h, "area_bath") == ["floor", "radiator"]
    assert _ems(h, "area_kid") == ["radiator"] and _ems(h, "area_kitchen") == ["floor"]
    assert "circuit_no_source" not in _codes(h)


def test_buffer_with_a_charging_boiler():
    tank = InstanceIn(entry_id="tank", title="Puffer", role="buffer", heat_source="pellet_boiler", charger=True)
    h = _one(build([tank]))
    chg = next(s for s in h.sources if s.kind == "pellet_boiler")
    assert chg.charges == "tank:tank" and chg.entry_id == "tank"


def test_zone_nobody_lists_has_no_source():
    z = InstanceIn(entry_id="z", title="Árva zóna", role="zone", system="radiator_zones", leading="r",
                   rooms=(RoomIn("r", "Szoba", "a"),))
    h = _one(build([z]))
    assert "circuit_no_source" in _codes(h)
    assert next(n for n in h.notes if n.code == "circuit_no_source").text_hu.startswith("Árva zóna:")


def test_lite_is_an_onoff_boiler_on_its_own_circuit():
    lite = InstanceIn(entry_id="l", title="Lite", role="lite", leading="main", rooms=(RoomIn("main", "Lite", "x"),))
    h = _one(build([lite]))
    assert [s.kind for s in h.sources] == ["onoff_boiler"]
    assert [c.kind for c in h.circuits] == ["direct"] and _ems(h, "x") == ["radiator"]


def test_plan_notes():
    plan = {"p": {"name": "Ház", "host": "ac", "areas": {"r": "heated", "s": "heated"},
                  "rooms": {"r": {"types": ["air_conditioner"]}, "s": {"types": ["radiator"]}},
                  "markers": [{"id": "boiler:0"}]}}
    ac = InstanceIn(entry_id="ac", title="Klíma", role="standalone", heat_source="air_conditioner", leading="r",
                    rooms=(RoomIn("r", "Nappali", "r"),))
    h = _one(build([ac], plan, {"s": "Háló"}))
    assert _codes(h) == ["plan_marker_unmatched", "room_not_controlled"]
    assert any("Háló" in n.text_hu for n in h.notes)


def test_heated_room_without_emitter():
    plan = {"p": {"name": "Ház", "host": "ac", "areas": {"r": "heated", "s": "heated"},
                  "rooms": {"r": {"types": []}, "s": {"types": []}}}}
    ac = InstanceIn(entry_id="ac", title="Klíma", role="standalone", heat_source="air_conditioner", leading="r",
                    rooms=(RoomIn("r", "Nappali", "r"), RoomIn("s", "Háló", "s")))
    h = _one(build([ac], plan))
    assert [n.refs for n in h.notes if n.code == "room_no_emitter"] == [["s"]]


def test_two_live_leaders_of_one_room():
    a = _boiler()
    b = _boiler(entry_id="b2", title="Második", link="boiler")
    h = _one(build([a, b], PLAN))
    assert "room_two_leaders" in _codes(h)
    b_shadow = _boiler(entry_id="b2", title="Árnyék", mode="shadow", link="boiler")
    assert "room_two_leaders" not in _codes(_one(build([a, b_shadow], PLAN)))


def test_json_and_lookup():
    m = build([_boiler()], PLAN)
    d = json.loads(json.dumps(m.as_dict()))
    assert d["version"] == 1 and d["houses"][0]["sources"][0]["kind"] == "onoff_boiler"
    assert m.house_of("boiler").id == "boiler" and m.house_of("nope") is None


def test_separate_houses_stay_separate():
    other = InstanceIn(entry_id="o", title="Másik ház", role="standalone", heat_source="electric_heater",
                       leading="r", rooms=(RoomIn("r", "Szoba", "elsewhere"),), link="own")
    m = build([_boiler(), other], PLAN)
    assert sorted(h.id for h in m.houses) == ["boiler", "o"]


# --- the developer's house and the buffer reference house, from their live settings (anonymised: entry ids e1…,
# entity ids x1…, room names left out) -----------------------------------------------------------------------------
def _real():
    from pathlib import Path
    fx = json.loads((Path(__file__).parent / "data" / "system_m1_houses.json").read_text(encoding="utf-8"))
    ins = [InstanceIn(**{**i, "rooms": tuple(RoomIn(**{**r, "thermometers": tuple(r["thermometers"]),
                                                       "trvs": tuple(r["trvs"]), "windows": tuple(r["windows"])})
                                             for r in i["rooms"]),
                         "zone_entries": tuple(i["zone_entries"]), "feeds_from": tuple(i["feeds_from"])})
           for i in fx["instances"]]
    return {h.name: h for h in build(ins, fx["plans"]).houses}


def test_real_houses_are_found():
    assert sorted(_real()) == ["Családi ház", "Lite próba", "Panellakás", "Referenciaház"]


def test_real_own_house():
    h = _real()["Családi ház"]
    assert [i.title for i in h.instances] == ["Boiler HC", "Terrace AC"]
    assert sorted(s.kind for s in h.sources) == ["air_conditioner", "onoff_boiler"]
    (c,) = h.circuits
    assert c.kind == "direct" and sorted(c.rooms) == ["bathroom", "hallway", "konyha", "nappali", "terasz"]
    assert _ems(h, "terasz") == ["air_conditioner", "radiator"]
    assert _ems(h, "nappali") == ["radiator", "uncontrolled"]
    terrace = next(r for r in h.rooms if r.id == "terasz")
    assert terrace.zone_of == ["e1"] and terrace.leading_for == ["e2"]
    assert not next(r for r in h.rooms if r.id == "kamra").heated
    assert h.notes == []  # the boiler and the AC units drawn on the plan all have their instance


def test_real_buffer_reference_house():
    h = _real()["Referenciaház"]
    assert len(h.instances) == 9 and h.instances[0].role == "buffer"
    kinds = sorted(s.kind for s in h.sources)
    assert kinds == ["buffer_tank", "heat_pump", "wood_boiler"]
    assert all(s.charges == "tank:e8" for s in h.sources if s.kind != "buffer_tank")
    mix = {c.name: c for c in h.circuits if c.kind == "mixing"}
    assert sorted(mix) == ["PSz Padlófűtési kör", "PSz Radiátoros kör"]
    assert all(c.sources == ["tank:e8"] for c in mix.values())
    bath = next(c for c in h.circuits if c.name == "PSz Fürdő")
    assert len(bath.parents) == 2 and bath.sources == []
    assert _ems(h, bath.rooms[0]) == ["floor", "radiator"]
    assert [n.code for n in h.notes] == ["no_plan"]
