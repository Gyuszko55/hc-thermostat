"""Heat pump coordination instance (0.55.0, shadow only): what a heat pump charging a buffer tank should get – the
ON/OFF request, the heat demand and a rarely changing flow target with the manual offset (core/hp_coord.py).

It reads the linked buffer instance (its stratified stock and trend, its mixing circuits and their given-out targets),
the outdoor thermometer, and optionally whether the heat pump runs now and a wood boiler signal.

0.56.0: in a supervised trial or in active mode it writes – the flow target (number / input_number / climate), then the
ON/OFF request (switch / input_boolean / climate hvac mode), and an optional heat demand signal – each output
through output_writer.py (one writer, conflict detection, grace after a start, keep-alive, pause switch). The unit's
own frost protection and the PLC's safety stay in charge.
"""

from __future__ import annotations

import math

from dataclasses import replace
from datetime import datetime, timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .buffer_coordinator import asking_zones
from .circuit_coordinator import read_outdoor
from .const import (CONF_SAFETY, CONF_HM_FLOW, CONF_HM_IN, CONF_HM_OUT, CONF_HP_POWER, CONF_HP_ENERGY, CONF_HM_COMPRESSOR, CONF_HP_TARGET_ROUND, CONF_HP_WATER_TEMP, CONF_HP_BUFFER, CONF_HP_DEMAND_OUT, CONF_HP_EXERCISE_OUT, CONF_HP_SUMMER_OUT, CONF_HP_RUNNING, CONF_HP_SWITCH, CONF_HP_TARGET_OUT, CONF_OUTDOOR,
                    CONF_WOOD, CONF_WOOD_TEMP, CONF_WRITE_CONFIRM, CONF_WRITE_KEEPALIVE, CONF_WRITE_RESTORE, CONF_WRITE_RESTORE_TRIES, CONF_ZONES, DOMAIN, WRITE_CONFIRM_DEFAULT)
from .core.heat_meter import HeatMeter, HeatMeterConfig, HmSample
from .core.hp_phases import PhaseMeter, PhSample  # 0.90.0
from .safety_hub import hub_of, stop_held
from .core.hp_coord import CircuitNeed, HeatPumpCoordinator, HpConfig, HpDecision, HpInputs
from .core.wood import WoodConfig, WoodDetector
from .units import state_value_c
from .failsafe import StepFailsafe
from .output_writer import OutputWriter, WriteControl

_LOGGER = logging.getLogger(__name__)
_INTERVAL = timedelta(seconds=30)
_ASK_FRESH_S = 90  # 0.57.0: a zone asked this recently = it asks now (the circuits run every 30 s)
_SAVE_EVERY = timedelta(minutes=10)
RUNNING_W = 100.0  # a power reading above this means the heat pump runs
# 0.57.1: a number means "runs" only with a unit HC understands; anything else is "not known" (None), so a kW, A or Hz
# reading is no longer taken as watts (which made the heat pump's own heat look like wood)
RUNNING_ABOVE = {"W": RUNNING_W, "kW": 0.1, "mW": RUNNING_W * 1000, "A": 0.5, "mA": 500.0, "Hz": 0.0, "rpm": 0.0,
                 "%": 0.0}
# 0.59.0: a measured number (power, current…) that says "runs" but has not been reported for this long is not trusted:
# a meter that stopped reporting at 1.5 kW must not keep the heat pump "running" (and wood looking impossible).
# A stale low reading stays "does not run" – a quiet meter at idle is normal.
RUNNING_MAX_AGE_S = 900.0
TARGET_TOL_C = 0.4  # 0.70.0: the unit's reported target may differ this much from the sent one (its own rounding)
TARGET_MISMATCH_S = 600.0  # 0.70.0: a larger difference lasting this long is a mismatch
STANDBY_W = 10.0  # 0.70.0: a power reading above this (and below the compressor's threshold): switched on, standing


