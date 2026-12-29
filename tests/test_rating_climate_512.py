"""0.51.2: the energy rating's year – its own outdoor sensor, and missing days filled from the standard climate."""

import json
from datetime import date, timedelta
from pathlib import Path

from core.energy_rating import STANDARD_MONTHS, rating, standard_year, year_of

TODAY = date(2026, 11, 15)


def test_year_of_fills_the_missing_days_from_the_standard_climate():
    rows = [(TODAY - timedelta(days=b), 5.0) for b in range(1, 158)]  # the last 157 days measured
    days, measured = year_of(rows, TODAY)
    assert len(days) == 365 and measured == 157
    assert days[-1] == 5.0 and days[-157] == 5.0
    first = TODAY - timedelta(days=365)
    assert days[0] == STANDARD_MONTHS[first.month - 1]  # not measured: the month's standard mean


def test_year_of_ignores_empty_means_and_old_days():
    rows = [(TODAY - timedelta(days=400), 99.0), (TODAY - timedelta(days=1), None), (TODAY, 7.0)]
    days, measured = year_of(rows, TODAY)
    assert measured == 0 and 99.0 not in days and 7.0 not in days  # today is not a whole day yet


def test_climate_label_by_measured_days():
    kw = dict(source="onoff_boiler", efficiency_pct=90)
    std = standard_year()
    assert rating(0.1, 0.3, 55, outdoor_days=std, measured_days=0, **kw)["climate"] == "standard"
    mixed = rating(0.1, 0.3, 55, outdoor_days=std, measured_days=157, **kw)
    assert mixed["climate"] == "mixed" and mixed["measured_days"] == 157
    assert rating(0.1, 0.3, 55, outdoor_days=std, measured_days=330, **kw)["climate"] == "measured"
    # the same days give the same figure whatever the label
    assert mixed["ep"] == rating(0.1, 0.3, 55, **kw)["ep"]


def test_a_mild_measured_part_lowers_the_figure():
    kw = dict(source="onoff_boiler", efficiency_pct=90)
    days, measured = year_of([(TODAY - timedelta(days=b), 15.0) for b in range(1, 158)], TODAY)
    assert rating(0.1, 0.3, 55, outdoor_days=days, measured_days=measured, **kw)["ep"] < rating(0.1, 0.3, 55, **kw)["ep"]


def test_the_setting_is_offered_and_translated():
    root = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
    assert json.loads((root / "manifest.json").read_text())["version"] in ("0.51.2", "0.52.0", "0.52.1", "0.53.0", "0.54.0", "0.55.0", "0.56.0", "0.56.1", "0.57.0", "0.57.1", "0.58.0", "0.59.0", "0.60.0", "0.61.0", "0.62.0", "0.63.0", "0.64.0", "0.64.1", "0.65.0", "0.65.1", "0.65.2", "0.65.3", "0.66.0", "0.67.0", "0.68.0", "0.69.0", "0.70.0", "0.70.1", "0.71.0", "0.71.1", "0.71.2", "0.71.3", "0.71.4", "0.72.0", "0.73.0", "0.74.0", "0.75.0", "0.76.0", "0.77.0", "0.77.1", "0.77.2", "0.77.3", "0.78.0", "0.78.1", "0.78.2", "0.78.3", "0.78.4", "0.79.0", "0.79.1", "0.79.2", "0.79.3", "0.79.4", "0.79.5", "0.79.6", "0.79.7", "0.79.8", "0.79.9", "0.80.0", "0.81.0", "0.81.1", "0.81.2", "0.82.0", "0.82.1", "0.82.2", "0.82.3", "0.82.4", "0.82.5", "0.82.6", "0.82.7", "0.83.0", "0.84.0", "0.85.0", "0.86.0", "0.87.0", "0.87.1", "0.88.0", "0.89.0", "0.89.1", "0.89.2", "0.89.3", "0.90.0", "0.90.1", "0.90.2", "0.91.0", "0.91.1", "0.92.0", "0.92.1", "0.93.0", "0.93.1", "0.94.0", "0.95.0", "0.96.0", "0.97.0", "0.98.0", "0.99.0", "0.100.0", "0.101.0", "0.102.0", "0.103.0", "0.103.1", "0.104.0", "0.105.0", "0.106.0", "0.107.0", "0.108.0", "0.109.0", "0.110.0", "0.110.1", "0.111.0", "0.111.1", "0.112.0", "0.112.1", "0.112.2", "0.112.3", "0.112.4", "0.113.0", "0.113.1", "0.113.2", "0.113.3", "0.113.4", "0.114.0", "0.115.0", "0.116.0", "0.116.1", "0.117.0")
    assert "CONF_RATING_OUTDOOR" in (root / "config_flow.py").read_text()
    assert "rating_outdoor_entity" in (root / "const.py").read_text()
    for lang in ("hu", "en"):
        assert "rating_outdoor_entity" in (root / "translations" / f"{lang}.json").read_text()
