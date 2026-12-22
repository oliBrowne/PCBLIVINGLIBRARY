"""A free, model-free second source for a footprint that a datasheet read copied from the maker's own land drawing:
the numbers that drawing prints in the PDF's text layer, each with the role the DRAWING gives it.

A maker's land (an inductor, a crystal, an aluminium can, a fuse) is in no standard table, so nothing but the read
itself vouched for it, and every such part waited for a person. check(runs_by_page, land, part, shapes) looks for the
land drawing's title on a page ("Recommended Land Pattern", "Typical Pad Layout", "PCB Layout", "Footprint" ...),
takes the drawing under it (two pads whose middle is nearer to it than to any other drawing's title, and no farther
than REACH) and the numbers printed on that drawing's dimension lines, and asks whether the read's land is the one
they dimension:

    pad length (along the line through both pads)
    pad width
    the spacing: the gap between the pads, the span over both, or their centre distance

What each number measures is read from the drawing's own lines (land_drawing.read: the PDF's vector paths), never
from its value: the two pads are the two equal rectangles drawn side by side, a dimension is two arrowheads on one
line, its ends are the lines those arrows point at, and its role is which pad edges those ends continue (inner to
inner: the gap; outer to outer: the span; one pad's two edges: its length or width; centre to centre or like edge to
like edge: the centre distance). The number printed on that dimension's line is its size. The read agrees when the
drawing dimensions the pad width and two sizes along the line through the pads, under the land title, and every size
the drawing dimensions on the pads is the read's.

2026-12-07 (review of 2026-12-06): until then each number got its role by its VALUE alone (any printed number equal
to the read's gap was the gap), with rules about where numbers stand to rule out a read that turned the pads. Wrong
lands agreed that way on real sheets: on Wurth's WE-LHMI 74437346100 a land with the 2,95 mm pad length taken for
the gap, and one with the 8,4 mm span taken for the pad width; on Vishay's IHLP a land with the gap and the pad's
height swapped. That whole value-led check is gone. A drawing whose lines this cannot read (an image, pads that are
no plain rectangles, arrowheads of another make, a number that is not on one dimension's line) gives no verdict:
"unchecked", as before for a number that was not printed. A table of several sizes has no dimension lines either;
only table_row (below) reads one.

2026-12-09 (review of that work: a wrong land still agreed in five ways, one of them on Nexperia's real SOD882
sheets). A drawing now agrees only when it is all that the land title shows, and in mm. No verdict: under a land
title with a picture (the land drawing may be that picture, and the two rectangles in lines beside it the part's
bottom view); for pads that stand under a view's caption ('Bottom view'); with a caption for flow or wave soldering
near the title (the page draws a second land); for a size with an inch mark, and where the land's page does not
state mm unless every size has its inch twin beside it (in_mm); and no drawing's agreement counts while any land title's
drawing was not read, also on the inductance-caption path (check). What the lines themselves say against a plain
two-pad land (a rounded land around a rectangular paste opening, a third pad of another size) is land_drawing's.

Only two-pad lands are checked (spec["land"] of a two-pin part, or a two-pad pad_table), the numbers are compared in
mm as printed, within half the last printed digit. A drawing in inches only is not converted (no verdict), and where
the PDF names inches a size counts as mm only with the same size in inches printed beside it (in_mm).

Only sizes count: these are left out because they are no land size: a tolerance, a number printed with its tolerance
or followed by Max/Min/Typ (a body size), a radius or diameter (R, Ø), the inch twin of an mm number, a second number
printed at the same point, and text the page's clipping hides (placed_runs). The land must fit the body size the
read gives (fits_body), and a PDF with two different land drawings gives no verdict, unless each drawing's caption
says which inductances it is for and exactly one holds this part's (by_value). The result is

    {"status": "agreed", "page": n, "printed": {...}}   the drawing's dimensions give the read's land
    {"status": "unchecked", "why": ...}                 no land drawing in the text, a drawing whose lines are not
                                                        read, a size the drawing dimensions otherwise, anything unsure

never "disagreed": a drawing this could not read is no proof the read is wrong, so the part keeps the hold it had.
Only "agreed" counts as an independent source (crosscheck.run). The one exception (2026-12-06): a family land
table's row that the part's own ordering line names, with the gap, pad length and pad width told apart by the
table's and the drawing's letters (table_row), is this part's land in print, so a read that is not that row is
"disagreed". And (2026-12-22) a chip or molded part's land that cannot belong to the body the same read gives (NO_LAND:
the pads touch, the span is far off the body, the pads lie mostly outside it) is "disagreed" too: no drawing is needed
to say so."""
import math, re

from . import land_drawing as LD

LAND_TITLE = re.compile(r"(?i)(?:land(?:ing)?\s*(?:pattern|pad|layout|dimension|size)|"
                        r"pad\s*(?:layout|pattern|dimension|size|design)|foot\s*-?print|"
                        r"\bp\.?c\.?b\.?\s*(?:layout|pattern|land|pad|mounting|footprint)|mounting\s*pads?\b|"
                        r"solder(?:ing)?\s*(?:pad|land)|(?:recommended|suggested|typical)\s+(?:p\.?c\.?b\.?\s+)?(?:land|layout))")
OTHER_TITLE = re.compile(r"(?i)\b(?:dimensions?|outline|package|marking|tape|reel|schematic|circuit|profile|"
                         r"construction|carrier|packaging|reflow|structure|ordering|characteristics?)\b")
REACH = 160.0                  # points: a land drawing's numbers are around its title (an A4 page is 595 x 842)
_LEGEND = re.compile(r"(?i)dimensions?\s*(?::|are\s+in\b)|\bunit\s*:")   # 'DIMENSIONS: MM', a units legend
_NOT_LAND = re.compile(r"(?i)\b(?:not\s+recommended|do\s+not|don'?t|avoid|incorrect|wrong|prohibited|forbidden|"
                       r"unacceptable|bad|poor|NG)\b")                  # a title that warns against its own drawing
_INCH = re.compile(r"(?i)\binch(?:es)?\b")
_MM = re.compile(r"(?i)\bmm\b|millimet")
# 2026-12-09 (review): inches named without the word: 'Dimensions: in.', 'UNITS: IN', '(in)', 'Dimensions in mils',
# or a size with an inch mark (.055"). Not 'Dimensions in mm' (that 'in' is no unit), not a 7" reel (no decimals).
_INCH_ELSE = re.compile(r"(?i)\bmils\b|\b(?:dimensions?|units?)\s*(?:[:=]|are\s+in\b|in\b)\s*(?:in\b|mils?\b|[\"″”])|"
                        r"[\[(]\s*in\.?\s*[\])]|(?:\d\.\d+|(?<!\d)\.\d+)\s*(?:[\"″”]|'')")
# what follows a number that is a size in inches: an inch mark, or the unit written out
_INCH_MARK = re.compile(r"(?i)\s*(?:[\"″”]|''|′′|in\.|inch(?:es)?\b|mils?\b|in\s*(?=$|[\])},;/x×]))")
# for telling whose pads a pair is (_drawing): 'Reflow soldering' alone may caption a LAND drawing, so it is no other
# drawing's title there; a view's caption ('Bottom view', 'Terminal layout') titles a drawing that is not the land;
# a caption that names flow or wave soldering says the page draws a second land (the one for that process)
_OTHER_DRAWING = re.compile(OTHER_TITLE.pattern.replace("|reflow", ""))
_VIEW = re.compile(r"(?i)\b(?:views?|bottom|top|side|front|rear|back|terminals?|electrodes?)\b")
_FLOW = re.compile(r"(?i)\b(?:flow|wave)\b")
# a caption that names the solder paste or the stencil titles a drawing of THEIR openings, not of the land (second
# review, 2026-12-09). Not 'solder resist' / 'solder mask': Wurth labels the resist band between the pads of the true
# land so, nearer to the pads than the land title is
_PASTE = re.compile(r"(?i)\b(?:paste|stencil)\b")
# a drawing's legend ('solder lands' beside 'solder paste', 'solder resist', 'occupied area': NXP, Nexperia) is no title
_KEY = re.compile(r"(?i)\s*solder(?:ing)?\s*(?:lands?|pads?)\s*")
_KEY_MATE = re.compile(r"(?i)\s*(?:solder(?:ing)?\s*(?:paste|resist|mask)|occupied\s+area)\s*")
PICTURE = 20.0                 # points: an image or shading at least this wide and high may be a drawing
# a page that states the unit of its dimensions: 'Dimensions are in inches', 'DIMENSIONS: MM (INCHES)', 'Unit: mm'
_INCH_UNIT = re.compile(r"(?i)\b(?:dimensions?|units?)\b[^.;]{0,30}?\binch|[\[(]\s*inch(?:es)?\s*[\])]|"
                        r"\binch(?:es)?\s*[\[(/]\s*(?:mm\b|millimet)|(?:\bmm|millimet\w*)\s*[\[(/]\s*inch")