def reading_age_s(state, now: datetime | None = None) -> float | None:
    """Seconds since the entity last reported (None: not known)."""
    reported = getattr(state, "last_reported", None) or getattr(state, "last_updated", None)
    if reported is None:
        return None
    try:
        return max(0.0, ((now or dt_util.utcnow()) - reported).total_seconds())
    except TypeError:
        return None


def run_state(hass, entity_id: str | None, now: datetime | None = None, running_w: float | None = None,
              standby_w: float | None = None) -> tuple[str, float | None]:
    """0.70.0: what the heat pump does – ("heating" | "standby" | "stopped" | "unknown", the power reading in W or None).
    heating: the compressor runs (above `hp_running_w`); standby: switched on but the compressor stands – a power reading
    between `hp_standby_w` and `hp_running_w` (frost protection, circulation, electronics), a climate on but idle, or a
    "standby" state; stopped: off / at about zero; unknown: no reading, or a "runs" reading not reported for
    RUNNING_MAX_AGE_S (a meter that went quiet must not keep the compressor running). A quiet low reading stays what it
    was (as since 0.59.0: a meter at idle is often silent) – its age is shown next to it."""
    state = hass.states.get(entity_id) if entity_id else None
    if state is None or state.state in ("unavailable", "unknown"):
        return "unknown", None
    domain = entity_id.split(".", 1)[0]
    if domain == "climate":
        action = state.attributes.get("hvac_action")
        updated = getattr(state, "last_updated", None)
        if action in ("heating", "preheating", "defrosting") and now is not None and updated is not None \
                and (now - updated).total_seconds() > 3600:
            return "unknown", None  # 0.92.1 (audit HC-180): a "heating" not refreshed for an hour is not believed
        if action in ("heating", "preheating", "defrosting"):
            return "heating", None
        if state.state == "off" or action == "off":
            return "stopped", None
        if action == "idle":
            return "standby", None
        return "unknown", None
    if state.state in ("on", "heat", "heating", "running", "true"):
        return "heating", None
    if state.state == "standby":
        return "standby", None
    if state.state in ("off", "idle", "false"):
        return "stopped", None
    try:
        value = float(state.state)
    except ValueError:
        return "unknown", None
    unit = str(state.attributes.get("unit_of_measurement") or "").strip()
    above = RUNNING_ABOVE.get(unit)
    to_w = {"W": 1.0, "kW": 1000.0, "mW": 0.001}.get(unit)
    if running_w is not None and to_w is not None:  # 0.69.0: the compressor's own power threshold
        above = running_w / to_w
    if above is None:
        return "unknown", None
    watts = None if to_w is None else round(value * to_w, 1)
    if value > above:
        result = "heating"
    elif to_w is not None and value * to_w > (STANDBY_W if standby_w is None else standby_w):
        result = "standby"
    else:
        result = "stopped"
    if result == "heating":
        age = reading_age_s(state, now)
        if age is not None and age > RUNNING_MAX_AGE_S:
            return "unknown", watts  # 0.59.0: an old "runs" reading – not known
    return result, watts


RUN_BOOL = {"heating": True, "standby": False, "stopped": False, "unknown": None}

# 0.75.0: the heat meter's readings
POWER_TO_W = {"W": 1.0, "kW": 1000.0, "mW": 0.001}
FLOW_TO_LMIN = {"": 1.0, "L/min": 1.0, "l/min": 1.0, "L/h": 1 / 60, "l/h": 1 / 60, "m³/h": 1000 / 60, "m3/h": 1000 / 60,
                "gal/min": 3.785411784}


def _fresh_state(hass, entity_id: str | None, now: datetime, max_age_s: float):
    state = hass.states.get(entity_id) if entity_id else None
    if state is None or state.state in ("unavailable", "unknown", None, ""):
        return None
    age = reading_age_s(state, now)
    if age is not None and age > max_age_s:
        return None  # stale: a value stuck at its last reading is not a measurement
    return state


def power_unit(hass, entity_id: str | None) -> bool:
    """Is this entity a power reading HC can convert to W (W / kW / mW)?"""
    state = hass.states.get(entity_id) if entity_id else None
    if state is None or not entity_id.startswith(("sensor.", "input_number.", "number.")):
        return False
    return str(state.attributes.get("unit_of_measurement") or "").strip() in POWER_TO_W


