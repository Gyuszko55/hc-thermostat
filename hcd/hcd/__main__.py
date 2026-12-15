"""hcd service: `python -m hcd --config /share/hcd/hcd.yaml`; a password hash for `users:`:
`python -m hcd hash-password`.

Every `step_s` seconds: poll Home Assistant and the Shelly relays, take the Zigbee2MQTT messages that came in, decide,
compare with the integration (shadow), save; in `mode: live` the relay output follows the decision. Modbus sources
are polled on their own (`poll_s`), the PLC watchdog ticks on its own (`every_s`). A web page on `web_port`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import datetime, timezone
import logging
from pathlib import Path
import signal
from zoneinfo import ZoneInfo

import aiohttp
from aiohttp import web

import hc_core
from hc_core.inputs import SampleTable
from hc_core.messages import explain

from . import __version__
from .auth import Auth, hash_password
from .compare import Comparison, ha_side
from .config import load
from .engine import Engine
from . import export as export_
from .feeds import HaFeed, ShellyRpcFeed, Z2mFeed
from .modbus import ModbusFeed, ModbusHub, Outputs, Probe
from .web import make_app

_LOGGER = logging.getLogger("hcd")


async def supervisor_mqtt(session: aiohttp.ClientSession) -> dict:
    """The MQTT broker's address and login from the Supervisor (an add-on with `services: [mqtt:need]`)."""
    token = os.environ.get("SUPERVISOR_TOKEN")
    async with session.get("http://supervisor/services/mqtt", headers={"Authorization": f"Bearer {token}"},
                           timeout=aiohttp.ClientTimeout(total=10)) as r:
        r.raise_for_status()
        d = (await r.json()).get("data") or {}
    return {"host": d.get("host"), "port": d.get("port") or 1883, "username": d.get("username"),
            "password": d.get("password")}


