"""0.104.0 (M2c): the heat emitter profiles (core/emitter_profiles.py) – the same answers as before."""

from core.emitter_profiles import PROFILES, floor_limit_from, floor_limit_of, profile, temper_offset_of
from core.matrix import SYSTEMS, floor_system
from core.model import HcConfig


def test_every_system_has_a_profile():
    assert sorted(PROFILES) == sorted(SYSTEMS)


def test_floor_systems_are_the_old_ones():
    for s in (*SYSTEMS, None, "nope"):
        assert profile(s).floor == (s in ("floor_single", "floor_zones")), s
        assert floor_system(s) == profile(s).floor


def test_kinds():
    assert profile("mixed_mixing").kinds == ("radiator", "floor")
    assert profile("fan_coil").kinds == ("fan_coil",) and profile("room_unit").room_unit
    assert profile(None).kinds == ("radiator",)


def test_floor_rules_of_a_config():
    c = HcConfig(floor_system=True, floor_covering="tiles", floor_probe="surface")
    assert floor_limit_of(c) == 29.0 and floor_limit_from(c) in ("covering", "water")
    assert temper_offset_of(HcConfig(floor_covering="wood")) == 3.0
    assert not hasattr(HcConfig(), "floor_limit")  # the model is plain settings now
