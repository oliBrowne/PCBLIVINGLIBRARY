"""The land drawing must be ALL the drawing shows, in mm, and the land title's own (2026-12-09).

An independent review of the 2026-12-07 work (land_drawing: a printed number's role is read from the drawing's lines)
found ways a WRONG land agreed with the PDF's own text, one of them on real sheets:

    1  Nexperia's SOD882 footprint draws each solder land with rounded corners and the solder PASTE inside it as a
       plain rectangle: the paste (0.3 x 0.6) was read as the land (0.4 x 0.7)
    2  the land drawing a picture (or rounded pads), the part's bottom view in lines beside it: the terminals agreed
    3  a land of three or four pads whose extra pads are another size: the two-pad read agreed
    4  a reflow and a flow drawing under one land title: the flow land agreed
    5  an inch drawing that never prints the word 'inch': the inches agreed as mm
    6  a land drawing that was not read, beside two drawings told apart by their inductance captions
    7  the legend's entry 'solder lands' taken for a land title

A second review (of that fix) found five more, all on made-up pages built from real ones (sections 8 to 12):

    8   a 'Solder pads' caption dropped as a legend's entry because the page also captions a 'Solder paste' drawing:
        the paste drawing under the land title agreed
    9   the land drawn in dashes, hatching or thick strokes, the part's bottom view in rectangles beside it
    10  one land title over the drawings of two sizes, the second one farther off than a drawing's numbers stand
    11  'mm' in a note about the tape or the reel taken for the unit of the land drawing
    12  a third pad drawn as one thick stroke
    13  a solder paste or stencil drawing, captioned so, alone under the land title
    14  (found while closing 10) a second land title over a land that is dimensioned in full but is no plain
        two-pad land, printed in whole numbers: the first title's land agreed as the PDF's one land

Every wrong or unsure case here must stay "unchecked": only "agreed" lets a part release with no person's look. The
drawings are made by tests.land_draw. Plain functions: python3 -m tests.run_all test_land_drawing_1209"""
from ecadlib import land_drawing as LD, land_text as LT
from tests.land_draw import UNIT, Sheet, ihlp4040, land_sheet, spec, wurth_lhmi

L, W, G = 1.4, 2.2, 3.0                               # a 5.2 x 5.0 inductor's land: pads 1.4 x 2.2, 3.0 apart
BODY = (5.2, 5.0)
TRUE = spec(L, W, G + L, BODY)
TERMINALS = spec(1.0, 1.8, 4.6, BODY)                 # the part's own terminals (1.0 x 1.8, 3.6 apart) copied as the land


def held(v, *words):
    return v["status"] == "unchecked" and all(w in v["why"] for w in words)


def dashes(s, x0, y0, x1, y1, on=3.0, off=2.0):
    """A straight line along x or y drawn as separate dashes."""
    length = max(abs(x1 - x0), abs(y1 - y0))
    t = 0.0
    while t < length:
        u = min(t + on, length)
        s.line(x0 + (x1 - x0) * t / length, y0 + (y1 - y0) * t / length,
               x0 + (x1 - x0) * u / length, y0 + (y1 - y0) * u / length)
        t += on + off
    return s


# ================================================================== 1: a land with a paste opening inside it
SOD882 = (1.0, 0.6)                                   # the body
PASTE, LAND, RESIST = (0.3, 0.6, 0.7), (0.4, 0.7, 0.7), (0.5, 0.8, 0.7)      # pad length, pad width, centres


def sod882(outline="closed", own=False):
    """Nexperia's reflow footprint for SOD882, 89 pt a mm: the solder paste as two plain rectangles 0.3 x 0.6 with
    centres 0.7 apart, dimensioned, each inside its solder land 0.4 x 0.7 (0.05 larger all round). outline: how the
    land is drawn: "closed" (one outline with rounded corners, as Nexperia does), "cut" (corners cut off), "filled"
    (a filled shape), "loose" (eight separate strokes), "dashed" (dashes, corners left open), None (not at all).
    own: the land's own length dimensioned too (0.4)."""
    k = 89.0
    s, (a1, b1, a2, b2), (c, d) = land_sheet(0.3, 0.6, 0.4, k=k, at=(250.0, 480.0),
                                             show=("pad length", "centre distance", "pad width"))
    e = 0.05 * k
    for x0, x1 in ((a1, b1), (a2, b2)):
        box = (x0 - e, c - e, x1 + e, d + e)
        cut = [(box[0] + e, box[1]), (box[2] - e, box[1]), (box[2], box[1] + e), (box[2], box[3] - e),
               (box[2] - e, box[3]), (box[0] + e, box[3]), (box[0], box[3] - e), (box[0], box[1] + e)]
        if outline == "closed":
            s.rounded(*box, r=e)
        elif outline == "loose":
            s.rounded(*box, r=e, close=False)
        elif outline == "cut":
            s.paths.append((cut, True, False, True))
        elif outline == "filled":
            s.paths.append((cut, True, True, False))
        elif outline == "dashed":
            for p, q in ((0, 1), (2, 3), (4, 5), (6, 7)):
                dashes(s, *cut[p], *cut[q])
    if own:
        s.dim(0, c - 30.0, a1 - e, b1 + e, "0.4", frm=c)
    return s


def test_a_paste_opening_inside_its_land_is_not_read_as_the_land():
    # without the land's outline the paste rectangles are a plain two-pad drawing (this is what agreed on the real
    # sheet, where the rounded land was invisible to the check)
    assert sod882(None).check(spec(*PASTE, SOD882))["status"] == "agreed"
    for outline in ("closed", "cut", "filled", "loose", "dashed"):
        for own in (False, True):
            s = sod882(outline, own)
            for read in (PASTE, LAND, RESIST):
                assert held(s.check(spec(*read, SOD882))), (outline, own, read)
    assert held(sod882("closed").check(spec(*PASTE, SOD882)), "another outline inside, around or across")
    assert held(sod882("loose").check(spec(*PASTE, SOD882)), "a line is drawn in the gap")
    assert held(sod882("dashed").check(spec(*PASTE, SOD882)), "a line is drawn in the gap")
    # nothing of the land is drawn in lines this knows, but its length is dimensioned on the pads: a size that is
    # none of the two rectangles' own
    v = sod882(None, own=True).check(spec(*PASTE, SOD882))
    assert held(v, "none of their own", "0.4"), v
    # through a real PDF, as the pipeline reads it
    for outline in ("closed", "loose"):
        data = sod882(outline).pdf()
        for read in (PASTE, LAND, RESIST):
            assert held(LT.check_pdf(data, spec(*read, SOD882), "PESD5V0U1BL")), (outline, read)
    assert LT.check_pdf(sod882(None).pdf(), spec(*PASTE, SOD882), "X")["status"] == "agreed"


def test_pads_that_are_no_plain_rectangles_are_not_read():
    # rounded pads alone, dimensioned on their straight sides: still not read (no new agreement comes of knowing
    # their outline), and the reason says so
    s, (a1, b1, a2, b2), (c, d) = land_sheet(L, W, G)
    r = Sheet()
    r.runs, r._ops = s.runs, [o for o in s._ops if not o.endswith("re S")]
    r.paths = [p for p in s.paths if not (len(p[0]) == 4 and p[1] and not p[2])]
    for x0, x1 in ((a1, b1), (a2, b2)):
        r.rounded(x0, c, x1, d)
    assert held(r.check(TRUE), "not plain rectangles")
    assert held(LT.check_pdf(r.pdf(), TRUE, "X"), "not plain rectangles")
    # one pad square and one rounded (a pin 1 mark): not two plain rectangles either
    m = Sheet()
    m.runs = s.runs
    m.paths = [p for p in s.paths if not (len(p[0]) == 4 and p[1] and not p[2])]
    m.rect(a1, c, b1, d).rounded(a2, c, b2, d)
    assert held(m.check(TRUE))


