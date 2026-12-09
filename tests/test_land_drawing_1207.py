"""The land drawing's printed numbers get their roles from the DRAWING (ecadlib.land_drawing, 2026-12-07), never from
their value. Review of 2026-12-06: land_text.check_region took any printed number equal to the read's gap for the
gap, and on real sheets wrong lands agreed (Wurth WE-LHMI 74437346100: two on main that day, seven with the wider
spread; Vishay IHLP: the gap and the pad's height swapped). Every wrong or unsure case below must stay "unchecked":
only "agreed" lets a part release with no person's look.

The drawings are the real sheets' own (pads, dimension lines, arrowheads, extension lines and labels at the places
the PDFs put them, y up) or drawn to order by tests.land_draw. Plain functions:
python3 -m tests.run_all test_land_drawing_1207"""
import itertools

from ecadlib import crosscheck as CC, land_drawing as LD, land_text as LT
from tests.land_draw import (UNIT, Sheet, clf7045, fmt, ihlp1616, ihlp4040, land_sheet, spec, srp4020, wurth_lhmi,
                             xfl4020)

ALONG = ("pad length", "gap", "span", "centre distance")


def lands_of(numbers):
    """Every land (pad length, pad width, centre distance) that can be made of the numbers by giving any one the pad
    width and any two others two of the sizes along the line through the pads: what a read that takes a number for
    the wrong size, or the old check that went by value, could arrive at."""
    out = set()
    for w in numbers:
        for v1, v2 in itertools.permutations(numbers, 2):
            for r1, r2 in itertools.combinations(ALONG, 2):
                d = {r1: v1, r2: v2}
                if "pad length" in d:
                    l = d["pad length"]
                    c = d["gap"] + l if "gap" in d else d["span"] - l if "span" in d else d["centre distance"]
                elif "gap" in d and "span" in d:
                    l = (d["span"] - d["gap"]) / 2
                    c = d["gap"] + l
                elif "gap" in d:
                    c = d["centre distance"]
                    l = c - d["gap"]
                else:
                    c = d["centre distance"]
                    l = d["span"] - c
                if l > 0 and c > 0:
                    out.add((round(l, 4), round(w, 4), round(c, 4)))
    return sorted(out)


def wrong_lands(numbers, true):
    return [x for x in lands_of(numbers) if not (abs(x[0] - true[0]) < 0.011 and abs(x[1] - true[1]) < 0.011
                                                 and abs(x[2] - true[2]) < 0.021)]


def agreed(v, **printed):
    return v["status"] == "agreed" and all(v["printed"].get(k.replace("_", " ")) == t for k, t in printed.items())


# ================================================================== the real sheets
WURTH = (2.95, 3.5, 5.45)
WURTH_BODY = (7.3, 6.6)


def test_wurths_numbers_alone_agree_with_no_land():
    # main, 2026-12-06, on the real PDF: land_text.check agreed BOTH of these wrong lands (the 2,95 pad length taken
    # for the gap with the 2,5 gap for the pad width; the 8,4 span taken for the pad width) and left the right one
    # unchecked. The numbers alone, at the places the PDF prints them, with no lines: nothing may agree
    pages = wurth_lhmi(lines=False).pages()
    for l, w, c in ((2.725, 2.5, 5.675), (2.5, 8.4, 5.45)):
        v = LT.check(pages, spec(l, w, c, WURTH_BODY), "74437346100")
        assert v["status"] == "unchecked", ((l, w, c), v)
    for l, w, c in lands_of((2.5, 2.95, 8.4, 3.5)):
        v = LT.check(pages, spec(l, w, c, WURTH_BODY), "74437346100")
        assert v["status"] == "unchecked", ((l, w, c), v)


def test_wurths_drawing_agrees_with_its_own_land_only():
    s = wurth_lhmi()
    v = s.check(spec(*WURTH, WURTH_BODY), "74437346100")
    assert agreed(v, pad_length="2.95", gap="2.5", span="8.4", pad_width="3.5"), v
    wrong = wrong_lands((2.5, 2.95, 8.4, 3.5), WURTH)
    assert len(wrong) > 100 and (2.725, 2.5, 5.675) in wrong and (2.5, 8.4, 5.45) in wrong
    for l, w, c in wrong:
        v = s.check(spec(l, w, c, WURTH_BODY), "74437346100")
        assert v["status"] == "unchecked", ((l, w, c), v)
    # the review's wider spread (a drawing printed 2:1 has its numbers farther apart) needs no rule of its own now:
    # the numbers are tied to the pads by the dimension lines, however far apart they stand
    assert LD.read(s.paths, [n for r in s.runs for n in LT.numbers(r)])["sizes"]["span"][1] == "8.4"


IHLP1616_BODY = (4.45, 4.06)


def test_vishays_1_930_is_the_gap_not_the_pad_length():
    # the read of 2026-12-06 (pads 1.93 long, 3.709 between centres) took the 1.930 for the pad length, the old check
    # could not tell, and the diagnosis of that day called the read right. The drawing's extension lines say gap:
    # the pads are (5.639 - 1.930) / 2 = 1.8545 long
    s = ihlp1616()
    v = s.check(spec(1.93, 2.286, 3.709, IHLP1616_BODY), "IHLP1616BZER2R2M11")
    assert v["status"] == "unchecked" and "gap 1.930" in v["why"], v
    v = s.check(spec(1.8545, 2.286, 3.7845, IHLP1616_BODY), "IHLP1616BZER2R2M11")
    assert agreed(v, gap="1.930", span="5.639", pad_width="2.286"), v
    for l, w, c in wrong_lands((1.93, 2.286, 5.639), (1.8545, 2.286, 3.7845)):
        v = s.check(spec(l, w, c, IHLP1616_BODY), "IHLP1616BZER2R2M11")
        assert v["status"] == "unchecked", ((l, w, c), v)
    for l, w, c in ((2.286, 1.93, 3.709), (0.076, 0.09, 0.146), (1.93, 2.286, 5.639), (1.93, 2.286, 7.418)):
        assert s.check(spec(l, w, c, IHLP1616_BODY))["status"] == "unchecked", (l, w, c)   # turned, inches, ...


IHLP4040_BODY = (10.795, 10.16)
LEFT, RIGHT = (3.124, 3.251, 8.941), (3.175, 4.953, 9.017)


def test_two_drawings_are_told_apart_by_their_inductance_captions():
    s = ihlp4040()
    check = lambda land, *values: LT.check(s.pages(), spec(*land, IHLP4040_BODY), "IHLP4040DZER100M01", s.shapes(), values)
    v = check(LEFT, "FIXED IND 10UH 6.8A 36.5 MOHM")
    assert agreed(v, gap="5.817", span="12.065", pad_width="3.251"), v
    v = check(RIGHT, "FIXED IND 0.47UH 17A")
    assert agreed(v, gap="5.842", span="12.192", pad_width="4.953"), v
    # the other drawing's land for this part: it agrees with a drawing, but not with the one the caption gives it
    assert check(RIGHT, "FIXED IND 10UH 6.8A 36.5 MOHM")["status"] == "unchecked"
    assert check(LEFT, "FIXED IND 0.47UH 17A")["status"] == "unchecked"
    # the review's two wrong lands on this sheet (gap and pad height swapped; the span taken for the pad width)
    for l, w, c in ((4.407, 5.817, 7.658), (3.251, 12.065, 9.068)):
        assert check((l, w, c), "FIXED IND 10UH 6.8A 36.5 MOHM")["status"] == "unchecked", (l, w, c)
    for l, w, c in wrong_lands((3.251, 5.817, 12.065, 4.953, 5.842, 12.192), LEFT):
        v = check((l, w, c), "FIXED IND 10UH 6.8A 36.5 MOHM")
        assert v["status"] == "unchecked", ((l, w, c), v)


