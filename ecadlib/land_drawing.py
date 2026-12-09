"""What a land drawing's printed numbers measure, read from the drawing itself: the PDF's own vector paths.

land_text compared a datasheet read's two-pad land with the numbers printed near the land drawing, and gave each
number its role (gap, span, pad length, pad width) by its VALUE. On real sheets wrong lands agreed that way (review of
2026-12-06: Wurth WE-LHMI's 2,95 taken for the gap and its 2,5 for the pad width; Vishay IHLP's gap and pad height
swapped). Here a number gets its role from the DRAWING:

    pads        the two equal rectangles the page draws side by side (outlined, hatched or filled)
    dimensions  two arrowheads on one line pointing apart or at each other: their tips are the two places the
                dimension is measured between
    label       the number printed on that dimension's line (between the tips, or beside them on its leader)
    role        which pad edges the tips stand on: the two inner edges (gap), the two outer edges (span), one pad's
                two edges along the line through the pads (pad length), the pads' centre lines or two like edges
                (centre distance), one pad's two edges across that line (pad width)

Nothing here depends on the drawing being to scale (many are not: Bourns draws a 1.9 x 1.5 mm pad tall and narrow),
on where a label stands relative to another label, or on which way its text runs. A drawing this cannot read (an
image, pads that are not plain rectangles, arrowheads it does not know, a label it cannot tie to one dimension) gives
no roles, and land_text then gives no verdict.

page_paths(pdf_bytes, pages) reads the paths with pypdfium2 (a core dependency); read(paths, numbers) does the rest
on plain lists, so tests can draw a land without a PDF."""
import math

EDGE = 0.75          # points: two drawn points this near are one corner; a tip this near a level is on it
TIP_AT = 2.0         # points: an arrow tip this near a line across it points at that line (TDK draws them 1.6 pt short)
ON_EDGE = 1.0        # points: a dimension's end this near a pad's edge or centre line stands on it
LEAST = 5.0          # points: pads drawn shorter, narrower or closer together than this are not read
GAP = 6.0            # points: what may be missing of an extension line between the pads and a dimension's line
DEPTH = 6            # forms inside forms: how deep a page's content is read
MOST = 20000         # a drawing with more drawn points around its title is not read (real ones: under 1500),
MOST_RECTS = 1500    # nor one with more rectangles there (real ones: under 150): the work grows with their square


# ---------------------------------------------------------------- the PDF's paths
def clip_boxes(R, obj, x, y):
    """[(x0, y0, x1, y1)]: the box around each clip path of a page object (pypdfium2.raw R; x, y two c_floats to
    read points into). The object shows only inside every one of them."""
    out = []
    try:
        clip = R.FPDFPageObj_GetClipPath(obj)
        if not clip:
            return out
        import ctypes
        for i in range(max(R.FPDFClipPath_CountPaths(clip), 0)):
            xs, ys = [], []
            for j in range(max(R.FPDFClipPath_CountPathSegments(clip, i), 0)):
                seg = R.FPDFClipPath_GetPathSegment(clip, i, j)
                if seg and R.FPDFPathSegment_GetPoint(seg, ctypes.byref(x), ctypes.byref(y)):
                    xs.append(x.value)
                    ys.append(y.value)
            if xs:
                out.append((min(xs), min(ys), max(xs), max(ys)))
    except Exception:
        return []
    return out


def clipped_away(box, clips, slack=0.5):
    """True when the box (x0, y0, x1, y1) lies wholly outside one of the clip boxes: nothing of it is shown."""
    return any(box[2] < c[0] - slack or box[0] > c[2] + slack or box[3] < c[1] - slack or box[1] > c[3] + slack
               for c in clips)


