"""0.95.0: the home setup – areas (heated / unheated / out), the heating-related devices of each area with a suggested
role and the reason when one is not ticked, the rooms' heating types, floor area and ceiling height."""

import asyncio
import importlib
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))
BASE = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
hp = importlib.import_module("hc_thermostat.core.home_plan")
wc = importlib.import_module("hc_thermostat.wizard_check")


def _s(eid, **kw):
    return hp.suggest({"id": eid, "name": kw.pop("name", eid), **kw})


# --- role suggestions: the cases of a real home ---------------------------------------------------------------------
def test_room_thermometer_ticked():
    assert _s("sensor.nappali_th", device_class="temperature", state_c=22.4) == {"role": "temperature", "on": True, "why": ""}


def test_fridge_and_freezer_by_reading_and_name():
    assert _s("sensor.konyha_5844", device_class="temperature", state_c=6.4)["why"] == "cold"
    assert _s("sensor.e1ee", device_class="temperature", state_c=-16.3)["why"] == "cold"
    assert _s("sensor.huto_homerseklet", device_class="temperature", state_c=None)["why"] == "fridge"
    assert _s("sensor.fagyaszto", device_class="temperature", state_c=None)["why"] == "freezer"
    assert not _s("sensor.e1ee", device_class="temperature", state_c=-16.3)["on"]


def test_pipe_derived_and_cold_plants():
    assert _s("sensor.kazan_visszatero", device_class="temperature", state_c=28.4)["why"] == "pipe"
    assert _s("sensor.futes_eloremeno", device_class="temperature", state_c=33.6)["why"] == "pipe"
    assert _s("sensor.dt", device_class="temperature", state_c=5.2, platform="template")["why"] == "derived"
    assert _s("sensor.tv_power", device_class="power", platform="powercalc")["why"] == "derived"
    assert _s("sensor.relay_device_power", device_class="power") is None
    # a plant pot outside the window at -2 °C is a plant sensor, not a freezer
    assert _s("sensor.rozsa", device_class="temperature", state_c=-1.9, device_classes={"moisture"})["why"] == "plant"


def test_humidity_follows_its_thermometer():
    items = [{"dev": "d", "role": "temperature", "on": False, "why": "cold"}, {"dev": "d", "role": "humidity", "on": True, "why": ""},
             {"dev": "e", "role": "humidity", "on": True, "why": ""}]
    hp.follow_device(items)
    assert items[1] == {"dev": "d", "role": "humidity", "on": False, "why": "cold"} and items[2]["on"]


def test_thermometer_on_a_radiator():
    warm = _s("sensor.nappali_snzb", device_class="temperature", state_c=33.6)
    assert warm == {"role": "radiator_temp", "on": True, "why": "radiator_warm"}
    assert _s("sensor.radiator_felulet", device_class="temperature", state_c=25)["why"] == "radiator_named"


def test_plant_sensor_by_its_device_or_name():
    assert _s("sensor.terasz_t", device_class="temperature", state_c=12, device_classes={"moisture"})["why"] == "plant"
    assert _s("sensor.flora_hum", device_class="humidity", device_text="Mi Flora")["why"] == "plant"


def test_head_and_floor_thermometers():
    assert _s("sensor.trv_local_temperature", device_class="temperature", state_c=21)["why"] == "head"
    assert _s("sensor.x", device_class="temperature", state_c=21, on_trv=True)["why"] == "head"
    assert _s("sensor.furdo_padlo", device_class="temperature", state_c=26)["role"] == "floor_temp"


def test_climates():
    assert _s("climate.kitchen_trv", trv=True) == {"role": "trv", "on": True, "why": ""}
    assert _s("climate.gree", trv=False) == {"role": "trv", "on": False, "why": "thermostat"}
    assert _s("climate.fej", trv=True, taken_by="Másik otthon") == {"role": "trv", "on": False, "why": "taken"}
    assert _s("climate.hc_boiler", hc=True) is None


