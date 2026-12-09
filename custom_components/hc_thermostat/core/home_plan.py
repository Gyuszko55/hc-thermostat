"""0.95.0 – the home plan: what the home is, before anything is controlled.

The home setup (HC setup panel, "Home: areas, devices, rooms") describes a home in three steps:

1. areas: every Home Assistant area is `heated` (a room HC may heat), `unheated` (a room of the home without heating
   – a store room: drawn, counted in the floor area and the heat loss, never controlled) or `out` (not part of this
   home). One outdoor area may be the source of the outside thermometer. An area another home already has is taken.
2. devices: per area the heating-related entities with a role (room thermometer, humidity, TRV head, switch / valve,
   floor thermometer, radiator surface thermometer, power meter, window / door, presence). Each one is offered with a
   suggestion and, when it is not ticked, the reason (a fridge, a freezer, a plant sensor, a thermometer on a radiator,
   a TRV's own thermometer, a reading no room has, an entity another HC instance already drives).
3. rooms: per room the heating types (several, independent of each other; `uncontrolled` is a tiled stove or a
   fireplace HC never switches but has to know about), the floor area (m²) and the ceiling height (m). Always stored
   metric; the panel shows feet when Home Assistant is set to US customary units.

The plan is information: it never changes how an instance controls. Pure logic here (parsing, role suggestions);
Home Assistant glue in home_ha.py, the store is `hc_thermostat.homes`.
"""

from __future__ import annotations

import re

HEATED, UNHEATED, OUT = "heated", "unheated", "out"
AREA_STATES = (HEATED, UNHEATED, OUT)

HEATING_TYPES = ("radiator", "floor", "wall", "fan_coil", "air_conditioner", "electric", "storage_heater",
                 "uncontrolled", "other")
UNCONTROLLED = "uncontrolled"  # a tiled stove, a fireplace: heat HC does not switch

ROLES = ("temperature", "humidity", "trv", "switch", "floor_temp", "radiator_temp", "power", "window", "presence")

M_PER_FT = 0.3048
M2_PER_FT2 = M_PER_FT * M_PER_FT
AREA_LIMITS = (0.5, 1000.0)  # m² of one room
HEIGHT_LIMITS = (1.8, 10.0)  # m
DEFAULT_HEIGHT = 2.6
MAX_AREAS = 200
MAX_DEVICES = 1000
MAX_NAME = 100
# 0.97.0: the floor plan – per room up to MAX_RECTS rectangles [x, y, width, depth] in metres on its floor
MAX_RECTS = 6
PLAN_MAX_M = 200.0
RECT_MIN_M = 0.3
WALL_LIMITS = (0.0, 0.6)  # 0.100.0: m between two rooms on the plan (one for the home)
# 0.101.0: doors and windows on the plan's walls
OPENING_KINDS = ("door", "window")
MAX_OPENINGS = 120
OPENING_W = (0.3, 6.0)
OPENING_H = (0.3, 4.0)
SILL_LIMITS = (0.0, 3.0)
# 0.98.0: the home's picture – its four corners (the plan's back-left, back-right, front-right, front-left) as
# fractions of the picture, and the markers on it in plan metres
MAX_MARKERS = 120
IMAGE_KINDS = ("webp", "png", "jpeg")
MARKER_ID = re.compile(r"^(dev:[a-z_]+\.[a-z0-9_]+|rad:[A-Za-z0-9_\-]{1,100}:\d{1,2}|stove:[A-Za-z0-9_\-]{1,100}(:\d{1,2})?"
                       r"|(boiler|acin|acout|hp):\d{1,2})$")  # 0.102.0: + boiler, AC indoor / outdoor unit, heat pump
MARKER_ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
MARKER_MARGIN_M = 10.0  # 0.102.0: an outdoor unit may stand outside the house (behind or left of it: negative)
RAD_LEN = (0.2, 5.0)  # m, a radiator's length

