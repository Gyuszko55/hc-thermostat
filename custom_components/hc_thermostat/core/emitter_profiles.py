"""0.104.0 (M2c) – heat emitter profiles: what a hydraulic system (core/matrix.py SYSTEMS) means for the rooms' heat
emitters, and the floor rules of an instance, in one place of the heat emitters module.

- `profile(system)` – the emitters a system has (radiator, floor, fan coil, a room unit), whether it is a floor
  (floor limit, tempering, fallback, long cycles), zoned, with TRV heads;
- `floor_limit_of(cfg)` / `floor_limit_from(cfg)` / `temper_offset_of(cfg)` – the floor limit in effect and the
  tempering offset of an instance's settings (core/floor.py's rules). Until 0.104 these were properties of HcConfig,
  which made the common model depend on the floor; now the model is plain settings and the emitter module reads them.

Information and rules only; the supervisor's behaviour is unchanged (tests/test_replay_golden.py).
"""

from __future__ import annotations

from dataclasses import dataclass

from .floor import floor_limit, temper_offset


@dataclass(frozen=True)
class EmitterProfile:
    system: str
    kinds: tuple[str, ...]  # core/system.py EMITTER_KINDS of the rooms on this system
    floor: bool = False  # a floor slab (water or electric): floor limit, tempering, fallback, long cycles
    zones: bool = False  # zone valves on a manifold
    trv: bool = False  # TRV heads in the rooms
    room_unit: bool = False  # the heater sits in the room (AC, electric heater, storage heater): no water loop


PROFILES: dict[str, EmitterProfile] = {
    "radiator_single": EmitterProfile("radiator_single", ("radiator",)),
    "radiator_trv": EmitterProfile("radiator_trv", ("radiator",), trv=True),
    "radiator_zones": EmitterProfile("radiator_zones", ("radiator",), zones=True),
    "floor_single": EmitterProfile("floor_single", ("floor",), floor=True),
    "floor_zones": EmitterProfile("floor_zones", ("floor",), floor=True, zones=True),
    "mixed_no_circuit": EmitterProfile("mixed_no_circuit", ("radiator", "floor")),
    "mixed_rtl": EmitterProfile("mixed_rtl", ("radiator", "floor")),
    "mixed_mixing": EmitterProfile("mixed_mixing", ("radiator", "floor")),
    "room_unit": EmitterProfile("room_unit", (), room_unit=True),
    "fan_coil": EmitterProfile("fan_coil", ("fan_coil",)),
}


def profile(system: str | None) -> EmitterProfile:
    """The profile of a system; an unknown or missing one: radiators, nothing special."""
    return PROFILES.get(system or "", EmitterProfile(str(system or ""), ("radiator",)))


def floor_limit_of(cfg) -> float:
    """The floor limit in effect: floor_max, else by the covering and the probe (0.37.0), else 27 °C electric /
    29 °C water."""
    return floor_limit(cfg.floor_max, cfg.floor_covering, cfg.floor_probe, cfg.floor_required)[0]


def floor_limit_from(cfg) -> str:
    """Where the floor limit comes from: manual | covering | electric | water."""
    return floor_limit(cfg.floor_max, cfg.floor_covering, cfg.floor_probe, cfg.floor_required)[1]


def temper_offset_of(cfg) -> float:
    """How much warmer than the room the floor is kept while tempering (by the covering when not set)."""
    return temper_offset(cfg.floor_temper_offset, cfg.floor_covering)
