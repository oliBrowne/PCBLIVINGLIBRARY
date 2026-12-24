"""Ways a maker prints a land whose numbers the look copied right and the comparison did not understand: a hole pattern drawn
for the whole series, a pair of pads measured from the middle."""
from ecadlib import drawing_check as DC, kicad_land_check as KL

H, V = "horizontal", "vertical"


def pad(x, y, w, h, num, hole=0.0):
    return {"num": num, "c": (x, y), "s": (w, h), "hole": (hole, hole), "ep": False, "odd": False, "pieces": 1}


def dim(kind, axis, value=None, lo=None, hi=None, text=""):
    return {"kind": kind, "axis": axis, "value": value, "min": lo, "max": hi, "text": text}


def drawn(n, *dims, **k):
    return dict({"for_part": "yes", "generic": False, "unit": "mm", "pads_drawn": n, "page": 1, "pad_shape": "plain", "view": "top",
                 "pins": {s: [] for s in ("left", "right", "top", "bottom")}, "dims": list(dims)}, **k)


def seen(lands=(), outlines=()):
    return {"status": "read", "why": "", "lands": list(lands), "outlines": list(outlines)}


# Bourns TC33X-2: one wide pad above, two below. Its land gives 0.7 up and 1.2 down from a centre line; whether they end at the pads' near
# edges the look does not say, so they are not added up (an attack got wrong gaps through)
TRIM = [pad(0, -1.55, 1.6, 1.5, "2"), pad(-1.0, 1.7, 1.2, 1.2, "1"), pad(1.0, 1.7, 1.2, 1.2, "3")]
TRIM_BODY = drawn(3, dim("body", H, 3.0), dim("body", V, 3.8), dim("lead_span", V, 3.8), dim("lead_width", H, .65),
                  pins={"left": [], "right": [], "top": ["2"], "bottom": ["1", "3"]})


def test_square_pads_are_a_row_of_the_axis_they_face():
    """1.2 x 1.2, a rounding apart: called pads lying across, and the drawing was then compared turned."""
    noise = [dict(p, s=(p["s"][0] + 2e-16, p["s"][1] - 3e-16)) for p in TRIM]
    assert DC.check_leads(noise, TRIM_BODY) == {"status": "unproven", "why": ["the leads' pitch"], "tab": False}


BLOCK = [pad(-1.75, 0, 2.3, 2.3, "1", 1.3), pad(1.75, 0, 2.3, 2.3, "2", 1.3)]                       # Wurth 691214110002
SERIES = [dim("row_length", H, 3.5, 3.35, 3.65, "pl \u00b10,15 (pl = 3.5)"), dim("pitch", H, 3.5, 3.4, 3.6, "3,5 \u00b10.10"), dim("hole", "both", 1.3, 1.2, 1.4)]
ROW = {"left": [], "right": [], "top": [], "bottom": ["1", "", ""]}


def _block(pads=BLOCK, dims=SERIES, n=3, **k):
    return KL.judge_read(DC.verdict(pads, seen([drawn(n, *dims, **dict({"pins": ROW}, **k))])), False)[0]


def test_a_series_hole_pattern_with_this_parts_row():
    assert _block() == KL.FITS and _block(n=8, generic=True, pins=dict(ROW, bottom=["1"] + [""] * 7)) == KL.FITS    # (691137710002)
    plain = [dict(SERIES[0], text="3,5 \u00b10,15"), *SERIES[1:]]
    for said in ("REF (3.5)", "typ (3.5)", "No (3.5)", "A", "pl", "pl = 7", "REF = 3.5"):
        assert _block(dims=[dict(SERIES[0], text=said), *SERIES[1:]]) == KL.HELD, said
    assert _block(dims=plain) == KL.HELD                                  # no letter: three holes are three
    long_ = [dict(SERIES[0], value=7.0, min=6.85, max=7.15, text="pl (pl = 7)"), *SERIES[1:]]
    assert _block(dims=long_) == KL.HELD                                  # three holes, two built
    three = [pad(x, 0, 2.3, 2.3, str(i + 1), 1.3) for i, x in enumerate((-3.5, 0, 3.5))]
    assert _block(three) == KL.HELD and _block(three, long_) == KL.FITS   # the drawn count is not taken for this part's
    assert _block(pins={k: [] for k in ROW}) == KL.HELD                   # not said that the holes stand in one row
    assert _block(pins=dict(ROW, top=["", "", ""]), n=6) == KL.HELD and _block(n=4) == KL.HELD
    for extra in (dim("centres", V, 5.0), dim("pad_size", "both", 2.5), dim("hole", "both", 1.0), dim("other", V, 2.0)):
        assert _block(dims=[*SERIES, extra]) == KL.HELD, extra
    assert _block(pad_shape="other") == KL.HELD and _block([dict(p, hole=(0.0, 0.0)) for p in BLOCK]) == KL.HELD
    assert _block([dict(p, c=(p["c"][0] * 5.0 / 3.5, 0)) for p in BLOCK]) == KL.HELD


