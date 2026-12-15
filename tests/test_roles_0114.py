"""0.114.0: roles (owner / installer / service / resident) – the shared core."""

from datetime import datetime, timedelta, timezone

import pytest

from custom_components.hc_thermostat.core import roles as R


def test_capabilities():
    assert R.can(R.OWNER, R.MANAGE)
    assert R.can(R.INSTALLER, R.SETTINGS) and not R.can(R.INSTALLER, R.MANAGE)
    assert R.can(R.SERVICE, R.VIEW) and R.can(R.SERVICE, R.EXPORT) and not R.can(R.SERVICE, R.SETTINGS)
    assert not R.can(R.SERVICE, R.WRITE_TEST)
    assert R.can(R.RESIDENT, R.TARGET) and not R.can(R.RESIDENT, R.VIEW)
    assert not R.can(None, R.VIEW)


def test_admin_without_assignment_is_owner_and_assignment_decides():
    t = R.grants([{"who": "u1", "role": "installer"}, {"who": "u2", "role": "service", "until": "2000-01-01"}])
    assert R.role_of("u0", t, admin=True) == R.OWNER
    assert R.role_of("u0", t) is None
    assert R.role_of("u1", t, admin=True) == R.INSTALLER
    assert R.role_of("u2", t) is None  # ended


def test_until_date_lasts_the_day():
    g = R.grant({"who": "a", "role": "service", "until": "2026-12-20"})
    assert g.active(datetime(2026, 12, 20, 22, tzinfo=timezone.utc))
    assert not g.active(datetime(2026, 12, 21, 1, tzinfo=timezone.utc))


def test_bad_input():
    with pytest.raises(ValueError):
        R.grant({"who": "a", "role": "boss"})
    with pytest.raises(ValueError):
        R.grant({"role": "owner"})
    with pytest.raises(ValueError):
        R.grant({"who": "a", "role": "owner", "until": "tomorrow"})


def test_never_lock_out():
    later = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    R.check_change([], R.grants([{"who": "a", "role": "owner"}]), by="a")
    R.check_change([], R.grants([{"who": "b", "role": "service"}]), by="a", admin_ids=["a"])  # a: admin, unassigned
    with pytest.raises(ValueError):
        R.check_change([], R.grants([{"who": "a", "role": "installer"}]), by="a", admin_ids=["a"])
    R.check_change([], R.grants([{"who": "a", "role": "owner", "until": later}]), by="a")
    with pytest.raises(ValueError):
        R.check_change([], R.grants([{"who": "a", "role": "owner", "until": "2000-01-01"}]), by="a", admin_ids=["a"])


def test_summary_names():
    s = R.summary(R.grants([{"who": "a", "role": "service", "name": "Kovács"}]))
    assert s[0]["role_name"] == "Szerviz" and s[0]["active"]
