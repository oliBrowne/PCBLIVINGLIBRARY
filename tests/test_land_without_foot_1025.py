"""A gullwing read that gives the maker's whole lead land (pad_length, pad_width, pad_center) but no foot length
(terminal_length) is built from that land, not held for the foot: the builder needs the foot only to work out an
IPC land, which the maker's land replaces. LTV-352T (benchmark 2026-10-25): Lite-On p11 prints the recommended land
(pads 0.8 x 1, rows 6.5 mm apart) and the outline leaves the foot undimensioned, so the read left terminal_length
unresolved and the part was held."""
import copy

from ecadlib import datasheet as D, ds_route as DR, footprint_gen as F

LTV = {"name": "SO-4", "description": "SO-4 optocoupler", "package_type": "gullwing", "pin_count": 4, "pitch": 2.54,
       "body_length": {"min": 3.4, "max": 3.8}, "body_width": {"min": 4.2, "max": 4.6},
       "lead_span": {"min": 6.8, "max": 7.2}, "terminal_width": {"min": 0.3, "max": 0.5}, "height_max": 2.1,
       "land": {"pad_length": 1.0, "pad_width": 0.8, "pad_center": 3.25}}


def test_the_makers_lead_land_builds_without_a_foot_length():
    _, rep = F.build(copy.deepcopy(LTV))
    assert rep["land_source"] == "datasheet" and rep["X"] == 0.8 and rep["Z"] == 7.5


def test_a_foot_length_is_still_needed_without_the_makers_land():
    s = copy.deepcopy(LTV)
    del s["land"]
    assert D.build_blockers(s) == ["terminal_length"]
    assert D.build_blockers(LTV) == []
    s = copy.deepcopy(LTV)
    s["land"] = {"ep_across": 2.0, "ep_along": 2.0}               # a thermal land only: the leads are IPC's
    assert D.build_blockers(s) == ["terminal_length"]


def test_a_tab_sized_from_the_foot_still_needs_it():
    s = copy.deepcopy(LTV)
    s["tab"] = {"number": 5, "side": "R", "offset": 0, "width": {"min": 3.0, "max": 3.2}}
    assert D.build_blockers(s) == ["terminal_length"]


def test_the_reads_unresolved_foot_is_dropped_when_its_land_sizes_the_leads():
    from tests import test_datasheet as TD
    pkg = copy.deepcopy(TD.GOOD["package"])
    keys = D.output_schema()["properties"]["package"]["properties"]["land"]["anyOf"][0]["properties"]
    d = lambda lab, mn, mx: TD.dim(lab, mn, None, mx, page=10, figure="Package outline")
    pkg.update({"name": "SO-4", "package_type": "gullwing", "pin_count": 4, "exposed_pad": None,
                "pins_left_right": None, "pins_top_bottom": None,
                "pitch": TD.dim("e", None, 2.54, None, page=10, figure="Package outline"),
                "body_length": d("D", 3.4, 3.8), "body_width": d("E1", 4.2, 4.6), "lead_span": d("E", 6.8, 7.2),
                "terminal_width": d("b", 0.3, 0.5), "terminal_length": None,
                "unresolved": ["terminal_length (foot length not dimensioned on the drawing)"],
                "land": dict(dict.fromkeys(keys), pad_length=1.0, pad_width=0.8, pad_center=3.25)})
    review = []
    spec, _ = D.to_spec(pkg, "LTV-352T", "ds.pdf", "m", 0, review)
    assert "unresolved" not in spec, spec.get("unresolved")
    assert any("terminal_length" in r and "maker's land" in r for r in review), review
    assert DR.assess({"spec": spec, "needs_review": []})[0] == "ok"
    pkg["land"] = None                                             # no land: the foot is still asked for
    spec, _ = D.to_spec(pkg, "LTV-352T", "ds.pdf", "m", 0, [])
    assert any(u.startswith("terminal_length") for u in spec["unresolved"]), spec.get("unresolved")


