"""A tab the second read names by where it is ("CASE", "TAB"), not by what it carries. C3D08060G and C3D02065E
(Wolfspeed) print only PIN 1, PIN 2 and CASE on a diode drawing: the first read names the tab K from the drawing, the
second gives the printed word, and both parts were held for "3 K vs 3 CASE" (110-part benchmark, 2026-12-21). A place
is no name, as "PIN 1" is none (test_crosscheck_names_turn_1207): nothing was compared, so the pin names are unchecked
and wait for a person; they never agree on it."""
import copy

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


def test_the_words_for_a_tab():
    for place in ["CASE", "case", "TAB", "Tab", "Case (tab)", "metal tab", "Mounting base", "mb", "heatsink", "Heat Sink", "FIN", "flange"]:
        assert fields(FIRST, [("1", "K"), ("2", "A"), ("3", place)], tab="3") == [], place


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