def test_outlines_lists_what_is_closed_and_no_rectangle():
    s = Sheet().rect(100, 100, 120, 130).rounded(200, 100, 220, 130).rounded(300, 100, 320, 130, close=False)
    s.head(400, 100, 0, 1)                                                     # an arrowhead
    s.paths.append(([(500, 100), (520, 100), (510, 118)], False, True, False))  # a filled triangle, 20 x 18
    s.paths.append(([(600, 100), (603, 100), (603, 103), (600, 103)], True, True, False))   # a dot
    s.paths.append(([(700, 100), (720, 110), (700, 120)], False, False, True))  # an open angle
    rects = LD.rectangles(s.paths)
    assert rects == [(100, 100, 120, 130), (600, 100, 603, 103)]
    assert LD.outlines(s.paths, rects) == [(200, 100, 220, 130), (500, 100, 520, 118)]
    assert LD.outlines([], []) == [] and LD.outlines(s.paths[:1], rects) == []
    # the same outline painted twice (filled, then stroked) is one
    twice = Sheet().rounded(200, 100, 220, 130).rounded(200, 100, 220, 130)
    assert len(LD.outlines(twice.paths)) == 1


# ================================================================== 2: the part's bottom view beside the land drawing
def bottom_view(x=180.0, caption=None):
    """The land title over nothing this reads, and beside it the part's bottom view: its two terminals drawn as
    rectangles and dimensioned (1.0 x 1.8, 3.6 apart), under no title of its own or over `caption`."""
    s = Sheet()
    land_sheet(1.0, 1.8, 3.6, at=(x, 500.0), title=False, sheet=s)
    if caption:
        s.text(x + 30, 470, caption, 8.0)
    return s.title(329, 582)


def test_a_picture_under_the_land_title_may_be_the_land_drawing():
    for x in (180.0, 220.0, 260.0):
        s = bottom_view(x).picture(290, 470, 390, 570)
        assert held(s.check(TERMINALS), "a picture stands under the land title"), x
        assert held(LT.check_pdf(s.pdf(), TERMINALS, "X"), "a picture stands under the land title"), x
    # the picture's place comes out of the PDF itself
    boxes = {}
    LD.page_paths(bottom_view().picture(290, 470, 390, 570).pdf(), [1], pictures=boxes)
    assert [tuple(round(v) for v in b) for b in boxes[1]] == [(290, 470, 390, 570)], boxes
    # ... and no other drawing's agreement counts while a land title's drawing may be a picture
    s, _, _ = land_sheet(L, W, G)
    assert s.check(TRUE)["status"] == "agreed"
    s.title(120, 300, "Recommended Land Pattern").picture(70, 180, 170, 290)
    assert held(s.check(TRUE), "a picture stands under the land title")


def test_a_picture_that_is_not_the_land_titles_takes_nothing_away():
    # a photo under another title (TDK prints one under 'Image & Dimension'), a logo, a picture far from the title
    for add in (lambda s: s.text(120, 700, "Image & Dimension", 8.0).picture(150, 600, 280, 690),
                lambda s: s.picture(300, 590, 315, 605),
                lambda s: s.picture(40, 300, 140, 400)):
        s, _, _ = land_sheet(L, W, G)
        add(s)
        assert s.check(TRUE)["status"] == "agreed"
        assert LT.check_pdf(s.pdf(), TRUE, "X")["status"] == "agreed"


def test_pads_under_a_views_caption_are_not_the_land_titles():
    for caption in ("Bottom View", "BOTTOM VIEW", "Terminal layout", "Electrode", "Top view", "Side View"):
        v = bottom_view(caption=caption).check(TERMINALS)
        assert held(v, "under another caption"), (caption, v)
    # (the same pair under a title that names another drawing was never a candidate)
    assert held(bottom_view(caption="Product Dimensions").check(TERMINALS), "no two equal rectangular pads")
    # with the land drawn in lines beside it, the captioned view is still a second dimensioned pair: no verdict on
    # either read (as before this caption was known: nothing is won by it)
    s = bottom_view(caption="Bottom View")
    land_sheet(L, W, G, at=(300.0, 500.0), title=False, sheet=s)
    for read in (TRUE, TERMINALS):
        assert held(s.check(read), "more than one pair"), read


def test_rounded_land_pads_beside_the_bottom_views_rectangles():
    # the land drawing in lines, its pads rounded and dimensioned; beside it, under no title, the terminals
    s = bottom_view()
    t, (a1, b1, a2, b2), (c, d) = land_sheet(L, W, G, at=(300.0, 500.0), title=False)
    t.paths = [p for p in t.paths if not (len(p[0]) == 4 and p[1] and not p[2])]
    t._ops = [o for o in t._ops if not o.endswith("re S")]
    for x0, x1 in ((a1, b1), (a2, b2)):
        t.rounded(x0, c, x1, d)
    s.runs += t.runs
    s.paths += t.paths
    s._ops += t._ops
    for read in (TERMINALS, TRUE):
        assert held(s.check(read), "more than one pair"), read
        assert held(LT.check_pdf(s.pdf(), read, "X")), read


# ================================================================== 3: more pads than the two, of another size
def extra(add):
    s, (a1, b1, a2, b2), (c, d) = land_sheet(L, W, G)
    add(s, a1, b1, a2, b2, c, d)
    return s


def test_extra_pads_of_another_size_are_no_two_pad_land():
    mid = lambda a1, b2: (a1 + b2) / 2
    cases = {
        "two small pads over and under the gap":
            lambda s, a1, b1, a2, b2, c, d: s.rect(mid(a1, b2) - 4, d + 6, mid(a1, b2) + 4, d + 12)
                                             .rect(mid(a1, b2) - 4, c - 12, mid(a1, b2) + 4, c - 6),
        "a second, narrower row": lambda s, a1, b1, a2, b2, c, d: s.rect(a1, d + 30, b1, d + 40).rect(a2, d + 30, b2, d + 40),
        "a second row, 50 pt off": lambda s, a1, b1, a2, b2, c, d: s.rect(a1, d + 50, b1, d + 60).rect(a2, d + 50, b2, d + 60),
        "a centre pad in the gap": lambda s, a1, b1, a2, b2, c, d: s.rect(b1 + 8, c - 6, a2 - 8, d + 6),
        "a third pad off the line": lambda s, a1, b1, a2, b2, c, d: s.rect(b1 + 8, d + 10, a2 - 8, d + 30),
        "a smaller pad in line, left of the first": lambda s, a1, b1, a2, b2, c, d: s.rect(a1 - 20, c + 4, a1 - 8, d - 4),
        "a pad in line of another length": lambda s, a1, b1, a2, b2, c, d: s.rect(b2 + 40, c, b2 + 48, d),
        "a round pad in the gap": lambda s, a1, b1, a2, b2, c, d: s.rounded(b1 + 8, c + 2, a2 - 8, d - 2, r=8.0),
        "a filled shape under the gap":
            lambda s, a1, b1, a2, b2, c, d: s.paths.append(([(mid(a1, b2) - 6, c - 20), (mid(a1, b2) + 6, c - 20),
                                                             (mid(a1, b2) + 8, c - 12), (mid(a1, b2) - 8, c - 12)],
                                                            True, True, False)),
    }
    for name, add in cases.items():
        v = extra(add).check(TRUE)
        assert held(v, "another rectangle or outline"), (name, v)
    # a centre pad drawn in four loose strokes that do not meet, or in dashes: its sides stand in the gap
    for draw in (lambda s, x, c, d: s.line(x, c + 1, x, d - 1), lambda s, x, c, d: dashes(s, x, c, x, d)):
        s, (a1, b1, a2, b2), (c, d) = land_sheet(L, W, G)
        draw(s, b1 + 8, c, d)
        draw(s, a2 - 8, c, d)
        s.line(b1 + 9, c, a2 - 9, c).line(b1 + 9, d, a2 - 9, d)
        assert held(s.check(TRUE), "a line is drawn in the gap")
    # through a real PDF
    s = extra(cases["a centre pad in the gap"])
    assert held(LT.check_pdf(s.pdf(), TRUE, "X"), "another rectangle or outline")


