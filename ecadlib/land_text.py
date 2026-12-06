"""A free, model-free second source for a footprint that a datasheet read copied from the maker's own land drawing:
the numbers that drawing prints in the PDF's text layer.

A maker's land (an inductor, a crystal, an aluminium can, a fuse) is in no standard table, so nothing but the read
itself vouched for it, and every such part waited for a person. check(runs_by_page, land, part) looks for the land
drawing's title on a page ("Recommended Land Pattern", "Typical Pad Layout", "PCB Layout", "Footprint" ...), takes the
numbers printed around it (nearer to it than to any other drawing's title, and no farther than REACH), and asks
whether the read's land is made of those numbers:

    pad length (along the line through both pads)   printed
    pad width                                        printed
    the spacing                                      printed as the gap between the pads or the span over both
                                                     (centre distance -+ pad length), or as the centre distance
                                                     alone when the pads are square

A read that turned the pads 90 degrees (pad length and width swapped, the centre distance worked out from the printed
gap or span with its own wrong pad length) is made of the same three printed numbers, so "pad length + gap" and
"pad length + span" count only when that turned land is ruled out (2026-11-23, review): because the drawing prints
the pad length on both pads, either side of the gap on the gap's line (_layout), or because the turned land is no
land of this body by the wide limits of fits_body(sure=True). Where three single numbers stand, and which way their
text runs, rules nothing out (round 3 of that review: every such rule says the same of the turned read in the mirror
placement, and two of them were beaten by ordinary drawings). Gap + span, and a centre distance with the gap or the
span, give the pad length themselves and leave no such question; pad length + centre distance agrees only when the
same numbers do not agree turned (check). Otherwise: no verdict.

Only two-pad lands are checked (spec["land"] of a two-pin part, or a two-pad pad_table), the numbers are compared in
mm as printed (a drawing in inches only is not converted: no verdict), within half the last printed digit.

Only sizes count: a number needs a decimal point (4.04 or 4,04), and these are left out because they are no land
size: a tolerance, a number printed with its tolerance or followed by Max/Min/Typ (a body size), a radius or
diameter (R, Ø), the inch twin of an mm number, and a second number printed at the same point. The three numbers
must be distinct and sit within SPREAD of one another; a size labelled on both pads is the pad length; the pad width
may not equal a size along the pads' line; the land must fit the body size the read gives (fits_body); and a PDF
with two different land drawings, or a drawing that agrees just as well with the pads turned, gives no verdict.
A drawing
whose numbers sit in a table of several sizes (two or more lines of numbers in columns, five or more numbers in all:
_lines) agrees only when the read's numbers are all on one line that names the part's series. The result is

    {"status": "agreed", "page": n, "printed": {...}}   every number found in one land drawing
    {"status": "unchecked", "why": ...}                 no land drawing in the text, a number not printed there, an
                                                        image drawing, a table row not named, anything unsure

never "disagreed": a number missing from the text is no proof the read is wrong (the drawing may be an image), so
the part keeps the hold it had. Only "agreed" counts as an independent source (crosscheck.run). The one exception
(2026-12-06): a family land table's row that the part's own ordering line names, with the gap, pad length and pad
width told apart by the table's and the drawing's letters (table_row), is this part's land in print, so a read that
is not that row is "disagreed"."""
import math, re

LAND_TITLE = re.compile(r"(?i)(?:land(?:ing)?\s*(?:pattern|pad|layout|dimension|size)|"
                        r"pad\s*(?:layout|pattern|dimension|size|design)|foot\s*-?print|"
                        r"\bp\.?c\.?b\.?\s*(?:layout|pattern|land|pad|mounting|footprint)|mounting\s*pads?\b|"
                        r"solder(?:ing)?\s*(?:pad|land)|(?:recommended|suggested|typical)\s+(?:p\.?c\.?b\.?\s+)?(?:land|layout))")
OTHER_TITLE = re.compile(r"(?i)\b(?:dimensions?|outline|package|marking|tape|reel|schematic|circuit|profile|"
                         r"construction|carrier|packaging|reflow|structure|ordering|characteristics?)\b")
