"""hcd's page (Home Assistant add-on ingress, or any browser on the LAN): the decision and the shadow comparison.

0.2.0: who asks decides what is shown (auth.py): ingress = the owner, others log in (`users:`); every route needs a
capability (core.roles): the page and the API VIEW, the export EXPORT, the Modbus write probe WRITE_TEST. A
resident gets a small page (temperature, target, decision) only.
"""

from __future__ import annotations

import html
import json
import logging
from typing import Any, Callable
from urllib.parse import quote

from aiohttp import web

from hc_core import roles

from .auth import COOKIE, INGRESS, SESSION_S, Auth, Ident

_LOGGER = logging.getLogger(__name__)

PAGE = """<!doctype html><html lang="hu"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>hcd</title><style>
:root{--bg:#f5f6f4;--fg:#1b1f1d;--soft:#56605b;--line:#cdd3ce;--panel:#e9ece8;--ok:#3d7547;--bad:#b4462a}
@media (prefers-color-scheme:dark){:root{--bg:#141816;--fg:#e8ece9;--soft:#a5b0aa;--line:#34403a;--panel:#1d2320;--ok:#84c48f;--bad:#e98a68}}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,sans-serif;padding:16px}
h1{font-size:1.2rem;margin:0 0 .2rem}.muted{color:var(--soft)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin:12px 0}
.tile{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:10px}
.tile b{display:block;font-size:1.3rem;font-variant-numeric:tabular-nums}
table{border-collapse:collapse;width:100%;font-size:.85rem}th,td{border:1px solid var(--line);padding:4px 6px;text-align:left}
th{background:var(--panel)}.scroll{overflow-x:auto}.bad{color:var(--bad)}.ok{color:var(--ok)}
.me{float:right;text-align:right}form.inline{display:flex;flex-wrap:wrap;gap:8px;align-items:end;margin:8px 0}
input,select,button{font:inherit;padding:4px 6px}label{display:flex;flex-direction:column;font-size:.85rem}
</style></head><body>__BODY__<script>(function r(){setTimeout(function(){var a=document.activeElement;
if(a&&a.closest&&a.closest('form'))return r();location.reload()},60000)})()</script></body></html>"""

LOGIN = """<!doctype html><html lang="hu"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>hcd – bejelentkezés</title><style>
:root{--bg:#f5f6f4;--fg:#1b1f1d;--line:#cdd3ce;--panel:#e9ece8;--bad:#b4462a}
@media (prefers-color-scheme:dark){:root{--bg:#141816;--fg:#e8ece9;--line:#34403a;--panel:#1d2320;--bad:#e98a68}}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,sans-serif;padding:16px}
form{max-width:320px;margin:10vh auto;background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:16px}
label{display:block;margin:8px 0}input{width:100%;box-sizing:border-box;font:inherit;padding:6px}
button{font:inherit;padding:6px 14px;margin-top:8px}.bad{color:var(--bad)}
</style></head><body><form method="post" action="login"><h1>hcd – bejelentkezés</h1>__MSG__
<label>Név<input name="name" autocomplete="username" required autofocus></label>
<label>Jelszó<input name="password" type="password" autocomplete="current-password" required></label>
<button type="submit">Belépés</button></form></body></html>"""

LOGIN_MSG = {"bad": "Hibás név vagy jelszó.", "locked": "Túl sok sikertelen próbálkozás – próbáld újra 5 perc múlva.",
             "ended": "A hozzáférésed lejárt."}


def _fmt(v: Any) -> str:
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:.1f}"
    return html.escape(str(v))


def _me_bar(me: Ident | None) -> str:
    if me is None:
        return ""
    out = f"<div class='me muted'>Bejelentkezve: <b>{html.escape(me.name)}</b> ({html.escape(me.role_name())})"
    if me.via == "login":
        out += " · <a href='logout'>Kilépés</a>"
    return out + "</div>"


