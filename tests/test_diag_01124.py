"""0.112.4: an automation turned off is no conflict; hcd not installed is no error."""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

rd = importlib.import_module("hc_thermostat.readiness")
cr = importlib.import_module("hc_thermostat.core.readiness")
dh = importlib.import_module("hc_thermostat.diag_ha")
from tests.test_readiness_ha_0830 import BASE, _hass, _st


def _auto(eid, refs):
    return SimpleNamespace(entity_id=eid, action_script=SimpleNamespace(referenced_entities=set(refs)))


def test_an_automation_turned_off_is_said_not_warned():
    on, off = _auto("automation.mixer_on", {"switch.boiler"}), _auto("automation.mixer_off", {"switch.boiler"})
    script = SimpleNamespace(entity_id="script.boost", script=SimpleNamespace(referenced_entities={"switch.boiler"}))
    states = {"sensor.living": _st(), "switch.boiler": _st("off"), "sensor.out": _st("4"), "binary_sensor.w": _st("off"),
              "automation.mixer_on": _st("on", friendly_name="Keverő be"),
              "automation.mixer_off": _st("off", friendly_name="Keverő radiátor"),
              "script.boost": _st("off", friendly_name="Boost")}
    hass = _hass(states, data={"automation": SimpleNamespace(entities=[on, off]),
                               "script": SimpleNamespace(entities=[script])})
    outs = [("actuator_entity", "switch.boiler")]
    assert rd._automations(hass, outs) == [("switch.boiler", ["Keverő be", "Boost"])]  # a script has no "off"
    assert rd._automations(hass, outs, off=True) == [("switch.boiler", ["Keverő radiátor"])]
    r = rd.static_check(hass, BASE)
    ids = {i["id"]: i for i in r["items"]}
    assert ids["automation_conflict"]["level"] == "warn" and "Keverő radiátor" not in ids["automation_conflict"]["title"]
    assert ids["automation_off"]["level"] == "info" and "Keverő radiátor" in ids["automation_off"]["title"]


def test_only_automations_turned_off_give_no_warning():
    off = _auto("automation.mixer_off", {"switch.boiler"})
    states = {"sensor.living": _st(), "switch.boiler": _st("off"), "sensor.out": _st("4"), "binary_sensor.w": _st("off"),
              "automation.mixer_off": _st("off", friendly_name="Keverő radiátor")}
    r = rd.static_check(_hass(states, data={"automation": SimpleNamespace(entities=[off])}), BASE)
    assert r["warns"] == 0 and r["ready"]
    assert [i["id"] for i in r["items"] if i["level"] != "ok"] == ["automation_off"]
    assert all("automation_off" in cr.WORDS[lang] for lang in cr.WORDS)


class _Session:
    def __init__(self, err):
        self.err = err

    def get(self, *a, **k):
        raise self.err


def _run_hcd(monkeypatch, err):
    import homeassistant.helpers.aiohttp_client as ac
    monkeypatch.setattr(ac, "async_get_clientsession", lambda h: _Session(err))
    return asyncio.run(dh._hcd(SimpleNamespace(), SimpleNamespace(entry_id="E")))


def test_hcd_not_installed_or_not_running_is_no_error(monkeypatch):
    key = aiohttp.client_reqrep.ConnectionKey("local-hcd", 8099, False, True, None, None, None)
    dns = aiohttp.ClientConnectorDNSError(key, OSError(-2, "Name or service not known")) \
        if hasattr(aiohttp, "ClientConnectorDNSError") else aiohttp.ClientConnectorError(key, OSError(-2, "x"))
    assert _run_hcd(monkeypatch, dns) is None  # the add-on is not installed
    assert _run_hcd(monkeypatch, aiohttp.ClientConnectorError(key, ConnectionRefusedError(111, "refused"))) is None
    assert _run_hcd(monkeypatch, TimeoutError()) is None


def test_hcd_with_an_unreadable_answer_is_still_an_error(monkeypatch):
    assert _run_hcd(monkeypatch, ValueError("bad json")) == {"error": "ValueError"}


JS = (Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat" / "www" / "hc-house-view.js").read_text(
    encoding="utf-8")


def test_the_house_fits_a_wide_screen_by_height_too():
    assert "_fit() {" in JS and "this._fit();" in JS
    assert "const fitW = Math.min(hostW, avail * vb[2] / vb[3]);" in JS  # the aspect kept: width and height
    assert 'svg.style.margin = shown < hostW ? "0 auto" : "0";' in JS  # centred
    assert 'this.hasAttribute("scroll") || this.hasAttribute("no-fit") || hostW < 560' in JS  # a phone: as before
    assert 'window.addEventListener("resize", this._onWin)' in JS and 'window.removeEventListener("resize", this._onWin)' in JS


def test_the_house_has_a_hand_zoom():
    for z in ('data-z="-"', 'data-z="0"', 'data-z="+"'):
        assert z in JS
    assert 'clamp(this._zoom * (z === "+" ? 1.25 : 0.8), 0.5, 4)' in JS
    assert '"Képernyőhöz igazítás"' in JS and '"Fit to screen"' in JS
    assert ".wrap.zoomed { overflow:auto;" in JS  # zoomed in: scrolls inside its frame
