"""M1: the system model's Home Assistant side: the loaded instances' settings, their rooms and the home
plans in, core/system_build.py's model out. Read only – nothing here changes a setting or an instance.

- `async_model(hass)` – the whole model (core/system.py SystemModel); never raises (an empty model on a failure);
- websocket `hc_thermostat/system/get` (admins only) – the model as JSON, for the HC setup panel's "System" view;
- `hass.data[SYSTEM_MODEL_KEY]` – the same coroutine for the other modules (the diagnostics), so they need not import
  this one.

M6b: the System tab edits (core/system_edit.py): `hc_thermostat/system/preview` (the edits → old → new per
instance and per home plan, what blocks them, what to look at, the drawing after the save and a token) and
`hc_thermostat/system/apply` (the same edits with that token: saved only when nothing changed since the preview and
no changed instance is heating up or burning; the settings before go to the settings history; the changed instances
reload). An instance not in shadow mode is not changed (decision A).
"""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er

from .core import roles as R
from .roles_ha import require
from .providers import offer
from .const import CONF_CIRCUIT_BUFFER, CONF_HP_BUFFER, CONF_ZONES, DOMAIN, SYSTEM_MODEL_KEY
from .core.house import Facts, houses
from .core.system import SystemModel
from .core.system_build import InstanceIn, RoomIn, build
from .core import system_edit as se  # M6b
from .core import system_draft as sd  # M6c

_LOGGER = logging.getLogger(__name__)


def _entry_of_entity(hass, entity_id) -> str | None:
    if not isinstance(entity_id, str) or "." not in entity_id:
        return None
    e = er.async_get(hass).async_get(entity_id)
    return e.config_entry_id if e is not None and e.platform == DOMAIN else None


def _area(hass, entity_id) -> str | None:
    if not isinstance(entity_id, str) or "." not in entity_id:
        return None
    try:
        from .rooms_ha import area_id_of
        return area_id_of(hass, entity_id)
    except Exception:
        return None


def _list(value) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,) if value else ()
    return tuple(v for v in (value or ()) if isinstance(v, str) and v)


def instance_in(hass, entry) -> InstanceIn:
    """What core/system_build.py needs of one instance, from its settings and its coordinator's rooms."""
    conf = {**entry.data, **entry.options}
    role = conf.get("role", "standalone")
    rooms: list[RoomIn] = []
    leading = None
    c = getattr(entry, "runtime_data", None)
    if c is not None and hasattr(c, "room_specs"):
        try:
            specs, leading = c.room_specs()
            for s in specs:
                rooms.append(RoomIn(key=s.key, name=s.name, area=s.area or (_area(hass, s.sensors[0]) if s.sensors else None),
                                    heated=bool(getattr(s, "heated", True)), thermometers=tuple(s.sensors),
                                    trvs=tuple(s.trvs), windows=tuple(getattr(s, "windows", ()) or ())))
        except Exception:
            _LOGGER.debug("Rooms of %s not readable", entry.entry_id, exc_info=True)
            rooms = []
    if not rooms and conf.get("indoor_entity") and role in ("standalone", "zone", "lite"):
        rooms = [RoomIn(key="main", name=entry.title, area=_area(hass, conf.get("indoor_entity")),
                        thermometers=_list(conf.get("indoor_entity")), windows=_list(conf.get("window_entities")))]
        leading = "main"
    if not rooms and role == "lite":  # HC Lite reads its thermometer on the Shelly – one room, its own name
        rooms = [RoomIn(key="main", name=entry.title)]
        leading = "main"
    zones = tuple(e for e in (_entry_of_entity(hass, z) for z in _list(conf.get(CONF_ZONES))) if e)
    return InstanceIn(
        entry_id=entry.entry_id, title=entry.title, role=role, mode=str(conf.get("mode") or "shadow"),
        heat_source=conf.get("heat_source"), system=conf.get("system"), control=conf.get("control"),
        rooms=tuple(rooms), leading=leading,
        zone_area=_area(hass, conf.get("zone_temp_entity")) if conf.get("zone_temp_entity") else None,
        zone_entries=zones,
        feeds_from=_list([conf.get(CONF_CIRCUIT_BUFFER), conf.get(CONF_HP_BUFFER)]),
        link=str(conf.get("house_link") or "auto"), home_name=str(conf.get("home_name") or ""),
        circuit_kind=conf.get("circuit_kind") if role == "circuit" else None,
        charger=role == "buffer" and bool(conf.get("boiler_entity")),
        wood=bool(conf.get("wood_entity") or conf.get("wood_temp_entity")))


