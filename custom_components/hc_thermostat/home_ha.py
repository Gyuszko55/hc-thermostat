"""the home setup's Home Assistant side (core/home_plan.py holds the rules).

Websocket commands (admin only):
- hc_thermostat/home/scan  – every area with its state (heated / unheated / out, taken by another home), the
                              heating-related entities of each area with a suggested role and the reason when one is
                              not ticked, the units Home Assistant is set to, and what the heat demand needs (the
                              home's heat loss, the outside temperature now);
  (`home_id`: a saved plan, `host`: an existing home's host instance)
- hc_thermostat/home/save  – save a home's plan (the store `hc_thermostat.homes`); a plan made before its first
                              instance moves to that instance with `host`;
- hc_thermostat/home/delete – forget a plan (nothing else changes).
- hc_thermostat/home/ai_image – the house's picture made by the AI Task (Gemini) from the panel's dollhouse
                              drawing and a text from the plan; only on a button press, at most AI_PER_DAY a day.

The plan is information only: no instance controls differently because of it.
"""

from __future__ import annotations

import logging
import secrets

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.storage import Store

from .core import roles as R
from .roles_ha import require
from .const import DOMAIN
from .core import home_plan as hp
from .core.energy_rating import DESIGN_OUTDOOR
from .rooms_ha import area_id_of, hc_outdoor_sensors, is_outdoor_area, looks_like_head
from .units import state_value_c
from . import wizard_check as wc

_LOGGER = logging.getLogger(__name__)
STORE_KEY = f"{DOMAIN}.homes"
_DATA = f"{DOMAIN}_homes"
_ID = r"^[A-Za-z0-9_]{1,64}$"


async def _plans(hass) -> tuple[Store, dict]:
    if _DATA not in hass.data:
        store = Store(hass, 1, STORE_KEY)
        raw = await store.async_load() or {}
        homes = {k: hp.parse_plan(v) for k, v in (raw.get("homes") or {}).items() if isinstance(k, str)}
        hass.data[_DATA] = (store, homes)
    return hass.data[_DATA]


async def async_homes(hass) -> dict:
    """id -> plan (a copy); {} when the store cannot be read."""
    try:
        _, homes = await _plans(hass)
        return {k: dict(v) for k, v in homes.items()}
    except Exception:
        _LOGGER.debug("Home plans not readable", exc_info=True)
        return {}


async def async_check_plan(hass, plan_id: str, plan: dict) -> dict:
    """an edited plan checked as the setup saves it (KeyError: no such home, ValueError: its problems) –
    the System tab checks every plan before it writes anything."""
    _, homes = await _plans(hass)
    if plan_id not in homes:
        raise KeyError(plan_id)
    new = hp.parse_plan(plan)
    bad = hp.problems(new)
    if bad:
        raise ValueError(",".join(bad))
    return new


async def async_set_plan(hass, plan_id: str, plan: dict) -> None:
    """M6b: save an edited plan (the System tab's heated / heating types) – checked as the setup saves it."""
    new = await async_check_plan(hass, plan_id, plan)
    store, homes = await _plans(hass)
    homes[plan_id] = new
    await store.async_save({"homes": homes})


def plan_for(hass, host: str | None) -> dict | None:
    """the saved plan of the home whose host instance is `host` (the house drawing's layout); None when there
    is none or the store has not been read yet (async_setup_wizard reads it at start)."""
    data = (getattr(hass, "data", None) or {}).get(_DATA)
    if not host or not data:
        return None
    for p in data[1].values():
        if p.get("host") == host:
            return dict(p)
    return None


def plan_readings(hass, plan: dict) -> dict:
    """per room of the plan its room thermometers' reading now (°C, their mean) – so a room only the plan
    knows (no HC instance reads it) is drawn with its number, not as "not wired"."""
    out: dict[str, dict] = {}
    for eid, role in (plan.get("devices") or {}).items():
        if role != "temperature":
            continue
        try:
            a = area_id_of(hass, eid)
        except Exception:
            a = None
        if not a or (plan.get("areas") or {}).get(a) not in (hp.HEATED, hp.UNHEATED):
            continue
        st = hass.states.get(eid)
        v = state_value_c(st) if st is not None else None
        r = out.setdefault(a, {"ids": [], "vals": []})
        r["ids"].append(eid)
        if v is not None:
            r["vals"].append(v)
    return {a: {"ids": r["ids"], "temp": round(sum(r["vals"]) / len(r["vals"]), 2) if r["vals"] else None} for a, r in out.items()}


