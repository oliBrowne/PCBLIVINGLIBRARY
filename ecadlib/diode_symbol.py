"""Which lead of a three-lead diode is the anode and which the cathode, read from the LINES of the maker's drawing where the
page prints the pin numbers on the leads and only the diode's symbol between them (Vishay's BAT54: no word ANODE or
CATHODE anywhere, so pin_text.diode_orders has nothing to read). No model, no picture: the page's vector paths.

single_diode(paths, words, part) -> {'1': 'A', '2': 'NC', '3': 'K'} or None. The page must have exactly one drawing that is
headed by this part's own name and by nothing else, and everything drawn inside that outline must be accounted for:
  - the outline: a rectangle with three small ones on its edges, one in the middle of the top and two on the bottom, each
    with one printed number in it, 1, 2 and 3 (3 on top; a drawing turned another way, or mirrored, is not read);
  - inside it one triangle, one straight bar across the triangle's point and as wide as its base, and wires: straight,
    level or upright, which are one line with two ends and no branch, through the point and the middle of the base. No
    curve, no filled dot, no other line (a hooked Schottky bar, a second diode, a resistor, a diode with a dot);
  - each end of the wire on another of the three leads: the one at the bar is the cathode, the other the anode, and the
    third, which no wire comes near, is not connected."""
import re

TOL = 0.8                    # pt: two line ends nearer than this touch


def page_paths(data, page):
    """[(points, closed, curved, filled)] of every sub-path drawn on a page (1-based), in the page's own points; None when
    the page cannot be read or has shapes inside a form (their places are the form's)."""
    import ctypes
    import pypdfium2 as pdfium
    import pypdfium2.raw as R
    out = []
    for o in pdfium.PdfDocument(data)[page - 1].get_objects(max_depth=4):
        if o.type != R.FPDF_PAGEOBJ_PATH:
            continue
        if getattr(o, "container", None) is not None:
            return None
        m, fill, stroke, subs = o.get_matrix(), ctypes.c_int(), ctypes.c_int(), []
        if not R.FPDFPath_GetDrawMode(o.raw, fill, stroke):
            return None
        for i in range(R.FPDFPath_CountSegments(o.raw)):
            s, x, y = R.FPDFPath_GetPathSegment(o.raw, i), ctypes.c_float(), ctypes.c_float()
            if not R.FPDFPathSegment_GetPoint(s, x, y):
                return None
            kind = R.FPDFPathSegment_GetType(s)
            if kind == R.FPDF_SEGMENT_MOVETO or not subs:
                subs.append([[], False, False])
            subs[-1][0].append(tuple(m.on_point(x.value, y.value)))
            subs[-1][1] |= bool(R.FPDFPathSegment_GetClose(s))
            subs[-1][2] |= kind == R.FPDF_SEGMENT_BEZIERTO
        out += [(p, c, b, bool(fill.value)) for p, c, b in subs if len(p) > 1]
    return out


def _near(a, b):
    return abs(a[0] - b[0]) <= TOL and abs(a[1] - b[1]) <= TOL


def _rect(path):
    """(left, bottom, right, top) of an upright rectangle's path, else None."""
    pts, closed, curved, _ = path
    pts = pts[:-1] if len(pts) == 5 and _near(pts[0], pts[-1]) else pts
    if curved or len(pts) != 4 or not (closed or len(path[0]) == 5):
        return None
    l, r = min(x for x, _ in pts), max(x for x, _ in pts)
    b, t = min(y for _, y in pts), max(y for _, y in pts)
    corners = [(l, b), (l, t), (r, t), (r, b)]
    return (l, b, r, t) if r - l > 4 and t - b > 4 and all(any(_near(c, p) for p in pts) for c in corners) else None


def _outlines(paths, words):
    """[(body, {number: lead's rectangle})] of the three-lead outlines whose leads carry 1, 2 (below) and 3 (above)."""
    rects, out = [], []
    for r in map(_rect, paths):
        if r and not any(_near(r[:2], q[:2]) and _near(r[2:], q[2:]) for q in rects):
            rects.append(r)
    for body in rects if len(rects) <= 600 else ():
        l, b, r, t = body
        leads = [q for q in rects if q[2] - q[0] < 0.3 * (r - l) and q[0] >= l - TOL and q[2] <= r + TOL
                 and (abs(q[1] - t) <= TOL or abs(q[3] - b) <= TOL)]
        said = [[w[0] for w in words if q[0] <= w[1] <= q[2] and q[1] <= w[2] <= q[3]] for q in leads]
        if len(leads) != 3 or sorted(said) != [["1"], ["2"], ["3"]]:
            continue
        at = {w[0]: q for w, q in zip(said, leads)}
        mid = lambda q: (q[0] + q[2]) / 2
        if abs(at["3"][1] - t) <= TOL and all(abs(at[n][3] - b) <= TOL for n in "12") and \
                mid(at["1"]) < mid(at["3"]) - 5 and mid(at["2"]) > mid(at["3"]) + 5 and abs(mid(at["3"]) - (l + r) / 2) <= 0.1 * (r - l):
            out.append((body, at))
    return out


