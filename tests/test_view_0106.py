"""0.106.0 (M4a): the panel's state API (view_ha.py) – instances with their decision, thermostat and rooms, and the
subscription that tells the panel about a new decision."""

from __future__ import annotations

import importlib
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

vh = importlib.import_module("hc_thermostat.view_ha")
model = importlib.import_module("hc_thermostat.core.model")
rm = importlib.import_module("hc_thermostat.core.room_model")


def _raw(f):
    while hasattr(f, "__wrapped__"):
        f = f.__wrapped__
    return f


class _Coord(SimpleNamespace):
    def async_add_listener(self, cb):
        self.cbs = getattr(self, "cbs", []) + [cb]
        return lambda: self.cbs.remove(cb)


def _setup(monkeypatch):
    d = model.Decision(datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc), model.Reason.REGULATING, 22.5, 22.1, 3.0,
                       demand=0.31, output=True)
    c = _Coord(data=d, room_specs=lambda: ([rm.RoomSpec(key="n", name="Nappali", area="nappali"),
                                            rm.RoomSpec(key="k", name="Konyha", area="konyha", trvs=["climate.trv"])], "n"))
    entry = SimpleNamespace(entry_id="E", title="Boiler HC", data={"role": "standalone", "heat_source": "onoff_boiler"},
                            options={"mode": "active", "control": "tpi"}, runtime_data=c)
    states = {"climate.boiler_hc": SimpleNamespace(state="heat", attributes={"current_temperature": 22.1, "temperature": 22.5,
                                                                             "hvac_action": "heating", "preset_mode": "home"}),
              "climate.konyha": SimpleNamespace(state="heat", attributes={"current_temperature": 21.0, "temperature": 21.5})}
    hass = SimpleNamespace(data={}, states=SimpleNamespace(get=states.get))
    monkeypatch.setattr(vh, "_loaded", lambda h: [entry])
    monkeypatch.setattr(vh, "_own_climate", lambda h, e: "climate.boiler_hc")
    monkeypatch.setattr(vh, "_room_entities", lambda h, e: {"k": "climate.konyha"})
    climate = importlib.import_module("hc_thermostat.climate")
    monkeypatch.setattr(climate, "room_title", lambda h, s: s.name)
    return hass, entry, c


def test_view_lists_the_instance_with_decision_thermostat_and_rooms(monkeypatch):
    hass, entry, c = _setup(monkeypatch)
    out = {}
    conn = SimpleNamespace(send_result=lambda i, r=None: out.update(r=r))
    _raw(vh.ws_view)(hass, conn, {"id": 1})
    (i,) = out["r"]["instances"]
    assert i["entry_id"] == "E" and i["mode"] == "active" and i["house"] is None
    assert i["decision"]["reason"] == "regulating" and i["decision"]["demand"] == 31 and i["decision"]["output"] is True
    assert i["decision"]["text_hu"]
    assert i["thermostat"]["current"] == 22.1 and i["thermostat"]["action"] == "heating"
    rooms = {r["key"]: r for r in i["rooms"]}
    assert rooms["n"]["leading"] and rooms["n"]["entity_id"] == "climate.boiler_hc"
    assert rooms["k"]["trv"] and rooms["k"]["target"] == 21.5


def test_subscription_sends_a_new_decision_and_stops(monkeypatch):
    hass, entry, c = _setup(monkeypatch)
    sent, subs = [], {}
    conn = SimpleNamespace(send_result=lambda i, r=None: None, send_message=sent.append, subscriptions=subs)
    _raw(vh.ws_view_subscribe)(hass, conn, {"id": 7})
    c.cbs[0]()
    assert sent and sent[0]["id"] == 7 and sent[0]["event"]["reason"] == "regulating"
    subs[7]()
    assert c.cbs == []
