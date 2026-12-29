"""writing a target out (a mixing circuit's flow target to the PLC, the heat pump's ON/OFF and flow target):
when HC writes, and when it does not.

One writer per target: HC writes only when the value there differs from what it wants (or a keep-alive is due). If
the value changes to something HC did not write – the PLC, a person, an automation – that is a **conflict**: HC stops
writing that target and says so, until the value there is HC's own again (the other writer gave way) or the instance
is reloaded. HC never fights another writer.

No write:
- in shadow mode, while writing is paused (the instance's switch), or after a supervised trial ended;
- in the first `GRACE_S` after a start (the inputs settle; no stale or half-restored value goes out);
- when the output is unavailable or HC has no value.

confirmation wait (`confirm_s`, 60 s by default): a slow device (a cloud device such as Tuya) may report the
written value late, or first echo the old one. Until the value there is HC's own or `confirm_s` passed, HC neither
writes again nor calls a change foreign ("confirming"). A value that never comes back as HC's (no echo, refused,
rounded) is written again – at most `max_retries` times in a row for the same value; then "not_accepted": HC stops
writing that value and says so, until the value HC wants changes. Once the device confirmed, a later change is
someone else's as before (after `FOREIGN_AFTER_S`).

the device restarted: when the output was unavailable and comes back with another value (a PLC or heat pump
starting with its default), that is not a second writer: HC forgets the old confirmation and conflict and writes its
value again. A device that restarts without ever showing unavailable in Home Assistant cannot be told from another
writer – that stays a conflict.

supervised restore (a tester's request: a Tuya heat pump came back from off / auto with 12 °C, and HC – as
designed – stopped writing it as a "conflict"): optional (`restore_after_s` > 0, off by default). A conflict or a
value the device did not accept that lasts `restore_after_s` is written again – HC's value as it is now, so the safety
bans, frost protection and the wood priority still come first –, at most `restore_tries` times, `restore_after_s`
apart. A restore that holds for `restore_after_s` starts the count again. When every try failed the output is "failed":
HC stops writing it and says so (a problem sensor, Repairs, the diagram) until the value it wants changes or the
device shows HC's value again.

The trial (`trial` mode, `trial_hours`): writing for a limited time; then the instance goes back to shadow by itself
and a notification says so. Permanent writing is the `active` mode, chosen with a confirmation.
"""

from __future__ import annotations

import math

from dataclasses import dataclass
from datetime import datetime, timedelta

GRACE_S = 120.0
FOREIGN_AFTER_S = 5.0  # a change this long after HC's own write is someone else's


