"""A two-pad land whose pads have one round cut-out about the land's centre (Wuerth WE-TPC: two 5.3 x 2 mm pads with 'R 1,8'
cut out of both, 744043100, 2026-12-23). The read gives the two rectangles; plain ones would put copper under the core.

The cut is taken from the datasheet's own drawing, never from the read: the two pad outlines must stand on the page as closed
outlines at one scale, in the size and place the read gives, and every point of them must lie on a corner of its rectangle or on
one circle about the middle of the two; the radius must be printed there, once. Else nothing is cut and the part waits as before
(drawing_check: a printed radius no plain pad has). Pads cut here are known again by their shape (cut_of), so that the look at
the drawing is compared with the copper that is really in the file. A read that gives the cut pads itself (a pad table of polygons)
is held to the same drawing (table_drawn)."""
import math
import re

FIT = 0.03                   # mm: a corner or a point of the arc in the drawing against the printed sizes
STEP = math.radians(20)      # the drawn arc has a point at least every so many degrees
MARK = re.compile(r"^\s*R\s*\.?\s*(\d+(?:[.,]\d+)?|[.,]\d+)\s*$")
SILK = re.compile(r"\(fp_line \(start (-?[\d.]+) (-?[\d.]+)\) \(end (-?[\d.]+) (-?[\d.]+)\)(?= \(stroke \(width 0\.12\))")
_end = lambda x, inner: f"{math.copysign(min(abs(float(x)), max(inner - 0.26, 0)), float(x)):.4f}".rstrip("0").rstrip(".")
_num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0


def bite(pts, size, at):
    """The radius of the circle about (0, 0) that is cut out of the inner side of a pad of size (along x, across) centred on
    (at, 0), when the outline pts (mm) is that and nothing else: its four corners, and points of the circle from one crossing
    with the inner side to the other. None for any other outline."""
    (along, across), side = size, math.copysign(1, at)
    inner, outer, half = abs(at) - along / 2, abs(at) + along / 2, across / 2
    pts = [(u * side, v) for u, v in pts]
    near = lambda p, q: math.hypot(p[0] - q[0], p[1] - q[1]) <= FIT
    pts = [p for i, p in enumerate(pts) if not near(p, pts[i - 1])]
    corners = [(inner, -half), (inner, half), (outer, half), (outer, -half)]
    if inner <= 0 or not all(sum(near(p, c) for p in pts) == 1 for c in corners):
        return None
    k = next(i for i, p in enumerate(pts) if near(p, corners[2]))      # once round, starting at an outer corner: outer, outer,
    ring = pts[k:] + pts[:k]                                          # inner, the arc, inner (or the other way about)
    if near(ring[-1], corners[3]):
        ring = [ring[0]] + ring[:0:-1]
    if len(ring) < 8 or not (near(ring[1], corners[3]) and near(ring[2], corners[0]) and near(ring[-1], corners[1])):
        return None
    arc = ring[3:-1]
    r = sum(math.hypot(*p) for p in arc) / len(arc)
    if any(abs(math.hypot(*p) - r) > FIT for p in arc) or not inner + 2 * FIT < r < outer - 2 * FIT or r >= math.hypot(inner, half):
        return None
    end = math.acos(inner / r)
    turns = [math.atan2(p[1], p[0]) for p in arc]
    if any(not 0 < b - a <= STEP for a, b in zip(turns, turns[1:])) or r * abs(turns[0] + end) > 2 * FIT or r * abs(turns[-1] - end) > 2 * FIT:
        return None
    return r


