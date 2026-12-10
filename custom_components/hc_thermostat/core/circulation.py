"""0.111.0: the boiler's circulation, read from its flow and return pipe temperatures (a pump that stopped, an air lock,
closed valves) – warnings only: nothing here switches anything.

Seen on the author's on/off gas boiler (39 heating burns, 12-07..08): the flow rises 3–4 °C a minute (11–15 °C in
the first 4 minutes); the return hardly moves for 4–6 minutes and then follows (9–10 °C up after 15 minutes); flow
minus return stays below ~20 °C. A hot-water burn of a combi boiler looks different (the heating flow stands, the
return may rise above it): a burn with a hot-water signal (`dhw`, the instance's optional hot-water entity) or with
the return above the flow (12-03..10: all four burns that did not warm the flow were hot-water burns, each with it)
is not judged, and a burn fault counts only when `circ_confirm_burns` heating burns in a row show it.

A burn is judged from its first flame within a relay run (the relay on and the burner burning); a run already burning
when the watch started (a restart) is not judged. Checks:
- no_circulation: `circ_rise_after_min` minutes after the flame the flow rose less than `circ_rise_min_k` – no heat
  leaves the boiler (the pump stopped, an air lock, or the pipe sensor came off);
- poor_circulation: `circ_poor_after_min` minutes after the flame the return rose less than `circ_return_rise_min_k`
  or flow minus return is above `circ_delta_max_k` – the water does not come round (closed valves, a blockage);
- flow_too_hot: the flow is at or above `circ_flow_max_c` (at once; ends `circ_flow_hot_clear_k` below it);
- no_data (reported, no warning): the relay is on and a pipe reading is missing for `circ_no_data_min` minutes.
"""

from __future__ import annotations

from datetime import datetime, timedelta

STATES = ("ok", "no_circulation", "poor_circulation", "flow_too_hot", "no_data", "unwatched")
WARNINGS = ("no_circulation", "poor_circulation", "flow_too_hot")


class CirculationWatch:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self.state = "unwatched"
        self.since: datetime | None = None
        self._run = False  # a relay run is going on
        self._judge = False  # this run's start was seen (not a run found burning after a restart)
        self._t0: datetime | None = None  # the first flame of the run
        self._flow0: float | None = None
        self._flow_max: float | None = None
        self._ret_min: float | None = None
        self._ret_max: float | None = None
        self._rise_done = False
        self._poor_done = False
        self._started = False  # the watch has seen one update (a run burning at the first one is not judged)
        self._bad_rise = 0  # heating burns in a row that failed the check
        self._bad_poor = 0
        self._hot = False
        self._missing_since: datetime | None = None
        self._dhw = False  # this burn had hot water
        self.last: dict = {}  # the last judged burn: what was measured

    def update(self, now: datetime, relay_on: bool | None, burning: bool, flow: float | None,
               ret: float | None, watched: bool = True, dhw: bool = False) -> str:
        cfg = self.cfg
        if not watched:
            return self._set("unwatched", now)
        first = not self._started
        self._started = True
        if relay_on and not self._run:
            self._run, self._judge, self._t0 = True, not (first and burning), None
            self._rise_done = self._poor_done = False
            self._dhw = False
        elif not relay_on and self._run:
            self._run, self._t0 = False, None
        if self._run and burning and self._t0 is None and self._judge and flow is not None and ret is not None:
            self._t0, self._flow0, self._flow_max = now, flow, flow
            self._ret_min = self._ret_max = ret
        if self._t0 is not None:
            if dhw or (flow is not None and ret is not None and ret > flow + cfg.circ_dhw_margin_k):
                self._dhw = True  # hot water (the heating flow stands, the return warms): this burn is not judged
            if flow is not None:
                self._flow_max = max(self._flow_max, flow)
            if ret is not None:
                self._ret_min, self._ret_max = min(self._ret_min, ret), max(self._ret_max, ret)
            minutes = (now - self._t0).total_seconds() / 60
            if not self._rise_done and minutes >= cfg.circ_rise_after_min:
                self._rise_done = True
                rise = self._flow_max - self._flow0
                if not self._dhw:
                    self._bad_rise = self._bad_rise + 1 if rise < cfg.circ_rise_min_k else 0
                self.last = {"at": self._t0.isoformat(), "flow_start": round(self._flow0, 1),
                             "flow_rise": round(rise, 1), "hot_water": self._dhw}
            if not self._poor_done and minutes >= cfg.circ_poor_after_min and burning:
                self._poor_done = True
                ret_rise = self._ret_max - self._ret_min
                delta = (flow - ret) if flow is not None and ret is not None else None
                poor = ret_rise < cfg.circ_return_rise_min_k or (delta is not None and delta > cfg.circ_delta_max_k)
                if not self._dhw:
                    self._bad_poor = self._bad_poor + 1 if poor else 0
                self.last = {**self.last, "return_rise": round(ret_rise, 1),
                             "delta_t": round(delta, 1) if delta is not None else None}
        # a pipe reading missing while the relay is on
        if relay_on and (flow is None or ret is None):
            self._missing_since = self._missing_since or now
        else:
            self._missing_since = None
        if flow is not None:
            if flow >= cfg.circ_flow_max_c:
                self._hot = True
            elif flow < cfg.circ_flow_max_c - cfg.circ_flow_hot_clear_k:
                self._hot = False
        confirm = max(1, int(cfg.circ_confirm_burns))
        if self._hot:
            state = "flow_too_hot"
        elif self._bad_rise >= confirm:
            state = "no_circulation"
        elif self._bad_poor >= confirm:
            state = "poor_circulation"
        elif self._missing_since and (now - self._missing_since) >= timedelta(minutes=cfg.circ_no_data_min):
            state = "no_data"
        else:
            state = "ok"
        return self._set(state, now)

    def _set(self, state: str, now: datetime) -> str:
        if state != self.state:
            self.state, self.since = state, now
        return state

    @property
    def warning(self) -> bool:
        return self.state in WARNINGS

    def attributes(self) -> dict:
        return {"state": self.state, "since": self.since.isoformat() if self.since else None,
                "burns_without_rise": self._bad_rise, "burns_poor": self._bad_poor, "last_burn": dict(self.last)}