@dataclass
class OutputGuard:
    tolerance: float = 0.25  # °C (0 for an on/off output)
    keepalive_s: float = 0.0  # re-send the same value this often (a PLC with a timeout); 0 = off
    confirm_s: float = 60.0  # wait this long for the device to confirm a write
    max_retries: int = 3  # unconfirmed re-writes of the same value before "not_accepted"
    last_value: float | None = None
    last_at: datetime | None = None
    confirmed: bool = False  # the device reported HC's last written value
    unconfirmed: int = 0  # re-writes of the same value that the device did not confirm
    conflict: bool = False
    conflict_value: float | None = None
    writes: int = 0
    dropped: bool = False  # the output was unavailable since the last decision with a value
    restore_after_s: float = 0.0  # write a lasting conflict again after this long (0 = off, as before)
    restore_tries: int = 3  # at most this many restores, then "failed"
    restore_count: int = 0
    restore_at: datetime | None = None  # the last restore (or the start of the problem before the first one)
    problem_since: datetime | None = None
    ok_since: datetime | None = None  # the restored value holds since
    failed: bool = False
    failed_want: float | None = None

    def _reset_restore(self) -> None:
        self.restore_count, self.restore_at, self.problem_since, self.ok_since = 0, None, None, None
        self.failed, self.failed_want = False, None

    def _problem(self, now: datetime, want: float, status: str) -> tuple[bool, str]:
        """a conflict / an unaccepted value – restore it when that is on and due, else report it."""
        if self.restore_after_s <= 0:
            return False, status
        self.ok_since = None
        if self.problem_since is None:
            self.problem_since = now
        ref = self.restore_at or self.problem_since
        if (now - ref).total_seconds() < self.restore_after_s:
            return False, status
        if self.restore_count >= self.restore_tries:
            self.failed, self.failed_want = True, want
            return False, "failed"
        self.restore_count += 1
        self.restore_at = now
        self.conflict, self.conflict_value, self.confirmed, self.unconfirmed = False, None, False, 0
        self.last_at = None
        return True, "restore"

    def _ok(self, now: datetime) -> None:
        """The value is HC's: a restore that held for `restore_after_s` starts the count again."""
        self.problem_since = None
        if self.restore_count and self.confirmed:
            self.ok_since = self.ok_since or now
            if (now - self.ok_since).total_seconds() >= self.restore_after_s:
                self._reset_restore()

    def decide(self, now: datetime, want: float | None, current: float | None, current_changed: datetime | None,
               uptime_s: float) -> tuple[bool, str]:
        """(write?, status) – status: write | keepalive | in_sync | confirming | not_accepted | no_value | unavailable |
        grace | conflict."""
        if want is None:
            return False, "no_value"
        if current is None:
            self.dropped = True
            return False, "unavailable"
        if uptime_s < GRACE_S:
            return False, "grace"
        tol = self.tolerance
        if self.failed:  # given up – until HC wants another value or the device shows HC's again
            if (self.failed_want is not None and abs(want - self.failed_want) > tol) or abs(current - want) <= tol:
                self._reset_restore()
                self.conflict, self.conflict_value, self.unconfirmed = False, None, 0
                self.confirmed, self.last_at = False, None  # a clean start, as after a restart of the unit
            else:
                return False, "failed"
        if self.dropped:
            self.dropped = False
            if self.last_value is not None and abs(current - self.last_value) > tol:
                # back after a restart with its own value: not someone else – write again, from a clean state
                self.conflict, self.conflict_value, self.confirmed, self.unconfirmed = False, None, False, 0
                self.last_at = None
                if abs(current - want) > tol:
                    return True, "write"
        wait = max(FOREIGN_AFTER_S, self.confirm_s)
        retry = False  # writing the same value again, unconfirmed
        if self.last_value is not None and self.last_at is not None and not self.conflict:
            since_change = (current_changed - self.last_at).total_seconds() if current_changed is not None else None
            if abs(current - self.last_value) <= tol:
                if not self.confirmed:
                    self.confirmed, self.unconfirmed = True, 0
            elif self.confirmed:
                # it was HC's value and then moved: someone else (as in 0.56.0)
                if since_change is not None and since_change > FOREIGN_AFTER_S:
                    self.conflict, self.conflict_value = True, current
            elif (now - self.last_at).total_seconds() < wait:
                return False, "confirming"  # the device has not reported HC's value yet
            elif since_change is not None and since_change > wait:
                self.conflict, self.conflict_value = True, current  # changed after the wait, never HC's: foreign
            else:
                retry = abs(want - self.last_value) <= tol  # no echo, refused or rounded: try again (counted)
        if self.conflict:
            if abs(current - self.last_value) <= tol or abs(current - want) <= tol:
                self.conflict, self.conflict_value = False, None  # the other writer gave way
            else:
                self.conflict_value = current
                return self._problem(now, want, "conflict")
        if abs(current - want) > tol:
            if retry and self.unconfirmed >= self.max_retries:
                return self._problem(now, want, "not_accepted")
            return True, "write"
        self._ok(now)
        if self.keepalive_s > 0 and (self.last_at is None or (now - self.last_at).total_seconds() >= self.keepalive_s):
            return True, "keepalive"
        return False, "in_sync"

    def wrote(self, now: datetime, value: float) -> None:
        again = (self.last_value is not None and not self.confirmed
                 and abs(value - self.last_value) <= self.tolerance)
        self.unconfirmed = self.unconfirmed + 1 if again else 0
        self.last_value, self.last_at, self.confirmed = value, now, False
        self.writes += 1

    def state(self) -> dict:
        return {"last_value": self.last_value, "last_at": self.last_at.isoformat() if self.last_at else None,
                "confirmed": self.confirmed, "dropped": self.dropped, "unconfirmed": self.unconfirmed, "conflict": self.conflict, "conflict_value": self.conflict_value, "writes": self.writes,
                "restore_count": self.restore_count, "restore_tries": self.restore_tries if self.restore_after_s > 0 else None,
                "failed": self.failed}


MODES = ("shadow", "trial", "active")


def effective(mode: str, trial_start: datetime | None, trial_hours: float, now: datetime) -> tuple[bool, datetime | None]:
    """(writing?, trial end) for a mode; a trial with no start yet is not writing (the coordinator starts it)."""
    if mode == "active":
        return True, None
    if mode == "trial" and trial_start is not None:
        end = trial_start + timedelta(hours=trial_hours)
        return now < end, end
    return False, None


ROUND_MODES = ("device", "half_up", "whole_up")  # how a flow target is rounded before it is written


def round_target(value: float, step: float, mode: str = "device") -> float:
    """a flow target on the output's grid. `device`: the entity's own step, to the nearest – a value exactly halfway
    goes up (0.117.0: Python's round() went to the even step, so 32.5 → 32 but 31.5 → 32 on a 1 °C step; a heating
    target must not land colder than asked for a tie); `half_up` / `whole_up`: up to 0.5 / 1 (a unit that mishandles
    decimals gets 36.1 → 37; HC keeps its decimals)."""
    if mode == "whole_up":
        step = max(float(step or 0), 1.0)
    elif mode == "half_up":
        step = max(float(step or 0), 0.5)
    if not step or step <= 0:
        return value
    if mode in ("half_up", "whole_up"):
        return round(math.ceil(round(value / step, 6)) * step, 3)
    return round(math.floor(round(value / step, 6) + 0.5) * step, 3)


def snap_number(attrs: dict, value: float) -> float:
    """review: a number setpoint as the entity can hold it – on its own step (to the nearest), within its
    min / max. HC compares and writes this, so a device on whole degrees is not rewritten every step for 45.5 °C."""
    step = attrs.get("step")
    step = float(step) if isinstance(step, (int, float)) and step > 0 else 0.0
    value = round_target(float(value), step, "device")
    lo, hi = attrs.get("min"), attrs.get("max")
    if isinstance(lo, (int, float)):
        value = max(float(lo), value)
    if isinstance(hi, (int, float)):
        value = min(float(hi), value)
    return value
