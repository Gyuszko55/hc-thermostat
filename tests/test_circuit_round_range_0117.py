"""0.117.0: a mixing circuit's target on its output – the tie on the step goes up, the tank's need follows what
lands on the mixer, and a circuit range reaching outside the output's is found (it was cut without a word).

From a tester's two-circuit snapshot (2026-12-28): internal targets 32.5 / 31.5 °C both landed as 32 on a 1 °C step
(Python's round() went to the even step); a floor circuit set to 27–35 °C on a 28–38 °C number."""

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PKG = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
sys.path.insert(0, str(PKG.parent))
og = importlib.import_module("hc_thermostat.core.output_guard")
circ = importlib.import_module("hc_thermostat.core.circuit")
ow = importlib.import_module("hc_thermostat.output_writer")


@pytest.mark.parametrize("value,step,want", [
    (32.5, 1, 33.0), (31.5, 1, 32.0), (33.5, 1, 34.0), (34.5, 1, 35.0),  # a tie: always up, never to the even step
    (32.49, 1, 32.0), (32.51, 1, 33.0),
    (21.25, 0.5, 21.5), (21.24, 0.5, 21.0), (21.75, 0.5, 22.0),
    (36.25, 0.1, 36.3), (36.24, 0.1, 36.2),
])
def test_device_rounding_ties_go_up(value, step, want):
    assert og.round_target(value, step, "device") == want


def test_the_two_snapshot_targets_no_longer_land_on_the_same_value():
    assert og.round_target(32.5, 1, "device") != og.round_target(31.5, 1, "device")


def test_snap_number_rounds_the_tie_up_then_clamps():
    assert og.snap_number({"step": 1, "min": 28, "max": 38}, 32.5) == 33.0
    assert og.snap_number({"step": 1, "min": 28, "max": 38}, 27.0) == 28.0


@pytest.mark.parametrize("demanded,landed,want", [
    (31.5, 32.0, 32.0),   # the step rounded it up: the mixer asks for 32 °C water
    (32.5, 33.0, 33.0),
    (32.5, 32.0, 32.5),   # a tank cap / a lower landing never lowers the need
    (31.5, None, 31.5),   # no readable output: the demanded target, as before
    (None, 32.0, None),   # no demand (failsafe, stop): no need
])
def test_tank_need_flow(demanded, landed, want):
    assert circ.tank_need_flow(demanded, landed) == want


def test_output_range_issue():
    assert circ.output_range_issue(27.0, 35.0, 28.0, 38.0) == {"low": {"circuit": 27.0, "output": 28.0}}
    assert circ.output_range_issue(30.0, 38.0, 28.0, 38.0) is None
    assert set(circ.output_range_issue(27.0, 40.0, 28.0, 38.0)) == {"low", "high"}
    assert circ.output_range_issue(27.0, 35.0, None, None) is None  # an output without min / max


def _hass(state):
    return SimpleNamespace(states=SimpleNamespace(get=lambda e: state),
                           config=SimpleNamespace(units=SimpleNamespace(temperature_unit="°C")))


def test_writer_landed_and_range_for_a_number():
    st = SimpleNamespace(state="32", attributes={"step": 1, "min": 28, "max": 38, "unit_of_measurement": "°C"})
    w = ow.OutputWriter(_hass(st), "number.floor_flow")
    assert w.landed_c(31.5) == 32.0
    assert w.landed_c(32.5) == 33.0
    assert w.landed_c(27.0) == 28.0  # the output's own minimum
    assert w.landed_c(None) is None
    assert w.range_c() == (28.0, 38.0)


def test_writer_landed_none_without_a_readable_output():
    assert ow.OutputWriter(_hass(None), "number.gone").landed_c(31.5) is None
    off = SimpleNamespace(state="unavailable", attributes={"step": 1})
    assert ow.OutputWriter(_hass(off), "number.x").landed_c(31.5) is None
    assert ow.OutputWriter(_hass(off), "number.x").range_c() == (None, None)
    assert ow.OutputWriter(_hass(None), None).landed_c(31.5) is None
    sw = SimpleNamespace(state="on", attributes={})
    assert ow.OutputWriter(_hass(sw), "switch.pump", onoff=True).landed_c(31.5) is None


def test_writer_landed_for_a_climate():
    st = SimpleNamespace(state="heat", attributes={"target_temp_step": 0.5, "min_temp": 5, "max_temp": 30})
    w = ow.OutputWriter(_hass(st), "climate.unit")
    assert w.landed_c(21.25) == 21.5
    assert w.range_c() == (5.0, 30.0)


def test_coordinator_uses_the_need_and_reports_the_range():
    src = (PKG / "circuit_coordinator.py").read_text(encoding="utf-8")
    assert "buf.stock.usable(self.need_target" in src
    assert "self._sync_range_repair(range_issue)" in src
    hp = (PKG / "hp_coord_coordinator.py").read_text(encoding="utf-8")
    assert 'getattr(cc, "need_target", None)' in hp


def test_range_repair_has_texts():
    import json
    for lang in ("hu", "en"):
        tr = json.loads((PKG / "translations" / f"{lang}.json").read_text(encoding="utf-8"))
        issue = tr["issues"]["circuit_output_range"]
        assert "{name}" in issue["title"] and "{ranges}" in issue["description"] and "{output}" in issue["description"]
