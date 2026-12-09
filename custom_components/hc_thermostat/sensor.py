"""The decision with its reason, the demand and the shadow comparison."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfEnergy, UnitOfPower

from .core.drives import drive  # 0.104.0 (M2b)
from .const import CONF_BOILER_LIMIT, CONF_OTHER_LIMIT, CONF_ROLE, CONF_ROOM_TRVS, CONF_ROOMS, DOMAIN
from .core.cost import ADVICE_TEXT
from .core.messages import explain
from .core.boiler_health import STATES as HEALTH_STATES
from .core.learning import band
from .core.model import Reason
from .entity import HcEntity
from .room_groups import RoomTemperatureGroup, groups_of, remove_old_groups
from .measure_entities import measure_sensors
from .plain import SUMMARY_KEYS, _summary_attrs  # 0.84.0 / 0.87.0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    if not hass.data.get(f"{DOMAIN}_view_api"):  # 0.106.0 (M4a): the panel's state API, from the display itself
        hass.data[f"{DOMAIN}_view_api"] = True
        from .view_ha import async_setup_view
        async_setup_view(hass)
    if entry.data.get(CONF_ROLE) == "lite":  # 0.79.2
        from .lite import async_setup_sensor
        await async_setup_sensor(hass, entry, async_add_entities)
        return
    c = entry.runtime_data
    if entry.data.get(CONF_ROLE) == "central":
        async_add_entities([HcCentralDecision(c)])
        return
    if entry.data.get(CONF_ROLE) == "buffer":
        extra = [HcBufferCharge(c), HcBufferTrend(c)]  # 0.54.0
        if float(c.conf.get("buffer_volume_l") or 0) > 0:
            extra.append(HcBufferStored(c))
        async_add_entities([HcBufferDecision(c), *extra])
        return
    if entry.data.get(CONF_ROLE) == "circuit":  # 0.54.0
        async_add_entities([HcCircuitTarget(c), HcCircuitRaw(c)])
        return
    if entry.data.get(CONF_ROLE) == "hp_coord":  # 0.55.0
        hp = [HcHpDecision(c), HcHpTarget(c), HcHpRaw(c)]
        if getattr(c, "heat_meter", None) is not None:  # 0.75.0: the water-side heat meter and the COP
            hp += [HcHmPower(c), HcHmEnergy(c), HcHmEnergyToday(c), HcHpCop(c), HcHpCopToday(c),
                   HcHpPhase(c), HcHpFrostLossToday(c), HcHpSpf(c)]  # 0.90.0
        async_add_entities(hp)
        return
    entities = [HcDecision(c), HcHeatNeed(c), HcHeatLoss(c), HcSourceAdvice(c)]
    if getattr(c, "ai", None) is not None and c.ai.ai_entity:
        entities.append(HcAiReport(c))  # 0.71.0
    if drive(c.cfg.control).own_demand:  # 0.81.0: TRV heads only – no demand of its own
        entities += [HcDemandPercent(c), HcAgreement(c), HcLearned(c)]
        if drive(c.cfg.control).relay:
            entities.append(HcTimeConstant(c))  # 0.50.0
        # these three are back under the regulator's own branch – since 0.51.2 they were (by a slip of the
        # indentation) only made when the floor area was given
        if c.conf.get("heat_source") != "external_heat":  # 0.47.0: no burner of its own to watch
            entities.append(HcBoilerHealth(c))
        if drive(c.cfg.control).flow:
            entities.append(HcFlowSetpoint(c))
        if c.cfg.shadow_regulator:
            entities.append(HcShadowRegulator(c))
    if getattr(c, "guard", None) is not None:
        entities.append(HcGuard(c))  # 0.76.0
    if c.cfg.house_area_m2 > 0:
        entities.append(HcEnergyRating(c))  # 0.51.0
    if c.conf.get(CONF_ROOMS) or c.conf.get(CONF_ROOM_TRVS):
        entities.append(HcRooms(c))
    # 0.46.0: a room with two or more thermometers gets its group (the mean HC regulates by)
    groups = [RoomTemperatureGroup(c, s) for s, _ in groups_of(c, ("temperature",))]
    remove_old_groups(hass, entry, "sensor", {g.unique_id for g in groups})
    entities += measure_sensors(hass, entry, c)  # 0.48.0: starts, run time, COP, ΔT, mould risk
    async_add_entities(entities + groups)


class HcDecision(HcEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [r.value for r in Reason]
    # 0.45.0: the last 20 decisions are in the state (cards read them there) – not again in the history every 30 s
    _unrecorded_attributes = frozenset({"log", *SUMMARY_KEYS})  # 0.84.0: the summary changes often

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "decision")

    @property
    def native_value(self) -> str:
        return self.coordinator.data.reason.value

    @property
    def extra_state_attributes(self) -> dict:
        c, d = self.coordinator, self.coordinator.data
        return {
            "explanation": explain(d, c.hass.config.language, c.room_wording),
            **_summary_attrs(c),  # 0.84.0: "why heating / why not" in plain words
            "mode": c.mode,
            "target": d.target,
            "indoor": d.indoor,
            "outdoor": d.outdoor,
            "limited_by": d.limited_by,
            "actual_heating": c.actual,
            "log": list(c.log)[-20:],
            # 0.51.1: since when a sensor (or HC itself) has been reported as a problem – None: all is well
            "degraded_since": c.degraded_since.isoformat() if getattr(c, "degraded_since", None) else None,
            **({"ac": {k: d.details.get(k) for k in ("ac_mode", "aim", "setpoint", "offset", "integral", "unit_temp", "assist")}}
               if d.details and "setpoint" in d.details else {}),
        }


class HcHeatNeed(HcEntity, SensorEntity):
    """What the house loses now at the target temperature: the heating has to replace this."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.KILO_WATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "heat_need")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.heat_need_kw

    @property
    def extra_state_attributes(self) -> dict:
        c, d = self.coordinator, self.coordinator.data
        return {
            "zone_configured": c.zone.get("configured", False),
            "zone_coupled": c.zone.get("coupled", False),
            "zone_door_open": c.zone.get("door_open", False),
            "zone_temp": c.zone.get("temp"),
            "extra_source_kw": round(c.extra_kw, 2),
            "other_sources_kw": round(d.other_heat_kw, 2),
            "boiler_share_kw": None if d.heat_need_kw is None else round(max(d.heat_need_kw - d.other_heat_kw, 0.0), 2),
            # 0.65.1: why there is no value yet (shown translated in the entity's attributes)
            "status": "ok" if d.heat_need_kw is not None else "learning",
        }


