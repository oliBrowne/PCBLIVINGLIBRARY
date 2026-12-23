"""A pin table with a column for each package, one of whose rows the PDF's text layer runs together ('VSS 8444444 4 2Ground',
24LC256): the text gives the pins no common column, the table's ruled lines do (2026-12-23). The part is made up."""
from ecadlib import pin_text as PT
from tests.test_pin_sources_1209 import _pdf
from tests.test_text_1222 import _grid

HEADS, WIDE = ("Name", "CSP", "MSOP", "SOIC", "SOT-23", "Function"), (60, 50, 50, 50, 50, 200)
ROWS = [("A0", "3", "2", "1", "-", "Chip select"), ("A1", "2", "1", "2", "-", "Chip select"), ("A2", "5", "3", "3", "-", "Chip select"),
        ("VSS", "8", "4", "4", "2", "Ground"), ("SDA", "6", "5", "5", "3", "Serial data"), ("SCL", "7", "6", "6", "1", "Serial clock"),
        ("WP", "4", "7", "7", "5", "Write protect"), ("VCC", "1", "8", "8", "4", "Power supply")]
SOIC = [(r[3], r[0]) for r in ROWS]
LAND = ("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "SOIC-8")


def _text(rows=ROWS, glued="VSS 84 4 2Ground"):
    return "TABLE 2-1: PIN FUNCTION TABLE\n" + " ".join(HEADS) + "\n" + "\n".join(
        glued if glued and r[0] == "VSS" else " ".join(r) for r in rows)


def _asked(pins, package=LAND, texts=None):
    pdf = _pdf([(60, 714, 10, "TABLE 2-1: PIN FUNCTION TABLE")] + _grid(HEADS, ROWS, WIDE, top=700))
    v = PT.check(texts or {1: _text()}, pins, pin_count=8, package=package)
    return v, PT.by_lines(pdf, v, pins, package=package, pin_count=8)


def test_the_ruled_lines_tell_the_column_the_text_lost():
    v, w = _asked(SOIC)
    assert v["status"] == "unchecked" and v["doubt"] and v["columns"] and v["page"] == 1, v
    assert w["status"] == "agreed" and "SOIC" in w["where"], w


def test_wrong_pins_another_package_and_a_mix_stay_a_doubt():
    swapped = [({"5": "6", "6": "5"}.get(n, n), nm) for n, nm in SOIC]
    msop = [(r[2], r[0]) for r in ROWS]
    mixed = [(r[2] if r[0] in ("A0", "A1") else r[3], r[0]) for r in ROWS]
    for pins in (swapped, msop, mixed):
        assert _asked(pins)[1]["status"] != "agreed", pins
    for package in ((), ("Package_SO:TSSOP-8_4.4x3mm_P0.65mm", "TSSOP-8")):    # (no package known, or one with no column here)
        v, w = _asked(SOIC, package)
        assert v["columns"] and w["status"] != "agreed", (package, w)


def test_another_table_with_other_numbers_keeps_the_doubt():
    other = "\n".join(f"{nm} {n}" for n, nm in [("8", "A0"), ("7", "A1"), ("6", "A2"), ("5", "VSS"), ("4", "SDA"), ("3", "SCL"),
                                              ("2", "WP"), ("1", "VCC")])
    v, w = _asked(SOIC, texts={1: _text(), 2: other})
    assert v["doubt"] and not v.get("columns") and w["status"] != "agreed", (v, w)
