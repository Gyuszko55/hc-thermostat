"""Combination matrix: every heat source x system x control the setup offers, through the safety rules.

An external review (12-10) named the risk of a feature-rich controller: every new function combines with every old
one, and a rule checked on one house may not hold on another. This file runs each valid combination – a source and
a system the matrix does not call unfit (`cell(...).status != NOT_RECOMMENDED`), with every control `controls()`
offers for it – built the way the integration and hcd build it (`build_config`), through the same scenarios, and
checks the rules that must hold whatever the combination is:

- a life-safety stop, an instance switched off, an open window, a warm room, a hot floor and a restart at the target
  start no heat;
- frost protection heats even when the instance is off or the window is open;
- a cold room heats (each drive in its own way: relay, flow temperature, a managed thermostat, an AC);
- without a room reading only a source with a blind fallback heats (electric heat does not);
- a saved and restored state gives the same next decision;
- a day on a simulated house: no error, a relay keeps its minimum on / off times, the room ends warmer and not far
  above the target.

Where a drive has no heat of its own (TRV heads only) or waits for a window of its own (a storage heater's charge on
controlled power), the rule says so instead of skipping the combination.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.defaults import electric_floor, floor_system  # noqa: E402
from core.drives import drive  # noqa: E402
from core.matrix import SOURCES, SYSTEMS, Status, cell, controls  # noqa: E402
from core.model import Decision, Inputs, Presence, Reading, Reason  # noqa: E402
from core.settings_schema import build_config  # noqa: E402
from core.supervisor import Supervisor  # noqa: E402

T0 = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
STEP = 30.0

COMBOS = [(so, sy, c) for so in SOURCES for sy in SYSTEMS if cell(sy, so).status != Status.NOT_RECOMMENDED
          for c in controls(so, sy)]
IDS = [f"{so}-{sy}-{c}" for so, sy, c in COMBOS]


def _conf(source: str, system: str, control: str, **extra) -> dict:
    # a day without the night program, the learning and the season held still: the rule, not the time of day
    return {"heat_source": source, "system": system, "control": control, "night_start": "00:00",
            "night_end": "00:00", "learning_enabled": False, "season_enabled": False, **extra}


def _steps(sup: Supervisor, n: int, **kw) -> Decision:
    d = None
    for i in range(n):
        d = sup.step(Inputs(now=T0 + timedelta(seconds=STEP * i), **kw))
    return d


def _heats(d: Decision) -> bool:
    """Any heat asked for: a relay on, a flow temperature, or a managed thermostat / AC set to heat."""
    return bool(d.output) or d.flow_setpoint is not None or (d.external is not None and d.external.hvac == "heat")


def _floor_kw(system: str, source: str, value: float = 20.0) -> dict:
    # an electric floor heats only with a floor reading (no blind heat on a heating mat)
    return {"floor": Reading(value)} if electric_floor(system, source) else {}


def _no_heat(d: Decision) -> None:
    assert not d.output and d.flow_setpoint is None, d
    assert d.external is None or d.external.hvac == "off", d


def test_the_matrix_is_not_empty():
    assert len(COMBOS) > 150
    assert {c for _, _, c in COMBOS} >= {"tpi", "pid", "onoff", "curve", "external", "ac", "storage", "trv"}


@pytest.mark.parametrize("source,system,control", COMBOS, ids=IDS)
class TestEveryCombination:
    def _sup(self, source, system, control, **extra) -> Supervisor:
        return Supervisor(build_config(_conf(source, system, control, **extra)))

    def test_safety_stop_starts_nothing(self, source, system, control):
        d = _steps(self._sup(source, system, control), 3, indoor=Reading(17.0), outdoor=Reading(-5.0),
                   safety_stop=True, safety=(("smoke", "binary_sensor.x"),), **_floor_kw(system, source))
        assert d.reason == Reason.SAFETY_STOP
        _no_heat(d)

    def test_safety_stop_wins_over_frost(self, source, system, control):
        d = _steps(self._sup(source, system, control), 3, indoor=Reading(4.0), outdoor=Reading(-15.0),
                   safety_stop=True, safety=(("gas", "binary_sensor.x"),), **_floor_kw(system, source, 4.0))
        assert d.reason == Reason.SAFETY_STOP
        _no_heat(d)

    def test_switched_off_starts_nothing(self, source, system, control):
        d = _steps(self._sup(source, system, control), 3, indoor=Reading(17.0), outdoor=Reading(0.0), enabled=False,
                   **_floor_kw(system, source))
        assert d.reason == Reason.DISABLED
        _no_heat(d)

    def test_open_window_starts_nothing(self, source, system, control):
        sup = self._sup(source, system, control)
        # a run already started keeps its minimum on time (a heat pump's longer one), then the window stops it
        n = int((sup.cfg.window_delay_s + max(sup.cfg.min_on_s, sup.cfg.hp_min_on_s)) / STEP) + 3
        d = _steps(sup, n, indoor=Reading(17.0), outdoor=Reading(0.0), window_open=True, **_floor_kw(system, source))
        assert d.reason in (Reason.WINDOW, Reason.AC_PAUSE), d
        assert not _heats(d), d

    def test_warm_room_starts_nothing(self, source, system, control):
        d = _steps(self._sup(source, system, control), 3, indoor=Reading(25.0), outdoor=Reading(0.0),
                   **_floor_kw(system, source))
        if drive(control).managed:
            # `output` of a managed thermostat / AC is its heat mode, not a relay of HC's
            assert d.flow_setpoint is None, d
        else:
            assert not d.output and d.flow_setpoint is None, d
        if d.external is not None and d.external.hvac == "heat":
            # a managed thermostat keeps its heat mode, at the house's target – it stops by itself
            assert d.external.target <= d.target + 0.01, d

    def test_hot_floor_starts_nothing(self, source, system, control):
        d = _steps(self._sup(source, system, control), 3, indoor=Reading(17.0), outdoor=Reading(0.0),
                   floor=Reading(35.0))
        assert d.reason == Reason.FLOOR_LIMIT
        assert not d.output and d.flow_setpoint is None, d

    def test_restart_at_the_target_starts_no_burn(self, source, system, control):
        sup = self._sup(source, system, control)
        target = sup.step(Inputs(now=T0 - timedelta(minutes=5), indoor=Reading(20.0), outdoor=Reading(0.0),
                                 uptime_s=1e9, **_floor_kw(system, source))).target
        fresh = self._sup(source, system, control)
        d = _steps(fresh, 3, indoor=Reading(target - 0.1), outdoor=Reading(0.0), uptime_s=10.0,
                   **_floor_kw(system, source))
        if drive(control).relay:
            assert not d.output, d

    def test_frost_heats_when_switched_off(self, source, system, control):
        d = _steps(self._sup(source, system, control), 3, indoor=Reading(5.0), outdoor=Reading(-10.0), enabled=False,
                   **_floor_kw(system, source, 5.0))
        assert d.reason == Reason.FROST, d
        if drive(control).switches:
            assert _heats(d), d

    def test_frost_heats_with_the_window_open(self, source, system, control):
        sup = self._sup(source, system, control)
        n = int(sup.cfg.window_delay_s / STEP) + 3
        d = _steps(sup, n, indoor=Reading(5.0), outdoor=Reading(-10.0), window_open=True,
                   **_floor_kw(system, source, 5.0))
        assert d.reason == Reason.FROST, d
        if drive(control).switches:
            assert _heats(d), d

    def test_cold_room_heats(self, source, system, control):
        d = _steps(self._sup(source, system, control), 3, indoor=Reading(17.0), outdoor=Reading(0.0),
                   **_floor_kw(system, source))
        dr = drive(control)
        if not dr.switches:
            assert not d.output and d.reason == Reason.REGULATING, d  # TRV heads only: the heads get the target
        elif control == "storage":
            assert d.reason in (Reason.STORAGE_CHARGE, Reason.STORAGE_WAIT), d  # charges in its power window
        else:
            assert _heats(d), d

    def test_lost_room_reading(self, source, system, control):
        sup = self._sup(source, system, control)
        d = _steps(sup, 3, indoor=Reading(None), outdoor=Reading(0.0))
        if _heats(d) and not drive(control).managed:
            # only a blind fallback heats without a room reading (a water loop's boiler: frost safety) – never an
            # electric heater in the room or a heating mat
            assert sup.cfg.sensor_lost_demand > 0, d
            assert d.reason == Reason.SENSOR_LOST, d
        if drive(control).managed:
            # a thermostat / AC of its own regulates by its own sensor; HC leaves it at the target, never above
            assert d.external is None or d.external.target <= d.target + 0.01, d
        elif source == "electric_heater" or electric_floor(system, source):
            _no_heat(d)

    def test_away_target_is_not_above_home(self, source, system, control):
        home = _steps(self._sup(source, system, control), 3, indoor=Reading(18.0), outdoor=Reading(0.0),
                      **_floor_kw(system, source))
        away = _steps(self._sup(source, system, control), 3, indoor=Reading(18.0), outdoor=Reading(0.0),
                      presence=Presence.AWAY, **_floor_kw(system, source))
        assert away.target <= home.target, (away, home)

    def test_restored_state_gives_the_same_decision(self, source, system, control):
        a = self._sup(source, system, control)
        kw = dict(indoor=Reading(19.0), outdoor=Reading(0.0), **_floor_kw(system, source))
        _steps(a, 20, **kw)
        b = self._sup(source, system, control)
        b.restore(a.state())
        nxt = Inputs(now=T0 + timedelta(seconds=STEP * 20), **kw)
        da, db = a.step(nxt), b.step(nxt)
        assert (da.reason, da.output, da.target, da.flow_setpoint, da.external) == \
               (db.reason, db.output, db.target, db.flow_setpoint, db.external)


# --- a day on a simulated house ---------------------------------------------------------------------------------

def _house(system: str, source: str):
    import sim
    if floor_system(system) and not electric_floor(system, source):
        return sim.slab_house(indoor=17.0, outdoor=0.0)
    if system in ("fan_coil", "room_unit"):
        return sim.light_house(indoor=17.0, outdoor=0.0)
    return sim.radiator_house(indoor=17.0, outdoor=0.0)


RELAY = [(so, sy, c) for so, sy, c in COMBOS if drive(c).relay]


@pytest.mark.parametrize("source,system,control", RELAY, ids=[f"{so}-{sy}-{c}" for so, sy, c in RELAY])
def test_a_day_on_a_house(source, system, control):
    cfg = build_config(_conf(source, system, control))
    house = _house(system, source)
    sup = Supervisor(cfg)
    now, runs, last, since = T0, [], None, T0
    target = None
    for _ in range(int(24 * 3600 / STEP)):
        d = sup.step(Inputs(now=now, indoor=Reading(round(house.indoor, 1)), outdoor=Reading(house.outdoor),
                            floor=Reading(min(house.indoor + 3.0, 26.0))))
        target = d.target
        if last is not None and d.output != last:
            runs.append((last, (now - since).total_seconds()))
            since = now
        last = d.output
        house.advance(d.output, STEP)
        now += timedelta(seconds=STEP)
    on_min = cfg.hp_min_on_s if drive(control).long_runs else cfg.min_on_s
    off_min = cfg.hp_min_off_s if drive(control).long_runs else cfg.min_off_s
    for on, secs in runs[1:]:  # the first run may start mid-state
        assert secs >= (on_min if on else off_min) - STEP, (on, secs, runs[:12])
    assert house.indoor > 17.0, house.indoor
    assert house.indoor <= target + 1.5, (house.indoor, target)