class HcHeatLoss(HcEntity, SensorEntity):
    """Learned loss factor of the house."""

    _attr_native_unit_of_measurement = "W/K"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "heat_loss")
        self._attr_entity_category = EntityCategory.DIAGNOSTIC  # 0.66.0: not for everyday use

    @property
    def native_value(self) -> float | None:
        loss = self.coordinator.data.loss_kw_per_k
        return None if loss is None else loss * 1000

    @property
    def extra_state_attributes(self) -> dict:
        need, cfg = self.coordinator.supervisor.heat_need, self.coordinator.cfg
        fit = need.fit()
        ratio = need.ratio_kw_per_k
        balance = need.balance_point(cfg.target_home)
        return {"days_learned": len(need.samples),
                # 0.50.0: the house model – loss factor (slope) and free heat; where the value comes from
                "source": need.source, "free_heat_kw": round(need.gains_kw, 2),
                "balance_point": None if balance is None else round(balance, 1),
                "fit_w_k": None if fit is None else round(fit["loss"] * 1000, 1),
                "fit_free_heat_kw": None if fit is None else round(fit["gains"], 2),
                "fit_r": None if fit is None else round(fit["r"], 2),
                "ratio_w_k": None if ratio is None else round(ratio * 1000, 1),
                "manual_w_k": round(need.manual_loss * 1000, 1) if need.manual_loss else None,
                "since": need.since,
                # 0.65.1: learning (no value yet: heating days are needed, or give it by hand) / manual / learned
                "status": "learning" if self.native_value is None else ("manual" if need.source == "manual" else "learned")}


