"""A pitch printed only as a range is built on the standard pitch at its middle (MCP test 2026-12-12).

onsemi's TO-220 outline (CASE 221AB, MC78M05CTG) prints the lead spacing G as 2.42-2.66 mm (0.095-0.105 in) with no
nominal. The read was refused as "no nominal value printed" and asked for every page, which can only print the same
range. The middle of such a range is the grid the pins are on; a range whose middle is no standard pitch, or a range
too wide to trust, still holds. The extractions are SYNTHETIC (made-up parts), not read from any datasheet."""
from ecadlib import datasheet as D, ds_route as DR
from tests.test_datasheet import dim
from tests.test_reader_holds_1021 import _so, run

NUMS = [str(i) for i in range(1, 9)]


def test_a_range_around_a_standard_pitch_builds_with_a_note():
    res = run(_so("SOIC-8", NUMS, 8, pitch=dim("e", 1.17, None, 1.37, page=20)))
    assert res["spec"]["pitch"] == 1.27, res["spec"]
    assert any("its middle, 1.27 mm, is a standard pitch" in r for r in res["needs_review"]), res["needs_review"]
    assert not any("no nominal value printed" in r for r in res["needs_review"]), res["needs_review"]
    assert DR.assess(res) == ("ok", []), DR.assess(res)


def test_the_to220_range_in_inches_and_mm():
    assert D.range_pitch("pitch", {"min": 2.42, "max": 2.66}) == 2.54
    assert D.range_pitch("pitch", {"min": round(0.095 * 25.4, 4), "max": round(0.105 * 25.4, 4)}) == 2.54


def test_a_range_off_the_grid_or_too_wide_still_holds():
    res = run(_so("SOIC-8", NUMS, 8, pitch=dim("e", 1.2, None, 1.4, page=20)))
    assert "pitch" not in res["spec"], res["spec"]
    assert any("pitch: no nominal value printed" in r for r in res["needs_review"]), res["needs_review"]
    assert DR.assess(res)[0] == "incomplete"
    assert D.range_pitch("pitch", {"min": 0.5, "max": 3.0}) is None        # middle 1.75: no grid, and far too wide
    assert D.range_pitch("pitch", {"min": 0.9, "max": 1.64}) is None       # middle 1.27, but +/- 29 %


def test_only_the_pitch_and_never_a_one_sided_value():
    assert D.range_pitch("body_length", {"min": 2.42, "max": 2.66}) is None
    assert D.range_pitch("pitch", {"min": 2.42}) is None
    assert D.range_pitch("pitch", {"nom": 2.54, "min": 2.42, "max": 2.66}) is None


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
