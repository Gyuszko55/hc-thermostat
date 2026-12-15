"""hcd's one-click export (0.2.0): its own data – the shadow comparison's steps and days, the Modbus values – as an
.xlsx workbook or a ZIP of CSV files, written by the shared core.export."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from hc_core import export as X

MAX_DAYS = 366
DEFAULT_DAYS = 7


def period(start: str | None, end: str | None, today: date) -> tuple[date, date]:
    """The asked local days (inclusive); the last 7 days by default. ValueError for a bad or too long one."""
    try:
        last = date.fromisoformat(end) if end else today
        first = date.fromisoformat(start) if start else last - timedelta(days=DEFAULT_DAYS - 1)
    except ValueError:
        raise ValueError("dates as YYYY-MM-DD") from None
    if first > last:
        raise ValueError("the start is after the end")
    if (last - first).days + 1 > MAX_DAYS:
        raise ValueError(f"at most {MAX_DAYS} days")
    return first, last


def _ts(text: str) -> datetime | None:
    try:
        when = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _yn(v: Any) -> Any:
    return None if v is None else bool(v)


def sheets(*, name: str, version: str, core: str, mode: str, user: str, first: date, last: date, tz,
           comparison=None, step_s: float = 60.0, modbus_values: list[dict[str, Any]] | None = None,
           modbus_status: dict[str, dict[str, Any]] | None = None) -> list[X.Sheet]:
    now = datetime.now(tz)
    out = [X.info_sheet("Összefoglaló", [
        ("Név", name), ("Időszak", f"{first.isoformat()} – {last.isoformat()}"),
        ("Exportálva", now.strftime("%Y-%m-%d %H:%M")), ("hcd verzió", version), ("hc-core verzió", core),
        ("Mód", "éles (kapcsol)" if mode == "live" else "árnyék (nem kapcsol)"), ("Felhasználó", user),
        ("Időzóna", str(getattr(tz, "key", tz)))])]
    steps = X.Sheet("Lépések", ["Idő", "Nap", "hcd döntés", "HA döntés", "hcd kimenet", "HA relé", "hcd igény %",
                                "HA igény %", "hcd cél °C", "HA cél °C", "hcd bent °C", "HA bent °C", "Egyezik"],
                    widths={0: 18, 2: 18, 3: 18})
    daily = X.Sheet("Napi összevetés", ["Nap", "Lépések", "Égés hcd (perc)", "Égés HA (perc)", "Égés eltérés %",
                                        "Döntés egyezés %", "Kimenet egyezés %", "Cél egyezés %"])
    if comparison is not None:
        a, b = first.isoformat(), last.isoformat()
        for r in comparison.steps_between(a, b):
            same = None if r["ha_reason"] is None else (r["hcd_reason"] == r["ha_reason"]
                                                        and (r["ha_relay"] is None or r["hcd_output"] == r["ha_relay"]))
            steps.rows.append([_ts(r["ts"]), r["day"], r["hcd_reason"], r["ha_reason"], _yn(r["hcd_output"]),
                               _yn(r["ha_relay"]), r["hcd_demand"], r["ha_demand"], r["hcd_target"], r["ha_target"],
                               r["hcd_indoor"], r["ha_indoor"], same])
        for day in comparison.days_between(a, b):
            s = comparison.day_summary(day, step_s)
            daily.rows.append([day, s.get("steps"), s.get("hcd_burn_min"), s.get("ha_burn_min"),
                               s.get("burn_diff_pct"), s.get("reason_agree_pct"), s.get("output_agree_pct"),
                               s.get("target_agree_pct")])
    out += [steps, daily]
    if modbus_values:
        mb = X.Sheet("Modbus", ["Forrás", "Kapcsolat", "Egység", "Tábla", "Cím", "Típus", "Érték", "Mértékegység",
                                "Frissítve"], widths={0: 30})
        for v in modbus_values:
            state = v["state"]
            n = X.numeric(state) if state not in ("on", "off") else None  # a number as a number, on/off as text
            mb.rows.append([v["entity_id"], v["conn"], v["unit"], v["table"], v["address"], v.get("type"),
                            state if n is None else n, v.get("unit_of_measurement"),
                            _ts(v["at"]) if v.get("at") else None])
        mb.rows.append([])
        mb.rows.append(["Kapcsolat", "Típus", "Cím", "Kapcsolódva", "Utolsó jó olvasás", "Hibák", "Utolsó hiba"])
        for name_, st in (modbus_status or {}).items():
            mb.rows.append([name_, st.get("type"), st.get("where"), "igen" if st.get("connected") else "nem",
                            _ts(st["last_ok"]) if st.get("last_ok") else None, st.get("errors"), st.get("last_error")])
        out.append(mb)
    return out


def build(fmt: str, first: date, last: date, stem: str, tz, **kw) -> tuple[bytes, str, str]:
    """(content, MIME type, file name)"""
    data, mime, ext = X.render(sheets(first=first, last=last, tz=tz, **kw), fmt, tz)
    return data, mime, X.file_name(stem, datetime(first.year, first.month, first.day),
                                   datetime(last.year, last.month, last.day), ext)
