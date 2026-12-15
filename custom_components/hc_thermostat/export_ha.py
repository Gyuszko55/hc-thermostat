"""0.114.0: the one-click export – an instance's (or a whole house's) numbers as an Excel workbook or CSV files.

GET /api/hc_thermostat/export?entry_id=…&start=YYYY-MM-DD&end=YYYY-MM-DD&format=xlsx|csv[&house=1]
(logged in; the HC role must allow export – owner, installer, service).

Sheets (core/export.py writes them):
- Summary        – the instance(s), the period, who exported, which entities are in it;
- Detailed       – every listed number and on/off on a time grid (1–15 minutes by the period) from the recorder's
                   states – only for up to 31 days, and only as far back as the recorder keeps states;
- Hourly         – hourly means from the long-term statistics (kept for ever): reaches back a year;
- Daily          – per day: mean / min / max of a measurement, the day's change of a meter (energy, gas);
- Events         – every change of a text state (HC's decision, the preset, the heat source's state).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import logging
from typing import Any
from urllib.parse import quote

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .core import export as X
from .core import roles as R
from .roles_ha import allowed

_LOGGER = logging.getLogger(__name__)
URL = f"/api/{DOMAIN}/export"
MAX_DAYS = 366
DETAIL_DAYS = 31
BINARY_DOMAINS = ("binary_sensor", "switch", "input_boolean", "light", "fan")

TXT = {
    "hu": {"summary": "Összefoglaló", "detail": "Részletes", "hourly": "Óránként", "daily": "Napi", "events": "Események",
           "time": "Idő", "day": "Nap", "entity": "Entitás", "name": "Név", "value": "Érték", "instance": "Példány",
           "period": "Időszak", "made": "Készült", "by": "Készítette", "version": "HC verzió", "step": "Részletes lépésköz",
           "columns": "Oszlopok", "mean": "átlag", "min": "min", "max": "max", "change": "napi változás",
           "current": "mért", "target": "cél", "action": "működés", "no_detail": "nincs (31 napnál hosszabb időszak)",
           "minutes": "perc", "note": "Megjegyzés",
           "note_text": "A Részletes lap a recorder állapotaiból készül (ameddig a recorder megőrzi őket); "
                        "az Óránként és a Napi lap a hosszú távú statisztikából (évekre visszamenőleg)."},
    "en": {"summary": "Summary", "detail": "Detailed", "hourly": "Hourly", "daily": "Daily", "events": "Events",
           "time": "Time", "day": "Day", "entity": "Entity", "name": "Name", "value": "Value", "instance": "Instance",
           "period": "Period", "made": "Made", "by": "Made by", "version": "HC version", "step": "Detailed step",
           "columns": "Columns", "mean": "mean", "min": "min", "max": "max", "change": "change of the day",
           "current": "measured", "target": "target", "action": "action", "no_detail": "none (period over 31 days)",
           "minutes": "min", "note": "Note",
           "note_text": "The Detailed sheet comes from the recorder's states (as far back as the recorder keeps them); "
                        "the Hourly and Daily sheets from the long-term statistics (years back)."},
}


# --- which entities -----------------------------------------------------------------------------------------------
def _entries(hass, entry, house: bool) -> list:
    out = [entry]
    if house:
        from .info import house_links
        link = house_links(hass).get(entry.entry_id)
        if link is not None and link.host == entry.entry_id:
            for eid in link.members:
                e = hass.config_entries.async_get_entry(eid)
                if e is not None and e not in out:
                    out.append(e)
    return out


def entity_ids(hass, entries: list) -> list[str]:
    """The instances' own entities, then every entity their settings list (thermometers, relays, meters …)."""
    from .info import _listed_ids
    reg = er.async_get(hass)
    ids: list[str] = []
    for e in entries:
        ids += [r.entity_id for r in er.async_entries_for_config_entry(reg, e.entry_id) if not r.disabled_by]
    for e in entries:
        try:
            ids += _listed_ids(e, {**e.data, **e.options})
        except Exception:
            _LOGGER.debug("listed ids of %s", e.entry_id, exc_info=True)
    return [i for i in dict.fromkeys(ids) if isinstance(i, str) and "." in i]


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def classify(hass, ids: list[str]) -> dict[str, list[str]]:
    """number / onoff / climate / text, from the domain and the live state."""
    out: dict[str, list[str]] = {"number": [], "onoff": [], "climate": [], "text": []}
    for i in ids:
        dom = i.split(".", 1)[0]
        st = hass.states.get(i)
        if dom in ("climate", "water_heater"):
            out["climate"].append(i)
        elif dom in BINARY_DOMAINS:
            out["onoff"].append(i)
        elif dom in ("sensor", "number", "input_number", "counter") and (
                st is None or _num(st.state) is not None or (st.attributes or {}).get("unit_of_measurement")
                or (st.attributes or {}).get("state_class")):
            out["number"].append(i)
        else:
            out["text"].append(i)
    return out


