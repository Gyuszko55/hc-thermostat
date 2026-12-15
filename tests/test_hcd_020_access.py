"""hcd 0.2.0: logging in (roles), the gates on every route, the one-click export, the Modbus probe over the web."""

import asyncio
from datetime import date, datetime, timedelta, timezone
import io
import json
import re
import zipfile
from zoneinfo import ZoneInfo

import pytest
from aiohttp.test_utils import TestClient, TestServer

from hcd import auth as auth_
from hcd import config as cfg_
from hcd import export as export_
from hcd import web as web_
from hcd.auth import Auth, hash_password, verify_password
from hcd.compare import Comparison
from hcd.web import make_app

TZ = ZoneInfo("Europe/Budapest")
HC = {"name": "B", "system": "radiator_single", "heat_source": "onoff_boiler", "control": "tpi"}
PW = {"szerelo1": "szerelo-jelszo-1", "lako": "lako-jelszo-12", "szerviz": "szerviz-jelszo"}
HASHES = {n: hash_password(p) for n, p in PW.items()}
STATUS = {"name": "Kazán", "version": "0.2.0", "core": "x", "mode": "shadow",
          "decision": {"reason": "regulating", "output": True, "target": 22.5, "indoor": 21.3, "outdoor": 4.0,
                       "text_hu": "Fűt: 1,2 °C hiányzik"}, "recent": [], "days": []}


def users(until_szerviz="2099-01-01"):
    return cfg_.parse({"hc": HC, "users": [
        {"name": "szerelo1", "role": "installer", "password_hash": HASHES["szerelo1"], "until": date(2099, 1, 31)},
        {"name": "lako", "role": "resident", "password_hash": HASHES["lako"]},
        {"name": "szerviz", "role": "service", "password_hash": HASHES["szerviz"], "until": until_szerviz},
    ]}).users


def export_stub(start, end, fmt, me):
    return b"data", "application/zip", f"x_{me.name}.{'zip' if fmt == 'csv' else fmt}"


def run(app, fn):
    async def go():
        async with TestClient(TestServer(app)) as client:
            return await fn(client)
    return asyncio.run(go())


async def login(client, name, password=None):
    return await client.post("/login", data={"name": name, "password": password or PW[name]},
                             allow_redirects=False)


# --- passwords ----------------------------------------------------------------------------------------------------
def test_password_hash_and_verify():
    h = hash_password("titok-jelszo")
    assert h.startswith("scrypt$16384$8$1$") and "titok" not in h
    assert verify_password("titok-jelszo", h) and not verify_password("titok-jelszO", h)
    assert hash_password("titok-jelszo") != h  # a random salt
    for bad in ("", "scrypt$x", "pbkdf2$1$2$3$4$5", "scrypt$16384$8$1$!!$!!"):
        assert not verify_password("titok-jelszo", bad)


def test_hash_password_cli_reads_stdin_and_prints_only_the_hash():
    from hcd.__main__ import hash_password_cli
    out = io.StringIO()
    assert hash_password_cli(io.StringIO("hosszu-jelszo\n"), out) == 0
    printed = out.getvalue().strip()
    assert verify_password("hosszu-jelszo", printed) and "hosszu" not in printed
    assert hash_password_cli(io.StringIO("rovid\n"), io.StringIO()) == 1


@pytest.mark.parametrize("user, words", [
    ({"name": "a", "role": "boss", "password_hash": "scrypt$x"}, "role"),
    ({"name": "a", "role": "owner", "password": "plain"}, "unknown"),
    ({"name": "a", "role": "owner", "password_hash": "plain"}, "hash-password"),
    ({"role": "owner", "password_hash": "scrypt$x"}, "name"),
    ({"name": "a", "role": "owner", "password_hash": "scrypt$x", "until": "soon"}, "until"),
])
def test_users_are_checked(user, words):
    with pytest.raises(cfg_.ConfigError, match=words):
        cfg_.parse({"hc": HC, "users": [user]})