def page_paths(pdf_bytes, pages=None, limit=80):
    """{page: [(points, closed, filled, stroked)]}: every drawn sub-path of the pages (1-based; None: the first
    `limit`), its points in page units through every form's placement. A curve is kept as its end point only and
    marks the sub-path's points after it with None between (no straight line is assumed across a curve). Left out:
    paths that paint nothing (a clip) or paint white, and paths of the page's own content that its clipping hides
    (Bourns leaves an older drawing in the file, clipped away: it is not on the page a person sees). {} when
    pypdfium2 cannot read the file. A page that is not read whole has no entry (a drawing read from a part of its
    lines could miss the outline that says it is no plain two-pad land): one that fails, one with a path of more
    than 20000 segments or with more than 400000 points in all, one with forms nested DEPTH deep (the innermost
    one's content is not listed)."""
    try:
        import ctypes
        import pypdfium2 as pdfium
        import pypdfium2.raw as R
        doc = pdfium.PdfDocument(pdf_bytes)
    except Exception:
        return {}
    from .pdf_overline import _apply, _then
    out = {}
    x, y = ctypes.c_float(), ctypes.c_float()
    fill, stroke = ctypes.c_int(), ctypes.c_int()
    r, g, b, a = (ctypes.c_uint() for _ in range(4))

    def white(get, obj):
        if not get(obj, ctypes.byref(r), ctypes.byref(g), ctypes.byref(b), ctypes.byref(a)):
            return False
        return a.value == 0 or min(r.value, g.value, b.value) >= 250
    try:
        for pg in (pages if pages is not None else range(1, min(len(doc), limit) + 1)):
            if not isinstance(pg, int) or not 1 <= pg <= len(doc):
                continue
            paths, forms, count, whole = [], {0: (1, 0, 0, 1, 0, 0)}, 0, True
            try:
                for o in doc[pg - 1].get_objects(max_depth=DEPTH):
                    lv = getattr(o, "level", 0)
                    up = forms.get(lv, (1, 0, 0, 1, 0, 0))
                    if o.type == R.FPDF_PAGEOBJ_FORM:
                        if lv >= DEPTH - 1:               # (pypdfium2 lists this form and does not go into it)
                            whole = False
                            break
                        forms[lv + 1] = _then(o.get_matrix().get(), up)
                        continue
                    if o.type != R.FPDF_PAGEOBJ_PATH:
                        continue
                    n = R.FPDFPath_CountSegments(o.raw)
                    if n > 20000:
                        whole = False
                        break
                    if n <= 1 or not R.FPDFPath_GetDrawMode(o.raw, ctypes.byref(fill), ctypes.byref(stroke)):
                        continue
                    filled, stroked = bool(fill.value), bool(stroke.value)
                    if filled and white(R.FPDFPageObj_GetFillColor, o.raw):
                        filled = False
                    if stroked and white(R.FPDFPageObj_GetStrokeColor, o.raw):
                        stroked = False
                    if not (filled or stroked):
                        continue
                    m = _then(o.get_matrix().get(), up)
                    mine, pts, closed = [], [], False

                    def flush():
                        if len([p for p in pts if p is not None]) >= 2:
                            mine.append((list(pts), closed, filled, stroked))
                    for i in range(n):
                        seg = R.FPDFPath_GetPathSegment(o.raw, i)
                        if not R.FPDFPathSegment_GetPoint(seg, ctypes.byref(x), ctypes.byref(y)):
                            continue
                        kind = R.FPDFPathSegment_GetType(seg)
                        if kind == R.FPDF_SEGMENT_MOVETO:
                            flush()
                            pts, closed = [], False
                        elif kind == R.FPDF_SEGMENT_BEZIERTO:
                            pts.append(None)              # no straight line to this point
                        pts.append(_apply(m, x.value, y.value))
                        if R.FPDFPathSegment_GetClose(seg):
                            closed = True
                        count += 1
                    flush()
                    if mine and lv == 0:                  # (a form's own clip is in the form's units: not judged)
                        clips = clip_boxes(R, o.raw, x, y)
                        if clips:
                            every = [q for sub in mine for q in sub[0] if q is not None]
                            if clipped_away((min(q[0] for q in every), min(q[1] for q in every),
                                             max(q[0] for q in every), max(q[1] for q in every)), clips):
                                continue
                    paths += mine
                    if count > 400000:
                        whole = False
                        break
            except Exception:
                continue
            if whole:
                out[pg] = paths
    finally:
        doc.close()
    return out


def _lines(path):
    """The straight segments of one sub-path: [((x0, y0), (x1, y1))], the closing one included."""
    pts, closed = path[0], path[1]
    out, prev, first = [], None, None
    for k, p in enumerate(pts):
        if p is None:
            prev = None                                   # the next point ends a curve: no line to it
            continue
        if first is None:
            first = p
        if prev is not None and k > 0 and pts[k - 1] is not None:
            out.append((prev, p))
        prev = p
    if closed and first is not None and prev is not None and prev != first and None not in pts:
        out.append((prev, first))
    return out


