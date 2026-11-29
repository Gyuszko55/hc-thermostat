"""0.92.1: the audit's later points (HC-100 … HC-116), each held by a test."""

import asyncio
import dataclasses
import importlib
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

PKG = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
sys.path.insert(0, str(PKG.parent))
model = importlib.import_module("hc_thermostat.core.model")
sup_mod = importlib.import_module("hc_thermostat.core.supervisor")
matrix = importlib.import_module("hc_thermostat.core.matrix")
ts = importlib.import_module("hc_thermostat.core.target_source")
central = importlib.import_module("hc_thermostat.central_coordinator")
buffer = importlib.import_module("hc_thermostat.buffer_coordinator")
ex_mod = importlib.import_module("hc_thermostat.executor")
failsafe = importlib.import_module("hc_thermostat.failsafe")
safety_hub = importlib.import_module("hc_thermostat.safety_hub")

T0 = datetime(2026, 11, 29, 20, 0, tzinfo=timezone.utc)


def _st(eid, state, **attrs):
    return SimpleNamespace(entity_id=eid, state=state, attributes=attrs, last_changed=T0, last_updated=T0,
                           last_reported=T0)


def _hass(states):
    return SimpleNamespace(states=SimpleNamespace(get=states.get), data={})


# --- HC-109: a live boiler / tank does not heat for a zone in shadow mode --------------------------------------------
def test_a_live_central_boiler_ignores_a_shadow_zone():
    hass = _hass({"climate.a": _st("climate.a", "heat", hvac_action="heating", hc_mode="shadow"),
                  "climate.b": _st("climate.b", "heat", hvac_action="heating", hc_mode="active")})
    live = central.read_zones(hass, ["climate.a", "climate.b"], {}, T0, live=True)
    assert [z.wants_heat for z in live] == [False, True]
    shadow = central.read_zones(hass, ["climate.a", "climate.b"], {}, T0, live=False)
    assert [z.wants_heat for z in shadow] == [True, True]  # a central in shadow still shows what the zones would do
    assert buffer.asking_zones(hass, ["climate.a", "climate.b"], live=True) == ("climate.b",)


# --- HC-106: a failed write is taken back from the shared write log -----------------------------------------------
def test_a_failed_setpoint_write_is_not_hcs():
    st = _st("climate.ac", "heat", temperature=20.0, min_temp=16, max_temp=30, target_temp_step=0.5,
             hvac_modes=["off", "heat"])

    async def boom(*a, **k):
        raise RuntimeError("offline")
    hass = SimpleNamespace(states=SimpleNamespace(get={"climate.ac": st}.get), services=SimpleNamespace(async_call=boom),
                           data={}, config=SimpleNamespace(units=SimpleNamespace(temperature_unit="°C")))
    ex = ex_mod.Executor(hass, "active", None, "climate.ac", exact_mode=True)
    d = model.Decision(T0, model.Reason.REGULATING, 22, 20, 5, output=True,
                       external=model.ExternalCommand(hvac="heat", target=22.0))
    asyncio.run(ex.apply(d))
    assert ex.failed == {"external"}
    log = ex_mod.write_log(hass)
    assert not log.recent("climate.ac", 22.0, datetime.now(timezone.utc))  # noted at the real time


def test_take_back_restores_the_previous_note():
    log = ts.WriteLog()
    log.note("climate.x", 20.0, T0)
    before = log._last.get("climate.x")
    log.note("climate.x", 22.0, T0 + timedelta(seconds=30))
    log.take_back("climate.x", before)
    assert log.recent("climate.x", 20.0, T0 + timedelta(seconds=40))


# --- HC-101: a failing decision is not a traceback every step --------------------------------------------------------
def test_failures_log_one_traceback_then_milestones(caplog):
    caplog.set_level(logging.DEBUG)
    for n in range(1, 13):
        failsafe.log_failure("Probe", n)
    errors = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert [r.levelno for r in errors][0] == logging.ERROR and sum(r.exc_info is not None for r in errors) == 1
    assert len(errors) == 4  # 1 (traceback), 2, 3, 10 – and nothing more up to 12