async def serve(config_path: str, web_host: str | None = None, web_allow: str | None = None) -> None:
    cfg = load(config_path)
    if web_host:  # the add-on listens for its ingress, and lets in only the Supervisor's proxy
        cfg.web_host = web_host
    if web_allow:
        cfg.web_allow = [a.strip() for a in web_allow.split(",") if a.strip()]
    tz = ZoneInfo(cfg.timezone)
    data = Path(cfg.data_dir)
    data.mkdir(parents=True, exist_ok=True)
    table = SampleTable()
    started = datetime.now(timezone.utc)
    engine = Engine(cfg.hc, table, data / "state.json", started)
    if engine.load():
        _LOGGER.info("state restored from %s", data / "state.json")
    elif cfg.seed_state and Path(cfg.seed_state).exists():
        engine.restore(json.loads(Path(cfg.seed_state).read_text(encoding="utf-8")))
        _LOGGER.info("state seeded from %s", cfg.seed_state)
    missing = sorted(engine.entities() - set(cfg.sources))
    if missing:
        _LOGGER.warning("no source for: %s – these read as unavailable", ", ".join(missing))
    if engine.unsupported:
        _LOGGER.warning("settings not handled by hcd yet: %s", ", ".join(engine.unsupported))
    comparison = Comparison(data / "compare.sqlite") if cfg.compare else None

    async with aiohttp.ClientSession() as session:
        if cfg.mqtt.get("host") == "supervisor":  # inside a Home Assistant add-on: the broker the Supervisor names
            cfg.mqtt.update(await supervisor_mqtt(session))
        ha = HaFeed(cfg, table, session) if (cfg.ha_url and cfg.ha_token) else None
        shelly = ShellyRpcFeed(cfg, table, session)
        z2m = Z2mFeed(cfg, table) if "z2m" in cfg.kinds() else None
        tasks = [asyncio.create_task(z2m.run())] if z2m else []
        hub = ModbusHub(cfg.modbus) if cfg.modbus else None
        mb_feed = ModbusFeed(cfg, table, hub) if hub else None
        outputs = Outputs(cfg, hub)
        probe = Probe(hub, cfg.modbus_probe_write) if hub else None
        if mb_feed:
            tasks.append(asyncio.create_task(mb_feed.run()))
        if outputs.watchdog:
            tasks.append(asyncio.create_task(outputs.run_watchdog()))
        learned = {"at": None, "ok": None, "error": None, "regulator": None}
        settings = {"at": None, "ok": None, "error": None, "changed": [], "changed_at": None}

        async def follow_learned() -> None:
            """the integration's learner state, from its entry's diagnostics; its regulator state too."""
            try:
                async with session.get(f"{cfg.ha_url}/api/diagnostics/config_entry/{cfg.learned_from}",
                                       headers={"Authorization": f"Bearer {cfg.ha_token}"},
                                       timeout=aiohttp.ClientTimeout(total=30)) as r:
                    r.raise_for_status()
                    diag = await r.json()
                sup = (((diag.get("data") or {}).get("info") or {}).get("state") or {})
                if cfg.follow_settings:  # the decision settings first – a rebuilt supervisor, then the learned
                    dd = diag.get("data") or {}
                    changed = engine.follow_settings({**(dd.get("data") or {}), **(dd.get("options") or {})},
                                                     cfg.settings_keep)
                    settings.update(at=datetime.now(timezone.utc).isoformat(), ok=True, error=None)
                    if changed:
                        settings.update(changed=changed, changed_at=settings["at"])
                        _LOGGER.info("settings taken from %s: %s", cfg.learned_from, ", ".join(changed))
                ok = engine.follow_learned(sup.get("learner") or {})
                reg = engine.follow_regulator(sup.get("regulator") or {})
                learned.update(at=datetime.now(timezone.utc).isoformat(), ok=ok, error=None if ok else "no learner state",
                               regulator=reg)
            except Exception as exc:  # noqa: BLE001 – a missed sync keeps the last values
                learned.update(at=datetime.now(timezone.utc).isoformat(), ok=False, error=type(exc).__name__)
                if cfg.follow_settings and settings["at"] != learned["at"]:
                    settings.update(at=learned["at"], ok=False, error=type(exc).__name__)
                _LOGGER.warning("learned values not taken from %s: %s", cfg.learned_from, exc)

        def status() -> dict:
            d = engine.last
            local_day = datetime.now(tz).date().isoformat()
            out = {
                "name": cfg.name, "version": __version__, "core": hc_core.__version__, "mode": cfg.mode,
                "started": started.isoformat(), "unsupported": engine.unsupported, "missing_sources": missing,
                "feeds": {"Home Assistant": bool(ha and ha.ok), **({"Zigbee2MQTT": z2m.connected} if z2m else {}),
                          **({f"Modbus {n}": st["connected"] for n, st in hub.status().items()} if hub else {})},
                "learned_from": ({"entry": cfg.learned_from, "every_s": cfg.learned_every_s, **learned}
                                 if cfg.learned_from else None),
                "settings_from": ({"entry": cfg.learned_from, "keep": list(cfg.settings_keep), **settings}
                                  if cfg.learned_from and cfg.follow_settings else None),
                "decision": None if d is None else {
                    "reason": d.reason.value, "output": d.output, "demand": round(d.demand * 100), "target": d.target,
                    "indoor": d.indoor, "outdoor": d.outdoor, "text_hu": explain(d, "hu"), "text_en": explain(d, "en"),
                    "at": d.now.isoformat()},
            }
            if hub or cfg.outputs:
                out["modbus"] = {"connections": hub.status() if hub else {},
                                 "values": mb_feed.values() if mb_feed else [], "outputs": outputs.status(),
                                 "probe_write": cfg.modbus_probe_write,
                                 "probe_writes": list(reversed(probe.writes)) if probe else []}
            if comparison:
                out["today"] = comparison.day_summary(local_day, cfg.step_s)
                out["recent"] = comparison.recent(60)
                days = [r[0] for r in comparison.db.execute("select distinct day from steps order by day desc limit 14")]
                out["days"] = [comparison.day_summary(x, cfg.step_s) for x in days]
                out["disagreements"] = comparison.disagreements(local_day, 200)
            return out

        def disagreements(day: str | None) -> list[dict]:
            if not comparison:
                return []
            return comparison.disagreements(day or datetime.now(tz).date().isoformat(), 2000)

        def export(start: str | None, end: str | None, fmt: str, me) -> tuple[bytes, str, str]:
            first, last = export_.period(start, end, datetime.now(tz).date())
            return export_.build(fmt, first, last, f"hcd_{cfg.name}", tz, name=cfg.name, version=__version__,
                                 core=hc_core.__version__, mode=cfg.mode, user=f"{me.name} ({me.role_name()})",
                                 comparison=comparison, step_s=cfg.step_s,
                                 modbus_values=mb_feed.values() if mb_feed else None,
                                 modbus_status=hub.status() if hub else None)

        auth = Auth(cfg.users)
        runner = web.AppRunner(make_app(status, disagreements, cfg.web_allow, auth=auth, export=export, probe=probe))
        await runner.setup()
        await web.TCPSite(runner, cfg.web_host, cfg.web_port).start()  # 127.0.0.1 unless told otherwise
        _LOGGER.info("hcd %s (hc-core %s) – %s, %s, page on %s:%d%s%s", __version__, hc_core.__version__,
                     cfg.name, cfg.mode, cfg.web_host, cfg.web_port,
                     f" (only {', '.join(cfg.web_allow)})" if cfg.web_allow else "",
                     f", {len(cfg.users)} user(s) log in" if cfg.users else "")

        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                loop.add_signal_handler(sig, stop.set)
            except NotImplementedError:
                pass
        next_learned = 0.0
        while not stop.is_set():
            if cfg.learned_from and loop.time() >= next_learned:
                await follow_learned()
                next_learned = loop.time() + cfg.learned_every_s
            if ha:
                await ha.poll()
            await shelly.poll()
            now = datetime.now(tz)
            ha_now = ha_side(ha.states, cfg.compare) if (ha and cfg.compare) else None
            if ha_now:
                engine.mirror_target(ha_now.get("preset"), ha_now.get("manual_target"), now)
            try:
                decision = engine.step(now)
            except Exception:
                _LOGGER.exception("decision failed")
            else:
                if comparison and ha_now:
                    comparison.record(now.astimezone(timezone.utc), now.date().isoformat(), decision, ha_now)
                await outputs.follow(bool(decision.output))  # live: the relay; shadow: listed only
            try:
                await asyncio.wait_for(stop.wait(), timeout=cfg.step_s)
            except asyncio.TimeoutError:
                pass
        engine.save()
        for t in tasks:
            t.cancel()
        if hub:
            hub.close()
        await runner.cleanup()