def test_the_schema_does_not_ask_for_a_foot_the_makers_land_makes_needless():
    # LTV-352T, stand-in run 2026-12-08: the all-pages read gave Lite-On's land and no foot, failed the schema on
    # "'terminal_length' is a required property", and the route kept the 6-page read with no land, which built nothing
    review = []
    assert D.schema_check(copy.deepcopy(LTV), review) and review == []
    assert DR.assess({"spec": copy.deepcopy(LTV), "needs_review": review})[0] == "ok"
    for s in ({k: v for k, v in LTV.items() if k != "land"},
              dict(copy.deepcopy(LTV), land={"ep_across": 2.0, "ep_along": 2.0}),
              dict(copy.deepcopy(LTV), tab={"number": 5, "side": "R", "offset": 0, "width": {"min": 3.0, "max": 3.2}})):
        review = []                                    # no land, a thermal land only, a tab sized from the foot: asked
        assert not D.schema_check(s, review) and review == ["schema: (root): 'terminal_length' is a required property"]
    chip = {"name": "R0603", "package_type": "chip", "pin_count": 2, "body_length": {"min": 1.5, "max": 1.7},
            "body_width": {"min": 0.7, "max": 0.9}, "land": {"pad_length": 0.8, "pad_width": 0.9, "pad_center": 0.75}}
    assert D.schema_check(chip, [])                    # a two-terminal part's whole land: no terminal or inner span
    review = []
    assert not D.schema_check({k: v for k, v in chip.items() if k != "land"}, review) and len(review) == 1
    # other schema errors still fail it
    review = []
    assert not D.schema_check(dict(copy.deepcopy(LTV), pin_count="four"), review) and review


def test_a_land_with_no_foot_read_must_reach_onto_the_foot():
    # review 2026-12-08: with no foot read, a pad that starts just inside the lead tip covers almost none of the foot.
    # LTV's centre read as the pad's outer end (3.75 for 3.25) gives pads from 3.25 to 4.25 mm: 0.15 mm of the shortest
    # lead (tip at 3.4). Held: the pad must reach 0.3 mm in from the shortest tip, as any foot does.
    s = copy.deepcopy(LTV)
    s["land"]["pad_center"] = 3.75
    assert any("inner end" in m and "foot" in m for m in F.land_short(s)), F.land_short(s)
    assert F.land_short(copy.deepcopy(LTV)) == []
    # the smallest feet still build: a SOT-563 (lead span 1.55-1.70) on AP61200Z6's reference land, 0.675 mm pads at
    # +-0.7125 mm (inner end 0.375 mm)
    sot = {"name": "SOT-563", "package_type": "gullwing", "pin_count": 6, "pitch": 0.5,
           "body_length": {"min": 1.5, "max": 1.7}, "body_width": {"min": 1.1, "max": 1.3},
           "lead_span": {"min": 1.55, "max": 1.7}, "terminal_width": {"min": 0.15, "max": 0.3},
           "land": {"pad_length": 0.675, "pad_width": 0.35, "pad_center": 0.7125}}
    assert F.land_short(sot) == []


def test_a_two_terminal_land_with_no_terminal_read_must_reach_under_the_body():
    # review 2026-12-08: pads that start past the body's end solder nothing. An 0603 (body 1.5-1.7) on 0.8 mm pads
    # centred at 1.2 (the outer end read as the centre) start at 0.8 mm, outside the 0.75 mm end: held.
    chip = {"name": "R0603", "package_type": "chip", "pin_count": 2, "body_length": {"min": 1.5, "max": 1.7},
            "body_width": {"min": 0.7, "max": 0.9}, "land": {"pad_length": 0.8, "pad_width": 0.9, "pad_center": 1.2}}
    assert any("inner end" in r and "body end" in r for r in F.land_short(chip)), F.land_short(chip)
    chip["land"]["pad_center"] = 0.75                  # the real land: pads from 0.35 mm, well under the body
    assert F.land_short(chip) == []
    # the smallest chips still build: an 0201 (0.57-0.63 mm) on KiCad's land, 0.46 mm pads at +-0.32 (inner end 0.09)
    small = {"name": "R0201", "package_type": "chip", "pin_count": 2, "body_length": {"min": 0.57, "max": 0.63},
             "body_width": {"min": 0.27, "max": 0.33}, "land": {"pad_length": 0.46, "pad_width": 0.4, "pad_center": 0.32}}
    assert F.land_short(small) == []