class HcEnergyRating(HcEntity, SensorEntity):
    """0.51.0: an estimate of the energy rating by the 9/2023 ÉKM scale, from the learned house model."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["A+++", "A++", "A+", "A", "B", "C", "D", "E", "F", "G", "H", "I"]
    _attr_icon = "mdi:home-lightning-bolt-outline"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "energy_rating")

    @property
    def native_value(self):
        r = self.coordinator.energy_rating()
        return r["grade"] if r else None

    @property
    def extra_state_attributes(self) -> dict:
        r = self.coordinator.energy_rating() or {}
        return {"ep_kwh_m2": r.get("ep"), "percent_of_a": r.get("percent"), "ep_low": r.get("ep_low"),
                "ep_high": r.get("ep_high"), "grade_low": r.get("grade_low"), "grade_high": r.get("grade_high"),
                "heat_kwh_year": r.get("heat_kwh"), "final_kwh_year": r.get("final_kwh"),
                "primary_factor": r.get("primary_factor"), "climate": r.get("climate"),
                "measured_days": r.get("measured_days"), "area_m2": r.get("area_m2"),
                # 0.93.0: the envelope alone and the design heat load
                "envelope_kwh_m2": r.get("envelope_kwh_m2"), "envelope_grade": r.get("envelope_grade"),
                "system_share_pct": r.get("system_share_pct"), "design_kw": r.get("design_kw"),
                "design_outdoor": r.get("design_outdoor"),
                "estimate": True}


class HcTimeConstant(HcEntity, SensorEntity):
    """0.50.0: the time constant of the house (thermal inertia), hours."""

    _attr_native_unit_of_measurement = "h"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0
    _attr_icon = "mdi:home-clock-outline"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "time_constant")
        self._attr_entity_category = EntityCategory.DIAGNOSTIC  # 0.66.0: not for everyday use

    @property
    def native_value(self) -> float | None:
        return self.coordinator.supervisor.tau.tau_h

    @property
    def extra_state_attributes(self) -> dict:
        sup = self.coordinator.supervisor
        tau, loss = sup.tau.tau_h, sup.heat_need.loss_kw_per_k
        return {"source": sup.tau.source, "stretches": len(sup.tau.samples),
                "learned_h": sup.tau.learned_h, "manual_h": sup.tau.manual or None,
                # heat stored per degree: τ × H
                "capacity_kwh_per_k": None if tau is None or loss is None else round(tau * loss, 1),
                "optimal_start": sup.early_start is not None,
                # 0.65.1: learning (cool-down stretches with the heating off are needed, or give it by hand)
                "status": "learning" if tau is None else ("manual" if sup.tau.source == "manual" else "learned")}


class HcSourceAdvice(HcEntity, SensorEntity):
    """Which source gives the cheaper heat now. Advice only, it switches nothing."""

    _attr_device_class = SensorDeviceClass.ENUM
    # 0.65.1: "no_data" instead of "unknown" – HA shows the state "unknown" as plain "Unknown", not our text
    _attr_options = [k for k in ADVICE_TEXT if k != "unknown"] + ["no_data"]

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "source_advice")
        self._attr_entity_category = EntityCategory.DIAGNOSTIC  # 0.66.0
        # 0.66.0: without any price it has nothing to say – new installs get it switched off (it can be switched on)
        conf = coordinator.conf
        self._attr_entity_registry_enabled_default = any(conf.get(k) for k in (
            "boiler_price_entity", "other_price_entity", "boiler_price", "other_price"))

    @property
    def native_value(self) -> str:
        advice = self.coordinator.cost.advice
        return "no_data" if advice == "unknown" else advice

    @property
    def extra_state_attributes(self) -> dict:
        c, a = self.coordinator, self.coordinator.cost
        lang = "hu" if c.hass.config.language.startswith("hu") else "en"
        boiler_left, boiler_unit = c.allowance(CONF_BOILER_LIMIT)
        other_left, other_unit = c.allowance(CONF_OTHER_LIMIT)
        return {
            "explanation": ADVICE_TEXT[a.advice][lang],
            "boiler_cost_per_kwh": a.boiler_cost,
            "other_cost_per_kwh": a.other_cost,
            "cop": a.cop,
            "breakeven_outdoor": a.breakeven_outdoor,
            "other_always_cheaper": a.other_always,
            "saving_per_hour": a.saving_per_hour,
            "boiler_allowance_left": boiler_left,
            "boiler_allowance_unit": boiler_unit,
            "other_allowance_left": other_left,
            "other_allowance_unit": other_unit,
        }


class HcDemandPercent(HcEntity, SensorEntity):
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "demand")

    @property
    def native_value(self) -> int:
        return round(self.coordinator.data.demand * 100)


class HcAgreement(HcEntity, SensorEntity):
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "agreement")
        self._attr_entity_category = EntityCategory.DIAGNOSTIC  # 0.66.0: not for everyday use

    @property
    def native_value(self) -> float | None:
        return self.coordinator.agreement_percent


class HcLearned(HcEntity, SensorEntity):
    """What the supervisor learned about this house; the state is the after-heat for today's outdoor band."""

    _attr_native_unit_of_measurement = "°C"
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:school-outline"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "learned")
        self._attr_entity_category = EntityCategory.DIAGNOSTIC  # 0.66.0: not for everyday use

    @property
    def native_value(self) -> float:
        return self.coordinator.supervisor.learner.afterheat(self.coordinator.data.outdoor)

    @property
    def extra_state_attributes(self) -> dict:
        learner = self.coordinator.supervisor.learner
        learned = learner.learned
        return {
            "learning_enabled": bool(self.coordinator.cfg.learning_enabled),
            "outdoor_band": band(self.coordinator.data.outdoor),
            "afterheat": learned.afterheat,
            "minutes_per_degree": learned.minutes_per_degree,
            "trim": learner.trim,
            "tpi_coef_int": learner.tpi_coef_int,
            "tpi_offset_percent": round(learner.tpi_offset * 100, 1),
            "boosts_learned": learned.boosts,
            "days_learned": learned.days,
            "last_boost": learned.last_boost,
        }


