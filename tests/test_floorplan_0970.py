"""0.97.0: the floor plan – rectangles in metres per room (the home setup's 4th step), the plan from above and the
dollhouse coloured by temperature with the last 24 hours' replay, and the cutaway's room order taken from the plan."""

import asyncio
import importlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))
BASE = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
WWW = BASE / "www"
hp = importlib.import_module("hc_thermostat.core.home_plan")
wc = importlib.import_module("hc_thermostat.wizard_check")
ha = importlib.import_module("hc_thermostat.home_ha")
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def test_rects_parsed_and_limited():
    assert hp.parse_rects([[0, 0, 4.7, 4.41], [1, "2", 1, 1]]) == [[0, 0, 4.7, 4.41], [1, 2, 1, 1]]
    assert hp.parse_rects([[0, 0, 0.1, 4], [-1, 0, 2, 2], [0, 0, 2], "x", [0, 0, "nan", 2]]) == []
    assert len(hp.parse_rects([[0, 0, 1, 1]] * 10)) == hp.MAX_RECTS
    plan = hp.parse_plan({"areas": {"a": "heated"}, "rooms": {"a": {"types": [], "rects": [[0, 0, 2, 3], [2, 0, 1, 1]]}}})
    assert plan["rooms"]["a"]["rects"] == [[0, 0, 2, 3], [2, 0, 1, 1]] and hp.rect_area(plan["rooms"]["a"]["rects"]) == 7


def test_check_home_rects():
    ok = wc.check_home({"name": "H", "areas": {"a": "heated"}, "rooms": {"a": {"types": [], "rects": [[0, 0, 2, 3]]}}})
    assert ok["rooms"]["a"]["rects"] == [[0, 0, 2, 3]]
    for bad in ([[0, 0, 0.1, 3]], [[0, 0, 2]], "x", [[0, 0, 2, 3]] * 7, [[0, 0, 2, 999]]):
        with pytest.raises(wc.Invalid):
            wc.check_home({"name": "H", "areas": {"a": "heated"}, "rooms": {"a": {"types": [], "rects": bad}}})


def test_replay_sampling():
    pts = [(100, 20.0), (1900, 21.0), (5000, None), (5300, 22.0)]
    assert hp.step_samples(pts, 0, 1800, 4) == [None, 20.0, 21.0, 22.0]  # held until the next one; a None is skipped
    assert hp.step_samples(pts, 0, 1800, 3) == [None, 20.0, 21.0]
    assert hp.mean_series([[20, None, 22], [22, 21, None]]) == [21.0, 21.0, 22.0]
    assert hp.mean_series([]) == []


def test_recorder_rows_read():
    t = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
    rows = [SimpleNamespace(state="21.5", last_changed=t, attributes={}),
            {"state": "unavailable", "last_changed": "2026-12-02T10:10:00+00:00"},
            {"state": "22", "last_changed": "2026-12-02T10:20:00+00:00"}]
    pts = ha._points(rows)
    assert [v for _, v in pts] == [21.5, 22.0] and pts[1][0] - pts[0][0] == 1200


def _hass(states, area_of):
    return SimpleNamespace(data={}, states=SimpleNamespace(get=lambda e: states.get(e)))


def test_plan_readings_and_replay_ids(monkeypatch):
    monkeypatch.setattr(ha, "area_id_of", lambda h, e: {"sensor.wc": "wc", "sensor.n1": "nappali", "sensor.n2": "nappali", "sensor.k": "kint"}.get(e))
    st = lambda v: SimpleNamespace(state=v, attributes={"unit_of_measurement": "°C"}, domain="sensor")  # noqa: E731
    hass = _hass({"sensor.wc": st("20.2"), "sensor.n1": st("22.0"), "sensor.n2": st("23.0")}, None)
    plan = {"areas": {"wc": "heated", "nappali": "heated", "kint": "out"},
            "devices": {"sensor.wc": "temperature", "sensor.n1": "temperature", "sensor.n2": "temperature", "sensor.k": "temperature", "sensor.h": "humidity"}}
    rd = ha.plan_readings(hass, plan)
    assert rd == {"wc": {"ids": ["sensor.wc"], "temp": 20.2}, "nappali": {"ids": ["sensor.n1", "sensor.n2"], "temp": 22.5}}
    by_area, outdoor = ha.replay_ids(hass, plan, [SimpleNamespace(data={}, options={"outdoor_entity": "sensor.out"})])
    assert by_area == {"wc": ["sensor.wc"], "nappali": ["sensor.n1", "sensor.n2"]} and outdoor == "sensor.out"