def test_what_an_ordinary_land_drawing_shows_beside_its_pads_is_still_read():
    # the body's outline around both pads or over both; a table's cell or a frame well away from the pads
    for add in (lambda s, a1, b1, a2, b2, c, d: s.rect(a1 - 5, c - 5, b2 + 5, d + 5),
                lambda s, a1, b1, a2, b2, c, d: s.rect((a1 + b1) / 2, c - 5, (a2 + b2) / 2, d + 5),
                lambda s, a1, b1, a2, b2, c, d: s.rounded(a1 - 5, c - 5, b2 + 5, d + 5, r=6.0),
                lambda s, a1, b1, a2, b2, c, d: s.rect(250, 400, 420, 440),
                lambda s, a1, b1, a2, b2, c, d: s.rect(a1 - 55, c - 30, a1 - 15, c - 15),     # off a corner, 21 pt
                lambda s, a1, b1, a2, b2, c, d: s.rect(40, 40, 570, 750)):
        assert extra(add).check(TRUE)["status"] == "agreed"
    # (the box that stands off a corner, moved level with the pads: beside them)
    assert held(extra(lambda s, a1, b1, a2, b2, c, d: s.rect(a1 - 55, c + 2, a1 - 15, c + 12)).check(TRUE), "another rectangle")
    # the land's centre lines: one through both pads, one at the middle of the gap (dash-dot)
    s, (a1, b1, a2, b2), (c, d) = land_sheet(L, W, G)
    dashes(s, a1 - 8, (c + d) / 2, b2 + 8, (c + d) / 2, on=6.0, off=3.0)
    dashes(s, (b1 + a2) / 2, c - 8, (b1 + a2) / 2, d + 8, on=6.0, off=3.0)
    assert s.check(TRUE)["status"] == "agreed"
    # the pad width's dimension line standing IN the gap (Littelfuse 0451)
    s, (a1, b1, a2, b2), (c, d) = land_sheet(L, W, G, show=("pad length", "gap"))
    s.dim(1, (b1 + a2) / 2 + 6, c, d, "2.2")
    assert s.check(TRUE)["status"] == "agreed"
    assert s.check(spec(L, 2.0, G + L, BODY))["status"] == "unchecked"
    # Wurth WE-LHMI 74437346100: a hatched solder-resist band from pad to pad whose sides lie ON the pads' inner
    # edges and run on past them, the body's dashed outline through the pads, centre lines
    s = wurth_lhmi()
    for x in (404.07, 432.35):
        s.line(x, 421.0, x, 481.0)
    for y in range(424, 476, 8):
        s.line(404.07, y, 432.35, y + 6)
    dashes(s, 360.0, 451.17, 476.0, 451.17, on=8.0, off=3.0)
    dashes(s, 418.21, 415.0, 418.21, 487.0, on=8.0, off=3.0)
    for x in (376.0, 460.0):
        dashes(s, x, 415.0, x, 487.0)
    for y in (411.0, 491.0):
        dashes(s, 380.0, y, 456.0, y)
    assert s.check(spec(2.95, 3.5, 5.45, (7.3, 6.6)))["status"] == "agreed"
    assert s.check(spec(2.725, 2.5, 5.675, (7.3, 6.6)))["status"] == "unchecked"


def test_a_titles_bullet_is_no_pad():
    # TDK prints a filled square before 'RECOMMENDED LAND PATTERN', 14 pt over the left pad
    def sheet(square, start=310.0):
        s, _, _ = land_sheet(L, W, G, title=False)
        s.text(start + 64.8, 536.0, "RECOMMENDED LAND PATTERN", 10.8)            # (the run starts at x = start)
        s.paths.append(([(square, 536.3), (square + 7.3, 536.3), (square + 7.3, 543.6), (square, 543.6)], True, True, False))
        return s
    assert sheet(300.1).check(TRUE)["status"] == "agreed"
    # the same square with the title's start well away from it, or a larger one, is a rectangle beside the pads
    # like any other
    assert held(sheet(300.1, start=335.0).check(TRUE), "another rectangle or outline")
    s = sheet(300.1)
    s.rect(288.0, 536.0, 308.0, 556.0)
    assert held(s.check(TRUE), "another rectangle or outline")


def test_in_the_gap_knows_an_edge_a_centre_line_and_a_dimension():
    pair = (0, (300.0, 314.0, 344.0, 358.0), (500.0, 522.0), ((300.0, 500.0, 314.0, 522.0), (344.0, 500.0, 358.0, 522.0)))
    up = lambda x, lo=500.0, hi=522.0: (1, x, lo, hi)
    assert LD.in_the_gap(pair, [up(322.0)], []) and LD.in_the_gap(pair, [up(340.0, 480.0, 540.0)], [])
    assert LD.in_the_gap(pair, [up(322.0, 500.0, 505.0), up(322.2, 508.0, 513.0)], [])          # dashes: 10 of 22
    for lines in ([up(314.5)], [up(343.5)], [up(329.0, 480.0, 540.0)], [up(322.0, 500.0, 508.0)], [up(322.0, 530.0, 560.0)],
                  [(0, 511.0, 290.0, 370.0)], [up(300.0), up(380.0)], [up(331.0)], []):
        assert LD.in_the_gap(pair, lines, []) is None, lines
    assert LD.in_the_gap(pair, [up(327.5), up(330.5)], [])       # two lines at the middle are no centre line
    assert LD.in_the_gap(pair, [up(322.0)], [(1, 322.0, 500.0, 522.0, (500.0, 522.0))]) is None  # a dimension's line
    turned = (1, pair[1], pair[2], tuple((r[1], r[0], r[3], r[2]) for r in pair[3]))
    assert LD.in_the_gap(turned, [(0, 322.0, 500.0, 522.0)], []) and LD.in_the_gap(turned, [up(322.0)], []) is None


# ================================================================== 4: a land for reflow and one for flow soldering
def test_a_reflow_and_a_flow_drawing_under_one_land_title_give_no_verdict():
    for caps in (("Reflow soldering", "Flow soldering"), ("Reflow", "Wave"), ("For reflow", "For flow soldering"),
                 (None, "Wave soldering"), ("Reflow soldering", None)):
        s = Sheet()
        land_sheet(1.4, 2.2, 3.0, at=(120.0, 500.0), title=False, sheet=s)       # the reflow land
        land_sheet(1.8, 2.2, 3.4, at=(330.0, 500.0), title=False, sheet=s)       # the flow land
        s.title(250, 600)
        for x, cap in zip((150, 365), caps):
            if cap:
                s.text(x, 470, cap, 7.0)
        for read in (spec(1.8, 2.2, 5.2, BODY), spec(1.4, 2.2, 4.4, BODY)):
            assert held(s.check(read)), (caps, read)
            assert held(LT.check_pdf(s.pdf(), read, "X")), (caps, read)
    # the flow drawing alone, by its caption or by its own title (NXP: 'Wave soldering footprint')
    s, _, _ = land_sheet(1.8, 2.2, 3.4)
    assert s.check(spec(1.8, 2.2, 5.2, BODY))["status"] == "agreed"
    s.text(365, 470, "Flow soldering", 7.0)
    assert held(s.check(spec(1.8, 2.2, 5.2, BODY)), "flow or wave soldering")
    s, _, _ = land_sheet(1.8, 2.2, 3.4, title=False)
    s.title(329, 582, "Wave soldering footprint")
    assert held(s.check(spec(1.8, 2.2, 5.2, BODY)), "flow or wave soldering")
    # a drawing captioned 'Reflow soldering' alone wins nothing by this (it had no verdict before, and has none)
    s, (a1, b1, a2, b2), (c, d) = land_sheet(L, W, G, title=False)
    s.title(329, 640).text(329, 470, "Reflow soldering", 7.0)
    assert held(s.check(TRUE), "under another caption")