class HcBoilerHealth(HcEntity, SensorEntity):
    """Boiler health from the relay and the power draw: ok, no_data, no_response, no_flame, heating_fault, short_cycling."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = HEALTH_STATES
    _attr_icon = "mdi:water-boiler"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "boiler_health")

    @property
    def native_value(self) -> str:
        return self.coordinator.health.state

    @property
    def extra_state_attributes(self) -> dict:
        return self.coordinator.health.attributes()


class HcShadowRegulator(HcEntity, SensorEntity):
    """The other regulator (PID next to TPI): what it would ask for; it switches nothing."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:chart-bell-curve-cumulative"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "shadow_regulator")

    @property
    def native_value(self) -> float | None:
        shadow = self.coordinator.data.shadow
        return round(shadow["demand"] * 100) if shadow else None

    @property
    def extra_state_attributes(self) -> dict:
        shadow = self.coordinator.data.shadow or {}
        stats = self.coordinator.supervisor.shadow_stats
        return {
            "control": shadow.get("control"),
            "would_heat": shadow.get("output"),
            "integral": shadow.get("integral"),
            "today_shadow_min": round(stats["shadow_on_s"] / 60),
            "today_live_min": round(stats["live_on_s"] / 60),
            "yesterday": stats.get("yesterday"),
        }


class HcFlowSetpoint(HcEntity, SensorEntity):
    """Heating curve (EXPERIMENTAL): the flow temperature asked for; none while the heat source is off."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = "°C"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:thermometer-water"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "flow_setpoint")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.flow_setpoint

    @property
    def extra_state_attributes(self) -> dict:
        sup = self.coordinator.supervisor
        d = self.coordinator.data
        return {"experimental": True, "curve_only": round(sup.curve.base(d.target, d.outdoor), 1) if d.outdoor is not None else None,
                "room_integral": round(sup.curve.integral, 2)}


class HcBufferDecision(HcEntity, SensorEntity):
    """Buffer tank (0.33.0): whether the heat source charges the tank, and why."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["charging", "full", "ready", "waiting_demand", "min_off", "frost", "no_sensor", "max_charge", "failsafe", "safety_stop"]
    _attr_icon = "mdi:storage-tank"

    _unrecorded_attributes = frozenset(SUMMARY_KEYS)  # 0.87.0: the plain summary changes often

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "buffer_decision")

    @property
    def native_value(self) -> str:
        return self.coordinator.data.reason

    @property
    def extra_state_attributes(self) -> dict:
        d = self.coordinator.data
        return {"mode": self.coordinator.mode, "source": d.output, "top": d.top, "bottom": d.bottom,
                "asking": list(d.asking), **d.details, **_summary_attrs(self.coordinator)}  # 0.87.0


def _layers(c) -> dict:
    s = c.stock
    if s is None:
        return {}
    return {"layers": {l.name: {"temp": l.temp, "share": round(100 * l.share, 1), "measured": l.measured} for l in s.layers},
            "estimated": s.estimated, "mean": s.mean, "base_temp": s.base, "full_temp": s.full}


