"""0.115: what the heating used and cost – meter, power reading or run time × rated output; the price of the moment."""

import importlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))
from core import measures as ms  # noqa: E402
from core.heat_energy import HeatEnergy  # noqa: E402

T0 = datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc)
M = lambda m: T0 + timedelta(minutes=m)


def test_run_time_estimate_gas():
    he = HeatEnergy()
    he.run(M(0), True, 24.0, 8.55, 100.0, False)  # first look: nothing yet
    he.run(M(10), True, 24.0, 8.55, 100.0, False)  # 10 min × 24 kW = 4 kWh → 0,468 m³ → 46,8
    he.run(M(20), False, 24.0, 8.55, 100.0, False)  # 10 more minutes counted, then off
    he.run(M(30), False, 24.0, 8.55, 100.0, False)  # off: nothing
    s = he.summary(M(30))
    assert s["heat_total_kwh"] == 8.0 and s["fuel_total"] == pytest.approx(8 / 8.55, abs=1e-3)
    assert s["cost_today"] == pytest.approx(800 / 8.55, abs=0.01) and s["how"] == "estimated"


def test_a_restart_gap_is_not_counted_and_electric_is_one_to_one():
    he = HeatEnergy()
    he.run(M(0), True, 2.0, 0.0, 50.0, True)
    he.run(M(60), True, 2.0, 0.0, 50.0, True)  # 60 min gap: not counted
    he.run(M(66), True, 2.0, 0.0, 50.0, True)  # 6 min × 2 kW = 0,2 kWh
    assert he.summary(M(66))["fuel_total"] == pytest.approx(0.2, abs=1e-3)
    assert he.summary(M(66))["heat_total_kwh"] == pytest.approx(0.2, abs=0.01)


def test_meter_with_changing_price_and_reset():
    he = HeatEnergy()
    he.meter(M(0), 100.0, 9.0, 100.0)
    he.meter(M(10), 101.0, 9.0, 100.0)  # 1 m³ at 100
    he.meter(M(20), 102.0, 9.0, 760.0)  # allowance used up: 1 m³ at 760
    he.meter(M(30), 3.0, 9.0, 760.0)  # meter replaced: not use
    he.meter(M(40), 3.5, 9.0, 760.0)
    s = he.summary(M(40))
    assert s["fuel_total"] == 2.5 and s["heat_total_kwh"] == 22.5 and s["cost_total"] == 100 + 760 + 380
    assert s["how"] == "measured"


def test_power_reading_and_days_and_month():
    he = HeatEnergy()
    he.power(M(0), 1.2, 3.0, 40.0)
    he.power(M(10), 1.2, 3.0, 40.0)  # 0,2 kWh el. → 0,6 kWh heat, 8
    assert he.summary(M(10))["heat_today_kwh"] == 0.6 and he.summary(M(10))["cost_today"] == 8.0
    nxt = M(10) + timedelta(days=1)
    he.power(nxt, 1.2, 3.0, 40.0)  # a day later – the gap is not counted
    s = he.summary(nxt)
    assert s["cost_today"] == 0 and s["cost_month"] == 8.0 and s["fuel_total"] == pytest.approx(0.2)


def test_state_round_trip_and_damage():
    he = HeatEnergy()
    he.meter(M(0), 10.0, 9.0, 100.0)
    he.meter(M(10), 11.0, 9.0, 100.0)
    back = HeatEnergy()
    back.restore(he.state())
    assert back.summary(M(10)) == {**he.summary(M(10)), "how": None}
    bad = HeatEnergy()
    bad.restore({"fuel": float("nan"), "cost": -5, "days": {"x": "y"}, "last_meter": "?"})
    assert bad.fuel == 0 and bad.cost == 0 and bad.days == {} and bad.last_meter is None


def _st(entity_id, state, **attrs):
    return SimpleNamespace(entity_id=entity_id, state=str(state), attributes=attrs, last_reported=T0, last_updated=T0)


def _coordinator(states, conf, actual=True):
    coord_mod = importlib.import_module("hc_thermostat.coordinator")
    model = importlib.import_module("hc_thermostat.core.model")
    c = object.__new__(coord_mod.HcCoordinator)
    c.hass = SimpleNamespace(states=SimpleNamespace(get=lambda e: states.get(e)),
                             config=SimpleNamespace(units=SimpleNamespace(temperature_unit="°C"), language="hu"))
    c.conf, c.cfg, c.mode, c.actual = conf, model.HcConfig.from_mapping(conf), "active", actual
    c.runs, c.energy_days, c._humid, c._radiators = ms.RunCounter(), ms.EnergyDays(), {}, {}
    c.heat_energy = HeatEnergy()
    c.measures, c.measure_problems, c.room_states = {}, [], {}
    c._room_groups, c._trv_groups, c._specs = None, None, None
    d = model.Decision(T0, model.Reason.REGULATING, 21.0, 20.0, 5.0, demand=0.5, output=True)
    return c, d