# ================================================================== 5: inches that are not called 'inch'
MARKED = {"pad length": '.055"', "gap": '.118"', "pad width": '.087"'}         # 1.4, 3.0 and 2.2 mm, in inches
BARE = {"pad length": ".055", "gap": ".118", "pad width": ".087"}
ZERO = {"pad length": "0.055", "gap": "0.118", "pad width": "0.087"}
AS_MM = spec(0.055, 0.087, 0.173, (0.205, 0.197))     # a read that took every inch number for mm, the body too


def test_an_inch_drawing_never_agrees_as_mm_however_it_says_inches():
    legends = (None, "Dimensions: in.", "UNITS: IN", 'All dimensions in " (in)', "Tolerance: .xx = ±.01, .xxx = ±.005",
               "DIMENSIONS ARE IN INCHES", "Dimensions in mils", "Dimensions in inch", "Unit: in", "Dimensions (in)")
    for labels in (MARKED, BARE, ZERO):
        for legend in legends:
            for unit in (None, UNIT) if labels is MARKED else (None,):
                s, _, _ = land_sheet(1.4, 2.2, 3.0, labels=labels, unit=unit)
                if legend:
                    s.text(330, 410, legend, 6.0)
                v = s.check(AS_MM)
                assert held(v), (labels, legend, unit, v)
                assert held(LT.check_pdf(s.pdf(), AS_MM, "X")), (labels, legend, unit)
    # a size with an inch mark is no size in mm at all, whatever the page says
    run = (100.0, 100.0, '.055" 0.118 in. 2.2 (0.087") 1.4', 7.0, False)
    assert [n[1] for n in LT.numbers(run)] == ["2.2", "1.4"]
    assert [n[1] for n in LT.numbers(run, marked=True)] == [".055", "0.118", "2.2", "0.087", "1.4"]
    for text, want in (("Dimensions: in.", True), ("UNITS: IN", True), ("Dimensions in mils", True), ('.055"', True),
                       ("Dimensions (in)", True), ("Dimensions are in inches", True), ("Dimensions in mm", False),
                       ("Dimensions are in millimeters", False), ('7" reel', False), ("MIL-STD-202", False),
                       ("Unit: mm", False), ("built in protection", False), ("", False)):
        assert LT.names_inches(text) is want, text


def test_a_page_must_say_mm_before_its_numbers_are_mm():
    # no unit on the land drawing's page: an inch drawing with no legend reads just like this one
    s, _, _ = land_sheet(L, W, G, unit=None)
    assert held(s.check(TRUE), "does not state that its dimensions are in mm", "is in mm")
    assert held(LT.check_pdf(s.pdf(), TRUE, "X"), "does not state that its dimensions are in mm")
    # the page's own legend or the land title's own unit says mm; a legend on another page does not
    for legend in ("Unit: mm", "Dimensions in mm", "DIMENSIONS: MM", "All dimensions are in millimeters", "(Unit: mm)"):
        s, _, _ = land_sheet(L, W, G, unit=legend)
        assert s.check(TRUE)["status"] == "agreed", legend
    s, _, _ = land_sheet(L, W, G, title=False, unit=None)
    s.title(329, 582, "Recommended Land Pattern (mm)")
    assert s.check(TRUE)["status"] == "agreed"
    s, _, _ = land_sheet(L, W, G, unit=None)
    first = [(60.0, 700.0, "Dimensions in mm", 8.0, False)]
    assert held(LT.check({1: first, 2: list(s.runs)}, TRUE, "X", {2: list(s.paths)}), "does not state")
    # an mm drawing whose inch twins carry the inch mark (Littelfuse: 3.15 over (.124")): every size has its twin
    s, _, _ = land_sheet(L, W, G, unit=None)
    s.text(330, 410, "Dimensions: mm (in.)", 6.0)
    for r in list(s.runs):
        if r[2] in ("1.4", "3.0", "2.2"):
            cx, cy = (r[0], r[1] + 0.25 * r[3] * len(r[2])) if r[4] else (r[0] + 0.25 * r[3] * len(r[2]), r[1])
            s.text(cx + (5.0 if r[4] else 0.0), cy - (0.0 if r[4] else 5.0), f'({float(r[2]) / 25.4:.3f}")', turned=r[4])
    assert s.check(TRUE)["status"] == "agreed"
    assert LT.check_pdf(s.pdf(), TRUE, "X")["status"] == "agreed"
    assert held(s.check(spec(0.055, 0.087, 0.173, (0.205, 0.197))))              # ... and its inches are no land in mm


# ================================================================== 6: a drawing that was not read, beside two captioned ones
def test_a_land_drawing_not_read_stops_the_caption_path_too():
    left, body = (3.124, 3.251, 8.941), (10.795, 10.16)
    s = ihlp4040()
    values = ("FIXED IND 10UH",)
    assert LT.check(s.pages(), spec(*left, body), "IHLP4040DZER100M01", s.shapes(), values)["status"] == "agreed"
    second = [(300, 700, "Recommended Land Pattern", 8.0, False), (300, 640, "2.5", 7.0, False), (330, 640, "1.2", 7.0, False)]
    pages = {1: s.pages()[1], 2: second}
    # the second page's lines were not read: its land title may be over another land
    v = LT.check(pages, spec(*left, body), "IHLP4040DZER100M01", {1: s.shapes()[1]}, values)
    assert held(v, "not drawn in lines this can read"), v
    # read, and nothing drawn there in lines: page 1's captioned drawing stands, as before
    v = LT.check(pages, spec(*left, body), "IHLP4040DZER100M01", {1: s.shapes()[1], 2: []}, values)
    assert v["status"] == "agreed", v
    # a picture under that title: the land drawing may be the picture
    v = LT.check(pages, spec(*left, body), "IHLP4040DZER100M01", {1: s.shapes()[1], 2: []}, values,
                 {2: [(250.0, 560.0, 350.0, 690.0)]})
    assert held(v, "a picture stands under the land title"), v


# ================================================================== 7: a legend's entry is no title
def test_a_legends_solder_lands_is_no_land_title():
    run = lambda x, y, t: (x, y, t, 5.5, False)
    legend = [run(417.7, 671.3, "solder lands"), run(417.7, 660.0, "solder paste"), run(417.7, 649.0, "solder resist"),
              run(417.7, 638.0, "occupied area")]
    caption = run(89.7, 524.3, "Reflow soldering footprint for DFN1006-2 (SOD882)")
    assert [t[2] for t in LT.titles(legend + [caption])] == [True]
    assert len(LT.titles([legend[0], caption])) == 2                             # with no legend around it, a title
    assert len(LT.titles([run(100, 100, "Solder Land Pattern"), legend[1], caption])) == 2


