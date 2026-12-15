"""M5: the diagnostics of one instance in one place, for the HC panel's Diagnostics tab:

- state:   why it heats or not (in plain words), the boiler's health, the life-safety latch;
- inputs:  every sensor the instance reads – its value, how old it is (the device's own "last seen" where it has
           one), and what HC found wrong with it;
- events:  one timeline of the last 24 h – decisions, switching, HC's open repair issues, the safety latch;
- hcd:     the shadow service's comparison (today's agreement, burn minutes, the last disagreements) when hcd follows
           this instance;
- the go-live checklist comes from `hc_thermostat/readiness` (the tab asks it itself).

websocket `hc_thermostat/diag` (admins, `entry_id`). Read only; a part that cannot be read is left out with its
error, it never fails the whole answer.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .core import roles as R
from .roles_ha import require
from .const import DOMAIN
from .core.messages import explain
from .core.model import Decision

_LOGGER = logging.getLogger(__name__)
HCD_URL = "http://local-hcd:8099"
EVENT_HOURS = 24
_INPUT_KEYS = ("indoor_entity", "outdoor_entity", "reference_entity", "zone_temp_entity", "flame_entity",
               "boiler_power_entity", "heat_energy_entity", "floor_entity", "humidity_entity", "external_climate",
               "actuator_entity")
_INPUT_LISTS = ("window_entities", "presence_entities", "window_drop_entities", "zone_door_entities",
                "safety_entities")


def _age_s(when, now: datetime) -> float | None:
    try:
        return round((now - when).total_seconds())
    except Exception:
        return None


def _inputs(hass, entry, c, now: datetime) -> list[dict]:
    conf = {**entry.data, **entry.options}
    ids: list[tuple[str, str]] = []
    for k in _INPUT_KEYS:
        if isinstance(conf.get(k), str) and conf[k]:
            ids.append((k, conf[k]))
    for k in _INPUT_LISTS:
        for e in conf.get(k) or []:
            if isinstance(e, str):
                ids.append((k, e))
    if hasattr(c, "room_specs"):
        try:
            for s in c.room_specs()[0]:
                for e in s.sensors:
                    ids.append((f"room:{s.key}", e))
        except Exception:
            pass
    problems = dict(getattr(c, "sensor_problems", None) or {})
    seen = getattr(c, "_view", None)  # the coordinator's SeenView: a device's own "last seen" (seen_view.py)
    out, done = [], set()
    for role, eid in ids:
        if eid in done:
            continue
        done.add(eid)
        st = hass.states.get(eid)
        last = None
        if seen is not None:
            try:
                s2 = seen.get(eid)
                last = getattr(s2, "seen", None) or getattr(s2, "last_reported", None)
            except Exception:
                last = None
        if last is None and st is not None:
            last = getattr(st, "last_reported", None) or st.last_updated
        out.append({"entity_id": eid, "role": role, "name": (st.attributes.get("friendly_name") if st else None) or eid,
                    "state": st.state if st else None, "unit": st.attributes.get("unit_of_measurement") if st else None,
                    "age_s": _age_s(last, now) if last else None, "problem": problems.get(eid)})
    return out


def _events(hass, entry, c, now: datetime) -> list[dict]:
    since = now - timedelta(hours=EVENT_HOURS)
    ev: list[dict] = []

    def recent(t) -> bool:
        try:
            return datetime.fromisoformat(t) >= since
        except Exception:
            return False

    for x in list(getattr(c, "log", None) or []):
        if recent(x.get("time", "")):
            ev.append({"t": x["time"], "kind": "decision", "reason": x.get("reason"), "text_hu": x.get("text_hu"),
                       "text_en": x.get("text_en"), "output": x.get("output")})
    sl = getattr(c, "switch_log", None)
    for x in list(getattr(sl, "items", None) or []):
        if recent(x.get("t", "")):
            ev.append({"t": x["t"], "kind": "switch", "on": x.get("on"), "reason": x.get("reason"),
                       "indoor": x.get("indoor"), "target": x.get("target")})
    try:
        for issue in ir.async_get(hass).issues.values():
            if issue.domain == DOMAIN and entry.entry_id in (issue.issue_id or "") and issue.active:
                ev.append({"t": (issue.created or now).isoformat(), "kind": "issue", "issue_id": issue.issue_id,
                           "severity": str(issue.severity), "key": issue.translation_key})
    except Exception:
        pass
    safety = getattr(c, "safety", None)
    latch = getattr(safety, "latch", None)
    if latch is not None and getattr(latch, "tripped", False):
        ev.append({"t": now.isoformat(), "kind": "safety", "by": list(getattr(latch, "by", []) or [])})
    return sorted(ev, key=lambda e: e["t"], reverse=True)


def _state(c) -> dict:
    d = getattr(c, "data", None)
    out: dict[str, Any] = {}
    if isinstance(d, Decision):
        out["decision"] = {"reason": d.reason.value, "output": bool(d.output), "target": d.target, "indoor": d.indoor,
                           "demand": round(float(d.demand or 0) * 100), "text_hu": explain(d, "hu"),
                           "text_en": explain(d, "en"), "at": d.now.isoformat()}
    h = getattr(c, "health", None)
    if h is not None:
        try:
            out["health"] = {"state": h.state, **{k: v for k, v in (h.attributes() or {}).items()
                                                  if isinstance(v, (str, int, float, bool, type(None)))}}
        except Exception:
            pass
    latch = getattr(getattr(c, "safety", None), "latch", None)
    if latch is not None:
        out["safety"] = {"tripped": bool(getattr(latch, "tripped", False)), "by": list(getattr(latch, "by", []) or [])}
    return out


async def _hcd(hass, entry) -> dict | None:
    """The shadow service's comparison, when it follows this instance (its `learned_from`)."""
    from homeassistant.helpers.aiohttp_client import async_get_clientsession
    import aiohttp
    session = async_get_clientsession(hass)
    try:
        async with session.get(f"{HCD_URL}/api/status", timeout=aiohttp.ClientTimeout(total=5)) as r:
            if r.status != 200:
                return {"error": f"HTTP {r.status}"}
            st = await r.json()
    except (aiohttp.ClientConnectorError, TimeoutError, OSError):
        return None  # not installed (the name does not resolve) or not running: hcd is optional – nothing to compare
    except Exception as err:  # installed, but its answer cannot be read
        return {"error": type(err).__name__}
    follows = ((st.get("learned_from") or {}).get("entry"))
    if follows != entry.entry_id:
        return None
    day = dt_util.now().date().isoformat()
    dis: list = []
    try:
        async with session.get(f"{HCD_URL}/api/disagreements", params={"day": day},
                               timeout=aiohttp.ClientTimeout(total=5)) as r:
            if r.status == 200:
                dis = await r.json()
    except Exception:
        pass
    cmp_ = st.get("compare") or st.get("today") or {}
    return {"version": st.get("version"), "core": st.get("core"), "decision": st.get("decision"),
            "settings_from": st.get("settings_from"), "learned_from": st.get("learned_from"), "today": cmp_,
            "disagreements": (dis or [])[:20], "disagreements_n": len(dis or [])}


