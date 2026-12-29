"""0.44.3: coasting after a burn (11-12 morning, Cirkó HC).

7:47–7:59 a 12-min burn at 22.0 °C (target 22.5); the room kept rising to 22.4 by 8:17, when the next 30-min cycle
started a 7-min burn at 22 % demand – the room peaked at 22.8. With coasting the second burn waits while the room
is just under the target and still rising, and the integral does not grow meanwhile.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.messages import explain
from core.model import HcConfig, Inputs, Presence, Reading
from core.supervisor import Supervisor

LOCAL = timezone(timedelta(hours=1))
T0 = datetime(2026, 11, 12, 7, 59, tzinfo=LOCAL)  # the first burn ended
CFG = HcConfig(control="pid", pid_kp=0.5, pid_ki_per_hour=0.2, target_home=22.5, night_start="00:00",
               night_end="00:00", cycle_s=1800, min_on_s=300, min_off_s=300, season_enabled=False,
               boost_enabled=False, learning_enabled=False, coast_window_s=2700.0)  # 0.47.0: opt-in


def _sup(integral=0.0):
    sup = Supervisor(CFG)
    sup.regulator.integral = integral
    sup.pwm.output, sup.pwm.last_change, sup.pwm.cycle_start = False, T0, T0 - timedelta(minutes=12)
    return sup


def _run(sup, readings, start=T0):
    """readings: (minutes after T0, room °C) – the sensor keeps its last value in between, one step per 30 s."""
    out, d = [], None
    for k in range(int(readings[-1][0] * 2) + 1):
        m = k / 2
        room = [v for t, v in readings if t <= m][-1]
        d = sup.step(Inputs(now=start + timedelta(minutes=m), indoor=Reading(room), outdoor=Reading(5.8),
                            presence=Presence.HOME))
        out.append((m, d))
    return out


MORNING = [(0, 22.0), (3, 22.1), (7, 22.2), (12, 22.3), (16, 22.4), (27, 22.5), (32, 22.6)]


def test_the_11_12_second_burn_waits_while_the_room_rises():
    sup = _sup()
    steps = _run(sup, MORNING)
    at_new_cycle = [d for m, d in steps if 18 <= m <= 26]  # 8:17–8:25: the next cycle began, room 22.4 and rising
    assert at_new_cycle and not any(d.output for d in at_new_cycle)
    assert any(d.limited_by == "coast" for d in at_new_cycle)
    assert not any(d.output for m, d in steps if m >= 15)  # nor at the target while still rising (22.5, 22.6)
    assert "Utánfűtés" in explain(next(d for d in at_new_cycle if d.limited_by == "coast"), "hu")


def test_the_integral_does_not_grow_while_coasting():
    sup = _sup()
    seen = []
    for m, d in _run(sup, MORNING):
        if d.limited_by == "coast":
            seen.append(sup.regulator.integral)
    assert len(seen) > 5 and max(seen) - min(seen) < 1e-9


def test_without_coasting_it_burned_again():
    sup = Supervisor(HcConfig(**{**CFG.__dict__, "coast_window_s": 0.0}))
    sup.pwm.output, sup.pwm.last_change, sup.pwm.cycle_start = False, T0, T0 - timedelta(minutes=12)
    steps = _run(sup, MORNING)
    assert any(d.output for m, d in steps if 18 <= m <= 26)


def test_a_flat_room_under_the_target_still_gets_heat():
    sup = _sup()
    steps = _run(sup, [(0, 22.3), (40, 22.3)])
    assert any(d.output for m, d in steps)


def test_a_large_demand_is_not_held_back():
    sup = _sup(integral=0.3)  # ~50 %: a real need
    steps = _run(sup, MORNING)
    assert any(d.output for m, d in steps if m <= 26)


def test_far_under_the_target_is_not_held_back():
    sup = _sup(integral=0.0)
    steps = _run(sup, [(0, 21.6), (5, 21.7), (10, 21.8), (15, 21.9), (30, 21.9)])
    assert not any(d.limited_by == "coast" for m, d in steps)  # 0.6 °C under: outside the band


def test_coasting_ends_after_the_window():
    sup = _sup()
    steps = _run(sup, [(0, 22.0), (10, 22.2), (20, 22.3), (30, 22.4), (40, 22.4), (60, 22.4)])
    assert not any(d.limited_by == "coast" for m, d in steps if m > 45)  # 45 min after the burn: a normal start


def test_version():
    root = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
    assert json.loads((root / "manifest.json").read_text())["version"] in ("0.44.3", "0.44.4", "0.44.5", "0.45.0", "0.46.0", "0.47.0", "0.48.0", "0.48.1", "0.48.2", "0.48.3", "0.49.0", "0.50.0", "0.51.0", "0.51.1", "0.51.2", "0.52.0", "0.52.1", "0.53.0", "0.54.0", "0.55.0", "0.56.0", "0.56.1", "0.57.0", "0.57.1", "0.58.0", "0.59.0", "0.60.0", "0.61.0", "0.62.0", "0.63.0", "0.64.0", "0.64.1", "0.65.0", "0.65.1", "0.65.2", "0.65.3", "0.66.0", "0.67.0", "0.68.0", "0.69.0", "0.70.0", "0.70.1", "0.71.0", "0.71.1", "0.71.2", "0.71.3", "0.71.4", "0.72.0", "0.73.0", "0.74.0", "0.75.0", "0.76.0", "0.77.0", "0.77.1", "0.77.2", "0.77.3", "0.78.0", "0.78.1", "0.78.2", "0.78.3", "0.78.4", "0.79.0", "0.79.1", "0.79.2", "0.79.3", "0.79.4", "0.79.5", "0.79.6", "0.79.7", "0.79.8", "0.79.9", "0.80.0", "0.81.0", "0.81.1", "0.81.2", "0.82.0", "0.82.1", "0.82.2", "0.82.3", "0.82.4", "0.82.5", "0.82.6", "0.82.7", "0.83.0", "0.84.0", "0.85.0", "0.86.0", "0.87.0", "0.87.1", "0.88.0", "0.89.0", "0.89.1", "0.89.2", "0.89.3", "0.90.0", "0.90.1", "0.90.2", "0.91.0", "0.91.1", "0.92.0", "0.92.1", "0.93.0", "0.93.1", "0.94.0", "0.95.0", "0.96.0", "0.97.0", "0.98.0", "0.99.0", "0.100.0", "0.101.0", "0.102.0", "0.103.0", "0.103.1", "0.104.0", "0.105.0", "0.106.0", "0.107.0", "0.108.0", "0.109.0", "0.110.0", "0.110.1", "0.111.0", "0.111.1", "0.112.0", "0.112.1", "0.112.2", "0.112.3", "0.112.4", "0.113.0", "0.113.1", "0.113.2", "0.113.3", "0.113.4", "0.114.0", "0.115.0", "0.116.0", "0.116.1", "0.117.0")
