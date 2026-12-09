"""0.104.0 (M2b) – heat source drivers: what each way of driving a heat source can do, in one place.

Until 0.103 the supervisor and the Home Assistant side asked `cfg.control in ("tpi", "pid", …)` at some forty places;
each answer now comes from the driver of the control (`drive(cfg.control)`), so a new way of driving a source is one
entry here (and its decision step), not a search through the core. The flags only name what the old checks meant –
the behaviour is the same (the golden replay, tests/test_replay_golden.py, checks every step).

| control  | what HC drives                                              | finish   |
|----------|-------------------------------------------------------------|----------|
| tpi, pid | a relay through PWM, by a TPI / PID regulator                | pwm      |
| onoff    | a relay with long runs (heat pump): hysteresis + run gate    | onoff    |
| curve    | a flow temperature (modulating boiler, heat pump)            | curve    |
| external | a thermostat of its own: its mode and target                 | external |
| ac       | an air conditioner: mode and target by the room thermometer  | ac       |
| storage  | a storage heater's charge on controlled power                | storage  |
| trv      | nothing of its own – the rooms' TRV heads get their targets  | trv      |
"""

from __future__ import annotations

from dataclasses import dataclass

PWM, ONOFF, CURVE, EXTERNAL, AC, STORAGE, TRV = "pwm", "onoff", "curve", "external", "ac", "storage", "trv"


@dataclass(frozen=True)
class Drive:
    control: str
    finish: str = PWM  # which decision step ends the supervisor's step
    relay: bool = False  # HC switches a relay (PWM or run gate): flame, τ, frozen sensor, optimal start, floor latch
    pwm_cycle: bool = False  # a PWM cycle shaped by a regulator's demand: TPI learning, catch-up, response, exercise,
    #                          yielding to a cheaper source, valve exercise, the cycle shown
    managed: bool = False  # a thermostat of its own gets a mode and target (no demand, no relay of HC's)
    adopt_manual: bool = False  # a target / off set on the managed thermostat by someone else is taken over
    exact_mode: bool = False  # the managed unit's mode is written exactly (an AC: heat / cool / off)
    flow: bool = False  # a flow temperature is written (heating curve)
    may_cool: bool = False  # a reversible heat pump may cool through the floor
    long_runs: bool = False  # 0.105.0: a heat pump's run timing (hp_min_on_s / hp_min_off_s) applies
    own_demand: bool = True  # HC has a demand / output of its own (demand sensor, heating state, measurements)
    switches: bool = True  # HC drives an output at all (the TRV-only instance sets heads only)


DRIVES: dict[str, Drive] = {
    "tpi": Drive("tpi", PWM, relay=True, pwm_cycle=True),
    "pid": Drive("pid", PWM, relay=True, pwm_cycle=True),
    "onoff": Drive("onoff", ONOFF, relay=True, may_cool=True, long_runs=True),
    "curve": Drive("curve", CURVE, flow=True, may_cool=True, long_runs=True),
    "external": Drive("external", EXTERNAL, managed=True, adopt_manual=True, own_demand=False),
    "ac": Drive("ac", AC, managed=True, exact_mode=True, own_demand=False),
    "storage": Drive("storage", STORAGE),
    "trv": Drive("trv", TRV, own_demand=False, switches=False),
}


def drive(control: str | None) -> Drive:
    """The driver of a control; an unknown one drives nothing special (the PWM step, no flags) – as before 0.104."""
    return DRIVES.get(control or "", Drive(str(control or ""), PWM))