REACH = 160.0                  # points: a land drawing's numbers are around its title (an A4 page is 595 x 842)
SPREAD = 90.0                  # points: the numbers the read's land is made of sit within this of one another
LONE_SPREAD, LONE_MAX = 120.0, 5   # the page's one land drawing, of at most 5 numbers and no table: may be enlarged
_LEGEND = re.compile(r"(?i)dimensions?\s*(?::|are\s+in\b)|\bunit\s*:")   # 'DIMENSIONS: MM', a units legend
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


def numbers(run):
    """The numbers one placed text run prints: [(value, token, x, y, vertical)], at the token's own place when the
    run has its characters' places. A tolerance (the 0.2 of '4.0 ±0.2', '+0.2/-0.3': a signed number) and a
    percentage are not sizes; a number inside a word (R2, 0402) is not one either."""
    x, y, text, size, vertical = run[:5]
    places = run[5] if len(run) > 5 else None
    out = []
    nonspace = [k for k, ch in enumerate(text) if not ch.isspace()]
    for m in _NUM.finditer(text):
        if _TOL_MARK.search(text[:m.start()]) or re.search(r"(?:\bR|[Øø⌀φΦ])\s*$", text[:m.start()]):
            continue                                    # a tolerance, or a radius / diameter (R 1,3): no pad size
        if _QUALIFIED.match(text[m.end():]):
            continue                                    # a body's limit or toleranced size, not a land's
        tok = m.group(1).replace(",", ".")              # a decimal comma (Coilcraft's mm: 4,04)
        if places and len(places) == len(nonspace):
            mine = [places[nonspace.index(k)] for k in range(m.start(), m.end()) if k in nonspace]
            px, py = sum(p[0] for p in mine) / len(mine), sum(p[1] for p in mine) / len(mine)
        else:
            off = 0.5 * (size or 1) * (m.start() + len(tok) / 2)
            px, py = (x, y + off) if vertical else (x + off, y)
        out.append((float(tok), tok, px, py, vertical))
    return out


def titles(runs):
    """[(x, y, is_land)]: the drawing titles on a page, short runs only (a sentence that mentions a land pattern is
    no title)."""
    out = []
    for x, y, t, size, vertical, *_ in runs:
        if len(t) > 60 or len(t.split()) > 8:
            continue
        cx = x + 0.25 * (size or 1) * len(t)
        if _LEGEND.search(t) and not LAND_TITLE.search(t):
            continue
        if LAND_TITLE.search(t):
            out.append((cx, y, True))
        elif OTHER_TITLE.search(t):
            out.append((cx, y, False))
    return out


def drawn_numbers(runs):
    """The page's numbers that can be a size in mm: a number with a decimal point (an integer is a count, a pin or a
    graph's axis as often as a size), not a tolerance (the 0.3 printed after a lone '±'), not an inch value printed
    beside the same size in mm (0.135 beside 3.429: 25.4 times), and not two numbers the PDF places at one point (their
    places say nothing)."""
    nums = [n for r in runs for n in numbers(r) if "." in n[1]]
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


def regions(runs):
    """[(title (x, y), [numbers])]: for each land drawing title, the numbers (drawn_numbers) nearer to it than to any
    other title and within REACH."""
    ts = titles(runs)
    nums = drawn_numbers(runs)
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


def _has(region, value, extra=0.0):
    return [n for n in region if abs(n[0] - value) <= _tol(n[1]) + extra]