def test_no_choice_between_two_drawings_without_a_sure_inductance():
    s = ihlp4040()
    check = lambda land, *values, sheet=s: LT.check(sheet.pages(), spec(*land, IHLP4040_BODY), "IHLP4040DZER100M01",
                                                    sheet.shapes(), values)
    for values in ((), ("",), ("FIXED IND SMD",),                 # no inductance
                   ("FIXED IND 0.8UH",),                          # between the captions: neither holds it
                   ("FIXED IND 10UH", "0.47uH")):                 # two texts, two inductances
        v = check(LEFT, *values)
        assert v["status"] == "unchecked" and "2 land drawings" in v["why"], (values, v)
    # one drawing without a caption, or no captions at all: the sheet does not say which is whose
    for sheet in (ihlp4040(right_caption=False), ihlp4040(captions=False)):
        v = check(LEFT, "FIXED IND 10UH", sheet=sheet)
        assert v["status"] == "unchecked" and "2 land drawings" in v["why"], v
    # a third pad layout on the page with no caption (its sizes whole numbers, which the count of 'different
    # drawings' does not see): it may be this part's as well as the captioned one
    third = ihlp4040()
    land_sheet(2.0, 3.0, 4.0, at=(100.0, 500.0), sheet=third, labels={"pad length": "2", "gap": "4", "pad width": "3"})
    v = check(LEFT, "FIXED IND 10UH", sheet=third)
    assert v["status"] == "unchecked" and "no caption" in v["why"], v
    assert LT.inductance(("FIXED IND 10UH 6.8A",)) == 10.0 and LT.inductance(("IND 4R7UH", "4.7 µH")) == 4.7
    assert isinstance(LT.inductance(("10uH", "1uH")), str) and isinstance(LT.inductance(("FIXED IND",)), str)
    assert abs(LT.inductance(("470nH",)) - 0.47) < 1e-9


def test_tdks_pad_length_printed_on_the_lines_ends():
    s = clf7045()
    body = (7.2, 6.9)
    v = s.check(spec(2.0, 2.2, 5.9, body), "CLF7045T-100M-H")
    assert agreed(v, pad_length="2.0", gap="3.9", pad_width="2.2"), v
    for l, w, c in ((3.9, 2.2, 5.9), (2.2, 2.0, 6.1), (2.0, 3.9, 4.2)) + tuple(wrong_lands((2.0, 3.9, 2.2), (2.0, 2.2, 5.9))):
        assert s.check(spec(l, w, c, body), "CLF7045T-100M-H")["status"] == "unchecked", (l, w, c)


def test_a_drawing_not_to_scale_is_read_by_its_dimensions_not_its_proportions():
    s = srp4020()
    body = (4.8, 4.0)
    v = s.check(spec(1.9, 1.5, 4.1, body), "SRP4020-2R2M")
    assert agreed(v, gap="2.2", span="6.0", pad_width="1.5"), v
    # what the picture's proportions would give (pads 1.5 wide drawn 35 pt: 0.6 mm long, or 1.9 long and 4.6 wide)
    for l, w, c in ((0.62, 1.5, 3.0), (1.9, 4.6, 4.1), (1.5, 1.9, 3.7), (1.5, 1.9, 4.5)) + tuple(
            wrong_lands((2.2, 6.0, 1.5), (1.9, 1.5, 4.1))):
        assert s.check(spec(l, w, c, body), "SRP4020-2R2M")["status"] == "unchecked", (l, w, c)
    # the inch numbers taken for mm
    assert s.check(spec(0.0745, 0.059, 0.1615, body))["status"] == "unchecked"


def test_coilcrafts_centre_distance_and_a_title_under_the_drawing():
    s = xfl4020()
    body = (4.0, 4.0)
    v = s.check(spec(0.98, 3.4, 2.37, body), "XFL4020-102MEB")
    assert agreed(v, pad_length="0.98", centre_distance="2.37", pad_width="3.4"), v
    # main agreed six wrong lands on this sheet's three numbers (2026-12-07, tried on the real PDF): none may now
    for l, w, c in ((1.03, 0.98, 3.4), (1.03, 0.98, 2.37), (0.98, 2.37, 2.42), (1.21, 2.37, 2.19), (0.98, 3.4, 3.35),
                    (1.39, 3.4, 2.37)) + tuple(wrong_lands((0.98, 2.37, 3.4), (0.98, 3.4, 2.37))):
        assert s.check(spec(l, w, c, body), "XFL4020-102MEB")["status"] == "unchecked", (l, w, c)


# ================================================================== any land, drawn to order: every wrong read
IND = ((1.4, 2.2, 3.0), (5.2, 5.0))            # a 5.2 x 5.0 mm inductor: pads 1.4 long, 2.2 wide, 3.0 apart
SMA = ((2.0, 1.5, 2.5), (4.3, 2.6))            # an SMA diode
CHIP = ((0.75, 0.9, 0.7), (1.6, 0.8))          # an 0603
SQUARE = ((1.2, 1.2, 0.9), (2.0, 1.3))         # square pads, a pad more than half the body long (a chip LED)
SAME = ((1.0, 3.0, 1.0), (3.0, 3.0))           # the gap as long as the pads (TDK VLS3015: 1.0 | 1.0 | 1.0)
LANDS = (IND, SMA, CHIP, SAME)
SHOWS = (("pad length", "gap", "pad width"), ("gap", "span", "pad width"), ("pad length", "span", "pad width"),
         ("pad length", "centre distance", "pad width"), ("gap", "centre distance", "pad width"),
         ("pad length", "gap", "span", "pad width"))


def printed(l, w, g, show):
    return [{"pad length": l, "gap": g, "span": g + 2 * l, "centre distance": g + l, "pad width": w}[r] for r in show]


def test_the_true_read_agrees_and_no_other_land_made_of_the_printed_numbers_does():
    n = 0
    for (l, w, g), body in LANDS:
        true = (l, w, g + l)
        for show in SHOWS:
            for upright in (False, True):
                for k in (9.0, 14.0):
                    s, _, _ = land_sheet(l, w, g, k=k, upright=upright, show=show, both=(k > 10))
                    v = s.check(spec(*true, body))
                    assert v["status"] == "agreed" and set(v["printed"]) == set(show), (true, show, upright, v)
                    for x in wrong_lands(printed(l, w, g, show), true):
                        v = s.check(spec(*x, body))
                        assert v["status"] == "unchecked", (true, show, upright, x, v)
                        n += 1
    assert n > 2000