def loops(paths):
    """The closed outlines of a page's drawn paths: a path that ends where it began, or open pieces in any order, at whose every
    end just one other piece goes on. Where three such lines meet it is not told which two belong, and there is no outline; one
    with a curve in it is left out as well: a curve's points are not on the line."""
    out, open_ = [], {}
    place = lambda p: (round(p[0] * 20), round(p[1] * 20))      # 0.05 of a point: ends that meet are the same number in the file
    for path in paths:
        pts, closed = list(path[0]), path[1]
        if None in pts or len(pts) < 2 or path[4:]:
            continue
        if closed or len(pts) > 3 and place(pts[0]) == place(pts[-1]):
            out.append(pts[:-1] if place(pts[0]) == place(pts[-1]) else pts)
        elif place(pts[0]) != place(pts[-1]):
            key = tuple(map(place, pts))              # (a line drawn twice is one line)
            open_[min(key, key[::-1])] = pts
    while True:                                       # a line with an end that touches nothing (a hatch, a cross) is in no outline
        ends = {}
        for k, pts in open_.items():
            for p in (pts[0], pts[-1]):
                ends.setdefault(place(p), []).append(k)
        loose = {ks[0] for ks in ends.values() if len(ks) == 1}
        if not loose:
            break
        open_ = {k: v for k, v in open_.items() if k not in loose}
    left = {k for k, pts in open_.items() if all(len(ends[place(p)]) == 2 for p in (pts[0], pts[-1]))}
    while left:
        k = left.pop()
        ring, first = list(open_[k]), place(open_[k][0])
        while place(ring[-1]) != first:
            k = next((q for q in ends[place(ring[-1])] if q in left), None)
            if k is None:
                break
            left.discard(k)
            pts = open_[k]
            ring += (pts if place(pts[0]) == place(ring[-1]) else pts[::-1])[1:]
        else:
            if len(ring) > 3:
                out.append(ring[:-1])
    return out


def _near(a, b):
    """How near the line from a to b comes to (0, 0)."""
    u, v = b[0] - a[0], b[1] - a[1]
    t = max(0, min(1, -(a[0] * u + a[1] * v) / (u * u + v * v or 1)))
    return math.hypot(a[0] + t * u, a[1] + t * v)


