"""0.91.1 (code review): a gone managed thermostat is a failed external part; the other heat's samples survive a clock
going back; a failure in the executor before its parts no longer fails the whole update; a failing relay call does
not either (the parts catch their own)."""

import asyncio
import importlib
import sys
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

PKG = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
sys.path.insert(0, str(PKG.parent))
model = importlib.import_module("hc_thermostat.core.model")
ex_mod = importlib.import_module("hc_thermostat.executor")
coord_mod = importlib.import_module("hc_thermostat.coordinator")

T0 = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


class _Hass:
    def __init__(self, states, fail=False):
        self._s, self.fail, self.calls = states, fail, []
        self.data = {}
        self.config = SimpleNamespace(language="en", units=SimpleNamespace(temperature_unit="°C"))
        self.states = SimpleNamespace(get=self._s.get)
        self.services = SimpleNamespace(async_call=self._call)

    async def _call(self, domain, service, data, blocking=False):
        self.calls.append((domain, service, data))
        if self.fail:
            raise TimeoutError("service timeout")


def _st(eid, state, **attrs):
    return SimpleNamespace(entity_id=eid, state=state, attributes=attrs, last_changed=T0, last_updated=T0,
                           last_reported=T0)


def _dec(**kw):
    return model.Decision(T0, model.Reason.REGULATING, 21.0, 20.0, 5.0, demand=0.6, output=True, **kw)


def _coord(executor):
    c = object.__new__(coord_mod.HcCoordinator)
    c.hass = executor._hass
    c.cfg = SimpleNamespace(house_area_m2=0)
    c.managed, c.step_errors, c.sensor_problems = False, 0, {}
    c.config_entry = SimpleNamespace(title="Probe", entry_id="x")
    c.build_inputs = lambda now: object()
    c.supervisor = SimpleNamespace(step=lambda i: _dec(), boosting=False)
    c._managed_details = lambda d: d
    c._record = c._compare_cost = lambda d: None
    c._update_health = c._update_rooms = c._update_measures = lambda d, now: None
    c._executor = executor

    async def nothing(*a):
        return None

    c._apply_trvs = nothing
    c._sync_repair = lambda now: None
    c.guard = None
    c._last_save, c._save_mark = T0, (True, False)
    c.async_save = nothing
    return c


def test_gone_managed_thermostat_is_a_failed_part():
    hass = _Hass({})
    ex = ex_mod.Executor(hass, "active", None, "climate.renamed", exact_mode=True)
    asyncio.run(ex.apply(_dec(external=model.ExternalCommand(hvac="heat", target=22.0))))
    assert ex.failed == {"external"} and hass.calls == []


def test_unavailable_managed_thermostat_is_still_just_skipped():
    hass = _Hass({"climate.ac": _st("climate.ac", "unavailable")})
    ex = ex_mod.Executor(hass, "active", None, "climate.ac", exact_mode=True)
    asyncio.run(ex.apply(_dec(external=model.ExternalCommand(hvac="heat", target=22.0))))
    assert ex.failed == set() and hass.calls == []


def test_relay_timeout_does_not_fail_the_update_and_clears_itself():
    hass = _Hass({"switch.boiler": _st("switch.boiler", "off")}, fail=True)
    c = _coord(ex_mod.Executor(hass, "active", "switch.boiler", None))
    asyncio.run(c._async_update_data())
    assert c.sensor_problems == {f"{coord_mod.EXECUTOR_KEY}:relay": "internal_error"}
    hass.fail = False
    asyncio.run(c._async_update_data())
    assert c.sensor_problems == {}


def test_executor_failing_before_its_parts_is_reported_not_raised():
    class Broken:
        _hass = _Hass({})
        failed: set = set()

        async def apply(self, decision):
            raise RuntimeError("bug")

    c = _coord(Broken())
    d = asyncio.run(c._async_update_data())
    assert d.output is True and c.sensor_problems == {f"{coord_mod.EXECUTOR_KEY}:apply": "internal_error"}
    c._executor = ex_mod.Executor(_Hass({"switch.boiler": _st("switch.boiler", "on")}), "active", "switch.boiler", None)
    c.hass = c._executor._hass
    asyncio.run(c._async_update_data())
    assert c.sensor_problems == {}


def _extra():
    c = object.__new__(coord_mod.HcCoordinator)
    c._extra_samples = deque()
    c.conf = {coord_mod.CONF_EXTRA_HEAT: "sensor.wood", coord_mod.CONF_EXTRA_FACTOR: 1.0}
    c.counter = 100.0
    c._cumulative = lambda e: c.counter
    return c


def test_other_heat_samples_after_the_clock_goes_back():
    c = _extra()
    c._other_heat_kw(T0 + timedelta(hours=10))  # the clock ran ahead, then came back
    longest = 0
    for i in range(40):  # 20 minutes, 30 s steps, 0.25 kWh a step = 30 kW
        c.counter = 100.0 + i * 0.25
        kw = c._other_heat_kw(T0 + timedelta(seconds=30 * i))
        longest = max(longest, len(c._extra_samples))
    assert longest <= 41 and kw == pytest.approx(30.0, rel=0.05)  # not 0 for ten hours


@pytest.mark.parametrize("hours", [1, 24])
def test_other_heat_samples_stay_within_an_hour(hours):
    c = _extra()
    for i in range(hours * 120):
        c._other_heat_kw(T0 + timedelta(seconds=30 * i))
    assert len(c._extra_samples) <= 121