def _members(hass, host: str | None) -> list:
    """The instances of the home whose host is `host` (the info panel's house)."""
    if not host:
        return []
    from .system_ha import house_links  # the designer works it out
    links = house_links(hass)
    out = []
    for e in hass.config_entries.async_entries(DOMAIN):
        link = links.get(e.entry_id)
        if (getattr(link, "host", None) or e.entry_id) == host:
            out.append(e)
    return out


def _conf(entry) -> dict:
    return {**entry.data, **entry.options}


def _home_now(hass, members) -> tuple[dict, dict]:
    """What the home's instances use now: area -> heated / unheated, entity -> role."""
    areas: dict[str, str] = {}
    roles: dict[str, str] = {}

    def put(entity, role):
        if isinstance(entity, str) and "." in entity:
            roles.setdefault(entity, role)

    def area_of(entity):
        try:
            return area_id_of(hass, entity) if isinstance(entity, str) and entity else None
        except Exception:
            return None

    for e in members:
        conf = _conf(e)
        for r in conf.get("rooms") or []:
            if not isinstance(r, dict):
                continue
            if isinstance(r.get("area"), str) and r["area"]:
                state = hp.UNHEATED if r.get("heated") is False else hp.HEATED
                if areas.get(r["area"]) != hp.HEATED:
                    areas[r["area"]] = state
            for key, role in (("sensors", "temperature"), ("trvs", "trv"), ("windows", "window"),
                              ("presence", "presence"), ("humidity", "humidity"), ("radiators", "radiator_temp")):
                for x in r.get(key) or []:
                    put(x, role)
        for key, role in (("indoor_entity", "temperature"), ("zone_temp_entity", "temperature"),
                          ("actuator_entity", "switch"), ("floor_entity", "floor_temp"),
                          ("boiler_power_entity", "power"), ("external_climate", "trv")):
            x = conf.get(key)
            put(x, role)
            if role in ("temperature",) and (a := area_of(x)) and a not in areas:
                areas[a] = hp.HEATED
        for x in conf.get("window_entities") or []:
            put(x, "window")
    return areas, roles


_SOURCE_TYPE = {"air_conditioner": "air_conditioner", "electric_heater": "electric", "storage_heater": "storage_heater"}


def _system_types(conf: dict) -> list[str]:
    """The heating types an instance gives its rooms (from its heat source and system)."""
    if (t := _SOURCE_TYPE.get(conf.get("heat_source"))):
        return [t]
    system = str(conf.get("system") or "")
    if system.startswith("radiator"):
        return ["radiator"]
    if system.startswith("floor"):
        return ["floor"]
    if system.startswith("mixed"):
        return ["radiator", "floor"]
    if system == "fan_coil":
        return ["fan_coil"]
    return []


def _types_now(hass, members) -> dict[str, list[str]]:
    """area -> the heating types the home's instances heat it with now (several instances: all of them)."""
    out: dict[str, list[str]] = {}
    for e in members:
        conf = _conf(e)
        types = _system_types(conf)
        if not types:
            continue
        areas = [r["area"] for r in conf.get("rooms") or [] if isinstance(r, dict) and isinstance(r.get("area"), str)
                 and r["area"] and r.get("heated") is not False]
        for key in ("indoor_entity", "zone_temp_entity"):
            x = conf.get(key)
            if isinstance(x, str) and x:
                try:
                    if (a := area_id_of(hass, x)) and a not in areas:
                        areas.append(a)
                except Exception:
                    pass
        for a in areas:
            out[a] = list(dict.fromkeys(out.get(a, []) + types))
    return out


def _taken(hass, homes: dict, home_id: str | None, member_ids: set[str]) -> dict[str, str]:
    """area -> the name of the other home that has it (a saved plan, or another instance's room)."""
    out: dict[str, str] = {}
    for k, p in homes.items():
        if k == home_id or (p.get("host") and p["host"] in member_ids):
            continue
        for a, st in (p.get("areas") or {}).items():
            if st in (hp.HEATED, hp.UNHEATED):
                out.setdefault(a, p.get("name") or k)
    for e in hass.config_entries.async_entries(DOMAIN):
        if e.entry_id in member_ids:
            continue
        conf = _conf(e)
        for r in conf.get("rooms") or []:
            if isinstance(r, dict) and isinstance(r.get("area"), str) and r["area"]:
                out.setdefault(r["area"], conf.get("home_name") or e.title)
    return out