def _circuits(c) -> dict:
    out = {}
    for e, cc in c.circuits():
        d = cc.data
        out[e.title] = {"target": d.target if d else None, **{k: v for k, v in (cc.usable or {}).items() if k != "flow"}}
    return {"circuits": out} if out else {}


class HcBufferCharge(HcEntity, SensorEntity):
    """0.54.0: the tank's charge (%) – an existing percentage sensor taken over unchanged, else worked out from the
    layers; the method says which. Also the layers and what each linked circuit can use."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:storage-tank-outline"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "buffer_charge")

    @property
    def native_value(self) -> float | None:
        s = self.coordinator.stock
        return s.charge if s is not None else None

    @property
    def extra_state_attributes(self) -> dict:
        s = self.coordinator.stock
        if s is None:
            return {}
        return {"method": s.charge_method, "charge_layers": s.charge_layers, **_layers(self.coordinator),
                **_circuits(self.coordinator)}


class HcBufferStored(HcEntity, SensorEntity):
    """0.54.0: heat stored in the tank above the base temperature (kWh, estimated from the layers)."""

    _attr_device_class = SensorDeviceClass.ENERGY_STORAGE
    _attr_native_unit_of_measurement = "kWh"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "buffer_stored")

    @property
    def native_value(self) -> float | None:
        s = self.coordinator.stock
        return s.stored_kwh if s is not None else None

    @property
    def extra_state_attributes(self) -> dict:
        s = self.coordinator.stock
        if s is None:
            return {}
        return {"capacity_kwh": s.capacity_kwh, "volume_l": s.volume_l, "base_temp": s.base, "estimate": True,
                **_circuits(self.coordinator)}


class HcBufferTrend(HcEntity, SensorEntity):
    """0.54.0: charging, emptying or steady over the last half hour."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["charging", "emptying", "steady"]
    _attr_icon = "mdi:chart-line"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "buffer_trend")

    @property
    def native_value(self) -> str | None:
        return self.coordinator.trend.get("state")

    @property
    def extra_state_attributes(self) -> dict:
        t = self.coordinator.trend
        return {"kwh_per_h": t.get("kwh_per_h"), "c_per_h": t.get("c_per_h")}


class HcCircuitTarget(HcEntity, SensorEntity):
    """Mixing circuit (0.54.0, shadow): the flow target given out – it changes only now and then; the raw target, why a
    change is held back and when the next one may come are in the attributes."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = "°C"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:thermometer-water"

    _unrecorded_attributes = frozenset(SUMMARY_KEYS)  # 0.87.0: the plain summary changes often

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "circuit_target")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.target

    @property
    def extra_state_attributes(self) -> dict:
        c, d = self.coordinator, self.coordinator.data
        cfg = c.circuit.cfg
        now = d.now
        return {"mode": c.write.status(now), **c.write.info(now), "output": c.out.info(),
                "kind": cfg.circuit_kind, "raw": d.raw, "reason": d.reason,
                "next_allowed": d.details.get("next_allowed"), "last_change": d.details.get("last_change"),
                "outdoor": d.outdoor, "room_target": d.t_room, "deficit": d.deficit,
                "curve": d.details.get("curve"), "correction": d.details.get("correction"),
                "flow_min": cfg.circuit_flow_min, "flow_max": cfg.circuit_flow_max,
                "demand": d.demand, "lasting": list(d.lasting),
                # 0.62.0: the target and the flow are two values – the pump runs on the demand, the target stays
                "pump_enable": d.demand, "room_from": d.details.get("room_from"),
                # 0.64.0: the tank cap – demanded (to the heat pump), given to the mixer, the tank's limit, shortfall
                "demand_target": d.demand_target, "tank_cap": d.cap, "cap_state": d.cap_state,
                "shortfall": d.shortfall, "tank_cap_on": cfg.circuit_tank_cap, "margin": cfg.circuit_margin,
                **({"buffer": c.usable} if c.usable else {}), **_summary_attrs(self.coordinator)}  # 0.87.0


class HcCircuitRaw(HcEntity, SensorEntity):
    """Mixing circuit (0.54.0): the raw worked-out flow target (within the limits), every 30 seconds."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = "°C"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:thermometer-lines"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "circuit_raw")

    @property
    def native_value(self) -> float | None:
        raw = self.coordinator.data.raw
        return None if raw is None else round(raw, 1)


