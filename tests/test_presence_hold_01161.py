"""0.116.1: the household presence holds over a restart.

During a vacation every Home Assistant restart took the schedule's home / night target for one step (30 s): the
presence source (a template sensor) was created only after HC's first step, and a source nobody can read counted
as home. The 4–5 °C jump started a boost and the boiler burned for ~5 minutes. Now unreadable sources hold the last
known presence, and that presence is kept with the rest of the state."""

import importlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from core.model import HcConfig, Inputs, Presence, Reading
from core.supervisor import Supervisor
import core.states as st

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
sys.path.insert(0, str(ROOT.parent))

LOCAL = timezone(timedelta(hours=1))
T0 = datetime(2026, 12, 22, 8, 11, tzinfo=LOCAL)  # daytime: the schedule would say home
CFG = HcConfig(control="pid", target_home=22.5, target_vacation=17.5, night_start="22:00", night_end="05:30",
               season_enabled=False, learning_enabled=False)


# --- the rule ---------------------------------------------------------------------------------------------------------
def test_unreadable_sources_hold_the_last_presence():
    for gone in (None, "unknown", "unavailable", ""):
        assert st.presence([("sensor.haztartas", gone)], held=Presence.VACATION)[0] == Presence.VACATION
        assert st.presence([("sensor.haztartas", gone)], held=Presence.AWAY)[0] == Presence.AWAY


def test_without_a_last_presence_or_a_source_it_is_home_as_before():
    assert st.presence([("sensor.haztartas", None)])[0] == Presence.HOME  # a fresh install: nothing to hold
    assert st.presence([], held=Presence.VACATION)[0] == Presence.HOME  # no source set: presence is not used
    assert st.presence([("person.a", "unavailable")])[0] == Presence.HOME


def test_a_readable_source_always_wins_over_the_held_one():
    assert st.presence([("sensor.haztartas", "Otthon")], held=Presence.VACATION)[0] == Presence.HOME
    assert st.presence([("sensor.haztartas", "Szabadság")], held=Presence.HOME)[0] == Presence.VACATION
    # one source readable, the other not created yet: the readable one decides
    assert st.presence([("person.a", None), ("person.b", "not_home")], held=Presence.HOME)[0] == Presence.AWAY


# --- the coordinator: a source not created yet ------------------------------------------------------------------------
def _coord(states, held):
    co = importlib.import_module("hc_thermostat.coordinator")
    c = SimpleNamespace(conf={"presence_entities": ["sensor.haztartas"]},
                        hass=SimpleNamespace(states=SimpleNamespace(get=states.get)),
                        config_entry=SimpleNamespace(title="Kazán"),
                        supervisor=SimpleNamespace(last_presence=held))
    return co.HcCoordinator._presence(c)


def test_the_coordinator_holds_while_the_template_sensor_is_missing():
    assert _coord({}, Presence.VACATION) == Presence.VACATION
    assert _coord({"sensor.haztartas": SimpleNamespace(state="Szabadság")}, Presence.VACATION) == Presence.VACATION
    assert _coord({"sensor.haztartas": SimpleNamespace(state="Otthon")}, Presence.VACATION) == Presence.HOME
    assert _coord({}, None) == Presence.HOME


# --- kept over a restart ----------------------------------------------------------------------------------------------
def _step(sup, presence, minutes=0):
    return sup.step(Inputs(now=T0 + timedelta(minutes=minutes), indoor=Reading(17.5), outdoor=Reading(2.0),
                           presence=presence))


def test_the_last_presence_is_kept_with_the_state():
    sup = Supervisor(CFG)
    _step(sup, Presence.VACATION)
    data = sup.state()
    assert data["presence"] == "vacation"
    again = Supervisor(CFG)
    again.restore(data)
    assert again.last_presence == Presence.VACATION
    # what the coordinator gives the first step after the restart when the source is not there yet
    first = st.presence([("sensor.haztartas", None)], held=again.last_presence)[0]
    d = _step(again, first, minutes=2)
    assert d.target == 17.5 and d.reason != "boost"


def test_a_damaged_or_old_state_restores_nothing():
    for bad in ({}, {"presence": None}, {"presence": "elsewhere"}, {"presence": 3}):
        sup = Supervisor(CFG)
        sup.restore(bad)
        assert sup.last_presence is None
