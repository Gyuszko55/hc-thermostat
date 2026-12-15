"""The HC info panel's Energy view: an instance's (and its house's) daily energy against the outdoor temperature,
read from the recorder's long-term statistics – so a meter's days from before HC was installed count too.

Which meters, by the heat source:
- a burner (gas, pellet, oil, LPG), district heating, an electric heater: the instance's energy meter
  (`heat_energy_entity`) – its unit a day, and the heat = that × the instance's energy factor (kWh of heat per unit);
- a heat pump / an air conditioner run by a thermostat instance: the meter counts electricity; the heat is that × the
  typed COP, so an estimate (shown apart, never fitted as a measurement);
- the heat pump coordination: the electricity (`hp_energy_entity`, else the daily mean of `hp_power_entity`), the heat
  of HC's own heat meter sensor, the day's COP; the wood boiler's days (its thermometer's daily maximum at the wood
  threshold, or the wood signal) are marked – the wood's heat is not measured, so those days are left out of the fit;
- the house: the sum of every member's heat on the days each of them has a value, beside the house model's line.

Nothing here changes the regulation; the commands are read only.
"""

from __future__ import annotations

import logging
import math
from datetime import timedelta

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .core import roles as R
from .roles_ha import require
from .const import CONF_ENERGY_FACTOR, CONF_HEAT_ENERGY, CONF_HEAT_SOURCE, CONF_OUTDOOR, DOMAIN
from .core import energy_curve as ec
from .providers import ask

_LOGGER = logging.getLogger(__name__)

ELECTRIC = ("electric_heater", "electric_boiler", "storage_heater")
COP_TYPED = ("heat_pump", "air_conditioner")  # the meter counts electricity, the heat is a typed COP × it
POWER_KEYS = ("boiler_power_entity", "hp_power_entity")
TO_KWH = {"wh": 0.001, "kwh": 1.0, "mwh": 1000.0, "mj": 1 / 3.6, "gj": 1000 / 3.6}
DAYS_DEFAULT, DAYS_MAX = 180, 730
COP_DEFAULT = 3.0  # an air conditioner's / heat pump's seasonal COP when the typed factor is no believable COP
COP_RANGE = (1.5, 7.0)


def _conf(entry) -> dict:
    return {**entry.data, **entry.options}


def _unit(hass, entity_id: str | None) -> str | None:
    st = hass.states.get(entity_id) if entity_id else None
    return st.attributes.get("unit_of_measurement") if st is not None else None


def _kwh_per(unit: str | None) -> float | None:
    return TO_KWH.get(str(unit or "").strip().lower())


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def spec_of(hass, entry) -> dict:
    """What the Energy view reads for one instance: the entities and how a day's value is worked out."""
    from homeassistant.helpers import entity_registry as er
    conf, role = _conf(entry), _conf(entry).get("role", "standalone")
    src = conf.get(CONF_HEAT_SOURCE)
    s: dict = {"entry_id": entry.entry_id, "title": entry.title, "role": role, "source": src,
               "outdoor": conf.get(CONF_OUTDOOR) or None, "missing": []}
    if role == "hp_coord":
        reg = er.async_get(hass)
        s["heat"] = reg.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_hp_heat_energy")
        s["el"] = conf.get("hp_energy_entity") or None
        s["power"] = None if s["el"] else (conf.get("hp_power_entity") or None)
        s["wood"] = conf.get("wood_entity") or None
        s["wood_temp"] = conf.get("wood_temp_entity") or None
        s["wood_on"] = _num(conf.get("wood_on_above")) or 65.0
        s["source"] = "heat_pump"
        if not s["heat"]:
            s["missing"].append("heat_meter")
        if not s["el"] and not s["power"]:
            s["missing"].append("electricity")
    elif role in ("standalone", "zone", "central"):
        meter = conf.get(CONF_HEAT_ENERGY) or None
        s["meter"] = meter
        s["factor"] = _num(conf.get(CONF_ENERGY_FACTOR))
        s["meter_unit"] = _unit(hass, meter)
        s["electric"] = src in ELECTRIC or src in COP_TYPED or (s["meter_unit"] or "").lower() in ("wh", "kwh", "mwh")
        # a power reading stands for the energy only where it is the heat source's own consumption: a burner's
        # power entity is its electronics (fan, pump), not its heat
        s["power"] = None if meter or not (src in ELECTRIC or src in COP_TYPED) else next(
            (conf.get(k) for k in POWER_KEYS if conf.get(k)), None)
        s["estimated"] = src in COP_TYPED
        if s["estimated"]:  # the heat is the electricity × a COP: the typed factor when it is one, else a typical one
            f = s["factor"]
            s["cop"] = f if f is not None and COP_RANGE[0] <= f <= COP_RANGE[1] else COP_DEFAULT
            s["factor"] = s["cop"]
        if not meter and not s["power"]:
            # a room heated by the central system (a buffer, a heat pump): its heat is the heat source's
            s["missing"].append("external" if src == "external_heat" else "meter")
    else:  # a buffer, a mixing circuit, a HC Lite: no energy of their own
        s["missing"].append("role")
    if not s["outdoor"]:
        s["missing"].append("outdoor")
    return s


