"""0.51.1 – lessons from Better Thermostat 2.0 and Smart Thermostat 2026.11:
a renamed entity is followed, "nan" / "inf" is no reading, a lasting problem is a Repairs entry (with
degraded_since), and the PID integral is kept over a short off."""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.model import HcConfig
from core.regulators import PidRegulator
from rename import renamed, replace_id
from units import finite, to_c

T0 = datetime(2026, 11, 15, 6, 0, tzinfo=timezone.utc)


# --- 1. a renamed entity ---------------------------------------------------------------------------------------
def test_replace_id_everywhere_but_only_exact():
    value = {"indoor": "sensor.t", "windows": ["binary_sensor.w", "sensor.t"], "rooms": [
        {"name": "Nappali", "thermometers": ["sensor.t"], "trvs": ("climate.h",)}], "sensor.t": 1,
        "other": "sensor.t_humidity", "n": 3}
    out = replace_id(value, "sensor.t", "sensor.new")
    assert out["indoor"] == "sensor.new" and out["windows"] == ["binary_sensor.w", "sensor.new"]
    assert out["rooms"][0]["thermometers"] == ["sensor.new"] and out["rooms"][0]["trvs"] == ("climate.h",)
    assert "sensor.new" in out and "sensor.t" not in out
    assert out["other"] == "sensor.t_humidity" and out["n"] == 3  # a prefix is not the entity


def test_renamed_says_when_nothing_changes():
    assert renamed({"indoor": "sensor.a"}, {"windows": []}, "sensor.x", "sensor.y") is None
    data, options = renamed({"indoor": "sensor.a"}, {"windows": ["sensor.a"]}, "sensor.a", "sensor.b")
    assert data == {"indoor": "sensor.b"} and options == {"windows": ["sensor.b"]}


# --- 2. "nan" / "inf" ----------------------------------------------------------------------------------------
def test_nan_and_inf_are_no_reading():
    for bad in ("nan", "NaN", "inf", "-inf", float("nan")):
        assert finite(bad) is None
        assert to_c(bad, "°C") is None
    assert finite("21.5") == 21.5 and finite("unknown") is None and finite(None) is None
    assert to_c("21.5", "°C") == 21.5


# --- 3. the Repairs entry ------------------------------------------------------------------------------------
def _module():
    pytest.importorskip("homeassistant")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from custom_components.hc_thermostat import coordinator
    return coordinator


def _coordinator(problems, language="hu"):
    states = {"sensor.t": SimpleNamespace(attributes={"friendly_name": "Nappali hőmérő"})}
    return SimpleNamespace(
        sensor_problems=problems, degraded_since=None,
        hass=SimpleNamespace(config=SimpleNamespace(language=language), states=SimpleNamespace(get=states.get)),
        config_entry=SimpleNamespace(entry_id="e511", title="Boiler HC"))


def test_a_lasting_problem_is_a_repairs_entry_that_clears_itself(monkeypatch):
    mod = _module()
    calls = []
    monkeypatch.setattr(mod.ir, "async_create_issue", lambda hass, domain, issue_id, **kw: calls.append(("create", issue_id, kw)))
    monkeypatch.setattr(mod.ir, "async_delete_issue", lambda hass, domain, issue_id: calls.append(("delete", issue_id)))
    c = _coordinator({})
    mod.HcCoordinator._sync_repair(c, T0)
    assert calls == [] and c.degraded_since is None  # all well from the start: nothing to do
    c.sensor_problems = {"sensor.t": "lost"}
    mod.HcCoordinator._sync_repair(c, T0)
    assert calls[-1][0] == "create" and calls[-1][1] == "sensor_problem_e511"
    kw = calls[-1][2]
    assert kw["translation_key"] == "sensor_problem" and kw["translation_placeholders"]["name"] == "Boiler HC"
    assert "Nappali hőmérő (sensor.t): nem elérhető" in kw["translation_placeholders"]["problems"]
    assert c.degraded_since == T0
    mod.HcCoordinator._sync_repair(c, T0 + timedelta(minutes=1))
    assert len(calls) == 1 and c.degraded_since == T0  # unchanged: not created again, the start is kept
    c.sensor_problems = {}
    mod.HcCoordinator._sync_repair(c, T0 + timedelta(minutes=2))
    assert calls[-1] == ("delete", "sensor_problem_e511") and c.degraded_since is None


