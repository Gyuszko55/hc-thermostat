"""0.110.0 (M6c): the HA side of a drawn instance – `hc_thermostat/system/draft` (the draft plus the room's
thermometer) and the setup wizard's save with the house link: always shadow mode, the link checked."""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_system_edit_0109 as fx  # noqa: E402

sh = importlib.import_module("hc_thermostat.system_ha")
wz = importlib.import_module("hc_thermostat.wizard")
rooms_ha = importlib.import_module("hc_thermostat.rooms_ha")


def _raw(f):
    while hasattr(f, "__wrapped__"):
        f = f.__wrapped__
    return f


def _call(f, hass, msg):
    out = {}
    conn = SimpleNamespace(send_result=lambda i, r: out.update(r=r), send_error=lambda i, c, m: out.update(e=(c, m)))
    asyncio.run(_raw(f)(hass, conn, {"id": 1, **msg}))
    return out


def test_draft_command_adds_the_rooms_thermometer(monkeypatch):
    model = fx._setup()[4]

    async def m(hass):
        return model
    monkeypatch.setattr(sh, "async_model", m)
    monkeypatch.setattr(rooms_ha, "rooms_candidates", lambda hass: {"areas": [
        {"area": "haloszoba", "sensors": [{"id": "sensor.halo_t"}]}]})
    hass = SimpleNamespace(config=SimpleNamespace(language="hu"),
                           config_entries=SimpleNamespace(async_entries=lambda d=None: []))
    out = _call(sh.ws_system_draft, hass, {"house": "e1", "kind": "heater", "area": "haloszoba"})
    assert out["r"]["heat_source"] == "electric_heater" and out["r"]["entities"] == {"indoor_entity": "sensor.halo_t"}
    assert out["r"]["house_link"] == "e1"
    assert _call(sh.ws_system_draft, hass, {"house": "nope", "kind": "boiler"})["e"][0] == "not_found"
    assert _call(sh.ws_system_draft, hass, {"house": "e1", "kind": "ac"})["e"][0] == "invalid"  # a room unit needs a room


def _apply(monkeypatch, msg, hosts=("e1",)):
    created = []

    async def init(domain, context, data):
        created.append(data)
        return {"result": SimpleNamespace(entry_id="new")}
    monkeypatch.setattr(wz, "excluded_climates", lambda hass, *a: set())
    monkeypatch.setattr(wz, "wizard_rooms", lambda *a, **k: None)
    monkeypatch.setattr(wz, "_static_check", lambda hass: (lambda *a, **k: {"ready": True, "items": []}))
    entries = {e: SimpleNamespace(entry_id=e, domain="hc_thermostat", title=e) for e in hosts}
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda e: None), config=SimpleNamespace(language="hu"),
                           config_entries=SimpleNamespace(async_entries=lambda d=None: [], async_get_entry=entries.get,
                                                          flow=SimpleNamespace(async_init=init)))
    base = {"name": "Hálószoba fűtő", "heat_source": "electric_heater", "system": "room_unit", "control": "tpi",
            "entities": {"indoor_entity": "sensor.t", "actuator_entity": "switch.heater"}, "settings": {}}
    return _call(wz.ws_apply, hass, {**base, **msg}), created


def test_a_drawn_instance_joins_its_house_and_starts_in_shadow(monkeypatch):
    out, created = _apply(monkeypatch, {"house_link": "e1", "from_drawing": True, "start_active": True})
    assert out["r"]["created"] is True
    assert created[0]["house_link"] == "e1" and created[0]["mode"] == "shadow"  # start live is refused for a drawing
    out, created = _apply(monkeypatch, {"house_link": "gone", "from_drawing": True})
    assert out["e"][0] == "invalid_value" and not created
    out, created = _apply(monkeypatch, {})  # the wizard as before: no link
    assert "house_link" not in created[0]
