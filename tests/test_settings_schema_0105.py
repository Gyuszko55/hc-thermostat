"""0.105.0 (M3): one settings schema – the integration and hcd build an instance's HcConfig the same way, and hcd
follows the integration's decision settings."""

from dataclasses import asdict

from core.defaults import default_curve, floor_system, source_defaults
from core.model import HcConfig
from core.settings_schema import DECISION_KEYS, REDACTED, build_config, decision_settings, differences, follow
from core.matrix import SOURCES, SYSTEMS


def _old(data: dict) -> HcConfig:
    """The coordinator's own build up to 0.104.0, kept here word for word."""
    system, source = data.get("system"), data.get("heat_source")
    curve = ({k: v for k, v in default_curve(system or "", source or "").items() if k != "heat_pump"}
             if data.get("role") == "zone" else {})
    contact = bool(data.get("demand_entity")) and data.get("control", "tpi") in ("tpi", "pid", "onoff")
    return HcConfig.from_mapping({**source_defaults(system, source), **curve, **data,
                                  "floor_system": floor_system(system), "demand_contact": contact})


def test_build_config_is_the_old_coordinator_build():
    n = 0
    for source in SOURCES:
        for system in SYSTEMS:
            for role in ("standalone", "zone"):
                for control in ("tpi", "pid", "onoff", "curve", "external", "ac", "storage", "trv"):
                    for demand in (None, "binary_sensor.call"):
                        data = {"heat_source": source, "system": system, "role": role, "control": control,
                                "target_home": 21.5, "cycle_s": 1200.0}
                        if demand:
                            data["demand_entity"] = demand
                        assert asdict(build_config(data)) == asdict(_old(data)), data
                        n += 1
    assert n > 2000


def test_hcd_reads_no_contact():
    cfg = build_config({"control": "tpi", "demand_entity": "binary_sensor.call"}, demand_contact=False)
    assert cfg.demand_contact is False


def test_decision_keys_are_the_model():
    assert "target_night" in DECISION_KEYS and "house_area_m2" in DECISION_KEYS
    assert "indoor_entity" not in DECISION_KEYS and "name" not in DECISION_KEYS


def test_follow_takes_only_decision_settings():
    mine = {"target_night": 21.0, "house_area_m2": 55.0, "indoor_entity": "sensor.mine", "cycle_s": 900}
    theirs = {"target_night": 21.5, "house_area_m2": 60.0, "indoor_entity": "sensor.theirs", "cycle_s": 900.0,
              "home_name": REDACTED, "name": "Boiler HC"}
    assert differences(mine, theirs) == ["house_area_m2", "target_night"]  # 900 == 900.0; entities and names ignored
    new, changed = follow(mine, theirs, keep=("house_area_m2",))
    assert changed == ["target_night"] and new["target_night"] == 21.5 and new["house_area_m2"] == 55.0
    assert new["indoor_entity"] == "sensor.mine"
    assert decision_settings({"target_home": REDACTED}) == {}
