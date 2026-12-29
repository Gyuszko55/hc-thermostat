"""0.51.0: the energy rating estimate on the 9/2023 ÉKM scale, from the learned house model."""

import json
from pathlib import Path

import pytest

from core.energy_rating import FNREN, carrier, grade, heat_kwh, rating, standard_year


def test_the_scale():
    assert grade(0) == "A+++" and grade(38) == "A++" and grade(68) == "A+" and grade(76) == "A"
    assert grade(76.1) == "B" and grade(98.8) == "B" and grade(122) == "C" and grade(152) == "D"
    assert grade(190) == "E" and grade(236) == "F" and grade(296) == "G" and grade(380) == "H" and grade(381) == "I"


def test_a_gas_boiler_house():
    """A gas-heated house of 55 m² with insulated walls: about 100 W/K, 0.3 kW free heat."""
    days = standard_year()
    r = rating(0.1, 0.3, 55, source="onoff_boiler", efficiency_pct=90, dhw_kwh=817, aux_kwh=150)
    heat = heat_kwh(0.1, 0.3, days)
    assert r["ep"] == pytest.approx(((heat / 0.9 + 817) * 1.1 + 150 * 2.3) / 55, abs=0.1)
    assert r["grade"] in ("C", "D", "E") and r["climate"] == "standard" and r["primary_factor"] == 1.1
    assert r["ep_low"] < r["ep"] < r["ep_high"]
    assert r["percent"] == round(100 * r["ep"] / 76)


def test_a_measured_year_wins_over_the_standard_one():
    cold = [0.0] * 365
    r = rating(0.1, 0.0, 100, source="onoff_boiler", outdoor_days=cold)
    assert r["climate"] == "measured" and r["heat_kwh"] == round(365 * 24 * 0.1 * 20)
    assert rating(0.1, 0.0, 100, source="onoff_boiler", outdoor_days=cold[:100])["climate"] == "standard"


def test_carriers_and_conversions():
    assert carrier("onoff_boiler", None) == "gas" and carrier("pellet_boiler", None) == "biomass"
    assert carrier("district_heating", None) == "district" and carrier("electric_heater", None) == "electricity"
    days = [0.0] * 365
    gas = rating(0.1, 0.0, 100, source="onoff_boiler", efficiency_pct=100, outdoor_days=days)
    direct = rating(0.1, 0.0, 100, source="electric_heater", outdoor_days=days)
    hp = rating(0.1, 0.0, 100, source="heat_pump", cop_high=4.0, cop_low=2.4, outdoor_days=days)
    assert direct["ep"] == pytest.approx(gas["ep"] * FNREN["electricity"] / FNREN["gas"], rel=1e-3)
    assert hp["ep"] == pytest.approx(direct["ep"] / 3.2, rel=1e-3)
    assert rating(0.1, 0.0, 100, source="external_heat", outdoor_days=days) is None  # unknown carrier
    assert rating(0.1, 0.0, 100, source="external_heat", primary_factor=1.38, outdoor_days=days)["primary_factor"] == 1.38


def test_nothing_without_an_area_or_a_loss():
    assert rating(0.1, 0.3, 0, source="onoff_boiler") is None
    assert rating(None, 0.3, 55, source="onoff_boiler") is None


def test_version():
    root = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
    assert json.loads((root / "manifest.json").read_text())["version"] in ("0.51.0", "0.51.1", "0.51.2", "0.52.0", "0.52.1", "0.53.0", "0.54.0", "0.55.0", "0.56.0", "0.56.1", "0.57.0", "0.57.1", "0.58.0", "0.59.0", "0.60.0", "0.61.0", "0.62.0", "0.63.0", "0.64.0", "0.64.1", "0.65.0", "0.65.1", "0.65.2", "0.65.3", "0.66.0", "0.67.0", "0.68.0", "0.69.0", "0.70.0", "0.70.1", "0.71.0", "0.71.1", "0.71.2", "0.71.3", "0.71.4", "0.72.0", "0.73.0", "0.74.0", "0.75.0", "0.76.0", "0.77.0", "0.77.1", "0.77.2", "0.77.3", "0.78.0", "0.78.1", "0.78.2", "0.78.3", "0.78.4", "0.79.0", "0.79.1", "0.79.2", "0.79.3", "0.79.4", "0.79.5", "0.79.6", "0.79.7", "0.79.8", "0.79.9", "0.80.0", "0.81.0", "0.81.1", "0.81.2", "0.82.0", "0.82.1", "0.82.2", "0.82.3", "0.82.4", "0.82.5", "0.82.6", "0.82.7", "0.83.0", "0.84.0", "0.85.0", "0.86.0", "0.87.0", "0.87.1", "0.88.0", "0.89.0", "0.89.1", "0.89.2", "0.89.3", "0.90.0", "0.90.1", "0.90.2", "0.91.0", "0.91.1", "0.92.0", "0.92.1", "0.93.0", "0.93.1", "0.94.0", "0.95.0", "0.96.0", "0.97.0", "0.98.0", "0.99.0", "0.100.0", "0.101.0", "0.102.0", "0.103.0", "0.103.1", "0.104.0", "0.105.0", "0.106.0", "0.107.0", "0.108.0", "0.109.0", "0.110.0", "0.110.1", "0.111.0", "0.111.1", "0.112.0", "0.112.1", "0.112.2", "0.112.3", "0.112.4", "0.113.0", "0.113.1", "0.113.2", "0.113.3", "0.113.4", "0.114.0", "0.115.0", "0.116.0", "0.116.1", "0.117.0")
    tr = json.loads((root / "translations" / "hu.json").read_text())
    assert tr["entity"]["sensor"]["energy_rating"]["name"] == "Energetikai besorolás (becslés)"
    assert "house_area_m2" in tr["options"]["step"]["settings"]["sections"]["house"]["data"]
