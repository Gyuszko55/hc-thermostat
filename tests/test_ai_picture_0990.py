"""0.99.0: the house's picture made by the AI Task (Gemini) on a button press – the panel draws the plan's dollhouse
(walls only) as the layout to follow, the text comes from the plan (room kinds from a fixed list, sizes, heat sources;
no names, devices or readings), at most AI_PER_DAY pictures a day; the corners come from the drawing."""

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
ha = importlib.import_module("hc_thermostat.home_ha")
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
ROOMS = [{"word": "kitchen", "state": "heated", "types": ["radiator", "uncontrolled"], "rects": [[3.25, 0, 3.65, 4.4]]},
         {"word": "pantry", "state": "unheated", "types": [], "rects": [[0, 4.45, 3.25, 1.2]]},
         {"word": "living room", "state": "heated", "types": ["air_conditioner"], "rects": [[6.8, 0, 4.5, 4.4]]}]


def test_room_words_are_generic():
    assert hp.room_word("konyha", "Konyha") == "kitchen"
    assert hp.room_word("haloszoba", "Hálószoba") == "bedroom"
    assert hp.room_word("x1", "WC") == "toilet" and hp.room_word("x2", "Fürdőszoba") == "bathroom"
    assert hp.room_word("anna", "Anna kuckója") == "room"  # a person's name never goes out


def test_prompt_from_the_plan():
    t = hp.image_prompt(ROOMS, 1, "  fehér   cserépkályha  ")
    assert "attached drawing" in t and "Do not add, remove or merge rooms" in t
    assert "- kitchen 3.65 x 4.4 m" in t and "traditional tiled stove" in t and "unheated" in t
    assert "wall-mounted heat pump unit" in t and "The home is 11.3 x 5.65 m" in t
    assert hp.AI_STYLES[1] in t and t.endswith("fehér cserépkályha")
    assert "No text" in t
    plain = hp.image_prompt(ROOMS, 9, "x" * 1000, with_drawing=False)
    assert "attached drawing" not in plain and hp.AI_STYLES[0] in plain and plain.count("x" * hp.AI_NOTE_MAX) == 1


def test_daily_limit():
    assert hp.ai_left(None, "2026-12-03") == hp.AI_PER_DAY
    assert hp.ai_left({"day": "2026-12-03", "n": 2}, "2026-12-03") == hp.AI_PER_DAY - 2
    assert hp.ai_left({"day": "2026-12-02", "n": 5}, "2026-12-03") == hp.AI_PER_DAY
    assert hp.ai_left({"day": "2026-12-03", "n": 9}, "2026-12-03") == 0


class FakeStore:
    saved = None

    def __init__(self, hass, version, key):
        pass

    async def async_load(self):
        return FakeStore.saved

    async def async_save(self, data):
        FakeStore.saved = json.loads(json.dumps(data))


def _raw(f):
    while hasattr(f, "__wrapped__"):
        f = f.__wrapped__
    return f


def _call(f, hass, msg):
    out = {}
    conn = SimpleNamespace(send_result=lambda i, r: out.update(r=r), send_error=lambda i, c, m: out.update(e=(c, m)))
    asyncio.run(_raw(f)(hass, conn, {"id": 1, "style": 0, "note": "", **msg}))
    return out


def _hass(tmp_path, calls, features=7):
    host = SimpleNamespace(entry_id="E1", title="Boiler HC", data={}, options={"ai_task_entity": "ai_task.gemini"})
    st = SimpleNamespace(entity_id="ai_task.gemini", state="ok", attributes={"supported_features": features, "friendly_name": "Gemini"})

    async def job(f, *a):
        return f(*a)

    async def call(domain, service, data, blocking, return_response):
        att = data.get("attachments") or []
        calls.append({"service": f"{domain}.{service}", "data": data,
                      "ref_there": [Path(tmp_path / "media" / "hc_thermostat").glob("ai_ref_*.png")] and
                      any((tmp_path / "media" / "hc_thermostat").glob("ai_ref_*.png")), "att": att})
        return {"media_source_id": "media-source://ai_task/image/x.png"}
    return SimpleNamespace(data={}, config=SimpleNamespace(media_dirs={"local": str(tmp_path / "media")}, path=lambda *p: str(tmp_path.joinpath(*p))),
                           async_add_executor_job=job, services=SimpleNamespace(async_call=call),
                           states=SimpleNamespace(get=lambda e: st if e == "ai_task.gemini" else None, async_all=lambda d=None: [st]),
                           config_entries=SimpleNamespace(async_entries=lambda d=None: [host], async_get_entry=lambda i: host))