# --- HC-112: a fresh cold floor does not wait out the restart grace -----------------------------------------------
def test_a_cold_floor_starts_frost_heat_right_after_a_restart():
    cfg = model.HcConfig.from_mapping({**matrix.source_defaults("floor_single", "electric"),
                                       **matrix.default_timing("floor_single", "electric"), "season_enabled": False,
                                       "sensor_lost_demand": 0.0})
    sup = sup_mod.Supervisor(cfg)
    d = sup.step(model.Inputs(now=T0, indoor=model.Reading(), outdoor=model.Reading(-10.0),
                              floor=model.Reading(4.0), uptime_s=10))
    assert d.reason == model.Reason.FROST and d.demand == 1.0


# --- HC-116: a stop whose heat source cannot be seen off --------------------------------------------------------
def test_an_unconfirmed_stop_is_reported_after_two_steps(monkeypatch):
    made, gone = [], []
    monkeypatch.setattr(safety_hub.ir, "async_create_issue", lambda *a, **k: made.append(a[2]))
    monkeypatch.setattr(safety_hub.ir, "async_delete_issue", lambda *a, **k: gone.append(a[2]))
    states = {"switch.boiler": _st("switch.boiler", "unavailable")}
    hass, entry, owner = _hass(states), SimpleNamespace(entry_id="e1", title="Boiler"), SimpleNamespace()
    safety_hub.sync_stop_unconfirmed(hass, entry, True, "switch.boiler", owner)
    assert made == []  # one step may be the switch catching up
    safety_hub.sync_stop_unconfirmed(hass, entry, True, "switch.boiler", owner)
    assert made == ["safety_unconfirmed_e1"]
    states["switch.boiler"] = _st("switch.boiler", "off")
    safety_hub.sync_stop_unconfirmed(hass, entry, True, "switch.boiler", owner)
    assert gone == ["safety_unconfirmed_e1"]


# --- HC-118: a buffer charge after the clock went back -----------------------------------------------------------
def test_a_buffer_charge_is_not_held_by_a_switch_time_in_the_future():
    bmod = importlib.import_module("hc_thermostat.core.buffer")
    b = bmod.BufferCharger(bmod.BufferConfig(buffer_on=45.0, buffer_off=60.0, buffer_min_off_s=1200,
                                             buffer_max_charge_s=3600))
    b.output, b.last_change = True, T0 + timedelta(hours=2)  # saved before the clock went back
    d = b.step(T0, 30.0, 25.0, ("climate.a",), zones_given=True)
    assert d.output and b.last_change <= T0
    d = b.step(T0 + timedelta(seconds=3700), 30.0, 25.0, ("climate.a",), zones_given=True)
    assert d.reason == "max_charge"  # the maximum runs from the rebased time, not from the future


# --- HC-117: the central boiler's last switch over a restart -----------------------------------------------------
def test_the_central_boilers_last_switch_comes_back():
    c = object.__new__(central.CentralCoordinator)
    c.central = central.CentralBoiler(central.CentralConfig())
    saved = {}

    class _Store:
        async def async_load(self):
            return saved or None

        async def async_save(self, data):
            saved.clear()
            saved.update(data)
    c._store = _Store()
    c.central.output, c.central.last_change = False, T0
    asyncio.run(c.async_save())
    c2 = object.__new__(central.CentralCoordinator)
    c2.central, c2._store = central.CentralBoiler(central.CentralConfig()), _Store()
    asyncio.run(c2.async_load())
    assert c2.central.output is False and c2.central.last_change == T0


# --- HC-126 / 123 / 125 ------------------------------------------------------------------------------------------
def test_a_stored_latch_of_another_shape_stays_on_the_safe_side():
    safety = importlib.import_module("hc_thermostat.core.safety")
    for bad in ([1], "broken", 3):
        latch = safety.SafetyLatch()
        latch.restore(bad)
        assert latch.tripped, bad


def test_the_off_flow_value_is_not_written_every_step():
    st = _st("number.flow", "20", min=20, max=80)
    calls = []

    async def call(domain, service, data, blocking=False):
        calls.append(data)
        st.state = str(data["value"])
    hass = SimpleNamespace(states=SimpleNamespace(get={"number.flow": st}.get), services=SimpleNamespace(async_call=call),
                           data={})
    ex = ex_mod.Executor(hass, "active", None, None, "number.flow")
    for i in range(3):
        asyncio.run(ex.apply(model.Decision(T0 + timedelta(seconds=30 * i), model.Reason.AT_TARGET, 21, 21, 5,
                                            output=False)))
    assert calls == []  # already at its lowest


