"""0.92.0: the outside audit's points (HC-001 … HC-099) that were fixed, each held by a test."""

import asyncio
import dataclasses
import importlib
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

PKG = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
sys.path.insert(0, str(PKG.parent))
model = importlib.import_module("hc_thermostat.core.model")
pwm_mod = importlib.import_module("hc_thermostat.core.pwm")
sup_mod = importlib.import_module("hc_thermostat.core.supervisor")
plaus = importlib.import_module("hc_thermostat.core.plausibility")
learning = importlib.import_module("hc_thermostat.core.learning")
heat_need = importlib.import_module("hc_thermostat.core.heat_need")
thermal = importlib.import_module("hc_thermostat.core.thermal")
validate = importlib.import_module("hc_thermostat.validate")
rooms_ha = importlib.import_module("hc_thermostat.rooms_ha")
ow = importlib.import_module("hc_thermostat.output_writer")
inputs_mod = importlib.import_module("hc_thermostat.core.inputs")

T0 = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
Reading, Inputs, Reason = model.Reading, model.Inputs, model.Reason


# --- HC-064 / own finding: a minimum run longer than the cycle --------------------------------------------------
def _duty(cfg, demand, steps=480):
    p, on = pwm_mod.Pwm(cfg), 0
    for i in range(steps):
        o, _ = p.step(T0 + timedelta(seconds=30 * i), demand)
        on += o
    return on / steps


def test_a_minimum_run_longer_than_the_cycle_still_heats_at_full_demand():
    cfg = dataclasses.replace(model.HcConfig(), cycle_s=600, min_on_s=900, min_off_s=0, valve_delay_s=0)
    assert _duty(cfg, 1.0) > 0.9  # before 0.92.0: 0 %


def test_the_forms_refuse_a_minimum_run_longer_than_the_cycle():
    assert validate.cross_errors({"cycle_s": 600, "min_on_s": 900}) == {"min_on_s": "min_on_exceeds_cycle"}
    assert validate.cross_errors({"cycle_s": 1500, "min_on_s": 900, "min_off_s": 900}) == {}  # coarse, but it heats


# --- HC-029 / 030 / 076: the central boiler's form -----------------------------------------------------------
def test_central_flow_limits_and_zone_count():
    assert validate.cross_errors({"central_flow_min": 60, "central_flow_max": 30}) == {"central_flow_max": "flow_order"}
    assert validate.cross_errors({"central_flow_min": 25, "central_flow_max": 75, "central_flow_default": 80}) == \
        {"central_flow_default": "flow_default_range"}
    two = {"zone_entities": ["climate.a", "climate.b"], "central_min_zones": 5}
    assert validate.cross_errors(two) == {"central_min_zones": "min_zones_exceeds"}
    assert validate.cross_errors({**two, "central_min_demand": 0.5}) == {}  # the summed demand still starts it


def test_another_central_boilers_relay_is_found():
    other = SimpleNamespace(entry_id="b", title="Main house", data={"role": "central", "boiler_entity": "switch.boiler"},
                            options={})
    found = validate.taken_central_outputs([other], "a", {"boiler_entity": "switch.boiler"})
    assert found == [("switch.boiler", "Main house")]
    assert validate.taken_central_outputs([other], "b", {"boiler_entity": "switch.boiler"}) == []


