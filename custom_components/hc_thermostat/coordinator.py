"""Reads Home Assistant, asks the supervisor, logs the decision, runs the executor."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
import logging

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .calls import call_service  # a time limit on every output write
from .failsafe import log_failure
from .const import (
    CONF_ACTUATOR, CONF_KEEP_ALIVE_SCRIPT, CONF_BOILER_PRICE, CONF_BOILER_PRICE_MANUAL, CONF_COP_HIGH, CONF_COP_LOW,
    CONF_BOILER_POWER, CONF_ENERGY_FACTOR, CONF_FLOW, CONF_HEAT_ENABLE, CONF_FLAME, CONF_WINDOW_DROP, CONF_OTHER_PRICE, CONF_OTHER_PRICE_MANUAL, CONF_EXTERNAL, CONF_EXTRA_FACTOR, CONF_EXTRA_HEAT, CONF_HEAT_ENERGY, CONF_INDOOR, CONF_MODE, CONF_OUTDOOR, CONF_PRESENCE,
    CONF_RATING_OUTDOOR, CONF_REFERENCE, CONF_WINDOWS, CONF_ZONE_DIFF, CONF_ZONE_DOORS, CONF_ZONE_TEMP, DOMAIN, MODE_SHADOW,
    CONF_ASSIST, CONF_ROOMS, CONF_ROOM_TOL, CONF_ROOM_TRVS, EVENT_ROOM_ADVICE, MODE_ACTIVE,
    CONF_HUMIDITY, CONF_COOL_MODE, CONF_COOL_FLOW, CONF_POWER_AVAILABLE, CONF_DISCHARGE, CONF_FAN, CONF_COIL, CONF_RETURN,
    CONF_HEAT_SOURCE, CONF_ROLE, CONF_FLOOR, CONF_PRESENCE_HOME, CONF_PRESENCE_VACATION, CONF_HP_BUSY, CONF_TARGET_SOURCE, CONF_HP_DEFROST, CONF_HP_DHW,
    CONF_CONTROL, CONF_DEMAND, CONF_PRESSURE, CONF_FLOW_TEMP, CONF_MODULATION, CONF_FAULT_CODE, CONF_HEAT_OUTPUT,
    CONF_FLUE_TEMP, CONF_FUEL_LEVEL, CONF_CORE_TEMP, CONF_SOURCE_STATE, CONF_ZONES, CONF_GUARD_PASSWORD, CONF_GUARD_TOKEN, CONF_GUARD_URL, CONF_SAFETY,
)
from .safety_hub import hub_of, stop_held
from .core.guard import GuardLink
from .guard_client import GuardSender, settings_from
from .core.boiler_health import QUIET_STATES, BoilerHealth, health_kind, power_levels_known
from .core.sensor_drift import DriftWatch
from .const import CONF_HEAT_SOURCE, CONF_HP_POWER, CONF_INDOOR_CHECK, CONF_PRICE_CURVE, CONF_SURPLUS
from .core import measures as ms
from .core.heat_energy import HeatEnergy
from .core import energy_rating as er_
from .core import states as st_
from .core.plausibility import Plausibility
from .core.defaults import ROOM_SOURCES  # M3: defaults out of the matrix
from .core.drives import AC, drive  # M2b: what the control can do
from .core.settings_schema import build_config  # M3
from .core.target_source import ModeWatch, TargetFollower
from .core.price_follow import PRICE_FOLLOW_SOURCES, curve_points, price_shift
from .core.adapters import adapter_for
from .core.model import Reason
from .core.rooms import RoomMonitor, room_text
from .core.trv import RoomDemand, TrvCalibration, TrvPlan, TrvTargets
from .core.room_model import (
    PRESENT, SETTLE_S, RoomControl, RoomSpec, general_windows, presence_of,
)
from .core.cost import CostAdvice, compare
from .core.messages import explain
from .core.model import Decision, ExternalCommand, Inputs, Presence, Reading
from .core import inputs as in_
from .seen_view import SeenView
from dataclasses import replace
from .core.supervisor import Supervisor
from .core.zone import coupled
from .core.load import LoadClient, LoadManager
from .executor import Executor, write_log
from .rooms_ha import area_name, group_by_room, room_specs_for, room_value
from .units import climate_attrs_c, finite, climate_temp_c, source_value_c, to_system

_LOGGER = logging.getLogger(__name__)
_INTERVAL = timedelta(seconds=30)
SOURCE_REPAIR_AFTER_S = 300.0  # a source problem lasting this long goes to Repairs
SOURCE_SEVERE = ("no_flame", "no_response", "heating_fault", "uncommanded_burn", "flow_too_hot", "no_circulation")
CIRCULATION_STATES = ("flow_too_hot", "no_circulation", "poor_circulation")  # also a notification (bell)
PIPE_MAX_AGE_S = 3 * 3600.0  # a pipe sensor reports on change – a quiet pipe keeps its value this long
SOURCE_WORDS = {
    "hu": {"no_data": "a teljesítménymérő vagy lángjel nem ad adatot", "uncommanded_burn": "parancs nélkül ég (beragadt relé vagy kézi kapcsolás?)",
           "overheating": "túlfűt: a helyiség jóval a cél fölött van, és még fűt", "no_response": "a kazán nem reagál a relére (nincs áramfelvétel)",
           "no_flame": "nem gyújt be (a szivattyú megy, láng nincs)", "heating_fault": "fűtési hiba: sokáig fűt, a ház mégis hűl",
           "short_cycling": "taktol: óránként túl sok indítás",
           "flow_too_hot": "túl forró az előremenő: a hő nem jut ki a fűtőkörbe",
           "no_circulation": "nincs hőleadás: égés közben az előremenő alig melegszik (áll a szivattyú, légzsák, vagy leesett a csőhőmérő?)",
           "poor_circulation": "gyenge keringés: a visszatérő nem követi az előremenőt (elzárt szelepek, dugulás, levegős kör?)"},
    "en": {"no_data": "the power or flame reading gives no data", "uncommanded_burn": "burns without command (a stuck relay or a hand switch?)",
           "overheating": "overheating: the room is well above the target and still heated", "no_response": "the boiler does not answer the relay (no power draw)",
           "no_flame": "no ignition (the pump runs, no flame)", "heating_fault": "heating fault: long heating, the house still cools",
           "short_cycling": "short cycling: too many starts an hour",
           "flow_too_hot": "flow too hot: the heat does not leave for the heating circuit",
           "no_circulation": "no heat output: the flow hardly warms while burning (a stopped pump, an air lock, or a pipe sensor off its pipe?)",
           "poor_circulation": "poor circulation: the return does not follow the flow (closed valves, a blockage, air in the circuit?)"},
}
_SAVE_EVERY = timedelta(minutes=10)
_LOG_SIZE = 200


def _rooms_or_report(c) -> tuple[list, str | None] | None:
    """an external review: silent catch-alls: a coordinator's rooms for a check that must go on without them –
    None when they cannot be read. Without a Home Assistant (a bare test object) there are no rooms, as before; with
    one, a failure is a fault (logged once per streak, the fault sensor shows it) – the room windows that stop the
    boiler, the room sensors' problems and the room measurements were dropped without a word before."""
    try:
        specs = c.room_specs()
    except Exception:
        if getattr(c, "hass", None) is not None and hasattr(c, "sensor_problems") and hasattr(c, "_side_failed"):
            c._side_failed("rooms_config")
        return None
    if hasattr(c, "sensor_problems"):
        c.sensor_problems.pop(f"{SIDE_KEY}:rooms_config", None)
    return specs


def _since(value) -> datetime | None:
    """a stored time (ISO text) back as an aware datetime; None when it is missing or broken."""
    try:
        t = datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None
    return dt_util.as_utc(t) if t is not None and t.tzinfo is not None else None
_AGREEMENT_SIZE = 2880  # 24 hours
HA_STARTED = f"{DOMAIN}_ha_started"
FAILSAFE_AFTER = 3  # failed decisions in a row before the heat output is switched off
PROBLEM_WORDS_HU = {"lost": "nem elérhető", "stale": "rég nem jelentett", "out_of_range": "hihetetlen érték",
                    "jump": "hihetetlen ugrás", "internal_error": "belső hiba",
                    "drift": "eltér a helyiség ellenőrző hőmérőitől (elcsúszhatott)",
                    "drift_unsure": "eltér az ellenőrző hőmérőtől (nem tudni, melyik téved)"}
PROBLEM_WORDS_EN = {"lost": "unavailable", "stale": "silent for too long", "out_of_range": "unbelievable value",
                    "jump": "unbelievable jump", "internal_error": "internal error",
                    "drift": "differs from the room's witness thermometers (it may have drifted)",
                    "drift_unsure": "differs from the witness thermometer (which one is wrong is not known)"}
FAILSAFE_KEY = "hc_supervisor"  # its entry in sensor_problems (the fault binary sensor)
EXECUTOR_KEY = "hc_executor"  # a part of the executor that failed (relay, flow, fan, ...)
SIDE_KEY = "hc_step"  # a side step that failed (record, cost, health, rooms, trv)


def _view_of(coordinator) -> object:
    """the state view the core reads – `hass.states` where a coordinator (or a test's stand-in) has none."""
    view = getattr(coordinator, "_view", None)
    return view if view is not None else coordinator.hass.states


def ha_started(hass) -> datetime | None:
    """When this Home Assistant started, as noted by async_setup (None: not known – the entry's load counts)."""
    data = getattr(hass, "data", None)
    return data.get(HA_STARTED) if isinstance(data, dict) else None


def note_ha_start(hass) -> None:
    """At the domain's setup: Home Assistant is starting now – or it already runs (the first instance is added
    later), then its start lies far enough back for the restart protection."""
    if HA_STARTED in hass.data:
        return
    now = dt_util.utcnow()
    running = getattr(hass, "is_running", False)
    hass.data[HA_STARTED] = now - timedelta(days=1) if running else now


def load_manager(hass) -> LoadManager:
    """The one load manager of this Home Assistant (shared by every electric zone)."""
    return hass.data.setdefault(f"{DOMAIN}_load", LoadManager())