def read_energy_kwh(hass, entity_id: str | None) -> float | None:
    """0.90.0: an electricity counter in kWh (Wh / MWh converted). A counter reports only when it grows, so it is not
    judged by its age – only unavailable or not a number is None."""
    state = hass.states.get(entity_id) if entity_id else None
    if state is None or state.state in ("unavailable", "unknown", ""):
        return None
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    unit = str(state.attributes.get("unit_of_measurement") or "kWh").strip()
    if not math.isfinite(value):
        return None  # 0.92.1 (audit HC-185)
    return value / 1000 if unit == "Wh" else value * 1000 if unit == "MWh" else value


def read_power_w(hass, entity_id: str | None, now: datetime, max_age_s: float) -> float | None:
    state = _fresh_state(hass, entity_id, now, max_age_s)
    if state is None:
        return None
    to_w = POWER_TO_W.get(str(state.attributes.get("unit_of_measurement") or "").strip())
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    return None if to_w is None or not math.isfinite(value) else value * to_w  # 0.92.1 (HC-185): no inf


def read_compressor_active(hass, entity_id: str | None, now: datetime, max_age_s: float) -> bool | None:
    """Read a fresh compressor frequency (Hz): >0 = running; 0 = stopped; None = unknown."""
    state = _fresh_state(hass, entity_id, now, max_age_s)
    if state is None or str(state.attributes.get("unit_of_measurement") or "").strip() != "Hz":
        return None
    try:
        hz = float(state.state)
    except (TypeError, ValueError):
        return None
    return hz > 0 if 0 <= hz <= 500 else None


def read_flow_lmin(hass, entity_id: str | None, now: datetime, max_age_s: float) -> float | None:
    state = _fresh_state(hass, entity_id, now, max_age_s)
    if state is None:
        return None
    to = FLOW_TO_LMIN.get(str(state.attributes.get("unit_of_measurement") or "").strip())
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    return None if to is None or not math.isfinite(value) else value * to  # 0.92.1 (HC-185): no inf


def read_temp_c(hass, entity_id: str | None, now: datetime, max_age_s: float) -> float | None:
    state = _fresh_state(hass, entity_id, now, max_age_s)
    return None if state is None else state_value_c(state)


def on_state(hass, entity_id: str | None, now: datetime | None = None, running_w: float | None = None) -> bool | None:
    """True / False from a binary_sensor, switch, input_boolean, a climate's hvac_action or a number with a unit
    (power W / kW, current A, compressor Hz / rpm, modulation %); None when not given or not known."""
    return RUN_BOOL[run_state(hass, entity_id, now, running_w)[0]]


def _layers(stock) -> tuple:
    """0.65.0: the tank's layers for the demand-based charging: (name, °C, litres, measured), top first."""
    if stock is None:
        return ()
    vol = getattr(stock, "volume_l", None) or 0
    return tuple((l.name, l.temp, round(l.share * vol, 1) if vol else None, bool(l.measured))
                 for l in getattr(stock, "layers", ()) or ())


