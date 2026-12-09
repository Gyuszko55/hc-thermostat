"""0.106.0 (M4c): the attribute contract – the attribute keys of every HC entity in a running Home Assistant. Other
cards (the dial card, the dashboards' own cards) read these; a version must not lose one.

    python tools/attr_contract.py snap FILE    # write {entity_id: [keys]} (HA_URL, HA_TOKEN)
    python tools/attr_contract.py check FILE   # exit 1 when a key or an entity of FILE is gone (new ones are fine)
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

import aiohttp


async def _keys() -> dict[str, list[str]]:
    url, tok = os.environ["HA_URL"].rstrip("/"), os.environ["HA_TOKEN"]
    async with aiohttp.ClientSession() as s:
        async with s.ws_connect(url.replace("http", "ws", 1) + "/api/websocket") as w:
            await w.receive_json()
            await w.send_json({"type": "auth", "access_token": tok})
            await w.receive_json()
            await w.send_json({"id": 1, "type": "config/entity_registry/list"})
            reg = (await w.receive_json())["result"]
        ids = {e["entity_id"] for e in reg if e.get("platform") == "hc_thermostat" and not e.get("disabled_by")}
        async with s.get(f"{url}/api/states", headers={"Authorization": f"Bearer {tok}"}) as r:
            states = await r.json()
    return {st["entity_id"]: sorted(st.get("attributes") or {}) for st in states if st["entity_id"] in ids}


def main(argv: list[str]) -> int:
    what, path = argv[0], argv[1]
    now = asyncio.run(_keys())
    if what == "snap":
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(now, fh, indent=1, sort_keys=True)
        print(f"{len(now)} entities")
        return 0
    with open(path, encoding="utf-8") as fh:
        before = json.load(fh)
    bad = 0
    for eid, keys in sorted(before.items()):
        if eid not in now:
            print(f"GONE {eid}")
            bad += 1
            continue
        lost = sorted(set(keys) - set(now[eid]))
        if lost:
            print(f"LOST {eid}: {', '.join(lost)}")
            bad += 1
    print(f"{len(before)} entities checked, {bad} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