def in_box(paths, box, margin=0.0):
    """The sub-paths with a point inside the box (x0, y0, x1, y1) grown by margin."""
    x0, y0, x1, y1 = box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin
    return [p for p in paths if any(q is not None and x0 <= q[0] <= x1 and y0 <= q[1] <= y1 for q in p[0])]


# ---------------------------------------------------------------- the pads
def rectangles(paths):
    """[(x0, y0, x1, y1)]: the rectangles the paths draw with their sides along the page: a closed sub-path of four
    corners (a PDF rectangle, filled or outlined), or four separate strokes that meet corner to corner (Wurth draws
    a hatched pad as four lines). A side that runs on past its corner is no rectangle's side here: a centre line or
    a dimension's extension line crossing a pad must not cut it in two."""
    out = []
    horiz, vert = [], []
    for p in paths:
        pts = p[0]
        if None not in pts and (len(pts) == 5 and _near(pts[0], pts[4]) or len(pts) == 4 and p[1]):
            c = pts[:4]
            xs, ys = sorted(q[0] for q in c), sorted(q[1] for q in c)
            if xs[1] - xs[0] <= EDGE and xs[3] - xs[2] <= EDGE and ys[1] - ys[0] <= EDGE and ys[3] - ys[2] <= EDGE \
                    and xs[2] - xs[1] > 2 * EDGE and ys[2] - ys[1] > 2 * EDGE and \
                    all((abs(c[k][0] - c[(k + 1) % 4][0]) <= EDGE) != (abs(c[k][1] - c[(k + 1) % 4][1]) <= EDGE)
                        for k in range(4)):
                out.append(((xs[0] + xs[1]) / 2, (ys[0] + ys[1]) / 2, (xs[2] + xs[3]) / 2, (ys[2] + ys[3]) / 2))
                continue
        if not p[3]:
            continue                                      # loose sides are strokes
        for a, b in _lines(p):
            if abs(a[1] - b[1]) <= EDGE / 2 and abs(a[0] - b[0]) > 2 * EDGE:
                horiz.append((min(a[0], b[0]), max(a[0], b[0]), (a[1] + b[1]) / 2))
            elif abs(a[0] - b[0]) <= EDGE / 2 and abs(a[1] - b[1]) > 2 * EDGE:
                vert.append((min(a[1], b[1]), max(a[1], b[1]), (a[0] + b[0]) / 2))
    ups, tops = {}, {}                                    # the uprights by their x, the level sides by their y
    for k, v in enumerate(vert):
        ups.setdefault(math.floor(v[2] / EDGE), []).append((k, v))
    for h in horiz:
        tops.setdefault(math.floor(h[2] / EDGE), []).append(h)
    near = lambda index, at: [e for b in (-1, 0, 1) for e in index.get(math.floor(at / EDGE) + b, ())]
    for x0, x1, y0 in horiz:                              # a bottom side, its two uprights, and the top side
        right = [v for _, v in sorted(near(ups, x1), key=lambda e: e[0])]
        for _, (ya, yb, xl) in sorted(near(ups, x0), key=lambda e: e[0]):
            if abs(xl - x0) > EDGE or abs(ya - y0) > EDGE:
                continue
            for yc, yd, xr in right:
                if abs(xr - x1) > EDGE or abs(yc - y0) > EDGE or abs(yd - yb) > EDGE:
                    continue
                if any(abs(t0 - x0) <= EDGE and abs(t1 - x1) <= EDGE and abs(ty - yb) <= EDGE
                       for t0, t1, ty in near(tops, yb)):
                    out.append((x0, y0, x1, yb))
    uniq = []
    for q in out:
        if not any(all(abs(q[k] - u[k]) <= EDGE for k in range(4)) for u in uniq):
            uniq.append(q)
    return uniq