# --- logging in ---------------------------------------------------------------------------------------------------
def test_login_session_cookie_and_logout():
    app = make_app(lambda: STATUS, auth=Auth(users()), export=export_stub)

    async def fn(client):
        out = {}
        r = await client.get("/", allow_redirects=False)
        out["page"] = (r.status, r.headers.get("Location"))
        out["status"] = (await client.get("/api/status")).status
        out["me"] = (await client.get("/api/me")).status
        out["form"] = (await client.get("/login")).status
        r = await login(client, "szerelo1", "rossz")
        out["bad"] = (r.status, "Hibás név vagy jelszó" in await r.text())
        r = await login(client, "szerelo1")
        out["ok"] = (r.status, r.headers.get("Location"), r.headers.get("Set-Cookie"))
        out["me2"] = await (await client.get("/api/me")).json()
        r = await client.get("/")
        out["page2"] = (r.status, await r.text())
        out["status2"] = (await client.get("/api/status")).status
        out["export"] = (await client.get("/api/export")).status
        r = await client.get("/logout", allow_redirects=False)
        out["logout"] = (r.status, r.headers.get("Location"))
        out["me3"] = (await client.get("/api/me")).status
        return out

    out = run(app, fn)
    assert out["page"] == (302, "login") and out["status"] == 401 and out["me"] == 401 and out["form"] == 200
    assert out["bad"] == (401, True)
    status, location, cookie = out["ok"]
    assert status == 302 and location == "./"
    assert cookie.startswith(f"{auth_.COOKIE}=") and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert "Secure" not in cookie  # plain http here; https gets Secure
    assert len(re.match(rf"{auth_.COOKIE}=([^;]+)", cookie).group(1)) >= 43  # 32 random bytes
    assert out["me2"]["name"] == "szerelo1" and out["me2"]["role"] == "installer"
    assert set(out["me2"]["can"]) == {"view", "export", "settings", "write_test", "target"}
    page = out["page2"][1]
    assert "Bejelentkezve: <b>szerelo1</b> (Szerelő)" in page and "Kilépés" in page and "api/export" in page
    assert out["status2"] == 200 and out["export"] == 200
    assert out["logout"] == (302, "login") and out["me3"] == 401


def test_passwords_never_reach_the_log(caplog):
    app = make_app(lambda: STATUS, auth=Auth(users()))

    async def fn(client):
        await login(client, "szerelo1", "rossz-jelszo-xyz")
        await login(client, "szerelo1")
    with caplog.at_level("DEBUG"):
        run(app, fn)
    assert "rossz-jelszo-xyz" not in caplog.text and PW["szerelo1"] not in caplog.text
    assert "failed login" in caplog.text and "login: szerelo1" in caplog.text


def test_five_failures_lock_a_name_and_an_address_for_five_minutes():
    t = [1000.0]
    a = Auth(users(), clock=lambda: t[0])
    for _ in range(5):
        assert a.login("szerelo1", "rossz", "192.0.2.5") == (None, "bad")
    assert a.login("szerelo1", PW["szerelo1"], "192.0.2.99") == (None, "locked")  # the name, from elsewhere
    assert a.login("lako", PW["lako"], "192.0.2.5") == (None, "locked")  # the address, another name
    assert a.login("lako", PW["lako"], "192.0.2.6")[1] == "ok"
    t[0] += 301
    assert a.login("szerelo1", PW["szerelo1"], "192.0.2.5")[1] == "ok"
    # an unknown name counts too
    for _ in range(5):
        a.login(f"nobody{_}", "x", "192.0.2.7")
    assert a.login("szerviz", PW["szerviz"], "192.0.2.7") == (None, "locked")


def test_the_lock_answers_429_over_http():
    app = make_app(lambda: STATUS, auth=Auth(users()))

    async def fn(client):
        for _ in range(5):
            await login(client, "szerelo1", "rossz")
        r = await login(client, "szerelo1")
        return r.status, await r.text()
    status, text = run(app, fn)
    assert status == 429 and "5 perc" in text


def test_a_session_ends_after_12_hours():
    t = [0.0]
    a = Auth(users(), clock=lambda: t[0])
    token, _ = a.login("szerelo1", PW["szerelo1"], "192.0.2.5")
    cookies = {auth_.COOKIE: token}
    assert a.identify("192.0.2.5", {}, cookies).name == "szerelo1"
    t[0] += 12 * 3600 - 1
    assert a.identify("192.0.2.5", {}, cookies) is not None
    t[0] += 2
    assert a.identify("192.0.2.5", {}, cookies) is None and token not in a.sessions
    assert a.identify("192.0.2.5", {}, {auth_.COOKIE: "forged"}) is None