def test_the_pads_turned_90_degrees_never_agree():
    # the read swapped the pad's two sizes and worked the centre distance out from the printed gap, or span, with
    # its own wrong pad length: made of the same printed numbers
    for (l, w, g), body in LANDS + (SQUARE,):
        for show in SHOWS:
            for upright in (False, True):
                s, _, _ = land_sheet(l, w, g, upright=upright, show=show)
                for turned in ((w, l, g + w), (w, l, g + 2 * l - w), (w, l, g + l)):
                    if abs(l - w) < 0.011:
                        continue                       # square pads: turned, it is the same land
                    v = s.check(spec(*turned, body))
                    assert v["status"] == "unchecked", ((l, w, g), show, upright, turned, v)


def test_square_pads_and_equal_numbers_are_told_apart_by_the_lines():
    # the old check gave up when the pad width was the same number as a size along the pads' line (it could not show
    # which was printed for which). The lines can: Vishay IHLP2525 (gap 3.429 = pad width 3.429), TDK VLS3015
    (l, w, g), body = SAME
    s, _, _ = land_sheet(l, w, g, both=True)
    assert agreed(s.check(spec(l, w, g + l, body)), pad_length="1.0", gap="1.0", pad_width="3.0")
    s, _, _ = land_sheet(2.413, 3.429, 3.429, show=("gap", "span", "pad width"))
    assert agreed(s.check(spec(2.413, 3.429, 5.842, (6.86, 6.47))), gap="3.429", span="8.255", pad_width="3.429")
    assert s.check(spec(3.429, 2.413, 6.858, (6.86, 6.47)))["status"] == "unchecked"


def test_numbers_with_no_drawing_in_lines_never_agree():
    # an image of the drawing over real text, a PDF read without pypdfium2, a drawing of other marks than these:
    # whatever the numbers and wherever they stand
    for (l, w, g), body in LANDS:
        s, _, _ = land_sheet(l, w, g)
        for land in [(l, w, g + l)] + lands_of((l, w, g)):
            v = LT.check(s.pages(), spec(*land, body), "XYZ5252-100M")
            assert v["status"] == "unchecked", (land, v)
            assert LT.check(s.pages(), spec(*land, body), "XYZ5252-100M", {})["status"] == "unchecked"
    v = LT.check(land_sheet(1.4, 2.2, 3.0)[0].pages(), spec(1.4, 2.2, 4.4, (5.2, 5.0)))
    assert "not drawn in lines" in v["why"], v


def test_a_drawing_without_arrowheads_or_with_other_pads_is_not_read():
    (l, w, g), body = IND
    s = Sheet()
    s.title(330, 600)
    s.rect(300, 500, 314, 522).rect(344, 500, 358, 522)
    s.dim(0, 486, 300, 314, "1.4", frm=500, heads=False).dim(0, 486, 314, 344, "3.0", frm=500, heads=False)
    s.dim(1, 372, 500, 522, "2.2", frm=358, heads=False)
    v = s.check(spec(l, w, g + l, body))
    assert v["status"] == "unchecked" and "cannot be tied" in v["why"], v
    # pads with a corner cut off (Wurth WE-TPC draws them so): not two plain rectangles
    s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g)
    cut = Sheet()
    cut.runs = s.runs
    cut.paths = [p for p in s.paths if not (len(p[0]) == 4 and p[1] and not p[2])]
    for x0, x1 in ((a1, b1), (a2, b2)):
        cut.paths.append(([(x0, c), (x1, c), (x1, d - 4), (x1 - 4, d), (x0, d)], True, False, True))
    v = cut.check(spec(l, w, g + l, body))
    assert v["status"] == "unchecked" and "not plain rectangles" in v["why"], v


# ================================================================== a neighbour's numbers
def with_body_view(land=True, own_title=True, x=100.0):
    """A 5.2 x 5.0 inductor's sheet: under 'Dimensions' the bottom view with its two terminals (1.0 x 1.8, 3.6 apart)
    dimensioned like pads (its left edge at x), and to the right of it the land drawing (1.4 x 2.2, 3.0 apart) under
    its own title."""
    s = Sheet()
    if own_title:
        s.text(x + 30, 600, "Dimensions", 8.0)
    land_sheet(1.0, 1.8, 3.6, at=(x, 500.0), title=False, sheet=s)
    if land:
        land_sheet(1.4, 2.2, 3.0, at=(300.0, 500.0), sheet=s)
    else:
        s.title(329, 582)                               # the land drawing itself is an image
    return s


def test_the_bodys_own_drawing_is_not_the_land_drawing():
    body = (5.2, 5.0)
    s = with_body_view()
    assert s.check(spec(1.4, 2.2, 4.4, body))["status"] == "agreed"
    assert s.check(spec(1.0, 1.8, 4.6, body))["status"] == "unchecked"          # a land made of the terminals' sizes
    # the land drawing an image: the terminals are still under their own title, not the land's
    s = with_body_view(land=False)
    v = s.check(spec(1.0, 1.8, 4.6, body))
    assert v["status"] == "unchecked" and "no two equal rectangular pads" in v["why"], v
    # two dimensioned pairs under the one land title (the body's view has no title of its own): which is the land?
    s = with_body_view(own_title=False, x=180.0)
    for land in ((1.4, 2.2, 4.4), (1.0, 1.8, 4.6)):
        v = s.check(spec(*land, body))
        assert v["status"] == "unchecked" and "more than one pair" in v["why"], (land, v)
    # ... and so it is when only one of the two can be read in full (the other's pad width is not dimensioned): the
    # one that reads in full may be the wrong one
    for full_one in (0, 1):
        s = Sheet()
        land_sheet(1.0, 1.8, 3.6, at=(180.0, 500.0), title=False, sheet=s,
                   show=("pad length", "gap", "pad width") if full_one == 0 else ("pad length", "gap"))
        land_sheet(1.4, 2.2, 3.0, at=(300.0, 500.0), sheet=s,
                   show=("pad length", "gap", "pad width") if full_one == 1 else ("pad length", "gap"))
        for land in ((1.4, 2.2, 4.4), (1.0, 1.8, 4.6)):
            v = s.check(spec(*land, body))
            assert v["status"] == "unchecked" and "more than one pair" in v["why"], (full_one, land, v)
    # the body's view with no title of its own, farther from the land title than a drawing's numbers stand from
    # theirs. Until 2026-12-09 it was not looked at, and the land agreed. The second review drew the same page with a
    # second SIZE's land in the view's place (one land title over two sizes): a read of the first size agreed for a
    # part of the second. A second dimensioned pair under the one land title, however far off, is no verdict now, as
    # it is for the pair within the title's reach above; under its own title ('Dimensions': the first case here) it
    # is that title's drawing
    s = with_body_view(own_title=False)
    for land in ((1.4, 2.2, 4.4), (1.0, 1.8, 4.6)):
        v = s.check(spec(*land, body))
        assert v["status"] == "unchecked" and "second pair of dimensioned pads" in v["why"], (land, v)