async def _stats(hass, ids: list[str], start, end) -> dict:
    ids = [i for i in dict.fromkeys(ids) if i]
    if not ids:
        return {}
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import statistics_during_period
    return await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, start, end, set(ids), "day", None, {"mean", "max", "change"})


async def _on_hours(hass, entity_id: str, start, end) -> dict[str, float]:
    """Hours per local day that a signal was on (a wood boiler's contact)."""
    from homeassistant.components.recorder import get_instance, history
    states = (await get_instance(hass).async_add_executor_job(
        lambda: history.state_changes_during_period(hass, start, end, entity_id, no_attributes=True,
                                                    include_start_time_state=True))).get(entity_id) or []
    out: dict[str, float] = {}
    for a, b in zip(states, [*states[1:], None]):
        if a.state not in ("on", "heat", "heating", "true", "True"):
            continue
        t0, t1 = max(a.last_changed, start), (b.last_changed if b is not None else end)
        while t0 < t1:
            day_end = dt_util.start_of_local_day(dt_util.as_local(t0)) + timedelta(days=1)
            seg = min(t1, day_end)
            k = dt_util.as_local(t0).date().isoformat()
            out[k] = out.get(k, 0.0) + (seg - t0).total_seconds() / 3600
            t0 = seg
    return out


def _by_day(rows: list[dict] | None, field: str) -> dict[str, float]:
    out = {}
    for r in rows or []:
        start = r.get("start")
        if isinstance(start, (int, float)):
            ts = dt_util.utc_from_timestamp(start / 1000 if start > 1e11 else start)  # milliseconds (websocket) or seconds
        else:
            ts = start
        if ts is None:
            continue
        v = _num(r.get(field))
        if v is not None:
            out[dt_util.as_local(ts).date().isoformat()] = v
    return out


