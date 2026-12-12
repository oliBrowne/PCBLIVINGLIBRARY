"""A long connector is not a unit slip (MCP test 2026-12-09).

The Myoung BH-18650-A5BJ001-2D battery holder is 77.8 x 20.8 mm with two through-hole terminals. Its right read was
held as "body_length: 78.6 mm is implausible for an SMD package (unit mislabelled?)", so the part never reached the
check that says what really holds it (the drawing prints only the holes). A mil value labelled mm is still caught."""
from ecadlib import datasheet as D


def _holder(length, width=20.8, t="connector"):
    return {"package_type": t, "pin_count": 2,
            "body_length": {"min": length - 0.8, "nom": length, "max": length + 0.8},
            "body_width": {"min": width - 0.5, "nom": width, "max": width + 0.5},
            "pad_table": {"unit": "mm", "pads": [{"number": "1", "x": -36.15, "y": 0, "type": "tht", "drill": 2.5},
                                                 {"number": "2", "x": 36.15, "y": 0, "type": "tht", "drill": 2.5}]}}


def _unit_lines(review):
    return [r for r in review if "unit mislabelled" in r and r.startswith(("body_length", "body_width"))]


def test_an_18650_holder_body_is_plausible():
    review = []
    D.sanity(_holder(77.8), review)
    assert not _unit_lines(review), review


def test_a_dimm_socket_length_is_plausible_for_a_connector():
    review = []
    D.sanity(_holder(140.0, 8.0), review)
    assert not _unit_lines(review), review


def test_a_mil_value_labelled_mm_is_still_caught_on_a_connector():
    review = []
    D.sanity(_holder(3062.0, 819.0), review)
    assert any(r.startswith("body_length") for r in _unit_lines(review)), review


def test_an_smd_ic_keeps_the_60_mm_limit():
    review = []
    spec = {"package_type": "gullwing", "pin_count": 8, "pitch": 1.27,
            "body_length": {"min": 77.0, "nom": 77.8, "max": 78.6}}
    D.sanity(spec, review)
    assert any("implausible for an SMD package" in r for r in review), review


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