def test_a_dimension_of_another_view_that_only_lines_up_with_the_pads_gives_no_size():
    # Vishay IHLP4040: the side view over the pad layout has a terminal as long as a pad is drawn, right above it,
    # with its own dimension. Its ends are on the lines through the pad's edges; it does not reach the pads
    (l, w, g), body = IND
    s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g, show=("gap", "pad width"))
    s.rect(a1, d + 90, b1, d + 96)                      # the terminal, 90 pt over the pad
    s.dim(0, d + 110, a1, b1, "2.0", frm=d + 96)
    v = s.check(spec(l, w, g + l, body))
    assert v["status"] == "unchecked" and "cannot be tied" in v["why"], v
    v = s.check(spec(2.0, w, g + 2.0, body))            # the terminal's 2.0 taken for the pad length
    assert v["status"] == "unchecked", v
    # the same dimension drawn on the pads (its extension lines come down to them) is the pad length
    s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g, show=("gap", "pad width"))
    s.dim(0, d + 110, a1, b1, "1.4", frm=d)
    assert s.check(spec(l, w, g + l, body))["status"] == "agreed"
    lines = LD.axis_lines(s.paths)
    far = (0, d + 110, a1, b1, (a1, b1))
    assert LD.reaches(far, (0, (a1, b1, a2, b2), (c, d)), lines)
    assert not LD.reaches(far, (0, (a1, b1, a2, b2), (c, d)), [x for x in lines if not (x[0] == 1 and x[3] > d + 20)])


def test_a_family_sheet_with_a_land_drawing_per_size_gives_no_verdict():
    # a sibling size's drawing agrees with a read of ITS numbers just as well: nothing says which is this part's
    body = (5.2, 5.0)
    s, _, _ = land_sheet(1.4, 2.2, 3.0, at=(100.0, 500.0))
    land_sheet(1.6, 2.4, 3.2, at=(350.0, 500.0), sheet=s)
    for land in ((1.4, 2.2, 4.4), (1.6, 2.4, 4.8)):
        v = s.check(spec(*land, body))
        assert v["status"] == "unchecked" and "2 land drawings" in v["why"], (land, v)
    # whole numbers only (no decimal point: the old count of 'different numbers' did not see them)
    s, _, _ = land_sheet(1.0, 2.0, 3.0, at=(100.0, 500.0), labels={"pad length": "1", "gap": "3", "pad width": "2"})
    land_sheet(2.0, 3.0, 4.0, at=(350.0, 500.0), sheet=s, labels={"pad length": "2", "gap": "4", "pad width": "3"})
    v = s.check(spec(1.0, 2.0, 4.0, body))
    assert v["status"] == "unchecked" and "2 land drawings" in v["why"], v
    # the same land drawn twice (top and side by side) is one land
    s, _, _ = land_sheet(1.4, 2.2, 3.0, at=(100.0, 500.0))
    land_sheet(1.4, 2.2, 3.0, at=(350.0, 300.0), sheet=s)
    assert s.check(spec(1.4, 2.2, 4.4, body))["status"] == "agreed"


def test_a_table_of_sizes_has_no_dimension_lines():
    # 2026-11-19 to 2026-12-06 a row of a size table agreed when its line named the part's series, each number given
    # its role by value. Which column is the gap is not told by the numbers: only table_row reads a table
    rows = [("SRX4018", "1.2", "3.7", "1.6"), ("SRX5020", "1.5", "4.0", "2.1"), ("SRX6028", "2.0", "5.2", "2.6")]
    s = Sheet()
    s.title(340, 400)
    for i, (name, a, b, g) in enumerate(rows):
        y = 380 - 12 * i
        s.text(310, y, name).text(345, y, a).text(365, y, b).text(385, y, g)
        s.rect(300, y - 6, 400, y + 6)                  # the table's ruled cells
    for part, land in (("SRX5020T-4R7", (1.5, 4.0, 3.6)), ("SRX5020T-4R7", (2.1, 4.0, 3.6)),
                       ("SRX6028T-4R7", (1.5, 4.0, 3.6))):
        assert s.check(spec(*land, (5.0, 5.0)), part)["status"] == "unchecked", (part, land)


# ================================================================== units
def twinned(l, w, g, legend=None, skip=(), **kw):
    """land_sheet() with each size's inches printed just under it in brackets, as the sheets that give both units do
    (skip: the sizes printed without), and a units legend."""
    s, _, _ = land_sheet(l, w, g, **kw)
    for r in list(s.runs):
        if "Land" in r[2] or r[2] in skip or r[2] == UNIT:
            continue
        cx, cy = (r[0], r[1] + 0.25 * r[3] * len(r[2])) if r[4] else (r[0] + 0.25 * r[3] * len(r[2]), r[1])
        s.text(cx + (5.0 if r[4] else 0.0), cy - (0.0 if r[4] else 5.0), f"({float(r[2]) / 25.4:.3f})", turned=r[4])
    if legend:
        s.text(330, 410, legend, 6.0)
    return s


def test_the_inch_numbers_are_never_the_land():
    (l, w, g), body = IND
    twins = twinned(l, w, g)
    assert twins.check(spec(l, w, g + l, body))["status"] == "agreed"
    il, iw, ig = (float(f"{v / 25.4:.3f}") for v in (l, w, g))
    for b in (body, (body[0] / 25.4, body[1] / 25.4)):  # the inch numbers read as mm, with the body in mm or in inches
        v = twins.check(spec(il, iw, ig + il, b))
        assert v["status"] == "unchecked", (b, v)


INCH_LAND = {"pad length": "0.055", "gap": "0.118", "pad width": "0.087"}      # 1.4, 3.0 and 2.2 mm, in inches
AS_MM = spec(0.055, 0.087, 0.173, (0.205, 0.197))     # a read that took every inch number for mm, the body too


def test_a_page_dimensioned_in_inches_only_is_not_read():
    # 0.055 x 0.087 inch pads: the numbers are the drawing's, and a read that took them for mm (body and all) would
    # agree with every one of them. The page says inches and prints no mm: nothing is converted, nothing agrees
    s, _, _ = land_sheet(1.4, 2.2, 3.0, labels=INCH_LAND, unit=None)
    s.text(330, 410, "Dimensions in inches", 6.0)
    v = s.check(AS_MM)
    assert v["status"] == "unchecked" and "in inches and prints no mm" in v["why"], v


