"""A PowerPAD gull-wing part whose second read gives the exposed pad as lettered (D2 x E2: along the lead rows first)
while the first read gives it in the build's frame (across the rows first). In an oblong body the builder's own rule
puts both the same way; in a square body nothing did, and the part was held for "1.746 vs 2.05" (UCC25800, TI DGN0008G,
benchmark runs of 2026-12-21, both models). The maker's land settles it only where it can lie one way: its thermal
copper fits between the two rows of lead pads as read and would reach them turned. Every other case still holds.
python3 -m tests.run_all test_crosscheck_gullwing_land_turn_1222"""
import copy

from ecadlib import crosscheck as CC, footprint_gen as FG


def rng(lo, hi):
    return {"min": lo, "max": hi}


UCC = {"package_type": "gullwing", "name": "HVSSOP-8-1EP_3x3mm_P0.65mm", "pin_count": 8, "pitch": 0.65,
       "body_length": rng(2.9, 3.1), "body_width": rng(2.9, 3.1), "lead_span": rng(4.75, 5.05),
       "terminal_length": rng(0.4, 0.7), "terminal_width": rng(0.25, 0.38),
       "exposed_pad": {"length": rng(1.646, 1.846), "width": rng(1.95, 2.15)},
       "land": {"pad_length": 1.4, "pad_width": 0.45, "pad_center": 2.2, "ep_across": 2, "ep_along": 3,
                "ep_mask_across": 1.57, "ep_mask_along": 1.89}}


def first(ep=None, **land):
    s = copy.deepcopy(UCC)
    s["land"].update(land)
    s["land"] = {k: v for k, v in s["land"].items() if v is not None}
    if ep:
        s["exposed_pad"] = {"length": ep[0], "width": ep[1]}
    return s


def second(length=rng(1.95, 2.15), width=rng(1.646, 1.846), **kw):
    s = {k: v for k, v in copy.deepcopy(UCC).items() if k != "land"}
    return dict(s, exposed_pad={"length": length, "width": width}, **kw)


def status(a, b):
    return CC.against_read(CC.critical(a), CC.critical(b), None, None)


def test_the_pad_as_lettered_agrees_when_the_land_can_only_lie_the_reads_way():
    c = status(first(), second())
    assert c["status"] == "agreed" and c["turned"] == ["exposed pad"], c
    assert any("land pattern" in t for t in c["tie_breaks"]), c


def test_a_really_different_pad_size_still_holds():
    assert status(first(), second(length=rng(2.25, 2.45)))["status"] == "disagreed"
    assert status(first(), second(width=rng(1.3, 1.5)))["status"] == "disagreed"


def test_a_land_that_fits_both_ways_decides_nothing():
    c = status(first(ep_along=2.5), second())                 # 2.5 + 2 x 0.2 clears the 3.0 mm between the pads
    assert c["status"] == "disagreed", c


def test_a_first_read_with_the_pad_against_its_own_land_still_holds():
    # the read's pad across the rows is the long one, its land's the short one: one of the two is wrong
    wrong = first(ep=(rng(1.95, 2.15), rng(1.646, 1.846)))
    assert status(wrong, second(rng(1.646, 1.846), rng(1.95, 2.15)))["status"] == "disagreed"
    # a mask opening against the copper, and a land turned whole (its copper runs into the lead pads)
    assert status(first(ep_mask_across=1.89, ep_mask_along=1.57), second())["status"] == "disagreed"
    assert status(first(ep_across=3, ep_along=2, ep_mask_across=1.89, ep_mask_along=1.57), second())["status"] == "disagreed"


def test_no_land_or_half_a_land_still_holds():
    bare = first()
    del bare["land"]
    assert status(bare, second())["status"] == "disagreed"
    for k in ("pad_center", "pad_length", "ep_across", "ep_along"):
        assert status(first(**{k: None}), second())["status"] == "disagreed", k


def test_a_land_too_small_for_the_pad_as_read_or_a_tab_or_listed_places_decide_nothing():
    assert status(first(ep_across=1.4), second())["status"] == "disagreed"
    tab = dict(first(), tab={"number": "9", "width": 2.0, "length": 0.6})
    assert CC.critical(tab)["land_axes"] is False
    assert CC.critical(dict(first(), pin_positions=[{"number": "1", "side": "L", "offset": 0}]))["land_axes"] is False


def test_the_second_reads_order_changes_no_pad():
    a, b = FG.build(first()), FG.build(first(ep=(rng(1.95, 2.15), rng(1.646, 1.846))))
    pads = lambda r: [ln for ln in r[0].splitlines() if "(pad " in ln]
    assert pads(a) and pads(a) == pads(b)
