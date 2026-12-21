"""Regression tests from the 2026-12-06 property-based fuzz hunt: BOM import and triage."""
import csv

from tests.fixtures_lite import lite


@lite
def test_deduped_bom_copy_keeps_the_hold_on_a_row_shifted_by_an_unquoted_comma(tmp_path):
    """`ecadlib dedupe --bom`: the copy padded every row (and the header) to the widest row, so the header gained an
    empty cell and the reader no longer saw the row with the unquoted comma as too wide: its cells were read in the
    wrong columns (footprint '16V', MPN '0402') with no hold."""
    from ecadlib import bom_triage as T, dedupe as DD
    bom = tmp_path / "b.csv"
    bom.write_text("Designator,Description,Footprint,MPN\n"
                   "R1,RES 10k 1%,0603,RC0603FR-0710KL\n"
                   "C1,CAP 100n, 16V,0402,GRM155R71C104KA88D\n", encoding="utf-8")
    before, _ = T.read_bom(bom)
    assert "bom_hold" in before[1] and "mpn" not in before[1] and "footprint" not in before[1]
    out, _ = DD.remap_bom(bom, [], tmp_path / "b_deduped.csv", columns={})
    after, _ = T.read_bom(out)
    assert after == before
    rows = list(csv.reader(out.read_text(encoding="utf-8-sig").splitlines()))
    assert [len(r) for r in rows] == [4, 4, 5]                      # each row as wide as it was


@lite
def test_deduped_bom_copy_keeps_a_trailing_empty_cell_and_the_delimiter(tmp_path):
    """The copy keeps what the reader goes by: 'Footprint;' (an unnamed last column) and the ';' of a decimal-comma file."""
    from ecadlib import bom_triage as T, dedupe as DD
    bom = tmp_path / "b.csv"
    bom.write_text("Designator;Value;Footprint;\nR1;4,7k;0603;fit\nR2;=1+1;0603;\n", encoding="utf-8")
    before, _ = T.read_bom(bom)
    out, _ = DD.remap_bom(bom, [], tmp_path / "b_deduped.csv", columns={})
    assert T.read_bom(out)[0] == before
    assert out.read_text(encoding="utf-8-sig").splitlines()[0] == "Designator;Value;Footprint;"


def _triage_cli(tmp_path, header, rows, delimiter=","):
    """Run `ecadlib triage` on a CSV with no sources; -> (exit code, report rows)."""
    import contextlib, io
    from ecadlib import bom_triage as T
    bom = tmp_path / "bom.csv"
    with open(bom, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=delimiter)
        w.writerow(header)
        w.writerows(rows)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = T.main([str(bom), "--providers", "", "--offline", "-o", str(tmp_path / "out" / "t"),
                     "--cache", str(tmp_path / "cache")])
    rep = tmp_path / "out" / "t.csv"
    return rc, (list(csv.DictReader(open(rep, encoding="utf-8-sig", newline=""))) if rep.is_file() else [])


@lite
def test_a_cell_of_thousands_of_digits_is_no_internal_error(tmp_path):
    """Python refuses int() of a string of more than 4300 digits with a ValueError: a Qty or designator cell that long
    (a pasted barcode / a corrupt export) ended `ecadlib triage` with 'internal error', or refused the whole BOM with
    'Exceeds the limit (4300 digits) for integer string conversion'."""
    from ecadlib import bom_triage as T
    big = "9" * 5000
    head = ["Designator", "Qty", "Value", "MPN"]
    for k, row in enumerate((["R1", big, "10k", "RC0603FR-0710KL"],           # Qty
                             ["R" + big, "1", "10k", "RC0603FR-0710KL"],      # designator
                             ["R1-R" + big, "1", "10k", "RC0603FR-0710KL"],   # range end
                             ["R1", big + ".0", "10k", "RC0603FR-0710KL"])):
        d = tmp_path / str(k)
        d.mkdir()
        rc, rows = _triage_cli(d, head, [row, ["R2", "1", "1k", "RC0603FR-071KL"]])
        assert not rc and [r["mpn"] for r in rows] == ["RC0603FR-0710KL", "RC0603FR-071KL"], (k, rc)
    rc, rows = _triage_cli(tmp_path, head, [["R1", big + ",000", "10k", "X1"]], delimiter=";")   # the ';' file's 1,000
    assert not rc and len(rows) == 1
    rc, rows = _triage_cli(tmp_path, head, [["R1, R2, R3, R4", big, "10k", "RC0603FR-0710KL"], ["R5", "", "", ""]])
    assert not rc and len(rows) == 2                                # a designator-only row after it
    assert T.count_refs("R1-R4, C" + big) == 5 and T.ref_keys("R" + big) == {"R" + big}
    assert T.count_refs("R1-R4") == 4 and T.count_refs("R999999999") == 1   # as before


@lite
def test_xlsx_escaped_characters_are_read_as_excel_shows_them(tmp_path):
    """Excel saves a character XML can't hold as '_xHHHH_' (a carriage return pasted with the part number is
    '_x000D_', a tab '_x0009_', a typed '_x0041_' is '_x005F_x0041_'). openpyxl hands the escape back as it is, so the
    MPN was read as 'RC0603FR-0710KL_x000D_'; the reader without openpyxl already decoded it."""
    import openpyxl
    from ecadlib import bom_triage as T
    wb = openpyxl.Workbook()                               # openpyxl writes the text as given: the XML Excel writes
    wb.active.append(["Designator", "MPN", "Description", "Value"])
    wb.active.append(["R1", "RC0603FR-0710KL_x000D_", "RES 10k_x000D_\n0603 1%", "10k_x000d_"])
    wb.active.append(["U1", "AB_x005F_x0041_1", "tab_x0009_here", "_x1_ x_x12_"])
    wb.save(tmp_path / "b.xlsx")
    lines, _ = T.read_bom(tmp_path / "b.xlsx")
    assert lines[0]["mpn"] == "RC0603FR-0710KL" and lines[0]["value"] == "10k"
    assert "_x000D_" not in lines[0]["description"] and lines[0]["description"].split() == ["RES", "10k", "0603", "1%"]
    assert lines[1]["mpn"] == "AB_x0041_1" and lines[1]["description"] == "tab\there"
    assert lines[1]["value"] == "_x1_ x_x12_"                        # no escape: as typed