async def async_model(hass) -> SystemModel:
    try:
        entries = [e for e in hass.config_entries.async_entries(DOMAIN)
                   if getattr(e, "runtime_data", None) is not None or e.data.get("role") == "lite"]
        instances = [instance_in(hass, e) for e in entries]
        try:
            from .home_ha import async_homes
            plans = await async_homes(hass)
        except Exception:
            plans = {}
        names = {a.id: a.name for a in ar.async_get(hass).async_list_areas()}
        return build(instances, plans, names)
    except Exception:
        _LOGGER.warning("HC system model could not be built", exc_info=True)
        return SystemModel()


def summary(model: SystemModel, entry_id: str) -> dict | None:
    """the model of one instance's house without names or entity ids (for the downloadable diagnostics)."""
    h = model.house_of(entry_id)
    if h is None:
        return None
    return {"instances": [{"role": i.role, "mode": i.mode, "self": i.entry_id == entry_id} for i in h.instances],
            "sources": [{"kind": s.kind, "driven": s.entry_id is not None, "charges": bool(s.charges),
                         "room_unit": bool(s.room)} for s in h.sources],
            "circuits": [{"kind": c.kind, "system": c.system, "rooms": len(c.rooms), "sources": len(c.sources),
                          "parents": len(c.parents)} for c in h.circuits],
            "rooms": len(h.rooms), "heated_rooms": sum(r.heated for r in h.rooms),
            "emitters": [{"kind": e.kind, "controlled": e.controlled, "from_plan": e.from_plan} for e in h.emitters],
            "notes": [n.code for n in h.notes], "plan": h.plan is not None}


@require(R.VIEW)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/system/get"})
@websocket_api.async_response
async def ws_system_get(hass: HomeAssistant, connection, msg) -> None:
    model = await async_model(hass)
    # M6b: what the editor offers, and who lists each zone today (the drawing leaves out a tank a zone gets
    # its heat from through a mixing circuit – the editor must not drop it unasked); M6c: what each house
    # offers to add
    connection.send_result(msg["id"], model.as_dict() | {"choices": choices(), "feeders": feeders(hass),
                                                         "offers": await async_offers(hass, model)})


# --- M4a: which instances make one house – moved here from info.py (the display) ---------------------------
def _loaded(hass) -> list:
    # an HC Lite instance (a Shelly script heats) has no HC decision data – the panels leave it out
    return [e for e in hass.config_entries.async_entries(DOMAIN) if getattr(e, "runtime_data", None) is not None
            and e.data.get("role") != "lite"]


def house_facts(hass, entry) -> "Facts":
    """What core/house.py needs of one instance: its rooms with their areas, the leading room's area (else the main
    thermometer's), the zone's area, its zones (central / buffer), the home name and the house setting."""
    conf = {**entry.data, **entry.options}
    c = entry.runtime_data
    rooms: list[tuple[str, str | None]] = []
    leading_area = None
    if hasattr(c, "room_specs"):
        try:
            specs, leading = c.room_specs()
            rooms = [(s.key, s.area or (_area(hass, s.sensors[0]) if s.sensors else None)) for s in specs]
            leading_area = next((a for k, a in rooms if k == leading), None)
        except Exception:
            rooms = []
    if leading_area is None:
        leading_area = _area(hass, conf.get("indoor_entity"))
    zones = []
    for z in conf.get("zone_entities") or []:
        e = _entry_of_entity(hass, z) if isinstance(z, str) else None
        if e:
            zones.append(e)
    return Facts(entry_id=entry.entry_id, title=entry.title, role=conf.get("role", "standalone"),
                 link=str(conf.get("house_link") or "auto"), home_name=str(conf.get("home_name") or ""),
                 rooms=tuple(rooms), leading_area=leading_area,
                 zone_area=_area(hass, conf.get("zone_temp_entity")) if conf.get("zone_temp_entity") else None,
                 zone_entries=tuple(zones),
                 feeds_from=tuple(t for t in (conf.get("circuit_buffer"), conf.get("hp_buffer")) if isinstance(t, str) and t))


def house_links(hass) -> dict:
    """entry id -> core.house.Link of every loaded instance; {} when it cannot be worked out (never raises)."""
    try:
        facts = []
        for e in _loaded(hass):
            try:
                facts.append(house_facts(hass, e))
            except Exception:
                continue
        return houses(facts)
    except Exception:
        return {}


