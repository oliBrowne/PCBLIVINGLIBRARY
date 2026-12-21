"""A two-terminal chip's printed land is checked against its length, where its pads are, not its width (daily MCP test
2026-12-14: Quectel's YC0010AA chip antenna, 5.2 x 2.0 mm, pads 1 x 2 mm with a 4.2 mm gap, so 2.6 mm from the
centre; the read was refused as "pad_center 2.6 mm puts the pads past the leads (body_width max 2.2 mm)")."""
from ecadlib import datasheet as D, footprint_gen as F


def antenna(**kw):
    s = {"name": "YC0010AA", "package_type": "chip", "pin_count": 2,
         "body_length": {"min": 5.0, "nom": 5.2, "max": 5.4}, "body_width": {"min": 1.8, "nom": 2.0, "max": 2.2},
         "terminal_length": {"min": 0.4, "nom": 0.5, "max": 0.6}, "height_max": 1.3,
         "land": {"pad_length": 1.0, "pad_width": 2.0, "pad_center": 2.6}}
    s.update(kw)
    return s


def past(msgs):
    return [m for m in msgs if "puts the pads past the leads" in m]


def test_a_long_chips_land_at_its_ends_is_not_refused():
    assert not past(F.sanity(antenna()))
    review = []
    D.sanity(antenna(), review)
    assert not past(review), review


def test_a_land_past_the_chips_ends_still_is():
    bad = antenna(land={"pad_length": 1.0, "pad_width": 2.0, "pad_center": 5.2})   # the gap read as the centre distance
    assert past(F.sanity(bad))
    review = []
    D.sanity(bad, review)
    assert past(review)


def r0603(pad_center):
    return {"name": "R0603", "package_type": "chip", "pin_count": 2,
            "body_length": {"min": 1.5, "nom": 1.6, "max": 1.7}, "body_width": {"min": 0.7, "nom": 0.8, "max": 0.9},
            "terminal_length": {"min": 0.2, "nom": 0.3, "max": 0.4}, "height_max": 0.55,
            "land": {"pad_length": 0.9, "pad_width": 0.95, "pad_center": pad_center}}


def ends(msgs):
    return [m for m in msgs if "puts the pads past the part's ends" in m]


def test_a_chips_land_read_as_the_full_centre_distance_is_held():
    # review 2026-12-15: an 0603 read with its 1.6 mm centre-to-centre as pad_center (0.8 belongs) puts both pads
    # clear of the part; checked against body_width (main) it was caught, against body_length alone it was not
    bad = r0603(1.6)
    assert ends(F.sanity(bad))
    review = []
    D.sanity(bad, review)
    assert ends(review), review


def test_a_normal_0603_land_and_the_antenna_pass_the_ends_check():
    for s in (r0603(0.78), antenna()):
        assert not ends(F.sanity(s)) and not past(F.sanity(s))
        review = []
        D.sanity(s, review)
        assert not ends(review) and not past(review), review
