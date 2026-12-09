"""0.78.2 (security review L1/L2): what the setup wizard's websocket commands take – the same as the panel's pickers
and the options flow's fields offer, nothing more.

The panel narrows every picker to the domains that fit (a relay: switch / input_boolean, a flow target: number /
input_number, ...) and the options flow gives every number its range; the websocket commands themselves took any
JSON before: an actuator could be a `lock.*` or a `light.*`, a cycle a string or NaN, a list any length. They are
admin only, so this is no privilege matter – it keeps a malformed request from making an instance that fails on
load or drives something it should not.
"""

from __future__ import annotations

import math
import re

from .const import (CONF_ACTUATOR, CONF_BOILER_POWER, CONF_COIL, CONF_DEMAND, CONF_DISCHARGE, CONF_ENERGY_FACTOR,
                    CONF_EXTERNAL, CONF_FAN, CONF_FLAME, CONF_FLOOR, CONF_FLOW, CONF_HEAT_ENABLE, CONF_HEAT_ENERGY,
                    CONF_HP_DEFROST, CONF_HP_DHW, CONF_INDOOR, CONF_OUTDOOR, CONF_POWER_AVAILABLE, CONF_PRESENCE,
                    CONF_RETURN, CONF_ROOMS, CONF_TARGET_SOURCE, CONF_WINDOWS)

ENTITY_ID = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
MAX_LIST = 50  # entities in one multiple field, rooms / circuits in one request
MAX_NAME = 100  # a name, a prefix, a home name

_T = ("sensor",)
_RELAY = ("switch", "input_boolean")
_FLAG = ("binary_sensor", "sensor", "switch", "input_boolean")
# wizard/apply: key -> (allowed domains, multiple)
ENTITY_DOMAINS: dict[str, tuple[tuple[str, ...], bool]] = {
    CONF_INDOOR: (_T, False), CONF_OUTDOOR: (("sensor", "weather"), False),
    CONF_ACTUATOR: (_RELAY, False), CONF_EXTERNAL: (("climate",), False), "assist_climate": (("climate",), False),
    CONF_FLAME: (("binary_sensor",), False), CONF_BOILER_POWER: (_T, False), CONF_HEAT_ENERGY: (_T, False),
    CONF_FLOW: (("number", "input_number"), False), CONF_HEAT_ENABLE: (_RELAY, False),
    CONF_WINDOWS: (("binary_sensor",), True),
    CONF_PRESENCE: (("person", "binary_sensor", "sensor", "input_select"), True),
    CONF_ROOMS: (_T, True), CONF_FLOOR: (_T, False),
    CONF_TARGET_SOURCE: (("climate", "number", "input_number"), False),
    CONF_HP_DEFROST: (_FLAG, False), CONF_HP_DHW: (_FLAG, False),
    CONF_POWER_AVAILABLE: (("binary_sensor", "switch", "input_boolean"), False),
    CONF_DISCHARGE: (("switch", "input_boolean", "fan"), False), CONF_FAN: (("fan",), False),
    CONF_COIL: (_T, False), CONF_RETURN: (_T, False),
    CONF_DEMAND: (("binary_sensor", "input_boolean", "switch"), False),
}

_TIME = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d(:[0-5]\d)?$")
# wizard/apply settings: key -> (low, high) for numbers, "time", "bool", or a tuple of allowed strings
SETTING_RULES: dict[str, object] = {
    "cycle_s": (300, 7200), "min_on_s": (0, 3600), "min_off_s": (0, 3600), "keep_alive_s": (0, 600),
    "power_idle_w": (0, 500), "power_burn_w": (0, 5000), "boiler_power_kw": (0, 100), CONF_ENERGY_FACTOR: (0.01, 100),
    "target_home": (5, 30), "target_night": (5, 30), "target_away": (5, 30), "target_cool": (20, 30),
    "night_start": "time", "night_end": "time", "curve_slope": (0.1, 4), "flow_max": (25, 90), "flow_min": (15, 50),
    "room_tolerance": (0, 5), "ac_min_change_s": (120, 3600), "floor_max": (0, 40), "hp_min_on_s": (300, 7200),
    "hp_min_off_s": (120, 3600), "onoff_hysteresis": (0.1, 2), "floor_temper": "bool", "floor_temper_offset": (0, 8),
    "floor_temper_night": (0, 30), "floor_fallback": "bool", "floor_covering": "covering", "floor_probe": "probe",
    "valve_delay_s": (0, 1800),
}