# ... and mm: 'Dimensions in mm', 'Unit: mm', 'DIMENSIONS: MM', 'All dimensions are in millimeters', 'Dimension [mm]'.
# 2026-12-09 (second review): 'mm' anywhere within 30 characters after 'dimension' or 'unit', or any '(mm)' on the
# page, used to count, read over the page's text as one string. A tape table's 'Tape width (mm)', 'Dimensions of
# reel: 180 mm' or 'Packing unit: 3000 pcs per reel on 8 mm tape' so made the page of an inch drawing an mm page.
# Now mm must follow the word directly, within one run of text (states_mm), and a run that names the tape, the reel
# or the packing states THEIR unit, not the drawing's.
_MM_UNIT = re.compile(r"(?i)\b(?:dimensions?|units?)\b\s*(?:[:=：]\s*)?(?:(?:are\s+)?(?:(?:shown|given|stated|expressed)\s+)?"
                      r"in\s+)?[\[(]?\s*(?:mm\b|millimet)")
_PACKING = re.compile(r"(?i)\b(?:reels?|tapes?|taping|packing|packaging|packed|carrier|cartons?|box(?:es)?|pockets?|"
                      r"emboss\w*|trays?|tubes?|bags?|labels?|spools?)\b")
_NUM = re.compile(r"(?<![\w.,±/])(\d+\.\d+|\.\d+|\d{1,2},\d{1,2}(?!\d)|0,\d{3}|\d+)(?![\w.,]|\s*%)")
# a number followed by MAX / MIN / TYP (after its other unit, if any) or by its own tolerance is a body's size: a
# maker prints the land's sizes plain ('3.0 Max.', '5.0 TYP.(.197)', '0.8 +0.2/-0.3', '6,36 ±0,2')
_QUALIFIED = re.compile(r"\s*[\])]?\s*(?:\[[^\]]*\]|\([^)]*\))?\s*(?:(?:max|min|typ)\b|±|\+/?-|\+\s*\d)", re.I)
_TOL_MARK = re.compile(r"(?:±|\+/-|\+-|[+\-−])\s*$")


def _tol(tok):
    """Half the last printed digit (1.93 -> 0.005), at least 0.01 mm and at most 0.03 mm (2.8 -> 0.03: a read of
    2.85 for a printed 2.8 is another number)."""
    d = len(tok.split(".")[1]) if "." in tok else 0
    return min(max(0.5 * 10 ** -d, 0.01), 0.03) + 1e-9


def names_inches(text):
    """True when the text names inches: the word, or one of the ways a drawing says it without the word (_INCH_ELSE)."""
    return bool(_INCH.search(text) or _INCH_ELSE.search(text))


def numbers(run, marked=False):
    """The numbers one placed text run prints: [(value, token, x, y, vertical, box)], at the token's own place when
    the run has its characters' places; box (x0, y0, x1, y1) is the room its glyphs take (from their places and the
    run's text height). A tolerance (the 0.2 of '4.0 ±0.2', '+0.2/-0.3': a signed number) and a percentage are not
    sizes; a number inside a word (R2, 0402) is not one either; nor is a number with an inch mark or 'in.' after it
    (.055", 0.118 in.: a size in inches is no size in mm; marked=True keeps those, for finding an mm size's inch
    twin)."""
    x, y, text, size, vertical = run[:5]
    places = run[5] if len(run) > 5 else None
    out = []
    nonspace = [k for k, ch in enumerate(text) if not ch.isspace()]
    for m in _NUM.finditer(text):
        if _TOL_MARK.search(text[:m.start()]) or re.search(r"(?:\bR|[Øø⌀φΦ])\s*$", text[:m.start()]):
            continue                                    # a tolerance, or a radius / diameter (R 1,3): no pad size
        if _QUALIFIED.match(text[m.end():]):
            continue                                    # a body's limit or toleranced size, not a land's
        if not marked and _INCH_MARK.match(text[m.end():]):
            continue                                    # a size in inches
        tok = m.group(1).replace(",", ".")              # a decimal comma (Coilcraft's mm: 4,04)
        if places and len(places) == len(nonspace):
            mine = [places[nonspace.index(k)] for k in range(m.start(), m.end()) if k in nonspace]
            px, py = sum(p[0] for p in mine) / len(mine), sum(p[1] for p in mine) / len(mine)
        else:
            off = 0.5 * (size or 1) * (m.start() + len(tok) / 2)
            px, py = (x, y + off) if vertical else (x + off, y)
            half = 0.25 * (size or 1) * max(len(tok) - 1, 0)
            mine = [(px, py - half), (px, py + half)] if vertical else [(px - half, py), (px + half, py)]
        out.append((float(tok), tok, px, py, vertical, _glyph_box(mine, size, vertical)))
    return out


def _glyph_box(places, size, vertical):
    """(x0, y0, x1, y1) around glyphs centred at `places` of a run `size` high: a digit is about 0.7 of the size
    tall and 0.55 wide."""
    along, across = 0.28 * (size or 1), 0.35 * (size or 1)
    dx, dy = (across, along) if vertical else (along, across)
    return (min(p[0] for p in places) - dx, min(p[1] for p in places) - dy,
            max(p[0] for p in places) + dx, max(p[1] for p in places) + dy)


def number_box(n, size=7.0):
    """The box of a number as numbers() gives it; one made without a box (a test's) gets a 7 pt text's."""
    if len(n) > 5 and n[5]:
        return n[5]
    half = 0.25 * size * max(len(n[1]) - 1, 0)
    mine = [(n[2], n[3] - half), (n[2], n[3] + half)] if n[4] else [(n[2] - half, n[3]), (n[2] + half, n[3])]
    return _glyph_box(mine, size, n[4])


def legend(runs):
    """The runs of a page that are the 'solder lands' entry of a drawing's legend: a run that says only that ('solder
    lands', 'Solder pads') with another of the legend's entries ('solder paste', 'solder resist', 'solder mask',
    'occupied area') in line with it as a legend prints them: starting at the same left edge (within 1 pt) or on the
    same line (within 2 pt), and no farther off than 110 pt (NXP and Nexperia print theirs in one column, the
    farthest 73 pt down it, or on one line 104 pt apart).
    2026-12-09 (second review): any 'Solder paste' run anywhere on the page used to make 'Solder pads' a legend's
    entry. A copper land captioned 'Solder pads' so lost its title, and the paste drawing beside it, under the
    page's other land title, agreed as the land. A PDF with a page that prints both, in line or not, gives no
    verdict at all (check)."""
    mates = [r for r in runs if _KEY_MATE.fullmatch(r[2])]
    return [r for r in runs if mates and _KEY.fullmatch(r[2]) and any(
        (abs(m[0] - r[0]) <= 1.0 or abs(m[1] - r[1]) <= 2.0) and math.hypot(m[0] - r[0], m[1] - r[1]) <= 110.0
        for m in mates)]


def titles(runs, other=None):
    """[(x, y, is_land)]: the drawing titles on a page, short runs only (a sentence that mentions a land pattern is
    no title). other: what titles another drawing (OTHER_TITLE). A legend's entry 'solder lands' is no title: one
    that stands in line with the legend's other entries ('solder paste', 'solder resist', 'occupied area': legend)."""
    out = []
    other = other or OTHER_TITLE
    key = {(r[0], r[1], r[2]) for r in legend(runs)}
    for x, y, t, size, vertical, *_ in runs:
        if len(t) > 60 or len(t.split()) > 8:
            continue
        cx = x + 0.25 * (size or 1) * len(t)
        if _LEGEND.search(t) and not LAND_TITLE.search(t):
            continue
        if (x, y, t) in key:
            continue
        if LAND_TITLE.search(t):
            out.append((cx, y, not _NOT_LAND.search(t)))   # 'Land pattern to avoid': a drawing, but not the land
        elif other.search(t):
            out.append((cx, y, False))
    return out


def drawn_numbers(runs, whole=False):
    """The page's numbers that can be a size in mm: a number with a decimal point (an integer is a count, a pin or a
    graph's axis as often as a size; whole=True keeps them, for a number that stands on a dimension's line), not a
    tolerance (the 0.3 printed after a lone '±'), not an inch value printed beside the same size in mm (0.135 beside
    3.429: 25.4 times), and not two numbers the PDF places at one point (their places say nothing)."""
    nums = [n for r in runs for n in numbers(r) if whole or "." in n[1]]
    tol = [(x, y, size) for x, y, t, size, v, *_ in runs if not v and t.rstrip().endswith(("±", "+/-"))]
    out = []
    for n in nums:
        if any(abs(n[3] - y) <= 0.45 * (size or 1) + 0.5 and 0 <= n[2] - x <= 4 * (size or 1) for x, y, size in tol):
            continue
        if any(o is not n and abs(o[2] - n[2]) < 1 and abs(o[3] - n[3]) < 1 and o[1] != n[1] for o in nums):
            continue
        if any(o is not n and math.hypot(o[2] - n[2], o[3] - n[3]) <= 30 and abs(o[0] - 25.4 * n[0]) <= 0.02 * o[0]
               for o in nums):
            continue
        out.append(n)
    return out


def regions(runs, whole=False):
    """[(title (x, y), [numbers])]: for each land drawing title, the numbers (drawn_numbers) nearer to it than to any
    other title and within REACH."""
    ts = titles(runs)
    nums = drawn_numbers(runs, whole)
    out = []
    for i, (tx, ty, land) in enumerate(ts):
        if not land:
            continue
        mine = []
        for n in nums:
            d = math.hypot(n[2] - tx, n[3] - ty)
            if d <= REACH and all(d <= math.hypot(n[2] - ox, n[3] - oy) for j, (ox, oy, _) in enumerate(ts) if j != i):
                mine.append(n)
        out.append(((tx, ty), mine))
    return out


