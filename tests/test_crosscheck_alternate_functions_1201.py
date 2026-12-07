"""A second read that names only one function of a multi-function pin (MCP test 2026-12-01): ATmega328P pin 29 read
as 'PC6/~{RESET}' and 'PC6' held the part as a pin-name disagreement. It is the same pin, as pin_drawing already
compares KiCad's names with a drawing's."""
from ecadlib import crosscheck as CC

BASE = [("1", "PD3"), ("2", "PD4"), ("28", "PC5"), ("30", "PD0")]


def _fields(a, b):
    return [d["field"] for d in CC.compare_pins(BASE + [("29", a)], BASE + [("29", b)])]


def test_a_pin_read_with_and_without_its_other_functions_agrees():
    for a, b in (("PC6/~{RESET}", "PC6"), ("PC6", "PC6/~{RESET}"), ("TOSC1/PB6", "PB6"), ("PB6", "XTAL1/TOSC1/PB6")):
        assert _fields(a, b) == [], (a, b)


def test_another_pin_a_lost_mark_or_a_shared_function_still_disagrees():
    for a, b in (("PC6/~{RESET}", "PC5"),             # another pin
                 ("PC6/~{RESET}", "RESET"),           # the active-low mark in one read only
                 ("PB5/SCK", "PB5/MISO"),             # functions that are not one inside the other
                 ("~{RESET}/PB5", "RESET/PB5")):
        assert "pin_names" in _fields(a, b), (a, b)
    # 'OC1B' alone fits two pins of the first read: not taken for either
    d = CC.compare_pins([("1", "OC1B/PB3"), ("2", "OC1B/PB4")], [("1", "OC1B"), ("2", "OC1B")])
    assert [x["field"] for x in d] == ["pin_names"], d