# --- HC-066: an open window stops the blind fallback ------------------------------------------------------------
def test_open_window_stops_the_sensor_lost_fallback_but_not_frost_weather():
    cfg = model.HcConfig(sensor_lost_demand=0.35, season_enabled=False)

    def run(outdoor):
        sup = sup_mod.Supervisor(cfg)
        for m in range(int(cfg.window_delay_s // 60) + 3):  # past the window delay
            d = sup.step(Inputs(now=T0 + timedelta(minutes=m), indoor=Reading(None), outdoor=Reading(outdoor),
                                window_open=True, uptime_s=10_000))
        return d
    d = run(10.0)  # above the frost limit (7 °C), below the season end
    assert d.reason == Reason.WINDOW and d.demand == 0.0
    assert run(-5.0).demand > 0  # frost weather: the house is still kept from freezing


# --- HC-071: a gap ends a suspected jump ----------------------------------------------------------------------
def test_a_gap_restarts_the_jump_confirmation():
    p = plaus.Plausibility(3.0, 35.0, jump=4.0, confirm_s=600)
    p.check(T0, Reading(21.0))
    assert p.check(T0 + timedelta(minutes=1), Reading(12.0)).value == 21.0
    p.check(T0 + timedelta(minutes=11), Reading(None))
    assert p.check(T0 + timedelta(minutes=12), Reading(12.0)).value == 21.0  # before 0.92.0: 12 at once


# --- HC-051: one thermometer far from the others ---------------------------------------------------------------
def test_one_far_room_thermometer_is_left_out():
    assert rooms_ha.room_value([20.0, 20.2, 28.0]) == pytest.approx(20.1)
    assert rooms_ha.room_value([20.0, 21.0]) == pytest.approx(20.5)  # two: the plain mean


# --- HC-053 / 052: learning ------------------------------------------------------------------------------------
def test_saturated_time_does_not_raise_the_tpi_strength():
    lr = learning.Learner(model.HcConfig())
    coef = lr.tpi_coef_int
    for i in range(4 * 120):
        lr.regulating(T0 + timedelta(seconds=30 * i), 30, 22.0, 21.5, saturated=True)
    lr.regulating(T0 + timedelta(days=1), 30, 22.0, 22.0)
    assert lr.tpi_coef_int == coef


def test_restored_learning_is_kept_within_its_limits():
    lr = learning.Learner(model.HcConfig())
    lr.restore({"learned": {"tpi_coef_int": 50.0, "tpi_offset": 20.0, "trim": -100.0,
                            "afterheat": {"cold": 99.0, "bad": 1.0}, "minutes_per_degree": {"mild": float("nan")}}})
    l = lr.learned
    assert (l.tpi_coef_int, l.tpi_offset, l.trim) == (1.2, 0.3, -0.3)
    assert l.afterheat == {"cold": 2.0} and l.minutes_per_degree == {"mild": 20.0}


# --- HC-056 / 055: the house model ----------------------------------------------------------------------------
def test_damaged_heat_loss_and_tau_samples_are_left_out():
    hn = heat_need.HeatNeedEstimator() if hasattr(heat_need, "HeatNeedEstimator") else None
    if hn is not None:
        hn.restore({"model": heat_need.MODEL, "samples": [["2026-11-01", 1.0, 24], ["2026-11-02", 2.0],
                                                           ["2026-11-03", float("nan"), 24]]})
        assert list(hn.samples) == [("2026-11-01", 1.0, 24.0)]
        assert hn.ratio_kw_per_k is None or math.isfinite(hn.ratio_kw_per_k)
    tau = thermal.TauEstimator(None)
    tau.restore({"samples": [["2026-11-01", float("nan")], ["2026-11-02", 2.0], ["2026-11-03", 80.0]]})
    assert tau.samples == [("2026-11-03", 80.0)] or list(tau.samples) == [("2026-11-03", 80.0)]


# --- HC-080: a climate cooling is not heating ---------------------------------------------------------------
def test_a_climate_in_cool_mode_reads_as_off():
    st = SimpleNamespace(state="cool", attributes={}, last_changed=T0)
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda e: st))
    w = ow.OutputWriter(hass, "climate.ac", onoff=True)
    assert w.read()[0] == 0.0
    st.state = "heat"
    assert w.read()[0] == 1.0


# --- HC-042 / 081: a failing write is logged once -------------------------------------------------------------
def test_a_failing_write_is_logged_once(caplog):
    st = SimpleNamespace(state="off", attributes={}, last_changed=T0)

    async def boom(*a, **k):
        raise RuntimeError("offline")
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda e: st), services=SimpleNamespace(async_call=boom))
    w = ow.OutputWriter(hass, "switch.pump", onoff=True)
    for i in range(5):
        asyncio.run(w.apply(T0 + timedelta(seconds=30 * i), True, True, 9999))
    assert w.error == "offline"
    assert sum("could not write" in r.message for r in caplog.records) == 1
