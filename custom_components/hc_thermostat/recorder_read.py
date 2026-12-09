"""0.108.0 (M6a) – reading an entity's past from Home Assistant's recorder, for the AI report (diagnostics) and the
tuning advice (settings) alike – an input adapter, so neither has to reach into the other.

- `history(hass, entity_ids, start, end)`: the states from 6 hours before `start` to `end` (empty when there is no
  recorder or the day was purged);
- `series(states, kind)`: (time, value) pairs – "number", "on" (True/False/None) or "climate" (state, current,
  target, action, preset).
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging

_LOGGER = logging.getLogger(__name__)


def _num(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


async def history(hass, entity_ids: list[str], start: datetime, end: datetime) -> dict:
    if not entity_ids:
        return {}
    from homeassistant.components.recorder import get_instance, history as rec_history

    def fetch():
        return rec_history.get_significant_states(hass, start - timedelta(hours=6), end, entity_ids,
                                                  significant_changes_only=False, minimal_response=False,
                                                  no_attributes=False, include_start_time_state=True)
    try:
        return await get_instance(hass).async_add_executor_job(fetch) or {}
    except Exception:  # no recorder, a purged day: the numbers that can be had
        _LOGGER.debug("No history", exc_info=True)
        return {}


def series(states, kind: str) -> list:
    out = []
    for s in states or []:
        t = getattr(s, "last_updated", None) or getattr(s, "last_changed", None)
        v = s.state
        if kind == "number":
            v = _num(v)
        elif kind == "on":
            v = None if v in ("unavailable", "unknown") else v == "on"
        elif kind == "climate":
            a = s.attributes or {}
            v = (s.state, _num(a.get("current_temperature")), _num(a.get("temperature")), a.get("hvac_action"),
                 a.get("preset_mode"))
        out.append((t, v))
    return out
