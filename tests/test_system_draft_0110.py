"""0.110.0 (M6c): a new instance from the drawing (core/system_draft.py) – what a house offers to add, and the setup
wizard's draft: heat source, system, name, room, house link, shadow mode."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_system_edit_0109 as fx  # noqa: E402
from custom_components.hc_thermostat.core import system_draft as sd  # noqa: E402
from custom_components.hc_thermostat.core.system_build import InstanceIn, RoomIn, build  # noqa: E402


def _own(plan_change=None):
    plans = copy.deepcopy(fx.FX["plans"])
    if plan_change:
        plan_change(plans["p1"])
    model = build(fx._instances(), plans)
    h = next(h for h in model.houses if h.name == "Családi ház")
    return h, plans["p1"]


def test_the_live_own_house_offers_nothing_today():
    h, plan = _own()
    assert sd.offers(h, plan) == []  # the drawn boiler and AC have their instances; no heated room is left out


def test_a_drawn_heat_pump_and_a_heated_room_with_a_heater():
    def change(p):
        p["markers"].append({"id": "hp:0", "x": 1, "y": 1})
        p["rooms"]["haloszoba"]["types"] = ["electric", "air_conditioner"]
    h, plan = _own(change)
    got = sd.offers(h, plan)
    assert {"offer": "plan_marker", "kind": "hp", "choices": ["hp"]} in got
    room = next(o for o in got if o["offer"] == "room")
    assert room["area"] == "haloszoba" and room["choices"] == ["ac", "heater"]  # no tank: no zone offered


def test_a_room_with_only_a_stove_is_not_offered():
    h, plan = _own(lambda p: p["rooms"]["haloszoba"].update(types=["uncontrolled"]))
    assert sd.offers(h, plan) == []


def test_draft_of_a_room_unit():
    h, _ = _own()
    room = next(r.name for r in h.rooms if r.id == "haloszoba")  # anonymised: named after its instance
    d = sd.draft(h, "heater", "haloszoba", {"Terrace AC"})
    assert d == {"kind": "heater", "name": f"{room} fűtő", "heat_source": "electric_heater", "system": "room_unit",
                 "area": "haloszoba", "room": room, "house_link": "e1", "start_active": False}
    assert sd.draft(h, "heater", "haloszoba", {f"{room} fűtő"})["name"] == f"{room} fűtő 2"
    assert sd.draft(h, "ac", "terasz", set(), "en")["name"].endswith(" AC")


def test_draft_of_a_boiler_takes_the_reference_room_and_the_plan_emitters():
    h, _ = _own()
    d = sd.draft(h, "boiler", None, {"Kazán"})
    assert d["heat_source"] == "onoff_boiler" and d["system"] == "radiator_single" and d["name"] == "Kazán 2"
    assert d["area"] in ("nappali", "terasz") and d["house_link"] == "e1" and d["start_active"] is False
    h2, _ = _own(lambda p: [p["rooms"][k].update(types=["floor"]) for k in ("nappali", "konyha", "hallway", "bathroom", "terasz")])
    assert sd.draft(h2, "hp", None, set())["system"] == "floor_single"


def test_draft_refuses_what_cannot_be():
    h, _ = _own()
    for kind, area in (("ac", None), ("boiler", "nope"), ("zone", "haloszoba"), ("sauna", None)):
        try:
            sd.draft(h, kind, area, set())
        except ValueError:
            continue
        raise AssertionError(f"{kind} {area} should be refused")


def test_a_zone_offered_and_drafted_in_a_buffer_house():
    tank = InstanceIn(entry_id="tank", title="Puffer", role="buffer", zone_entries=("bath",))
    bath = InstanceIn(entry_id="bath", title="Fürdő", role="zone", system="radiator_single", heat_source="external_heat",
                      rooms=(RoomIn("bath", "Fürdő", "bath", thermometers=("sensor.b",)),), leading="bath")
    plans = {"p": {"name": "Ház", "host": "tank", "areas": {"bath": "heated", "guest": "heated"},
                   "rooms": {"bath": {"types": ["radiator"]}, "guest": {"types": ["floor"]}}}}
    (h,) = build([tank, bath], plans).houses
    got = sd.offers(h, plans["p"])
    assert got == [{"offer": "room", "area": "guest", "room": "guest", "choices": ["zone"]}]
    d = sd.draft(h, "zone", "guest", set())
    assert d == {"kind": "zone", "tank": "tank", "area": "guest", "room": "guest", "rad": False, "floor": True}


def test_a_circuit_without_a_source_offers_its_editor():
    zone = InstanceIn(entry_id="z", title="Zóna", role="zone", system="radiator_single", heat_source="external_heat",
                      rooms=(RoomIn("r", "Szoba", "r"),), leading="r")
    (h,) = build([zone], {}).houses
    assert sd.offers(h, None) == [{"offer": "feed", "circuit": "zone:z", "entry": "z", "choices": ["feed"]}]