class HcCoordinator(DataUpdateCoordinator[Decision]):
    def __init__(self, hass: HomeAssistant, entry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=_INTERVAL)
        data = {**entry.data, **entry.options}
        self.conf = data
        # safety defaults by heat source (electric: no blind fallback, floor limit); an explicit setting wins
        # M3: one way for every body of HC (core/settings_schema.py) – the defaults by heat source and
        # system, a zone's curve, the settings, the floor flag and the wired thermostat's contact
        self.cfg = build_config(data)
        self.mode = data.get(CONF_MODE, MODE_SHADOW)
        self.supervisor = Supervisor(self.cfg)
        if self.mode == MODE_ACTIVE and self.cfg.load_limit_kw > 0 and self.cfg.boiler_power_kw > 0:
            # electric zones sharing a power budget: only live relays count (a shadow instance switches nothing)
            self.supervisor.load = LoadClient(load_manager(hass), entry.title, self.cfg.boiler_power_kw, self.cfg.load_limit_kw)
        self.enabled = True
        self.log: deque[dict] = deque(maxlen=_LOG_SIZE)
        self._agreement: deque[bool] = deque(maxlen=_AGREEMENT_SIZE)
        self._outdoor = in_.OutdoorAverage()  # the day average lives in the core
        # TRV heads only switches no relay – an old one left in the options is never driven
        self._executor = Executor(hass, self.mode, None if not drive(self.cfg.control).switches else data.get(CONF_ACTUATOR),
                                  data.get(CONF_EXTERNAL),
                                  data.get(CONF_FLOW), data.get(CONF_HEAT_ENABLE), self.cfg.keep_alive_s,
                                  exact_mode=drive(self.cfg.control).exact_mode,
                                  cool_mode=data.get(CONF_COOL_MODE), cool_flow=data.get(CONF_COOL_FLOW),
                                  discharge=data.get(CONF_DISCHARGE), fan=data.get(CONF_FAN),
                                  keep_script=data.get(CONF_KEEP_ALIVE_SCRIPT))
        # a local guard next to the relay takes HC's command as a lease (and regulates on its own without it)
        self.guard: GuardSender | None = None
        if data.get(CONF_GUARD_URL) and data.get(CONF_ACTUATOR):
            self.guard = GuardSender(hass, str(data[CONF_GUARD_URL]).strip(),
                                     GuardLink(settings_from(self.cfg, data), str(data.get(CONF_GUARD_TOKEN) or "")),
                                     password=str(data.get(CONF_GUARD_PASSWORD) or ""))
            self._executor.guard = self.guard
        self._guard_issue: str | None = None
        # the life-safety latch shared by every instance that watches safety inputs
        hub = hub_of(hass)
        hub.watch(entry.entry_id, list(data.get(CONF_SAFETY) or []))
        self.safety = hub if data.get(CONF_SAFETY) else None
        self._store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        # the restart protection counts from Home Assistant's start, not from this entry's load – an instance
        # added or reloaded (options saved) while Home Assistant runs has its sensors already and does not wait
        self._started = ha_started(hass) or dt_util.utcnow()
        self._last_save = dt_util.utcnow()
        # has a thermometer reported again since the start (the core's restart confirmation)
        self._restart_confirm = in_.RestartConfirm(self._started, self.cfg.restart_sensor_wait_s,
                                                   self.cfg.restart_settle_s)
        # the states as the core reads them – with a device's own "last seen" time where there is one
        self._view = SeenView(hass)
        self._last_key: tuple | None = None
        self._extra_samples: deque[tuple[datetime, float]] = deque()
        self._counted_extra = 0.0  # kWh of the other source that reached the house
        self._last_extra: float | None = None
        self.zone: dict = {}
        self.extra_kw = 0.0
        self.cost = CostAdvice("unknown")
        self.actual: bool | None = None
        # the 20 W / 115 W defaults are one boiler's – only levels given in the options (or measured by the
        # wizard) judge "no response" / "no flame" by the power draw
        self.health = BoilerHealth(self.cfg, health_kind(data.get(CONF_HEAT_SOURCE)),
                                   levels_known=power_levels_known(data))
        self.drift = DriftWatch(self.cfg)  # the reading against its witness thermometers
        cfg = self.cfg
        # the lowest believable room temperature never above the frost target minus 2 °C
        self._plaus_indoor = Plausibility(st_.indoor_floor(cfg.plaus_indoor_min, cfg.frost_temp), cfg.plaus_indoor_max,
                                          cfg.plaus_jump, cfg.plaus_confirm_s)
        self._warned_states: set[tuple[str, str]] = set()
        self._plaus_outdoor = Plausibility(cfg.plaus_outdoor_min, cfg.plaus_outdoor_max)
        self._plaus_floor = Plausibility(0.0, 50.0, 6.0, cfg.plaus_confirm_s)  # a floor sensor inside the screed
        self._follower = TargetFollower()
        # the managed thermostat (external / AC control): its integration, two-way following, pause
        self.managed = data.get(CONF_CONTROL, "tpi") in ("external", "ac") and bool(data.get(CONF_EXTERNAL))
        self.managed_platform: str | None = None
        self.adapter = adapter_for(None)
        self._managed_follower = TargetFollower()
        self._mode_watch = ModeWatch()
        self._own_seen = None  # the HC setpoint write whose echo the managed tracking has already seen
        self.adopted: dict | None = None  # {"target", "at", "how"}: the last target taken over from the thermostat
        self.paused = False
        self._paused_restored = False
        self._paused_unit: float | None = None  # AC: the unit's setpoint when the pause began
        if self.managed:
            self._detect_platform()
        self._sensor_bad_since: dict[str, datetime] = {}
        self.sensor_problems: dict[str, str] = {}  # entity → lost | stale | out_of_range | jump (after a while)
        self.degraded_since: datetime | None = None  # since when sensor_problems is not empty
        self.step_errors = 0  # failed decisions in a row (failsafe)
        self.mode_since: datetime | None = dt_util.utcnow()  # since when in this mode (the go-live checklist)
        # one room (a heater, an AC unit, a zone): the texts say "the room" instead of "the house"
        self.room_wording = data.get(CONF_HEAT_SOURCE) in ROOM_SOURCES or data.get(CONF_ROLE) == "zone"
        self.rooms = RoomMonitor(float(data.get(CONF_ROOM_TOL, 0.5)))
        self.room_advice: list = []
        self._room_groups: dict[str, list[str]] | None = None
        self._trv_groups: dict[str, list[str]] | None = None
        self.trv_targets = TrvTargets()
        self.trv_cal = TrvCalibration()
        self.trv_info: dict[str, dict] = {}  # room -> {target, offset, heads: {head: {calibration, written}}}
        self.room_demand = RoomDemand()
        self.asking_rooms: list[str] = []
        # rooms of one boiler (core/room_model.py)
        self._specs: tuple[list[RoomSpec], str | None] | None = None
        self.room_ctl: dict[str, RoomControl] = {}
        self.room_states: dict[str, dict] = {}  # room key -> what its climate and the info panel show
        # measurements (core/measures.py) – information; their problems turn the boiler problem sensor on
        self.runs = ms.RunCounter()
        self.switch_log = ms.SwitchLog()  # every output change with what it was decided on
        self.energy_days = ms.EnergyDays()
        self.heat_energy = HeatEnergy()  # 0.115: what the heating used and cost
        self._humid: dict[str, ms.Humidity] = {}
        self._radiators: dict[str, ms.RadiatorWatch] = {}
        self.measures: dict = {}
        self.measure_problems: list[str] = []

    # --- persistence -----------------------------------------------------------
    async def async_load(self) -> None:
        if getattr(self, "safety", None) is not None:
            await self.safety.async_load()  # a stop from before a restart holds
        data = await self._store.async_load()
        if not data:
            return
        self.supervisor.restore(data.get("supervisor", {}))
        if data.get("mode") != self.mode:
            # Going live (or back to shadow): the cycle phase of the old mode would delay the first start.
            self.supervisor.new_cycle()
        else:  # the same mode as before – since when (older records: the first decision in the log)
            self.mode_since = _since(data.get("mode_since")) or _since((data.get("log") or [{}])[0].get("time")) \
                or self.mode_since
        if data.get("heat_basis") != self._heat_basis():
            self.supervisor.heat_need.samples.clear()  # Learned under other settings: not comparable.
            self.supervisor.tau.samples.clear()  # audit HC-057: τ was measured against the old balance
        elif data.get("tau_basis") is not None and data.get("tau_basis") != self._tau_basis():
            # audit HC-057: the loss or the free heat given by hand moved the balance temperature τ is
            # measured against – its stretches are not comparable any more
            self.supervisor.tau.samples.clear()
        self.enabled = data.get("enabled", True)
        self.log.extend(data.get("log", []))
        self._outdoor = in_.OutdoorAverage(data.get("outdoor", []))
        try:  # audit HC-198: a damaged counter is zero, not an infinite heat for the house
            ce = float(data.get("counted_extra", 0.0))
        except (TypeError, ValueError):
            ce = 0.0
        self._counted_extra = ce if ce == ce and 0.0 <= ce < 1e7 else 0.0
        le = data.get("last_extra")
        self._last_extra = le if isinstance(le, (int, float)) and le == le and abs(le) < 1e9 else None
        self.rooms.restore(data.get("rooms") or {})
        self.drift.restore(data.get("drift") or {}, self.conf.get(CONF_INDOOR_CHECK))
        self.trv_targets.restore(data.get("trv") or {})
        self.trv_cal.restore(data.get("trv_cal") or {}, data.get("trv_cal_src"))
        for key, value in (data.get("room_ctl") or {}).items():
            self._ctl(key).restore(value)
        m = data.get("measures") or {}
        self.runs.restore(m.get("runs") or {})
        self.switch_log.restore(m.get("switch_log") or {})
        self.energy_days.restore(m.get("energy") or {})
        self.heat_energy.restore(m.get("heat_energy") or {})
        for key, hours in (m.get("humidity") or {}).items():
            if isinstance(hours, dict):
                self._humid.setdefault(key, ms.Humidity()).restore(hours)
        if self.managed:
            self._mode_watch.off_by_hand = bool(data.get("managed_off", False)) and self._two_way
            if "paused" in data:
                self.paused, self._paused_restored = bool(data["paused"]), True
                self._executor.paused = self.paused
            self._paused_unit = data.get("paused_unit")
            self.adopted = data.get("adopted")

    async def async_backfill(self) -> None:
        """Seed the heat need from the statistics so it does not start empty."""
        conf, need = self.conf, self.supervisor.heat_need
        energy, indoor, outdoor = conf.get(CONF_HEAT_ENERGY), conf.get(CONF_INDOOR), conf.get(CONF_OUTDOOR)
        if need.samples or not (energy and indoor and outdoor):
            return
        # The statistics do not tell when a zone door was open, so its heat is left out here.
        extra = None if conf.get(CONF_ZONE_DOORS) else conf.get(CONF_EXTRA_HEAT)
        try:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.statistics import statistics_during_period

            today = dt_util.start_of_local_day()
            ids = {energy, indoor, outdoor} | ({extra} if extra else set())
            stats = await get_instance(self.hass).async_add_executor_job(
                statistics_during_period, self.hass, today - timedelta(days=30), today, ids, "day", None,
                {"change", "mean"},
            )
        except Exception:  # Seeding is a convenience: the daily learning still runs.
            _LOGGER.debug("No statistics to seed the heat need from", exc_info=True)
            return
        window_start = dt_util.as_timestamp(today - timedelta(days=30))
        for day, kwh, degree_hours in seed_samples(
                stats, energy, indoor, outdoor, extra, float(conf.get(CONF_ENERGY_FACTOR, 1.0)),
                float(conf.get(CONF_EXTRA_FACTOR, 1.0)), window_start):
            need.add_sample(day, kwh, degree_hours)

    def _heat_basis(self) -> list:
        conf = self.conf
        return [conf.get(CONF_HEAT_ENERGY), conf.get(CONF_ENERGY_FACTOR), conf.get(CONF_EXTRA_HEAT),
                conf.get(CONF_EXTRA_FACTOR), sorted(conf.get(CONF_ZONE_DOORS) or []), conf.get(CONF_ZONE_DIFF)]

    def _tau_basis(self) -> list:
        """what τ's balance temperature hangs on besides the heat basis – the loss and free heat by hand."""
        return [float(self.cfg.house_loss_w_k or 0), float(self.cfg.house_gains_kw or 0)]

    async def async_save(self) -> None:
        await self._store.async_save({
            "supervisor": self.supervisor.state(),
            "mode": self.mode,
            "mode_since": self.mode_since.isoformat() if self.mode_since else None,
            "enabled": self.enabled,
            "log": list(self.log),
            "outdoor": self._outdoor.state(),
            "heat_basis": self._heat_basis(),
            "tau_basis": self._tau_basis(),
            "counted_extra": self._counted_extra,
            "rooms": self.rooms.state(),
            "drift": self.drift.state_dict(),
            "trv": self.trv_targets.state(),
            "trv_cal": self.trv_cal.state(),
            "trv_cal_src": dict(self.trv_cal.source),
            "room_ctl": {k: c.state() for k, c in self._ctls().items()},
            "last_extra": self._last_extra,
            "measures": {"runs": self.runs.state(), "energy": self.energy_days.state(),
                         "heat_energy": self.heat_energy.state(), "switch_log": self.switch_log.state(),
                         "humidity": {k: h.state() for k, h in self._humid.items()}},
            **({"managed_off": self.managed_off, "paused": self.paused, "paused_unit": self._paused_unit,
                "adopted": self.adopted} if self.managed else {}),
        })

    # --- reading Home Assistant ------------------------------------------------
    def _reading(self, entity_id: str | None, now: datetime) -> Reading:
        # a temperature in °F (or K) is read in °C – by the sensor's unit, a weather entity's temperature_unit;
        # read by the core (Home Assistant's `State` is the core's sample)
        return in_.reading(_view_of(self), entity_id, now)

    def _presence(self) -> Presence:
        """the values chosen in the settings count besides the built-in words; an unknown value of an
        input_select / sensor source is logged once (it counts as away, as before)."""
        pairs = []
        for entity_id in self.conf.get(CONF_PRESENCE) or []:
            state = self.hass.states.get(entity_id)
            # a source not created yet (a template sensor after a restart) is unreadable: the last presence holds
            pairs.append((entity_id, state.state if state is not None else None))
        held = getattr(getattr(self, "supervisor", None), "last_presence", None)
        result, unknown = st_.presence(pairs, self.conf.get(CONF_PRESENCE_HOME), self.conf.get(CONF_PRESENCE_VACATION),
                                       held=held)
        warned = self.__dict__.setdefault("_warned_states", set())
        for entity_id, value in unknown:
            if (entity_id, value) not in warned:
                warned.add((entity_id, value))
                _LOGGER.warning(
                    "%s: the presence source %s is \"%s\" – not a known home / vacation / away value, so it counts as "
                    "away. Choose its home and vacation values in the settings (Functions).",
                    getattr(getattr(self, "config_entry", None), "title", "HC"), entity_id, value)
        return result

    def _window_ids(self) -> list[str]:
        """the contacts that stop the boiler – the instance's list plus the windows of the leading room and of
        the rooms without a TRV; a contact of a TRV room closes only that room's heads."""
        got = _rooms_or_report(self)  # a failure is reported (the instance's own contacts still count)
        if got is None:
            return list(self.conf.get(CONF_WINDOWS) or [])
        specs, leading = got
        return general_windows(self.conf.get(CONF_WINDOWS), specs, leading)

    def _window_open(self) -> bool:
        return in_.any_on(self.hass.states, self._window_ids())

    def _cumulative(self, entity_id: str | None) -> float | None:
        state = self.hass.states.get(entity_id) if entity_id else None
        return finite(state.state) if state else None

    def _zone_state(self, indoor: Reading, now: datetime) -> tuple[bool, bool]:
        """Door open and coupled; without a zone the other source always counts."""
        conf = self.conf
        doors = conf.get(CONF_ZONE_DOORS) or []
        door_open = in_.any_on(self.hass.states, doors)
        temp = self._reading(conf.get(CONF_ZONE_TEMP), now).fresh(self.cfg.sensor_max_age_s)
        is_coupled = coupled(door_open, indoor.fresh(self.cfg.sensor_max_age_s), temp,
                             float(conf.get(CONF_ZONE_DIFF, 2.0)))
        self.zone = {"configured": bool(doors), "door_open": door_open, "temp": temp, "coupled": is_coupled}
        return door_open, is_coupled or not doors

    def _heat_energy(self, counts: bool) -> float | None:
        """Cumulative heat that reached the house."""
        conf = self.conf
        main = self._cumulative(conf.get(CONF_HEAT_ENERGY))
        extra = self._cumulative(conf.get(CONF_EXTRA_HEAT))
        if extra is not None:
            if counts and self._last_extra is not None and extra > self._last_extra:
                self._counted_extra += (extra - self._last_extra) * float(conf.get(CONF_EXTRA_FACTOR, 1.0))
            self._last_extra = extra
        if main is None and extra is None:
            return None
        return (main or 0.0) * float(conf.get(CONF_ENERGY_FACTOR, 1.0)) + self._counted_extra

    def _other_heat_kw(self, now: datetime) -> float:
        """Average heat of the other source over the last hour."""
        value = self._cumulative(self.conf.get(CONF_EXTRA_HEAT))
        if value is None:
            return 0.0
        samples = self._extra_samples
        if samples and samples[-1][0] > now:
            # code review: the clock went back – the "future" samples would stay for as long as the jump and
            # the other heat would read 0 meanwhile
            samples.clear()
        samples.append((now, value))
        while now - samples[0][0] > timedelta(hours=1):
            samples.popleft()
        hours = (now - samples[0][0]).total_seconds() / 3600
        if hours < 0.25 or value < samples[0][1]:
            return 0.0
        return (value - samples[0][1]) * float(self.conf.get(CONF_EXTRA_FACTOR, 1.0)) / hours

    def _actual_heating(self) -> bool | None:
        conf = self.conf
        if self.managed and not conf.get(CONF_FLAME) and not conf.get(CONF_REFERENCE):
            # no burner / heating signal of its own: the managed thermostat's hvac_action, read by its
            # adapter (None when the integration does not report it, e.g. Gree)
            state = self.hass.states.get(conf.get(CONF_EXTERNAL))
            if state is None or state.state in ("unknown", "unavailable"):
                return None
            return self.adapter.actual_heating(dict(state.attributes))
        # A flame sensor shows the real burner; otherwise the reference thermostat or the relay itself.
        entity = conf.get(CONF_FLAME) or conf.get(CONF_REFERENCE) or conf.get(CONF_ACTUATOR) or conf.get(CONF_EXTERNAL)
        state = self.hass.states.get(entity) if entity else None
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        if entity.startswith("climate."):
            # audit HC-159: read as the adapters do – preheating is heating, a missing action is unknown
            action = state.attributes.get("hvac_action")
            if action in ("heating", "preheating"):
                return True
            return False if action in ("idle", "off", "cooling", "drying", "fan") else None
        if state.state not in ("on", "off"):
            return None
        return state.state == "on"

    def _outdoor_average(self, reading: Reading, now: datetime) -> float | None:
        return self._outdoor.update(reading.fresh(self.cfg.sensor_max_age_s), now)

    # --- one decision ----------------------------------------------------------
    def build_inputs(self, now: datetime) -> Inputs:
        conf = self.conf
        # M3: its own latch, else the shared one – a room without inputs stops with the house too
        stop, stop_by = stop_held(self.hass, now, getattr(self, "safety", None))
        outdoor = self._plaus_outdoor.check(now, self._reading(conf.get(CONF_OUTDOOR), now))
        indoor = self._plaus_indoor.check(now, self._indoor_reading(now))
        floor = self._plaus_floor.check(now, self._reading(conf.get(CONF_FLOOR), now)) if conf.get(CONF_FLOOR) else Reading()
        self._update_sensor_problems(now)
        door_open, counts = self._zone_state(indoor, now)
        self.extra_kw = self._other_heat_kw(now)
        self.actual = self._actual_heating()
        return Inputs(
            now=now,
            indoor=indoor,
            outdoor=outdoor,
            outdoor_avg=self._outdoor_average(outdoor, now),
            presence=self._presence(),
            window_open=self._window_open() or (door_open and not counts),
            enabled=self.enabled,
            uptime_s=(now - self._started).total_seconds(),
            indoor_confirmed=self._indoor_confirmed(now),
            actual_heating=self.actual,
            heat_energy_kwh=self._heat_energy(counts),
            other_heat_kw=self.extra_kw if counts else 0.0,
            drop_temps=tuple((e, self._reading(e, now)) for e in conf.get(CONF_WINDOW_DROP) or []),
            room_demand=tuple(self._room_demand(now)),
            yield_margin=self.cfg.yield_margin if self.cost.advice == "other" else 0.0,
            **self._price_follow(now),
            assist_target=self._assist_target(),
            floor=floor,
            hp_mode=self._hp_mode(),
            call=self._call(),
            humidity=self._humidity(now),
            power_available=self._power_available(),
            coil=self._reading(conf.get(CONF_COIL), now) if conf.get(CONF_COIL) else Reading(),
            return_temp=self._reading(conf.get(CONF_RETURN), now) if conf.get(CONF_RETURN) else Reading(),
            managed_off=self.managed_off,
            circuits=self._circuits() if self.cfg.catchup_low else (),
            safety_stop=stop, safety=tuple(stop_by),
            **self._unit_inputs(),
        )

    def _price_follow(self, now: datetime) -> dict:
        """0.116: the price-following preheat's shift – only when switched on, for electric heat (heat pump, air
        conditioner, direct electric) and with a price curve; anything missing or broken is no shift."""
        cfg, conf = self.cfg, self.conf
        if not cfg.price_follow or not conf.get(CONF_PRICE_CURVE) or conf.get(CONF_HEAT_SOURCE) not in PRICE_FOLLOW_SOURCES:
            return {}
        try:
            state = self.hass.states.get(conf[CONF_PRICE_CURVE])
            points = curve_points(state.attributes.get("pontok") if state is not None else None,
                                  lambda t: dt_util.as_local(dt_util.parse_datetime(t)))
            surplus = price = buy = None
            if conf.get(CONF_SURPLUS) and (sp := self.hass.states.get(conf[CONF_SURPLUS])) is not None:
                try:
                    surplus = float(sp.state)
                except (TypeError, ValueError):
                    surplus = None
                price, buy = sp.attributes.get("betap_ar"), sp.attributes.get("vetel_ar")
            shift, why = price_shift(points, dt_util.as_local(now), up=cfg.price_up, down=cfg.price_down,
                                     hold_h=cfg.price_hold_h, surplus_kw=surplus,
                                     surplus_price=None if price is None else float(price),
                                     buy_price=None if buy is None else float(buy))
        except Exception:  # noqa: BLE001 – a broken curve never touches the heating
            _LOGGER.debug("price curve unreadable", exc_info=True)
            return {"price_why": "no_curve"}
        return {"price_shift": shift, "price_why": why}

    def _indoor_confirmed(self, now: datetime) -> bool:
        """after a restart a sleeping thermometer's value is often the one restored from before the restart,
        stamped with the start time – it looks fresh but is old. The room reading counts as confirmed once one of its
        thermometers reported again after the value first seen (or the wait is over)."""
        confirm = self._restart_confirm
        if confirm.confirmed:
            return True
        lead = self.leading_spec()
        return confirm.check(_view_of(self), [self.conf.get(CONF_INDOOR), *(lead.sensors if lead is not None else ())], now)

    def _indoor_reading(self, now: datetime) -> Reading:
        """The house thermometer; a leading room with a thermometer group gives the mean of its fresh ones."""
        main = self._reading(self.conf.get(CONF_INDOOR), now)
        lead = self.leading_spec()
        if lead is None or len(lead.sensors) < 2 or not self._explicit_rooms():
            return main
        group = in_.group_reading(_view_of(self), lead.sensors, now, self.cfg.sensor_max_age_s)
        return main if group is None else group

    def _update_sensor_problems(self, now: datetime) -> None:
        """Which sensor is missing, silent or unbelievable – reported after `sensor_problem_after_s`."""
        conf, cfg = self.conf, self.cfg
        checks = [(conf.get(CONF_INDOOR), self._plaus_indoor), (conf.get(CONF_OUTDOOR), self._plaus_outdoor)]
        if conf.get(CONF_FLAME):
            checks.append((conf.get(CONF_FLAME), None))
        if conf.get(CONF_FLOOR):
            checks.append((conf.get(CONF_FLOOR), self._plaus_floor))
        if self.cfg.demand_contact:
            checks.append((conf.get(CONF_DEMAND), None))
        # as Versatile Thermostat #2052: a window / door contact that is gone counts as closed – say so
        checks += [(e, None) for e in self._window_ids()]
        if conf.get(CONF_EXTERNAL):  # audit HC-107: the managed thermostat unavailable for long is reported
            checks.append((conf.get(CONF_EXTERNAL), None))
        if conf.get(CONF_ACTUATOR) and not getattr(self, "guard", None):  # audit HC-157: the relay too
            checks.append((conf.get(CONF_ACTUATOR), None))
        # audit HC-072: the contacts of the TRV rooms too – gone, they count as closed, so say so; rooms
        # that cannot be read are a fault of their own (`_rooms_or_report`), not a silent skip
        got = _rooms_or_report(self)
        if got is not None:
            seen = {e for e, _ in checks}
            checks += [(e, None) for s in got[0] if s.trvs for e in s.windows if e not in seen]
        current: dict[str, str] = {}
        for entity, plaus in checks:
            if not entity:
                continue
            state = _view_of(self).get(entity)
            if state is None or state.state in ("unknown", "unavailable"):
                current[entity] = "lost"
            elif plaus is not None and plaus.problem:
                current[entity] = plaus.problem
            elif plaus is not None and (now - in_.reported_at(state)).total_seconds() > cfg.sensor_max_age_s:
                current[entity] = "stale"
        # the reading against its witness thermometers – a problem of the reading's own entity
        drift = getattr(self, "drift", None)
        if drift is not None and drift.warning and conf.get(CONF_INDOOR) and conf.get(CONF_INDOOR) not in current:
            current[conf.get(CONF_INDOOR)] = "drift" if drift.state == "reference_off" else "drift_unsure"
        for entity in list(self._sensor_bad_since):
            if entity not in current:
                del self._sensor_bad_since[entity]
        for entity in current:
            self._sensor_bad_since.setdefault(entity, now)
        # HC's own entries (failsafe, executor parts, side steps) are kept – each clears itself when it works
        own = {k: v for k, v in (getattr(self, "sensor_problems", None) or {}).items() if str(k).startswith("hc_")}
        self.sensor_problems = {**own, **{e: why for e, why in current.items()
                                          if (now - self._sensor_bad_since[e]).total_seconds() >= cfg.sensor_problem_after_s}}

    def _call(self) -> bool | None:
        """Wired wall thermostat: its contact on / off; None when unknown, unavailable or not configured."""
        if not self.cfg.demand_contact:
            return None
        return in_.switch_on(self.hass.states, self.conf.get(CONF_DEMAND))

    def _power_available(self) -> bool | None:
        """Controlled (off-peak) power on? None without a signal or when it cannot be read (then it is assumed on)."""
        return in_.switch_on(self.hass.states, self.conf.get(CONF_POWER_AVAILABLE))

    def _humidity(self, now: datetime) -> Reading:
        """Room relative humidity (floor cooling); 0–100 % only."""
        reading = self._reading(self.conf.get(CONF_HUMIDITY), now) if self.conf.get(CONF_HUMIDITY) else Reading()
        return reading if reading.value is not None and 0 < reading.value <= 100 else Reading()

    def _hp_mode(self) -> str | None:
        """What the heat pump does besides heating the house, from its optional signals."""
        for key, mode in ((CONF_HP_DEFROST, "defrost"), (CONF_HP_DHW, "dhw")):
            state = self.hass.states.get(self.conf.get(key) or "")
            if state is not None and st_.busy(state.state, self.conf.get(CONF_HP_BUSY)):  # + chosen values
                return mode
        return None

    def _run_entity(self) -> str | None:
        """the relay whose switching on is one heating run (a flame also lights for hot water and relights
        within a run, so with a relay the starts are the relay's)."""
        entity = self.conf.get(CONF_ACTUATOR)
        return entity if entity and entity.split(".")[0] in ("switch", "input_boolean", "light") else None

    @callback
    def async_track_runs(self):
        """count each heating run when the relay switches on – on the event, not at the next decision."""
        entity = self._run_entity()
        if not entity:
            return lambda: None

        @callback
        def changed(event: Event) -> None:
            old, new = event.data.get("old_state"), event.data.get("new_state")
            if old is not None and new is not None and old.state == "off" and new.state == "on":
                self.runs.start(dt_util.now())

        return async_track_state_change_event(self.hass, [entity], changed)

    @callback
    def async_track_target_source(self):
        """Follow the setpoint of a wall thermostat / number: a hand on its knob becomes the manual target here
        (until the next scheduled change); what an HC instance wrote there itself is ignored."""
        entity = self.conf.get(CONF_TARGET_SOURCE)
        if not entity:
            return lambda: None

        def value(state) -> float | None:
            return source_value_c(self.hass, state) if state is not None else None

        self._follower.changed(value(self.hass.states.get(entity)), None, False)  # remember the start value

        @callback
        def changed(event: Event) -> None:
            v = value(event.data.get("new_state"))
            own = v is not None and write_log(self.hass).recent(entity, v, dt_util.utcnow())
            current = self.data.target if self.data is not None else None
            new = self._follower.changed(v, current, own)
            if new is not None:
                self.supervisor.manual_target = new
                _LOGGER.debug("%s: target %s taken over from %s", self.config_entry.title, new, entity)
                self.hass.async_create_task(self.async_request_refresh())

        return async_track_state_change_event(self.hass, [entity], changed)

    # --- the managed thermostat -------------------------------------------------------------------
    @property
    def _two_way(self) -> bool:
        """External control (not AC: there HC moves the setpoint all the time) with adopt_manual on."""
        return self.managed and drive(self.cfg.control).adopt_manual and self.cfg.adopt_manual

    @property
    def managed_off(self) -> bool:
        """Someone (not HC) switched the managed thermostat off: HC leaves it off (frost excepted)."""
        return self._two_way and self._mode_watch.off_by_hand

    def _detect_platform(self) -> None:
        """The integration behind the managed climate entity, from the entity registry; it picks the adapter."""
        entity = self.conf.get(CONF_EXTERNAL)
        try:
            entry = er.async_get(self.hass).async_get(entity) if entity else None
        except Exception:  # no registry (tests) – the generic adapter
            entry = None
        platform = entry.platform if entry is not None else None
        if platform is None and entity:
            platform = _platform_of_entity(self.hass, entity)  # a YAML entity without a unique_id
        self.managed_platform = platform
        self.adapter = adapter_for(self.managed_platform)
        self._executor.adapter = self.adapter

    def managed_info(self) -> dict | None:
        """For the climate attributes and the info panel."""
        if not self.managed:
            return None
        state = self.hass.states.get(self.conf.get(CONF_EXTERNAL))
        attrs = dict(state.attributes) if state is not None else {}
        sup = self.supervisor
        adopted = self.adopted if (self.adopted and sup.manual_target is not None
                                   and abs(float(self.adopted.get("target", 0)) - sup.manual_target) < 0.01) else None
        return {"entity_id": self.conf.get(CONF_EXTERNAL), "platform": self.managed_platform,
                "adapter": self.adapter.key, "adapter_name": self.adapter.name, "adapter_name_hu": self.adapter.name_hu,
                "state": state.state if state is not None else None, "target": attrs.get("temperature"),
                "hvac_action": attrs.get("hvac_action"), "adopt_manual": self._two_way,
                "paused": self.paused, "managed_off": self.managed_off, "adopted": adopted,
                "capabilities": self.adapter.describe(attrs)}

    def supervision_switch_id(self) -> str | None:
        """The entity_id of this instance's pause switch (the dial card switches it)."""
        if not self.managed:
            return None
        try:
            return er.async_get(self.hass).async_get_entity_id(
                "switch", DOMAIN, f"{self.config_entry.entry_id}_supervision_paused")
        except Exception:
            return None

    def _managed_details(self, decision: Decision) -> Decision:
        if not self.managed:
            return decision
        extra: dict = {}
        if self.paused:
            extra["paused"] = True
        a = self.adopted
        if (a and decision.manual and self.supervisor.manual_target is not None
                and abs(float(a.get("target", 0)) - self.supervisor.manual_target) < 0.01):
            extra["adopted"] = a["target"]
        return replace(decision, details={**decision.details, **extra}) if extra else decision

    def restore_paused(self, on: bool) -> None:
        """The pause switch's restored state – only when the coordinator's own store did not know it."""
        if not self._paused_restored:
            self.paused = self._executor.paused = bool(on)
            self._paused_restored = True

    async def async_set_paused(self, on: bool) -> None:
        """"HC supervision paused": nothing is written to the managed thermostat; switched off, HC takes over its
        current target as a manual target (no jump back)."""
        on = bool(on)
        if on == self.paused:
            return
        state = self.hass.states.get(self.conf.get(CONF_EXTERNAL))
        unit = climate_temp_c(self.hass, state.attributes, "temperature") if state is not None else None
        if on:
            self._paused_unit = unit
        else:
            self._adopt_on_resume(state, unit)
            self._paused_unit = None
        self.paused = self._executor.paused = on
        self._paused_restored = True
        await self.async_save()
        await self.async_request_refresh()

    def _adopt_on_resume(self, state, unit: float | None) -> None:
        if state is None or state.state in ("unknown", "unavailable") or unit is None or self.data is None:
            return
        now = dt_util.now()
        target = None
        if drive(self.cfg.control).finish == AC:
            # the unit's setpoint is the room target plus the correction: a change made during the pause moves the
            # room target by as much
            if self._paused_unit is not None and abs(unit - self._paused_unit) >= 0.01:
                target = round((self.data.target + unit - self._paused_unit) * 2) / 2
        elif abs(unit - (self.adapter.fit_target(self.data.target, climate_attrs_c(self.hass, state.attributes))
                         or self.data.target)) >= 0.01:
            target = unit
        if target is not None:
            self.supervisor.manual_target = target
            self.adopted = {"target": target, "at": now.isoformat(), "how": "resume"}
        if (self._two_way and state.state == "off" and not self._mode_watch.off_by_hand
                and self.data.external is not None and self.data.external.hvac != "off"):
            self._mode_watch.off_by_hand = True  # switched off during the pause: stays off

    @callback
    def async_track_managed(self):
        """0.42.0, external control: a target or on/off set on the managed thermostat by someone else is adopted
        (target: manual until the next scheduled change; off: left off until someone switches it on). What any HC
        instance wrote there is recognised and not taken back."""
        entity = self.conf.get(CONF_EXTERNAL)
        if not self._two_way:
            return lambda: None
        follow_target = self.conf.get(CONF_TARGET_SOURCE) != entity  # else the target-source option does it
        start = self.hass.states.get(entity)
        if start is not None:
            self._managed_follower.changed(source_value_c(self.hass, start), None, False)

        @callback
        def changed(event: Event) -> None:
            old, new = event.data.get("old_state"), event.data.get("new_state")
            if new is None:
                return
            now, log = dt_util.utcnow(), write_log(self.hass)
            refresh = False
            flag = self._mode_watch.changed(old.state if old is not None else None, new.state,
                                            log.recent_mode(entity, new.state, now, consume=True))
            if flag is not None:
                refresh = True
                _LOGGER.debug("%s: %s switched %s by hand", self.config_entry.title, entity, new.state)
            if follow_target:
                v = source_value_c(self.hass, new)
                last = self._managed_follower.last
                moved = v is not None and (last is None or abs(v - last) >= 0.01)
                own = moved and log.recent(entity, v, now) and log.stamp(entity) != self._own_seen
                if own:
                    self._own_seen = log.stamp(entity)  # its echo is seen: the same value again is a hand
                current = self.data.target if self.data is not None else None
                if v is not None and current is not None and not own:
                    fitted = self.adapter.fit_target(current, climate_attrs_c(self.hass, new.attributes))
                    if fitted is not None and abs(fitted - v) < 0.01:
                        current = v  # HC's own (rounded) target, written earlier: not a hand on the knob
                target = self._managed_follower.changed(v, current, own)
                if target is not None:
                    self.supervisor.manual_target = target
                    self.adopted = {"target": target, "at": dt_util.now().isoformat(), "how": "thermostat"}
                    refresh = True
                    _LOGGER.debug("%s: target %s adopted from %s", self.config_entry.title, target, entity)
            if refresh:
                self.hass.async_create_task(self.async_request_refresh())

        return async_track_state_change_event(self.hass, [entity], changed)

    def _circuits(self) -> tuple:
        """(kind, demanded flow target) of every mixing circuit that lists this instance's climate entity.
        A circuit not loaded yet, failed or without a target gives None – the room then keeps its own catch-up."""
        try:
            reg = er.async_get(self.hass)
            own = next((e.entity_id for e in er.async_entries_for_config_entry(reg, self.config_entry.entry_id)
                        if e.domain == "climate" and "_room_" not in (e.unique_id or "")), None)
            if own is None:
                return ()
            out = []
            for entry in self.hass.config_entries.async_entries(DOMAIN):
                conf = {**entry.data, **entry.options}
                if conf.get("role") != "circuit" or own not in (conf.get(CONF_ZONES) or []):
                    continue
                c = getattr(entry, "runtime_data", None)
                d = getattr(c, "data", None)
                ok = c is not None and d is not None and getattr(c, "last_update_success", True)
                kind = getattr(getattr(getattr(c, "circuit", None), "cfg", None), "circuit_kind", None) \
                    or conf.get("circuit_kind") or "radiator"
                out.append((kind, getattr(d, "demand_target", None) if ok else None))
            return tuple(out)
        except Exception:  # a report for the catch-up – never stops the decision
            _LOGGER.debug("The circuits of this room could not be read", exc_info=True)
            return ()

    def _assist_target(self) -> float | None:
        """Air conditioner: the house target, while the house says this source is cheaper and its door is open."""
        house = self.conf.get(CONF_ASSIST) if drive(self.cfg.control).finish == AC else None
        state = self.hass.states.get(house) if house else None
        if state is None or state.state in ("off", "unavailable", "unknown"):
            return None
        a = state.attributes
        if a.get("source_advice") in ("other", "other_zone_only") and a.get("zone_door_open"):
            return climate_temp_c(self.hass, a, "temperature")  # a climate shows the system unit
        return None

    def _unit_inputs(self) -> dict:
        """Air conditioner: its own reading, step and limits."""
        if drive(self.cfg.control).finish != AC:
            return {}
        state = self.hass.states.get(self.conf.get(CONF_EXTERNAL) or "")
        if state is None:
            return {}
        a = climate_attrs_c(self.hass, state.attributes)  # °F unit → °C (the executor writes it back in °F)
        num = lambda k: float(a[k]) if isinstance(a.get(k), (int, float)) else None
        return {"unit_temp": num("current_temperature"), "unit_step": num("target_temp_step"),
                "unit_min": num("min_temp"), "unit_max": num("max_temp")}

    def _price(self, entity_key: str, manual_key: str) -> float | None:
        """A sensor (for example from Rezsikövető) wins; the manual price is the fallback."""
        value = self._cumulative(self.conf.get(entity_key))
        if value is None:
            value = self.conf.get(manual_key)
        return float(value) if value else None

    def _compare_cost(self, decision: Decision) -> CostAdvice:
        conf = self.conf
        return compare(
            self._price(CONF_BOILER_PRICE, CONF_BOILER_PRICE_MANUAL), float(conf.get(CONF_ENERGY_FACTOR, 1.0)),
            self._price(CONF_OTHER_PRICE, CONF_OTHER_PRICE_MANUAL), decision.outdoor,
            float(conf.get(CONF_COP_HIGH, 4.0)), float(conf.get(CONF_COP_LOW, 2.4)), decision.heat_need_kw,
            self.zone.get("coupled", False) or not self.zone.get("configured", False),
        )

    def cost_ahead(self) -> dict:
        """0.115: the advice once the boiler's allowance is used up – advice only, it switches nothing. Read from the
        price sensor's attributes (Rezsikövető 2.5.0+: piaci_ar, varhato_keretatlepes, keret_felett); {} without them."""
        st = self.hass.states.get(self.conf.get(CONF_BOILER_PRICE) or "")
        if st is None:
            return {}
        a = st.attributes
        market = finite(a.get("piaci_ar"))
        if not market or a.get("keretes") is False:
            return {}
        d = self.data
        after = compare(market, float(self.conf.get(CONF_ENERGY_FACTOR, 1.0)),
                        self._price(CONF_OTHER_PRICE, CONF_OTHER_PRICE_MANUAL), d.outdoor if d else None,
                        float(self.conf.get(CONF_COP_HIGH, 4.0)), float(self.conf.get(CONF_COP_LOW, 2.4)),
                        d.heat_need_kw if d else None,
                        self.zone.get("coupled", False) or not self.zone.get("configured", False))
        return {"allowance_used_up": bool(a.get("keret_felett")), "allowance_ends": a.get("varhato_keretatlepes"),
                "boiler_price_after_allowance": market, "boiler_cost_after_allowance": after.boiler_cost,
                "advice_after_allowance": after.advice}

    def allowance(self, key: str) -> tuple[float | None, str | None]:
        state = self.hass.states.get(self.conf.get(key)) if self.conf.get(key) else None
        return (self._cumulative(self.conf.get(key)), state.attributes.get("unit_of_measurement") if state else None)

    def plain_summary(self, language: str | None = None) -> dict | None:
        """"why heating / why not" in a few plain lines (core/summary.py); None before the first decision."""
        d = self.data
        if d is None:
            return None
        from .core.summary import summarize
        try:
            ctx = self.supervisor.summary_context(d.now)
        except Exception:  # the summary is a report – it must never stop anything
            _LOGGER.debug("No summary context", exc_info=True)
            ctx = {}
        return summarize(d, ctx, language or self.hass.config.language, self.room_wording,
                         live=self.mode == MODE_ACTIVE, actual=self.actual, presets=tuple(self.cfg.presets_enabled),
                         season_on_below=self.cfg.season_on_below if self.cfg.season_enabled else None)

    def _record(self, decision: Decision) -> None:
        if decision.external is None and self.actual is not None:
            self._agreement.append(decision.output == self.actual)
        key = (decision.reason, decision.output, decision.fault, bool(decision.details.get("paused")))
        if key == self._last_key:
            return
        self._last_key = key
        self.log.append({
            "time": decision.now.isoformat(),
            "reason": decision.reason.value,
            "text_hu": explain(decision, "hu", self.room_wording),
            "text_en": explain(decision, "en", self.room_wording),
            "target": decision.target,
            "indoor": decision.indoor,
            "outdoor": decision.outdoor,
            "demand": round(decision.demand * 100),
            "output": decision.output,
            "actual": self.actual,
            "fault": decision.fault,
        })

    # --- energy rating estimate ----------------------------------------------------------------------------
    async def async_refresh_climate(self) -> None:
        """The outdoor sensor's daily means of the last year (statistics), once a day, for the energy rating."""
        # a sensor of its own for the rating's year (one with a longer history), else the outdoor sensor
        outdoor = self.conf.get(CONF_RATING_OUTDOOR) or self.conf.get(CONF_OUTDOOR)
        self._climate_day = dt_util.now().date()
        if not outdoor or self.cfg.house_area_m2 <= 0:
            return
        try:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.statistics import statistics_during_period

            today = dt_util.start_of_local_day()
            stats = await get_instance(self.hass).async_add_executor_job(
                statistics_during_period, self.hass, today - timedelta(days=366), today, {outdoor}, "day", None,
                {"mean"})
        except Exception:  # a convenience: the standard climate stands in
            _LOGGER.debug("No outdoor statistics for the energy rating", exc_info=True)
            return
        rows = []
        for row in stats.get(outdoor, []):
            start = row["start"]
            ts = start.timestamp() if hasattr(start, "timestamp") else float(start) / (1000 if start > 1e11 else 1)
            rows.append((dt_util.as_local(dt_util.utc_from_timestamp(ts)).date(), row.get("mean")))
        self._climate, self._climate_measured = er_.year_of(rows, today.date())  # gaps → standard climate

    def energy_rating(self) -> dict | None:
        """The estimate (core/energy_rating.py), or None when no floor area is set."""
        cfg, conf, need = self.cfg, self.conf, self.supervisor.heat_need
        try:
            return er_.rating(need.loss_kw_per_k, need.gains_kw, cfg.house_area_m2,
                              source=conf.get(CONF_HEAT_SOURCE), fuel=conf.get("heat_fuel"),
                              efficiency_pct=conf.get("heat_efficiency"),
                              cop_high=float(conf.get(CONF_COP_HIGH, 4.0)), cop_low=float(conf.get(CONF_COP_LOW, 2.4)),
                              dhw_kwh=cfg.dhw_kwh_year, aux_kwh=cfg.aux_kwh_year, primary_factor=cfg.primary_factor,
                              outdoor_days=getattr(self, "_climate", None),
                              measured_days=getattr(self, "_climate_measured", None))
        except Exception:
            _LOGGER.debug("Energy rating failed", exc_info=True)
            return None

    async def _async_update_data(self) -> Decision:
        now = dt_util.now()
        area = getattr(getattr(self, "cfg", None), "house_area_m2", 0) or 0
        if area > 0 and getattr(self, "_climate_day", None) != now.date():
            self._climate_day = now.date()
            self.hass.async_create_task(self.async_refresh_climate())
        if self.managed and self.managed_platform is None:
            self._detect_platform()  # the integration may load after HC
        try:
            # reading the inputs is part of the decision – a failure there counts for the failsafe too
            inputs = self.build_inputs(now)
            self.last_inputs = inputs  # shown by the info panel
            decision = self._managed_details(self.supervisor.step(inputs))
        except Exception:
            # security review H1: a held life-safety stop does not wait for the failsafe – its own off
            # decision at once, also from the first failed step
            if self._safety_held(now):
                decision = self._safety_fallback(now)
            else:
                # a decision that fails again and again must not leave the heat on – the relay (or the
                # managed thermostat) is switched off after FAILSAFE_AFTER failed steps in a row, and the fault
                # sensor says so
                decision = await self._failsafe(now)
        else:
            if self.step_errors:
                _LOGGER.warning("%s: the decision works again after %d failed step(s)", self.config_entry.title,
                                self.step_errors)
            self.step_errors = 0
            self.sensor_problems.pop(FAILSAFE_KEY, None)
        # the side steps each on their own – none of them may keep the decision from the relay
        self._side("record", lambda: self._record(decision))
        self._side("cost", lambda: setattr(self, "cost", self._compare_cost(decision)))
        self._side("health", lambda: self._update_health(decision, now))
        self._side("drift", lambda: self._update_drift(now))
        self._side("rooms", lambda: self._update_rooms(decision, now))
        self._side("measures", lambda: self._update_measures(decision, now))
        try:
            await self._executor.apply(decision)
            self.sensor_problems.pop(f"{EXECUTOR_KEY}:apply", None)
        except Exception:
            # code review: the parts catch their own failures; anything before them must not fail the whole
            # update either – it is a failed executor, shown by the fault sensor and Repairs like a failed part
            if f"{EXECUTOR_KEY}:apply" not in self.sensor_problems:
                _LOGGER.exception("%s: could not apply the decision", self.config_entry.title)
            self.sensor_problems[f"{EXECUTOR_KEY}:apply"] = "internal_error"
        for part in ("cool_mode", "discharge", "fan", "external", "flow", "relay"):
            key = f"{EXECUTOR_KEY}:{part}"
            if part in getattr(self._executor, "failed", set()):
                self.sensor_problems[key] = "internal_error"
            else:
                self.sensor_problems.pop(key, None)
        try:
            await self._apply_trvs(decision)
            self.sensor_problems.pop(f"{SIDE_KEY}:trv", None)
        except Exception:
            self._side_failed("trv")
        self._sync_repair(now)
        if getattr(self, "guard", None) is not None:
            decision.details["guard"] = self.guard.link.info(now)
            self._sync_guard_issue(now)
        # saved at once when the output or a boost changes (a crash or a power cut lost up to 10 minutes of
        # burns – the boost resume and the flame log rely on it), else every 10 minutes
        mark = (bool(decision.output), bool(getattr(self.supervisor, "boosting", False)))
        if now - self._last_save >= _SAVE_EVERY or mark != getattr(self, "_save_mark", mark):
            self._last_save = now
            await self.async_save()
        self._save_mark = mark
        return decision

    def _sync_repair(self, now: datetime) -> None:
        """as Better Thermostat 2.0: a lasting sensor or internal problem (sensor_problems, reported after
        `sensor_problem_after_s`) is also an entry in Home Assistant's Repairs, which clears itself when it is gone;
        `degraded_since` says since when."""
        problems = dict(getattr(self, "sensor_problems", None) or {})
        if not problems:
            self.degraded_since = None
        elif getattr(self, "degraded_since", None) is None:
            self.degraded_since = now
        key = tuple(sorted(problems.items()))
        if key == getattr(self, "_repair_key", ()):
            return
        self._repair_key = key
        try:
            issue_id = f"sensor_problem_{self.config_entry.entry_id}"
            if not problems:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
                return
            hu = str(getattr(self.hass.config, "language", "") or "").startswith("hu")
            words = PROBLEM_WORDS_HU if hu else PROBLEM_WORDS_EN
            lines = []
            for entity, why in sorted(problems.items()):
                state = self.hass.states.get(entity) if "." in entity else None
                name = state.attributes.get("friendly_name") if state is not None else None
                label = f"{name} ({entity})" if name else entity
                lines.append(f"- {label}: {words.get(why, why)}")
            ir.async_create_issue(
                self.hass, DOMAIN, issue_id, is_fixable=False, is_persistent=False,
                # audit HC-102: a failed decision or a heat output HC cannot drive is an error, not a warning
                severity=ir.IssueSeverity.ERROR if any(k == FAILSAFE_KEY or str(k).startswith(EXECUTOR_KEY)
                                                       for k in problems) else ir.IssueSeverity.WARNING,
                translation_key="sensor_problem",
                translation_placeholders={"name": self.config_entry.title, "problems": "\n".join(lines)})
        except Exception:  # the Repairs entry is a report – it must never stop the decision
            self._repair_key = None  # audit HC-100: tried again on the next step
            _LOGGER.debug("The Repairs entry could not be updated", exc_info=True)

    def _sync_guard_issue(self, now: datetime) -> None:
        """the local guard unreachable, or regulating on its own while HC runs – a Repairs entry."""
        problem = self.guard.link.problem(now) if self.guard is not None else None
        if problem == self._guard_issue:
            return
        self._guard_issue = problem
        issue_id = f"guard_problem_{self.config_entry.entry_id}"
        try:
            if problem is None:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
                return
            hu = str(getattr(self.hass.config, "language", "") or "").startswith("hu")
            words = {"unreachable": ("nem érhető el – a bérlet lejár, a helyi védő átveszi a vezérlést" if hu
                                     else "cannot be reached – the lease runs out and the local guard takes over"),
                     "taken_over": ("a saját tartalékprogramjával szabályoz (visszaadásra vár)" if hu
                                    else "regulates with its own fallback program (waiting to hand back)")}
            ir.async_create_issue(
                self.hass, DOMAIN, issue_id, is_fixable=False, is_persistent=False,
                severity=ir.IssueSeverity.WARNING, translation_key="guard_problem",
                translation_placeholders={"name": self.config_entry.title, "problem": words[problem],
                                          "url": self.guard.url})
        except Exception:  # a report – never stops the decision
            self._guard_issue = "retry"  # audit HC-100: differs from any problem – tried again next step
            _LOGGER.debug("The guard's Repairs entry could not be updated", exc_info=True)

    def _side(self, name: str, fn) -> None:
        try:
            fn()
        except Exception:
            self._side_failed(name)
        else:
            self.sensor_problems.pop(f"{SIDE_KEY}:{name}", None)

    def _side_failed(self, name: str) -> None:
        key = f"{SIDE_KEY}:{name}"
        if key not in self.sensor_problems:  # once per failure streak
            _LOGGER.exception("%s: %s failed – the decision goes on", self.config_entry.title, name)
        self.sensor_problems[key] = "internal_error"

    def _safety_held(self, now: datetime) -> bool:
        """the life-safety latch holds – its own, else the shared one (M3); a failing check: what the latch
        last knew, unknown as tripped."""
        held, self._safety_by = stop_held(getattr(self, "hass", None), now, getattr(self, "safety", None))
        return held

    def _safety_fallback(self, now: datetime) -> Decision:
        """the safety stop's decision when the supervisor raised – as Supervisor._safety_stop: off, no flow."""
        self.step_errors = getattr(self, "step_errors", 0) + 1
        _LOGGER.warning("%s: the decision failed (%d in a row) – the safety stop holds, heat off",
                          self.config_entry.title, self.step_errors)
        self.sensor_problems[FAILSAFE_KEY] = "internal_error"
        last = self.data
        target = last.target if last is not None and last.target is not None else float(getattr(self.cfg, "frost_temp", 7.0))
        managed = getattr(self, "managed", False) or (last is not None and last.external is not None)
        return Decision(now, Reason.SAFETY_STOP, target, None, None, demand=0.0, output=False,
                        limited_by="safety_stop", fault=True, flow_setpoint=None,
                        external=ExternalCommand("off", target) if managed else None,
                        details={"safety_by": list(getattr(self, "_safety_by", [])), "failsafe": self.step_errors})

    async def _failsafe(self, now: datetime) -> Decision:
        """The supervisor raised: log it; from the FAILSAFE_AFTER-th failure in a row the heat goes off (active mode
        through the executor's usual path) until a step works again – also without an earlier decision (an
        off decision of its own). Before that the error is raised as before (the entities go unavailable)."""
        self.step_errors = getattr(self, "step_errors", 0) + 1
        log_failure(self.config_entry.title, self.step_errors)  # audit HC-101: not a traceback every step
        last = self.data
        if self.step_errors < FAILSAFE_AFTER:
            raise
        if last is None:
            # outside review: failing from the first step after a start, there is no decision to base the
            # off command on – the relay (or the managed thermostat) stayed as it was. An off decision of its own.
            frost = float(getattr(self.cfg, "frost_temp", 7.0))
            last = Decision(now, Reason.SENSOR_LOST, frost, None, None,
                            external=ExternalCommand("off", frost) if getattr(self, "managed", False) else None)
        if self.step_errors == FAILSAFE_AFTER:
            _LOGGER.warning("%s: %d failed decisions in a row – the heat output is switched off for safety",
                            self.config_entry.title, self.step_errors)
        self.sensor_problems[FAILSAFE_KEY] = "internal_error"
        return replace(last, now=now, output=False, demand=0.0, fault=True, flow_setpoint=None,
                       external=ExternalCommand("off", last.target) if last.external is not None else None,
                       details={**(last.details or {}), "failsafe": self.step_errors},
                       shadow=None)

    def _groups(self) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
        if self._room_groups is None:
            self._room_groups = group_by_room(self.hass, list(self.conf.get(CONF_ROOMS) or []))
        if self._trv_groups is None:
            self._trv_groups = group_by_room(self.hass, list(self.conf.get(CONF_ROOM_TRVS) or []))
        return self._room_groups, self._trv_groups

    # --- rooms --------------------------------------------------------------------------------------------
    def _explicit_rooms(self) -> bool:
        return isinstance(self.conf.get("rooms"), list) and bool(self.conf.get("rooms"))

    def room_specs(self) -> tuple[list[RoomSpec], str | None]:
        """(rooms, leading room key): the saved `rooms`, else derived from the legacy options (rooms_ha)."""
        cached = getattr(self, "_specs", None)
        if cached is None:
            if self._explicit_rooms():
                cached = room_specs_for(self.hass, self.conf)
            else:
                sensors, trvs = self._groups()
                cached = room_specs_for(self.hass, self.conf, sensors, trvs)
            self._specs = cached
        return cached


    def other_rooms(self) -> list[RoomSpec]:
        """Every room but the leading one (the host thermostat is the leading room's)."""
        specs, leading = self.room_specs()
        return [s for s in specs if s.key != leading]

    def leading_spec(self) -> RoomSpec | None:
        specs, leading = self.room_specs()
        return next((s for s in specs if s.key == leading), None)

    def all_heads(self) -> list[str]:
        return list(dict.fromkeys(h for s in self.room_specs()[0] for h in s.trvs))

    def _ctls(self) -> dict[str, RoomControl]:
        if "room_ctl" not in self.__dict__:
            self.room_ctl = {}
        return self.room_ctl

    def _ctl(self, key: str) -> RoomControl:
        return self._ctls().setdefault(key, RoomControl())

    def _spec(self, room: str) -> RoomSpec | None:
        return next((s for s in self.room_specs()[0] if room in (s.key, s.name)), None)

    def _household(self, now: datetime) -> str:
        """home | away | vacation: the host's active preset (household presence or a preset set by hand)."""
        sup = getattr(self, "supervisor", None)
        try:
            active = sup.active_preset(now) if sup is not None else "home"
        except Exception:
            # home is the safe side (the rooms keep their comfort); no longer without a word – logged once per
            # streak and shown by the fault sensor
            if hasattr(self, "sensor_problems") and getattr(self, "config_entry", None) is not None \
                    and hasattr(self, "_side_failed"):
                self._side_failed("household")
            active = "home"
        else:
            if hasattr(self, "sensor_problems"):
                self.sensor_problems.pop(f"{SIDE_KEY}:household", None)
        return active if active in ("away", "vacation") else "home"

    def _presence_obs(self, spec: RoomSpec) -> list[bool | None]:
        name = None
        if spec.area:
            try:
                name = area_name(self.hass, spec.area)
            except Exception:
                name = None
        out = []
        for entity in spec.presence:
            st = self.hass.states.get(entity)
            out.append(presence_of(st.state if st is not None else None, dict(st.attributes) if st is not None else {},
                                   entity.split(".")[0], spec.area or spec.key, name or spec.name))
        return out

    def _update_presence(self, now: datetime) -> None:
        started = getattr(self, "_started", None)
        settling = started is not None and (now - started).total_seconds() < SETTLE_S
        for spec in self.other_rooms():
            ctl = self._ctl(spec.key)
            # a window of a TRV room closes the room's heads (after the window delay)
            ctl.update_window(now, bool(spec.trvs) and self._any_on(spec.windows), self.cfg.window_delay_s)
            if not spec.presence or not spec.trvs:
                ctl.presence_state = PRESENT
                continue
            ctl.presence_state = ctl.presence.update(now, self._presence_obs(spec), spec.absent_min * 60, settling)

    @callback
    def async_track_room_presence(self):
        """A presence source changes: decide at once (the 30 s step would follow anyway)."""
        ids = list(dict.fromkeys(e for s in self.other_rooms() if s.trvs for e in [*s.presence, *s.windows]))
        if not ids:
            return lambda: None

        @callback
        def changed(_event: Event) -> None:
            self.hass.async_create_task(self.async_request_refresh())

        return async_track_state_change_event(self.hass, ids, changed)

    def _room_target(self, spec: RoomSpec, house: float, now: datetime, commit: bool = True):
        cfg = self.cfg
        ctl = self._ctl(spec.key)
        return ctl.target(spec, now, house, self._household(now), cfg.frost_temp, cfg.target_vacation, commit,
                          window=ctl.window_open)

    def _any_on(self, ids: list[str]) -> bool:
        return any((s := self.hass.states.get(e)) is not None and s.state == "on" for e in ids)

    # --- a room's groups (its own sensor / binary sensors when it has more than one of a kind) ----------------
    def room_group_value(self, key: str, kind: str):
        """temperature: the mean of the room's fresh thermometers (the leading room: the house reading); presence:
        someone is in the room by any source (None: nothing known); window: any contact open."""
        spec = next((s for s in self.room_specs()[0] if s.key == key), None)
        if spec is None:
            return None
        now = dt_util.now()
        if kind == "temperature":
            return self._fresh_value(spec.sensors, now)
        if kind == "window":
            return self._any_on(spec.windows)
        obs = [o for o in self._presence_obs(spec) if o is not None]
        return any(obs) if obs else None

    def _trv_temp(self, head: str) -> float | None:
        """A head's own thermometer (the last fallback of a TRV room). audit HC-050: an unavailable head and
        a reading outside the indoor limits give nothing, as for the room thermometers."""
        state = self.hass.states.get(head)
        if state is None or state.state in ("unavailable", "unknown"):
            return None
        value = climate_temp_c(self.hass, state.attributes, "current_temperature")
        cfg = getattr(self, "cfg", None)
        lo, hi = (cfg.plaus_indoor_min, cfg.plaus_indoor_max) if cfg is not None else (3.0, 35.0)
        return value if value is not None and lo <= value <= hi else None

    def _fresh_value(self, ids: list[str], now: datetime) -> float | None:
        values = [r.value for e in ids if (r := self._reading(e, now)).fresh(self.cfg.sensor_max_age_s) is not None]
        return room_value([v for v in values if v is not None])

    def _room_reading(self, spec: RoomSpec, now: datetime) -> float | None:
        """A room's temperature: the mean of its fresh thermometers; a TRV room without one uses the thermometers
        chosen for its heads, else the heads' own sensors."""
        if spec.sensors:
            return self._fresh_value(spec.sensors, now)
        if not spec.trvs:
            return None
        chosen = [x for src in spec.head_sources().values() for x in src]
        value = self._fresh_value(chosen, now) if chosen else None
        return value if value is not None else room_value([t for h in spec.trvs if (t := self._trv_temp(h)) is not None])

    def _room_readings(self, now: datetime) -> dict[str, float | None]:
        """Every room but the leading one, by name."""
        return {s.name: self._room_reading(s, now) for s in self.other_rooms() if (s.sensors or s.trvs) and s.heated}

    def _room_demand(self, now: datetime) -> list[str]:
        """Optional, per room: a TRV room far below its target with an open head asks for heat."""
        self._update_presence(now)
        rooms_allowed = [s for s in self.other_rooms() if s.trvs and s.demand]
        if not rooms_allowed or self.data is None:
            self.asking_rooms = []
            self.room_demand.update(now, {})
            return []
        rooms = {}
        for spec in rooms_allowed:
            heating = any((s := self.hass.states.get(h)) is not None and s.attributes.get("hvac_action") == "heating"
                          for h in spec.trvs)
            rt = self._room_target(spec, self.data.target, now, commit=False)
            # audit HC-075: a room with its window open asks the boiler for nothing (its head still gets the
            # frost target)
            rooms[spec.name] = (self._room_reading(spec, now), rt.target if rt.reason not in ("off", "window") else None,
                                heating)
        self.asking_rooms = self.room_demand.update(now, rooms)
        return self.asking_rooms

    async def _apply_trvs(self, decision: Decision) -> None:
        """Every room: its target and state (for its climate); TRV heads get their room's target (+ calibration) –
        written only in active mode; a target set on the head by hand stays until the room's target changes."""
        specs, leading = self.room_specs()
        if decision.target is None:
            return
        if not specs:
            self.trv_info, self.room_states = {}, {}
            self._sync_trv_heads_issue(not drive(self.cfg.control).switches)  # nothing to set at all
            return
        now = dt_util.now()
        house = decision.target
        # security review M4: a life-safety stop takes every TRV room to the frost level – a head left open
        # keeps asking for heat (a central boiler, another source); written also in shadow, over a hand-set target
        stop = decision.reason == Reason.SAFETY_STOP
        frost = float(getattr(self.cfg, "frost_temp", 7.0))
        # with TRV heads only there is no relay to stop – the thermostat off (or summer) takes every head to
        # the frost level, an open window of the leading room its own heads (the other rooms watch their own windows)
        trv_only = not drive(self.cfg.control).switches
        all_off = trv_only and decision.reason in (Reason.DISABLED, Reason.SEASON_OFF)
        lead_window = trv_only and decision.reason == Reason.WINDOW
        self._sync_trv_heads_issue(trv_only and not any(sp.trvs for sp in specs))
        info: dict[str, dict] = {}
        states: dict[str, dict] = {}
        advice = {a.room: a for a in getattr(self, "room_advice", [])}
        asking = set(getattr(self, "asking_rooms", []))
        for spec in specs:
            is_lead = spec.key == leading
            temp = decision.indoor if is_lead else self._room_reading(spec, now)
            a = advice.get(spec.name)
            common = {"key": spec.key, "name": spec.name, "area": spec.area, "leading": is_lead, "trv": spec.has_trv,
                      "temperature": round(temp, 2) if temp is not None else None, "sensors": list(spec.sensors),
                      "house_target": house, "mode": spec.mode, "offset": spec.offset, "windows": list(spec.windows),
                      "advice": {"advice": a.advice, "deviation": a.deviation, "hours": a.hours} if a else None}
            if not spec.heated and not is_lead:  # measured only – no target, never heated by this instance
                states[spec.key] = {**common, "target": None, "reason": "unheated", "heating": False, "presence": None,
                                    "heated": False}
                continue
            if not spec.trvs:
                states[spec.key] = {**common, "target": house, "reason": "leading" if is_lead else "house",
                                    "heating": bool(decision.output), "presence": None}
                continue
            if stop:
                base, reason, presence = frost, "safety_stop", None
            elif all_off:
                base, reason, presence = frost, "off", None
            elif is_lead and lead_window:
                base, reason, presence = frost, "window", None
            elif is_lead:
                base, reason, presence = house, "leading", None
            else:
                rt = self._room_target(spec, house, now)
                base, reason = rt.target, rt.reason
                presence = self._ctl(spec.key).presence_state if spec.presence else None
            info[spec.name] = {"target": round(base, 2), "offset": round(base - house, 2), "room_temp": None,
                               "heads": {}, "key": spec.key, "reason": reason}
            heating = False
            for head in spec.trvs:
                state = self.hass.states.get(head)
                native = state.attributes if state is not None else {}
                attrs = climate_attrs_c(self.hass, native)  # in °C (a °F system shows °F)
                heating = heating or attrs.get("hvac_action") == "heating"
                step = float(attrs.get("target_temp_step") or 0.5)
                ref_ids = spec.head_sources().get(head, [])  # [] : its own sensor, no calibration
                self.trv_cal.set_source(head, ref_ids)
                ref = self._fresh_value(ref_ids, now) if ref_ids else None
                if ref is not None and info[spec.name]["room_temp"] is None:
                    info[spec.name]["room_temp"] = ref
                ext = self._trv_ext(head, now) if ref_ids else None
                on_ext = ext is not None and self._ext_active(ext)
                seen = self.__dict__.setdefault("_ext_on", {})
                if ext is not None and seen.get(head) is not None and seen[head] != on_ext:
                    # the head changed thermometer (onto the input / offline): the whole offset comes or goes
                    # at once – written now, not after the battery-sparing wait of a calibration drift
                    self.trv_targets.last_write.pop(head, None)
                # the head goes onto the input only after its offset was learned for a while on its own sensor
                # (one sample may be 0 with a cold radiator – the fallback when the input drops out); an offset kept
                # from before a restart counts as learned
                since = self.__dict__.setdefault("_cal_since", {})
                if ref_ids and head not in since:
                    since[head] = now - timedelta(seconds=self.EXT_LEARN_S) if head in self.trv_cal.offset else now
                learned = bool(ref_ids) and (now - since[head]).total_seconds() >= self.EXT_LEARN_S
                # on the input the head reports the room's own value – nothing to learn there; the offset
                # learned on its own sensor is kept for when the input drops out (remote_source_offline)
                cal = (self.trv_cal.offset.get(head, 0.0) if on_ext
                       else self.trv_cal.update(head, self._trv_temp(head), ref, now)) if ref_ids else 0.0
                if ext is not None:  # the head measures by the room's thermometer itself – no offset needed
                    if self.mode == MODE_ACTIVE and ref is not None:
                        switched = await self._write_trv_ext(head, ext, ref, now, select=learned)
                        if switched and not on_ext:
                            # switched in this very cycle – the room's own target now (not the offset one,
                            # which an unconfirmed write would otherwise repeat for half an hour)
                            on_ext = True
                            self.trv_targets.last_write.pop(head, None)
                    if on_ext:  # only while the head really uses it (else the offset stays)
                        cal = 0.0
                seen[head] = on_ext
                if reason in ("off", "window"):  # the frost level as it is – the valve is to close
                    cal = 0.0
                room_base = round(base / step) * step
                want = round((base + cal) / step) * step
                ref_st = self.hass.states.get(ref_ids[0]) if len(ref_ids) == 1 else None
                info[spec.name]["heads"][head] = {"sensor": ref_ids[0] if len(ref_ids) == 1 else (ref_ids or "head"),
                                                  **({"sensor_name": ref_st.attributes.get("friendly_name", ref_ids[0])}
                                                     if ref_st is not None else {}),
                                                  "sensor_temp": ref, "head_temp": self._trv_temp(head),
                                                  "external_input": ext[0] if ext else None,
                                                  "calibration": cal, "want": want,
                                                  "state": state.state if state is not None else None,
                                                  "head_target": attrs.get("temperature")}
                if self.mode != MODE_ACTIVE and not stop:
                    continue
                plan = self.trv_targets.plan(head, room_base, state.state if state is not None else None,
                                             attrs.get("temperature"), attrs.get("min_temp"), attrs.get("max_temp"),
                                             want=want, now=now)
                cur = attrs.get("temperature")
                if (stop and plan.target is None and plan.reason in ("manual", "wait", "pending")
                        and isinstance(cur, (int, float)) and cur - want >= 0.5):
                    # M4: the stop does not respect a hand-set or a calibration-held higher target
                    lo = attrs.get("min_temp")
                    plan = TrvPlan(max(want, float(lo)) if isinstance(lo, (int, float)) else want, "safety_stop")
                info[spec.name]["heads"][head]["plan"] = plan.reason
                if plan.target is None:
                    continue
                wl, noted, before = write_log(self.hass), False, None
                try:
                    value = to_system(self.hass, plan.target, native.get("target_temp_step"))
                    before = getattr(wl, "_last", {}).get(head)
                    wl.note(head, value, dt_util.utcnow())
                    noted = True
                    await call_service(self.hass, "climate", "set_temperature",
                                                        {"entity_id": head, "temperature": value}, blocking=True)
                    self.trv_targets.written(head, plan.target, room_base, now)
                except Exception:  # A head that does not answer must not stop the next decision.
                    if noted and hasattr(wl, "take_back"):  # audit HC-106: a failed write is not HC's
                        wl.take_back(head, before)
                    _LOGGER.warning("Could not set the target of %s", head, exc_info=True)
            ctl = self._ctl(spec.key)
            states[spec.key] = {**common, "target": round(base, 2), "reason": reason, "heating": heating,
                                "presence": presence, "presence_sources": list(spec.presence), "window": ctl.window_open,
                                "absent_since": ctl.presence.absent_since.isoformat() if ctl.presence.absent_since else None,
                                "enabled": ctl.enabled, "manual": ctl.manual, "preset": ctl.preset,
                                "demand_allowed": spec.demand, "asking": spec.name in asking,
                                "heads": info[spec.name]["heads"]}
        self.trv_info = info
        self.room_states = states

    # a head's external temperature input (SONOFF TRVZB on Zigbee2MQTT: number.<head>_external_temperature_input
    # with select.<head>_temperature_sensor_select = "remote_temperature"; the real option, "external" kept for
    # other heads). Found on the head's own device; else, in the head's
    # area, the one number / input_number named …external_temperature_input or …kulso_homerseklet (and its select).
    _EXT_NUM = ("external_temperature_input", "kulso_homerseklet")
    _EXT_SEL = ("temperature_sensor_select", "homero_valasztas")
    EXT_EVERY_S = 600.0  # the room temperature is written again at least this often (or on a 0.1 °C change)
    EXT_LEARN_S = 1800.0  # the head's offset is learned this long on its own sensor before it goes onto the input
    _EXT_ON = ("remote_temperature", "external")  # the select's option that makes the head use the input
    _EXT_OFFLINE = "remote_source_offline"  # TRVZB: the input went stale, the head measures itself until a new value

    def _ext_active(self, ext: tuple[str, str | None]) -> bool:
        """The head measures by the written room temperature: no select (the input alone decides), or the select on
        the input. Off (local) or offline: the head's own sensor – HC's offset calibration stays."""
        sel = ext[1]
        if not sel:
            return True
        st = self.hass.states.get(sel)
        return st is not None and st.state in self._EXT_ON

    def _trv_ext(self, head: str, now: datetime) -> tuple[str, str | None] | None:
        cache = self.__dict__.setdefault("_ext_cache", {})
        hit = cache.get(head)
        if hit is not None and (now - hit[0]).total_seconds() < 600:
            return hit[1]
        found = None
        try:
            from homeassistant.helpers import device_registry as dr, entity_registry as er
            ents, devs = er.async_get(self.hass), dr.async_get(self.hass)
            me = ents.async_get(head)
            if me is not None:
                pick = lambda cands, ends: [e for e in cands if e.entity_id.split(".", 1)[1].endswith(ends)]  # noqa: E731
                if me.device_id:
                    on_dev = er.async_entries_for_device(ents, me.device_id)
                    num = pick([e for e in on_dev if e.domain == "number"], self._EXT_NUM[:1])
                    sel = pick([e for e in on_dev if e.domain == "select"], self._EXT_SEL[:1])
                    if len(num) == 1:
                        found = (num[0].entity_id, sel[0].entity_id if len(sel) == 1 else None)
                area = me.area_id or (devs.async_get(me.device_id).area_id if me.device_id and devs.async_get(me.device_id) else None)
                if found is None and area:
                    in_area = [e for e in ents.entities.values() if e.area_id == area
                               or (not e.area_id and e.device_id and (d := devs.async_get(e.device_id)) is not None and d.area_id == area)]
                    num = pick([e for e in in_area if e.domain in ("number", "input_number")], self._EXT_NUM)
                    sel = pick([e for e in in_area if e.domain in ("select", "input_select")], self._EXT_SEL)
                    heads = [e for e in in_area if e.domain == "climate" and e.platform != DOMAIN]  # not HC's own room climate
                    if len(num) == 1 and len(heads) == 1:
                        found = (num[0].entity_id, sel[0].entity_id if len(sel) == 1 else None)
        except Exception:  # noqa: BLE001 – no registry: the offset calibration stays
            found = None
        cache[head] = (now, found)
        return found

    async def _write_trv_ext(self, head: str, ext: tuple[str, str | None], temp: float, now: datetime,
                             select: bool = True) -> bool:
        """Writes the room temperature to the head's input; with select, puts the head onto it. True: switched now."""
        num, sel = ext
        last = self.__dict__.setdefault("_ext_written", {})
        switched = False
        try:
            if sel and select:
                st = self.hass.states.get(sel)
                opts = (st.attributes.get("options") or []) if st is not None else []
                on = next((o for o in self._EXT_ON if o in opts), None)
                # offline: the head goes back by itself on the next value – no select written every cycle
                if on is not None and st.state not in (on, self._EXT_OFFLINE):
                    await call_service(self.hass, sel.split(".", 1)[0], "select_option",
                                                        {"entity_id": sel, "option": on}, blocking=True)
                    switched = True
            value = round(float(temp), 1)
            prev = last.get(head)
            # rounded – 15.1 − 15.0 is 0.0999… in floating point
            if (prev is not None and round(abs(prev[1] - value), 1) < 0.1
                    and (now - prev[0]).total_seconds() < self.EXT_EVERY_S):
                return switched
            await call_service(self.hass, num.split(".", 1)[0], "set_value", {"entity_id": num, "value": value},
                                                blocking=True)
            last[head] = (now, value)
        except Exception:  # noqa: BLE001 – a head that does not answer must not stop the next decision
            _LOGGER.warning("Could not write the room temperature to %s", num, exc_info=True)
            # audit HC-108: the head is on its input only with a value there – without one it counts as not
            # switched, so its calibration is kept
            return False
        return switched

    def _sync_trv_heads_issue(self, missing: bool) -> None:
        """a TRV-heads-only instance without any room with a head does nothing – a Repairs entry says so."""
        if missing == getattr(self, "_trv_heads_missing", False):
            return
        self._trv_heads_missing = missing
        issue_id = f"trv_no_heads_{self.config_entry.entry_id}"
        try:
            if missing:
                ir.async_create_issue(self.hass, DOMAIN, issue_id, is_fixable=False, is_persistent=False,
                                      severity=ir.IssueSeverity.WARNING, translation_key="trv_no_heads",
                                      translation_placeholders={"name": self.config_entry.title})
            else:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        except Exception:  # a report – never stops the decision
            self._trv_heads_missing = not missing  # audit HC-100: tried again next step
            _LOGGER.debug("The TRV heads Repairs entry could not be updated", exc_info=True)

    def _update_rooms(self, decision: Decision, now: datetime) -> None:
        """Single zone: the other rooms against the main thermometer; advice only, never the boiler."""
        others = [s for s in self.other_rooms() if (s.sensors or s.trvs) and s.heated]  # not a measured-only room
        if not others:
            return
        quiet = decision.reason in (Reason.REGULATING, Reason.AT_TARGET, Reason.THERMOSTAT_IDLE)
        readings = self._room_readings(now)
        self.rooms.update(now, decision.indoor, readings, quiet)
        trv_rooms = {s.name for s in others if s.trvs}
        self.room_advice = self.rooms.advice(now, sorted(readings))
        for a in self.rooms.announcements(now, self.room_advice):
            self.hass.bus.async_fire(EVENT_ROOM_ADVICE, {
                "entry_id": self.config_entry.entry_id, "instance": self.config_entry.title, "room": a.room,
                "advice": a.advice, "deviation": a.deviation, "hours": a.hours,
                "trv": a.room in trv_rooms,
                "text_hu": room_text(a, "hu", a.room in trv_rooms), "text_en": room_text(a, "en", a.room in trv_rooms)})

    async def async_backfill_rooms(self) -> None:
        """Seed the room deviations from the hourly statistics (every hour counts here, not only quiet ones)."""
        groups = {s.name: list(s.sensors) for s in self.other_rooms() if s.sensors}
        ids = sorted({e for v in groups.values() for e in v})
        indoor = self.conf.get(CONF_INDOOR)
        if not ids or not indoor or self.rooms.hours:
            return
        try:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.statistics import statistics_during_period

            end = dt_util.now().replace(minute=0, second=0, microsecond=0)
            stats = await get_instance(self.hass).async_add_executor_job(
                statistics_during_period, self.hass, end - timedelta(hours=72), end, set(ids) | {indoor}, "hour",
                None, {"mean"})
        except Exception:
            _LOGGER.debug("No statistics to seed the rooms from", exc_info=True)
            return
        for hour_iso, room, deviation in seed_room_hours(stats, indoor, groups):
            self.rooms.add_hour(room, hour_iso, deviation)

    def _update_health(self, decision: Decision, now: datetime) -> None:
        """Boiler health from the relay and the power draw; only for a relay this supervisor knows."""
        conf = self.conf
        relay_state = self.hass.states.get(conf.get(CONF_ACTUATOR)) if conf.get(CONF_ACTUATOR) else None
        relay_on = None if relay_state is None or relay_state.state not in ("on", "off") else relay_state.state == "on"
        power = self._reading(conf.get(CONF_BOILER_POWER), now).fresh(self.cfg.sensor_max_age_s) if conf.get(CONF_BOILER_POWER) else None
        flame = self.actual if conf.get(CONF_FLAME) else None
        # a wall thermostat's own setpoint rules the room: the overheating check has no target to compare to
        target = None if self.cfg.demand_contact else decision.target
        # the flow and return pipe temperatures (the measurement options) – the circulation watch; a pipe
        # sensor reports on change, so a quiet one keeps its last value for up to PIPE_MAX_AGE_S
        pipes = bool(conf.get(CONF_FLOW_TEMP) and conf.get(CONF_RETURN))
        flow = self._reading(conf.get(CONF_FLOW_TEMP), now).fresh(PIPE_MAX_AGE_S) if pipes else None
        ret = self._reading(conf.get(CONF_RETURN), now).fresh(PIPE_MAX_AGE_S) if pipes else None
        self.health.update(now, relay_on, power, flame, decision.fault, decision.indoor, target,
                           busy=bool(decision.details.get("hp_mode")),
                           watched=bool(conf.get(CONF_BOILER_POWER) or conf.get(CONF_FLAME)),
                           flow=flow, ret=ret, pipes=pipes)
        self._sync_source_repair(now)

    def _update_drift(self, now: datetime) -> None:
        """the reading HC decides by (before the plausibility check) against the witness thermometers of the
        settings – warnings only; the problem goes on the reading's entity (sensor problems, Repairs) and in the bell."""
        conf = getattr(self, "conf", None) or {}
        witnesses = [e for e in (conf.get(CONF_INDOOR_CHECK) or []) if e]
        if not witnesses or getattr(self, "drift", None) is None:
            if getattr(self, "drift", None) is not None:
                self.drift.update(now, None, {})  # unwatched
                if getattr(self, "_drift_noted", False):
                    self._drift_note()  # witnesses taken out: the bell's note goes too
            return  # nothing to check: no witnesses set (or a bare object without the watch)
        inputs = getattr(self, "last_inputs", None)
        reading = inputs.indoor.value if inputs is not None else None
        values = {e: self._reading(e, now).fresh(PIPE_MAX_AGE_S) for e in witnesses}
        self.drift.update(now, reading, values)
        self._drift_note()

    def _drift_note(self) -> None:
        """a drifted reading, once it is a sensor problem (after `sensor_problem_after_s`), is also a
        notification in the bell; it goes when the problem does."""
        from homeassistant.components import persistent_notification as pn
        entity = self.conf.get(CONF_INDOOR)
        why = (getattr(self, "sensor_problems", None) or {}).get(entity) if entity else None
        note_id = f"hc_drift_{self.config_entry.entry_id}"
        if why not in ("drift", "drift_unsure"):
            if getattr(self, "_drift_noted", False):
                pn.async_dismiss(self.hass, note_id)
                self._drift_noted = False
            return
        if getattr(self, "_drift_noted", None) == why:
            return
        hu = str(getattr(self.hass.config, "language", "") or "").startswith("hu")
        state = self.hass.states.get(entity)
        name = state.attributes.get("friendly_name") if state is not None else entity
        diff = self.drift.diff if self.drift.diff is not None else 0.0
        if hu:
            title = f"{self.config_entry.title}: helyiséghőmérő"
            text = (f"{name}: {PROBLEM_WORDS_HU[why]}. Eltérés a tanúk középértékétől: {diff:+.1f} °C.\n\n"
                    "A HC továbbra is e szerint fűt – nézd meg a hőmérőt (elem, hely, napsütés, radiátor közelsége).")
        else:
            title = f"{self.config_entry.title}: room thermometer"
            text = (f"{name}: {PROBLEM_WORDS_EN[why]}. Difference from the witnesses' median: {diff:+.1f} °C.\n\n"
                    "HC still heats by it – check the thermometer (battery, place, sunshine, a radiator nearby).")
        pn.async_create(self.hass, text, title=title, notification_id=note_id)
        self._drift_noted = why

    def _sync_source_repair(self, now: datetime) -> None:
        """a heat source problem (no ignition, no response, short cycling, heating fault, …) that lasts
        SOURCE_REPAIR_AFTER_S is also an entry in Home Assistant's Repairs – nobody has to write an automation to
        learn it. It clears itself when the source is fine again."""
        state = self.health.state
        bad = state not in QUIET_STATES
        if not bad:
            self._src_since = None
        elif getattr(self, "_src_since", None) is None or getattr(self, "_src_state", None) != state:
            self._src_since = now
        self._src_state = state
        show = state if bad and (now - self._src_since).total_seconds() >= SOURCE_REPAIR_AFTER_S else None
        if show == getattr(self, "_src_shown", None):
            return
        self._src_shown = show
        issue_id = f"source_problem_{self.config_entry.entry_id}"
        try:
            hu = str(getattr(self.hass.config, "language", "") or "").startswith("hu")
            words = SOURCE_WORDS["hu" if hu else "en"]
            self._circulation_note(show, words, hu)
            if show is None:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
                return
            ir.async_create_issue(
                self.hass, DOMAIN, issue_id, is_fixable=False, is_persistent=False,
                severity=ir.IssueSeverity.ERROR if show in SOURCE_SEVERE else ir.IssueSeverity.WARNING,
                translation_key="source_problem",
                translation_placeholders={"name": self.config_entry.title, "problem": words.get(show, show),
                                          "since": self._src_since.strftime("%H:%M")})
        except Exception:  # the Repairs entry is a report – it must never stop the decision
            self._src_shown = "retry"  # audit HC-100: tried again next step
            _LOGGER.debug("The Repairs entry could not be updated", exc_info=True)

    def _circulation_note(self, show: str | None, words: dict, hu: bool) -> None:
        """a circulation warning (flow too hot, no heat output, poor circulation) is also a notification in
        Home Assistant's bell, beside the Repairs entry; it goes when the warning ends. Nothing is switched."""
        from homeassistant.components import persistent_notification as pn
        note_id = f"hc_circulation_{self.config_entry.entry_id}"
        if show not in CIRCULATION_STATES:
            if getattr(self, "_circ_noted", False):
                pn.async_dismiss(self.hass, note_id)
                self._circ_noted = False
            return
        last = (self.health.circulation.attributes().get("last_burn") or {})
        measured = {k: last[k] for k in ("flow_rise", "return_rise", "delta_t") if last.get(k) is not None}
        if hu:
            title = f"{self.config_entry.title}: kazán-keringés"
            text = (f"{words.get(show, show)}.\n\nMért (utolsó égés): {measured or '–'}.\n\n"
                    "A HC ettől nem kapcsol semmit – nézd meg a kazánt (víznyomás, szivattyú, szelepek, légtelenítés).")
        else:
            title = f"{self.config_entry.title}: boiler circulation"
            text = (f"{words.get(show, show)}.\n\nMeasured (last burn): {measured or '–'}.\n\n"
                    "HC switches nothing for this – check the boiler (water pressure, pump, valves, bleeding).")
        pn.async_create(self.hass, text, title=title, notification_id=note_id)
        self._circ_noted = True

    # --- measurements ---------------------------------------------------
    def heat_energy_way(self) -> str | None:
        """0.115: how this instance's heating energy is counted – meter, power, estimated – or None (cannot be)."""
        from .core.heat_energy import COP_TYPED, ELECTRIC
        conf, src = self.conf, self.conf.get(CONF_HEAT_SOURCE)
        if conf.get("role", "standalone") not in ("standalone", "zone", "central"):
            return None
        if conf.get(CONF_HEAT_ENERGY):
            return "meter"
        if (src in ELECTRIC or src in COP_TYPED) and (conf.get(CONF_BOILER_POWER) or conf.get(CONF_HP_POWER)):
            return "power"
        if src in COP_TYPED or src in ("external_heat", "district_heating"):
            return None  # the heat of a COP or of the central system cannot be had from the run time alone
        if float(self.cfg.boiler_power_kw or 0) > 0 and drive(self.cfg.control).own_demand:
            return "estimated"
        return None

    def heat_energy_unit(self) -> str | None:
        """the unit of the fuel counter: the meter's, else kWh (electric) or m³ (a gas burner), else none."""
        from .core.heat_energy import COP_TYPED, ELECTRIC
        src = self.conf.get(CONF_HEAT_SOURCE)
        if self.conf.get(CONF_HEAT_ENERGY):
            st = self.hass.states.get(self.conf[CONF_HEAT_ENERGY])
            u = st.attributes.get("unit_of_measurement") if st is not None else None
            return "kWh" if str(u or "").lower() in ("wh", "kwh", "mwh") else u
        if src in ELECTRIC or src in COP_TYPED:
            return "kWh"
        from .core.fuel import _BURNERS
        fuel = self.conf.get("heat_fuel")
        if fuel in (None, "auto", "custom"):
            fuel = _BURNERS.get(src)
        return {"gas_m3": "m³", "lpg_kg": "kg", "pellet_kg": "kg", "oil_l": "L", "electric_kwh": "kWh"}.get(fuel)

    def _count_heat(self, way: str, heating, now: datetime) -> None:
        from .core.heat_energy import COP_DEFAULT, COP_RANGE, COP_TYPED, ELECTRIC
        conf, src = self.conf, self.conf.get(CONF_HEAT_SOURCE)
        factor = float(conf.get(CONF_ENERGY_FACTOR, 1.0) or 0)
        electric = src in ELECTRIC or src in COP_TYPED
        if src in COP_TYPED:  # the heat is the electricity × a COP
            factor = factor if COP_RANGE[0] <= factor <= COP_RANGE[1] else COP_DEFAULT
        elif src in ELECTRIC:
            factor = 1.0
        price = self._price(CONF_BOILER_PRICE, CONF_BOILER_PRICE_MANUAL)
        if price is None and electric:
            price = self._price(CONF_OTHER_PRICE, CONF_OTHER_PRICE_MANUAL)
        he = self.heat_energy
        if way == "meter":
            v, unit, _ = self._plain(CONF_HEAT_ENERGY)
            if v is not None and str(unit or "").lower() in ("wh", "mwh"):
                v = ms.to_kwh(v, unit)
            he.meter(now, v, factor, price)
        elif way == "power":
            key = CONF_HP_POWER if conf.get(CONF_HP_POWER) else CONF_BOILER_POWER
            v, unit, _ = self._plain(key)
            kw = None if v is None else (v if str(unit or "").lower() == "kw" else v / 1000.0)
            he.power(now, kw, factor, price)
        else:
            he.run(now, heating, float(self.cfg.boiler_power_kw), factor, price, src in ELECTRIC)

    def _plain(self, key: str) -> tuple[float | None, str | None, str | None]:
        """(number, unit, raw state) of an option's entity; a stale or missing one gives None."""
        entity = self.conf.get(key)
        state = self.hass.states.get(entity) if entity else None
        if state is None or state.state in ("unknown", "unavailable"):
            return None, None, None
        unit = state.attributes.get("unit_of_measurement")
        return finite(state.state), unit, state.state

    def _temp(self, entity: str | None, now: datetime) -> float | None:
        return self._reading(entity, now).fresh(self.cfg.sensor_max_age_s) if entity else None

    def measure_keys(self) -> list[str]:
        """The measurement inputs this instance has."""
        keys = [k for k in (*ms.FIELDS, CONF_HUMIDITY) if self.conf.get(k)]
        rooms = self.conf.get("rooms") if isinstance(self.conf.get("rooms"), list) else []
        if any(isinstance(r, dict) and (r.get("radiators") or r.get("humidity")) for r in rooms):
            keys.append("rooms")
        return keys

    def _log_switch(self, decision: Decision, now: datetime) -> None:
        """the commanded output's changes (in shadow mode too: what HC would switch) with the PWM cycle and the
        catch-up state they were decided in."""
        det = decision.details or {}
        if not hasattr(self, "switch_log"):
            self.switch_log = ms.SwitchLog()
        pwm = getattr(getattr(self, "supervisor", None), "pwm", None)
        start = getattr(pwm, "cycle_start", None)
        self.switch_log.update(
            now, bool(decision.output), indoor=decision.indoor, target=decision.target, demand=float(decision.demand),
            reason=str(getattr(decision.reason, "value", decision.reason)), limited_by=decision.limited_by,
            cycle_s=float(self.cfg.cycle_s) if drive(self.cfg.control).pwm_cycle else None,
            cycle_pos_s=round((now - start).total_seconds()) if start is not None and drive(self.cfg.control).pwm_cycle else None,
            carry_s=round(float(getattr(pwm, "carry_s", 0.0)), 1) if pwm is not None and drive(self.cfg.control).pwm_cycle else None,
            catchup=bool(det.get("catchup")), catchup_low=(det.get("catchup_mode") or {}).get("mode"))

    def _update_measures(self, decision: Decision, now: datetime) -> None:
        conf, limits = self.conf, ms.Limits.from_conf(self.conf)
        values: dict = {}
        p, unit, _ = self._plain(CONF_PRESSURE)
        if p is not None:
            u = str(unit or "bar").lower()
            values["pressure"] = round(p / {"psi": 14.5038, "kpa": 100.0, "hpa": 1000.0, "mbar": 1000.0,
                                            "pa": 100000.0}.get(u, 1.0), 2)  # hPa too
        flow, ret = self._temp(conf.get(CONF_FLOW_TEMP), now), self._temp(conf.get(CONF_RETURN), now)
        if flow is not None:
            values["flow_temp"] = round(flow, 1)
        if ret is not None:
            values["return_temp"] = round(ret, 1)
        if flow is not None and ret is not None:
            values["delta_t"] = round(flow - ret, 1)
        for key, name in ((CONF_MODULATION, "modulation"), (CONF_FUEL_LEVEL, "fuel_level")):
            v, _, _ = self._plain(key)
            if v is not None:
                values[name] = round(v, 1)
        for key, name in ((CONF_FLUE_TEMP, "flue_temp"), (CONF_CORE_TEMP, "core_temp")):
            if (v := self._temp(conf.get(key), now)) is not None:
                values[name] = round(v, 1)
        for key, name in ((CONF_FAULT_CODE, "fault_code"), (CONF_SOURCE_STATE, "source_state")):
            if conf.get(key):
                values[name] = self._plain(key)[2]
        if conf.get(CONF_HP_DHW):
            values["hot_water"] = decision.details.get("hp_mode") == "dhw"
        # starts and run time: from the real heating signal
        heating = self.actual if self.actual is not None else (
            decision.output if self.mode == MODE_ACTIVE and conf.get(CONF_ACTUATOR) else None)
        counted = heating is not None and drive(self.cfg.control).own_demand
        if counted:
            # with a relay its switching on is counted (async_track_runs); without one the heating signal's
            # starts, but not while it makes hot water
            dhw = self.hass.states.get(conf.get(CONF_HP_DHW) or "")
            self.runs.update(now, bool(heating), count_starts=self._run_entity() is None
                             and not (dhw is not None and dhw.state == "on"))
            values["runs"] = self.runs.summary(now)
        if drive(self.cfg.control).own_demand:
            self._log_switch(decision, now)
            values["switches_24h"] = self.switch_log.count(now)
        # COP: heat given off over the power taken
        if conf.get(CONF_HEAT_OUTPUT) and conf.get(CONF_HEAT_ENERGY):
            h, hu, _ = self._plain(CONF_HEAT_OUTPUT)
            e = self.hass.states.get(conf[CONF_HEAT_ENERGY])
            ev = finite(e.state) if e is not None else None
            self.energy_days.update(now, ms.to_kwh(h, hu),
                                    ms.to_kwh(ev, e.attributes.get("unit_of_measurement") if e is not None else None))
            values["cop"] = self.energy_days.summary(now)
        if (way := self.heat_energy_way()) is not None:
            try:
                self._count_heat(way, heating, now)
                values["heat_energy"] = self.heat_energy.summary(now)
            except Exception:  # a report – it must never stop the regulation
                _LOGGER.debug("Heat energy not counted", exc_info=True)
        problems = ms.source_problems(values, limits, self.runs.starts_last_hour(now) if counted else 0, counted)
        # rooms: radiators and humidity
        rooms: dict = {}
        got = _rooms_or_report(self) if hasattr(self, "room_specs") else None  # reported, not skipped
        specs = got[0] if got is not None else []
        for spec in specs:
            if not (spec.radiators or spec.humidity):
                continue
            st = self.room_states.get(spec.key) or {}
            room_t, target = st.get("temperature"), st.get("target")
            if room_t is None:  # the room step has not run yet (a start): its thermometers, the house's for the leading
                temps = [t for e in spec.sensors if (t := self._temp(e, now)) is not None]
                room_t = sum(temps) / len(temps) if temps else (
                    decision.indoor if spec.key == self.room_specs()[1] else None)
            out: dict = {}
            if spec.radiators:
                temps = [t for e in spec.radiators if (t := self._temp(e, now)) is not None]
                watch = self._radiators.setdefault(spec.key, ms.RadiatorWatch())
                needs = room_t is not None and target is not None and room_t < float(target) - 0.3
                status = watch.update(now, max(temps) if temps else None, room_t, bool(heating), needs,
                                      values.get("flow_temp"), conf.get(CONF_HEAT_SOURCE) == "heat_pump")
                cold = watch.cold_for_min(now)
                out["radiator"] = {"temp": round(max(temps), 1) if temps else None, "status": status,
                                   "cold_min": round(cold) if status == "cold" else 0}
                if status == "cold" and cold >= limits.radiator_cold_min:
                    problems.append(f"radiator_cold:{spec.name}")
            if spec.humidity:
                rh_vals = [v for e in spec.humidity if (v := self._plain_of(e)) is not None and 0 < v <= 100]
                rh = round(sum(rh_vals) / len(rh_vals), 1) if rh_vals else None
                hum = self._humid.setdefault(spec.key, ms.Humidity())
                surf = ms.surface(room_t, rh, decision.outdoor, self.cfg.mould_frsi) or {}
                hum.update(now, rh, surf.get("surface_rh"))
                out["humidity"] = {"value": rh, "dew_point": ms.dew_point(room_t, rh),
                                   "risk": hum.risk(rh, surf.get("surface_rh")), **surf,
                                   "frsi": self.cfg.mould_frsi if surf else None}
            rooms[spec.key] = {"name": spec.name, **out}
        if conf.get(CONF_HUMIDITY) and not any("humidity" in r for r in rooms.values()):
            rh = self._plain_of(conf[CONF_HUMIDITY])
            rh = rh if rh is not None and 0 < rh <= 100 else None
            hum = self._humid.setdefault("_house", ms.Humidity())
            surf = ms.surface(decision.indoor, rh, decision.outdoor, self.cfg.mould_frsi) or {}
            hum.update(now, rh, surf.get("surface_rh"))
            values["humidity"] = {"value": rh, "dew_point": ms.dew_point(decision.indoor, rh),
                                  "risk": hum.risk(rh, surf.get("surface_rh")), **surf,
                                  "frsi": self.cfg.mould_frsi if surf else None}
        if rooms:
            values["rooms"] = rooms
        self.measures = values
        self.measure_problems = problems

    def _plain_of(self, entity: str) -> float | None:
        state = self.hass.states.get(entity)
        return finite(state.state) if state is not None else None

    def mould_risk(self, key: str) -> dict | None:
        """A room's (or "_house") humidity values, for its sensor."""
        if key == "_house":
            return self.measures.get("humidity")
        return ((self.measures.get("rooms") or {}).get(key) or {}).get("humidity")

    @property
    def agreement_percent(self) -> float | None:
        if not self._agreement:
            return None
        return round(100 * sum(self._agreement) / len(self._agreement), 1)

    @property
    def is_shadow(self) -> bool:
        return self.mode == MODE_SHADOW


