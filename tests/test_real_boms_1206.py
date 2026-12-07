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
def test_html_saved_as_xls_is_read_and_a_legend_table_is_passed_over(tmp_path):
    page = ("<html><body><table><tr><td>Legend</td><td>Colour</td></tr><tr><td>fitted</td><td>green</td></tr>"
            "<tr><td>not fitted</td><td>red</td></tr><tr><td>changed</td><td>blue</td></tr></table>"
            "<table><tr><td>Designator</td><td>MPN</td></tr><tr><td>R1</td><td>RC0603FR-0710KL</td></tr>"
            "<tr><td>R2</td><td>RC0603FR-071KL</td></tr></table></body></html>")
    lines, mapping = _read(tmp_path, page, "bom.xls")
    assert [d["mpn"] for d in lines] == ["RC0603FR-0710KL", "RC0603FR-071KL"]


def _refused(tmp_path, page, says="HTML page or Excel 2003 XML"):
    try:
        got = _read(tmp_path, page)
    except ValueError as e:
        assert says in str(e), e
        return
    raise AssertionError(f"read: {got}")


HEAD = "<tr><th>Designator</th><th>Value</th><th>Footprint</th><th>Manufacturer</th><th>MPN</th></tr>"
ROW = "<tr><td>{}</td><td>{}</td><td>{}</td><td>Yageo</td><td>{}</td></tr>"


@lite
def test_html_rowspan_ends_with_its_row_group_and_never_shifts_a_row(tmp_path):
    # a header rowspan that runs past </thead>: a browser clips it, so the first data row is not shifted
    page = ("<table><thead><tr><th rowspan=2>Designator</th><th>Value</th><th>Footprint</th><th>Manufacturer</th>"
            "<th>MPN</th></tr></thead><tbody>" + ROW.format("R1", "10k", "0603", "RC0603FR-0710KL")
            + ROW.format("R2", "1k", "0402", "RC0402FR-071KL") + "</tbody></table>")
    lines, _ = _read(tmp_path, page)
    by = {d["designator"]: d for d in lines}
    assert by["R1"]["value"] == "10k" and by["R1"]["mpn"] == "RC0603FR-0710KL" and by["R2"]["footprint"] == "0402", by
    # a data cell spanning two rows, then a short section row under it, then a full row: columns stay put
    page = ("<table>" + HEAD + "<tr><td>R1</td><td>10k</td><td rowspan=3>0603</td><td>Yageo</td><td>RC0603FR-0710KL</td></tr>"
            "<tr><td>Section B</td></tr>"
            "<tr><td>R2</td><td>1k</td><td>Yageo</td><td>RC0603FR-071KL</td></tr>"
            + ROW.format("R3", "2k", "0402", "RC0402FR-072KL") + "</table>")
    lines, _ = _read(tmp_path, page)
    by = {d["designator"]: d for d in lines}
    assert by["R2"]["mpn"] == "RC0603FR-071KL" and by["R2"]["manufacturer"] == "Yageo", by
    assert by["R3"]["footprint"] == "0402" and by["R3"]["mpn"] == "RC0402FR-072KL", by


@lite
def test_html_table_that_cannot_be_read_for_sure_is_refused(tmp_path):
    rows = "".join(ROW.format(f"R{i}", "10k", "0603", "RC0603FR-0710KL") for i in range(1, 4))
    for cell in ("RC0603FR-0710KL<sup>1</sup>", "<del>RC0603FR-071KL</del>RC0603FR-0710KL",
                 "<span style='display:none'>0001</span>RC0603FR-0710KL", "<select><option>A</option><option>B</option></select>",
                 "<input value='RC0603FR-0710KL'>", "<table><tr><td>RC0603FR-0710KL</td><td>x</td></tr></table>"):
        _refused(tmp_path, "<html><table>" + HEAD + ROW.format("R9", "1k", "0603", cell) + rows + "</table></html>")
    big = "<tr><td rowspan=70>Board A</td><td>R0</td><td>10k</td><td>0603</td><td>RC0603FR-0710KL</td></tr>"
    _refused(tmp_path, "<html><table><tr><th>Board</th><th>Designator</th><th>Value</th><th>Footprint</th><th>MPN</th></tr>"
             + big + "".join(f"<tr><td>R{i}</td><td>10k</td><td>0603</td><td>RC0603FR-0710KL</td></tr>" for i in range(1, 70))
             + "</table></html>")
    _refused(tmp_path, "<html><table>" + HEAD + "<tr><td colspan=999999999>R1</td><td>10k</td></tr>" + rows + "</table></html>")


@lite
def test_html_blocks_in_a_cell_are_spaced(tmp_path):
    page = ("<html><table>" + HEAD + "<tr><td><div>R1</div><div>R2</div></td><td><p>10k</p></td><td>0603</td><td>Yageo</td>"
            "<td>RC0603FR-0710KL</td></tr>" + ROW.format("R3", "1k", "0603", "RC0603FR-071KL") + "</table></html>")
    lines, _ = _read(tmp_path, page)
    first = next(d for d in lines if d["mpn"] == "RC0603FR-0710KL")
    assert "R1" in first["designator"] and "R2" in first["designator"] and "R1R2" not in first["designator"], first
    assert first["value"] == "10k"


@lite
def test_html_page_with_two_bom_tables_or_only_a_glossary_is_refused(tmp_path):
    bom = "<table>" + HEAD + ROW.format("R1", "10k", "0603", "RC0603FR-0710KL") + ROW.format("R2", "1k", "0603", "RC0603FR-071KL") + "</table>"
    place = ("<table><tr><th>Designator</th><th>Footprint</th><th>X</th><th>Y</th></tr>"
             + "".join(f"<tr><td>R{i}</td><td>0603</td><td>1</td><td>2</td></tr>" for i in range(1, 6)) + "</table>")
    _refused(tmp_path, "<html><body>" + bom + place + "</body></html>", "2 tables that look like a BOM")
    glossary = ("<html><table><tr><th>Term</th><th>Meaning</th></tr>"
                "<tr><td>Manufacturer part number</td><td>Manufacturer's identifier for a product</td></tr>"
                "<tr><td>Designator</td><td>The reference on the board</td></tr>"
                "<tr><td>Revision</td><td>Version of the BOM</td></tr></table></html>")
    _refused(tmp_path, glossary)


@lite
def test_html_span_bomb_is_refused_fast(tmp_path):
    import time
    page = "<html><table>" + HEAD + "<tr><td colspan=64 rowspan=64>a</td><td>b</td></tr>" * 3000 + "</table></html>"
    t0 = time.time()
    _refused(tmp_path, page)
    assert time.time() - t0 < 10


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