def _export_form() -> str:
    return ("<h2>Export</h2><form class='inline' method='get' action='api/export'>"
            "<label>Kezdet<input type='date' name='start'></label><label>Vége<input type='date' name='end'></label>"
            "<label>Formátum<select name='format'><option value='xlsx'>Excel (.xlsx)</option>"
            "<option value='csv'>CSV (.zip)</option></select></label><button type='submit'>Export</button></form>"
            "<div class='muted'>Üresen hagyva: az utolsó 7 nap; legfeljebb 366 nap.</div>")


def render_resident(status: dict[str, Any], me: Ident | None = None) -> str:
    """a resident's page: the temperature, the target and the decision, no details"""
    d = status.get("decision") or {}
    tiles = [("Bent", d.get("indoor")), ("Cél", d.get("target")), ("Fűtés", "BE" if d.get("output") else "KI")]
    body = [_me_bar(me), f"<h1>{html.escape(status.get('name', ''))}</h1>",
            "<div class='grid'>" + "".join(f"<div class='tile'><span class='muted'>{html.escape(k)}</span><b>{_fmt(v)}</b>"
                                           "</div>" for k, v in tiles) + "</div>",
            f"<p>{html.escape(d.get('text_hu') or '')}</p>"]
    return PAGE.replace("__BODY__", "\n".join(body))


def _modbus_html(mb: dict[str, Any]) -> list[str]:
    out = ["<h2>Modbus</h2><div class='scroll'><table><tr><th>kapcsolat</th><th>cím</th><th>kapcsolódva</th>"
           "<th>utolsó jó</th><th>hibák</th><th>utolsó hiba</th></tr>"]
    for name, c in (mb.get("connections") or {}).items():
        out.append(f"<tr><td>{_fmt(name)}</td><td>{_fmt(c.get('where'))}</td>"
                   f"<td class='{'ok' if c.get('connected') else 'bad'}'>{'igen' if c.get('connected') else 'nem'}</td>"
                   f"<td>{_fmt(c.get('last_ok'))}</td><td>{_fmt(c.get('errors'))}</td><td>{_fmt(c.get('last_error'))}</td></tr>")
    out.append("</table></div>")
    values = mb.get("values") or []
    if values:
        out.append("<div class='scroll'><table><tr><th>forrás</th><th>kapcsolat</th><th>tábla / cím</th><th>érték</th></tr>")
        for v in values:
            out.append(f"<tr><td>{_fmt(v['entity_id'])}</td><td>{_fmt(v['conn'])} / {_fmt(v['unit'])}</td>"
                       f"<td>{_fmt(v['table'])} {_fmt(v['address'])}</td>"
                       f"<td>{_fmt(v['state'])} {_fmt(v.get('unit_of_measurement') or '')}</td></tr>")
        out.append("</table></div>")
    outs = mb.get("outputs") or {}
    lines = outs.get("would_write") if outs.get("mode") != "live" else outs.get("writes")
    if lines:
        title = "Írná (árnyék mód – nem küldi el)" if outs.get("mode") != "live" else "Írások"
        out.append(f"<h3>{title}</h3><div class='scroll'><table><tr><th>idő (UTC)</th><th>kimenet</th><th>cél</th>"
                   "<th>érték</th><th>miért</th></tr>")
        for w in lines[:20]:
            out.append(f"<tr class='{'bad' if w.get('error') else ''}'><td>{_fmt(str(w['at'])[11:19])}</td>"
                       f"<td>{_fmt(w['output'])}</td><td>{_fmt(w['conn'])} {_fmt(w['table'])} {_fmt(w['address'])}</td>"
                       f"<td>{_fmt(w['value'])}</td><td>{_fmt(w.get('error') or w['why'])}</td></tr>")
        out.append("</table></div>")
    return out


