"""Old binary Excel (.xls, Excel 97-2003) BOMs: read with xlrd as .xlsx BOMs are read (title rows, cover sheets, house
columns, hidden sheets and columns, merged cells, numbers as typed). Fixtures: tests/fixtures/bom_inputs/*.xls, written
by make_xls_fixtures.py there."""
import sys
from pathlib import Path
from unittest import mock

from ecadlib import bom_inputs as BI, bom_triage as T, rules as RU
from tests.fixtures_lite import lite

BIN = Path(__file__).parent / "fixtures" / "bom_inputs"


def test_xls_reads_the_same_lines_as_the_same_xlsx():
    """Notes sheet first, title rows, 1e-07 F -> '100n', a number MPN without '.0', True in the DNP column, Total footer."""
    got = T.read_bom(BIN / "workbook_title_rows.xls")
    want = T.read_bom(BIN / "workbook_title_rows.xlsx")
    assert got == want, (got, want)
    lines = got[0]
    assert lines[0]["value"] == "100n" and lines[2]["mpn"] == "1050170001" and lines[2]["dnp"] is True, lines
    assert len(lines) == 4, lines                                          # the Total row is no part


def test_xls_house_columns_behind_a_cover_sheet_and_title_row():
    rules = RU.load(BIN / "house_columns.toml")
    lines, m = T.read_bom(BIN / "house_columns.xls", RU.bom_columns(rules))
    assert m == {"designator": "Pos", "value": "Bauteilwert", "footprint": "Gehaeuse", "mpn": "Herst.-Nr.",
                 "manufacturer": "Hersteller", "qty": "Stk"}, m
    assert [(l["designator"], l["mpn"], l["qty"]) for l in lines] == [("R1", "RC0603FR-0710KL", "1"),
                                                                     ("U2", "TPS62133RGTR", "1")], lines


def test_xls_hidden_sheet_and_hidden_column_are_left_out():
    lines, m = T.read_bom(BIN / "hidden_old_bom.xls")
    assert [(l["designator"], l["value"], l["mpn"]) for l in lines] == [("R1", "10k", "NEW1"), ("R2", "10k", "NEW2")], \
        (m, lines)
    assert BI.xls_hidden(BIN / "hidden_old_bom.xls") == {"OLD": None, "BOM": {4}}


def test_xls_hidden_column_kept_for_a_written_back_copy():
    df = T._read_excel(BIN / "hidden_old_bom.xls", keep_hidden=True)     # dedupe --bom writes the sheet back
    assert df.attrs.get("hidden_cols"), df.attrs
    assert "OLD1" in df.astype(str).values, df


def test_xls_merged_cells_fill_down_and_two_row_header():
    lines, m = T.read_bom(BIN / "merged_cells.xls")
    got = [(l["designator"], l["value"], l["manufacturer"], l["mpn"]) for l in lines]
    assert got == [("R1", "10k", "Yageo", "RC0603FR-0710KL"), ("R2", "10k", "Yageo", "RC0603FR-0710KL"),
                   ("R3", "10k", "Yageo", "RC0603FR-0710KL"), ("C1", "100n", "Murata", "GRM188R71H104KA93D")], (m, got)
    assert BI.xls_merged(BIN / "merged_cells.xls") == {"BOM": [(0, 5, 0, 6), (2, 2, 4, 2), (2, 3, 4, 3), (2, 4, 4, 4)]}


def test_xls_without_xlrd_says_what_to_install():
    with mock.patch.dict(sys.modules, {"xlrd": None}):                 # an install from before xlrd was a dependency
        try:
            T.read_bom(BIN / "workbook_title_rows.xls")
            raise AssertionError("read without xlrd?")
        except ValueError as e:
            assert "pip install xlrd" in str(e) and ".xlsx" in str(e), e