def _label(hass, entity_id: str, extra: str | None = None) -> str:
    st = hass.states.get(entity_id)
    a = st.attributes if st is not None else {}
    name = a.get("friendly_name") or entity_id
    unit = a.get("unit_of_measurement")
    if extra:
        return f"{name} – {extra}"
    return f"{name} ({unit})" if unit else name


# --- reading ------------------------------------------------------------------------------------------------------
async def _states(hass, ids: list[str], start: datetime, end: datetime) -> dict:
    from .recorder_read import history
    return await history(hass, ids, start, end)


async def _statistics(hass, ids: list[str], start: datetime, end: datetime, period: str) -> dict:
    if not ids:
        return {}
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import statistics_during_period
    try:
        return await get_instance(hass).async_add_executor_job(
            statistics_during_period, hass, start, end, set(ids), period, None, {"mean", "min", "max", "change"})
    except Exception:
        _LOGGER.debug("No statistics", exc_info=True)
        return {}


def _t(v) -> datetime:
    return dt_util.utc_from_timestamp(v) if isinstance(v, (int, float)) else v


# --- the sheets ---------------------------------------------------------------------------------------------------
async def build(hass: HomeAssistant, entry, start_day: date, end_day: date, lang: str = "hu", house: bool = True,
                user_name: str | None = None) -> tuple[list[X.Sheet], str]:
    T = TXT.get(lang, TXT["en"])
    tz = dt_util.get_default_time_zone()
    start = dt_util.start_of_local_day(start_day)
    end = min(dt_util.start_of_local_day(end_day + timedelta(days=1)), dt_util.utcnow())
    entries = _entries(hass, entry, house)
    ids = entity_ids(hass, entries)
    kinds = classify(hass, ids)
    span = (end - start).total_seconds()
    sheets: list[X.Sheet] = []

    # detailed: states on a grid
    detail_cols: list[tuple[str, str, str]] = []  # (key, entity, part)
    for i in kinds["number"]:
        detail_cols.append((i, i, "state"))
    for i in kinds["onoff"]:
        detail_cols.append((i, i, "state"))
    for i in kinds["climate"]:
        detail_cols += [(f"{i}|c", i, "current_temperature"), (f"{i}|t", i, "temperature"), (f"{i}|a", i, "hvac_action")]
    step = X.step_for(span)
    events: list[list[Any]] = []
    states = {}
    if span <= DETAIL_DAYS * 86400 + 3600:
        states = await _states(hass, list(dict.fromkeys([e for _, e, _ in detail_cols] + kinds["text"])), start, end)
        series: dict[str, list] = {}
        for key, eid, part in detail_cols:
            pts = []
            for s in states.get(eid) or []:
                t = getattr(s, "last_updated", None) or getattr(s, "last_changed", None)
                if t is None:
                    continue
                v = s.state if part == "state" else (s.attributes or {}).get(part)
                pts.append((t, v))
            series[key] = pts
        rows = X.grid(series, [k for k, _, _ in detail_cols], start, end, step)
        head = [T["time"]] + [
            _label(hass, eid, {"current_temperature": T["current"], "temperature": T["target"],
                               "hvac_action": T["action"]}.get(part)) if part != "state" else _label(hass, eid)
            for _, eid, part in detail_cols]
        sheets.append(X.Sheet(T["detail"], head, rows, widths={0: 17}))
        for eid in kinds["text"] + kinds["climate"]:
            prev = object()
            for s in states.get(eid) or []:
                t = getattr(s, "last_changed", None)
                if t is None or t < start or s.state == prev:
                    prev = s.state
                    continue
                prev = s.state
                events.append([t, _label(hass, eid).split(" (")[0], s.state, eid])
        events.sort(key=lambda r: r[0])

    # hourly and daily from the long-term statistics
    stat_ids = kinds["number"]
    hourly = await _statistics(hass, stat_ids, start, end, "hour")
    have = [i for i in stat_ids if hourly.get(i)]
    if have:
        idx: dict[datetime, dict[str, Any]] = {}
        for i in have:
            for r in hourly[i]:
                t = _t(r.get("start"))
                v = r.get("mean") if r.get("mean") is not None else r.get("change")
                idx.setdefault(t, {})[i] = round(v, 4) if isinstance(v, float) else v
        rows = [[t] + [idx[t].get(i) for i in have] for t in sorted(idx)]
        sheets.append(X.Sheet(T["hourly"], [T["time"]] + [_label(hass, i) for i in have], rows, widths={0: 17}))
    daily = await _statistics(hass, stat_ids, start, end, "day")
    dhave = [i for i in stat_ids if daily.get(i)]
    if dhave:
        cols: list[tuple[str, str]] = []
        for i in dhave:
            sample = daily[i][0]
            if sample.get("mean") is not None:
                cols += [(i, "mean"), (i, "min"), (i, "max")]
            elif sample.get("change") is not None:
                cols.append((i, "change"))
        idx2: dict[date, dict[tuple[str, str], Any]] = {}
        for i in dhave:
            for r in daily[i]:
                d = dt_util.as_local(_t(r.get("start"))).date()
                for c in ("mean", "min", "max", "change"):
                    v = r.get(c)
                    if v is not None:
                        idx2.setdefault(d, {})[(i, c)] = round(v, 4) if isinstance(v, float) else v
        rows = [[d.isoformat()] + [idx2[d].get(c) for c in cols] for d in sorted(idx2)]
        sheets.append(X.Sheet(T["daily"], [T["day"]] + [f"{_label(hass, i)} {T[c]}" for i, c in cols], rows,
                              widths={0: 12}))
    if events:
        sheets.append(X.Sheet(T["events"], [T["time"], T["name"], T["value"], T["entity"]], events,
                              widths={0: 17, 1: 36, 2: 28, 3: 40}))

    from .core import __version__ as version
    summary = X.info_sheet(T["summary"], [
        (T["instance"], ", ".join(e.title for e in entries)),
        (T["period"], f"{start_day.isoformat()} – {end_day.isoformat()}"),
        (T["made"], dt_util.now().strftime("%Y-%m-%d %H:%M")),
        (T["by"], user_name or ""),
        (T["version"], version),
        (T["step"], f"{step // 60} {T['minutes']}" if states else T["no_detail"]),
        (T["columns"], len(ids)),
        (T["note"], T["note_text"]),
        *[(_label(hass, i), i) for i in ids],
    ])
    sheets.insert(0, summary)
    stem = entries[0].title if len(entries) == 1 else f"{entries[0].title}_haz" if lang == "hu" else f"{entries[0].title}_house"
    return sheets, stem