def two_pads(spec):
    """(along, across, centre distance) in mm of the two pads a read's spec builds, or None: spec["land"] of a two-pin
    part (pads at +-pad_center, pad_length along that line), or a pad_table of two equal pads on one line."""
    if not isinstance(spec, dict):
        return None
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0
    land = spec.get("land") if isinstance(spec.get("land"), dict) else {}
    table = spec.get("pad_table") if isinstance(spec.get("pad_table"), dict) else {}
    if spec.get("exposed_pad") or spec.get("tab"):
        return None
    if table.get("pads"):
        pads = [p for p in table["pads"] if isinstance(p, dict)]
        # a connector's pins in "arrays" beside two mounting pads is no two-pad part (MCP test 2026-12-12:
        # 1.0K-FX-10PWB-RL, 10 pins in an array and 2 mount pads, was judged as "a pad 2.3 mm long is too short for a
        # 17.1 mm body"); nor is a pad table of mounting or shield pads, or a part that says it has more than 2 pins
        if table.get("arrays") or isinstance(spec.get("pin_count"), int) and spec["pin_count"] not in (0, 2) or \
                any(str(p.get("role") or "pin").lower() != "pin" or re.fullmatch(r"(?i)M[PH]\d*", str(p.get("number") or ""))
                    for p in pads):
            return None
        if len(pads) != 2 or not all(num(p.get("w")) and num(p.get("h")) for p in pads) or \
                str(table.get("unit") or "mm").lower() != "mm" or \
                any(str(p.get("shape") or "").lower() in ("circle", "round") and p.get("drill") for p in pads):
            return None
        a, b = pads
        if (a["w"], a["h"]) != (b["w"], b["h"]) or any(p.get("drill") for p in pads):
            return None
        dx, dy = abs(float(b.get("x") or 0) - float(a.get("x") or 0)), abs(float(b.get("y") or 0) - float(a.get("y") or 0))
        if dx > 1e-6 and dy < 1e-6:
            return float(a["w"]), float(a["h"]), dx
        if dy > 1e-6 and dx < 1e-6:
            return float(a["h"]), float(a["w"]), dy
        return None
    if spec.get("pin_count") == 2 and all(num(land.get(k)) for k in ("pad_length", "pad_width", "pad_center")):
        return float(land["pad_length"]), float(land["pad_width"]), 2 * float(land["pad_center"])
    return None


def body(spec):
    """(smaller, larger) body size in mm from a read's spec (body_length / body_width, or a pad table's body box), or
    None."""
    def nom(v):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
        if isinstance(v, dict):
            for k in ("nom", "max", "min"):
                if isinstance(v.get(k), (int, float)) and not isinstance(v.get(k), bool):
                    return float(v[k])
        return None
    dims = [nom(spec.get(k)) for k in ("body_length", "body_width")]
    box = ((spec.get("pad_table") or {}) if isinstance(spec.get("pad_table"), dict) else {}).get("body")
    if (None in dims) and isinstance(box, dict):
        try:
            dims = [abs(float(box["x2"]) - float(box["x1"])), abs(float(box["y2"]) - float(box["y1"]))]
        except (KeyError, TypeError, ValueError):
            pass
    if None in dims or min(dims) <= 0:
        return None
    return min(dims), max(dims)


# fits_body's reasons that no land of a chip or molded body gives
NO_LAND = re.compile(r"the pads would touch|a span of .* does not fit|the pads lie mostly outside the body")


def fits_body(pads, size, can=False, sure=False):
    """Why the two pads cannot be this body's land, or None. The pads must not touch (a gap of 0.1 mm or more), their
    span must reach at least 0.6 x the body's smaller size and at most 3 mm past its larger one, and the pad width must
    be at least a fifth of the smaller size and at most 1.5 mm more than the larger: a land made of a body or
    terminal number, or of the gap read as the span, rarely fits. Each pad is 0.15 to 0.5 x the body's larger size long,
    reaches to within 0.5 mm of the body's end, and has at least 0.4 of its length under the body: the pads sit at the
    body's two ends, so a read that took the gap for the span (pads pushed out past the body) or the span for the gap
    or the gap for the pad length (pads pulled in short of the ends) breaks one of these. The body's larger size is
    taken as its length along the pads' line. can: an SMD aluminium electrolytic, whose maker's land reaches past the
    square base plate (pads up to 0.6 x its size long, as narrow as 0.15 x it: Panasonic FK/FC 1.6-2.0 mm on 8.3-10.3,
    Wurth WCAP-ASLI 3.5 mm on 6.6, 2026-11-22).
    sure (2026-11-23, review round 2): the question is no longer "is this read's land likely" (a doubt only holds the
    part) but "can this other land be ruled out", where a wrong yes lets a turned read through. The limits above
    turn real lands away (a 0603's pads are 0.9 mm long on a 1.6 mm body, an SOD-323's 1.0 on 1.7), and the body
    may lie either way under the pads (4.06 x 4.45). So: pads 0.1 to 0.8 x the body long, ending up to 1 mm short of
    its ends, a fifth of their length under it, 0.1 x the smaller size wide to 2.5 mm more than the larger; and a
    reason is given only when the land fits neither with the larger nor with the smaller size along the pads' line."""
    small, large = min(size), max(size)
    if sure:
        lim = (0.1, 0.8, 1.0, 0.2, 0.1, 2.5)
        return _fit(pads, large, small, lim, "0.8 x") and _fit(pads, small, large, lim, "0.8 x")
    return _fit(pads, large, small, (0.15, 0.6, 0.5, 0.4, 0.15, 1.5) if can else (0.15, 0.5, 0.5, 0.4, 0.2, 1.5),
                "0.6 x" if can else "half")


def _fit(pads, length, other, lim, long_word):
    """fits_body for a body `length` mm along the pads' line and `other` mm across it. lim: the least and the most of
    the body's length a pad is long, how far short of the body's ends the pads may end (mm), the least part of a pad
    under the body, the least pad width as a part of the body's smaller size, and how much wider than the body's
    larger size a pad may be (mm)."""
    along, across, centre = pads
    short, long_, ends, under, narrow, wide = lim
    small, large = min(length, other), max(length, other)
    if centre - along < 0.1:
        return f"the pads would touch (gap {centre - along:.2f} mm)"
    if not 0.6 * small <= centre + along <= length + 3.0:
        return f"a span of {centre + along:.2f} mm does not fit a {small:g} x {large:g} mm body"
    if along < short * length:
        return f"a pad {along:g} mm long is too short for a {length:g} mm body"
    if along > long_ * length:
        return f"a pad {along:g} mm long is more than {long_word} the {length:g} mm body"
    inner, outer, end = (centre - along) / 2, (centre + along) / 2, length / 2
    if outer < end - ends:
        return (f"the pads end {end - outer:.2f} mm short of the body's ends (the land reaches {outer:.2f} mm from the "
                f"centre, the body {end:g} mm)")
    if min(outer, end) - inner < under * along:
        return "the pads lie mostly outside the body"
    if not narrow * small <= across <= large + wide:
        return f"a pad width of {across:g} mm does not fit a {small:g} x {large:g} mm body"
    return None


def _series(part):
    """The part number's leading letters and digits ('NRS4018T100MDGJ' -> 'NRS4018'), for naming a series."""
    m = re.match(r"[A-Za-z]*\d+", re.sub(r"[^A-Za-z0-9]", "", str(part or "")))
    return m.group(0).upper() if m and len(m.group(0)) >= 4 else None


def check_drawing(drawing, pads):
    """The verdict on one land drawing. drawing: what its lines show (land_drawing.read: the size the drawing
    dimensions for each role, or why it shows none); pads: two_pads().
    The read agrees when every size the drawing dimensions on the pads is the read's own, and the pad width and two
    of the four sizes along the line through the pads (pad length, gap, span, centre distance: any two give the
    other two) are among them. One size that differs gives no verdict, but it is marked (contradicts): nothing that
    agrees only within a tolerance answers it (librarian.series_land_check)."""
    if drawing.get("why"):
        return {"status": "unchecked", "why": drawing["why"]}
    along, across, centre = pads
    read = {"pad length": along, "gap": centre - along, "span": centre + along, "centre distance": centre,
            "pad width": across}
    sizes = drawing["sizes"]
    off = [r for r in LD.ROLES if r in sizes and
           abs(read[r] - sizes[r][0]) > _tol(sizes[r][1]) + (0.0 if r in ("pad length", "pad width") else 0.01)]
    if off:
        said = "; ".join(f"{r} {sizes[r][1]} (the read: {read[r]:.4g})" for r in off)
        return {"status": "unchecked", "why": f"the land drawing dimensions another land than the read's: {said}",
                "contradicts": True}
    if "pad width" not in sizes or sum(r in sizes for r in LD.ALONG) < 2:
        return {"status": "unchecked", "why": "the land drawing does not dimension the pad width and two sizes along "
                                              "the line through the pads"}
    return {"status": "agreed", "printed": {r: sizes[r][1] for r in LD.ROLES if r in sizes}}