def _box(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def drawn(paths, runs, size, at):
    """The printed radius of the one cut-out drawn on a page in both pads of this land (size, at: bite), or None."""
    along, across = size
    found = []
    for pts in loops(paths):
        x0, y0, x1, y1 = _box(pts)
        for turned in (False, True):
            w, h = (y1 - y0, x1 - x0) if turned else (x1 - x0, y1 - y0)
            k = (w + h) / (along + across)            # points on the page to a mm
            if k > 0 and abs(w - along * k) <= FIT * k and abs(h - across * k) <= FIT * k and min(w, h) >= 5:
                found.append((turned, k, pts, (x0 + x1) / 2, (y0 + y1) / 2))
    if len(found) != 2:                               # a second drawing of the same pads (a stencil, a plain one): a person looks
        return None
    a, b = found
    k, cx, cy = (a[1] + b[1]) / 2, (a[3] + b[3]) / 2, (a[4] + b[4]) / 2
    apart, off = abs(a[3] - b[3]) / k, abs(a[4] - b[4]) / k
    if a[0]:
        apart, off = off, apart
    if a[0] != b[0] or abs(a[1] / b[1] - 1) > 0.02 or abs(apart - 2 * at) > FIT or off > FIT:
        return None
    got = []
    for turned, _, pts, x, y in (a, b):
        mm = [((q - cy) / k, (p - cx) / k) if turned else ((p - cx) / k, (q - cy) / k) for p, q in pts]
        got.append(bite(mm, size, math.copysign(at, y - cy if turned else x - cx)))
    if None in got:
        return None
    reach = k * (at + along / 2 + across / 2)
    said = {float(m[1].replace(",", ".")) for r in runs if abs(r[0] - cx) <= reach and abs(r[1] - cy) <= reach
            for m in [MARK.match(str(r[2]))] if m}
    if len(said) != 1 or any(abs(r - next(iter(said))) > FIT for r in got):
        return None
    return said.pop()


def printed(data, spec, pages):
    """(radius, page) of the cut-out the datasheet draws in both pads of this read's two-pad land, or None."""
    land = (spec or {}).get("land") or {}
    size, at = (land.get("pad_length"), land.get("pad_width")), land.get("pad_center")
    if not data or not pages or spec.get("pin_count") != 2 or spec.get("exposed_pad") or spec.get("tab") or not all(map(_num, (*size, at))) \
            or any(land.get(k) for k in ("pin1_length", "pin1_width", "pad_center_y")):
        return None
    return _on_page(data, pages, size, at)


def _on_page(data, pages, size, at):
    """(radius, page) of the one land with a cut-out these pages draw in this size and place (drawn), or None."""
    from . import land_drawing as LD, land_text as LT
    paths = LD.page_paths(data, list(pages))
    if any(p not in paths for p in pages):            # a page that could not be read whole may hold another drawing
        return None
    runs = LT.placed_runs(data)
    got = [(r, p) for p in sorted(paths) for r in [drawn(paths[p], runs.get(p) or [], size, at)] if r]
    return got[0] if len(got) == 1 else None


def table_cut(spec):
    """(size, at, radius) of a read's own pad table that is two numbered polygon pads with the cut-out already in them, as
    bite takes them, or None for any other table."""
    from . import footprint_adv as FA
    if not isinstance((spec or {}).get("pad_table"), dict):
        return None
    try:
        pads = FA.table_layout({"pad_table": dict(spec["pad_table"], body=None)})[0]
    except (KeyError, TypeError, ValueError, AttributeError, ZeroDivisionError, RecursionError):
        return None                                   # does not build: there is nothing to compare
    if len(pads) != 2 or any(p.get("kind") != "smd" or not p.get("poly") or p.get("rot") or not str(p.get("num") or "").strip() for p in pads):
        return None
    boxes = [_box(p["poly"]) for p in pads]
    cx, cy = ((min(b[i] for b in boxes) + max(b[i + 2] for b in boxes)) / 2 for i in (0, 1))
    mid = [((b[0] + b[2]) / 2 - cx, (b[1] + b[3]) / 2 - cy) for b in boxes]
    turned = abs(mid[0][1]) > abs(mid[0][0])
    got = []
    for p, b, m in zip(pads, boxes, mid):
        w, h = b[2] - b[0], b[3] - b[1]
        size, at, off = ((h, w), m[1], m[0]) if turned else ((w, h), m[0], m[1])
        r = abs(off) <= .002 and bite([(y - cy, x - cx) if turned else (x - cx, y - cy) for x, y in p["poly"]], size, at)
        if not r:
            return None
        got.append((size, abs(at), r))
    (s1, a1, r1), (s2, a2, r2) = got
    return got[0] if max(abs(s1[0] - s2[0]), abs(s1[1] - s2[1]), abs(a1 - a2), abs(r1 - r2)) <= .002 else None


def table_drawn(data, spec, pages):
    """Is the cut-out of a read's own pad table (table_cut) the one the datasheet draws and prints the radius of? The second
    read is asked for each pad's place, width and height and no more, so it gives such a pad as the rectangle round it;
    the cut itself is then proved by the PDF's lines, never by a read (744042100, 2026-12-24)."""
    cut = table_cut(spec)
    got = cut and data and pages and _on_page(data, pages, *cut[:2])
    return bool(got) and abs(got[0] - cut[2]) <= FIT


def outline(size, at, r):
    """The outline (mm, about the land's centre) of a pad with the circle of radius r cut out of its inner side."""
    (along, across), side = size, math.copysign(1, at)
    inner, outer, half = abs(at) - along / 2, abs(at) + along / 2, across / 2
    end = math.acos(inner / r)
    n = math.ceil(2 * end / math.radians(5))
    arc = [(r * math.cos(t), r * math.sin(t)) for t in (-end + 2 * end * i / n for i in range(n + 1))]
    return [(side * u, v) for u, v in [(outer, half), (outer, -half), (inner, -half), *arc, (inner, half)]]


def cut(text, r):
    """The .kicad_mod text with the circle of radius r cut out of its two plain pads; None when they are not two plain SMD
    pads either side of the centre, or the result is not known again (cut_of)."""
    from . import footprint_adv as FA, footprint_check as FC, sexpr as SX
    pads = FC._pad_rects(SX.parse(text))
    lines = [ln for ln in text.split("\n") if ln.startswith("  (pad ")]
    if len(pads) != 2 or len(lines) != 2 or any(p["shape"] not in ("rect", "roundrect") or p["kind"] != "smd" or p["rot"] or abs(p["y"]) > 1e-6
                                                or not {"F.Cu", "F.Mask", "F.Paste"} == set(p["layers"]) for p in pads):
        return None
    for p, ln in zip(pads, lines):
        size = (p["w"], p["h"])
        inner = abs(p["x"]) - p["w"] / 2
        if not 0 < inner < r < inner + p["w"]:
            return None
        poly = [(round(u, 4), round(v, 4)) for u, v in outline(size, p["x"], r)]
        neck = inner + p["w"] - r                     # the copper left beside the circle: the anchor stands in its middle
        at = math.copysign(r + neck / 2, p["x"])
        new = FA.pad_sexpr({"num": p["num"], "kind": "smd", "shape": "custom", "x": at, "y": 0.0, "paste": "full", "poly": poly,
                            "anchor": (round(at, 4), 0.0, round(max(0.05, min(0.8 * neck, 1.0)), 3))})
        text = text.replace(ln, new, 1)
        # the pads are now sharp-cornered: the body lines in the gap end 0.2 mm (KLC F5.1) and half their pen before them
        text = SILK.sub(lambda m: m[0] if m[2] != m[4] or abs(float(m[1])) >= abs(p["x"]) or float(m[1]) != -float(m[3]) else
                        f"(fp_line (start {_end(m[1], inner)} {m[2]}) (end {_end(m[3], inner)} {m[4]})", text)
    got = cut_of(text)
    return text if got is not None and abs(got - r) <= 0.002 else None


def cut_of(text):
    """The radius cut out of both pads of a .kicad_mod about the land's centre, when it has two pads and they are that shape."""
    from . import footprint_check as FC, sexpr as SX
    pads = FC._pad_rects(SX.parse(text))
    if len(pads) != 2 or any(p["shape"] != "custom" or p["kind"] != "smd" or len(p["polys"] or ()) != 2 for p in pads) \
            or abs(pads[0]["w"] - pads[1]["w"]) > .002 or abs(pads[0]["h"] - pads[1]["h"]) > .002:
        return None
    cx, cy = ((pads[0][a] + pads[1][a]) / 2 for a in "xy")
    turned = abs(pads[0]["y"] - pads[1]["y"]) > abs(pads[0]["x"] - pads[1]["x"])
    if abs(pads[0]["x" if turned else "y"] - pads[1]["x" if turned else "y"]) > .002:
        return None
    got = []
    for p in pads:
        anchor, copper = p["polys"]
        if not all(FC._point_in_poly(x, y, copper) for x, y in anchor):
            return None                               # the anchor is copper too: it must not fill the cut again
        mm = [(y - cy, x - cx) if turned else (x - cx, y - cy) for x, y in copper]
        size = (p["h"], p["w"]) if turned else (p["w"], p["h"])
        r = bite(mm, size, p["y"] - cy if turned else p["x"] - cx)
        rim = [(x - cx, y - cy) for x, y in anchor]    # (a square anchor's side may cross the arc between two such corners)
        if r and min(_near(a, b) for a, b in zip(rim, rim[1:] + rim[:1])) < r - FIT:
            return None
        got.append(r)
    return None if None in got or abs(got[0] - got[1]) > .002 else round(sum(got) / 2, 3)