def parse_days(start: str | None, end: str | None, today: date) -> tuple[date, date]:
    e = date.fromisoformat(end) if end else today
    s = date.fromisoformat(start) if start else e - timedelta(days=6)
    if s > e:
        raise ValueError("the start is after the end")
    if (e - s).days + 1 > MAX_DAYS:
        raise ValueError(f"at most {MAX_DAYS} days")
    return s, e


class HcExportView(HomeAssistantView):
    url = URL
    name = f"api:{DOMAIN}:export"
    requires_auth = True

    async def get(self, request: web.Request) -> web.Response:
        hass: HomeAssistant = request.app["hass"]
        user = request.get("hass_user")
        if not allowed(hass, user, R.EXPORT):
            return web.Response(status=403, text="no access")
        q = request.query
        entry = hass.config_entries.async_get_entry(q.get("entry_id", ""))
        if entry is None or entry.domain != DOMAIN:
            return web.Response(status=404, text="no such HC instance")
        fmt = q.get("format", "xlsx")
        if fmt not in X.FORMATS:
            return web.Response(status=400, text="format: xlsx or csv")
        try:
            s, e = parse_days(q.get("start"), q.get("end"), dt_util.now().date())
        except ValueError as err:
            return web.Response(status=400, text=str(err))
        lang = q.get("lang") or (hass.config.language or "en")[:2]
        sheets, stem = await build(hass, entry, s, e, lang, q.get("house", "1") != "0",
                                   getattr(user, "name", None))
        tz = dt_util.get_default_time_zone()
        body, mime, ext = await hass.async_add_executor_job(X.render, sheets, fmt, tz)
        name = X.file_name(stem, datetime(s.year, s.month, s.day), datetime(e.year, e.month, e.day), ext)
        _LOGGER.info("HC export of %s (%s – %s, %s) by %s", entry.title, s, e, fmt, getattr(user, "name", "?"))
        ascii_name = name.encode("ascii", "replace").decode().replace("?", "_")
        return web.Response(body=body, content_type=mime, headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}",
            "Cache-Control": "no-store"})


def async_setup_export(hass: HomeAssistant) -> None:
    if hass.data.get(f"{DOMAIN}_export") or getattr(hass, "http", None) is None:
        return
    hass.data[f"{DOMAIN}_export"] = True
    hass.http.register_view(HcExportView())