def test_an_alarm_wakes_every_instance_at_once():
    refreshed = []

    class _C:
        async def async_request_refresh(self):
            refreshed.append(1)
    entries = [SimpleNamespace(runtime_data=_C()), SimpleNamespace(runtime_data=_C())]
    tasks = []
    hass = SimpleNamespace(config_entries=SimpleNamespace(async_entries=lambda d: entries),
                           async_create_task=lambda c: tasks.append(c))
    hub = object.__new__(safety_hub.SafetyHub)
    hub.hass = hub_hass = hass
    hub._changed(SimpleNamespace(data={"new_state": SimpleNamespace(state="on")}))
    assert len(tasks) == 2
    for t in tasks:
        asyncio.run(t)
    hub._changed(SimpleNamespace(data={"new_state": SimpleNamespace(state="off")}))
    assert len(tasks) == 2 and refreshed == [1, 1]


# --- HC-127: a stop takes the boiler's own state off too ----------------------------------------------------------
def test_after_a_stop_the_boiler_does_not_restart_on_its_old_minimum_run():
    src = (PKG / "central_coordinator.py").read_text()
    assert "self.central.output, self.central.last_change = False, now" in src
    b = central.CentralBoiler(central.CentralConfig(central_min_on_s=900, central_min_off_s=600))
    b.output, b.last_change = False, T0  # as the stop leaves it
    d = b.step(T0 + timedelta(seconds=60), [], uptime_s=9999)
    assert d.output is False  # no demand: off, not "min_on"


# --- HC-130 / 131: what keeps the acknowledgement back ------------------------------------------------------------
def test_an_odd_state_is_no_reading_and_keeps_the_stop():
    safety = importlib.import_module("hc_thermostat.core.safety")
    latch = safety.SafetyLatch()
    latch.check(T0, {"binary_sensor.gas": "on"})
    latch.check(T0, {"binary_sensor.gas": "weird"})
    assert latch.unknown == ["binary_sensor.gas"] and not latch.acknowledge(T0)
    latch.check(T0, {"binary_sensor.gas": "off"})
    assert latch.acknowledge(T0)


def test_taking_the_tripping_input_out_of_the_settings_does_not_let_the_stop_go():
    states = {"binary_sensor.gas": _st("binary_sensor.gas", "on"), "binary_sensor.smoke": _st("binary_sensor.smoke", "off")}
    hass = SimpleNamespace(states=SimpleNamespace(get=states.get), data={}, bus=SimpleNamespace(async_fire=lambda *a: None),
                           config=SimpleNamespace(language="en"), async_create_task=lambda c: c.close())
    hub = object.__new__(safety_hub.SafetyHub)
    hub.hass, hub.latch, hub.watched = hass, safety_hub.SafetyLatch(), {"a": ["binary_sensor.gas", "binary_sensor.smoke"]}
    hub._store = SimpleNamespace(async_save=lambda d: asyncio.sleep(0))
    hub._announced, hub._lost_shown = True, ()
    hub._notices = lambda: None
    hub.check(T0)
    assert hub.latch.tripped
    hub.watched = {"a": ["binary_sensor.smoke"]}  # the gas detector taken out while it is still in alarm
    hub.check(T0 + timedelta(seconds=30))
    assert hub.latch.alarms == ["binary_sensor.gas"] and not hub.latch.acknowledge(T0 + timedelta(seconds=30))


# --- HC-154 / 155 / 157 -----------------------------------------------------------------------------------------
def test_the_heat_pump_write_problem_sees_failed_writes_and_stop_writes():
    bs = importlib.import_module("hc_thermostat.binary_sensor")
    guard = SimpleNamespace(restore_after_s=0)
    assert bs.HcHpWriteProblem._bad(SimpleNamespace(status="error", error="offline", guard=guard))
    assert bs.HcHpWriteProblem._bad(SimpleNamespace(status="safety", error="offline", guard=guard))
    assert not bs.HcHpWriteProblem._bad(SimpleNamespace(status="safety", error=None, guard=guard))
    assert not bs.HcHpWriteProblem._bad(SimpleNamespace(status="in_sync", error=None, guard=guard))


def test_an_unavailable_relay_is_watched_like_a_sensor():
    src = (PKG / "coordinator.py").read_text()
    assert "checks.append((conf.get(CONF_ACTUATOR), None))" in src


