"""Is this copper the one the maker's drawing prints? One comparer for every footprint, wherever its pads came from.

Two reads of a datasheet that make the same mistake agree with each other, and a KiCad footprint matched by its name was
never held against the maker's drawing at all (stress test 2026-12-22: 34 of 98 wrong lands released the first way). So a
separate look at the drawing, told nothing of what was read or built, copies each printed number *and what it measures*
(SCHEMA), and `check` compares the finished pads with that:

- a printed land dimension the pads do not have is a difference;
- the printed dimensions together must fix every pad's size and place (`_solved`): a number that merely occurs somewhere
  in the drawing proves nothing, and what no printed dimension fixes is named as unproven.

What is taken from the footprint itself, not from the drawing: that it is drawn symmetrically about its middle where its
own pads are, that evenly spaced pads in a row have one pitch, and that pads of one size have one size in the drawing.
Which number sits on which pad is a question of its own: `numbers`."""
import re

TOL, TOL_IN = 0.015, 0.02   # mm between a printed pad size and the pads: roundings, of a drawing in mm / in inches
PLACE = 0.015         # mm more before a distance between pads is called another (it carries the rounding of both); never to prove one
NARROW = 0.12         # mm: a size printed as a range this narrow ("7.15 - 7.25") means its middle
SAME = 0.012          # mm: two pads in one row / of one size
LAND_KINDS = {
    "pad_size": "one pad's own extent along this axis",
    "pitch": "between the centres of two neighbouring pads of one row",
    "row_length": "between the centres of the first and the last pad of one row",
    "centres": "between the centres of two pads or two opposite rows (not neighbours in a row)",
    "outer": "from the outer edge of a pad or row to the outer edge of the opposite one (overall size of the land)",
    "inner": "the gap between the facing edges of two opposite pads or rows",
    "half_centres": "from the land's centre line to the centre of a pad or row",
    "edge_to_centre": "from an edge of a pad to the centre of another pad or of the land",
    "gap": "the clear space between two neighbouring pads of one row",
    "exposed_size": "the exposed / thermal pad's or tab's own extent along this axis",
    "hole": "a drilled hole's diameter",
}
LEAD_KINDS = {
    "lead_width": "one lead's or terminal's width",
    "lead_length": "the part of one lead or terminal that sits on the board",
    "lead_pitch": "between two neighbouring leads",
    "lead_span": "overall, from lead tip to lead tip",
    "body": "the body's own extent",
    "exposed_size": LAND_KINDS["exposed_size"],
    "lead_row_length": "between the centres of the first and the last lead of one row",
}