class HpCoordCoordinator(DataUpdateCoordinator[HpDecision]):
    def __init__(self, hass: HomeAssistant, entry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN}_hp_coord", update_interval=_INTERVAL)
        data = {**entry.data, **entry.options}
        self.conf = data
        self.write = WriteControl(hass, entry, data)  # 0.56.0
        self.mode = self.write.mode
        keep = float(data.get(CONF_WRITE_KEEPALIVE) or 0)
        confirm = data.get(CONF_WRITE_CONFIRM)
        confirm = float(WRITE_CONFIRM_DEFAULT if confirm is None else confirm)
        # 0.73.0: supervised restore of a lasting conflict (off by default)
        rs = {"restore_s": 60.0 * float(data.get(CONF_WRITE_RESTORE) or 0),
              "restore_tries": int(data.get(CONF_WRITE_RESTORE_TRIES) or 3)}
        self.out_target = OutputWriter(hass, data.get(CONF_HP_TARGET_OUT), keepalive_s=keep, confirm_s=confirm,
                                       round_mode=str(data.get(CONF_HP_TARGET_ROUND) or "device"), **rs)  # 0.64.0
        self.out_switch = OutputWriter(hass, data.get(CONF_HP_SWITCH), onoff=True, keepalive_s=keep, confirm_s=confirm, **rs)
        self.out_demand = OutputWriter(hass, data.get(CONF_HP_DEMAND_OUT), onoff=True, keepalive_s=keep, confirm_s=confirm, **rs)
        self.out_summer = OutputWriter(hass, data.get(CONF_HP_SUMMER_OUT), onoff=True, keepalive_s=keep, confirm_s=confirm, **rs)
        self.out_exercise = OutputWriter(hass, data.get(CONF_HP_EXERCISE_OUT), onoff=True, keepalive_s=keep, confirm_s=confirm, **rs)
        self._started = dt_util.now()
        self.hp = HeatPumpCoordinator(HpConfig.from_conf(data))
        self.wood = WoodDetector(WoodConfig.from_conf(data))  # 0.61.0: wood from the boiler's thermometer
        self.wood_temp: float | None = None
        self._mismatch_since: datetime | None = None  # 0.70.0
        self.offset: float | None = None  # the number entity's value (restored by it)
        self._store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._last_save = dt_util.now()
        # 0.75.0: the water-side heat meter – only with all three readings given (nothing changes without them)
        self.heat_meter = HeatMeter(HeatMeterConfig.from_conf(data)) \
            if all(data.get(k) for k in (CONF_HM_OUT, CONF_HM_IN, CONF_HM_FLOW)) else None
        # 0.90.0: the operating phases, the frost loss, the SPF and the tank balance (with the heat meter)
        self.phases = PhaseMeter(self.heat_meter.cfg.hm_max_gap_s) if self.heat_meter is not None else None
        # 0.77.0: the life-safety latch: the heat pump gets no ON and no heat demand while it holds
        hub = hub_of(hass)
        hub.watch(entry.entry_id, list(data.get(CONF_SAFETY) or []))
        self.safety = hub if data.get(CONF_SAFETY) else None
        self.failsafe = StepFailsafe(hass, entry)  # 0.78.2: security review H2

    def plain_summary(self, language: str | None = None) -> dict | None:
        """0.87.0: "why heating / why not" in a few plain lines (core/summary_roles.py)."""
        from .plain import role_plain
        return role_plain(self, "hp_coord", language)

    @property
    def is_shadow(self) -> bool:
        return not self.write.writing(dt_util.now())

    def power_entity(self) -> str | None:
        """0.75.0: the electric power for the COP – an own power sensor, else the "runs" signal when it is a power."""
        own = self.conf.get(CONF_HP_POWER)
        if own:
            return own
        run = self.conf.get(CONF_HP_RUNNING)
        return run if power_unit(self.hass, run) else None

    def heat_step(self, now: datetime) -> dict | None:
        """0.75.0: one heat meter reading (every 30 s with the coordination)."""
        hm = self.heat_meter
        if hm is None:
            return None
        age = hm.cfg.hm_max_age_s
        run = self.hass.states.get(self.conf.get(CONF_HP_RUNNING)) if self.conf.get(CONF_HP_RUNNING) else None
        busy = run is not None and run.entity_id.startswith("climate.") and run.attributes.get("hvac_action") == "defrosting"
        power = self.power_entity()
        # An explicitly configured Hz sensor wins. Without one, re-use the existing
        # HP running signal when it is expressed in Hz, otherwise gate by electric W.
        compressor = self.conf.get(CONF_HM_COMPRESSOR)
        if not compressor:
            run_eid = self.conf.get(CONF_HP_RUNNING)
            run_state_obj = self.hass.states.get(run_eid) if run_eid else None
            if run_state_obj is not None and str(run_state_obj.attributes.get("unit_of_measurement") or "").strip() == "Hz":
                compressor = run_eid
        t_out = read_temp_c(self.hass, self.conf.get(CONF_HM_OUT), now, age)
        t_in = read_temp_c(self.hass, self.conf.get(CONF_HM_IN), now, age)
        flow = read_flow_lmin(self.hass, self.conf.get(CONF_HM_FLOW), now, age)
        p_w = read_power_w(self.hass, power, now, age) if power else None
        hz = read_compressor_active(self.hass, compressor, now, age) if compressor else None
        hm.step(HmSample(now, t_out, t_in, flow, p_w, self.hp.cfg.hp_running_w, busy, power is not None,
                         compressor_active=hz, compressor_source=bool(compressor)))
        if getattr(self, "phases", None) is not None:  # 0.90.0
            buf = self.buffer_coordinator()
            stock = getattr(buf, "stock", None)
            self.phases.step(PhSample(now, flow, t_out, t_in, p_w, busy, hz, self.hp.cfg.hp_running_w,
                                      hm.cfg.hm_min_flow, hm.cfg.hm_factor, hm.total_kwh,
                                      read_energy_kwh(self.hass, self.conf.get(CONF_HP_ENERGY)),
                                      getattr(stock, "stored_kwh", None), hz_stale=bool(compressor) and hz is None))
        return HpCoordCoordinator.heat_info(self)  # explicit: the tests step a stand-in object

    def heat_info(self) -> dict | None:
        hm = self.heat_meter
        if hm is None:
            return None
        out = {**hm.info, "power_entity": self.power_entity(),
               "compressor_entity": self.conf.get(CONF_HM_COMPRESSOR), "scope": hm.cfg.hm_power_scope,
               "resolution": hm.cfg.hm_resolution}
        if getattr(self, "phases", None) is not None:  # 0.90.0
            out["phases"] = self.phases.info(hm.info.get("cop_today"), hm.info.get("cop_total"))
            out["energy_entity"] = self.conf.get(CONF_HP_ENERGY)
        return out

    def water_temp(self) -> float | None:
        """0.64.0: the heat pump's own water thermometer (shown on the chart next to the targets)."""
        eid = self.conf.get(CONF_HP_WATER_TEMP)
        state = self.hass.states.get(eid) if eid else None
        if state is None or state.state in ("unavailable", "unknown"):
            return None
        value = state_value_c(state)
        return None if value is None else round(value, 2)

    def outputs(self) -> dict:
        return {"target": self.out_target.info(), "switch": self.out_switch.info(), "demand": self.out_demand.info(),
                "summer": self.out_summer.info(), "exercise": self.out_exercise.info()}

    async def async_load(self) -> None:
        if self.safety is not None:
            await self.safety.async_load()
        data = await self._store.async_load() or {}
        self.hp.restore(data, dt_util.now())
        if self.heat_meter is not None:
            self.heat_meter.restore(data.get("heat_meter"))  # 0.75.0
        if getattr(self, "phases", None) is not None:
            self.phases.restore(data.get("hp_phases"))  # 0.90.0

    async def async_save(self) -> None:
        now = dt_util.now()
        self._last_save = now
        data = self.hp.state(now)
        if self.heat_meter is not None:
            data = {**data, "heat_meter": self.heat_meter.state()}
        if getattr(self, "phases", None) is not None:
            data = {**data, "hp_phases": self.phases.state()}
        await self._store.async_save(data)

    def buffer_coordinator(self):
        entry_id = self.conf.get(CONF_HP_BUFFER)
        entry = self.hass.config_entries.async_get_entry(entry_id) if entry_id else None
        c = getattr(entry, "runtime_data", None) if entry is not None else None
        return c if hasattr(c, "stock") else None

    def inputs(self, now: datetime) -> HpInputs:
        buf = self.buffer_coordinator()
        stock = getattr(buf, "stock", None)
        trend = getattr(buf, "trend", {}) or {}
        circuits, zones_asking, frost = [], False, 8.0
        if buf is not None:
            frost = buf.buffer.cfg.buffer_frost
            for e, cc in buf.circuits():
                d = cc.data
                if d is not None:
                    asked = [t for t in cc.circuit.last_ask.values() if (now - t).total_seconds() <= _ASK_FRESH_S]
                    circuits.append(CircuitNeed(e.title, d.demand,
                                                    # 0.64.0: the demanded target, never the tank-capped one
                                                    d.demand_target if d.demand_target is not None else d.target,
                                                    cc.circuit.cfg.circuit_margin, bool(asked)))
            if not circuits:  # no circuit linked: the buffer's own zones say whether heat is wanted
                zones_asking = bool(asking_zones(self.hass, list(buf.conf.get(CONF_ZONES) or []), live=self.mode != "shadow"))
        run = run_state(self.hass, self.conf.get(CONF_HP_RUNNING), now, self.hp.cfg.hp_running_w,
                        self.hp.cfg.hp_standby_w)  # 0.70.0
        return HpInputs(outdoor=read_outdoor(self.hass, self.conf.get(CONF_OUTDOOR), now),
                        top=stock.top if stock is not None else None,
                        charge=stock.charge if stock is not None else None,
                        trend_c_h=trend.get("c_per_h"), circuits=tuple(circuits), zones_asking=zones_asking,
                        frost_top=frost,
                        wood_signal=self._wood_signal(now),
                        hp_running=RUN_BOOL[run[0]], hp_state=run[0] if self.conf.get(CONF_HP_RUNNING) else None,
                        hp_power_w=run[1],
                        hp_running_age_s=self._running_age(now),
                        offset=self.offset,
                        layers=_layers(stock))

    def _wood_signal(self, now: datetime) -> bool | None:
        """The wood signal: a direct contact first; else (0.61.0) the wood boiler's thermometer by two thresholds."""
        if self.conf.get(CONF_WOOD):
            return on_state(self.hass, self.conf.get(CONF_WOOD), now)
        eid = self.conf.get(CONF_WOOD_TEMP)
        if not eid:
            return None
        state = self.hass.states.get(eid)
        temp = state_value_c(state) if state is not None and state.state not in ("unavailable", "unknown") else None
        if temp is not None:
            age = reading_age_s(state, now)
            if age is not None and age > 3600:  # a dead thermometer keeps its value: not trusted after an hour
                temp = None
        self.wood_temp = temp
        return self.wood.step(now, temp)

    def wood_info(self, now: datetime) -> dict:
        """0.61.0: where the wood signal comes from, for the info panel."""
        by = "signal" if self.conf.get(CONF_WOOD) else "temp" if self.conf.get(CONF_WOOD_TEMP) else None
        out = {"by": by}
        if by == "temp":
            cfg = self.wood.cfg
            out.update(temp=self.wood_temp, on_above=cfg.wood_on_above, off_below=cfg.wood_off_below,
                       confirm_s=cfg.wood_confirm_s, **self.wood.info(now))
        return out

    def _running_age(self, now: datetime) -> float | None:
        """0.59.0: how old the "runs" reading is (shown next to it)."""
        eid = self.conf.get(CONF_HP_RUNNING)
        state = self.hass.states.get(eid) if eid else None
        if state is None:
            return None
        age = reading_age_s(state, now)
        return None if age is None else round(age)

    async def _async_update_data(self) -> HpDecision:
        now = dt_util.now()
        was = (self.hp.enable, self.hp.heating, self.hp.cold_latched, self.hp.summer)
        # 0.78.2 (security review H1): the latch is read before the step, so a failing step cannot hide it
        stop = self._safety_held(now)
        try:
            decision = self.hp.step(now, self.inputs(now))
        except Exception:
            # 0.78.2: a step that fails again and again must not leave the heat pump on – from the FAILSAFE_AFTER-th
            # failure in a row: no ON, no heat demand, no exercise, the lowest flow target; summer mode stays as it
            # was. A held safety stop does not wait for that: its decision follows below from the first failure.
            if not self.failsafe.failed() and not stop:
                raise
            last = self.data
            decision = HpDecision(now, False, False, "failsafe", self.hp.cfg.hp_flow_min, None, "failsafe",
                                  summer=bool(last.summer) if last is not None else False,
                                  details={"failsafe": self.failsafe.errors})
        else:
            self.failsafe.ok()
        if stop:
            # 0.77.0: no ON, no heat demand, no exercise, the lowest target – the wired chain does the real stop
            # 0.92.1 (audit HC-127): its own enable goes off too – after the acknowledgement it starts again only on a
            # fresh demand and after its minimum off time
            if self.hp.enable:
                self.hp.enable, self.hp.last_change = False, now
            self.hp.heating = False
            decision = replace(decision, enable=False, heat_demand=False, exercise=False, reason="safety_stop",
                               target=self.hp.cfg.hp_flow_min,
                               details={**decision.details, "safety_stop": list(self._safety_by)})
        day = self.heat_meter.day if self.heat_meter is not None else None
        heat = self.heat_step(now)  # 0.75.0
        if heat is not None:
            decision.details["heat_meter"] = heat
        # 0.92.0 (audit HC-046): the outputs first, the state saved after them – a save never delays a stop
        save = was != (self.hp.enable, self.hp.heating, self.hp.cold_latched, self.hp.summer) \
            or decision.details.get("target_changed") or now - self._last_save >= _SAVE_EVERY \
            or (heat is not None and day != self.heat_meter.day)
        await self.write.tick(now)
        writing, up = self.write.writing(now), (now - self._started).total_seconds()
        # the target first, so an ON finds the right water asked for; then ON / OFF, then the demand signal
        # 0.78.2 (security review H1): the safety stop's OFF, no demand, no exercise and lowest target are forced –
        # shadow, an ended trial, paused writing, the grace after a start and a conflict do not hold them back
        for out, value, forced in ((self.out_target, decision.target, stop), (self.out_switch, decision.enable, stop),
                                   (self.out_demand, decision.heat_demand, stop),
                                   (self.out_summer, decision.summer, False),
                                   (self.out_exercise, decision.exercise, stop)):
            await out.apply(now, value, writing, up, force=forced)
            self.write.note_conflict(out)
        if save:
            await self.async_save()
        self._target_check(now, decision, writing)
        return decision

    def _safety_held(self, now: datetime) -> bool:
        """0.78.2: the life-safety latch holds (checking it may fail too – then what the latch last knew)."""
        # 0.78.2 (M3): its own latch, else the shared one
        held, self._safety_by = stop_held(self.hass, now, self.safety)
        return held

    def _target_check(self, now: datetime, d: HpDecision, writing: bool) -> None:
        """0.70.0 (a tester's request): does the heat pump use the target HC asks for? The worked-out (raw), the
        given-out and the really sent target next to what the unit reports back. While HC writes, a difference above
        TARGET_TOL_C lasting TARGET_MISMATCH_S is a mismatch (shown in amber on the diagram); in shadow the unit's own
        target is only shown – HC asks nothing then."""
        if not self.conf.get(CONF_HP_TARGET_OUT):
            return
        rep, sent = self.out_target.reported(), self.out_target.sent
        ask = sent if writing and sent is not None else d.target
        diff = None if rep is None or ask is None else round(rep - ask, 2)
        off = writing and diff is not None and abs(diff) > TARGET_TOL_C
        if not off:
            self._mismatch_since = None
        elif self._mismatch_since is None:
            self._mismatch_since = now
        lasting = off and (now - self._mismatch_since).total_seconds() >= TARGET_MISMATCH_S
        g = getattr(self.out_target, "guard", None)
        d.details["target_check"] = {"raw": d.raw, "given": d.target, "sent": sent if writing else None, "reported": rep,
                                     "diff": diff, "writing": writing, "mismatch": lasting,
                                     "mismatch_min": round((now - self._mismatch_since).total_seconds() / 60)
                                     if self._mismatch_since else None,
                                     # 0.73.0: the supervised restore of the target (None: off)
                                     "restore": {"status": self.out_target.status, "count": g.restore_count,
                                                 "tries": g.restore_tries, "failed": g.failed}
                                     if g is not None and g.restore_after_s > 0 else None}