class HcHpDecision(HcEntity, SensorEntity):
    """Heat pump coordination (0.55.0, shadow): why the ON/OFF request and the heat demand are what they are."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_icon = "mdi:heat-pump-outline"

    _unrecorded_attributes = frozenset(SUMMARY_KEYS)  # 0.87.0: the plain summary changes often

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "hp_decision")
        from .core.hp_coord import REASONS
        self._attr_options = list(REASONS)

    @property
    def native_value(self) -> str:
        return self.coordinator.data.reason

    @property
    def extra_state_attributes(self) -> dict:
        d = self.coordinator.data
        c = self.coordinator
        return {"mode": c.write.status(d.now), **c.write.info(d.now), "outputs": c.outputs(),
                "enable_request": d.enable, "heat_demand": d.heat_demand, "need": d.need,
                "wood": d.wood, "cold_on": d.cold_on, **d.details, **_summary_attrs(self.coordinator)}  # 0.87.0


class HcHpTarget(HcEntity, SensorEntity):
    """Heat pump coordination (0.55.0): the flow target given out (circuits' need + reserve + offset, rarely changed;
    the lowest while there is no heat demand)."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = "°C"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:thermometer-water"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "hp_target")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.target

    @property
    def extra_state_attributes(self) -> dict:
        d, cfg = self.coordinator.data, self.coordinator.hp.cfg
        out = self.coordinator.out_target
        return {"mode": self.coordinator.write.status(d.now), "raw": d.raw, "hold": d.hold_reason,
                # 0.64.0: what was really sent (rounded as set) and what the unit reports back
                "sent": out.sent, "reported": out.reported(), "round": out.round_mode,
                "water": self.coordinator.water_temp(), "need": d.need, "reserve": cfg.hp_reserve,
                "offset": d.details.get("offset"), "flow_min": cfg.hp_flow_min, "flow_max": cfg.hp_flow_max,
                "next_allowed": d.details.get("next_allowed")}


class HcHpRaw(HcEntity, SensorEntity):
    """Heat pump coordination (0.55.0): the raw flow target, every 30 seconds."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = "°C"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:thermometer-lines"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "hp_raw")

    @property
    def native_value(self) -> float | None:
        raw = self.coordinator.data.raw
        return None if raw is None else round(raw, 1)


class HcGuard(HcEntity, SensorEntity):
    """0.76.0: the local guard's mode – normal (HC switches), grace, fallback / nosensor (the guard regulates on its
    own), handback, or unreachable."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["normal", "grace", "fallback", "nosensor", "handback", "safety", "unreachable"]
    _attr_icon = "mdi:shield-home-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "guard")

    @property
    def native_value(self) -> str | None:
        return self.coordinator.guard.link.info(self.coordinator.data.now).get("mode") if self.coordinator.data else None

    @property
    def extra_state_attributes(self) -> dict:
        c = self.coordinator
        return {**(c.guard.link.info(c.data.now) if c.data else {}), "url": c.guard.url}


class _HmSensor(HcEntity, SensorEntity):
    """0.75.0: a value of the heat pump's water-side heat meter (core/heat_meter.py)."""

    _field = ""
    _digits = 2

    @property
    def _info(self) -> dict:
        return self.coordinator.heat_info() or {}

    @property
    def native_value(self) -> float | None:
        v = self._info.get(self._field)
        return None if v is None else round(v, self._digits)

    @property
    def available(self) -> bool:
        return super().available and self._info.get(self._field) is not None


class HcHmPower(_HmSensor):
    """Heat given off by the heat pump to the water now (flow × ΔT × 0.06977); unavailable without valid readings."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.KILO_WATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:heat-wave"
    _field, _digits = "power_kw", 2

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "hp_heat_power")

    @property
    def extra_state_attributes(self) -> dict:
        i = self._info
        return {"flow_temperature": i.get("t_out"), "return_temperature": i.get("t_in"), "delta_t": i.get("dt"),
                "water_flow_l_min": i.get("flow"), "uncertainty_pct": i.get("uncertainty_pct"),
                "resolution": i.get("resolution"), "estimate": True}


class HcHmEnergy(_HmSensor):
    """Heat produced in all (kWh, never goes down; for the Energy dashboard and long-term statistics)."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_icon = "mdi:fire-circle"
    _field, _digits = "total_kwh", 3

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "hp_heat_energy")

    @property
    def available(self) -> bool:
        return super(_HmSensor, self).available  # the counter is known even while a reading is missing


