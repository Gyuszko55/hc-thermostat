"""0.112.0: the room reading against witness thermometers in the same room (core/sensor_drift.py) – warnings only.

The witnesses' offsets are a living room's (a week of 10-minute samples against the reading: −0.01, −0.02, −0.24 °C).
"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"))

from core.model import HcConfig  # noqa: E402
from core.sensor_drift import DriftWatch  # noqa: E402

T0 = datetime(2026, 12, 3, 4, 0, tzinfo=timezone.utc)
CFG = HcConfig()
OFFS = {"sensor.wall": -0.01, "sensor.blu": -0.02, "sensor.th": -0.24}


def _run(w, hours, reading_at, offs=OFFS, start=T0, every_s=60, fail=None):
    """Steps a watch through `hours`; the room follows a slow daily wave; `reading_at(t, room)` gives the reading."""
    states = []
    t = start
    for _ in range(int(hours * 3600 / every_s)):
        h = (t - T0).total_seconds() / 3600
        room = 21.5 + 0.6 * ((h % 24) / 24 - 0.5)
        wit = {e: round(room + o, 2) for e, o in offs.items()}
        if fail:
            wit = fail(t, wit)
        states.append(w.update(t, reading_at(t, room), wit))
        t += timedelta(seconds=every_s)
    return states, t


def test_it_learns_first_then_stays_quiet():
    w = DriftWatch(CFG)
    states, _ = _run(w, 72, lambda t, room: round(room, 1))
    assert states[0] == "learning" and states[-1] == "ok"
    assert set(states) == {"learning", "ok"}
    assert abs(w.offsets["sensor.th"] + 0.24) < 0.06 and abs(w.diff) < 0.2


def test_a_drifted_reading_is_found_after_two_hours():
    w = DriftWatch(CFG)
    _, t = _run(w, 30, lambda t, room: room)
    states, _ = _run(w, 1.9, lambda t, room: room + 1.5, start=t)
    assert set(states) == {"ok"}
    states, _ = _run(w, 0.5, lambda t, room: room + 1.5, start=t + timedelta(hours=1.9))
    assert states[-1] == "reference_off" and w.warning and w.diff > 1.3


def test_a_jump_is_not_learned_away():
    w = DriftWatch(CFG)
    _, t = _run(w, 30, lambda t, room: room)
    states, _ = _run(w, 48, lambda t, room: room - 1.2, start=t)
    assert states[-1] == "reference_off"  # two days later still: samples off by more than the band are not learned


def test_one_witness_only_says_there_is_a_difference():
    w = DriftWatch(CFG)
    _, t = _run(w, 30, lambda t, room: room, offs={"sensor.wall": 0.0})
    states, _ = _run(w, 3, lambda t, room: room + 2.0, offs={"sensor.wall": 0.0}, start=t)
    assert states[-1] == "disagree" and w.warning


def test_one_witness_that_goes_wrong_does_not_blame_the_reading():
    w = DriftWatch(CFG)
    _, t = _run(w, 30, lambda t, room: room)

    def one_off(t, wit):
        return {**wit, "sensor.th": wit["sensor.th"] + 3.0}
    states, _ = _run(w, 6, lambda t, room: room, start=t, fail=one_off)
    assert set(states) == {"ok"}  # the median of three keeps the reading right


def test_missing_witnesses_and_reading():
    w = DriftWatch(CFG)
    assert w.update(T0, 21.0, {}) == "unwatched"
    assert w.update(T0, None, {"sensor.wall": 21.0}) == "no_data"
    assert w.update(T0 + timedelta(minutes=1), 21.0, {"sensor.wall": None}) == "learning"


def test_the_learned_offsets_survive_a_restart_and_a_removed_witness_forgets():
    w = DriftWatch(CFG)
    _, t = _run(w, 30, lambda t, room: room)
    saved = w.state_dict()
    again = DriftWatch(CFG)
    again.restore(saved, ["sensor.wall", "sensor.th"])
    assert set(again.offsets) == {"sensor.wall", "sensor.th"}
    states, _ = _run(again, 0.2, lambda t, room: room, offs={"sensor.wall": -0.01, "sensor.th": -0.24}, start=t)
    assert states[-1] == "ok"  # judged at once, no new learning day
    again.restore({"offsets": {"sensor.wall": float("nan")}}, ["sensor.wall"])  # a damaged value is not taken
    assert again.offsets["sensor.wall"] == again.offsets["sensor.wall"]


# --- the settings and the coordinator ---------------------------------------------------------------------------

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))


def test_a_witness_cannot_be_the_reading_itself():
    from hc_thermostat import config_flow as cf
    flow = cf.HcOptionsFlow()
    data = {"role": "standalone", "indoor_entity": "sensor.ref", "control": "tpi", "actuator_entity": "switch.b",
            "rooms": [{"key": "nappali", "sensors": ["sensor.ref", "sensor.ref2"]}], "leading_room": "nappali"}
    entry = SimpleNamespace(data=data, options={}, title="Kazán", entry_id="e1", runtime_data=None)
    type(flow).config_entry = property(lambda self: entry)
    flow.hass = SimpleNamespace(config=SimpleNamespace(language="hu"))
    flow.async_show_form = lambda **kw: ("form", kw)
    flow.async_create_entry = lambda **kw: ("create", kw)
    kind, kw = asyncio.run(flow.async_step_sensors())
    assert "indoor_check_entities" in [str(k) for k in kw["data_schema"].schema]
    kind, kw = asyncio.run(flow.async_step_sensors({"outdoor_entity": "sensor.out",
                                                    "indoor_check_entities": ["sensor.ref2"]}))
    assert kind == "form" and kw["errors"] == {"indoor_check_entities": "check_is_reference"}
    kind, kw = asyncio.run(flow.async_step_sensors({"outdoor_entity": "sensor.out",
                                                    "indoor_check_entities": ["sensor.wall", "sensor.th"]}))
    assert kind == "create" and kw["data"]["indoor_check_entities"] == ["sensor.wall", "sensor.th"]
    kind, kw = asyncio.run(flow.async_step_sensors({"outdoor_entity": "sensor.out", "indoor_check_entities": []}))
    assert kw["data"]["indoor_check_entities"] is None  # emptied: cleared


def test_a_drifted_reading_is_a_sensor_problem_and_a_notification(monkeypatch):
    from homeassistant.components import persistent_notification as pn
    from hc_thermostat import coordinator as co
    cls = next(v for v in vars(co).values() if isinstance(v, type) and hasattr(v, "_update_drift"))
    notes = []
    monkeypatch.setattr(pn, "async_create", lambda hass, text, title=None, notification_id=None:
                        notes.append(("create", notification_id, text)))
    monkeypatch.setattr(pn, "async_dismiss", lambda hass, notification_id: notes.append(("dismiss", notification_id)))
    c = object.__new__(cls)
    c.hass = SimpleNamespace(config=SimpleNamespace(language="hu"),
                             states=SimpleNamespace(get=lambda e: SimpleNamespace(attributes={"friendly_name": "Nappali"})))
    c.config_entry = SimpleNamespace(entry_id="e1", title="Kazán")
    c.conf = {"indoor_entity": "sensor.ref", "indoor_check_entities": ["sensor.wall", "sensor.blu"]}
    c.drift = DriftWatch(CFG)
    c.drift.state, c.drift.diff = "reference_off", 1.6
    c.sensor_problems = {"sensor.ref": "drift"}
    c._drift_note()
    kind, nid, text = notes[-1]
    assert kind == "create" and nid == "hc_drift_e1" and "+1.6" in text and "elcsúszhatott" in text
    n = len(notes)
    c._drift_note()
    assert len(notes) == n  # not again while it lasts
    c.sensor_problems = {}
    c._drift_note()
    assert notes[-1] == ("dismiss", "hc_drift_e1")
    assert "drift" in co.PROBLEM_WORDS_HU and "drift_unsure" in co.PROBLEM_WORDS_EN


def test_the_check_is_shown_on_the_fault_sensor_and_in_the_info():
    from hc_thermostat import binary_sensor as bs
    w = DriftWatch(CFG)
    _run(w, 30, lambda t, room: room)
    c = SimpleNamespace(data=SimpleNamespace(fault=False), sensor_problems={}, degraded_since=None, drift=w)
    ent = object.__new__(bs.HcFault)
    ent.coordinator = c
    att = ent.extra_state_attributes["thermometer_check"]
    assert att["state"] == "ok" and att["witnesses"]["sensor.th"]["learned"] is True
    assert abs(att["witnesses"]["sensor.th"]["offset"] + 0.24) < 0.06
    c.drift = DriftWatch(CFG)  # no witnesses: nothing shown
    assert "thermometer_check" not in ent.extra_state_attributes
    src = (Path(__file__).resolve().parents[1] / "custom_components/hc_thermostat/info.py").read_text()
    assert '"drift": (jsonable(c.drift.attributes())' in src