# --- role suggestions -----------------------------------------------------------------------------------------------
FRIDGE_WORDS = ("hűtő", "huto", "fridge", "refrigerator", "kühlschrank")
FREEZER_WORDS = ("fagyaszt", "freezer", "gefrier", "mélyhűt")
PLANT_WORDS = ("növény", "noveny", "plant", "flora", "flower", "virág", "talaj", "soil", "moisture")
RADIATOR_WORDS = ("radiátor", "radiator", "fűtőtest", "futotest", "heizkörper")
FLOOR_WORDS = ("padló", "padlo", "floor", "fußboden")
HEAD_WORDS = ("trv", "fej", "valve", "szelep", "local_temperature", "local temperature")
HEATING_WORDS = ("fűt", "futes", "futo", "heater", "heating", "heat_pump", "heatpump", "heiz", "kazán", "kazan", "boiler", "radiátor", "radiator", "konvektor", "convector", "infrapanel", "infra panel", "padló",
                 "padlo", "floor", "szelep", "valve", "kályha", "kalyha", "stove", "thermostat", "termoszt", "olajradi")
PIPE_WORDS = ("előremenő", "eloremeno", "visszatérő", "visszatero", "flow_temp", "return_temp", "cső", "pipe",
              "kazán", "kazan", "boiler", "puffer", "buffer", "hmv", "dhw")
# derived values (a template, a statistic, a filter...): not a measurement of the room
DERIVED_PLATFORMS = ("template", "statistics", "derivative", "filter", "integration", "utility_meter", "trend",
                     "threshold", "compensation", "history_stats", "powercalc")
PLANT_CLASSES = ("moisture", "conductivity", "illuminance")
WINDOW_CLASSES = ("window", "door", "opening", "garage_door")
PRESENCE_CLASSES = ("motion", "occupancy", "presence")
FRIDGE_MAX_C = 8.0  # below this a "room" thermometer is in a fridge (or a freezer below 0)
RADIATOR_MIN_C = 30.0  # above this an indoor thermometer sits on a radiator (or in the sun)


def _text(*parts) -> str:
    return " ".join(str(p or "") for p in parts).casefold()


def _has(text: str, words) -> bool:
    return any(w in text for w in words)