def _platform_of_entity(hass, entity_id: str) -> str | None:
    """The integration of a climate entity that has no registry entry (YAML without a unique_id)."""
    try:
        from homeassistant.components.climate import DATA_COMPONENT
        component = hass.data.get(DATA_COMPONENT)
        ent = component.get_entity(entity_id) if component is not None else None
        platform = getattr(ent, "platform", None)
        return getattr(platform, "platform_name", None)
    except Exception:
        return None


def _float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def seed_samples(stats: dict, energy: str, indoor: str, outdoor: str, extra: str | None,
                 energy_factor: float, extra_factor: float, window_start: float) -> list[tuple[str, float, float]]:
    """Daily heat-need samples from the daily statistics.

    A heat sensor whose statistics begin inside the window was created that day: its first day holds only
    the hours after it appeared, so it is left out (it would make the house look better insulated).
    """
    def _ts(value) -> float:
        return value.timestamp() if hasattr(value, "timestamp") else float(value) / (1000 if value > 1e11 else 1)

    by_day = {name: {_ts(row["start"]): row for row in rows} for name, rows in stats.items()}
    energy_days = sorted(by_day.get(energy, {}).items())
    if energy_days and energy_days[0][0] > window_start:
        energy_days = energy_days[1:]
    samples = []
    for start, row in energy_days:
        inside = by_day.get(indoor, {}).get(start, {}).get("mean")
        outside = by_day.get(outdoor, {}).get(start, {}).get("mean")
        if inside is None or outside is None or inside - outside < 5:
            continue
        kwh = (row.get("change") or 0.0) * energy_factor
        if extra:
            other = by_day.get(extra, {}).get(start, {}).get("change") or 0.0
            kwh += other * extra_factor
        if kwh > 0:
            day = dt_util.as_local(dt_util.utc_from_timestamp(start)).date().isoformat()
            samples.append((day, kwh, (inside - outside) * 24))
    return samples


def seed_room_hours(stats: dict, indoor: str, groups: dict[str, list[str]]) -> list[tuple[str, str, float]]:
    """Hourly (room − main) deviations from the hourly statistics; several sensors in a room by their mean."""
    def _ts(value) -> float:
        return value.timestamp() if hasattr(value, "timestamp") else float(value) / (1000 if value > 1e11 else 1)

    means = {name: {_ts(r["start"]): r.get("mean") for r in rows} for name, rows in stats.items()}
    out = []
    for start, main in sorted(means.get(indoor, {}).items()):
        if main is None:
            continue
        hour_iso = dt_util.as_local(dt_util.utc_from_timestamp(start)).isoformat()
        for room, ids in groups.items():
            value = room_value([v for e in ids if (v := means.get(e, {}).get(start)) is not None])
            if value is not None:
                out.append((hour_iso, room, value - main))
    return out

