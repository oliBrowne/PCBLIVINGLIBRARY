"""Parts that got no footprint though their datasheet prints what was missing (2026-12-24). Each rule has the wrong parts it
could have released beside the right one it was made for: those stay held.
Plain functions: python3 -m tests.run_all test_read_gaps_1224"""
import copy

from ecadlib import datasheet as D, drawing_check as DC

H, V = "horizontal", "vertical"


def dim(kind, axis, value=None, lo=None, hi=None):
    return {"kind": kind, "axis": axis, "value": value, "min": lo, "max": hi}


def pad(x, y, w, h, hole=0.0, num="", ep=False):
    return {"num": num, "c": (x, y), "s": (w, h), "hole": (hole, hole), "ep": ep}


def land_of(gap, long_, wide, **kw):
    c = (gap + long_) / 2
    return [pad(-c, 0, long_, wide, **kw), pad(c, 0, long_, wide, **kw)]


# ------------------------------------------------------------------ the two numbers of an SMD can's name (EEE-FK1C221P)
def can(name="CP_Elec_8x6.2mm", base=8.3, long_=8.3, height=6.2):
    return {"name": name, "package_type": "chip", "pin_count": 2, "body_width": {"nom": base}, "body_length": {"nom": long_},
            "height_max": height}


def body_said(spec):
    review = []
    D.self_check(spec, {"pins": [{"num": "1"}, {"num": "2"}]}, review)
    return any("name says body" in str(r) for r in review)


def test_a_cans_name_is_its_diameter_and_height():
    assert not body_said(can()) and not body_said(can("CP_Elec_8x10.2mm", height=10.2))
    assert not body_said(can(long_=9.0))                               # over the terminals


def test_a_cans_name_that_is_not_its_drawing_is_still_said():
    assert body_said(can(base=6.6, long_=6.6))                         # the 6.3 mm can's row
    assert body_said(can(base=10.3, long_=10.3))                       # the 10 mm can's
    assert body_said(can(height=10.2)) and body_said(can(height=None))
    assert body_said(can("L_8x6.2mm")) and body_said(can("CP_Elec_6.2x8mm"))
