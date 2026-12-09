"""0.102.0: the heat sources on the plan – the home setup's Fixtures step puts radiators (with their length), stoves,
the boiler, AC units indoors and outdoors and a heat pump down, tied to an entity for their live state; the devices
(TRV heads, switches, window sensors) are placed there too. They are the picture's markers: saved with the plan
whether there is a picture or not, drawn on HC info's plan view; an outdoor unit may stand outside the house."""

import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))
BASE = Path(__file__).resolve().parents[1] / "custom_components" / "hc_thermostat"
WWW = BASE / "www"
hp = importlib.import_module("hc_thermostat.core.home_plan")
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def test_markers_new_kinds_entity_length_outdoors():
    ms = hp.parse_markers([
        {"id": "rad:konyha:2", "x": 5.5, "y": 4.25, "w": 1.2, "entity": "climate.x"},
        {"id": "stove:nappali:2", "x": 10.5, "y": 3}, {"id": "stove:nappali", "x": 9, "y": 0.5},
        {"id": "boiler:1", "x": 3.2, "y": 1.6, "entity": "switch.boiler"},
        {"id": "acin:1", "x": 11.3, "y": 2, "entity": "climate.gree"}, {"id": "acout:1", "x": 7.3, "y": 8.3},
        {"id": "hp:1", "x": -1.2, "y": 2, "entity": "climate.hp"},
        {"id": "boiler:2", "x": -1, "y": 1},                       # only an outdoor unit before the house
        {"id": "dev:switch.boiler", "x": 2.6, "y": 0.5, "entity": "switch.y"},  # a device is its own entity
        {"id": "rad:konyha:3", "x": 4, "y": 0.2, "w": 99},          # a length out of range is left out
        {"id": "acin:1", "x": 1, "y": 1}, {"id": "acout:x", "x": 1, "y": 1}, {"id": "hp:1", "x": -11, "y": 1},
    ])
    ids = [m["id"] for m in ms]
    assert ids == ["rad:konyha:2", "stove:nappali:2", "stove:nappali", "boiler:1", "acin:1", "acout:1", "hp:1", "dev:switch.boiler", "rad:konyha:3"]
    assert ms[0] == {"id": "rad:konyha:2", "x": 5.5, "y": 4.25, "entity": "climate.x", "w": 1.2}
    assert ms[3]["entity"] == "switch.boiler" and ms[6]["x"] == -1.2 and "entity" not in ms[7] and "w" not in ms[8]
    p = hp.parse_plan({"areas": {"k": "heated"}, "rooms": {"k": {"rects": [[0, 0, 3, 3]]}}, "markers": [{"id": "boiler:1", "x": 1, "y": 1}]})
    assert p["markers"] == [{"id": "boiler:1", "x": 1.0, "y": 1.0}]  # kept without a picture


@needs_node
def test_plan_draws_heat_sources_outside_too():
    js = f"""
import {{ renderPlan, itemKind, roomAt, ITEM_KINDS, itemSvg }} from "{(WWW / 'hc-floorplan.js').as_posix()}";
const rooms = [{{ key: "k", name: "K", state: "heated", h: 2.6, rects: [[0, 0, 4, 4]], temp: 21 }}];
const items = [{{ id: "rad:k:1", x: 2, y: 0.15, ic: "R", col: "#e8590c", room: "k" }}, {{ id: "hp:1", x: -1.5, y: 2, ic: "Hp", col: "#5b6770", room: null }}];
const svg = renderPlan(rooms, {{ items }}), bare = renderPlan(rooms, {{}});
const vb = (s) => s.match(/viewBox="0 0 ([0-9.]+) ([0-9.]+)"/).slice(1).map(Number);
console.log(JSON.stringify({{ n: svg.split('class="fp-item').length - 1, wide: vb(svg)[0] > vb(bare)[0], k: [itemKind("stove:a:2"), itemKind("boiler:1"), itemKind("dev:switch.x")],
  at: [roomAt(rooms, 1, 1), roomAt(rooms, 5, 1)], kinds: Object.keys(ITEM_KINDS), out: [ITEM_KINDS.acout.out, ITEM_KINDS.hp.out, !!ITEM_KINDS.rad.out], two: itemSvg({{ id: "x", ic: "Kz" }}, 0, 0).includes(">Kz<") }}));
"""
    o = json.loads(subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert o["n"] == 2 and o["wide"] is True  # the heat pump left of the house widens the drawing
    assert o["k"] == [{"kind": "stove", "room": "a"}, {"kind": "boiler", "room": None}, {"kind": "dev", "room": None}]
    assert o["at"] == ["k", None] and o["kinds"] == ["rad", "stove", "boiler", "acin", "acout", "hp"] and o["out"] == [True, True, False] and o["two"]


def test_setup_and_info_wired():
    home = (WWW / "hc-home-setup.js").read_text(encoding="utf-8")
    assert "if (this._hasPlan() && this.marks) {" in home  # saved with the plan, picture or not
    assert "...(m.entity ? { entity: m.entity } : {}), ...(m.w ? { w: r2(m.w) } : {})" in home
    for needle in ("place(k, p)", "const rekey = (m) =>", "data-putm", "data-ent", "data-len", "E.no_room", "wallAt(room, p.x, p.y)",
                   "Math.max(2, nextN(`stove:${room}:`))", "const lo = K && K.out ? -M + 0.2 : 0;"):
        assert needle in home, needle
    assert '"Radiátor", stove: "Kályha / kandalló", boiler: "Kazán"' in home
    panel = (WWW / "hc-info-panel.js").read_text(encoding="utf-8")
    assert '["boiler", "acin", "acout", "hp"].includes(kind)' in panel and "FP.roomAt(rooms, m.x, m.y)" in panel and "wall: plan.wall_m || 0, items };" in panel
