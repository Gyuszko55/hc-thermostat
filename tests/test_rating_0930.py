"""0.93.0: the energy rating also gives the envelope alone and the design heat load."""

import importlib
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
sys.path.insert(0, str(PKG.parent))
er = importlib.import_module("hc_thermostat.core.energy_rating")


def test_envelope_and_design_load():
    r = er.rating(0.100, 0.3, 55.0, source="modulating_boiler", fuel="natural_gas", efficiency_pct=90)
    # the envelope: the useful heat per m² – lower than the full rating (system losses, hot water, primary factor)
    assert r["envelope_kwh_m2"] == pytest.approx(r["heat_kwh"] / 55.0, abs=0.1)
    assert r["envelope_kwh_m2"] < r["ep"] and r["envelope_grade"] == er.grade(r["envelope_kwh_m2"])
    assert r["envelope_low"] < r["envelope_kwh_m2"] < r["envelope_high"]
    assert 0 < r["system_share_pct"] < 100
    # the design heat load: H × (20 − (−15)) = 0.1 kW/K × 35 K
    assert r["design_kw"] == pytest.approx(3.5) and r["design_outdoor"] == -15.0
    assert r["design_kw_low"] == pytest.approx(3.5 * 0.85, abs=0.01) and r["design_kw_high"] == pytest.approx(3.5 * 1.15, abs=0.01)


def test_the_info_panel_shows_both():
    js = (PKG / "www" / "hc-info-panel.js").read_text()
    assert "Épületburok önmagában" in js and "Méretezési hőveszteség" in js
