"""0.112.3: a restart in the middle of a mixing circuit's run (12-11 night, PSz radiator circuit) gave a false
"the pump runs but the flow does not move": the flow had settled at the PLC's own curve (32 °C) hours before, and the
given-out target (39.5 °C) was more than 2 °C away. A run the watch joins already going is not judged."""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

from core.circuit_watch import CircuitWatch  # noqa: E402

T0 = datetime(2026, 12, 11, 2, 51, tzinfo=timezone.utc)


def at(m):
    return T0 + timedelta(minutes=m)


def _w():
    return CircuitWatch(600.0, 900.0, 1.0)


def test_the_night_case_is_not_a_problem():
    w = _w()  # a fresh watch: HA has just started, the pump has run since 23:40
    for m in range(0, 120):
        st = w.step(at(m), True, True, 32.0 + m * 0.001, 39.5, True, True)
        assert st == "ok"
    assert w.info(at(120))["joined_running"] is True and w.info(at(120))["problem"] is False


def test_the_next_start_is_judged_again():
    w = _w()
    w.step(at(0), True, True, 32.0, 39.5, True, True)
    assert w.step(at(30), False, False, 32.0, 39.5, True, True) == "idle"  # the run ends
    assert w.step(at(60), True, False, 25.0, 39.5, True, True) == "wait_pump"
    assert w.step(at(65), True, True, 25.0, 39.5, True, True) == "wait_flow"
    assert w.step(at(80), True, True, 25.4, 39.5, True, True) == "no_flow"  # a real stuck mixer is still found
    assert w.info(at(80))["joined_running"] is False


def test_a_pump_stop_inside_the_joined_demand_ends_the_free_pass():
    w = _w()
    w.step(at(0), True, True, 32.0, 39.5, True, True)
    assert w.step(at(5), True, False, 32.0, 39.5, True, True) == "wait_pump"
    assert w.step(at(6), True, True, 32.0, 39.5, True, True) == "wait_flow"
    assert w.step(at(21), True, True, 32.2, 39.5, True, True) == "no_flow"


def test_demand_and_pump_together_after_the_pump_was_seen_standing_are_judged():
    w = _w()  # a pump wired to the relay starts in the same step as the demand
    w.step(at(0), False, False, 25.0, 39.5, True, True)
    assert w.step(at(1), True, True, 25.0, 39.5, True, True) == "wait_flow"
    assert w.step(at(16), True, True, 25.3, 39.5, True, True) == "no_flow"


def test_without_a_pump_entity_nothing_is_skipped():
    w = _w()
    w.step(at(0), True, None, 25.0, 39.5, False, True)
    assert w.step(at(15), True, None, 25.3, 39.5, False, True) == "no_flow"
