"""M4a: one state API for the HC panel: every loaded instance with its house, its decision in plain
words, its own thermostat and its rooms (current and target temperature) – what the Home, Rooms and Diagnostics
tabs show – and a subscription that tells the panel when an instance decided again, so it does not poll.

- websocket `hc_thermostat/view` (admins): {"instances": [...]} – built from the coordinators and Home Assistant's
  states; the house links come from the designer through the providers (no import across the modules);
- websocket `hc_thermostat/view/subscribe` (admins): an event {"entry_id", "reason", "target", "indoor", "output"}
  after every update of any instance; ends with the connection.

Read only. The older `info` / `info_list` commands stay as they are (the Home tab uses them).
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .core import roles as R
from .roles_ha import require
from .const import DOMAIN
from .core.messages import explain
from .core.model import Decision
from .info import _house_brief, _loaded, _room_entities, house_links, jsonable


def _num(value) -> float | None:
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _thermostat(hass, entity_id: str | None) -> dict | None:
    st = hass.states.get(entity_id) if entity_id else None
    if st is None:
        return None
    a = st.attributes
    return {"entity_id": entity_id, "state": st.state, "current": _num(a.get("current_temperature")),
            "target": _num(a.get("temperature")), "action": a.get("hvac_action"), "preset": a.get("preset_mode")}


def _own_climate(hass, entry) -> str | None:
    for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        if e.domain == "climate" and "_room_" not in (e.unique_id or ""):
            return e.entity_id
    return None


def _decision(c) -> dict | None:
    d = getattr(c, "data", None)
    if not isinstance(d, Decision):
        return None
    return {"reason": d.reason.value, "target": d.target, "indoor": d.indoor, "outdoor": d.outdoor,
            "output": bool(d.output), "demand": round(float(d.demand or 0.0) * 100),
            "text_hu": explain(d, "hu"), "text_en": explain(d, "en"), "at": d.now.isoformat()}


def instance_view(hass, entry, links: dict) -> dict[str, Any]:
    conf = {**entry.data, **entry.options}
    c = entry.runtime_data
    rooms: list[dict] = []
    if hasattr(c, "room_specs"):
        try:
            specs, leading = c.room_specs()
            ids = _room_entities(hass, entry)
            own = _own_climate(hass, entry)
            from .climate import room_title
            for s in specs:
                ent = own if s.key == leading else ids.get(s.key)
                rooms.append({"key": s.key, "name": room_title(hass, s), "leading": s.key == leading,
                              "heated": bool(s.heated), "trv": bool(s.trvs), **(_thermostat(hass, ent) or {"entity_id": ent})})
        except Exception:
            rooms = []
    return {"entry_id": entry.entry_id, "title": entry.title, "role": conf.get("role", "standalone"),
            "mode": conf.get("mode"), "control": conf.get("control"), "heat_source": conf.get("heat_source"),
            **_house_brief(links, entry.entry_id), "decision": _decision(c),
            "thermostat": _thermostat(hass, _own_climate(hass, entry)), "rooms": rooms}


@require(R.VIEW)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/view"})
@callback
def ws_view(hass: HomeAssistant, connection, msg) -> None:
    links = house_links(hass)
    connection.send_result(msg["id"], jsonable({"instances": [instance_view(hass, e, links) for e in _loaded(hass)]}))


@require(R.VIEW)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/view/subscribe"})
@callback
def ws_view_subscribe(hass: HomeAssistant, connection, msg) -> None:
    removers = []
    for entry in _loaded(hass):
        c = entry.runtime_data
        if not hasattr(c, "async_add_listener"):
            continue

        @callback
        def _changed(entry=entry, c=c) -> None:
            d = getattr(c, "data", None)
            ev: dict[str, Any] = {"entry_id": entry.entry_id}
            if isinstance(d, Decision):
                ev.update(reason=d.reason.value, target=d.target, indoor=d.indoor, output=bool(d.output))
            connection.send_message(websocket_api.event_message(msg["id"], ev))

        removers.append(c.async_add_listener(_changed))

    @callback
    def _unsub() -> None:
        for r in removers:
            r()

    connection.subscriptions[msg["id"]] = _unsub
    connection.send_result(msg["id"])


@callback
def async_setup_view(hass: HomeAssistant) -> None:
    from .info import _instance
    from .providers import offer
    offer(hass, "instance_info", _instance)  # for the downloadable diagnostics, without an import
    offer(hass, "jsonable", jsonable)
    websocket_api.async_register_command(hass, ws_view)
    websocket_api.async_register_command(hass, ws_view_subscribe)