# ---------------------------------------------------------------- a family land TABLE: the row the part's own line names
# 2026-12-06 (D1, Pattern 1). Panasonic's FK / FC sheets print one land table for the whole family, a row per size
# code ('E (ø8x6.2L)  2.2  4.0  1.6' under 'Size code  a  b  c'), and the characteristics list prints the part number
# on a line with its size code. The row is this part's land only when: the whole part number stands on a table line
# (not in a sentence); exactly one word of that line labels a land-table row, compared whole (D is not D8), and it
# stands in the ordering table's size-code column (_code_column); exactly one row with that label prints three sizes;
# the case size the row's label prints ('E (ø8x6.2L)') is printed on the part's line, as numbers (_line_has_size);
# the PDF's series page headings name one series, which the part number carries, on the part's ordering page
# (_same_series); and, when the land page prints a section heading over the row's table, the line also names another
# part number (the vibration-proof twin, same size code), or the code labels more than one row on the land pages, the
# word over the part number's column ('Standard') names the section heading right over the row's table, and the
# twin's word ('Vibration-proof') another one (_bind). Review A of 2026-12-06 (finding 3) added the size-code column,
# the case size, the series, and the heading tie with no twin on the line. Which of the three numbers is the gap, the
# pad length and the pad width is the table
# header's letters tied to the drawing's: the letter the drawing prints on both pads, with another one between them on
# one line, is the pad length, the one between the gap, the third the width (_roles). Never
# the read's choice. With all of it: "agreed" when the read's land is that row, else "disagreed" (the part's own row
# says otherwise); anything short of it: "unchecked".
_LABEL = re.compile(r"\s*([A-Z]{1,2}\d{0,3})(?:\s*[(（][^)）]*[)）])?\s*")
_PROSE = re.compile(r"[a-z]{3}")                      # a sentence's word: an ordering line prints codes and numbers
_WORD = re.compile(r"[A-Za-z][A-Za-z\-]{3,}[.:]?")    # a header's word ('Standard', 'Vibration-proof')