def test_info_and_commands_wired():
    info = (BASE / "info.py").read_text(encoding="utf-8")
    assert 'result["home_readings"] = readings(hass, plan)' in info  # 0.106.0: offered by home_ha (providers)
    wiz = (BASE / "wizard.py").read_text(encoding="utf-8")
    assert "ws_home_history" in wiz
    f = ha.ws_home_history
    msg = f._ws_schema({"id": 3, "type": "hc_thermostat/home/history", "host": "E1"})
    assert msg["hours"] == 24 and msg["id"] == 3


def _raw(f):
    while hasattr(f, "__wrapped__"):
        f = f.__wrapped__
    return f


def test_history_without_a_plan_is_an_error():
    out = {}
    conn = SimpleNamespace(send_result=lambda i, r: out.update(r=r), send_error=lambda i, c, m: out.update(e=(c, m)))
    asyncio.run(_raw(ha.ws_home_history)(SimpleNamespace(data={}), conn, {"id": 1, "host": "E1", "hours": 24}))
    assert out["e"][0] == "not_found"


def _node(js: str) -> list:
    out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout
    return [json.loads(x) for x in out.strip().splitlines()]


ROOMS = [{"key": "nappali", "name": "Nappali", "state": "heated", "h": 2.7, "rects": [[0, 0, 4.5, 4.4]], "temp": 22.6, "wired": True},
         {"key": "wc", "name": "WC", "state": "heated", "h": 2.25, "rects": [[4.5, 0, 1.2, 0.8]], "temp": None, "wired": True},
         {"key": "eloszoba", "name": "Előszoba", "state": "heated", "h": 2.6, "rects": [[4.5, 0.8, 1.2, 2.9], [5.7, 2.5, 1, 1]], "temp": None, "wired": False},
         {"key": "kamra", "name": "Kamra", "state": "unheated", "h": 2.6, "rects": [[0, 4.4, 3, 1.6]], "temp": None, "wired": False},
         {"key": "nada", "name": "Nada", "state": "heated", "h": 2.6, "rects": [], "temp": 20, "wired": True}]


@needs_node
def test_plan_and_dollhouse_render():
    js = f"""
import {{ renderPlan, renderIso, heat, floorsOf, autoLayout, roomArea }} from "{(WWW / 'hc-floorplan.js').as_posix()}";
const rooms = {json.dumps(ROOMS)};
const p = renderPlan(rooms, {{ lang: "hu", selected: "wc", caption: "most" }});
const i = renderIso(rooms, {{ lang: "hu", rot: 1 }});
console.log(JSON.stringify({{ p, i, h17: heat(17), h25: heat(25), hnull: heat(null), fl: floorsOf(rooms).length }}));
const two = rooms.slice(0, 2).map((r, k) => ({{ ...r, floor: {{ id: k ? "up" : "gr", name: k ? "Emelet" : "Földszint", level: k }} }}));
console.log(JSON.stringify({{ fl: floorsOf(two).map((f) => f.name), p2: renderPlan(two, {{ lang: "hu" }}), i2: renderIso(two, {{ lang: "hu" }}) }}));
const lay = autoLayout([{{ key: "n", m2: 19.77 }}, {{ key: "k", m2: 16 }}, {{ key: "w", m2: 0.94 }}, {{ key: "e", m2: 3.5 }}, {{ key: "x" }}]);
console.log(JSON.stringify({{ lay, a: Object.fromEntries(Object.entries(lay).map(([k, r]) => [k, roomArea({{ rects: r }})])) }}));
"""
    a, b, c = _node(js)
    p, i = a["p"], a["i"]
    assert p.count('data-key="room:') == 4 and "Nada" not in p  # a room without rectangles is not drawn
    assert "22,6°" in p and "nincs adat" in p and "nincs hőmérő" in p and "fűtetlen" in p and 'url(#fphat)' in p
    assert 'class="fp-room sel"' in p and ">most<" in p
    assert p.count('<rect x=') >= 5  # the two-rectangle hall is two rects
    assert i.count('data-key="room:') == 5 and "fp-wb" in i and "fp-wf" in i  # one group per rectangle, back and front walls
    assert a["h17"] == "rgb(61,127,192)" and a["h25"] == "rgb(201,71,47)" and a["hnull"] is None and a["fl"] == 1
    assert b["fl"] == ["Földszint", "Emelet"] and "EMELET" not in b["p2"] and ">Emelet<" in b["p2"]
    lay, ar = c["lay"], c["a"]
    assert ar["n"] == pytest.approx(19.8, abs=0.15) and ar["k"] == pytest.approx(16, abs=0.15)
    assert lay["w"][0][2] == 1.2 and ar["w"] == pytest.approx(0.94, abs=0.1)  # a small room: a 1.2 m column, not a sliver
    assert ar["x"] == pytest.approx(9, abs=0.2)  # no floor area: a 9 m² placeholder