def render(status: dict[str, Any], me: Ident | None = None) -> str:
    d = status.get("decision") or {}
    today = status.get("today") or {}
    tiles = [
        ("Döntés (hcd)", d.get("reason")), ("Kimenet (hcd)", "BE" if d.get("output") else "KI"),
        ("Cél", d.get("target")), ("Bent", d.get("indoor")), ("Kint", d.get("outdoor")),
        ("Döntés egyezés ma", f"{today.get('reason_agree_pct', '–')} %"),
        ("Kimenet egyezés ma", f"{today.get('output_agree_pct', '–')} %"),
        ("Égés ma hcd / HA", f"{_fmt(today.get('hcd_burn_min'))} / {_fmt(today.get('ha_burn_min'))} perc"),
    ]
    mode = "éles mód (kapcsol)" if status.get("mode") == "live" else "árnyék mód (nem kapcsol)"
    body = [_me_bar(me), f"<h1>hcd – {html.escape(status.get('name', ''))}</h1>",
            f"<div class='muted'>v{html.escape(status.get('version', ''))} · hc-core {html.escape(status.get('core', ''))} · "
            f"{mode} · {html.escape(d.get('text_hu') or '')}</div>",
            "<div class='grid'>" + "".join(f"<div class='tile'><span class='muted'>{html.escape(k)}</span><b>{_fmt(v)}</b></div>"
                                           for k, v in tiles) + "</div>"]
    feeds = status.get("feeds") or {}
    body.append("<p class='muted'>Források: " + ", ".join(f"{html.escape(k)}: {'✔' if v else '✖'}" for k, v in feeds.items())
                + (f" · nem támogatott beállítás: {html.escape(', '.join(status['unsupported']))}" if status.get("unsupported") else "")
                + "</p>")
    rows = status.get("recent") or []
    body.append("<h2>Utolsó lépések</h2><div class='scroll'><table><tr><th>idő (UTC)</th><th>hcd</th><th>HA</th>"
                "<th>hcd ki/be</th><th>HA relé</th><th>hcd igény</th><th>HA igény</th><th>cél hcd/HA</th></tr>")
    for r in rows[:40]:
        same = r["hcd_reason"] == r["ha_reason"] and r["hcd_output"] == r["ha_relay"]
        body.append(f"<tr class='{'' if same else 'bad'}'><td>{_fmt(r['ts'][11:19])}</td><td>{_fmt(r['hcd_reason'])}</td>"
                    f"<td>{_fmt(r['ha_reason'])}</td><td>{_fmt(r['hcd_output'])}</td><td>{_fmt(r['ha_relay'])}</td>"
                    f"<td>{_fmt(r['hcd_demand'])}</td><td>{_fmt(r['ha_demand'])}</td>"
                    f"<td>{_fmt(r['hcd_target'])} / {_fmt(r['ha_target'])}</td></tr>")
    body.append("</table></div>")
    days = status.get("days") or []
    if days:
        body.append("<h2>Napok</h2><div class='scroll'><table><tr><th>nap</th><th>lépés</th><th>döntés egyezés</th>"
                    "<th>kimenet egyezés</th><th>égés hcd</th><th>égés HA</th><th>eltérés</th></tr>")
        for s in days:
            body.append(f"<tr><td>{_fmt(s['day'])}</td><td>{_fmt(s.get('steps'))}</td><td>{_fmt(s.get('reason_agree_pct'))} %</td>"
                        f"<td>{_fmt(s.get('output_agree_pct'))} %</td><td>{_fmt(s.get('hcd_burn_min'))}</td>"
                        f"<td>{_fmt(s.get('ha_burn_min'))}</td><td>{_fmt(s.get('burn_diff_pct'))} %</td></tr>")
        body.append("</table></div>")
    if status.get("modbus"):
        body += _modbus_html(status["modbus"])
    if me is not None and me.can(roles.EXPORT):
        body.append(_export_form())
    return PAGE.replace("__BODY__", "\n".join(body))


def _ip(text: str) -> str | None:
    """An address in one form (an IPv4-mapped IPv6 address as IPv4); None when it is not an address."""
    import ipaddress
    try:
        ip = ipaddress.ip_address(text.split("%", 1)[0])
    except ValueError:
        return None
    mapped = getattr(ip, "ipv4_mapped", None)
    return str(mapped or ip)