# ================================================================== the PDF's paths
def test_a_sub_path_the_page_clips_away_is_not_read_and_its_neighbour_is():
    # one path object, two rectangles, a clip that shows the first only (Bourns SRR0604 keeps hidden shapes so)
    s = Sheet()
    s._ops.append("q 100 100 60 60 re W n 110 110 m 140 110 l 140 140 l 110 140 l h "
                  "300 300 m 340 300 l 340 340 l 300 340 l h S Q")
    s._ops.append("q 0 0 5 5 re W n 400 400 m 440 400 l 440 440 l 400 440 l h S Q")
    paths = LD.page_paths(s.pdf(), [1])[1]
    assert LD.rectangles(paths) == [(110.0, 110.0, 140.0, 140.0)], paths


# ================================================================== 8: a legend's entry stands in line with its mates
PASTE_READ, COPPER_READ = spec(1.4, 2.2, 4.4, BODY), spec(1.6, 2.4, 4.2, BODY)


def footprint(cap_a="Solder pads", cap_b="Solder paste", copper_x=60.0, title=(329, 582), copper=True):
    """One 'Recommended footprint' title over the solder PASTE, drawn as two rectangles 1.4 x 2.2, 3.0 apart and
    captioned cap_b; beside it (its left edge at copper_x) the copper land 1.6 x 2.4, 2.6 apart, captioned cap_a."""
    s = Sheet()
    if copper:
        land_sheet(1.6, 2.4, 2.6, at=(copper_x, 500.0), title=False, sheet=s)
    land_sheet(1.4, 2.2, 3.0, at=(300.0, 500.0), title=False, sheet=s)
    if cap_a:
        s.text(copper_x + 29, 470, cap_a, 7.0)
    if cap_b:
        s.text(329, 470, cap_b, 7.0)
    return s.title(*title, "Recommended footprint")


def test_solder_pads_is_a_legends_entry_only_in_line_with_its_mates():
    run = lambda x, y, t: (x, y, t, 5.5, False)
    caption = run(89.7, 524.3, "Reflow soldering footprint for DFN1006-2 (SOD882)")
    lands = lambda *runs: sum(1 for t in LT.titles(list(runs) + [caption]) if t[2])
    # a legend prints its entries in one column (NXP, Nexperia: the farthest mate 73 pt down it) or on one line
    assert lands(run(417.7, 671.3, "solder lands"), run(417.7, 598.0, "occupied area")) == 1
    assert lands(run(300.0, 671.3, "solder lands"), run(404.1, 670.0, "solder paste")) == 1
    assert LT.legend([run(300.0, 671.3, "solder lands"), run(404.1, 670.0, "solder paste")]) == [run(300.0, 671.3, "solder lands")]
    # a caption that only shares the page with a 'Solder paste' caption is a land title like any other: on one line
    # but far off, in one column but far down, or in line with nothing
    for mate in (run(289.0, 671.3, "Solder paste"), run(417.7, 540.0, "solder resist"), run(430.0, 660.0, "Solder mask")):
        assert lands(run(417.7, 671.3, "Solder pads"), mate) == 2, mate
        assert LT.legend([run(417.7, 671.3, "Solder pads"), mate]) == []
    assert LT.legend([run(417.7, 671.3, "solder paste"), run(417.7, 660.0, "solder resist")]) == []    # no 'solder lands'


def test_a_paste_drawing_beside_a_captioned_copper_land_is_not_the_land():
    # the paste drawing alone under the land title is a plain two-pad drawing (so the cases below are live)
    assert footprint(None, None, copper=False).check(PASTE_READ)["status"] == "agreed"
    # the review's page: the copper land captioned 'Solder pads' 240 pt left of the paste drawing's 'Solder paste'.
    # 'Solder pads' is that drawing's land title again, and a page that captions both gives no verdict
    for cap_a, cap_b in (("Solder pads", "Solder paste"), ("Solder land", "Solder mask"), ("Soldering lands", "Solder resist"),
                         ("solder lands", "occupied area")):
        s = footprint(cap_a, cap_b)
        assert sum(1 for t in LT.titles(s.runs) if t[2]) == 2, (cap_a, cap_b)
        for read in (PASTE_READ, COPPER_READ):
            assert held(s.check(read), "solder lands beside solder paste"), (cap_a, cap_b, read, s.check(read))
            assert held(LT.check_pdf(s.pdf(), read, "X"), "solder lands beside solder paste"), (cap_a, cap_b, read)
    # the copper land captioned so and the paste drawing not captioned at all: two land drawings, two sets of numbers
    s = footprint("Solder pads", None)
    for read in (PASTE_READ, COPPER_READ):
        assert held(s.check(read), "2 land drawings"), (read, s.check(read))
        assert held(LT.check_pdf(s.pdf(), read, "X"), "2 land drawings"), read
    # the two captions anywhere on one page, in line or not, however far apart
    s = footprint(None, None)
    s.text(100, 700, "Solder pads", 7.0).text(480, 120, "Solder paste", 7.0)
    assert held(s.check(PASTE_READ), "solder lands beside solder paste")


def test_a_page_with_a_legend_of_solder_lands_and_paste_gives_no_verdict():
    # the two captions as a legend prints its entries: on one line no farther apart than a legend's are (the land
    # title off to the right, the copper land out of its reach)
    for dx in (100.0, 105.0, 108.0):
        s = footprint(copper_x=300.0 - dx, title=(420, 582))
        for read in (PASTE_READ, COPPER_READ):
            assert held(s.check(read), "solder lands beside solder paste"), (dx, read, s.check(read))
            assert held(LT.check_pdf(s.pdf(), read, "X"), "solder lands beside solder paste"), (dx, read)
    # ... in one column beside the paste drawing, the copper land far off or not drawn in lines at all
    for copper in (True, False):
        s = footprint(None, None, copper=copper)
        s.text(420, 520, "Solder pads", 7.0).text(421.75, 508, "Solder paste", 7.0)
        assert held(s.check(PASTE_READ), "solder lands beside solder paste"), s.check(PASTE_READ)
        assert held(LT.check_pdf(s.pdf(), PASTE_READ, "X"), "solder lands beside solder paste")
    # ... or with the copper land a picture out of the title's reach
    s = footprint(copper_x=190.0, title=(420, 582), copper=False).picture(170, 495, 250, 560)
    assert held(s.check(PASTE_READ), "solder lands beside solder paste")
    assert held(LT.check_pdf(s.pdf(), PASTE_READ, "X"), "solder lands beside solder paste")
    # a legend on another page of the PDF: that page draws a footprint this did not read
    s, _, _ = land_sheet(L, W, G)
    assert s.check(TRUE)["status"] == "agreed"
    other = [(417.7, 671.3, "solder lands", 5.5, False), (417.7, 660.0, "solder paste", 5.5, False)]
    v = LT.check({1: list(s.runs), 2: other}, TRUE, "X", {1: list(s.paths)})
    assert held(v, "solder lands beside solder paste", "page 2"), v


# ================================================================== 9: the land in lines this does not read
def loose(s, x0, y0, x1, y1, on=3.0, off=2.0):
    """A pad's outline in dashes, every dash a stroke of its own."""
    for e in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
        dashes(s, *e, on=on, off=off)
    return s


def hatch(s, x0, y0, x1, y1, step=3.0):
    """A pad as hatching only, no outline: 45 degree lines cut at the pad's box."""
    w, h = x1 - x0, y1 - y0
    t = step
    while t < w + h:
        ax, ay = (x0 + t, y0) if t <= w else (x1, y0 + t - w)
        bx, by = (x0, y0 + t) if t <= h else (x0 + t - h, y1)
        s.line(ax, ay, bx, by)
        t += step
    return s