def _near(a, b, tol=EDGE):
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def pairs(rects):
    """Every two equal rectangles side by side on one line: [(axis, (a1, b1, a2, b2), (c, d), (p, q))] with axis 0
    when the line through both runs along x (a1 < b1 < a2 < b2 their edges along it, c < d across it), 1 along y;
    p, q the two rectangles."""
    found = []
    for i, p in enumerate(rects):
        for q in rects[i + 1:]:
            for axis in (0, 1):
                o = 1 - axis
                a, b = (p, q) if p[axis] <= q[axis] else (q, p)
                size = (a[axis + 2] - a[axis], a[o + 2] - a[o])
                tol = max(EDGE, 0.03 * max(size))
                if abs((b[axis + 2] - b[axis]) - size[0]) > tol or abs((b[o + 2] - b[o]) - size[1]) > tol:
                    continue                              # not the same size
                if abs(a[o] - b[o]) > tol or abs(a[o + 2] - b[o + 2]) > tol:
                    continue                              # not on one line
                if b[axis] - a[axis + 2] < max(2 * EDGE, 0.05 * size[0]):
                    continue                              # touching or overlapping: one shape, not two pads
                found.append((axis, (a[axis], a[axis + 2], b[axis], b[axis + 2]),
                              ((a[o] + b[o]) / 2, (a[o + 2] + b[o + 2]) / 2), (a, b)))
    return found


def not_alone(pair, rects):
    """Why the pair's two rectangles are not the whole of a two-pad land, or None: a third rectangle of their size
    in line with them or beside one of them (a land of three or more pads), or a rectangle drawn inside a pad,
    around one pad alone or across one pad alone (a paste or solder-mask opening, a terminal's outline, a second
    drawing in the same place: which of the two the dimensions measure is not told)."""
    axis, edges, across, (p, q) = pair
    o = 1 - axis
    size = (p[2] - p[0], p[3] - p[1])
    tol = max(EDGE, 0.03 * max(size))
    same = lambda r, s: all(abs(r[k] - s[k]) <= EDGE for k in range(4))
    inside = lambda r, s: all(r[k] >= s[k] - EDGE for k in (0, 1)) and all(r[k] <= s[k] + EDGE for k in (2, 3))
    across_ = lambda r, s: min(r[2], s[2]) - max(r[0], s[0]) > EDGE and min(r[3], s[3]) - max(r[1], s[1]) > EDGE
    for r in rects:
        if same(r, p) or same(r, q):
            continue
        if abs((r[2] - r[0]) - size[0]) <= tol and abs((r[3] - r[1]) - size[1]) <= tol:
            in_line = abs(r[o] - p[o]) <= tol and abs(r[o + 2] - p[o + 2]) <= tol
            beside = any(abs(r[axis] - s[axis]) <= tol and abs(r[axis + 2] - s[axis + 2]) <= tol for s in (p, q))
            if in_line or beside:
                return "the drawing shows more than two pads of this size"
        for s, other in ((p, q), (q, p)):
            if inside(r, s) or (inside(s, r) and not inside(other, r)) or (across_(r, s) and not across_(r, other)):
                return "a pad is drawn with another outline inside, around or across it"
    return None


# ---------------------------------------------------------------- the dimensions
def arrow_tips(paths):
    """[(x, y, axis, sign, length)]: the tips of the arrowheads the paths draw: a point where two short slanted lines
    of one sub-path meet at a narrow angle (the half angle 6 to 38 degrees) that opens along the page's x or y. axis:
    0 an arrow along x, 1 along y; sign: +1 when it points to larger x / y; length: of the head along its axis. A
    filled triangle, a barbed head, an open V and the outline of a double arrow all have such a point; hatching
    does not (its lines are parallel). A sub-path of more than 80 points is no arrowhead (a curve drawn as short
    lines, a plot)."""
    out = []
    for p in paths:
        if len(p[0]) > 80:
            continue
        lines = [(a, b) for a, b in _lines(p) if 1.0 <= math.hypot(b[0] - a[0], b[1] - a[1]) <= 16.0
                 and abs(a[0] - b[0]) > 0.15 and abs(a[1] - b[1]) > 0.15]
        for i, (a, b) in enumerate(lines):
            for c, d in lines[i + 1:]:
                for apex, e1, e2 in ((a, b, c), (a, b, d), (b, a, c), (b, a, d)):
                    other = d if e2 is c else c
                    if not _near(apex, e2, 0.3):
                        continue
                    u = (e1[0] - apex[0], e1[1] - apex[1])
                    v = (other[0] - apex[0], other[1] - apex[1])
                    lu, lv = math.hypot(*u), math.hypot(*v)
                    if not 0.5 <= lu / lv <= 2.0:
                        continue
                    cos = max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (lu * lv)))
                    half = math.degrees(math.acos(cos)) / 2
                    if not 6.0 <= half <= 38.0:
                        continue
                    bx, by = u[0] / lu + v[0] / lv, u[1] / lu + v[1] / lv      # the head's body lies this way
                    if abs(by) <= 0.2 * abs(bx):
                        out.append((apex[0], apex[1], 0, -1 if bx > 0 else 1, max(abs(u[0]), abs(v[0]))))
                    elif abs(bx) <= 0.2 * abs(by):
                        out.append((apex[0], apex[1], 1, -1 if by > 0 else 1, max(abs(u[1]), abs(v[1]))))
    uniq = []
    for t in out:
        if not any(_near(t, u, 0.4) and t[2:4] == u[2:4] for u in uniq):
            uniq.append(t)
    return uniq


