"""A three-terminal part's pin list printed "1- Ground/Adjust" is its pin table, and its pin 3 is no exposed pad.

MCP test 2026-12-15, AMS1117-3.3 (SOT-223): page 1 prints "PIN CONNECTIONS ... 1- Ground/Adjust / 2- VOUT / 3- VIN".
The text check read no row there (the number has the dash glued on, and 'Ground/Adjust' was no ground name), took
VI=3 for an exposed pad (three pins and no pin count), matched GND and VO in the 8-pin SOIC drawing beside it and said
"page 1's table names 2 of 3 pins: the exposed pad VI=3 is not printed as this part's exposed pad", so KiCad's
GND/VO/VI pinout stayed held as "from the family table". The page text below is a short stand-in, not the PDF's."""
from ecadlib import pin_text as PT

PINS = [("1", "GND"), ("2", "VO"), ("3", "VI")]
PAGE = "PIN CONNECTIONS\n\n3 PIN FIXED/ADJUSTABLE\nVERSION\n\n1- Ground/Adjust\n2- VOUT\n3- VIN\n\nSOT-223 Top View\n"


def test_a_dash_list_confirms_the_three_pins_and_a_wrong_order_does_not():
    v = PT.check({1: PAGE}, PINS)
    assert v["status"] == "agreed" and v["pins"] == 3, v
    swapped = PAGE.replace("1- Ground/Adjust", "1- VIN").replace("3- VIN", "3- Ground/Adjust")
    assert PT.check({1: swapped}, PINS)["status"] != "agreed"


def test_pin_3_of_a_three_terminal_part_is_no_exposed_pad():
    assert PT._ep_pin(PINS) is None
    v = PT.check({1: "8L SOIC\nGND/ADJ 1\nVOUT 2\n"}, PINS)
    assert v["status"] != "agreed" and "exposed pad" not in v["why"], v
    # a pin count still lets the pad above it be one, and a pad by a pad's name stays one
    assert PT._ep_pin(PINS, pin_count=2) == ("3", "VI")
    assert PT._ep_pin([("1", "A"), ("2", "B"), ("3", "EP")]) == ("3", "EP")
    assert PT._ep_pin([("1", "A"), ("2", "B"), ("3", "C"), ("4", "PAD")]) == ("4", "PAD")