class Invalid(ValueError):
    """A request value that does not fit; args[0] is the key."""


def entity(value, domains: tuple[str, ...], key: str) -> str:
    if not isinstance(value, str) or not ENTITY_ID.match(value) or value.split(".", 1)[0] not in domains:
        raise Invalid(key)
    return value


def entities(value, domains: tuple[str, ...], key: str) -> list[str]:
    items = value if isinstance(value, list) else [value]
    if len(items) > MAX_LIST:
        raise Invalid(key)
    return [entity(v, domains, key) for v in items]


def check_entities(ents: dict) -> dict:
    """The wizard's entities, every one in a domain its field allows (unknown keys are dropped by the caller)."""
    out = {}
    for key, value in ents.items():
        domains, multiple = ENTITY_DOMAINS.get(key, ((), False))
        out[key] = entities(value, domains, key) if multiple else entity(value, domains, key)
    return out


def number(value, lo: float, hi: float, key: str) -> float:
    if isinstance(value, bool):
        raise Invalid(key)
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise Invalid(key) from None
    if not math.isfinite(v) or not lo <= v <= hi:
        raise Invalid(key)
    return v


def check_settings(sets: dict) -> dict:
    from .core.floor import COVERINGS, PROBES
    out = {}
    for key, value in sets.items():
        rule = SETTING_RULES.get(key)
        if isinstance(rule, tuple):
            out[key] = number(value, rule[0], rule[1], key)
        elif rule == "time":
            if not isinstance(value, str) or not _TIME.match(value):
                raise Invalid(key)
            out[key] = value
        elif rule == "bool":
            if not isinstance(value, bool):
                raise Invalid(key)
            out[key] = value
        elif rule in ("covering", "probe"):
            allowed = ("none",) + tuple(COVERINGS) if rule == "covering" else tuple(PROBES)
            if value not in allowed:
                raise Invalid(key)
            out[key] = value
        else:
            raise Invalid(key)
    return out


def text(value, key: str, max_len: int = MAX_NAME) -> str:
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > max_len:
        raise Invalid(key)
    return value


# --- wizard/system ----------------------------------------------------------------------------------------------------
_SYS_BUFFER = {"top": _T, "upper": _T, "lower": _T, "bottom": _T, "charge": ("sensor", "input_number"),
               "relay": _RELAY, "dhw_pump": _FLAG, "dhw_temp": _T, "dhw_heater": _FLAG}
_SYS_HP = {"running": ("sensor", "binary_sensor", "climate", "switch"), "switch": ("switch", "input_boolean", "climate"),
           "target": ("number", "input_number", "climate")}
_SYS_OUT = ("number", "input_number", "climate")


def _opt_entities(d: dict, spec: dict, where: str) -> None:
    for k, domains in spec.items():
        if d.get(k):
            entity(d[k], domains, f"{where}.{k}")