def _float(value) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def suggest(fact: dict) -> dict | None:
    """One entity's role in a room, whether it is ticked first, and why not.

    fact: {id, name, device_class, unit, state, device_text (device name / model), device_classes (the device_class
    set of the other entities on the same device), on_trv (the entity sits on a TRV head's device), trv (a climate that
    looks like a head), taken_by (the other HC instance that drives it), category (entity_category)}; state_c is the
    reading in °C when it is a temperature.
    Returns {role, on, why} (why: a reason code, "" when there is nothing to say) or None when the entity has nothing
    to do with heating (a light, a battery level, a configuration switch)."""
    eid = str(fact.get("id") or "")
    domain = eid.split(".", 1)[0]
    if fact.get("category") or fact.get("platform") == "hc_thermostat":  # configuration / diagnostic entities, HC's own
        return None
    dc = str(fact.get("device_class") or "")
    words = _text(eid, fact.get("name"), fact.get("device_text"))
    own = _text(eid, fact.get("name"))
    dev_classes = set(fact.get("device_classes") or ())
    plant = bool(dev_classes & set(PLANT_CLASSES)) or _has(words, PLANT_WORDS)
    taken = fact.get("taken_by")
    derived = fact.get("platform") in DERIVED_PLATFORMS
    if domain == "climate":
        if fact.get("hc"):
            return None
        if taken:
            return {"role": "trv", "on": False, "why": "taken"}
        return {"role": "trv", "on": True, "why": ""} if fact.get("trv") else {"role": "trv", "on": False, "why": "thermostat"}
    if domain == "sensor" and (dc == "temperature" or fact.get("unit") in ("°C", "°F")):
        c = _float(fact.get("state_c"))
        if fact.get("outdoor"):
            return {"role": "temperature", "on": False, "why": "outdoor"}
        if _has(words, FREEZER_WORDS):
            return {"role": "temperature", "on": False, "why": "freezer"}
        if _has(words, FRIDGE_WORDS):
            return {"role": "temperature", "on": False, "why": "fridge"}
        if plant:
            return {"role": "temperature", "on": False, "why": "plant"}
        if derived:
            return {"role": "temperature", "on": False, "why": "derived"}
        if _has(own, PIPE_WORDS):
            return {"role": "temperature", "on": False, "why": "pipe"}
        if c is not None and c < FRIDGE_MAX_C:
            return {"role": "temperature", "on": False, "why": "cold"}
        if fact.get("on_trv") or _has(own, HEAD_WORDS):
            return {"role": "temperature", "on": False, "why": "head"}
        if _has(own, FLOOR_WORDS):
            return {"role": "floor_temp", "on": True, "why": ""}
        if _has(words, RADIATOR_WORDS):
            return {"role": "radiator_temp", "on": True, "why": "radiator_named"}
        if c is not None and c > RADIATOR_MIN_C:
            return {"role": "radiator_temp", "on": True, "why": "radiator_warm"}
        return {"role": "temperature", "on": True, "why": ""}
    if domain == "sensor" and dc == "humidity":
        if fact.get("on_trv"):
            return None
        if fact.get("outdoor"):
            return {"role": "humidity", "on": False, "why": "outdoor"}
        if plant or _has(words, FRIDGE_WORDS + FREEZER_WORDS) or derived:
            return {"role": "humidity", "on": False,
                    "why": "plant" if plant else "derived" if derived else "fridge"}
        return {"role": "humidity", "on": True, "why": ""}
    if domain == "sensor" and dc == "power":
        if "device_power" in own or "device power" in own:  # a relay's own consumption, not what it feeds
            return None
        if derived:
            return {"role": "power", "on": False, "why": "derived"}
        heat = _has(words, HEATING_WORDS)
        return {"role": "power", "on": heat, "why": "" if heat else "not_heating"}
    if domain in ("switch", "valve"):
        if fact.get("on_trv") or fact.get("on_climate") or fact.get("platform") == "adaptive_lighting":
            return None
        heat = _has(words, HEATING_WORDS)
        return {"role": "switch", "on": heat, "why": "" if heat else "not_heating"}
    if domain == "binary_sensor" and dc in WINDOW_CLASSES:
        return {"role": "window", "on": True, "why": ""}
    if domain == "binary_sensor" and dc in PRESENCE_CLASSES:
        return {"role": "presence", "on": True, "why": ""}
    return None


DEVICE_WHY = ("fridge", "freezer", "cold", "plant")


def follow_device(items: list[dict]) -> None:
    """items: [{dev (device id), role, on, why}] of one area. A device whose thermometer is in a fridge, a freezer, a plant pot
    or simply too cold takes its humidity sensor with it (it measures the same place)."""
    why = {}
    for d in items:
        if d.get("dev") and d["role"] == "temperature" and d["why"] in DEVICE_WHY:
            why.setdefault(d["dev"], d["why"])
    for d in items:
        if d.get("dev") in why and d["role"] == "humidity" and d["why"] != "used":
            d.update(on=False, why=why[d["dev"]])


def suggest_area(state_of_room: str | None, outdoor: bool, taken_by: str | None, has_heating: bool) -> str:
    """The first state of an area: a room the home already has keeps its state; outdoor and taken areas are out; an
    area with a thermometer or a TRV head is heated; the rest is out (ticked by hand)."""
    if state_of_room in AREA_STATES:
        return state_of_room
    if taken_by or outdoor:
        return OUT
    return HEATED if has_heating else OUT


# --- the stored plan ------------------------------------------------------------------------------------------------
_ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
_AREA = re.compile(r"^[A-Za-z0-9_\-]{1,100}$")


def _num(value, lo: float, hi: float) -> float | None:
    v = _float(value)
    if v is None or v <= 0:
        return None
    return round(max(lo, min(hi, v)), 2)


