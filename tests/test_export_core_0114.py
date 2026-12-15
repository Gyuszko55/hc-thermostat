"""0.114.0: the export core – an .xlsx without an extra package, CSV in a ZIP, the time grid."""

from datetime import datetime, timedelta, timezone
import io
import zipfile
import xml.dom.minidom

from custom_components.hc_thermostat.core import export as X

T0 = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)


def _sheets():
    return [X.Sheet("Helyiségek: Nappali/Konyha", ["Idő", "Nappali °C", "Kazán"],
                    [[T0, 21.5, True], [T0 + timedelta(minutes=5), None, False], [T0, "a<b & \"c\"", 1]]),
            X.Sheet("Helyiségek: Nappali/Konyha", ["x"], [[1]])]


def test_xlsx_is_a_valid_workbook():
    data = X.xlsx(_sheets(), timezone(timedelta(hours=1)))
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    assert "xl/workbook.xml" in names and "xl/worksheets/sheet2.xml" in names
    for n in names:
        if n.endswith(".xml") or n.endswith(".rels"):
            xml.dom.minidom.parseString(z.read(n))  # well-formed
    wb = z.read("xl/workbook.xml").decode()
    assert "Helyiségek  Nappali Konyha" in wb and "(2)" in wb  # cleaned, unique
    s1 = z.read("xl/worksheets/sheet1.xml").decode()
    assert "a&lt;b &amp; \"c\"" in s1 and 't="b"' in s1 and 's="2"' in s1


def test_xlsx_opens_with_openpyxl_if_present():
    try:
        import openpyxl
    except ImportError:
        return
    wb = openpyxl.load_workbook(io.BytesIO(X.xlsx(_sheets())))
    ws = wb.worksheets[0]
    assert ws["B2"].value == 21.5 and ws["A2"].value == datetime(2026, 12, 1, 0, 0)


def test_csv_zip_bom_semicolon():
    data, mime, ext = X.render(_sheets(), "csv", timezone.utc)
    assert mime == X.ZIP_MIME and ext == "zip"
    z = zipfile.ZipFile(io.BytesIO(data))
    assert len(z.namelist()) == 2
    text = z.read(z.namelist()[0]).decode("utf-8")
    assert text.startswith("﻿Idő;Nappali °C;Kazán")
    assert "2026-12-01 00:00:00;21.5;1" in text


def test_grid_carries_last_value_and_converts():
    series = {"a": [(T0 - timedelta(hours=1), "20.0"), (T0 + timedelta(minutes=2), "21")],
              "b": [(T0, "on"), (T0 + timedelta(minutes=1), "off")], "c": [(T0, "boost")]}
    rows = X.grid(series, ["a", "b", "c", "d"], T0, T0 + timedelta(minutes=3), 60)
    assert [r[1] for r in rows] == [20.0, 20.0, 21.0, 21.0]
    assert [r[2] for r in rows] == [1.0, 0.0, 0.0, 0.0]
    assert rows[0][3] == "boost" and rows[0][4] is None


def test_step_and_name():
    assert X.step_for(3600) == 60 and X.step_for(5 * 86400) == 300 and X.step_for(90 * 86400) == 3600
    assert X.file_name("Kazán HC", T0, T0 + timedelta(days=6), "xlsx") == "Kazán_HC_20261201-20261207.xlsx"