def hash_password_cli(stdin=None, out=None) -> int:
    """`python -m hcd hash-password`: the password from the terminal (asked twice) or one line of stdin; prints only
    the hash."""
    import getpass
    import sys
    stdin = stdin or sys.stdin
    out = out or sys.stdout
    if stdin.isatty():
        pw = getpass.getpass("Password: ")
        if pw != getpass.getpass("Again: "):
            print("the two differ", file=sys.stderr)
            return 1
    else:
        pw = stdin.readline().rstrip("\r\n")
    if len(pw) < 8:
        print("at least 8 characters", file=sys.stderr)
        return 1
    print(hash_password(pw), file=out)
    return 0


def main() -> None:
    import sys
    if sys.argv[1:2] == ["hash-password"]:
        raise SystemExit(hash_password_cli())
    ap = argparse.ArgumentParser(prog="hcd")
    ap.add_argument("--config", required=True)
    ap.add_argument("--log-level", default="INFO")
    ap.add_argument("--web-host", default=None, help="0.1.3: the page's address (default: the settings', 127.0.0.1)")
    ap.add_argument("--web-allow", default=None, help="0.1.3: comma-separated remote addresses let in")
    args = ap.parse_args()
    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(serve(args.config, args.web_host, args.web_allow))


if __name__ == "__main__":
    main()