async def daily_rows(hass, spec: dict, start, end) -> list[dict]:
    """One row a day for one instance: t_out, input (its meter's unit), heat_kwh, el_kwh, wood, estimated."""
    ids = [spec.get(k) for k in ("outdoor", "meter", "heat", "el", "power", "wood_temp")]
    st = await _stats(hass, [i for i in ids if i], start, end)
    t_out = _by_day(st.get(spec.get("outdoor")), "mean")
    rows: dict[str, dict] = {d: {"day": d, "t_out": t} for d, t in t_out.items()}

    def put(day, key, v):
        rows.setdefault(day, {"day": day, "t_out": None})[key] = v

    if spec["role"] == "hp_coord":
        for d, v in _by_day(st.get(spec.get("heat")), "change").items():
            put(d, "heat_kwh", max(0.0, v))
        if spec.get("el"):
            k = _kwh_per(_unit(hass, spec["el"])) or 1.0
            for d, v in _by_day(st.get(spec["el"]), "change").items():
                put(d, "el_kwh", max(0.0, v * k))
        elif spec.get("power"):
            k = 1.0 if str(_unit(hass, spec["power"]) or "").lower() == "kw" else 0.001
            for d, v in _by_day(st.get(spec["power"]), "mean").items():
                put(d, "el_kwh", max(0.0, v * k * 24))
        if spec.get("wood_temp"):
            for d, v in _by_day(st.get(spec["wood_temp"]), "max").items():
                put(d, "wood", v >= spec["wood_on"])
        elif spec.get("wood"):
            try:
                for d, h in (await _on_hours(hass, spec["wood"], start, end)).items():
                    put(d, "wood", h >= 0.5)
            except Exception:  # no recorder history for it: no wood days marked
                _LOGGER.debug("wood history of %s", spec["wood"], exc_info=True)
        rows_l = [r for r in rows.values() if r.get("heat_kwh") is not None or r.get("el_kwh") is not None]
        return ec.cop_rows(_in(sorted(rows_l, key=lambda r: r["day"]), start, end))
    if spec.get("meter"):
        unit, factor = spec.get("meter_unit"), spec.get("factor")
        k = _kwh_per(unit)
        for d, v in _by_day(st.get(spec["meter"]), "change").items():
            v = max(0.0, v)
            put(d, "input", v)
            if spec.get("electric") and k is not None:
                put(d, "el_kwh", v * k)
            if factor:
                put(d, "heat_kwh", v * factor)
            elif spec.get("electric") and k is not None and not spec.get("estimated"):
                put(d, "heat_kwh", v * k)
            put(d, "estimated", bool(spec.get("estimated")))
    elif spec.get("power"):
        k = 1.0 if str(_unit(hass, spec["power"]) or "").lower() == "kw" else 0.001
        for d, v in _by_day(st.get(spec["power"]), "mean").items():
            kwh = max(0.0, v * k * 24)
            put(d, "input", kwh)
            put(d, "el_kwh", kwh)
            put(d, "heat_kwh", kwh * (spec.get("factor") or 1.0) if spec.get("estimated") else kwh)
            put(d, "estimated", bool(spec.get("estimated")))
    return _in(sorted((r for r in rows.values() if r.get("input") is not None or r.get("heat_kwh") is not None),
                      key=lambda r: r["day"]), start, end)


def _in(rows: list[dict], start, end) -> list[dict]:
    """Whole days only: the statistics may hand over today's unfinished day too."""
    lo = dt_util.as_local(start).date().isoformat() if start is not None else ""
    hi = dt_util.as_local(end).date().isoformat() if end is not None else "9999"
    return [r for r in rows if lo <= r["day"] < hi]


def _model(entry) -> list[dict]:
    c = getattr(entry, "runtime_data", None)
    loss = getattr(getattr(c, "data", None), "loss_kw_per_k", None)
    gains = getattr(getattr(getattr(c, "supervisor", None), "heat_need", None), "gains_kw", None)
    target = getattr(getattr(c, "cfg", None), "target_home", None)
    try:
        return ec.model_line(loss, gains, target)
    except Exception:
        return []


def _members(hass, entry) -> list:
    """The instances drawn as one house with this one (house_links of the designer); just this one without it."""
    fn = ask(hass, "house_links")
    try:
        links = fn(hass) if fn is not None else {}
    except Exception:
        links = {}
    link = links.get(entry.entry_id)
    host = link.host if link is not None else entry.entry_id
    ids = [host, *(getattr(links.get(host), "members", None) or [])]
    loaded = {e.entry_id: e for e in hass.config_entries.async_entries(DOMAIN)}
    return [loaded[i] for i in dict.fromkeys(ids) if i in loaded]


def _plain_series(s: dict) -> dict:
    return {k: v for k, v in s.items() if not k.startswith("_")}


