"""the sensors of the measurements (core/measures.py) – only the values HC works out itself.

Starts and run time today (the season in the attributes), COP (today; the week and the season in the attributes),
ΔT (flow − return), and the mould risk of a room with a humidity sensor (on the room's device; the house's, when the
instance itself has a humidity sensor). A reading HC only passes on (pressure, modulation…) gets no entity of its own:
it has one already, and the HC info panel shows it.
"""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfEnergy, UnitOfTime
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .core.drives import drive  # M2b
from .const import (CONF_ACTUATOR, CONF_FLAME, CONF_FLOW_TEMP, CONF_HEAT_ENERGY, CONF_HEAT_OUTPUT, CONF_HUMIDITY,
                    CONF_REFERENCE, CONF_RETURN, DOMAIN)
from .core.room_model import slugify
from .entity import HcEntity

RISKS = ["low", "moderate", "high"]
_RISK_WORD = {"hu": "Penész-kockázat", "en": "Mould risk"}


def counted(c) -> bool:
    return drive(c.cfg.control).own_demand and any(c.conf.get(k) for k in (CONF_ACTUATOR, CONF_FLAME, CONF_REFERENCE))


def measure_sensors(hass, entry, c) -> list:
    out: list = []
    if counted(c):
        out += [HcStartsToday(c), HcRunHoursToday(c)]
    if c.conf.get(CONF_HEAT_OUTPUT) and c.conf.get(CONF_HEAT_ENERGY):
        out.append(HcCop(c))
    if c.heat_energy_way() is not None:  # 0.115: the heating's use, heat and cost
        out += [HcHeatFuel(c), HcHeatEnergy(c)]
        if any(c.conf.get(k) for k in ("boiler_price_entity", "other_price_entity", "boiler_price", "other_price")):
            out.append(HcHeatCostToday(c))
    if c.conf.get(CONF_FLOW_TEMP) and c.conf.get(CONF_RETURN):
        out.append(HcDeltaT(c))
    risks: list = []
    try:
        specs, leading = c.room_specs()
    except Exception:
        specs, leading = [], None
    if isinstance(c.conf.get("rooms"), list) and c.conf.get("rooms"):
        from .rooms_ha import humidity_owner
        # a room whose sensors an earlier instance has too shows its risk there only
        risks = [RoomMouldRisk(c, s, s.key == leading) for s in specs
                 if s.humidity and humidity_owner(hass, entry.entry_id, s.humidity) is None]
    if c.conf.get(CONF_HUMIDITY) and not risks:
        out.append(HcMouldRisk(c))
    prefix = f"{entry.entry_id}_mould_"
    keep = {r.unique_id for r in risks}
    try:
        reg = er.async_get(hass)
        for e in list(er.async_entries_for_config_entry(reg, entry.entry_id)):
            if e.domain == "sensor" and (e.unique_id or "").startswith(prefix) and e.unique_id not in keep:
                reg.async_remove(e.entity_id)
    except Exception:
        pass
    return out + risks


def _m(c) -> dict:
    return getattr(c, "measures", None) or {}


class HcStartsToday(HcEntity, SensorEntity):
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_icon = "mdi:fire-circle"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "starts_today")

    @property
    def native_value(self):
        runs = _m(self.coordinator).get("runs")
        return runs["starts_today"] if runs else None

    @property
    def extra_state_attributes(self) -> dict:
        runs = _m(self.coordinator).get("runs") or {}
        out = {k: runs[k] for k in ("starts_24h", "starts_week", "starts_season", "starts_last_hour", "season_from") if k in runs}
        sw = _m(self.coordinator).get("switches_24h")
        if sw is not None:
            out["commanded_on_24h"] = sw  # the commanded ON switches in the last 24 h (the log)
        return out


