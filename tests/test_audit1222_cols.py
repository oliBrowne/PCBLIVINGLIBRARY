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


# ------------------------------------------------------------------ 2. a body size, a case or an outline as the part number

SIZES = ["D5.0mm", "D3.0mm", "5mm", "\u00d85mm", "12x12mm", "12 x 12 mm", "6.3x7.7", "D6.3xL7.7mm", "10.4x10.4", "10,4x10,4", "6x6mm", "6x6x5mm", "6*6*5",
         "12x12mm_H8mm", "SMD,6x6x3mm", "5x5mm SMD", "LED 5mm", "2.54mm", "3216-18", "EIA-3216-18", "CASE-B-3528-21", "3528-21 (B)", "HC49-U", "HC-49S", "HC49",
         "HC-49/US", "SOIC-8", "QFN-32", "LQFP48", "32-QFN", "TSSOP-20", "DIP-8", "SOT-23", "0805", "SMD0603", "DO-41"]
NUMBERS = ["744043100", "1210L110THYR", "XFL3012-222MEB", "0603WAF1002T5E", "SS34", "2920L300", "HC49US-8.000MABJ-UB", "SRN4018-100M", "TC-3X4X2.5",
           "7343-31A", "3220-10-0300-00", "3557-20", "BGA2869", "BGA416", "DO1608C-103", "GPHA-1X05", "ABM8-16.000MHZ", "CAP1206", "SMBJ5.0A", "4X2-103",
           "T491A106K010AT", "DIP05-1A72-12L", "TO220-SET", "SOP8-ADAPTER", "5X20-FUSE", "MLX90614", "HC4051", "74HC49", "D5V0L1B2T", "L7805"]


def test_a_size_a_case_or_an_outline_is_no_part_number():
    assert [c for c in SIZES if not T.no_part_number(c)] == []
    assert [(c, T.no_part_number(c)) for c in NUMBERS if T.no_part_number(c)] == []


@lite
def test_a_part_with_a_body_size_as_its_number_is_held_as_with_an_empty_cell(tmp_path):
    for ref, value, land, desc, cells in (("D1", "RED", "LED_D5.0mm", "LED", ("D5.0mm", "5mm")), ("L1", "10uH", "L_12x12mm_H8mm", "Inductor", ("12x12mm",)),
                                          ("C1", "100uF", "CP_Elec_6.3x7.7", "Polarized capacitor", ("6.3x7.7",)),
                                          ("C1", "10uF", "CP_EIA-3216-18_Kemet-A", "Tantalum capacitor", ("3216-18", "3216-18 (A)"))):
        for cell in cells:
            status, why, par, it = _part(tmp_path, ref, value, land, cell, Description=desc)
            assert status == "held" and "fields: Manufacturer Part Number" in why and not par.get("Manufacturer Part Number"), (cell, why, par)
    status, why, *_ = _part(tmp_path, "C1", "10uF", "C_1206_3216Metric", "3216-18")       # a tantalum's case on a ceramic's line
    assert status == "held" and "3216-18" in why, why
    # a real number stays, and so does a plain chip whose number cell gives its size again
    assert _part(tmp_path, "R1", "10k", R, "0603")[0] == _part(tmp_path, "R1", "10k", R, "1.6x0.8mm")[0] == "ready"
    assert _part(tmp_path, "R1", "10k", R, "RC0603FR-0710KL")[0] == "ready"
    assert _part(tmp_path, "C1", "10uF", "C_0805_2012Metric", "CL21A106KQCLNNC")[2]["Manufacturer Part Number"] == "CL21A106KQCLNNC"


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1222_cols"]))