def thick(s, x0, y0, x1, y1, cap=0):
    """A pad drawn as ONE stroke along its longer side, as wide as the pad (a CAD plot's line aperture). Only the PDF
    carries the stroke's width: as plain lists (Sheet.check) it is a thin line."""
    if (x1 - x0) >= (y1 - y0):
        ym = (y0 + y1) / 2
        s.paths.append(([(x0, ym), (x1, ym)], False, False, True))
        s._ops.append(f"q {y1 - y0:.2f} w {cap} J {x0:.2f} {ym:.2f} m {x1:.2f} {ym:.2f} l S Q")
    else:
        xm = (x0 + x1) / 2
        s.paths.append(([(xm, y0), (xm, y1)], False, False, True))
        s._ops.append(f"q {x1 - x0:.2f} w {cap} J {xm:.2f} {y0:.2f} m {xm:.2f} {y1:.2f} l S Q")
    return s


def unread_land(draw, x=180.0, caption=None):
    """bottom_view() with the land (1.4 x 2.2, 3.0 apart) drawn under its title after all and dimensioned, its two
    pads drawn by draw(sheet, x0, y0, x1, y1) instead of as rectangles."""
    s = bottom_view(x, caption)
    t, (a1, b1, a2, b2), (c, d) = land_sheet(L, W, G, at=(300.0, 500.0), title=False)
    t.paths = [p for p in t.paths if not (len(p[0]) == 4 and p[1] and not p[2])]
    t._ops = [o for o in t._ops if not o.endswith("re S")]
    for x0, x1 in ((a1, b1), (a2, b2)):
        draw(t, x0, c, x1, d)
    s.runs += [r for r in t.runs if r not in s.runs]
    s.paths += t.paths
    s._ops += t._ops
    return s


def test_a_land_in_dashes_or_hatching_beside_the_bottom_views_rectangles():
    # nothing of the land's pads is drawn in lines this joins, but its three sizes are dimensioned right under the
    # land title, nearer to it than the terminals that were read
    for name, draw in (("dashes", loose), ("dashes that nearly meet", lambda t, *box: loose(t, *box, on=4.0, off=1.0)),
                       ("hatching", hatch)):
        for x in (180.0, 220.0):
            s = unread_land(draw, x)
            for read in (TERMINALS, TRUE):
                assert held(s.check(read), "nearer to the land title"), (name, x, read, s.check(read))
        for x in (150.0, 180.0):
            v = LT.check_pdf(unread_land(draw, x).pdf(), TERMINALS, "X")
            assert held(v, "nearer to the land title"), (name, x, v)
    # ... and no other land drawing's agreement counts beside it: the drawing under that title was not read
    s = unread_land(loose)
    d = LT._drawing(s.runs, s.paths, (329.0, 582.0))
    assert d.get("unread") and "nearer to the land title" in d["why"], d


def test_one_size_of_another_drawing_near_the_land_title_takes_nothing_away():
    # Schurter's OMF 125 (3404.0010.11): 'Soldering pads' stands between the land and the fuse's own drawing, and
    # one of that drawing's sizes is nearer to it than the pads are
    s, _, _ = land_sheet(L, W, G, title=False)
    s.title(329, 640)
    s.dim(0, 610.0, 240.0, 290.0, "7.4")
    assert s.check(TRUE)["status"] == "agreed", s.check(TRUE)
    assert LT.check_pdf(s.pdf(), TRUE, "X")["status"] == "agreed"
    s.dim(0, 625.0, 240.0, 290.0, "5.8")                 # a second one: a drawing of its own under the title
    assert held(s.check(TRUE), "nearer to the land title", "7.4", "5.8"), s.check(TRUE)
    # two sizes of another drawing that stand farther from the title than the pads do
    s, _, _ = land_sheet(L, W, G)
    s.dim(0, 560.0, 200.0, 250.0, "7.4").dim(0, 545.0, 200.0, 250.0, "5.8")
    assert s.check(TRUE)["status"] == "agreed", s.check(TRUE)
    # numbers near the title that are on no dimension's line (a table, a note) are no drawing
    s, _, _ = land_sheet(L, W, G, title=False)
    s.title(329, 640).text(300, 610, "7.4").text(300, 600, "5.8").text(330, 610, "2.6")
    assert s.check(TRUE)["status"] == "agreed", s.check(TRUE)


def test_a_thick_stroke_is_a_shape_as_wide_as_it_is_drawn():
    s = Sheet()
    thick(s, 100, 100, 114, 122)                         # upright: 14 wide, 22 long
    thick(s, 200, 100, 240, 110)                         # level: 40 long, 10 wide
    s.line(300, 100, 340, 100)                           # an ordinary line (0.5 pt)
    s._ops.append("q 4 w 400 100 m 440 100 l S Q")       # 4 pt wide: narrower than any pad that is read
    s._ops.append("q 1 1 1 RG 12 w 500 100 m 540 100 l S Q")      # white: paints nothing
    paths = LD.page_paths(s.pdf(), [1])[1]
    assert [tuple(round(v) for v in b) for b in LD.outlines(paths)] == [(100, 100, 114, 122), (200, 100, 240, 110)]
    assert LD.rectangles(paths) == []
    assert len(LD.axis_lines(paths)) == 4                # the strokes' own centre lines only: the shape adds none
    # the stroke's ends: cut off square, or half its width longer with a round or a projecting cap
    for cap, box in ((0, (100, 100, 140, 110)), (1, (95, 100, 145, 110)), (2, (95, 100, 145, 110))):
        t = thick(Sheet(), 100, 100, 140, 110, cap=cap)
        assert [tuple(round(v) for v in b) for b in LD.outlines(LD.page_paths(t.pdf(), [1])[1])] == [box], cap
    # the width is the page's: a stroke drawn at twice the size is twice as wide
    t = Sheet()
    t._ops.append("q 2 0 0 2 0 0 cm 5 w 0 J 50 50 m 70 50 l S Q")
    assert [tuple(round(v) for v in b) for b in LD.outlines(LD.page_paths(t.pdf(), [1])[1])] == [(100, 95, 140, 105)]
    # every side of a thick outline is a band of its own
    t = Sheet()
    t._ops.append("q 6 w 0 J 100 100 m 160 100 l 160 150 l S Q")
    assert [tuple(round(v) for v in b) for b in LD.outlines(LD.page_paths(t.pdf(), [1])[1])] == [(100, 97, 160, 103), (157, 100, 163, 150)]


def test_the_bar_a_title_is_printed_on_is_no_pad():
    # Bourns (SRR0604, SRP4020: 'Recommended Layout') draws the bar behind each heading as one stroke 12 pt wide,
    # right over the pads
    def sheet(bar=(250.0, 410.0, 541.0), wide=12.0, title=(329, 540), heading=None):
        s, _, _ = land_sheet(L, W, G, title=False)
        s.title(*title)
        if heading:
            s.text(329, 540, heading, 8.0)
        s._ops.append(f"q 0.6 g 0.6 G {wide:g} w 0 J {bar[0]:.2f} {bar[2]:.2f} m {bar[1]:.2f} {bar[2]:.2f} l S Q")
        return s
    assert LT.check_pdf(sheet().pdf(), TRUE, "X")["status"] == "agreed"
    # the same stroke with no title on it (higher up; starting after the title does; under a heading that titles
    # no drawing), or far higher than a line of text: a shape beside the pads like any other
    for name, s in (("higher up", sheet(bar=(250.0, 410.0, 552.0))), ("to the right", sheet(bar=(290.0, 450.0, 541.0))),
                    ("another heading's", sheet(title=(329, 600), heading="Materials")),
                    ("24 pt wide", sheet(bar=(250.0, 410.0, 547.0), wide=24.0))):
        v = LT.check_pdf(s.pdf(), TRUE, "X")
        assert held(v, "another rectangle or outline"), (name, v)
    # a filled rectangle behind the title was a shape beside the pads before wide strokes were read, and still is
    s, _, _ = land_sheet(L, W, G, title=False)
    s.title(329, 540).paths.append(([(250.0, 535.0), (410.0, 535.0), (410.0, 547.0), (250.0, 547.0)], True, True, False))
    assert held(s.check(TRUE), "another rectangle or outline")


