"""Setup: heat source and hydraulics pick a matrix cell; a new entry always starts in shadow mode."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.const import CONF_NAME
from homeassistant.util import dt as dt_util
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
    BooleanSelector, EntitySelector, EntitySelectorConfig, NumberSelector, NumberSelectorConfig,
    NumberSelectorMode, SelectSelector, SelectSelectorConfig, SelectSelectorMode, TextSelector, TextSelectorConfig,
    TextSelectorType, TimeSelector,
)

from .core.drives import ONOFF, drive  # 0.105.0 (M3): the setup asks the heat source driver
from .validate import cross_errors, taken_central_outputs
from .const import (
    CONF_INDOOR_CHECK,
    CONF_ACTUATOR, CONF_KEEP_ALIVE_SCRIPT, CONF_GUARD_URL, CONF_GUARD_TOKEN, CONF_GUARD_PASSWORD, CONF_GUARD_PUSH, CONF_SAFETY, CONF_BOILER_LIMIT, CONF_BOILER_PRICE, CONF_BOILER_PRICE_MANUAL, CONF_COP_HIGH, CONF_COP_LOW,
    CONF_OTHER_LIMIT, CONF_OTHER_PRICE, CONF_OTHER_PRICE_MANUAL, CONF_CONFIRM, CONF_CONTROL, CONF_ENERGY_FACTOR, CONF_EXTERNAL, CONF_EXTRA_FACTOR, CONF_EXTRA_HEAT, CONF_HEAT_ENERGY, CONF_HEAT_SOURCE, CONF_INDOOR, CONF_MODE,
    CONF_OUTDOOR, CONF_PRESENCE, CONF_RATING_OUTDOOR, CONF_REFERENCE, CONF_SYSTEM, CONF_WINDOWS, CONF_FLAME, CONF_WINDOW_DROP, CONF_BOILER_POWER, CONF_FLOW, CONF_HEAT_ENABLE, CONF_ZONE_DIFF, CONF_ZONE_DOORS, CONF_ZONE_TEMP, CONF_ROLE, ROLES, CONF_ZONES, CONF_BOILER, CONF_PUMP, CONF_VALVE_FEEDBACK, CONF_HUMIDITY, CONF_COOL_MODE, CONF_COOL_FLOW, CONF_POWER_AVAILABLE, CONF_DISCHARGE, CONF_FAN, CONF_COIL, CONF_RETURN, CONF_BUFFER_TOP, CONF_BUFFER_BOTTOM, CONF_BUFFER_UPPER, CONF_BUFFER_LOWER, CONF_BUFFER_CHARGE, CONF_CIRCUIT_BUFFER, CONF_HP_BUFFER, CONF_HP_RUNNING, CONF_WOOD, CONF_WOOD_TEMP, CONF_CIRCUIT_OUTPUT, CONF_HP_SWITCH, CONF_HP_TARGET_OUT, CONF_HP_DEMAND_OUT, CONF_HP_SUMMER_OUT, CONF_HP_EXERCISE_OUT, CONF_HP_TARGET_ROUND, CONF_HP_WATER_TEMP, CONF_HM_OUT, CONF_HM_IN, CONF_HM_FLOW, CONF_HP_POWER, CONF_HP_ENERGY, CONF_HM_COMPRESSOR, CONF_WRITE_KEEPALIVE, CONF_WRITE_CONFIRM, CONF_WRITE_RESTORE, CONF_WRITE_RESTORE_TRIES, WRITE_CONFIRM_DEFAULT, CONF_TRIAL_HOURS, DOMAIN, EXPIRY, MODE_ACTIVE, MODE_SHADOW, PRESETS, TIMED_PRESETS,
    CONF_ROOMS, CONF_ROOM_TOL, CONF_ROOM_TRVS, CONF_ROOM_TRV_DEMAND, CONF_TRV_OFFSETS, CONF_TRV_SENSORS, TRV_HEAD, CONF_ASSIST, CONF_FLOOR, CONF_TARGET_SOURCE,
    CONF_HP_DEFROST, CONF_HP_DHW, CONF_DEMAND, CONF_DHW_PUMP, CONF_DHW_TEMP, CONF_DHW_HEATER, CONF_CIRCUIT_PUMP, CONF_CIRCUIT_FLOW, CONF_HOME_NAME, CONF_HOUSE_LINK, CONF_HEAT_FUEL, CONF_HEAT_EFFICIENCY,
    CONF_PRESENCE_HOME, CONF_PRESENCE_VACATION, CONF_HP_BUSY, CONF_GAS_VALUE,
)
from .core.matrix import (
    fit_cycle, min_cycle_s,
    ELECTRIC_SOURCES, SOURCES, SYSTEMS, Status, cell, controls, curve_supported, default_curve, default_timing, electric_floor,
    own_control_supported, source_defaults,
)
from .core.floor import COVERINGS, PROBES, covering_of
from .core.model import HcConfig
from .core.boiler_health import power_levels_known
from .core.buffer import BufferConfig
from .core.wood import WoodConfig
from .core.output_guard import ROUND_MODES  # 0.64.0
from .core.hp_coord import CHARGE_MODES, STOP_LAYERS  # 0.65.0
from .core.circuit import DEFAULTS as CIRCUIT_DEFAULTS, KINDS as CIRCUIT_KINDS, CircuitConfig, MixingCircuit
from .core.hp_coord import HpConfig
from .core.heat_meter import HeatMeterConfig  # 0.75.0
from .core.room_model import OWN, rooms_options
from .core import settings_diff as sd  # 0.88.0
from .core import tuning as tn  # 0.89.0
from . import history as hist  # 0.88.0
from . import providers as pv  # 0.108.0 (M6a): what the entry point offers
from . import room_form as rf
from .core import measures as ms
from .core import fuel as fl
from .core import states as st_
from .rooms_ha import (
    area_id_of, areas_of_other_instances, excluded_climates, heads_of_other_instances, room_specs_for, rooms_candidates,
    suggest_entities,
)

_LOGGER = logging.getLogger(__name__)

# 0.46.0: what the rooms menu item saves – the settings path keeps these as they are
ROOM_OPTION_KEYS = ("rooms", "leading_room", "room_sensors", "room_trvs", "trv_sensors", "trv_offsets",
                    "room_trv_demand", CONF_INDOOR, CONF_HOME_NAME, CONF_ROOM_TOL)


def _select(options, key: str) -> SelectSelector:
    return SelectSelector(SelectSelectorConfig(
        options=list(options), translation_key=key, mode=SelectSelectorMode.DROPDOWN))


def _entity(*domains: str, multiple: bool = False) -> EntitySelector:
    return EntitySelector(EntitySelectorConfig(domain=list(domains), multiple=multiple))


# Entity pickers narrowed to what fits the field: (domain, device classes) pairs; None = any device class.
_T = ("sensor", ["temperature"])
_ENTITY_FILTERS: dict[str, list] = {
    CONF_INDOOR: [_T], CONF_ZONE_TEMP: [_T], CONF_FLOOR: [_T], CONF_COIL: [_T], CONF_RETURN: [_T],
    CONF_BUFFER_TOP: [_T], CONF_BUFFER_BOTTOM: [_T], CONF_BUFFER_UPPER: [_T], CONF_BUFFER_LOWER: [_T], CONF_WINDOW_DROP: [_T],
    CONF_BUFFER_CHARGE: [("sensor", None), ("input_number", None)],
    CONF_OUTDOOR: [_T, ("weather", None)],
    CONF_HUMIDITY: [("sensor", ["humidity"])],
    # 0.48.0: measurements
    "flow_temp_entity": [_T], "flue_temp_entity": [_T], "core_temp_entity": [_T],
    "heat_output_entity": [("sensor", ["energy"])],
    CONF_BOILER_POWER: [("sensor", ["power"])],
    CONF_HEAT_ENERGY: [("sensor", ["gas", "energy", "volume"])],
    CONF_EXTRA_HEAT: [("sensor", ["energy", "power"])],
    CONF_FLAME: [("binary_sensor", ["heat", "running", "power"])],
    CONF_WINDOWS: [("binary_sensor", ["window", "door", "opening", "garage_door"])],
    CONF_ZONE_DOORS: [("binary_sensor", ["door", "opening", "window", "garage_door"])],
    CONF_PRESENCE: [("person", None), ("binary_sensor", ["presence", "occupancy"]), ("sensor", None), ("input_select", None)],
    CONF_DEMAND: [("binary_sensor", None), ("input_boolean", None), ("switch", None)],
}
_RELAY = ("tpi", "pid", "onoff")  # controls that switch a relay themselves (0.105.0: drive(control).relay asks the driver)
def _no_comment_end(text: str) -> str:
    """A placeholder that may sit inside an HTML comment of a translation must not end it."""
    return str(text).replace("-->", "->")


_STATUS_TEXT = {"recommended": ("Ajánlott", "Recommended"), "possible": ("Lehetséges", "Possible"),
                "not_recommended": ("Nem ajánlott", "Not recommended")}


def _ent(key: str, *domains: str, multiple: bool = False) -> EntitySelector:
    """The picker of a field: narrowed by _ENTITY_FILTERS when listed there, else by the given domains."""
    filters = _ENTITY_FILTERS.get(key)
    if not filters:
        return _entity(*domains, multiple=multiple)
    return EntitySelector(EntitySelectorConfig(
        filter=[{"domain": d, **({"device_class": dc} if dc else {})} for d, dc in filters], multiple=multiple))


def _rooms_ok(conf: dict, control: str | None) -> bool:
    """Rooms (0.43.0; TRV rooms before): a single zone with TPI / PID, or TRV heads only (0.81.0)."""
    return conf.get(CONF_ROLE, "standalone") == "standalone" and (drive(control).pwm_cycle or not drive(control).switches)


def _number(minimum: float, maximum: float, step: float, unit: str = "") -> NumberSelector:
    return NumberSelector(NumberSelectorConfig(
        min=minimum, max=maximum, step=step, unit_of_measurement=unit, mode=NumberSelectorMode.BOX))


_FEEDBACK_DOMAINS = ("binary_sensor", "sensor", "valve", "cover")


def _exercise_fields(cfg: HcConfig) -> dict:
    """Summer valve exercise of a zone's own actuator."""
    days = SelectSelector(SelectSelectorConfig(options=[str(d) for d in range(7)], translation_key="weekday",
                                               mode=SelectSelectorMode.DROPDOWN))
    return {
        vol.Required("valve_exercise", default=cfg.valve_exercise): BooleanSelector(),
        vol.Required("exercise_weekday", default=str(cfg.exercise_weekday)): days,
        vol.Required("exercise_time", default=cfg.exercise_time): TimeSelector(),
        vol.Required("exercise_s", default=cfg.exercise_s): _number(60, 1800, 60, "s"),
    }


def _buffer_fields(current: dict) -> dict:
    """Buffer tank (0.33.0): its thermometers, the heat source relay, the zones that draw from it, the limits."""
    zones = EntitySelector(EntitySelectorConfig(domain="climate", integration=DOMAIN, multiple=True))
    cfg = BufferConfig(**{k: v for k, v in current.items() if k in BufferConfig.__dataclass_fields__})
    return {
        vol.Required(CONF_BUFFER_TOP, default=current.get(CONF_BUFFER_TOP)) if current.get(CONF_BUFFER_TOP) else vol.Required(CONF_BUFFER_TOP): _ent(CONF_BUFFER_TOP, "sensor"),
        vol.Optional(CONF_BUFFER_BOTTOM, description={"suggested_value": current.get(CONF_BUFFER_BOTTOM)}): _ent(CONF_BUFFER_BOTTOM, "sensor"),
        # 0.59.0: optional – without it the tank is only watched (its heat source has its own control, or a heat pump
        # coordination drives it)
        vol.Optional(CONF_BOILER, description={"suggested_value": current.get(CONF_BOILER)}): _entity("switch", "input_boolean"),
        vol.Optional(CONF_ZONES, description={"suggested_value": current.get(CONF_ZONES)}): zones,
        vol.Required("buffer_demand_led", default=cfg.buffer_demand_led): BooleanSelector(),
        vol.Required("buffer_on", default=cfg.buffer_on): _number(20, 80, 1, "°C"),
        vol.Required("buffer_off", default=cfg.buffer_off): _number(25, 90, 1, "°C"),
        vol.Required("buffer_min_off_s", default=cfg.buffer_min_off_s): _number(0, 7200, 60, "s"),
        vol.Required("buffer_max_charge_s", default=cfg.buffer_max_charge_s): _number(0, 86400, 600, "s"),
        vol.Required("buffer_frost", default=cfg.buffer_frost): _number(3, 15, 1, "°C"),
        # 0.54.0: the stratified tank (information only)
        vol.Optional(CONF_BUFFER_UPPER, description={"suggested_value": current.get(CONF_BUFFER_UPPER)}): _ent(CONF_BUFFER_UPPER, "sensor"),
        vol.Optional(CONF_BUFFER_LOWER, description={"suggested_value": current.get(CONF_BUFFER_LOWER)}): _ent(CONF_BUFFER_LOWER, "sensor"),
        vol.Required("buffer_volume_l", default=current.get("buffer_volume_l", 0)): _number(0, 20000, 10, "l"),
        vol.Required("buffer_base_temp", default=current.get("buffer_base_temp", 25.0)): _number(10, 50, 1, "°C"),
        **{vol.Required(f"buffer_share_{n}", default=current.get(f"buffer_share_{n}", 0)): _number(0, 100, 1, "%")
           for n in ("top", "upper", "lower", "bottom")},
        vol.Optional(CONF_BUFFER_CHARGE, description={"suggested_value": current.get(CONF_BUFFER_CHARGE)}): _ent(CONF_BUFFER_CHARGE, "sensor", "input_number"),
        # 0.63.0: the hot water tank charged from this tank (only drawn, nothing is switched)
        vol.Optional(CONF_DHW_PUMP, description={"suggested_value": current.get(CONF_DHW_PUMP)}): _entity("binary_sensor", "switch", "input_boolean", "sensor"),
        vol.Optional(CONF_DHW_TEMP, description={"suggested_value": current.get(CONF_DHW_TEMP)}): _entity("sensor"),
        vol.Optional(CONF_DHW_HEATER, description={"suggested_value": current.get(CONF_DHW_HEATER)}): _entity("binary_sensor", "switch", "input_boolean", "sensor"),
    }


def _buffers(hass) -> list:
    try:
        return [e for e in hass.config_entries.async_entries(DOMAIN) if e.data.get(CONF_ROLE) == "buffer"]
    except Exception:
        return []


def _circuit_fields(hass, current: dict) -> dict:
    """Mixing circuit (0.54.0), first page: its type, zones, outdoor thermometer and the tank it draws from."""
    zones = EntitySelector(EntitySelectorConfig(domain="climate", integration=DOMAIN, multiple=True))
    buffers = [{"value": "none", "label": "–"}] + [{"value": e.entry_id, "label": e.title} for e in _buffers(hass)]
    linked = current.get(CONF_CIRCUIT_BUFFER)
    return {
        vol.Required("circuit_kind", default=current.get("circuit_kind", "radiator")): _select(CIRCUIT_KINDS, "circuit_kind"),
        vol.Required(CONF_ZONES, default=current.get(CONF_ZONES, [])): zones,
        vol.Required(CONF_OUTDOOR, default=current.get(CONF_OUTDOOR)) if current.get(CONF_OUTDOOR) else vol.Required(CONF_OUTDOOR): _ent(CONF_OUTDOOR, "sensor", "weather"),
        vol.Required(CONF_CIRCUIT_BUFFER, default=linked if any(b["value"] == linked for b in buffers) else "none"): SelectSelector(
            SelectSelectorConfig(options=buffers, mode=SelectSelectorMode.DROPDOWN)),
        # 0.63.0: what the PLC reports (only shown): the pump runs, the measured flow temperature
        vol.Optional(CONF_CIRCUIT_PUMP, description={"suggested_value": current.get(CONF_CIRCUIT_PUMP)}): _entity("binary_sensor", "switch", "input_boolean", "sensor"),
        vol.Optional(CONF_CIRCUIT_FLOW, description={"suggested_value": current.get(CONF_CIRCUIT_FLOW)}): _entity("sensor"),
        **_outputs("circuit", current),
    }


WRITE_MODES = ["shadow", "trial", "active"]


def _outputs(role: str, current: dict) -> dict:
    """0.56.0: where a circuit / heat pump coordination writes (optional; nothing is written in shadow mode)."""
    sug = lambda k: {"suggested_value": current.get(k)}  # noqa: E731
    if role == "circuit":
        return {vol.Optional(CONF_CIRCUIT_OUTPUT, description=sug(CONF_CIRCUIT_OUTPUT)): _entity("number", "input_number", "climate")}
    return {
        vol.Optional(CONF_HP_TARGET_OUT, description=sug(CONF_HP_TARGET_OUT)): _entity("number", "input_number", "climate"),
        # 0.64.0: how the written flow target is rounded (HC keeps its decimals inside)
        vol.Required(CONF_HP_TARGET_ROUND, default=current.get(CONF_HP_TARGET_ROUND) or "device"): _select(list(ROUND_MODES), "hp_target_round"),
        vol.Optional(CONF_HP_SWITCH, description=sug(CONF_HP_SWITCH)): _entity("switch", "input_boolean", "climate"),
        vol.Optional(CONF_HP_DEMAND_OUT, description=sug(CONF_HP_DEMAND_OUT)): _entity("switch", "input_boolean"),
        vol.Optional(CONF_HP_SUMMER_OUT, description=sug(CONF_HP_SUMMER_OUT)): _entity("switch", "input_boolean"),
        vol.Optional(CONF_HP_EXERCISE_OUT, description=sug(CONF_HP_EXERCISE_OUT)): _entity("switch", "input_boolean"),
    }


def _write_fields(role: str, current: dict) -> dict:
    """0.56.0: the writing mode (shadow / supervised trial / active) with its confirmation, the outputs, keep-alive."""
    mode = current.get(CONF_MODE, MODE_SHADOW)
    return {
        vol.Required(CONF_MODE, default=mode if mode in WRITE_MODES else MODE_SHADOW): _select(WRITE_MODES, "write_mode"),
        vol.Optional(CONF_CONFIRM, default=False): BooleanSelector(),
        vol.Required(CONF_TRIAL_HOURS, default=current.get(CONF_TRIAL_HOURS, 4)): _number(0.5, 72, 0.5, "h"),
        **_outputs(role, current),
        vol.Required(CONF_WRITE_KEEPALIVE, default=current.get(CONF_WRITE_KEEPALIVE, 0)): _number(0, 3600, 60, "s"),
        vol.Required(CONF_WRITE_CONFIRM, default=current.get(CONF_WRITE_CONFIRM, WRITE_CONFIRM_DEFAULT)): _number(0, 600, 5, "s"),
        # 0.73.0: supervised restore of a lasting conflict – heat pump coordination (off by default)
        **({vol.Required(CONF_WRITE_RESTORE, default=current.get(CONF_WRITE_RESTORE, 0)): _number(0, 240, 1, "min"),
            vol.Required(CONF_WRITE_RESTORE_TRIES, default=current.get(CONF_WRITE_RESTORE_TRIES, 3)): _number(1, 10, 1)}
           if role == "hp_coord" else {}),
    }


