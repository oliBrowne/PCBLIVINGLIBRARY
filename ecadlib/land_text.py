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


def check_region(region, pads, line_text=None, part=None, size=None, can=False):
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
                        if max(math.hypot(p[2] - q[2], p[3] - q[3]) for p in used for q in used) > SPREAD:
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


def check(pages, spec, part=None):
    """pages: {page: [(x, y, text, size, vertical)]} (placed_runs). -> the verdict (see the module text). A PDF that
    prints two or more land drawings with different numbers (a family sheet: one land per size) gives no verdict: the
    read's numbers may be another size's drawing, which would agree just as well. One way past that (2026-12-06):
    the land TABLE's row whose size code the part's own ordering line prints (table_row).
    Removed the same day (review): a wider spread for a lone 2:1 drawing, and the choice of one of two drawings by an
    inductance caption. Both handed the drawing to check_region, which gives each number its role by value alone, and
    on the real sheets (Wurth WE-LHMI, Vishay IHLP) wrong lands agreed: those parts stay unchecked."""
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
        for title, region in regions(runs):
            found.append((pg, region, line_text))
    if not found:
        return {"status": "unchecked", "why": "no land drawing title in the PDF's text"}
    drawn = {tuple(sorted(n[1] for n in r)) for _, r, *_ in found if len(r) >= 3}
    if len(drawn) > 1:
        return {"status": "unchecked", "why": f"the PDF prints {len(drawn)} land drawings with different numbers, so "
                                              "the text cannot show which one is this part's"}
    why = None
    for pg, region, line_text in found:
        v = check_region(region, pads, line_text, part, size, can)
        if v["status"] == "agreed":
            along, across, centre = pads
            if abs(along - across) > 0.011 and \
                    check_region(region, (across, along, centre), line_text, part, size, can)["status"] == "agreed":
                # the same numbers give the pads turned 90 degrees too (a centre distance and both pad sizes): the
                # text does not show which way they lie
                why = why or ("the printed numbers fit the pads turned 90 degrees as well, so the text does not show "
                              "which size runs along the line through the pads")
                continue
            return dict(v, page=pg)
        why = why or v["why"]
    return {"status": "unchecked", "why": why}


_TIMES = re.compile(r"(?<![\w.])(\d{1,3})\s*[Xx×]\s*\(?\s*(\d*\.\d+)")      # '14X (1.55)': fourteen pads that size
TOE = 1.0      # mm: a gull-wing pad that reaches farther than this past the longest lead tip is no maker's land


def check_rows(pages, spec):
    """The read's land of a two-row gull-wing part against the land drawing the PDF prints for its package
    (2026-12-22: a second read compares the package, never the land, so a land read 10 % too large, pushed out 0.2 mm
    or 0.4 mm too long was released on two agreeing reads; UCC256301 with planted lands). pages: placed_runs.
    "agreed" only when one page titled as a land drawing names the read's own drawing code (DDB0014A) and
    - prints two sizes with the number of leads before them ('14X (1.55)', '14X (0.6)'), and they are the read's pad
      length and width; turned, the pads would touch (else the text does not show which size runs along the lead);
    - prints the read's distance between the two rows' centres; and no number it prints (the pitch and the end leads'
      place along the row left out), taken as the centre distance, the outer span or the inner gap, gives pads at another place that could solder this lead.
    Everything else is "unchecked", never "disagreed" (the drawing may be an image, or dimensioned another way)."""
    no = lambda why: {"status": "unchecked", "why": why}
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0
    land = spec.get("land") if isinstance(spec.get("land"), dict) else {}
    if spec.get("package_type") != "gullwing" or spec.get("exposed_pad") or spec.get("tab") or spec.get("pad_table") \
            or not all(num(land.get(k)) for k in ("pad_length", "pad_width", "pad_center")) \
            or any(land.get(k) for k in ("pad_center_y", "pin1_length", "pin1_width")):
        return no("not a land of two rows of equal pads")
    n, pitch = spec.get("pin_count"), spec.get("pitch")
    code = re.sub(r"[^A-Z0-9]", "", str((spec.get("source") or {}).get("drawing") or "").upper())
    if not isinstance(n, int) or not num(pitch) or len(code) < 5 or not re.search(r"\d", code):
        return no("the read gives no pin count, pitch or drawing code to find its land drawing by")
    from .footprint_gen import dim
    try:
        span, foot = dim(spec["lead_span"]), dim(spec["terminal_length"])
    except (KeyError, TypeError, ValueError):
        return no("the read gives no lead to judge the land against")
    length, width, centre = (float(land[k]) for k in ("pad_length", "pad_width", "pad_center"))
    if length < pitch - 0.1:
        return no("the pads would fit turned 90 degrees as well, so the text does not show which size runs along the lead")
    at = [abs(p["offset"]) for p in spec.get("pin_positions") or [] if isinstance(p, dict)
          and isinstance(p.get("offset"), (int, float))]
    end = max(at) if at else (n / 2 - 1) * pitch / 2       # the end leads' place along the row: a number of the row's own,
    along = (pitch, end, 2 * end)                          # as the pitch is (TI prints '(4.445) TYP' beside '10X (1.27)')
    why, good = "no land drawing in the PDF's text names the read's drawing", []
    for pg in sorted(pages):
        runs = pages[pg]
        named = any(re.sub(r"[^A-Z0-9]", "", w.upper()) == code for r in runs for w in str(r[2]).split())
        if not named or not any(t[2] for t in titles(runs)):
            continue
        times = [(int(m.group(1)), float(m.group(2)), m.group(2)) for r in runs for m in _TIMES.finditer(str(r[2]))]
        sizes = {(v, tok) for k, v, tok in times if k == n}
        fits = lambda a, b: abs(a - b[0]) <= _tol(b[1])
        if len(sizes) != 2 or not any(fits(length, a) and fits(width, b) and a != b for a in sizes for b in sizes):
            return no(f"page {pg}'s land drawing does not print the read's pad as the size of its {n} pads")
        places = [(v, tok) for r in runs for v, tok, *_ in numbers(r) if "." in tok and (v, tok) not in sizes
                  and all(abs(v - a) > 0.005 for a in along)]

        def solders(c):                               # could pads at c solder this lead? (footprint_gen.land_short's limits)
            return c + length / 2 >= span[0] / 2 - 0.05 and c - length / 2 <= span[2] / 2 - foot[0] + 0.05 \
                and c + length / 2 <= span[2] / 2 + TOE
        if not any(abs(2 * centre - v) <= _tol(tok) for v, tok in places):
            return no(f"page {pg}'s land drawing does not print the read's distance between the rows")
        other = [tok for v, tok in places for c in (v / 2, (v - length) / 2, (v + length) / 2)
                 if solders(c) and abs(c - centre) > 0.03]
        if other:
            return no(f"page {pg}'s land drawing prints {other[0]}, which could place the rows elsewhere")
        good.append(pg)
    return {"status": "agreed", "page": good[0], "printed": {"pad length": length, "pad width": width,
                                                             "row centres": 2 * centre}} if good else no(why)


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


def check_pdf(pdf_bytes, spec, part=None):
    if not pdf_bytes:
        return {"status": "unchecked", "why": "no PDF to check the land against"}
    return check(placed_runs(pdf_bytes), spec, part)