def parse_plan(raw) -> dict:
    """A plan from the store or the panel, cleaned: unknown keys dropped, bad values left out (lenient)."""
    raw = raw if isinstance(raw, dict) else {}
    areas = {}
    for k, v in list((raw.get("areas") or {}).items())[:MAX_AREAS] if isinstance(raw.get("areas"), dict) else ():
        if isinstance(k, str) and _AREA.match(k) and v in AREA_STATES:
            areas[k] = v
    outdoor = raw.get("outdoor_area")
    outdoor = outdoor if isinstance(outdoor, str) and _AREA.match(outdoor) and areas.get(outdoor) != HEATED else None
    devices = {}
    for k, v in list((raw.get("devices") or {}).items())[:MAX_DEVICES] if isinstance(raw.get("devices"), dict) else ():
        if isinstance(k, str) and _ENTITY.match(k) and v in ROLES:
            devices[k] = v
    rooms = {}
    for k, v in (raw.get("rooms") or {}).items() if isinstance(raw.get("rooms"), dict) else ():
        if not (isinstance(k, str) and areas.get(k) in (HEATED, UNHEATED) and isinstance(v, dict)):
            continue
        types = [t for t in dict.fromkeys(v.get("types") or []) if t in HEATING_TYPES] if isinstance(v.get("types"), list) else []
        if areas[k] == UNHEATED:
            types = [t for t in types if t == UNCONTROLLED]  # an unheated room may still have a stove
        room = {"types": types}
        if (a := _num(v.get("area_m2"), *AREA_LIMITS)) is not None:
            room["area_m2"] = a
        if (h := _num(v.get("height_m"), *HEIGHT_LIMITS)) is not None:
            room["height_m"] = h
        if (rects := parse_rects(v.get("rects"))):
            room["rects"] = rects
        rooms[k] = room
    name = str(raw.get("name") or "").strip()[:MAX_NAME]
    host = raw.get("host")
    out = {"name": name, "host": host if isinstance(host, str) and host else None, "areas": areas,
           "outdoor_area": outdoor, "devices": devices, "rooms": rooms}
    if (wall := _float(raw.get("wall_m"))) is not None and wall >= 0:  # 0 is a valid wall: rooms drawn touching
        out["wall_m"] = round(min(WALL_LIMITS[1], wall), 2)
    if (openings := parse_openings(raw.get("openings"), set(rooms))):
        out["openings"] = openings
    if (image := parse_image(raw.get("image"))):
        out["image"] = image
    if (markers := parse_markers(raw.get("markers"))):
        out["markers"] = markers
    return out


def parse_image(raw) -> dict | None:
    """0.98.0: the picture's file and its four corners (fractions of its width / height, a little outside allowed)."""
    if not isinstance(raw, dict):
        return None
    f = raw.get("file")
    if not (isinstance(f, str) and re.match(r"^[A-Za-z0-9_]{1,80}\.(webp|png|jpeg)$", f)):
        return None
    cs = raw.get("corners")
    if not (isinstance(cs, list) and len(cs) == 4):
        return None
    corners = []
    for c in cs:
        if not (isinstance(c, (list, tuple)) and len(c) == 2):
            return None
        u, v = _float(c[0]), _float(c[1])
        if u is None or v is None or not (-0.5 <= u <= 1.5 and -0.5 <= v <= 1.5):
            return None
        corners.append([round(u, 4), round(v, 4)])
    w, h = _float(raw.get("w")), _float(raw.get("h"))
    return {"file": f, "corners": corners, "w": int(w) if w and w > 0 else None, "h": int(h) if h and h > 0 else None}


