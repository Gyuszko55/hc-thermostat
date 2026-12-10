"""0.111.1 (an external review: 172 catch-alls – which of them hide a real fault on the decision path?).

The switching path reports its failures (failsafe, fault sensor, Repairs). Four places did not: rooms that could not
be read dropped the room windows that stop the boiler, the room sensors' problems and the room measurements without a
word, and a failing household presence became "home" in silence. They now go on the same way, but say so – once per
failure streak in the log, and on the fault sensor until it works again.
"""

from __future__ import annotations

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

from hc_thermostat import coordinator as co  # noqa: E402

NOW = datetime(2026, 12, 10, 18, 0, tzinfo=timezone.utc)
KEY = f"{co.SIDE_KEY}:rooms_config"


def _cls():
    return next(v for v in vars(co).values() if isinstance(v, type) and hasattr(v, "_window_ids"))


def _coord(rooms_fail: bool, hass=True):
    c = object.__new__(_cls())
    c.hass = SimpleNamespace() if hass else None
    c.config_entry = SimpleNamespace(entry_id="e1", title="Kazán")
    c.conf = {"window_entities": ["binary_sensor.own_window"]}
    c.sensor_problems = {}

    def specs():
        if rooms_fail:
            raise ValueError("a broken room")
        return [], None
    c.room_specs = specs
    return c


def test_rooms_that_cannot_be_read_are_a_fault_not_a_silent_skip(caplog):
    c = _coord(rooms_fail=True)
    with caplog.at_level(logging.ERROR):
        assert c._window_ids() == ["binary_sensor.own_window"]  # the instance's own contacts still count
        c._window_ids()
    assert c.sensor_problems[KEY] == "internal_error"
    assert sum("rooms_config failed" in r.getMessage() for r in caplog.records) == 1  # once per streak
    c.room_specs = lambda: ([], None)
    c._window_ids()
    assert KEY not in c.sensor_problems  # gone when the rooms read again


def test_without_home_assistant_there_are_simply_no_rooms():
    c = _coord(rooms_fail=True, hass=False)
    assert c._window_ids() == ["binary_sensor.own_window"] and c.sensor_problems == {}


def test_a_failing_household_presence_is_home_and_reported(caplog):
    c = _coord(rooms_fail=False)

    def broken(now):
        raise RuntimeError("no preset")
    c.supervisor = SimpleNamespace(active_preset=broken)
    with caplog.at_level(logging.ERROR):
        assert c._household(NOW) == "home"
    assert c.sensor_problems[f"{co.SIDE_KEY}:household"] == "internal_error"
    c.supervisor = SimpleNamespace(active_preset=lambda now: "away")
    assert c._household(NOW) == "away" and f"{co.SIDE_KEY}:household" not in c.sensor_problems


def test_no_bare_silent_catch_on_the_rooms_any_more():
    src = (Path(co.__file__)).read_text()
    assert "except Exception:  # noqa: BLE001 – no rooms" not in src
    assert "except Exception:  # no rooms (central, tests without a hass)" not in src