def test_the_repairs_entry_never_stops_the_decision(monkeypatch):
    mod = _module()

    def boom(*a, **k):
        raise RuntimeError("no registry")
    monkeypatch.setattr(mod.ir, "async_create_issue", boom)
    c = _coordinator({"hc_supervisor": "internal_error"}, language="en")
    mod.HcCoordinator._sync_repair(c, T0)  # does not raise
    assert c.degraded_since == T0


# --- 4. the integral over a short off ------------------------------------------------------------------------
def test_the_pid_integral_is_kept_over_a_short_off():
    reg = PidRegulator(HcConfig(control="pid"))
    for i in range(20):
        reg.update(21.0, 20.0, 5.0, T0 + timedelta(minutes=i))
    learned = reg.integral
    assert learned > 0
    reg.hold(T0 + timedelta(minutes=25))  # off (or a window) for a while
    assert reg.integral == learned
    reg.update(21.0, 20.0, 5.0, T0 + timedelta(minutes=26))
    assert reg.integral >= learned  # not thrown away when the heat is back
    state = reg.state()
    again = PidRegulator(HcConfig(control="pid"))
    again.restore(state)
    assert again.integral == reg.integral  # and over a restart


def test_the_pause_switch_opts_in_to_an_in_place_rename():
    """HA 2026.11: an entity with its own async_added_to_hass but no async_entity_id_changed is removed and added
    again on a rename (until 2027.11); the pause switch keys nothing on its id, so it opts in."""
    pytest.importorskip("homeassistant")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from custom_components.hc_thermostat.switch import HcSupervisionPaused
    assert "async_entity_id_changed" in HcSupervisionPaused.__dict__
    assert HcSupervisionPaused.async_entity_id_changed(SimpleNamespace(), "switch.old") is None


def test_version():
    root = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
    assert json.loads((root / "manifest.json").read_text())["version"] in ("0.51.1", "0.51.2", "0.52.0", "0.52.1", "0.53.0", "0.54.0", "0.55.0", "0.56.0", "0.56.1", "0.57.0", "0.57.1", "0.58.0", "0.59.0", "0.60.0", "0.61.0", "0.62.0", "0.63.0", "0.64.0", "0.64.1", "0.65.0", "0.65.1", "0.65.2", "0.65.3", "0.66.0", "0.67.0", "0.68.0", "0.69.0", "0.70.0", "0.70.1", "0.71.0", "0.71.1", "0.71.2", "0.71.3", "0.71.4", "0.72.0", "0.73.0", "0.74.0", "0.75.0", "0.76.0", "0.77.0", "0.77.1", "0.77.2", "0.77.3", "0.78.0", "0.78.1", "0.78.2", "0.78.3", "0.78.4", "0.79.0", "0.79.1", "0.79.2", "0.79.3", "0.79.4", "0.79.5", "0.79.6", "0.79.7", "0.79.8", "0.79.9", "0.80.0", "0.81.0", "0.81.1", "0.81.2", "0.82.0", "0.82.1", "0.82.2", "0.82.3", "0.82.4", "0.82.5", "0.82.6", "0.82.7", "0.83.0", "0.84.0", "0.85.0", "0.86.0", "0.87.0", "0.87.1", "0.88.0", "0.89.0", "0.89.1", "0.89.2", "0.89.3", "0.90.0", "0.90.1", "0.90.2", "0.91.0", "0.91.1", "0.92.0", "0.92.1", "0.93.0", "0.93.1", "0.94.0", "0.95.0", "0.96.0", "0.97.0", "0.98.0", "0.99.0", "0.100.0", "0.101.0", "0.102.0", "0.103.0", "0.103.1", "0.104.0", "0.105.0", "0.106.0", "0.107.0", "0.108.0", "0.109.0", "0.110.0", "0.110.1", "0.111.0", "0.111.1", "0.112.0", "0.112.1", "0.112.2", "0.112.3", "0.112.4", "0.113.0", "0.113.1", "0.113.2", "0.113.3", "0.113.4", "0.114.0", "0.115.0", "0.116.0", "0.116.1", "0.117.0")
    for lang in ("hu", "en"):
        issue = json.loads((root / "translations" / f"{lang}.json").read_text())["issues"]["sensor_problem"]
        assert "{name}" in issue["title"] and "{problems}" in issue["description"]