def _lines(region):
    """The rows of a table in the drawing's numbers: printed lines (same y, unrotated) of two or more numbers whose
    places line up in columns with another such line (two or more numbers at the same x, within 3 pt), when those
    lines hold five or more numbers between them: more than one land needs in aligned rows. Dimension labels that
    happen to share a y are no table: their places do not line up with another line's.
    2026-11-23 (review): a table needed three rows of three numbers, so a family sheet of two sizes was no table,
    and a row that lost a number (a broken run, a dash) took the whole table rule with it; in both the other
    size's row agreed. An inch label over the same in mm is no second row: drawn_numbers leaves the inch twin out."""
    lines = []
    for n in sorted((n for n in region if not n[4]), key=lambda n: n[3]):
        if lines and abs(n[3] - lines[-1][-1][3]) <= 1.5:
            lines[-1].append(n)
        else:
            lines.append([n])
    lines = [ln for ln in lines if len(ln) >= 2]
    cols = lambda a, b: sum(any(abs(p[2] - q[2]) <= 3 for q in b) for p in a)
    rows = [a for a in lines if any(b is not a and cols(a, b) >= 2 for b in lines)]
    return rows if sum(len(r) for r in rows) >= 5 else []


def _line_text(line_text, y):
    """The whole printed text of the line at y (every unrotated run within 1.5 pt of it). A number read with its
    characters' places sits at their centre, above its run's baseline, so a run counts up to its text height
    (2026-11-23, review: a real PDF's table row never found its own name, which only held true parts back)."""
    return " ".join(t for ly, t, size in line_text or () if ly - 1.5 <= y <= ly + 0.75 * (size or 0) + 1.5)


def _series(part):
    """The part number's leading letters and digits ('NRS4018T100MDGJ' -> 'NRS4018'), for naming a table's row."""
    m = re.match(r"[A-Za-z]*\d+", re.sub(r"[^A-Za-z0-9]", "", str(part or "")))
    return m.group(0).upper() if m and len(m.group(0)) >= 4 else None


def _symmetry_says_otherwise(region, used):
    """True when the drawing labels a size on both pads (two equal numbers on one line or one column) with another
    number between them, and the read takes the one between for the pad length, or the pair for a spacing: the pair
    is the pads' own size, the one between is the spacing."""
    for a in region:
        for b in region:
            if b is a or a[1] != b[1] or a[4] or b[4]:
                continue
            row, col = abs(a[3] - b[3]) <= 2, abs(a[2] - b[2]) <= 2
            if not (row or col):
                continue
            sep = math.hypot(a[2] - b[2], a[3] - b[3])
            mx, my = (a[2] + b[2]) / 2, (a[3] + b[3]) / 2
            mid = [m for m in region if m is not a and m is not b and m[1] != a[1]
                   and math.hypot(m[2] - mx, m[3] - my) <= 0.2 * sep]
            if not mid:
                continue
            pl = used.get("pad length")
            if pl is not None and any(pl is m for m in mid):
                return True
            if any(t is a or t is b for r, t in used.items() if r != "pad length"):
                return True
    return False


def _on_both_pads(length, gap, region):
    """True when the drawing prints length's number once more, the two either side of gap's number on one line with
    it: all three printed in one direction, on one row or one column (within 2 pt), the gap's number between the two
    and no farther from their middle than a fifth of their distance (a chain 'L | gap | L' has it at the middle).
    Only a pad's own size is labelled once per pad with the gap between: this is no question of where one label
    stands. What it rests on: a drawing does not print the pad WIDTH twice, beside either pad at the gap's height
    with the gap's number between (a size is dimensioned once; it is the chain along the pads that repeats). Such a
    drawing would read as the turned land's chain."""
    for other in region:
        if other is length or other[1] != length[1] or not other[4] == length[4] == gap[4]:
            continue
        for k, j in ((3, 2), (2, 3)):               # k: the coordinate a line shares, j: the one running along it
            sep = abs(other[j] - length[j])
            if abs(length[k] - gap[k]) <= 2 and abs(other[k] - gap[k]) <= 2 and sep >= 12 and \
                    abs(gap[j] - (other[j] + length[j]) / 2) <= 0.2 * sep:
                return True
    return False


