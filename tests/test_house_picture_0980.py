"""0.98.0: the home's own picture – uploaded in the home setup's 5th step (made at most 2000 px wide by the panel),
tied to the floor plan by the house's four corners (a homography), with markers in plan metres; HC info shows it
first (when there is one) with the room temperatures, a heat map, the devices' live state and the replay."""

import asyncio
import base64
import importlib
import json
import shutil
import subprocess
import sys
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

WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 24
CORNERS = [[0.08, 0.09], [0.92, 0.09], [0.95, 0.75], [0.06, 0.75]]


def test_image_and_markers_parsed():
    p = hp.parse_plan({"areas": {"a": "heated"}, "image": {"file": "home_E.webp", "corners": CORNERS, "w": 1672, "h": 941},
                       "markers": [{"id": "dev:switch.kazan", "x": 3, "y": 0.3}, {"id": "rad:konyha:1", "x": 5, "y": 0.3},
                                   {"id": "stove:nappali", "x": 10.8, "y": 0.5}, {"id": "rad:konyha:1", "x": 1, "y": 1},
                                   {"id": "bad id", "x": 1, "y": 1}, {"id": "dev:light.x", "x": -1, "y": 1}]})
    assert p["image"] == {"file": "home_E.webp", "corners": CORNERS, "w": 1672, "h": 941}
    assert [m["id"] for m in p["markers"]] == ["dev:switch.kazan", "rad:konyha:1", "stove:nappali"]  # unique, valid, on the plan
    for bad in ({"file": "../x.webp", "corners": CORNERS}, {"file": "a.gif", "corners": CORNERS}, {"file": "a.webp", "corners": CORNERS[:3]},
                {"file": "a.webp", "corners": [[0, 0], [1, 0], [1, 1], [3, 1]]}):
        assert hp.parse_image(bad) is None


def test_check_home_image_data():
    ok = wc.check_home({"name": "H", "areas": {"a": "heated"}, "image": {"corners": CORNERS, "data": "data:image/webp;base64,AAAA"}, "markers": []})
    assert ok["image"]["data"].startswith("data:image/webp")
    for bad in ({"data": "data:text/html;base64,AAAA"}, {"data": "x" * (wc.IMAGE_MAX_B * 2)}, "junk"):
        with pytest.raises(wc.Invalid):
            wc.check_home({"name": "H", "areas": {"a": "heated"}, "image": bad})


def test_picture_file_checked_written_and_read(tmp_path):
    hass = SimpleNamespace(config=SimpleNamespace(path=lambda *p: str(tmp_path.joinpath(*p))))
    url = "data:image/webp;base64," + base64.b64encode(WEBP).decode()
    assert ha._write_image(hass, "E1", url) == "home_E1.webp"
    assert (tmp_path / "hc_thermostat" / "home_E1.webp").read_bytes() == WEBP
    assert ha._read_image(hass, "home_E1.webp") == url
    png = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 10).decode()
    assert ha._write_image(hass, "E1", png) == "home_E1.png" and not (tmp_path / "hc_thermostat" / "home_E1.webp").exists()  # one per home
    for bad in ("data:image/webp;base64," + base64.b64encode(b"<html>").decode(), "data:image/webp;base64,@@@"):
        with pytest.raises(ValueError):
            ha._write_image(hass, "E1", bad)
    ha._remove_image(hass, "home_E1.png")
    assert ha._read_image(hass, "home_E1.png") is None


class FakeStore:
    saved = None

    def __init__(self, hass, version, key):
        pass

    async def async_load(self):
        return FakeStore.saved

    async def async_save(self, data):
        FakeStore.saved = data


def _raw(f):
    while hasattr(f, "__wrapped__"):
        f = f.__wrapped__
    return f


def _call(f, hass, msg):
    out = {}
    conn = SimpleNamespace(send_result=lambda i, r: out.update(r=r), send_error=lambda i, c, m: out.update(e=(c, m)))
    asyncio.run(_raw(f)(hass, conn, {"id": 1, **msg}))
    return out