def test_a_land_in_thick_strokes_beside_the_bottom_view_is_seen():
    # the land's pads drawn as thick strokes are a second dimensioned pair, under whatever caption the view has
    for x in (150.0, 180.0):
        for caption in (None, "Pad configuration", "Mechanical", "Underside", "As seen from below", "Mounting surface",
                        "Dimensional drawing", "Pin out"):
            data = unread_land(thick, x, caption).pdf()
            for read in (TERMINALS, TRUE):
                v = LT.check_pdf(data, read, "X")
                assert held(v), (x, caption, read, v)
    assert held(LT.check_pdf(unread_land(thick).pdf(), TERMINALS, "X"), "more than one pair")
    # the land alone, in thick strokes: seen, and no plain rectangles
    alone = Sheet()
    u, (a1, b1, a2, b2), (c, d) = land_sheet(L, W, G)
    alone.runs = u.runs
    alone._ops = [o for o in u._ops if not o.endswith("re S")]
    for x0, x1 in ((a1, b1), (a2, b2)):
        thick(alone, x0, c, x1, d)
    assert held(LT.check_pdf(alone.pdf(), TRUE, "X"), "not plain rectangles")


# ================================================================== 10: one land title over the drawings of two sizes
SIZE_A, SIZE_B = spec(1.4, 2.2, 4.4, BODY), spec(1.8, 2.6, 5.2, BODY)


def two_sizes(dx, down=0.0):
    """One land title over size A's land (1.4 x 2.2, 3.0 apart) and, dx pt right of its end and `down` pt lower,
    size B's (1.8 x 2.6, 3.4 apart): each dimensioned, each over a caption that is no title."""
    s = Sheet()
    land_sheet(1.4, 2.2, 3.0, at=(120.0, 500.0), title=False, sheet=s)
    land_sheet(1.8, 2.6, 3.4, at=(180.0 + dx, 500.0 - down), title=False, sheet=s)
    s.title(150, 590)
    return s.text(150, 470, "Type A", 7.0).text(210 + dx, 470 - down, "Type B", 7.0)


def test_one_land_title_over_two_sizes_gives_no_verdict():
    # size A alone agrees (so the cases below are live)
    s, _, _ = land_sheet(1.4, 2.2, 3.0, at=(120.0, 500.0), title=False)
    assert s.title(150, 590).check(SIZE_A)["status"] == "agreed"
    # size B's drawing however far to the right, or in a second row: a read of A may be a part of size B
    for dx, down in ((100.0, 0.0), (150.0, 0.0), (175.0, 0.0), (200.0, 0.0), (320.0, 0.0), (-60.0, 300.0), (200.0, 300.0)):
        s = two_sizes(dx, down)
        for read in (SIZE_A, SIZE_B):
            assert held(s.check(read), "second pair of dimensioned pads"), (dx, down, read, s.check(read))
            assert held(LT.check_pdf(s.pdf(), read, "X"), "second pair of dimensioned pads"), (dx, down, read)
    # ... and no other land title's agreement counts beside it (which size is the part's is not told)
    s = two_sizes(200.0)
    t, _, _ = land_sheet(1.4, 2.2, 3.0)
    v = LT.check({1: list(s.runs), 2: list(t.runs)}, SIZE_A, "X", {1: list(s.paths), 2: list(t.paths)})
    assert held(v, "second pair of dimensioned pads"), v
    # a far pair under a view's caption only: a view's caption is no title (as for a pair within the title's reach)
    s = two_sizes(200.0)
    s.text(415, 560, "Bottom view", 8.0)
    assert held(s.check(SIZE_A), "second pair of dimensioned pads")


def test_a_far_drawing_under_its_own_title_or_without_dimensions_is_no_second_land():
    # the part's own drawing with its two terminals, dimensioned, under its own title (as within the title's reach)
    s = two_sizes(200.0)
    s.text(415, 560, "Dimensions", 8.0)
    assert s.check(SIZE_A)["status"] == "agreed", s.check(SIZE_A)
    assert LT.check_pdf(s.pdf(), SIZE_A, "X")["status"] == "agreed"
    # a table's equal cells, two equal boxes, a second pair of pads with no dimension on it: nothing is measured there
    s, _, _ = land_sheet(L, W, G)
    s.rect(60, 100, 100, 120).rect(110, 100, 150, 120).rect(160, 100, 200, 120)
    s.rect(60, 300, 74, 322).rect(104, 300, 118, 322)
    assert s.check(TRUE)["status"] == "agreed", s.check(TRUE)
    assert LT.check_pdf(s.pdf(), TRUE, "X")["status"] == "agreed"
    # a dimension far off that measures no pair of equal shapes
    s.dim(0, 250.0, 60.0, 200.0, "14.0").dim(1, 40.0, 100.0, 120.0, "2.0")
    assert s.check(TRUE)["status"] == "agreed", s.check(TRUE)


def test_a_page_too_busy_to_look_for_a_second_land_drawing_gives_no_verdict():
    s, _, _ = land_sheet(L, W, G)
    assert s.check(TRUE)["status"] == "agreed"
    # the land drawing itself reads, but the rest of the page (far from the title) has more lines than are looked
    # through for a second dimensioned pair
    far = [(100.0 + (i % 400), 40.0 + (i % 7)) for i in range(3 * LD.MOST + 1)]
    s.paths.append((far, False, False, True))
    v = s.check(TRUE)
    assert held(v, "more lines") and "second" in v["why"], v
    # ... nor is another land drawing's agreement taken beside it
    t, _, _ = land_sheet(L, W, G)
    v = LT.check({1: list(s.runs), 2: list(t.runs)}, TRUE, "X", {1: list(s.paths), 2: list(t.paths)})
    assert held(v, "more lines"), v
    assert LD.dimensioned(s.paths, []) is None and LD.dimensioned(t.paths, []) == []


def test_dimensioned_lists_the_pairs_a_printed_dimension_measures():
    s = two_sizes(200.0)
    nums = LT.drawn_numbers(s.runs, whole=True)
    got = LD.dimensioned(s.paths, nums)
    assert sorted(round(p[1][0]) for p in got) == [120, 380], got
    assert [round(p[1][0]) for p in LD.dimensioned(s.paths, nums, lambda pair: pair[1][0] > 300)] == [380]
    assert LD.dimensioned(s.paths, []) == []             # no number on any dimension: nothing is measured


