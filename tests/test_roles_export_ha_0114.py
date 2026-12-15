"""0.114.0: roles and the one-click export in Home Assistant (roles_ha.py, export_ha.py), with a fake Home Assistant."""

import asyncio
from datetime import date, datetime, timedelta, timezone
import importlib
import io
from types import SimpleNamespace
import zipfile

import pytest
import sys
from pathlib import Path
from homeassistant.exceptions import Unauthorized

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

rh = importlib.import_module("hc_thermostat.roles_ha")
xh = importlib.import_module("hc_thermostat.export_ha")
info = importlib.import_module("hc_thermostat.info")
R = importlib.import_module("hc_thermostat.core.roles")
X = importlib.import_module("hc_thermostat.core.export")


class FakeStore:
    saved = None

    def __init__(self, hass, version, key):
        pass

    async def async_load(self):
        return FakeStore.saved

    async def async_save(self, data):
        FakeStore.saved = data


def _user(uid, admin=False, name=None, active=True):
    return SimpleNamespace(id=uid, name=name or uid, is_admin=admin, is_active=active, system_generated=False)


def _hass(users):
    async def get_users():
        return users
    return SimpleNamespace(data={}, auth=SimpleNamespace(async_get_users=get_users),
                           config=SimpleNamespace(language="hu"))


def _raw(f):
    while hasattr(f, "__wrapped__"):
        f = f.__wrapped__
    return f


def _call(f, hass, user, msg):
    out = {}
    conn = SimpleNamespace(user=user, send_result=lambda i, r: out.update(r=r),
                           send_error=lambda i, c, m: out.update(e=(c, m)))
    res = _raw(f)(hass, conn, {"id": 1, **msg})
    if asyncio.iscoroutine(res):
        asyncio.run(res)
    return out


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr(rh, "Store", FakeStore)
    FakeStore.saved = None
    admin, lako, szerviz = _user("A", True, "Anna"), _user("K", False, "Bela"), _user("S", False, "Szerviz Kft")
    hass = _hass([admin, lako, szerviz])
    asyncio.run(rh.async_load(hass))
    return hass, admin, lako, szerviz


def test_admin_is_owner_others_nothing_until_given(setup):
    hass, admin, lako, szerviz = setup
    assert rh.role_of_user(hass, admin) == R.OWNER
    assert rh.role_of_user(hass, lako) is None
    me = _call(rh.ws_roles_me, hass, lako, {})["r"]
    assert me["role"] is None and me["can"] == []


def test_require_gate(setup):
    hass, admin, lako, szerviz = setup
    called = []

    @rh.require(R.SETTINGS)
    def cmd(h, c, m):
        called.append(1)
    conn = SimpleNamespace(user=lako)
    with pytest.raises(Unauthorized):
        cmd(hass, conn, {})
    cmd(hass, SimpleNamespace(user=admin), {})
    assert called == [1]


def test_set_service_role_reads_but_does_not_change(setup):
    hass, admin, lako, szerviz = setup
    out = _call(rh.ws_roles_set, hass, admin, {"user_id": "S", "role": "service", "until": "2099-01-31", "note": "kazán"})
    assert out["r"] == {"ok": True}
    assert FakeStore.saved["grants"][0]["role"] == "service" and FakeStore.saved["log"][0]["by"] == "Anna"
    assert rh.allowed(hass, szerviz, R.VIEW) and rh.allowed(hass, szerviz, R.EXPORT)
    assert not rh.allowed(hass, szerviz, R.SETTINGS)
    got = _call(rh.ws_roles_get, hass, admin, {})["r"]
    s = next(u for u in got["users"] if u["id"] == "S")
    assert s["role_name"] == "Szerviz" and s["assigned_role"] == "service" and s["until"].startswith("2099-01-31")


def test_cannot_lock_out_the_last_owner(setup):
    hass, admin, lako, szerviz = setup
    out = _call(rh.ws_roles_set, hass, admin, {"user_id": "A", "role": "installer"})
    assert out["e"][0] == "invalid"
    # with another owner first, the administrator may step down
    assert "r" in _call(rh.ws_roles_set, hass, admin, {"user_id": "K", "role": "owner"})
    assert "r" in _call(rh.ws_roles_set, hass, admin, {"user_id": "A", "role": "installer"})
    assert rh.role_of_user(hass, admin) == R.INSTALLER and rh.role_of_user(hass, lako) == R.OWNER


def test_ended_role(setup):
    hass, admin, lako, szerviz = setup
    _call(rh.ws_roles_set, hass, admin, {"user_id": "S", "role": "service", "until": "2000-01-01"})
    assert rh.role_of_user(hass, szerviz) is None


def test_broken_store_keeps_admins_owners(monkeypatch):
    class Broken(FakeStore):
        async def async_load(self):
            return {"grants": [{"who": "x", "role": "emperor"}]}
    monkeypatch.setattr(rh, "Store", Broken)
    hass = _hass([])
    asyncio.run(rh.async_load(hass))
    assert rh.role_of_user(hass, _user("A", True)) == R.OWNER


