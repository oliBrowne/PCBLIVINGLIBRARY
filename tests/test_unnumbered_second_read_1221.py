"""A second read of pins the datasheet prints no numbers for (2026-12-21).

GBU4A and KBU4A (Vishay bridge rectifier outlines: leads marked ~ ~ + - only): the first read numbered the leads 1 to 4
left to right, the second gave the same four marks with no numbers, and compare_pins called that "4 pins, only here: 1, 2,
3, 4 vs 1 pins, only here: (blank)". The same names in the same order agree; different names or order still differ."""
from ecadlib import crosscheck as CC

FIRST = [("1", "-"), ("2", "~"), ("3", "~"), ("4", "+")]


def test_unnumbered_names_in_the_same_order_agree():
    assert CC.compare_pins(FIRST, [("", "-"), ("", "~"), ("", "~"), ("", "+")]) == []


def test_other_order_or_names_still_differ():
    assert CC.compare_pins(FIRST, [("", "+"), ("", "~"), ("", "~"), ("", "-")])
    assert CC.compare_pins(FIRST, [("", "-"), ("", "~"), ("", "+")])               # a pin short
    assert CC.compare_pins(FIRST, [("", "-"), ("", "~"), ("", "~"), ("", "NC")])


def test_a_second_read_with_some_numbers_is_compared_as_before():
    assert CC.compare_pins(FIRST, [("1", "-"), ("", "~"), ("3", "~"), ("4", "+")])


def test_function_names_are_not_marks():
    # a G D S list in function order says nothing of which pin is which (review of #447)
    assert CC.compare_pins([("1", "G"), ("2", "D"), ("3", "S")], [("", "G"), ("", "D"), ("", "S")])
