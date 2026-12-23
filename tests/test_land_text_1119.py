"""A maker's two-pad land read from a datasheet, checked against the numbers the PDF prints in its land drawing
(ecadlib.land_text, 2026-11-19). Every wrong read below must stay "unchecked": only "agreed" lets a part release with
no person's look.
2026-12-07: a printed number gets its role (gap, span, pad length, pad width) from the drawing's lines, never from
its value or its place among the other numbers (ecadlib.land_drawing, tests/test_land_drawing_1207.py). The numbers
alone, which this file's first drawings are, agree with no read now; what agreed here is tried on the same drawings
with their lines. Plain functions: python3 -m tests.run_all test_land_text_1119"""
import tempfile

from ecadlib import crosscheck as CC, land_text as LT
from tests.land_draw import clf7045, ihlp1616, land_sheet, spec

TITLE = (400.0, 330.0, "Typical Pad Layout", 7.0, False)
PAD = (1.8545, 2.286, 3.7845)            # IHLP-1616's pad: (5.639 - 1.930) / 2 long, 2.286 wide, centres (5.639 + 1.930) / 2 apart
GAP = (1.930, 2.286, 3.709)              # the misread: the gap between the pads taken for the pad length


def run(x, y, text, vertical=False):
    return (float(x), float(y), text, 7.0, vertical)


def vishay(*extra):
    """IHLP-1616's pad layout as the PDF's text alone gives it: the span 5.639 over both pads, the pad width 2.286
    beside them and the gap between them 1.930 below, each in inches with the mm in brackets below. The pad length is
    not printed: it is what the span and the gap leave, 1.85 mm. (Until the review of 2026-12-07 this file and the read
    took 1.930, the gap, for the pad length.)"""
    return {1: [TITLE, run(420, 309, "0.222"), run(418, 302, "[5.639]"), run(380, 287, "0.090"),
                run(378, 280, "[2.286]"), run(420, 265, "0.076"), run(418, 258, "[1.930]")] + list(extra)}


def land(l, w, c, body=(4.45, 4.06)):
    return {"pin_count": 2, "body_length": body[0], "body_width": body[1],
            "land": {"pad_length": l, "pad_width": w, "pad_center": c / 2}}


def test_the_numbers_alone_agree_with_no_read():
    # 2026-11-19 this agreed; 2026-11-23 (review rounds 2 and 3) it did not, for the turned land could not be ruled
    # out. 2026-12-07: the read it agreed with is WRONG (1.930 is the gap, not the pad length), and no place or
    # direction of three numbers says which is which. With no lines to read, nothing agrees
    for l, w, c in (GAP, PAD):
        v = LT.check(vishay(), land(l, w, c), "IHLP1616BZER2R2M11")
        assert v["status"] == "unchecked" and "not drawn in lines" in v["why"], v
        pages = {1: [r if r[2] not in ("0.090", "[2.286]") else r[:4] + (True,) for r in vishay()[1]]}
        v = LT.check(pages, land(l, w, c), "IHLP1616BZER2R2M11")
        assert v["status"] == "unchecked", v
    # the drawing with its lines: the land it dimensions agrees, the read of 2026-12-06 does not
    s = ihlp1616()
    assert s.check(land(*PAD), "IHLP1616BZER2R2M11")["status"] == "agreed"
    assert s.check(land(*GAP), "IHLP1616BZER2R2M11")["status"] == "unchecked"


def test_wrong_reads_of_the_same_drawing_are_never_agreed():
    pages = vishay()
    for l, w, c in [(2.286, 1.8545, 3.7845),       # turned
                    (1.8545, 2.286, 7.569),        # pad_center given as the whole centre distance
                    (1.8545, 2.286, 5.639),        # the span taken for the centre distance
                    tuple(1.1 * x for x in PAD),
                    (1.8545, 2.0, 3.7845),         # a width the drawing does not print
                    GAP, (2.286, 1.93, 3.709), (1.93, 2.286, 7.418), (1.93, 2.286, 5.639), (1.93, 2.0, 3.709),   # and with
                    tuple(1.1 * x for x in GAP),   # the gap for the pad length
                    (0.076, 0.09, 0.146)]:         # the inch numbers read as mm
        v = LT.check(pages, land(l, w, c), "IHLP1616BZER2R2M11")
        assert v["status"] == "unchecked", ((l, w, c), v)
        v = ihlp1616().check(land(l, w, c), "IHLP1616BZER2R2M11")
        assert v["status"] == "unchecked", ((l, w, c), v)