def test_every_hc_command_is_gated_by_role():
    """no HC websocket command is admin-only by Home Assistant's flag any more: each asks the role."""
    from pathlib import Path
    root = Path(rh.__file__).parent
    for f in root.glob("*.py"):
        assert "@websocket_api.require_admin" not in f.read_text(encoding="utf-8"), f.name


# --- export ---------------------------------------------------------------------------------------------------------
def test_parse_days():
    today = date(2026, 12, 15)
    assert xh.parse_days(None, None, today) == (date(2026, 12, 9), today)
    assert xh.parse_days("2026-01-01", "2026-01-31", today) == (date(2026, 1, 1), date(2026, 1, 31))
    with pytest.raises(ValueError):
        xh.parse_days("2026-02-01", "2026-01-01", today)
    with pytest.raises(ValueError):
        xh.parse_days("2024-01-01", "2026-01-01", today)


def _st(state, **attrs):
    return SimpleNamespace(state=state, attributes=attrs)


def test_classify():
    states = {"sensor.t": _st("21.5", unit_of_measurement="°C"), "sensor.dec": _st("boost"),
              "switch.cirko": _st("on"), "climate.hc": _st("heat"), "sensor.gone": None}
    hass = SimpleNamespace(states=SimpleNamespace(get=states.get))
    k = xh.classify(hass, list(states))
    assert k["number"] == ["sensor.t", "sensor.gone"] and k["text"] == ["sensor.dec"]
    assert k["onoff"] == ["switch.cirko"] and k["climate"] == ["climate.hc"]


def test_build_sheets_and_render(monkeypatch):
    from homeassistant.util import dt as dt_util
    tz = timezone(timedelta(hours=1))
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", tz)
    start = dt_util.start_of_local_day(date(2026, 12, 1))
    states = {"sensor.nappali": _st("21.5", unit_of_measurement="°C", friendly_name="Nappali"),
              "switch.cirko": _st("on", friendly_name="Kazán"),
              "sensor.dontes": _st("boost", friendly_name="Döntés"),
              "climate.hc": _st("heat", friendly_name="Kazán HC", current_temperature=21.4, temperature=22)}
    hass = SimpleNamespace(states=SimpleNamespace(get=states.get), data={})

    async def job(f, *a):
        return f(*a)
    hass.async_add_executor_job = job
    entry = SimpleNamespace(entry_id="E", title="Kazán HC", data={}, options={})
    monkeypatch.setattr(xh, "_entries", lambda h, e, house: [e])
    monkeypatch.setattr(xh, "entity_ids", lambda h, es: list(states))

    def S(t, s, **a):
        return SimpleNamespace(state=s, attributes=a, last_updated=t, last_changed=t)

    async def fake_states(h, ids, s, e):
        return {"sensor.nappali": [S(start - timedelta(hours=1), "20.0"), S(start + timedelta(hours=5), "21.0")],
                "switch.cirko": [S(start, "off"), S(start + timedelta(hours=6), "on")],
                "sensor.dontes": [S(start + timedelta(hours=6), "boost"), S(start + timedelta(hours=8), "regulating")],
                "climate.hc": [S(start, "heat", current_temperature=20.1, temperature=21, hvac_action="idle")]}

    async def fake_stats(h, ids, s, e, period):
        if period == "hour":
            return {"sensor.nappali": [{"start": start.timestamp(), "mean": 20.25, "min": 20, "max": 21}]}
        return {"sensor.nappali": [{"start": start.timestamp(), "mean": 20.5, "min": 20.0, "max": 21.0}]}
    monkeypatch.setattr(xh, "_states", fake_states)
    monkeypatch.setattr(xh, "_statistics", fake_stats)
    monkeypatch.setattr(dt_util, "utcnow", lambda: start + timedelta(days=1, hours=1))
    sheets, stem = asyncio.run(xh.build(hass, entry, date(2026, 12, 1), date(2026, 12, 1), "hu", user_name="Anna"))
    titles = [s.title for s in sheets]
    assert titles == ["Összefoglaló", "Részletes", "Óránként", "Napi", "Események"]
    det = sheets[1]
    assert det.header[:3] == ["Idő", "Nappali (°C)", "Kazán"]
    assert "Kazán HC – mért" in det.header and len(det.rows) == 24 * 60 + 1  # every minute for a day
    row6 = det.rows[6 * 60]
    assert row6[1] == 21.0 and row6[2] == 1.0
    assert sheets[3].header == ["Nap", "Nappali (°C) átlag", "Nappali (°C) min", "Nappali (°C) max"]
    ev = sheets[4].rows
    assert [r[2] for r in ev] == ["heat", "boost", "regulating"]
    assert ("Készítette", "Anna") in [tuple(r) for r in sheets[0].rows]
    body, mime, ext = X.render(sheets, "xlsx", tz)
    z = zipfile.ZipFile(io.BytesIO(body))
    assert "xl/worksheets/sheet5.xml" in z.namelist()


def test_view_refuses_without_export_role(monkeypatch):
    hass = SimpleNamespace(data={})
    rh._data(hass)["loaded"] = True
    req = {"hass_user": _user("K", False)}
    request = SimpleNamespace(app={"hass": hass}, get=req.get, query={})
    res = asyncio.run(xh.HcExportView().get(request))
    assert res.status == 403