def test_where_the_page_names_inches_a_size_is_mm_only_with_its_inches_beside_it():
    (l, w, g), body = IND
    true = spec(l, w, g + l, body)
    # the usual sheet in both units prints both for every size (Vishay 'in inches [millimeters]', Bourns 'MM (INCHES)')
    for legend in ("DIMENSIONS in inches [millimeters]", "DIMENSIONS: MM (INCHES)", "Dimensions mm (inches)"):
        assert twinned(l, w, g, legend).check(true)["status"] == "agreed", legend
    # an inch drawing on a page that says mm somewhere else (its tape, its height): before 2026-12-07 a page that
    # named mm at all was taken to be in mm, and the read that took the inches for mm agreed with every number
    for other in ("Tape width 12 mm", "Unit height of 2 mm", "DIMENSIONS in inches [millimeters]"):
        s, _, _ = land_sheet(l, w, g, labels=INCH_LAND, unit=None)
        s.text(330, 410, "Dimensions are in inches", 6.0).text(330, 400, other, 6.0)
        v = s.check(AS_MM)
        assert v["status"] == "unchecked" and "the page names inches" in v["why"] and "is in mm" in v["why"], (other, v)
    # 'inches [millimeters]' over plain numbers: by its own legend they are inches. No verdict on the mm read either
    s, _, _ = land_sheet(l, w, g)
    s.text(330, 410, "DIMENSIONS in inches [millimeters]", 6.0)
    v = s.check(true)
    assert v["status"] == "unchecked" and "in inches is not printed beside it" in v["why"], v
    # every size needs its twin: one printed without is not shown to be mm
    for lone in ("1.4", "3.0", "2.2"):
        v = twinned(l, w, g, "Dimensions: mm (inches)", skip=(lone,)).check(true)
        assert v["status"] == "unchecked" and f"({lone})" in v["why"], (lone, v)
    # a twin of another size, or one far from its number, shows nothing
    s = twinned(l, w, g, "Dimensions: mm (inches)", skip=("2.2",))
    s.text(120, 700, f"({2.2 / 25.4:.3f})")
    assert s.check(true)["status"] == "unchecked"
    # the land title's own unit settles it: 'Recommended Land Pattern: [mm]' on a page that names an inch reel
    for title, want in (("Recommended Land Pattern: [mm]", "agreed"), ("Recommended Land Pattern", "unchecked"),
                        ("Recommended Land Pattern: inch [mm]", "unchecked")):
        s, _, _ = land_sheet(l, w, g, title=False)
        s.title(322, 582, title).text(330, 410, "The parts are supplied 1000 pieces to a 13-inch reel of 12 mm tape.", 6.0)
        v = s.check(true)
        assert v["status"] == want and (want == "agreed" or "the page names inches" in v["why"]), (title, v)
    # and a page that states mm and never names inches is in mm (2026-12-09: one that states no unit at all is
    # not: test_land_drawing_1209)
    assert land_sheet(l, w, g)[0].check(true)["status"] == "agreed"


def test_inches_stated_on_another_page_leave_a_page_without_a_unit_open():
    (l, w, g), body = IND
    true = spec(l, w, g + l, body)
    run = lambda t: (60.0, 700.0, t, 8.0, False)

    def verdict(first, sheet, read=true):
        return LT.check({1: [run(t) for t in first], 2: list(sheet.runs)}, read, "XYZ5252-100M", {2: list(sheet.paths)})
    inch_land = land_sheet(l, w, g, labels=INCH_LAND, unit=None)[0]
    plain = land_sheet(l, w, g, unit=None)[0]
    for legend in ("Dimensions are in inches", "DIMENSIONS: INCHES", "Unit: inch", "Outline (inches)",
                   "DIMENSIONS in inches [millimeters]", "Dimensions: mm (inches)", "inch / mm"):
        v = verdict([legend], inch_land, AS_MM)       # the inch drawing, read as mm
        assert v["status"] == "unchecked" and "page 1 gives dimensions in inches" in v["why"], (legend, v)
        assert verdict([legend], plain)["status"] == "unchecked", legend       # nothing says this page is in mm
        assert verdict([legend], twinned(l, w, g, unit=None))["status"] == "agreed", legend          # its twins do
    stated, _, _ = land_sheet(l, w, g, unit=None)
    stated.text(330, 410, "Dimensions in mm", 6.0)
    assert verdict(["Dimensions are in inches"], stated)["status"] == "agreed"            # the page's own legend does
    titled, _, _ = land_sheet(l, w, g, title=False, unit=None)
    titled.title(322, 582, "Recommended Land Pattern: [mm]")
    assert verdict(["Dimensions are in inches"], titled)["status"] == "agreed"
    # an inch reel, an inch tolerance or a sentence on another page is no statement of the drawings' unit: the land
    # page's own 'Unit: mm' stands (2026-12-09: with no unit stated on the land's page there is no verdict)
    for text in ("Packaging: 1000 pcs. per 13-inch reel", "Coplanarity 0.004 inch max", "Features", "7 inch reel"):
        assert verdict([text], land_sheet(l, w, g)[0])["status"] == "agreed", text
        v = verdict([text], plain)
        assert v["status"] == "unchecked" and "does not state that its dimensions are in mm" in v["why"], (text, v)
    assert verdict(["Dimensions are in inches"], twinned(l, w, g, skip=("2.2",), unit=None))["status"] == "unchecked"