def _write_errors(role: str, user_input: dict) -> dict:
    if user_input.get(CONF_MODE, MODE_SHADOW) == MODE_SHADOW:
        return {}
    outs = [CONF_CIRCUIT_OUTPUT] if role == "circuit" else [CONF_HP_TARGET_OUT, CONF_HP_SWITCH, CONF_HP_DEMAND_OUT,
                                                              CONF_HP_SUMMER_OUT, CONF_HP_EXERCISE_OUT]
    if not any(user_input.get(k) for k in outs):
        return {CONF_MODE: "no_output"}
    if not user_input.get(CONF_CONFIRM):
        return {CONF_CONFIRM: "confirm_active"}
    return {}


def _readiness(hass):
    """0.108.0 (M6a): the go-live checklist with Home Assistant's facts, offered by the entry point (the settings do
    not import the diagnostics). Not offered: it raises, and every caller fails closed as on a failed checklist."""
    async def missing(*_a, **_k):
        raise RuntimeError("the go-live checklist is not set up")
    return pv.ask(hass, "readiness_check", missing)


async def _not_ready(hass, entry, current: dict, user_input: dict | None) -> dict:
    """0.83.0: going live from shadow mode (or into a supervised trial) while the go-live checklist has a blocker
    is refused; the HC info panel's "Ready to go live?" block lists them. Going back to shadow is never stopped."""
    new = (user_input or {}).get(CONF_MODE, MODE_SHADOW)
    if new == MODE_SHADOW or current.get(CONF_MODE, MODE_SHADOW) != MODE_SHADOW:
        return {}
    try:
        ready = await _readiness(hass)(hass, entry, conf={k: v for k, v in (user_input or {}).items() if k != CONF_CONFIRM})
    except Exception:  # 0.92.0 (audit HC-034): a checklist that cannot run cannot say it is safe – going live waits
        _LOGGER.exception("The go-live checklist failed")
        return {"base": "readiness_failed"}
    return {} if ready.get("ready") is True else {"base": "not_ready"}


def _with_trial(user_input: dict, current: dict) -> dict:
    """A trial starts when it is chosen; editing the settings during a trial keeps its start."""
    out = {k: v for k, v in user_input.items() if k != CONF_CONFIRM}
    if out.get(CONF_MODE) == "trial":
        keep = current.get(CONF_MODE) == "trial" and current.get("trial_start")
        out["trial_start"] = current["trial_start"] if keep else dt_util.now().isoformat()
    else:
        out["trial_start"] = None
    return out


def _circuit_settings(current: dict, kind: str) -> dict:
    """Mixing circuit (0.54.0), second page: the curve, the limits, the hold of the given-out target. A changed type
    starts from that type's defaults."""
    base = CircuitConfig.from_conf({"circuit_kind": kind} if current.get("circuit_kind") != kind else current)
    v = lambda k: getattr(base, k)  # noqa: E731
    return {
        vol.Required("circuit_slope", default=v("circuit_slope")): _number(0.1, 4, 0.05),
        vol.Required("circuit_shift", default=v("circuit_shift")): _number(-10, 10, 0.5, "°C"),
        vol.Required("circuit_room", default=v("circuit_room")): _number(15, 25, 0.5, "°C"),
        vol.Required("circuit_flow_min", default=v("circuit_flow_min")): _number(15, 60, 1, "°C"),
        vol.Required("circuit_flow_max", default=v("circuit_flow_max")): _number(20, 90, 1, "°C"),
        vol.Required("circuit_kp", default=v("circuit_kp")): _number(0, 10, 0.5),
        vol.Required("circuit_dt", default=v("circuit_dt")): _number(2, 25, 1, "°C"),
        vol.Required("circuit_margin", default=v("circuit_margin")): _number(0, 10, 0.5, "°C"),
        vol.Required("circuit_tank_cap", default=bool(v("circuit_tank_cap"))): BooleanSelector(),  # 0.64.0
        vol.Required("circuit_hold_s", default=v("circuit_hold_s")): _number(0, 7200, 60, "s"),
        # 0.69.0: the flow follows the rooms' lasting shortfall
        vol.Required("circuit_room_trim", default=bool(v("circuit_room_trim"))): BooleanSelector(),
        vol.Required("circuit_trim_step", default=v("circuit_trim_step")): _number(0.1, 3, 0.1, "°C"),
        vol.Required("circuit_trim_s", default=v("circuit_trim_s")): _number(900, 14400, 300, "s"),
        vol.Required("circuit_trim_max", default=v("circuit_trim_max")): _number(0, 15, 0.5, "°C"),
        # 0.70.0: watching demand → pump → flow (watching only)
        vol.Required("circuit_watch", default=bool(v("circuit_watch"))): BooleanSelector(),
        vol.Required("circuit_watch_pump_s", default=v("circuit_watch_pump_s")): _number(60, 3600, 60, "s"),
        vol.Required("circuit_watch_flow_s", default=v("circuit_watch_flow_s")): _number(300, 7200, 60, "s"),
        vol.Required("circuit_watch_flow_c", default=v("circuit_watch_flow_c")): _number(0.3, 5, 0.1, "°C"),
        vol.Required("circuit_idle_keep", default=bool(v("circuit_idle_keep"))): BooleanSelector(),  # 0.62.0
        vol.Required("circuit_deadband", default=v("circuit_deadband")): _number(0.5, 5, 0.5, "°C"),
        vol.Required("circuit_confirm_s", default=v("circuit_confirm_s")): _number(0, 3600, 60, "s"),
        vol.Required("circuit_min_interval_s", default=v("circuit_min_interval_s")): _number(0, 7200, 60, "s"),
        vol.Required("circuit_max_rise", default=v("circuit_max_rise")): _number(0, 20, 0.5, "°C"),
        vol.Required("circuit_urgent", default=v("circuit_urgent")): _number(0, 20, 0.5, "°C"),
        # 0.60.0: ticked, the form comes back with the curve of the values entered – nothing is saved
        vol.Optional("circuit_preview", default=False): BooleanSelector(),
    }


PREVIEW_OUTDOOR = (-15, -10, -5, 0, 5, 10, 15)


def curve_preview(hass, conf: dict, kind: str) -> str:
    """0.60.0: the mixing circuit's curve as a small table (Markdown) for the settings form: the flow target at some
    outdoor temperatures and now, at the room target and with 1 °C room deficit, within the limits."""
    base = CircuitConfig.from_conf({**conf, "circuit_kind": kind})
    circuit = MixingCircuit(base)
    hu = str(getattr(getattr(hass, "config", None), "language", "") or "").startswith("hu")
    outdoor_now = None
    try:
        from .units import state_value_c
        st = hass.states.get(conf.get(CONF_OUTDOOR)) if hass is not None and conf.get(CONF_OUTDOOR) else None
        outdoor_now = state_value_c(st) if st is not None else None
    except Exception:
        outdoor_now = None
    cols = [(f"{o}", float(o)) for o in PREVIEW_OUTDOOR]
    if outdoor_now is not None:
        cols.append(((f"most {outdoor_now:.1f}" if hu else f"now {outdoor_now:.1f}").replace(".", "," if hu else "."), outdoor_now))

    def cell(v):
        if v is not None:
            v = max(base.circuit_flow_min, min(base.circuit_flow_max, v))  # as the circuit gives it out
        return "–" if v is None else (f"{v:.1f}".replace(".", ",") if hu else f"{v:.1f}")

    room = base.circuit_room
    head = "| " + ("Kint °C" if hu else "Outdoor °C") + " | " + " | ".join(c for c, _ in cols) + " |"
    sep = "|" + "---|" * (len(cols) + 1)
    r0 = "| " + ("Előremenő °C" if hu else "Flow °C") + " | " + " | ".join(cell(circuit.raw(o, room, 0.0)) for _, o in cols) + " |"
    r1 = "| " + ("+1 °C helyiséghiánnyal" if hu else "+1 °C room deficit") + " | " + " | ".join(cell(circuit.raw(o, room, 1.0)) for _, o in cols) + " |"
    return "\n".join((head, sep, r0, r1))


# --- 0.79.2: HC Lite (a Shelly script heats; HA manages it) ------------------------------------------------------------
def _lite_conn_fields(current: dict) -> dict:
    pw = lambda k: (vol.Optional(k, description={"suggested_value": current.get(k)}),  # noqa: E731
                    TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)))
    return dict([
        (vol.Required("lite_url", default=current.get("lite_url") or vol.UNDEFINED) if current.get("lite_url")
         else vol.Required("lite_url"), TextSelector(TextSelectorConfig(type=TextSelectorType.URL))),
        (vol.Required("lite_token", default=current.get("lite_token") or vol.UNDEFINED) if current.get("lite_token")
         else vol.Required("lite_token"), TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))),
        pw("lite_password"),
    ])


async def _lite_check(hass, user_input: dict, found: dict | None = None) -> dict:
    """The device answers, and takes the token (a write without changes). 0.82.2: `found` gets its settings (cfg)."""
    from .lite import LiteClient, LiteError
    url = str(user_input.get("lite_url") or "").strip()
    if not url.startswith(("http://", "https://")) or not url.rstrip("/").endswith("/lite"):
        return {"lite_url": "lite_url"}
    client = LiteClient(hass, url, str(user_input.get("lite_token") or ""), str(user_input.get("lite_password") or ""))
    try:
        st = await client.status()
        if not isinstance(st, dict) or "mode" not in st:
            return {"lite_url": "lite_url"}
        await client.send()
        if found is not None and isinstance(st.get("cfg"), dict):
            found["cfg"] = st["cfg"]
    except LiteError as exc:
        text = str(exc)
        if "401" in text:
            return {"lite_password": "lite_password"}
        if "403" in text:
            return {"lite_token": "lite_token"}
        return {"base": "lite_unreachable"}
    return {}


def _lite_settings_fields(current: dict) -> dict:
    from .core.lite import CTL, NO_SENSOR, SENSORS, SOURCES, LiteSettings
    s = LiteSettings.from_conf(current)
    n = lambda k, lo, hi, st, u="": (vol.Required(f"lite_{k}", default=getattr(s, k)), _number(lo, hi, st, u))  # noqa: E731
    t = lambda k: (vol.Required(f"lite_{k}", default=getattr(s, k) + ":00"), TimeSelector())  # noqa: E731
    txt = lambda k, v: (vol.Optional(f"lite_{k}", default=", ".join(map(str, v))), TextSelector())  # noqa: E731
    return dict([
        (vol.Required("lite_src", default=s.src), _select(SOURCES, "lite_src")),  # 0.80.0
        n("sp_day", 5, 30, 0.5, "°C"), n("sp_night", 5, 30, 0.5, "°C"), n("sp_away", 5, 30, 0.5, "°C"),
        n("frost", 3, 12, 0.5, "°C"),
        t("day"), t("night"), t("day_we"), t("night_we"),
        (vol.Required("lite_ctl", default=s.ctl), _select(CTL, "lite_ctl")),
        n("hyst", 0.1, 3, 0.1, "°C"), n("cycle", 600, 7200, 60, "s"), n("kp", 0.05, 3, 0.05), n("bias", 0, 0.8, 0.05),
        n("ti", 1800, 86400, 300, "s"), n("boost", 0, 5, 0.1, "°C"), n("boost_end", 0, 2, 0.1, "°C"), n("pre", 0, 120, 5, "min/°C"), n("pre_max", 0, 360, 15, "min"),
        n("min_on", 0, 3600, 30, "s"), n("min_off", 0, 3600, 30, "s"), n("max_on", 0, 86400, 300, "s"),
        (vol.Required("lite_ns", default=s.ns), _select(NO_SENSOR, "lite_ns")),
        n("don", 60, 7200, 60, "s"), n("doff", 60, 14400, 60, "s"),
        (vol.Required("lite_sensor", default=s.sensor), _select(SENSORS, "lite_sensor")),
        n("sensor_id", 0, 299, 1), n("sensor_max_age", 300, 7200, 60, "s"),
        # 0.80.0: cooling (a heat pump), the dew point, the buffer probes
        n("sc_day", 16, 30, 0.5, "°C"), n("sc_night", 16, 30, 0.5, "°C"), n("sc_away", 16, 30, 0.5, "°C"),
        n("hum_id", -1, 299, 1), n("dew_id", -1, 199, 1), n("dew_margin", 0.5, 5, 0.5, "°C"),
        txt("buf", s.buf), txt("bufn", s.bufn),
        # 0.82.0: presets – comfort, a BLU button on the relay; Home Assistant's presence, calendar and windows
        n("cf_delta", 0.5, 3, 0.5, "°C"), n("cf_time", 1800, 21600, 1800, "s"), n("btn", -1, 299, 1),
        (vol.Optional("lite_presence", description={"suggested_value": current.get("lite_presence")}),
         _entity("person", "group", "binary_sensor", "sensor", "input_select", "input_boolean", "device_tracker", "zone")),
        (vol.Optional("lite_calendar", description={"suggested_value": current.get("lite_calendar")}), _entity("calendar")),
        (vol.Optional("lite_windows", description={"suggested_value": current.get("lite_windows")}),
         _entity("binary_sensor", multiple=True)),
        (vol.Required("lite_shadow", default=s.shadow), BooleanSelector()),
    ])


def _hpc_fields(hass, current: dict) -> dict:
    """Heat pump coordination (0.55.0), first page: the tank it charges, the outdoor thermometer, optional signals."""
    buffers = [{"value": e.entry_id, "label": e.title} for e in _buffers(hass)]
    linked = current.get(CONF_HP_BUFFER)
    default = linked if any(b["value"] == linked for b in buffers) else (buffers[0]["value"] if buffers else vol.UNDEFINED)
    return {
        vol.Required(CONF_HP_BUFFER, default=default): SelectSelector(SelectSelectorConfig(options=buffers, mode=SelectSelectorMode.DROPDOWN)),
        vol.Required(CONF_OUTDOOR, default=current.get(CONF_OUTDOOR)) if current.get(CONF_OUTDOOR) else vol.Required(CONF_OUTDOOR): _ent(CONF_OUTDOOR, "sensor", "weather"),
        vol.Optional(CONF_HP_RUNNING, description={"suggested_value": current.get(CONF_HP_RUNNING)}): _entity("binary_sensor", "switch", "input_boolean", "climate", "sensor"),
        vol.Optional(CONF_WOOD, description={"suggested_value": current.get(CONF_WOOD)}): _entity("binary_sensor", "switch", "input_boolean", "sensor"),
        # 0.61.0: without a direct signal, wood is told from the wood boiler's thermometer (two thresholds)
        vol.Optional(CONF_WOOD_TEMP, description={"suggested_value": current.get(CONF_WOOD_TEMP)}): _ent(CONF_WOOD_TEMP, "sensor"),
        # 0.64.0: the heat pump's own water thermometer – only for the target chart
        vol.Optional(CONF_HP_WATER_TEMP, description={"suggested_value": current.get(CONF_HP_WATER_TEMP)}): _ent(CONF_HP_WATER_TEMP, "sensor"),
        # 0.77.0: life-safety inputs – while the stop holds: no ON, no heat demand, the lowest target
        vol.Optional(CONF_SAFETY, description={"suggested_value": current.get(CONF_SAFETY)}): _entity("binary_sensor", multiple=True),
        **_outputs("hp_coord", current),
    }


def _hpc_settings(current: dict) -> dict:
    """Heat pump coordination (0.55.0), second page: limits, reserve, offset, the charge rules, standby and the long
    no-demand stop, the cold-weather ON, wood, and the hold of the given-out target."""
    cfg = HpConfig.from_conf(current)
    n = lambda k, lo, hi, st, u="": (vol.Required(k, default=getattr(cfg, k)), _number(lo, hi, st, u))  # noqa: E731
    b = lambda k: (vol.Required(k, default=getattr(cfg, k)), BooleanSelector())  # noqa: E731
    wcfg = WoodConfig.from_conf(current)
    w = lambda k, lo, hi, st, u="": (vol.Required(k, default=getattr(wcfg, k)), _number(lo, hi, st, u))  # noqa: E731
    return dict([
        n("hp_flow_min", 15, 50, 1, "°C"), n("hp_flow_max", 25, 70, 1, "°C"), n("hp_reserve", 0, 15, 0.5, "°C"),
        n("hp_offset", -8, 8, 0.5, "°C"), n("hp_hyst", 0.5, 10, 0.5, "°C"),
        # 0.65.0: demand-based charging – which rule drives, and its start / stop points
        (vol.Required("hp_charge_mode", default=cfg.hp_charge_mode if cfg.hp_charge_mode in CHARGE_MODES else "classic"),
         _select(list(CHARGE_MODES), "hp_charge_mode")),
        n("hp_start_margin", 0, 15, 0.5, "°C"), n("hp_start_kwh", 0, 100, 0.5, "kWh"),
        (vol.Required("hp_stop_layer", default=cfg.hp_stop_layer if cfg.hp_stop_layer in STOP_LAYERS else "lower"),
         _select(list(STOP_LAYERS), "hp_stop_layer")),
        n("hp_stop_margin", 0, 15, 0.5, "°C"), n("hp_coil_dt", 0, 15, 0.5, "°C"), n("hp_lead_min", 0, 240, 5, "min"),
        n("hp_charge_on", 0, 100, 1, "%"), n("hp_charge_off", 0, 100, 1, "%"), b("hp_charge_needs_demand"),
        n("hp_min_on_s", 0, 7200, 60, "s"), n("hp_min_off_s", 0, 7200, 60, "s"), n("hp_running_w", 0, 5000, 10, "W"), n("hp_standby_w", 0, 1000, 5, "W"),
        b("hp_standby"), b("hp_idle_off"), n("hp_idle_hours", 1, 168, 1, "h"),
        b("hp_auto_summer"), n("hp_summer_after_h", 1, 168, 1, "h"), n("hp_winter_after_s", 0, 14400, 300, "s"),
        b("hp_exercise"), n("hp_exercise_weekday", 0, 6, 1), n("hp_exercise_hour", 0, 23, 1, "h"), n("hp_exercise_min", 1, 120, 1, "min"),
        b("hp_cold_on"), n("hp_cold_on_below", -10, 15, 0.5, "°C"), n("hp_cold_release_above", -10, 20, 0.5, "°C"),
        n("hp_cold_release_s", 0, 21600, 300, "s"), n("hp_wood_rise", 0.5, 20, 0.5, "°C/h"), b("hp_wood_first"),
        w("wood_on_above", 30, 95, 1, "°C"), w("wood_off_below", 25, 90, 1, "°C"), w("wood_confirm_s", 0, 3600, 60, "s"),
        b("hp_charge_jump"),
        n("hp_deadband", 0.5, 6, 0.5, "°C"), n("hp_confirm_s", 0, 3600, 60, "s"), n("hp_min_interval_s", 0, 14400, 300, "s"),
        n("hp_max_rise", 0, 20, 0.5, "°C"), n("hp_urgent", 0, 20, 0.5, "°C"),
        *_hm_fields(current),
    ])


GUARD_NO_SENSOR = ("off", "duty")