def test_power_switch_window_presence():
    assert _s("sensor.mosogep_power", device_class="power") == {"role": "power", "on": False, "why": "not_heating"}
    assert _s("sensor.olajradiator_power", device_class="power")["on"]
    assert _s("switch.kazan_rele", name="Kazán relé")["on"]
    assert not _s("switch.kavefozo")["on"]
    assert not _s("switch.careli_preheat")["on"]  # an air fryer's preheat is no heating
    assert _s("switch.gree_friss_levego", on_climate=True) is None
    assert _s("switch.al_terasz", platform="adaptive_lighting") is None
    assert _s("switch.trv_child_lock", on_trv=True) is None
    assert _s("switch.x_child_lock", category="config") is None
    assert _s("binary_sensor.ablak", device_class="window")["role"] == "window"
    assert _s("binary_sensor.mozgas", device_class="motion")["role"] == "presence"
    assert _s("light.nappali") is None
    assert _s("sensor.elem", device_class="battery") is None


def test_outdoor_thermometer_not_a_room():
    assert _s("sensor.ws90", device_class="temperature", state_c=-3.6, outdoor=True)["why"] == "outdoor"


def test_area_suggestion():
    assert hp.suggest_area("unheated", False, None, True) == "unheated"
    assert hp.suggest_area(None, True, None, True) == "out"
    assert hp.suggest_area(None, False, "Másik otthon", True) == "out"
    assert hp.suggest_area(None, False, None, True) == "heated"
    assert hp.suggest_area(None, False, None, False) == "out"


# --- the stored plan --------------------------------------------------------------------------------------------------
PLAN = {"name": "Ház", "areas": {"nappali": "heated", "kamra": "unheated", "udvar": "out", "x": "bogus"},
        "outdoor_area": "udvar", "devices": {"sensor.a": "temperature", "climate.b": "trv", "light.c": "lamp"},
        "rooms": {"nappali": {"types": ["radiator", "uncontrolled", "nope"], "area_m2": 20.7, "height_m": 2.6},
                  "kamra": {"types": ["radiator", "uncontrolled"], "area_m2": 4.9},
                  "udvar": {"types": ["radiator"], "area_m2": 40}}}


def test_parse_plan_cleans():
    p = hp.parse_plan(PLAN)
    assert p["areas"] == {"nappali": "heated", "kamra": "unheated", "udvar": "out"}
    assert p["devices"] == {"sensor.a": "temperature", "climate.b": "trv"}
    assert p["rooms"]["nappali"] == {"types": ["radiator", "uncontrolled"], "area_m2": 20.7, "height_m": 2.6}
    assert p["rooms"]["kamra"]["types"] == ["uncontrolled"]  # an unheated room: only a stove HC does not switch
    assert "udvar" not in p["rooms"]
    assert p["outdoor_area"] == "udvar"
    assert hp.floor_area(p) == 25.6
    assert hp.problems(p) == []
    assert hp.problems(hp.parse_plan({"areas": {"a": "unheated"}})) == ["no_heated", "no_name"]


def test_parse_plan_limits():
    p = hp.parse_plan({"areas": {"a": "heated"}, "rooms": {"a": {"area_m2": 99999, "height_m": 0.1}}})
    assert p["rooms"]["a"]["area_m2"] == hp.AREA_LIMITS[1] and p["rooms"]["a"]["height_m"] == hp.HEIGHT_LIMITS[0]
    assert hp.parse_plan("junk") == {"name": "", "host": None, "areas": {}, "outdoor_area": None, "devices": {}, "rooms": {}}


def test_check_home():
    ok = wc.check_home({**PLAN, "areas": {"nappali": "heated", "kamra": "unheated"},
                        "devices": {"sensor.a": "temperature"},
                        "rooms": {"nappali": {"types": ["radiator", "uncontrolled"], "area_m2": 20.7, "height_m": 2.6}}})
    assert ok["rooms"]["nappali"]["area_m2"] == 20.7
    for bad in ({"areas": {"a": "warm"}}, {"devices": {"sensor.a": "lamp"}}, {"devices": {"BAD": "trv"}},
                {"rooms": {"a": {"types": ["fire"]}}}, {"rooms": {"a": {"area_m2": "nan"}}},
                {"rooms": {"a": {"height_m": 50}}}, {"name": "x" * 200}, {"host": "a b"}):
        with pytest.raises(wc.Invalid):
            wc.check_home({"name": "Ház", **bad})
    with pytest.raises(wc.Invalid):
        wc.check_home([])