def axis_lines(paths):
    """[(axis, at, lo, hi)]: the straight drawn lines along the page: axis 0 a line along x at y = at from lo to hi,
    axis 1 a line along y at x = at."""
    out = []
    for p in paths:
        for a, b in _lines(p):
            if abs(a[1] - b[1]) <= EDGE / 2 and abs(a[0] - b[0]) > 0.3:
                out.append((0, (a[1] + b[1]) / 2, min(a[0], b[0]), max(a[0], b[0])))
            elif abs(a[0] - b[0]) <= EDGE / 2 and abs(a[1] - b[1]) > 0.3:
                out.append((1, (a[0] + b[0]) / 2, min(a[1], b[1]), max(a[1], b[1])))
    return out


def witness(tip, lines):
    """Where the dimension that the arrow tip (x, y, axis, sign, ...) belongs to is measured from: the place along its
    axis of the line the tip points at, a drawn line across the arrow that crosses its level no farther than
    TIP_AT ahead of the tip (an extension line, or the edge of the shape itself), else the tip's own place. Makers
    draw the tip up to 2 pt short of that line (Vishay, TDK), and the line, not the tip, continues a pad's edge."""
    axis, sign = tip[2], tip[3]
    o = 1 - axis
    best = None
    for ax, at, lo, hi in lines:
        if ax != o or not lo - EDGE <= tip[o] <= hi + EDGE or hi - lo < 2.0:
            continue
        ahead = (at - tip[axis]) * sign
        if -EDGE <= ahead <= TIP_AT + 0.6 and (best is None or abs(ahead) < abs(best[0])):
            best = (ahead, at)
    return best[1] if best else tip[axis]


def measured(tips, lines):
    """The dimensions the arrowheads draw: [(axis, level, w0, w1, hull)]. A dimension is two arrow tips on one line
    (the same level across their axis, within EDGE) that point apart (arrows inside the dimension) or at each other
    (arrows outside it), with no other tip of that line between them; it is measured from w0 to w1 along the axis,
    each the line its arrow points at (witness). hull = (lo, hi): the stretch of the dimension's own line that is
    drawn (arrow shafts, the line between the tips, a leader out to its number), found from the lines on its level
    that touch one another."""
    out = []
    for axis in (0, 1):
        o = 1 - axis
        mine = sorted((t for t in tips if t[2] == axis), key=lambda t: (t[o], t[axis]))
        for i, a in enumerate(mine):
            for b in mine[i + 1:]:
                if abs(b[o] - a[o]) > EDGE:
                    break
                lo, hi = (a, b) if a[axis] <= b[axis] else (b, a)
                if hi[axis] - lo[axis] < 2 * EDGE or lo[3] == hi[3]:
                    continue
                level = (a[o] + b[o]) / 2
                if any(abs(t[o] - level) <= EDGE and lo[axis] + EDGE < t[axis] < hi[axis] - EDGE for t in mine):
                    continue
                w0, w1 = witness(lo, lines), witness(hi, lines)
                if w1 - w0 < 2 * EDGE:
                    continue
                if any(d[0] == axis and abs(d[1] - level) <= EDGE and abs(d[2] - w0) <= EDGE and abs(d[3] - w1) <= EDGE
                       for d in out):
                    continue                              # the same dimension, drawn twice
                on = sorted((l, h) for ax, at, l, h in lines if ax == axis and abs(at - level) <= 1.2)
                # (an arrow outside the dimension has its head beyond the end: its shaft starts behind the head)
                hull = [min(w0, lo[axis] - (lo[4] if lo[3] > 0 else 0.0)), max(w1, hi[axis] + (hi[4] if hi[3] < 0 else 0.0))]
                grown = True
                while grown:
                    grown = False
                    for l, h in on:
                        if l <= hull[1] + 3.0 and h >= hull[0] - 3.0 and (l < hull[0] - 0.01 or h > hull[1] + 0.01):
                            hull = [min(hull[0], l), max(hull[1], h)]
                            grown = True
                out.append((axis, level, w0, w1, tuple(hull)))
    return out


