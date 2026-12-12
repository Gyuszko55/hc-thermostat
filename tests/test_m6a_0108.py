"""0.108.0 (M6a): no import crosses a module boundary any more – what one module needs of another goes through the
entry point's offers (providers.py), and when an offer is missing the go-live checks fail closed."""

import asyncio
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "custom_components" / "hc_thermostat"
cf = importlib.import_module("hc_thermostat.config_flow")
wz = importlib.import_module("hc_thermostat.wizard")
init = importlib.import_module("hc_thermostat")


def test_no_exceptions_left():
    import tomllib
    m = tomllib.loads((ROOT / "modules.toml").read_text())
    assert m["exceptions"]["imports"] == []
    assert "settings" in m["modules"]["designer"]["allow"]  # the designer builds on the settings …
    assert "designer" not in m["modules"]["settings"]["allow"]  # … never the other way


def test_the_entry_point_offers_the_checklist_and_registers_the_commands(monkeypatch):
    from homeassistant.components import websocket_api
    registered = []
    monkeypatch.setattr(websocket_api, "async_register_command", lambda hass, cmd: registered.append(cmd.__name__))
    hass = SimpleNamespace(data={})
    init._setup_shared(hass)
    init._setup_shared(hass)  # once per run
    pv = importlib.import_module("hc_thermostat.providers")
    rd = importlib.import_module("hc_thermostat.readiness")
    assert pv.ask(hass, "readiness_check") is rd.async_check
    assert pv.ask(hass, "static_check") is rd.static_check
    assert pv.ask(hass, "outputs_of") is rd.outputs_of
    assert sorted(registered) == sorted(["ws_info_list", "ws_hp_history", "ws_info", "ws_ai_report_run",
                                         "ws_week_set", "ws_readiness", "ws_advice", "ws_energy_curve"])


def test_without_the_offer_going_live_fails_closed():
    hass = SimpleNamespace(data={})
    assert asyncio.run(cf._not_ready(hass, None, {"mode": "shadow"}, {"mode": "active"})) == {"base": "readiness_failed"}
    assert asyncio.run(cf._not_ready(hass, None, {"mode": "shadow"}, {"mode": "shadow"})) == {}
    try:
        wz._static_check(hass)(hass, {})
    except RuntimeError:
        pass
    else:
        raise AssertionError("the wizard must not pass a checklist that did not run")


def test_restore_without_the_offer_goes_back_to_shadow():
    flow = SimpleNamespace(hass=SimpleNamespace(data={}),
                           config_entry=SimpleNamespace(data={"control": "tpi"}, options={}))
    assert cf.HcOptionsFlow._restore_switches_control(flow, {"control": "tpi"}) is True


def test_the_setup_wizard_starts_through_home_assistant(monkeypatch):
    src = (BASE / "config_flow.py").read_text()
    assert "from .wizard import" not in src and "from .readiness import" not in src
    assert "async_setup_component(self.hass, DOMAIN, {})" in src
    w = (BASE / "wizard.py").read_text()
    for name in ("from .info import", "from .readiness import", "from .tuning_ha import"):
        assert name not in w
