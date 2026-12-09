"""0.104.0 (M2b): the heat source drivers (core/drives.py) mean exactly what the control-name checks meant before."""

from core.drives import AC, CURVE, DRIVES, EXTERNAL, ONOFF, PWM, STORAGE, TRV, drive

OLD = ("tpi", "pid", "onoff", "curve", "external", "ac", "storage", "trv", "", "something_new")


def test_flags_match_the_old_checks():
    for c in OLD:
        d = drive(c)
        assert d.relay == (c in ("tpi", "pid", "onoff")), c
        assert d.pwm_cycle == (c in ("tpi", "pid")), c
        assert d.managed == (c in ("external", "ac")), c
        assert d.adopt_manual == (c == "external"), c
        assert d.exact_mode == (c == "ac"), c
        assert d.flow == (c == "curve"), c
        assert d.may_cool == (c in ("curve", "onoff")), c
        assert d.long_runs == (c in ("curve", "onoff")), c
        assert d.own_demand == (c not in ("external", "ac", "trv")), c
        assert d.switches == (c != "trv"), c
        # 0.105.0 (M3): the combinations the setup flows use
        assert (d.relay or d.flow) == (c in ("tpi", "pid", "onoff", "curve")), c
        assert (d.pwm_cycle or not d.switches) == (c in ("tpi", "pid", "trv")), c
        assert (d.pwm_cycle or d.flow) == (c in ("tpi", "pid", "curve")), c
        assert (d.finish == ONOFF) == (c == "onoff"), c


def test_finish_steps():
    assert {k: d.finish for k, d in DRIVES.items()} == {
        "tpi": PWM, "pid": PWM, "onoff": ONOFF, "curve": CURVE, "external": EXTERNAL, "ac": AC, "storage": STORAGE,
        "trv": TRV}
    assert drive(None).finish == PWM and drive("new").control == "new"


def test_no_control_names_left_in_the_supervisor():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat" / "core" / "supervisor.py").read_text()
    assert src.count("cfg.control") == 1  # only where the driver is looked up
