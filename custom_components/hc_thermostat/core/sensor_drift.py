"""0.112.0: a room thermometer that drifted – the reading HC decides by, checked against witness thermometers in the
same room (warnings only: the heating still follows the reading).

A thermometer that goes wrong in a believable way (a battery running down, a sensor moved next to a radiator or
into the sun, a recalibration) passes every other check: it is fresh, it changes, its value is possible. Two or
more other thermometers in the room see it. Each witness has its own lasting offset from the reading (seen in the
author's living room over a week, 10-minute samples: −0.01 / −0.02 / −0.24 °C, spread 0.11–0.18), so it is learned:
the mean over the first `drift_learn_h` hours, then followed slowly (`drift_tau_h`) – only by samples within
`drift_learn_band_k` of it, so a jump is not learned away. A drift slower than that time constant is partly learned
too; the check is for the faults that come in hours or days.

Each step: the witnesses' readings less their offsets, their median; the reading minus that median. When it is
above `drift_limit_k` for `drift_after_min` minutes:
- reference_off: at least `drift_min_witnesses` witnesses, and they agree among themselves (within the limit) –
  the reading is the odd one out;
- disagree: one witness, or witnesses that do not agree either – there is a difference, not who is wrong.
"""

from __future__ import annotations

import statistics
from datetime import datetime, timedelta

STATES = ("ok", "learning", "reference_off", "disagree", "no_data", "unwatched")
WARNINGS = ("reference_off", "disagree")


class DriftWatch:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self.state = "unwatched"
        self.since: datetime | None = None
        self.diff: float | None = None
        self.offsets: dict[str, float] = {}
        self.learned_s: dict[str, float] = {}
        self._off_since: datetime | None = None
        self._last: datetime | None = None

    def update(self, now: datetime, reading: float | None, witnesses: dict[str, float | None]) -> str:
        cfg = self.cfg
        if not witnesses:
            return self._set("unwatched", now)
        dt = 0.0 if self._last is None else min(max((now - self._last).total_seconds(), 0.0), 300.0)
        self._last = now
        if reading is None:
            self._off_since = None
            return self._set("no_data", now)
        learn_s = cfg.drift_learn_h * 3600.0
        ready: list[float] = []
        for entity, value in witnesses.items():
            if value is None:
                continue
            dev = value - reading
            done = self.learned_s.get(entity, 0.0)
            if done < learn_s:  # the first hours: the plain mean
                if dt > 0:
                    off = self.offsets.get(entity, dev)
                    self.offsets[entity] = off + (dev - off) * dt / (done + dt)
                    self.learned_s[entity] = done + dt
                else:
                    self.offsets.setdefault(entity, dev)
                continue
            off = self.offsets[entity]
            if abs(dev - off) <= cfg.drift_learn_band_k and dt > 0:
                self.offsets[entity] = off + (dev - off) * dt / (cfg.drift_tau_h * 3600.0)
            ready.append(value - self.offsets[entity])
        if not ready:
            self._off_since, self.diff = None, None
            return self._set("learning", now)
        self.diff = round(reading - statistics.median(ready), 2)
        if abs(self.diff) > cfg.drift_limit_k:
            self._off_since = self._off_since or now
        else:
            self._off_since = None
        if self._off_since is None or now - self._off_since < timedelta(minutes=cfg.drift_after_min):
            return self._set("ok", now)
        # once the reading is blamed, the witnesses may spread twice as far before it is only "a difference" (a slow
        # witness lags in a warm-up for a while – the warning must not flicker)
        spread = cfg.drift_limit_k * (2.0 if self.state == "reference_off" else 1.0)
        agree = max(ready) - min(ready) <= spread
        blame = len(ready) >= max(2, int(cfg.drift_min_witnesses)) and agree
        return self._set("reference_off" if blame else "disagree", now)

    def _set(self, state: str, now: datetime) -> str:
        if state != self.state:
            self.state, self.since = state, now
        return state

    @property
    def warning(self) -> bool:
        return self.state in WARNINGS

    def state_dict(self) -> dict:
        return {"offsets": dict(self.offsets), "learned_s": dict(self.learned_s)}

    def restore(self, data: dict, witnesses) -> None:
        """The learned offsets of the witnesses still set (a witness taken out forgets its offset)."""
        keep = set(witnesses or ())
        for key, target in (("offsets", self.offsets), ("learned_s", self.learned_s)):
            for entity, value in ((data or {}).get(key) or {}).items():
                if entity in keep and isinstance(value, (int, float)) and value == value and abs(value) < 1e7:
                    target[entity] = float(value)

    def attributes(self) -> dict:
        learn_s = self.cfg.drift_learn_h * 3600.0
        return {"state": self.state, "since": self.since.isoformat() if self.since else None, "difference": self.diff,
                "witnesses": {e: {"offset": round(o, 2), "learned": self.learned_s.get(e, 0.0) >= learn_s}
                              for e, o in self.offsets.items()}}