# ================================================================== a drawing that is not read whole
def test_a_drawing_too_dense_to_read_or_one_whose_reading_breaks_gives_no_verdict():
    (l, w, g), body = IND
    true = spec(l, w, g + l, body)
    s, _, _ = land_sheet(l, w, g)
    assert s.check(true)["status"] == "agreed"
    for k in range(LD.MOST // 8 + 1):                   # a page full of short slanted strokes around the drawing
        x, y = 250.0 + (k % 100) * 1.5, 380.0 + (k // 100) * 2.0
        s.paths.append(([(x + j, y + (j % 2)) for j in range(8)], False, False, True))
    v = s.check(true)
    assert v["status"] == "unchecked" and "more lines" in v["why"], v
    cells, _, _ = land_sheet(l, w, g)                   # ... or of little boxes (a ruled table drawn cell by cell)
    for k in range(LD.MOST_RECTS + 1):
        x, y = 150.0 + (k % 60) * 4.0, 610.0 + (k // 60) * 4.0
        cells.rect(x, y, x + 3.0, y + 3.0)
    v = cells.check(true)
    assert v["status"] == "unchecked" and "more lines" in v["why"], v
    # a reading that breaks is no verdict (and never an agreement): the part keeps its hold
    s, _, _ = land_sheet(l, w, g)
    real = LD.read
    try:
        def broken(*a, **k):
            raise ZeroDivisionError("a drawing this was not written for")
        LD.read = broken
        v = s.check(true)
    finally:
        LD.read = real
    assert v["status"] == "unchecked" and "could not be read (ZeroDivisionError)" in v["why"], v
    # two noughts printed on one dimension (2026-12-07: they dropped each other as inch twins and the read broke)
    s, _, _ = land_sheet(l, w, g, labels={"gap": "0"})
    s.text(336.0, 489.5, "0")
    assert s.check(true)["status"] == "unchecked"
    zero = (0.0, "0", 1.0, 1.0, False, (0, 0, 2, 2))
    assert LD._sizes([zero, tuple(zero)]) and LD._sizes([zero, (3.0, "3.0", 5.0, 1.0, False, (4, 0, 6, 2))])[0][1] == "3.0"


def test_a_page_read_only_in_part_is_a_page_not_read():
    (l, w, g), body = IND
    true = spec(l, w, g + l, body)
    s, _, _ = land_sheet(l, w, g)
    data = s.pdf()
    assert LT.check_pdf(data, true, "X")["status"] == "agreed" and 1 in LD.page_paths(data, [1])
    # one path of more segments than are read (a plot, a logo): what else it draws is unknown
    long_ = land_sheet(l, w, g)[0]
    long_._ops.append("50 50 m " + " ".join(f"{50 + (k % 400)} {50 + (k % 7)} l" for k in range(20001)) + " S")
    data = long_.pdf()
    assert LD.page_paths(data, [1]) == {}
    v = LT.check_pdf(data, true, "X")
    assert v["status"] == "unchecked" and "not drawn in lines this can read" in v["why"], v
    # forms nested deeper than are read: what the innermost one draws is unknown
    deep = land_sheet(l, w, g)[0]
    for depth in (LD.DEPTH, LD.DEPTH + 3):
        assert 1 not in LD.page_paths(nested_pdf(deep, depth), [1]), depth
        assert LT.check_pdf(nested_pdf(deep, depth), true, "X")["status"] == "unchecked", depth
    for depth in (1, 2, LD.DEPTH - 1):                  # read to the bottom: the dot is among the paths
        data = nested_pdf(deep, depth)
        assert any(p[0] == [(10.0, 10.0), (12.0, 12.0)] for p in LD.page_paths(data, [1])[1]), depth
        assert LT.check_pdf(data, true, "X")["status"] == "agreed", depth


def test_a_second_land_drawing_that_was_not_read_leaves_the_first_ones_agreement_open():
    (l, w, g), body = IND
    true = spec(l, w, g + l, body)
    one, _, _ = land_sheet(l, w, g)
    other = Sheet().title(300, 600, "Recommended Land Pattern")           # a second page with a land drawing
    pages = {1: list(one.runs), 2: list(other.runs)}
    # its drawing is an image (the page was read: no lines there): the first page's drawing stands, as before
    assert LT.check(pages, true, "X", {1: list(one.paths), 2: []})["status"] == "agreed"
    # its lines were not read (the page not read whole): they may draw another land
    v = LT.check(pages, true, "X", {1: list(one.paths)})
    assert v["status"] == "unchecked" and "not drawn in lines this can read" in v["why"], v
    # too many lines to read, or a reading that broke
    dense = [([(250.0 + j, 500.0 + (j % 2)) for j in range(LD.MOST + 1)], False, False, True)]
    v = LT.check(pages, true, "X", {1: list(one.paths), 2: dense})
    assert v["status"] == "unchecked" and "more lines" in v["why"], v
    real = LD.read
    try:
        def broken(paths, *a, **k):
            if paths and len(paths[0][0]) == 3 and paths[0][2] is False and paths[0][3] is True:
                raise ValueError("the second page's drawing")
            return real(paths, *a, **k)
        LD.read = broken
        mark = [([(250.0, 500.0), (260.0, 505.0), (270.0, 500.0)], False, False, True)]
        v = LT.check(pages, true, "X", {1: list(one.paths), 2: mark})
    finally:
        LD.read = real
    assert v["status"] == "unchecked" and "could not be read (ValueError)" in v["why"], v
    assert LT.check(pages, true, "X", {1: list(one.paths), 2: mark})["status"] == "agreed"   # (lines that are no land)


def nested_pdf(sheet, depth):
    """The sheet's page with a dot drawn `depth` forms deep under it (form in form in form ...)."""
    ops = "0.5 w\n" + "\n".join(sheet._ops) + "\n/X1 Do\n"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [5 0 R] /Count 1 >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            f"<< /Length {len(ops)} >>\nstream\n{ops}endstream",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> "
            "/XObject << /X1 6 0 R >> >> /Contents 4 0 R >>"]
    for k in range(depth):
        last = k == depth - 1
        body = "10 10 m 12 12 l S\n" if last else "/X1 Do\n"
        res = "" if last else f" /Resources << /XObject << /X1 {7 + k} 0 R >> >>"
        objs.append(f"<< /Type /XObject /Subtype /Form /BBox [0 0 612 792]{res} /Length {len(body)} >>\n"
                    f"stream\n{body}endstream")
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()


# ================================================================== what is and is not a land drawing
def test_a_title_that_warns_against_its_drawing_is_no_land_title():
    for title in ("Land pattern to avoid", "Not recommended land pattern", "Wrong PCB layout", "Land pattern (NG)"):
        s, _, _ = land_sheet(1.4, 2.2, 3.0, title=False)
        s.title(329, 582, title)
        v = s.check(spec(1.4, 2.2, 4.4, (5.2, 5.0)))
        assert v["status"] == "unchecked" and "no land drawing title" in v["why"], (title, v)
    # ... and the pads under it are not the pads of the good drawing beside it
    s, _, _ = land_sheet(1.4, 2.2, 3.0, at=(100.0, 500.0), title=False)
    s.title(129, 582, "Land pattern to avoid").title(430, 582)
    v = s.check(spec(1.4, 2.2, 4.4, (5.2, 5.0)))
    assert v["status"] == "unchecked" and "no two equal rectangular pads" in v["why"], v


def test_more_than_two_pads_or_a_second_outline_is_no_plain_two_pad_land():
    (l, w, g), body = IND
    true = spec(l, w, g + l, body)
    # a third pad in line (a three-pad land dimensioned on its first two)
    s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g)
    s.rect(b2 + (a2 - b1), c, b2 + (a2 - b1) + (b1 - a1), d)
    v = s.check(true)
    assert v["status"] == "unchecked" and "more than two pads" in v["why"], v
    # four pads, two by two (a second row under the first)
    s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g)
    s.rect(a1, c - 60, b1, c - 60 + (d - c)).rect(a2, c - 60, b2, c - 60 + (d - c))
    v = s.check(true)
    assert v["status"] == "unchecked" and "more than two pads" in v["why"], v
    # four pads fully dimensioned both ways: two pairs along x, two along y
    s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g)
    lo = c - 60
    s.rect(a1, lo, b1, lo + (d - c)).rect(a2, lo, b2, lo + (d - c))
    s.dim(1, a1 - 14, lo + (d - c), c, "3.8", frm=a1).dim(1, a1 - 14, lo, lo + (d - c), "2.2", frm=a1)
    s.dim(0, lo - 14, a1, b1, "1.4", frm=lo)
    assert s.check(true)["status"] == "unchecked"
    # a paste or mask opening drawn inside each pad, or around it: which outline do the dimensions measure?
    for grow in (-3.0, 3.0):
        s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g)
        s.rect(a1 - grow, c - grow, b1 + grow, d + grow).rect(a2 - grow, c - grow, b2 + grow, d + grow)
        v = s.check(true)
        assert v["status"] == "unchecked", (grow, v)
    # the body's outline around both pads, or over their inner halves, is part of an ordinary land drawing
    for box in ((a1 - 5, c - 5, b2 + 5, d + 5), ((a1 + b1) / 2, c - 5, (a2 + b2) / 2, d + 5)):
        s, _, _ = land_sheet(l, w, g)
        s.rect(*box)
        assert s.check(true)["status"] == "agreed", box