def test_an_ended_assignment_cannot_log_in_and_is_logged_out():
    wall = [datetime(2026, 12, 15, tzinfo=timezone.utc)]
    a = Auth(users(until_szerviz="2026-12-20"), wall=lambda: wall[0])
    token, why = a.login("szerviz", PW["szerviz"], "192.0.2.5")
    assert why == "ok" and a.identify("x", {}, {auth_.COOKIE: token}).role == "service"
    wall[0] = datetime(2026, 12, 21, tzinfo=timezone.utc)
    assert a.identify("x", {}, {auth_.COOKIE: token}) is None
    assert a.login("szerviz", PW["szerviz"], "192.0.2.5") == (None, "ended")
    old = Auth(users(until_szerviz="2020-01-01"))
    assert old.login("szerviz", PW["szerviz"], "192.0.2.5") == (None, "ended")


# --- the gates ----------------------------------------------------------------------------------------------------
def test_a_resident_sees_only_the_small_page():
    app = make_app(lambda: STATUS, lambda d: [], auth=Auth(users()), export=export_stub)

    async def fn(client):
        await login(client, "lako")
        r = await client.get("/")
        page = await r.text()
        codes = {p: (await client.get(p)).status for p in ("/api/status", "/api/disagreements", "/api/export",
                                                             "/api/modbus/read")}
        me = await (await client.get("/api/me")).json()
        return r.status, page, codes, me

    status, page, codes, me = run(app, fn)
    assert status == 200 and "21.3" in page and "22.5" in page and "Fűt: 1,2 °C hiányzik" in page
    assert "Utolsó lépések" not in page and "api/export" not in page and "(Lakó)" in page
    assert codes == {"/api/status": 403, "/api/disagreements": 403, "/api/export": 403, "/api/modbus/read": 403}
    assert me["role"] == "resident" and me["can"] == ["target"]


def test_service_views_and_exports_but_writes_nothing():
    app = make_app(lambda: STATUS, lambda d: [{"x": 1}], auth=Auth(users()), export=export_stub,
                   probe=FakeProbe())

    async def fn(client):
        await login(client, "szerviz")
        return {p: (await client.get(p)).status for p in ("/", "/api/status", "/api/disagreements", "/api/export",
                                                            "/api/modbus/read?conn=plc&address=1")} | {
            "write": (await client.post("/api/modbus/write", json={"conn": "plc"})).status}
    assert run(app, fn) == {"/": 200, "/api/status": 200, "/api/disagreements": 200, "/api/export": 200,
                            "/api/modbus/read?conn=plc&address=1": 200, "write": 403}


class FakeProbe:
    write_enabled = True

    def __init__(self):
        self.calls = []

    async def read(self, q):
        return {"value": 1, "q": q}

    async def write(self, q, user):
        self.calls.append((q, user))
        return {"ok": True, "user": user}


@pytest.fixture
def ingress_here(monkeypatch):
    """the test client comes from 127.0.0.1: let that be the ingress proxy"""
    monkeypatch.setattr(auth_, "INGRESS", "127.0.0.1")
    monkeypatch.setattr(web_, "INGRESS", "127.0.0.1")


def test_ingress_is_the_owner_and_names_the_user(ingress_here):
    probe = FakeProbe()
    app = make_app(lambda: STATUS, auth=Auth(users()), export=export_stub, probe=probe)

    async def fn(client):
        h = {"X-Remote-User-Name": "tulaj"}
        me = await (await client.get("/api/me", headers=h)).json()
        page = await (await client.get("/", headers=h)).text()
        w = await client.post("/api/modbus/write", json={"conn": "plc", "address": 1, "value": 1}, headers=h)
        nameless = await (await client.get("/api/me")).json()
        login_page = await client.get("/login", allow_redirects=False)
        return me, page, w.status, nameless, login_page.status
    me, page, w, nameless, login_status = run(app, fn)
    assert me["role"] == "owner" and me["name"] == "tulaj" and me["via"] == "ingress" and "manage" in me["can"]
    assert "Bejelentkezve: <b>tulaj</b> (Tulajdonos)" in page and "Kilépés" not in page
    assert w == 200 and probe.calls[0][1] == "tulaj"
    assert nameless["name"] == "ingress" and login_status == 302


