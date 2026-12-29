"""a mixing circuit fed from a buffer tank: the flow target it should get. Shadow only (information): HC works
the target out and shows it; the PLC / mixer keeps driving its own valve, pump and safety limits. Writing the target to
a number comes later and only after a supervised trial.

The rooms keep their own HC zones (TPI / PWM on their valves). The circuit only reads them:
- a zone has a lasting demand when it asked for heat (hvac_action heating) at any time in the last `circuit_hold_s`
  (30 minutes): a TPI pulse switching off for some minutes does not drop the demand;
- raw target = curve at the room target + room correction:
      t_room + slope × max(t_room − outdoor, 0) + shift + kp × min(deficit, DEFICIT_CAP)
  t_room: the highest target of the zones with a lasting demand; with none the highest target of all the
  circuit's zones, so a TPI / PWM pause does not drop the water to a 20 °C room's curve – whether the water flows is
  the circuit's demand (the pump enable), a separate output; `circuit_room` (20 °C) only when no zone has a target, or
  always without demand when `circuit_idle_keep` is off (the behaviour before 0.62.0);
  deficit: the largest (target − room temperature) of those zones;
  clamped to [`circuit_flow_min`, `circuit_flow_max`] – the floor circuit's maximum (36 °C in the reference house) is
  the water's flow limit, not the floor surface limit; that protection stays on the hydraulic / PLC side.
- no outdoor reading: no raw target; the given-out one stays (no guess from a lost sensor).
- the given-out target follows the raw one through core/setpoint_hold.py (deadband, confirmation, interval, rise limit).

the tank cap (`circuit_tank_cap`; a linked buffer only – off by default since 0.64.1, so an update never
changes a live PLC setpoint by itself): the mixer cannot give warmer water than the
tank's top holds, so the target given to it is min(demanded, top − `circuit_margin`) – the limit on a 0.5 °C grid (a
tank cooling by 0.1 °C does not rewrite the mixer). Three values: the demanded target (the hold's output – this one
goes to the heat pump coordination, which must see the real need), the one given to the mixer, and the shortfall.
- a cooling tank lowers it at once (no confirmation); when the tank warms up again it rises by at most
  `circuit_max_rise` every `circuit_confirm_s` until it reaches the demanded target;
- a limit below `circuit_flow_min`: the minimum is given out (the mixer is fully open anyway) and the state is
  `cold` (a warning);
- no fresh top reading: the last one is used for TANK_STALE_S (15 minutes, `stale`), then no cap (`no_data`, a
  warning) – the demanded target is given out.

Defaults per circuit type (all settable): radiator slope 1.2, 30–55 °C, kp 2, ΔT 10; floor slope 0.5, 22–36 °C, kp 1,
ΔT 5.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .setpoint_hold import HoldConfig, HoldResult, SetpointHold

import math

TANK_STALE_S = 900.0  # the last tank top reading keeps capping this long
CAP_STATES = ("off", "ok", "limited", "cold", "stale", "no_data")
DEFICIT_CAP = 3.0  # °C of room deficit that still raises the water
# the slow room feedback (trim): a zone this far below its target while it asks is hungry; within TRIM_OK it holds
TRIM_UNDER = 0.3
TRIM_OK = 0.1
TRIM_STEP_MAX_GAP_S = 600.0  # a longer gap between two steps is not counted

KINDS = ("radiator", "floor")
DEFAULTS = {
    "radiator": {"circuit_slope": 1.2, "circuit_flow_min": 30.0, "circuit_flow_max": 55.0, "circuit_kp": 2.0,
                 "circuit_dt": 10.0},
    "floor": {"circuit_slope": 0.5, "circuit_flow_min": 22.0, "circuit_flow_max": 36.0, "circuit_kp": 1.0,
              "circuit_dt": 5.0},
}


@dataclass
class CircuitConfig:
    circuit_kind: str = "radiator"
    circuit_slope: float = 1.2
    circuit_shift: float = 0.0
    circuit_room: float = 20.0
    circuit_flow_min: float = 30.0
    circuit_flow_max: float = 55.0
    circuit_kp: float = 2.0
    circuit_dt: float = 10.0  # the circuit's flow − return at design (for the usable heat of the tank)
    circuit_margin: float = 2.0  # the tank's top must be this much above the flow target
    circuit_hold_s: float = 1800.0  # a zone that asked within this counts as a lasting demand
    circuit_deadband: float = 1.5
    circuit_confirm_s: float = 600.0
    circuit_min_interval_s: float = 1500.0
    circuit_max_rise: float = 3.0
    circuit_urgent: float = 5.0
    circuit_idle_keep: bool = True  # without demand the curve stays at the zones' targets
    circuit_tank_cap: bool = False  # the mixer's target at most the tank's top − margin (off by default)
    # a tester's buffer house: the flow follows the rooms' lasting shortfall – every circuit_trim_s the water
    # goes up by circuit_trim_step when most zones heated almost all the time and still stayed below, and down when all
    # held their targets with less than half the time; within ±circuit_trim_max, kept over a restart. Off by default:
    # an update must not move a live mixer's setpoint by itself (as the tank cap, 0.64.1)
    circuit_room_trim: bool = False
    circuit_trim_step: float = 0.5
    circuit_trim_s: float = 3600.0
    circuit_trim_max: float = 5.0
    # watching the chain demand → pump → flow (core/circuit_watch.py; watching only, never writes)
    circuit_watch: bool = True
    circuit_watch_pump_s: float = 600.0
    circuit_watch_flow_s: float = 900.0
    circuit_watch_flow_c: float = 1.0

    @classmethod
    def from_conf(cls, conf: dict) -> "CircuitConfig":
        kind = conf.get("circuit_kind") if conf.get("circuit_kind") in KINDS else "radiator"
        known = cls.__dataclass_fields__
        values = {**DEFAULTS[kind], **{k: v for k, v in conf.items() if k in known and v is not None}}
        values["circuit_kind"] = kind
        return cls(**values)

    def hold(self) -> HoldConfig:
        return HoldConfig(self.circuit_deadband, self.circuit_confirm_s, self.circuit_min_interval_s,
                          self.circuit_max_rise, self.circuit_urgent)


@dataclass(frozen=True)
class ZoneReading:
    name: str
    asking: bool  # hvac_action heating now
    target: float | None = None
    indoor: float | None = None
    fault: bool = False


@dataclass(frozen=True)
class CircuitDecision:
    now: datetime
    target: float | None  # given out
    raw: float | None  # worked out, within the limits
    reason: str  # see HoldResult.reason
    demand: bool  # a lasting demand in the circuit
    lasting: tuple = ()  # zones with a lasting demand
    asking: tuple = ()  # zones asking now
    outdoor: float | None = None
    t_room: float | None = None
    deficit: float = 0.0
    details: dict = field(default_factory=dict)
    demand_target: float | None = None  # the demanded (uncapped) target – the heat pump's need
    cap: float | None = None  # the tank's limit (top − margin, on a 0.5 °C grid; None: no cap)
    cap_state: str = "off"  # see CAP_STATES
    shortfall: float = 0.0  # demanded − given out


class MixingCircuit:
    def __init__(self, cfg: CircuitConfig | None = None) -> None:
        self.cfg = cfg or CircuitConfig()
        self.hold = SetpointHold(self.cfg.hold())
        self.last_ask: dict[str, datetime] = {}
        # the tank cap
        self.out: float | None = None
        self.out_at: datetime | None = None
        self.limited = False
        self.top: float | None = None
        self.top_at: datetime | None = None
        # the slow room feedback and its window
        self.trim = 0.0
        self.trim_at: datetime | None = None
        self.trim_why: str | None = None
        self._tw_start: datetime | None = None
        self._tw_last: datetime | None = None
        self._tw = {"s": 0.0, "hungry": 0.0, "easy": 0.0, "ask": 0.0}

    def cap(self, now: datetime, given: float | None, top: float | None, linked: bool) -> tuple:
        """(target for the mixer, limit, state) from the demanded target and the tank's top."""
        cfg = self.cfg
        if not linked or not cfg.circuit_tank_cap:
            self.out, self.limited = given, False
            return given, None, "off"
        state = "ok"
        if top is not None:
            self.top, self.top_at = top, now
        elif self.top is not None and self.top_at is not None and (now - self.top_at).total_seconds() <= TANK_STALE_S:
            top, state = self.top, "stale"
        else:
            self.out, self.limited = given, False
            return given, None, "no_data"
        limit = math.floor((top - cfg.circuit_margin) * 2 + 1e-9) / 2
        cold = limit < cfg.circuit_flow_min
        if cold:
            limit = cfg.circuit_flow_min
        if given is None:
            self.out, self.limited = None, False
            return None, limit, state
        want = min(given, limit)
        prev = self.out
        if prev is None or want <= prev or not self.limited:
            out = want  # down at once; an uncapped target already went through the hold
        elif self.out_at is None or (now - self.out_at).total_seconds() >= cfg.circuit_confirm_s:
            out = min(want, prev + cfg.circuit_max_rise)  # back up after a cap: step by step
        else:
            out = prev
        if out != prev:
            self.out_at = now
        self.out = out
        self.limited = out < given - 1e-9
        if cold:
            state = "cold"  # the tank cannot give even the minimum
        elif self.limited and state == "ok":
            state = "limited"  # a stale reading stays "stale" (it may be limiting by an old value)
        return out, limit, state

    def raw(self, outdoor: float | None, t_room: float, deficit: float) -> float | None:
        cfg = self.cfg
        if outdoor is None:
            return None
        flow = (t_room + cfg.circuit_slope * max(t_room - outdoor, 0.0) + cfg.circuit_shift
                + cfg.circuit_kp * min(max(deficit, 0.0), DEFICIT_CAP) + (self.trim if cfg.circuit_room_trim else 0.0))
        return round(flow, 2)

    def _trim_window(self, now: datetime) -> None:
        self._tw_start = self._tw_last = now
        self._tw = {"s": 0.0, "hungry": 0.0, "easy": 0.0, "ask": 0.0}

    def observe_trim(self, now: datetime, zones: list[ZoneReading], outdoor: float | None) -> None:
        """the rooms' lasting answer moves the water slowly – not the reading of the moment (circuit_kp),
        but an hour of it: most zones asking and still TRIM_UNDER below for 3/4 of it → up; every zone within TRIM_OK
        of its target for 9/10 of it while asking less than half the time → down. A tank too cold to give more (the
        cap limits) does not count as hungry: more water could not come."""
        cfg = self.cfg
        if not cfg.circuit_room_trim:
            self.trim, self.trim_why = 0.0, None
            self._trim_window(now)
            return
        if self._tw_start is None or self._tw_last is None:
            self._trim_window(now)
            return
        dt = (now - self._tw_last).total_seconds()
        self._tw_last = now
        read = [z for z in zones if not z.fault and z.target is not None and z.indoor is not None]
        if 0 < dt <= TRIM_STEP_MAX_GAP_S and read and outdoor is not None:
            w = self._tw
            w["s"] += dt
            hungry = sum(1 for z in read if z.asking and z.target - z.indoor >= TRIM_UNDER)
            if hungry >= max(1, math.ceil(len(read) / 2)) and not self.limited:
                w["hungry"] += dt
            if all(z.indoor >= z.target - TRIM_OK for z in read):
                w["easy"] += dt
            w["ask"] += dt * sum(1 for z in read if z.asking) / len(read)
        if (now - self._tw_start).total_seconds() < cfg.circuit_trim_s:
            return
        w, step, top = self._tw, cfg.circuit_trim_step, cfg.circuit_trim_max
        if w["s"] >= 0.5 * cfg.circuit_trim_s:
            if w["hungry"] >= 0.75 * w["s"] and self.trim < top:
                self.trim, self.trim_why, self.trim_at = round(min(top, self.trim + step), 2), "rooms_short", now
            elif w["easy"] >= 0.9 * w["s"] and w["ask"] < 0.5 * w["s"] and self.trim > -top:
                self.trim, self.trim_why, self.trim_at = round(max(-top, self.trim - step), 2), "rooms_easy", now
        self._trim_window(now)

    def trim_info(self) -> dict:
        w, s = self._tw, self._tw["s"] or 0.0
        pct = (lambda k: round(100 * w[k] / s) if s > 0 else None)  # noqa: E731
        return {"trim": self.trim, "trim_why": self.trim_why,
                "trim_at": self.trim_at.isoformat() if self.trim_at else None,
                "trim_hungry_pct": pct("hungry"), "trim_easy_pct": pct("easy"), "trim_duty_pct": pct("ask")}

    def step(self, now: datetime, zones: list[ZoneReading], outdoor: float | None, tank_top: float | None = None,
             tank_linked: bool = False) -> CircuitDecision:
        cfg = self.cfg
        names = {z.name for z in zones}
        for gone in [n for n in self.last_ask if n not in names]:
            self.last_ask.pop(gone)
        for z in zones:
            if z.asking and not z.fault:
                self.last_ask[z.name] = now
        lasting = [z for z in zones if not z.fault and z.name in self.last_ask
                   and (now - self.last_ask[z.name]).total_seconds() <= cfg.circuit_hold_s]
        targets = [z.target for z in lasting if z.target is not None]
        room_from = "demand" if targets else "default"
        if not targets and cfg.circuit_idle_keep:
            targets = [z.target for z in zones if not z.fault and z.target is not None]
            room_from = "zones" if targets else "default"
        t_room = max(targets) if targets else cfg.circuit_room
        deficits = [z.target - z.indoor for z in lasting if z.target is not None and z.indoor is not None]
        deficit = round(max([0.0, *deficits]), 2)
        self.observe_trim(now, zones, outdoor)
        raw = self.raw(outdoor, t_room, deficit)
        res: HoldResult = self.hold.step(now, raw, cfg.circuit_flow_min, cfg.circuit_flow_max)
        details = {"curve": None if outdoor is None else round(t_room + cfg.circuit_slope * max(t_room - outdoor, 0.0)
                                                                 + cfg.circuit_shift, 2),
                   "correction": round(cfg.circuit_kp * min(deficit, DEFICIT_CAP), 2),
                   "next_allowed": res.next_allowed.isoformat() if res.next_allowed else None,
                   "last_change": self.hold.last_change.isoformat() if self.hold.last_change else None,
                   "changed": res.changed, "room_from": room_from}
        if outdoor is not None:
            # shadow only, nothing acts on it: the outdoor-only reference curve at the circuit's reference room
            # temperature, and how much the live room target, the deficit correction and the trim each add on top – the
            # data to judge a weather-led water target where the room asks for time first, not for warmer water
            ref = round(cfg.circuit_room + cfg.circuit_slope * max(cfg.circuit_room - outdoor, 0.0) + cfg.circuit_shift, 2)
            details["shadow_ref"] = {"ref_curve": ref, "ref_room": cfg.circuit_room,
                                     "room_lift": round(details["curve"] - ref, 2),
                                     "correction": details["correction"],
                                     "trim": round(self.trim, 2) if cfg.circuit_room_trim else 0.0,
                                     "raw": raw}
        if cfg.circuit_room_trim:
            details.update(self.trim_info())
        if raw is None:
            details["no_outdoor"] = True
        out, limit, cap_state = self.cap(now, res.value, tank_top, tank_linked)
        shortfall = round(res.value - out, 1) if res.value is not None and out is not None else 0.0
        return CircuitDecision(now, out, res.raw, res.reason, bool(lasting), tuple(z.name for z in lasting),
                               tuple(z.name for z in zones if z.asking and not z.fault), outdoor, t_room, deficit,
                               details, res.value, limit, cap_state, shortfall)

    def state(self, now: datetime) -> dict:
        return {"hold": self.hold.state(now), "last_ask": {k: v.isoformat() for k, v in self.last_ask.items()},
                "cap": {"out": self.out, "out_at": self.out_at.isoformat() if self.out_at else None,
                        "limited": self.limited, "top": self.top,
                        "top_at": self.top_at.isoformat() if self.top_at else None},
                "trim": {"value": self.trim, "why": self.trim_why, "at": self.trim_at.isoformat() if self.trim_at else None,
                         "start": self._tw_start.isoformat() if self._tw_start else None, "window": dict(self._tw)}}

    def restore(self, data: dict, now: datetime) -> None:
        self.hold.restore(data.get("hold") or {}, now)
        cap = data.get("cap") or {}
        try:
            self.out = None if cap.get("out") is None else float(cap["out"])
            self.limited = bool(cap.get("limited"))
            self.top = None if cap.get("top") is None else float(cap["top"])
            self.out_at = datetime.fromisoformat(cap["out_at"]) if cap.get("out_at") else None
            self.top_at = datetime.fromisoformat(cap["top_at"]) if cap.get("top_at") else None
        except (TypeError, ValueError):
            self.out, self.limited, self.top, self.out_at, self.top_at = None, False, None, None, None
        trim = data.get("trim") or {}
        try:
            self.trim = max(-self.cfg.circuit_trim_max, min(self.cfg.circuit_trim_max, float(trim.get("value") or 0.0)))
            self.trim_why = trim.get("why")
            self.trim_at = datetime.fromisoformat(trim["at"]) if trim.get("at") else None
            if trim.get("start"):
                self._tw_start = self._tw_last = datetime.fromisoformat(trim["start"])
                tw = {k: float((trim.get("window") or {}).get(k, 0.0)) for k in ("s", "hungry", "easy", "ask")}
                # audit HC-188: a damaged window (NaN / inf / negative) starts again from zero
                ok = all(math.isfinite(v) and v >= 0 for v in tw.values())
                self._tw = tw if ok else {"s": 0.0, "hungry": 0.0, "easy": 0.0, "ask": 0.0}
        except (TypeError, ValueError):
            self.trim, self.trim_why, self.trim_at = 0.0, None, None
        for k, v in (data.get("last_ask") or {}).items():
            try:
                self.last_ask[k] = datetime.fromisoformat(v)
            except (TypeError, ValueError):
                continue


def tank_need_flow(demanded: float | None, landed: float | None) -> float | None:
    """0.117.0: the flow the tank must be able to give for this circuit – the demanded (uncapped) target, or what
    really lands on the mixer when its step rounds it up (31.5 °C demanded, the 1 °C step writes 32: the mixer asks
    for 32 °C water). Never below the demanded one: a tank cap lowering the given-out target does not lower the need."""
    if demanded is None:
        return None
    return demanded if landed is None else max(demanded, landed)


def output_range_issue(flow_min: float, flow_max: float, out_min: float | None, out_max: float | None) -> dict | None:
    """0.117.0: where the circuit's own flow range reaches outside the output's (a number's min / max): the output
    then cuts the target silently (27 °C asked, a 28–38 number holds 28). None: the circuit's range fits."""
    found = {}
    if out_min is not None and flow_min < out_min - 1e-9:
        found["low"] = {"circuit": flow_min, "output": out_min}
    if out_max is not None and flow_max > out_max + 1e-9:
        found["high"] = {"circuit": flow_max, "output": out_max}
    return found or None