def _layout(length, spacing, width, region, role):
    """What the drawing shows about a read that takes three of its numbers for the pad length, the gap or span (role)
    and the pad width: "kept" when the pad length is printed on both pads either side of the gap on the gap's line
    (_on_both_pads) and the width is not; "turned" when it is the other way round; None otherwise. region: the
    drawing's numbers.
    2026-11-23 (review): the printed numbers alone agree just as well with the pads turned. Rounds 2 and 3 of that
    review: rules about where three bare numbers stand ("pad length and gap on one line", "nearer than a number
    beside the pads would be", "pad length and gap in one text direction, the width in the other") were each beaten
    by another ordinary layout: the pad-length label pushed outside its pad, or printed turned alone. They must be:
    a rule that reads three places says of the turned read in the mirror placement what it says of the true one.
    So one label's place and direction count for nothing; a span has no such line (its dimension line runs over both
    pads)."""
    if role != "gap":
        return None
    kept, other = _on_both_pads(length, spacing, region), _on_both_pads(width, spacing, region)
    return None if kept == other else "kept" if kept else "turned"


def check_region(region, pads, line_text=None, part=None, size=None, can=False, spread=SPREAD):
    """The verdict on one land drawing's numbers. pads: two_pads(). line_text: [(y, text, text height or 0)] of the page's
    unrotated runs, for naming a table row. size, can: the body (body()) and whether it is an electrolytic can, to judge the turned
    land against (fits_body). The read agrees when its pad width and two of the four sizes along the line through the
    pads (pad length, gap, span, centre distance: any two give the other two) are printed, each by a number of its own
    (one number cannot be two sizes)."""
    along, across, centre = pads
    w = _has(region, across)
    roles = [("pad length", _has(region, along)), ("gap", _has(region, centre - along, 0.01)),
             ("span", _has(region, centre + along, 0.01)), ("centre distance", _has(region, centre, 0.01))]
    found = [(r, h) for r, h in roles if h]
    if not w or len(found) < 2:
        missing = (["pad width"] if not w else []) + ([] if len(found) >= 2 else
                                                       ["two of pad length, gap, span and centre distance"])
        return {"status": "unchecked", "why": f"{' and '.join(missing)} not printed in the land drawing"}
    rows = _lines(region)
    in_rows = {id(n) for r in rows for n in r}
    name = _series(part)
    why = None
    for i, (r1, h1) in enumerate(found):
        for r2, h2 in found[i + 1:]:
            for t1 in h1:
                for t2 in h2:
                    for tw in w:
                        used = (t1, t2, tw)
                        if len({id(t) for t in used}) < 3:
                            continue              # one printed number standing for two sizes
                        if any(abs(tw[0] - v) <= _tol(tw[1]) + 0.01 for v in (along, centre - along, centre + along,
                                                                               centre)):
                            # the width is the same number as a size along the line (a square pad, or a gap as wide
                            # as the pads): the text cannot show the width was printed for the width, and a drawing
                            # that labels the pad length on both pads gives that number twice
                            why = why or ("the pad width is the same number as a size along the pads' line, so the "
                                          "text cannot show which is which")
                            continue
                        if max(math.hypot(p[2] - q[2], p[3] - q[3]) for p in used for q in used) > spread:
                            continue              # numbers of two drawings (or a table far off): not one land
                        if any(id(t) in in_rows for t in used):
                            # a number of a table of sizes: all three on one row, and that row names this part
                            row = next((r for r in rows if all(any(t is n for n in r) for t in used)), None)
                            if row is None or not name or name not in re.sub(
                                    r"[^A-Za-z0-9]", "", _line_text(line_text, row[0][3])).upper():
                                why = why or ("the land drawing's numbers are a table of several sizes, and the "
                                              "read's numbers are not all on one row that names this part")
                                continue
                        if r1 == "pad length" and r2 in ("gap", "span"):
                            # 2026-11-23 (review): a read that swapped the pad's two sizes and worked the centre
                            # distance out from this gap / span is made of the same three numbers. It is ruled out
                            # by the pad length printed on both pads (_layout), or by the turned land not fitting
                            # the body; never by where three single numbers stand (round 3)
                            turned = (across, along, centre - along + across if r2 == "gap" else centre + along - across)
                            lay = _layout(t1, t2, tw, region, r2)
                            if lay == "turned" or (lay is None and not (size and fits_body(turned, size, can, sure=True))):
                                why = why or (f"the printed numbers fit the pads turned 90 degrees as well (pad "
                                              f"{across:g} mm along the pads' line and {along:g} mm across it, "
                                              f"with the same {r2}), and " +
                                              ("the drawing prints that turned land's pad length on both pads"
                                               if lay == "turned" else
                                               "neither the body size nor a pad length printed on both pads either "
                                               "side of the gap shows which way the pads lie (where single numbers "
                                               "stand does not)"))
                                continue
                        if _symmetry_says_otherwise(region, {r1: t1, r2: t2}):
                            why = why or ("the drawing prints one size on both pads and another between them, and "
                                          "the read gives them the other way round")
                            continue
                        return {"status": "agreed", "printed": {r1: t1[1], r2: t2[1], "pad width": tw[1]}}
    return {"status": "unchecked", "why": why or "the printed numbers do not give the read's land"}


