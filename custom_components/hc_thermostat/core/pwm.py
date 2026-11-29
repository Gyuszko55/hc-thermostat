"""Turns a demand into on/off while always respecting the device limits."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from .clock import rebase, parse_dt
from .model import HcConfig


class Pwm:
    def __init__(self, cfg: HcConfig) -> None:
        self._cfg = cfg
        self.output = False
        self.last_change: datetime | None = None
        self.cycle_start: datetime | None = None
        self._deferred = False  # refused by the load limit: the cycle starts again when the room is granted
        # useful seconds a cycle wanted but did not get (0.47.0: with a valve delay; 0.48.1: for every relay, and also
        # what a shortened run left over) – carried into the next cycles, so small demands add up to a real run
        self.carry_s = 0.0
        self._small = 0.0  # useful seconds too few for the minimum run (carried whole)
        self._short = 0.0  # useful seconds a run capped by the minimum pause could not give (carried)
        self._delay = max(0.0, cfg.valve_delay_s)  # the delay of this cycle: none when the relay stays on into it

    def _on_time(self, demand: float) -> float:
        """The run of this cycle in seconds. 0.48.1 (an outside review, measured): a full cycle only when the useful
        demand itself reaches it – before, the valve delay was added first and a 40 % demand already ran without a
        break (15-minute cycle, 10-minute delay: 17 % or 97 %, nothing between). A run cut by the minimum off time
        leaves its missing useful seconds to the carry."""
        cfg = self._cfg
        useful = max(0.0, min(1.0, demand)) * cfg.cycle_s
        if useful > 0:
            useful = min(cfg.cycle_s, useful + self.carry_s)  # small demands of earlier cycles add up
        full_at = cfg.cycle_s - cfg.min_off_s
        # 0.92.0 (own finding, audit HC-064): a minimum run longer than the cycle let nothing run, not even at 100 %
        # demand; it now counts as one cycle (the run itself still lasts the minimum – step() holds it)
        if useful < min(cfg.min_on_s, cfg.cycle_s):
            on = 0.0
        elif useful >= full_at:
            on = cfg.cycle_s
        else:
            on = min(useful + self._delay, full_at)  # the valve opens and the pump starts first
        self._small = useful if on == 0.0 else 0.0
        self._short = max(0.0, useful - (on - self._delay)) if 0.0 < on < cfg.cycle_s else 0.0
        return on

    def _carry(self, demand: float, new_cycle: bool) -> None:
        """At a new cycle the past cycle hands on a demand too small for the minimum run, or the useful seconds its
        run lost to the minimum pause (bounded by one cycle). A run missed for another reason (the minimum pause, a
        load limit, a demand that fell) is not carried: the regulator asks again. No demand clears it."""
        cfg = self._cfg
        if demand <= 0 or (cfg.valve_delay_s <= 0 and not cfg.pwm_carry):
            self.carry_s = 0.0
        elif new_cycle and self.cycle_start is not None:
            ran = self._burned_this_cycle()
            self.carry_s = max(0.0, min(cfg.cycle_s, self._short if ran else self._small))
        if new_cycle:
            self._delay = 0.0 if self.output else max(0.0, cfg.valve_delay_s)  # still on: the water is already warm

    def step(self, now: datetime, demand: float,
             allow_on: Callable[[bool], bool] | None = None) -> tuple[bool, str | None]:
        """allow_on(renew): a shared load limit (0.28.0) – asked before switching on, and by a zone that stays on
        into a new cycle (renew=True); refused, the cycle starts again later and the relay stays (or goes) off."""
        cfg = self._cfg
        # 0.78.2 (M5): a clock that jumped back – a switch time in the future would hold the relay ON, a cycle start
        # in the future would ask for ON with any demand
        self.last_change = rebase(now, self.last_change, self.output, cfg.min_on_s)
        if self.cycle_start is not None and self.cycle_start > now:
            self.cycle_start = None
        new_cycle = self.cycle_start is None or (now - self.cycle_start).total_seconds() >= cfg.cycle_s
        self._carry(demand, new_cycle)
        if new_cycle:
            self.cycle_start = now
        want = (now - self.cycle_start).total_seconds() < self._on_time(demand)
        if cfg.pwm_midcycle_start and not want and not self.output and not new_cycle and not self._deferred \
                and self._on_time(demand) > 0 \
                and not self._burned_this_cycle() and self._off_long_enough(now):
            # 0.44.2: a demand that grows past the minimum run only mid-cycle (the cycle began below it) used to wait
            # for the next cycle – up to a whole cycle (30 min) with the room under its target. Start a cycle now.
            self.cycle_start, want = now, True
        if allow_on is not None and want and self.output and new_cycle and not allow_on(True):
            self.output, self.last_change = False, now  # its minimum run is long over: hand over to a waiting zone
            return False, "load_limit"
        if want == self.output:
            return self.output, None
        if self.last_change is not None:
            since = (now - self.last_change).total_seconds()
            if self.output and since < cfg.min_on_s:
                return self.output, "min_on"
            if not self.output and since < cfg.min_off_s:
                return self.output, "min_off"
        if want and allow_on is not None and not allow_on(False):
            self.cycle_start, self._deferred = now, True  # the on-time starts when the room is granted: staggered
            return False, "load_limit"
        if want and (self._deferred or not self._burned_this_cycle()):
            # 0.44.5 (as Versatile Thermostat #2194): a start delayed by the minimum off time used to lose the delay
            # from its run (40 %, 30-min cycle: 8 instead of 12 min). The cycle begins when the burner really starts.
            self.cycle_start = now
        self._deferred = False
        self.output, self.last_change = want, now
        return self.output, None

    def _burned_this_cycle(self) -> bool:
        """On now, or switched within this cycle (an on, or the off of a run that reached into it)."""
        return self.output or (self.last_change is not None and self.cycle_start is not None
                               and self.last_change > self.cycle_start)

    def _off_long_enough(self, now: datetime) -> bool:
        return self.last_change is None or (now - self.last_change).total_seconds() >= self._cfg.min_off_s

    def force_off(self, now: datetime) -> bool:
        """Off at once, ignoring the minimum run time: a safety limit (floor temperature) was hit."""
        if self.output:
            self.output, self.last_change = False, now
        return False

    def state(self) -> dict:
        return {
            "output": self.output,
            "last_change": self.last_change.isoformat() if self.last_change else None,
            "cycle_start": self.cycle_start.isoformat() if self.cycle_start else None,
            "carry_s": round(self.carry_s, 1),
        }

    def restore(self, data: dict) -> None:
        self.output = bool(data.get("output", False))
        self.last_change = parse_dt(data.get("last_change"))
        self.cycle_start = parse_dt(data.get("cycle_start"))
        try:
            c = float(data.get("carry_s") or 0.0)
            # 0.92.1 (audit HC-193): within one cycle, a damaged value none
            self.carry_s = max(0.0, min(float(self._cfg.cycle_s), c)) if c == c and abs(c) != float("inf") else 0.0
        except (TypeError, ValueError):
            self.carry_s = 0.0