def test_without_users_the_allowed_addresses_are_service_as_before():
    probe = FakeProbe()
    app = make_app(lambda: STATUS, lambda d: [], allow=["127.0.0.1"], export=export_stub, probe=probe)

    async def fn(client):
        me = await (await client.get("/api/me")).json()
        codes = {p: (await client.get(p)).status for p in ("/", "/api/status", "/api/export")}
        w = await client.post("/api/modbus/write", json={"conn": "plc"})
        login_page = await client.get("/login", allow_redirects=False)
        return me, codes, w.status, login_page.status
    me, codes, w, login_status = run(app, fn)
    assert me["role"] == "service" and me["via"] == "allow"
    assert codes == {"/": 200, "/api/status": 200, "/api/export": 200} and w == 403 and not probe.calls
    assert login_status == 302  # nothing to log in to


def test_the_allow_list_still_comes_before_the_login():
    app = make_app(lambda: STATUS, allow=["192.0.2.1"], auth=Auth(users()))

    async def fn(client):
        return (await login(client, "szerelo1")).status, (await client.get("/login")).status
    assert run(app, fn) == (403, 403)


def test_the_write_probe_wants_json(ingress_here):
    app = make_app(lambda: STATUS, auth=Auth(users()), probe=FakeProbe())

    async def fn(client):
        return (await client.post("/api/modbus/write", data={"conn": "plc"})).status
    assert run(app, fn) == 415


# --- the export ---------------------------------------------------------------------------------------------------
class D:
    def __init__(self, reason, output, demand=0.5, target=22.0, indoor=21.0):
        self.reason, self.output, self.demand, self.target, self.indoor = reason, output, demand, target, indoor


def comparison(tmp_path):
    c = Comparison(tmp_path / "compare.sqlite")
    t0 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    for i in range(4):
        c.record(t0 + timedelta(minutes=i), "2026-12-10", D("regulating", i < 2),
                 {"reason": "regulating", "relay": 1, "demand": 50.0, "target": 22.0, "indoor": 21.0})
    c.record(t0 + timedelta(days=1), "2026-12-11", D("boost", True),
             {"reason": "regulating", "relay": 0, "demand": 10.0, "target": 22.0, "indoor": 21.2})
    c.record(t0 - timedelta(days=30), "2026-11-10", D("off", False), {"reason": "off", "relay": 0})
    return c


def _sheet_names(xlsx: bytes) -> list[str]:
    wb = zipfile.ZipFile(io.BytesIO(xlsx)).read("xl/workbook.xml").decode()
    return re.findall(r'<sheet name="([^"]+)"', wb)


def test_period_defaults_and_limits():
    today = date(2026, 12, 15)
    assert export_.period(None, None, today) == (date(2026, 12, 9), today)
    assert export_.period("2026-01-01", "2026-12-31", today) == (date(2026, 1, 1), date(2026, 12, 31))
    for bad in (("2026-12-10", "2026-12-01"), ("2025-01-01", "2026-12-31"), ("x", None)):
        with pytest.raises(ValueError):
            export_.period(*bad, today)


