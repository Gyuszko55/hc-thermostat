"""0.110.0 (M6c) – a new HC instance from the drawing: what the drawing offers to add, and a draft of the instance for
the setup wizard (decision A of 2026-12-09: the wizard is filled from the drawing – no second form). Pure: no Home
Assistant; system_ha.py adds the thermometer of the room and hands the draft to the panel.

Offers per house (`offers`):
- `plan_marker`: the home plan shows a boiler / heat pump / AC that no instance drives → a new standalone instance;
- `room`: a heated room on the plan that no instance controls → an AC or an electric heater in it (by its heating
  types on the plan), or a zone of the house's buffer system (its rooms are added in the buffer system setup);
- `feed`: a circuit without a heat source → its editor (M6b).

A draft (`draft`) is a standalone instance in shadow mode with its heat source, its emitter system, its name, its room
and its house (`house_link` = the house's host instance, core/house.py rule 2); the outputs are always picked by the
user. A zone draft names the buffer tank whose setup gets the room.
"""

from __future__ import annotations

from .matrix import ROOM_SOURCES
from .system import BUFFER_TANK, House

KINDS = ("boiler", "hp", "ac", "heater", "zone")
SOURCE_OF = {"boiler": "onoff_boiler", "hp": "heat_pump", "ac": "air_conditioner", "heater": "electric_heater"}
MARKER_KIND = {"boiler": "boiler", "hp": "hp", "acin": "ac"}  # the plan's marker ids (core/system_build.py PLAN_MARKERS)
MARKER_SOURCES = {"boiler": ("onoff_boiler", "modulating_boiler", "electric_boiler", "pellet_boiler"),
                  "hp": ("heat_pump",), "ac": ("air_conditioner",)}
NAMES = {"boiler": ("Kazán", "Boiler"), "hp": ("Hőszivattyú", "Heat pump"), "ac": ("{room} klíma", "{room} AC"),
         "heater": ("{room} fűtő", "{room} heater")}
WATER_TYPES = ("radiator", "floor", "wall", "fan_coil")


def _tank(h: House) -> str | None:
    return next((s.entry_id for s in h.sources if s.kind == BUFFER_TANK and s.entry_id), None)


def offers(h: House, plan: dict | None) -> list[dict]:
    out: list[dict] = []
    drawn = {str(mk.get("id", "")).split(":")[0] for mk in (plan or {}).get("markers") or []}
    for marker, kind in MARKER_KIND.items():
        if marker in drawn and not any(s.kind in MARKER_SOURCES[kind] for s in h.sources):
            out.append({"offer": "plan_marker", "kind": kind, "choices": [kind]})
    tank = _tank(h)
    for r in h.rooms:
        if not (r.heated and r.area and r.plan_types) or r.controlled_by or r.zone_of:
            continue
        types = set(r.plan_types)
        choices = (["ac"] if "air_conditioner" in types else []) + \
                  (["heater"] if types & {"electric", "storage_heater"} else []) + \
                  (["zone"] if tank and types & set(WATER_TYPES) else [])
        if choices:
            out.append({"offer": "room", "area": r.id, "room": r.name, "choices": choices})
    for c in h.circuits:
        if not c.sources and not c.parents and c.entry_id:
            out.append({"offer": "feed", "circuit": c.id, "entry": c.entry_id, "choices": ["feed"]})
    return out


def _system(h: House, kind: str, area: str | None) -> str:
    if SOURCE_OF.get(kind) in ROOM_SOURCES:
        return "room_unit"
    rooms = [r for r in h.rooms if r.heated and (area is None or r.id == area)]
    floor = sum("floor" in r.plan_types for r in rooms)
    radiator = sum("radiator" in r.plan_types for r in rooms)
    if floor and radiator:
        return "mixed_no_circuit"
    return "floor_single" if floor > radiator else "radiator_single"


def _unique(name: str, taken: set[str]) -> str:
    if name.casefold() not in {t.casefold() for t in taken}:
        return name
    n = 2
    while f"{name} {n}".casefold() in {t.casefold() for t in taken}:
        n += 1
    return f"{name} {n}"


def draft(h: House, kind: str, area: str | None, taken: set[str], lang: str = "hu") -> dict:
    """The setup wizard's starting values for a new instance (ValueError: not a kind / a room unit without a room /
    a zone without a tank)."""
    if kind not in KINDS:
        raise ValueError("kind")
    room = next((r for r in h.rooms if r.id == area), None) if area else None
    if area and room is None:
        raise ValueError("area")
    if kind == "zone":
        tank = _tank(h)
        if tank is None or room is None:
            raise ValueError("zone")
        types = set(room.plan_types)
        return {"kind": "zone", "tank": tank, "area": room.id, "room": room.name,
                "rad": "radiator" in types or not types & {"floor"}, "floor": "floor" in types}
    source = SOURCE_OF[kind]
    if source in ROOM_SOURCES and room is None:
        raise ValueError("area")
    hu, en = NAMES[kind]
    name = (hu if lang.startswith("hu") else en).format(room=room.name if room else "").strip()
    if room is None:  # a whole-house source: its room is the house's reference room, when there is one
        room = next((r for r in h.rooms if r.leading_for), None)
    return {"kind": kind, "name": _unique(name, taken), "heat_source": source, "system": _system(h, kind, area),
            "area": room.id if room else None, "room": room.name if room else None, "house_link": h.id,
            "start_active": False}