def check_system(msg: dict) -> None:
    """wizard/system: raises Invalid(key) on the first value that does not fit."""
    text(msg.get("home_name"), "home_name")
    text(msg.get("prefix"), "prefix")
    entity(msg.get("outdoor"), ("sensor", "weather"), "outdoor")
    buf = msg.get("buffer")
    if not isinstance(buf, dict):
        raise Invalid("buffer")
    _opt_entities(buf, _SYS_BUFFER, "buffer")
    for k, (lo, hi) in (("volume_l", (0, 20000)), ("base_temp", (10, 50))):
        if buf.get(k) is not None:
            number(buf[k], lo, hi, f"buffer.{k}")
    hp, wood = msg.get("heat_pump"), msg.get("wood")
    for name, d in (("heat_pump", hp), ("wood", wood)):
        if d is not None and not isinstance(d, dict):
            raise Invalid(name)
    if hp:
        _opt_entities(hp, _SYS_HP, "heat_pump")
    if wood:
        _opt_entities(wood, {"signal": _FLAG, "temp": _T}, "wood")
        for k, (lo, hi) in (("wood_on_above", (30, 95)), ("wood_off_below", (25, 90)), ("wood_confirm_s", (0, 3600))):
            if wood.get(k) is not None:
                number(wood[k], lo, hi, f"wood.{k}")
    circuits, rooms = msg.get("circuits") or [], msg.get("rooms") or []
    if not isinstance(circuits, list) or len(circuits) > MAX_LIST:
        raise Invalid("circuits")
    if not isinstance(rooms, list) or len(rooms) > MAX_LIST:
        raise Invalid("rooms")
    for c in circuits:
        if not isinstance(c, dict):
            raise Invalid("circuits")
        _opt_entities(c, {"output": _SYS_OUT, "pump": _FLAG, "flow": _T}, "circuit")
        for k, (lo, hi) in (("circuit_slope", (0.1, 4)), ("circuit_shift", (-10, 10)),
                            ("circuit_flow_min", (15, 60)), ("circuit_flow_max", (20, 90))):
            if c.get(k) is not None:
                number(c[k], lo, hi, f"circuit.{k}")
    for r in rooms:
        if not isinstance(r, dict) or not isinstance(r.get("circuits") or [], list):
            raise Invalid("rooms")
        if r.get("entry_id") is not None and not isinstance(r["entry_id"], str):
            raise Invalid("room.entry_id")
        text(r.get("name"), "room.name")
        _opt_entities(r, {"indoor": _T, "actuator": _RELAY}, "room")
        if r.get("valve_delay_s") is not None:
            number(r["valve_delay_s"], 0, 1800, "room.valve_delay_s")


def existing_zone_ok(hass, entry_id: str, domain: str) -> bool:
    """wizard/system: a room given as an existing instance must be an HC instance that can be a zone (not a central
    boiler, a buffer, a circuit or a heat pump coordination – nor another integration's entry)."""
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != domain:
        return False
    return {**entry.data, **entry.options}.get("role", "standalone") in ("standalone", "zone")


# --- 0.95.0: the home plan (hc_thermostat/home/save) -------------------------------------------------------------
_AREA_ID = re.compile(r"^[A-Za-z0-9_\-]{1,100}$")


