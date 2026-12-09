"""0.105.0 (M3) – the defaults that depend on the heat source and the hydraulic system: safety defaults, the first
timing, the starting curve. Moved here from core/matrix.py (the designer's control matrix), so every body of HC – the
integration's coordinator, hcd, the settings – builds an instance's settings from the same values without the
designer. Pure tables; core/matrix.py re-exports the names.
"""

from __future__ import annotations

ROOM_SOURCES = ("air_conditioner", "electric_heater", "storage_heater")  # units in the room itself, no water loop
ELECTRIC_SOURCES = ("electric_heater", "electric_boiler", "storage_heater")  # may run on controlled power
FLOOR_SYSTEMS = frozenset({"floor_single", "floor_zones"})
_FLOOR = FLOOR_SYSTEMS


def floor_system(system: str | None) -> bool:
    """Floor heating, water or electric (floor tempering, floor fallback)."""
    return system in _FLOOR


def electric_floor(system: str | None, source: str | None) -> bool:
    """An electric heating mat or cable under the floor: relay control, floor limit required."""
    return source == "electric_heater" and system in _FLOOR


def default_curve(system: str, source: str) -> dict:
    """Starting curve: steeper for radiators, flat and low for floor heating."""
    floor = system in _FLOOR
    return {"curve_slope": 0.5 if floor else 1.4, "flow_max": 45.0 if floor else (55.0 if source == "heat_pump" else 75.0),
            "flow_min": 22.0 if floor else 25.0, "heat_pump": source == "heat_pump"}


def default_timing(system: str, source: str | None = None) -> dict[str, float]:
    """Editable starting values; slow floors get long cycles."""
    if electric_floor(system, source):  # a mat warms faster than a water floor, but a screed still evens out slowly
        return {"cycle_s": 1800.0, "min_on_s": 300.0, "min_off_s": 300.0}
    if system in _FLOOR:
        return {"cycle_s": 3600.0, "min_on_s": 900.0, "min_off_s": 900.0}
    if source == "pellet_boiler" and system != "fan_coil":  # ignition 10–15 min, burn-out after the stop
        return {"cycle_s": 3600.0, "min_on_s": 2700.0, "min_off_s": 1200.0}
    if system == "fan_coil":  # a motorised valve and a fan: quick, but the valve deserves some rest
        return {"cycle_s": 900.0, "min_on_s": 180.0, "min_off_s": 180.0}
    if source in ("district_heating", "external_heat") and system not in _FLOOR:  # zone valve: long, calm cycles
        return {"cycle_s": 1800.0, "min_on_s": 600.0, "min_off_s": 300.0}
    if system == "room_unit":  # an electric heater warms up in seconds; a relay or plug still deserves some rest
        return {"cycle_s": 600.0, "min_on_s": 120.0, "min_off_s": 120.0}
    return {"cycle_s": 900.0, "min_on_s": 300.0, "min_off_s": 300.0}


def source_defaults(system: str | None, source: str | None) -> dict:
    """Safety defaults that depend on the heat source; an explicit setting of the instance always wins."""
    out: dict = {}
    if source == "electric_heater":
        out["sensor_lost_demand"] = 0.0  # no indoor reading: an electric heater does not heat blind
        # 0.78.2 (security review M2): the local guard stops a run after 2 h (then min_off) – an electric heater has
        # no limit thermostat of its own to stop a stale or wrong reading
        out["guard_max_on_s"] = 7200.0
    if electric_floor(system, source):
        out.update(floor_max=27.0, floor_required=True)
    elif system in _FLOOR:
        out["floor_max"] = 29.0  # a water floor: the usual surface limit; acts only with a floor sensor
    if system in _FLOOR:
        # 0.52.1 (simulator, slab house): a regulated room on a screed shows one thermometer value for hours (near
        # the target up to 17 h; while it warms up at full power, up to 5.3 h), and the heat of the last two hours
        # before a lowering arrives after it
        out.update(frozen_band=1.0, frozen_after_h=8.0, pre_change_s=7200.0)
        # 0.69.0: a screed keeps giving heat for hours – the catch-up waits 2 h before the whole cycle
        out["catchup_after_s"] = 7200.0
    if system == "fan_coil":
        out["fan_coil"] = True  # the fan follows the valve's demand
    if source == "heat_pump" and system != "fan_coil":
        out["heat_pump"] = True  # long runs (hp_min_on_s / hp_min_off_s) in curve and on/off control
    return out


def min_cycle_s(valve_delay_s: float, min_on_s: float, min_off_s: float) -> float:
    """0.48.1: the shortest cycle a run with a valve delay can give useful heat in (a shorter one gives none or
    only full cycles)."""
    return max(0.0, valve_delay_s) + max(0.0, min_on_s) + max(0.0, min_off_s)


def fit_cycle(cycle_s: float, valve_delay_s: float, min_on_s: float, min_off_s: float) -> float:
    """0.48.1: a cycle too short for its valve delay is lengthened to 1.5 × the shortest, in whole 5 minutes."""
    if valve_delay_s <= 0 or cycle_s >= min_cycle_s(valve_delay_s, min_on_s, min_off_s):
        return cycle_s
    need = 1.5 * min_cycle_s(valve_delay_s, min_on_s, min_off_s)
    return float(-(-need // 300) * 300)


def timing_advice(system: str | None, cycle_s: float, valve_delay_s: float, min_on_s: float) -> dict | None:
    """0.69.0 (a tester's 5-min thermoelectric valves on 15-min cycles): with a valve delay, a cycle under six delays
    loses too much of every run to the opening; a suggestion – longer for a floor."""
    if valve_delay_s <= 0:
        return None
    floor = system in _FLOOR
    want = max(3600.0 if floor else 1800.0, 6 * valve_delay_s)
    want = float(-(-want // 300) * 300)
    want_on = max(min_on_s, 2 * valve_delay_s)
    if cycle_s >= 6 * valve_delay_s and min_on_s >= 2 * valve_delay_s:
        return None
    return {"cycle_s": want if cycle_s < 6 * valve_delay_s else cycle_s, "min_on_s": want_on,
            "lost_pct": round(100 * valve_delay_s / cycle_s), "floor": floor}
