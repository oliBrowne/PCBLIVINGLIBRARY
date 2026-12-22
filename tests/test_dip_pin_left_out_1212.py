"""A DIP with a pin place left out is a plain DIP (daily MCP test 2026-12-12: ST's VIPER06XN, DIP-7, a DIP-8 with
pin 6 left out for the high-voltage gap; KiCad's DIP-8-N6_W7.62mm). The assistant's right read was held three times
over: "pins missing ['6'] (expected 1..7)", "name DIP-8-N6_W7.62mm says 8 pins, pin_count is 7", and then a build
failure because KiCad's DIP holes were only put into a table numbered 1..N."""
import copy

from ecadlib import datasheet as D

BLANK = {"default_pad": {"type": "tht"}}


def viper(pads=None, arrays=None):
    t = {"unit": "mm", "y_axis": "down", "view": "top", "origin": "pin1", "footprint_origin": "pin1",
         "default_pad": dict(BLANK["default_pad"]),
         "arrays": [{"count": 4, "x": 0, "y": 0, "dx": 0, "dy": 2.54, "first_number": 1}] if arrays is None else arrays,
         "pads": [{"number": "5", "x": 7.62, "y": 7.62}, {"number": "7", "x": 7.62, "y": 2.54},
                  {"number": "8", "x": 7.62, "y": 0}] if pads is None else pads}
    return {"name": "DIP-8-N6_W7.62mm", "package_type": "custom", "pin_count": 7, "pitch": 2.54,
            "body_length": {"min": 6.1, "nom": 6.35, "max": 7.11}, "body_width": {"min": 9.02, "nom": 9.27, "max": 10.16},
            "terminal_width": {"min": 0.36, "nom": 0.46, "max": 0.56}, "unresolved": [], "pad_table": t}


def axis(spec):
    """dip_axis on the table laid out with KiCad's DIP pad (as standard_dip_holes does for a blank one)."""
    return D.dip_axis(D._unsized_dip(spec))


PINS = [{"num": k, "name": n, "type": "passive"} for k, n in
        (("1", "GND"), ("2", "VDD"), ("3", "LIM"), ("4", "FB"), ("5", "COMP"), ("7", "DRAIN"), ("8", "DRAIN"))]


def test_a_dip_8_with_pin_6_left_out_is_a_plain_dip_and_gets_kicads_holes():
    spec = viper()
    assert axis(spec) == "x"
    got = D.standard_dip_holes(spec)
    assert got and got["pad_table"]["default_pad"]["drill"] == 0.8 and got["pad_table"]["default_pad"]["d"] == 1.6


def test_its_pins_and_name_are_not_held():
    spec, review = viper(), []
    ext = {"pins": copy.deepcopy(PINS), "pin_table": {"rows": 7}}
    D.check_pins(spec, ext, review)
    assert not [r for r in review if "pins missing" in r or "not on the footprint" in r], review
    review = []
    D.self_check(spec, ext, review)
    assert not [r for r in review if "says 8 pins" in r], review


def test_a_pin_off_its_place_or_a_gap_too_wide_is_no_plain_dip():
    off = viper(pads=[{"number": "5", "x": 7.62, "y": 7.62}, {"number": "7", "x": 7.62, "y": 5.08},   # 7 at 6's place
                      {"number": "8", "x": 7.62, "y": 0}])
    assert axis(off) is None
    no_last = viper(pads=[{"number": "5", "x": 7.62, "y": 7.62}, {"number": "6", "x": 7.62, "y": 5.08},
                          {"number": "7", "x": 7.62, "y": 2.54}])          # pin 8 gone: pin n gives the turn
    assert axis(no_last) is None
    mirrored = viper(pads=[{"number": "5", "x": -7.62, "y": 7.62}, {"number": "7", "x": -7.62, "y": 2.54},
                           {"number": "8", "x": -7.62, "y": 0}])           # a bottom view copied unmirrored
    assert axis(mirrored) is None
    sparse = dict(viper(arrays=[{"count": 2, "x": 0, "y": 0, "dx": 0, "dy": 2.54, "first_number": 1}],
                        pads=[{"number": "7", "x": 7.62, "y": 2.54}, {"number": "8", "x": 7.62, "y": 0}]), pin_count=4)
    assert axis(sparse) is None                                     # half the places gone: not a DIP


def test_a_full_dip_is_still_one():
    full = viper(pads=[{"number": str(k), "x": 7.62, "y": 2.54 * (8 - k)} for k in range(5, 9)])
    full["pin_count"], full["name"] = 8, "DIP-8_W7.62mm"
    assert axis(full) == "x"
    spec, review = full, []
    D.check_pins(spec, {"pins": [{"num": str(k), "name": f"P{k}", "type": "passive"} for k in range(1, 9)],
                        "pin_table": {"rows": 8}}, review)
    assert not review, review


def test_a_plain_dip_8_read_that_drops_a_pin_is_still_held():
    # independent review 2026-12-15: a DIP-8 read that drops pin 6 from both tables, pin_count 7, said nothing that
    # leaves the place out, yet passed every check that held it before
    spec = dict(viper(), name="DIP-8_W7.62mm")
    assert axis(spec) is None
    ext = {"pins": copy.deepcopy(PINS), "pin_table": {"rows": 7}}
    review = []
    D.check_pins(spec, ext, review)
    assert "symbol: pins missing ['6'] (expected 1..7)" in review, review
    assert "symbol: pins not on the footprint ['8']" in review, review
    review = []
    D.self_check(spec, ext, review)
    assert "self-check: name DIP-8_W7.62mm says 8 pins, pin_count is 7" in review, review


def test_the_part_saying_the_place_is_left_out_passes():
    for kw in ({"name": "DIP-7"}, {"name": "DIP-8_W7.62mm", "description": "DIP-8 with pin 6 removed"},
               {"name": "DIP-8_W7.62mm", "description": "PDIP-8, pin 6 omitted (creepage)"}):
        spec = dict(viper(), **kw)
        assert axis(spec) == "x", kw
        ext, review = {"pins": copy.deepcopy(PINS), "pin_table": {"rows": 7}}, []
        D.check_pins(spec, ext, review)
        D.self_check(spec, ext, review)
        assert not [r for r in review if "missing" in r or "not on the footprint" in r or "says 8" in r], (kw, review)
    wrong = dict(viper(), name="DIP-8_W7.62mm", description="pin 3 removed")    # names another place
    assert axis(wrong) is None


def test_a_pin_the_read_could_not_read_is_not_a_place_left_out():
    # review 2026-12-21: the unresolved list is what the read could not read, yet "pin 6 omitted" there let a DIP-8
    # read that had dropped pin 6 pass as a DIP with the place left out, and nothing else held it for the missing pin
    for w in ("pin 6 omitted: could not read its name", "pin 6 not present in the pin table"):
        spec = dict(viper(), name="DIP-8_W7.62mm", unresolved=[w])
        assert axis(spec) is None, w
        ext, review = {"pins": copy.deepcopy(PINS), "pin_table": {"rows": 7}}, []
        D.check_pins(spec, ext, review)
        assert "symbol: pins missing ['6'] (expected 1..7)" in review, (w, review)
