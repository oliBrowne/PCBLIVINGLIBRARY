"""Four lands of the kicad-v1 set checked by hand on the maker's page (2026-12-22): UCC256301, LTC7810, AP1117-18 and
AL8860MP. A build on the printed land is right by the datasheet; one off it is not; and a land printed in one edition
of a datasheet never judges a part read from another edition."""
from ecadlib.eval import runner as R, score as S

SHA = "bb1bfecb8d111217aa9c71ac78d796be1b960704367e6ff79e5ceb5bd171bb3d"          # AP1117.pdf, DS31009 Rev. 23-2


def _rows(nums, x, pitch, l, w, top):
    return [[n, x, round(top + pitch * i, 4), l, w, 0.0] for i, n in nums]


def ucc256301(l=1.55, w=0.6, c=2.7):
    left = [(0, "1"), *((i - 1, str(i)) for i in range(3, 9))]                    # places 2 and 13 are empty
    right = [(16 - i, str(i)) for i in range(9, 17) if i != 13]
    return {"pads": _rows(left, -c, 1.27, l, w, -4.445) + _rows(right, c, 1.27, l, w, -4.445), "courtyard": None}


def ltc7810(l=1.3, w=0.25, c=4.25, ep=3.6):
    q = lambda first, flip=False: [((11 - i) if flip else i, str(first + i)) for i in range(12)]
    turn = lambda ps: [[p[0], p[2], p[1], p[4], p[3], 0.0] for p in ps]
    pads = (_rows(q(1), -c, 0.5, l, w, -2.75) + turn(_rows(q(13), c, 0.5, l, w, -2.75))
            + _rows(q(25, True), c, 0.5, l, w, -2.75) + turn(_rows(q(37, True), -c, 0.5, l, w, -2.75)))
    return {"pads": pads + [["49", 0.0, 0.0, ep, ep, 0.0]], "courtyard": None}


def ap1117(l=1.6, w=1.2, c=3.2, tab=3.3):
    return {"pads": _rows([(i, str(i + 1)) for i in range(3)], -c, 2.3, l, w, -2.3) + [["2", c, 0.0, l, tab, 0.0]],
            "courtyard": None}


def al8860(l=1.35, w=0.45, c=1.975, ep=(1.7, 2.0)):
    return {"pads": _rows([(i, str(i + 1)) for i in range(4)], -c, 0.65, l, w, -0.975)
            + _rows([(i, str(8 - i)) for i in range(4)], c, 0.65, l, w, -0.975) + [["9", 0.0, 0.0, *ep, 0.0]],
            "courtyard": None}


SPEC = {"AP1117-18": {"tab": {"number": "2", "side": "R", "width": {"nom": 3.0}}}}


def judged(mpn, mine, sha=None):
    data, er = R.load_set("kicad-v1"), R.load_errata("kicad-v1")
    case = next(c for c in data["cases"] if c["mpn"] == mpn)
    sc = S.score(mine, dict(R.reference_numbers(case, er, data["references"]), courtyard=None))
    assert not sc["pass"], "KiCad's own land differs from the maker's"
    return R.hand_land(R.edition_errata(er.get(mpn), sha), mine, SPEC.get(mpn), sc["fields"], None)


def test_a_part_built_on_the_makers_printed_land_is_right_by_the_datasheet():
    assert judged("UCC256301", ucc256301()) is True
    assert judged("LTC7810", ltc7810()) is True
    assert judged("AP1117-18", ap1117(), SHA) is True
    assert judged("AL8860MP", al8860()) is True


def test_a_part_off_the_makers_printed_land_is_not():
    assert judged("UCC256301", ucc256301(c=2.9)) is False                         # rows 0.4 mm too far apart
    assert judged("UCC256301", ucc256301(l=1.95)) is False
    assert judged("LTC7810", ltc7810(c=4.4)) is False                             # inner gap 7.5, printed 7.15 - 7.25
    assert judged("LTC7810", ltc7810(ep=4.2)) is False
    assert judged("AP1117-18", ap1117(c=3.0), SHA) is False
    assert judged("AP1117-18", ap1117(tab=3.8), SHA) is False
    assert judged("AL8860MP", al8860(c=2.2)) is False
    assert judged("AL8860MP", al8860(ep=(2.0, 1.7))) is False                     # the thermal land turned a quarter


def test_the_land_kept_for_ltc7810_is_inside_the_printed_ranges():
    """ADI prints ranges and a minimum: pad width 0.20 - 0.30, 7.15 - 7.25 between the rows' inner ends, length 1.30 MIN."""
    ld = R.load_errata("kicad-v1")["LTC7810"]["land"]
    assert 0.20 <= ld["pad_width"] <= 0.30 and ld["pad_length"] >= 1.30
    assert 7.15 <= round(2 * ld["pad_center"] - ld["pad_length"], 4) <= 7.25


def test_a_land_of_one_edition_does_not_judge_a_read_of_another():
    """The Sonnet 5.6 paid run (2026-12-21) read AP1117-18 from an older edition (AP1117_R21.pdf), whose land it gives as
    2.15 x 0.95 at +-2.9. Rev. 23-2's page says nothing about that one: neither right nor a misread, still unverified."""
    r21 = ap1117(l=2.15, w=0.95, c=2.9, tab=3.25)
    assert judged("AP1117-18", r21, "9f13c7bffb3166b6") is None
    assert judged("AP1117-18", ap1117(), "9f13c7bffb3166b6") is None              # it can take a "right" away too
    assert judged("AP1117-18", r21, SHA) is False
    er = {"land": {"pad_length": 1.0}, "reference": {"footprint": "x"}}
    assert R.edition_errata(er, "any") is er and R.edition_errata(None, "any") is None
    scoped = {"land": {"pad_length": 1.0, "pdf_sha256": "a"}, "reference": {"footprint": "x"}}
    assert R.edition_errata(scoped, None) == {"reference": {"footprint": "x"}} and R.edition_errata(scoped, "a") is scoped


def test_each_of_the_four_says_the_page_and_the_numbers():
    er = R.load_errata("kicad-v1")
    for mpn, page, said in (("UCC256301", "p70", ("14X (1.55)", "14X (0.6)", "(5.4)")),
                            ("LTC7810", "p40", ("0.20 - 0.30", "7.15 - 7.25", "1.30 MIN", "3.60")),
                            ("AP1117-18", "p11", ("X1 3.3", "X2 1.2", "Y1 1.6", "Y2 1.6", "C1 6.4")),
                            ("AL8860MP", "p17", ("X 0.450", "Y 1.350", "Y2 5.300", "X1 2.000", "Y1 1.700"))):
        why = er[mpn]["land"]["why"]
        assert set(er[mpn]) == {"land"} and page in why and all(s in why for s in said), (mpn, why)