# ================================================================== 11: 'mm' that is not the drawing's unit
def test_mm_in_a_note_about_the_tape_or_the_reel_is_not_the_drawings_unit():
    notes = ("Tape width (mm)", "Reel dimensions (mm)", "Packing unit: 3000 pcs per reel on 8 mm tape",
             "Dimensions of reel: 180 mm", "Embossed tape [mm]", "Carrier tape dimensions (unit: mm)",
             "Taping dimensions in mm", "Packaging dimensions: mm", "Tape and reel: all dimensions in mm", "L (mm)",
             "8 mm tape", "Dimensions of the carton box in mm", "Reel size: unit mm")
    for labels in (BARE, ZERO):
        for note in notes:
            s, _, _ = land_sheet(1.4, 2.2, 3.0, labels=labels, unit=None)
            s.text(300, 150, note, 7.0)                  # far under the land drawing, as over a tape table
            v = s.check(AS_MM)
            assert held(v, "does not state that its dimensions are in mm"), (labels, note, v)
            assert held(LT.check_pdf(s.pdf(), AS_MM, "X")), (labels, note)
            first = [(60.0, 700.0, "PACKAGE DIMENSIONS: INCHES", 8.0, False)]
            v = LT.check({1: first, 2: list(s.runs)}, AS_MM, "X", {2: list(s.paths)})
            assert held(v, "inches"), (labels, note, v)
    # a true mm drawing whose page says mm only in such a note waits too: the note is not about it
    s, _, _ = land_sheet(L, W, G, unit=None)
    s.text(300, 150, "Reel dimensions (mm)", 7.0)
    assert held(s.check(TRUE), "does not state that its dimensions are in mm")
    # a statement in two runs ('Dimensions' here, 'mm' there) is none: each run is read by itself
    s, _, _ = land_sheet(L, W, G, unit=None)
    s.text(300, 150, "Tape dimensions", 7.0).text(380, 150, "(mm)", 7.0)
    assert held(s.check(TRUE), "does not state that its dimensions are in mm")


def test_the_unit_legends_of_real_land_pages_still_say_mm():
    for legend in ("DIMENSIONS in millimeters", "Dimensions: [mm]", "Dimensions in mm", "unit: mm", "(Unit : mm)",
                   "Dimension [mm]", "ALL DIMENSIONS ARE IN MILLIMETERS", "Dimensions (mm)", "Package dimensions (mm)",
                   "Dimensions are shown in millimeters", "All dimensions in mm unless otherwise specified",
                   "Outline dimensions (Unit: mm)", "Units: mm", "Dimensions = mm"):
        s, _, _ = land_sheet(L, W, G, unit=legend)
        assert s.check(TRUE)["status"] == "agreed", legend
        assert LT.check_pdf(s.pdf(), TRUE, "X")["status"] == "agreed", legend


# ================================================================== 12: a third pad drawn as one thick stroke
def test_a_third_pad_drawn_as_one_thick_stroke_is_seen():
    for name, add in (("over the gap", lambda s, a1, b1, a2, b2, c, d: thick(s, (a1 + b2) / 2 - 7, d + 10, (a1 + b2) / 2 + 7, d + 30)),
                      ("in the gap", lambda s, a1, b1, a2, b2, c, d: thick(s, b1 + 8, c + 2, a2 - 8, d - 2)),
                      ("in line, a round dot", lambda s, a1, b1, a2, b2, c, d: s._ops.append(
                          f"q 12 w 1 J {b2 + 20:.2f} {(c + d) / 2:.2f} m {b2 + 20:.2f} {(c + d) / 2:.2f} l S Q"))):
        v = LT.check_pdf(extra(add).pdf(), TRUE, "X")
        assert held(v, "another rectangle or outline"), (name, v)
    # the same strokes thin are lines like any other: a leader, an underline
    s = extra(lambda s, a1, b1, a2, b2, c, d: s.line((a1 + b2) / 2, d + 10, (a1 + b2) / 2, d + 30))
    assert LT.check_pdf(s.pdf(), TRUE, "X")["status"] == "agreed"


# ================================================================== 13: a drawing captioned as the solder paste
def test_a_drawing_captioned_solder_paste_is_not_the_land_titles_own():
    # a paste or stencil drawing under the land title, captioned so and nothing else: its pads stand under that
    # caption (as under a view's)
    for cap in ("Solder paste", "Solder paste pattern", "Stencil", "Stencil aperture", "STENCIL DESIGN"):
        s = footprint(None, cap, copper=False)
        assert held(s.check(PASTE_READ), "under another caption"), (cap, s.check(PASTE_READ))
        assert held(LT.check_pdf(s.pdf(), PASTE_READ, "X"), "under another caption"), cap
    # Wurth WE-LHMI 74437346100 labels the resist band between the pads of the true land 'Solder Resist', nearer to
    # the pads than the land title is: no such caption
    s = wurth_lhmi()
    s.text(342.5 + 0.25 * 6.0 * 13, 398.5, "Solder Resist", 6.0)
    assert s.check(spec(2.95, 3.5, 5.45, (7.3, 6.6)))["status"] == "agreed"


# ================================================================== 14: a second land title over a land that is not read
WHOLE = {"pad length": "2", "gap": "4", "pad width": "3"}


def second_title(kind, labels=WHOLE):
    """Size A's land (1.4 x 2.2, 3.0 apart) under its land title and, under a second land title beside it, size B's
    (2 x 3, 4 apart), dimensioned in full (labels: what its dimensions print; whole numbers by default, so the page's
    text shows no second set of sizes). kind: "plain", "rounded" (B's pads have rounded corners), "three pads" (a
    third pad in B's gap), "two pairs" (a second dimensioned pair under B's title), "bare" (nothing under it)."""
    s = Sheet()
    land_sheet(1.4, 2.2, 3.0, at=(100.0, 500.0), sheet=s)
    if kind == "bare":
        return s.title(409, 590)
    t, (a1, b1, a2, b2), (c, d) = land_sheet(2.0, 3.0, 4.0, at=(380.0, 500.0), labels=labels)
    if kind == "rounded":
        t.paths = [p for p in t.paths if not (len(p[0]) == 4 and p[1] and not p[2])]
        t._ops = [o for o in t._ops if not o.endswith("re S")]
        for x0, x1 in ((a1, b1), (a2, b2)):
            t.rounded(x0, c, x1, d)
    elif kind == "three pads":
        t.rect(b1 + 12, c - 4, a2 - 12, d + 4)
    elif kind == "two pairs":
        land_sheet(1.0, 1.0, 1.0, at=(400.0, 440.0), title=False, sheet=t, labels={"pad length": "1", "gap": "1", "pad width": "1"})
    s.runs += [r for r in t.runs if r not in s.runs]
    s.paths += t.paths
    s._ops += t._ops
    return s


def test_a_second_land_title_over_a_land_that_is_no_plain_two_pad_land_gives_no_verdict():
    # size A alone, and beside a second land title with nothing drawn under it: A's drawing is the PDF's one land
    assert second_title("bare").check(SIZE_A)["status"] == "agreed"
    # two plain lands: two land drawings (also when the second prints whole numbers only)
    for labels in (None, WHOLE):
        assert held(second_title("plain", labels).check(SIZE_A), "2 land drawings")
    # the second land dimensioned in full, but no plain two-pad land, and printed in whole numbers: it is a second
    # land drawing all the same, one that was not read, so a read of A may be a part of the other size
    for kind, word in (("rounded", "not plain rectangles"), ("three pads", "another rectangle or outline"),
                       ("two pairs", "more than one pair")):
        s = second_title(kind)
        v = s.check(SIZE_A)
        assert held(v, word), (kind, v)
        assert held(LT.check_pdf(s.pdf(), SIZE_A, "X"), word), kind
        assert held(second_title(kind, None).check(SIZE_A)), kind              # (with decimal numbers: as before)
    # what read() says of such a drawing: it is there, and not read
    s = second_title("rounded")
    d = LT._drawing(s.runs, s.paths, max((t[0], t[1]) for t in LT.titles(s.runs) if t[2]))
    assert d.get("unread") and "not plain rectangles" in d["why"], d