async def async_diag(hass, entry) -> dict:
    c = getattr(entry, "runtime_data", None)
    now = dt_util.utcnow()
    out: dict[str, Any] = {"entry_id": entry.entry_id, "title": entry.title,
                           "role": {**entry.data, **entry.options}.get("role", "standalone")}
    for key, fn in (("state", lambda: _state(c)), ("inputs", lambda: _inputs(hass, entry, c, now)),
                    ("events", lambda: _events(hass, entry, c, now))):
        try:
            out[key] = fn()
        except Exception as err:
            _LOGGER.debug("diag %s of %s", key, entry.entry_id, exc_info=True)
            out[f"{key}_error"] = repr(err)
    out["hcd"] = await _hcd(hass, entry)
    return out


@require(R.VIEW)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/diag", vol.Required("entry_id"): str})
@websocket_api.async_response
async def ws_diag(hass: HomeAssistant, connection, msg) -> None:
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "no such HC instance")
        return
    connection.send_result(msg["id"], _plain(await async_diag(hass, entry)))


def _plain(value):
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_plain(v) for v in value]
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


@callback
def async_setup_diag(hass: HomeAssistant) -> None:
    if hass.data.get(f"{DOMAIN}_diag_api"):
        return
    hass.data[f"{DOMAIN}_diag_api"] = True
    websocket_api.async_register_command(hass, ws_diag)