def _loss_w_k(members) -> tuple[float | None, str | None]:
    """The home's heat loss (W/K): learned by an instance, else given in its settings."""
    for e in members:
        c = getattr(e, "runtime_data", None)
        try:
            v = c.supervisor.heat_need.loss_kw_per_k
        except Exception:
            v = None
        if v:
            return round(float(v) * 1000.0, 1), "learned"
    for e in members:
        try:
            v = float(_conf(e).get("house_loss_w_k") or 0)
        except (TypeError, ValueError):
            v = 0
        if v > 0:
            return round(v, 1), "set"
    return None, None


def _outdoor_now(hass, members, plan: dict) -> float | None:
    for e in members:
        x = _conf(e).get("outdoor_entity")
        if isinstance(x, str) and (st := hass.states.get(x)) is not None:
            v = state_value_c(st)
            if v is not None:
                return round(v, 1)
    return None


def _outdoor_area(hass, members) -> str | None:
    """The area of the outside thermometer the home's instances use now."""
    for e in members:
        x = _conf(e).get("outdoor_entity")
        if isinstance(x, str) and x.startswith("sensor."):
            try:
                if a := area_id_of(hass, x):
                    return a
            except Exception:
                continue
    return None


def scan(hass, homes: dict, home_id: str | None, host: str | None) -> dict:
    plan = homes.get(home_id) if home_id else None
    if plan is None and host:
        plan = next((p for p in homes.values() if p.get("host") == host), None)
        home_id = next((k for k, p in homes.items() if p.get("host") == host), None)
    members = _members(hass, host or (plan or {}).get("host"))
    member_ids = {e.entry_id for e in members}
    now_areas, now_roles = _home_now(hass, members)
    taken = _taken(hass, homes, home_id, member_ids)
    outdoor_sensors = hc_outdoor_sensors(hass)
    ent_reg, dev_reg, area_reg = er.async_get(hass), dr.async_get(hass), ar.async_get(hass)
    floors = {}
    try:
        from homeassistant.helpers import floor_registry as fr
        floors = {f.floor_id: f.name for f in fr.async_get(hass).async_list_floors()}
    except Exception:
        floors = {}
    areas = {a.id: {"area": a.id, "name": a.name, "floor": floors.get(getattr(a, "floor_id", None)),
                    "outdoor": is_outdoor_area(hass, a.id), "taken_by": None, "devices": []}
             for a in area_reg.async_list_areas()}
    # the device facts every entity of a device shares
    dev_classes: dict[str, set] = {}
    trv_devices: set[str] = set()
    climate_devices: set[str] = set()
    for e in list(ent_reg.entities.values()):
        if not e.device_id:
            continue
        st = hass.states.get(e.entity_id)
        dc = (st.attributes.get("device_class") if st is not None else None) or e.device_class or e.original_device_class
        if dc:
            dev_classes.setdefault(e.device_id, set()).add(str(dc))
        if e.domain == "climate" and e.platform != DOMAIN:
            climate_devices.add(e.device_id)
            try:
                if looks_like_head(hass, e.entity_id):
                    trv_devices.add(e.device_id)
            except Exception:
                pass
    from .rooms_ha import climates_of_other_instances
    taken_climates = {c: t for c, t in climates_of_other_instances(hass).items()
                      if not any(c in _members_climates(m) for m in members)}
    for e in list(ent_reg.entities.values()):
        if e.disabled_by is not None or (e.hidden_by is not None and e.entity_id not in now_roles):
            continue
        area = e.area_id
        dev = dev_reg.async_get(e.device_id) if e.device_id else None
        if area is None and dev is not None:
            area = dev.area_id
        if area not in areas:
            continue
        st = hass.states.get(e.entity_id)
        attrs = st.attributes if st is not None else {}
        cat = getattr(e, "entity_category", None)
        fact = {"id": e.entity_id, "name": attrs.get("friendly_name") or e.name or e.original_name or e.entity_id,
                "device_class": attrs.get("device_class") or e.device_class or e.original_device_class,
                "unit": attrs.get("unit_of_measurement"), "state_c": state_value_c(st) if st is not None else None,
                "device_text": " ".join(str(x or "") for x in ((dev.name_by_user, dev.name, dev.model) if dev else ())),
                "device_classes": dev_classes.get(e.device_id, set()) - {str(attrs.get("device_class") or "")},
                "on_trv": e.domain != "climate" and e.device_id in trv_devices,
                "on_climate": e.domain != "climate" and e.device_id in climate_devices, "platform": e.platform,
                "trv": e.domain == "climate" and e.device_id in trv_devices,
                "hc": e.platform == DOMAIN, "taken_by": taken_climates.get(e.entity_id),
                "outdoor": e.entity_id in outdoor_sensors or areas[area]["outdoor"],
                "category": str(cat) if cat else None}
        sug = hp.suggest(fact)
        if sug is None:
            continue
        if e.entity_id in now_roles:  # what the home uses now is ticked, with the role it has
            sug = {"role": now_roles[e.entity_id], "on": True, "why": "used"}
        st_text = st.state if st is not None else None
        areas[area]["devices"].append({"id": e.entity_id, "name": str(fact["name"]), "state": st_text, "dev": e.device_id,
                                       "unit": fact["unit"], "device": dev.name_by_user or dev.name if dev else None,
                                       **sug, **({"taken_by": fact["taken_by"]} if fact["taken_by"] else {})})
    order = {r: i for i, r in enumerate(hp.ROLES)}
    out_areas = []
    for a in areas.values():
        hp.follow_device(a["devices"])
        a["devices"].sort(key=lambda d: (order.get(d["role"], 99), not d["on"], d["name"].casefold()))
        a["taken_by"] = taken.get(a["area"]) if a["area"] not in now_areas else None
        heating = any(d["on"] and d["role"] in ("temperature", "trv") for d in a["devices"])
        a["suggest"] = hp.suggest_area(now_areas.get(a["area"]), a["outdoor"], a["taken_by"], heating)
        out_areas.append(a)
    out_areas.sort(key=lambda a: (a["outdoor"], str(a["floor"] or ""), a["name"].casefold()))
    units = getattr(hass.config, "units", None)
    imperial = str(getattr(units, "length_unit", "")) in ("mi", "ft", "in", "yd")
    loss, loss_src = _loss_w_k(members)
    host_e = next((m for m in members if m.entry_id == host), members[0] if members else None)
    name = (plan or {}).get("name") or (next((_conf(m).get("home_name") for m in members if _conf(m).get("home_name")), None)
                                         or (host_e.title if host_e else ""))
    return {"id": home_id, "host": host or (plan or {}).get("host"), "name": name, "plan": plan,
            "members": [{"entry_id": m.entry_id, "title": m.title} for m in members],
            "areas": out_areas, "units": "imperial" if imperial else "metric",
            "loss_w_k": loss, "loss_source": loss_src, "outdoor_now": _outdoor_now(hass, members, plan or {}),
            "design_outdoor": DESIGN_OUTDOOR, "types_now": _types_now(hass, members), "outdoor_suggest": _outdoor_area(hass, members),
            **_ai_offer(hass, host or (plan or {}).get("host"), members, home_id),
            "rating_area_m2": next((float(_conf(m).get("house_area_m2") or 0) for m in members
                                    if float(_conf(m).get("house_area_m2") or 0) > 0), None)}


