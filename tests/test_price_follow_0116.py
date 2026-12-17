"""0.116: price-following preheat – the shift from the curve, the surplus, and the supervisor's floor."""

from datetime import datetime, timedelta

import pytest

from custom_components.hc_thermostat.core.price_follow import curve_points, price_shift

T0 = datetime(2026, 12, 17, 20, 0)


def curve(prices, start=T0):
    return [(start + timedelta(minutes=15 * i), p) for i, p in enumerate(prices)]


# A2-like: 8 h valley (31) then 16 h peak (41)
A2 = curve(([31] * 32 + [41] * 64) * 2)


def test_flat_price_changes_nothing():
    assert price_shift(curve([36.4] * 96), T0) == (0.0, "flat")


def test_cheap_with_dear_ahead_preheats():
    # 05:00, valley ends at 04:00+... use a start 3 h before the peak
    now = T0 + timedelta(hours=6)
    assert price_shift(A2, now, up=0.7, hold_h=3) == (0.7, "cheap")


def test_cheap_without_dear_within_hold_is_normal():
    assert price_shift(A2, T0, hold_h=3) == (0.0, "normal")


def test_dear_lowers():
    assert price_shift(A2, T0 + timedelta(hours=9), down=0.4) == (-0.4, "dear")


def test_surplus_counts_as_cheap():
    assert price_shift(curve([36.4] * 96), T0, surplus_kw=2.0, surplus_price=5.0, buy_price=36.4) == (0.5, "surplus")
    # earns as much as it costs (net metering): no reason to heat with it
    assert price_shift(curve([36.4] * 96), T0, surplus_kw=2.0, surplus_price=36.4, buy_price=36.4)[1] == "flat"
    assert price_shift(curve([36.4] * 96), T0, surplus_kw=0.2, surplus_price=5.0, buy_price=36.4)[1] == "flat"


def test_no_curve_and_parsing():
    assert price_shift([], T0) == (0.0, "no_curve")
    pts = curve_points([{"t": "2026-12-17T20:00:00", "ar": 31}, {"t": "x"}, {"ar": 3}, {"t": "2026-12-17T20:15:00", "ar": None}],
                       datetime.fromisoformat)
    assert pts == [(T0, 31.0)]


def test_current_quarter_is_the_one_now_is_in():
    assert price_shift(A2, T0 + timedelta(hours=8, minutes=7), down=0.5) == (-0.5, "dear")


# --- the supervisor: the shift moves the regulated target, never below eco, and says why ---------------------------
import importlib  # noqa: E402
import sys  # noqa: E402
from datetime import timezone  # noqa: E402
from pathlib import Path  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))
model = importlib.import_module("hc_thermostat.core.model")
sup_mod = importlib.import_module("hc_thermostat.core.supervisor")
U0 = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def _run(shift, why, indoor=20.8, **cfg_kw):
    cfg = model.HcConfig(season_enabled=False, target_home=21.0, target_eco=18.0, **cfg_kw)
    sup = sup_mod.Supervisor(cfg)
    d = None
    for m in range(3):
        d = sup.step(model.Inputs(now=U0 + timedelta(minutes=m), indoor=model.Reading(indoor),
                                  outdoor=model.Reading(5.0), uptime_s=10_000, price_shift=shift, price_why=why))
    return d


def test_supervisor_preheats_and_reports():
    d = _run(0.5, "cheap")
    assert d.details["price_follow"] == {"why": "cheap", "shift": 0.5}


def test_supervisor_never_below_eco():
    d = _run(-5.0, "dear")
    assert d.details["price_follow"] == {"why": "dear", "shift": -3.0}  # 21 → 18, the eco target


def test_supervisor_flat_reports_without_shift():
    d = _run(0.0, "flat")
    assert d.details["price_follow"] == {"why": "flat", "shift": 0.0}


def test_supervisor_untouched_without_price_follow():
    assert "price_follow" not in _run(0.0, None).details


def test_why_text():
    msgs = importlib.import_module("hc_thermostat.core.messages")
    d = _run(0.5, "cheap")
    text = msgs.explain(d, "hu")
    assert "Előfűt" in text and "0,5 °C" in text