def label_of(number, dims):
    """The index in dims of the one dimension the printed number labels, or None. number: (value, token, x, y,
    turned, box) with box (x0, y0, x1, y1) around its glyphs (land_text.numbers). It labels a dimension when it stands
    on that dimension's line, no farther from it than 0.9 of its text height:
        between the two ends, its centre no farther from their middle than 0.3 of their distance (a label is set at
        the middle of its dimension; one far off it is more likely the label of a neighbour this did not read), or
        beyond one end, at the end of the line's own drawn continuation (a leader): the line ends under the number
        or no farther before it than 1.2 of the text height, and does not run on past it (a chain's next dimension
        does).
    A number that stands as near to a second dimension's line labels neither."""
    box = number[5]
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    h = (box[2] - box[0]) if number[4] else (box[3] - box[1])        # the text height: across its reading direction
    inside, outside = [], []
    for k, d in enumerate(dims):
        axis, level, w0, w1, hull = d
        o = 1 - axis
        c = (cx, cy)[axis]
        lo, hi = box[o], box[o + 2]
        off = 0.0 if lo <= level <= hi else min(abs(level - lo), abs(level - hi))
        if off > 0.9 * h:
            continue
        if w0 - 1.0 <= c <= w1 + 1.0:
            if abs(c - (w0 + w1) / 2) <= max(0.3 * (w1 - w0), 1.0):
                inside.append((off, k))
        elif off <= 0.6 * h:
            if c > w1:
                before, past, drawn = box[axis] - hull[1], hull[1] - box[axis + 2], hull[1] > w1 + 1.0
            else:
                before, past, drawn = hull[0] - box[axis + 2], box[axis] - hull[0], hull[0] < w0 - 1.0
            if drawn and before <= 1.2 * h and past <= 1.5 * h:
                outside.append((max(before, 0.0) + (c - w1 if c > w1 else w0 - c), k))
    for found, margin in ((inside, 1.5), (outside, 4.0)):
        if found:
            found.sort()
            if len(found) > 1 and found[1][0] - found[0][0] < margin and dims[found[1][1]][:4] != dims[found[0][1]][:4]:
                return None
            return found[0][1]
    return None


ROLES = ("pad length", "gap", "span", "centre distance", "pad width")
ALONG = ROLES[:4]


def role_of(dim, pair):
    """What the dimension (axis, level, w0, w1, ...) measures on the pads `pair` (pairs()): one of ROLES, or None
    when its ends are not on the pads' edges or centre lines (within ON_EDGE), or the pads are drawn too small to
    tell their edges apart (shorter, narrower or closer than LEAST)."""
    axis, edges, across = pair[:3]
    a1, b1, a2, b2 = edges
    w0, w1 = dim[2], dim[3]
    if min(b1 - a1, a2 - b1, across[1] - across[0]) < LEAST:
        return None
    at = lambda w, v: abs(w - v) <= ON_EDGE
    if dim[0] != axis:
        return "pad width" if at(w0, across[0]) and at(w1, across[1]) else None
    m1, m2 = (a1 + b1) / 2, (a2 + b2) / 2
    got = [role for role, ends in (("pad length", ((a1, b1), (a2, b2))), ("gap", ((b1, a2),)), ("span", ((a1, b2),)),
                                   ("centre distance", ((m1, m2), (a1, a2), (b1, b2))))
           if any(at(w0, e0) and at(w1, e1) for e0, e1 in ends)]
    return got[0] if len(got) == 1 else None


def reaches(dim, pair, lines):
    """True when the dimension is drawn on the pads: its line lies within the pads' own extent, or at each end a
    drawn line (an extension line) runs from the dimension's line to the pads, all but GAP of the way (makers leave
    a small gap at the shape, 1 to 5 pt). A dimension of another view whose ends only happen to line up with the
    pads' edges (a terminal as long as the pad, in the body's drawing above the land) is not on the pads."""
    axis, level = dim[0], dim[1]
    o = 1 - axis
    lo, hi = pair[2] if axis == pair[0] else (pair[1][0], pair[1][3])
    if lo - ON_EDGE <= level <= hi + ON_EDGE:
        return True
    i0, i1 = (level, lo) if level < lo else (hi, level)
    for w in dim[2:4]:
        segs = sorted((max(l, i0), min(h, i1)) for ax, at, l, h in lines
                      if ax == o and abs(at - w) <= EDGE and h > i0 and l < i1)
        covered, upto = 0.0, i0
        for l, h in segs:
            if h > upto:
                covered += h - max(l, upto)
                upto = h
        if (i1 - i0) - covered > GAP:
            return False
    return True