def _members_climates(entry) -> set[str]:
    conf = _conf(entry)
    out = set(conf.get("room_trvs") or [])
    for r in conf.get("rooms") or []:
        if isinstance(r, dict):
            out.update(x for x in r.get("trvs") or [] if isinstance(x, str))
    if isinstance(conf.get("external_climate"), str):
        out.add(conf["external_climate"])
    return out


@require(R.SETTINGS)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): "hc_thermostat/home/scan",
                                  vol.Optional("home_id"): vol.Any(vol.Match(_ID), None),
                                  vol.Optional("host"): vol.Any(vol.Match(_ID), None)})
@websocket_api.async_response
async def ws_home_scan(hass: HomeAssistant, connection, msg) -> None:
    homes = await async_homes(hass)
    await _ai_load(hass)
    try:
        connection.send_result(msg["id"], scan(hass, homes, msg.get("home_id"), msg.get("host")))
    except Exception as err:  # a registry surprise must not leave the panel waiting
        _LOGGER.exception("Home scan failed")
        connection.send_error(msg["id"], "scan_failed", str(err))


@require(R.SETTINGS)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): "hc_thermostat/home/save",
                                  vol.Optional("home_id"): vol.Any(vol.Match(_ID), None),
                                  vol.Required("plan"): dict})