# ---------------------------------------------------------------- a family land TABLE: the row the part's own line names
# 2026-12-06 (D1, Pattern 1). Panasonic's FK / FC sheets print one land table for the whole family, a row per size
# code ('E (ø8x6.2L)  2.2  4.0  1.6' under 'Size code  a  b  c'), and the characteristics list prints the part number
# on a line with its size code. The row is this part's land only when: the whole part number stands on a table line
# (not in a sentence); exactly one word of that line labels a land-table row, compared whole (D is not D8); exactly
# one row with that label prints three sizes; and, when the line also names another part number (the vibration-proof
# twin, same size code) or the code labels more than one row on the land pages, the word over the part number's
# column ('Standard') names the section heading the row sits under, and the twin's word ('Vibration-proof') another
# one, both on the row's page. Which of the three numbers is the gap, the pad length and the pad width is the table
# header's letters tied to the drawing's: the letter the drawing prints on both pads, with another one between them on
# one line, is the pad length, the one between the gap, the third the width (as _on_both_pads reads numbers). Never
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


def _header_words(runs, y, x0, x1):
    """The words of the column headers over a word at (x0..x1, y): every unrotated run above it whose words overlap it
    across, its header words only (letters, four or more: no part number, no number)."""
    out = set()
    for r in runs:
        if r[4] or r[1] <= y + 2:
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


def _bind(pages, hits, row):
    """None when the row sits under the section heading the part's own column header names, and its twin's under
    another one; else why not."""
    own, twins = set(), []
    for pg, y, ws, (i, j) in hits:
        own |= _header_words(pages[pg], y, ws[i][1], ws[j - 1][2])
        twins += [_header_words(pages[pg], y, a, b) for k, (w, a, b) in enumerate(ws)
                  if not i <= k < j and _is_part_number(w)]
    if not twins:
        return ("the size code labels more than one row of the land pages and the ordering line names no other part "
                "number, so nothing in the text ties this part to one of them")
    theirs = set().union(*twins)
    mine = own - theirs
    if not mine or any(not (t - own) for t in twins):
        return ("the column headers over this part number and the other one on its line do not tell them apart "
                f"({', '.join(sorted(own)) or 'none'} / {', '.join(sorted(theirs)) or 'none'})")
    runs = pages[row[0]]
    heads = [(r, _heading_words(r)) for r in runs]
    m = [r for r, w in heads if w & mine]
    s = [r for r, w in heads if w & (theirs - own)]
    if len(m) != 1 or not s or m[0] in s:
        return (f"the land page does not print one section heading with '{', '.join(sorted(mine))}' and another with "
                f"'{', '.join(sorted(theirs - own))}'")
    above = [r for r in m + s if r[1] > row[1] + 2]
    if not above or min(above, key=lambda r: r[1] - row[1]) is not m[0]:
        return f"the row {row[3]} is not under the heading '{m[0][2].strip()}'"
    return None