# KiCad's SOT-23 against Vishay's sheet (BAT54): the pair's places are printed on the land only, 0.95 to either side
SOT23 = [pad(-.9375, -.95, 1.475, .6, "1"), pad(-.9375, .95, 1.475, .6, "2"), pad(.9375, 0, 1.475, .6, "3")]
LEADS = drawn(3, dim("lead_span", H, 2.425, 2.25, 2.6), dim("lead_width", H, .4, .3, .5), dim("lead_length", H, .4, .3, .5), dim("body", H, 2.9, 2.8, 3.0))
VISHAY = [dim("pad_size", H, .7), dim("pad_size", V, .9), dim("centres", V, 2.0), dim("half_centres", H, .95)]


def _sot(dims=VISHAY, pads=SOT23, outline=LEADS, **k):
    return KL.judge(DC.verdict(pads, seen([drawn(3, *dims, **k)], [outline]), named=True), "SOT-23", "standard:")[0]


def test_a_pair_of_pads_measured_from_the_middle():
    assert _sot() == KL.FITS
    assert _sot([*VISHAY[:3], dim("half_centres", H, 1.0)]) == KL.FITS                              # (both 2.0)
    for a, b in ((1.9, .65), (1.3, .95), (1.3, 1.0), (2.0, .8), (2.3, .95)):                        # SC-70, or which is which not said
        assert _sot([*VISHAY[:2], dim("centres", V, a), dim("half_centres", H, b)]) == KL.HELD, (a, b)
    assert _sot(VISHAY[:3]) == KL.HELD and _sot([*VISHAY[:2], VISHAY[3]]) == KL.HELD
    assert _sot([*VISHAY[:2], dim("centres", H, 2.0), VISHAY[3]]) == KL.HELD                        # both along one axis
    assert _sot([*VISHAY, dim("half_centres", V, 1.0)]) == KL.HELD and _sot([*VISHAY, dim("outer", V, 2.9)]) == KL.HELD
    assert _sot(for_part="unclear") != KL.FITS and _sot(generic=True) != KL.FITS
    sc70 = [pad(x * .95, y * .65 / .95, w, .4, n) for (x, y), (w, _), n in ((p["c"], p["s"], p["num"]) for p in SOT23)]
    assert _sot(pads=sc70) == KL.HELD
    assert _sot(outline=dict(LEADS, dims=[*LEADS["dims"], dim("lead_pitch", V, .65)])) == KL.HELD   # the outline's own pitch goes first
    assert KL.judge_read(DC.verdict(SOT23, seen([drawn(3, *VISHAY)], [LEADS])), False)[0] == KL.HELD       # pads built from a read: no


def test_a_two_pin_header_under_a_one_sided_housing_numbered_against_its_land():
    """Pins called only "1" and "2": nothing says that the end matters, but the maker's land prints both numbers the other way round (review
    of PR 520). One number, or a housing that is alike both ways round, says nothing."""
    from ecadlib import crosscheck as CC
    from tests.test_second_read_agrees_1223 import angled
    for names in (("1", "2"), ("CIRCUIT1", "CIRCUIT2"), ("", "")):
        assert CC.one_sided(angled(names)) and not CC.one_sided(angled(names, y=(-3, 3)))
    mirrored = [dict(p, num={"1": "2", "2": "1"}[p["num"]]) for p in BLOCK]
    both, one = [dict(ROW, bottom=b) for b in (["1", "2"], ["1", ""])]
    judge = lambda pads, pins, **k: KL.judge_read(DC.verdict(pads, seen([drawn(2, *SERIES, pins=pins)]), **k), True)[0]
    assert judge(mirrored, both, sided=True) == KL.HELD
    assert judge(BLOCK, both, sided=True) == judge(mirrored, both) == judge(mirrored, one, sided=True) == KL.FITS
