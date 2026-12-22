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
Pad numbers are not compared here (the pinout checks do that), only how many pads there are."""
import math

TOL = 0.03            # mm between a printed land dimension and the pads: two roundings (inches printed to a mil)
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
        else:
            self._eq({0: 1})
        for row in self.lines():
            steps = [b - a for a, b in zip(row, row[1:])]
            if len(row) > 2 and max(steps) - min(steps) <= 2 * SAME:
                ix = [self.col(x) for x in row]
                for a, b, d in zip(ix, ix[1:], ix[2:]):
                    self._eq({a: 1, d: 1}, {b: 2})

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
        elif kind in ("pitch", "gap", "row_length"):
            for row in self._rows_of_pads():
                pairs = [(row[0], row[-1])] if kind == "row_length" else zip(row, row[1:])
                for a, b in pairs:
                    d = b["c"][ax] - a["c"][ax]
                    out.append(self._pair(a, b, d, 1 if kind == "gap" else 0))
        elif kind in ("centres", "outer", "inner"):
            for i, a in enumerate(self.pads):
                for b in self.pads[i + 1:]:
                    lo, hi = (a, b) if a["c"][ax] <= b["c"][ax] else (b, a)
                    d = hi["c"][ax] - lo["c"][ax]
                    if d > SAME and not (kind != "centres" and (a["ep"] or b["ep"])):
                        out.append(self._pair(lo, hi, d, {"centres": 0, "inner": 1, "outer": -1}[kind]))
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


def pads_of(text):
    """The pads of a .kicad_mod text for `check`: [{"num", "c": (x, y), "s": (w, h), "hole": (w, h), "ep"}], centred;
    pads of one number that touch are one pad (a thermal pad in tiles, its vias)."""
    from . import librarian as L
    rows = [dict(num=str(p[0]), x0=p[1] - p[3] / 2, x1=p[1] + p[3] / 2, y0=p[2] - p[4] / 2, y1=p[2] + p[4] / 2,
                 hole=(p[6], p[7])) for p in L.land_holes(text)]
    out = []
    for r in sorted(rows, key=lambda r: -(r["x1"] - r["x0"]) * (r["y1"] - r["y0"])):
        same = next((q for q in out if r["num"] and q["num"] == r["num"] and r["x0"] <= q["x1"] and q["x0"] <= r["x1"]
                     and r["y0"] <= q["y1"] and q["y0"] <= r["y1"]), None)
        if same is None:
            out.append(r)
        else:
            same.update(x0=min(same["x0"], r["x0"]), x1=max(same["x1"], r["x1"]), y0=min(same["y0"], r["y0"]),
                        y1=max(same["y1"], r["y1"]), hole=(0.0, 0.0) if not any(same["hole"]) else same["hole"])
    if not out:
        return []
    cx = (min(r["x0"] for r in out) + max(r["x1"] for r in out)) / 2
    cy = (min(r["y0"] for r in out) + max(r["y1"] for r in out)) / 2
    pads = [{"num": r["num"], "c": ((r["x0"] + r["x1"]) / 2 - cx, (r["y0"] + r["y1"]) / 2 - cy),
             "s": (r["x1"] - r["x0"], r["y1"] - r["y0"]), "hole": r["hole"], "ep": False} for r in out]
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
    return dict(drawing, unit="mm", dims=[dict(d, **{f: round(d[f] * k, 4) for f in ("value", "min", "max")
                                                     if isinstance(d.get(f), (int, float))}) for d in drawing.get("dims") or []])


def _near(d, tol):
    """A printed dimension's value for the comparison, and how far the pads may be from it: a range printed as min and max
    is met anywhere inside it, and proves a size only when it is narrow."""
    lo, hi, v = d.get("min"), d.get("max"), d.get("value")
    if v is None and lo is not None and hi is not None:
        return (lo + hi) / 2, (hi - lo) / 2 + tol, hi - lo <= 2 * tol
    v = v if v is not None else lo if lo is not None else hi
    return v, tol, d.get("value") is not None


def _one(pads, dims, turned):
    forms = [_Forms(pads, 0), _Forms(pads, 1)]
    differ, unsure, holes = [], [], []
    todo = []
    for d in dims:
        kind, (v, tol, exact) = d.get("kind"), _near(d, TOL)
        if kind not in LAND_KINDS or v is None:
            continue
        if kind == "hole":
            holes.append((v, tol))
            continue
        axes = {"horizontal": (0,), "vertical": (1,)}.get(d.get("axis"), (0, 1))
        todo.append((kind, v, tol, exact, tuple(1 - a for a in axes) if turned else axes))
    again = True
    while again:                                      # a measure two things share is settled once the others fix one of them
        again, left = False, []
        for kind, v, tol, exact, axes in todo:
            if not any(abs(f[0] - v) <= tol + 1e-9 for a in axes for f in forms[a].forms(kind)):
                differ.append((kind, v, axes))
                continue
            got = exact and [forms[a].add(kind, v, tol) for a in axes]
            if got and False in got and len(axes) == 1:
                left.append((kind, v, tol, exact, axes))
            again = again or bool(got and True in got)
        again, todo = again and len(left) < len(todo), left
    unsure = [("across" if a else "along") + " " + w for a in (0, 1) for w in forms[a].free()]
    drilled = {round(h, 3) for p in pads for h in p["hole"] if h}
    for h in drilled:
        if not any(abs(h - v) <= tol for v, tol in holes):
            (differ if holes else unsure).append(("hole", h, ()) if holes else f"hole {h:g}")
    return differ, unsure


def _said(d, pads, turned):
    kind, v, axes = d
    if kind == "hole":
        return f"a hole of {v:g} mm the drawing does not print"
    have = sorted({round(f[0], 2) for a in axes for f in _Forms(pads, a).forms(kind)}, key=lambda x: abs(x - v))[:2]
    return f"{kind} {v:g} mm in the drawing" + (f", {' / '.join(f'{h:g}' for h in have)} mm in the pads" if have else ", none in the pads")


def check(pads, drawing):
    """pads (pads_of, or a list like it) against one land drawing {"pads_drawn", "dims": [{"kind", "axis", "value" or
    "min" / "max", in mm}]} -> {"status": "agrees" | "differs" | "unproven", "why": [...]}. The drawing may stand turned
    by 90 degrees."""
    n = drawing.get("pads_drawn")
    if not pads:
        return {"status": "unproven", "why": ["the footprint has no pads"]}
    if n and n != len(pads):
        return {"status": "differs", "why": [f"the drawing shows {n} pads, the footprint has {len(pads)}"]}
    best = None
    for turned in (False, True):
        differ, unsure = _one(pads, drawing.get("dims") or [], turned)
        got = (len(differ), len(unsure), turned, differ, unsure)
        best = got if best is None or got[:2] < best[:2] else best
    _, _, turned, differ, unsure = best
    if differ:
        return {"status": "differs", "why": [_said(d, pads, turned) for d in differ]}
    if unsure or not n:
        return {"status": "unproven", "why": unsure or ["how many pads the drawing shows"]}
    return {"status": "agrees", "why": []}