# --- websocket commands ----------------------------------------------------------------------------------------------
ha = importlib.import_module("hc_thermostat.home_ha")


def _raw(f):
    while hasattr(f, "__wrapped__"):
        f = f.__wrapped__
    return f


class FakeStore:
    saved = None

    def __init__(self, hass, version, key):
        self.key = key

    async def async_load(self):
        return FakeStore.saved

    async def async_save(self, data):
        FakeStore.saved = data


def _hass(entries=()):
    by_id = {e.entry_id: e for e in entries}
    return SimpleNamespace(data={}, config_entries=SimpleNamespace(async_get_entry=by_id.get,
                                                                   async_entries=lambda d=None: list(entries)))


def _call(f, hass, msg):
    out = {}
    conn = SimpleNamespace(send_result=lambda i, r: out.update(r=r), send_error=lambda i, c, m: out.update(e=(c, m)))
    asyncio.run(_raw(f)(hass, conn, {"id": 1, **msg}))
    return out


def test_save_list_move_delete(monkeypatch):
    monkeypatch.setattr(ha, "Store", FakeStore)
    FakeStore.saved = None
    host = SimpleNamespace(entry_id="E1", title="Boiler HC", data={}, options={})
    hass = _hass([host])
    plan = {"name": "Ház", "areas": {"nappali": "heated", "kamra": "unheated"},
            "rooms": {"nappali": {"types": ["radiator"], "area_m2": 20.7, "height_m": 2.6}, "kamra": {"types": [], "area_m2": 4.9}}}
    r = _call(ha.ws_home_save, hass, {"plan": plan})["r"]
    assert r["id"].startswith("home_") and r["floor_area_m2"] == 25.6
    first = r["id"]
    listed = _call(ha.ws_home_list, hass, {})["r"]
    assert listed == [{"id": first, "name": "Ház", "host": None, "heated": 1, "unheated": 1, "floor_area_m2": 25.6}]
    # the plan moves to its first instance: keyed by the host from then on
    r = _call(ha.ws_home_save, hass, {"home_id": first, "plan": {**plan, "host": "E1"}})["r"]
    assert r["id"] == "E1" and list(FakeStore.saved["homes"]) == ["E1"]
    assert _call(ha.ws_home_save, hass, {"plan": {**plan, "host": "NOPE"}})["e"] == ("invalid", "host")
    assert _call(ha.ws_home_save, hass, {"plan": {"name": "Ház", "areas": {"kamra": "unheated"}}})["e"] == ("invalid", "no_heated")
    assert _call(ha.ws_home_save, hass, {"plan": {"name": "Ház", "areas": {"a": "hot"}}})["e"][0] == "invalid"
    assert _call(ha.ws_home_delete, hass, {"home_id": "E1"})["r"] == {"deleted": True}
    assert FakeStore.saved == {"homes": {}}


