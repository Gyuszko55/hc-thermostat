"""0.100.0: the rooms' sizes – in the home setup's 3rd step each room is one or more rectangular parts (width × length,
inside measure), the floor area is worked out from them (or, when the sizes are not known, only a floor area is
given); the 4th step lays the parts out once and the user drags them into place: the parts of a room snap together
with no wall and move together, two rooms snap a wall apart (one wall thickness for the home, 12 cm at first)."""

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
wc = importlib.import_module("hc_thermostat.wizard_check")
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def _node(js):
    out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def test_wall_kept_and_checked():
    p = hp.parse_plan({"areas": {"a": "heated"}, "wall_m": 0.15})
    assert p["wall_m"] == 0.15
    assert hp.parse_plan({"areas": {"a": "heated"}, "wall_m": 0})["wall_m"] == 0  # rooms drawn touching
    assert hp.parse_plan({"areas": {"a": "heated"}, "wall_m": 3})["wall_m"] == hp.WALL_LIMITS[1]
    assert "wall_m" not in hp.parse_plan({"areas": {"a": "heated"}, "wall_m": "x"})
    assert "wall_m" not in hp.parse_plan({"areas": {"a": "heated"}, "wall_m": -1})
    ok = wc.check_home({"name": "H", "areas": {"a": "heated"}, "wall_m": 0.12})
    assert ok["wall_m"] == 0.12
    for bad in (-0.1, 0.7, "x", True):
        with pytest.raises(wc.Invalid):
            wc.check_home({"name": "H", "areas": {"a": "heated"}, "wall_m": bad})


@needs_node
def test_parts_laid_out_snapped_and_joined():
    js = f"""
import {{ layoutParts, joined, snapEdge }} from "{(WWW / 'hc-floorplan.js').as_posix()}";
// an L-shaped hall (two parts), a kitchen, a WC; nothing placed yet
const lay = layoutParts([{{ key: "e", rects: [[null, null, 2, 1.15], [null, null, 0.8, 0.8]] }}, {{ key: "k", rects: [[null, null, 3.6, 4.4]] }},
  {{ key: "w", rects: [[null, null, 1.2, 0.8]] }}], 0.12);
const below = layoutParts([{{ key: "n", rects: [[null, null, 4, 3]] }}], 0.12, [[0, 0, 5, 4.4]]);
const L = [[0, 0, 2, 1.15], [2, 0, 0.8, 0.8], [5, 5, 1, 1]];
const j = joined(L, 1), alone = joined(L, 2);
const list = [{{ q: [0, 0, 3, 3], same: false }}, {{ q: [3, 3, 1, 1], same: true }}];
const s = [snapEdge(3.2, list, "x", "lo", 0.12), snapEdge(3.05, list, "x", "lo", 0.12), snapEdge(2.95, list, "x", "lo", 0.12),
           snapEdge(3.9, list, "x", "hi", 0.12), snapEdge(1.7, list, "x", "lo", 0.12)];
console.log(JSON.stringify({{ lay, below, j, alone, s }}));
"""
    out = _node(js)
    lay = out["lay"]
    assert lay["k"] == [[0, 0, 3.6, 4.4]]  # the deepest first
    assert lay["e"][1][0] == pytest.approx(lay["e"][0][0] + 2) and lay["e"][1][1] == lay["e"][0][1]  # parts side by side
    rects = [q for rs in lay.values() for q in rs]
    for a in range(len(rects)):  # nothing lies on anything
        for b in range(a + 1, len(rects)):
            p, q = rects[a], rects[b]
            assert min(p[0] + p[2], q[0] + q[2]) - max(p[0], q[0]) <= 1e-6 or min(p[1] + p[3], q[1] + q[3]) - max(p[1], q[1]) <= 1e-6
    assert lay["e"][0][0] >= 3.6 + 0.12 - 1e-6 or lay["e"][0][1] >= 4.4 + 0.12 - 1e-6  # a wall from the kitchen
    assert out["below"]["n"][0][1] >= 4.4 + 0.12  # below what is placed
    assert out["j"] == [0, 1] and out["alone"] == [2]
    # across the wall from another room (3.12), in line with it (3.0, the nearer), and with a part of the same room no wall
    assert out["s"] == [3.12, 3.0, 3.0, 4.0, 1.7]  # 3.05 is nearer to the edge in line


@needs_node
def test_parts_area_and_sizes():
    js = f"""
import {{ partsArea, sized, placed }} from "{(WWW / 'hc-home-setup.js').as_posix()}";
console.log(JSON.stringify({{ a: partsArea([[1.35, 2.3, 2.0, 1.15], [2.55, 3.45, 0.8, 0.8]]), b: partsArea([[null, null, 2, null]]),
  c: partsArea([[null, null, 2, 1.5], [null, null, null, null]]), s: [sized([null, null, 1, 1]), sized([0, 0, null, 1])],
  p: [placed([null, null, 1, 1]), placed([0, 0, 1, 1])] }}));
"""
    out = _node(js.replace("await import", "import"))
    assert out["a"] == 2.94 and out["b"] is None and out["c"] == 3.0
    assert out["s"] == [True, False] and out["p"] == [False, True]


def test_setup_wired():
    home = (WWW / "hc-home-setup.js").read_text(encoding="utf-8")
    # 3rd step: parts (width × length), + part, delete, "only the floor area"; the floor area follows the parts
    for needle in ('data-pw="', 'data-pd="', 'data-padd="', 'data-pdel="', 'data-mode="', "r.area_m2 = partsArea(r.rects) ?? r.area_m2;",
                   '"Szélesség"', '"Hosszúság"', '"+ rész"', "Nem tudom a méreteket", "MAX_PARTS"):
        assert needle in home, needle
    # 4th step: no drawing from m² any more; the wall thickness; laid out once on the way, dragged as a joined group
    assert "fp_start" not in home and "touched" not in home and 'id="fp_wall"' in home and "this._place()" in home
    assert "FPM.joined(r.rects, j)" in home and 'FPM.snapEdge(nx, L, "x", "lo", w)' in home
    assert "out.wall_m = Math.round(this.wall * 100) / 100;" in home and "DEFAULT_WALL = 0.12" in home
    assert "plan.wall_m : drawn ? 0 : DEFAULT_WALL;" in home  # an older plan was drawn with its rooms touching
    # the picture and its markers only see rooms on the plan
    assert 'r.mode !== "dims" || !(r.rects || []).some(placed)' in home and "if (!this._hasPlan()) return" in home
    assert hp.MAX_RECTS == 6 and "const MAX_PARTS = 6;" in home


@needs_node
def test_home_setup_loads_in_node():
    # the module (top-level await import of the floor plan) loads and the step names stay
    js = f"""
const m = await import("{(WWW / 'hc-home-setup.js').as_posix()}");
console.log(JSON.stringify({{ steps: m.HOME_TXT.hu.steps, en: m.HOME_TXT.en.fp.wall }}));
"""
    out = _node(js)
    assert out["steps"][2:4] == ["Helyiségek", "Alaprajz"] and out["en"] == "Wall"