def test_a_body_number_near_the_land_is_no_land_size():
    # '2.0 Max.' (a height) and '3.18 ± 0.3' (a body size) are printed beside the land: a read that took either for
    # the pad width finds no width of its own
    s = ihlp1616()
    s.text(455, 270, "[2.0] Max.").text(450, 300, "[3.18 ± 0.3]")
    for l, w, c in (PAD, GAP):
        assert s.check(land(l, 2.0, c), "x")["status"] == "unchecked"
        assert s.check(land(l, 3.18, c), "x")["status"] == "unchecked"
    assert s.check(land(*PAD), "x")["status"] == "agreed"                # the right read still finds its own
    assert s.check(land(*GAP), "x")["status"] == "unchecked"
    # a number printed with a tolerance is a body's size even on a dimension of the pads: that dimension gives the
    # land no size
    for label in ("2.2 Max.", "2.2 ±0.3", "2.2 +0.2/-0.1"):
        d, _, _ = land_sheet(1.4, 2.2, 3.0, labels={"pad width": label})
        v = d.check(spec(1.4, 2.2, 4.4, (5.2, 5.0)))
        assert v["status"] == "unchecked" and "cannot be tied" in v["why"], (label, v)


def test_the_land_must_fit_the_body_the_read_gives():
    assert LT.check(vishay(), land(*PAD, body=(9.0, 9.0)), "x")["status"] == "unchecked"
    v = LT.check(vishay(), {"pin_count": 2, "land": land(*PAD)["land"]}, "x")
    assert v["status"] == "unchecked" and "body size" in v["why"], v
    assert "touch" in LT.fits_body((2.0, 2.0, 1.9), (6.9, 7.2))
    assert "short" in LT.fits_body((2.13, 3.81, 6.37), (3.81, 10.1))      # the gap read as the pad length
    assert "outside" in LT.fits_body((1.78, 3.56, 11.18), (10.0, 10.0))    # the span read as the gap
    assert LT.fits_body((1.78, 3.56, 7.62), (10.0, 10.0)) is None


def test_a_size_labelled_on_both_pads_is_the_pad_length():
    # CLF7045: 2.0 | 3.9 | 2.0 under the pads, 2.2 beside: 3.9 between the two 2.0 is the gap, never the pad length.
    # By the numbers alone (as this agreed until 2026-12-07) nothing is shown; by the dimension lines it is
    pages = {1: [(330.0, 500.0, "Recommended Land Pattern (Unit : mm)", 10.0, False), run(363, 450, "2.0"),
                 run(418, 450, "3.9"), run(474, 449, "2.0"), run(476, 473, "2.2")]}
    assert LT.check(pages, land(2.0, 2.2, 5.9, body=(7.2, 6.9)), "CLF7045T-100M-H")["status"] == "unchecked"
    assert LT.check(pages, land(3.9, 2.2, 5.9, body=(7.2, 6.9)), "CLF7045T-100M-H")["status"] == "unchecked"
    assert clf7045().check(land(2.0, 2.2, 5.9, body=(7.2, 6.9)), "CLF7045T-100M-H")["status"] == "agreed"
    assert clf7045().check(land(3.9, 2.2, 5.9, body=(7.2, 6.9)), "CLF7045T-100M-H")["status"] == "unchecked"


def test_a_width_equal_to_a_size_along_the_line_is_not_trusted():
    # a drawing that labels the pad length on both pads prints that number twice: one of them is no pad width
    pages = {1: [(330.0, 500.0, "Recommended Land Pattern", 10.0, False), run(470, 430, "2.0", True),
                 run(470, 462, "4.0", True), run(470, 496, "2.0", True), run(420, 520, "1.7")]}
    assert LT.check(pages, land(2.0, 1.7, 6.0, body=(7.3, 7.3)), "x")["status"] == "unchecked"
    assert LT.check(pages, land(2.0, 2.0, 6.0, body=(7.3, 7.3)), "x")["status"] == "unchecked"
    # the same drawing with its lines (pads one over the other, Wurth WE-PD): the width's own dimension says 1.7
    s, _, _ = land_sheet(2.0, 1.7, 4.0, upright=True, both=True)
    assert s.check(land(2.0, 1.7, 6.0, body=(7.3, 7.3)), "x")["status"] == "agreed"
    v = s.check(land(2.0, 2.0, 6.0, body=(7.3, 7.3)), "x")
    assert v["status"] == "unchecked" and "pad width 1.7" in v["why"], v


def test_no_verdict_without_a_land_drawing_or_with_two():
    other = {1: [(400.0, 330.0, "Package Outline", 7.0, False)] + vishay()[1][1:]}
    assert LT.check(other, land(*PAD), "x")["status"] == "unchecked"
    two = {1: vishay()[1], 2: [TITLE, run(420, 309, "8.255"), run(380, 287, "3.429"), run(420, 265, "2.413")]}
    v = LT.check(two, land(*PAD), "x")
    assert v["status"] == "unchecked" and "2 land drawings" in v["why"], v