def test_ai_image_command(monkeypatch, tmp_path):
    monkeypatch.setattr(ha, "Store", FakeStore)
    FakeStore.saved = None
    monkeypatch.setattr(ha, "_members", lambda hass, host: hass.config_entries.async_entries())
    areas = {"konyha": "Konyha", "anna": "Anna szobája"}
    monkeypatch.setattr(ha.ar, "async_get", lambda hass: SimpleNamespace(
        async_get_area=lambda k: SimpleNamespace(name=areas[k]) if k in areas else None))

    async def image(hass, mid):
        return SimpleNamespace(content=PNG, mime_type="image/png")
    import homeassistant.components.media_source as ms
    monkeypatch.setattr(ms, "async_get_media_image", image, raising=False)
    calls = []
    hass = _hass(tmp_path, calls)
    ref = "data:image/png;base64," + base64.b64encode(PNG).decode()
    msg = {"host": "E1", "rooms": [{"key": "konyha", "state": "heated", "types": ["radiator", "bogus"], "rects": [[0, 0, 4, 4]]},
                                   {"key": "anna", "state": "heated", "rects": [[4, 0, 3, 4]]}], "style": 2, "note": "zöld", "ref": ref}
    r = _call(ha.ws_home_ai_image, hass, msg)
    assert r["r"]["url"].startswith("data:image/png;base64,") and r["r"]["left"] == hp.AI_PER_DAY - 1
    c = calls[0]
    assert c["service"] == "ai_task.generate_image" and c["data"]["entity_id"] == "ai_task.gemini"
    assert c["att"][0]["media_content_id"].startswith("media-source://media_source/local/hc_thermostat/ai_ref_") and c["ref_there"]
    text = c["data"]["instructions"]
    assert "kitchen 4 x 4 m" in text and "room 3 x 4 m" in text and "Anna" not in text and "bogus" not in text
    assert hp.AI_STYLES[2] in text and "zöld" in text
    assert not any((tmp_path / "media" / "hc_thermostat").glob("ai_ref_*.png"))  # the drawing is not kept
    for _ in range(hp.AI_PER_DAY - 1):
        assert "r" in _call(ha.ws_home_ai_image, hass, msg)
    assert _call(ha.ws_home_ai_image, hass, msg)["e"][0] == "limited"
    assert len(calls) == hp.AI_PER_DAY and list(FakeStore.saved.values())[0]["n"] == hp.AI_PER_DAY
    # a drawing that is no PNG, and an AI Task that cannot make pictures
    hass2 = _hass(tmp_path, [])
    assert _call(ha.ws_home_ai_image, hass2, {**msg, "host": "E2", "ref": "data:image/png;base64," + base64.b64encode(b"<svg>").decode()})["e"][0] == "invalid"
    hass3 = _hass(tmp_path, [], features=1)
    assert _call(ha.ws_home_ai_image, hass3, msg)["e"][0] == "not_supported"


def test_ai_failure_is_told(monkeypatch, tmp_path):
    monkeypatch.setattr(ha, "Store", FakeStore)
    FakeStore.saved = None
    monkeypatch.setattr(ha, "_members", lambda hass, host: hass.config_entries.async_entries())
    monkeypatch.setattr(ha.ar, "async_get", lambda hass: SimpleNamespace(async_get_area=lambda k: None))
    hass = _hass(tmp_path, [])

    async def boom(*a, **k):
        raise RuntimeError("quota exceeded")
    hass.services.async_call = boom
    r = _call(ha.ws_home_ai_image, hass, {"host": "E1", "rooms": [{"key": "a", "rects": [[0, 0, 3, 3]]}]})
    assert r["e"] == ("failed", "quota exceeded")


def test_ai_command_schema():
    msg = ha.ws_home_ai_image._ws_schema({"id": 4, "type": "hc_thermostat/home/ai_image", "host": "E1",
                                          "rooms": [{"key": "a", "rects": [[0, 0, 1, 1]]}]})
    assert msg["style"] == 0 and msg["note"] == ""


@needs_node
def test_reference_drawing():
    rooms = [{"key": "k", "rects": [[3.25, 0, 3.65, 4.4]]}, {"key": "n", "rects": [[6.8, 0, 4.5, 4.4]]}, {"key": "t", "rects": [[3.25, 4.45, 8.05, 1.2]]}]
    js = f"""
import {{ renderRef, planBox }} from "{(WWW / 'hc-floorplan.js').as_posix()}";
const r = renderRef({json.dumps(rooms)}, planBox({json.dumps(rooms)}));
console.log(JSON.stringify(r));
"""
    out = json.loads(subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert "<style>" in out["svg"] and "fp-lab" not in out["svg"] and "<title>" not in out["svg"]
    (bl, br, fr, fl) = out["corners"]
    assert bl[1] < br[1] < fr[1] and fl[0] < bl[0] < br[0]  # back-left on top, front-right lowest, front-left leftmost
    assert all(-0.01 <= v <= 1.01 for c in out["corners"] for v in c)


def test_setup_wired():
    home = (WWW / "hc-home-setup.js").read_text(encoding="utf-8")
    assert 'type: "hc_thermostat/home/ai_image"' in home and "FPM.renderRef(rooms, FPM.planBox(this._picRooms()), this._opsOut(), this.wall)" in home  # 0.101.0: + the openings
    assert "this._toPic(a.res.url, a.ref.corners" in home  # the AI picture starts with the drawing's corners
    assert "this.scan?.ai_image" in home and "left <= 0" in home
    hpy = (BASE / "home_ha.py").read_text(encoding="utf-8")
    assert '"ai_image": bool(ent)' in hpy