# --- the scan: a small home with registries faked --------------------------------------------------------------------
def test_scan(monkeypatch):
    E = lambda eid, area=None, dev=None, dc=None, **kw: SimpleNamespace(  # noqa: E731
        entity_id=eid, domain=eid.split(".")[0], area_id=area, device_id=dev, device_class=None, original_device_class=dc,
        platform=kw.get("platform", "zha"), disabled_by=None, hidden_by=None, entity_category=kw.get("cat"),
        name=None, original_name=None)
    ents = [E("sensor.nappali_t", "nappali", "d1", "temperature"), E("sensor.nappali_h", "nappali", "d1", "humidity"),
            E("sensor.snzb", "nappali", "d2", "temperature"),
            E("climate.fej", None, "d3"), E("sensor.fej_t", None, "d3", "temperature"),
            E("switch.fej_lock", None, "d3", cat="config"),
            E("sensor.huto", "konyha", "d4", "temperature"), E("sensor.panel_t", "panel", "d5", "temperature"),
            E("sensor.ws90", "udvar", "d6", "temperature"), E("light.l", "nappali", None)]
    devs = {"d1": SimpleNamespace(area_id="nappali", name="TH", name_by_user=None, model="SNZB-02"),
            "d2": SimpleNamespace(area_id="nappali", name="SNZB", name_by_user=None, model="SNZB-02P"),
            "d3": SimpleNamespace(area_id="konyha", name="TRV", name_by_user=None, model="TRVZB"),
            "d4": SimpleNamespace(area_id="konyha", name="Hűtő", name_by_user=None, model="LYWSD"),
            "d5": SimpleNamespace(area_id="panel", name="P", name_by_user=None, model="x"),
            "d6": SimpleNamespace(area_id="udvar", name="WS90", name_by_user=None, model="WS90")}
    states = {"sensor.nappali_t": ("22.1", "temperature"), "sensor.nappali_h": ("48", "humidity"),
              "sensor.snzb": ("33.6", "temperature"), "climate.fej": ("heat", None), "sensor.fej_t": ("21", "temperature"),
              "sensor.huto": ("6.4", "temperature"), "sensor.panel_t": ("21", "temperature"), "sensor.ws90": ("-3.6", "temperature")}
    st = lambda eid: SimpleNamespace(entity_id=eid, state=states[eid][0], domain=eid.split(".")[0],  # noqa: E731
                                     attributes={"device_class": states[eid][1], "friendly_name": eid,
                                                 **({"unit_of_measurement": "°C"} if states[eid][1] == "temperature" else {})}) if eid in states else None
    areas = [SimpleNamespace(id=a, name=n, floor_id=None) for a, n in
             (("nappali", "Nappali"), ("konyha", "Konyha"), ("panel", "Panel nappali"), ("udvar", "Udvar"), ("kamra", "Kamra"))]
    reg = SimpleNamespace(entities={e.entity_id: e for e in ents}, async_get=lambda eid: next((e for e in ents if e.entity_id == eid), None))
    monkeypatch.setattr(ha.er, "async_get", lambda h: reg)
    monkeypatch.setattr(ha.dr, "async_get", lambda h: SimpleNamespace(async_get=devs.get))
    monkeypatch.setattr(ha.ar, "async_get", lambda h: SimpleNamespace(async_list_areas=lambda: areas))
    monkeypatch.setattr(ha, "looks_like_head", lambda h, eid: eid == "climate.fej")
    monkeypatch.setattr(ha, "is_outdoor_area", lambda h, a: a == "udvar")
    monkeypatch.setattr(ha, "hc_outdoor_sensors", lambda h: set())
    monkeypatch.setattr(ha, "area_id_of", lambda h, eid: None)
    import hc_thermostat.rooms_ha as rh
    monkeypatch.setattr(rh, "climates_of_other_instances", lambda h, entry_id=None: {})
    panel = SimpleNamespace(entry_id="P1", title="Másik otthon", data={}, options={"rooms": [{"key": "p", "area": "panel"}]})
    hass = _hass([panel])
    hass.states = SimpleNamespace(get=st)
    hass.config = SimpleNamespace(units=SimpleNamespace(length_unit="km"))
    import hc_thermostat.info as info
    monkeypatch.setattr(info, "house_links", lambda h: {})
    r = ha.scan(hass, {}, None, None)
    A = {a["area"]: a for a in r["areas"]}
    dev = lambda a: {d["id"]: (d["role"], d["on"], d["why"]) for d in A[a]["devices"]}  # noqa: E731
    assert dev("nappali") == {"sensor.nappali_t": ("temperature", True, ""), "sensor.nappali_h": ("humidity", True, ""),
                              "sensor.snzb": ("radiator_temp", True, "radiator_warm")}
    assert dev("konyha") == {"climate.fej": ("trv", True, ""), "sensor.fej_t": ("temperature", False, "head"),
                             "sensor.huto": ("temperature", False, "fridge")}
    assert A["nappali"]["suggest"] == "heated" and A["konyha"]["suggest"] == "heated"
    assert A["panel"]["taken_by"] == "Másik otthon" and A["panel"]["suggest"] == "out"
    assert A["udvar"]["outdoor"] and A["udvar"]["suggest"] == "out" and dev("udvar")["sensor.ws90"][2] == "outdoor"
    assert A["kamra"]["suggest"] == "out" and A["kamra"]["devices"] == []
    assert r["areas"][-1]["area"] == "udvar"  # outdoor areas last
    assert r["units"] == "metric" and r["loss_w_k"] is None and r["outdoor_suggest"] is None
    hass.config.units.length_unit = "mi"
    assert ha.scan(hass, {}, None, None)["units"] == "imperial"


