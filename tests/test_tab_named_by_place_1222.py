"""A tab the second read names by where it is ("CASE", "TAB"), not by what it carries. C3D08060G and C3D02065E
(Wolfspeed) print only PIN 1, PIN 2 and CASE on a diode drawing: the first read names the tab K from the drawing, the
second gives the printed word, and both parts were held for "3 K vs 3 CASE" (110-part benchmark, 2026-12-21). A place
is no name, as "PIN 1" is none (test_crosscheck_names_turn_1207): nothing was compared, so the pin names are unchecked
and wait for a person; they never agree on it."""
import copy

import pytest

from ecadlib import crosscheck as CC
from tests.test_stdparts_tab_package_1023 import C3D02065E as C3D

FIRST = [("1", "K"), ("2", "A"), ("3", "K")]
fields = lambda *a, **k: [d["field"] for d in CC.compare_pins(*a, **k)]


def check(pins, first_pins=FIRST, first=C3D, **over):
    second = {k: v for k, v in dict(copy.deepcopy(C3D), **over).items() if v is not None}
    c = CC.against_read(CC.critical(first), CC.critical(second), first_pins, pins)
    c.update(source="second read", against="second read (m)")
    CC._settle_tab([c], first, first_pins)
    return c


def test_the_benchmark_answer_is_no_disagreement_and_no_agreement():
    ep = {"length": {"nom": 5.21}, "width": {"nom": 4.32}}          # the second read counts the tab as an exposed pad
    for pins in ([("1", "PIN 1"), ("2", "PIN 2"), ("3", "CASE")], [("1", "K"), ("2", "A"), ("3", "CASE")]):
        c = check(pins, tab=None, pin_count=2, exposed_pad=ep)
        assert c["status"] == "agreed", c["disagreed"]
        assert "pin_names" in c["not_compared"] and "pin_names" not in c["agreed"]
        assert CC.pins_status([c]) == "unchecked"


@pytest.mark.parametrize("place", ["CASE", "case", "TAB", "Tab", "Case (tab)", "metal tab", "Mounting base", "mb",
                                   "heatsink", "Heat Sink", "FIN", "flange"])
def test_the_words_for_a_tab(place):
    assert fields(FIRST, [("1", "K"), ("2", "A"), ("3", place)], tab="3") == []


def test_only_the_tab_under_its_own_number():
    second = [("1", "K"), ("2", "CASE"), ("3", "K")]
    assert fields(FIRST, second, tab="3") == ["pin_names"]           # a lead called the case: the numbering differs
    assert fields(FIRST, [("1", "K"), ("2", "A"), ("3", "CASE")]) == ["pin_names"]      # no tab in the first read
    # SOT-223's tab is lead 2 again: its number is a lead's, so a place there still differs
    sot = [("1", "GND"), ("2", "OUT"), ("3", "IN")]
    spec = dict(copy.deepcopy(C3D), tab=dict(C3D["tab"], number="2"))
    assert CC.critical(spec)["own_tab"] is None
    assert check([("1", "GND"), ("2", "TAB"), ("3", "IN")], sot, spec)["status"] == "disagreed"


def test_a_real_name_on_the_tab_still_differs():
    for name in ("A", "NC", "DNC", "GND", "CASE A", "CASE_TEMP", "~{K}", "ANODE (CASE)", "K/CASE2"):
        want = [] if CC.names_agree("K", name) and "~" not in name else ["pin_names"]
        assert fields(FIRST, [("1", "K"), ("2", "A"), ("3", name)], tab="3") == want, name
    assert fields(FIRST, [("1", "K"), ("2", "A"), ("3", "ANODE (CASE)")], tab="3") == ["pin_names"]


def test_the_symbols_own_place_name_is_not_excused():
    # the first read is the symbol built: "CASE" there against a second read that found the net is a lead to follow
    assert fields([("1", "K"), ("2", "A"), ("3", "CASE")], FIRST, tab="3") == ["pin_names"]


def test_the_other_pins_are_compared_as_before():
    assert fields(FIRST, [("1", "A"), ("2", "K"), ("3", "CASE")], tab="3") == ["pin_names"]     # polarity turned
    # the tab's name on a lead the first read calls something else, or leaves unnamed
    assert fields([("1", ""), ("2", "A"), ("3", "K")], [("1", "K"), ("2", "A"), ("3", "CASE")], tab="3") == ["pin_names"]
    # an active-low mark in one read only (LTC2942-1) is an inverted pin, tab or no tab
    assert fields([("1", "~{AL}/CC"), ("2", "A"), ("3", "K")], [("1", "AL/CC"), ("2", "A"), ("3", "CASE")], tab="3") \
        == ["pin_names"]


def test_a_place_against_a_place_or_ground_agrees_as_before():
    first = [("1", "IN"), ("2", "OUT"), ("3", "GND")]
    second = [("1", "IN"), ("2", "OUT"), ("3", "TAB")]
    assert fields(first, second, tab="3") == [] and CC.names_compared(first, second, tab="3")


def test_the_makers_printed_land_goes_before_the_tables():
    # C3D08060G: the read is KiCad's TO-263-2_TabPin1 by its lead places, and it also gives Wolfspeed's whole land, the
    # leads' and the tab's: that one is built (standard_land = "auto"), and the table's only where the read has none
    mm = lambda a, b: {"min": a, "max": b}
    spec = {"name": "TO-263-2", "package_type": "gullwing", "pin_count": 3, "pitch": 2.54, "body_length": mm(10.04, 10.28),
            "body_width": mm(8.89, 9.4), "lead_span": mm(14.73, 15.75), "terminal_length": mm(2.29, 2.79),
            "terminal_width": mm(0.71, 0.94),
            "pin_positions": [{"number": "1", "side": "L", "offset": -2.54}, {"number": "2", "side": "L", "offset": 2.54}],
            "tab": {"number": "3", "side": "R", "offset": 0, "width": mm(7.88, 8.08), "length": mm(6.48, 8.23)},
            "land": {"pad_length": 3.556, "pad_width": 1.54, "pad_center": 6.217, "tab_length": 8.89, "tab_width": 10.668,
                     "tab_center": 3.55}}
    second = dict({k: v for k, v in spec.items() if k not in ("tab", "land", "pin_positions")}, pin_count=2,
                  exposed_pad={"length": mm(6.48, 8.23), "width": mm(7.88, 8.08)})
    for land, table, settled in ((spec["land"], None, "maker land"), (None, "TO-263-2_TabPin1", "standard table")):
        s = {k: v for k, v in dict(spec, land=land).items() if v is not None}
        c = CC.against_read(CC.critical(s), CC.critical(second), FIRST, [("1", "PIN 1"), ("2", "PIN 2"), ("3", "CASE")])
        c.update(source="second read", against="second read (m)")
        assert CC._settle_tab([c], s, FIRST) == table
        assert c["status"] == "agreed" and c["settled"] == settled, c
