"""0.93.1: an external review of v0.93.0 – flow setpoints on the entity's step, the safety wake in the event loop, a
time limit on output writes."""

import asyncio
import importlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

PKG = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
sys.path.insert(0, str(PKG.parent))
model = importlib.import_module("hc_thermostat.core.model")
og = importlib.import_module("hc_thermostat.core.output_guard")
ex_mod = importlib.import_module("hc_thermostat.executor")
central = importlib.import_module("hc_thermostat.central_coordinator")
safety_hub = importlib.import_module("hc_thermostat.safety_hub")
calls_mod = importlib.import_module("hc_thermostat.calls")

T0 = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


def _st(eid, state, **attrs):
    return SimpleNamespace(entity_id=eid, state=state, attributes=attrs, last_changed=T0, last_updated=T0,
                           last_reported=T0)


def _flow_hass(st, device):
    """A number entity that holds what the device makes of the value (rounds or truncates to whole degrees)."""
    calls = []

    async def call(domain, service, data, blocking=False):
        calls.append(data["value"])
        st.state = str(device(data["value"]))
    hass = SimpleNamespace(states=SimpleNamespace(get={"number.flow": st}.get), services=SimpleNamespace(async_call=call),
                           data={})
    return hass, calls


def _decision(i, flow):
    return model.Decision(T0 + timedelta(seconds=30 * i), model.Reason.REGULATING, 21, 20, 5, output=True,
                          flow_setpoint=flow)


@pytest.mark.parametrize("target, device", [(45.5, round), (45.7, int), (45.3, round)])
def test_a_whole_degree_flow_is_written_once(target, device):
    st = _st("number.flow", "30", min=20, max=80, step=1)
    hass, calls = _flow_hass(st, device)
    ex = ex_mod.Executor(hass, "active", None, None, "number.flow")
    for i in range(20):
        asyncio.run(ex.apply(_decision(i, target)))
    assert len(calls) == 1, calls  # before 0.93.1: 20 writes for 45.5 / 45.7
    assert calls[0] == round(target)  # what the device can hold


def test_the_central_boiler_flow_is_snapped_too():
    st = _st("number.flow", "30", min=20, max=80, step=1)
    hass, calls = _flow_hass(st, round)
    c = object.__new__(central.CentralCoordinator)
    c.hass, c.conf, c._last_flow, c.flow_error = hass, {central.CONF_FLOW: "number.flow"}, None, None
    for _ in range(10):
        asyncio.run(c._write_flow(45.5))
    assert calls == [46.0]


def test_snap_number_keeps_a_fine_step_and_the_range():
    assert og.snap_number({"step": 0.5}, 45.3) == 45.5
    assert og.snap_number({}, 45.37) == 45.37  # no step: as it is
    assert og.snap_number({"step": 1, "min": 20, "max": 60}, 75.2) == 60


def test_the_safety_listener_runs_in_the_event_loop():
    from homeassistant.core import HassJob, HassJobType
    hub = object.__new__(safety_hub.SafetyHub)
    # unmarked, HA ran it in a worker thread, where hass.async_create_task fails: the wake was lost
    assert HassJob(hub._changed).job_type == HassJobType.Callback


def test_a_stuck_service_call_gives_up(monkeypatch):
    monkeypatch.setattr(calls_mod, "CALL_TIMEOUT_S", 0.05)

    async def stuck(*a, **k):
        await asyncio.sleep(3600)
    st = _st("switch.relay", "off")
    hass = SimpleNamespace(states=SimpleNamespace(get={"switch.relay": st}.get),
                           services=SimpleNamespace(async_call=stuck), data={})
    ex = ex_mod.Executor(hass, "active", "switch.relay", None)

    async def run():
        # the default is bound at definition: patch the call itself for the test's short limit
        orig = calls_mod.call_service

        async def short(*a, **k):
            k.setdefault("timeout", 0.05)
            return await orig(*a, **k)
        monkeypatch.setattr(ex_mod, "call_service", short)
        await asyncio.wait_for(ex.apply(_decision(0, None)), 2)
    asyncio.run(run())
    assert ex.failed == {"relay"}  # a failed write (fault sensor, Repairs), and the step went on


def test_every_output_write_has_the_limit():
    for f in ("executor.py", "output_writer.py", "central_coordinator.py", "buffer_coordinator.py", "coordinator.py"):
        assert ".services.async_call(" not in (PKG / f).read_text("utf-8"), f
