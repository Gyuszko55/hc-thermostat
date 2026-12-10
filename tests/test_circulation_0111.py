"""0.111.0: the boiler's circulation from its flow and return pipe temperatures (core/circulation.py) – warnings only.

The curves are an on/off gas boiler's measured burns (12-03..10, the flow / return every minute from the flame):
a short heating burn, a long one, and a hot-water burn in a heating run (the heating flow stands, the return rises
above it). The faults are drawn on them: a stopped pump (the flow hardly moves), closed valves (the flow runs away,
the return does not follow) and a flow too hot.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"))

from core.boiler_health import STATES, BoilerHealth  # noqa: E402
from core.circulation import CirculationWatch  # noqa: E402
from core.model import HcConfig  # noqa: E402

T0 = datetime(2026, 12, 5, 6, 0, tzinfo=timezone.utc)
CFG = HcConfig()

# minute by minute from the flame: (flow, return)
SHORT = [(28.4, 25.2), (30.4, 24.6), (32.3, 24.3), (36.5, 24.4), (40.6, 24.9), (43.0, 25.6), (44.5, 26.3)]
LONG = SHORT + [(47.5, 27.1), (49.0, 28.0), (50.4, 28.9), (51.5, 29.8), (52.5, 31.0), (53.0, 32.0), (53.6, 33.0),
                (54.0, 33.9), (54.3, 34.3), (55.0, 35.0)]
HOT_WATER = [(27.8, 25.1), (27.8, 25.9), (27.8, 27.6), (27.8, 28.8), (27.8, 29.8), (27.7, 30.3), (27.7, 30.5)]
STOPPED_PUMP = [(28.0, 25.0), (28.3, 25.0), (28.6, 24.9), (29.0, 24.9), (29.3, 24.9), (29.6, 24.8), (29.9, 24.8)]
CLOSED_VALVES = [(28.0, 25.0), (36.0, 25.0), (44.0, 25.0), (52.0, 25.1), (58.0, 25.1), (62.0, 25.1), (65.0, 25.2),
                 (67.0, 25.2), (68.0, 25.2), (69.0, 25.3), (70.0, 25.3), (70.5, 25.3), (71.0, 25.4), (71.0, 25.4),
                 (71.5, 25.4), (72.0, 25.5), (72.0, 25.5)]


class Boiler:
    """Drives a watch through relay runs, 30 s steps, a burn's pipe curve interpolated minute by minute."""

    def __init__(self, watch=None, cfg=CFG):
        self.w = watch or CirculationWatch(cfg)
        self.now = T0
        self.states = []

    def step(self, relay, burning, flow, ret, **kw):
        s = self.w.update(self.now, relay, burning, flow, ret, **kw)
        self.states.append(s)
        self.now += timedelta(seconds=30)
        return s

    def run(self, curve, idle_min=25, **kw):
        flow, ret = curve[0]
        for _ in range(2):  # the relay on, the pump first
            self.step(True, False, flow, ret, **kw)
        for i in range(2 * (len(curve) - 1) + 1):
            a, b = curve[i // 2], curve[min(i // 2 + 1, len(curve) - 1)]
            f = (a[0] + b[0]) / 2 if i % 2 else a[0]
            r = (a[1] + b[1]) / 2 if i % 2 else a[1]
            self.step(True, True, f, r, **kw)
        last = curve[-1]
        for _ in range(2 * idle_min):  # the relay off, the pipes cool
            self.step(False, False, last[0] - 5, last[1] - 2, **kw)
        return self.w.state


def test_normal_burns_raise_nothing():
    b = Boiler()
    for curve in (SHORT, LONG, SHORT, LONG, SHORT):
        assert b.run(curve) == "ok"
    assert set(b.states) == {"ok"}
    assert b.w.last["flow_rise"] >= 10 and b.w.last["hot_water"] is False


def test_a_long_burn_is_judged_for_the_return_too():
    b = Boiler()
    b.run(LONG)
    assert b.w.last["return_rise"] >= 7 and b.w.last["delta_t"] < 25


def test_hot_water_burns_are_not_judged():
    b = Boiler()
    for _ in range(4):
        assert b.run(HOT_WATER) == "ok"
    assert b.w.last["hot_water"] is True and b.w._bad_rise == 0


def test_a_hot_water_signal_keeps_a_burn_out_too():
    b = Boiler()
    for _ in range(3):
        assert b.run(STOPPED_PUMP, dhw=True) == "ok"


def test_a_stopped_pump_warns_after_two_burns_and_clears_after_a_good_one():
    b = Boiler()
    assert b.run(STOPPED_PUMP) == "ok"  # one burn is not enough (it may have been hot water)
    assert b.run(STOPPED_PUMP) == "no_circulation"
    assert b.w.last["flow_rise"] < 4
    assert b.run(SHORT) == "ok"


def test_one_bad_burn_between_good_ones_raises_nothing():
    b = Boiler()
    for curve in (SHORT, STOPPED_PUMP, SHORT, STOPPED_PUMP, SHORT):
        assert b.run(curve) == "ok"


def test_closed_valves_are_poor_circulation():
    b = Boiler()
    b.run(CLOSED_VALVES)
    assert b.run(CLOSED_VALVES) == "poor_circulation"
    assert b.w.last["return_rise"] < 3


def test_a_flow_too_hot_warns_at_once_and_ends_below_the_limit():
    b = Boiler()
    b.step(True, True, 70.0, 50.0)
    assert b.step(True, True, 86.0, 60.0) == "flow_too_hot"
    assert b.step(True, True, 82.0, 60.0) == "flow_too_hot"  # hysteresis
    assert b.step(True, True, 79.0, 60.0) == "ok"


def test_a_run_burning_at_the_start_is_not_judged():
    b = Boiler()
    for _ in range(12):  # a restart in the middle of a stopped-pump burn
        b.step(True, True, 30.0, 25.0)
    assert b.w._bad_rise == 0 and b.w.state == "ok"


def test_missing_pipe_reading_is_reported_not_warned():
    b = Boiler()
    for _ in range(61):
        b.step(True, False, None, 25.0)
    assert b.w.state == "no_data" and not b.w.warning


def test_unwatched_without_both_pipes():
    assert CirculationWatch(CFG).update(T0, True, True, 30.0, 25.0, watched=False) == "unwatched"


def test_boiler_health_shows_the_circulation_and_keeps_its_order():
    h = BoilerHealth(CFG, "flame")
    now = T0
    h.update(now, False, 6.0, None, False, pipes=True, flow=28.0, ret=25.0)  # idle first: the next run is seen start
    now += timedelta(seconds=30)
    for curve in (STOPPED_PUMP, STOPPED_PUMP):
        flow, ret = curve[0]
        for i in range(2 * len(curve) + 50):
            on = i < 2 * len(curve)
            f, r = curve[min(i // 2, len(curve) - 1)] if on else (flow, ret)
            h.update(now, on, 120.0 if on else 6.0, None, False, pipes=True, flow=f, ret=r)
            now += timedelta(seconds=30)
    assert h.state == "no_circulation" and h.problem
    assert h.attributes()["circulation"]["burns_without_rise"] == 2
    assert {"flow_too_hot", "no_circulation", "poor_circulation"} <= set(STATES)
    # a heating fault the supervisor saw comes after the circulation (the cause first)
    assert h.update(now, True, 120.0, None, True, pipes=True, flow=29.0, ret=25.0) == "no_circulation"


def test_boiler_health_without_pipes_is_as_before():
    h = BoilerHealth(CFG, "flame")
    assert h.update(T0, True, 120.0, None, False) == "ok"
    assert h.attributes()["circulation"]["state"] == "unwatched"


def test_electric_heat_has_no_circulation_watch():
    h = BoilerHealth(CFG, "electric")
    h.update(T0, True, 2000.0, None, False, pipes=True, flow=30.0, ret=25.0)
    assert h.circulation.state == "unwatched"


def test_a_circulation_warning_is_a_repairs_entry_and_a_notification(monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))
    from types import SimpleNamespace

    from homeassistant.components import persistent_notification as pn
    from hc_thermostat import coordinator as co
    cls = next(v for v in vars(co).values() if isinstance(v, type) and hasattr(v, "_sync_source_repair"))
    issues, notes = [], []
    monkeypatch.setattr(co.ir, "async_create_issue", lambda hass, dom, iid, **kw: issues.append(("create", kw)))
    monkeypatch.setattr(co.ir, "async_delete_issue", lambda hass, dom, iid: issues.append(("delete", iid)))
    monkeypatch.setattr(pn, "async_create", lambda hass, text, title=None, notification_id=None:
                        notes.append(("create", notification_id, title, text)))
    monkeypatch.setattr(pn, "async_dismiss", lambda hass, notification_id: notes.append(("dismiss", notification_id)))
    c = object.__new__(cls)
    c.hass = SimpleNamespace(config=SimpleNamespace(language="hu"))
    c.config_entry = SimpleNamespace(entry_id="e1", title="Kazán")
    watch = CirculationWatch(CFG)
    watch.last = {"flow_rise": 1.9, "hot_water": False}
    c.health = SimpleNamespace(state="no_circulation", circulation=watch)
    t0 = datetime(2026, 12, 10, 6, 0)
    c._sync_source_repair(t0)
    assert not notes  # a warning lasting 5 minutes, as every source problem
    c._sync_source_repair(t0 + timedelta(minutes=5))
    kind, kw = issues[-1]
    assert kind == "create" and kw["severity"] == co.ir.IssueSeverity.ERROR
    assert "nincs hőleadás" in kw["translation_placeholders"]["problem"]
    kind, nid, title, text = notes[-1]
    assert kind == "create" and nid == "hc_circulation_e1" and "keringés" in title
    assert "1.9" in text and "nem kapcsol" in text
    c.health.state = "ok"
    c._sync_source_repair(t0 + timedelta(minutes=30))
    assert notes[-1] == ("dismiss", "hc_circulation_e1") and issues[-1][0] == "delete"
    c.health.state = "no_flame"  # other source problems stay Repairs only
    c._sync_source_repair(t0 + timedelta(minutes=40))
    c._sync_source_repair(t0 + timedelta(minutes=46))
    assert notes[-1] == ("dismiss", "hc_circulation_e1") and issues[-1][0] == "create"