def _wire(segments):
    """The points of the one unbranched line that these level and upright pieces make, end to end, else None."""
    left = [s for s in segments]
    if not left:
        return None
    line = list(left.pop(0))
    while left:
        k = next((i for i, s in enumerate(left) for e in s if _near(e, line[-1]) or _near(e, line[0])), None)
        if k is None:
            return None
        a, b = left.pop(k)
        if _near(a, line[-1]) or _near(b, line[-1]):
            line.append(b if _near(a, line[-1]) else a)
        else:
            line.insert(0, b if _near(a, line[0]) else a)
    # it may touch itself nowhere: no end on another piece, no corner met twice
    pieces = list(zip(line, line[1:]))
    for i, (a, b) in enumerate(pieces):
        for c, d in pieces[i + 2:]:
            if min(a[0], b[0]) - TOL <= max(c[0], d[0]) and min(c[0], d[0]) <= max(a[0], b[0]) + TOL \
                    and min(a[1], b[1]) - TOL <= max(c[1], d[1]) and min(c[1], d[1]) <= max(a[1], b[1]) + TOL:
                return None
    return line


def _along(line, p):
    """How far along the line a point on it stands, None when it stands off it."""
    run = 0.0
    for a, b in zip(line, line[1:]):
        size = abs(a[0] - b[0]) + abs(a[1] - b[1])
        if min(a[0], b[0]) - TOL <= p[0] <= max(a[0], b[0]) + TOL and min(a[1], b[1]) - TOL <= p[1] <= max(a[1], b[1]) + TOL:
            return run + abs(p[0] - a[0]) + abs(p[1] - a[1])
        run += size
    return None


def _inside(paths, body, leads):
    """The pins of the one diode drawn in an outline, or None (see the module doc)."""
    l, b, r, t = body
    triangles, segments = [], []
    for path in paths:
        pts, _, curved, filled = path
        if _rect(path) in (body, *leads.values()):
            continue
        xs, ys = [x for x, _ in pts], [y for _, y in pts]
        if max(xs) < l - TOL or min(xs) > r + TOL or max(ys) < b - TOL or min(ys) > t + TOL:
            continue
        if _rect(path) and any(_near(_rect(path)[:2], q[:2]) and _near(_rect(path)[2:], q[2:]) for q in (body, *leads.values())):
            continue                                   # (the same rectangle drawn twice)
        if curved or min(xs) < l - TOL or max(xs) > r + TOL or min(ys) < b - TOL or max(ys) > t + TOL:
            return None
        corners = pts[:-1] if len(pts) == 4 and _near(pts[0], pts[-1]) else pts
        if len(corners) == 3 and (path[1] or len(pts) == 4):
            triangles.append(corners)
        elif filled or path[1]:
            return None
        else:
            segments += list(zip(pts, pts[1:]))
    if len(triangles) != 1 or any(abs(p[0] - q[0]) > TOL and abs(p[1] - q[1]) > TOL for p, q in segments):
        return None
    tri = triangles[0]
    for k in range(3):                                 # the point, and the base's two ends level or upright across from it
        tip, p, q = tri[k], tri[(k + 1) % 3], tri[(k + 2) % 3]
        for ax in (0, 1):                              # the axis the base runs along
            size, mid = abs(p[ax] - q[ax]), (p[ax] + q[ax]) / 2
            if size > 4 and abs(p[1 - ax] - q[1 - ax]) <= TOL and abs(tip[ax] - mid) <= TOL and abs(tip[1 - ax] - p[1 - ax]) > 0.5 * size:
                bars = [s for s in segments if abs(s[0][1 - ax] - tip[1 - ax]) <= TOL and abs(s[1][1 - ax] - tip[1 - ax]) <= TOL
                        and abs((s[0][ax] + s[1][ax]) / 2 - mid) <= TOL and abs(abs(s[0][ax] - s[1][ax]) - size) <= 0.2 * size]
                if len(bars) != 1:
                    return None
                line = _wire([s for s in segments if s is not bars[0]])
                base = (mid, p[1 - ax]) if ax == 0 else (p[1 - ax], mid)
                if not line or _along(line, tip) is None or _along(line, base) is None:
                    return None
                ends = [line[0], line[-1]] if _along(line, tip) < _along(line, base) else [line[-1], line[0]]
                on = lambda e: [n for n, z in leads.items() if z[0] < e[0] < z[2] and min(abs(e[1] - z[1]), abs(e[1] - z[3])) <= TOL]
                cathode, anode = on(ends[0]), on(ends[1])
                if len(cathode) != 1 or len(anode) != 1 or cathode == anode:
                    return None
                return {n: "K" if [n] == cathode else "A" if [n] == anode else "NC" for n in "123"}
    return None