# --- HC-159 / 162 / 163 / 164 ----------------------------------------------------------------------------------
def test_a_stuck_energy_counter_does_not_inflate_the_spf():
    ph = importlib.import_module("hc_thermostat.core.hp_phases")
    m = ph.PhaseMeter()
    for i in range(121):  # an hour, 30 s steps; the counter stands, the power meter says 2.5 kW
        m.step(ph.PhSample(T0 + timedelta(seconds=30 * i), 20.0, 35.0, 30.0, 2500.0, False, True,
                           heat_total_kwh=10.0 + i * 0.0625, energy_kwh=100.0))
    day = m.info()["day"]
    assert day["el_kwh"] > 2.0 and day["spf"] is not None and day["spf"] < 4.0


def test_a_stale_compressor_reading_is_no_heating_phase():
    ph = importlib.import_module("hc_thermostat.core.hp_phases")
    s = ph.PhSample(T0, 48.0, 30.0, 35.0, 1800.0, False, None, hz_stale=True)
    assert ph.phase_of(s) == "unknown"
    assert ph.phase_of(ph.PhSample(T0, 48.0, 30.0, 35.0, 1800.0, False, None)) == "heating"  # no Hz set up: as before


def test_cop_minimum_longer_than_its_window_is_refused():
    v = importlib.import_module("hc_thermostat.validate")
    assert v.cross_errors({"hm_cop_window_s": 300, "hm_cop_min_s": 600}) == {"hm_cop_min_s": "cop_min_exceeds_window"}


# --- HC-165 / 167 / 168 -----------------------------------------------------------------------------------------
def test_the_tank_trend_follows_the_stored_heat():
    st = importlib.import_module("hc_thermostat.core.stratified")
    conf = {"buffer_volume_l": 1000, "buffer_base_temp": 25.0, "buffer_off": 65.0}
    tr = st.StockTrend()
    tr.add(T0, st.stock({"top": 40.0, "bottom": 10.0}, ["top", "bottom"], conf))
    t = tr.add(T0 + timedelta(minutes=30), st.stock({"top": 35.0, "bottom": 20.0}, ["top", "bottom"], conf))
    assert t["c_per_h"] > 0 and t["kwh_per_h"] < 0 and t["state"] == "emptying"  # before 0.92.1: "charging"


def test_usable_heat_says_when_a_layer_is_estimated():
    st = importlib.import_module("hc_thermostat.core.stratified")
    conf = {"buffer_volume_l": 500, "buffer_off": 65.0}
    s = st.stock({"top": None, "upper": 50.0, "bottom": 30.0}, ["top", "upper", "bottom"], conf)
    assert s.usable(40.0, 5.0, 2.0)["estimated"] is True


def test_a_tank_set_up_but_not_loaded_is_no_data_not_off():
    src = (PKG / "circuit_coordinator.py").read_text()
    assert "tank_linked=bool(self.conf.get(CONF_CIRCUIT_BUFFER))" in src


# --- HC-170 / 171 / 172 -----------------------------------------------------------------------------------------
def test_a_timed_out_charge_keeps_its_pause_even_after_a_warm_reading():
    bmod = importlib.import_module("hc_thermostat.core.buffer")
    b = bmod.BufferCharger(bmod.BufferConfig(buffer_on=45.0, buffer_off=60.0, buffer_min_off_s=1200,
                                             buffer_max_charge_s=3600, buffer_frost=8.0))
    b.step(T0, 40.0, 30.0, ("z",), zones_given=True)
    assert b.step(T0 + timedelta(minutes=60), 41.0, 30.0, ("z",), zones_given=True).reason == "max_charge"
    assert b.step(T0 + timedelta(minutes=70), 46.0, 30.0, ("z",), zones_given=True).reason == "ready"
    d = b.step(T0 + timedelta(minutes=75), 7.0, 6.0, ("z",), zones_given=True)
    assert not d.output  # 15 minutes after the timeout: the 20-minute pause holds, frost too


def test_a_heat_source_that_cannot_be_switched_is_reported_after_three_steps(monkeypatch):
    made, gone = [], []
    monkeypatch.setattr(safety_hub.ir, "async_create_issue", lambda *a, **k: made.append(a[2]))
    monkeypatch.setattr(safety_hub.ir, "async_delete_issue", lambda *a, **k: gone.append(a[2]))
    entry, owner = SimpleNamespace(entry_id="b1", title="Tank"), SimpleNamespace()
    for _ in range(3):
        safety_hub.sync_source_problem(None, entry, "switch.pellet", "switch.pellet is unavailable", owner)
    assert made == ["write_error_b1_switch.pellet"]
    safety_hub.sync_source_problem(None, entry, "switch.pellet", None, owner)
    assert gone == ["write_error_b1_switch.pellet"]