def test_pads_drawn_too_small_to_tell_their_edges_apart_are_not_read():
    (l, w, g), body = CHIP
    s, _, _ = land_sheet(l, w, g, k=4.0)                # pads 3.6 pt long, 2.8 pt apart
    v = s.check(spec(l, w, g + l, body))
    assert v["status"] == "unchecked", v
    assert LD.role_of((0, 0.0, 0.0, 3.6, (0, 3.6)), (0, (0.0, 3.6, 6.4, 10.0), (0.0, 20.0))) is None
    assert LD.role_of((0, 0.0, 0.0, 9.0, (0, 9.0)), (0, (0.0, 9.0, 16.0, 25.0), (0.0, 20.0))) == "pad length"


# ================================================================== which number is on which dimension
def test_a_number_that_is_on_no_one_dimension_labels_none():
    (l, w, g), body = IND
    true = spec(l, w, g + l, body)
    # between two dimension lines, as near to one as to the other
    s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g, show=("gap", "pad width"))
    s.dim(0, d + 14, a1, b2, frm=d).dim(0, d + 26, a1, b2, frm=d)
    s.text((a1 + b2) / 2, d + 20, "5.8")
    v = s.check(true)
    assert v["status"] == "unchecked" and "cannot be tied" in v["why"], v
    # far off its dimension's middle: more likely the label of a neighbour (a chain of dimensions on one line)
    s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g, show=("gap", "pad width"))
    s.dim(0, d + 14, a1, b2, frm=d)
    s.text(a1 + 8, d + 18, "1.4")
    assert s.check(true)["status"] == "unchecked"
    assert s.check(spec(l, w, 1.4 - l, body))["status"] == "unchecked"
    # beside a dimension whose line does not run on to it: no leader, no label
    s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g, show=("gap", "pad width"))
    s.dim(0, d + 14, a1, b1, frm=d)
    s.text(b1 + 16, d + 14, "1.4")
    assert s.check(true)["status"] == "unchecked"
    s.line(b1, d + 14, b1 + 26, d + 14)                 # ... with the line drawn out under it: a label
    assert s.check(true)["status"] == "agreed"


def test_a_label_nudged_off_its_place_is_on_its_own_dimension_or_on_none():
    # a drawing program's user sets each label by hand: every label moved up to 6 pt any way (its text is 7 pt). The
    # drawing then still reads as the true land, or as nothing: never is a number given to another dimension
    reads = full = 0
    for (l, w, g), body in (IND, SMA):
        truth = {"pad length": l, "gap": g, "span": g + 2 * l, "centre distance": g + l, "pad width": w}
        for show in SHOWS[:4]:
            for upright in (False, True):
                s0, _, _ = land_sheet(l, w, g, upright=upright, show=show)
                assert s0.check(spec(l, w, g + l, body))["status"] == "agreed"
                for i, r in enumerate(s0.runs):
                    if "Land" in r[2]:
                        continue
                    for dx in (-6, -4, -2, 0, 2, 4, 6):
                        for dy in (-6, -4, -2, 0, 2, 4, 6):
                            runs = [q if j != i else (q[0] + dx, q[1] + dy) + q[2:] for j, q in enumerate(s0.runs)]
                            d = LD.read(s0.paths, LT.drawn_numbers(runs, whole=True))
                            reads += 1
                            full += "sizes" in d
                            for role, n in (d.get("sizes") or {}).items():
                                assert abs(n[0] - truth[role]) < 1e-9, ((l, w, g), show, upright, r[2], dx, dy, role, n[1])
    assert reads > 2000 and full > reads // 4, (reads, full)


def test_a_dimension_with_two_sizes_or_a_size_printed_two_ways_gives_no_verdict():
    (l, w, g), body = IND
    true = spec(l, w, g + l, body)
    s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g)
    s.text((b1 + a2) / 2, c - 14 - 3.5, "3.2")           # a second number under the gap's line
    v = s.check(true)
    assert v["status"] == "unchecked" and "two sizes on one dimension" in v["why"], v
    assert s.check(spec(l, w, 3.2 + l, body))["status"] == "unchecked"
    # the pads' lengths labelled differently (1.4 and 1.6): not two equal pads' land
    s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g)
    s.dim(0, c - 14, a2, b2, "1.6", frm=c)
    v = s.check(true)
    assert v["status"] == "unchecked" and "two sizes for the pad length" in v["why"], v
    # a count beside the size ('2 places') is no second size; a whole number alone on a dimension is its size
    s, (a1, b1, a2, b2), (c, d) = land_sheet(l, w, g)
    s.text((a1 + b1) / 2, c - 14 - 3.5, "2 PLCS", size=4.0)
    assert s.check(true)["status"] == "agreed"
    s, _, _ = land_sheet(1.0, 2.0, 3.0, labels={"pad length": "1", "gap": "3", "pad width": "2"})
    assert agreed(s.check(spec(1.0, 2.0, 4.0, body)), pad_length="1", gap="3", pad_width="2")
    assert s.check(spec(1.0, 2.0, 4.2, body))["status"] == "unchecked"
    assert s.check(spec(1.0, 3.0, 3.0, body))["status"] == "unchecked"


def test_every_size_the_drawing_dimensions_must_be_the_reads():
    # the read agrees with the pad width and two sizes along the pads, and the drawing dimensions a third that the
    # read's land does not have (a drawing that contradicts itself, or a label this tied to the wrong line)
    (l, w, g), body = IND
    s, _, _ = land_sheet(l, w, g, show=("pad length", "gap", "span", "pad width"), labels={"span": "6.2"})
    v = s.check(spec(l, w, g + l, body))
    assert v["status"] == "unchecked" and "span 6.2" in v["why"], v
    # fewer than the pad width and two sizes along the pads
    for show in (("pad length", "gap"), ("gap", "pad width"), ("pad length", "pad width"), ("span", "pad width")):
        s, _, _ = land_sheet(l, w, g, show=show)
        assert s.check(spec(l, w, g + l, body))["status"] == "unchecked", show
    s, _, _ = land_sheet(l, w, g, show=("pad length", "pad width"), both=True)   # the pad length twice is one size
    assert s.check(spec(l, w, g + l, body))["status"] == "unchecked"


def test_the_land_must_still_fit_the_body_the_read_gives():
    (l, w, g), body = IND
    s, _, _ = land_sheet(l, w, g)
    assert s.check(spec(l, w, g + l, (9.0, 9.0)))["status"] == "unchecked"
    v = s.check({"pin_count": 2, "land": {"pad_length": l, "pad_width": w, "pad_center": (g + l) / 2}})
    assert v["status"] == "unchecked" and "body size" in v["why"], v
    assert s.check({"pin_count": 3, "land": {"pad_length": l, "pad_width": w, "pad_center": (g + l) / 2}})["status"] == "unchecked"