def parse_markers(raw) -> list[dict]:
    """0.98.0: the markers on the picture: {id, x, y} in plan metres (a device, a radiator of a room, a stove);
    0.102.0: also a boiler, an AC unit indoors / outdoors, a heat pump – with the entity whose state it shows and a
    radiator's length; an outdoor unit may be outside the house (up to MARKER_MARGIN_M before 0)."""
    out, seen = [], set()
    for m in raw if isinstance(raw, list) else []:
        if not isinstance(m, dict) or not isinstance(m.get("id"), str) or not MARKER_ID.match(m["id"]) or m["id"] in seen:
            continue
        x, y = _float(m.get("x")), _float(m.get("y"))
        lo = -MARKER_MARGIN_M if m["id"].split(":")[0] in ("acout", "hp") else 0  # only an outdoor unit before the house
        if x is None or y is None or not (lo <= x <= PLAN_MAX_M and lo <= y <= PLAN_MAX_M):
            continue
        seen.add(m["id"])
        item = {"id": m["id"], "x": round(x, 2), "y": round(y, 2)}
        if isinstance(m.get("entity"), str) and MARKER_ENTITY.match(m["entity"]) and not m["id"].startswith("dev:"):
            item["entity"] = m["entity"]  # 0.102.0: the HA entity whose state the marker shows
        if m["id"].startswith("rad:") and (w := _float(m.get("w"))) is not None and RAD_LEN[0] <= w <= RAD_LEN[1]:
            item["w"] = round(w, 2)
        out.append(item)
        if len(out) >= MAX_MARKERS:
            break
    return out


def parse_openings(raw, rooms: set) -> list[dict]:
    """0.101.0: the doors and windows: {kind, room, to (a room or None: outdoors), ori "h"/"v", dir ±1, x, y, w, h, sill
    (a window's)} in plan metres; one of a room not in the plan is left out."""
    out = []
    for o in raw if isinstance(raw, list) else []:
        if not isinstance(o, dict) or o.get("kind") not in OPENING_KINDS or o.get("room") not in rooms:
            continue
        if o.get("ori") not in ("h", "v") or o.get("dir") not in (1, -1):
            continue
        x, y, w, h = (_float(o.get(k)) for k in ("x", "y", "w", "h"))
        if None in (x, y, w, h) or not (0 <= x <= PLAN_MAX_M and 0 <= y <= PLAN_MAX_M):
            continue
        item = {"kind": o["kind"], "room": o["room"], "to": o.get("to") if o.get("to") in rooms and o.get("to") != o["room"] else None,
                "ori": o["ori"], "dir": o["dir"], "x": round(x, 2), "y": round(y, 2),
                "w": round(min(OPENING_W[1], max(OPENING_W[0], w)), 2), "h": round(min(OPENING_H[1], max(OPENING_H[0], h)), 2)}
        if o["kind"] == "window":
            sill = _float(o.get("sill"))
            item["sill"] = round(min(SILL_LIMITS[1], max(SILL_LIMITS[0], sill if sill is not None else 0.9)), 2)
        out.append(item)
        if len(out) >= MAX_OPENINGS:
            break
    return out


def opening_words(openings: list[dict], rects: dict, words: dict) -> dict:
    """0.101.0: per room, its doors and windows in words for the picture's text: where a window is on the room (back,
    front, left, right wall) and where a door leads (no names: the room words of the plan)."""
    out = {}
    for o in openings or []:
        rs = rects.get(o["room"])
        if not rs:
            continue
        x0 = min(q[0] for q in rs); x1 = max(q[0] + q[2] for q in rs)
        y0 = min(q[1] for q in rs); y1 = max(q[1] + q[3] for q in rs)
        if o["ori"] == "h":
            side = "back" if abs(o["y"] - y0) <= abs(o["y"] - y1) else "front"
        else:
            side = "left" if abs(o["x"] - x0) <= abs(o["x"] - x1) else "right"
        if o["kind"] == "window":
            txt = f"a {o['w']:g} m window on the {side} wall"
        elif o.get("to"):
            txt = f"a door to the {words.get(o['to'], 'next room')} on the {side} wall"
        else:
            txt = f"an outside door on the {side} wall"
        out.setdefault(o["room"], []).append(txt)
    return {k: "; ".join(v) for k, v in out.items()}


def parse_rects(raw) -> list[list[float]]:
    """0.97.0: a room's rectangles, cleaned: [x, y, width, depth] in metres, on the plan (0–200 m), at least 0.3 m."""
    out = []
    for q in raw if isinstance(raw, list) else []:
        if not (isinstance(q, (list, tuple)) and len(q) == 4):
            continue
        v = [_float(x) for x in q]
        if any(x is None for x in v):
            continue
        x, y, w, d = v
        if not (0 <= x <= PLAN_MAX_M and 0 <= y <= PLAN_MAX_M and RECT_MIN_M <= w <= PLAN_MAX_M and RECT_MIN_M <= d <= PLAN_MAX_M):
            continue
        out.append([round(x, 2), round(y, 2), round(w, 2), round(d, 2)])
        if len(out) >= MAX_RECTS:
            break
    return out