# --- the panel ------------------------------------------------------------------------------------------------------
def test_panel_wiring():
    panel = (BASE / "www" / "hc-wizard-panel.js").read_text(encoding="utf-8")
    home = (BASE / "www" / "hc-home-setup.js").read_text(encoding="utf-8")
    assert "hc-home-setup.js" in panel and "HomeSetup" in panel and "hc_thermostat/home/list" in panel
    for needle in ("hc_thermostat/home/scan", "hc_thermostat/home/save", "uncontrolled", "imperial", "heated", "unheated"):
        assert needle in home
    wiz = (BASE / "wizard.py").read_text(encoding="utf-8")
    assert "ws_home_scan" in wiz and "ws_home_save" in wiz


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_heat_demand_in_node():
    js = f"""
import {{ demand, toShown, fromShown }} from "{(BASE / 'www' / 'hc-home-setup.js').as_posix()}";
const rooms = {{ a: {{ area_m2: 20, height_m: 2.5 }}, b: {{ area_m2: 10, height_m: 2.5 }}, c: {{ area_m2: 5 }} }};
const st = {{ a: "heated", b: "heated", c: "unheated" }};
const d = demand(rooms, st, 100, {{ a: 21, b: 18 }}, -15, 0);
console.log(JSON.stringify(d));
console.log(JSON.stringify([toShown(10, "area", "imperial"), fromShown(toShown(10, "area", "imperial"), "area", "imperial"), toShown(2.6, "len", "metric")]));
console.log(JSON.stringify(demand({{ a: {{ area_m2: 20 }} }}, {{ a: "heated", b: "heated" }}, 100, null, -15, 0)));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout.split("\n")
    import json
    d = json.loads(out[0])
    assert d["rooms"]["a"]["w_k"] == pytest.approx(200 / 3, abs=0.1)  # 2/3 of the heated volume
    assert d["rooms"]["b"]["design_w"] == pytest.approx(100 / 3 * 33, abs=1)
    assert d["rooms"]["a"]["now_w"] == pytest.approx(200 / 3 * 21, abs=1)
    assert "c" not in d["rooms"] and d["missing"] == []
    assert json.loads(out[2]) == {"rooms": {}, "missing": ["b"], "design_w": 0, "now_w": 0}  # no share while one is missing
    conv = json.loads(out[1])
    assert conv[0] == pytest.approx(107.6, abs=0.1) and conv[1] == pytest.approx(10, abs=0.01) and conv[2] == 2.6


def test_message_schemas_take_the_message_id():
    """Every websocket message has an integer `id` of its own: the home is `home_id` (a live 0.95.0 scan failed with
    "expected a string at 'id'")."""
    for f, extra in ((ha.ws_home_scan, {"host": "E1", "home_id": "home_1a2b"}), (ha.ws_home_save, {"home_id": "home_1a2b", "plan": {}}),
                     (ha.ws_home_delete, {"home_id": "E1"}), (ha.ws_home_list, {})):
        schema = getattr(f, "_ws_schema")
        if schema is False:  # a command with no fields of its own: nothing to collide with
            continue
        msg = schema({"id": 7, "type": getattr(f, "_ws_command"), **extra})
        assert msg["id"] == 7