class HcRunHoursToday(HcEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:timer-outline"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "run_hours_today")

    @property
    def native_value(self):
        runs = _m(self.coordinator).get("runs")
        return runs["hours_today"] if runs else None

    @property
    def extra_state_attributes(self) -> dict:
        runs = _m(self.coordinator).get("runs") or {}
        return {k: runs[k] for k in ("hours_week", "hours_season", "season_from") if k in runs}


class HcCop(HcEntity, SensorEntity):
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:heat-pump-outline"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "cop")

    @property
    def native_value(self):
        cop = _m(self.coordinator).get("cop")
        return cop.get("cop_today") if cop else None

    @property
    def extra_state_attributes(self) -> dict:
        return dict(_m(self.coordinator).get("cop") or {})


class HcDeltaT(HcEntity, SensorEntity):
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "°C"
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:thermometer-chevron-down"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "delta_t")

    @property
    def native_value(self):
        return _m(self.coordinator).get("delta_t")

    @property
    def extra_state_attributes(self) -> dict:
        m = _m(self.coordinator)
        return {k: m[k] for k in ("flow_temp", "return_temp") if k in m}


class HcMouldRisk(HcEntity, SensorEntity):
    """The instance's own humidity sensor: the mould risk of its room."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = RISKS
    _attr_icon = "mdi:water-percent-alert"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "mould_risk")

    @property
    def native_value(self):
        return (self.coordinator.mould_risk("_house") or {}).get("risk")

    @property
    def extra_state_attributes(self) -> dict:
        h = self.coordinator.mould_risk("_house") or {}
        return {"humidity": h.get("value"), "dew_point": h.get("dew_point"), **_surface_attrs(h)}


class RoomMouldRisk(CoordinatorEntity, SensorEntity):
    """A room's mould risk, on the room's device (the leading room's on the instance's)."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = RISKS
    _attr_icon = "mdi:water-percent-alert"
    _attr_translation_key = "room_mould_risk"

    def __init__(self, coordinator, spec, leading: bool) -> None:
        super().__init__(coordinator)
        from .climate import room_title, room_unique_id, via_for
        entry, hass = coordinator.config_entry, coordinator.hass
        lang = "hu" if str(getattr(getattr(hass, "config", None), "language", "") or "").startswith("hu") else "en"
        title = room_title(hass, spec)
        self._key = spec.key
        self._attr_unique_id = f"{entry.entry_id}_mould_{spec.key}"
        word = _RISK_WORD[lang]
        self._attr_name = f"{title} {word.lower()}" if leading else word
        self.entity_id = f"sensor.{slugify(title)}_{slugify(word)}_hc"
        if leading:
            self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name=entry.title,
                                                manufacturer="HC Thermostat", model="Heat Conductor")
        else:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, room_unique_id(entry.entry_id, spec.key))}, name=f"{title} HC",
                manufacturer="HC Thermostat", model="HC room", **via_for(hass, entry))

    @property
    def native_value(self):
        return (self.coordinator.mould_risk(self._key) or {}).get("risk")

    @property
    def extra_state_attributes(self) -> dict:
        h = self.coordinator.mould_risk(self._key) or {}
        return {"humidity": h.get("value"), "dew_point": h.get("dew_point"), **_surface_attrs(h), "hc_room": self._key}


def _surface_attrs(h: dict) -> dict:
    """the coldest surface – its temperature and humidity, and the highest room humidity without mould."""
    return {k: h.get(k) for k in ("surface_temp", "surface_rh", "rh_limit", "frsi")}


# --- 0.115: what the heating used and cost (core/heat_energy.py) -------------------------------------------------------

def _he(c) -> dict:
    return _m(c).get("heat_energy") or {}


_HOW = ("how",)


class HcHeatFuel(HcEntity, SensorEntity):
    """the heat source's use since HC counts it, in the unit it is paid in (m³ of gas, kWh…): a meter for the
    Energy dashboard and for Rezsikövető (the heating's share of the bill)."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:fire"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "heat_fuel")
        unit = coordinator.heat_energy_unit()
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = {"m³": SensorDeviceClass.GAS, "kWh": SensorDeviceClass.ENERGY}.get(unit)
        if unit == "m³":
            from homeassistant.const import UnitOfVolume
            self._attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS

    @property
    def native_value(self):
        he = _he(self.coordinator)
        return he.get("fuel_total") if he else None

    @property
    def extra_state_attributes(self) -> dict:
        he = _he(self.coordinator)
        return {k: he[k] for k in ("fuel_today", "fuel_month", "how") if k in he}


class HcHeatEnergy(HcEntity, SensorEntity):
    """the heat the heating gave (kWh) since HC counts it – the use × the energy factor (or the COP)."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:radiator"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "heat_energy")

    @property
    def native_value(self):
        he = _he(self.coordinator)
        return he.get("heat_total_kwh") if he else None

    @property
    def extra_state_attributes(self) -> dict:
        he = _he(self.coordinator)
        return {k: he[k] for k in ("heat_today_kwh", "heat_month_kwh", "how") if k in he}


class HcHeatCostToday(HcEntity, SensorEntity):
    """what the heating cost today, at the price of each moment (an allowance used up shows at once); the month and
    the total in the attributes. Starts from zero every day."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 0
    _attr_icon = "mdi:cash"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "heat_cost_today")
        self._attr_native_unit_of_measurement = coordinator.hass.config.currency

    @property
    def native_value(self):
        he = _he(self.coordinator)
        return he.get("cost_today") if he else None

    @property
    def extra_state_attributes(self) -> dict:
        he = _he(self.coordinator)
        return {"month": he.get("cost_month"), "total": he.get("cost_total"), "how": he.get("how")} if he else {}