def _guard_fields(cfg, current: dict) -> dict:
    """0.76.0: the local guard – its address, an optional token and push URL, and the values it regulates by when
    HC's lease runs out (sent with every lease, kept on the device)."""
    text = lambda k, kind=TextSelectorType.TEXT: (  # noqa: E731
        vol.Optional(k, description={"suggested_value": current.get(k)}), TextSelector(TextSelectorConfig(type=kind)))
    return dict([
        text(CONF_GUARD_URL, TextSelectorType.URL), text(CONF_GUARD_TOKEN, TextSelectorType.PASSWORD),
        text(CONF_GUARD_PASSWORD, TextSelectorType.PASSWORD),  # 0.78.2
        text(CONF_GUARD_PUSH, TextSelectorType.URL),
        (vol.Required("guard_sp", default=cfg.guard_sp), _number(5, 30, 0.5, "°C")),
        (vol.Required("guard_hyst", default=cfg.guard_hyst), _number(0.2, 3, 0.1, "°C")),
        (vol.Required("guard_no_sensor", default=cfg.guard_no_sensor if cfg.guard_no_sensor in GUARD_NO_SENSOR else "off"),
         _select(list(GUARD_NO_SENSOR), "guard_no_sensor")),
        (vol.Required("guard_duty_on_s", default=cfg.guard_duty_on_s), _number(60, 7200, 60, "s")),
        (vol.Required("guard_duty_off_s", default=cfg.guard_duty_off_s), _number(60, 14400, 60, "s")),
        (vol.Required("guard_max_on_s", default=cfg.guard_max_on_s), _number(0, 86400, 300, "s")),
        (vol.Required("guard_every_s", default=cfg.guard_every_s), _number(15, 300, 15, "s")),
        (vol.Required("guard_ttl_s", default=cfg.guard_ttl_s), _number(60, 900, 30, "s")),
    ])


def _guard_errors(user_input: dict) -> dict:
    url = str(user_input.get(CONF_GUARD_URL) or "").strip()
    if url and not url.startswith(("http://", "https://")):
        return {CONF_GUARD_URL: "guard_url"}
    if url and not str(user_input.get(CONF_GUARD_TOKEN) or "").strip():
        return {CONF_GUARD_TOKEN: "guard_token_required"}  # 0.78.2 (security review H3): the guard takes none without
    if url and float(user_input.get("guard_ttl_s", 300)) < 2 * float(user_input.get("guard_every_s", 60)):
        return {"guard_ttl_s": "guard_ttl"}
    return {}


HM_ENTITIES = (CONF_HM_OUT, CONF_HM_IN, CONF_HM_FLOW, CONF_HP_POWER, CONF_HP_ENERGY, CONF_HM_COMPRESSOR)
HM_SCOPES = ("unit", "compressor")


def _hm_fields(current: dict) -> list:
    """0.75.0: the water-side heat meter (flow, return, water flow – all three, or it is off) and the COP's power."""
    hm = HeatMeterConfig.from_conf(current)
    n = lambda k, lo, hi, st, u="": (vol.Required(k, default=getattr(hm, k)), _number(lo, hi, st, u))  # noqa: E731
    ent = lambda k: (vol.Optional(k, description={"suggested_value": current.get(k)}),  # noqa: E731
                     _entity("sensor", "input_number", "number"))
    return [ent(CONF_HM_OUT), ent(CONF_HM_IN), ent(CONF_HM_FLOW), ent(CONF_HP_POWER), ent(CONF_HP_ENERGY), ent(CONF_HM_COMPRESSOR),
            (vol.Required("hm_power_scope", default=hm.hm_power_scope if hm.hm_power_scope in HM_SCOPES else "unit"),
             _select(list(HM_SCOPES), "hm_power_scope")),
            n("hm_heat_min_power_w", 0, 5000, 10, "W"), n("hm_factor", 0.5, 1.1, 0.01), n("hm_resolution", 0.01, 2, 0.01, "°C"), n("hm_min_flow", 0, 20, 0.1, "l/min"),
            n("hm_max_age_s", 30, 3600, 30, "s"), n("hm_max_gap_s", 30, 900, 30, "s"),
            n("hm_cop_window_s", 120, 3600, 60, "s"), n("hm_cop_min_s", 60, 3600, 60, "s"), n("hm_cop_max", 3, 15, 0.5)]


def _hpc_errors(user_input: dict) -> dict:
    errors = {}
    if user_input["hp_flow_max"] <= user_input["hp_flow_min"]:
        errors["hp_flow_max"] = "circuit_order"
    if user_input["hp_cold_release_above"] < user_input["hp_cold_on_below"]:
        errors["hp_cold_release_above"] = "cold_order"
    if "wood_on_above" in user_input and user_input["wood_off_below"] >= user_input["wood_on_above"]:
        errors["wood_off_below"] = "wood_order"
    if user_input["hp_charge_off"] and user_input["hp_charge_on"] and user_input["hp_charge_off"] <= user_input["hp_charge_on"]:
        errors["hp_charge_off"] = "charge_order"
    # 0.75.0: the heat meter needs all three readings (or none)
    given = [bool(user_input.get(k)) for k in (CONF_HM_OUT, CONF_HM_IN, CONF_HM_FLOW)]
    if any(given) and not all(given):
        errors[CONF_HM_FLOW] = "heat_meter_three"
    if user_input.get(CONF_HM_OUT) and user_input.get(CONF_HM_OUT) == user_input.get(CONF_HM_IN):
        errors[CONF_HM_IN] = "heat_meter_same"
    errors.update({k: v for k, v in cross_errors(user_input).items() if k == "hm_cop_min_s"})  # 0.92.1 (HC-163)
    return errors


WEEKEND_KEYS = ("night_start_weekend", "night_end_weekend")
# 0.67.0: shown only in the user's Advanced mode (profile → Advanced mode); everyday use needs the others
ADVANCED_SECTIONS = ("regulation", "energy", "adjoining", "house", "measures")
_ROOMS_NOTE = {"hu": "\n\nA benti hőmérő a helyiségeknél van (a vezető helyiség hőmérői): a **Helyiségek** menüpontban állítható.",
               "en": "\n\nThe indoor thermometer comes from the rooms (the leading room's thermometers): set it under **Rooms**."}
ADVANCED_NOTE = {"hu": "\n\nA finomhangolás (szabályozás, energia, csatlakozó tér, ház-modell, mérések) a felhasználói profil **Haladó mód** kapcsolójával jelenik meg; mentéskor ezek értékei változatlanok maradnak.",
                 "en": "\n\nFine-tuning (regulation, energy, adjoining space, house model, measurements) appears with **Advanced mode** in your user profile; saving keeps their values."}


def _lang_of(flow) -> str:
    try:
        return "hu" if str(flow.hass.config.language or "").startswith("hu") else "en"
    except Exception:
        return "en"


def _advanced(flow) -> bool:
    """0.67.0: the user's Advanced mode; a flow started without a user (an API call, a test) shows everything."""
    ctx = getattr(flow, "context", None) or {}
    return bool(ctx.get("show_advanced_options", True)) if isinstance(ctx, dict) else True


def _weekend_errors(user_input: dict) -> dict:
    """0.67.0: the weekend night needs both its start and its end (or neither)."""
    given = [bool(user_input.get(k)) for k in WEEKEND_KEYS]
    return {"night_end_weekend": "weekend_both"} if any(given) and not all(given) else {}


# 0.65.2: the heat pump coordination's rules page in fold-out sections – the charging rule and the flow limits on top,
# the classic and the demand-based charging apart, then running, season, cold weather, wood and the target's hold
HPC_SECTIONS = {
    "charge_demand": ("hp_start_margin", "hp_start_kwh", "hp_lead_min", "hp_stop_layer", "hp_stop_margin", "hp_coil_dt"),
    "charge_classic": ("hp_hyst", "hp_charge_on", "hp_charge_off", "hp_charge_needs_demand"),
    "running": ("hp_min_on_s", "hp_min_off_s", "hp_running_w", "hp_standby_w", "hp_standby", "hp_idle_off", "hp_idle_hours"),
    "season": ("hp_auto_summer", "hp_summer_after_h", "hp_winter_after_s", "hp_exercise", "hp_exercise_weekday",
               "hp_exercise_hour", "hp_exercise_min"),
    "cold": ("hp_cold_on", "hp_cold_on_below", "hp_cold_release_above", "hp_cold_release_s"),
    "wood": ("hp_wood_rise", "hp_wood_first", "wood_on_above", "wood_off_below", "wood_confirm_s"),
    "hold": ("hp_charge_jump", "hp_deadband", "hp_confirm_s", "hp_min_interval_s", "hp_max_rise", "hp_urgent"),
    # 0.75.0
    "heat_meter": ("hp_flow_out_temp_entity", "hp_flow_in_temp_entity", "hp_water_flow_entity", "hp_power_entity", "hp_energy_entity", "hm_compressor_entity", "hm_heat_min_power_w",
                   "hm_power_scope", "hm_factor", "hm_resolution", "hm_min_flow", "hm_max_age_s", "hm_max_gap_s",
                   "hm_cop_window_s", "hm_cop_min_s", "hm_cop_max"),
}
HPC_SECTION_OF = {k: name for name, keys in HPC_SECTIONS.items() for k in keys}


def _hpc_form(current: dict) -> dict:
    return _grouped(_hpc_settings(current), HPC_SECTION_OF, HPC_SECTIONS)


def _hpc_section_errors(user_input: dict) -> dict:
    """An error of a field in a fold-out section is shown above the form."""
    out: dict = {}
    for key, code in _hpc_errors(user_input).items():
        out.update(_field_error(key, code, HPC_SECTION_OF))
    return out


def _circuit_errors(user_input: dict) -> dict:
    return {"circuit_flow_max": "circuit_order"} if user_input["circuit_flow_max"] <= user_input["circuit_flow_min"] else {}


def _central_fields(current: dict) -> dict:
    zones = EntitySelector(EntitySelectorConfig(domain="climate", integration=DOMAIN, multiple=True))
    return {
        vol.Required(CONF_ZONES, default=current.get(CONF_ZONES, [])): zones,
        vol.Required(CONF_BOILER, default=current.get(CONF_BOILER)) if current.get(CONF_BOILER) else vol.Required(CONF_BOILER): _entity("switch", "input_boolean"),
        vol.Required("central_valve_open_s", default=current.get("central_valve_open_s", 180)): _number(0, 900, 10, "s"),
        vol.Required("central_min_zones", default=current.get("central_min_zones", 1)): _number(1, 20, 1),
        vol.Required("central_min_demand", default=current.get("central_min_demand", 0.0)): _number(0, 10, 0.1),
        vol.Required("central_min_on_s", default=current.get("central_min_on_s", 300)): _number(0, 3600, 30, "s"),
        vol.Required("central_min_off_s", default=current.get("central_min_off_s", 300)): _number(0, 3600, 30, "s"),
        vol.Required("central_stuck_s", default=current.get("central_stuck_s", 600)): _number(60, 3600, 30, "s"),
        vol.Required("central_keep_alive_s", default=current.get("central_keep_alive_s", 0)): _number(0, 600, 10, "s"),
        vol.Optional(CONF_PUMP, description={"suggested_value": current.get(CONF_PUMP)}): _entity("switch", "input_boolean"),
        vol.Required("central_pump_overrun_s", default=current.get("central_pump_overrun_s", 180)): _number(0, 1800, 30, "s"),
        vol.Required("central_pump_bypass", default=current.get("central_pump_bypass", False)): BooleanSelector(),
        # weekly pump exercise (0.39.0): with a pump entity only
        vol.Required("central_pump_exercise_s", default=current.get("central_pump_exercise_s", 60)): _number(0, 600, 10, "s"),
        vol.Required("central_pump_exercise_weekday", default=str(current.get("central_pump_exercise_weekday", 0))): SelectSelector(
            SelectSelectorConfig(options=[str(d) for d in range(7)], translation_key="weekday", mode=SelectSelectorMode.DROPDOWN)),
        vol.Required("central_pump_exercise_time", default=current.get("central_pump_exercise_time", "10:00")): TimeSelector(),
        vol.Required("central_pump_exercise_idle_days", default=current.get("central_pump_exercise_idle_days", 7)): _number(1, 30, 1, "d"),
        # modulating boiler (0.27.0): the highest flow request of the zones
        vol.Optional(CONF_FLOW, description={"suggested_value": current.get(CONF_FLOW)}): _entity("number", "input_number"),
        vol.Required("central_flow_min", default=current.get("central_flow_min", 25.0)): _number(15, 60, 1, "°C"),
        vol.Required("central_flow_max", default=current.get("central_flow_max", 75.0)): _number(30, 90, 1, "°C"),
        vol.Required("central_flow_default", default=current.get("central_flow_default", 55.0)): _number(20, 90, 1, "°C"),
    }


def _word_values(hass, entity_ids, current: dict, keys) -> dict:
    """0.52.0: a pick of a word source's own values (an input_select's options, an enum sensor's, its value now)
    for each key – shown only when one of the sources gives words; a value can also be typed in."""
    ids = [e for e in entity_ids or [] if e and str(e).split(".", 1)[0] in st_.WORD_DOMAINS]
    if not ids and not any(current.get(k) for k in keys):
        return {}
    values: list[str] = []
    for entity_id in ids:
        try:
            state = hass.states.get(entity_id) if hass is not None else None
        except AttributeError:
            state = None
        values += [v for v in st_.source_values(state) if v not in values]
    out: dict = {}
    for key in keys:
        saved = [str(v) for v in current.get(key) or []]
        picker = SelectSelector(SelectSelectorConfig(options=values + [v for v in saved if v not in values],
                                                     multiple=True, custom_value=True,
                                                     mode=SelectSelectorMode.DROPDOWN))
        out[vol.Optional(key, description={"suggested_value": saved} if saved else None)] = picker
    return out


def _hp_fields(source: str | None, control: str | None, current: dict, settings: bool, hass=None) -> dict:
    """Heat pump: its defrost / hot-water signals (optional) and, in the options, the run times and the hysteresis."""
    if source != "heat_pump":
        return {}
    out = {
        vol.Optional(CONF_HP_DEFROST, description={"suggested_value": current.get(CONF_HP_DEFROST)}): _entity("binary_sensor", "sensor", "switch", "input_boolean"),
        vol.Optional(CONF_HP_DHW, description={"suggested_value": current.get(CONF_HP_DHW)}): _entity("binary_sensor", "sensor", "switch", "input_boolean"),
    }
    if settings:
        out.update(_word_values(hass, (current.get(CONF_HP_DEFROST), current.get(CONF_HP_DHW)), current,
                                (CONF_HP_BUSY,)))
    if settings and drive(control).long_runs:
        cfg = HcConfig.from_mapping(current)
        out[vol.Required("hp_min_on_s", default=cfg.hp_min_on_s)] = _number(300, 7200, 60, "s")
        out[vol.Required("hp_min_off_s", default=cfg.hp_min_off_s)] = _number(120, 3600, 60, "s")
        if (drive(control).finish == ONOFF):
            out[vol.Required("onoff_hysteresis", default=cfg.onoff_hysteresis)] = _number(0.1, 2, 0.1, "°C")
    return out


def _floor_fields(system: str | None, source: str | None, control: str | None, current: dict) -> dict:
    """Floor heating with own control: the floor sensor and its limit (both required for an electric floor)."""
    if not str(system or "").startswith("floor") or not (drive(control).relay or drive(control).flow):
        return {}
    cfg = HcConfig.from_mapping({**source_defaults(system, source), **current})
    electric = electric_floor(system, source)
    floor_key = vol.Required(CONF_FLOOR) if electric and not current.get(CONF_FLOOR) else \
        vol.Optional(CONF_FLOOR, description={"suggested_value": current.get(CONF_FLOOR)})
    return {
        floor_key: _ent(CONF_FLOOR, "sensor"),
        # 0.37.0: 0 = by the covering and the probe position (core/floor.py); a stored value stays as it is
        vol.Required("floor_max", default=float(current.get("floor_max", 0.0) or 0.0)): _number(0, 40, 0.5, "°C"),
        vol.Required("floor_covering", default=covering_of(cfg.floor_covering) or "none"): _select(("none",) + COVERINGS, "floor_covering"),
        vol.Required("floor_probe", default=cfg.floor_probe if cfg.floor_probe in PROBES else "surface"): _select(PROBES, "floor_probe"),
        vol.Required("floor_hysteresis", default=cfg.floor_hysteresis): _number(0.2, 5, 0.1, "°C"),
        **_temper_fields(control, cfg),
    }


def _temper_fields(control: str | None, cfg: HcConfig) -> dict:
    """Floor tempering (0.35.0) and the floor fallback of a lost room thermometer (0.36.0): relay controls only."""
    if not drive(control).relay:
        return {}
    return {
        vol.Required("floor_temper", default=cfg.floor_temper): BooleanSelector(),
        vol.Required("floor_temper_offset", default=cfg.floor_temper_offset): _number(0, 8, 0.5, "°C"),
        vol.Required("floor_temper_night", default=cfg.floor_temper_night): _number(0, 30, 0.5, "°C"),
        vol.Required("floor_temper_hysteresis", default=cfg.floor_temper_hysteresis): _number(0.1, 2, 0.1, "°C"),
        vol.Required("floor_temper_room_margin", default=cfg.floor_temper_room_margin): _number(0.2, 3, 0.1, "°C"),
        vol.Required("floor_fallback", default=cfg.floor_fallback): BooleanSelector(),  # 0.36.0
    }


def _power_fields(source: str | None, current: dict, settings: bool) -> dict:
    """Electric heat on controlled (off-peak) power, and the storage heater (0.31.0)."""
    if source not in ELECTRIC_SOURCES:
        return {}

    def opt(key, *domains):
        return {vol.Optional(key, description={"suggested_value": current.get(key)}): _ent(key, *domains)}

    out = opt(CONF_POWER_AVAILABLE, "binary_sensor", "switch", "input_boolean")
    if source == "storage_heater":
        out.update(opt(CONF_DISCHARGE, "switch", "input_boolean", "fan"))
        if settings:
            cfg = HcConfig.from_mapping(current)
            out.update({
                vol.Required("storage_window_start", default=cfg.storage_window_start): TimeSelector(),
                vol.Required("storage_window_end", default=cfg.storage_window_end): TimeSelector(),
                vol.Required("storage_charge_h", default=cfg.storage_charge_h): _number(1, 12, 0.5, "h"),
                vol.Required("storage_bias", default=cfg.storage_bias): _number(-0.5, 0.5, 0.05),
                vol.Required("storage_discharge_hyst", default=cfg.storage_discharge_hyst): _number(0.1, 2, 0.1, "°C"),
            })
    return out


def _water_fields(system: str | None, source: str | None, current: dict, settings: bool) -> dict:
    """Fan coil (its fan, coil sensor) and district heating (return limit) – 0.32.0."""
    out: dict = {}

    def opt(key, *domains):
        return {vol.Optional(key, description={"suggested_value": current.get(key)}): _ent(key, *domains)}

    cfg = HcConfig.from_mapping({**source_defaults(system, source), **current})
    if system == "fan_coil":
        out.update({**opt(CONF_FAN, "fan"), **opt(CONF_COIL, "sensor")})
        if settings:
            out.update({
                vol.Required("fan_min_pct", default=cfg.fan_min_pct): _number(0, 100, 5, "%"),
                vol.Required("fan_overrun_s", default=cfg.fan_overrun_s): _number(0, 900, 30, "s"),
                vol.Required("fan_min_coil", default=cfg.fan_min_coil): _number(15, 50, 1, "°C"),
            })
    if source == "district_heating":
        out.update(opt(CONF_RETURN, "sensor"))
        if settings:
            out.update({
                vol.Required("return_max", default=cfg.return_max): _number(0, 70, 1, "°C"),
                vol.Required("return_hysteresis", default=cfg.return_hysteresis): _number(1, 10, 0.5, "°C"),
                # 0.58.0: how the flat is connected – only the house drawing uses it
                vol.Required("district_connection", default=current.get("district_connection") or "station"):
                    _select(("station", "direct"), "district_connection"),
            })
    return out


