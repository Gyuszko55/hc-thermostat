"""0.90.0: the heat pump's operating phases, its frost-protection loss, the seasonal performance factor (SPF) and the
tank balance – diagnostics only, nothing here changes the regulation.

Every reading (every 30 s with the coordination) falls into one phase:
- heating: the compressor runs (a fresh compressor frequency > 0, else a power reading above `hp_running_w`);
- defrost: the unit says so (a climate's hvac_action "defrosting" or the defrost signal);
- circulation: water flows but the compressor stands – the unit's own frost protection or a pump overrun;
- standby: no flow, the compressor stands – only the electronics;
- unknown: no fresh power or water reading to tell.

The electricity of *every* interval counts (trapezoid between two fresh power readings at most `max_gap_s` apart, or
the growth of an energy counter when one is given), booked to the phase at the start of the interval. While water
flows backwards through a cold unit (defrost, frost circulation: the return warmer than the flow) the heat taken off
the water is the frost loss: flow × (T_in − T_out) × 0.06977 × factor.

SPF = the net heat (given off by the heat meter, core/heat_meter.py, less the frost loss) / all the electricity of the same period – the
compressor, circulation, defrost and standby together (within what the power meter measures). It is shown only with
enough coverage (the time a power reading was valid) and electricity; otherwise None, never a nice false number.

Periods: the day, the month and the heating season (from 1 September), kept over restarts; the last closed day is
kept too. The tank balance of a day: heat in − frost loss − the change of the stored heat (a tank volume is needed) =
the heat that went to the house together with the tank's and the pipes' losses; telling those two apart needs heat
meters on the circuits, which HC does not invent.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .heat_meter import WATER_KW

PHASES = ("heating", "defrost", "circulation", "standby", "unknown")
STATE_VERSION = 1
MIN_COVERAGE = 0.8  # SPF only above this share of the period with a valid power reading
MIN_EL_KWH = 0.5  # ... and with at least this much electricity
SEASON_MONTH = 9  # the heating season starts on 1 September


@dataclass(frozen=True)
class PhSample:
    now: datetime
    flow: float | None  # l/min, None: no fresh reading
    t_out: float | None
    t_in: float | None
    p_el_w: float | None  # W, None: no fresh reading
    busy: bool = False  # defrost
    compressor_active: bool | None = None  # a fresh Hz reading > 0 (None: not given / stale)
    running_w: float = 100.0
    min_flow: float = 0.5
    factor: float = 1.0
    heat_total_kwh: float | None = None  # the heat meter's counter (its growth is the heat given off)
    energy_kwh: float | None = None  # an electricity counter (kWh), when one is given
    stored_kwh: float | None = None  # the tank's stored heat, when its volume is known
    hz_stale: bool = False  # 0.92.1 (audit HC-164): a compressor reading is set up but not fresh


def phase_of(s: PhSample) -> str:
    flowing = s.flow is not None and s.flow >= s.min_flow
    if s.busy:
        return "defrost"
    if s.compressor_active is True or (s.compressor_active is None and not s.hz_stale and s.p_el_w is not None
                                       and s.p_el_w > s.running_w):
        return "heating"
    if s.compressor_active is None and s.hz_stale:
        return "unknown"  # 0.92.1 (audit HC-164): no fresh compressor reading – the power alone does not say heating
    if flowing:
        return "circulation"
    if s.flow is not None and (s.p_el_w is not None or s.compressor_active is False):
        return "standby"
    return "unknown"


def _loss_kw(s: PhSample) -> float:
    if s.flow is None or s.t_out is None or s.t_in is None or s.flow < s.min_flow:
        return 0.0
    return max(0.0, s.flow * (s.t_in - s.t_out) * WATER_KW * s.factor)


def _empty() -> dict:
    return {"s": 0.0, "covered_s": 0.0, "heat_kwh": 0.0, "el_kwh": 0.0, "loss_kwh": 0.0,
            "phases": {p: {"s": 0.0, "el_kwh": 0.0, "loss_kwh": 0.0} for p in PHASES},
            "stored_start": None, "stored_end": None}


def season_of(now: datetime) -> str:
    y = now.year if now.month >= SEASON_MONTH else now.year - 1
    return f"{y}/{(y + 1) % 100:02d}"


def spf(t: dict) -> float | None:
    if not t or t["s"] <= 0 or t["covered_s"] / t["s"] < MIN_COVERAGE or t["el_kwh"] < MIN_EL_KWH:
        return None
    # 0.90.2 (review): the net heat – what defrost and frost circulation took back off the water is deducted
    return round(max(0.0, t["heat_kwh"] - t["loss_kwh"]) / t["el_kwh"], 2)


def summary(t: dict, cop: float | None = None) -> dict:
    """A period in numbers: SPF, coverage, the electricity and minutes by phase, the frost loss, and how much of the
    gap between the COP and the SPF the circulation and the defrost explain."""
    if not t:
        return {}
    el = t["el_kwh"]
    by = {p: {"min": round(v["s"] / 60), "el_kwh": round(v["el_kwh"], 3), "loss_kwh": round(v["loss_kwh"], 3)}
          for p, v in t["phases"].items()}
    out = {"spf": spf(t), "coverage_pct": round(100 * t["covered_s"] / t["s"]) if t["s"] > 0 else None,
           "heat_kwh": round(t["heat_kwh"], 3), "net_heat_kwh": round(max(0.0, t["heat_kwh"] - t["loss_kwh"]), 3),
           "spf_gross": (round(t["heat_kwh"] / t["el_kwh"], 2) if spf(t) is not None else None), "el_kwh": round(el, 3), "frost_loss_kwh": round(t["loss_kwh"], 3),
           "phases": by}
    if el > 0:
        non = {p: t["phases"][p]["el_kwh"] for p in ("circulation", "defrost", "standby")}
        out["el_share_pct"] = {p: round(100 * v / el) for p, v in non.items()}
    if cop is not None and out["spf"] is not None and cop > out["spf"]:
        extra = sum(t["phases"][p]["el_kwh"] for p in ("circulation", "defrost", "standby"))
        if extra > 0:
            frost = t["phases"]["circulation"]["el_kwh"] + t["phases"]["defrost"]["el_kwh"]
            out["gap_frost_pct"] = round(100 * frost / extra)
    if t.get("stored_start") is not None and t.get("stored_end") is not None:
        d_store = t["stored_end"] - t["stored_start"]
        out["tank"] = {"heat_in_kwh": round(t["heat_kwh"], 2), "frost_loss_kwh": round(t["loss_kwh"], 2),
                       "stored_change_kwh": round(d_store, 2),
                       "to_house_and_losses_kwh": round(t["heat_kwh"] - t["loss_kwh"] - d_store, 2)}
    return out


class PhaseMeter:
    def __init__(self, max_gap_s: float = 120.0) -> None:
        self.max_gap_s = max_gap_s
        self.periods: dict[str, tuple[str, dict]] = {}  # "day" | "month" | "season" -> (key, totals)
        self.last_day: tuple[str, dict] | None = None
        self._last: PhSample | None = None
        self.phase: str = "unknown"

    def _period(self, kind: str, key: str) -> dict:
        cur = self.periods.get(kind)
        if cur is None or cur[0] != key:
            if kind == "day" and cur is not None:
                self.last_day = cur
            cur = (key, _empty())
            self.periods[kind] = cur
        return cur[1]

    def step(self, s: PhSample) -> str:
        keys = {"day": s.now.date().isoformat(), "month": s.now.strftime("%Y-%m"), "season": season_of(s.now)}
        totals = [self._period(k, v) for k, v in keys.items()]
        phase = phase_of(s)
        prev, self._last, self.phase = self._last, s, phase
        for t in totals:
            if s.stored_kwh is not None:
                if t["stored_start"] is None:
                    t["stored_start"] = s.stored_kwh
                t["stored_end"] = s.stored_kwh
        if prev is None:
            return phase
        dt = (s.now - prev.now).total_seconds()
        if not 0 < dt <= self.max_gap_s:
            return phase  # a gap (a restart, missing readings) adds nothing and is never filled in
        p0 = phase_of(prev)
        heat = 0.0
        if s.heat_total_kwh is not None and prev.heat_total_kwh is not None:
            heat = max(0.0, s.heat_total_kwh - prev.heat_total_kwh)
        el, covered = None, False
        stuck = (s.energy_kwh is not None and prev.energy_kwh is not None and s.energy_kwh == prev.energy_kwh
                 and s.p_el_w is not None and prev.p_el_w is not None and min(s.p_el_w, prev.p_el_w) > s.running_w)
        if stuck:
            # 0.92.1 (audit HC-162): a counter that stands while the power meter shows the unit running is not "no
            # electricity" (a SPF of 30) – the power integrates instead
            el, covered = (prev.p_el_w + s.p_el_w) / 2 / 1000 * dt / 3600, True
        elif s.energy_kwh is not None and prev.energy_kwh is not None \
                and 0 <= s.energy_kwh - prev.energy_kwh <= max(0.05, 50.0 * dt / 3600):
            # 0.92.1 (audit HC-184): at most what 50 kW draws in the interval – a counter jump (a reset, a unit change)
            # is no electricity; the power integrates then
            el, covered = s.energy_kwh - prev.energy_kwh, True
        elif s.p_el_w is not None and prev.p_el_w is not None:
            el, covered = (prev.p_el_w + s.p_el_w) / 2 / 1000 * dt / 3600, True
        loss = 0.0
        if p0 in ("defrost", "circulation"):
            loss = (_loss_kw(prev) + _loss_kw(s)) / 2 * dt / 3600
        for t in totals:
            t["s"] += dt
            t["heat_kwh"] += heat
            ph = t["phases"][p0]
            ph["s"] += dt
            if covered:
                t["covered_s"] += dt
                t["el_kwh"] += el
                ph["el_kwh"] += el
            t["loss_kwh"] += loss
            ph["loss_kwh"] += loss
        return phase

    def info(self, cop_today: float | None = None, cop_total: float | None = None) -> dict:
        get = lambda k: self.periods.get(k, (None, None))  # noqa: E731
        out = {"phase": self.phase}
        for kind, cop in (("day", cop_today), ("month", None), ("season", cop_total)):
            key, t = get(kind)
            out[kind] = {"key": key, **summary(t, cop)} if t else None
        if self.last_day:
            out["yesterday"] = {"key": self.last_day[0], **summary(self.last_day[1])}
        return out

    # --- persistence ------------------------------------------------------------------------------------------------
    def state(self) -> dict:
        return {"v": STATE_VERSION, "periods": {k: [v[0], v[1]] for k, v in self.periods.items()},
                "last_day": list(self.last_day) if self.last_day else None}

    def restore(self, data: dict | None) -> None:
        """The totals come back; the last reading does not – the time while HA was down adds nothing."""
        if not data or data.get("v") != STATE_VERSION:
            return
        try:
            for k, (key, t) in (data.get("periods") or {}).items():
                if k in ("day", "month", "season") and isinstance(t, dict) and "phases" in t:
                    base = _empty()
                    base.update({x: t.get(x, base[x]) for x in base if x != "phases"})
                    for p in PHASES:
                        base["phases"][p].update(t["phases"].get(p) or {})
                    self.periods[k] = (str(key), base)
            ld = data.get("last_day")
            if ld and isinstance(ld[1], dict):
                self.last_day = (str(ld[0]), ld[1])
        except (TypeError, ValueError, KeyError):
            self.periods, self.last_day = {}, None
