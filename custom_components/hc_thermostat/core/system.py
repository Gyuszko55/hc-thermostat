"""0.103.0 (M1) – the system model: what one house's heating is made of, in one shape for every module.

    heat sources ──▶ circuits / zones ──▶ rooms ──▶ heat emitters

- a **source** makes heat (an on/off or modulating boiler, a heat pump, an AC, an electric heater, a wood boiler) or
  stores it (a buffer tank); `charges` names the tank a source heats, `room` the room a source sits in when it heats
  the room directly (an AC, an electric heater – no water loop);
- a **circuit** carries the heat to rooms: `direct` (one instance's own loop), `zone` (a room zone on a manifold, a
  central boiler or a tank), `mixing` (a mixing circuit on a tank); `sources` and `parents` (the mixing circuits a
  zone hangs on) say where its heat comes from;
- a **room** is a Home Assistant area (or an instance's own room when it has none);
- an **emitter** gives the heat to a room: radiator, floor, fan coil, AC indoor unit, electric heater, a stove HC
  never switches (`controlled` False).

The model is built from today's settings and the home plan (core/system_build.py) and is information only: nothing
reads it to decide or switch. Pure data – no Home Assistant, no logic beyond the JSON form.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

MODEL_VERSION = 1

# source kinds beyond core/matrix.py SOURCES
BUFFER_TANK = "buffer_tank"
WOOD_BOILER = "wood_boiler"

DIRECT, ZONE, MIXING = "direct", "zone", "mixing"
CIRCUIT_KINDS = (DIRECT, ZONE, MIXING)

EMITTER_KINDS = ("radiator", "floor", "wall", "fan_coil", "air_conditioner", "electric", "storage_heater",
                 "uncontrolled", "other")

INFO, WARN = "info", "warn"


@dataclass
class Source:
    id: str
    kind: str
    name: str = ""
    entry_id: str | None = None  # the HC instance that drives it (None: HC only knows of it)
    charges: str | None = None  # the tank (source id) this source heats
    room: str | None = None  # the room (room id) a room unit heats directly
    from_plan: bool = False  # only drawn on the home plan, no instance


@dataclass
class Circuit:
    id: str
    kind: str
    name: str = ""
    entry_id: str | None = None
    sources: list[str] = field(default_factory=list)  # source ids
    parents: list[str] = field(default_factory=list)  # circuit ids (a zone on mixing circuits)
    rooms: list[str] = field(default_factory=list)  # room ids
    system: str | None = None  # core/matrix.py SYSTEMS, or the mixing circuit's kind


@dataclass
class Room:
    id: str
    name: str = ""
    area: str | None = None  # Home Assistant area id
    heated: bool = True
    area_m2: float | None = None
    height_m: float | None = None
    controlled_by: list[str] = field(default_factory=list)  # entry ids that heat it
    leading_for: list[str] = field(default_factory=list)  # entry ids it is the leading (reference) room of
    measured_by: list[str] = field(default_factory=list)  # entry ids that only measure it
    zone_of: list[str] = field(default_factory=list)  # entry ids it is the separate zone (behind a door) of
    thermometers: list[str] = field(default_factory=list)
    trvs: list[str] = field(default_factory=list)
    windows: list[str] = field(default_factory=list)
    plan_types: list[str] = field(default_factory=list)  # heating types on the home plan


@dataclass
class Emitter:
    id: str
    kind: str
    room: str
    circuit: str | None = None  # circuit id; None for a room unit or a plan-only emitter
    source: str | None = None  # source id of a room unit
    controlled: bool = True
    trvs: list[str] = field(default_factory=list)
    from_plan: bool = False


@dataclass
class Note:
    code: str
    level: str
    text_hu: str
    text_en: str
    refs: list[str] = field(default_factory=list)  # ids of sources / circuits / rooms / instances


@dataclass
class Instance:
    entry_id: str
    title: str
    role: str
    mode: str = "shadow"


@dataclass
class House:
    id: str  # the host instance's entry id
    name: str
    instances: list[Instance] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    circuits: list[Circuit] = field(default_factory=list)
    rooms: list[Room] = field(default_factory=list)
    emitters: list[Emitter] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    plan: str | None = None  # the home plan's id, when there is one


@dataclass
class SystemModel:
    houses: list[House] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"version": MODEL_VERSION, "houses": [asdict(h) for h in self.houses]}

    def house_of(self, entry_id: str) -> House | None:
        return next((h for h in self.houses if any(i.entry_id == entry_id for i in h.instances)), None)