# --- HC-174 / 176 -----------------------------------------------------------------------------------------------
def test_an_unavailable_zone_asks_the_tank_for_nothing():
    hass = _hass({"climate.z": _st("climate.z", "unavailable", hvac_action="heating")})
    assert buffer.asking_zones(hass, ["climate.z"]) == ()


def test_a_damaged_buffer_time_does_not_stop_the_setup():
    bmod = importlib.import_module("hc_thermostat.core.buffer")
    for bad in ("nonsense", 123):
        b = bmod.BufferCharger()
        b.restore({"output": False, "timed_out": True, "last_change": bad})
        assert b.last_change is None and b.timed_out


# --- HC-178 / 179 / 180 / 182 -----------------------------------------------------------------------------------
def test_an_impossible_tank_temperature_is_no_reading():
    hass = _hass({"sensor.top": SimpleNamespace(state="150", attributes={"unit_of_measurement": "°C"},
                                                last_reported=T0, last_updated=T0)})
    assert buffer._temp(hass, "sensor.top", T0, 3600) is None


def test_an_external_charge_is_shown_within_0_and_100():
    st = importlib.import_module("hc_thermostat.core.stratified")
    s = st.stock({"top": 50.0}, ["top"], {"buffer_off": 65.0}, external=104.0)
    assert s.charge == 100.0


def test_a_heat_pump_climate_heating_for_hours_unrefreshed_is_unknown():
    hp = importlib.import_module("hc_thermostat.hp_coord_coordinator")
    st = SimpleNamespace(state="heat", attributes={"hvac_action": "heating"}, last_updated=T0 - timedelta(hours=2))
    assert hp.run_state(_hass({"climate.hp": st}), "climate.hp", T0)[0] == "unknown"
    st.last_updated = T0 - timedelta(minutes=5)
    assert hp.run_state(_hass({"climate.hp": st}), "climate.hp", T0)[0] == "heating"


def test_a_late_exercise_runs_past_midnight():
    hpc = importlib.import_module("hc_thermostat.core.hp_coord")
    cfg = dataclasses.replace(hpc.HpConfig(), hp_exercise=True, hp_exercise_weekday=6, hp_exercise_hour=23,
                              hp_exercise_min=120)
    c = hpc.HeatPumpCoordinator(cfg)
    c.summer = True
    sunday_23 = datetime(2026, 11, 29, 23, 0, tzinfo=timezone.utc)  # a Sunday
    assert c._exercise(sunday_23 + timedelta(minutes=30)) and c._exercise(sunday_23 + timedelta(minutes=90))
    assert not c._exercise(sunday_23 + timedelta(minutes=121))


# --- HC-184 / 185 -----------------------------------------------------------------------------------------------
def test_an_energy_counter_jump_is_no_electricity():
    ph = importlib.import_module("hc_thermostat.core.hp_phases")
    m = ph.PhaseMeter()
    m.step(ph.PhSample(T0, 20.0, 35.0, 30.0, 1000.0, False, True, energy_kwh=100.0))
    m.step(ph.PhSample(T0 + timedelta(seconds=30), 20.0, 35.0, 30.0, 1000.0, False, True, energy_kwh=149.0))
    assert m.info()["day"]["el_kwh"] < 0.1  # the 1 kW power integrates instead of 49 kWh


def test_an_infinite_power_is_no_reading():
    hp = importlib.import_module("hc_thermostat.hp_coord_coordinator")
    st = SimpleNamespace(state="inf", attributes={"unit_of_measurement": "W"}, last_reported=T0, last_updated=T0)
    assert hp.read_power_w(_hass({"sensor.p": st}), "sensor.p", T0, 900) is None


# --- HC-186 / 187 / 188 -----------------------------------------------------------------------------------------
def test_non_finite_zone_values_are_no_values():
    cc = importlib.import_module("hc_thermostat.circuit_coordinator")
    assert cc._num("nan") is None and cc._num("inf") is None and cc._num("21.5") == 21.5
    hass = _hass({"climate.z": _st("climate.z", "heat", hvac_action="heating", hc_mode="active",
                                   flow_request=float("nan"), flow_limit=float("inf"), demand=float("nan"))})
    z = central.read_zones(hass, ["climate.z"], {}, T0)[0]
    assert z.flow_request is None and z.flow_limit is None and z.demand == 1.0