def _sizes(nums):
    """The sizes among the numbers printed on one dimension: not the inch twin of another of them (0.135 beside
    3.429), and not a whole number beside a number with a decimal point (the 2 of '2 places')."""
    keep = [n for n in nums if not any(o is not n and o[0] > 0 and abs(o[0] - 25.4 * n[0]) <= 0.02 * o[0] for o in nums)]
    dec = [n for n in keep if "." in n[1]]
    return dec or keep


def middle(pair):
    """(x, y) of the middle of a pair of pads (pairs())."""
    along, across = (pair[1][0] + pair[1][3]) / 2, (pair[2][0] + pair[2][1]) / 2
    return (along, across) if pair[0] == 0 else (across, along)


def read(paths, numbers, keep=None):
    """The two-pad land a drawing shows, read from its lines (paths: page_paths() of the drawing's part of the page)
    and the numbers printed on it (land_text.numbers() tuples): {"axis": 0 | 1, "pads": (a1, b1, a2, b2),
    "across": (c, d), "sizes": {role: number}} with a role (ROLES) for every dimension that stands on the pads'
    edges, reaches the pads and carries one size; or {"why": ...} when the drawing does not show that much: no two
    equal rectangular pads that printed dimensions measure (their width and two sizes along the line through them),
    a second pair of rectangles that a printed dimension measures, more pads than two, two sizes printed on one
    dimension, two different sizes for one role, or more drawn points than MOST or rectangles than MOST_RECTS
    ("unread": True with it: the drawing is there and was not read).
    keep(pair): which pairs of rectangles may be the pads at all (land_text: those that stand under the land title)."""
    busy = {"why": "the page draws more lines around the land drawing's title than this reads", "unread": True}
    if sum(len(p[0]) for p in paths) > MOST:
        return busy
    rects = rectangles(paths)
    if len(rects) > MOST_RECTS:
        return busy
    cands = [c for c in pairs(rects) if keep is None or keep(c)]
    if not cands:
        return {"why": "the land drawing's lines show no two equal rectangular pads side by side (an image, or pads "
                       "of another shape)"}
    lines = axis_lines(paths)
    dims = measured(arrow_tips(paths), lines)
    on = {}
    for n in numbers:
        k = label_of(n, dims)
        if k is not None:
            on.setdefault(k, []).append(n)
    full, some = [], []
    for pair in cands:
        sizes, seen, why = {}, set(), None
        for k, nums in on.items():
            role = role_of(dims[k], pair)
            if not role or not reaches(dims[k], pair, lines):
                continue
            seen.add(role)
            mine = _sizes(nums)
            if len({n[0] for n in mine}) > 1:
                why = why or (f"the drawing prints two sizes on one dimension ({mine[0][1]} and "
                              f"{next(n[1] for n in mine if n[0] != mine[0][0])}: its {role})")
            elif role in sizes and abs(sizes[role][0] - mine[0][0]) > 1e-9:
                why = why or f"the drawing prints two sizes for the {role} ({sizes[role][1]} and {mine[0][1]})"
            else:
                sizes.setdefault(role, mine[0])
        if not seen or any(_same_pair(pair, f) for f in some):
            continue
        some.append(pair)
        if "pad width" in seen and sum(r in seen for r in ALONG) >= 2:
            full.append((pair, sizes, why))
    if not full:
        return {"why": "the land drawing's dimensions cannot be tied to the edges of two pads (their width and two "
                       "sizes along the line through them)"}
    pair, sizes, why = full[0]
    more = not_alone(pair, rects) if len(full) == 1 else None
    if more:
        return {"why": more}
    if len(some) > 1:
        return {"why": "the drawing shows more than one pair of pads with dimensions, so it is not a plain two-pad land"}
    if why:
        return {"why": why}
    return {"axis": pair[0], "pads": pair[1], "across": pair[2], "sizes": sizes}


def _same_pair(a, b):
    return a[0] == b[0] and all(abs(x - y) <= EDGE for x, y in zip(a[1] + a[2], b[1] + b[2]))