def _norm(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def _centre(run):
    x, y, t, size, vertical = run[:5]
    places = run[5] if len(run) > 5 else None
    if places:
        return sum(p[0] for p in places) / len(places), sum(p[1] for p in places) / len(places)
    half = 0.25 * (size or 1) * len(t.strip())
    return (x, y + half) if vertical else (x + half, y)


def _words(run):
    """[(word, x0, x1)] of an unrotated run, each word's own place when the run has its characters' places."""
    x, y, t, size = run[:4]
    places = run[5] if len(run) > 5 else None
    nonspace = [k for k, ch in enumerate(t) if not ch.isspace()]
    out = []
    for m in re.finditer(r"\S+", t):
        if places and len(places) == len(nonspace):
            xs = [places[nonspace.index(k)][0] for k in range(m.start(), m.end())]
            out.append((m.group(0), min(xs) - 0.3 * (size or 1), max(xs) + 0.3 * (size or 1)))
        else:
            out.append((m.group(0), x + 0.5 * (size or 1) * m.start(), x + 0.5 * (size or 1) * m.end()))
    return out


def _page_lines(runs):
    """[(y, [runs by x])]: the unrotated runs of one printed line (a label's baseline may sit 2 pt under its numbers)."""
    out = []
    for r in sorted((r for r in runs if not r[4]), key=lambda r: r[1]):
        if out and abs(r[1] - out[-1][0]) <= 3.0:
            out[-1][1].append(r)
        else:
            out.append([r[1], [r]])
    return [(y, sorted(rs, key=lambda r: r[0])) for y, rs in out]


def _land_rows(pages):
    """[(page, y, label, text, numbers, pure)]: the lines of a page with a land title that start with one size-code
    label ('E', 'D8', 'H13', 'E (ø8x6.2L)') followed by numbers. pure: every run after the label is one size and nothing
    else (a dimension table's '0.7±0.1' or '0 to +0.15' is no land size)."""
    out = []
    for pg in sorted(pages):
        runs = pages[pg]
        if not any(t[2] for t in titles(runs)):
            continue
        for y, rs in _page_lines(runs):
            lab = [k for k, r in enumerate(rs) if _LABEL.fullmatch(r[2])]
            if len(lab) != 1:
                continue
            after = rs[lab[0] + 1:]
            nums = [n for r in after for n in numbers(r) if "." in n[1]]
            if not nums:
                continue
            pure = all(len(numbers(r)) == 1 and r[2].strip() == numbers(r)[0][1] for r in after) \
                if all("," not in r[2] for r in after) else False
            out.append((pg, y, _LABEL.fullmatch(rs[lab[0]][2]).group(1), rs[lab[0]][2].strip(), nums, pure))
    return out


def _part_lines(pages, mpn):
    """[(page, y, words, (i, j))]: the printed lines that hold the whole part number as one word or as up to three
    words written apart ('EEE FK1E101P'); words: [(word, x0, x1)] of the line."""
    out = []
    for pg in sorted(pages):
        for y, rs in _page_lines(pages[pg]):
            ws = [w for r in rs for w in _words(r)]
            for i in range(len(ws)):
                for j in range(i + 1, min(i + 3, len(ws)) + 1):
                    if not all(_norm(w[0]) for w in ws[i:j]):
                        break
                    joined = _norm("".join(w[0] for w in ws[i:j]))
                    if joined == mpn:
                        out.append((pg, y, ws, (i, j)))
                    if not mpn.startswith(joined):
                        break
    return out


def _is_part_number(word):
    n = _norm(word)
    return len(n) >= 6 and re.search(r"[A-Z]", n) and re.search(r"\d", n)


_DASH = re.compile(r"[-‐–—―ーｰ−]+")
_CODE_HEAD = re.compile(r"(?i)\b(?:size|case)[\s\-]*code")     # a size-code column's header ('Size code*1')
_CODE_LIKE = re.compile(r"[(（]?[A-Z]{1,2}\d{0,3}[)）]?")        # what a size-code column prints: E, D8, (C)
_SERIES_HEAD = re.compile(r"\s*([A-Z][A-Z0-9\-]{0,9})\s+(?:[Ss]eries|SERIES)\s*")   # a page heading 'FK series'
_PAREN = re.compile(r"[(（]([^)）]*)[)）]")


def _extent(run):
    """(x0, x1) of a run across the page, turned text included (its glyphs' places when it has them)."""
    x, y, t, size, vertical = run[:5]
    places = run[5] if len(run) > 5 else None
    if places:
        xs = [p[0] for p in places]
        return min(xs) - 0.35 * (size or 1), max(xs) + 0.35 * (size or 1)
    return (x, x + (size or 1)) if vertical else (x, x + 0.5 * (size or 1) * len(t))


def _header_words(runs, y, x0, x1):
    """The words of the column header over a word at (x0..x1, y): walking up its column past the table's lines (part
    numbers, dashes or nothing in the column), the first other words there start the header; its words are those of
    the unrotated runs over the column from there up to 100 pt higher (letters, four or more: no part number, no
    number). A page title far above, or another table's header, is not this column's header."""
    top = None
    for ly, rs in _page_lines(runs):
        if ly <= y + 2:
            continue
        ws = [w for r in rs for w in _words(r) if w[1] < x1 and w[2] > x0]
        if ws and not all(_is_part_number(w[0]) or _DASH.fullmatch(w[0]) for w in ws):
            top = ly
            break
    if top is None:
        return set()
    out = set()
    for r in runs:
        if r[4] or not top - 3 <= r[1] <= top + 100:
            continue
        for w, a, b in _words(r):
            if a < x1 and b > x0 and _WORD.fullmatch(w):
                out.add(w.rstrip(".:").lower())
    return out


def _heading_words(run):
    t = run[2]
    if len(t) > 60 or len(t.split()) > 6 or run[4]:
        return set()
    return {w.rstrip(".:").lower() for w in t.split() if _WORD.fullmatch(w)}


def _code_column(runs, y, word, labels):
    """True when the ordering line's word (word, x0, x1) at y stands in the table's size-code column: (1) a header
    run over it (either text direction) says 'Size code' / 'Case code', and every word printed in that column between
    the header and this line looks like a code ('E', 'D8', '(C)') or a dash; or (2) two or more other ordering lines
    (lines with a part number) within 60 pt print a word in this column, every one of them a land-table label, and
    those labels are not all one (a column that prints the same letter on every line is a style, not a size).
    Review A (2026-12-06, finding 3 C): a letter in another column that happens to label a land row is no size code."""
    _, x0, x1 = word
    heads = [r for r in runs if r[1] > y + 2 and _CODE_HEAD.search(r[2])
             and _extent(r)[0] < x1 and _extent(r)[1] > x0]
    if heads:
        h = min(heads, key=lambda r: r[1])
        between = [w for ly, rs in _page_lines(runs) if y + 2 < ly < h[1] - (0 if h[4] else 2)
                   for r in rs if r is not h for w in _words(r) if w[1] < x1 and w[2] > x0]
        if all(_CODE_LIKE.fullmatch(w[0]) or _DASH.fullmatch(w[0]) for w in between):
            return True
    cx = (x0 + x1) / 2
    seen = []
    for ly, rs in _page_lines(runs):
        if abs(ly - y) <= 1.5 or abs(ly - y) > 60:
            continue
        ws = [w for r in rs for w in _words(r)]
        if not any(_is_part_number(w[0]) for w in ws):
            continue
        col = [w[0] for w in ws if abs((w[1] + w[2]) / 2 - cx) <= 3]
        if col:
            seen.append(col)
    return len(seen) >= 2 and all(len(c) == 1 and c[0] in labels for c in seen) and \
        len({c[0] for c in seen} | {word[0]}) >= 2


def _label_size(row):
    """(diameter, length or None) the row's label prints ('E (ø8x6.2L)' -> (8.0, 6.2), 'D (ø6.3)' -> (6.3, None)),
    None when it prints no size, or a string when it prints one this cannot read."""
    m = _PAREN.search(row[3])
    if not m:
        return None
    nums = re.findall(r"\d+(?:[.,]\d+)?", m.group(1))
    if not nums:
        return None
    if len(nums) > 2 or not re.search(r"[øØ⌀φΦ]", m.group(1)):
        return f"its label {row[3]} prints a size this check cannot read"
    vals = [float(n.replace(",", ".")) for n in nums]
    return vals[0], (vals[1] if len(vals) > 1 else None)


def _line_has_size(ws, span, size):
    """True when the ordering line's own words (the part number's left out) print the diameter and the length as
    numbers of their own (8 and 8.0 are one number)."""
    i, j = span
    vals = [float(w[0].replace(",", ".")) for k, w in enumerate(ws)
            if not i <= k < j and re.fullmatch(r"\d+(?:[.,]\d+)?", w[0])]
    want = [v for v in size if v is not None]
    for v in want:
        k = next((k for k, x in enumerate(vals) if abs(x - v) <= 0.005), None)
        if k is None:
            return False
        vals.pop(k)
    return True


def _series_names(runs):
    return {m.group(1) for r in runs if not r[4] and len(r[2]) <= 30 for m in [_SERIES_HEAD.fullmatch(r[2])] if m}


def _same_series(pages, hits, row, mpn):
    """None when the land table and the part's ordering line are of one series, else why not. Review A (2026-12-06,
    finding 3 D): a PDF of two series whose second ordering table reuses the size codes, its own land table missing
    (an image, another file), would bind that series' parts to the first one's table. The tie: the PDF's series page
    headings ('FK series', a short run of its own) name one series and no other, the part number carries that name,
    the part's ordering page prints that heading, and the land table's page prints that one or none. A PDF that names
    no series, or two, is not tied (unchecked); a series named only inside a sentence does not count."""
    by_page = {pg: _series_names(runs) for pg, runs in pages.items()}
    names = set().union(*by_page.values()) if by_page else set()
    if len(names) != 1:
        return ("the PDF's page headings name " + (f"{len(names)} series ({', '.join(sorted(names))})" if names else
                "no series") + ", so nothing ties the part's ordering line to this land table's series")
    name = next(iter(names))
    if _norm(name) not in mpn:
        return f"the PDF is the {name} series, and the part number does not carry {name}"
    if any(by_page.get(h[0]) != {name} for h in hits):
        return f"the page of the part's ordering line does not print the {name} series heading"
    if by_page.get(row[0]) not in (set(), {name}):
        return "the land table's page names another series"
    return None


def _letter_header(runs, row):
    """(y, letters) of the column letters over a three-size row's numbers, or None."""
    nums = sorted(row[4], key=lambda n: n[2])
    for y, rs in sorted(_page_lines(runs), key=lambda l: l[0]):
        if y <= row[1] + 2 or y > row[1] + 150:
            continue
        lets = [(r[2].strip(), _centre(r)[0]) for r in rs if re.fullmatch(r"\s*[A-Za-z]\s*", r[2])]
        cols = [[t for t, x in lets if abs(x - n[2]) <= 4] for n in nums]
        if all(len(c) == 1 for c in cols) and len({c[0] for c in cols}) == 3:
            return y, [c[0] for c in cols]
    return None


def _sections(pages, rows, row):
    """(the section heading runs over the row's table, every other short heading run of the land pages). A section
    heading is a short run (six words or fewer, a word of four letters or more, no units legend) printed above the
    table's top row and no more than 40 pt over its column header, other than the header line over the table itself.
    Over-reading here only holds parts (the part must then name the heading)."""
    pg, runs = row[0], pages[row[0]]
    same = sorted((r for r in rows if r[0] == pg and len(r[4]) == len(row[4])), key=lambda r: r[1])
    block = [row]
    for r in same:                                    # the table: rows of its width, no more than 15 pt apart
        if r[1] > block[-1][1] and r[1] - block[-1][1] <= 15:
            block.append(r)
    top = max(r[1] for r in block)
    hd = _letter_header(runs, row)
    hy = hd[0] if hd else top + 12
    nums = [n for r in block for n in r[4]]
    tx0 = min(min(_extent(r)[0] for r in runs if not r[4] and abs(r[1] - b[1]) <= 3 and r[2].strip() == b[3])
              for b in block) if block else 0
    tx1 = max(n[2] for n in nums) + 10
    band, other = [], []
    for p in pages:
        if not any(t[2] for t in titles(pages[p])):
            continue
        for r in pages[p]:
            if not _heading_words(r) or _LEGEND.search(r[2]):
                continue
            x0, x1 = _extent(r)
            over_table = abs(r[1] - hy) <= 3 and x0 < tx1 and x1 > tx0
            if p == pg and top + 2 < r[1] <= hy + 40 and not over_table:
                band.append(r)
            else:
                other.append(r)
    return band, other


def _bind(pages, rows, row, hits, sectioned_by_rows):
    """None when nothing on the land pages needs telling apart, or when the column header over this part number names
    the section heading right over the row's table (the nearest above its top row; a word that any other heading of
    the land pages also prints is no tie) and the twin part number's header names another heading, not this one;
    else why not.
    Review A (2026-12-06, finding 3 A): whenever the land page prints section headings over its tables ('Standard
    products' / 'Vibration-proof products'), the tie is needed even when the line names no twin: a twin on a line of
    its own, its own table an image, would otherwise take the standard row."""
    band, other = _sections(pages, rows, row)
    own, twins = set(), []
    for pg, y, ws, (i, j) in hits:
        own |= _header_words(pages[pg], y, ws[i][1], ws[j - 1][2])
        twins += [_header_words(pages[pg], y, a, b) for k, (w, a, b) in enumerate(ws)
                  if not i <= k < j and _is_part_number(w)]
    if not band and not twins and not sectioned_by_rows:
        return None
    if not band:
        return ("the size code labels more than one row of the land pages, or the line names another part number, "
                "and the land page prints no section heading over the row's table to tell them apart")
    near = min(band, key=lambda r: r[1])            # the heading right over the table; the rest are no tie
    heading = _heading_words(near)
    elsewhere = set().union(*(_heading_words(r) for r in other + band if r is not near))
    theirs = set().union(*twins) if twins else set()
    mine = ((own - theirs) & heading) - elsewhere
    where = near[2].strip()
    if not mine:
        return (f"the column header over this part number ({', '.join(sorted(own)) or 'none'}) does not name the "
                f"section heading over the row's table ('{where}')")
    for t in twins:
        if (t - own) & heading or not (t - own) & elsewhere:
            return ("the column header over the other part number on its line does not name another section heading "
                    f"of the land pages ({', '.join(sorted(t)) or 'none'})")
    return None


def _roles(runs, row):
    """{"gap": n, "pad length": n, "pad width": n} of a three-size row by its table's column letters and the land
    drawing's letters (see above), or why not."""
    nums = sorted(row[4], key=lambda n: n[2])
    header = _letter_header(runs, row)
    if not header:
        return "no column letters over the row's three numbers"
    hy, letters = header
    seen = {L: [] for L in letters}
    for r in runs:
        t = r[2].strip()
        if t in seen and not (not r[4] and abs(r[1] - hy) <= 3):
            seen[t].append((r, _centre(r)))
    twice = [L for L in letters if len(seen[L]) == 2]
    once = [L for L in letters if len(seen[L]) == 1]
    if len(twice) != 1 or len(once) != 2:
        return ("the land drawing does not print the column letters " + ", ".join(letters) +
                " once each and one of them on both pads")
    (ra, pa), (rb, pb) = seen[twice[0]]
    mid = None
    for L in once:
        rc, pc = seen[L][0]
        if not ra[4] == rb[4] == rc[4]:
            continue
        for k, j in ((1, 0), (0, 1)):
            sep = abs(pa[j] - pb[j])
            if abs(pa[k] - pc[k]) <= 2 and abs(pb[k] - pc[k]) <= 2 and sep >= 12 and \
                    abs(pc[j] - (pa[j] + pb[j]) / 2) <= 0.2 * sep:
                mid = L
    if mid is None:
        return f"the land drawing does not print '{twice[0]}' on both pads with another letter between them"
    width = next(L for L in once if L != mid)
    by = dict(zip(letters, nums))
    return {"gap": by[mid], "pad length": by[twice[0]], "pad width": by[width]}


def table_row(pages, pads, part):
    """The verdict of the land-table row the part's own ordering line names (see above), or None when the text has no
    such line: no line that holds the whole part number and a word that labels a land-table row."""
    mpn = _norm(part)
    if not _is_part_number(mpn):
        return None
    rows = _land_rows(pages)
    labels = {r[2] for r in rows}
    if not labels:
        return None
    hits = []
    for pg, y, ws, (i, j) in _part_lines(pages, mpn):
        others = [w for k, w in enumerate(ws) if not i <= k < j]
        lab = [w for w in others if w[0] in labels]
        if lab:
            hits.append((pg, y, ws, (i, j), others, lab))
    if not hits:
        return None
    no = lambda why: {"status": "unchecked", "why": why}
    for pg, y, ws, span, others, lab in hits:
        if any(_PROSE.search(w[0]) for w in others) or sum(bool(re.fullmatch(r"[\d.,]+", w[0])) for w in others) < 2:
            return no(f"{part} is printed with a land-table code in a sentence, not on an ordering line of a table")
    codes = set().union(*({w[0] for w in h[5]} for h in hits))
    if len(codes) != 1:
        return no(f"the ordering line of {part} names {len(codes)} land-table codes ({', '.join(sorted(codes))})")
    for pg, y, ws, span, others, lab in hits:          # the code must stand in the size-code column (review A, 3 C)
        if not all(_code_column(pages[pg], y, w, labels) for w in lab):
            return no(f"the ordering line of {part} prints {lab[0][0]}, but nothing shows that column is the size "
                      "code (no 'Size code' header over it, no neighbouring lines of codes in it)")
    code = codes.pop()
    mine = [r for r in rows if r[2] == code]
    three = [r for r in mine if r[5] and len(r[4]) == 3]
    if len(three) != 1:
        return no(f"{len(three)} land-table rows labelled {code} print three sizes (gap, pad length, pad width)")
    row = three[0]
    size = _label_size(row)                            # the row's printed size is the line's own (review A, 3 B)
    if isinstance(size, str):
        return no(f"land-table row {row[3]}: {size}")
    if size and not all(_line_has_size(h[2], h[3], size) for h in hits):
        return no(f"the land-table row {row[3]} prints a case size that the ordering line of {part} does not")
    why = _same_series(pages, hits, row, mpn)          # one series, or no tie (review A, 3 D)
    if why:
        return no(f"size code {code} of {part}: {why}")
    twin = [w[0] for h in hits for w in h[4] if _is_part_number(w[0])]
    why = _bind(pages, rows, row, [h[:4] for h in hits], len(mine) > 1)
    if why:
        return no(f"size code {code} of {part}: {why}" + (f" (its line also names {twin[0]})" if twin else ""))
    roles = _roles(pages[row[0]], row)
    if isinstance(roles, str):
        return no(f"land-table row {row[3]}: {roles}")
    along, across, centre = pads
    read = {"gap": centre - along, "pad length": along, "pad width": across}
    printed = {k: n[1] for k, n in roles.items()}
    off = [k for k, n in roles.items() if abs(read[k] - n[0]) > _tol(n[1]) + (0.01 if k == "gap" else 0)]
    if off:
        said = "; ".join(f"{k} read {read[k]:.3g}, printed {roles[k][1]}" for k in off)
        return {"status": "disagreed", "page": row[0], "row": row[3], "printed": printed,
                "why": f"the land table's row {row[3]} (size code {code}, on {part}'s own ordering line) gives "
                       f"another land: {said}"}
    return {"status": "agreed", "page": row[0], "row": row[3], "printed": printed}


def _to_box(x, y, box):
    """How far the point (x, y) is from the box (x0, y0, x1, y1); 0 inside it."""
    return math.hypot(max(box[0] - x, x - box[2], 0.0), max(box[1] - y, y - box[3], 0.0))


def _no_bullets(runs, paths):
    """The paths without the marks of the page's titles: a title's bullet, a square mark no larger than the title's
    text, on its line and right before it (TDK prints a filled square before 'RECOMMENDED LAND PATTERN', 14 pt over
    the left pad: it is no pad of the land); and the bar a title is printed on, when that bar is one wide stroke
    (land_drawing._bands) no higher than 2.5 x the title's text with the title's start on it (Bourns draws the bar
    behind each heading, 'Recommended Layout' too, as one stroke 12 pt wide, right over the pads). Any other shape
    a title stands on (a filled rectangle) is a shape like any other, as it was before wide strokes were read."""
    heads = [(r[0], r[1], r[3] or 1.0) for r in runs
             if not r[4] and len(r[2]) <= 60 and (LAND_TITLE.search(r[2]) or OTHER_TITLE.search(r[2]))]
    if not heads:
        return paths
    out = []
    for p in paths:
        if not any(q is not None for q in p[0]):
            continue
        x0, y0, x1, y1 = LD._hull(p[0])
        w, h = x1 - x0, y1 - y0
        if max(w, h) >= 2.0 and abs(w - h) <= 0.25 * max(w, h) and \
                any(max(w, h) <= 1.3 * size and 0.0 <= x - x1 <= 1.5 * size and y0 >= y - 0.35 * size
                    and y1 <= y + 1.1 * size for x, y, size in heads):
            continue
        if len(p) > 4 and p[4] and any(h <= 2.5 * size and x0 - 1.0 <= x <= x1 and y0 - 1.0 <= y <= y1
                                       for x, y, size in heads):
            continue
        out.append(p)
    return out


def _drawing(runs, paths, title, pictures=None):
    """What the lines around one land title show (land_drawing.read). runs: the page's placed runs; paths: its drawn
    paths (land_drawing.page_paths) or None; pictures: the boxes of its images and shadings. The pads must stand
    under this title: their middle no farther from it than REACH and nearer to it than to any other title of the
    page (as the numbers had to be, while the check went by numbers alone: the body's own drawing, with its two
    terminals, is under another title). The lines read are those up to REACH + 45 pt around the title; every number
    of the page that far around is offered as a label.
    2026-12-09 (review): no drawing is read
        under a title with a picture of PICTURE or more each way no farther than REACH from it and nearer to it
        than to any other title: the land drawing may be that picture, and the two rectangles in lines beside it the
        part's bottom view ("unread": no other drawing's agreement counts either);
        when a caption near the title, or the title itself, names flow or wave soldering: the page then draws the
        land for that process too, and which drawing is which is not read;
        when the two dimensioned pads stand nearer to a view's caption ('Bottom view', 'Terminal layout'), to a
        caption that says only 'Reflow soldering', or (second review) to one that names the solder paste or the
        stencil ('Solder paste', 'Stencil aperture': a drawing of the paste openings, alone under the land title,
        agreed as the land) than to the land title (land_drawing.read's mine).
    Pads under such a 'Reflow ...' caption still count as a second pair of pads beside the land title's own (they
    used to be left out, and the flow drawing beside them was then the one land).
    2026-12-09 (second review): a drawing that reads as a plain two-pad land is still not this title's one land
    ("unread": no other drawing's agreement counts either)
        when two or more sizes that are none of the pads' own are dimensioned nearer to the title than the pads
        (land_drawing.read's title: the land itself may be drawn in lines this does not join);
        when anywhere else on the page a second pair of equal shapes is dimensioned (land_drawing.dimensioned) and
        stands nearer to this title than to any other title, however far off: one land title over the drawings of
        two sizes, the second one beyond REACH, let a read of the first agree for a part of the second. A pair that
        shares a pad with the land's own two is no second drawing; a view under its own title ('Dimensions',
        'Outline') is that title's. A view's caption alone ('Bottom view') is no title here, as it is none for a
        pair within REACH;
        when the page has more lines than are looked through for that second pair."""
    tx, ty = title
    at = lambda r: (r[0] + 0.25 * (r[3] or 1) * len(r[2]), r[1])              # a run's place, as titles() gives it
    every = [(x, y) for x, y, _ in titles(runs) if (x, y) != (tx, ty)]
    for box in pictures or ():
        d = _to_box(tx, ty, box)
        if min(box[2] - box[0], box[3] - box[1]) >= PICTURE and d <= REACH and \
                all(d <= _to_box(ox, oy, box) for ox, oy in every):
            return {"why": "a picture stands under the land title: the land drawing may be that picture, which this "
                           "cannot read", "unread": True}
    if not paths:                                     # None: the page's lines were not read, or not whole
        return {"why": "the land drawing is not drawn in lines this can read (an image, a page with more lines than "
                       "are read, or a PDF read without pypdfium2)", "unread": paths is None}
    for r in runs:
        if len(r[2]) > 60 or not _FLOW.search(r[2]):
            continue
        d = math.hypot(at(r)[0] - tx, at(r)[1] - ty)
        if d < 0.01 or (d <= REACH and not LAND_TITLE.search(r[2])):
            return {"why": f"the page captions a land for flow or wave soldering near the land title ('{r[2].strip()}'): "
                           "which drawing is the land for reflow is not read"}
    others = [(x, y) for x, y, _ in titles(runs, _OTHER_DRAWING) if (x, y) != (tx, ty)]
    views = every + [at(r) for r in runs if len(r[2]) <= 40 and len(r[2].split()) <= 5
                     and (_VIEW.search(r[2]) or _PASTE.search(r[2])) and not LAND_TITLE.search(r[2])]

    def under(pair, than, reach=REACH):
        mx, my = LD.middle(pair)
        d = math.hypot(mx - tx, my - ty)
        return d <= reach and all(d <= math.hypot(mx - ox, my - oy) for ox, oy in than)
    reach = REACH + 45.0
    every_number = drawn_numbers(runs, whole=True)
    nums = [n for n in every_number if abs(n[2] - tx) <= reach and abs(n[3] - ty) <= reach]
    drawing = LD.read(_no_bullets(runs, LD.in_box(paths, (tx, ty, tx, ty), reach)), nums,
                      lambda pair: under(pair, others), lambda pair: under(pair, views), title=(tx, ty))
    if not drawing.get("sizes"):
        return drawing
    # the drawing reads as a plain two-pad land: is it the only one under this title on the whole page?
    far = LD.dimensioned(_no_bullets(runs, paths), every_number, lambda pair: under(pair, others, math.inf))
    if far is None:
        return {"why": "the page draws more lines than are looked through for a second land drawing under the same "
                       "land title", "unread": True}
    mine = _pads(drawing)
    same = lambda r, s: all(abs(r[k] - s[k]) <= LD.EDGE for k in range(4))
    if any(not any(same(r, m) for r in pair[3] for m in mine) for pair in far):
        return {"why": "a second pair of dimensioned pads stands on the page under no title of its own (a second "
                       "size's land under the same land title, or a view with no caption): which pads are this "
                       "part's land is not told", "unread": True}
    return drawing


def _pads(drawing):
    """The two pads of a drawing as read (land_drawing.read), each as its box (x0, y0, x1, y1)."""
    (a1, b1, a2, b2), (c, d) = drawing["pads"], drawing["across"]
    return [(a1, c, b1, d), (a2, c, b2, d)] if drawing["axis"] == 0 else [(c, a1, d, b1), (c, a2, d, b2)]


def states_mm(runs):
    """True when one run of the page's text states mm as the unit of its dimensions (_MM_UNIT) and names no tape,
    reel or packing (_PACKING: that statement is about them)."""
    return any(_MM_UNIT.search(r[2]) and not _PACKING.search(r[2]) for r in runs)


def in_mm(pages, pg, title, drawing):
    """The drawing as read (_drawing), or {"why": ...} when the PDF leaves open that its sizes are millimetres.
    The numbers are compared as mm, so a drawing in inches whose read took them for mm (the body too) would agree
    with every one of them. 2026-12-07: where the land drawing's page names inches, or another page states inches as
    the unit of its dimensions and this page states no unit of its own, a size counts as mm only with the same size
    in inches printed beside it (25.4 times smaller, no farther than 30 pt: the sheets that print both do so for
    every size: Bourns '2.50 (.098)', Vishay '0.135 [3.429]', Coilcraft, Littelfuse), or when the land title itself
    names mm and no inches ('Recommended Land Pattern: [mm]'). A page that names inches and no mm is not read at
    all (check).
    2026-12-09 (review): inches are also named by 'Dimensions: in.', 'UNITS: IN', mils or an inch mark
    (names_inches), and the same holds wherever the land drawing's own page does not state mm as the unit of its
    dimensions: an inch drawing with no legend at all, read as mm, agreed with itself. (Every land page read so
    far states its unit or prints both; a legend on another page only is not taken for this page's.)
    Second review: what states mm is one run of text that says so of the dimensions (states_mm), not any 'mm'
    near the word 'unit' or in brackets (a tape table's, a reel's)."""
    if not drawing.get("sizes"):
        return drawing
    runs = pages[pg]
    text = " ".join(r[2] for r in runs)
    where = None
    if names_inches(text):
        where = "the page names inches"
    elif not states_mm(runs):
        texts = {p: " ".join(r[2] for r in pages[p]) for p in sorted(pages) if p != pg}
        other = next((p for p, t in texts.items() if _INCH_UNIT.search(t)), None)
        where = (f"page {other} gives dimensions in inches and the land drawing's page states no unit"
                 if other is not None else "the land drawing's page does not state that its dimensions are in mm")
    if not where:
        return drawing
    own = " ".join(r[2] for r in runs if len(r[2]) <= 60 and LAND_TITLE.search(r[2])
                   and abs(r[0] + 0.25 * (r[3] or 1) * len(r[2]) - title[0]) < 0.01 and abs(r[1] - title[1]) < 0.01)
    if _MM.search(own) and not names_inches(own):
        return drawing
    nums = [n for r in runs for n in numbers(r, marked=True)]
    for role, n in drawing["sizes"].items():
        if not any(o[0] > 0 and abs(n[0] - 25.4 * o[0]) <= 0.02 * n[0] and math.hypot(o[2] - n[2], o[3] - n[3]) <= 30
                   for o in nums):
            return {"why": f"{where}, and nothing shows that the drawing's {role} ({n[1]}) is in mm: the same size "
                           "in inches is not printed beside it"}
    return drawing


# ---------------------------------------------------------------- two drawings told apart by inductance
# 2026-12-06 (D1, Pattern 3), back on 2026-12-07 now that a drawing's numbers get their roles from its lines. Vishay
# IHLP sheets print two pad layouts, each captioned "The diagram above applies to values 1.0 μH and above" /
# "... 0.56 μH and below". The drawing is chosen by the part's inductance from the distributor's description (never
# the read): every land drawing must carry such a caption, every value given must be the same, and exactly one
# caption must hold it.
_CAPTION = re.compile(r"(?i)(\d+(?:[.,]\d+)?)\s*([pnuµμm])H\s+and\s+(above|over|higher|greater|more|below|under|"
                      r"lower|less)\b")
_VALUE = re.compile(r"(?i)(?<![\w.])(\d+(?:[.,]\d+)?|\d*R\d+)\s*([pnuµμm])H(?![a-z])")
_UH = {"p": 1e-6, "n": 1e-3, "u": 1.0, "µ": 1.0, "μ": 1.0, "m": 1e3}


def _uh(num, unit):
    num = num.replace(",", ".")
    if "r" in num.lower():
        a, b = num.lower().split("r")
        num = f"{a or 0}.{b}"
    return float(num) * _UH[unit.lower() if unit.lower() in _UH else unit]


def inductance(values):
    """The one inductance in µH that the given texts (the distributor's description, a BOM value) name, or why not."""
    got = [_uh(m.group(1), m.group(2)) for v in values or () for m in _VALUE.finditer(str(v or ""))]
    if not got:
        return "no inductance from the distributor to choose the drawing by"
    if max(got) > min(got) * 1.01:
        return "the texts about the part give different inductances"
    return got[0]


def by_value(pages, found, values):
    """The one entry of found [(page, title, region)] whose caption's inductance range holds the part's value
    (inductance(values)); else why not (a string), or None when no land drawing is captioned so. A caption belongs to
    the title nearest to it, a land title no farther than REACH."""
    caps = {}
    for pg in {f[0] for f in found}:
        runs = pages[pg]
        ts = titles(runs)
        for r in runs:
            m = _CAPTION.search(r[2]) if not r[4] else None
            if not m:
                continue
            cx, cy = _centre(r)
            d = [math.hypot(cx - tx, cy - ty) for tx, ty, _ in ts]
            k = min(range(len(ts)), key=lambda i: d[i]) if ts else None
            if k is None or not ts[k][2] or d[k] > REACH:
                continue
            caps.setdefault((pg, ts[k][0], ts[k][1]), []).append((_uh(m.group(1), m.group(2)), m.group(3).lower()))
    if not caps:
        return None
    want = inductance(values)
    if isinstance(want, str):
        return want
    hold = []
    count = {(pg, t[0], t[1]): len(r) for pg in {f[0] for f in found} for t, r in regions(pages[pg], whole=True)}
    for f in found:
        if count.get((f[0], f[1][0], f[1][1]), 0) < 3:
            continue                                  # a land title with no numbers of its own: no drawing to choose
        mine = caps.get((f[0], f[1][0], f[1][1])) or []
        if len(mine) != 1:
            return "a land drawing has no caption of the values it applies to, or two"
        at, way = mine[0]
        up = way in ("above", "over", "higher", "greater", "more")
        if (want >= at * (1 - 1e-6)) if up else (want <= at * (1 + 1e-6)):
            hold.append(f)
    if len(hold) != 1:
        return f"{len(hold)} of the drawings' captions hold {want:g} µH"
    return hold[0]


def check(pages, spec, part=None, shapes=None, values=(), pictures=None):
    """pages: {page: [(x, y, text, size, vertical, places)]} (placed_runs); shapes: {page: paths} of the pages with a
    land title (land_drawing.page_paths), without which no drawing can be read; pictures: {page: boxes} of their
    images (page_paths fills it). -> the verdict (see the module text).
    A PDF that prints two or more land drawings with different numbers (a family sheet: one land per size) gives no
    verdict: the read's numbers may be another size's drawing, which would agree just as well. Two ways past that
    (2026-12-06): the land TABLE's row whose size code the part's own ordering line prints (table_row), and the one
    drawing whose caption's inductance range holds the part's value (by_value; values: texts about the part that are
    not the read, the distributor's description)."""
    pads = two_pads(spec)
    if not pads:
        return {"status": "unchecked", "why": "not a two-pad land"}
    size = body(spec)
    if not size:
        return {"status": "unchecked", "why": "the read gives no body size to judge the land against"}
    from .datasheet import _electrolytic_can
    can = _electrolytic_can(spec)
    bad = fits_body(pads, size, can=can)
    if bad:
        # 2026-12-22 (audit DS1): checked and it does not fit is no "could not check". On a part whose terminals are the
        # body's two ends (chip, molded), pads that touch, a span far off the body or pads mostly outside it are no land
        # of this body: the centre-to-centre distance taken for half of it, or a land in inches marked mm. The other
        # reasons (a long or short pad) are met by real lands and stay a doubt; so do all of them on leads
        if spec.get("package_type") in ("chip", "molded") and NO_LAND.match(bad):
            return {"status": "disagreed", "body": True, "why": f"{bad}: the read's land or its body is misread"}
        return {"status": "unchecked", "why": bad}
    row = table_row(pages, pads, part)
    if row is not None:                               # the part's own ordering line names a land-table row: that row
        return row                                    # alone is its land (another drawing's agreement is no answer)
    found = [(pg, title, region) for pg in sorted(pages) for title, region in regions(pages[pg])]
    if not found:
        return {"status": "unchecked", "why": "no land drawing title in the PDF's text"}
    # 2026-12-09 (second review): a page that prints 'solder lands' and 'solder paste' (or 'solder resist', 'solder
    # mask', 'occupied area'), each as a run of its own, shows the land together with its paste and resist openings
    # (a legend's entries) or the land beside a drawing of those (two captions). Which outline or drawing a
    # dimension measures there is not read: no drawing of such a PDF agrees, wherever the two runs stand (none of
    # the real sheets that print both, NXP's and Nexperia's legends, ever did)
    for pg in sorted(pages):
        if any(_KEY.fullmatch(r[2]) for r in pages[pg]) and any(_KEY_MATE.fullmatch(r[2]) for r in pages[pg]):
            return {"status": "unchecked",
                    "why": f"page {pg} prints solder lands beside solder paste or solder resist, as a legend's entries "
                           "or as the captions of two drawings: which outline or drawing the dimensions measure is "
                           "not read"}
    two = "the PDF prints {} land drawings with different numbers, so the text cannot show which one is this part's"
    drawn = {tuple(sorted(n[1] for n in r)) for _, _, r in found if len(r) >= 3}
    one = by_value(pages, found, values) if len(found) > 1 else None
    if not isinstance(one, tuple) and len(drawn) > 1:
        return {"status": "unchecked", "why": two.format(len(drawn)) + (f" ({one})" if one else "")}
    read = []
    for pg, title, _ in found:
        runs = pages[pg]
        text = " ".join(r[2] for r in runs)
        if names_inches(text) and not _MM.search(text):
            d = {"why": "the page gives its dimensions in inches and prints no mm (they are not converted)"}
        else:
            try:
                d = _drawing(runs, (shapes or {}).get(pg), title, (pictures or {}).get(pg))
            except Exception as e:                    # a drawing whose reading breaks is a drawing not read
                d = {"why": f"the land drawing's lines could not be read ({type(e).__name__})", "unread": True}
        read.append((pg, title, d))
    # a drawing that is there in lines and was not read (its page not read whole, too many lines, a reading that
    # broke, a picture under its title) may be another land than the one that was: no verdict, whatever another
    # drawing says. 2026-12-09 (review): asked of EVERY land title, also when a caption chose one drawing for the
    # part's inductance (the others were dropped before this was asked)
    why = next((d["why"] for _, _, d in read if d.get("unread")), None)
    if why:
        return {"status": "unchecked", "why": why}
    if isinstance(one, tuple):                        # the drawing its caption gives to this part's inductance
        read = [r for r in read if r[0] == one[0] and r[1] == one[1]]
    lands = {tuple(sorted((r, n[0]) for r, n in d["sizes"].items())) for _, _, d in read if d.get("sizes")}
    if len(lands) > 1:                                # (two drawings that differ in a number with no decimal point)
        return {"status": "unchecked", "why": two.format(len(lands))}
    said = []
    for pg, title, drawing in read:
        v = check_drawing(in_mm(pages, pg, title, drawing), pads)
        if v["status"] == "agreed":
            return dict(v, page=pg)
        said.append(v)
    # none agrees. only: every land drawing there is dimensions another land than the read's (librarian.read_confirmed
    # holds the read's pads); with a drawing among them that is a picture, that one may be the part's (3404.0010.11)
    off = [v.get("contradicts", False) for v in said]
    return {"status": "unchecked", "why": said[0]["why"], **({"contradicts": True} if any(off) else {}), **({"only": True} if all(off) else {})}


def placed_runs(pdf_bytes, limit=80):
    """{page: [(x, y, text, size, vertical, places)]}: the PDF's text as placed, one run per stretch of text with no
    wide gap, places = the (x, y) centre of each character (pdfium places every glyph where it is drawn, also in a
    line the PDF writes as one string with wide gaps: '2.0     2.0'). Turned text is marked vertical. Text of the
    page's own content that its clipping hides is left out (2026-12-07: Bourns SRR0604 keeps an older drawing's
    numbers in the file, clipped away; they are not on the page a person sees). pypdf, when pdfium cannot read the
    file: runs as the PDF writes them, no places."""
    try:
        import ctypes
        import pypdfium2 as pdfium
        import pypdfium2.raw as raw
        doc = pdfium.PdfDocument(pdf_bytes)
    except Exception:
        return _pypdf_runs(pdf_bytes, limit)
    out = {}
    own = getattr(raw, "FPDFText_GetTextObject", None)
    fx, fy = ctypes.c_float(), ctypes.c_float()
    try:
        for i in range(min(len(doc), limit)):
            try:
                page = doc[i]
                tp = page.get_textpage()
                n = tp.count_chars()
                clips = {}                              # the page's own text objects that carry a clip: address -> boxes
                if own:
                    try:
                        for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], max_depth=1):
                            boxes = LD.clip_boxes(raw, o.raw, fx, fy)
                            if boxes:
                                clips[ctypes.addressof(o.raw.contents)] = boxes
                    except Exception:
                        clips = {}
                chars = []
                for k in range(n):
                    c = tp.get_text_range(k, 1)
                    l, b, r, t = tp.get_charbox(k)
                    if clips and not c.isspace():
                        obj = own(tp.raw, k)
                        boxes = clips.get(ctypes.addressof(obj.contents)) if obj else None
                        if boxes and LD.clipped_away((l, b, r, t), boxes):
                            continue
                    chars.append((c, l, b, r, t, raw.FPDFText_GetCharAngle(tp.raw, k)))
            except Exception:
                continue
            out[i + 1] = _runs_of(chars)
    finally:
        doc.close()
    return out


