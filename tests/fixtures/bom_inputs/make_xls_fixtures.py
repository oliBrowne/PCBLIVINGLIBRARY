"""Writes the old binary Excel (.xls, BIFF8) BOM fixtures next to this file. Run by hand only when they change:
    pip install xlwt && python tests/fixtures/bom_inputs/make_xls_fixtures.py
xlwt (BSD) is not a dependency: the tests read the committed files with xlrd, as ecadlib does."""
from pathlib import Path

import xlwt

HERE = Path(__file__).parent


def book(name, sheets):
    """sheets: [(sheet name, rows, {"hidden": bool, "hidden_cols": [index], "merges": [(r1, r2, c1, c2)]})]."""
    wb = xlwt.Workbook()
    for title, rows, opt in sheets:
        ws = wb.add_sheet(title)
        merged = {(r, c) for r1, r2, c1, c2 in opt.get("merges", ()) for r in range(r1, r2 + 1)
                  for c in range(c1, c2 + 1) if (r, c) != (r1, c1)}
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                if v is not None and (r, c) not in merged:
                    ws.write(r, c, v)
        for r1, r2, c1, c2 in opt.get("merges", ()):
            ws.merge(r1, r2, c1, c2)
        for c in opt.get("hidden_cols", ()):
            ws.col(c).hidden = True
        if opt.get("hidden"):
            ws.visibility = 1
    wb.save(str(HERE / name))


# the same workbook as workbook_title_rows.xlsx: notes sheet first, title rows, 1e-07 F, a number MPN, bools, Total
book("workbook_title_rows.xls", [
    ("Notes", [["This workbook is the BOM for board X"]], {}),
    ("BOM", [["Board X rev B - bill of materials"], [],
             ["Item", "Designator", "Qty", "Value", "Manufacturer", "Mfr Part #", "LCSC", "DNP"],
             [1, "C1, C2", 2, 1e-07, "Samsung", "CL05B104KO5NNNC", "C1525", None],
             [2, "R1", 1, "10k", "Yageo", "RC0603FR-0710KL", "C25804", "no"],
             [3, "J1", 1, "USB-C", "GCT", 1050170001, None, True],
             [4, "U1", 1, "STM32F103C8T6", "ST", "STM32F103C8T6", "C8734", False],
             [None, "Total", 5]], {}),
])

# house columns (house_columns.toml) behind a cover sheet, with a title row
book("house_columns.xls", [
    ("Deckblatt", [["Projekt", "X"], ["Revision", "B"]], {}),
    ("Stueckliste", [["Stueckliste Projekt X"], [],
                     ["Pos", "Bauteilwert", "Gehaeuse", "Herst.-Nr.", "Hersteller", "Stk"],
                     ["R1", "10k", "0603", "RC0603FR-0710KL", "Yageo", 1],
                     ["U2", "TPS62133RGTR", "VQFN-16", "TPS62133RGTR", "Texas Instruments", 1]], {}),
])

# an old BOM kept on a hidden sheet, and an old MPN column kept hidden on the real one
H = ["Designator", "Qty", "Value", "Footprint", "MPN", "MPN"]
book("hidden_old_bom.xls", [
    ("OLD", [H, ["R1", 1, "1k", "R_0603", "OLD-PART", "OLD-PART"]], {"hidden": True}),
    ("BOM", [H, ["R1", 1, "10k", "R_0603", "OLD1", "NEW1"], ["R2", 1, "10k", "R_0603", "OLD2", "NEW2"]],
     {"hidden_cols": [4]}),
])

# a part's value / maker / MPN merged down over its rows, and a two-row header with merged group cells
book("merged_cells.xls", [
    ("BOM", [["Designator", "Qty", "Value", "Manufacturer", "MPN", "Supplier", None],
             [None, None, None, None, None, "Name", "Part Number"],
             ["R1", 1, "10k", "Yageo", "RC0603FR-0710KL", "DigiKey", "311-10.0KHRCT-ND"],
             ["R2", 1, None, None, None, None, None],
             ["R3", 1, None, None, None, None, None],
             ["C1", 1, "100n", "Murata", "GRM188R71H104KA93D", "Mouser", "81-GRM188R71H104KA93"]],
     {"merges": [(0, 0, 5, 6), (2, 4, 2, 2), (2, 4, 3, 3), (2, 4, 4, 4)]}),
])

# an Altium Database Library's Excel table (LibraryDatabaseType=Microsoft Excel, an .xls): one sheet per category
book("dblib_table.xls", [
    ("Resistors", [["Part Number", "Library Ref", "Footprint Ref", "Value", "Manufacturer"],
                   ["RC0603FR-0710KL", "Res1", "RESC1608X55N", "10k", "Yageo"]], {}),
])

# password_protected.xlsx is workbook_title_rows.xlsx with the password "x" to open, written once with
# msoffcrypto-tool (MIT): OOXMLFile(open(src, "rb")).encrypt("x", out). Excel saves it as an OLE file, like an .xls.

# a 2-line BOM with one stray cell at IV65536, the last cell an .xls can have: a 16-million-cell sheet if padded
book("stray_cell.xls", [
    ("BOM", [["Designator", "Qty", "Value", "MPN"], ["R1", 1, "10k", "RC0603FR-0710KL"]]
     + [[]] * 65533 + [[None] * 255 + ["x"]], {}),
])

# odd_page_breaks.xls is workbook_title_rows.xls with a few bytes changed (found by fuzzing): a page-break record xlrd's
# formatting reader refuses (AssertionError) while the cells read fine. Not written here; kept as found.

# review 2026-12-06 (B3): numbers whose cell format shows a unit, a multiplier, a percent sign or zero padding, and
# date / time cells, in the Value / Footprint / MPN columns (tests/test_review1206_bom.py)
import datetime

wb = xlwt.Workbook()
ws = wb.add_sheet("BOM")
F = lambda s: xlwt.easyxf(num_format_str=s)
ROWS = [["Designator", "Qty", "Value", "Footprint", "MPN", "Price", "Description"],
        ["R1", 1, (4.7, '0.0"k"'), "0603", None, (0.01, '"$"#,##0.00'), "RES"],
        ["R2", (1, '0" pcs"'), (10, '0"k"'), (603, "0000"), None, None, "RES"],
        ["C1", 1, (100, '0" nF"'), "0603", None, None, "CAP"],
        ["R3", 1, (0.01, "0%"), "0603", None, None, "RES"],
        ["R4", 1, (4.75, '0.0"k"'), "0603", None, None, "RES"],
        ["R5", 1, (datetime.datetime(2025, 1, 2), "YYYY-MM-DD"), "0603", None, None, "RES"],
        ["R6", 1, "10k", (datetime.date(2025, 6, 3), "DD/MM/YYYY"), None, None, "RES"],
        ["R7", 1, (4.7, "0.00"), "0603", None, None, "RES"],
        ["R8", 1, (3300, '0.0,"k"'), "0603", None, None, "RES"],
        ["C2", 1, 1e-07, "0603", None, None, "CAP"],
        ["R9", 1, "1k", "0603", (datetime.time(10, 0), "hh:mm"), None, "RES"]]
for r, row in enumerate(ROWS):
    for c, v in enumerate(row):
        if isinstance(v, tuple):
            ws.write(r, c, v[0], F(v[1]))
        elif v is not None:
            ws.write(r, c, v)
wb.save(str(HERE / "number_formats.xls"))
