"""A pitch the read's own lead places confirm is not "unit or reading error?" (2026-12-21).

BTS6143D (Infineon PG-TO252-5-11 outline: pitch 1.14 boxed, lead centres -2.28 -1.14 1.14 2.28): 1.14 mm is no entry of the
standard-pitch list, so a correct read was sent back for a second turn that changed nothing. When the read places its
leads (pin_positions) and two of them are one pitch apart, the pitch is given twice by the drawing; the list is for a
pitch nothing else in the read bears out."""
from ecadlib import datasheet as D

BASE = {"name": "TO-252-5_6.5x6.22mm_P1.14mm", "package_type": "gullwing", "pin_count": 5, "pitch": 1.14,
        "body_length": {"nom": 6.5}, "body_width": {"nom": 6.22}, "terminal_length": {"nom": 0.8},
        "terminal_width": {"nom": 0.6}, "lead_span": {"nom": 9.98},
        "tab": {"number": "3", "side": "R", "offset": 0, "width": {"nom": 5.7}}}
POS = [{"number": n, "side": "L", "offset": y} for n, y in (("1", -2.28), ("2", -1.14), ("4", 1.14), ("5", 2.28))]


def odd(spec):
    review = []
    D.self_check(spec, {"pins": [], "pin_table": {"rows": 5}}, review)
    return [r for r in review if "not a standard pitch" in r]


def test_a_pitch_the_lead_places_show_is_not_questioned():
    assert not odd(dict(BASE, pin_positions=POS))


def test_a_pitch_nothing_bears_out_is_still_questioned():
    assert odd(dict(BASE))                                         # no places
    assert odd(dict(BASE, pin_positions=[dict(p, offset=p["offset"] * 1.5) for p in POS]))   # places far from 1.14


def test_pitches_measured_on_real_parts_are_standard():
    # NCP662SQ (SC-82AB 1.3) and C3D02065E (4.58) were sent back for a second turn that changed nothing; 2.2 stays odd
    for e in (1.3, 4.58):
        assert not odd(dict(BASE, pitch=e)), e
    assert odd(dict(BASE, pitch=1.07)) and odd(dict(BASE, pitch=0.97)) and odd(dict(BASE, pitch=2.2))
