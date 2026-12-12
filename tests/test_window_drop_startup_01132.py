"""0.113.3: the first value a detector sees (maybe from before a restart) is no anchor for an open window.

After a two-hour power cut the house had cooled from 22.5 to 20.7 °C. At the start Home Assistant showed the room
thermometer's last value from before the cut (22.5); its first new report, three minutes later, was 20.7 – read as
a fall of 21.6 °C/h, and the boiler paused for a window nobody had opened. Zigbee thermometers that report only on a
change kept their old value even longer – 26 to 50 minutes – and paused it again after a reload.
"""

from datetime import datetime, timedelta, timezone

from core.model import HcConfig, Inputs, Reading, Reason
from core.supervisor import Supervisor
from core.window_drop import DropDetector

T0 = datetime(2026, 12, 12, 14, 57, tzinfo=timezone.utc)
CFG = HcConfig(target_home=22.5, night_start="00:00", night_end="00:00", season_enabled=False)


def _run(det, points):
    """points: (minutes, value); the sensor reports only these, the supervisor asks every 30 s."""
    values, current, out = dict(points), None, []
    for half in range(int(max(values) * 2) + 1):
        minute = half / 2
        if minute in values:
            current = values[minute]
        out.append((minute, det.update(T0 + timedelta(minutes=minute), current)))
    return out


def test_stale_value_at_start_then_real_report_is_no_window():
    det = DropDetector(CFG)
    results = _run(det, [(0, 22.5), (3, 20.7), (18, 20.6), (30, 20.6)])
    assert not any(is_open for _, is_open in results)


def test_a_window_opened_after_the_first_new_report_is_still_seen():
    det = DropDetector(CFG)
    results = _run(det, [(0, 22.5), (3, 20.7), (20, 20.7), (26, 20.4), (32, 20.0)])
    assert next(m for m, is_open in results if is_open) == 32  # 20.4 → 20.0 in 6 min


def test_an_old_value_kept_for_most_of_an_hour_is_no_window():
    det = DropDetector(CFG)  # a Zigbee TH01 after a reload: 23.18 from before the cut, first new report at 24 min
    results = _run(det, [(0, 23.18), (24, 22.32), (28, 22.54), (50, 22.6)])
    assert not any(is_open for _, is_open in results)


def test_a_sensor_unavailable_first_then_its_old_value_is_no_window():
    det = DropDetector(CFG)
    results = _run(det, [(0, None), (1, 22.46), (27, 20.52), (55, 20.73)])
    assert not any(is_open for _, is_open in results)


def test_an_airing_is_seen_as_before_once_the_sensor_reported():
    det = DropDetector(CFG)
    results = _run(det, [(0, 22.0), (20, 22.0), (26, 21.8), (32, 21.5)])
    assert next(m for m, is_open in results if is_open) == 32


def test_supervisor_after_a_power_cut_heats_instead_of_pausing():
    sup = Supervisor(CFG)
    entity = "sensor.room"
    for half in range(0, 21):
        minute = half / 2
        value = 22.5 if minute < 3 else 20.7
        decision = sup.step(Inputs(now=T0 + timedelta(minutes=minute), indoor=Reading(value), outdoor=Reading(2.8),
                                   drop_temps=((entity, Reading(value)),)))
        assert decision.reason != Reason.WINDOW