class HcHmEnergyToday(HcHmEnergy):
    """Heat produced today (from midnight; a part of the total – do not add the two in the Energy dashboard)."""

    _attr_icon = "mdi:calendar-today"
    _field = "today_kwh"

    def __init__(self, coordinator) -> None:
        _HmSensor.__init__(self, coordinator, "hp_heat_energy_today")


class HcHpCop(_HmSensor):
    """The current COP: heat over electricity of the last minutes of active running; unavailable when not heating."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:gauge"
    _attr_suggested_display_precision = 2
    _field, _digits = "cop", 2

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "hp_cop")

    @property
    def extra_state_attributes(self) -> dict:
        i = self._info
        return {"reason": i.get("cop_reason"), "raw": i.get("cop_raw"), "heat_kw": i.get("power_kw"),
                "electric_kw": i.get("p_el_kw"), "window_s": i.get("window_s"), "cop_today": i.get("cop_today"),
                "cop_total": i.get("cop_total"), "coverage_pct": i.get("coverage_pct"),
                "power_entity": i.get("power_entity"), "power_scope": i.get("scope")}


class HcHpCopToday(_HmSensor):
    """Today's COP: today's heat over today's electricity of the same active intervals (not a mean of COPs)."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:gauge-full"
    _attr_suggested_display_precision = 2
    _field, _digits = "cop_today", 2

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "hp_cop_today")

    @property
    def available(self) -> bool:
        return super(_HmSensor, self).available and self._info.get("cop_today") is not None

    @property
    def extra_state_attributes(self) -> dict:
        i = self._info
        return {"heat_kwh": i.get("today_kwh"), "electric_kwh": i.get("today_el_kwh"),
                "coverage_pct": i.get("coverage_pct")}


class _PhSensor(HcEntity, SensorEntity):
    """0.90.0: the heat pump's phases, frost loss and SPF (core/hp_phases.py) – diagnostics only."""

    @property
    def _ph(self) -> dict:
        return (self.coordinator.heat_info() or {}).get("phases") or {}


class HcHpPhase(_PhSensor):
    """What the heat pump does now: heating, defrost, circulation (frost protection), standby or unknown."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["heating", "defrost", "circulation", "standby", "unknown"]
    _attr_icon = "mdi:heat-pump-outline"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "hp_phase")

    @property
    def native_value(self) -> str | None:
        return self._ph.get("phase")

    @property
    def extra_state_attributes(self) -> dict:
        day = self._ph.get("day") or {}
        return {"today_minutes": {p: v.get("min") for p, v in (day.get("phases") or {}).items()},
                "today_electric_kwh": {p: v.get("el_kwh") for p, v in (day.get("phases") or {}).items()},
                "electric_share_pct": day.get("el_share_pct"), "tank_balance_today": day.get("tank")}


class HcHpFrostLossToday(_PhSensor):
    """Heat taken off the water today while the unit circulated or defrosted with the compressor standing."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_icon = "mdi:snowflake-thermometer"
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "hp_frost_loss_today")

    @property
    def native_value(self) -> float | None:
        day = self._ph.get("day") or {}
        return day.get("frost_loss_kwh")

    @property
    def extra_state_attributes(self) -> dict:
        y = self._ph.get("yesterday") or {}
        return {"yesterday_kwh": y.get("frost_loss_kwh"), "yesterday": y.get("key"),
                "month_kwh": (self._ph.get("month") or {}).get("frost_loss_kwh"),
                "season_kwh": (self._ph.get("season") or {}).get("frost_loss_kwh")}