def rect_area(rects) -> float:
    return round(sum(q[2] * q[3] for q in rects or []), 2)


def step_samples(points, start: float, step_s: float, n: int) -> list:
    """0.97.0: a reading held until the next one, read at start + i * step_s (i < n). points: [(timestamp, value)]
    in time order; None before the first one."""
    out, j, last = [], 0, None
    pts = sorted(p for p in points if p[1] is not None)
    for i in range(n):
        t = start + i * step_s
        while j < len(pts) and pts[j][0] <= t:
            last = pts[j][1]
            j += 1
        out.append(last)
    return out


def mean_series(series: list[list]) -> list:
    """The mean of several thermometers of one room, point by point (the missing ones left out)."""
    if not series:
        return []
    out = []
    for vals in zip(*series):
        have = [v for v in vals if v is not None]
        out.append(round(sum(have) / len(have), 2) if have else None)
    return out


def floor_area(plan: dict) -> float:
    """The home's floor area: every room of it (heated and unheated) with an area given, m²."""
    return round(sum(r.get("area_m2") or 0.0 for k, r in (plan.get("rooms") or {}).items()
                     if (plan.get("areas") or {}).get(k) in (HEATED, UNHEATED)), 1)


def problems(plan: dict) -> list[str]:
    """What keeps the plan from being saved (codes for the panel)."""
    out = []
    if not any(v == HEATED for v in plan.get("areas", {}).values()):
        out.append("no_heated")
    if not plan.get("name"):
        out.append("no_name")
    return out


# --- 0.99.0: the house's picture made by the AI Task (Gemini) -----------------------------------------------------
# What goes out: the dollhouse drawing the panel makes from the plan (walls only) and this text. Room words come from
# a fixed list – an area named after a person ("Anna's room") is just "room"; no names, devices or readings.
AI_STYLES = (
    "Bright natural daylight, soft shadows.",
    "Evening scene: warm interior lights on, dark blue sky outside, cosy glow.",
    "Architectural white scale model look: white walls and furniture, light wood floors, studio lighting.",
)
AI_PER_DAY = 5
AI_NOTE_MAX = 300
ROOM_WORDS = (  # (words in the area id / name, the English room word) – first match wins
    (("nappali", "living", "lounge", "wohn"), "living room"),
    (("háló", "halo", "bedroom", "schlaf"), "bedroom"),
    (("gyerek", "child", "kid", "nursery", "kinder"), "children's room"),
    (("dolgozó", "dolgozo", "iroda", "office", "study", "arbeits"), "study"),
    (("étkező", "etkezo", "dining", "ess"), "dining room"),
    (("konyha", "kitchen", "küche", "kuche"), "kitchen"),
    (("fürdő", "furdo", "bath", "bad"), "bathroom"),
    (("wc", "toilet", "mosdó", "mosdo"), "toilet"),
    (("előszoba", "eloszoba", "hall", "folyosó", "folyoso", "corridor", "entrance", "flur", "diele"), "hallway"),
    (("kamra", "pantry", "spájz", "spajz", "storage", "tároló", "tarolo", "abstell"), "pantry"),
    (("terasz", "terrace", "veranda", "porch", "patio", "erkély", "erkely", "balcony"), "covered terrace"),
    (("garázs", "garazs", "garage"), "garage"),
    (("kazán", "kazan", "boiler", "gépház", "gephaz", "utility", "mosókonyha", "mosokonyha", "laundry"), "utility room"),
    (("szoba", "room", "zimmer"), "room"),
)
TYPE_WORDS = {"radiator": "radiator", "floor": "underfloor heating", "wall": "wall heating", "fan_coil": "fan coil unit",
              "air_conditioner": "wall-mounted heat pump unit", "electric": "electric heater",
              "storage_heater": "storage heater", "uncontrolled": "traditional tiled stove"}


