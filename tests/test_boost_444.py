"""0.44.4: a boost survives a restart, and a new boost counts the burns just before it.

11-12 10:49 a boost started at 21.6 °C (target 22.5, limit 11:14). A door pause and a Home Assistant restart at
11:05 (the 0.44.3 deploy) cut it; the restart forgot the 13 burn minutes, started a fresh boost with a new limit
(11:35), and burned 12.5 more minutes. About 25 minutes of burning instead of ~14: the house peaked at 22.9 °C.
"""

import copy
import json
from datetime import timedelta
from pathlib import Path

from core.model import HcConfig, Reason
from core.supervisor import Supervisor
from sim import House, Run

CFG = HcConfig(target_home=22.5, night_start="00:00", night_end="00:00", season_enabled=False,
               boost_enabled=True, cycle_s=1800, min_on_s=300, min_off_s=300, learning_enabled=False)


def _house(indoor=21.5):
    return House(indoor=indoor, outdoor=8.0, loss_tau_s=72 * 3600.0, full_power_delta=232.0, radiator_tau_s=2400.0)  # slow radiators: the room barely moves in 14 min


def _restart(run, keep_boost=True, down_min=3):
    """Home Assistant restarts: a new supervisor from the saved state, the boiler off meanwhile."""
    state = copy.deepcopy(run.sup.state())
    json.dumps(state["boost"])  # what the store writes
    if not keep_boost:
        state.pop("boost")  # before 0.44.4
    for _ in range(down_min * 2):
        run.house.advance(False)
        run.now += timedelta(seconds=30)
    sup = Supervisor(CFG)
    sup.restore(state)
    run.sup, run.uptime_s = sup, 0.0
    return run


def _flame_min(run):
    """Burn minutes of the boost phase (first 50 minutes)."""
    return sum(30 for d in run.decisions[:100] if d.output) / 60


def _boost_with_restart(keep_boost):
    run = Run(CFG, _house())
    run.run(minutes=14)
    assert run.decisions[0].reason == Reason.BOOST and run.sup.boosting
    _restart(run, keep_boost)
    run.run(hours=2)
    return run


def test_a_restart_does_not_restart_the_boost():
    plain = Run(CFG, _house())
    plain.run(hours=2, minutes=17)
    new = _boost_with_restart(True)
    old = _boost_with_restart(False)
    assert _flame_min(old) > _flame_min(plain) + 5  # the old behaviour: burns again from zero
    assert _flame_min(new) <= _flame_min(plain) + 1.5
    peak = lambda r: max(d.indoor for d in r.decisions)  # noqa: E731
    assert peak(new) < peak(old)
    assert peak(new) <= CFG.target_home + 0.3


def test_the_restored_boost_keeps_its_limit_and_burn_minutes():
    run = Run(CFG, _house())
    run.run(minutes=10)
    until, flame = run.sup._boost_until, run.sup._boost_flame_s
    _restart(run)
    assert run.sup._boost_until == until and run.sup._boost_flame_s == flame


def test_a_boost_saved_long_ago_is_not_resumed():
    run = Run(CFG, _house())
    run.run(minutes=10)
    _restart(run, down_min=40)
    run.uptime_s = 1e9
    run.tick()
    assert run.sup._boost_until is None or run.sup._boost_flame_s == 0.0


def test_a_new_boost_counts_the_burns_just_before_it():
    sup = Supervisor(CFG)
    t = Run(CFG, _house()).now
    sup._flame_log = [[t - timedelta(minutes=20), t - timedelta(minutes=8)]]  # 12 min, ended 8 min ago
    prior = sup._prior_flame_min(t)
    assert 9 < prior < 11  # weight 1 - 8/45
    sup._flame_log = [[t - timedelta(minutes=70), t - timedelta(minutes=50)]]
    assert sup._prior_flame_min(t) == 0.0  # long ago: its after-heat has arrived


def test_a_boost_after_a_restart_without_saved_boost_still_counts_the_burns():
    """No saved boost (e.g. a crash before the save): the burn log still tells a new boost what came before."""
    run = Run(CFG, _house())
    run.run(minutes=14)
    state = copy.deepcopy(run.sup.state())
    state["boost"].update(until=None, armed=True)  # saved before the boost began
    sup = Supervisor(CFG)
    sup.restore(state)
    run.sup, run.uptime_s = sup, 0.0
    run.run(hours=2)
    restarted = [d for d in run.decisions[28:] if d.reason == Reason.BOOST]
    assert restarted and restarted[0].details["prior_min"] > 8


def test_version():
    root = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
    assert json.loads((root / "manifest.json").read_text())["version"] in ("0.44.4", "0.44.5", "0.45.0", "0.46.0", "0.47.0", "0.48.0", "0.48.1", "0.48.2", "0.48.3", "0.49.0", "0.50.0", "0.51.0", "0.51.1", "0.51.2", "0.52.0", "0.52.1", "0.53.0", "0.54.0", "0.55.0", "0.56.0", "0.56.1", "0.57.0", "0.57.1", "0.58.0", "0.59.0", "0.60.0", "0.61.0", "0.62.0", "0.63.0", "0.64.0", "0.64.1", "0.65.0", "0.65.1", "0.65.2", "0.65.3", "0.66.0", "0.67.0", "0.68.0", "0.69.0", "0.70.0", "0.70.1", "0.71.0", "0.71.1", "0.71.2", "0.71.3", "0.71.4", "0.72.0", "0.73.0", "0.74.0", "0.75.0", "0.76.0", "0.77.0", "0.77.1", "0.77.2", "0.77.3", "0.78.0", "0.78.1", "0.78.2", "0.78.3", "0.78.4", "0.79.0", "0.79.1", "0.79.2", "0.79.3", "0.79.4", "0.79.5", "0.79.6", "0.79.7", "0.79.8", "0.79.9", "0.80.0", "0.81.0", "0.81.1", "0.81.2", "0.82.0", "0.82.1", "0.82.2", "0.82.3", "0.82.4", "0.82.5", "0.82.6", "0.82.7", "0.83.0", "0.84.0", "0.85.0", "0.86.0", "0.87.0", "0.87.1", "0.88.0", "0.89.0", "0.89.1", "0.89.2", "0.89.3", "0.90.0", "0.90.1", "0.90.2", "0.91.0", "0.91.1", "0.92.0", "0.92.1", "0.93.0", "0.93.1", "0.94.0", "0.95.0", "0.96.0", "0.97.0", "0.98.0", "0.99.0", "0.100.0", "0.101.0", "0.102.0", "0.103.0", "0.103.1", "0.104.0", "0.105.0", "0.106.0", "0.107.0", "0.108.0", "0.109.0", "0.110.0", "0.110.1", "0.111.0", "0.111.1", "0.112.0", "0.112.1", "0.112.2", "0.112.3", "0.112.4", "0.113.0", "0.113.1", "0.113.2", "0.113.3", "0.113.4", "0.114.0", "0.115.0", "0.116.0", "0.116.1", "0.117.0")