class HcHpSpf(_PhSensor):
    """The heating season's SPF: heat given off over all the electricity (compressor, circulation, defrost, standby);
    unavailable with too little coverage or electricity – never a nice false number."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:chart-bell-curve-cumulative"
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "hp_spf")

    @property
    def native_value(self) -> float | None:
        return (self._ph.get("season") or {}).get("spf")

    @property
    def available(self) -> bool:
        return super().available and self.native_value is not None

    @property
    def extra_state_attributes(self) -> dict:
        se, mo, da = (self._ph.get(k) or {} for k in ("season", "month", "day"))
        return {"season": se.get("key"), "coverage_pct": se.get("coverage_pct"), "heat_kwh": se.get("heat_kwh"),
                "net_heat_kwh": se.get("net_heat_kwh"), "spf_gross": se.get("spf_gross"),
                "electric_kwh": se.get("el_kwh"), "electric_share_pct": se.get("el_share_pct"),
                "gap_frost_pct": se.get("gap_frost_pct"), "month_spf": mo.get("spf"), "today_spf": da.get("spf"),
                "scope": "the power meter's scope (whole unit or compressor)"}


class HcCentralDecision(HcEntity, SensorEntity):
    """Central boiler: why the boiler runs or not, which zones ask and whose valves are open."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["no_demand", "waiting_valves", "heating", "min_on", "min_off", "valves_closed", "failsafe", "safety_stop"]
    _attr_icon = "mdi:water-boiler"

    _unrecorded_attributes = frozenset(SUMMARY_KEYS)  # 0.87.0: the plain summary changes often

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "central_decision")

    @property
    def native_value(self) -> str:
        return self.coordinator.data.reason

    @property
    def extra_state_attributes(self) -> dict:
        d = self.coordinator.data
        return {"mode": self.coordinator.mode, "asking": list(d.asking), "open": list(d.open_zones),
                "demand_sum": d.demand, "boiler": d.output, "faulty": [z.name for z in self.coordinator.zones if z.fault],
                "stuck": list(d.details.get("stuck", [])),
                "pump": d.pump, "pump_until": d.details.get("pump_until"),
                "flow_setpoint": d.flow_setpoint, "flow_by": d.details.get("flow_by"),
                "flow_capped_by": d.details.get("flow_capped_by"),
                "flow_requests": d.details.get("flow_requests", {}),
                **self._exercise(), **_summary_attrs(self.coordinator)}  # 0.87.0

    def _exercise(self) -> dict:
        """Weekly pump exercise (0.39.0): running now and until when, the next one, when the pump last ran."""
        c, d = self.coordinator, self.coordinator.data
        if not c.central.has_pump:
            return {}
        ex = c.central.exercise
        nxt = ex.next_run(d.now)
        return {"pump_exercise": bool(d.details.get("pump_exercise")), "pump_exercise_until": d.details.get("pump_exercise_until"),
                "pump_exercise_next": nxt.isoformat() if nxt else None,
                "pump_last_run": ex.last_run.isoformat() if ex.last_run else None}


class HcRooms(HcEntity, SensorEntity):
    """Single zone: how many rooms need their radiator valve turned (down or up); details per room."""

    _attr_icon = "mdi:home-thermometer"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _unrecorded_attributes = frozenset({"trv_rooms"})  # 0.45.0: per-head live details, in the state only

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "rooms")

    @property
    def native_value(self) -> int:
        return sum(1 for a in self.coordinator.room_advice if a.advice in ("down", "up"))

    @property
    def extra_state_attributes(self) -> dict:
        c = self.coordinator
        trv_rooms = {r.name: list(r.trvs) for r in c.other_rooms() if r.trvs}
        lead = c.leading_spec()
        return {"tolerance": c.rooms.tolerance, "asking": list(c.asking_rooms), "trv_rooms": c.trv_info,
                "leading_room": lead.name if lead is not None else None,
                "rooms": {a.room: {"advice": a.advice, "deviation": a.deviation, "hours": a.hours,
                                   "trv": trv_rooms.get(a.room, [])}
                          for a in c.room_advice}}


class HcAiReport(HcEntity, SensorEntity):
    """0.71.0: the house's AI analysis of yesterday – the score; the summary, observations and things to do in the
    attributes (only advice: nothing is changed by it)."""

    _attr_icon = "mdi:robot-outline"
    _unrecorded_attributes = frozenset({"observations", "todos", "summary"})

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "ai_report")

    @property
    def native_value(self):
        ai = (self.coordinator.ai.report or {}).get("ai") or {}
        return ai.get("score")

    @property
    def extra_state_attributes(self) -> dict:
        r = self.coordinator.ai.report or {}
        ai = r.get("ai") or {}
        return {"day": r.get("day"), "made": r.get("made"), "summary": ai.get("summary"),
                "observations": ai.get("observations") or [], "todos": ai.get("todos") or [], "error": r.get("error")}