def room_word(area: str, name: str | None) -> str:
    """The room's kind in plain English from its area id and name (a fixed list; anything else is "room")."""
    text = f"{area} {name or ''}".casefold()
    for words, word in ROOM_WORDS:
        if any((w == "wc" and re.search(r"(^|[^a-z])wc([^a-z]|$)", text)) or (w != "wc" and w in text) for w in words):
            return word
    return "room"


def _where(lo: float, hi: float, size: float, ends: tuple[str, str], mid: str, end: str = " end") -> str:
    c = (lo + hi) / 2 / size if size > 0 else 0.5
    if hi - lo >= size * 0.8:
        return ""
    if c < 0.2:
        return f"at the {ends[0]}{end}"
    if c > 0.8:
        return f"at the {ends[1]}{end}"
    if c < 0.4:
        return f"towards the {ends[0]}"
    if c > 0.6:
        return f"towards the {ends[1]}"
    return mid


def image_prompt(rooms: list[dict], style: int = 0, note: str = "", with_drawing: bool = True) -> str:
    """The AI Task's instructions for the house's picture. `rooms`: [{word, state, types, rects}] of one floor (the
    drawing's); plan x runs left → right, y back → front, metres."""
    W = max((q[0] + q[2] for r in rooms for q in r["rects"]), default=0.0)
    D = max((q[1] + q[3] for r in rooms for q in r["rects"]), default=0.0)
    lines = []
    for r in sorted(rooms, key=lambda r: (min(q[0] for q in r["rects"]), min(q[1] for q in r["rects"]))):
        x0 = min(q[0] for q in r["rects"]); x1 = max(q[0] + q[2] for q in r["rects"])
        y0 = min(q[1] for q in r["rects"]); y1 = max(q[1] + q[3] for q in r["rects"])
        size = " + ".join(f"{q[2]:g} x {q[3]:g} m" for q in r["rects"])
        where = ", ".join(w for w in (_where(x0, x1, W, ("left", "right"), "in the middle"),
                                      _where(y0, y1, D, ("back", "front"), "", "")) if w)
        what = [TYPE_WORDS[t] for t in r.get("types") or [] if t in TYPE_WORDS]
        if r.get("state") == UNHEATED:
            what.append("unheated")
        lines.append(f"- {r['word']} {size}" + (f", {where}" if where else "") + (f", {', '.join(what)}" if what else "")
                     + (f"; {r['openings']}" if r.get("openings") else ""))
    text = ("Create a high-quality 3D cutaway \"dollhouse\" illustration of a single-storey home with the roof removed "
            "and the walls cut at about one metre height, seen from above.\n")
    if with_drawing:
        text += ("Use the attached drawing as the exact layout: keep the same viewpoint, the same framing, the same outer "
                 "outline, room positions, proportions and wall lines. Do not add, remove or merge rooms. In the drawing the "
                 "left of the plan is at the upper left, the right at the lower right, the back at the upper right and the "
                 "front at the lower left.\n")
        if any(r.get("openings") for r in rooms):
            text += ("The doors (brown) and windows (light blue) in the drawing's walls are where they really are; keep "
                     "them there.\n")
    text += (f"\nThe home is {W:g} x {D:g} m. Rooms (left to right, back to front):\n" + "\n".join(lines) +
             "\n\nFurnish every room realistically for its use. Show the whole home with some margin on a plain light "
             "background.\nNo text, no labels, no numbers, no people.\n"
             f"Style: {AI_STYLES[style if 0 <= style < len(AI_STYLES) else 0]}")
    note = " ".join(str(note or "").split())[:AI_NOTE_MAX]
    if note:
        text += f"\nThe owner's wish (may be in another language): {note}"
    return text


def ai_left(usage: dict | None, day: str) -> int:
    """How many pictures may still be made today (`usage`: {"day", "n"})."""
    n = usage.get("n", 0) if isinstance(usage, dict) and usage.get("day") == day else 0
    return max(0, AI_PER_DAY - int(n or 0))