def _roles(runs, row):
    """{"gap": n, "pad length": n, "pad width": n} of a three-size row by its table's column letters and the land
    drawing's letters (see above), or why not."""
    nums = sorted(row[4], key=lambda n: n[2])
    header = None
    for y, rs in sorted(_page_lines(runs), key=lambda l: l[0]):
        if y <= row[1] + 2 or y > row[1] + 150:
            continue
        lets = [(r[2].strip(), _centre(r)[0]) for r in rs if re.fullmatch(r"\s*[A-Za-z]\s*", r[2])]
        cols = [[t for t, x in lets if abs(x - n[2]) <= 4] for n in nums]
        if all(len(c) == 1 for c in cols) and len({c[0] for c in cols}) == 3:
            header = (y, [c[0] for c in cols])
            break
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
        codes = {w[0] for w in others if w[0] in labels}
        if codes:
            hits.append((pg, y, ws, (i, j), others, codes))
    if not hits:
        return None
    no = lambda why: {"status": "unchecked", "why": why}
    for pg, y, ws, span, others, codes in hits:
        if any(_PROSE.search(w[0]) for w in others) or sum(bool(re.fullmatch(r"[\d.,]+", w[0])) for w in others) < 2:
            return no(f"{part} is printed with a land-table code in a sentence, not on an ordering line of a table")
    codes = set().union(*(h[5] for h in hits))
    if len(codes) != 1:
        return no(f"the ordering line of {part} names {len(codes)} land-table codes ({', '.join(sorted(codes))})")
    code = codes.pop()
    mine = [r for r in rows if r[2] == code]
    three = [r for r in mine if r[5] and len(r[4]) == 3]
    if len(three) != 1:
        return no(f"{len(three)} land-table rows labelled {code} print three sizes (gap, pad length, pad width)")
    row = three[0]
    twin = [w[0] for h in hits for w in h[4] if _is_part_number(w[0])]
    if twin or len(mine) > 1:
        why = _bind(pages, [h[:4] for h in hits], row)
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


# ---------------------------------------------------------------- two drawings told apart by inductance
# 2026-12-06 (D1, Pattern 3). Vishay IHLP sheets print two pad layouts, each captioned "The diagram above applies to
# values 1.0 μH and above" / "... 0.56 μH and below". The drawing is chosen by the part's inductance from the BOM's
# Value and the distributor's description (never the read); every drawing must carry such a caption, every value given
# must be the same, and exactly one caption must hold it.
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
    """The one inductance in µH that the given texts (BOM Value, distributor description) name, or why not."""
    got = [_uh(m.group(1), m.group(2)) for v in values or () for m in _VALUE.finditer(str(v or ""))]
    if not got:
        return "no inductance from the BOM or the distributor to choose the drawing by"
    if max(got) > min(got) * 1.01:
        return "the BOM and the distributor give different inductances"
    return got[0]


def by_value(pages, found, values):
    """The one entry of found [(page, region, line_text, title, spread)] whose caption's inductance range holds the
    part's value (inductance(values)), its caption's own numbers taken out; else why not (a string) or None (no
    captions at all)."""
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
            caps.setdefault((pg, ts[k][0], ts[k][1]), []).append((r, _uh(m.group(1), m.group(2)), m.group(3).lower()))
    if not caps:
        return None
    want = inductance(values)
    if isinstance(want, str):
        return want
    hold, entries = [], [f for f in found if len(f[1]) >= 3]
    for f in entries:
        mine = caps.get((f[0], f[3][0], f[3][1])) or []
        if len(mine) != 1:
            return "a land drawing has no caption of the values it applies to"
        _, at, way = mine[0]
        up = way in ("above", "over", "higher", "greater", "more")
        if (want >= at * (1 - 1e-6)) if up else (want <= at * (1 + 1e-6)):
            hold.append((f, mine[0][0]))
    if len(hold) != 1:
        return f"{len(hold)} of the drawings' captions hold {want:g} µH"
    (pg, region, line_text, title, spread), cap = hold[0]
    own = numbers(cap)
    region = [n for n in region if not any(abs(n[2] - c[2]) < 1 and abs(n[3] - c[3]) < 1 for c in own)]
    return (pg, region, line_text, title, spread)


