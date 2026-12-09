"""0.101.0: doors and windows – put on the plan's walls in the home setup's new 5th step (Fixtures), sticking to a
wall; the room on the other side (or outdoors) found from the plan; drawn in HC info's plan and dollhouse, in the AI
picture's drawing and told in its text."""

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

DOOR = {"kind": "door", "room": "k", "to": "n", "ori": "v", "dir": -1, "x": 3.6, "y": 2, "w": 0.9, "h": 2.05}
WIN = {"kind": "window", "room": "k", "to": None, "ori": "h", "dir": 1, "x": 1.5, "y": 0, "w": 1.2, "h": 1.2, "sill": 0.9}


def _node(js):
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout)


def test_openings_parsed_and_checked():
    p = hp.parse_plan({"areas": {"k": "heated", "n": "heated"}, "rooms": {"k": {"rects": [[0, 0, 3.6, 4.4]]}, "n": {"rects": [[3.6, 0, 4, 4.4]]}},
                       "openings": [DOOR, WIN, {**DOOR, "room": "x"}, {**DOOR, "kind": "gate"}, {**DOOR, "dir": 2}, {**WIN, "w": 99, "sill": None},
                                    {**DOOR, "to": "k"}]})
    ops = p["openings"]
    assert ops[0] == DOOR and ops[1] == WIN
    assert ops[2]["w"] == hp.OPENING_W[1] and ops[2]["sill"] == 0.9  # clamped, a window's sill defaults
    assert ops[3]["to"] is None  # not into itself
    assert len(ops) == 4 and "sill" not in ops[0]
    ok = wc.check_home({"name": "H", "areas": {"k": "heated"}, "openings": [DOOR, WIN]})
    assert len(ok["openings"]) == 2
    for bad in ([{**DOOR, "kind": "gate"}], [{**DOOR, "w": 0.1}], [{**DOOR, "ori": "d"}], [{**WIN, "sill": 5}], [{**DOOR, "room": "a b"}], "x"):
        with pytest.raises(wc.Invalid):
            wc.check_home({"name": "H", "areas": {"k": "heated"}, "openings": bad})


def test_picture_text_tells_the_openings():
    rects = {"k": [[0, 0, 3.6, 4.4]], "n": [[3.6, 0, 4, 4.4]]}
    words = hp.opening_words([DOOR, WIN, {**DOOR, "to": None, "ori": "h", "dir": -1, "x": 2, "y": 4.4}], rects, {"k": "kitchen", "n": "living room"})
    assert words["k"] == ("a door to the living room on the right wall; a 1.2 m window on the back wall; an outside door on the front wall")
    text = hp.image_prompt([{"word": "kitchen", "state": "heated", "types": [], "rects": rects["k"], "openings": words["k"]}], 0, "")
    assert "kitchen 3.6 x 4.4 m" in text and "a door to the living room on the right wall" in text and "windows (light blue)" in text
    assert "windows (light blue)" not in hp.image_prompt([{"word": "kitchen", "state": "heated", "types": [], "rects": rects["k"]}], 0, "")


@needs_node
def test_walls_snap_other_side_and_drawing():
    js = f"""
import {{ wallSegs, snapOpening, otherSide, renderPlan, renderIso, renderRef, OPENING_DEF }} from "{(WWW / 'hc-floorplan.js').as_posix()}";
// an L-shaped hall (two parts touching along x = 2), a kitchen 12 cm to its right
const hall = {{ key: "e", rects: [[0, 0, 2, 1], [2, 0, 1, 2]] }}, k = {{ key: "k", rects: [[3.12, 0, 3, 4]] }};
const segs = wallSegs([hall]);
const inner = segs.filter((g) => g.ori === "v" && Math.abs(g.c - 2) < 1e-6);
const at = snapOpening(3.05, 1.5, wallSegs([hall, k]), 0.9);        // near the hall's right wall
const end = snapOpening(1.9, 0.02, wallSegs([hall]), 1.2);          // kept on its wall
const far = snapOpening(10, 10, segs, 0.9);
const to = otherSide({{ ...at, w: 0.9 }}, [hall, k], 0.12), out = otherSide({{ room: "e", ori: "h", dir: 1, x: 1, y: 0, w: 0.9 }}, [hall, k], 0.12);
const ops = [{{ kind: "door", ...at, w: 0.9, h: 2.05 }}, {{ kind: "window", room: "k", ori: "h", dir: 1, x: 4.5, y: 0, w: 1.2, h: 1.2, sill: 0.9 }}];
const rooms = [{{ ...hall, name: "E", state: "heated", h: 2.6, temp: 21 }}, {{ ...k, name: "K", state: "heated", h: 2.6, temp: 21 }}];
const plan = renderPlan(rooms, {{ openings: ops, wall: 0.12 }}), iso = renderIso(rooms, {{ openings: ops, wall: 0.12 }}), bare = renderPlan(rooms, {{}});
const ref = renderRef(rooms, null, ops, 0.12);
console.log(JSON.stringify({{ inner: inner.length, segs: segs.length, at, end, far, to, out, def: OPENING_DEF.door.w,
  plan: [plan.split('class="fp-door"').length - 1, plan.split('class="fp-win"').length - 1, plan.includes("fp-swing")],
  iso: [iso.split('class="fp-dw"').length - 1, iso.split('class="fp-ww"').length - 1], bare: bare.includes("fp-op"), ref: ref.svg.includes("fp-dw") }}));
"""
    o = _node(js)
    # x = 2: the first part's right edge (y 0–1) lies on the second part – no wall; the second part's left edge keeps
    # only y 1–2 (below the first part), a real wall
    assert o["inner"] == 1
    assert o["at"] == {"room": "e", "ori": "v", "dir": -1, "x": 3, "y": 1.5} and o["to"] == "k" and o["out"] is None
    assert o["end"]["x"] == 1.4 and o["end"]["y"] == 0  # 1.2 m wide: kept inside the 0–2 m wall
    assert o["far"] is None and o["def"] == 0.9
    assert o["plan"] == [1, 1, True] and o["iso"][0] >= 1 and o["iso"][1] >= 1 and o["bare"] is False and o["ref"] is True


def test_setup_and_info_wired():
    home = (WWW / "hc-home-setup.js").read_text(encoding="utf-8")
    assert '"Alaprajz", "Berendezés", "Házkép", "Összegzés"' in home and "this.step === 4) body = this._htmlEquip(T)" in home
    assert "if (this.step === 4) this._fitOps();" in home and "FPM.snapOpening(p.x, p.y, FPM.wallSegs(here()), d.w)" in home
    assert "to: FPM.otherSide(o, same, this.wall)" in home and "if (ops.length) out.openings = ops;" in home
    assert "openings: this._opsOut().filter(" in home  # the AI request tells them
    assert "o[k] = r2(o[k] - o.dir * this.wall); o.dir = -o.dir; o.room = to;" in home  # a door opens into the other room
    assert "for (const it of drag.ops) { it.o.x = r2(it.x + ddx); it.o.y = r2(it.y + ddy); }" in home  # they go with their room
    panel = (WWW / "hc-info-panel.js").read_text(encoding="utf-8")
    assert "openings: plan.openings || [], wall: plan.wall_m || 0" in panel
    ha = (BASE / "home_ha.py").read_text(encoding="utf-8")
    assert 'vol.Optional("openings")' in ha and "hp.opening_words(" in ha