class _Forms:
    """One axis of a footprint as unknowns (each distinct column's place, each distinct pad size) and the linear
    equations that hold between them; `add` takes a measured one."""

    def __init__(self, pads, ax):
        self.pads = pads
        self.c = _levels([p["c"][ax] for p in pads])
        self.s = _levels([p["s"][ax] for p in pads])
        self.ax, self.n, self.rows = ax, len(self.c) + len(self.s), []
        cs = self.c
        self.even = all(abs(a + b - cs[0] - cs[-1]) <= 2 * SAME for a, b in zip(cs, reversed(cs)))
        if self.even:
            for i in range((len(cs) + 1) // 2):       # symmetric about its middle, which is the origin
                self._eq({i: 1, len(cs) - 1 - i: 1} if i != len(cs) - 1 - i else {i: 1})
        rows = self.lines()
        mid = [] if self.even else [r for r in rows if abs(r[0] + r[-1]) <= 2 * SAME]
        for r in mid:                                 # a land with pads of two sizes: its rows still stand about one middle
            self._eq({self.col(r[0]): 1, self.col(r[-1]): 1})
        if not self.even and not mid:
            self._eq({0: 1})
        self.even = self.even or bool(mid)
        for row in rows:                              # one pitch, also where a pin is left out
            steps = [b - a for a, b in zip(row, row[1:])]
            times = [round(d / min(steps)) for d in steps]
            if len(row) > 2 and all(k <= 8 and abs(d - k * min(steps)) <= 2 * SAME for d, k in zip(steps, times)):
                ix = [self.col(x) for x in row]
                for i in range(len(steps) - 1):       # step i / its count == the next one's
                    v = {}
                    for j, sign in ((i, 1), (i + 1, -1)):
                        v[ix[j + 1]] = v.get(ix[j + 1], 0) + sign / times[j]
                        v[ix[j]] = v.get(ix[j], 0) - sign / times[j]
                    self._eq(v)

    def lines(self):
        """The pads' places along this axis, row by row (a row: pads with one place on the other axis)."""
        out = {}
        for p in self.pads:
            if not p["ep"]:
                out.setdefault(round(p["c"][1 - self.ax] / (2 * SAME)), set()).add(self.c[self.col(p["c"][self.ax])])
        return [sorted(v) for v in out.values() if len(v) > 1]

    def col(self, x):
        return min(range(len(self.c)), key=lambda i: abs(self.c[i] - x))

    def size(self, w):
        return len(self.c) + min(range(len(self.s)), key=lambda i: abs(self.s[i] - w))

    def _eq(self, plus, minus=None):
        v = [0.0] * self.n
        for i, k in plus.items():
            v[i] += k
        for i, k in (minus or {}).items():
            v[i] -= k
        self.rows.append(v)

    def forms(self, kind):
        """[(value, equation)] every measure of this kind the pads have along this axis."""
        ax, out = self.ax, []
        if kind in ("pad_size", "exposed_size"):
            for p in self.pads:
                if p["ep"] == (kind == "exposed_size"):
                    out.append((p["s"][ax], ({self.size(p["s"][ax]): 1}, None)))
        elif kind in ("pitch", "row_length"):
            for row in self._rows_of_pads():
                for a, b in [(row[0], row[-1])] if kind == "row_length" else zip(row, row[1:]):
                    out.append(self._pair(a, b, b["c"][ax] - a["c"][ax], 0))
        elif kind in ("centres", "outer", "inner", "gap"):
            for i, a in enumerate(self.pads):
                for b in self.pads[i + 1:]:
                    lo, hi = (a, b) if a["c"][ax] <= b["c"][ax] else (b, a)
                    d = hi["c"][ax] - lo["c"][ax]
                    if d > SAME:
                        out.append(self._pair(lo, hi, d, {"centres": 0, "inner": 1, "gap": 1, "outer": -1}[kind]))
            if kind == "outer":                       # a single row's or pad's own overall extent across the row
                out += [(p["s"][ax], ({self.size(p["s"][ax]): 1}, None)) for p in self.pads
                        if len(self.c) == 1 and not p["ep"]]
        elif kind == "half_centres" and self.even:    # (the origin is the middle only of a land symmetric about it)
            out = [(abs(p["c"][ax]), ({self.col(p["c"][ax]): 1 if p["c"][ax] > 0 else -1}, None)) for p in self.pads]
        elif kind == "edge_to_centre":
            for a in self.pads:
                for side in (-1, 1):
                    x, e = a["c"][ax] + side * a["s"][ax] / 2, {self.col(a["c"][ax]): 1, self.size(a["s"][ax]): side / 2}
                    if self.even:
                        out.append((abs(x), ({k: v if x > 0 else -v for k, v in e.items()}, None)))
                    for b in self.pads:
                        if b is not a and self.col(b["c"][ax]) != self.col(a["c"][ax]):
                            k = {self.col(b["c"][ax]): 1}
                            out.append((abs(x - b["c"][ax]), (e, k) if x > b["c"][ax] else (k, e)))
        return [f for f in out if f[0] > 0]

    def _rows_of_pads(self):
        rows = {}
        for p in self.pads:
            if not p["ep"]:
                rows.setdefault(round(p["c"][1 - self.ax] / (2 * SAME)), []).append(p)
        return [sorted(r, key=lambda p: p["c"][self.ax]) for r in rows.values() if len(r) > 1]

    def _pair(self, lo, hi, d, edge):
        ax, v = self.ax, {}
        v[self.col(hi["c"][ax])] = 1
        minus = {self.col(lo["c"][ax]): 1}
        if edge:
            for p in (lo, hi):
                (minus if edge > 0 else v)[self.size(p["s"][ax])] = (minus if edge > 0 else v).get(self.size(p["s"][ax]), 0) + .5
            d -= edge * (lo["s"][ax] + hi["s"][ax]) / 2
        return d, (v, minus)

    def add(self, kind, value, tol=TOL):
        """Take a printed measure: None when the pads have none like it, else whether it says one thing only. A value
        two different measures of this kind share says neither."""
        near = [f for f in self.forms(kind) if abs(f[0] - value) <= tol + 1e-9]
        if not near:
            return None
        new = []
        for _, (plus, minus) in near:
            before = len(self.rows)
            self._eq(plus, minus)
            v = self.rows.pop() if len(self.rows) > before else None
            if not any(_rank(self.rows + new + [v]) == _rank(self.rows + new) for _ in (0,)):
                new.append(v)
        if len(new) > 1:
            return False
        self.rows += new
        return True

    def free(self):
        """What no equation fixes: "pad size 0.3" / "place 1.95"."""
        r, out = _rank(self.rows), []
        for i in range(self.n):
            v = [0.0] * self.n
            v[i] = 1
            if _rank(self.rows + [v]) > r:
                out.append(f"pad size {self.s[i - len(self.c)]:g}" if i >= len(self.c) else f"pad place {self.c[i]:g}")
        return out


def _levels(xs):
    out = []
    for x in sorted(xs):
        if not out or x - out[-1][-1] > SAME:
            out.append([x])
        else:
            out[-1].append(x)
    return [sum(g) / len(g) for g in out]


def _rank(rows):
    m, r = [list(v) for v in rows], 0
    for c in range(len(m[0]) if m else 0):
        p = max(range(r, len(m)), key=lambda i: abs(m[i][c]), default=None)
        if p is None or abs(m[p][c]) < 1e-7:
            continue
        m[r], m[p] = m[p], m[r]
        for i in range(r + 1, len(m)):
            k = m[i][c] / m[r][c]
            if k:
                m[i] = [a - k * b for a, b in zip(m[i], m[r])]
        r += 1
        if r == len(m):
            break
    return r


def _odd_pads(text):
    """The places of a .kicad_mod's pads that are no plain rectangle, oval or circle standing square to the axes."""
    from . import footprint_check as FC, sexpr as SX
    tree, out = SX.parse(text), []
    for p, r in zip(SX.find(tree, "pad"), FC._pad_rects(tree)):
        cut = SX.first(p, "chamfer_ratio")
        if str(p[3]) not in ("rect", "roundrect", "oval", "circle") or cut and float(cut[1]) > 0 and SX.first(p, "chamfer") \
                or str(p[3]) != "circle" and abs(r["rot"] / 90 - round(r["rot"] / 90)) > 1e-6:
            out.append((str(r["num"]), r["x"], r["y"]))
    return out


def _fills(boxes, whole):
    """Do these boxes together cover the box round them (a thermal pad in tiles does, an L of two rectangles does not)?"""
    xs, ys = (sorted({v for b in boxes for v in b[i:i + 2]}) for i in (0, 2))
    area = sum((x1 - x0) * (y1 - y0) for x0, x1 in zip(xs, xs[1:]) for y0, y1 in zip(ys, ys[1:])
               if any(b[0] <= x0 and x1 <= b[1] and b[2] <= y0 and y1 <= b[3] for b in boxes))
    return area >= .97 * (whole["x1"] - whole["x0"]) * (whole["y1"] - whole["y0"])


def _peg(p):
    """A bare hole for a locating peg (no number, no copper round it), of a librarian.land_holes row."""
    return not str(p[0]).strip() and p[6] and p[7] and p[3] <= p[6] + .01 and p[4] <= p[7] + .01


def pegs(text):
    """How many locating holes a .kicad_mod text has: no pads, so the drawing's pads say nothing of where they are."""
    from . import librarian as L
    return sum(1 for p in L.land_holes(text) if _peg(p))


def pegs_drawn(text, drawings):
    """Does every land drawing said to be this part's print a hole for each locating hole of this .kicad_mod text, and no other bore?
    (A switch with bosses and its sister without print two lands.) Where they go it does not say."""
    from . import librarian as L
    rows = L.land_holes(text)
    bores, all_ = {round(p[6], 3) for p in rows if _peg(p)}, {round(p[6], 3) for p in rows if p[6]}
    lands = [in_mm(d) for d in drawings.get("lands") or () if d.get("for_part") == "yes"]
    fits = lambda h, d: _range([d], "hole") and _range([d], "hole")[0] - TOL <= h <= _range([d], "hole")[1] + TOL
    return bool(bores and lands) and all(all(any(fits(b, d) for d in x["dims"]) for b in bores) and
                                         all(any(fits(b, d) for b in all_) for d in x["dims"] if d.get("kind") == "hole") for x in lands)


def _pieces(rows):
    """The one group of rows (of pads_of) that is a thermal pad in separate squares, else []: four or more alike under one number in a full
    grid, apart but no farther than they are wide, with as many other pin numbers round it (DirectFET's source pads and a nut's
    four lands are pads of their own). Vias between them, their rings touching, change nothing."""
    by = {}
    for r in rows:
        if not any(r["hole"]):
            by.setdefault(r["num"], []).append(r)
    for num, g in by.items():
        size = lambda r, a: r[a + "1"] - r[a + "0"]
        others = [r for r in rows if r["num"] != num]
        if not num or len(g) < 4 or len({r["num"] for r in others}) < len(g) or any(
                abs(size(r, a) - size(g[0], a)) > SAME for r in g for a in "xy"):
            continue
        at = {a: _levels([r[a + "0"] for r in g]) for a in "xy"}
        if min(map(len, at.values())) < 2 or len(at["x"]) * len(at["y"]) != len(g) or any(
                not size(g[0], a) + SAME < q - p <= 2 * size(g[0], a) + SAME for a in "xy" for p, q in zip(at[a], at[a][1:])):
            continue
        if all(min(r[a + "0"] for r in others) < min(r[a + "0"] for r in g) and max(r[a + "1"] for r in g) < max(r[a + "1"] for r in others)
               for a in "xy"):
            return g
    return []


def pads_of(text):
    """The pads of a .kicad_mod text for `check`: [{"num", "c": (x, y), "s": (w, h), "hole": (w, h), "ep", "odd", "pieces"}], centred;
    pads of one number that touch are one pad (a thermal pad in tiles, its vias), and so are a thermal pad's separate squares
    (`_pieces`; pieces: how many). odd: the copper is not the plain rectangle, oval or circle its size says. A
    peg's bare hole is no pad (`pegs`)."""
    from . import librarian as L
    odd = _odd_pads(text)
    rows = [dict(num=str(p[0]), x0=p[1] - p[3] / 2, x1=p[1] + p[3] / 2, y0=p[2] - p[4] / 2, y1=p[2] + p[4] / 2,
                 hole=(p[6], p[7]), odd=any(str(p[0]) == n and abs(p[1] - x) < .01 and abs(p[2] - y) < .01 for n, x, y in odd)) for p in L.land_holes(text) if not _peg(p)]
    for r in rows:
        r["of"] = [(r["x0"], r["x1"], r["y0"], r["y1"])]
    out, split = [], _pieces(rows)
    if split:
        whole = dict(split[0], x0=min(r["x0"] for r in split), x1=max(r["x1"] for r in split), y0=min(r["y0"] for r in split),
                     y1=max(r["y1"] for r in split), odd=True, pieces=len(split))
        rows = [r for r in rows if r["num"] != whole["num"]] + [whole]
    for r in sorted(rows, key=lambda r: -(r["x1"] - r["x0"]) * (r["y1"] - r["y0"])):
        same = next((q for q in out if r["num"] and q["num"] == r["num"] and r["x0"] <= q["x1"] and q["x0"] <= r["x1"]
                     and r["y0"] <= q["y1"] and q["y0"] <= r["y1"]), None)
        if same is None:
            out.append(r)
        else:
            same.update(x0=min(same["x0"], r["x0"]), x1=max(same["x1"], r["x1"]), y0=min(same["y0"], r["y0"]),
                        y1=max(same["y1"], r["y1"]), odd=same["odd"] or r["odd"], of=same["of"] + r["of"], hole=(0.0, 0.0) if not any(same["hole"]) else same["hole"])
    if not out:
        return []
    from . import cut_land
    cut = cut_land.cut_of(text) if len(out) == 2 and all(r["odd"] for r in out) else None
    cx = (min(r["x0"] for r in out) + max(r["x1"] for r in out)) / 2
    cy = (min(r["y0"] for r in out) + max(r["y1"] for r in out)) / 2
    pads = [{"num": r["num"], "c": ((r["x0"] + r["x1"]) / 2 - cx, (r["y0"] + r["y1"]) / 2 - cy),
             "s": (r["x1"] - r["x0"], r["y1"] - r["y0"]), "hole": r["hole"], "ep": False, "pieces": r.get("pieces", 1),
             "odd": r["odd"] or not _fills(r["of"], r), **({"cut": cut} if cut else {})} for r in out]
    area = sorted(p["s"][0] * p["s"][1] for p in pads)
    mid = area[len(area) // 2]
    for p in pads:                                    # the thermal pad or tab: one pad far bigger than the others
        p["ep"] = len(pads) > 2 and p["s"][0] * p["s"][1] >= 2.5 * mid and not any(p["hole"]) \
            and p["s"][0] * p["s"][1] == area[-1] and (len(area) < 2 or area[-2] < area[-1] * .9)
    return pads


def in_mm(drawing):
    """A read drawing (its dims in "unit" as printed) with every number in mm."""
    k = {"mm": 1.0, "in": 25.4, "mil": .0254}.get(drawing.get("unit"))
    if k is None:
        return dict(drawing, dims=[])
    return dict(drawing, unit="mm", tol=TOL if k == 1 else TOL_IN, dims=[dict(d, **{f: round(d[f] * k, 4) for f in ("value", "min", "max")
                                                     if isinstance(d.get(f), (int, float))}) for d in drawing.get("dims") or []])


ABOVE_MIN = (0.3, 0.02, 1.0)          # how far a pad may exceed a size the maker prints as a minimum before it contradicts it: at least
                                      # 0.3 mm, 2 % of a large size, at most 1 mm (the next smaller package is less than 1 mm away)
RING = (0.1, 0.8)                     # mm of copper round a printed hole that a drawing with no pad size leaves to us


def _near(d, tol):
    """(value, how far from it the pads do not contradict it, how far they still are proved by it or None): a range printed
    as min and max is contradicted only outside it, and proves a size only at its middle, when it is narrow."""
    lo, hi, v = d.get("min"), d.get("max"), d.get("value")
    if v is None and lo is not None and hi is not None:
        return (lo + hi) / 2, (hi - lo) / 2 + tol, tol if hi - lo <= NARROW + 1e-9 else None
    v = v if v is not None else lo if lo is not None else hi
    return v, tol, tol if d.get("value") is not None else None


def _one(pads, dims, turned, tol0=TOL):
    forms = [_Forms(pads, 0), _Forms(pads, 1)]
    differ, unsure, holes = [], [], []
    todo, drilled = [], [p for p in pads if any(p["hole"])]
    if any(d.get("kind") == "hole" for d in dims) and not any(d.get("kind") == "pad_size" for d in dims):
        for p in drilled:                             # the drawing gives the holes only: the ring round them is ours,
            for a in (0, 1):                          # as long as it is one (RING), not a pad of any size
                if RING[0] <= (p["s"][a] - p["hole"][a]) / 2 <= RING[1]:
                    forms[a]._eq({forms[a].size(p["s"][a]): 1})
    for d in dims:
        kind = d.get("kind")
        v, tol, exact = _near(d, tol0 + (0 if kind in ("pad_size", "exposed_size", "hole") else PLACE))
        if kind not in LAND_KINDS or v is None:
            continue
        if kind == "hole":
            holes.append((v, *_range([d], "hole")))
            continue
        exact = exact and tol0
        axes = {"horizontal": (0,), "vertical": (1,)}.get(d.get("axis"), (0, 1))
        least = d.get("min") is not None and d.get("max") is None and d["min"] == v and kind in ("pad_size", "outer")
        todo.append((kind, v, tol, exact, tuple(1 - a for a in axes) if turned else axes, min(ABOVE_MIN[2], max(ABOVE_MIN[0], ABOVE_MIN[1] * v)) if least else 0))
    again = True
    while again:                                      # a measure two things share is settled once the others fix one of them
        again, left = False, []
        for kind, v, tol, exact, axes, more in todo:      # (more: larger than a printed minimum is no contradiction and no proof)
            if not any(-tol - 1e-9 <= f[0] - v <= tol + more + 1e-9 for a in axes for f in forms[a].forms(kind)):
                differ.append((kind, v, axes))
                continue
            got = exact and [forms[a].add(kind, v, exact) for a in axes]
            if got and False in got and len(axes) == 1:
                left.append((kind, v, tol, exact, axes, more))
            again = again or bool(got and True in got)
        again, todo = again and len(left) < len(todo), left
    unsure = [("across" if a else "along") + " " + w for a in (0, 1) for w in forms[a].free()]
    for sides in sorted({tuple(sorted({round(h, 3) for h in p["hole"] if h})) for p in drilled}):
        off = [h for h in sides if not any(lo - tol0 <= h <= hi + tol0 for _, lo, hi in holes)]
        # (a slot has two sides, and the look gives round holes only: smaller than all of them it is wrong, else they may be a peg's)
        if holes and off == list(sides) and (len(sides) == 1 or sides[1] < min(lo for _, lo, _ in holes)):
            differ.append(("hole", off[0], min(holes, key=lambda x: max(x[1] - off[0], off[0] - x[2]))))
        else:
            unsure += [f"hole {h:g}" for h in off]
    return differ, unsure


NO_TOL = 0.05         # mm: a hole printed without a tolerance is a round number (3.454 mm as "3.5"), no least size


def _short(d):
    """Is this difference a hole of ours under the least size the drawing prints for it?"""
    return d[0] == "hole" and d[1] < d[2][1] - TOL - (0 if d[2][1] < d[2][2] else NO_TOL)


LOOSE = 0.4           # mm: no maker's hole is this much larger than his lead; where it is, the look gave another measure of the lead


def _thickest(outlines, hole):
    """(mm, words) of the thickest lead that the package drawings said to be this part's print, a square one over its corners, or None
    where they do not show it: no size or only a least one, one not called square or round (of a flat lead the look may have
    given the narrow side), or one far too thin for the maker's own hole (mm, its least size)."""
    out = []
    for d in (d for o in outlines if o.get("for_part") == "yes" for d in in_mm(o).get("dims") or () if d.get("kind") == "lead_width"):
        text = str(d.get("text") or "").lower()
        most = d.get("max") or ("min" not in text and d.get("value"))
        square = re.search(r"[\u25a0\u25a1\u25a2\u25fb\u2b1c]|(?<![a-z])sq(uare)?(?![a-z])", text)
        if not most or not square and not re.search(r"[\u00f8\u03c6\u03d5\u2300]|(?<![a-z])dia(m|meter)?(?![a-z])", text):
            return None
        out.append((most * 2 ** .5, " over its corners") if square else (most, ""))
    return max(out) if out and hole - max(out)[0] <= LOOSE else None


def _said(d, pads, turned):
    kind, v, axes = d
    if kind == "hole":
        at, lo, hi = axes
        return f"a hole of {v:g} mm where the drawing prints {at:g} mm" + (f" ({lo:g} to {hi:g})" if lo < hi else "")
    have = sorted({round(f[0], 2) for a in axes for f in _Forms(pads, a).forms(kind)}, key=lambda x: abs(x - v))[:2]
    return f"{kind} {v:g} mm in the drawing" + (f", {' / '.join(f'{h:g}' for h in have)} mm in the pads" if have else ", none in the pads")


def _off(differ, pads):
    """The largest distance in mm between a printed land dimension and the pads' nearest one of its kind; None when the pads
    have none of a kind that is printed."""
    out = []
    for kind, v, axes in differ:
        have = axes[:1] if kind == "hole" else [f[0] for a in axes for f in _Forms(pads, a).forms(kind)]     # (v: ours, axes: the printed one)
        out.append(min((abs(h - v) for h in have), default=None))
    return None if None in out else round(max(out, default=0), 3)


def _swap_fits(pads, drawing):
    """Do these pads with length and width swapped, each about its own middle, fit the drawing as well? A four-sided land's
    pad sizes and centre spans are the same numbers on both axes, so they do not say which is the length (stress test of
    #488). Not where the swapped pads would touch: nobody prints such a land."""
    if all(abs(p["s"][0] - p["s"][1]) <= TOL for p in pads if not p["ep"]):
        return False
    other = [p if p["ep"] else dict(p, s=(p["s"][1], p["s"][0]), hole=(p["hole"][1], p["hole"][0])) for p in pads]
    for i, p in enumerate(other):
        for q in other[:i]:
            if all(abs(p["c"][a] - q["c"][a]) < (p["s"][a] + q["s"][a]) / 2 for a in (0, 1)):
                return False
    return check(other, drawing, swapped=True)["status"] == "agrees"


def _cut_out(pads, drawing):
    """Does the drawing print a radius too large for a rounded corner or a round end of any of these pads (more than half of
    its short side)? Then the maker's copper is no rectangle, however well its size and place fit."""
    half = max(min(p["s"]) for p in pads) / 2
    return any(d.get("radius") and (d.get("value") or 0) > half + TOL for d in drawing.get("dims") or ())


def _same_cut(pads, drawing):
    """Do these pads have the maker's cut-out (cut_land.cut_of: one circle about the land's centre, out of both)? Only when the
    drawing prints its radius and no other one, and says that the pads are no plain rectangles."""
    said = [d.get("value") for d in drawing.get("dims") or () if d.get("radius")]
    return bool(said) and drawing.get("pad_shape") == "other" and all(
        p.get("cut") and isinstance(v, (int, float)) and abs(p["cut"] - v) <= TOL for p in pads for v in said)


def _uneven(pads):
    """Has a four-sided land more pads on two sides than on the other two (6 + 4 read as 4 + 6 is the same copper turned)?"""
    across = [p["s"][0] > p["s"][1] for p in pads if not p["ep"]]
    return any(across) and not all(across) and sum(across) * 2 != len(across)


def _pads_counted(pads):
    """How many pads a drawing of this land may be said to show: a thermal pad in pieces is counted as one, or piece by piece."""
    return {len(pads), len(pads) + sum(p.get("pieces", 1) - 1 for p in pads)}


def _pieces_differ(pads, drawing):
    """Why the thermal pad is not in as many pieces of copper as the maker's land draws it in, or None (not said counts for nothing)."""
    ep, drawn = [p for p in pads if p["ep"]], drawing.get("thermal_pieces")
    if not ep or not drawn or drawn == ep[0].get("pieces", 1):
        return None
    said = lambda n: "one solid piece" if n == 1 else f"{n} separate pieces"
    return f"the maker draws the thermal pad as {said(drawn)} of copper, the footprint has {said(ep[0].get('pieces', 1))}"


def _holes_only(pads, drawing):
    """The drawing prints the holes and shows no copper round them (a terminal block's 'Recommended Hole Pattern'): it has no
    pad whose shape could be told, and the ring round each hole is ours (RING; Oliver 2026-12-22: size it and release). Only for
    a part whose every pad is drilled, and never when the look saw pads: a count, a size or another shape."""
    kinds = {d.get("kind") for d in drawing.get("dims") or []}
    return not drawing.get("pads_drawn") and drawing.get("pad_shape") == "unclear" and "hole" in kinds \
        and not kinds & {"pad_size", "exposed_size"} and all(any(p["hole"]) for p in pads)


def check(pads, drawing, swapped=False):
    """pads (pads_of, or a list like it) against one land drawing {"pads_drawn", "dims": [{"kind", "axis", "value" or
    "min" / "max", in mm}]} -> {"status": "agrees" | "differs" | "unproven", "why": [...]}. The drawing may stand turned
    by 90 degrees."""
    n = drawing.get("pads_drawn")
    if not pads:
        return {"status": "unproven", "why": ["the footprint has no pads"]}
    if n and n not in _pads_counted(pads) and not drawing.get("generic") and not _row_said(pads, drawing):
        return {"status": "differs", "why": [f"the drawing shows {n} pads, the footprint has {len(pads)}"]}
    if _pieces_differ(pads, drawing):
        return {"status": "differs", "why": [_pieces_differ(pads, drawing)]}
    best = None
    for turned in (False, True):
        differ, unsure = _one(pads, drawing.get("dims") or [], turned, drawing.get("tol", TOL))
        got = (len(differ), len(unsure), turned, differ, unsure)
        best = got if best is None or got[:2] < best[:2] else best
    _, _, turned, differ, unsure = best
    if unsure and not differ:                         # in words: the bare list read as if something had been compared (2026-12-23)
        unsure = [f"the numbers read from the drawing leave {len(unsure)} of the pads' places and sizes open ({', '.join(unsure[:2])}"
                  f"{', ...' if len(unsure) > 2 else ''})"]
    if not differ and not unsure and not swapped and _swap_fits(pads, drawing):
        unsure = ["which way round the pads lie: with length and width swapped they fit the drawing too"]
    cut = _same_cut(pads, drawing)
    if not differ and not cut and _cut_out(pads, drawing):
        unsure = ["the maker's pads have a cut-out, these are plain ones" if not any(p.get("cut") for p in pads) else
                  "whether the cut-out in the pads is the maker's"]
    if not differ and not unsure and not cut and any(p.get("odd") for p in pads):
        unsure = ["the pads built are not all plain rectangles or circles, and only their size was compared"]
    if not differ and not unsure and not cut and drawing.get("pad_shape", "plain") != "plain" \
            and not _holes_only(pads, drawing):       # (drawing_read.parse always sets pad_shape)
        unsure = ["the maker's pads are not plain rectangles or circles" if drawing["pad_shape"] == "other" else
                  "whether the maker's pads are plain rectangles or circles"]
    if not differ and not unsure and any(p["ep"] for p in pads) and drawing.get("thermal_pieces", 1) is None:
        unsure = ["whether the maker's thermal pad is one piece of copper"]
    if differ:
        short = [(d[1], d[2][1]) for d in differ if _short(d)]
        return {"status": "differs", "why": [_said(d, pads, turned) for d in differ], "off": _off([d for d in differ if not _short(d)], pads),
                **({"short": min(short)} if short else {})}
    if unsure or not n and not drawing.get("generic"):
        return {"status": "unproven", "why": unsure or ["how many pads the drawing shows"]}
    return {"status": "agrees", "why": [], **({"turned": True} if turned else {})}


TIP, HEEL, SIDE = 0.05, 0.12, 0.06    # mm a lead at the worst end of its tolerance may stand past its pad's outer end, inner
                                      # end and side: KiCad's own no-lead lands let the heel stand 0.1 mm out
# how far a pad runs past the nominal lead at its outer end, inner end and both sides together, at most: a much bigger pad is
# another package's. Of 72 KiCad lands that fit their maker's leads (2026-12-22) the largest are 0.7 (0.92 for a can's 2.6 mm
# terminals), 0.79 and 0.95 mm
TOE, INWARD = 0.25, 1.6               # with no printed foot length: the pad must run this far inward of the shortest lead's tip,
                                      # and no more than INWARD beyond that
TOE_MAX, HEEL_MAX, SIDE_MAX = 0.75, 0.85, 1.0
TOE_OWN = 1.0                         # ... and past a lead with a printed width and pitch, when the pads are the maker's own copper: he draws a
                                      # tact switch's as long as he likes (TL3342 and B3FS: 0.8), and it is only asked if the two drawings
                                      # are of one part (`_one_part`)
TOE_FOOT = 0.9                        # mm: ... or, for terminals that end where the body does, as far as they are long, up to this (a module's edge)
EP_CLEAR = 0.1                        # mm between the board's thermal pad and the nearest lead's inner end


def _range(dims, kind, axis=None):
    """(least, most) of a printed kind along a drawing axis, over every entry; None when it is not printed."""
    vs = [v for d in dims if d.get("kind") == kind and (axis is None or d.get("axis") in (axis, "both", None))
          for v in (d.get("min"), d.get("max"), d.get("value")) if isinstance(v, (int, float))]
    return (min(vs), max(vs)) if vs else None


IN_RANGE = 0.03       # mm the pads' pitch may lie outside a pitch printed as a range alone


def _spacing(row, ax, dims, width, makers=False):
    """Why the leads along one row do not stand on its pads, or None: placed by the printed pitch about the row's middle, the
    worst lead's side may pass its pad's by SIDE (the ends of a long row add up a small difference in pitch). makers
    (`_one_part`): the pitch of two leads is the one printed, not a multiple of it."""
    xs = [p["c"][ax] for p in row]
    if len(xs) < 2:
        return None
    room = min(p["s"][ax] for p in row) / 2 + SIDE - (width[1] / 2 if width else 0)
    tried, outside = [], []
    for d in dims:
        if d.get("kind") not in ("lead_pitch", "lead_row_length"):
            continue
        lo, hi = _range([d], d["kind"]) or (None, None)
        if not lo:
            continue
        step, span = min(b - a for a, b in zip(xs, xs[1:])), xs[-1] - xs[0]
        if d["kind"] == "lead_row_length":
            off = max(lo - span, span - hi, 0) / 2
        else:
            near = lambda x: d.get("value") or min(max(x, lo), hi)     # (a range alone: the pitch in it nearest the pads')
            v = near(step)
            if not d.get("value") and not any(lo - IN_RANGE <= step / k <= hi + IN_RANGE for k in ((1, 2) if len(xs) == 2 and not makers else (1,))):
                outside.append(f"the pads' pitch of {step:g} mm is not in the printed {lo:g} to {hi:g} mm")
                continue                              # (the range is the whole tolerance: SC-70's 0.55 to 0.75 is no SOT-23)
            if len(xs) > 2 and round(step / v) != 1:  # (only a left-out pin's step is a multiple)
                tried.append((abs(step - v), d["kind"], lo, hi))
                continue
            if len(xs) == 2 and not makers and abs(step - 2 * near(step / 2)) < abs(step - v):
                v = 2 * near(step / 2)                # a SOT-23's pair, its pitch printed to the lead between them
            at = [0.0]
            for a, b in zip(xs, xs[1:]):
                at.append(at[-1] + (1 if makers and len(xs) == 2 else max(1, round((b - a) / v))) * v)
            off = max(abs((x - xs[0] - span / 2) - (p - at[-1] / 2)) for x, p in zip(xs, at))
        tried.append((off, d["kind"], lo, hi))
    if not tried:
        return outside[0] if outside else "the leads' pitch"
    off, kind, lo, hi = min(tried)
    return None if off <= max(room, .02) else f"the leads stand up to {off:.2f} mm beside their pads ({kind} {hi:g} mm printed)"


TAB_SIDE = 1.2        # mm a tab's pad may be wider than the tab: KiCad's SOT-223 has 3.8 for 3.0, its DPAK 5.8 for 5.0 to 5.5


def _tab(leads, ep, ax):
    """(1 or -1: the side the tab is on, how far its pad reaches there) when all the leads stand in one row on one side
    along ax and the big pad is the land's other end (SOT-223, DPAK, LFPAK56): the tab is a lead's end there, not a
    thermal pad in the middle. Else None."""
    side = {1 if p["c"][ax] > 0 else -1 for p in leads}
    ends = [abs(p["c"][ax]) + p["s"][ax] / 2 for p in leads]
    if len(leads) < 2 or len(side) != 1 or max(ends) - min(ends) > SAME or any(abs(p["c"][ax]) < p["s"][ax] / 2 for p in leads):
        return None
    far = -side.pop()
    reach = far * ep["c"][ax] + ep["s"][ax] / 2
    return (far, reach) if reach > .8 * max(ends) else None


def _tab_width(dims, axis):
    """-> (the leads' printed width, the tab's), each (least, most) or None, along the drawing axis the row runs: the tab's is
    a size of its own (exposed_size), or the far wider one where both are called a lead's width."""
    got = [_range([d], "lead_width", axis) for d in dims]
    got = [g for g in got if g]
    least = min((g[1] for g in got), default=0)
    tab = [g for g in got if g[0] > 1.8 * least] + [g for d in dims for g in [_range([d], "exposed_size", axis)] if g]
    lead = [g for g in got if g[0] <= 1.8 * least]
    return (min(g[0] for g in lead), max(g[1] for g in lead)) if lead else None, max(tab, key=lambda g: g[1], default=None)


def _slid(rows, ax, width):
    """Can the leads alone not say how two opposite rows stand along each other? `_spacing` puts each row about its own middle, so it
    does not see one slid along the other: rows with one middle are not. Nor does it see WHICH pin is left out, and no printed
    number says it: a row with a gap, or shorter than one of four and more, is not proved here (the maker's own land can)."""
    short, long_ = sorted((sorted(p["c"][ax] for p in r) for r in rows), key=len)
    room = max(min(p["s"][ax] for r in rows for p in r) / 2 + SIDE - (width[1] / 2 if width else 0), .02)
    if abs(short[0] + short[-1] - long_[0] - long_[-1]) / 4 > room:      # (half the slide: the part settles between)
        return True
    if 1 < len(short) < len(long_) and len(long_) > 3:                   # (a single pad there is the tab)
        return True
    step, gap = (min((b - a for a, b in zip(r, r[1:])), default=0) for r in (long_, short))
    if gap and len(short) < len(long_) and abs(gap - step) <= SAME:      # two pads midway between three of the same pitch
        return True
    return any(max(st) > 1.5 * min(st) for r in (long_, short) if (st := [b - a for a, b in zip(r, r[1:])]))


def _one_row(leads, eps, ax):
    """Do all the pads stand in one row across this axis (three or more, no thermal pad)?"""
    return len(leads) > 2 and not eps and max(p["c"][ax] for p in leads) - min(p["c"][ax] for p in leads) <= SAME


LEAST = re.compile(r"\bmin\b\.?\)?\s*$", re.I)


def _least(dim):
    """Is this printed size only the least one, "0.75 MIN", with the number given as the size as well or not?"""
    least = dim.get("min")
    return dim.get("max") is None and (dim.get("value") is None or
                                       least is not None and dim["value"] == least and bool(LEAST.search(str(dim.get("text") or ""))))


def _leads(pads, dims, turned, makers=False):
    """-> (how many pads a printed span reaches, what is wrong, what is open), the drawing as printed or turned. makers: `_one_part`."""
    bad, open_, names, tabbed = [], [], ("horizontal", "vertical"), False
    leads, eps = [p for p in pads if not p["ep"]], [p for p in pads if p["ep"]]
    if any(any(p["hole"]) for p in leads):
        return 0, [], ["leads that go through the board"]
    feet = [d for d in dims if d.get("kind") == "lead_length" and _least(d)]                      # ("0.75 MIN": no length)
    dims = [d for d in dims if d not in feet]
    least = max((d["min"] for d in feet if d.get("min") is not None), default=None)
    printed = [d["value"] for d in dims if d.get("kind") == "land_pad_size" and isinstance(d.get("value"), (int, float))]
    any_width, any_foot, seen = _range(dims, "lead_width"), _range(dims, "lead_length"), set()
    drawn = lambda a: names[1 - a if turned else a]
    for ax in (0, 1):
        span = _range(dims, "lead_span", drawn(ax))
        width = _range(dims, "lead_width", drawn(1 - ax)) or any_width
        foot = _range(dims, "lead_length", drawn(ax)) or any_foot
        if span is None:
            continue
        tab = _tab(leads, eps[0], ax) if len(eps) == 1 else None
        if tab:
            far, reach = tab
            width, wide = _tab_width(dims, drawn(1 - ax))
            size = eps[0]["s"][1 - ax]
            if not wide:
                open_.append("the tab's width")
            elif not size - TAB_SIDE <= wide[1] <= size + 2 * SIDE:
                bad.append(f"the tab is up to {wide[1]:g} mm wide, its pad {size:.2f} mm")
            at = [p["c"][1 - ax] for p in leads]
            if abs((min(at) + max(at)) / 2 - eps[0]["c"][1 - ax]) > 2 * SIDE:
                open_.append("where the tab stands along the leads")
            tabbed, any_width = True, any_width or wide
        out = max(abs(p["c"][ax]) + p["s"][ax] / 2 for p in leads)
        row = [p for p in leads if abs(p["c"][ax]) + p["s"][ax] / 2 > out - .35 and abs(p["c"][ax]) > p["s"][ax] / 2 - .05]
        side_out = max(abs(p["c"][1 - ax]) + p["s"][1 - ax] / 2 for p in leads)
        body = _range(dims, "body", drawn(ax))
        flush = body is not None and abs(sum(body) - sum(span)) / 2 <= 2 * SAME    # terminals that end where the body does, no leads
        if least and not foot and body and not flush:
            foot = least, max(least, (sum(span) - sum(body)) / 4)     # that long or longer, and no longer than up to the body
        single = makers and flush and _one_row(leads, eps, ax)       # (a resonator's: each runs under the body from edge to edge)
        if single:
            row = leads
        # the last pads of the rows on the other two sides, lying across: no row of this axis (a module with pads on three sides)
        across = lambda r: all(p["s"][1 - ax] > p["s"][ax] + SAME and abs(p["c"][1 - ax]) + p["s"][1 - ax] / 2 > side_out - .35 for p in r)
        ends = [[p for p in row if (p["c"][ax] > 0) == s] for s in (False, True)]
        if not tab and not single and (not all(ends) or across(ends[0]) != across(ends[1])):
            open_.append("two opposite rows of pads")
            continue
        seen |= {id(p) for p in row}
        for p in row:
            end, start = abs(p["c"][ax]) + p["s"][ax] / 2, abs(p["c"][ax]) - p["s"][ax] / 2
            if tab:                                   # the part lies between the two ends, not about the box's middle
                end, start = (end + reach) / 2, start + (reach - end) / 2
            if span[1] / 2 > end + TIP and not (makers and flush and sum(span) / 4 <= end + .005):       # (the nominal body on his land)
                bad.append(f"the longest lead ends {span[1] / 2:.2f} mm from the middle, its pad {end:.2f} mm")
            if not foot and not start + TOE <= span[0] / 2 <= start + TOE + INWARD:
                open_.append("the length of a lead on the board")
            if span[0] / 2 < start + min((foot or (.2, .2))[0], .2):
                bad.append(f"the shortest lead ends {span[0] / 2:.2f} mm from the middle, its pad starts at {start:.2f} mm")
            elif foot and span[0] / 2 - foot[1] < start - HEEL and span[1] / 2 - foot[0] < start - HEEL:
                bad.append(f"the lead's foot starts {span[1] / 2 - foot[0]:.2f} mm from the middle, its pad {start:.2f} mm")
            middle = sum(span) / 4
            long_foot, as_printed = sum(foot or (0, 0)) / 2, flush and any(abs(v - p["s"][ax]) <= TOL for v in printed)
            most = TOE_OWN if makers and width and len(row) > 2 else TOE_MAX
            if not as_printed and end - middle > max(most, .4 * long_foot, min(long_foot, TOE_FOOT) if flush else 0) or end < middle - TIP:
                bad.append(f"the pad ends {end - middle:.2f} mm past the lead")
            if foot and middle - sum(foot) / 2 - start > HEEL_MAX:
                bad.append(f"the pad starts {middle - sum(foot) / 2 - start:.2f} mm inside the lead's foot")
            # (two pads the maker prints up to twice as wide as the terminals beside them: SRP7030, 3.5 mm for 2.1)
            if width and p["s"][1 - ax] - sum(width) / 2 > SIDE_MAX and not (makers and len(leads) == 2 and p["s"][1 - ax] <= sum(width)):
                bad.append(f"the pad is {p['s'][1 - ax]:.2f} mm wide for a lead of {sum(width) / 2:.2f} mm")
            # (under a body, a pad as wide as the middling terminal is right however wide the tolerance: 0.30 for a balun's 0.30 +/- 0.15)
            if width and width[1] > p["s"][1 - ax] + 2 * SIDE and not (flush and sum(width) / 2 <= p["s"][1 - ax] + SIDE):
                bad.append(f"a lead is up to {width[1]:g} mm wide, its pad {p['s'][1 - ax]:.2f} mm")
        if eps and foot:
            reach = max(abs(p["c"][ax]) + p["s"][ax] / 2 for p in eps) if not tab else \
                eps[0]["s"][ax] / 2 - far * eps[0]["c"][ax] + (reach - out) / 2         # (towards the leads)
            if span[0] / 2 - foot[1] < reach + EP_CLEAR and span[1] / 2 - foot[0] < reach + EP_CLEAR:
                bad.append(f"the thermal pad reaches {reach:.2f} mm from the middle, under the leads")
        by = {}
        for p in row:
            by.setdefault(p["c"][ax] > 0 and not single, []).append(p)
        if len(by) == 2 and _slid(list(by.values()), 1 - ax, width):
            open_.append("how the two rows of leads stand along each other")
        for r in by.values():
            if len(r) == 2 and _range(dims, "lead_span", drawn(1 - ax)) and sum(p["c"][1 - ax] for p in r) < SAME:
                continue                              # a crystal's four corners: the other span places them
            why = _spacing(sorted(r, key=lambda p: p["c"][1 - ax]), 1 - ax, dims, width, makers)
            if why:
                (open_ if why == "the leads' pitch" else bad).append(why)
    if len(seen) < len(leads):
        open_.append("the leads' overall span" if not seen else "a span for every row of leads")
    if not any_width:
        open_.append("the leads' width")
    ep = _range(dims, "exposed_size")
    if tabbed:                                        # (its width is compared above; how long it is under the body, not: `verdict`)
        return len(seen) + 1, list(dict.fromkeys(bad)), list(dict.fromkeys(open_)), True
    if eps and not ep:
        bad.append("the footprint has a thermal pad, the drawing none")
    if eps and ep:
        have = sorted(eps[0]["s"])
        if have[0] < .65 * ep[0]:                     # (bigger is a heat spreader under the mask; EP_CLEAR keeps it off the leads)
            bad.append(f"the thermal pad is {have[0]:.2f} x {have[1]:.2f} mm, the part's {ep[0]:g} to {ep[1]:g} mm")
    if ep and not eps:
        bad.append("the drawing has a thermal pad, the footprint none")
    return len(seen), list(dict.fromkeys(bad)), list(dict.fromkeys(open_)), False


def check_leads(pads, drawing, makers=False):
    """Does every lead of the maker's package drawing lie on its pad, at both ends of the printed tolerances? For a land
    that is not the maker's own (KiCad's, a standard one): it may draw longer or shorter pads and still be right. Same
    answers as `check`; "agrees" says the leads fit, not that the copper is the maker's. makers: `_one_part`'s."""
    n = drawing.get("pads_drawn")
    if any(any(p["hole"]) for p in pads if not p["ep"]):   # (how many leads: a TO-220's drawn tab is counted with them)
        return {"status": "unproven", "why": ["leads that go through the board"]}
    if not pads or not n and not drawing.get("generic"):
        return {"status": "unproven", "why": ["how many leads the drawing shows" if pads else "the footprint has no pads"]}
    if n not in _pads_counted(pads) and not drawing.get("generic"):
        return {"status": "differs", "why": [f"the drawing shows {n} leads and pads, the footprint has {len(pads)}"]}
    got = [_leads(pads, drawing.get("dims") or [], t, makers) for t in (False, True)]
    # the way round whose printed spans reach the most pads: the other one has nothing to say, which is not "no fault"
    _, bad, open_, tab = min(got, key=lambda g: (bool(g[1] or g[2]), -g[0], len(g[1]), len(g[2])))
    return {"status": "differs" if bad else "unproven" if open_ else "agrees", "why": bad or open_, "tab": tab}


def _whole(found):
    """Outline drawings of one package on several views or sheets (TI draws the thermal pad on a sheet of its own): each
    gets what only another one of the same unit and number of leads prints, taken for either axis."""
    out = []
    for d in found:
        have, dims = {x.get("kind") for x in d.get("dims") or ()}, list(d.get("dims") or ())
        for o in found:
            if o is not d and o.get("unit") == d.get("unit") and o.get("pads_drawn") == d.get("pads_drawn"):
                dims += [dict(x, axis=None) for x in o.get("dims") or ()
                         if x.get("kind") in ("exposed_size", "lead_width", "lead_length", "lead_pitch") and x["kind"] not in have]
        out.append(dict(d, dims=dims))
    return out


ONE_NUMBER = 0.12     # mm between two distances that either may be: a lead is then no more than half of it off its pad


def _pair_apart(land):
    """How far apart the two pads of a three-pad land's pair stand, as a printed measure, when each one's distance from the centre
    line is printed ("0.95" to either side and "2" between the rows: Vishay's SOT-23), or None. Which of the two numbers is the pair's and
    which the rows' the look does not say, so only where they are as good as one (SOT-23, never SC-70), and as the range of both."""
    dims = [d for d in land.get("dims") or () if d.get("kind") in ("half_centres", "centres", "inner", "outer", "row_length")]
    got = [{(d.get("axis"), d.get("value")) for d in dims if d["kind"] == k} for k in ("half_centres", "centres")]
    if land.get("unit") != "mm" or land.get("pads_drawn") != 3 or len(dims) != sum(d["kind"] in ("half_centres", "centres") for d in dims) or [len(g) for g in got] != [1, 1]:
        return None
    (a, half), (b, rows) = (next(iter(g)) for g in got)
    if {a, b} != {"horizontal", "vertical"} or not half or not rows or abs(2 * half - rows) > ONE_NUMBER:
        return None
    return {"value": None, "min": min(2 * half, rows), "max": max(2 * half, rows), "text": ""}


def _from_lands(outlines, lands):
    """This part's outline drawings with the pitch and the thermal pad's size its land drawing prints and they do not (Sensirion
    gives the centre pad on the land only). Only for a footprint taken by its name, which the land did not make. A land in
    another unit, a series' land, one not said to be this part's, or one with two pitches gives nothing."""
    out = []
    for d in outlines:
        have, dims = {x.get("kind") for x in d.get("dims") or ()}, list(d.get("dims") or ())
        for o in lands if d.get("for_part") == "yes" else ():
            if o.get("for_part") != "yes" or o.get("generic") or o.get("unit") != d.get("unit"):
                continue
            pitch = [x for x in o.get("dims") or () if x.get("kind") == "pitch"]
            if "lead_pitch" not in have and len({(x.get("value"), x.get("min"), x.get("max")) for x in pitch}) == 1:
                dims.append(dict(pitch[0], kind="lead_pitch", axis=None))
            row = _pair_apart(o)
            if row and not have & {"lead_pitch", "lead_row_length"} and not pitch:
                dims.append(dict(row, kind="lead_row_length", axis=None))
            if "exposed_size" not in have:
                dims += [x for x in o.get("dims") or () if x.get("kind") == "exposed_size"]
            dims += [dict(x, kind="land_pad_size") for x in o.get("dims") or () if x.get("kind") == "pad_size"]    # (a long pad the maker prints)
        out.append(dict(d, dims=dims))
    return out


LETTER = re.compile(r"^\s*[A-Za-z]{1,2}\b[^=]*=\s*(\d+(?:[.,]\d+)?)\s*(?:mm)?\s*\)?\s*$")       # "pl ±0,15 (pl = 3.5)", "L = 5": never "REF (5.08)"


def _letter_is(d):
    """A measure printed as a series' letter with this part's own value beside it."""
    m = LETTER.match(str(d.get("text") or ""))
    return bool(m) and isinstance(d.get("value"), (int, float)) and abs(float(m[1].replace(",", ".")) - d["value"]) < 1e-6


def _row_said(pads, drawing):
    """A series' hole pattern that prints this part's own row ("pl = 5" beside a pitch of 5: two holes): the two numbers say how
    many holes there are, so the break in the drawn row leaves nothing open. One row of drilled pads, one pitch, one length. Where the look
    counted the series' holes ("1", a hole, "End" over "pl = 3.5"), they stand in one row, and the length is a letter with this
    part's value: it is no count of this part's."""
    kinds, n = sorted(d.get("kind") for d in drawing.get("dims") or [] if d.get("kind") != "body"), drawing.get("pads_drawn")
    rows = [r for r in (drawing.get("pins") or {}).values() if r]
    series = n and drawing.get("pad_shape") in ("plain", "unclear") and all(any(p["hole"]) for p in pads) and len(rows) == 1 and len(rows[0]) == n \
        and any(d.get("kind") == "row_length" and _letter_is(d) for d in drawing.get("dims") or [])
    if not (series or _holes_only(pads, drawing)) or kinds != ["hole", "pitch", "row_length"]:       # (anything else may be a second row or a peg)
        return False
    pitch, length = [next(d.get("value") for d in drawing["dims"] if d["kind"] == k) for k in ("pitch", "row_length")]
    across = min(max(p["c"][ax] for p in pads) - min(p["c"][ax] for p in pads) for ax in (0, 1))
    return bool(pitch and length and len(pads) > 1 and across < .01 and abs(length - (len(pads) - 1) * pitch) < .01)


def _judge(pads, found, one):
    """The best answer the drawings `found` give, its page, and whether it is surely this part's: the drawing says so, shows
    every pad, and every other drawing said to be this part's agrees too (a sheet with two packages of eight pads, both
    answered "yes": one of them agrees whichever was read, and the other may be hardly readable). A drawing that is for this part settles it; one that does not say whose
    it is, only when it is the only one there."""
    mine = [d for d in found if d.get("for_part") == "yes"]
    rest = [d for d in found if d.get("for_part") not in ("yes", "no")]
    mine = _whole(mine) if one is check_leads else mine
    got = [(one(pads, in_mm(d)), d.get("page"), bool(mine) and (not d.get("generic") or _row_said(pads, in_mm(d))))
           for d in mine or rest if d.get("dims")]
    if not got:                                       # (seen, but none of its numbers could be read)
        if any(d.get("for_part") != "no" for d in found):
            return {"status": "unproven", "why": ["none of the drawing's numbers could be read"]}, None, False
        return None, None, False
    best = min(got, key=lambda g: ("agrees", "differs", "unproven").index(g[0]["status"]))
    if not mine and (len(rest) > 1 or best[0]["status"] == "differs"):   # another package's, for all it says
        return {"status": "unproven", "why": ["the page does not say which drawing is this part's"]}, best[1], False
    return best[0], best[1], best[2] and len(got) == len(mine) and all(g[0]["status"] == "agrees" for g in got)


PIN_WORD = re.compile(r"^(?:#|pin|no\.?)\s*(?=\d)", re.I)


def _row(pads, side):
    """The pads along one side, in the drawing's order (left and right from the top, top and bottom from the left): those whose
    outer edge is the land's on that side."""
    ax, sign = {"left": (0, -1), "right": (0, 1), "top": (1, -1), "bottom": (1, 1)}[side]
    edge = [sign * p["c"][ax] + p["s"][ax] / 2 for p in pads]
    return [p for _, p in sorted(((p["c"][1 - ax], p) for p, e in zip(pads, edge) if e > max(edge) - .35), key=lambda q: q[0])]


def _rows_match(have, said):
    """(the pads the drawing gives a number, how many of them carry another), or None when the row has another count of pads.
    "...": pads the drawing leaves out. Between two printed numbers that are as far apart as their pads ("1", two pads, "4") the
    ones between are said too."""
    if said.count("...") == 1:
        i = said.index("...")
        said = said[:i] + [""] * (len(have) - len(said) + 1) + said[i + 1:]
    if len(said) != len(have) or "..." in said:
        return None
    said, at = list(said), [i for i, s in enumerate(said) if s.isdigit()]
    for i, j in zip(at, at[1:]):
        step = int(said[j]) - int(said[i])
        if abs(step) == j - i:
            for k in range(i + 1, j):
                said[k] = said[k] or str(int(said[i]) + (k - i) * step // (j - i))
    return [h for h, s in zip(have, said) if s], sum(h["num"] != s for h, s in zip(have, said) if s)


BALL = re.compile(r"([A-Z]{1,2})(\d{1,2})")


def _settled(said, pad):
    """Is a ball inside the grid named by the matched ones round it? Its letter stands in its own row and its number in its own
    column on them: every matched ball of one letter lies in one row, of one number in one column, no two letters or numbers
    share theirs, and both this ball's are among them. (A mirrored map has its edge balls elsewhere already.)"""
    names, own = [(p, BALL.fullmatch(p["num"])) for p in said], BALL.fullmatch(pad["num"])
    if not own or not all(m for _, m in names):
        return False
    for ax in (0, 1):                                # the letters down the side, or along the top
        lines = []
        for part, a in ((1, ax), (2, 1 - ax)):
            at = {}
            for p, m in names:
                at.setdefault(m.group(part), []).append(p["c"][a])
            mid = sorted(sum(v) / len(v) for v in at.values())
            if len(at) < 2 or any(max(v) - min(v) > TOL for v in at.values()) or min(y - x for x, y in zip(mid, mid[1:])) < 3 * TOL:
                break
            lines.append(at.get(own.group(part), [1e9])[0] - pad["c"][a])
        if len(lines) == 2:
            return all(abs(d) <= TOL for d in lines)
    return False


def _map_labels(pads, rows):
    """How many balls carry another name than a ball map's own labels give them (letters down the side, numbers along the top),
    or None when the drawing labels no whole map: a letter for every row and a number for every column."""
    side, top = [rows[k] for k in ("left", "right") if rows[k]], [rows[k] for k in ("top", "bottom") if rows[k]]
    if not side or not top or any(r != side[0] for r in side) or any(r != top[0] for r in top):
        return None
    letters, digits = (side[0], top[0]) if re.fullmatch("[A-Z]{1,2}", side[0][0]) else (top[0], side[0])
    if not all(re.fullmatch("[A-Z]{1,2}", s) for s in letters) or not all(re.fullmatch(r"\d{1,2}", s) for s in digits) \
            or len(set(letters)) < max(2, len(letters)) or len(set(digits)) < max(2, len(digits)):
        return None
    lines = []
    for a in (0, 1):                                  # the columns' places from the left, the rows' from the top
        at = []
        for c in sorted(p["c"][a] for p in pads):
            if not at or c - at[-1] > 3 * TOL:
                at.append(c)
        lines.append(at)
    if (len(top[0]), len(side[0])) != tuple(map(len, lines)):
        return None
    of = lambda a, p: min(range(len(lines[a])), key=lambda i: abs(lines[a][i] - p["c"][a]))
    name = lambda p: (lambda t, s: s + t if letters is side[0] else t + s)(top[0][of(0, p)], side[0][of(1, p)])
    return sum(p["num"] != name(p) for p in pads)


def _numbers_in(pads, drawing, outline):
    """One drawing's printed numbers against the pads' -> "match", "differs" or "open"."""
    ours = {p["num"] for p in pads}
    rows = {k: [PIN_WORD.sub("", str(n).strip()) for n in (drawing.get("pins") or {}).get(k) or ()] for k in ("left", "right", "top", "bottom")}
    ball = len(pads) > 3 and all(BALL.fullmatch(n) for n in ours)
    labels = {k: list(r) for k, r in rows.items()} if ball and not any(n in ours for r in rows.values() for n in r) else None
    rows = {k: [n if n in ours or n == "..." or n.isdigit() else "" for n in r] for k, r in rows.items()}     # ("N": the last pin)
    if outline and drawing.get("view") not in ("top", "bottom"):
        return "open"
    if outline and drawing["view"] == "bottom":       # seen from below: left and right change places
        above = lambda r: {"left": r["right"], "right": r["left"], "top": r["top"][::-1], "bottom": r["bottom"][::-1]}
        rows, labels = above(rows), labels and above(labels)
    printed = {n for r in rows.values() for n in r if n and n != "..."}
    if not labels and (len(printed & ours) < 2 or len(printed & ours) * 2 < len(printed)):      # (too few, or another numbering)
        return "open"
    dims, got, turned = in_mm(drawing), [], pads
    alike = len({len(_row(pads, s)) for s in rows}) == 1          # as many pads on every side: no row says which way round
    for k in range(4):
        fits = (_long_way(turned, dims["dims"], rows, drawing["view"]) if alike else None) if outline else not _one(turned, dims["dims"], False, dims.get("tol", TOL))[0]
        if labels:                                    # (the balls themselves carry no name: the map's own labels do)
            off = _map_labels(turned, labels)
            got += [(off, [], turned)] if fits is not False and off is not None else []
        each = [None] if labels else [_rows_match(_row(turned, s), r) for s, r in rows.items() if r]
        if fits is not False and None not in each:
            said = {id(p) for e in each for p in e[0]}
            named = [p for p in turned if id(p) in said]
            unsaid = [p["num"] for p in turned if id(p) not in said and not (ball and _settled(named, p))]
            got.append((sum(e[1] for e in each), unsaid, turned))
        turned = [dict(p, c=(-p["c"][1], p["c"][0]), s=(p["s"][1], p["s"][0])) for p in turned]
    if not got:
        return "open"
    good, bad = [g for g in got if not g[0]], [g for g in got if g[0]]
    if not good:
        return "differs"
    if any(not _same_copper(g[2], b[2]) for g in good for b in bad):
        return "open"      # turned, other copper gets these numbers, and the drawing does not say which of the two it means
    nums = [p["num"] for p in pads]                          # the last pad left is no question when its number is its own
    # (never a ball: a grid with balls left out has other names free)
    return "match" if any(not u or not ball and len(u) == 1 and nums.count(u[0]) == 1 for _, u, _ in good) else "open"


def _same_copper(a, b):
    """Is every pad of a a pad of b, whatever their numbers?"""
    boxes = [[(*p["c"], *p["s"]) for p in pads] for pads in (a, b)]
    return all(any(all(abs(x - y) <= TOL for x, y in zip(p, q)) for q in boxes[1]) for p in boxes[0])


def _long_way(pads, dims, rows, view):
    """Do the pads lie the way round the outline is drawn? None when it does not say. Leads that stand out beyond the body
    come out on the sides that have the numbers, whatever view their span is printed in; terminals under it follow the
    body's long side. Of four corner pads that has to be seen: the drawing shows them from below, a span it prints is the
    body's own size, and the land passes the body alike on both axes."""
    ext = [max(p["c"][ax] + p["s"][ax] / 2 for p in pads) - min(p["c"][ax] - p["s"][ax] / 2 for p in pads) for ax in (0, 1)]
    body = [_range(dims, "body", a) for a in ("horizontal", "vertical")]
    spans = [_range(dims, "lead_span", a) for a in ("horizontal", "vertical")]
    span = [r for r in spans if r]
    if not all(body):
        return None
    if len(span) == 1 and span[0][0] > max(b[1] for b in body) + .5:
        long = 1 if rows["top"] or rows["bottom"] else 0
        if (rows["top"] or rows["bottom"]) and (rows["left"] or rows["right"]) or min(ext) > span[0][0] - .2:
            return None
        return ext[long] > span[0][0] - .2
    if len(pads) == 4 and (view != "bottom" or any(r and abs(sum(r) - sum(b)) > .6 for r, b in zip(spans, body))):
        return None
    past = [e - sum(b) / 2 for e, b in zip(sorted(ext), sorted(body, key=sum))]
    if len(pads) == 4 and (min(past) < -.1 or abs(past[0] - past[1]) > .3):
        return None
    if any(abs(p) > 1.2 for p in past):
        return None                                          # the land is not the body's size: leads whose span was not read
    if abs(sum(body[0]) - sum(body[1])) < .4 or abs(ext[0] - ext[1]) < .2:
        return None
    return (ext[0] > ext[1]) == (sum(body[0]) > sum(body[1]))


# a land drawn as the solder side shows it: the look is asked for the side of an outline only, so the land's own caption has to say it
BELOW = re.compile(r"\b(?:bottom|under[\s-]?(?:side|neath)|(?:from|view\w*|seen|as) (?:the )?(?:below|beneath)|(?:below|beneath) view|back|rear|reverse|mirror\w*|(?:solder(?:ing)?|copper|wiring|foil|track|trace|circuit|conductor|b)"
                   r"[\s-]*(?:side|face|surface))\b|l(?:\u00f6|oe)tseite|unterseite|von unten|c\u00f4t\u00e9 (?:soudure|cuivre)|\u5e95|\u80cc\u9762|\u53cd\u9762|\u710a\u63a5\u9762|"
                   r"\u88cf\u9762|\u88cf\u5074|\u306f\u3093\u3060\u9762|\u534a\u7530\u9762", re.I)
FROM_BELOW = re.compile(r"\bbottom[\s-]*(?:view|side|layer|face)|\bunder[\s-]?(?:side|neath)|\b(?:from|as)\s+(?:the\s+)?(?:below|beneath|back|rear|bottom)|\bmirror\w*|"
                        r"\b(?:back|rear|reverse|solder(?:ing)?|copper|wiring|foil|track|b)[\s-]*(?:side|view|face)\b", re.I)
OF_LAND = re.compile(r"\b(?:lands?|pcb|boards?|pads?|holes?|layouts?|footprints?)\b", re.I)


def land_from_below(drawing, notes=""):
    """Does a land's caption, or a clause of the look's notes about the land, say that it is seen from below? Its numbers are then
    those of the mirrored land, and two reads that copied it as printed fit it."""
    return bool(BELOW.search(str(drawing.get("title") or ""))) or \
        any(FROM_BELOW.search(x) and OF_LAND.search(x) for x in re.split(r"[.;](?=\s|$)|\n", str(notes or "")))


def _ends(pads, drawing):
    """The pads of a part whose housing stands on one side of their row: a land that prints every number, as it is drawn. Turned by half a
    turn it is the part the wrong way round, so no turn is tried: a land that prints them the other way round differs ("open": not
    every number is printed, or the drawing lies another way)."""
    if _one(pads, in_mm(drawing)["dims"], False, in_mm(drawing).get("tol", TOL))[0]:
        return "open"
    each = [_rows_match(_row(pads, s), [PIN_WORD.sub("", str(n).strip()) for n in r]) for s, r in (drawing.get("pins") or {}).items() if r]
    said = {id(p) for e in each if e for p in e[0]}
    if not each or None in each or len(said) != len(pads):
        return "open"
    return "differs" if any(e[1] for e in each) else "match"          # (every pad has its number printed, some of them another one)


def numbers(pads, drawings, ends=False):
    """Do the finished pads carry the numbers the maker's drawings print at them? -> "match" (at least one drawing said to be this
    part's shows them, none contradicts), "differs", or "open" (nothing that could be compared). The footprint may stand turned by
    any quarter turn: that is the same footprint. Never mirrored: a land seen from below says nothing. ends: `_ends`."""
    lands = [d for d in drawings.get("lands") or () if d.get("for_part") == "yes" and not land_from_below(d, drawings.get("notes"))]
    said = [_ends(pads, d) for d in lands] if ends else [_numbers_in(pads, d, False) for d in lands] + \
        [_numbers_in(pads, d, True) for d in drawings.get("outlines") or () if d.get("for_part") == "yes"]
    return "differs" if "differs" in said else "match" if "match" in said else "open"


def _one_part(pads, lands, outlines):
    """The pads are exactly the land drawn for this part; the outline drawn for it breaks a limit made for lands that are not the
    maker's own. Are the two of one part all the same? Only with one land and one outline said to be this part's, on one page,
    nothing beside them that does not say whose it is, and leads that stand on these pads by every measure but three: how
    far a pad runs past its lead (TOE_OWN), a leadless body at the upper end of its tolerance (the nominal one must
    fit), and how much wider than its terminal each of two pads is (up to twice as wide). One row of terminals is looked at here only. Another pitch, width, count or thermal pad is another package's."""
    yes = [[d for d in ds if d.get("for_part") == "yes"] for ds in (lands, outlines)]
    if [len(y) for y in yes] != [1, 1] or any(d.get("for_part") != "no" for d in (*lands, *outlines) if d not in yes[0] + yes[1]):
        return False
    land, outline = yes[0][0], yes[1][0]
    if not land.get("page") or land["page"] != outline.get("page") or land.get("generic") or outline.get("generic"):
        return False
    got = check_leads(pads, in_mm(outline), makers=True)
    return got["status"] == "agrees" or got["status"] == "unproven" and got["why"] == ["the leads' width"]


PITCH_SAME = 0.015    # mm: 0.635 may be printed 0.64 or 0.65; 0.95 is not 1.0


def _makers_sizes(pads, drawing):
    """The pads with the sizes of the maker's land where those differ (pad_size, exposed_size), or None when anything else differs."""
    dims, tol = drawing.get("dims") or [], drawing.get("tol", TOL)
    differ, _ = min((_one(pads, dims, turned, tol) for turned in (False, True)), key=lambda got: (len(got[0]), len(got[1])))
    pads = [dict(p, s=list(p["s"])) for p in pads]
    for kind, v, axes in differ:
        mine = [(abs(p["s"][a] - v), a, p["s"][a]) for p in pads for a in axes if p["ep"] == (kind == "exposed_size")]
        if kind not in ("pad_size", "exposed_size") or not mine:
            return None
        _, a, was = min(mine)
        for p in pads:
            if p["ep"] == (kind == "exposed_size") and abs(p["s"][a] - was) <= SAME:
                p["s"][a] = v
    return pads


def shown(pads, drawings):
    """Do the maker's drawings show where every one of these pads is, with nothing left open and none against it? Asked of a footprint
    nothing else settles (kicad_land_check.owes_proof). Every land said to be this part's has to have the pads at these very
    places (their sizes may differ), and every outline the leads on them; a drawing that does not say whose it is counts for nothing."""
    lands, outlines = ([d for d in drawings.get(k) or () if d.get("for_part") == "yes"] for k in ("lands", "outlines"))
    if not lands and not outlines or any(d.get("generic") for d in (*lands, *outlines)):
        return False
    # a lead may stand a little off its pad's middle and fit: the pitch itself has to be the printed one, or the row's length over its gaps
    rows = [(row[-1]["c"][a] - row[0]["c"][a], [y["c"][a] - x["c"][a] for x, y in zip(row, row[1:]) if y["c"][a] - x["c"][a] > SAME])
            for a in (0, 1) for row in _Forms(pads, a)._rows_of_pads() if row[-1]["c"][a] - row[0]["c"][a] > SAME]
    rows = [r for r in rows if r[1]]
    for d in map(in_mm, (*lands, *outlines)):
        for x in d.get("dims") or ():
            v = _near(x, 0)[0] or 0
            if x.get("kind") in ("pitch", "lead_pitch") and not any(abs(step - v) <= PITCH_SAME for _, steps in rows for step in steps) or \
                    x.get("kind") in ("row_length", "lead_row_length") and not any(abs(long - v) / round(long / min(steps)) <= PITCH_SAME for long, steps in rows):
                return False
    for d in map(in_mm, lands):
        same = _makers_sizes(pads, d)
        if same is None or check(same, d)["status"] != "agrees":
            return False
    said = [check_leads(pads, in_mm(d))["status"] for d in _whole(_from_lands(outlines, lands))]
    return set(said) == {"agrees"} if not lands else "differs" not in said or _one_part(pads, drawings.get("lands") or [], drawings.get("outlines") or [])


def verdict(pads, drawings, named=False, bare=0, ends=False, sided=False):
    """What the maker's drawings (drawing_read.read) say of these pads -> {"status", "why", "page", "land", "leads"}:

    maker     the pads are the maker's own printed copper
    leads     every lead of the maker's package drawing lies on its pad (the copper is not the maker's, or none is printed)
    differs   a lead stands off its pad, or the pads or the thermal pad are not as many
    unproven  something was drawn, but not enough to show either
    none      nothing was compared (no key, no PDF, no drawing): never a pass. "waiting": your assistant's answer is due

    "land" and "leads" say what each kind of drawing gave on its own (agrees | differs | unproven | None: none printed);
    "own" (with maker and leads): the pages say this drawing is this part's, it shows every pad (not a series with a broken
    row), and every other land or outline said to be this part's agrees too; with maker: no outline
    differs (but `_one_part`), and of two or more all agree (a single one that settles nothing is let pass).
    "numbers" (more than two pads): `numbers`. "pads": how many the footprint has.
    "turned" (with maker): more pads on two sides than on the others, and they fit only with the drawing turned by 90 degrees.
    "off" how far in mm the pads are from the printed land, at the dimension they are farthest from (None: not said).
    "short": a hole is smaller than the least size the maker prints (left out of "off"), and the lead is not shown to go in (True) or is.
    named: the footprint was taken by its name, not built from a read of this datasheet (_from_lands).
    "unread": the pages of plain lands with this many pads that print letters only, when no number of any land was read.
    "rows": [page, title] of each land that these pads are, when the look copied several and said of none that it is this part's.
    bare: how many locating holes it has beside its pads (`pegs`); "pegs" gives it back: where they are was not compared.
    ends: it matters from which end the pads are counted (crosscheck.ends_open): "numbers" is said of two pads too, and "ends" gives it back.
    sided: two pads under a housing on one side of them (crosscheck.one_sided): only a land that prints both numbers the other way round is
    said, as "differs"."""
    if drawings.get("status") != "read":
        return {"status": "waiting" if drawings.get("status") == "waiting" else "none",
                "why": [str(drawings.get("why") or "no drawing")], "page": None, "land": None, "leads": None, "off": None}
    land, lp, own = _judge(pads, drawings.get("lands") or [], check)
    outlines = drawings.get("outlines") or []
    leads, ep, own_leads = _judge(pads, _from_lands(outlines, drawings.get("lands") or []) if named else outlines, check_leads)
    copies = [d for d in drawings.get("lands") or [] if d.get("for_part") != "no"]
    # the lands this part's may be were seen and not one number of them read (letters, and a table for another page's code)
    unread = [] if any(d.get("dims") for d in copies) or leads and leads["status"] == "differs" else \
        [d.get("page") for d in copies if d.get("pad_shape") == "plain" and d.get("page") and d.get("pads_drawn") in _pads_counted(pads)]
    # ... or the look wrote the table out, a land for each row, and could not say which is this part's: the rows these pads are
    rows = [] if unread or any(d.get("for_part") == "yes" for d in drawings.get("lands") or ()) or leads and leads["status"] == "differs" else \
        [[d.get("page"), str(d.get("title") or "")] for d in copies if d.get("pad_shape") == "plain" and not d.get("generic") and check(pads, in_mm(d))["status"] == "agrees"]
    out = {"land": land and land["status"], "leads": leads and leads["status"], **({"unread": unread} if unread else {}), **({"rows": rows} if len(copies) > 1 and rows else {}), "off": (land or {}).get("off"), "pads": len(pads), "pegs": bare,
           "numbers": numbers(pads, drawings, ends) if ends or len(pads) > 2 else "differs" if sided and numbers(pads, drawings, True) == "differs" else None, **({"ends": True} if ends else {})}
    if (land or {}).get("short"):                     # a hole of ours under the maker's least: only his thickest lead can say that it fits
        ours, his = land["short"]
        lead = _thickest(outlines, his)
        out["short"] = not lead or lead[0] > ours
        land = dict(land, why=land["why"] + [f"the lead {'is' if out['short'] else 'goes in, it is'} up to {lead[0]:.2f} mm thick{lead[1]}"
                                             if lead else "the drawing does not show that the lead goes in"])
    if out["land"] == "agrees":
        said = [check_leads(pads, in_mm(d))["status"] for d in _whole([d for d in outlines if d.get("for_part") == "yes"])]
        return dict(out, status="maker", why=[], page=lp, turned=bool(land.get("turned")) and _uneven(pads),
                    # one outline that settles nothing is common; beside a second one it may be another package's
                    own=own and (len(said) < 2 or set(said) == {"agrees"}) and (
                        "differs" not in (*said, out["leads"]) or _one_part(pads, drawings.get("lands") or [], outlines)))
    mine = [d for d in drawings.get("lands") or [] if d.get("for_part") == "yes" and not d.get("generic")]
    counts = [d.get("pads_drawn") for d in mine]
    split = [_pieces_differ(pads, d) for d in mine]
    if split and all(split):                          # nine squares with the board's vias between them are not one solid pad
        return dict(out, status="differs", why=[split[0]], page=lp)
    if counts and all(n and n not in _pads_counted(pads) for n in counts):   # the maker solders another number of pads, however the leads fit
        return dict(out, status="differs", why=land["why"] if land else [f"the maker's land has {counts[0]} pads, the footprint "
                                                                          f"{len(pads)}"], page=lp)
    if out["leads"] == "agrees":
        return dict(out, status="leads", why=land["why"] if land else [], page=ep, own=own_leads and (named or not leads.get("tab")))   # (a tab's pad built from a read: its length was not compared)
    if out["leads"] == "differs":
        return dict(out, status="differs", why=leads["why"], page=ep)
    if land or leads:
        return dict(out, status="unproven", why=(land or leads)["why"], page=lp if land else ep)
    return dict(out, status="none", why=["the pages show neither the maker's land nor the package's leads"], page=None)
