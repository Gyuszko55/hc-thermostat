"""Central boiler instance: gathers the zone HC thermostats and switches the boiler (stage 3).

Each zone is an ordinary HC instance that only drives its own valve (a relay for a manifold actuator or a
zone valve) or its TRV (external thermostat). This instance reads their climate entities every 30 seconds:
a zone asks for heat when its hvac_action is "heating"; a TRV zone's valve counts as open at once, a relay
zone's after the configured opening time of a thermoelectric actuator – unless the zone names a valve
feedback entity (end switch or position): then that entity says whether the valve is open.

Modulating boiler (0.27.0): with a flow setpoint entity (number / input_number) the highest flow request of
the zones is written there while the boiler runs; when it stops, the entity's lowest value (the boiler relay
or OpenTherm heating-enable switch does the actual stop).

Weekly pump exercise (0.39.0): with a pump entity the pump runs alone once a week when it stood still for days; when
the pump last ran is kept over restarts (a store of its own), and no exercise starts in the first minutes after one.
"""

from __future__ import annotations

import math

from datetime import datetime, timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .calls import call_service  # 0.93.1: a time limit on every output write
from .const import CONF_BOILER, CONF_FLOW, CONF_MODE, CONF_PUMP, CONF_ZONES, DOMAIN, MODE_ACTIVE, MODE_SHADOW
from .core.output_guard import snap_number
from .core.central import CentralBoiler, CentralConfig, CentralDecision, ZoneState, feedback_open
from .executor import KeepAlive
from .failsafe import StepFailsafe
from .safety_hub import stop_held, sync_source_problem, sync_stop_unconfirmed

from .units import from_c

_LOGGER = logging.getLogger(__name__)
_INTERVAL = timedelta(seconds=30)
_SAVE_EVERY = timedelta(minutes=10)


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def read_zones(hass, zone_ids: list[str], valve_on: dict[str, datetime], now: datetime,
               valve_off: dict[str, datetime] | None = None,
               exercise_on: dict[str, datetime] | None = None, live: bool = False) -> list[ZoneState]:
    """Zone states from the zone thermostats; remembers when each zone's valve was switched on and off. 0.92.1 (audit
    HC-109): for a live boiler a zone in shadow mode asks for nothing – it does not open its own valve."""
    valve_off = {} if valve_off is None else valve_off
    zones = []
    for entity_id in zone_ids:
        state = hass.states.get(entity_id)
        if state is None or state.state in ("unavailable", "unknown"):
            valve_on.pop(entity_id, None)
            valve_off.pop(entity_id, None)
            if exercise_on is not None:
                exercise_on.pop(entity_id, None)
            zones.append(ZoneState(entity_id, False, fault=True))
            continue
        attrs = state.attributes
        wants = state.state != "off" and attrs.get("hvac_action") == "heating" \
            and not (live and attrs.get("hc_mode") == "shadow")
        if wants:
            valve_on.setdefault(entity_id, now)  # a valve that was still closing stays open for the pump
        elif valve_on.pop(entity_id, None) is not None:
            valve_off[entity_id] = now  # the valve starts closing now
        trv = attrs.get("control_type") == "external"
        exercise_since = None
        if exercise_on is not None:
            if attrs.get("valve_exercising"):
                exercise_since = exercise_on.setdefault(entity_id, now)  # its weekly valve exercise opens the valve
            else:
                exercise_on.pop(entity_id, None)
        feedback = None
        if fb_id := attrs.get("valve_feedback"):
            fb = hass.states.get(fb_id)
            feedback = feedback_open(fb.state, fb.attributes) if fb is not None else None
        demand = attrs.get("demand")
        request = attrs.get("flow_request")
        limit = attrs.get("flow_limit")
        zones.append(ZoneState(
            name=entity_id,
            wants_heat=wants,
            demand=float(demand) / 100 if _finite(demand) else (1.0 if wants else 0.0),
            valve_on_since=valve_on.get(entity_id),
            valve_open=feedback if feedback is not None else ((True if wants else None) if trv else None),
            fault=bool(attrs.get("fault")),
            valve_off_since=valve_off.get(entity_id),
            trv=trv,
            flow_request=float(request) if _finite(request) else None,  # 0.92.1 (audit HC-187): NaN / inf: no request
            exercise_since=exercise_since,
            flow_limit=float(limit) if _finite(limit) else None,
        ))
    return zones