@lite
def test_corrupt_xls_is_a_value_error(tmp_path):
    good = (BIN / "workbook_title_rows.xls").read_bytes()
    for name, data in (("cut.xls", good[:len(good) // 2]), ("junk.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x07" * 900)):
        f = tmp_path / name
        f.write_bytes(data)
        try:
            T.read_bom(f)
        except ValueError:
            continue
        raise AssertionError(f"{name}: expected ValueError")
    assert BI.xls_hidden(tmp_path / "junk.xls") == {} and BI.xls_merged(tmp_path / "junk.xls") == {}


@lite
def test_init_learns_from_xls_boms_and_dblib_tables(tmp_path):
    """`ecadlib init` scans a library folder: an .xls BOM and an Altium DbLib's .xls table are read like .xlsx ones."""
    from ecadlib import rules_infer as RI
    lib = RI.Library()
    RI.scan_table(lib, BIN / "workbook_title_rows.xls")
    assert lib.boms and lib.boms[0]["lines"] == 4 and lib.boms[0]["mapping"]["mpn"] == "Mfr Part #", lib.boms
    lib = RI.Library()
    RI.scan_table(lib, BIN / "dblib_table.xls")
    assert [(c["name"], c["footprint"]) for c in lib.components] == [("RC0603FR-0710KL", "RESC1608X55N")], lib.components


def test_libreoffice_reads_the_xls_fixtures_as_we_do():
    """The fixtures are written by xlwt; a real spreadsheet program converting them to .xlsx gives the same BOM lines.
    Skipped when LibreOffice is not installed."""
    import shutil, subprocess, tempfile
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        print("  (LibreOffice not installed; skipped)")
        return
    rules = RU.bom_columns(RU.load(BIN / "house_columns.toml"))
    with tempfile.TemporaryDirectory() as d:
        names = ["workbook_title_rows", "house_columns", "hidden_old_bom", "merged_cells"]
        subprocess.run([soffice, f"-env:UserInstallation=file://{d}/profile", "--headless", "--convert-to", "xlsx",
                        "--outdir", d] + [str(BIN / f"{n}.xls") for n in names], check=True, capture_output=True, timeout=180)
        for n in names:
            cols = rules if n == "house_columns" else None
            assert T.read_bom(Path(d) / f"{n}.xlsx", cols) == T.read_bom(BIN / f"{n}.xls", cols), n


def test_password_protected_workbook_says_so():
    """Excel saves an .xlsx with a password to open as an OLE file (as an .xls is), which no reader here can open."""
    try:
        T.read_bom(BIN / "password_protected.xlsx")
        raise AssertionError("read?")
    except ValueError as e:
        assert "password-protected" in str(e), e


def test_xls_stray_far_cell_reads_quickly():
    """One cell at IV65536 must not make a 16-million-cell grid (seconds and hundreds of MB per sheet)."""
    import time
    t = time.time()
    lines, _ = T.read_bom(BIN / "stray_cell.xls")
    assert [(l["designator"], l["mpn"]) for l in lines] == [("R1", "RC0603FR-0710KL")], lines
    assert time.time() - t < 5, time.time() - t


def test_xls_formatting_records_xlrd_refuses_still_read():
    """A file another program wrote with a page-break record xlrd's formatting reader asserts on: the cells still read
    (with nothing known to be hidden or merged), as pandas read it before."""
    lines, _ = T.read_bom(BIN / "odd_page_breaks.xls")
    assert [l["designator"] for l in lines] == ["C1, C2", "R1", "J1", "U1"], lines


@lite
def test_init_scan_of_an_xls_prints_nothing_to_stdout(tmp_path):
    """xlrd prints warnings ('file size not 512 + multiple of sector size') to stdout; `ecadlib init --json` needs it clean."""
    import contextlib, io
    from ecadlib import rules_infer as RI
    f = tmp_path / "bom.xls"
    f.write_bytes((BIN / "workbook_title_rows.xls").read_bytes() + b"\0" * 7)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        lib = RI.Library()
        RI.scan_table(lib, f)
    assert out.getvalue() == "" and lib.boms, (out.getvalue(), lib.boms)


def test_xls_time_of_day_cell_reads_as_xlsx_does():
    import xlrd
    assert T._xl_text(BI._xls_value(xlrd.XL_CELL_DATE, 0.5, 0)) == "12:00:00"
    assert T._xl_text(BI._xls_value(xlrd.XL_CELL_DATE, 45000.0, 0)) == "2023-03-15"