@websocket_api.async_response
async def ws_home_save(hass: HomeAssistant, connection, msg) -> None:
    try:
        raw = wc.check_home(msg["plan"])
    except wc.Invalid as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    store, homes = await _plans(hass)
    old = msg.get("home_id")
    prev_plan = (homes.get(old) if old else None) or (homes.get(raw.get("host")) if raw.get("host") else None)
    prev_img = (prev_plan or {}).get("image")
    # a new picture comes as data (written below, once the home has its key); without data the one saved
    # before stays (its corners may have moved); no picture in the request: it was taken off
    img = raw.get("image")
    new_image = img.get("data") if isinstance(img, dict) else None
    if isinstance(img, dict):
        if new_image:
            raw["image"] = {**img, "file": "pending.webp"}
        elif prev_img:
            raw["image"] = {**img, "file": prev_img["file"]}
        else:
            raw.pop("image")
    plan = hp.parse_plan(raw)
    bad = hp.problems(plan)
    if bad:
        connection.send_error(msg["id"], "invalid", ",".join(bad))
        return
    if plan["host"] and hass.config_entries.async_get_entry(plan["host"]) is None:
        connection.send_error(msg["id"], "invalid", "host")
        return
    # one plan per home: keyed by its host instance; a plan made before its first instance has an id of its own
    new_id = plan["host"] or (old if old and old in homes else f"home_{secrets.token_hex(4)}")
    if new_image and plan.get("image"):
        try:
            plan["image"]["file"] = await hass.async_add_executor_job(_write_image, hass, new_id, new_image)
        except ValueError as err:
            connection.send_error(msg["id"], "invalid", f"image: {err}")
            return
    if prev_img and (plan.get("image") or {}).get("file") != prev_img["file"]:  # replaced or taken off: the old file goes
        await hass.async_add_executor_job(_remove_image, hass, prev_img["file"])
    if old and old != new_id:
        homes.pop(old, None)
    for k in [k for k, p in homes.items() if k != new_id and plan["host"] and p.get("host") == plan["host"]]:
        homes.pop(k)
    homes[new_id] = plan
    await store.async_save({"homes": homes})
    connection.send_result(msg["id"], {"id": new_id, "floor_area_m2": hp.floor_area(plan)})


@require(R.SETTINGS)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): "hc_thermostat/home/delete", vol.Required("home_id"): vol.Match(_ID)})
@websocket_api.async_response
async def ws_home_delete(hass: HomeAssistant, connection, msg) -> None:
    store, homes = await _plans(hass)
    found = homes.pop(msg["home_id"], None) is not None
    if found:
        await store.async_save({"homes": homes})
    connection.send_result(msg["id"], {"deleted": found})


@require(R.VIEW)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): "hc_thermostat/home/list"})
@websocket_api.async_response
async def ws_home_list(hass: HomeAssistant, connection, msg) -> None:
    """The saved plans: id, name, host, how many rooms (heated / unheated) and the floor area."""
    homes = await async_homes(hass)
    connection.send_result(msg["id"], [
        {"id": k, "name": p.get("name") or k, "host": p.get("host"),
         "heated": sum(1 for v in p.get("areas", {}).values() if v == hp.HEATED),
         "unheated": sum(1 for v in p.get("areas", {}).values() if v == hp.UNHEATED),
         "floor_area_m2": hp.floor_area(p)} for k, p in homes.items()])


# --- the home's picture ----------------------------------------------------------------------------------
IMAGE_DIR = "hc_thermostat"
_MAGIC = {"webp": (b"RIFF", 8, b"WEBP"), "png": (b"\x89PNG", None, None), "jpeg": (b"\xff\xd8\xff", None, None)}


def _kind(data: bytes) -> str | None:
    for kind, (head, off, tag) in _MAGIC.items():
        if data.startswith(head) and (off is None or data[off:off + len(tag)] == tag):
            return kind
    return None


def _write_image(hass, key: str, data_url: str) -> str:
    """Decode, check (a real picture, not too big) and write it as <config>/hc_thermostat/home_<key>.<kind>."""
    import base64
    import os
    try:
        data = base64.b64decode(data_url.split(",", 1)[1], validate=True)
    except Exception as err:
        raise ValueError("not base64") from err
    if len(data) > wc.IMAGE_MAX_B:
        raise ValueError("too big")
    kind = _kind(data)
    if kind is None:
        raise ValueError("not a picture")
    folder = hass.config.path(IMAGE_DIR)
    os.makedirs(folder, exist_ok=True)
    name = f"home_{key}.{kind}"
    for old in os.listdir(folder):  # one picture per home
        if old.startswith(f"home_{key}.") and old != name:
            os.remove(os.path.join(folder, old))
    tmp = os.path.join(folder, name + ".tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, os.path.join(folder, name))
    return name


def _remove_image(hass, name: str) -> None:
    import os
    try:
        os.remove(hass.config.path(IMAGE_DIR, name))
    except OSError:
        pass


def _read_image(hass, name: str) -> str | None:
    import base64
    import os
    path = hass.config.path(IMAGE_DIR, name)
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as fh:
        data = fh.read()
    kind = _kind(data) or "webp"
    return f"data:image/{kind};base64," + base64.b64encode(data).decode()


@require(R.VIEW)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): "hc_thermostat/home/image", vol.Optional("home_id"): vol.Any(vol.Match(_ID), None),
                                  vol.Optional("host"): vol.Any(vol.Match(_ID), None)})