def test_export_builds_the_sheets(tmp_path):
    c = comparison(tmp_path)
    kw = dict(name="Kazán", version="0.2.0", core="0.114.0", mode="shadow", user="szerelo1 (Szerelő)", comparison=c,
              step_s=60.0)
    data, mime, name = export_.build("xlsx", date(2026, 12, 10), date(2026, 12, 11), "hcd_Kazán", TZ, **kw)
    assert mime.endswith("spreadsheetml.sheet") and name == "hcd_Kazán_20261210-20261211.xlsx"
    assert _sheet_names(data) == ["Összefoglaló", "Lépések", "Napi összevetés"]
    sheets = export_.sheets(first=date(2026, 12, 10), last=date(2026, 12, 11), tz=TZ, **kw)
    info = dict((r[0], r[1]) for r in sheets[0].rows)
    assert info["Név"] == "Kazán" and info["Felhasználó"] == "szerelo1 (Szerelő)" and "árnyék" in info["Mód"]
    steps = sheets[1].rows
    assert len(steps) == 5  # not the November step
    assert steps[0][0] == datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc) and steps[0][12] is True
    assert steps[2][4] is False and steps[2][12] is False  # hcd off, HA on
    daily = sheets[2].rows
    assert [r[0] for r in daily] == ["2026-12-10", "2026-12-11"]
    assert daily[0][1:4] == [4, 2.0, 4.0] and daily[0][6] == 50.0
    # with Modbus values
    mbs = export_.sheets(first=date(2026, 12, 10), last=date(2026, 12, 11), tz=TZ, **kw, modbus_values=[
        {"entity_id": "sensor.t", "conn": "plc", "unit": 1, "table": "holding", "address": 100, "type": "int16",
         "state": "21.5", "unit_of_measurement": "°C", "at": "2026-12-15T10:00:00+00:00"},
        {"entity_id": "binary_sensor.p", "conn": "plc", "unit": 1, "table": "coil", "address": 3, "type": None,
         "state": "on", "unit_of_measurement": None, "at": None}],
        modbus_status={"plc": {"type": "tcp", "where": "192.0.2.20:502", "connected": True, "errors": 2,
                               "last_ok": "2026-12-15T10:00:00+00:00", "last_error": "x"}})
    assert mbs[-1].title == "Modbus" and mbs[-1].rows[0][6] == 21.5 and mbs[-1].rows[1][6] == "on"
    assert mbs[-1].rows[-1][:4] == ["plc", "tcp", "192.0.2.20:502", "igen"]