def test_the_coordinator_counts_a_gas_boiler_by_run_time_with_the_price_sensor():
    pytest.importorskip("homeassistant")
    states = {"switch.boiler": _st("switch.boiler", "on"),
              "sensor.price": _st("sensor.price", "99.16", unit_of_measurement="Ft/m³")}
    conf = {"heat_source": "onoff_boiler", "control": "pid", "actuator_entity": "switch.boiler",
            "boiler_power_kw": 24.0, "energy_factor": 8.55, "boiler_price_entity": "sensor.price"}
    c, d = _coordinator(states, conf)
    assert c.heat_energy_way() == "estimated" and c.heat_energy_unit() == "m³"
    c._update_measures(d, M(0))
    c._update_measures(d, M(5))
    he = c.measures["heat_energy"]
    assert he["heat_total_kwh"] == 2.0 and he["cost_today"] == pytest.approx(2 / 8.55 * 99.16, abs=0.01)


def test_which_way_and_unit():
    pytest.importorskip("homeassistant")
    states = {"sensor.gas": _st("sensor.gas", "1234.5", unit_of_measurement="m³"),
              "sensor.w": _st("sensor.w", "800", unit_of_measurement="W")}
    c, _ = _coordinator(states, {"heat_source": "onoff_boiler", "heat_energy_entity": "sensor.gas"})
    assert c.heat_energy_way() == "meter" and c.heat_energy_unit() == "m³"
    c, _ = _coordinator(states, {"heat_source": "air_conditioner", "boiler_power_entity": "sensor.w"})
    assert c.heat_energy_way() == "power" and c.heat_energy_unit() == "kWh"
    c, _ = _coordinator(states, {"heat_source": "air_conditioner"})
    assert c.heat_energy_way() is None  # a COP without a reading is not guessed
    c, _ = _coordinator(states, {"heat_source": "onoff_boiler", "control": "pid"})
    assert c.heat_energy_way() is None  # no rated output given
    c, _ = _coordinator(states, {"heat_source": "onoff_boiler", "role": "buffer", "heat_energy_entity": "sensor.gas"})
    assert c.heat_energy_way() is None


def test_power_reading_in_watts_counts_through_the_coordinator():
    pytest.importorskip("homeassistant")
    states = {"sensor.w": _st("sensor.w", "1200", unit_of_measurement="W")}
    conf = {"heat_source": "air_conditioner", "boiler_power_entity": "sensor.w", "energy_factor": 3.0,
            "boiler_price": 40.0}
    c, d = _coordinator(states, conf)
    c._update_measures(d, M(0))
    c._update_measures(d, M(10))
    assert c.measures["heat_energy"]["fuel_total"] == 0.2 and c.measures["heat_energy"]["cost_total"] == 8.0


def test_texts():
    import json
    for lang in ("hu", "en"):
        s = json.loads((ROOT / "translations" / f"{lang}.json").read_text())["entity"]["sensor"]
        assert {"heat_fuel", "heat_energy", "heat_cost_today"} <= set(s)


def test_the_advice_once_the_allowance_is_used_up():
    pytest.importorskip("homeassistant")
    model = importlib.import_module("hc_thermostat.core.model")
    states = {"sensor.gas": _st("sensor.gas", "99.16", keretes=True, piaci_ar=761.47, keret_felett=False,
                                varhato_keretatlepes="2027-03-02"),
              "sensor.el": _st("sensor.el", "36.39")}
    conf = {"heat_source": "onoff_boiler", "boiler_price_entity": "sensor.gas", "other_price_entity": "sensor.el",
            "energy_factor": 8.55}
    c, _ = _coordinator(states, conf)
    c.zone = {}
    c.data = model.Decision(T0, model.Reason.REGULATING, 21.0, 20.0, 5.0, demand=0.5, output=True)
    x = c.cost_ahead()
    assert x["allowance_ends"] == "2027-03-02" and x["allowance_used_up"] is False
    assert x["boiler_cost_after_allowance"] == pytest.approx(761.47 / 8.55, abs=0.01)
    assert x["advice_after_allowance"] in ("other", "other_zone_only")  # 89 Ft/kWh gas vs ~11 Ft/kWh heat by AC
    states["sensor.gas"] = _st("sensor.gas", "99.16")  # no Rezsikövető attributes: nothing
    assert c.cost_ahead() == {}
