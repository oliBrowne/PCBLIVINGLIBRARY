"""A connector's mounting pads are not a two-pad part's land (MCP test 2026-12-12).

1.0K-FX-10PWB-RL has 10 pins, read as an array, and 2 mounting pads. The land-text cross-check took the two mounting
pads for the part's land and said it "could not be cross-checked (a pad 2.3 mm long is too short for a 17.1 mm body)",
a reason that fits a resistor, not a connector. Only a part whose pad table is two pin pads is checked that way."""
from ecadlib import land_text as LT

CHIP = {"package_type": "chip", "pin_count": 2, "body_length": 2.0, "body_width": 1.25,
        "pad_table": {"unit": "mm", "pads": [{"number": "1", "x": -0.95, "y": 0, "w": 0.9, "h": 1.3},
                                             {"number": "2", "x": 0.95, "y": 0, "w": 0.9, "h": 1.3}]}}
MOUNTS = [{"number": "MP1", "x": -7.3, "y": 0, "w": 2.3, "h": 3.0, "role": "mount"},
          {"number": "MP2", "x": 7.3, "y": 0, "w": 2.3, "h": 3.0, "role": "mount"}]


def test_a_two_pad_chip_is_still_checked():
    assert LT.two_pads(CHIP) == (0.9, 1.3, 1.9)


def test_a_connector_with_its_pins_in_an_array_is_not_a_two_pad_part():
    spec = {"package_type": "connector", "pin_count": 10, "body_length": 17.1, "body_width": 5.0,
            "pad_table": {"unit": "mm", "pads": MOUNTS,
                          "arrays": [{"start": 1, "count": 10, "pitch": 1.0, "x": -4.5, "y": -2.5, "w": 0.6, "h": 1.8}]}}
    assert LT.two_pads(spec) is None
    assert LT.check({}, spec)["why"] == "not a two-pad land"


def test_mounting_pads_alone_or_by_number_are_not_a_land():
    plain = [dict(p) for p in MOUNTS]
    for p in plain:
        p.pop("role")                                   # MP1/MP2 by number are mounting pads too
    for pads in (MOUNTS, plain):
        assert LT.two_pads({"package_type": "connector", "pad_table": {"unit": "mm", "pads": pads}}) is None


def test_a_part_that_says_it_has_more_pins_is_not_a_two_pad_part():
    assert LT.two_pads(dict(CHIP, pin_count=4)) is None


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
