"""Buffer tank instance (0.33.0): charges the tank by its temperatures, optionally led by the zones' demand.

The zones are ordinary HC instances that switch their circuit pumps / valves from the tank; this instance only reads
whether any of them asks for heat (hvac_action "heating") and switches the heat source of the tank.

0.54.0: up to four tank thermometers (top, upper, lower, bottom) with their volume shares, the tank volume and an
optional existing charge percentage: stored heat, charge, the trend, and what each linked mixing circuit can still use
(core/stratified.py) – information only, the charging above still goes by the top and the bottom.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .calls import call_service  # 0.93.1: a time limit on every output write
from .const import (CONF_BOILER, CONF_BUFFER_BOTTOM, CONF_BUFFER_CHARGE, CONF_BUFFER_LOWER, CONF_BUFFER_TOP,
                    CONF_BUFFER_UPPER, CONF_MODE, CONF_ZONES, DOMAIN, MODE_ACTIVE, MODE_SHADOW)
from .core.buffer import BufferCharger, BufferConfig, BufferDecision, fresh
from .core.stratified import Stock, StockTrend, stock
from .failsafe import StepFailsafe
from .safety_hub import stop_held, sync_source_problem, sync_stop_unconfirmed

from .units import state_value_c

_LOGGER = logging.getLogger(__name__)
_INTERVAL = timedelta(seconds=30)


def _temp(hass, entity_id: str | None, now: datetime, max_age_s: float) -> float | None:
    """A tank temperature; None when missing, not a number, or older than max_age_s (a dead sensor keeps its value)."""
    state = hass.states.get(entity_id) if entity_id else None
    if state is None:
        return None  # no sensor (the bottom one is optional) or not loaded yet
    value = state_value_c(state)  # 0.45.0: a tank thermometer in °F is read in °C
    if value is None or not -20.0 <= value <= 110.0:
        return None  # 0.92.1 (audit HC-178): water in a tank is neither -40 nor 150 °C – a broken reading is no reading
    reported = getattr(state, "last_reported", None) or state.last_updated
    return fresh(value, (now - reported).total_seconds(), max_age_s)


def _percent(hass, entity_id: str | None, now: datetime, max_age_s: float) -> float | None:
    """An existing charge percentage of the tank (0.54.0), taken over unchanged; None when missing or stale."""
    state = hass.states.get(entity_id) if entity_id else None
    if state is None:
        return None
    try:
        value = float(state.state)
    except (TypeError, ValueError):
        return None
    if not -5 <= value <= 105:
        return None
    reported = getattr(state, "last_reported", None) or state.last_updated
    return fresh(value, (now - reported).total_seconds(), max_age_s)


def asking_zones(hass, zone_ids: list[str], live: bool = False) -> tuple:
    """0.92.1 (audit HC-109): a live tank does not charge for a zone in shadow mode – that zone only says what it
    would do; its own valve or pump is not switched."""
    out = []
    for entity_id in zone_ids:
        state = hass.states.get(entity_id)
        # 0.92.1 (audit HC-174): an unknown / unavailable zone asks for nothing, whatever its last attributes said
        if state is not None and state.state not in ("off", "unknown", "unavailable") \
                and state.attributes.get("hvac_action") == "heating" \
                and not (live and state.attributes.get("hc_mode") == "shadow"):
            out.append(entity_id)
    return tuple(out)


class BufferCoordinator(DataUpdateCoordinator[BufferDecision]):
    def __init__(self, hass: HomeAssistant, entry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN}_buffer", update_interval=_INTERVAL)
        data = {**entry.data, **entry.options}
        self.conf = data
        self.mode = data.get(CONF_MODE, MODE_SHADOW)
        known = BufferConfig.__dataclass_fields__
        self.buffer = BufferCharger(BufferConfig(**{k: v for k, v in data.items() if k in known and v is not None}))
        self._store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.stock: Stock | None = None  # 0.54.0: the stratified tank
        self.trend: dict = {}
        self._trend = StockTrend()
        self.failsafe = StepFailsafe(hass, entry)  # 0.78.2: security review H2

    def plain_summary(self, language: str | None = None) -> dict | None:
        """0.87.0: "why heating / why not" in a few plain lines (core/summary_roles.py)."""
        from .plain import role_plain
        return role_plain(self, "buffer", language)

    @property
    def is_shadow(self) -> bool:
        return self.mode == MODE_SHADOW

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.buffer.restore(data.get("buffer") or {})

    async def async_save(self) -> None:
        await self._store.async_save({"buffer": self.buffer.state()})

    async def _async_update_data(self) -> BufferDecision:
        now: datetime = dt_util.now()
        zones = list(self.conf.get(CONF_ZONES) or [])
        was = self.buffer.output
        max_age = self.buffer.cfg.buffer_sensor_max_age_s
        try:
            decision = self.buffer.step(now, _temp(self.hass, self.conf.get(CONF_BUFFER_TOP), now, max_age),
                                        _temp(self.hass, self.conf.get(CONF_BUFFER_BOTTOM), now, max_age),
                                        asking_zones(self.hass, zones, live=self.mode == MODE_ACTIVE), zones_given=bool(zones))
        except Exception:
            # 0.78.2: a step that fails again and again must not leave the heat source charging (its
            # buffer_max_charge_s lives inside the failing step) – from the FAILSAFE_AFTER-th failure in a row it is
            # switched off; the charger's own state follows, so a working step starts from "off"
            if not self.failsafe.failed():
                raise
            self.buffer._switch(now, False)
            decision = BufferDecision(now, False, "failsafe", details={"failsafe": self.failsafe.errors})
        else:
            self.failsafe.ok()
        stop, by = stop_held(self.hass, now)
        if stop:
            # 0.78.2 (security review M3): the house's life-safety stop – no charging, also in shadow
            self.buffer._switch(now, False)
            decision = BufferDecision(now, False, "safety_stop", decision.top, decision.bottom, decision.asking,
                                      {**(decision.details or {}), "safety_stop": by})
        self._update_stock(now, max_age)
        if decision.output != was or self.buffer.timed_out != getattr(self, "_saved_timed_out", None):
            await self.async_save()  # 0.92.1 (audit HC-175): a timeout flag that changed alone is saved too
            self._saved_timed_out = self.buffer.timed_out
        self._switch_error = None
        if self.mode == MODE_ACTIVE or stop:
            await self._switch(decision.output)
        sync_source_problem(self.hass, self.config_entry, self.conf.get(CONF_BOILER), self._switch_error, self)
        sync_stop_unconfirmed(self.hass, self.config_entry, stop, self.conf.get(CONF_BOILER), self)  # 0.92.1
        return decision

    def layer_entities(self) -> dict[str, str]:
        """Layer -> thermometer entity of the layers that have one (top first)."""
        keys = {"top": CONF_BUFFER_TOP, "upper": CONF_BUFFER_UPPER, "lower": CONF_BUFFER_LOWER, "bottom": CONF_BUFFER_BOTTOM}
        return {n: self.conf[k] for n, k in keys.items() if self.conf.get(k)}

    def _update_stock(self, now: datetime, max_age: float) -> None:
        """0.54.0: the stratified tank – information only, never switches anything."""
        try:
            ents = self.layer_entities()
            readings = {n: _temp(self.hass, e, now, max_age) for n, e in ents.items()}
            self.stock = stock(readings, list(ents), self.conf, _percent(self.hass, self.conf.get(CONF_BUFFER_CHARGE), now, max_age))
            self.trend = self._trend.add(now, self.stock)
        except Exception:  # information only: it must never stop the charging decision
            _LOGGER.exception("Could not work out the buffer's stock")

    def circuits(self) -> list:
        """The loaded mixing circuit instances linked to this tank (0.54.0)."""
        out = []
        for e in self.hass.config_entries.async_entries(DOMAIN):
            c = getattr(e, "runtime_data", None)
            if e.data.get("role") == "circuit" and c is not None and getattr(c, "conf", {}).get("circuit_buffer") == self.config_entry.entry_id:
                out.append((e, c))
        return out

    async def _switch(self, on: bool) -> None:
        source = self.conf.get(CONF_BOILER)
        state = self.hass.states.get(source) if source else None
        if source and state is None:
            # 0.78.2 (security review): a heat source entity that is gone is said once (it was silent)
            if not getattr(self, "_missing_said", False):
                self._missing_said = True
                _LOGGER.error("%s: the heat source's entity %s does not exist – HC cannot switch it", self.config_entry.title, source)
            self._switch_error = f"{source} does not exist"
            return
        self._missing_said = False
        if state is None or state.state not in ("on", "off"):
            self._switch_error = f"{source} is {state.state if state is not None else 'missing'}" if source else None
            return
        self._switch_error = None
        want = "on" if on else "off"
        if state.state != want:
            try:
                await call_service(self.hass, "homeassistant", f"turn_{want}", {"entity_id": source}, blocking=True)
            except Exception as err:  # A failed call must not stop the next decision.
                if getattr(self, "_src_streak", 0) == 0:
                    _LOGGER.exception("Could not switch the buffer's heat source")
                self._switch_error = str(err) or type(err).__name__