async def energy_curve(hass, entry, days: int = DAYS_DEFAULT) -> dict:
    end = dt_util.start_of_local_day()  # today is not over: up to last midnight
    start = end - timedelta(days=days)
    spec = spec_of(hass, entry)
    out: dict = {"entry_id": entry.entry_id, "title": entry.title, "role": spec["role"], "source": spec.get("source"),
                 "days": days, "start": start.date().isoformat(), "end": (end - timedelta(days=1)).date().isoformat(),
                 "missing": list(spec["missing"]), "input_unit": spec.get("meter_unit"),
                 "estimated": bool(spec.get("estimated")), "cop_used": spec.get("cop"), "entities": {k: spec.get(k) for k in
                                                                       ("outdoor", "meter", "heat", "el", "power", "wood", "wood_temp")}}
    rows = await daily_rows(hass, spec, start, end) if "role" not in spec["missing"] and spec.get("outdoor") else []
    heat = ec.series(rows, "heat_kwh")
    el = ec.series(rows, "el_kwh") if any(r.get("el_kwh") is not None for r in rows) else None
    inp = ec.series(rows, "input") if spec.get("meter") and not spec.get("electric") else None
    cop = ec.series(rows, "cop") if spec["role"] == "hp_coord" else None
    measures = {"heat_kwh": heat, "el_kwh": el, "input": inp, "cop": cop}
    out["measures"] = {k: {**_plain_series(v), "table": ec.table(v["_fit"], floor=None if k == "cop" else 0.0)}
                       for k, v in measures.items() if v is not None}
    out["wood_days"] = sum(1 for r in rows if r.get("wood"))
    # the house: every member's heat summed (a member without energy data is named, not guessed)
    house = None
    members = _members(hass, entry)
    if spec["role"] == "hp_coord":
        # the heat pump's heat on a day without wood is the house's heat demand (with the tank's losses); the wood's
        # heat is not measured – the house model's line of the house it heats stands beside it
        out["house"] = None
        out["model"] = next((ml for ml in (_model(m) for m in members) if ml), [])
        out["hp_house"] = True
    elif len(members) > 1:
        per, unmeasured, estimated = {}, [], []
        for m in members:
            ms = spec if m.entry_id == entry.entry_id else spec_of(hass, m)
            mrows = rows if m.entry_id == entry.entry_id else (
                await daily_rows(hass, ms, start, end) if not ms["missing"] or ms["missing"] == ["outdoor"] else [])
            if any(r.get("heat_kwh") is not None for r in mrows):
                per[m.title] = mrows
                if ms.get("estimated"):
                    estimated.append({"title": m.title, "cop": ms.get("cop")})
            elif not {"role", "external"} & set(ms["missing"]):  # a heat source without its numbers
                unmeasured.append(m.title)
        hr = ec.house_rows(per) if per else []
        # the outdoor reading of the house is this instance's (or the first member's that has one)
        t_by = {r["day"]: r.get("t_out") for r in rows if r.get("t_out") is not None}
        for r in hr:
            r["t_out"] = r.get("t_out") if r.get("t_out") is not None else t_by.get(r["day"])
        # a day that is an outlier at one heat source (a meter swap) is one of the house's too
        bad = {p["day"] for mr in per.values() for p in ec.series(mr, "heat_kwh")["other"] if p["why"] == "outlier"}
        house = ec.series([r for r in hr if r["day"] not in bad], "house_kwh")
        house["other"] += [{"day": r["day"], "t": round(r["t_out"], 2), "v": round(r["house_kwh"], 3), "why": "outlier"}
                           for r in hr if r["day"] in bad and r.get("t_out") is not None]
        out["house"] = {**_plain_series(house), "table": ec.table(house["_fit"]), "members": list(per),
                        "est_share": ec.est_share(hr), "estimated_members": estimated,
                        "unmeasured": unmeasured, "model": next((ml for ml in (_model(m) for m in members) if ml), [])}
    else:
        out["house"] = None
        out["model"] = _model(entry)
    out["summary"] = ec.summary(heat, el, inp, house, (out.get("house") or {}).get("est_share") or 0.0)
    out["rows_n"] = len(rows)
    return out


@require(R.VIEW)  # 0.114.0: by HC role (an administrator with no role is the owner)
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/energy_curve", vol.Required("entry_id"): str,
                                  vol.Optional("days", default=DAYS_DEFAULT): vol.All(vol.Coerce(int), vol.Range(min=14, max=DAYS_MAX))})
@websocket_api.async_response
async def ws_energy_curve(hass: HomeAssistant, connection, msg) -> None:
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "no such HC instance")
        return
    try:
        result = await energy_curve(hass, entry, msg["days"])
    except Exception as err:  # no recorder, a broken statistic: said, not a blank view
        _LOGGER.debug("energy curve of %s", entry.entry_id, exc_info=True)
        result = {"entry_id": entry.entry_id, "title": entry.title, "error": type(err).__name__, "measures": {}}
    connection.send_result(msg["id"], result)
