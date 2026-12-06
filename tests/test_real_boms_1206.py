"""BOM shapes from a sweep of real open-source hardware projects by kind of board (2026-12-06). The BOMs here are
written for the test, in the same layout as the real exports. Plain functions, no pytest needed:
python3 -m tests.run_all test_real_boms_1206"""
from ecadlib import bom_triage as BT
from tests.fixtures_lite import lite

# KiCad's bom2grouped_html script: a page with one table, <th> header cells.
KICAD_HTML = """
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>KiCad BOM Example 5</title></head><body>
<h1>/work/board.sch</h1><p><b>Component Count:</b>4</p>
<table>
<tr><th style='width:320px'>Designator</th><th>Qnty</th><th>Name</th><th>Description</th><th>Manufacturer</th><th>Part Number</th></tr>
<tr bgcolor=#eeeeee><td>C1, C3, C4</td><td>3</td><td>C0402_1u</td><td>Ceramic Capacitor 1.0uF, 10Vdc, &plusmn;20%, X5R</td><td>Murata</td><td>GRM153R61A105ME95</td></tr>
<tr bgcolor=#FFFFFF><td>U1</td><td>1</td><td>LDO</td><td>3.3 V regulator &amp; enable</td><td>Texas Instruments</td><td>TLV70033DDCR</td></tr>
</table></body></html>
"""

# Altium's HTML BOM export: header cells are <td> inside <thead>, one cell per line.
ALTIUM_HTML = """﻿<!DOCTYPE html>
<html><head><meta charset="utf-8" /><title>Bill of Materials</title></head><body>
<table style="font:8pt Segoe UI" border="1"><thead style="font:bold"><tr valign="top">
  <td align="center" width="120">Comment</td>
  <td align="center" width="120">Description</td>
  <td align="center" width="120">Designator</td>
  <td align="center" width="120">Footprint</td>
  <td align="center" width="120">Quantity</td>
</tr></thead>
<tr valign="top">
  <td align="left">100nF</td>
  <td align="left">Capacitor</td>
  <td align="left">C1, C2</td>
  <td align="left">C1206</td>
  <td align="right">2</td>
</tr>
<tr valign="top"><td align="left">STM32F103C8T6</td><td align="left">MCU</td><td align="left">U1</td><td align="left">LQFP48</td><td align="right">1</td></tr>
</table></body></html>
"""

# A hand-made KiCad BOM page: a title row across the table, then a header two rows deep ('Manufacturer' over
# 'Name | Part Number'), with rowspan / colspan.
SPAN_HTML = """<!DOCTYPE html><html lang="en"><head><title>Kicad BOM</title>
<style>table { border-collapse: collapse; } td { padding: 1em; }</style></head><body>
<table>
<tr><th colspan="6"><h1>uBoard</h1></th></tr>
<tr><th rowspan="2">Designators</th><th rowspan="2">Quantity</th><th rowspan="2">Value</th><th rowspan="2">Footprint</th>
    <th colspan="2">Manufacturer</th></tr>
<tr><th>Name</th><th>Part Number</th></tr>
<tr><td>C1 C4 </td><td>2</td><td>10u</td><td>Capacitors_SMD:C_0603</td><td>Kemet</td><td>C0603C106M9PACTU</td></tr>
<tr><td>R1</td><td>1</td><td>10k</td><td>Resistors_SMD:R_0603</td><td>Yageo</td><td>RC0603FR-0710KL</td></tr>
</table></body></html>
"""


def _read(tmp_path, text, name="bom.html"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return BT.read_bom(p)


@lite
def test_kicad_html_bom_table_is_read(tmp_path):
    lines, mapping = _read(tmp_path, KICAD_HTML)
    assert mapping.get("designator") == "Designator" and mapping.get("mpn") == "Part Number", mapping
    by = {d["mpn"]: d for d in lines}
    assert set(by) == {"GRM153R61A105ME95", "TLV70033DDCR"}, by
    assert by["GRM153R61A105ME95"]["manufacturer"] == "Murata"
    assert "C1" in by["GRM153R61A105ME95"]["designator"] and "C4" in by["GRM153R61A105ME95"]["designator"]
    assert "±20%" in by["GRM153R61A105ME95"]["description"]         # entities are decoded
    assert "& enable" in by["TLV70033DDCR"]["description"]


@lite
def test_altium_html_bom_export_is_read(tmp_path):
    lines, mapping = _read(tmp_path, ALTIUM_HTML, "board.html")
    assert mapping.get("designator") == "Designator" and mapping.get("footprint") == "Footprint", mapping
    by = {d["designator"]: d for d in lines}
    assert by["U1"]["footprint"] == "LQFP48", by
    cap = next(d for d in lines if d["designator"].startswith("C1"))
    assert cap["footprint"] == "C1206" and "100nF" in (cap.get("value") or cap.get("mpn") or ""), cap


@lite
def test_html_table_with_spanned_header_is_read(tmp_path):
    lines, mapping = _read(tmp_path, SPAN_HTML)
    by = {d["mpn"]: d for d in lines}
    assert set(by) == {"C0603C106M9PACTU", "RC0603FR-0710KL"}, (by, mapping)
    assert by["RC0603FR-0710KL"]["manufacturer"] == "Yageo" and by["RC0603FR-0710KL"]["value"] == "10k"
    assert by["C0603C106M9PACTU"]["footprint"] == "Capacitors_SMD:C_0603"


@lite
def test_html_saved_as_xls_is_read_and_the_biggest_table_wins(tmp_path):
    page = ("<html><body><table><tr><td>Legend</td></tr><tr><td>green = fitted</td></tr></table>"
            "<table><tr><td>Designator</td><td>MPN</td></tr><tr><td>R1</td><td>RC0603FR-0710KL</td></tr>"
            "<tr><td>R2</td><td>RC0603FR-071KL</td></tr></table></body></html>")
    lines, mapping = _read(tmp_path, page, "bom.xls")
    assert [d["mpn"] for d in lines] == ["RC0603FR-0710KL", "RC0603FR-071KL"]


@lite
def test_html_page_without_a_table_is_still_refused(tmp_path):
    for text in ("<!doctype html><html><head><script>var pcbdata = 1</script></head><body><div id='bom'></div></body></html>",
                 "<html><body><table><tr><td>only one cell</td></tr></table></body></html>",
                 '<?xml version="1.0"?>\n<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"></Workbook>'):
        try:
            _read(tmp_path, text)
            raise AssertionError("read")
        except ValueError as e:
            assert "HTML page or Excel 2003 XML" in str(e), e


@lite
def test_html_script_and_style_text_is_not_a_cell(tmp_path):
    page = ("<html><head><style>td { color: red }</style></head><body><table>"
            "<tr><th>Designator</th><th>Value</th></tr>"
            "<tr><td>R1<script>alert('Designator,MPN')</script></td><td>10k<br>1%</td></tr>"
            "<tr><td>R2</td><td><a href='https://x.example/a,b'>4k7</a></td></tr></table></body></html>")
    lines, _ = _read(tmp_path, page)
    by = {d["designator"]: d for d in lines}
    assert set(by) == {"R1", "R2"}, by
    assert by["R1"]["value"] == "10k 1%" and by["R2"]["value"] == "4k7", by
