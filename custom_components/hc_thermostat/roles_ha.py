"""0.114.0: roles in Home Assistant – who may see, export and change HC (core/roles.py holds the model).

- The table lives in one store (`hc_thermostat.roles`): Home Assistant user id → role (owner / installer /
  service / resident), with an optional end date. A change is kept in a short log (who changed what, when).
- With no assignment a Home Assistant administrator is the owner – exactly as before roles existed; a user who is
  not an administrator has no access to the panel, unless given a role.
- `require(capability)` replaces `websocket_api.require_admin` on HC's commands.
- The sidebar HC panel stays administrators only (Home Assistant shows panels per admin flag, not per user). A
  service partner or an installer who is not an administrator opens the same panel at /hc-service (hidden from the
  sidebar: the owner sends the link; a resident who finds it gets "no access").
"""

from __future__ import annotations

from functools import wraps
import logging
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .core import roles as R

_LOGGER = logging.getLogger(__name__)
STORE_KEY = f"{DOMAIN}.roles"
_DATA = f"{DOMAIN}_roles"
LOG_KEEP = 50


def _data(hass) -> dict:
    data = getattr(hass, "data", None)
    if data is None:  # a bare test double: nobody has a role, administrators are owners
        return {"grants": [], "log": [], "loaded": False}
    return data.setdefault(_DATA, {"grants": [], "log": [], "loaded": False})


async def async_load(hass: HomeAssistant) -> None:
    d = _data(hass)
    if d["loaded"]:
        return
    try:
        raw = await Store(hass, 1, STORE_KEY).async_load() or {}
    except Exception:  # a broken store must not lock the owner out: administrators stay owners
        _LOGGER.warning("The HC roles could not be read – administrators keep full access", exc_info=True)
        raw = {}
    try:
        d["grants"] = R.grants(raw.get("grants") or [])
    except ValueError:
        _LOGGER.warning("The HC roles are not valid – administrators keep full access", exc_info=True)
        d["grants"] = []
    d["log"] = list(raw.get("log") or [])[:LOG_KEEP]
    d["loaded"] = True


async def _save(hass) -> None:
    d = _data(hass)
    await Store(hass, 1, STORE_KEY).async_save({"grants": [g.as_dict() for g in d["grants"]], "log": d["log"]})


def role_of_user(hass, user) -> str | None:
    if user is None:
        return None
    if getattr(user, "system_generated", False):
        return R.OWNER if getattr(user, "is_admin", False) else None  # an integration's own system user: as before
    return R.role_of(getattr(user, "id", None), _data(hass)["grants"], admin=bool(getattr(user, "is_admin", False)))


def allowed(hass, user, what: str) -> bool:
    return R.can(role_of_user(hass, user), what)


def require(what: str):
    """A websocket command decorator: the user's HC role must allow `what` (in place of require_admin)."""
    def deco(func):
        @wraps(func)
        def with_role(hass, connection, msg):
            if not allowed(hass, connection.user, what):
                raise Unauthorized
            return func(hass, connection, msg)
        return with_role
    return deco


async def _all_users(hass) -> list:
    return [u for u in await hass.auth.async_get_users() if not u.system_generated]


def _who(user) -> str:
    return (getattr(user, "name", None) or getattr(user, "id", None) or "?") if user else "?"


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/roles/me"})
@callback
def ws_roles_me(hass: HomeAssistant, connection, msg) -> None:
    """Anyone logged in: their own role and what it allows (the panel shows only what they may use)."""
    user = connection.user
    role = role_of_user(hass, user)
    g = next((g for g in _data(hass)["grants"] if user is not None and g.who == user.id), None)
    connection.send_result(msg["id"], {
        "role": role, "can": sorted(R.CAN.get(role, ())) if role else [], "admin": bool(user and user.is_admin),
        "until": g.until.isoformat() if g and g.until else None, "assigned": g is not None})


@require(R.MANAGE)
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/roles/get"})
@websocket_api.async_response
async def ws_roles_get(hass: HomeAssistant, connection, msg) -> None:
    lang = (hass.config.language or "en")[:2]
    names = R.NAMES.get(lang, R.NAMES["en"])
    d = _data(hass)
    by_id = {g.who: g for g in d["grants"]}
    now = dt_util.utcnow()
    users = []
    for u in await _all_users(hass):
        g = by_id.get(u.id)
        role = R.role_of(u.id, d["grants"], admin=u.is_admin, now=now)
        users.append({"id": u.id, "name": u.name, "admin": u.is_admin, "active": u.is_active,
                      "role": role, "role_name": names.get(role) if role else None,
                      "assigned": g is not None, "assigned_role": g.role if g else None, "until": g.until.isoformat() if g and g.until else None,
                      "note": g.note if g else None, "expired": bool(g and not g.active(now))})
    connection.send_result(msg["id"], {"users": users, "roles": list(R.ROLES), "names": names,
                                       "log": d["log"][:20]})


@require(R.MANAGE)
@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/roles/set",
    vol.Required("user_id"): str,
    vol.Required("role"): vol.Any(None, vol.In(R.ROLES)),  # None: take the assignment away
    vol.Optional("until"): vol.Any(None, str),
    vol.Optional("note"): vol.Any(None, vol.All(str, vol.Length(max=120))),
})
@websocket_api.async_response
async def ws_roles_set(hass: HomeAssistant, connection, msg) -> None:
    users = {u.id: u for u in await _all_users(hass)}
    target = users.get(msg["user_id"])
    if target is None:
        connection.send_error(msg["id"], "not_found", "no such user")
        return
    d = _data(hass)
    rest = [g for g in d["grants"] if g.who != target.id]
    try:
        new = rest if msg["role"] is None else [*rest, R.grant({
            "who": target.id, "role": msg["role"], "until": msg.get("until") or None, "name": target.name,
            "note": msg.get("note") or None})]
        R.check_change(d["grants"], new, by=connection.user.id,
                       admin_ids=[u.id for u in users.values() if u.is_admin and u.is_active])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    d["grants"] = new
    d["log"].insert(0, {"at": dt_util.utcnow().isoformat(), "by": _who(connection.user), "user": target.name,
                        "role": msg["role"], "until": msg.get("until") or None})
    d["log"] = d["log"][:LOG_KEEP]
    await _save(hass)
    _LOGGER.info("HC role of %s set to %s by %s", target.name, msg["role"], _who(connection.user))
    connection.send_result(msg["id"], {"ok": True})


SERVICE_URL = "hc-service"


async def async_setup_roles(hass: HomeAssistant) -> None:
    """Once per Home Assistant run: read the table, register the commands and the /hc-service page."""
    if hass.data.get(f"{DOMAIN}_roles_setup"):
        return
    hass.data[f"{DOMAIN}_roles_setup"] = True
    await async_load(hass)
    for cmd in (ws_roles_me, ws_roles_get, ws_roles_set):
        websocket_api.async_register_command(hass, cmd)
