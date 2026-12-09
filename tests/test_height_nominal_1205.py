"""A height printed only as a nominal (daily free-read test, 2026-12-05 and 12-06): to_spec kept height_max only
from a MAX, so a nominal-only height was left unresolved and the 3D body fell back to the family's default height
(SK6812-EC20's 0.65 mm got a 1.10 mm body; a relay's 17.1 mm and a terminal block's 8.40 mm were dropped). The
nominal is now used, with a note. The extractions are SYNTHETIC (made-up parts), not read from any datasheet."""
from ecadlib import ds_route as DR, footprint_gen as F
from tests.test_datasheet import dim
from tests.test_reader_holds_1021 import _so, run

NUMS = [str(i) for i in range(1, 9)]


def test_a_nominal_only_height_sets_the_3d_height_with_a_note():
    res = run(_so("SOIC-8_P1.27mm", NUMS, 8, height_max=dim("A", None, 1.5, None, page=20)))
    assert res["spec"]["height_max"] == 1.5, res["spec"]
    assert "height_max" not in (res["spec"].get("unresolved") or []), res["spec"]
    assert any("only a nominal height (1.5 mm)" in r for r in res["needs_review"]), res["needs_review"]
    assert not any("height not read" in r for r in res["needs_review"]), res["needs_review"]
    kind, why = DR.assess(res)
    assert kind == "ok", (kind, why)
    F.build(res["spec"])


def test_a_max_still_wins_and_a_blank_height_is_still_not_read():
    res = run(_so("SOIC-8_P1.27mm", NUMS, 8, height_max=dim("A", 1.35, 1.5, 1.75, page=20)))
    assert res["spec"]["height_max"] == 1.75, res["spec"]
    assert not any("only a nominal height" in r for r in res["needs_review"]), res["needs_review"]
    res = run(_so("SOIC-8_P1.27mm", NUMS, 8, height_max=None, unresolved=["height_max"]))
    assert "height_max" not in res["spec"]
    assert any("height not read" in r for r in res["needs_review"]), res["needs_review"]
