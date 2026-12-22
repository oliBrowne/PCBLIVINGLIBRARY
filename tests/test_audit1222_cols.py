"""Audit 2026-12-22, the last check: what a parts list says under a title the tool does not know (an LCSC number, a rating,
a power, a second size, another kind of part), a body size or a question mark in the place of a part number or value.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1222_cols"""
import csv
import io

from ecadlib import bom_triage as T
from tests.fixtures_lite import lite
from tests.test_audit1221_bom_values import C, R, _run, _why


def _read(tmp_path, head, *rows):
    buf = io.StringIO()
    csv.writer(buf).writerows([head.split("|"), *(r.split("|") for r in rows)])
    (tmp_path / "bom.csv").write_text(buf.getvalue(), encoding="utf-8")
    return T.read_bom(tmp_path / "bom.csv")


def _part(tmp_path, ref, value, land, mpn="", **cells):
    """(status, why held, the finished part's parameters, the plan item) of a list with this one line."""
    items = _run(tmp_path, ["Designator", "Value", "Footprint", "MPN", *cells], [ref, value, land, mpn, *cells.values()])
    assert len(items) == 1, items
    return items[0]["status"], _why(items[0]), {p["name"]: p["value"] for p in items[0]["parameters"]}, items[0]


# ------------------------------------------------------------------ 1. LCSC numbers under other titles

@lite
def test_an_lcsc_number_is_read_under_the_titles_people_give_it(tmp_path):
    codes = ["C25804", "C1525", "C307331", "C14663"]
    for head, tails in (("Supplier Part|Supplier", ["LCSC"] * 4), ("Supplier Part|Supplier", ["JLCPCB/LCSC", "JLCPCB", "lcsc.com", "LCSC"]),
                        ("Distributor code|Distributor", ["LCSC"] * 4), ("Supplier Part|Price", ["0.01"] * 4), ("JLCPCB #|Note", [""] * 4),
                        ("JLC|Note", [""] * 4), ("jlc_pn|Supplier", ["Digi-Key"] * 4), ("JLCPCB code (stock 0)|Note", [""] * 4),
                        ("Vendor Part|Vendor Name", ["LCSC"] * 4), ("id|JLCPCB Price", ["0.01"] * 4)):
        lines, m = _read(tmp_path, "Designator|Value|Footprint|" + head,
                         *(f"R{k}|{k}k|0603|{c}|{t}" for k, (c, t) in enumerate(zip(codes, tails), 1)))
        assert [x.get("lcsc") for x in lines] == codes, (head, lines)
        assert head.split("|")[0] in m["lcsc"] and all(head.split("|")[0] + ": C" not in x.get("other_cells", "") for x in lines), (m, lines)


@lite
def test_what_only_looks_like_an_lcsc_number_is_not_read_as_one(tmp_path):
    def got(head, *rows):
        return [x.get("lcsc") for x in _read(tmp_path, head, *rows)[0]]
    house = [f"C{n:03}" for n in range(1, 31)]
    assert not any(got("Designator|Value|Footprint|id", *(f"R{k}|{k}k|0603|{c}" for k, c in enumerate(house, 1))))       # 20677a3ce6
    assert not any(got("Designator|Value|Footprint|ID", *(f"R{k}|{k}k|0603|C{1000 + 3 * k}" for k in range(1, 20))))       # a house's own count
    assert not any(got("Designator|Value|Footprint|Supplier Part", *(f"R{k}|{k}k|0603|C{1000 + k}" for k in range(1, 20))))
    for title in ("Supplier Ref", "JLC", "Supplier Part", "id", "Parts", "Reference 2"):                                   # the board's own capacitors
        assert not any(got(f"Designator|Value|Footprint|{title}", *(f"C{k}|{k}uF|0603|C{k}" for k in range(10, 40)))), title
        assert not any(got(f"Designator|Value|Footprint|{title}", *(f"C{k}|{k}uF|0603|C{k + 1}" for k in range(10, 40)))), title
    assert got("Designator|Value|Footprint|Supplier|Supplier Part", "R1|1k|0603|Mouser|C2040", "R2|2k|0603|LCSC|C25804", "R3|3k|0603||C3333") == \
        [None, "C25804", "C3333"]
    assert not any(got("Designator|Value|Footprint|Alternate|Alt Mfr", "R1|1k|0603|C25804|LCSC", "R2|2k|0603|C22548|LCSC"))    # bf668f79c0 J3
    # the list's own LCSC column stays the one that is read, a price is no number
    assert got("Designator|Value|Footprint|LCSC Part|jlc_pn", "R1|1k|0603|C25804|C1", "R2|2k|0603||C22548") == ["C25804", "C22548"]
    lines, m = _read(tmp_path, "Designator|Value|Footprint|JLCPCB Price|Supplier Part|Supplier", "R1|1k|0603|0.01|C25804|LCSC")
    assert lines[0]["lcsc"] == "C25804" and "lcsc_invalid" not in lines[0], (lines, m)
    assert got("Designator|Value|Footprint|Extended part (LCSC)", "R1|1k|0603|C25804") == ["C25804"]      # JLCPCB's word for a kind of part


@lite
def test_a_number_read_so_is_said_when_nobody_compared_it(tmp_path):
    for cells in ({"Supplier Part": "C25804", "Supplier": "LCSC"}, {"JLCPCB #": "C25804"}):
        status, _, par, it = _part(tmp_path, "R1", "100k", R, **cells)
        assert status == "ready" and par["Supplier Part Number 1"] == "C25804", par
        assert "LCSC number C25804 not compared with the BOM line" in str(it["librarian"]["notes"]), it["librarian"]["notes"]


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1222_cols"]))