def _runs_of(chars):
    """Characters [(char, left, bottom, right, top, angle)] -> runs, broken at a line break and at a gap wider than
    1.2 x the run's text height (a space the PDF writes as a character still joins words of one line)."""
    runs, cur = [], []

    def flush():
        txt = "".join(c[0] for c in cur).strip()
        if txt:
            boxes = [c for c in cur if not c[0].isspace()]
            vert = sum(1 for c in boxes if 0.785 < (c[5] % 3.1416) < 2.356) > len(boxes) / 2
            hgt = sorted((c[3] - c[1]) if vert else (c[4] - c[2]) for c in boxes)[len(boxes) // 2]
            x0, y0 = min(c[1] for c in boxes), min(c[2] for c in boxes)
            places = [((c[1] + c[3]) / 2, (c[2] + c[4]) / 2) for c in cur if not c[0].isspace()]
            runs.append((x0, y0, txt, max(hgt / 0.7, 1.0), vert, places))
        cur.clear()
    for ch in chars:
        c, l, b, r, t, a = ch
        if c in "\r\n":
            flush()
            continue
        if cur and not c.isspace():
            last = next((p for p in reversed(cur) if not p[0].isspace()), None)
            if last is not None:
                # 2026-11-23 (review): the gap is measured against the run's own text height (the median glyph, or
                # the coming one if larger), not the last glyph's: after a decimal point that is about 1 pt, and
                # '1.1' was broken into '1.' and '1', neither of them a number
                tall = sorted(max(p[4] - p[2], p[3] - p[1]) for p in cur if not p[0].isspace())
                h = max(tall[len(tall) // 2], t - b, r - l, 1.0)
                if max(l - last[3], last[1] - r, b - last[4], last[2] - t) > 1.2 * h:
                    flush()
        cur.append(ch)
    flush()
    return runs


def _pypdf_runs(pdf_bytes, limit=80):
    try:
        import io, logging
        import pypdf
        logging.getLogger("pypdf").setLevel(logging.ERROR)
        rd = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    except Exception:
        return {}
    out = {}
    for i, p in enumerate(rd.pages[:limit], 1):
        runs = []

        def seen(text, cm, tm, fd, fs, _r=runs):
            t = str(text or "").strip()
            if not t or "\n" in t:
                return
            m = pypdf.mult(tm, cm)
            if abs(m[4]) < 1e-6 and abs(m[5]) < 1e-6:
                return
            scale = math.hypot(m[0], m[1])
            if scale <= 0:
                return
            _r.append((m[4], m[5], t, (fs or 1) * scale, abs(m[1]) > abs(m[0]), None))
        try:
            p.extract_text(visitor_text=seen)
        except Exception:
            continue
        out[i] = runs
    return out


def check_pdf(pdf_bytes, spec, part=None, values=()):
    """check() on a PDF's bytes: its placed text, and the drawn lines of the pages that print a land title."""
    if not pdf_bytes:
        return {"status": "unchecked", "why": "no PDF to check the land against"}
    pages = placed_runs(pdf_bytes)
    land = [pg for pg in sorted(pages) if any(t[2] for t in titles(pages[pg]))]
    pictures = {}
    shapes = LD.page_paths(pdf_bytes, land, pictures=pictures) if land and two_pads(spec) else {}
    return check(pages, spec, part, shapes, values, pictures)