def _central_errors(hass, entry_id: str | None, values: dict) -> dict:
    """0.92.0 (audit HC-029 / 030 / 076): the flow limits in order, enough zones, and no output of another central."""
    errors = cross_errors(values)
    if not errors and (taken := taken_central_outputs(hass.config_entries.async_entries(DOMAIN), entry_id, values)):
        errors = {"base": "central_output_taken"}
    return errors


def _cycle_too_short(values: dict) -> bool:
    """0.48.1: with a valve delay, the cycle must hold the delay, the minimum run and the minimum pause."""
    try:
        delay = float(values.get("valve_delay_s") or 0.0)
        return delay > 0 and float(values.get("cycle_s", 0)) < min_cycle_s(
            delay, float(values.get("min_on_s", 0)), float(values.get("min_off_s", 0)))
    except (TypeError, ValueError):
        return False


MEASURES = "measures"  # 0.48.0: the settings' fold-out section of the measurements


def _leading_sensors(conf: dict) -> list[str]:
    """0.112.0: the thermometers of the leading room (the reading HC regulates by, when the rooms give it)."""
    rooms = conf.get("rooms") if isinstance(conf.get("rooms"), list) else []
    lead = conf.get("leading_room")  # core/room_model.CONF_LEADING
    for room in rooms:
        if isinstance(room, dict) and lead is not None and room.get("key") == lead:
            return [e for e in (room.get("sensors") or []) if isinstance(e, str)]
    return []


def _measure_section(system: str | None, source: str | None, control: str | None, current: dict,
                     has_rooms: bool) -> dict:
    """0.48.0: the optional measurements of this heat source in one fold-out section, with their limits.
    Fields the form shows elsewhere (district heating's return, floor cooling's humidity) stay where they are."""
    def opt(key, *domains):
        return {vol.Optional(key, description={"suggested_value": current.get(key)}): _ent(key, *domains)}

    fields: dict = {}
    for key in ms.fields_for(source):
        if key == CONF_RETURN and source == "district_heating":
            continue
        domains = ("sensor", "binary_sensor", "input_select", "input_text", "climate") if key in (
            "fault_code_entity", "source_state_entity") else ("sensor", "input_number")
        fields.update(opt(key, *domains))
    if source in ms.DHW_SOURCES and source != "heat_pump":  # a heat pump has it among its own signals
        fields.update(opt(CONF_HP_DHW, "binary_sensor", "sensor", "switch", "input_boolean"))
    cooling = source == "heat_pump" and str(system or "").startswith("floor") and drive(control).long_runs
    if not cooling:
        fields.update(opt(CONF_HUMIDITY, "sensor"))
    lim = ms.Limits.from_conf(current)
    if "pressure_entity" in ms.fields_for(source):
        fields[vol.Required("pressure_min", default=lim.pressure_min)] = _number(0, 5, 0.1, "bar")
        fields[vol.Required("pressure_max", default=lim.pressure_max)] = _number(0.5, 10, 0.1, "bar")
    if "fault_code_entity" in ms.fields_for(source):  # 0.48.1: the source's own "no fault" values
        fields[vol.Optional("fault_ok_values", description={"suggested_value": current.get("fault_ok_values")})] = \
            TextSelector()
    if "fuel_level_entity" in ms.fields_for(source):
        fields[vol.Required("fuel_min", default=lim.fuel_min)] = _number(0, 100, 1, "%")
    if not drive(control).managed:
        fields[vol.Required("starts_per_hour_max", default=lim.starts_per_hour_max)] = _number(0, 60, 1)
    if has_rooms:
        fields[vol.Required("radiator_cold_min", default=lim.radiator_cold_min)] = _number(5, 180, 5, "min")
    if not fields:
        return {}
    return {vol.Required(MEASURES): section(vol.Schema(fields), {"collapsed": True})}


def _cool_fields(system: str | None, source: str | None, control: str | None, current: dict) -> dict:
    """Floor cooling with dew point protection (0.29.0): a reversible heat pump on a floor, curve or on/off."""
    if source != "heat_pump" or not str(system or "").startswith("floor") or not drive(control).long_runs:
        return {}
    cfg = HcConfig.from_mapping(current)

    def opt(key, *domains):
        return {vol.Optional(key, description={"suggested_value": current.get(key)}): _ent(key, *domains)}

    out = {
        vol.Required("floor_cooling", default=cfg.floor_cooling): BooleanSelector(),
        **opt(CONF_HUMIDITY, "sensor"),
        **opt(CONF_COOL_MODE, "switch", "input_boolean"),
        vol.Required("target_cool", default=cfg.target_cool): _number(20, 30, 0.5, "°C"),
        vol.Required("dew_margin", default=cfg.dew_margin): _number(1, 5, 0.5, "°C"),
        vol.Required("floor_min_cool", default=cfg.floor_min_cool): _number(16, 24, 0.5, "°C"),
    }
    if drive(control).flow:
        out.update({
            **opt(CONF_COOL_FLOW, "number", "input_number"),
            vol.Required("cool_flow", default=cfg.cool_flow): _number(12, 24, 0.5, "°C"),
            vol.Required("cool_flow_max", default=cfg.cool_flow_max): _number(16, 26, 0.5, "°C"),
        })
    return out



# --- 0.49.0: fold-out sections, the fuel picker, first suggestions --------------------------------------------------
ENTITY_MORE = "more"  # the entities step: everything beyond the few a first setup needs
_ENTITY_TOP = (CONF_INDOOR, CONF_DEMAND, CONF_EXTERNAL, CONF_FLOW, CONF_HEAT_ENABLE, CONF_ACTUATOR, CONF_OUTDOOR,
               CONF_WINDOWS, CONF_PRESENCE)
# the settings: the targets and the night stay on top, the rest folds out by topic (the measurements as in 0.48.0)
SETTINGS_SECTIONS: dict[str, tuple[str, ...]] = {
    "regulation": (CONF_CONTROL, "cycle_s", "min_on_s", "min_off_s", "valve_delay_s", "coast_window_s",
                   "pwm_midcycle_start", "pwm_carry", "catchup_gap", "catchup_after_s", "catchup_release",
                   "catchup_low", "catchup_low_limit", "catchup_low_gap", "catchup_low_after_s",
                   "catchup_low_floor_after_s", "catchup_low_release", "catchup_low_floor_release", "catchup_low_confirm_s",
                   "tpi_coef_int", "tpi_coef_ext", "pre_change_s", "yield_margin", "pid_kp", "pid_ki_per_hour",
                   "pid_kd", "pid_d_filter_s", "curve_slope", "curve_shift", "flow_min", "flow_max", "room_kp",
                   "room_ki_per_hour", "hp_min_on_s", "hp_min_off_s", "onoff_hysteresis", "ac_ki_per_hour",
                   "ac_min_change_s", CONF_ASSIST, "assist_delay_s", "assist_max_setpoint", "storage_window_start", "storage_window_end", "storage_charge_h",
                   "storage_bias", "storage_discharge_hyst", "fan_min_pct", "fan_overrun_s", "fan_min_coil",
                   "keep_alive_s", CONF_KEEP_ALIVE_SCRIPT),
    "functions": ("season_enabled", "season_off_above", "season_on_below", CONF_PRESENCE_HOME,
                  CONF_PRESENCE_VACATION, "boost_enabled", "learning_enabled", "shadow_regulator", "ai_task_entity",
                  "ai_report_time", "adopt_manual",
                  CONF_TARGET_SOURCE, CONF_DEMAND),
    "protection": (CONF_SAFETY, CONF_WINDOWS, CONF_WINDOW_DROP, "window_drop_rate", "frozen_after_h", "frozen_burn_min",
                   "plaus_indoor_min",
                   CONF_VALVE_FEEDBACK, "zone_own_mixer", "valve_exercise", "exercise_weekday", "exercise_time",
                   "exercise_s", CONF_RETURN, "return_max", "return_hysteresis"),
    "floor": (CONF_FLOOR, "floor_max", "floor_covering", "floor_probe", "floor_hysteresis", "floor_temper",
              "floor_temper_offset", "floor_temper_night", "floor_temper_hysteresis", "floor_temper_room_margin",
              "floor_fallback", "floor_cooling", CONF_HUMIDITY, CONF_COOL_MODE, "dew_margin", "floor_min_cool",
              CONF_COOL_FLOW, "cool_flow", "cool_flow_max"),
    "devices": ("district_connection", CONF_FLAME, CONF_BOILER_POWER, "power_idle_w", "power_burn_w", "boiler_power_kw", "load_limit_kw",
                CONF_HP_DEFROST, CONF_HP_DHW, CONF_HP_BUSY, CONF_POWER_AVAILABLE, CONF_DISCHARGE, CONF_FAN, CONF_COIL),
    "energy": (CONF_HEAT_ENERGY, CONF_HEAT_FUEL, CONF_HEAT_EFFICIENCY, CONF_GAS_VALUE, CONF_ENERGY_FACTOR, CONF_EXTRA_FACTOR,
               CONF_BOILER_PRICE, CONF_OTHER_PRICE, CONF_BOILER_PRICE_MANUAL, CONF_OTHER_PRICE_MANUAL,
               CONF_BOILER_LIMIT, CONF_OTHER_LIMIT, CONF_COP_HIGH, CONF_COP_LOW),
    "adjoining": (CONF_ZONE_TEMP, CONF_ZONE_DOORS, CONF_ZONE_DIFF, CONF_HOUSE_LINK, CONF_HOME_NAME),
    # 0.76.0
    "guard": (CONF_GUARD_URL, CONF_GUARD_TOKEN, CONF_GUARD_PASSWORD, CONF_GUARD_PUSH, "guard_sp", "guard_hyst", "guard_no_sensor",
              "guard_duty_on_s", "guard_duty_off_s", "guard_max_on_s", "guard_every_s", "guard_ttl_s"),
    # 0.50.0
    "house": ("house_loss_w_k", "house_gains_kw", "house_tau_h", "optimal_start", "optimal_start_max_min",
              "optimal_start_lag_min", "preheat_hold_min", "pre_change_max_s", "pre_change_sag", "mould_frsi", "house_area_m2",
              "dhw_kwh_year", "aux_kwh_year", "primary_factor", CONF_RATING_OUTDOOR),
}
_SETTINGS_SECTION_OF = {k: name for name, keys in SETTINGS_SECTIONS.items() for k in keys}


HOUSE_WORDS = {"hu": {"auto": "Automatikus (a helyisége területe szerint)", "own": "Önálló ház",
                       "of": "{title} házának része"},
               "en": {"auto": "Automatic (by its room's area)", "own": "A house of its own", "of": "Part of {title}'s house"}}


def _house_others(flow) -> list:
    """0.53.0: the other HC instances this one may belong to."""
    hass = getattr(flow, "hass", None)
    entry = getattr(flow, "config_entry", None)
    if hass is None:
        return []
    try:
        return [e for e in hass.config_entries.async_entries(DOMAIN) if entry is None or e.entry_id != entry.entry_id]
    except Exception:
        return []


def _house_value(flow, current: dict) -> str:
    value = str(current.get(CONF_HOUSE_LINK) or "auto")
    if value in ("auto", "own") or any(e.entry_id == value for e in _house_others(flow)):
        return value
    return "auto"  # the chosen host was deleted


def _house_select(flow, current: dict) -> SelectSelector:
    try:
        lang = flow._lang()
    except Exception:
        lang = "en"
    w = HOUSE_WORDS.get(lang, HOUSE_WORDS["en"])
    options = [{"value": "auto", "label": w["auto"]}, {"value": "own", "label": w["own"]}]
    options += [{"value": e.entry_id, "label": w["of"].format(title=e.title)} for e in _house_others(flow)]
    return SelectSelector(SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN))


def _must_fill(marker) -> bool:
    return isinstance(marker, vol.Required) and marker.default is vol.UNDEFINED


def _grouped(fields: dict, section_of: dict[str, str], order) -> dict:
    """The fields with a section on top stay on top; the others go into fold-out sections in `order`. A section
    that holds a field still to be filled opens by itself."""
    top: dict = {}
    groups: dict[str, dict] = {}
    for marker, selector in fields.items():
        name = section_of.get(str(marker))
        if name is None:
            top[marker] = selector
        else:
            groups.setdefault(name, {})[marker] = selector
    for name in order:
        if name in groups:
            top[vol.Required(name)] = section(vol.Schema(groups[name]),
                                              {"collapsed": not any(_must_fill(m) for m in groups[name])})
    return top


def _flat(user_input: dict, names) -> dict:
    """A form's answer with its sections opened out: every field on one level, as the settings are stored."""
    out = dict(user_input)
    for name in names:
        out.update(out.pop(name, None) or {})
    return out


def _field_error(key: str, code: str, section_of: dict[str, str]) -> dict:
    """An error of a field inside a fold-out section is shown above the form (a section shows no field error)."""
    return {"base" if key in section_of else key: code}


def _fuel_fields(current: dict) -> dict:
    """0.49.0: the fuel and the efficiency work the energy factor out; the number itself is kept for "custom".
    0.52.0: the natural gas's heating value is shown and can be changed (it was a fixed Hungarian 9.61 kWh/m³)."""
    return {
        vol.Required(CONF_HEAT_FUEL, default=fl.default_fuel(current)): _select(fl.FUELS, "heat_fuel"),
        vol.Required(CONF_HEAT_EFFICIENCY, default=float(current.get(CONF_HEAT_EFFICIENCY, fl.DEFAULT_EFFICIENCY))):
            _number(30, 120, 1, "%"),
        vol.Required(CONF_GAS_VALUE, default=fl.gas_value(current.get(CONF_GAS_VALUE))): _number(5, 15, 0.01, "kWh/m³"),
        vol.Required(CONF_ENERGY_FACTOR, default=float(current.get(CONF_ENERGY_FACTOR, fl.DEFAULT_FACTOR))):
            _number(0.01, 100, 0.01, "kWh"),
    }


def _with_fuel(hass, values: dict, source: str | None) -> dict:
    """The answer with the energy factor worked out of the fuel (the meter's unit for "auto")."""
    if CONF_HEAT_FUEL not in values:
        return values
    unit = None
    if (meter := values.get(CONF_HEAT_ENERGY)) and hass is not None:
        try:
            st = hass.states.get(meter)
            unit = st.attributes.get("unit_of_measurement") if st is not None else None
        except AttributeError:
            unit = None
    return {**values, CONF_ENERGY_FACTOR: fl.energy_factor(values.get(CONF_HEAT_FUEL), values.get(CONF_HEAT_EFFICIENCY),
                                                           unit, source, values.get(CONF_ENERGY_FACTOR),
                                                           values.get(CONF_GAS_VALUE))}


def _suggested(hass) -> dict:
    """First suggestions of the manual setup (rooms_ha.suggest_entities); none without a running Home Assistant."""
    try:
        return suggest_entities(hass) if hass is not None else {}
    except Exception:  # noqa: BLE001 – a suggestion must never break the setup
        return {}


def _key(required: bool, key: str, suggestion=None):
    desc = {"suggested_value": suggestion} if suggestion not in (None, [], "") else None
    cls = vol.Required if required else vol.Optional
    return cls(key, description=desc) if desc else cls(key)


class HcConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    def _name_taken(self, name: str) -> bool:
        name = str(name or "").strip().casefold()
        return any(str(e.title).strip().casefold() == name or str(e.data.get(CONF_NAME, "")).strip().casefold() == name
                   for e in self._async_current_entries(include_ignore=False))

    def _free_name(self, base: str = "HC Thermostat") -> str:
        """0.45.0: a default name no instance has yet (HC Thermostat, HC Thermostat 2, …)."""
        name, n = base, 1
        while self._name_taken(name):
            n += 1
            name = f"{base} {n}"
        return name

    async def async_step_user(self, user_input=None):
        if user_input is None and not getattr(self, "_manual", False):
            return await self.async_step_start()
        errors = {}
        if user_input is not None and not str(user_input.get(CONF_NAME) or "").strip():
            errors[CONF_NAME] = "name_required"  # 0.92.0 (audit HC-031): a name of spaces only would be empty
        elif user_input is not None and self._name_taken(user_input[CONF_NAME]):
            errors[CONF_NAME] = "name_taken"  # 0.45.0: a field error; before, the flow aborted and the input was lost
        elif user_input is not None:
            user_input = {**user_input, CONF_NAME: str(user_input[CONF_NAME]).strip()}
            self._data.update(user_input)
            if user_input.get(CONF_ROLE) == "central":
                return await self.async_step_central()
            if user_input.get(CONF_ROLE) == "buffer":
                return await self.async_step_buffer()
            if user_input.get(CONF_ROLE) == "circuit":
                return await self.async_step_circuit()
            if user_input.get(CONF_ROLE) == "hp_coord":
                return await self.async_step_hp_coord()
            if user_input.get(CONF_ROLE) == "lite":  # 0.79.2
                return await self.async_step_lite()
            return await self.async_step_control()
        last = user_input or {}
        schema = vol.Schema({
            vol.Required(CONF_NAME, default=last.get(CONF_NAME) or self._free_name()): TextSelector(),
            vol.Required(CONF_ROLE, default=last.get(CONF_ROLE, "standalone")): _select(ROLES, "role"),
            vol.Required(CONF_HEAT_SOURCE, default=last.get(CONF_HEAT_SOURCE, "onoff_boiler")): _select(SOURCES, "heat_source"),
            vol.Required(CONF_SYSTEM, default=last.get(CONF_SYSTEM, "radiator_single")): _select(SYSTEMS, "system"),
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_start(self, user_input=None):
        """0.47.0: the wizard (recommended) or the step-by-step setup (a menu step needs its own method)."""
        return self.async_show_menu(step_id="start", menu_options=["open_wizard", "manual"])

    async def async_step_open_wizard(self, user_input=None):
        """0.47.0: the setup wizard from "Add integration" – its panel is served now (before, only after the first
        instance), and the flow ends with a link to it."""
        # 0.108.0 (M6a): Home Assistant sets the integration up (its entry point serves the panel and the commands),
        # so the settings do not reach into the designer
        from homeassistant.setup import async_setup_component
        from .const import PANEL_URL
        try:
            if not await async_setup_component(self.hass, DOMAIN, {}):
                return await self.async_step_manual()
        except Exception:  # noqa: BLE001 – no panel: the manual setup still works
            return await self.async_step_manual()
        return self.async_abort(reason="use_wizard", description_placeholders={"url": f"/{PANEL_URL}"})

    async def async_step_manual(self, user_input=None):
        self._manual = True
        return await self.async_step_user()

    async def async_step_basics(self, user_input=None):
        """0.47.0: the targets, the night and – for a relay – the cycle, the minimum run and pause and the useful heat
        delay, before the instance is created (they were only in the options before)."""
        data = self._data
        ctl, source, system = data[CONF_CONTROL], data[CONF_HEAT_SOURCE], data[CONF_SYSTEM]
        errors = {}
        if user_input is not None:
            if _cycle_too_short(user_input):
                errors["cycle_s"] = "cycle_too_short"  # 0.48.1: no useful heat left after the valve delay
            elif cross_errors(user_input):
                errors = cross_errors(user_input)  # 0.92.0 (audit HC-064)
            else:
                return self.async_create_entry(title=data[CONF_NAME], data={**data, **user_input})
        cfg = HcConfig.from_mapping(data)
        temp = _number(5, 30, 0.5, "°C")
        fields = {
            vol.Required("target_home", default=cfg.target_home): temp,
            vol.Required("target_night", default=cfg.target_night): temp,
            vol.Required("target_away", default=cfg.target_away): temp,
            vol.Required("night_start", default=cfg.night_start): TimeSelector(),
            vol.Required("night_end", default=cfg.night_end): TimeSelector(),
        }
        if drive(ctl).relay:
            fields[vol.Required("cycle_s", default=cfg.cycle_s)] = _number(300, 7200, 60, "s")
            fields[vol.Required("min_on_s", default=cfg.min_on_s)] = _number(0, 3600, 30, "s")
            fields[vol.Required("min_off_s", default=cfg.min_off_s)] = _number(0, 3600, 30, "s")
        if drive(ctl).pwm_cycle and system != "room_unit":
            fields[vol.Required("valve_delay_s", default=cfg.valve_delay_s)] = _number(0, 1800, 30, "s")
        return self.async_show_form(step_id="basics", data_schema=vol.Schema(fields), errors=errors,
                                    description_placeholders={"name": data[CONF_NAME]})

    async def async_step_wizard(self, data):
        """An instance put together in the setup wizard (already validated there); starts in shadow mode, or live
        when the user ticked "start live" on the wizard's summary (0.45.0)."""
        self._async_abort_entries_match({CONF_NAME: data[CONF_NAME]})
        mode = MODE_ACTIVE if data.get(CONF_MODE) == MODE_ACTIVE else MODE_SHADOW
        return self.async_create_entry(title=data[CONF_NAME], data={**data, CONF_MODE: mode})

    async def async_step_central(self, user_input=None):
        """Central boiler: the zone thermostats it gathers and the boiler relay it switches."""
        errors = {}
        if user_input is not None:
            errors = _central_errors(self.hass, None, user_input)  # 0.92.0
            if not errors:
                data = {**self._data, **user_input, CONF_MODE: MODE_SHADOW}  # Going live is a separate step.
                return self.async_create_entry(title=self._data[CONF_NAME], data=data)
        return self.async_show_form(step_id="central", data_schema=vol.Schema(_central_fields(user_input or {})),
                                    errors=errors)

    async def async_step_buffer(self, user_input=None):
        """Buffer tank: charges the tank by its temperatures; starts in shadow mode."""
        errors = {}
        if user_input is not None:
            if user_input["buffer_off"] <= user_input["buffer_on"]:
                errors["buffer_off"] = "buffer_order"
            elif float(user_input.get("buffer_base_temp", 25.0)) >= float(user_input["buffer_off"]):
                errors["buffer_base_temp"] = "buffer_base_order"  # 0.92.1 (audit HC-166)
            else:
                return self.async_create_entry(title=self._data[CONF_NAME], data={**self._data, **user_input, CONF_MODE: MODE_SHADOW})
        return self.async_show_form(step_id="buffer", data_schema=vol.Schema(_buffer_fields(user_input or {})), errors=errors)

    async def async_step_circuit(self, user_input=None):
        """Mixing circuit (0.54.0, shadow only): its type, zones, outdoor thermometer and tank."""
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_circuit_settings()
        return self.async_show_form(step_id="circuit", data_schema=vol.Schema(_circuit_fields(self.hass, {})))

    async def async_step_circuit_settings(self, user_input=None):
        errors = _circuit_errors(user_input) if user_input is not None else {}
        preview = bool(user_input and user_input.pop("circuit_preview", False))
        if user_input is not None and not errors and not preview:
            return self.async_create_entry(title=self._data[CONF_NAME], data={**self._data, **user_input, CONF_MODE: MODE_SHADOW})
        kind = self._data.get("circuit_kind", "radiator")
        values = {**self._data, **(user_input or {})}
        fields = _circuit_settings(values, kind)
        return self.async_show_form(step_id="circuit_settings", data_schema=vol.Schema(fields), errors=errors,
                                    description_placeholders={"curve": curve_preview(self.hass, values, kind)})

    async def async_step_lite(self, user_input=None):
        """0.79.2: HC Lite – the script's address (printed by upload_shelly.py --lite), its token, the device password."""
        found: dict = {}
        errors = await _lite_check(self.hass, user_input, found) if user_input is not None else {}
        if user_input is not None and not errors:
            self._data.update(user_input)
            self._lite_cfg = found.get("cfg")  # 0.82.2: the form starts from what the relay already holds
            return await self.async_step_lite_settings()
        return self.async_show_form(step_id="lite", data_schema=vol.Schema(_lite_conn_fields(user_input or {})),
                                    errors=errors)

    async def async_step_lite_settings(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title=self._data[CONF_NAME], data={**self._data, **user_input,
                                                                             CONF_MODE: MODE_SHADOW})
        # 0.82.2: a relay set up on its own web page (maybe live, not in shadow) keeps its settings when added to HA
        from .core.lite import options_from_device
        cfg = getattr(self, "_lite_cfg", None)
        return self.async_show_form(step_id="lite_settings",
                                    data_schema=vol.Schema(_lite_settings_fields(options_from_device(cfg) if cfg else {})))

    async def async_step_hp_coord(self, user_input=None):
        """Heat pump coordination (0.55.0, shadow only): needs a buffer instance."""
        if not _buffers(self.hass):
            return self.async_abort(reason="no_buffer")
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_hp_coord_settings()
        return self.async_show_form(step_id="hp_coord", data_schema=vol.Schema(_hpc_fields(self.hass, {})))

    async def async_step_hp_coord_settings(self, user_input=None):
        user_input = _flat(user_input, HPC_SECTIONS) if user_input is not None else None  # 0.65.2: fold-out sections
        errors = _hpc_section_errors(user_input) if user_input is not None else {}
        if user_input is not None and not errors:
            return self.async_create_entry(title=self._data[CONF_NAME], data={**self._data, **user_input, CONF_MODE: MODE_SHADOW})
        return self.async_show_form(step_id="hp_coord_settings", data_schema=vol.Schema(_hpc_form({**self._data, **(user_input or {})})), errors=errors)

    async def async_step_control(self, user_input=None):
        source, system = self._data[CONF_HEAT_SOURCE], self._data[CONF_SYSTEM]
        matrix = cell(system, source)
        risky = matrix.status == Status.NOT_RECOMMENDED
        errors = {}
        if user_input is not None:
            if risky and not user_input.get(CONF_CONFIRM):
                errors[CONF_CONFIRM] = "confirm_required"
            else:
                self._data[CONF_CONTROL] = user_input[CONF_CONTROL]
                return await self.async_step_entities()
        options = controls(source, system)  # fan coil: its own valve; curve = heating curve (EXPERIMENTAL); tpi/pid also as relay mode of a modulating boiler
        fields: dict = {vol.Required(CONF_CONTROL, default=options[0]): _select(options, "control")}
        if risky:
            fields[vol.Required(CONF_CONFIRM, default=False)] = BooleanSelector()
        # 0.45.0: the flow does not know the user's language – both languages go in, and each translation (hu.json,
        # en.json) uses its own; "status" / "advice" stay for a translation that still names them
        language = self.hass.config.language or "en"
        status_hu, status_en = _STATUS_TEXT[matrix.status.value]
        # each translation shows its own language and hides the other in an HTML comment (same placeholders in
        # every translation, as Home Assistant checks)
        return self.async_show_form(
            step_id="control", data_schema=vol.Schema(fields), errors=errors,
            description_placeholders={
                "status_hu": status_hu, "status_en": status_en, "advice_hu": matrix.text_hu, "advice_en": matrix.text_en,
                "status": status_hu if language.startswith("hu") else status_en,
                "advice": matrix.text_hu if language.startswith("hu") else matrix.text_en,
            },
        )

    async def async_step_entities(self, user_input=None):
        external = drive(self._data[CONF_CONTROL]).managed
        curve = drive(self._data[CONF_CONTROL]).flow
        relay = drive(self._data[CONF_CONTROL]).relay
        source = self._data[CONF_HEAT_SOURCE]
        errors = {}
        if user_input is not None:
            user_input = _flat(user_input, (ENTITY_MORE,))  # 0.49.0: the fold-out part
        if user_input is not None and not user_input.get(CONF_INDOOR) and not user_input.get(CONF_DEMAND):
            errors[CONF_INDOOR] = "indoor_required"  # a room thermometer, or a wall thermostat's contact (0.38.0)
        elif user_input is not None and user_input.get(CONF_EXTERNAL) in excluded_climates(self.hass):
            errors[CONF_EXTERNAL] = "climate_taken"  # 0.45.0: an HC thermostat or another instance's device
        elif user_input is not None and cross_errors(user_input).get(CONF_EXTRA_HEAT):
            errors["base"] = "extra_same_meter"  # 0.92.1 (audit HC-199)
        elif user_input is not None:
            user_input = _with_fuel(getattr(self, "hass", None), user_input, source)  # 0.49.0
            data = {
                **self._data, **user_input, **default_timing(self._data[CONF_SYSTEM], source),
                **(default_curve(self._data[CONF_SYSTEM], source) if curve else {}),
                CONF_MODE: MODE_SHADOW,  # Going live is always a separate, explicit step.
            }
            if data.get(CONF_ROLE) == "zone" and drive(data[CONF_CONTROL]).pwm_cycle:
                data["valve_exercise"] = True  # summer valve exercise of the zone's own actuator
            self._data = data
            return await self.async_step_basics()  # 0.47.0: the targets and the timing already at the first setup
        # 0.49.0: the pickers come pre-filled where Home Assistant tells enough (never the relay or a thermostat)
        sug = _suggested(getattr(self, "hass", None))
        if source not in ("onoff_boiler", "modulating_boiler"):
            sug.pop(CONF_HEAT_ENERGY, None)  # a gas meter belongs to a gas boiler only
        # a relay control may take its demand from a wired wall thermostat (0.38.0): then no room thermometer is needed
        fields: dict = {_key(not relay, CONF_INDOOR, sug.get(CONF_INDOOR)): _ent(CONF_INDOOR, "sensor")}
        if relay:
            fields[vol.Optional(CONF_DEMAND)] = _ent(CONF_DEMAND, "binary_sensor", "input_boolean", "switch")
        if external:
            # 0.45.0: not an HC thermostat, nor a climate another instance drives
            fields[vol.Required(CONF_EXTERNAL)] = EntitySelector(EntitySelectorConfig(
                domain="climate", exclude_entities=excluded_climates(self.hass)))
        elif curve:
            fields[vol.Required(CONF_FLOW)] = _entity("number", "input_number")
            fields[vol.Optional(CONF_HEAT_ENABLE)] = _entity("switch", "input_boolean")
        elif drive(self._data[CONF_CONTROL]).switches:  # 0.81.0: TRV heads only – no relay; the heads come in the rooms
            fields[vol.Required(CONF_ACTUATOR)] = _entity("switch", "input_boolean")
        fields[_key(curve, CONF_OUTDOOR, sug.get(CONF_OUTDOOR))] = _ent(CONF_OUTDOOR, "sensor", "weather")  # the curve needs it
        fields[vol.Optional(CONF_WINDOWS)] = _ent(CONF_WINDOWS, "binary_sensor", multiple=True)
        fields[_key(False, CONF_PRESENCE, sug.get(CONF_PRESENCE))] = \
            _ent(CONF_PRESENCE, "person", "sensor", "binary_sensor", "input_select", multiple=True)
        # 0.49.0: everything below folds out ("more") – a first setup does not need it
        fields[vol.Optional(CONF_REFERENCE)] = _entity("binary_sensor", "switch", "climate", "input_boolean")
        fields[_key(False, CONF_HEAT_ENERGY, sug.get(CONF_HEAT_ENERGY))] = _ent(CONF_HEAT_ENERGY, "sensor")
        fields.update(_fuel_fields({}))
        fields[vol.Optional(CONF_EXTRA_HEAT)] = _ent(CONF_EXTRA_HEAT, "sensor")
        fields[vol.Optional(CONF_EXTRA_FACTOR, default=3.0)] = _number(0.1, 10, 0.1, "×")
        if source != "external_heat" and drive(self._data[CONF_CONTROL]).switches:  # 0.47.0: HC does not drive that heat source
            fields[vol.Optional("boiler_power_kw", default=0.0)] = _number(0, 100, 0.1, "kW")
        # 0.45.0: the adjoining room (a second heat source behind a door) is rare – it is set in the options
        if self._data.get(CONF_ROLE) == "zone":
            fields[vol.Optional(CONF_VALVE_FEEDBACK)] = _entity(*_FEEDBACK_DOMAINS)
        fields.update(_floor_fields(self._data[CONF_SYSTEM], source, self._data[CONF_CONTROL], {}))
        fields.update(_hp_fields(source, self._data[CONF_CONTROL], {}, settings=False))
        fields.update(_power_fields(source, {}, settings=False))
        fields.update(_water_fields(self._data[CONF_SYSTEM], source, {}, settings=False))
        fields[vol.Optional(CONF_TARGET_SOURCE)] = _entity("climate", "number", "input_number")
        more = {str(m): ENTITY_MORE for m in fields if str(m) not in _ENTITY_TOP and not _must_fill(m)}
        return self.async_show_form(step_id="entities", data_schema=vol.Schema(_grouped(fields, more, (ENTITY_MORE,))),
                                    errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> "HcOptionsFlow":
        return HcOptionsFlow()


class HcOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None):
        """0.45.0: a menu first – all settings, or only going live (back to shadow) with one confirmation."""
        current = {**self.config_entry.data, **self.config_entry.options}
        if not hasattr(self, "_labels"):  # 0.88.0: for the "what changes" page of every save
            self._labels = await hist.async_labels(self.hass, _lang_of(self))
            self._history = await hist.async_load(self.hass, self.config_entry.entry_id)
        if current.get(CONF_ROLE) == "central":
            return await self.async_step_central(user_input)
        if current.get(CONF_ROLE) == "buffer":
            return await self.async_step_buffer(user_input)
        if current.get(CONF_ROLE) == "circuit":
            return await self.async_step_circuit(user_input)
        if current.get(CONF_ROLE) == "hp_coord":
            return await self.async_step_hp_coord(user_input)
        if current.get(CONF_ROLE) == "lite":  # 0.79.2
            return await self.async_step_lite(user_input)
        live = current.get(CONF_MODE, MODE_SHADOW) == MODE_ACTIVE
        self._settings = None  # 0.86.0: the presets reached from the menu save on their own
        # 0.86.0: by task, the everyday ones first – how warm and when, the presets, why (not) heating, the
        # thermometers and windows, the rooms; the expert settings and another control last
        menu = ["targets", "presets", "check", "sensors"]
        if _rooms_ok(current, current.get(CONF_CONTROL, "tpi")):
            menu.append("rooms")  # 0.46.0: straight to the rooms, saved on their own
        menu += ["goal", "profile"]  # 0.89.0 / 0.89.0: goals instead of parameters, the system's recommendation
        menu += ["settings", "change_control"]  # 0.49.0: another control without a new instance
        if self._history:
            menu.append("restore")  # 0.88.0: back to an earlier setting
        return self.async_show_menu(step_id="init", menu_options=[*menu, "go_shadow" if live else "go_live"],
                                    description_placeholders={"status": await self._status_line()})

    @staticmethod
    def _defaults() -> dict:
        from .core.central import CentralConfig
        return sd.defaults_of(HcConfig, BufferConfig, CircuitConfig, HpConfig, WoodConfig, HeatMeterConfig, CentralConfig)

    # --- 0.88.0: every save shows what it changes first; the settings before it go to the history ---------------
    def async_create_entry(self, *, data, **kwargs):
        if getattr(self, "_committing", False):
            return super().async_create_entry(data=data, **kwargs)
        before = {**self.config_entry.data, **self.config_entry.options}
        changed = sd.changes(before, {**self.config_entry.data, **data}, defaults=self._defaults())
        if not changed:  # saved as it was, or only the mode (going live has its own confirmation)
            return super().async_create_entry(data=data, **kwargs)
        self._pending = (data, changed)
        return self.async_show_form(step_id="confirm_changes", data_schema=vol.Schema({}),
                                    description_placeholders=self._changes_placeholders(before, {**self.config_entry.data, **data}))

    def _changes_placeholders(self, before: dict, after: dict) -> dict:
        lang = _lang_of(self)
        rows = sd.lines(before, after, lang, getattr(self, "_labels", None) or {},
                        hist.entity_names(self.hass, before, after), self._defaults())
        return {"name": self.config_entry.title, "changes": sd.as_markdown(rows, lang)}

    async def _commit(self, data: dict, changed: list[str]):
        await hist.async_push(self.hass, self.config_entry.entry_id, dict(self.config_entry.options), changed)
        self._committing = True
        return self.async_create_entry(data=data)

    async def async_step_confirm_changes(self, user_input=None):
        data, changed = self._pending
        return await self._commit(data, changed)

    def _history_label(self, item: dict, lang: str) -> str:
        try:
            at = dt_util.as_local(dt_util.parse_datetime(item["at"])).strftime("%m-%d %H:%M")
        except Exception:
            at = "?"
        labels = getattr(self, "_labels", None) or {}
        what = [labels.get(k) or k for k in item.get("changed") or []]
        more = f" +{len(what) - 3}" if len(what) > 3 else ""
        if lang == "hu":
            return f"{at} előtti állapot (akkor változott: {', '.join(what[:3])}{more})"
        return f"As before {at} (changed then: {', '.join(what[:3])}{more})"

    async def async_step_restore(self, user_input=None):
        """0.88.0: pick an earlier setting – each is how the settings were right before a save."""
        items = getattr(self, "_history", None) or await hist.async_load(self.hass, self.config_entry.entry_id)
        if not items:
            return await self.async_step_init()
        if user_input is not None:
            self._restore_item = items[min(int(user_input.get("version", 0)), len(items) - 1)]
            return await self.async_step_restore_confirm()
        lang = _lang_of(self)
        choices = [{"value": str(i), "label": self._history_label(it, lang)} for i, it in enumerate(items)]
        return self.async_show_form(step_id="restore", data_schema=vol.Schema({
            vol.Required("version", default="0"): SelectSelector(SelectSelectorConfig(
                options=choices, mode=SelectSelectorMode.LIST))}),
            description_placeholders={"name": self.config_entry.title})

    def _restored(self) -> dict:
        data = {k: v for k, v in self._restore_item["options"].items() if k != CONF_MODE}
        if CONF_MODE in self.config_entry.options:  # the mode (live / shadow) is never restored
            data[CONF_MODE] = self.config_entry.options[CONF_MODE]
        if self._restore_switches_control(data):
            # 0.90.2 (review): another control or another output comes back as "another control" does – in shadow
            # mode, so going live runs the checklist again
            data[CONF_MODE] = MODE_SHADOW
        return data

    def _restore_switches_control(self, data: dict) -> bool:
        outputs_of = pv.ask(self.hass, "outputs_of")  # 0.108.0 (M6a): offered by the entry point
        if outputs_of is None:  # not set up: count it as changed – the instance goes back to shadow mode
            return True
        now = {**self.config_entry.data, **self.config_entry.options}
        then = {**self.config_entry.data, **data}
        return (now.get(CONF_CONTROL) != then.get(CONF_CONTROL)
                or sorted(outputs_of(now)) != sorted(outputs_of(then)))

    async def async_step_restore_confirm(self, user_input=None):
        data = self._restored()
        before = {**self.config_entry.data, **self.config_entry.options}
        after = {**self.config_entry.data, **data}
        if user_input is not None:
            return await self._commit(data, sd.changes(before, after, defaults=self._defaults()))
        hu = _lang_of(self) == "hu"
        note = (("A visszaállítás más vezérlést vagy kimenetet hoz vissza, ezért a példány **árnyék módba kerül**; "
                 "élesíteni az ellenőrzőlistán át lehet újra.") if hu else
                ("The restore brings back another control or output, so the instance goes to **shadow mode**; going "
                 "live again runs the checklist.")) if self._restore_switches_control(data) else \
            ("Az üzemmód (éles vagy árnyék) nem változik." if hu else "The mode (live or shadow) does not change.")
        return self.async_show_form(step_id="restore_confirm", data_schema=vol.Schema({}),
                                    description_placeholders={**self._changes_placeholders(before, after), "mode_note": note})

    # --- 0.89.0: the system's recommendation; 0.89.0: goals instead of parameters ---------------------------------
    def _val(self, key: str, value, lang: str) -> str:
        if isinstance(value, (int, float)) and not isinstance(value, bool) and key.endswith("_s"):
            m = float(value) / 60
            unit = "perc" if lang == "hu" else "min"
            return f"{sd.fmt(m, lang)} {unit}"
        return sd.fmt(value, lang)

    def _row(self, key: str, old, new, lang: str) -> str:
        label = (getattr(self, "_labels", None) or {}).get(key) or key
        return f"{label}: {self._val(key, old, lang)} → {self._val(key, new, lang)}"

    async def async_step_profile(self, user_input=None):
        """0.89.0: what HC recommends for this heat source and system, where the settings differ; nothing is ticked
        – what is ticked goes through the "what changes" page."""
        lang = _lang_of(self)
        current = {**self.config_entry.data, **self.config_entry.options}
        recs = tn.profile(current)
        if user_input is not None:
            chosen = set(user_input.get("adopt") or [])
            changes = {r.key: r.recommended for r in recs if r.key in chosen}
            if not changes:
                return await self.async_step_init()
            return self.async_create_entry(data={**self.config_entry.options, **changes})
        words = tn.REASONS["hu" if lang == "hu" else "en"]
        if not recs:
            return self.async_show_form(step_id="profile", data_schema=vol.Schema({}), description_placeholders={
                "name": self.config_entry.title,
                "list": "Minden beállítás a rendszerhez ajánlott szerint van." if lang == "hu"
                else "Every setting is as recommended for the system."})
        options = [{"value": r.key, "label": f"{self._row(r.key, r.current, r.recommended, lang)} – {words[r.reason]}"}
                   for r in recs]
        listed = "\n".join(f"- {o['label']}" for o in options)
        return self.async_show_form(step_id="profile", data_schema=vol.Schema({
            vol.Optional("adopt", default=[]): SelectSelector(SelectSelectorConfig(
                options=options, multiple=True, mode=SelectSelectorMode.LIST))}),
            description_placeholders={"name": self.config_entry.title, "list": listed})

    async def async_step_goal(self, user_input=None):
        """0.89.0: what the heating should aim for – a preview follows, nothing is saved here."""
        lang = _lang_of(self)
        if user_input is not None:
            self._goal = user_input["goal"]
            return await self.async_step_goal_preview()
        words = tn.GOAL_WORDS["hu" if lang == "hu" else "en"]
        return self.async_show_form(step_id="goal", data_schema=vol.Schema({
            vol.Required("goal", default="fewer_switching"): SelectSelector(SelectSelectorConfig(
                options=[{"value": g, "label": words[g]} for g in tn.GOALS], mode=SelectSelectorMode.LIST))}),
            description_placeholders={"name": self.config_entry.title})

    async def async_step_goal_preview(self, user_input=None):
        """0.89.0: which settings the goal changes and what to expect from the last days; Submit saves it (restorable)."""
        lang = _lang_of(self)
        hu = lang == "hu"
        current = {**self.config_entry.data, **self.config_entry.options}
        goal = getattr(self, "_goal", "recommended")
        changes = tn.goal_changes(goal, current)
        if user_input is not None:
            if not changes:
                return await self.async_step_init()
            data = {**self.config_entry.options, **changes}
            return await self._commit(data, sd.changes(current, {**self.config_entry.data, **data},
                                                       defaults=self._defaults()))
        eff = tn.effective(current)
        rows = [f"- {self._row(k, eff.get(k), v, lang)}" for k, v in changes.items()]
        expect = ""
        if changes and current.get(CONF_MODE) == MODE_ACTIVE:  # shadow: the numbers are not HC's doing
            try:
                from .tuning_ha import async_stats
                stats = await async_stats(self.hass, self.config_entry, current)
            except Exception:
                _LOGGER.debug("No numbers for the preview", exc_info=True)
                stats = None
            e = tn.expect(goal, changes, current, stats)
            parts = []
            if "starts" in e:
                parts.append((f"napi indítás kb. {e['starts'][0]} → {e['starts'][1]}" if hu
                              else f"starts a day about {e['starts'][0]} → {e['starts'][1]}"))
            if "dev" in e:
                parts.append((f"átlagos eltérés a céltól kb. {sd.fmt(e['dev'][0], lang)} → {sd.fmt(e['dev'][1], lang)} °C" if hu
                              else f"average distance from the target about {e['dev'][0]} → {e['dev'][1]} °C"))
            if "overheated" in e:
                parts.append((f"most naponta kb. {sd.fmt(e['overheated'], lang)} óra túlfűtés" if hu
                              else f"now about {e['overheated']} hours of overheating a day"))
            if parts:
                expect = ("**Várható (az elmúlt napok adataiból, durva becslés):** " if hu
                          else "**To expect (from the last days, a rough estimate):** ") + "; ".join(parts) + "."
        if not changes:
            body = ("Ennél a beállításnál ez a cél nem változtat semmit (már így van, vagy ehhez a szabályozáshoz nincs)."
                    if hu else "This goal changes nothing here (it is already so, or it does not apply to this control).")
        else:
            body = "\n".join(rows) + (("\n\n" + expect) if expect else "")
        words = tn.GOAL_WORDS["hu" if hu else "en"]
        return self.async_show_form(step_id="goal_preview", data_schema=vol.Schema({}), description_placeholders={
            "name": self.config_entry.title, "goal": words.get(goal, goal), "preview": body})

    async def _status_line(self) -> str:
        """0.86.0: one line over the menu – what it does now and whether it may go live."""
        lang = _lang_of(self)
        hu = lang == "hu"
        parts = []
        try:
            c = getattr(self.config_entry, "runtime_data", None)
            s = c.plain_summary(lang) if c is not None and hasattr(c, "plain_summary") else None
            if s:
                parts.append(f"**{'Most' if hu else 'Now'}:** {s['headline']} – {s['lines'][0]}")
            if (self.config_entry.options.get(CONF_MODE) or self.config_entry.data.get(CONF_MODE)) == MODE_ACTIVE:
                parts.append(f"**{'Élesítés' if hu else 'Going live'}:** {'élesen fut' if hu else 'running live'}.")
            else:
                ready = await _readiness(self.hass)(self.hass, self.config_entry, lang)
                if ready.get("head"):
                    parts.append(f"**{'Élesítés' if hu else 'Going live'}:** {ready['head']}.")
        except Exception:  # a status line never stops the menu
            _LOGGER.debug("No status line", exc_info=True)
        return ("\n\n".join(parts) + "\n\n") if parts else ""

    async def async_step_check(self, user_input=None):
        """0.86.0: why heating / why not and the go-live checklist on one read-only page; OK goes back to the menu."""
        if user_input is not None:
            return await self.async_step_init()
        from .core.readiness import as_text as checklist_text
        from .core.summary import as_markdown
        lang = _lang_of(self)
        summary, checklist = "", ""
        try:
            c = getattr(self.config_entry, "runtime_data", None)
            s = c.plain_summary(lang) if c is not None and hasattr(c, "plain_summary") else None
            summary = as_markdown(s) if s else ("Még nincs döntés." if lang == "hu" else "No decision yet.")
            ready = await _readiness(self.hass)(self.hass, self.config_entry, lang)
            checklist = checklist_text(ready) if ready.get("items") else ""
        except Exception:  # a report page never fails by its own fault
            _LOGGER.exception("The check page failed")
        advice = ""
        try:  # 0.89.0: advice from the last days' numbers
            from .tuning_ha import async_advice
            advice = (await async_advice(self.hass, self.config_entry, lang)).get("text") or ""
        except Exception:
            _LOGGER.debug("No advice", exc_info=True)
        return self.async_show_form(step_id="check", data_schema=vol.Schema({}),
                                    description_placeholders={"name": self.config_entry.title, "summary": summary,
                                                              "checklist": checklist, "advice": advice})

    async def async_step_sensors(self, user_input=None):
        """0.86.0: the thermometers, windows and presence only (a new thermometer, a re-paired sensor); the output
        stays – changing what HC switches goes through "another control", which puts the instance in shadow mode."""
        current = {**self.config_entry.data, **self.config_entry.options}
        control = current.get(CONF_CONTROL, "tpi")
        relay = drive(control).relay
        rooms = bool(current.get("rooms"))  # the room setup (leading room) gives the indoor thermometer
        keys = ([] if rooms else [CONF_INDOOR]) + [CONF_OUTDOOR, CONF_WINDOWS, CONF_PRESENCE]
        if drive(control).own_demand:
            keys.append(CONF_INDOOR_CHECK)  # 0.112.0: the witnesses of the reading HC regulates by
        errors = {}
        if user_input is not None:
            needs_indoor = not rooms and drive(control).own_demand
            # 0.112.0: a witness is another thermometer – not the reading itself (the indoor entity, the leading room's)
            reference = {user_input.get(CONF_INDOOR) or current.get(CONF_INDOOR), *_leading_sensors(current)}
            if needs_indoor and not user_input.get(CONF_INDOOR) and not (relay and current.get(CONF_DEMAND)):
                errors[CONF_INDOOR] = "indoor_required"
            elif set(user_input.get(CONF_INDOOR_CHECK) or []) & {r for r in reference if r}:
                errors[CONF_INDOOR_CHECK] = "check_is_reference"
            elif drive(control).flow and not user_input.get(CONF_OUTDOOR):
                errors[CONF_OUTDOOR] = "outdoor_required"
            elif cross_errors({**current, **user_input}).get(CONF_EXTRA_HEAT):
                errors["base"] = "extra_same_meter"  # 0.92.1 (audit HC-199)
            else:
                data = dict(self.config_entry.options)
                for key in keys:  # an emptied picker clears the value (None also overrides the entry's data)
                    value = user_input.get(key)
                    data[key] = value if value not in (None, "", []) else None
                return self.async_create_entry(data=data)
        indoor_required = not rooms and drive(control).own_demand and not (relay and current.get(CONF_DEMAND))
        fields: dict = {}
        if not rooms:
            fields[_key(indoor_required, CONF_INDOOR, current.get(CONF_INDOOR))] = _ent(CONF_INDOOR, "sensor")
        fields[_key(drive(control).flow, CONF_OUTDOOR, current.get(CONF_OUTDOOR))] = _ent(CONF_OUTDOOR, "sensor", "weather")
        fields[_key(False, CONF_WINDOWS, current.get(CONF_WINDOWS))] = _ent(CONF_WINDOWS, "binary_sensor", multiple=True)
        fields[_key(False, CONF_PRESENCE, current.get(CONF_PRESENCE))] = _ent(
            CONF_PRESENCE, "person", "binary_sensor", "sensor", "input_select", multiple=True)
        if drive(control).own_demand:  # 0.112.0: witnesses of the reading HC regulates by
            fields[_key(False, CONF_INDOOR_CHECK, current.get(CONF_INDOOR_CHECK))] = _ent(
                CONF_INDOOR_CHECK, "sensor", multiple=True)
        return self.async_show_form(step_id="sensors", data_schema=vol.Schema(fields), errors=errors,
                                    description_placeholders={"name": self.config_entry.title,
                                                              "rooms": _ROOMS_NOTE[_lang_of(self)] if rooms else ""})

    async def async_step_targets(self, user_input=None):
        """0.66.0: only the targets and the night's times, saved at once; every other setting stays."""
        current = {**self.config_entry.data, **self.config_entry.options}
        errors = {}
        if user_input is not None:
            errors = _weekend_errors(user_input)
            if not errors:
                data = {**self.config_entry.options, **user_input}
                for key in WEEKEND_KEYS:  # 0.67.0: an emptied weekend time is cleared, not kept from before
                    if not user_input.get(key):
                        data.pop(key, None)
                return self.async_create_entry(data=data)
        cfg = HcConfig.from_mapping({**source_defaults(current.get(CONF_SYSTEM), current.get(CONF_HEAT_SOURCE)), **current})
        temp = _number(5, 30, 0.5, "°C")
        return self.async_show_form(step_id="targets", data_schema=vol.Schema({
            vol.Required("target_home", default=cfg.target_home): temp,
            vol.Required("target_night", default=cfg.target_night): temp,
            vol.Required("target_away", default=cfg.target_away): temp,
            vol.Required("target_vacation", default=cfg.target_vacation): temp,
            vol.Required("frost_temp", default=cfg.frost_temp): _number(3, 12, 0.5, "°C"),
            vol.Required("night_start", default=cfg.night_start): TimeSelector(),
            vol.Required("night_end", default=cfg.night_end): TimeSelector(),
            # 0.67.0: the nights ending on Saturday / Sunday morning (empty: as on weekdays)
            vol.Optional("night_start_weekend", description={"suggested_value": current.get("night_start_weekend") or None}): TimeSelector(),
            vol.Optional("night_end_weekend", description={"suggested_value": current.get("night_end_weekend") or None}): TimeSelector(),
        }), errors=errors, description_placeholders={"name": self.config_entry.title})

    async def async_step_go_live(self, user_input=None):
        """Only the mode: shadow → active, with the usual confirmation; every other setting stays. 0.83.0: the
        go-live checklist above the confirmation – a blocker refuses it, a warning is shown."""
        from .core.readiness import as_text
        errors = {}
        try:
            ready = await _readiness(self.hass)(self.hass, self.config_entry)
        except Exception:  # 0.92.0 (audit HC-034): fail closed – going live waits for a checklist that runs
            _LOGGER.exception("The go-live checklist failed")
            ready = None
        if user_input is not None:
            if ready is None:
                errors["base"] = "readiness_failed"
            elif ready.get("ready") is not True:
                errors["base"] = "not_ready"
            elif not user_input.get(CONF_CONFIRM):
                errors[CONF_CONFIRM] = "confirm_active"
            else:
                return self.async_create_entry(data={**self.config_entry.options, CONF_MODE: MODE_ACTIVE})
        return self.async_show_form(step_id="go_live", errors=errors, data_schema=vol.Schema({
            vol.Required(CONF_CONFIRM, default=False): BooleanSelector()}),
            description_placeholders={"name": self.config_entry.title,
                                      "checklist": as_text(ready) if ready and ready.get("items") else ""})

    async def async_step_go_shadow(self, user_input=None):
        """Back to shadow mode: it calculates on, but switches nothing."""
        if user_input is not None:
            return self.async_create_entry(data={**self.config_entry.options, CONF_MODE: MODE_SHADOW})
        return self.async_show_form(step_id="go_shadow", data_schema=vol.Schema({}),
                                    description_placeholders={"name": self.config_entry.title})

    # --- 0.49.0: another control (e.g. an external thermostat) without a new instance ------------------------------
    async def async_step_change_control(self, user_input=None):
        """Step 1: the control, from the same list as at the first setup (the matrix of the heat source)."""
        current = {**self.config_entry.data, **self.config_entry.options}
        source, system = current.get(CONF_HEAT_SOURCE), current.get(CONF_SYSTEM)
        risky = cell(system, source).status == Status.NOT_RECOMMENDED
        options = controls(source, system)
        now = current.get(CONF_CONTROL, "tpi")
        errors = {}
        if user_input is not None:
            new = user_input[CONF_CONTROL]
            rooms = isinstance(current.get("rooms"), list) and bool(current.get("rooms"))
            if risky and not user_input.get(CONF_CONFIRM):
                errors[CONF_CONFIRM] = "confirm_required"
            elif rooms and not _rooms_ok(current, new):
                errors[CONF_CONTROL] = "rooms_need_valves"  # the rooms work with TPI / PID only
            else:
                self._new_control = new
                return await self.async_step_change_entities()
        fields: dict = {vol.Required(CONF_CONTROL, default=now if now in options else options[0]): _select(options, "control")}
        if risky:
            fields[vol.Required(CONF_CONFIRM, default=False)] = BooleanSelector()
        return self.async_show_form(step_id="change_control", data_schema=vol.Schema(fields), errors=errors,
                                    description_placeholders={"name": self.config_entry.title})

    def _taken(self) -> list[str]:
        """The thermostats this instance must not drive: HC's own, and those of another instance (not its own)."""
        try:
            return excluded_climates(self.hass, self.config_entry.entry_id)
        except Exception:  # noqa: BLE001 – no registries (tests): nothing to leave out
            return []

    async def async_step_change_entities(self, user_input=None):
        """Step 2: what the new control drives; saved in shadow mode, every other setting stays."""
        current = {**self.config_entry.data, **self.config_entry.options}
        new = self._new_control
        relay, external, curve = drive(new).relay, drive(new).managed, drive(new).flow
        errors = {}
        if user_input is not None:
            if not user_input.get(CONF_INDOOR) and not (relay and user_input.get(CONF_DEMAND)):
                errors[CONF_INDOOR] = "indoor_required"
            elif external and user_input.get(CONF_EXTERNAL) in self._taken():
                errors[CONF_EXTERNAL] = "climate_taken"
            else:
                data = {**self.config_entry.options, **user_input, CONF_CONTROL: new, CONF_MODE: MODE_SHADOW}
                if not relay:
                    data.pop(CONF_DEMAND, None)  # a wall thermostat's contact drives a relay only
                if not drive(new).switches:
                    # 0.81.2: TRV heads only drives no relay and has no burner: the old ones are cleared (set to None,
                    # so they also override what the entry's data still holds)
                    for k in (CONF_ACTUATOR, CONF_FLAME, CONF_BOILER_POWER, CONF_EXTERNAL, CONF_FLOW, CONF_HEAT_ENABLE):
                        data[k] = None
                if curve and not drive(current.get(CONF_CONTROL)).flow:
                    data = {**default_curve(current.get(CONF_SYSTEM), current.get(CONF_HEAT_SOURCE)), **data}
                return self.async_create_entry(data=data)

        def pick(required: bool, key: str, selector):
            fields[_key(required, key, current.get(key))] = selector

        fields: dict = {}
        pick(not relay, CONF_INDOOR, _ent(CONF_INDOOR, "sensor"))
        if relay:
            pick(False, CONF_DEMAND, _ent(CONF_DEMAND, "binary_sensor", "input_boolean", "switch"))
        if external:
            pick(True, CONF_EXTERNAL, EntitySelector(EntitySelectorConfig(domain="climate",
                                                                          exclude_entities=self._taken())))
        elif curve:
            pick(True, CONF_FLOW, _entity("number", "input_number"))
            pick(False, CONF_HEAT_ENABLE, _entity("switch", "input_boolean"))
        elif drive(new).switches:  # TPI, PID, on-off and the storage heater switch a relay (0.81.0: trv – the heads only)
            pick(True, CONF_ACTUATOR, _entity("switch", "input_boolean"))
        pick(curve, CONF_OUTDOOR, _ent(CONF_OUTDOOR, "sensor", "weather"))
        return self.async_show_form(step_id="change_entities", data_schema=vol.Schema(fields), errors=errors,
                                    description_placeholders={"name": self.config_entry.title})

    async def async_step_settings(self, user_input=None):
        current = {**self.config_entry.data, **self.config_entry.options}
        errors = {}
        if user_input is not None:
            # 0.48.0 / 0.49.0: the fold-out sections' fields are settings like the others
            user_input = _flat(user_input, (*SETTINGS_SECTIONS, MEASURES))
            user_input[CONF_MODE] = current.get(CONF_MODE, MODE_SHADOW)  # 0.66.0: kept as it is (menu only)
            user_input = {**getattr(self, "_hidden", {}), **user_input}  # 0.67.0: the sections not shown stay
            if current.get(CONF_ROLE) == "zone":  # 0.65.1: an emptied house name is cleared, not kept from before
                user_input[CONF_HOME_NAME] = str(user_input.get(CONF_HOME_NAME) or "").strip()
            if _weekend_errors(user_input):
                errors = _weekend_errors(user_input)  # 0.67.0
            elif float(user_input.get("season_on_below", 13.0)) >= float(user_input.get("season_off_above", 15.0)):
                errors = _field_error("season_on_below", "season_order", _SETTINGS_SECTION_OF)  # 0.52.0
            elif float(user_input.get("plaus_indoor_min", 3.0)) > float(user_input.get("frost_temp", 7.0)) - 2.0:
                errors = _field_error("plaus_indoor_min", "plaus_frost", _SETTINGS_SECTION_OF)  # 0.52.0
            elif _guard_errors(user_input):
                key, code = next(iter(_guard_errors(user_input).items()))
                errors = _field_error(key, code, _SETTINGS_SECTION_OF)  # 0.76.0
            elif _cycle_too_short(user_input):
                errors = _field_error("cycle_s", "cycle_too_short", _SETTINGS_SECTION_OF)  # 0.48.1
            elif cross_errors(user_input):
                key, code = next(iter(cross_errors(user_input).items()))
                errors = _field_error(key, code, _SETTINGS_SECTION_OF)  # 0.92.0 (audit HC-064)
            elif user_input.get("floor_cooling") and not user_input.get(CONF_HUMIDITY):
                errors = _field_error(CONF_HUMIDITY, "humidity_required", _SETTINGS_SECTION_OF)  # no dew point, no cooling
            elif (drive(current.get(CONF_CONTROL)).relay and not current.get(CONF_INDOOR)
                  and not user_input.get(CONF_DEMAND)):
                # no room thermometer: the wall thermostat gives the demand
                errors = _field_error(CONF_DEMAND, "demand_required", _SETTINGS_SECTION_OF)
            else:
                user_input = _with_fuel(getattr(self, "hass", None), user_input, current.get(CONF_HEAT_SOURCE))  # 0.49.0
                self._settings = {k: v for k, v in user_input.items() if k != CONF_CONFIRM}
                # 0.45.0: the boiler's power levels count as given only when someone set them – the untouched
                # defaults (one boiler's values) are not saved, so the health check keeps learning
                base = HcConfig()
                if not power_levels_known(current) and user_input.get("power_idle_w") == base.power_idle_w \
                        and user_input.get("power_burn_w") == base.power_burn_w:
                    self._settings.pop("power_idle_w", None)
                    self._settings.pop("power_burn_w", None)
                return await self.async_step_presets()
        # 0.52.1: the heat source's defaults (a floor's longer hold before a lowering) shown as they act
        cfg = HcConfig.from_mapping({**source_defaults(current.get(CONF_SYSTEM), current.get(CONF_HEAT_SOURCE)), **current})
        temp = _number(5, 30, 0.5, "°C")
        fields = {
            # 0.66.0: the mode is changed only in the menu (going live / back to shadow), not here
            vol.Required("target_home", default=cfg.target_home): temp,
            vol.Required("target_night", default=cfg.target_night): temp,
            vol.Required("target_away", default=cfg.target_away): temp,
            vol.Required("target_vacation", default=cfg.target_vacation): temp,
            vol.Required("frost_temp", default=cfg.frost_temp): _number(3, 12, 0.5, "°C"),
            vol.Required("night_start", default=cfg.night_start): TimeSelector(),
            vol.Required("night_end", default=cfg.night_end): TimeSelector(),
            # 0.67.0: the nights ending on Saturday / Sunday morning (empty: as on weekdays)
            vol.Optional("night_start_weekend", description={"suggested_value": current.get("night_start_weekend") or None}): TimeSelector(),
            vol.Optional("night_end_weekend", description={"suggested_value": current.get("night_end_weekend") or None}): TimeSelector(),
            vol.Required("cycle_s", default=cfg.cycle_s): _number(300, 7200, 60, "s"),
            vol.Required("min_on_s", default=cfg.min_on_s): _number(0, 3600, 30, "s"),
            vol.Required("min_off_s", default=cfg.min_off_s): _number(0, 3600, 30, "s"),
            **({vol.Required("valve_delay_s", default=cfg.valve_delay_s): _number(0, 1800, 30, "s")}
               if drive(cfg.control).pwm_cycle and current.get(CONF_SYSTEM) != "room_unit" else {}),
            # 0.47.0: the coasting after a burn (0.44.3) and the mid-cycle start (0.44.2) – off unless turned on here
            **({vol.Required("coast_window_s", default=cfg.coast_window_s): _number(0, 7200, 300, "s"),
                vol.Required("pwm_midcycle_start", default=cfg.pwm_midcycle_start): BooleanSelector(),
                vol.Required("pwm_carry", default=cfg.pwm_carry): BooleanSelector(),
                # 0.69.0: the fast catch-up of a room long behind, and the TPI's own coefficients
                vol.Required("catchup_gap", default=cfg.catchup_gap): _number(0, 3, 0.1, "°C"),
                vol.Required("catchup_after_s", default=cfg.catchup_after_s): _number(0, 14400, 300, "s"),
                vol.Required("catchup_release", default=cfg.catchup_release): _number(0, 1, 0.05, "°C"),
                # 0.74.0: the low-temperature catch-up (off by default: the instances keep regulating as before)
                vol.Required("catchup_low", default=cfg.catchup_low): BooleanSelector(),
                vol.Required("catchup_low_limit", default=cfg.catchup_low_limit): _number(25, 70, 0.5, "°C"),
                vol.Required("catchup_low_gap", default=cfg.catchup_low_gap): _number(0.1, 3, 0.1, "°C"),
                vol.Required("catchup_low_after_s", default=cfg.catchup_low_after_s): _number(0, 14400, 300, "s"),
                vol.Required("catchup_low_floor_after_s", default=cfg.catchup_low_floor_after_s): _number(0, 21600, 300, "s"),
                vol.Required("catchup_low_release", default=cfg.catchup_low_release): _number(0, 1, 0.05, "°C"),
                vol.Required("catchup_low_floor_release", default=cfg.catchup_low_floor_release): _number(0, 1, 0.05, "°C"),
                vol.Required("catchup_low_confirm_s", default=cfg.catchup_low_confirm_s): _number(0, 7200, 300, "s"),
                vol.Required("tpi_coef_int", default=cfg.tpi_coef_int): _number(0.1, 3, 0.05),
                vol.Required("tpi_coef_ext", default=cfg.tpi_coef_ext): _number(0, 0.1, 0.005)}
               if drive(cfg.control).pwm_cycle else {}),
            # 0.48.3: no new start just before a scheduled lowering of the target
            **({vol.Required("pre_change_s", default=cfg.pre_change_s): _number(0, 7200, 300, "s")}
               if drive(cfg.control).relay else {}),
            # 0.50.0: the house model (loss factor, free heat, time constant) and what uses it
            **({vol.Required("house_loss_w_k", default=cfg.house_loss_w_k): _number(0, 2000, 1, "W/K"),
                vol.Required("house_gains_kw", default=cfg.house_gains_kw): _number(0, 5, 0.05, "kW"),
                vol.Required("house_tau_h", default=cfg.house_tau_h): _number(0, 500, 1, "h")}
               if not drive(cfg.control).managed else {}),
            vol.Required("mould_frsi", default=cfg.mould_frsi): _number(0.4, 0.95, 0.05),
            # 0.51.0: the energy rating estimate
            **({vol.Required("house_area_m2", default=cfg.house_area_m2): _number(0, 2000, 1, "m²"),
                vol.Required("dhw_kwh_year", default=cfg.dhw_kwh_year): _number(0, 20000, 10, "kWh"),
                vol.Required("aux_kwh_year", default=cfg.aux_kwh_year): _number(0, 5000, 10, "kWh"),
                vol.Required("primary_factor", default=cfg.primary_factor): _number(0, 5, 0.01),
                # 0.51.2: the outdoor sensor whose year the rating uses (empty: the outdoor sensor above)
                vol.Optional(CONF_RATING_OUTDOOR, description={"suggested_value": current.get(CONF_RATING_OUTDOOR)}):
                    _entity("sensor")}
               if not drive(cfg.control).managed else {}),
            **({vol.Required("optimal_start", default=cfg.optimal_start): BooleanSelector(),
                vol.Required("optimal_start_max_min", default=cfg.optimal_start_max_min): _number(15, 360, 15, "min"),
                vol.Required("optimal_start_lag_min", default=cfg.optimal_start_lag_min): _number(0, 120, 5, "min"),
                vol.Required("preheat_hold_min", default=cfg.preheat_hold_min): _number(0, 60, 5, "min"),  # 0.79.0
                vol.Required("pre_change_max_s", default=cfg.pre_change_max_s): _number(0, 14400, 300, "s"),
                vol.Required("pre_change_sag", default=cfg.pre_change_sag): _number(0, 2, 0.1, "°C")}
               if drive(cfg.control).relay else {}),
            vol.Required("keep_alive_s", default=cfg.keep_alive_s): _number(0, 600, 10, "s"),
            vol.Optional(CONF_KEEP_ALIVE_SCRIPT, description={"suggested_value": current.get(CONF_KEEP_ALIVE_SCRIPT)}): _entity("script"),
            # 0.76.0: the local guard next to the relay (only for a relay this instance switches)
            **(_guard_fields(cfg, current) if current.get(CONF_ACTUATOR) and drive(cfg.control).relay else {}),
            **({vol.Required("frozen_after_h", default=cfg.frozen_after_h): _number(0, 24, 0.5, "h"),
                vol.Required("frozen_burn_min", default=cfg.frozen_burn_min): _number(0, 240, 5, "min")}
               if drive(cfg.control).relay else {}),
            vol.Required("season_enabled", default=cfg.season_enabled): BooleanSelector(),
            # 0.52.0: the season's limits by the daily outdoor mean, and the lowest believable room temperature
            vol.Required("season_off_above", default=cfg.season_off_above): _number(5, 25, 0.5, "°C"),
            vol.Required("season_on_below", default=cfg.season_on_below): _number(0, 24, 0.5, "°C"),
            vol.Required("plaus_indoor_min", default=cfg.plaus_indoor_min): _number(-10, 10, 0.5, "°C"),
            vol.Required("boost_enabled", default=cfg.boost_enabled): BooleanSelector(),
            vol.Required("learning_enabled", default=cfg.learning_enabled): BooleanSelector(),
            vol.Required("shadow_regulator", default=cfg.shadow_regulator): BooleanSelector(),
            # 0.71.0: the house's daily AI analysis (the user's own AI Task entity; only advice)
            vol.Optional("ai_task_entity", description={"suggested_value": current.get("ai_task_entity")}): _entity("ai_task"),
            vol.Required("ai_report_time", default=str(current.get("ai_report_time") or "06:30:00")): TimeSelector(),
            **({vol.Required("target_cool", default=cfg.target_cool): _number(18, 32, 0.5, "°C"),
                vol.Required("ac_ki_per_hour", default=cfg.ac_ki_per_hour): _number(0, 3, 0.05),
                vol.Required("ac_min_change_s", default=cfg.ac_min_change_s): _number(120, 3600, 60, "s"),
                vol.Optional(CONF_ASSIST, description={"suggested_value": current.get(CONF_ASSIST)}): _entity("climate"),
                # 0.70.1: the help waits for a lasting open door and stops at a setpoint
                vol.Required("assist_delay_s", default=cfg.assist_delay_s): _number(0, 3600, 60, "s"),
                vol.Required("assist_max_setpoint", default=cfg.assist_max_setpoint): _number(0, 30, 0.5, "°C")}
               if drive(cfg.control).exact_mode else {}),
            **({vol.Required("yield_margin", default=cfg.yield_margin): _number(0, 2, 0.1, "°C")}
               if drive(cfg.control).pwm_cycle else {}),
            **({vol.Required(CONF_CONTROL, default=cfg.control): _select(["tpi", "pid"], "control")}
               if drive(cfg.control).pwm_cycle else {}),
            vol.Required("pid_kp", default=cfg.pid_kp): _number(0, 5, 0.05),
            vol.Required("pid_ki_per_hour", default=cfg.pid_ki_per_hour if cfg.pid_ki_per_hour is not None else round(cfg.pid_ki * 3600, 3)): _number(0, 5, 0.01),
            vol.Required("pid_kd", default=cfg.pid_kd): _number(0, 100000, 1),
            vol.Required("pid_d_filter_s", default=cfg.pid_d_filter_s): _number(0, 3600, 30, "s"),
            # 0.47.0: a heat source with its own control has no burner, power draw or output HC could use
            **({vol.Optional(CONF_FLAME, description={"suggested_value": current.get(CONF_FLAME)}): _ent(CONF_FLAME, "binary_sensor"),
                vol.Optional(CONF_BOILER_POWER, description={"suggested_value": current.get(CONF_BOILER_POWER)}): _ent(CONF_BOILER_POWER, "sensor"),
                vol.Required("power_idle_w", default=cfg.power_idle_w): _number(0, 500, 1, "W"),
                vol.Required("power_burn_w", default=cfg.power_burn_w): _number(0, 5000, 1, "W"),
                vol.Required("boiler_power_kw", default=cfg.boiler_power_kw): _number(0, 100, 0.1, "kW")}
               if current.get(CONF_HEAT_SOURCE) != "external_heat" else {}),
            # electric zones sharing a power budget (0.28.0): the same limit on every zone, its own power above
            **({vol.Required("load_limit_kw", default=cfg.load_limit_kw): _number(0, 100, 0.1, "kW")}
               if current.get(CONF_HEAT_SOURCE) in ELECTRIC_SOURCES and drive(cfg.control).pwm_cycle else {}),
            vol.Optional(CONF_HEAT_ENERGY, description={"suggested_value": current.get(CONF_HEAT_ENERGY)}): _ent(CONF_HEAT_ENERGY, "sensor"),
            **_fuel_fields(current),  # 0.49.0: the fuel works the energy factor out
            vol.Required(CONF_EXTRA_FACTOR, default=current.get(CONF_EXTRA_FACTOR, 3.0)): _number(0.1, 10, 0.1, "×"),
            vol.Optional(CONF_WINDOWS, description={"suggested_value": current.get(CONF_WINDOWS)}): _ent(CONF_WINDOWS, "binary_sensor", multiple=True),
            vol.Optional(CONF_WINDOW_DROP, description={"suggested_value": current.get(CONF_WINDOW_DROP)}): _ent(CONF_WINDOW_DROP, "sensor", multiple=True),
            # 0.77.0: life-safety inputs – any of them on stops every instance watching them until acknowledged
            vol.Optional(CONF_SAFETY, description={"suggested_value": current.get(CONF_SAFETY)}): _entity("binary_sensor", multiple=True),
            vol.Required("window_drop_rate", default=cfg.window_drop_rate): _number(0.5, 10, 0.1, "°C/h"),
            # 0.46.0: the rooms and their tolerance are in the "Rooms" menu item
            vol.Optional(CONF_ZONE_TEMP, description={"suggested_value": current.get(CONF_ZONE_TEMP)}): _ent(CONF_ZONE_TEMP, "sensor"),
            vol.Optional(CONF_ZONE_DOORS, description={"suggested_value": current.get(CONF_ZONE_DOORS)}): _ent(CONF_ZONE_DOORS, "binary_sensor", multiple=True),
            vol.Required(CONF_ZONE_DIFF, default=current.get(CONF_ZONE_DIFF, 2.0)): _number(0, 10, 0.5, "°C"),
            vol.Optional(CONF_BOILER_PRICE, description={"suggested_value": current.get(CONF_BOILER_PRICE)}): _entity("sensor", "input_number"),
            vol.Optional(CONF_OTHER_PRICE, description={"suggested_value": current.get(CONF_OTHER_PRICE)}): _entity("sensor", "input_number"),
            vol.Optional(CONF_BOILER_PRICE_MANUAL, description={"suggested_value": current.get(CONF_BOILER_PRICE_MANUAL)}): _number(0, 100000, 0.01),
            vol.Optional(CONF_OTHER_PRICE_MANUAL, description={"suggested_value": current.get(CONF_OTHER_PRICE_MANUAL)}): _number(0, 100000, 0.01),
            vol.Optional(CONF_BOILER_LIMIT, description={"suggested_value": current.get(CONF_BOILER_LIMIT)}): _entity("sensor"),
            vol.Optional(CONF_OTHER_LIMIT, description={"suggested_value": current.get(CONF_OTHER_LIMIT)}): _entity("sensor"),
            vol.Required(CONF_COP_HIGH, default=current.get(CONF_COP_HIGH, 4.0)): _number(1, 8, 0.1),
            vol.Required(CONF_COP_LOW, default=current.get(CONF_COP_LOW, 2.4)): _number(1, 8, 0.1),
        }
        fields[vol.Required(CONF_HOUSE_LINK, default=_house_value(self, current))] = _house_select(self, current)  # 0.53.0
        if current.get(CONF_ROLE) == "zone":  # 0.65.1: a zone has no rooms step – its house name is set here
            fields[vol.Optional(CONF_HOME_NAME, description={"suggested_value": current.get(CONF_HOME_NAME)})] = TextSelector()
        fields.update(_floor_fields(current.get(CONF_SYSTEM), current.get(CONF_HEAT_SOURCE), cfg.control, current))
        fields.update(_hp_fields(current.get(CONF_HEAT_SOURCE), cfg.control, current, settings=True,
                                 hass=getattr(self, "hass", None)))
        # 0.52.0: which values of an input_select / sensor presence source mean home and vacation
        fields.update(_word_values(getattr(self, "hass", None), current.get(CONF_PRESENCE), current,
                                   (CONF_PRESENCE_HOME, CONF_PRESENCE_VACATION)))
        fields.update(_cool_fields(current.get(CONF_SYSTEM), current.get(CONF_HEAT_SOURCE), cfg.control, current))
        fields.update(_power_fields(current.get(CONF_HEAT_SOURCE), current, settings=True))
        fields.update(_water_fields(current.get(CONF_SYSTEM), current.get(CONF_HEAT_SOURCE), current, settings=True))
        fields[vol.Optional(CONF_TARGET_SOURCE, description={"suggested_value": current.get(CONF_TARGET_SOURCE)})] = \
            _entity("climate", "number", "input_number")
        measures = _measure_section(current.get(CONF_SYSTEM), current.get(CONF_HEAT_SOURCE), cfg.control, current,
                                    isinstance(current.get("rooms"), list) and bool(current.get("rooms")))
        if drive(cfg.control).adopt_manual:  # 0.42.0: take over a target / off set on the managed thermostat itself
            fields[vol.Required("adopt_manual", default=cfg.adopt_manual)] = BooleanSelector()
        if drive(cfg.control).relay:  # a wired wall thermostat's contact as the demand (0.38.0)
            fields[vol.Optional(CONF_DEMAND, description={"suggested_value": current.get(CONF_DEMAND)})] = \
                _ent(CONF_DEMAND, "binary_sensor", "input_boolean", "switch")
        if current.get(CONF_ROLE) == "zone":
            fields[vol.Optional(CONF_VALVE_FEEDBACK, description={"suggested_value": current.get(CONF_VALVE_FEEDBACK)})] = _entity(*_FEEDBACK_DOMAINS)
            if str(current.get(CONF_SYSTEM) or "").startswith("floor"):
                fields[vol.Required("zone_own_mixer", default=bool(current.get("zone_own_mixer", False)))] = BooleanSelector()
            if drive(cfg.control).pwm_cycle:
                fields.update(_exercise_fields(cfg))
        if drive(cfg.control).flow:
            fields[vol.Required("curve_slope", default=cfg.curve_slope)] = _number(0.1, 4, 0.05)
            fields[vol.Required("curve_shift", default=cfg.curve_shift)] = _number(-10, 10, 0.5, "°C")
            fields[vol.Required("flow_min", default=cfg.flow_min)] = _number(15, 50, 1, "°C")
            fields[vol.Required("flow_max", default=cfg.flow_max)] = _number(25, 90, 1, "°C")
            fields[vol.Required("room_kp", default=cfg.room_kp)] = _number(0, 20, 0.5)
            fields[vol.Required("room_ki_per_hour", default=cfg.room_ki_per_hour)] = _number(0, 10, 0.1)
        # 0.49.0: the targets on top, the rest in fold-out sections by topic, the measurements last
        fields = {**_grouped(fields, _SETTINGS_SECTION_OF, SETTINGS_SECTIONS), **measures}
        # 0.67.0: the fine-tuning sections only in the user's Advanced mode (profile); saving keeps their values
        self._hidden = {}
        if not _advanced(self):
            for marker in [m for m in fields if str(m) in ADVANCED_SECTIONS]:
                inner = getattr(fields[marker], "schema", None)
                for key in getattr(inner, "schema", {}) or {}:
                    if str(key) in current:
                        self._hidden[str(key)] = current[str(key)]
                fields.pop(marker)
        return self.async_show_form(step_id="settings", data_schema=vol.Schema(fields), errors=errors,
                                    description_placeholders={"advanced": "" if _advanced(self) else ADVANCED_NOTE[_lang_of(self)]})

    async def async_step_buffer(self, user_input=None):
        current = {**self.config_entry.data, **self.config_entry.options}
        errors = {}
        if user_input is not None:
            if user_input[CONF_MODE] == MODE_ACTIVE and not user_input.get(CONF_CONFIRM):
                errors[CONF_CONFIRM] = "confirm_active"
            elif user_input["buffer_off"] <= user_input["buffer_on"]:
                errors["buffer_off"] = "buffer_order"
            elif float(user_input.get("buffer_base_temp", 25.0)) >= float(user_input["buffer_off"]):
                errors["buffer_base_temp"] = "buffer_base_order"  # 0.92.1 (audit HC-166)
            elif errors := await _not_ready(self.hass, self.config_entry, current, user_input):  # 0.83.0
                pass
            else:
                return self.async_create_entry(data={k: v for k, v in user_input.items() if k != CONF_CONFIRM})
        fields = {
            vol.Required(CONF_MODE, default=current.get(CONF_MODE, MODE_SHADOW)): _select([MODE_SHADOW, MODE_ACTIVE], "mode"),
            vol.Optional(CONF_CONFIRM, default=False): BooleanSelector(),
            **_buffer_fields(current),
        }
        fields[vol.Required(CONF_HOUSE_LINK, default=_house_value(self, current))] = _house_select(self, current)  # 0.62.0
        # 0.64.0: the house's own name (shown over the drawings instead of the host instance's title)
        fields[vol.Optional(CONF_HOME_NAME, description={"suggested_value": current.get(CONF_HOME_NAME)})] = TextSelector()
        return self.async_show_form(step_id="buffer", data_schema=vol.Schema(fields), errors=errors)

    async def async_step_circuit(self, user_input=None):
        """Mixing circuit (0.54.0): shadow only – no mode to choose yet."""
        current = {**self.config_entry.data, **self.config_entry.options}
        errors = _write_errors("circuit", user_input) if user_input is not None else {}
        if user_input is not None and not errors:  # 0.83.0: the go-live checklist
            errors = await _not_ready(self.hass, self.config_entry, current, user_input)
        if user_input is not None and not errors:
            self._circuit = _with_trial(user_input, current)
            return await self.async_step_circuit_settings()
        fields = {**_write_fields("circuit", {**current, **(user_input or {})}), **_circuit_fields(self.hass, {**current, **(user_input or {})})}
        fields[vol.Required(CONF_HOUSE_LINK, default=_house_value(self, current))] = _house_select(self, current)  # 0.62.0
        # 0.64.0: the house's own name (shown over the drawings instead of the host instance's title)
        fields[vol.Optional(CONF_HOME_NAME, description={"suggested_value": current.get(CONF_HOME_NAME)})] = TextSelector()
        return self.async_show_form(step_id="circuit", data_schema=vol.Schema(fields), errors=errors)

    async def async_step_hp_coord(self, user_input=None):
        """Heat pump coordination (0.55.0): shadow only – no mode to choose yet."""
        current = {**self.config_entry.data, **self.config_entry.options}
        errors = _write_errors("hp_coord", user_input) if user_input is not None else {}
        if user_input is not None and not errors:  # 0.83.0: the go-live checklist
            errors = await _not_ready(self.hass, self.config_entry, current, user_input)
        if user_input is not None and not errors:
            self._hp = _with_trial(user_input, current)
            return await self.async_step_hp_coord_settings()
        fields = {**_write_fields("hp_coord", {**current, **(user_input or {})}), **_hpc_fields(self.hass, {**current, **(user_input or {})})}
        fields[vol.Required(CONF_HOUSE_LINK, default=_house_value(self, current))] = _house_select(self, current)  # 0.62.0
        # 0.64.0: the house's own name (shown over the drawings instead of the host instance's title)
        fields[vol.Optional(CONF_HOME_NAME, description={"suggested_value": current.get(CONF_HOME_NAME)})] = TextSelector()
        return self.async_show_form(step_id="hp_coord", data_schema=vol.Schema(fields), errors=errors)

    async def async_step_lite(self, user_input=None):
        """0.79.2: HC Lite – the connection; then its settings (sent to the device when saved)."""
        current = {**self.config_entry.data, **self.config_entry.options}
        errors = await _lite_check(self.hass, user_input) if user_input is not None else {}
        if user_input is not None and not errors:
            self._lite = user_input
            return await self.async_step_lite_settings()
        return self.async_show_form(step_id="lite", data_schema=vol.Schema(_lite_conn_fields({**current, **(user_input or {})})),
                                    errors=errors)

    async def async_step_lite_settings(self, user_input=None):
        current = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            return self.async_create_entry(data={**getattr(self, "_lite", {}), **user_input})
        return self.async_show_form(step_id="lite_settings", data_schema=vol.Schema(_lite_settings_fields(current)))

    async def async_step_hp_coord_settings(self, user_input=None):
        current = {**self.config_entry.data, **self.config_entry.options}
        first = getattr(self, "_hp", {})
        user_input = _flat(user_input, HPC_SECTIONS) if user_input is not None else None  # 0.65.2: fold-out sections
        errors = _hpc_section_errors(user_input) if user_input is not None else {}
        if user_input is not None and not errors:
            return self.async_create_entry(data={**first, **user_input})
        # 0.79.1: the form opens on the correction in use (the number entity may have moved it), so saving the form
        # never silently brings back an older value, and what it shows is what works
        active = getattr(getattr(self.config_entry, "runtime_data", None), "offset", None)
        if user_input is None and isinstance(active, (int, float)):
            current = {**current, "hp_offset": float(active)}
        return self.async_show_form(step_id="hp_coord_settings", data_schema=vol.Schema(_hpc_form({**current, **(user_input or {})})), errors=errors)

    async def async_step_circuit_settings(self, user_input=None):
        current = {**self.config_entry.data, **self.config_entry.options}
        first = getattr(self, "_circuit", {})
        errors = _circuit_errors(user_input) if user_input is not None else {}
        preview = bool(user_input and user_input.pop("circuit_preview", False))
        if user_input is not None and not errors and not preview:
            return self.async_create_entry(data={**first, **user_input})
        kind = first.get("circuit_kind", current.get("circuit_kind", "radiator"))
        values = {**current, **first, **(user_input or {})}
        fields = _circuit_settings(values, kind)
        return self.async_show_form(step_id="circuit_settings", data_schema=vol.Schema(fields), errors=errors,
                                    description_placeholders={"curve": curve_preview(self.hass, values, kind)})

    async def async_step_central(self, user_input=None):
        current = {**self.config_entry.data, **self.config_entry.options}
        errors = {}
        if user_input is not None:
            if errors := _central_errors(self.hass, self.config_entry.entry_id, user_input):  # 0.92.0
                pass
            elif user_input[CONF_MODE] == MODE_ACTIVE and not user_input.get(CONF_CONFIRM):
                errors[CONF_CONFIRM] = "confirm_active"
            elif errors := await _not_ready(self.hass, self.config_entry, current, user_input):  # 0.83.0
                pass
            else:
                return self.async_create_entry(data={k: v for k, v in user_input.items() if k != CONF_CONFIRM})
        fields = {
            vol.Required(CONF_MODE, default=current.get(CONF_MODE, MODE_SHADOW)): _select([MODE_SHADOW, MODE_ACTIVE], "mode"),
            vol.Optional(CONF_CONFIRM, default=False): BooleanSelector(),
            **_central_fields(current),
        }
        return self.async_show_form(step_id="central", data_schema=vol.Schema(fields), errors=errors)

    # --- rooms (0.43.0; 0.46.0: areas ticked in a list, one fold-out section per room) ---------------------------
    def _load_rooms(self) -> None:
        """The rooms as they work now: saved, or derived from the legacy options (unchanged until saved here)."""
        if getattr(self, "_rooms", None) is not None:
            return
        current = {**self.config_entry.data, **self.config_entry.options}
        specs, leading = room_specs_for(self.hass, current)
        self._rooms = [s.as_dict() for s in specs]
        self._leading = leading
        self._cand = None

    def _lang(self) -> str:
        return rf.lang_of(self.hass)

    def _candidates(self) -> dict:
        if getattr(self, "_cand", None) is None:
            self._cand = rooms_candidates(self.hass)
        return self._cand

    def _hc_climates(self, ids: list[str]) -> list[str]:
        reg = er.async_get(self.hass)
        return [e for e in ids if (x := reg.async_get(e)) is not None and x.platform == DOMAIN]

    def _area_of(self, entity_id: str | None) -> str | None:
        try:
            return area_id_of(self.hass, entity_id) if entity_id else None
        except Exception:  # no registries
            return None

    def _name_of(self, entity_id: str) -> str:
        st = self.hass.states.get(entity_id)
        return str(st.attributes.get("friendly_name") or entity_id) if st is not None else entity_id

    def _placeholders(self, problem: str = "") -> dict:
        lang_rooms = {"rooms_hu": _no_comment_end(rf.summary("hu", self._rooms, self._leading)),
                      "rooms_en": _no_comment_end(rf.summary("en", self._rooms, self._leading))}
        return {**lang_rooms, "problem": problem}

    async def async_step_rooms(self, user_input=None):
        """Step 1: the home's name and the areas that are rooms of this boiler (a check list)."""
        self._load_rooms()
        current = {**self.config_entry.data, **self.config_entry.options}
        cand = self._candidates()
        taken = areas_of_other_instances(self.hass, self.config_entry.entry_id)
        lang = self._lang()
        errors, problem = {}, ""
        if user_input is not None:
            selected = list(user_input.get("areas") or [])
            self._home_name = str(user_input.get(CONF_HOME_NAME) or "").strip()
            clash = next((a for a in selected if a in taken and a not in {r.get("area") for r in self._rooms}), None)
            if clash is not None:
                name = next((a["name"] for a in cand["areas"] if a["area"] == clash), clash)
                errors["base"], problem = "room_problem", rf.problem_text(lang, "area_taken", name, taken[clash])
            else:
                rooms = rf.pick_rooms(selected, self._rooms, cand, user_input.get("custom_rooms"))
                if not rooms:
                    errors["base"], problem = "room_problem", rf.problem_text(lang, "no_rooms")
                else:
                    self._rooms = rooms
                    if self._leading not in {r["key"] for r in rooms}:
                        self._leading = None
                    if self._leading is None:  # the room of the house thermometer leads (it drives the boiler now)
                        self._leading = rf.leading_guess(rooms, current.get(CONF_INDOOR), self._area_of(current.get(CONF_INDOOR)))
                    return await self.async_step_room_details()
        fields = {
            vol.Optional(CONF_HOME_NAME, description={"suggested_value": current.get(CONF_HOME_NAME)}): TextSelector(),
            vol.Optional("areas", default=rf.chosen_values(self._rooms)): SelectSelector(SelectSelectorConfig(
                options=rf.area_options(lang, cand, self._rooms, taken), multiple=True, mode=SelectSelectorMode.LIST)),
            vol.Optional("custom_rooms"): TextSelector(),
        }
        return self.async_show_form(step_id="rooms", data_schema=vol.Schema(fields), errors=errors,
                                    description_placeholders=self._placeholders(_no_comment_end(problem)))

    def _sections(self) -> tuple[dict, dict]:
        """room key -> (its section name, its candidates); a section name is the room's name (made unique)."""
        cand = self._candidates()
        by_area = {a["area"]: a for a in cand.get("areas") or []}
        excluded = set(excluded_climates(self.hass, self.config_entry.entry_id))
        names, cands, used = {}, {}, {"leading_room", CONF_CONFIRM, CONF_ROOM_TOL}
        for r in self._rooms:
            others = {h for o in self._rooms if o is not r for h in o.get("trvs") or []}
            cands[r["key"]] = rf.room_candidates(r, by_area.get(r.get("area")), cand.get("tracking") or [],
                                                 excluded | others)
            name, n = r["name"] or r["key"], 2
            while name in used:
                name, n = f"{r['name']} ({n})", n + 1
            used.add(name)
            names[r["key"]] = name
        return names, cands

    async def async_step_room_details(self, user_input=None):
        """Step 2: the leading room and the tolerance, then one fold-out section per room with check boxes."""
        current = {**self.config_entry.data, **self.config_entry.options}
        lang = self._lang()
        names, cands = self._sections()
        errors, problem = {}, ""
        if user_input is not None:
            leading = user_input.get("leading_room")
            leading = leading if leading in names else None
            rooms = [rf.read_section(self.hass, lang, r, user_input.get(names[r["key"]]) or {}) for r in self._rooms]
            problem = rf.check_rooms(lang, rooms, leading, bool(user_input.get(CONF_CONFIRM)),
                                     set(self._hc_climates([h for r in rooms for h in r.get("trvs") or []])),
                                     heads_of_other_instances(self.hass, self.config_entry.entry_id), self._name_of)
            self._room_tol = float(user_input.get(CONF_ROOM_TOL, current.get(CONF_ROOM_TOL, 0.5)))
            if problem:
                errors["base"] = "room_problem"
                self._rooms = [{**r, "new": True} if old.get("new") else r for r, old in zip(rooms, self._rooms)]
                self._rooms = [{k: v for k, v in r.items() if k != "_position"} for r in self._rooms]
            else:
                self._rooms, self._leading = rf.order_rooms(rooms), leading
                if any(r.get("mode") == OWN and r.get("trvs") and r["key"] != leading for r in self._rooms):
                    return await self.async_step_room_own()
                return self._save_rooms()
        opts = [{"value": "-", "label": "–"}] + [{"value": r["key"], "label": r["name"]} for r in self._rooms]
        fields = {
            vol.Required("leading_room", default=self._leading or "-"): SelectSelector(SelectSelectorConfig(
                options=opts, mode=SelectSelectorMode.DROPDOWN)),
            vol.Optional(CONF_CONFIRM, default=False): BooleanSelector(),
            vol.Required(CONF_ROOM_TOL, default=float(getattr(self, "_room_tol", current.get(CONF_ROOM_TOL, 0.5)))):
                _number(0.2, 3, 0.1, "°C"),
        }
        total = len(self._rooms)
        for i, r in enumerate(self._rooms, 1):
            fields[vol.Required(names[r["key"]])] = rf.room_section(self.hass, lang, r, cands[r["key"]], self._leading,
                                                                    i, total)
        return self.async_show_form(step_id="room_details", data_schema=vol.Schema(fields), errors=errors,
                                    description_placeholders=self._placeholders(_no_comment_end(problem)))

    async def async_step_room_own(self, user_input=None):
        """Step 3: the own schedule of the rooms set to it."""
        lang = self._lang()
        own = [r for r in self._rooms if r.get("mode") == OWN and r.get("trvs") and r["key"] != self._leading]
        names = {r["key"]: r["name"] for r in own}
        if user_input is not None:
            self._rooms = [rf.read_own(lang, r, user_input.get(names[r["key"]]) or {}) if r["key"] in names else r
                           for r in self._rooms]
            return self._save_rooms()
        fields = {vol.Required(names[r["key"]]): rf.own_section(lang, r) for r in own}
        return self.async_show_form(step_id="room_own", data_schema=vol.Schema(fields),
                                    description_placeholders=self._placeholders())

    def _save_rooms(self):
        """Only the rooms (and the home's name, the tolerance) change; every other setting stays as it is."""
        current = {**self.config_entry.data, **self.config_entry.options}
        rooms = [{k: v for k, v in r.items() if k not in ("new", "_position")} for r in self._rooms]
        data = {**self.config_entry.options, **rooms_options(rooms, self._leading, current.get(CONF_INDOOR)),
                CONF_HOME_NAME: getattr(self, "_home_name", current.get(CONF_HOME_NAME, "")) or "",
                CONF_ROOM_TOL: float(getattr(self, "_room_tol", current.get(CONF_ROOM_TOL, 0.5)))}
        return self.async_create_entry(data=data)

    async def async_step_presets(self, user_input=None):
        """Which presets are offered, their targets, and when a preset chosen by hand ends. 0.86.0: reached from the
        menu (not after the settings) it saves on its own, every other setting stays."""
        if user_input is not None and getattr(self, "_settings", None) is None:
            return self.async_create_entry(data={**self.config_entry.options, **user_input})
        if user_input is not None:
            self._settings = {**self._settings, **user_input}
            # 0.46.0: the rooms have their own menu item – what they saved stays as it is
            kept = {k: v for k, v in self.config_entry.options.items() if k in ROOM_OPTION_KEYS}
            return self.async_create_entry(data={**kept, **self._settings})
        current = {**self.config_entry.data, **self.config_entry.options}
        cfg = HcConfig.from_mapping(current)
        temp = _number(5, 30, 0.5, "°C")
        choices = [p for p in PRESETS if p != "auto"]
        fields = {
            vol.Required("presets_enabled", default=list(cfg.presets_enabled)): SelectSelector(SelectSelectorConfig(
                options=choices, translation_key="preset", multiple=True, mode=SelectSelectorMode.LIST)),
            vol.Required("target_comfort", default=cfg.target_comfort): temp,
            vol.Required("target_eco", default=cfg.target_eco): temp,
        }
        for preset in TIMED_PRESETS:
            fields[vol.Required(f"expiry_{preset}", default=getattr(cfg, f"expiry_{preset}"))] = _select(EXPIRY, "expiry")
            fields[vol.Required(f"hours_{preset}", default=getattr(cfg, f"hours_{preset}"))] = _number(0.5, 336, 0.5, "h")
        return self.async_show_form(step_id="presets", data_schema=vol.Schema(fields))