def test_export_endpoint_both_formats_and_the_gate(tmp_path):
    c = comparison(tmp_path)
    today = date(2026, 12, 15)

    def export(start, end, fmt, me):
        first, last = export_.period(start, end, today)
        return export_.build(fmt, first, last, "hcd_Kazán", TZ, name="Kazán", version="0.2.0", core="x",
                             mode="shadow", user=f"{me.name} ({me.role_name()})", comparison=c, step_s=60.0)
    app = make_app(lambda: STATUS, auth=Auth(users()), export=export)

    async def fn(client):
        await login(client, "szerelo1")
        x = await client.get("/api/export?start=2026-12-10&end=2026-12-11&format=xlsx")
        xb = await x.read()
        z = await client.get("/api/export?start=2026-12-10&end=2026-12-11&format=csv")
        zb = await z.read()
        d = await client.get("/api/export")
        bad = [(await client.get(q)).status for q in ("/api/export?format=pdf", "/api/export?start=2025-01-01",
                                                       "/api/export?start=2026-12-12&end=2026-12-01")]
        await client.get("/logout")
        await login(client, "lako")
        refused = (await client.get("/api/export")).status
        return x, xb, z, zb, d.headers["Content-Disposition"], bad, refused

    x, xb, z, zb, default_cd, bad, refused = run(app, fn)
    assert x.status == 200 and x.headers["Content-Type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    cd = x.headers["Content-Disposition"]
    assert cd.startswith('attachment; filename="hcd_Kaz_n_20261210-20261211.xlsx"')
    assert "filename*=UTF-8''hcd_Kaz%C3%A1n_20261210-20261211.xlsx" in cd
    assert _sheet_names(xb) == ["Összefoglaló", "Lépések", "Napi összevetés"]
    files = zipfile.ZipFile(io.BytesIO(zb)).namelist()
    assert z.status == 200 and len(files) == 3 and all(f.endswith(".csv") for f in files)
    lepesek = next(zipfile.ZipFile(io.BytesIO(zb)).read(f).decode("utf-8-sig") for f in files if "L" in f[:2])
    assert lepesek.startswith("Idő;Nap;hcd döntés") and "2026-12-10 13:00:00" in lepesek  # local time
    assert "20261209-20261215" in default_cd  # the last 7 days
    assert bad == [400, 400, 400] and refused == 403


# --- the probe over the web, against a real server ----------------------------------------------------------------
def test_probe_read_and_write_with_permissions(ingress_here):
    pytest.importorskip("pymodbus")
    from hcd import modbus as mb
    from tests.test_hcd_020_modbus import FC_COIL, FC_HOLDING, Server, config

    async def go():
        srv = await Server().start()
        try:
            await srv.set(FC_HOLDING, 100, [0x41AC, 0x0000])
            c = config(srv.port)
            hub = mb.ModbusHub(c.modbus)
            off, on = mb.Probe(hub, False), mb.Probe(hub, True)
            out = {}
            async with TestClient(TestServer(make_app(lambda: STATUS, auth=Auth(users()), probe=off))) as client:
                r = await client.get("/api/modbus/read?conn=plc&unit=1&table=holding&address=100&type=float32")
                out["read"] = await r.json()
                r = await client.get("/api/modbus/read?conn=plc&table=coil&address=5&count=3")
                out["bits"] = await r.json()
                out["bad"] = [(await client.get(q)).status for q in (
                    "/api/modbus/read?conn=nope&address=1", "/api/modbus/read?conn=plc",
                    "/api/modbus/read?conn=plc&address=1&type=int64", "/api/modbus/read?conn=plc&address=900&count=500")]
                r = await client.post("/api/modbus/write", json={"conn": "plc", "table": "coil", "address": 5,
                                                                  "value": True}, headers={"X-Remote-User-Name": "gy"})
                out["disabled"] = (r.status, (await r.json())["error"])
            async with TestClient(TestServer(make_app(lambda: STATUS, auth=Auth(users()), probe=on))) as client:
                r = await client.post("/api/modbus/write", json={"conn": "plc", "table": "coil", "address": 5,
                                                                  "value": True}, headers={"X-Remote-User-Name": "gy"})
                out["write"] = (r.status, await r.json())
                r = await client.post("/api/modbus/write", json={"conn": "plc", "table": "holding", "address": 9,
                                                                  "value": 1234})
                out["write2"] = r.status
                r = await client.post("/api/modbus/write", json={"conn": "plc", "table": "input", "address": 9,
                                                                  "value": 1})
                out["write_bad"] = r.status
            out["coil"] = await srv.get(FC_COIL, 5)
            out["reg"] = await srv.get(FC_HOLDING, 9)
            out["log"] = list(on.writes)
            hub.close()
            return out
        finally:
            await srv.stop()

    out = asyncio.run(go())
    assert out["read"]["registers"] == [0x41AC, 0] and out["read"]["value"] == 21.5 and out["read"]["count"] == 2
    assert out["bits"]["bits"] == [False, False, False]
    assert out["bad"] == [400, 400, 400, 400]
    assert out["disabled"][0] == 403 and "modbus_probe_write" in out["disabled"][1]
    assert out["write"][0] == 200 and out["write"][1]["user"] == "gy"
    assert out["write2"] == 200 and out["write_bad"] == 400
    assert out["coil"] == [True] and out["reg"] == [1234]
    assert [(w["user"], w["table"], w["value"]) for w in out["log"]] == [("gy", "coil", True),
                                                                          ("ingress", "holding", 1234)]


def test_probe_write_is_logged_with_the_user(caplog, ingress_here):
    probe = FakeProbe()
    from hcd import modbus as mb

    class Hub:
        links = {"plc": object()}

        async def write(self, *a):
            return None
    p = mb.Probe(Hub(), True)
    with caplog.at_level("WARNING"):
        asyncio.run(p.write({"conn": "plc", "table": "coil", "address": 2, "value": "on"}, "szerelo1"))
    assert "Modbus probe write by szerelo1" in caplog.text
    assert json.dumps(list(p.writes))  # serialisable for /api/status
    assert probe.calls == []


def test_the_cookie_is_secure_over_https():
    from aiohttp import web
    from aiohttp.test_utils import make_mocked_request
    from multidict import MultiDict, MultiDictProxy
    app = make_app(lambda: STATUS, auth=Auth(users()))
    handler = next(r.handler for r in app.router.routes() if r.method == "POST" and r.resource.canonical == "/login")

    async def go():
        req = make_mocked_request("POST", "/login", app=app, sslcontext=True)
        req._post = MultiDictProxy(MultiDict(name="szerelo1", password=PW["szerelo1"]))
        assert req.secure
        try:
            await handler(req)
        except web.HTTPFound as resp:
            return resp.cookies[auth_.COOKIE].output(header="")  # serialised when sent
    cookie = asyncio.run(go())
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=Strict" in cookie