def _headed(words, body, leads, part):
    """The line of text right over the lone lead is this part's own name, whole: 'BAT54' for BAT54-E3-08, never for a
    BAT54C, whose number goes on in a letter."""
    from . import pin_drawing as PD
    top, mid = leads["3"][3], (leads["3"][0] + leads["3"][2]) / 2
    over = [ln for ln in PD._lines(words) if 0 < ln[3] - top <= 30 and ln[1] <= body[2] and ln[2] >= body[0]]
    if len(over) != 1 or abs((over[0][1] + over[0][2]) / 2 - mid) > 6:
        return False
    name, own = over[0][0].strip().upper(), _plain(part)
    return bool(re.fullmatch(r"[A-Z0-9]{4,}", name)) and own.startswith(name) and bool(_ORDERED.fullmatch(own[len(name):]))


# what may follow the device's name in the number: nothing, or Vishay's grade and reel ('-E3-08', '-HE3_A-08'). '-04' alone
# is another device (BAS40-04: two diodes in series)
_ORDERED = re.compile(r"(?:-H?[EGM]3(?:_[A-Z])?-(?:08|18))?")


def _plain(text):
    return re.sub("[\u2010-\u2015\u2212\ufe58\ufe63\uff0d\u00ad\ufffe\x02]", "-", str(text or "")).strip().upper()


def _sister(texts, part):
    """Does the PDF print the name with the number's next hyphen group as a device of its own ('BAS40-04', 'BAS40 -04')?"""
    m = re.match(r"([A-Z0-9]+)-([A-Z0-9]+)", _plain(part))
    return bool(m) and any(re.search(rf"(?<![A-Z0-9]){m.group(1)}\s*-\s*{m.group(2)}(?![A-Z0-9_]|\s?-\s?\d)", _plain(t)) for t in texts)


def single_diode(paths, words, part):
    if not paths:
        return None
    own = [(body, leads) for body, leads in _outlines(paths, words) if _headed(words, body, leads, part)]
    return _inside(paths, *own[0]) if len(own) == 1 else None


def check(data, pins, part, package=()):
    """The symbol's three pins against the drawing -> 'agreed', or None (it settles nothing else)."""
    from . import pin_drawing as PD, pin_text as PT
    from .plain_diode import turned_version
    role = {"A": "A", "ANODE": "A", "K": "K", "CATHODE": "K", "NC": "NC", "N.C.": "NC", "NO CONNECTION": "NC", "NOT CONNECTED": "NC"}
    want = {str(n).strip(): role.get(" ".join(str(nm or "").upper().split())) for n, nm in pins or ()}
    if len(pins or ()) != 3 or set(want) != {"1", "2", "3"} or sorted(x or "" for x in want.values()) != ["A", "K", "NC"]:
        return None
    got = []
    for page in range(1, min(len(PT.page_texts(data)), 3) + 1):
        words = PD.page_words(data, page)
        if {"1", "2", "3"} <= {w[0] for w in words}:
            said = single_diode(page_paths(data, page), words, part)
            got += [(page, said)] if said else []
    if len(got) != 1 or got[0][1] != want or _sister(PT.page_texts(data).values(), part) or PT._named_doubt(PT.page_texts(data), got[0][0], package, 3) \
            or turned_version("\n".join(map(str, PT.page_texts(data).values()))):
        return None
    return {"status": "agreed", "page": got[0][0], "pins": 3, "where": f"diode drawn between the numbered leads under {part}'s name"}