def check_home(plan) -> dict:
    """The plan the home setup sends: its shape and sizes (core/home_plan.parse_plan cleans the values)."""
    from .core import home_plan as hp
    if not isinstance(plan, dict):
        raise Invalid("plan")
    out = {"name": text(plan.get("name"), "name"), "host": plan.get("host") or None}
    if out["host"] is not None and not (isinstance(out["host"], str) and re.match(r"^[A-Za-z0-9_]{1,64}$", out["host"])):
        raise Invalid("host")
    areas = plan.get("areas") or {}
    if not isinstance(areas, dict) or len(areas) > hp.MAX_AREAS:
        raise Invalid("areas")
    for k, v in areas.items():
        if not _AREA_ID.match(str(k)) or v not in hp.AREA_STATES:
            raise Invalid(f"areas.{k}")
    out["areas"] = dict(areas)
    od = plan.get("outdoor_area")
    if od is not None and not (isinstance(od, str) and _AREA_ID.match(od)):
        raise Invalid("outdoor_area")
    out["outdoor_area"] = od
    devices = plan.get("devices") or {}
    if not isinstance(devices, dict) or len(devices) > hp.MAX_DEVICES:
        raise Invalid("devices")
    for k, v in devices.items():
        if not ENTITY_ID.match(str(k)) or v not in hp.ROLES:
            raise Invalid(f"devices.{k}")
    out["devices"] = dict(devices)
    rooms = plan.get("rooms") or {}
    if not isinstance(rooms, dict) or len(rooms) > hp.MAX_AREAS:
        raise Invalid("rooms")
    clean = {}
    for k, r in rooms.items():
        if not _AREA_ID.match(str(k)) or not isinstance(r, dict):
            raise Invalid(f"rooms.{k}")
        types = r.get("types") or []
        if not isinstance(types, list) or any(t not in hp.HEATING_TYPES for t in types):
            raise Invalid(f"rooms.{k}.types")
        room = {"types": list(types)}
        for key, (lo, hi) in (("area_m2", hp.AREA_LIMITS), ("height_m", hp.HEIGHT_LIMITS)):
            if r.get(key) not in (None, ""):
                room[key] = number(r.get(key), lo, hi, f"rooms.{k}.{key}")
        rects = r.get("rects")  # 0.97.0: the floor plan
        if rects is not None:
            if not isinstance(rects, list) or len(rects) > hp.MAX_RECTS:
                raise Invalid(f"rooms.{k}.rects")
            clean_r = []
            for q in rects:
                if not isinstance(q, list) or len(q) != 4:
                    raise Invalid(f"rooms.{k}.rects")
                x, y = (number(v, 0, hp.PLAN_MAX_M, f"rooms.{k}.rects") for v in q[:2])
                w, d = (number(v, hp.RECT_MIN_M, hp.PLAN_MAX_M, f"rooms.{k}.rects") for v in q[2:])
                clean_r.append([x, y, w, d])
            room["rects"] = clean_r
        clean[k] = room
    out["rooms"] = clean
    ops = plan.get("openings")  # 0.101.0: doors and windows (core/home_plan.parse_openings cleans the values)
    if ops is not None:
        if not isinstance(ops, list) or len(ops) > hp.MAX_OPENINGS:
            raise Invalid("openings")
        for i, o in enumerate(ops):
            if not isinstance(o, dict) or o.get("kind") not in hp.OPENING_KINDS or o.get("ori") not in ("h", "v") \
                    or o.get("dir") not in (1, -1) or not (isinstance(o.get("room"), str) and _AREA_ID.match(o["room"])) \
                    or not (o.get("to") is None or (isinstance(o["to"], str) and _AREA_ID.match(o["to"]))):
                raise Invalid(f"openings.{i}")
            for k, lo, hi in (("x", 0, hp.PLAN_MAX_M), ("y", 0, hp.PLAN_MAX_M), ("w", *hp.OPENING_W), ("h", *hp.OPENING_H)):
                number(o.get(k), lo, hi, f"openings.{i}.{k}")
            if o.get("sill") is not None:
                number(o.get("sill"), *hp.SILL_LIMITS, f"openings.{i}.sill")
        out["openings"] = list(ops)
    if plan.get("wall_m") not in (None, ""):  # 0.100.0: the wall between two rooms on the plan
        out["wall_m"] = number(plan.get("wall_m"), *hp.WALL_LIMITS, "wall_m")
    # 0.98.0: the picture (a new one comes as a data URL, at most IMAGE_MAX_B) and the markers
    img = plan.get("image")
    if img is not None:
        if not isinstance(img, dict):
            raise Invalid("image")
        data = img.get("data")
        if data is not None and not (isinstance(data, str) and len(data) <= IMAGE_MAX_B * 4 // 3 + 64
                                     and re.match(r"^data:image/(webp|png|jpeg);base64,", data)):
            raise Invalid("image.data")
        out["image"] = dict(img)
    marks = plan.get("markers")
    if marks is not None:
        if not isinstance(marks, list) or len(marks) > hp.MAX_MARKERS:
            raise Invalid("markers")
        out["markers"] = list(marks)
    return out


IMAGE_MAX_B = 3_000_000  # a picture, after the panel made it at most 2000 px wide