# --- M6b: editing on the drawing ----------------------------------------------------------------------------
_EDITS = vol.All([dict], vol.Length(max=50))
BUSY = ("boost", "afterheat")


def _own_climate(hass, entry_id: str) -> str | None:
    for e in er.async_entries_for_config_entry(er.async_get(hass), entry_id):
        if e.domain == "climate" and "_room_" not in (e.unique_id or ""):
            return e.entity_id
    return None


def choices() -> dict:
    from .core.home_plan import HEATING_TYPES
    from .core.matrix import SOURCES, SYSTEMS
    return {"sources": list(SOURCES), "systems": [s for s in SYSTEMS if s != "room_unit"],
            "circuit_kinds": list(se.CIRCUIT_KINDS), "heating_types": list(HEATING_TYPES)}


def feeders(hass) -> dict[str, list[str]]:
    """zone entry id -> the central / tank / mixing circuit instances that list it."""
    out: dict[str, list[str]] = {}
    for e in hass.config_entries.async_entries(DOMAIN):
        conf = {**e.data, **e.options}
        if conf.get("role") not in se.FEEDERS:
            continue
        for z in conf.get("zone_entities") or []:
            if (zone := _entry_of_entity(hass, z)) and e.entry_id not in out.setdefault(zone, []):
                out[zone].append(e.entry_id)
    return out


async def _inputs(hass):
    """The model now, every instance's settings, the zones' own thermostats, the home plans and the builder inputs."""
    from .home_ha import async_homes
    entries = [e for e in hass.config_entries.async_entries(DOMAIN)
               if getattr(e, "runtime_data", None) is not None or e.data.get("role") == "lite"]
    confs = {e.entry_id: {**e.data, **e.options} for e in entries}
    titles = {e.entry_id: e.title for e in entries}
    zone_entity = {e.entry_id: c for e in entries if confs[e.entry_id].get("role") == "zone"
                   for c in [_own_climate(hass, e.entry_id)] if c}
    instances = [instance_in(hass, e) for e in entries]
    plans = await async_homes(hass)
    names = {a.id: a.name for a in ar.async_get(hass).async_list_areas()}
    return build(instances, plans, names), confs, titles, zone_entity, instances, plans, names


def _token(confs: dict, plans: dict, res: se.Result) -> str:
    import hashlib
    import json
    seen = {e: confs.get(e) for e in sorted(res.settings)} | {f"plan:{p}": plans.get(p) for p in sorted(res.plans)}
    return hashlib.sha256(json.dumps(seen, sort_keys=True, default=str).encode()).hexdigest()[:16]


async def async_preview(hass, edits: list[dict]) -> tuple[dict, se.Result, dict]:
    from .validate import cross_errors  # the designer builds on the settings' checks (modules.toml)
    model, confs, titles, zone_entity, instances, plans, names = await _inputs(hass)
    entry_of = {ent: eid for eid, ent in zone_entity.items()}
    for c in confs.values():  # what the feeders list today, whoever it belongs to
        for z in c.get("zone_entities") or []:
            if isinstance(z, str) and z not in entry_of and (o := _entry_of_entity(hass, z)):
                entry_of[z] = o
    res = se.plan_edits(model, confs, zone_entity, plans, edits, titles, entry_of)
    for eid, diff in res.settings.items():
        for key, code in cross_errors({**confs[eid], **diff}).items():
            res.blocks.append({"code": "cross", "text_hu": f"{titles.get(eid, eid)}: {key} – {code}",
                               "text_en": f"{titles.get(eid, eid)}: {key} – {code}", "refs": [eid]})
    after = build(se.instances_after(instances, res.settings, entry_of), {**plans, **res.plans}, names)
    out = res.as_dict() | {"titles": titles, "names": {ent: titles.get(e, e) for ent, e in entry_of.items()},
                           "token": _token(confs, plans, res), "after": after.as_dict()}
    return out, res, confs


def _busy(hass, entry_id: str) -> bool:
    entry = hass.config_entries.async_get_entry(entry_id)
    d = getattr(getattr(entry, "runtime_data", None), "data", None)
    reason = getattr(getattr(d, "reason", None), "value", None)
    return reason in BUSY or bool(getattr(d, "output", False))


@require(R.SETTINGS)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/system/preview", vol.Required("edits"): _EDITS})
@websocket_api.async_response
async def ws_system_preview(hass: HomeAssistant, connection, msg) -> None:
    out, _, _ = await async_preview(hass, msg["edits"])
    connection.send_result(msg["id"], out)


