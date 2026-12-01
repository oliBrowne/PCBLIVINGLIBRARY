"""A pin printed "NO CONNECTION" is an NC pin: a second read that spells it out agrees with "NC" (2026-12-01, 1000-part
replay: a three-lead diode's maker land was held only over this spelling). Plain functions:
python3 -m tests.run_all test_no_connection_name_1201"""
from ecadlib import crosscheck as C


def test_no_connection_is_nc():
    assert C.names_agree("NC", "NO CONNECTION")
    assert C.names_agree("No Connection", "N.C.")
    assert C.compare_pins([(1, "A"), (2, "NC"), (3, "K")], [(1, "A"), (2, "NO CONNECTION"), (3, "K")]) == []


def test_a_named_pin_is_still_no_nc():
    assert not C.names_agree("K", "NO CONNECTION")
    assert not C.names_agree("NO CONNECTION", "GND")
    out = C.compare_pins([(1, "A"), (2, "K"), (3, "NC")], [(1, "A"), (2, "NO CONNECTION"), (3, "K")])
    assert out and out[0]["field"] == "pin_names"