@needs_node
def test_cutaway_order_and_plan_readings_in_the_house_view():
    info = {"entry_id": "E", "title": "H", "role": "standalone", "mode": "active", "heat_source": "onoff_boiler", "system": "radiator_single",
            "conf": {}, "decision": {"output": False, "target": 21, "indoor": 21}, "inputs": {"indoor": {"value": 21}},
            "entities": {}, "room_list": [{"key": "a", "name": "A", "area": "a", "leading": True, "temperature": 21}],
            "areas": [{"area_id": k, "name": k.upper(), "floor_id": None} for k in ("a", "b", "c")], "floors": [],
            "home_plan": {"areas": {"a": "heated", "b": "heated", "c": "heated"}, "devices": {"sensor.c": "temperature"},
                          "rooms": {"a": {"types": ["radiator"], "rects": [[6, 0, 3, 3]]}, "b": {"types": ["radiator"], "rects": [[0, 0, 3, 3]]},
                                    "c": {"types": ["radiator"], "rects": [[3, 0, 3, 3]]}}},
            "home_readings": {"c": {"ids": ["sensor.c"], "temp": 19.5}}}
    js = f"""
import {{ fromInfo }} from "{(WWW / 'hc-house-view.js').as_posix()}";
const vm = fromInfo({json.dumps(info)}, {{ lang: "hu" }});
console.log(JSON.stringify({{ order: vm.layout.floors[0].rooms, c: vm.rooms.find((r) => r.key === "c") }}));
"""
    (out,) = _node(js)
    assert out["order"] == ["@util", "b", "c", "a"]  # left to right as drawn
    assert out["c"]["temp"] == 19.5 and out["c"]["sensors"] == ["sensor.c"] and not out["c"].get("dataState")


def test_setup_step_and_info_views_wired():
    home = (WWW / "hc-home-setup.js").read_text(encoding="utf-8")
    assert '"Alaprajz", "Berendezés", "Házkép", "Összegzés"' in home and '"Floor plan", "Fixtures", "Picture", "Summary"' in home  # 0.98.0: + the picture; 0.101.0: + fixtures
    assert "this.step === 3) body = this._htmlFloor(T)" in home and "const last = this.step === 6;" in home
    assert "_mountFloor(root)" in home and "FPM.layoutParts" in home and "rooms[a.area].rects =" in home
    # 0.100.0: the parts are the size – the floor area comes from them (test_house_sizes_0100.py)
    assert "rooms[a.area].area_m2 = partsArea(rr);" in home and "syncArea(drag.r.key);" in home
    panel = (WWW / "hc-info-panel.js").read_text(encoding="utf-8")
    assert '"hc-info:hview"' in panel and '? "pic" : "cut"' in panel  # the cutaway first (0.98.0: the picture when there is one)
    assert 'type: "hc_thermostat/home/history"' in panel and "data-fpslide" in panel and "data-fpplay" in panel
    assert "FP.renderIso(rooms, opts)" in panel and "FP.renderPlan(rooms, opts)" in panel and "data-fprot" in panel
