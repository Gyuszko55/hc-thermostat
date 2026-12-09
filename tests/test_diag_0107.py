"""0.107.0 (M5): the diagnostics of one instance in one place (diag_ha.py)."""

from __future__ import annotations

import asyncio
import importlib
import sys
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

dh = importlib.import_module("hc_thermostat.diag_ha")
model = importlib.import_module("hc_thermostat.core.model")
rm = importlib.import_module("hc_thermostat.core.room_model")
NOW = datetime(2026, 12, 9, 16, 0, tzinfo=timezone.utc)


def _entry(monkeypatch, hcd=None):
    d = model.Decision(NOW, model.Reason.WINDOW, 22.5, 21.9, 3.0, demand=0.0, output=False)
    c = SimpleNamespace(
        data=d,
        log=deque([{"time": (NOW - timedelta(hours=1)).isoformat(), "reason": "regulating", "text_hu": "Szabályoz",
                    "text_en": "Regulating", "output": True},
                   {"time": (NOW - timedelta(hours=30)).isoformat(), "reason": "at_target", "output": False}]),
        switch_log=SimpleNamespace(items=[{"t": (NOW - timedelta(minutes=50)).isoformat(), "on": False, "reason": "window"}]),
        health=SimpleNamespace(state="ok", attributes=lambda: {"starts_last_hour": 1, "nested": {"x": 1}}),
        safety=SimpleNamespace(latch=SimpleNamespace(tripped=False, by=[])),
        sensor_problems={"sensor.out": "stale"},
        room_specs=lambda: ([rm.RoomSpec(key="n", name="N", sensors=["sensor.t"])], "n"),
        _view=None)
    entry = SimpleNamespace(entry_id="E", title="Boiler HC", data={"role": "standalone"},
                            options={"indoor_entity": "sensor.t", "outdoor_entity": "sensor.out",
                                     "window_entities": ["binary_sensor.w"]}, runtime_data=c, domain="hc_thermostat")
    st = lambda v, age: SimpleNamespace(state=v, attributes={"friendly_name": v, "unit_of_measurement": "°C"},  # noqa: E731
                                        last_reported=NOW - timedelta(seconds=age), last_updated=NOW - timedelta(seconds=age))
    states = {"sensor.t": st("21.9", 60), "sensor.out": st("3.0", 7200), "binary_sensor.w": st("on", 30)}
    hass = SimpleNamespace(data={}, states=SimpleNamespace(get=states.get))
    monkeypatch.setattr(dh.dt_util, "utcnow", lambda: NOW)
    monkeypatch.setattr(dh.ir, "async_get", lambda h: SimpleNamespace(issues={}))

    async def fake_hcd(h, e):
        return hcd
    monkeypatch.setattr(dh, "_hcd", fake_hcd)
    return hass, entry


def test_state_inputs_events(monkeypatch):
    hass, entry = _entry(monkeypatch, hcd={"today": {"agree_pct": 98}})
    out = asyncio.run(dh.async_diag(hass, entry))
    assert out["state"]["decision"]["reason"] == "window" and out["state"]["decision"]["text_hu"]
    assert out["state"]["health"] == {"state": "ok", "starts_last_hour": 1}  # nested values left out
    ins = {i["entity_id"]: i for i in out["inputs"]}
    assert set(ins) == {"sensor.t", "sensor.out", "binary_sensor.w"}  # the room's thermometer once
    assert ins["sensor.out"]["age_s"] == 7200 and ins["sensor.out"]["problem"] == "stale"
    assert [e["kind"] for e in out["events"]] == ["switch", "decision"]  # newest first; 30 h old left out
    assert out["hcd"] == {"today": {"agree_pct": 98}}


def test_a_broken_part_does_not_break_the_rest(monkeypatch):
    hass, entry = _entry(monkeypatch)
    entry.runtime_data.log = None
    entry.runtime_data.switch_log = SimpleNamespace(items=1)  # not iterable
    out = asyncio.run(dh.async_diag(hass, entry))
    assert "events_error" in out and out["state"]["decision"]["reason"] == "window" and out["inputs"]


def test_plain_json():
    assert dh._plain({"a": NOW, "b": (1, 2), "c": object}) == {"a": NOW.isoformat(), "b": [1, 2], "c": str(object)}