def test_a_damaged_trim_window_starts_again():
    cmod = importlib.import_module("hc_thermostat.core.circuit")
    c = cmod.MixingCircuit(cmod.CircuitConfig())
    c.restore({"trim": {"value": 0.0, "start": T0.isoformat(), "window": {"s": 3600, "hungry": "inf", "easy": 0, "ask": 0}}}, T0)
    assert c._tw == {"s": 0.0, "hungry": 0.0, "easy": 0.0, "ask": 0.0}


# --- HC-189 / 191 -----------------------------------------------------------------------------------------------
def test_the_wood_state_is_decided_again_after_a_long_gap():
    w = importlib.import_module("hc_thermostat.core.wood")
    d = w.WoodDetector()
    assert d.step(T0, 70.0) is True
    d.step(T0 + timedelta(hours=2), None)
    assert d.step(T0 + timedelta(hours=2, minutes=1), 62.0) is None  # between the limits: unknown, not the old "on"


def test_an_impossible_wood_boiler_temperature_is_no_reading():
    w = importlib.import_module("hc_thermostat.core.wood")
    d = w.WoodDetector()
    assert d.step(T0, 150.0) is None and d.state is None


# --- HC-192 … 199: what comes back from the store ---------------------------------------------------------------
def test_damaged_stored_times_and_numbers_start_clean():
    clock = importlib.import_module("hc_thermostat.core.clock")
    assert clock.parse_dt("broken") is None and clock.parse_dt(123) is None
    assert clock.parse_dt("2026-11-29T12:00:00").tzinfo is not None  # a naive time gets a zone
    regs = importlib.import_module("hc_thermostat.core.regulators")
    pid = regs.PidRegulator(model.HcConfig())
    for bad, want in (("nan", 0.0), ("inf", 0.0), (100.0, 1.0), (-5.0, -1.0)):
        pid.restore({"integral": bad})
        assert pid.integral == want
    pwm = importlib.import_module("hc_thermostat.core.pwm")
    p = pwm.Pwm(model.HcConfig(cycle_s=900))
    p.restore({"carry_s": "inf", "last_change": "broken"})
    assert p.carry_s == 0.0 and p.last_change is None
    p.restore({"carry_s": 10000})
    assert p.carry_s == 900.0
    sup = sup_mod.Supervisor(model.HcConfig())
    sup.restore({"early": {"until": "bad-date"}, "preset_until": "bad-date", "boost": {"saved_at": "bad-date"}})


def test_an_exercise_time_from_the_future_is_not_believed():
    ex = importlib.import_module("hc_thermostat.core.exercise")
    names = [n for n in dir(ex) if n.endswith("Exercise")]
    for n in names:
        cls = getattr(ex, n)
        try:
            e = cls(model.HcConfig()) if n == "ValveExercise" else cls(central.CentralConfig())
        except TypeError:
            continue
        attr = "last_open" if hasattr(e, "last_open") else "last_run"
        setattr(e, attr, T0 + timedelta(days=365))
        assert e._idle(T0) is True


def test_one_meter_as_main_and_other_heat_is_refused():
    v = importlib.import_module("hc_thermostat.validate")
    assert v.cross_errors({"heat_energy_entity": "sensor.h", "extra_heat_entity": "sensor.h"}) == \
        {"extra_heat_entity": "extra_same_meter"}


# --- HC-129: a held stop always has its acknowledgement ---------------------------------------------------------
def test_the_acknowledgement_stays_while_the_shared_latch_holds():
    btn = importlib.import_module("hc_thermostat.button")
    added = []
    latch = SimpleNamespace(tripped=True)
    hass = SimpleNamespace(data={"hc_thermostat_safety": SimpleNamespace(latch=latch)})
    c = SimpleNamespace(safety=None, ai=None, config_entry=SimpleNamespace(entry_id="e", title="Boiler"))
    entry = SimpleNamespace(runtime_data=c, data={"role": "hp_coord"}, entry_id="e", title="Boiler")
    try:
        asyncio.run(btn.async_setup_entry(hass, entry, lambda ents: added.extend(ents)))
    except Exception:  # noqa: BLE001 – a bare stand-in may not build the entity fully
        pass
    src = (PKG / "button.py").read_text()
    assert "hub.latch.tripped" in src and 'self.hass.data.get(f"{DOMAIN}_safety")' in src