@websocket_api.async_response
async def ws_home_image(hass: HomeAssistant, connection, msg) -> None:
    """The home's picture as a data URL (it is never served as a public file: the house's inside is private)."""
    _, homes = await _plans(hass)
    plan = homes.get(msg.get("home_id")) if msg.get("home_id") else None
    if plan is None and msg.get("host"):
        plan = next((p for p in homes.values() if p.get("host") == msg["host"]), None)
    image = (plan or {}).get("image")
    if not image:
        connection.send_error(msg["id"], "not_found", "no picture")
        return
    url = await hass.async_add_executor_job(_read_image, hass, image["file"])
    if url is None:
        connection.send_error(msg["id"], "not_found", "picture file missing")
        return
    connection.send_result(msg["id"], {"url": url, **image})


# --- the floor plan's replay – the rooms' temperatures of the last hours, every half hour --------------------
REPLAY_STEP_S = 1800


def _points(rows) -> list[tuple[float, float]]:
    """Recorder rows (State objects, or the minimal dicts after the first) -> [(timestamp, °C)]."""
    out = []
    for row in rows or []:
        if isinstance(row, dict):
            state, when = row.get("state"), row.get("last_changed") or row.get("last_updated")
            unit = None
        else:
            state, when = getattr(row, "state", None), getattr(row, "last_changed", None)
            unit = getattr(row, "attributes", {}).get("unit_of_measurement") if hasattr(row, "attributes") else None
        try:
            v = float(state)
        except (TypeError, ValueError):
            continue
        if unit == "°F":
            v = (v - 32) * 5 / 9
        if isinstance(when, str):
            from homeassistant.util import dt as dt_util
            when = dt_util.parse_datetime(when)
        if when is None:
            continue
        out.append((when.timestamp(), round(v, 2)))
    return out


def replay_ids(hass, plan: dict, members) -> tuple[dict[str, list[str]], str | None]:
    """area -> its room thermometers in the plan; the outside thermometer the home's instances use."""
    by_area: dict[str, list[str]] = {}
    for eid, role in (plan.get("devices") or {}).items():
        if role != "temperature":
            continue
        try:
            a = area_id_of(hass, eid)
        except Exception:
            a = None
        if a and (plan.get("areas") or {}).get(a) in (hp.HEATED, hp.UNHEATED):
            by_area.setdefault(a, []).append(eid)
    outdoor = next((_conf(m).get("outdoor_entity") for m in members if _conf(m).get("outdoor_entity")), None)
    return by_area, outdoor


@require(R.VIEW)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): "hc_thermostat/home/history", vol.Required("host"): vol.Match(_ID),
                                  vol.Optional("hours", default=24): vol.All(int, vol.Range(min=1, max=48))})
