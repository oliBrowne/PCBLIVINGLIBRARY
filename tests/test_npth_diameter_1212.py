"""An unplated hole a read gives only as its diameter is drilled at that diameter (USB4105-GF-A's two pegs, "2x Ø0.65",
free MCP batch 2026-12-12: the footprint was not built, "a npth pad needs a drill")."""
from ecadlib import footprint_adv as FA


def _spec(*holes):
    pads = [{"number": "1", "x": -1.0, "y": 0.0, "w": 0.6, "h": 1.2, "type": "smd"},
            {"number": "2", "x": 1.0, "y": 0.0, "w": 0.6, "h": 1.2, "type": "smd"}] + list(holes)
    return {"package_type": "custom", "pad_table": {"unit": "mm", "view": "top", "y_axis": "up", "origin": "center",
                                                    "pads": pads}}


def test_a_hole_given_as_a_diameter_is_drilled_at_it():
    pads = FA.table_layout(_spec({"number": "", "x": 0.0, "y": 2.0, "d": 0.65, "type": "npth"}))[0]
    hole = [p for p in pads if p["kind"] == "np_thru_hole"]
    assert len(hole) == 1 and hole[0]["drill"] == (0.65, 0.65) and (hole[0]["w"], hole[0]["h"]) == (0.65, 0.65), hole


def test_a_given_drill_still_wins_over_the_diameter():
    pads = FA.table_layout(_spec({"number": "", "x": 0.0, "y": 2.0, "d": 1.0, "drill": 0.8, "type": "npth"}))[0]
    assert [p["drill"] for p in pads if p["kind"] == "np_thru_hole"] == [(0.8, 0.8)]


def test_a_plated_hole_with_no_drill_still_fails():
    try:
        FA.table_layout(_spec({"number": "3", "x": 0.0, "y": 2.0, "d": 1.2, "type": "tht"}))
    except ValueError as e:
        assert "needs a drill" in str(e)
    else:
        raise AssertionError("a plated hole's copper is not its hole: a missing drill is still an error")


def test_an_npth_with_no_size_and_no_drill_still_fails():
    try:
        FA.table_layout(_spec({"number": "", "x": 0.0, "y": 2.0, "type": "npth"}))
    except ValueError as e:
        assert "no size" in str(e) or "needs a drill" in str(e)
    else:
        raise AssertionError("a hole with nothing to size it by is an error")
