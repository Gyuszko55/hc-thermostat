"""The one-click export: sheets of rows as an Excel workbook (.xlsx) or a ZIP of CSV files – no extra package.

A sheet is a title, a header and rows; a cell is a number, a text, a bool, a datetime, or None (empty).
Shared by the Home Assistant integration (from the recorder) and hcd (from its own SQLite).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
import io
import re
from typing import Any, Iterable, Sequence
from xml.sax.saxutils import escape
import zipfile

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ZIP_MIME = "application/zip"
FORMATS = ("xlsx", "csv")
MAX_ROWS = 1_048_575  # Excel's sheet limit, less the header


@dataclass
class Sheet:
    title: str
    header: list[str]
    rows: list[list[Any]] = field(default_factory=list)
    widths: dict[int, float] = field(default_factory=dict)  # column index → width in characters


def _plain(v: Any, tz=None) -> Any:
    if isinstance(v, datetime):
        if v.tzinfo is not None and tz is not None:
            v = v.astimezone(tz)
        return v.replace(tzinfo=None)
    return v


def safe_title(title: str, used: set[str]) -> str:
    """An Excel sheet name: ≤31 characters, none of []:*?/\\, unique in the workbook."""
    base = re.sub(r"[\[\]:*?/\\]", " ", title).strip() or "Sheet"
    base = base[:31]
    name, n = base, 2
    while name.lower() in used:
        suffix = f" ({n})"
        name = base[: 31 - len(suffix)] + suffix
        n += 1
    used.add(name.lower())
    return name


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


_EPOCH = datetime(1899, 12, 30)


def _cell(ref: str, v: Any, style_date: int) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, bool):
        return f'<c r="{ref}" t="b"><v>{int(v)}</v></c>'
    if isinstance(v, datetime):
        serial = (v - _EPOCH).total_seconds() / 86400.0
        return f'<c r="{ref}" s="{style_date}"><v>{serial:.8f}</v></c>'
    if isinstance(v, (int, float)):
        if v != v or v in (float("inf"), float("-inf")):  # NaN, infinite
            return ""
        return f'<c r="{ref}"><v>{v}</v></c>'
    text = escape(str(v)).replace("\n", "&#10;")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def _sheet_xml(sheet: Sheet, tz) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
           '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
           'state="frozen"/></sheetView></sheetViews>']
    cols = []
    for i, h in enumerate(sheet.header):
        w = sheet.widths.get(i) or max(10.0, min(48.0, len(str(h)) * 1.1 + 2))
        cols.append(f'<col min="{i + 1}" max="{i + 1}" width="{w:.1f}" customWidth="1"/>')
    if cols:
        out.append("<cols>" + "".join(cols) + "</cols>")
    out.append("<sheetData>")
    head = "".join(f'<c r="{_col(i)}1" t="inlineStr" s="1"><is><t>{escape(str(h))}</t></is></c>'
                   for i, h in enumerate(sheet.header))
    out.append(f'<row r="1">{head}</row>')
    for n, row in enumerate(sheet.rows[:MAX_ROWS], start=2):
        cells = "".join(_cell(f"{_col(i)}{n}", _plain(v, tz), 2) for i, v in enumerate(row))
        out.append(f'<row r="{n}">{cells}</row>')
    out.append("</sheetData></worksheet>")
    return "".join(out)


_STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           '<numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy-mm-dd hh:mm"/></numFmts>'
           '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
           '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
           '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/>'
           '</fill></fills><borders count="1"><border/></borders>'
           '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
           '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
           '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
           '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
           '</styleSheet>')


def xlsx(sheets: Sequence[Sheet], tz=None) -> bytes:
    """The sheets as an .xlsx workbook. Times shown in `tz` (aware datetimes converted, naive ones kept)."""
    used: set[str] = set()
    titles = [safe_title(s.title, used) for s in sheets] or ["Sheet"]
    sheets = list(sheets) or [Sheet("Sheet", [])]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                   'spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                   'spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" ContentType="application/'
                             f'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(len(sheets)))
                   + "</Types>")
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                   'officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{escape(t, {chr(34): "&quot;"})}" sheetId="{i + 1}" r:id="rId{i + 1}"/>'
                             for i, t in enumerate(titles))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/'
                             f'2006/relationships/worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
                             for i in range(len(sheets)))
                   + f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/'
                     f'2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", _STYLES)
        for i, s in enumerate(sheets):
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", _sheet_xml(s, tz))
    return buf.getvalue()


def _csv_value(v: Any, tz) -> Any:
    v = _plain(v, tz)
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, bool):
        return int(v)
    return "" if v is None else v


def csv_zip(sheets: Sequence[Sheet], tz=None) -> bytes:
    """One CSV a sheet (UTF-8 with BOM, so Excel shows the accents; `;` – the Hungarian Excel's separator; decimal
    point as is), zipped."""
    used: set[str] = set()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for s in sheets:
            name = re.sub(r"[^\w\- ]", "_", safe_title(s.title, used)).strip() or "sheet"
            text = io.StringIO()
            w = csv.writer(text, delimiter=";", lineterminator="\r\n")
            w.writerow(s.header)
            for row in s.rows:
                w.writerow([_csv_value(v, tz) for v in row])
            z.writestr(f"{name}.csv", "﻿" + text.getvalue())
    return buf.getvalue()


def render(sheets: Sequence[Sheet], fmt: str, tz=None) -> tuple[bytes, str, str]:
    """(content, MIME type, file extension)."""
    if fmt == "xlsx":
        return xlsx(sheets, tz), XLSX_MIME, "xlsx"
    if fmt == "csv":
        return csv_zip(sheets, tz), ZIP_MIME, "zip"
    raise ValueError(f"unknown format {fmt!r} (one of {', '.join(FORMATS)})")


def file_name(stem: str, start: datetime, end: datetime, ext: str) -> str:
    stem = re.sub(r"[^\w\-]+", "_", stem, flags=re.UNICODE).strip("_") or "hc"
    return f"{stem}_{start:%Y%m%d}-{end:%Y%m%d}.{ext}"


# --- time grid ---------------------------------------------------------------------------------------------------
def step_for(span_s: float) -> int:
    """Seconds between rows of the detailed sheet: dense for a short period, coarser for a long one."""
    if span_s <= 2 * 86400:
        return 60
    if span_s <= 8 * 86400:
        return 300
    if span_s <= 32 * 86400:
        return 900
    return 3600


def numeric(v: Any) -> float | None:
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    if v in ("on", "heat", "heating", "true", "True"):
        return 1.0
    if v in ("off", "idle", "false", "False"):
        return 0.0
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def grid(series: dict[str, list[tuple[datetime, Any]]], columns: Sequence[str], start: datetime, end: datetime,
         step_s: int) -> list[list[Any]]:
    """A wide table: one row every `step_s`, each column the last value at or before the row's time (a numeric
    one as a number, an on/off as 1/0, anything else as text). `series[col]`: (time, value) sorted by time; a value
    from before `start` carries in."""
    rows: list[list[Any]] = []
    idx = {c: 0 for c in columns}
    last: dict[str, Any] = {c: None for c in columns}
    t = start
    from datetime import timedelta
    step = timedelta(seconds=step_s)
    while t <= end and len(rows) < MAX_ROWS:
        row: list[Any] = [t]
        for c in columns:
            pts = series.get(c) or []
            i = idx[c]
            while i < len(pts) and pts[i][0] <= t:
                last[c] = pts[i][1]
                i += 1
            idx[c] = i
            v = last[c]
            n = numeric(v)
            row.append(n if n is not None else (None if v in (None, "unknown", "unavailable") else str(v)))
        rows.append(row)
        t += step
    return rows


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def info_sheet(title: str, pairs: Iterable[tuple[str, Any]]) -> Sheet:
    return Sheet(title, ["", ""], [[k, v] for k, v in pairs], widths={0: 28, 1: 60})