@websocket_api.async_response
async def ws_home_history(hass: HomeAssistant, connection, msg) -> None:
    """The floor plan's replay: per room the mean of its thermometers every half hour, and the outside temperature."""
    from datetime import timedelta
    from homeassistant.util import dt as dt_util
    plan = plan_for(hass, msg["host"])
    if plan is None:
        connection.send_error(msg["id"], "not_found", "no home plan")
        return
    by_area, outdoor = replay_ids(hass, plan, _members(hass, msg["host"]))
    end = dt_util.utcnow().replace(second=0, microsecond=0)
    start = end - timedelta(hours=msg["hours"])
    n = int(msg["hours"] * 3600 // REPLAY_STEP_S) + 1
    wanted = sorted({e for ids in by_area.values() for e in ids} | ({outdoor} if outdoor else set()))
    states: dict = {}
    if wanted:
        try:
            from homeassistant.components.recorder import get_instance, history
            states = await get_instance(hass).async_add_executor_job(
                lambda: history.get_significant_states(hass, start, end, wanted, None, True, False, True, True))
        except Exception as err:  # no recorder, or the query failed: no replay, the live plan still works
            connection.send_result(msg["id"], {"start": start.timestamp(), "step_s": REPLAY_STEP_S, "n": n, "rooms": {},
                                               "outdoor": [], "error": str(err)})
            return
    t0 = start.timestamp()
    series = {e: hp.step_samples(_points(states.get(e)), t0, REPLAY_STEP_S, n) for e in wanted}
    rooms = {a: hp.mean_series([series[e] for e in ids if e in series]) for a, ids in by_area.items()}
    connection.send_result(msg["id"], {"start": t0, "step_s": REPLAY_STEP_S, "n": n, "rooms": rooms,
                                       "outdoor": series.get(outdoor, []) if outdoor else []})


# --- the house's picture made by the AI Task --------------------------------------------------------------
AI_STORE_KEY = f"{DOMAIN}.ai_images"
_AI_DATA = f"{DOMAIN}_ai_images"
AI_TIMEOUT_S = 150
AI_REF_MAX = 4_000_000  # the drawing as a PNG data URL
_IMAGE_FEATURE = 4  # AITaskEntityFeature.GENERATE_IMAGE


def _ai_entity(hass, members) -> str | None:
    """The AI Task entity that can make pictures: the one the instances use for the daily report, else the first one."""
    def can(eid) -> bool:
        st = hass.states.get(eid) if isinstance(eid, str) else None
        return st is not None and st.state != "unavailable" and bool(int(st.attributes.get("supported_features") or 0) & _IMAGE_FEATURE)
    for m in members:
        eid = _conf(m).get("ai_task_entity")
        if can(eid):
            return eid
    return next((s.entity_id for s in hass.states.async_all("ai_task") if can(s.entity_id)), None)


def _ai_key(host: str | None, home_id: str | None) -> str:
    return host or home_id or "new"


def _today(hass) -> str:
    from homeassistant.util import dt as dt_util
    return dt_util.now().date().isoformat()


def _ai_usage(hass) -> dict:
    return (hass.data.get(_AI_DATA) or (None, {}))[1]


async def _ai_load(hass) -> tuple[Store, dict]:
    if _AI_DATA not in hass.data:
        store = Store(hass, 1, AI_STORE_KEY)
        try:
            raw = await store.async_load() or {}
        except Exception:
            raw = {}
        hass.data[_AI_DATA] = (store, {k: v for k, v in raw.items() if isinstance(v, dict)})
    return hass.data[_AI_DATA]


def _ai_offer(hass, host, members, home_id) -> dict:
    try:
        ent = _ai_entity(hass, members)
    except Exception:
        ent = None
    st = hass.states.get(ent) if ent else None
    return {"ai_image": bool(ent), "ai_entity_name": (st.attributes.get("friendly_name") if st else None) or ent, "ai_left": hp.ai_left(_ai_usage(hass).get(_ai_key(host, home_id)), _today(hass))}


def _media_ref(hass, data_url: str) -> tuple[str, str] | None:
    """Write the drawing where the media source can hand it to the AI Task: (media id, path); None without a media folder."""
    import base64
    import os
    dirs = getattr(hass.config, "media_dirs", None) or {}
    if not dirs:
        return None
    source, root = ("local", dirs["local"]) if "local" in dirs else next(iter(dirs.items()))
    head, _, b64 = data_url.partition(",")
    if head != "data:image/png;base64":
        raise ValueError("png")
    data = base64.b64decode(b64, validate=True)
    if _kind(data) != "png":
        raise ValueError("png")
    name = f"ai_ref_{secrets.token_hex(6)}.png"
    folder = os.path.join(root, IMAGE_DIR)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path, "wb") as fh:
        fh.write(data)
    return f"media-source://media_source/{source}/{IMAGE_DIR}/{name}", path


def _rm(path: str) -> None:
    import os
    try:
        os.remove(path)
    except OSError:
        pass


async def _ai_bytes(hass, resp: dict) -> bytes | None:
    """The made picture's bytes: from the media source (Home Assistant 2026.12+), else through its signed URL."""
    from homeassistant.components import media_source
    get = getattr(media_source, "async_get_media_image", None)
    if get is not None and resp.get("media_source_id"):
        img = await get(hass, resp["media_source_id"])
        if img is not None and img.content:
            return img.content
    if resp.get("url"):
        from homeassistant.helpers.aiohttp_client import async_get_clientsession
        from homeassistant.helpers.network import get_url
        async with async_get_clientsession(hass).get(get_url(hass, prefer_external=False) + resp["url"]) as r:
            if r.status == 200:
                return await r.read()
    return None


_RECTS = vol.All(list, vol.Length(min=1, max=hp.MAX_RECTS))