class CentralCoordinator(DataUpdateCoordinator[CentralDecision]):
    def __init__(self, hass: HomeAssistant, entry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN}_central", update_interval=_INTERVAL)
        data = {**entry.data, **entry.options}
        self.conf = data
        self.mode = data.get(CONF_MODE, MODE_SHADOW)
        known = CentralConfig.__dataclass_fields__
        self.central = CentralBoiler(CentralConfig(**{k: v for k, v in data.items() if k in known and v is not None}))
        self._valve_on: dict[str, datetime] = {}
        self._exercise_on: dict[str, datetime] = {}  # zones in their weekly valve exercise (an open circuit)
        self._valve_off: dict[str, datetime] = {}
        self.keep_alive = KeepAlive(self.central.cfg.central_keep_alive_s)
        self.zones: list[ZoneState] = []
        self._last_flow: float | None = None
        self.central.has_pump = bool(data.get(CONF_PUMP))  # only a pump entity can be exercised (0.39.0)
        self._store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._started = dt_util.utcnow()
        self._last_save = self._started
        self._saved_run: datetime | None = None
        self.failsafe = StepFailsafe(hass, entry)  # 0.78.2: security review H2

    async def async_load(self) -> None:
        """When the pump last ran (pump exercise, 0.39.0)."""
        data = await self._store.async_load() or {}
        self.central.exercise.restore(data.get("pump_exercise") or {})
        self._saved_run = self.central.exercise.last_run
        # 0.92.1 (audit HC-117): the boiler's last switch comes back – its minimum on / off holds over a restart (the
        # clock check in the boiler's step rebases a time from the future)
        boiler = data.get("boiler") or {}
        try:
            if boiler.get("last_change"):
                self.central.output = bool(boiler.get("output"))
                self.central.last_change = datetime.fromisoformat(boiler["last_change"])
        except (TypeError, ValueError):
            pass
        self._saved_switch = (getattr(self.central, "output", None), getattr(self.central, "last_change", None))

    async def async_save(self) -> None:
        if getattr(self, "_store", None) is None:  # not set up (a bare coordinator in a test)
            return
        lc = getattr(self.central, "last_change", None)
        await self._store.async_save({"pump_exercise": self.central.exercise.state(),
                                      "boiler": {"output": bool(getattr(self.central, "output", False)),
                                                 "last_change": lc.isoformat() if lc else None}})
        self._saved_run = self.central.exercise.last_run
        self._saved_switch = (getattr(self.central, "output", None), lc)

    def plain_summary(self, language: str | None = None) -> dict | None:
        """0.87.0: "why heating / why not" in a few plain lines (core/summary_roles.py)."""
        from .plain import role_plain
        return role_plain(self, "central", language)

    def _pump_on(self) -> bool:
        pump = self.conf.get(CONF_PUMP)
        state = self.hass.states.get(pump) if pump else None
        return state is not None and state.state == "on"

    @property
    def is_shadow(self) -> bool:
        return self.mode == MODE_SHADOW

    async def _async_update_data(self) -> CentralDecision:
        now = dt_util.now()
        self.zones = read_zones(self.hass, list(self.conf.get(CONF_ZONES) or []), self._valve_on, now, self._valve_off,
                                self._exercise_on, live=self.mode == MODE_ACTIVE)
        uptime = (now - self._started).total_seconds()
        try:
            decision = self.central.step(now, self.zones, uptime_s=uptime, pump_on=self._pump_on())
        except Exception:
            # 0.78.2: a step that fails again and again must not leave the boiler on – from the FAILSAFE_AFTER-th
            # failure in a row the boiler is switched off and the flow setpoint goes to its lowest; the pump keeps
            # its last state (an overrun that was running carries the heat away)
            if not self.failsafe.failed():
                raise
            last = self.data
            decision = CentralDecision(now, False, "failsafe", pump=bool(last.pump) if last is not None else False,
                                       details={"failsafe": self.failsafe.errors})
        else:
            self.failsafe.ok()
        stop, by = stop_held(self.hass, now)
        if stop:
            # 0.78.2 (security review M3): the house's life-safety stop – the boiler off, the flow setpoint to its
            # lowest, also in shadow; the pump keeps the central's decision (an overrun carries the heat away)
            # 0.92.1 (audit HC-127): the boiler's own state goes off too – after the acknowledgement it starts again
            # only on a fresh demand and after its minimum off time, never on the minimum run of the burn before
            if getattr(self.central, "output", False):
                self.central.output, self.central.last_change = False, now
            decision = CentralDecision(now, False, "safety_stop", decision.asking, (), 0.0,
                                       {**(decision.details or {}), "safety_stop": by}, pump=decision.pump)
        self._switch_error = None
        if self.mode == MODE_ACTIVE or stop:
            await self._switch(decision.output, now)
            await self._switch_pump(decision.pump)
            await self._write_flow(decision.flow_setpoint)
        sync_stop_unconfirmed(self.hass, self.config_entry, stop, self.conf.get(CONF_BOILER), self)  # 0.92.1
        sync_source_problem(self.hass, self.config_entry, self.conf.get(CONF_BOILER), self._switch_error, self)
        last_run = self.central.exercise.last_run
        # the pump stopped (after the boiler or an exercise): save at once; while it runs every 10 minutes is enough
        switched = (getattr(self.central, "output", None), getattr(self.central, "last_change", None)) \
            != getattr(self, "_saved_switch", None)
        if switched or (last_run != self._saved_run and (not decision.pump or now - self._last_save >= _SAVE_EVERY)):
            self._last_save = now
            await self.async_save()  # 0.92.1: also at every boiler switch (HC-117)
        return decision

    async def _write_flow(self, value: float | None) -> None:
        """Modulating boiler: the flow setpoint (off: the entity's lowest value); tenths are not chased."""
        flow = self.conf.get(CONF_FLOW)
        state = self.hass.states.get(flow) if flow else None
        if state is None or state.state in ("unavailable", "unknown"):
            return
        if value is None:
            value = float(state.attributes.get("min", 0) or 0)
        else:  # 0.45.0: a flow setpoint number in °F gets °F
            value = from_c(value, state.attributes.get("unit_of_measurement"))
        value = snap_number(state.attributes, value)  # 0.93.1 (review): on the entity's step, as it will show it
        # 0.92.0 (audit HC-024): compared with what the entity shows now, not only with HC's last write – a setpoint
        # changed by hand or by the boiler is written back (tenths are still not chased)
        try:
            shown = float(state.state)
        except (TypeError, ValueError):
            shown = None
        if abs(value - (shown if shown is not None else (self._last_flow if self._last_flow is not None else value + 1))) < 0.5:
            self._last_flow = value
            return
        try:
            await call_service(self.hass, flow.split(".", 1)[0], "set_value", {"entity_id": flow, "value": value}, blocking=True)
            self._last_flow = value
            self.flow_error = None
        except Exception as err:  # A failed call must not stop the next decision.
            if getattr(self, "flow_error", None) is None:  # 0.92.0 (audit HC-025): once per failure streak
                _LOGGER.exception("Could not write the flow setpoint")
            self.flow_error = str(err)

    async def _switch_pump(self, on: bool) -> None:
        pump = self.conf.get(CONF_PUMP)
        state = self.hass.states.get(pump) if pump else None
        if state is None or state.state not in ("on", "off"):
            return
        want = "on" if on else "off"
        if state.state != want:
            try:
                await call_service(self.hass, "homeassistant", f"turn_{want}", {"entity_id": pump}, blocking=True)
            except Exception:  # A failed call must not stop the next decision.
                _LOGGER.exception("Could not switch the pump")

    async def _switch(self, on: bool, now: datetime) -> None:
        boiler = self.conf.get(CONF_BOILER)
        state = self.hass.states.get(boiler) if boiler else None
        if boiler and state is None:
            # 0.78.2 (security review): a boiler entity that is gone is said once (it was silent), not skipped quietly
            if not getattr(self, "_missing_said", False):
                self._missing_said = True
                _LOGGER.error("%s: the boiler's entity %s does not exist – HC cannot switch it", self.config_entry.title, boiler)
            self._switch_error = f"{boiler} does not exist"
            return
        self._missing_said = False
        if state is None or state.state not in ("on", "off"):
            # 0.92.1 (audit HC-172): an unavailable boiler cannot be switched – counted for its Repairs entry
            self._switch_error = f"{boiler} is {state.state}" if state is not None else None
            return
        self._switch_error = None
        want = "on" if on else "off"
        if state.state != want or (on and self.keep_alive.due(now)):
            try:
                await call_service(self.hass, "homeassistant", f"turn_{want}", {"entity_id": boiler}, blocking=True)
                if on:
                    self.keep_alive.sent(now)
            except Exception as err:  # A failed call must not stop the next decision.
                if getattr(self, "_src_streak", 0) == 0:  # 0.92.1: once per failure streak
                    _LOGGER.exception("Could not switch the boiler")
                self._switch_error = str(err) or type(err).__name__
