"""0.90.0: the heat pump's phases, frost loss, SPF and tank balance (core/hp_phases.py) – diagnostics only."""

import importlib
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "custom_components" / "hc_thermostat"))
sys.path.insert(0, str(ROOT / "custom_components"))

from core.hp_phases import PhaseMeter, PhSample, phase_of, season_of, spf, summary  # noqa: E402

T0 = datetime(2026, 12, 1, 10, 0)


def S(minute, **kw):
    base = dict(flow=20.0, t_out=40.0, t_in=35.0, p_el_w=1500.0)
    base.update(kw)
    return PhSample(T0 + timedelta(minutes=minute), **base)


def test_phases():
    assert phase_of(S(0)) == "heating"
    assert phase_of(S(0, busy=True)) == "defrost"
    assert phase_of(S(0, p_el_w=60.0, t_out=30.0, t_in=31.0)) == "circulation"
    assert phase_of(S(0, flow=0.0, p_el_w=15.0)) == "standby"
    assert phase_of(S(0, flow=None, p_el_w=None)) == "unknown"
    assert phase_of(S(0, p_el_w=60.0, compressor_active=True)) == "heating"  # Hz wins over watts
    assert season_of(datetime(2026, 8, 31)) == "2025/26" and season_of(datetime(2026, 9, 1)) == "2026/27"


def test_frost_loss_electricity_and_spf():
    m = PhaseMeter(120.0)
    heat = 0.0
    for i in range(0, 61):  # one hour heating at 1.5 kW electric, 4.5 kW heat
        heat += 4.5 / 60 if i else 0.0
        m.step(S(i, heat_total_kwh=heat))
    for i in range(61, 121):  # one hour frost circulation: 60 W, the water loses 20 l/min × 1 K
        m.step(S(i, p_el_w=60.0, t_out=30.0, t_in=31.0, heat_total_kwh=heat))
    day = m.info()["day"]
    # an interval is booked to the phase at its start: the switch-over minute is still heating
    assert day["phases"]["heating"]["min"] == 61 and day["phases"]["circulation"]["min"] == 59
    assert abs(day["el_kwh"] - (1.5 + 0.06)) < 0.02
    assert abs(day["frost_loss_kwh"] - 20 * 1 * 0.06977) < 0.03  # ≈ 1.4 kWh taken off the tank
    # review: the SPF is the net heat – what frost circulation took off the water is deducted
    assert day["spf"] == round((4.5 - day["frost_loss_kwh"]) / day["el_kwh"], 2) and day["coverage_pct"] == 100
    assert day["spf_gross"] == round(4.5 / day["el_kwh"], 2) and day["spf_gross"] > day["spf"]
    gap = summary(m.periods["day"][1], cop=3.0)
    assert gap["gap_frost_pct"] == 100 and gap["el_share_pct"]["circulation"] == 4


def test_no_spf_without_coverage_and_gaps_add_nothing():
    m = PhaseMeter(120.0)
    m.step(S(0, heat_total_kwh=0.0))
    m.step(S(1, p_el_w=None, heat_total_kwh=0.1))
    m.step(S(2, p_el_w=None, heat_total_kwh=0.2))
    assert m.info()["day"]["spf"] is None  # power missing most of the time
    m.step(S(30, heat_total_kwh=5.0))  # a 28-minute gap: nothing counted
    assert m.info()["day"]["heat_kwh"] == 0.2
    assert spf({"s": 0, "covered_s": 0, "el_kwh": 0}) is None


def test_energy_counter_wins_and_tank_balance():
    m = PhaseMeter(120.0)
    m.step(S(0, heat_total_kwh=0.0, energy_kwh=100.0, stored_kwh=20.0))
    m.step(S(1, heat_total_kwh=0.1, energy_kwh=100.03, stored_kwh=20.05))
    day = m.info()["day"]
    assert abs(day["el_kwh"] - 0.03) < 1e-6  # the counter's growth, not 1.5 kW × 1 min
    assert day["tank"] == {"heat_in_kwh": 0.1, "frost_loss_kwh": 0.0, "stored_change_kwh": 0.05,
                           "to_house_and_losses_kwh": 0.05}


def test_periods_roll_and_survive_a_restart():
    m = PhaseMeter(120.0)
    m.step(PhSample(datetime(2026, 12, 1, 23, 59), 20.0, 40.0, 35.0, 1500.0, heat_total_kwh=0.0))
    m.step(PhSample(datetime(2026, 12, 2, 0, 0), 20.0, 40.0, 35.0, 1500.0, heat_total_kwh=0.07))
    m.step(PhSample(datetime(2026, 12, 2, 0, 1), 20.0, 40.0, 35.0, 1500.0, heat_total_kwh=0.14))
    info = m.info()
    assert info["yesterday"]["key"] == "2026-12-01" and info["day"]["key"] == "2026-12-02"
    assert info["season"]["key"] == "2026/27" and info["month"]["heat_kwh"] == 0.14
    m2 = PhaseMeter(120.0)
    m2.restore(json.loads(json.dumps(m.state())))
    assert m2.info()["season"]["heat_kwh"] == 0.14 and m2.info()["yesterday"]["key"] == "2026-12-01"
    m2.restore({"v": 99})  # another version: ignored
    m3 = PhaseMeter()
    m3.restore({"v": 1, "periods": {"day": ["x", "broken"]}})
    assert m3.periods == {}


def test_wiring_energy_reader_sensors_and_translations():
    hp = importlib.import_module("hc_thermostat.hp_coord_coordinator")
    st = lambda v, u: SimpleNamespace(state=v, attributes={"unit_of_measurement": u})  # noqa: E731
    hass = SimpleNamespace(states=SimpleNamespace(get={"sensor.a": st("1234", "Wh"), "sensor.b": st("12.5", "kWh"),
                                                       "sensor.c": st("unavailable", "kWh")}.get))
    assert hp.read_energy_kwh(hass, "sensor.a") == 1.234 and hp.read_energy_kwh(hass, "sensor.b") == 12.5
    assert hp.read_energy_kwh(hass, "sensor.c") is None and hp.read_energy_kwh(hass, None) is None
    base = ROOT / "custom_components" / "hc_thermostat"
    src = (base / "sensor.py").read_text()
    assert "HcHpPhase(c), HcHpFrostLossToday(c), HcHpSpf(c)" in src
    for lang in ("hu", "en"):
        d = json.loads((base / "translations" / f"{lang}.json").read_text())
        assert {"hp_phase", "hp_frost_loss_today", "hp_spf"} <= set(d["entity"]["sensor"])
        assert "hp_energy_entity" in json.dumps(d["options"])
    assert "_phaseRows" in (base / "www" / "hc-info-panel.js").read_text()
