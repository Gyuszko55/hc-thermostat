"""0.109.0 (M6b): the System tab's preview and save (system_ha.py) – the token, the busy check, the settings history,
only the changed instances' options written, the plan saved through the home setup's own check."""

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
hist = importlib.import_module("hc_thermostat.history")
home = importlib.import_module("hc_thermostat.home_ha")


def _raw(f):
    while hasattr(f, "__wrapped__"):
        f = f.__wrapped__
    return f


def _hass(monkeypatch, decisions=None, plan_check=None):
    ins, confs, zone_entity, entry_of, model = fx._setup()
    entries = {e: SimpleNamespace(entry_id=e, title=e, data={}, options=dict(c),
                                  runtime_data=SimpleNamespace(data=(decisions or {}).get(e)))
               for e, c in confs.items()}
    updated, pushed, plans_saved = {}, [], {}

    async def inputs(hass):
        return model, confs, {e: e for e in confs}, zone_entity, ins, fx.FX["plans"], {}

    async def push(hass, eid, options, changed):
        pushed.append((eid, dict(options), list(changed)))

    async def set_plan(hass, pid, plan):
        plans_saved[pid] = plan

    monkeypatch.setattr(sh, "_inputs", inputs)
    monkeypatch.setattr(sh, "_entry_of_entity", lambda hass, e: entry_of.get(e))
    monkeypatch.setattr(hist, "async_push", push)
    monkeypatch.setattr(home, "async_set_plan", set_plan)

    async def check_plan(hass, pid, plan):  # 0.110.1: every plan is checked before the first write
        if (plan_check or {}).get(pid):
            raise ValueError(plan_check[pid])
        return plan
    monkeypatch.setattr(home, "async_check_plan", check_plan)
    hass = SimpleNamespace(config_entries=SimpleNamespace(
        async_get_entry=entries.get,
        async_update_entry=lambda entry, options: updated.__setitem__(entry.entry_id, options)))
    return hass, updated, pushed, plans_saved


def _call(f, hass, msg):
    out = {}
    conn = SimpleNamespace(send_result=lambda i, r: out.update(r=r), send_error=lambda i, c, m: out.update(e=(c, m)))
    asyncio.run(_raw(f)(hass, conn, {"id": 1, **msg}))
    return out


EDITS = [{"op": "system", "entry": "e3", "value": "floor_single"},
         {"op": "room_types", "plan": "p1", "area": "kamra", "value": ["electric"]}]


def test_preview_then_save(monkeypatch):
    hass, updated, pushed, plans_saved = _hass(monkeypatch)
    pre = _call(sh.ws_system_preview, hass, {"edits": EDITS})["r"]
    assert pre["ok"] and pre["settings"] == {"e3": {"system": "floor_single"}} and pre["plans"] == ["p1"]
    z = next(c for h in pre["after"]["houses"] for c in h["circuits"] if c["id"] == "zone:e3")
    assert z["system"] == "floor_single"  # the drawing after the save
    out = _call(sh.ws_system_apply, hass, {"edits": EDITS, "token": pre["token"]})
    assert out["r"] == {"saved": ["e3"], "plans": ["p1"]}
    assert updated["e3"]["system"] == "floor_single" and updated["e3"]["role"] == "zone"  # the other settings stay
    assert pushed == [("e3", {**fx._setup()[1]["e3"]}, ["system"])]  # the settings before, into the history
    assert plans_saved["p1"]["rooms"]["kamra"]["types"] == ["electric"]


def test_save_refused_on_a_stale_token_or_a_blocker(monkeypatch):
    hass, updated, *_ = _hass(monkeypatch)
    out = _call(sh.ws_system_apply, hass, {"edits": EDITS, "token": "stale"})
    assert out["e"][0] == "changed" and not updated
    out = _call(sh.ws_system_apply, hass, {"edits": [{"op": "system", "entry": "e1", "value": "floor_single"}],
                                           "token": "x"})
    assert out["e"][0] == "blocked" and "shadow mode first" in out["e"][1] and not updated


def test_save_waits_while_a_changed_instance_heats_up(monkeypatch):
    boost = SimpleNamespace(reason=SimpleNamespace(value="afterheat"), output=False)
    hass, updated, *_ = _hass(monkeypatch, {"e3": boost})
    pre = _call(sh.ws_system_preview, hass, {"edits": EDITS})["r"]
    out = _call(sh.ws_system_apply, hass, {"edits": EDITS, "token": pre["token"]})
    assert out["e"][0] == "busy" and not updated
    burning = SimpleNamespace(reason=SimpleNamespace(value="regulating"), output=True)
    hass, updated, *_ = _hass(monkeypatch, {"e3": burning})
    out = _call(sh.ws_system_apply, hass, {"edits": EDITS, "token": pre["token"]})
    assert out["e"][0] == "busy" and not updated


def test_the_editor_choices():
    c = sh.choices()
    assert "room_unit" not in c["systems"] and "floor_single" in c["systems"]
    assert c["circuit_kinds"] == ["radiator", "floor"] and "uncontrolled" in c["heating_types"]
