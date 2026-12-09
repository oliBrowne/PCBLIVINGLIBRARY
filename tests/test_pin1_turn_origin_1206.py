"""The half turn that puts pin 1 upper left is made about the footprint's origin, the package centre, not about the
middle of the pin centres (2026-12-06: an LED whose pads are 1.0 and 2.1 mm wide was turned about a point 0.275 mm
off its centre, so the origin ended up 0.55 mm off the body). The pad tables are SYNTHETIC.
    python3 -m tests.run_all test_pin1_turn_origin_1206"""
from ecadlib import footprint_adv as A


def _spec(pads, length, width):
    return {"name": "X", "package_type": "custom", "pin_count": sum(p["number"] != "MP" for p in pads), "body_length": {"nom": length},
            "body_width": {"nom": width},
            "pad_table": {"unit": "mm", "y_axis": "down", "view": "top", "origin": "center", "pads": pads}}


def test_an_led_with_unequal_pads_is_turned_about_its_centre():
    # 2835 LED, pin 1 (cathode, 1.0 mm wide) on the right, pin 2 (2.1 mm, the heat pad) on the left; centred body
    spec = _spec([{"number": "1", "x": 1.2, "y": 0, "w": 1.0, "h": 2.0, "type": "smd"},
                  {"number": "2", "x": -0.65, "y": 0, "w": 2.1, "h": 2.0, "type": "smd"}], 3.5, 2.8)
    pads, body, _, _, _, notes = A.table_geometry(spec)
    p = {q["num"]: q for q in pads}
    assert any("upper left" in n for n in notes), notes
    assert (p["1"]["x"], p["2"]["x"]) == (-1.2, 0.65), (p["1"]["x"], p["2"]["x"])
    assert body == (-1.75, -1.4, 1.75, 1.4), body                     # the origin is still the body's centre
    left, right = p["1"]["x"] - p["1"]["w"] / 2, p["2"]["x"] + p["2"]["w"] / 2
    assert abs(left + right) < 1e-9, (left, right)                    # the copper stays centred on it


def test_a_connector_whose_pins_are_off_centre_keeps_its_mounting_pads_on_the_body():
    # one row of pins along the bottom edge, pin 1 at the right; two mounting pads near the top edge
    pins = [{"number": str(i + 1), "x": 1.5 - i, "y": 1.5, "w": 0.6, "h": 1.2, "type": "smd"} for i in range(4)]
    mounts = [{"number": "MP", "x": x, "y": -1.0, "w": 1.0, "h": 1.6, "type": "smd"} for x in (-3.0, 3.0)]
    pads, body, _, _, _, notes = A.table_geometry(_spec(pins + mounts, 7.0, 4.0))
    p = {q["num"]: q for q in pads if q["role"] == "pin"}
    assert any("upper left" in n for n in notes), notes
    assert (p["1"]["x"], p["1"]["y"]) == (-1.5, -1.5) and (p["4"]["x"], p["4"]["y"]) == (1.5, -1.5), p
    assert body == (-3.5, -2.0, 3.5, 2.0), body
    mp = sorted((q["x"], q["y"]) for q in pads if q["role"] != "pin")
    assert mp == [(-3.0, 1.0), (3.0, 1.0)], mp                        # still inside the body, not 3 mm below it
