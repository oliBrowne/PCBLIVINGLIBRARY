"""A pin table that only the ruled-line reader (ecadlib.pin_grid) can read, and that is another package's or another
device's by its own title, confirms a wrong read (attack on the round 2 branch, 2026-12-22, head 0a7dfb63). Base
cb4a99f9 holds each of these: its readers lose the wrapped name. The part is made up: TPS7D01DBVR, SOT-23-5."""
from ecadlib import pin_sources as PS
from tests.test_text_1222 import _grid
from tests.test_pin_sources_1209 import _has_pdfium, _pdf

DBV = ("Package_TO_SOT_SMD:SOT-23-5", "SC-74A, SOT-753", "SOT-23-5")
HEADS, WIDE = ("NAME", "PIN NO.", "DESCRIPTION"), (80, 60, 350)
SC70 = [("OUT", "1"), ("GND", "2"), ("NR/FB", "3"), ("EN", "4"), ("IN", "5")]


def _table(pins, title, top=700):
    wrapped = {"NR/FB": "NR/\nFB", "OUT/SNS": "OUT/\nSNS"}
    return [(60, top + 14, 10, title.replace("(", "\\(").replace(")", "\\)"))] + _grid(
        HEADS, [(wrapped.get(n, n), k, "Text about the pin") for n, k in pins], WIDE, top=top)


def _asked(read, *items):
    v = PS.check_pdf(_pdf([x for t in items for x in t]), [(k, n) for n, k in read], pin_count=5, part="TPS7D01DBVR",
                     package=DBV, blank=True)
    return v["status"]


def test_control_this_parts_own_title_and_another_package_by_name():
    if not _has_pdfium():
        return
    assert _asked(SC70, _table(SC70, "Table 5-1. Pin Functions: DBV Package")) == "agreed"      # (the title is its own)
    assert _asked(SC70, _table(SC70, "Table 5-1. Pin Functions: SC70 Package")) != "agreed"


def test_a_table_titled_by_another_packages_code_confirms_nothing():
    if not _has_pdfium():
        return
    assert _asked(SC70, _table(SC70, "Table 5-1. Pin Functions: DCK Package")) != "agreed"


def test_a_table_titled_for_another_device_in_brackets_confirms_nothing():
    if not _has_pdfium():
        return
    assert _asked(SC70, _table(SC70, "Table 5-2. Pin Functions (TPS7D02)")) != "agreed"      # TI's own form (TPS2051B sheet, p. 4)


def test_this_parts_own_table_with_other_numbers_is_an_objection():
    """The DBV table stands on the same page and leaves out the no-connect pin 4: not 'a whole table of these pins', so
    pin_grid.check says nothing about it, and the DCK table under it confirms EN on pin 1 for a part with IN there."""
    if not _has_pdfium():
        return
    own = [("IN", "1"), ("GND", "2"), ("EN", "3"), ("OUT/SNS", "5")]
    other = [("EN", "1"), ("GND", "2"), ("NC", "3"), ("IN", "4"), ("OUT/SNS", "5")]
    for a, b in (("Table 5-1. Pin Functions: DBV Package", "Table 5-2. Pin Functions: DCK Package"),
                 ("Table 5-1. Pin Functions", "Table 5-2. Pin Functions")):
        assert _asked(other, _table(own, a), _table(other, b, top=540)) != "agreed", (a, b)


def test_a_larger_packages_table_is_no_objection():
    """W25Q128JV: the SO-16's table on the next page gives pin 2 another name than the SO-8 has."""
    if not _has_pdfium():
        return
    own = [("IN", "1"), ("GND", "2"), ("EN", "3"), ("NR/FB", "4"), ("OUT", "5")]
    larger = [("NC", "1"), ("IN", "2"), ("NC", "3"), ("NC", "4"), ("GND", "5"), ("EN", "6"), ("NR/FB", "7"), ("OUT", "8")]
    assert _asked(own, _table(own, "Table 5-1. Pin Functions"), _table(larger, "Table 5-2. Pin Functions", top=540)) == "agreed"