def test_save_keeps_moves_and_removes_the_picture(monkeypatch, tmp_path):
    monkeypatch.setattr(ha, "Store", FakeStore)
    FakeStore.saved = None
    host = SimpleNamespace(entry_id="E1", title="Boiler HC", data={}, options={})

    async def job(f, *a):
        return f(*a)
    hass = SimpleNamespace(data={}, config=SimpleNamespace(path=lambda *p: str(tmp_path.joinpath(*p))), async_add_executor_job=job,
                           config_entries=SimpleNamespace(async_get_entry=lambda i: host if i == "E1" else None, async_entries=lambda d=None: [host]))
    url = "data:image/webp;base64," + base64.b64encode(WEBP).decode()
    base = {"name": "H", "host": "E1", "areas": {"a": "heated"}, "rooms": {"a": {"types": [], "rects": [[0, 0, 4, 4]]}}}
    r = _call(ha.ws_home_save, hass, {"plan": {**base, "image": {"corners": CORNERS, "w": 10, "h": 10, "data": url},
                                               "markers": [{"id": "rad:a:1", "x": 1, "y": 1}]}})
    assert r["r"]["id"] == "E1"
    saved = FakeStore.saved["homes"]["E1"]
    assert saved["image"]["file"] == "home_E1.webp" and saved["markers"] == [{"id": "rad:a:1", "x": 1.0, "y": 1.0}]
    got = _call(ha.ws_home_image, hass, {"host": "E1"})["r"]
    assert got["url"] == url and got["corners"] == CORNERS
    # corners moved, no new data: the same file stays
    moved = [[0.1, 0.1], [0.9, 0.1], [0.9, 0.8], [0.1, 0.8]]
    _call(ha.ws_home_save, hass, {"home_id": "E1", "plan": {**base, "image": {"corners": moved, "w": 10, "h": 10}}})
    assert FakeStore.saved["homes"]["E1"]["image"] == {"file": "home_E1.webp", "corners": moved, "w": 10, "h": 10}
    # taken off: the file goes too
    _call(ha.ws_home_save, hass, {"home_id": "E1", "plan": base})
    assert "image" not in FakeStore.saved["homes"]["E1"] and not (tmp_path / "hc_thermostat" / "home_E1.webp").exists()
    assert _call(ha.ws_home_image, hass, {"host": "E1"})["e"][0] == "not_found"
    # a picture that is no picture is refused
    bad = "data:image/webp;base64," + base64.b64encode(b"hello").decode()
    assert _call(ha.ws_home_save, hass, {"plan": {**base, "image": {"corners": CORNERS, "data": bad}}})["e"][0] == "invalid"


def test_image_command_schema():
    msg = ha.ws_home_image._ws_schema({"id": 4, "type": "hc_thermostat/home/image", "host": "E1"})
    assert msg["id"] == 4


@needs_node
def test_homography_and_picture_overlay():
    rooms = [{"key": "n", "name": "Nappali", "state": "heated", "rects": [[6.8, 0, 4.5, 4.4]], "temp": 22.6, "wired": True},
             {"key": "k", "name": "Kamra", "state": "unheated", "rects": [[0, 4.45, 3.25, 1.2]], "temp": None, "wired": False}]
    js = f"""
import {{ homography, project, unproject, planBox, renderPicture }} from "{(WWW / 'hc-floorplan.js').as_posix()}";
const rooms = {json.dumps(rooms)};
const box = planBox(rooms), C = [[140, 80], [1540, 80], [1594, 706], [92, 706]], H = homography(C, box.W, box.D);
const corners = [[0, 0], [box.W, 0], [box.W, box.D], [0, box.D]].map(([x, y]) => project(H, x, y));
const back = unproject(H, ...project(H, 3.3, 2.2));
const pic = {{ url: "data:image/webp;base64,AAAA", w: 1672, h: 941, corners: C.map(([u, v]) => [u / 1672, v / 941]) }};
const all = renderPicture(rooms, pic, {{ lang: "hu", markers: [{{ id: "rad:n:1", x: 8, y: 0.4, ic: "R", col: "#e8590c", title: "Radiátor" }}],
  layers: {{ temps: true, heat: true, marks: true, outline: true, handles: true }} }});
const none = renderPicture(rooms, pic, {{ lang: "hu", layers: {{}} }});
console.log(JSON.stringify({{ box, corners, back, all, none }}));
"""
    out = json.loads(subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert out["box"] == {"W": 11.3, "D": 5.65}
    for got, want in zip(out["corners"], [[140, 80], [1540, 80], [1594, 706], [92, 706]]):
        assert got == pytest.approx(want, abs=0.01)
    assert out["back"] == pytest.approx([3.3, 2.2], abs=1e-6)
    a = out["all"]
    assert '<image href="data:image/webp;base64,AAAA"' in a and "22,6°" in a and "fűtetlen" in a
    assert a.count('class="pic-tint"') == 2 and a.count('class="pic-outl"') == 2 and a.count("data-corner=") == 4
    assert 'data-mk="rad:n:1"' in a and 'data-key="room:n"' in a
    n = out["none"]
    assert "<image" in n and "pic-pin" not in n and "data-mk" not in n and "data-corner" not in n


def test_setup_and_info_wired():
    home = (WWW / "hc-home-setup.js").read_text(encoding="utf-8")
    assert '"Berendezés", "Házkép", "Összegzés"' in home and "this.step === 5) body = this._htmlPic(T)" in home and "const last = this.step === 6;" in home  # 0.101.0: 6th step
    assert 'Math.min(1, 2000 / img.naturalWidth)' in home and 'toDataURL("image/webp", 0.85)' in home  # made small in the browser
    assert '["trv", "switch", "window"].includes(st.role)' in home and 'r.types.includes("uncontrolled")' in home  # ticked devices + stoves
    assert "...(this.pic.saved ? {} : { data: this.pic.url })" in home  # the data goes once
    panel = (WWW / "hc-info-panel.js").read_text(encoding="utf-8")
    assert 'home_plan?.image ? "pic" : "cut"' in panel  # the picture first when there is one
    assert 'type: "hc_thermostat/home/image", host' in panel and "FP.renderPicture(" in panel and "_mkState(m, rooms)" in panel
    assert 'hv === "cut" && aiHost.ai_report' in panel