def test_a_table_of_sizes_agrees_on_no_row_by_its_numbers():
    # 2026-11-19: the row whose line names the part's series agreed, each of its numbers given a role by its value.
    # Which column is the gap is not told by the numbers (2026-12-07): a family table is read by table_row only,
    # whose header letters are tied to the drawing's (tests/test_land_row_1206.py)
    rows = [("SRX4018", "1.2", "3.7", "1.6"), ("SRX5020", "1.5", "4.0", "2.1"), ("SRX6028", "2.0", "5.2", "2.6")]
    runs = [(300.0, 400.0, "Recommended Land Pattern", 8.0, False)]
    for i, (name, a, b, g) in enumerate(rows):
        y = 380 - 12 * i
        runs += [run(300, y, name), run(340, y, a), run(360, y, b), run(380, y, g)]
    spec_ = land(1.5, 4.0, 3.6, body=(5.0, 5.0))
    assert LT.check({1: runs}, spec_, "SRX5020T-4R7")["status"] == "unchecked"
    assert LT.check({1: runs}, spec_, "SRX6028T-4R7")["status"] == "unchecked"   # another size's row
    assert LT.check({1: runs}, land(2.1, 4.0, 3.6, body=(5.0, 5.0)), "SRX5020T-4R7")["status"] == "unchecked"


def test_numbers_as_printed():
    n = lambda text: [t for _, t, *_ in LT.numbers((0.0, 0.0, text, 7.0, False))]
    # a number printed with its tolerance is a body size, never a land size: it is left out
    assert n("6,36 ±0,2") == [] and n("0.8 +0.2/-0.3") == [] and n("R 1,3") == [] and n("4.04") == ["4.04"]
    assert n("4,04") == ["4.04"]
    assert n("[2.286]") == ["2.286"] and n("(.146)") == [".146"] and n("±0.05") == []
    assert LT.two_pads({"pin_count": 2, "land": {"pad_length": 1.2, "pad_width": 3.7, "pad_center": 1.4}}) == (1.2, 3.7, 2.8)
    table = {"unit": "mm", "pads": [{"number": "1", "x": -4.75, "y": 0, "w": 5.6, "h": 2.1},
                                    {"number": "2", "x": 4.75, "y": 0, "w": 5.6, "h": 2.1}]}
    assert LT.two_pads({"pad_table": table}) == (5.6, 2.1, 9.5)
    assert LT.two_pads({"pin_count": 3, "land": {"pad_length": 1, "pad_width": 1, "pad_center": 1}}) is None


# ---------------------------------------------------------------- the cross-check
class _Reader:
    cfg = {}
    effort = "medium"

    def __init__(self):
        self.out = tempfile.mkdtemp()


def test_an_agreeing_land_is_the_cross_checks_independent_source():
    real = LT.check_pdf
    LT.check_pdf = lambda data, spec, part=None, values=(): {
        "status": "agreed", "page": 3, "printed": {"gap": "1.930", "span": "5.639", "pad width": "2.286"}}
    try:
        res = {"spec": dict(land(*PAD), name="IHLP-1616BZ-11", package_type="molded"), "symbol": {}}
        rec = CC.run(_Reader(), {"data": b"%PDF", "part": "IHLP1616BZER2R2M11", "fp_needed": True}, res, "m")
    finally:
        LT.check_pdf = real
    assert rec["status"] == "agreed", rec
    assert [c["source"] for c in rec["checks"]] == ["pdf land text"], rec      # no paid second read was asked for
    assert "PDF page 3" in rec["checks"][0]["against"], rec
    assert "agrees" in CC.summary_line(rec), CC.summary_line(rec)


def test_a_land_the_text_does_not_confirm_keeps_its_hold():
    rec = CC.land_printed({"data": None, "part": "x"}, {"spec": land(*PAD)})
    assert rec is None                                 # no PDF: nothing to compare
    real = LT.check_pdf
    LT.check_pdf = lambda data, spec, part=None, values=(): {"status": "unchecked", "why": "pad width not printed"}
    try:
        rec = CC.land_printed({"data": b"%PDF", "part": "x"}, {"spec": land(*PAD)})
    finally:
        LT.check_pdf = real
    assert rec["status"] == "unchecked" and rec["why"] == "pad width not printed", rec


def test_an_agreeing_land_does_not_vouch_for_which_pad_is_which():
    # a read that placed its pins on sides (a diode's cathode, a tantalum's +) needs a check of those sides: the land
    # text agreeing checks only the pads' sizes, so the part is not "agreed" on it alone
    real_lt, real_sides, real_second = LT.check_pdf, CC.sides, CC.second_read
    LT.check_pdf = lambda data, spec, part=None, values=(): {
        "status": "agreed", "page": 1, "printed": {"gap": "1.930", "span": "5.639", "pad width": "2.286"}}
    CC.sides = lambda spec: [("1", "left"), ("2", "right")]
    CC.second_read = lambda *a: {"source": "second read", "status": "unchecked", "why": "no key", "compared": []}
    try:
        res = {"spec": dict(land(*PAD), name="x", package_type="molded"), "symbol": {}}
        rec = CC.run(_Reader(), {"data": b"%PDF", "part": "x", "fp_needed": True}, res, "m")
    finally:
        LT.check_pdf, CC.sides, CC.second_read = real_lt, real_sides, real_second
    assert rec["status"] != "agreed", rec