def _json(data: Any, status: int = 200) -> web.Response:
    return web.Response(text=json.dumps(data, default=str), content_type="application/json", status=status)


def _attachment(name: str) -> str:
    ascii_name = name.encode("ascii", "replace").decode("ascii").replace("?", "_").replace('"', "_")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"


ExportFn = Callable[[str | None, str | None, str, Ident], tuple[bytes, str, str]]


def make_app(status: Callable[[], dict[str, Any]],
             disagreements: Callable[[str | None], list[dict[str, Any]]] | None = None,
             allow: list[str] | None = None, *, auth: Auth | None = None, export: ExportFn | None = None,
             probe: Any = None) -> web.Application:
    """allow: when given, only these remote addresses get an answer (the add-on: the Supervisor's ingress
    proxy, 172.30.32.2), before any login. auth: who is who (no users: the allowed addresses read as "service").
    export(start, end, format, who) -> (content, MIME, file name). probe: the Modbus probe (modbus.Probe)."""
    auth = auth or Auth()

    def who(request) -> Ident | None:
        return auth.identify(_ip(request.remote or ""), request.headers, request.cookies)

    def gate(request, cap: str | None, api: bool = True) -> Ident | web.StreamResponse:
        me = who(request)
        if me is None:
            if api:
                return _json({"error": "login required"}, 401)
            raise web.HTTPFound("login")
        if cap is not None and not me.can(cap):
            return _json({"error": "forbidden", "role": me.role}, 403) if api else \
                web.Response(status=403, text="Nincs jogosultságod ehhez az oldalhoz.")
        return me

    async def page(request):
        me = gate(request, None, api=False)
        if not isinstance(me, Ident):
            return me
        if me.can(roles.VIEW):
            return web.Response(text=render(status(), me), content_type="text/html")
        if me.role == roles.RESIDENT:
            return web.Response(text=render_resident(status(), me), content_type="text/html")
        return web.Response(status=403, text="Nincs jogosultságod ehhez az oldalhoz.")

    async def api(request):
        me = gate(request, roles.VIEW)
        return me if not isinstance(me, Ident) else _json(status())

    async def api_me(request):
        me = gate(request, None)
        if not isinstance(me, Ident):
            return me
        return _json({"name": me.name, "role": me.role, "role_name": me.role_name(), "via": me.via,
                      "can": me.caps()})

    async def diff(request):
        """The steps where hcd and the integration differ (reason or output): `?day=YYYY-MM-DD`, today by default."""
        me = gate(request, roles.VIEW)
        if not isinstance(me, Ident):
            return me
        day = request.query.get("day")
        rows = disagreements(day) if disagreements else []
        return _json(rows)

    async def do_export(request):
        me = gate(request, roles.EXPORT)
        if not isinstance(me, Ident):
            return me
        if export is None:
            return _json({"error": "no export here"}, 404)
        fmt = request.query.get("format") or "xlsx"
        if fmt not in ("xlsx", "csv"):
            return _json({"error": "format: xlsx or csv"}, 400)
        try:
            data, mime, name = export(request.query.get("start") or None, request.query.get("end") or None, fmt, me)
        except ValueError as exc:
            return _json({"error": str(exc)}, 400)
        _LOGGER.info("export by %s (%s): %s", me.name, me.role, name)
        return web.Response(body=data, content_type=mime, headers={"Content-Disposition": _attachment(name)})

    async def modbus_read(request):
        me = gate(request, roles.VIEW)
        if not isinstance(me, Ident):
            return me
        if probe is None:
            return _json({"error": "no Modbus connections"}, 404)
        from .modbus import ModbusError
        try:
            return _json(await probe.read(dict(request.query)))
        except ValueError as exc:
            return _json({"error": str(exc)}, 400)
        except ModbusError as exc:
            return _json({"error": str(exc)}, 502)

    async def modbus_write(request):
        me = gate(request, roles.WRITE_TEST)
        if not isinstance(me, Ident):
            return me
        if probe is None:
            return _json({"error": "no Modbus connections"}, 404)
        if request.content_type != "application/json":  # no cross-site form can send JSON without a preflight
            return _json({"error": "send JSON"}, 415)
        try:
            body = await request.json()
        except ValueError:
            return _json({"error": "send JSON"}, 400)
        if not isinstance(body, dict):
            return _json({"error": "send a JSON object"}, 400)
        from .modbus import ModbusError
        try:
            return _json(await probe.write(body, me.name))
        except PermissionError as exc:
            return _json({"error": str(exc)}, 403)
        except ValueError as exc:
            return _json({"error": str(exc)}, 400)
        except ModbusError as exc:
            return _json({"error": str(exc)}, 502)

    def login_page(msg: str | None = None, status_code: int = 200) -> web.Response:
        text = LOGIN.replace("__MSG__", f"<p class='bad'>{html.escape(LOGIN_MSG[msg])}</p>" if msg else "")
        return web.Response(text=text, content_type="text/html", status=status_code)

    async def login_get(request):
        if not auth.logins or who(request) is not None:
            raise web.HTTPFound("./")
        return login_page()

    async def login_post(request):
        if not auth.logins or _ip(request.remote or "") == INGRESS:
            raise web.HTTPFound("./")
        form = await request.post()
        token, why = auth.login(str(form.get("name") or ""), str(form.get("password") or ""), _ip(request.remote or ""))
        if token is None:
            return login_page(why, {"bad": 401, "locked": 429, "ended": 403}[why])
        resp = web.HTTPFound("./")
        resp.set_cookie(COOKIE, token, max_age=SESSION_S, path="/", httponly=True, samesite="Strict",
                        secure=bool(request.secure))
        raise resp

    async def logout(request):
        auth.logout(request.cookies.get(COOKIE))
        resp = web.HTTPFound("login")
        resp.del_cookie(COOKIE, path="/")
        raise resp

    allowed = [str(a).strip() for a in (allow or ()) if str(a).strip()]
    resolved: dict[str, tuple[float | None, set[str]]] = {}  # a host name -> (when, its addresses)

    async def addresses() -> set[str]:
        """The allowed addresses; a host name (another add-on, e.g. `local-xyz`) is resolved, kept for 5 minutes –
        a container's address may change when it restarts."""
        import asyncio
        import socket
        import time
        out: set[str] = set()
        loop = asyncio.get_running_loop()
        for a in allowed:
            if _ip(a) is not None:
                out.add(_ip(a))
                continue
            when, ips = resolved.get(a, (None, set()))
            # never resolved yet -> resolve now (monotonic() is the uptime: it can be below 300 s after a boot)
            if when is None or time.monotonic() - when > 300:
                try:
                    infos = await loop.getaddrinfo(a, None, type=socket.SOCK_STREAM)
                    ips = {_ip(i[4][0]) for i in infos} - {None}
                except OSError:
                    ips = set()
                resolved[a] = (time.monotonic(), ips)
            out |= ips
        return out

    @web.middleware
    async def only_allowed(request, handler):
        if allowed and _ip(request.remote or "") not in await addresses():
            return web.Response(status=403, text="forbidden")
        return await handler(request)

    app = web.Application(middlewares=[only_allowed])
    app.router.add_get("/", page)
    app.router.add_get("/login", login_get)
    app.router.add_post("/login", login_post)
    app.router.add_get("/logout", logout)
    app.router.add_get("/api/me", api_me)
    app.router.add_get("/api/status", api)
    app.router.add_get("/api/disagreements", diff)
    app.router.add_get("/api/export", do_export)
    app.router.add_get("/api/modbus/read", modbus_read)
    app.router.add_post("/api/modbus/write", modbus_write)
    return app