def check(pages, spec, part=None, values=()):
    """pages: {page: [(x, y, text, size, vertical)]} (placed_runs). -> the verdict (see the module text). A PDF that
    prints two or more land drawings with different numbers (a family sheet: one land per size) gives no verdict: the
    read's numbers may be another size's drawing, which would agree just as well. Two ways past that (2026-12-06):
    the land TABLE's row whose size code the part's own ordering line prints (table_row), and the one drawing whose
    caption's inductance range holds the part's value (by_value; values: the BOM's Value and the distributor's
    description, never the read)."""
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
        return {"status": "unchecked", "why": bad}
    row = table_row(pages, pads, part)
    if row is not None:                               # the part's own ordering line names a land-table row: that row
        return row                                    # alone is its land (another drawing's agreement is no answer)
    found = []
    for pg in sorted(pages):
        runs = pages[pg]
        line_text = [(y, t, size if len(rest) > 1 and rest[1] else 0) for x, y, t, size, *rest in runs if not rest[0]]
        regs = regions(runs)
        for title, region in regs:
            # 2026-12-06 (D1, Pattern 2): a land drawing printed enlarged (Wurth: 'Scale 2:1') puts its numbers
            # farther apart than SPREAD. Only for the page's one land drawing, of at most LONE_MAX numbers and no table
            lone = len(regs) == 1 and len(region) <= LONE_MAX and not _lines(region)
            found.append((pg, region, line_text, title, LONE_SPREAD if lone else SPREAD))
    if not found:
        return {"status": "unchecked", "why": "no land drawing title in the PDF's text"}
    drawn = {tuple(sorted(n[1] for n in r)) for _, r, *_ in found if len(r) >= 3}
    if len(drawn) > 1:
        one = by_value(pages, found, values)
        if not isinstance(one, tuple):
            return {"status": "unchecked", "why": f"the PDF prints {len(drawn)} land drawings with different numbers, "
                                                  "so the text cannot show which one is this part's" +
                                                  (f" ({one})" if one else "")}
        found = [one]
    why = None
    for pg, region, line_text, _, spread in found:
        v = check_region(region, pads, line_text, part, size, can, spread)
        if v["status"] == "agreed":
            along, across, centre = pads
            if abs(along - across) > 0.011 and \
                    check_region(region, (across, along, centre), line_text, part, size, can, spread)["status"] == "agreed":
                # the same numbers give the pads turned 90 degrees too (a centre distance and both pad sizes): the
                # text does not show which way they lie
                why = why or ("the printed numbers fit the pads turned 90 degrees as well, so the text does not show "
                              "which size runs along the line through the pads")
                continue
            return dict(v, page=pg)
        why = why or v["why"]
    return {"status": "unchecked", "why": why}


def placed_runs(pdf_bytes, limit=80):
    """{page: [(x, y, text, size, vertical, places)]}: the PDF's text as placed, one run per stretch of text with no
    wide gap, places = the (x, y) centre of each character (pdfium places every glyph where it is drawn, also in a
    line the PDF writes as one string with wide gaps: '2.0     2.0'). Turned text is marked vertical. pypdf, when
    pdfium cannot read the file: runs as the PDF writes them, no places."""
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw as raw
        doc = pdfium.PdfDocument(pdf_bytes)
    except Exception:
        return _pypdf_runs(pdf_bytes, limit)
    out = {}
    try:
        for i in range(min(len(doc), limit)):
            try:
                tp = doc[i].get_textpage()
                n = tp.count_chars()
                chars = []
                for k in range(n):
                    c = tp.get_text_range(k, 1)
                    l, b, r, t = tp.get_charbox(k)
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
    if not pdf_bytes:
        return {"status": "unchecked", "why": "no PDF to check the land against"}
    return check(placed_runs(pdf_bytes), spec, part, values)
