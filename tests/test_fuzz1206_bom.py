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
