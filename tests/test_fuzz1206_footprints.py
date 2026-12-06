"""2026-12-06 property-based hunt (footprint generation): counterexamples found by fuzzing, as plain regression tests.
Run:  python3 -m tests.test_fuzz1206_footprints"""
import copy, json
from pathlib import Path

from tests.fixtures_lite import lite  # noqa: F401  (the suite's convention)

ROOT = Path(__file__).resolve().parent.parent


def _spec(name):
    return json.loads((ROOT / "ecadlib/package_specs" / f"{name}.json").read_text(encoding="utf-8"))


def _refused(spec, *words):
    """The spec passes the schema and build() refuses it with the project's ValueError naming every word."""
    from ecadlib import footprint_gen as FG
    FG.validate(spec)
    try:
        FG.build(copy.deepcopy(spec))
    except ValueError as e:
        assert all(w in str(e) for w in words), str(e)
        return
    raise AssertionError("built: " + json.dumps(spec)[:300])


def test_nominal_outside_its_min_max_is_refused():
    """{"min": 2.3, "nom": 100, "max": 2.9} passes the schema, and sanity() looked at min and max only while the
    builders draw the body (and the exposed pad, the tab) from nom: a D_SMA with body_width nom 100 was written with a
    100 mm body and courtyard and no error; nom 1e6 never came back (the checker walked a 1 km silk line)."""
    from ecadlib import footprint_gen as FG
    sma = _spec("D_SMA")
    for nom in (100, 30, 1e6, 0.01):
        _refused(dict(sma, body_width={"min": 2.3, "nom": nom, "max": 2.9}), "body_width", "nom")
    qfn = _spec("QFN-16-1EP_3x3mm_P0.5mm_EP1.75x1.75mm")
    _refused(dict(qfn, exposed_pad={"length": {"min": 1.65, "nom": 0.5, "max": 1.85}, "width": {"min": 1.65, "max": 1.85}}),
             "exposed_pad.length", "nom")
    sot = _spec("SOT-223-3_TabPin2")
    _refused(dict(sot, tab=dict(sot["tab"], width={"min": 2.9, "nom": 9.0, "max": 3.1})), "tab.width", "nom")
    for name in ("D_SMA", "QFN-16-1EP_3x3mm_P0.5mm_EP1.75x1.75mm", "SOT-223-3_TabPin2", "SOT-23", "LQFP-48_7x7mm_P0.5mm"):
        assert FG.sanity(_spec(name)) == [], name                       # the shipped specs still build
    ok = dict(sma, body_width={"min": 2.3, "nom": 2.3, "max": 2.9})        # nom on a bound is in range
    assert FG.sanity(ok) == []


def test_land_typed_in_mils_is_refused():
    """sanity() refuses a body, span or terminal over 60 mm ("looks like mils") but never looked at the maker's land,
    which becomes copper as given: a 0603 LED with land.pad_center 1000 (or 61, 39.37 mil for 1 mm typed as mm twice
    over) was written with its two pads a metre apart and no error from the generator or the checker."""
    from ecadlib import footprint_gen as FG
    led = _spec("LED_0603_1608Metric")
    for land in ({"pad_length": 1.5, "pad_width": 0.5, "pad_center": 1000.0},
                 {"pad_length": 0.8, "pad_width": 61, "pad_center": 0.8},
                 {"pad_length": 1e12, "pad_width": 0.8, "pad_center": 0.8}):
        _refused(dict(led, land=land), "land", "mils")
    qfn = _spec("QFN-16-1EP_3x3mm_P0.5mm_EP1.75x1.75mm")
    _refused(dict(qfn, land={"ep_across": 175, "ep_along": 175}), "land.ep_across", "mils")
    _refused(dict(qfn, land={"pad_length": 0.8, "pad_width": 0.25, "pad_center": 1.45, "pad_center_y": 145}), "land.pad_center_y")
    ok = dict(led, land={"pad_length": 0.8, "pad_width": 0.8, "pad_center": 0.8})
    FG.validate(ok)
    assert not FG.shorts(FG.build(ok)[1])