@require(R.SETTINGS)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({
    vol.Required("type"): "hc_thermostat/home/ai_image",
    vol.Optional("home_id"): vol.Any(vol.Match(_ID), None),
    vol.Optional("host"): vol.Any(vol.Match(_ID), None),
    vol.Required("rooms"): vol.All([{vol.Required("key"): vol.All(str, vol.Length(max=100)),
                                     vol.Optional("state"): vol.In(hp.AREA_STATES), vol.Optional("types"): [str],
                                     vol.Required("rects"): _RECTS}], vol.Length(min=1, max=hp.MAX_AREAS)),
    vol.Optional("openings"): vol.All([dict], vol.Length(max=hp.MAX_OPENINGS)),
    vol.Optional("style", default=0): vol.All(int, vol.Range(min=0, max=len(hp.AI_STYLES) - 1)),
    vol.Optional("note", default=""): vol.All(str, vol.Length(max=hp.AI_NOTE_MAX * 2)),
    vol.Optional("ref"): vol.All(str, vol.Length(max=AI_REF_MAX)),
})
@websocket_api.async_response
async def ws_home_ai_image(hass: HomeAssistant, connection, msg) -> None:
    """Make the house's picture: the AI Task gets the panel's drawing (walls only) and the plan as text. The picture
    comes back as a data URL – nothing is saved until the plan is saved with it."""
    import asyncio
    import base64
    host, home_id = msg.get("host"), msg.get("home_id")
    members = _members(hass, host)
    entity = _ai_entity(hass, members)
    if entity is None:
        connection.send_error(msg["id"], "not_supported", "no AI Task entity that makes pictures")
        return
    store, usage = await _ai_load(hass)
    key, day = _ai_key(host, home_id), _today(hass)
    if hp.ai_left(usage.get(key), day) <= 0:
        connection.send_error(msg["id"], "limited", f"at most {hp.AI_PER_DAY} pictures a day")
        return
    area_reg = ar.async_get(hass)
    rooms = []
    for r in msg["rooms"]:
        rects = hp.parse_rects(r["rects"])
        if not rects:
            continue
        a = area_reg.async_get_area(r["key"])
        rooms.append({"word": hp.room_word(r["key"], a.name if a else None), "state": r.get("state"),
                      "types": [t for t in r.get("types") or [] if t in hp.HEATING_TYPES], "rects": rects})
    if not rooms:
        connection.send_error(msg["id"], "invalid", "rooms")
        return
    keys = [r["key"] for r in msg["rooms"] if hp.parse_rects(r["rects"])]  # doors and windows in words
    ow = hp.opening_words(hp.parse_openings(msg.get("openings"), set(keys)),
                          {r["key"]: hp.parse_rects(r["rects"]) for r in msg["rooms"]}, {k: rm["word"] for k, rm in zip(keys, rooms)})
    for k, rm in zip(keys, rooms):
        if ow.get(k):
            rm["openings"] = ow[k]
    ref = None
    if msg.get("ref"):
        try:
            ref = await hass.async_add_executor_job(_media_ref, hass, msg["ref"])
        except (ValueError, OSError) as err:
            connection.send_error(msg["id"], "invalid", f"ref: {err}")
            return
    usage[key] = {"day": day, "n": (usage.get(key) or {}).get("n", 0) + 1 if (usage.get(key) or {}).get("day") == day else 1}
    await store.async_save(usage)
    data = {"task_name": "HC house picture", "entity_id": entity,
            "instructions": hp.image_prompt(rooms, msg["style"], msg["note"], with_drawing=ref is not None)}
    if ref:
        data["attachments"] = [{"media_content_id": ref[0], "media_content_type": "image/png"}]
    try:
        resp = await asyncio.wait_for(hass.services.async_call("ai_task", "generate_image", data, blocking=True,
                                                               return_response=True), AI_TIMEOUT_S)
        content = await _ai_bytes(hass, resp)
        kind = _kind(content or b"")
        if kind is None:
            raise ValueError("no picture came back")
    except Exception as err:  # the AI service's own words help more than a code
        _LOGGER.warning("The house's picture could not be made: %s", err)
        connection.send_error(msg["id"], "failed", str(err) or type(err).__name__)
        return
    finally:
        if ref:
            await hass.async_add_executor_job(_rm, ref[1])
    connection.send_result(msg["id"], {"url": f"data:image/{kind};base64," + base64.b64encode(content).decode(),
                                       "entity": entity, "left": hp.ai_left(usage.get(key), day)})