# ================================================================== the lines themselves (land_drawing)
def test_rectangles_tips_and_dimensions():
    s = Sheet()
    s.rect(10, 10, 30, 50).rect(60, 10, 80, 50, strokes=True)
    s.line(5, 30, 90, 30)                               # a centre line across both: cuts no pad in two
    rects = LD.rectangles(s.paths)
    assert sorted(tuple(round(v) for v in r) for r in rects) == [(10, 10, 30, 50), (60, 10, 80, 50)], rects
    (axis, edges, across, _), = LD.pairs(rects)
    assert axis == 0 and [round(v) for v in edges + across] == [10, 30, 60, 80, 10, 50]
    assert LD.pairs([(0, 0, 10, 20), (30, 0, 40, 26)]) == [] and LD.pairs([(0, 0, 10, 20), (10.5, 0, 20.5, 20)]) == []
    assert LD.pairs([(0, 0, 10, 20), (30, 5, 40, 25)]) == []                    # not on one line
    # an arrowhead: a filled triangle, an open V of two strokes in one path; hatching and a square are none
    s = Sheet().head(100, 50, 0, 1).head(40, 50, 0, -1).head(70, 90, 1, 1)
    s.paths.append(([(200, 53), (206, 50), (200, 47)], False, False, True))    # > : an open V pointing right
    s.line(0, 0, 10, 10).line(2, 0, 12, 10).rect(300, 300, 310, 310)
    tips = sorted((round(t[0]), round(t[1]), t[2], t[3]) for t in LD.arrow_tips(s.paths))
    assert tips == [(40, 50, 0, -1), (70, 90, 1, 1), (100, 50, 0, 1), (206, 50, 0, 1)], tips
    # a chain on one line: three dimensions, each between neighbouring tips; the tip 1.6 pt short of its extension
    # line is measured from the line (TDK draws them so)
    s = Sheet()
    s.dim(0, 100, 10, 30, frm=120).dim(0, 100, 30, 60, frm=120).dim(0, 100, 60, 80, frm=120)
    s.paths = [(([(q[0] + (1.6 if abs(q[0] - 10) < 0.01 and len(p[0]) == 3 else 0.0), q[1]) for q in p[0]],) + p[1:])
               for p in s.paths]
    dims = LD.measured(LD.arrow_tips(s.paths), LD.axis_lines(s.paths))
    assert sorted((round(d[2]), round(d[3])) for d in dims) == [(10, 30), (30, 60), (60, 80)], dims
    pair = (0, (10.0, 30.0, 60.0, 80.0), (120.0, 160.0))
    assert sorted(LD.role_of(d, pair) for d in dims) == ["gap", "pad length", "pad length"]
    assert LD.role_of((0, 100, 10, 80, (10, 80)), pair) == "span"
    assert LD.role_of((0, 100, 20, 70, (20, 70)), pair) == "centre distance"
    assert LD.role_of((0, 100, 10, 60, (10, 60)), pair) == "centre distance"   # left edge to left edge: the pitch
    assert LD.role_of((1, 100, 120, 160, (120, 160)), pair) == "pad width"
    assert LD.role_of((0, 100, 10, 45, (10, 45)), pair) is None and LD.role_of((1, 100, 10, 30, (10, 30)), pair) is None
    assert LD.role_of((0, 100, 12, 31.5, (12, 31.5)), pair) is None            # 2 pt and 1.5 pt off the edges


# ================================================================== through a real PDF (pypdfium2)
def test_a_real_pdf_gives_the_same_verdicts():
    for (l, w, g), body in (IND, SMA):
        for upright, show in ((False, SHOWS[0]), (True, SHOWS[1]), (False, SHOWS[5])):
            s, _, _ = land_sheet(l, w, g, upright=upright, show=show, k=12.0)
            data = s.pdf()
            v = LT.check_pdf(data, spec(l, w, g + l, body), "XYZ5252-100M")
            assert v["status"] == "agreed" and set(v["printed"]) == set(show) and v["page"] == 1, (show, upright, v)
            for x in wrong_lands(printed(l, w, g, show), (l, w, g + l))[:40]:
                assert LT.check_pdf(data, spec(*x, body), "XYZ5252-100M")["status"] == "unchecked", x
    for s, land, body in ((wurth_lhmi(), WURTH, WURTH_BODY), (clf7045(), (2.0, 2.2, 5.9), (7.2, 6.9)),
                          (srp4020(), (1.9, 1.5, 4.1), (4.8, 4.0)), (xfl4020(), (0.98, 3.4, 2.37), (4.0, 4.0)),
                          (ihlp1616(), (1.8545, 2.286, 3.7845), IHLP1616_BODY)):
        assert LT.check_pdf(s.pdf(), spec(*land, body), "X")["status"] == "agreed", land
    assert LT.check_pdf(ihlp1616().pdf(), spec(1.93, 2.286, 3.709, IHLP1616_BODY), "X")["status"] == "unchecked"
    assert LT.check_pdf(b"", spec(1.4, 2.2, 4.4, (5.2, 5.0)))["status"] == "unchecked"
    assert LT.check_pdf(b"not a pdf", spec(1.4, 2.2, 4.4, (5.2, 5.0)))["status"] == "unchecked"


def test_text_and_lines_the_page_clips_away_are_not_read():
    # Bourns SRR0604, page 1: an older drawing's lines and numbers are still in the file, in the same place as the
    # land drawing, clipped away (a person sees none of it). The text layer gave them all, and '1.65' stood on the
    # hidden drawing's dimension. Shown: the land 1.4 x 2.2, gap 3.0. Hidden: 1.6 x 2.4, gap 3.2, slightly shifted
    (l, w, g), body = IND
    shown, _, _ = land_sheet(l, w, g)
    old, _, _ = land_sheet(1.6, 2.4, 3.2, at=(304.0, 503.0), title=False)
    data = shown.pdf(hidden=old)
    assert LT.check_pdf(data, spec(l, w, g + l, body), "X")["status"] == "agreed"
    assert LT.check_pdf(data, spec(1.6, 2.4, 4.8, body), "X")["status"] == "unchecked"
    texts = [r[2] for r in LT.placed_runs(data)[1]]
    assert "1.4" in texts and "1.6" not in texts and "3.2" not in texts, texts
    # the same two drawings both on show: two pairs of pads in one place, no verdict for either
    both = Sheet()
    both._ops = shown._ops + old._ops
    data = both.pdf()
    assert "1.6" in [r[2] for r in LT.placed_runs(data)[1]]
    for land in ((l, w, g + l), (1.6, 2.4, 4.8)):
        assert LT.check_pdf(data, spec(*land, body), "X")["status"] == "unchecked", land


# ================================================================== the cross-check hands over the description
def test_the_distributors_description_goes_to_the_land_check_and_the_read_does_not_choose():
    seen = {}
    real = LT.check_pdf

    def fake(data, spec, part=None, values=()):
        seen.update(part=part, values=tuple(values))
        return {"status": "unchecked", "why": "x"}
    LT.check_pdf = fake
    try:
        CC.land_printed({"data": b"%PDF", "part": "IHLP4040DZER100M01", "search_description": "FIXED IND 10UH 6.8A",
                         "value": "0.47uH"},
                        {"spec": dict(spec(*LEFT, IHLP4040_BODY), description="Inductor 0.47 uH")})
    finally:
        LT.check_pdf = real
    assert seen == {"part": "IHLP4040DZER100M01", "values": ("FIXED IND 10UH 6.8A",)}, seen