@require(R.SETTINGS)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/system/apply", vol.Required("edits"): _EDITS,
                                  vol.Required("token"): str})
@websocket_api.async_response
async def ws_system_apply(hass: HomeAssistant, connection, msg) -> None:
    from . import history as hist  # the designer builds on the settings (modules.toml)
    from .home_ha import async_check_plan, async_set_plan
    out, res, confs = await async_preview(hass, msg["edits"])
    if not res.ok:
        connection.send_error(msg["id"], "blocked", "; ".join(b["text_en"] for b in res.blocks))
        return
    if out["token"] != msg["token"]:
        connection.send_error(msg["id"], "changed", "the settings changed since the preview – look at it again")
        return
    busy = [out["titles"].get(e, e) for e in res.settings if _busy(hass, e)]
    if busy:
        connection.send_error(msg["id"], "busy", ", ".join(busy))
        return
    for pid, plan in res.plans.items():  # every check before the first write – no half-saved edit
        try:
            await async_check_plan(hass, pid, plan)
        except (KeyError, ValueError) as err:
            connection.send_error(msg["id"], "invalid_plan", str(err))
            return
    if any(hass.config_entries.async_get_entry(e) is None for e in res.settings):
        connection.send_error(msg["id"], "changed", "an instance was removed since the preview – look at it again")
        return
    saved = []
    for eid, diff in res.settings.items():
        entry = hass.config_entries.async_get_entry(eid)
        if entry is None:
            continue
        await hist.async_push(hass, eid, dict(entry.options), sorted(diff))
        hass.config_entries.async_update_entry(entry, options={**entry.options, **diff})  # the listener reloads it
        saved.append(eid)
    for pid, plan in res.plans.items():
        await async_set_plan(hass, pid, plan)
    _LOGGER.info("HC system edit saved: %s instance(s), %s plan(s)", len(saved), len(res.plans))
    connection.send_result(msg["id"], {"saved": saved, "plans": list(res.plans)})


# --- M6c: a new instance from the drawing ------------------------------------------------------------------
async def async_offers(hass, model: SystemModel) -> dict[str, list[dict]]:
    try:
        from .home_ha import async_homes
        plans = await async_homes(hass)
        return {h.id: sd.offers(h, plans.get(h.plan) if h.plan else None) for h in model.houses}
    except Exception:
        _LOGGER.debug("No offers", exc_info=True)
        return {}


def _thermometer(hass, area: str | None) -> str | None:
    """The room's first room thermometer (the wizard's own candidates: no radiator or outdoor probes)."""
    if not area:
        return None
    from .rooms_ha import rooms_candidates
    for a in rooms_candidates(hass).get("areas") or []:
        if a.get("area") == area:
            return next((x["id"] for x in a.get("sensors") or [] if x.get("id", "").startswith("sensor.")), None)
    return None


@require(R.SETTINGS)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/system/draft", vol.Required("house"): str,
                                  vol.Required("kind"): vol.In(sd.KINDS), vol.Optional("area"): vol.Any(str, None)})
@websocket_api.async_response
async def ws_system_draft(hass: HomeAssistant, connection, msg) -> None:
    model = await async_model(hass)
    h = next((x for x in model.houses if x.id == msg["house"]), None)
    if h is None:
        connection.send_error(msg["id"], "not_found", "no such house")
        return
    taken = {e.title for e in hass.config_entries.async_entries(DOMAIN)}
    try:
        d = sd.draft(h, msg["kind"], msg.get("area"), taken, str(hass.config.language or "en"))
    except ValueError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    if d["kind"] != "zone" and (t := _thermometer(hass, d.get("area"))):
        d["entities"] = {"indoor_entity": t}
    connection.send_result(msg["id"], d)


@callback
def async_setup_system_model(hass: HomeAssistant) -> None:
    """Register the websocket command and offer the model to the other modules (once per start)."""
    websocket_api.async_register_command(hass, ws_system_get)
    websocket_api.async_register_command(hass, ws_system_preview)  # M6b
    websocket_api.async_register_command(hass, ws_system_apply)
    websocket_api.async_register_command(hass, ws_system_draft)  # M6c
    hass.data[SYSTEM_MODEL_KEY] = async_model
    hass.data[f"{SYSTEM_MODEL_KEY}_summary"] = summary
    offer(hass, "house_links", house_links)  # for the display (info.py) and the diagnostics (ai_report.py)
