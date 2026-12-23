"""Harder footprints for footprint_gen: ball grids, pin headers, connectors and odd shapes.

package_type (package_schema.json), all built by build() below and reached through footprint_gen.build():

  bga         BGA / LGA / CSP / WLCSP: rows x cols balls at pitch (pitch_y), lettered A, B, ... from the top
              skipping I O Q S X Z (JEDEC JEP95), then AA, AB, ...; numbered 1.. from the left. Missing balls from
              `depopulated` (names or ranges "E5:H8") or a `ball_map` (one string per row, "-" or "." = no ball).
              Land: the datasheet's land_diameter, else IPC-7351B from the nominal ball size (collapsing balls
              shrink 25 % from 0.55 mm up, 20 % from 0.25 mm, 15 % below; non-collapsing grow 5 %; LGA lands
              = terminal). NSMD (copper = land, mask opening 0.05 bigger all round) or SMD (copper 0.05 bigger,
              mask opening = land). Courtyard = body + 2.0 / 1.0 / 0.5 mm (density A / B / C, KLC uses 1.0).
  pin_header  1 or 2 columns (cols) of rows pins at pitch. Through-hole: pin 1 at the origin, square pad 1,
              round others (KiCad's drill/pad table per pitch unless drill / land_diameter are given). SMD:
              pads from `land` (or KiCad's table), single-row SMD headers alternate left/right from pin 1.
  connector   any connector from the datasheet's recommended PCB layout, as a pad_table (below): signal pads,
              mounting pads (MP), shield tabs (SH), NPTH locating holes, slots, keep-outs. THT pads without a
              size get KiCad's connector rule (pad = drill + 1.0, no wider than pitch - 0.8 across the row).
  custom      the escape hatch for odd shapes: a pad_table with polygon pads, slots, paste split into windows
              and thermal vias for big pads.

pad_table: the dimension drawing as a table, in the drawing's own frame so an LLM can copy it without arithmetic:
  unit (mm | mil | in), y_axis (up | down), view (top | bottom: bottom views are mirrored), origin (what the
  drawing's 0,0 is: center | pin1 | datum), center_at (the package centre in drawing coordinates when the origin is
  not the centre; default the middle of the pads), footprint_origin (center | pin1; default pin1 when there are
  through-hole pins, as KiCad does), default_pad, pads[], arrays[] (a row of equal pads: count, pitch dx/dy),
  body (rectangle) and keepouts[]. Everything is converted to mm, KiCad's y-down top view and the chosen origin.

check_pad_table() checks a table before it becomes copper: units (mils typed as mm), pad count against pin_count,
duplicate / missing numbers, overlapping pads, pitch regularity along each row, mirror symmetry (an odd pad out in
an otherwise symmetric pattern is usually a misread number), pin 1 at the end of its row and at 0,0 when the
drawing says the origin is pin 1, drill vs pad (annular ring). Errors stop build(); warnings land in the report.

Courtyard for connector / custom / pin_header: the union of every pad and the body (and the lead span of SMD
headers), each grown by the courtyard excess (0.5 mm for connectors, KLC F5.3) and rounded out to 0.01 mm, traced
as one rectilinear outline (falls back to the bounding box when the pieces don't touch).
"""
import math, re
from collections import Counter

UNIT = {"mm": 1.0, "mil": 0.0254, "in": 25.4}
JEDEC_SKIP = set("IOQSXZ")
LETTERS = [c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in JEDEC_SKIP]          # 20 row letters
ALL_LETTERS = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
# Pads that are not pins. KiCad's library names them MP (mounting) and SH (shield), holes "" (kicad-footprints f8440fa:
# 4400+ MP / SH pads; no MH / MTG / MOUNT / MECH / NPTH, kept because datasheet tables use them). Never a bare letter:
# H and S (and G, R, T) name BGA ball rows, audio-jack contacts (S = sleeve), rotary-encoder switch pins (S1, S2) and
# edge-connector fingers (H), all of them pins.
MOUNT = re.compile(r"^((MP|MH|SH|MTG|MOUNT|MECH|NPTH)\d*)?$", re.I)
PIN_ROLES = ("pin", "thermal")                                                    # numbered pads that are pins


LETTERED = re.compile(r"([A-Za-z]+)0*(\d+)")


def pin_one(nums):
    """The number pin 1 goes by: "1", "A1" (a ball grid, a USB-C row), or the first contact of a connector whose
    contacts are lettered as printed, when most of the pins share one letter prefix and it starts at 1: a SIM socket's
    C1, C2, C3, C5, C6, C7 beside its card-detect CD1, CD2 (Molex 47553-2001, MCP test 2026-12-12: an honest read that
    kept the printed names was refused as "no pad numbered 1", and one renumbered to pass disagreed with the check
    read). A jack's G, R1, S1, T1 shares no prefix and still has no pin 1. None when there is none. Mounting and
    shield pads (MOUNT: MP1, MH2, SH3 ...) are no pins: never pin 1, and not counted (review 2026-12-15: a footprint
    with pins 2 and 3 beside MP1, MP2, MP3 passed the "no pad numbered 1" check on MP1)."""
    nums = [str(n) for n in nums if n]
    for n in ("1", "A1"):
        if n in nums:
            return n
    seen = {n for n in nums if not MOUNT.fullmatch(n)}
    split = {n: LETTERED.fullmatch(n) for n in seen}
    pre = Counter(m.group(1).upper() for m in split.values() if m)
    if not pre:
        return None
    p, k = pre.most_common(1)[0]
    if k < 2 or 2 * k <= len(seen):
        return None
    return next((n for n in sorted(seen) if split[n] and split[n].group(1).upper() == p and int(split[n].group(2)) == 1),
                None)
BGA_EXCESS = {"A": 2.0, "B": 1.0, "C": 0.5}
USB_C_POWER_6 = {"A5", "A9", "A12", "B5", "B9", "B12"}    # the 6-pin USB-C power receptacle: CC1, CC2, VBUS, ground (no A1 / B1)


def no_pin_one_needed(nums):
    """True for pad names that have no pad "1" or "A1" by their nature, so the pin 1 check has nothing to find: the 6-pin
    USB-C power receptacle (A5, A9, A12, B5, B9, B12), exactly. Mounting and shield pads are not pins. Any other set
    stays held (review of #489: a 16-pin table that lost its A1 and B1 rows, or a VBUS read as A8, looks like a subset
    too), and so does a jack's G, R1, S1, T1 and a ball grid that lost its A1 (footprint_check accepts that on a built
    footprint; a datasheet's pad table stays held). Another real subset goes into this set by name."""
    pins = {str(n) for n in nums if n and not MOUNT.fullmatch(str(n))}
    return pins == USB_C_POWER_6


CONN_EXCESS = {"A": 0.5, "B": 0.5, "C": 0.5}                                      # KLC F5.3: connectors 0.5 mm
CUSTOM_EXCESS = {"A": 0.5, "B": 0.25, "C": 0.1}
NSMD_MASK = 0.05                                     # NSMD mask opening this much bigger than the land, all round
SMD_GROW = 0.05                                      # SMD-defined: copper this much bigger, mask = land
TH_RING, TH_RING_MIN, TH_PAD_GAP = 0.5, 0.15, 0.8    # KiCad connector generator: annular ring, minimum, pad-to-pad
# KiCad pin header tables: pitch -> (drill, pad diameter) for through-hole, (pad length, width, centre) for SMD
HEADER_TH = {2.54: (1.0, 1.7), 2.0: (0.8, 1.35), 1.27: (0.65, 1.0), 1.0: (0.5, 0.85)}
HEADER_SMD = {2.54: (3.15, 1.0, 2.525), 2.0: (2.58, 1.0, 2.085), 1.27: (2.4, 0.74, 1.95), 1.0: (2.0, 0.5, 1.65)}
HEADER_SMD1 = {2.54: (2.51, 1.0, 1.655), 2.0: (2.35, 0.85, 1.175), 1.27: (3.0, 0.65, 1.5), 1.0: (1.75, 0.6, 0.875)}  # 1 row
GRID = 0.01
# What no footprint is (fuzz 2026-12-06: none of these had a limit, and a slipped digit or a unit hung the generator or
# was written as it stood). The pad table's own unit check takes 200 mm of pads as mils; a 1 x 40 header is 102 mm.
MAX_EXTENT = 300.0                                   # pads, body and courtyard across, mm
MAX_EXCESS = 10.0                                    # courtyard_excess, mm (density A's ball grid is 2.0)
MAX_HEADER_PITCH = 20.0                              # a header pitch in mm; the mil pitches start at 39
MAX_HEADER_ROWS = 200                                # as a ball grid's rows / cols
MAX_TABLE_PADS = 5000                                # pad_table pads + arrays (the checks compare pads in pairs)
MIN_TABLE_PAD = 0.05                                 # a pad_table pad or hole, mm (the smallest lands are 0.1 mm or so)
MAX_VIAS = 2500                                      # thermal_vias nx x ny on one pad
# IPC-7351B land approximation for collapsing BGA balls (nominal ball -> nominal land, mm): 25 % smaller from 0.55 mm,
# 20 % from 0.25 mm, 15 % below. Source: IPC-7351B section 14 (BGA), table "Collapsing ball land approximation", as
# reproduced in maker app notes; not re-checked online (ipc.org and the usual mirrors are blocked here). KiCad's
# library agrees where it names both sizes (Ball0.25 -> Pad0.2, Ball0.3 -> 0.25, Ball0.5 -> 0.4); it has no 0.17 mm ball.
IPC_BGA_COLLAPSING = ((0.75, 0.55), (0.65, 0.50), (0.60, 0.45), (0.55, 0.40), (0.50, 0.40), (0.45, 0.35), (0.40, 0.30),
                      (0.35, 0.30), (0.30, 0.25), (0.25, 0.20), (0.20, 0.17), (0.17, 0.15), (0.15, 0.13))


def _F():
    from . import footprint_gen
    return footprint_gen


def _dim(v):
    return _F().dim(v)


def _r4(x):
    return round(x + 0.0, 4)


# ---------------------------------------------------------------- BGA naming
def row_name(i, jedec=True):
    """0 -> A, 19 -> Y, 20 -> AA (JEDEC JEP95: I O Q S X Z are never used as row letters)."""
    L = LETTERS if jedec else ALL_LETTERS
    if i < len(L):
        return L[i]
    i -= len(L)
    return L[i // len(L)] + L[i % len(L)]


def ball_index(name, jedec=True, rows=200):
    """'AB12' -> (row, col) zero-based, or None."""
    m = re.fullmatch(r"([A-Z]{1,2})(\d+)", str(name).strip().upper())
    if not m:
        return None
    names = {row_name(i, jedec): i for i in range(rows)}
    return (names[m.group(1)], int(m.group(2)) - 1) if m.group(1) in names else None


def bga_balls(spec):
    """[(name, row, col)] of the populated balls, row-major from A1."""
    rows, cols = spec["rows"], spec["cols"]
    if not all(isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 200 for v in (rows, cols)):
        raise ValueError(f"rows / cols must be whole numbers from 1 to 200 (got {rows!r} x {cols!r})")
    jedec = spec.get("row_letters", "jedec") == "jedec"
    if spec.get("ball_map"):
        bm = spec["ball_map"]
        if len(bm) != rows or any(len(r.replace(" ", "")) != cols for r in bm):
            raise ValueError(f"ball_map must have {rows} rows of {cols} characters (one per column, '-' or '.' = no ball); "
                             f"got {len(bm)} rows of {sorted({len(r.replace(' ', '')) for r in bm})}")
        have = {(i, j) for i, r in enumerate(bm) for j, ch in enumerate(r.replace(" ", "")) if ch not in "-._0"}
    else:
        have = {(i, j) for i in range(rows) for j in range(cols)}
    for item in spec.get("depopulated") or []:
        a, _, b = str(item).partition(":")
        ia, ib = ball_index(a, jedec, rows), ball_index(b or a, jedec, rows)
        if ia is None or ib is None or max(ia[0], ib[0]) >= rows or max(ia[1], ib[1]) >= cols:
            raise ValueError(f"depopulated {item!r}: not a ball of a {rows} x {cols} grid "
                             f"(rows {row_name(0, jedec)}..{row_name(rows - 1, jedec)}, columns 1..{cols})")
        for i in range(min(ia[0], ib[0]), max(ia[0], ib[0]) + 1):
            for j in range(min(ia[1], ib[1]), max(ia[1], ib[1]) + 1):
                have.discard((i, j))
    if not have:
        raise ValueError(f"no balls left: depopulated / ball_map remove every ball of the {rows} x {cols} grid "
                         "(check the ranges)")
    return [(f"{row_name(i, jedec)}{j + 1}", i, j) for i, j in sorted(have)]


def bga_land(spec):
    """(land diameter, rule text): the datasheet's land_diameter, else the IPC-7351B land for ball_diameter."""
    if spec.get("land_diameter"):
        return _dim(spec["land_diameter"])[1], "datasheet land"
    if not spec.get("ball_diameter"):
        raise ValueError("bga needs ball_diameter (or the datasheet's land_diameter)")
    return ipc_bga_land(_dim(spec["ball_diameter"])[1], spec.get("ball_type", "collapsing"))


def bga_body(spec, land=None):
    """(half x, half y, note): the body as the footprint draws it (x along the columns, y along the rows). A body the
    ball grid fits only turned, or whose long side runs across the grid's long side, is turned a quarter turn; note
    says so (else None). step_gen uses the same body so the 3D model sits on the courtyard and fab outline."""
    rows, cols, e = spec["rows"], spec["cols"], spec["pitch"]
    ey = spec.get("pitch_y") or e
    if land is None:
        land = bga_land(spec)[0]
    bx, by = _dim(spec["body_length"])[1] / 2, _dim(spec["body_width"])[1] / 2
    gx, gy = (cols - 1) * e / 2, (rows - 1) * ey / 2
    turned = None
    if (gx + land / 2 > bx or gy + land / 2 > by) and gx + land / 2 <= by and gy + land / 2 <= bx:
        # a datasheet gives the body as length x width and the ball grid as rows x columns with no shared axis
        # (TPS628436YKA: 3 x 2 at 0.35 mm, body 1.05 x 0.797): the grid fits the body turned a quarter turn
        bx, by = by, bx
        turned = f"body {2 * by:g} x {2 * bx:g} mm turned to {2 * bx:g} x {2 * by:g} to fit the {rows} x {cols} grid"
    elif (gx - gy) * (bx - by) < -1e-9 and gx + land / 2 <= by and gy + land / 2 <= bx:
        # the grid is long one way and the body the other (CY14U256LA: 6 x 8 balls, body read as 10 x 6 mm): the
        # long side of a BGA body runs with the long side of its ball grid
        bx, by = by, bx
        turned = f"body {2 * by:g} x {2 * bx:g} mm turned to {2 * bx:g} x {2 * by:g} to run with the {rows} x {cols} grid"
    return bx, by, turned


def ipc_bga_land(ball, ball_type="collapsing"):
    """IPC-7351B land diameter for a nominal ball (or LGA terminal) diameter. Returns (land, rule text)."""
    if ball_type == "lga":
        return round(ball, 3), "LGA land = terminal size"
    if ball_type == "non_collapsing":
        d = ball * 1.05
        return round(math.floor(d / 0.01 + 0.5) * 0.01, 2), "non-collapsing ball: land 5 % larger"
    red = 0.25 if ball >= 0.55 - 1e-9 else 0.20 if ball >= 0.25 - 1e-9 else 0.15
    hit = next((land for b, land in IPC_BGA_COLLAPSING if abs(b - ball) < 1e-6), None)
    if hit is not None:                                   # a ball size the IPC table lists: its land
        return hit, f"collapsing ball {ball:g} mm: land {round(red * 100)} % smaller (IPC-7351B table)"
    g = 0.05 if ball >= 0.25 - 1e-9 else 0.01             # between table sizes: the table's rounding (0.05 mm; 0.01 mm
    d = (math.floor(ball * (1 - red) / g + 0.5) if g > 0.01 else math.ceil(round(ball * (1 - red) / g, 6))) * g  # up below 0.25)
    return round(d, 3), f"collapsing ball {ball:g} mm: land {round(red * 100)} % smaller"


# ---------------------------------------------------------------- geometry helpers
def pad_bbox(p):
    """(x1, y1, x2, y2) of a pad's copper (rotation and polygons included)."""
    if p.get("poly"):
        xs, ys = [q[0] for q in p["poly"]], [q[1] for q in p["poly"]]
        return min(xs), min(ys), max(xs), max(ys)
    w, h, rot = p["w"], p["h"], p.get("rot", 0) % 180
    if abs(rot - 90) < 1e-6:
        w, h = h, w
    elif rot:
        c, s = abs(math.cos(math.radians(rot))), abs(math.sin(math.radians(rot)))
        w, h = w * c + h * s, w * s + h * c
    return p["x"] - w / 2, p["y"] - h / 2, p["x"] + w / 2, p["y"] + h / 2


def _pt_in_poly(x, y, pts):
    inside = False
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _seg_dist(px, py, a, b):
    (x1, y1), (x2, y2) = a, b
    dx, dy = x2 - x1, y2 - y1
    t = 0 if dx == dy == 0 else max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - x1 - t * dx, py - y1 - t * dy)


def _pad_dist(px, py, p):
    """Distance from a point to a pad's copper outline (0 inside)."""
    if p.get("poly"):
        if _pt_in_poly(px, py, p["poly"]):
            return 0.0
        return min(_seg_dist(px, py, a, b) for a, b in zip(p["poly"], p["poly"][1:] + p["poly"][:1]))
    x1, y1, x2, y2 = pad_bbox(p)
    w, h = x2 - x1, y2 - y1
    r = min(w, h) / 2 if p["shape"] in ("circle", "oval") else _corner(p) if p["shape"] == "roundrect" else 0.0
    dx = max(abs(px - p["x"]) - (w / 2 - r), 0)
    dy = max(abs(py - p["y"]) - (h / 2 - r), 0)
    return max(math.hypot(dx, dy) - r, 0.0)


def _corner(p):
    return min(0.25, 0.25 * min(p["w"], p["h"]))


def _pad_gap(a, b):
    """Copper gap between two non-polygon pads (negative = overlap), their round ends and corners included, the same
    measure footprint_check uses on the written footprint. A pad turned by an odd angle is its square-cornered box."""
    from .footprint_check import _rect_gap

    def rect(p):
        x1, y1, x2, y2 = pad_bbox(p)
        w, h = x2 - x1, y2 - y1
        odd = abs(p.get("rot", 0) / 90 - round(p.get("rot", 0) / 90)) > 1e-6
        r = 0.0 if odd else min(w, h) / 2 if p["shape"] in ("circle", "oval") else _corner(p) if p["shape"] == "roundrect" else 0.0
        return {"x": p["x"], "y": p["y"], "w": w, "h": h, "r": r}
    return _rect_gap(rect(a), rect(b))


def _interior_point(pts):
    """A point well inside a polygon (centroid when it is inside, else the best of a grid)."""
    cx, cy = sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)
    edge = lambda x, y: min(_seg_dist(x, y, a, b) for a, b in zip(pts, pts[1:] + pts[:1]))
    best = (edge(cx, cy), cx, cy) if _pt_in_poly(cx, cy, pts) else (-1, cx, cy)
    xs, ys = [x for x, _ in pts], [y for _, y in pts]
    for i in range(1, 24):
        for j in range(1, 24):
            x = min(xs) + (max(xs) - min(xs)) * i / 24
            y = min(ys) + (max(ys) - min(ys)) * j / 24
            if _pt_in_poly(x, y, pts):
                d = edge(x, y)
                if d > best[0] * 1.5:
                    best = (d, x, y)
    if best[0] <= 0:
        raise ValueError("polygon pad has no inside (check its points)")
    return best


def _poly_ring(p):
    """A through-hole polygon pad: the copper ring round its hole (at the pad's x/y), the polygon edge's least
    distance from the hole's rim (negative when the hole is not inside the polygon)."""
    pts, (dw, dh) = p["poly"], p["drill"]
    r = min(dw, dh) / 2                                    # a slot: its centre line, the short side's radius round it
    a = math.radians(p.get("rot") or 0) + (math.pi / 2 if dh > dw else 0)
    half = (max(dw, dh) - min(dw, dh)) / 2
    edges = list(zip(pts, pts[1:] + pts[:1]))
    ring = math.inf
    for k in range(9):
        t = half * (k / 4 - 1)
        x, y = p["x"] + t * math.cos(a), p["y"] + t * math.sin(a)
        d = min(_seg_dist(x, y, u, v) for u, v in edges)
        ring = min(ring, d - r if _pt_in_poly(x, y, pts) else -d - r)
    return ring


def _poly_area(pts):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2


def _rup(x):
    return round(math.ceil(round(x / GRID, 6)) * GRID, 2)


def _rdn(x):
    return round(math.floor(round(x / GRID, 6)) * GRID, 2)


def union_outline(rects):
    """Outer outline of the union of axis-aligned rectangles (holes filled) as a list of corner points, or None when
    the rectangles form more than one island."""
    xs = sorted({v for r in rects for v in (r[0], r[2])})
    ys = sorted({v for r in rects for v in (r[1], r[3])})
    nx, ny = len(xs) - 1, len(ys) - 1
    cov = [[False] * ny for _ in range(nx)]
    for x1, y1, x2, y2 in rects:
        i1, i2, j1, j2 = xs.index(x1), xs.index(x2), ys.index(y1), ys.index(y2)
        for i in range(i1, i2):
            for j in range(j1, j2):
                cov[i][j] = True
    # flood the outside (one cell of margin) so enclosed holes count as filled
    out = set()
    stack = [(-1, -1)]
    while stack:
        i, j = stack.pop()
        if (i, j) in out or not (-1 <= i <= nx and -1 <= j <= ny):
            continue
        if 0 <= i < nx and 0 <= j < ny and cov[i][j]:
            continue
        out.add((i, j))
        stack += [(i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)]
    filled = lambda i, j: 0 <= i < nx and 0 <= j < ny and (i, j) not in out
    cells = [(i, j) for i in range(nx) for j in range(ny) if filled(i, j)]
    seen, stack = set(), [cells[0]]
    while stack:                                           # one island?
        c = stack.pop()
        if c in seen or not filled(*c):
            continue
        seen.add(c)
        stack += [(c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)]
    if len(seen) != len(cells):
        return None
    edges = {}                                             # directed boundary edges, filled cell on the right (y down)
    for i, j in cells:
        if not filled(i, j - 1):
            edges.setdefault((xs[i], ys[j]), []).append((xs[i + 1], ys[j]))
        if not filled(i + 1, j):
            edges.setdefault((xs[i + 1], ys[j]), []).append((xs[i + 1], ys[j + 1]))
        if not filled(i, j + 1):
            edges.setdefault((xs[i + 1], ys[j + 1]), []).append((xs[i], ys[j + 1]))
        if not filled(i - 1, j):
            edges.setdefault((xs[i], ys[j + 1]), []).append((xs[i], ys[j]))
    start = min(edges)
    loop, cur, prev_dir = [start], start, None
    total = sum(len(v) for v in edges.values())
    for _ in range(total):
        cands = edges[cur]
        if len(cands) > 1 and prev_dir:                    # pinch point: keep turning right (stay on this island)
            cands.sort(key=lambda q: _turn(prev_dir, (q[0] - cur[0], q[1] - cur[1])))
        nxt = cands.pop(0)
        prev_dir = (nxt[0] - cur[0], nxt[1] - cur[1])
        cur = nxt
        if cur == start:
            break
        loop.append(cur)
    pts = []                                               # drop collinear corners
    for k, p in enumerate(loop):
        a, b = loop[k - 1], loop[(k + 1) % len(loop)]
        if (p[0] - a[0]) * (b[1] - p[1]) - (p[1] - a[1]) * (b[0] - p[0]) != 0:
            pts.append(p)
    return pts


def _turn(d0, d1):
    """Sort key at a pinch point: right turn (towards the filled side, y down) first, then straight, then left."""
    sg = lambda v: ((v[0] > 0) - (v[0] < 0), (v[1] > 0) - (v[1] < 0))
    a, b = sg(d0), sg(d1)
    cross = a[0] * b[1] - a[1] * b[0]
    return 0 if cross > 0 else 1 if cross == 0 else 2


# ---------------------------------------------------------------- pad table -> pads
def _num(v):
    return "" if v is None else str(v)


def _over(base, own):
    """default_pad overlaid with a pad's (or an array's) own keys. A size the pad gives replaces the inherited one
    whole: own w/h drop the default's d, own d drops its w/h, own drill without drill_h drops its drill_h. A round
    default (d 0.6) beat the 1.8 x 0.9 a shield slot gave, so the slot was refused for its drill (MCP test 2026-12-04)."""
    own = {k: v for k, v in own.items() if v is not None}
    out = dict(base)
    if "w" in own or "h" in own:
        out.pop("d", None)
    if "d" in own:
        out.pop("w", None)
        out.pop("h", None)
    if "drill" in own and "drill_h" not in own:
        out.pop("drill_h", None)
    out.update(own)
    return out


def _expand_table(t):
    """pad_table rows + arrays -> list of raw pad dicts (drawing units, drawing frame)."""
    base = dict(t.get("default_pad") or {})
    rows = []
    total = len(t.get("pads") or []) + sum(a["count"] for a in t.get("arrays") or [] if isinstance(a.get("count"), int))
    if total > MAX_TABLE_PADS:
        raise ValueError(f"pad_table lists {total} pads, over {MAX_TABLE_PADS}: check the arrays' count")
    for i, p in enumerate(t.get("pads") or []):
        rows.append(dict(_over(base, p), _src=f"pads[{i}]"))
    for i, a in enumerate(t.get("arrays") or []):
        step = a.get("number_step", 1)
        first = a.get("first_number", 1)
        for k in range(a["count"]):
            p = _over(base, {kk: v for kk, v in a.items() if kk not in
                             ("count", "dx", "dy", "first_number", "number_step", "prefix", "x", "y")})
            p["number"] = f"{a.get('prefix', '')}{first + k * step}"
            p["x"], p["y"] = a["x"] + k * a.get("dx", 0), a["y"] + k * a.get("dy", 0)
            p["_src"] = f"arrays[{i}] #{k + 1}"
            rows.append(p)
    for p in rows:                                         # a polygon pad without x/y sits at the middle of its points
        if p.get("polygon"):
            xs, ys = [v["x"] for v in p["polygon"]], [v["y"] for v in p["polygon"]]
            p.setdefault("x", (min(xs) + max(xs)) / 2)
            p.setdefault("y", (min(ys) + max(ys)) / 2)
    return rows


def _role(p, mount=MOUNT):
    if p.get("role"):
        return p["role"]
    if p.get("type") == "npth":
        return "npth"
    n = _num(p.get("number"))
    if not n:
        return "npth" if p.get("type") == "npth" else "mount"
    if mount.fullmatch(n):
        return "shield" if n.upper().startswith("SH") else "mount"
    return "pin"


BODY_NOM_MATCH = 0.03        # a body box side within 3 % of a read body dimension's nominal is that dimension


def _body_max(v):
    """A body dimension's largest value (its max, else its nominal): the courtyard covers the biggest body the
    drawing allows (IPC-7351; KiCad's DIP-8 courtyard follows the 0.400 in maximum length, not the 0.365 in
    nominal: 23AA02M-IP, held-out test 2026-11-12, built 0.44 mm short)."""
    d = _dim(v)
    return max(x for x in (d[1], d[2]) if isinstance(x, (int, float)))


def _to_max(spec, box):
    """A body box read at the nominal size -> grown about its centre to the read maximum on each side that matches
    body_length or body_width's nominal (within BODY_NOM_MATCH); other sides as read. Each side is one dimension's and
    each dimension grows one side, matched on the sides as read (691214110002, 7.05 x 7.4: L grew x to 7.2, near enough
    to W's 7.4 to be grown again to 7.7)."""
    x1, y1, x2, y2 = box
    sides, dims = [x2 - x1, y2 - y1], []
    for k in ("body_length", "body_width"):
        try:
            nom, big = _dim(spec[k])[1], _body_max(spec[k])
        except Exception:                                  # not read, or a form dim() does not read: the box stays as read
            continue
        if nom:
            dims.append((nom, max(big, nom)))
    best = None
    for order in ((0, 1), (1, 0)):                         # length along x, or along y: the way that fits more sides, then closer
        fit = [(i, big, abs(sides[i] - nom)) for i, (nom, big) in zip(order, dims) if abs(sides[i] - nom) <= BODY_NOM_MATCH * nom]
        rank = (-len(fit), round(sum(d for _, _, d in fit), 6))
        if best is None or rank < best[0]:
            best = (rank, fit)
    for i, big, _ in best[1]:
        sides[i] = max(sides[i], big)
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    return (_r4(cx - sides[0] / 2), _r4(cy - sides[1] / 2), _r4(cx + sides[0] / 2), _r4(cy + sides[1] / 2))


def table_layout(spec):
    """pad_table -> (pads in mm / KiCad frame, body rect or None, keepouts, info). Pads keep their source row (_src)."""
    t = spec["pad_table"]
    f = UNIT[t.get("unit", "mm")]
    raw = _expand_table(t)
    if not raw:
        raise ValueError("pad_table has no pads")
    for p in raw:                                          # polygon pads: extent from their points (position: _expand_table)
        if p.get("polygon"):
            xs, ys = [v["x"] for v in p["polygon"]], [v["y"] for v in p["polygon"]]
            p["_ext"] = (min(xs), min(ys), max(xs), max(ys))
        elif "x" not in p or "y" not in p:
            raise ValueError(f"{p['_src']} (pad {p.get('number')}): no x/y")
    sx =-1 if t.get("view", "top") == "bottom" else 1
    sy = -1 if t.get("y_axis", "up") == "up" else 1
    if t.get("center_at"):
        cx, cy = t["center_at"]["x"], t["center_at"]["y"]
    elif t.get("origin", "center") == "center":
        cx = cy = 0.0
    else:                                                  # the middle of the pads' extent
        ext = [p.get("_ext") or (p["x"] - (p.get("w") or p.get("d") or 0) / 2, p["y"] - (p.get("h") or p.get("d") or 0) / 2,
                                 p["x"] + (p.get("w") or p.get("d") or 0) / 2, p["y"] + (p.get("h") or p.get("d") or 0) / 2)
               for p in raw]
        cx = (min(e[0] for e in ext) + max(e[2] for e in ext)) / 2
        cy = (min(e[1] for e in ext) + max(e[3] for e in ext)) / 2
    mount = MOUNT                                          # H1, S2 .. are pins (balls, contacts), MP / SH are not
    X = lambda x: _r4(sx * (x - cx) * f)
    Y = lambda y: _r4(sy * (y - cy) * f)
    pads = []
    for p in raw:
        kind = {"smd": "smd", "tht": "thru_hole", "npth": "np_thru_hole"}[p.get("type") or ("tht" if p.get("drill") else "smd")]
        role = _role(dict(p, type={"thru_hole": "tht", "np_thru_hole": "npth"}.get(kind, kind)), mount)
        q = {"num": "" if kind == "np_thru_hole" else _num(p.get("number")), "kind": kind, "role": role,
             "x": X(p["x"]), "y": Y(p["y"]), "rot": (p.get("rotation", 0) or 0) * sx, "_src": p["_src"]}
        if p.get("polygon"):
            pts = [(X(v["x"]), Y(v["y"])) for v in p["polygon"]]
            if len(pts) < 3:
                raise ValueError(f"{p['_src']}: a polygon pad needs at least 3 points")
            xs, ys = [a for a, _ in pts], [b for _, b in pts]
            q.update(shape="custom", poly=pts, w=_r4(max(xs) - min(xs)), h=_r4(max(ys) - min(ys)), rot=0)
        else:
            d = p.get("d")
            w, h = (d, d) if d else (p.get("w"), p.get("h"))
            drill = p.get("drill")
            if (w is None or h is None) and kind == "np_thru_hole" and drill:
                w = h = drill
            if (w is None or h is None) and kind == "thru_hole" and drill:
                q["auto_size"] = True
                w = h = drill                               # sized later by tht_pad_size (needs the row direction)
            if w is None or h is None:
                raise ValueError(f"{p['_src']} (pad {p.get('number')}): no size (give w and h, or d)")
            q.update(w=_r4(w * f), h=_r4(h * f), shape=p.get("shape") or ("circle" if d else "roundrect" if kind == "smd"
                                                                             else "circle" if abs(w - h) < 1e-9 else "oval"))
            q["_auto_shape"] = not p.get("shape")
            if q["shape"] == "polygon":
                raise ValueError(f"{p['_src']}: shape polygon needs polygon points")
            if q["shape"] == "circle" and abs(q["w"] - q["h"]) > 1e-9:
                q["shape"] = "oval"
        if kind != "smd":
            dr = p.get("drill")
            if not dr and kind == "np_thru_hole" and p.get("d") and not p.get("polygon"):
                # a plain hole printed only as its diameter (USB4105's two pegs, "2x Ø0.65", free MCP batch 2026-12-12):
                # an NPTH has no copper, so its size is its hole, as a drill with no size gives the size above
                dr = p["d"]
            if not dr:
                raise ValueError(f"{p['_src']} (pad {p.get('number')}): a {p.get('type')} pad needs a drill")
            q["drill"] = (_r4(dr * f), _r4((p.get("drill_h") or dr) * f))
        for k in ("mask_margin", "paste_margin"):
            if p.get(k) is not None:
                q[k] = _r4(p[k] * f)
        q["paste"] = p.get("paste") or ("none" if kind != "smd" else "full")
        q["_paste_default"] = not p.get("paste") and p.get("paste_margin") is None   # a given margin is the source's paste
        for k in ("paste_coverage", "paste_grid", "thermal_vias"):
            if p.get(k) is not None:
                q[k] = p[k]
        if q.get("thermal_vias"):                          # vias in mm by default (as before); unit mil / in / table
            tv = dict(q["thermal_vias"])
            u = tv.pop("unit", "mm")
            g = f if u == "table" else UNIT[u]
            q["thermal_vias"] = {k: (_r4(v * g) if k in ("drill", "diameter", "pitch", "pitch_y") else v) for k, v in tv.items()}
        pads.append(q)
    body = None
    if t.get("body"):
        b = t["body"]
        xa, xb, ya, yb = X(b["x1"]), X(b["x2"]), Y(b["y1"]), Y(b["y2"])
        body = _to_max(spec, (min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)))
    elif spec.get("body_length") and spec.get("body_width"):
        bx, by = _body_max(spec.get("body_length")) / 2, _body_max(spec.get("body_width")) / 2
        # the body's length runs with the pin rows (27C256: a DIP table with its rows down y; D is the length, not the
        # width). A row is the pins sharing one x (down y) or one y (along x), not the pads' extent: a DIP-8's extent
        # is square and a SOT-223's lead span is longer than its pin row.
        pins = [q for q in pads if q["num"]]
        col = max(Counter(round(q["x"], 3) for q in pins).values(), default=0)
        row = max(Counter(round(q["y"], 3) for q in pins).values(), default=0)
        if (col > row and bx > by) or (row > col and by > bx):
            bx, by = by, bx
        body = (-bx, -by, bx, by)
    keepouts = []
    for k in t.get("keepouts") or []:
        if k.get("polygon"):
            pts = [(X(v["x"]), Y(v["y"])) for v in k["polygon"]]
        else:
            xa, xb, ya, yb = X(k["x1"]), X(k["x2"]), Y(k["y1"]), Y(k["y2"])
            pts = [(min(xa, xb), min(ya, yb)), (max(xa, xb), min(ya, yb)), (max(xa, xb), max(ya, yb)), (min(xa, xb), max(ya, yb))]
        keepouts.append({"pts": pts, "layers": k.get("layers") or ["F.Cu"], "rules": k.get("rules") or ["tracks", "vias", "pads", "copperpour"]})
    return pads, body, keepouts, {"unit": t.get("unit", "mm"), "factor": f, "center": (cx, cy)}


def tht_pad_size(pads, pitch=None):
    """KiCad's connector rule for through-hole pads given only a drill: drill + 2 x 0.5 mm, but no wider than
    pitch - 0.8 mm across the row (then oval), never less than a 0.15 mm ring. The spacing is measured per axis
    from the pads themselves; the pitch stands for any spacing within 10 % of it."""
    pins = [p for p in pads if p["kind"] == "thru_hole"]
    for p in pins:
        if not p.pop("auto_size", False):
            continue
        d = max(p["drill"])
        full = _r4(d + 2 * TH_RING)
        near = [(abs(q["x"] - p["x"]), abs(q["y"] - p["y"])) for q in pins if q is not p]
        # each axis by its nearest neighbour on that axis: along x the next pad in the row (dy 0), along y the next
        # row (dx 0; S28B-PHDSS 2 x 14 at 2 mm: KiCad 1.2 mm round, not a 1.2 x 1.7 oval). Not the pitch across the
        # rows: two rows 1.8 mm apart at 2.5 mm pitch got 1.7 mm pads, 0.1 mm of copper between the rows. A pad off
        # both axes (staggered rows) by its distance, either way. Never under the minimum ring: then the pad keeps
        # it and check_pad_table reports the clearance.
        # A neighbour about the pitch away is taken at the pitch: one pad drawn 0.05 off keeps the row's size, so the
        # pitch check still sees the row as one (and names the odd pad)
        ring = d + 2 * TH_RING_MIN
        lim = lambda g: _r4(max((pitch if pitch and abs(g - pitch) <= 0.1 * pitch else g) - TH_PAD_GAP, ring))
        ax = min((v[0] for v in near if v[1] < 1e-6), default=None)
        ay = min((v[1] for v in near if v[0] < 1e-6), default=None)
        diag = min((math.hypot(*v) for v in near if v[0] >= 1e-6 and v[1] >= 1e-6), default=None)
        w = min(full, lim(ax)) if ax is not None else full
        h = min(full, lim(ay)) if ay is not None else full
        if diag and lim(diag) < max(w, h):
            w, h = min(w, lim(diag)), min(h, lim(diag))
        if round((p.get("rot") or 0) / 90) % 2:            # w / h are in the pad's own frame: KiCad turns the pad by rot
            w, h = h, w
        p["w"], p["h"] = w, h
        p["shape"] = "circle" if abs(w - h) < 1e-9 else "oval"
    for p in pins:                                         # KiCad / KLC: pin 1 of a through-hole connector is (rounded) square
        if p["num"] == "1" and p["role"] == "pin" and p.pop("_auto_shape", False):
            p["shape"] = "roundrect"


def _body_nom(v):
    """A body dimension's nominal in mm (dim dict or number), or None."""
    try:
        from .footprint_gen import dim
        d = dim(v) if isinstance(v, dict) else (v, v, v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        return d[1] if d and d[1] and d[1] > 0 else None
    except (KeyError, TypeError, ValueError):
        return None


# ---------------------------------------------------------------- consistency checks on a table
def check_pad_table(spec, pads=None):
    """Consistency checks on a pad table (mm, KiCad frame). Returns [{level, rule, message}]."""
    out = []
    add = lambda lvl, rule, msg: out.append({"level": lvl, "rule": rule, "message": msg})
    t = spec.get("pad_table") or {}
    if pads is None:
        pads = table_layout(spec)[0]
        tht_pad_size(pads, spec.get("pitch"))
    unit = t.get("unit", "mm")
    raw = _expand_table(t) if t else []
    sizes = [abs(v) for p in raw for k, v in p.items() if k in ("w", "h", "d", "drill") and isinstance(v, (int, float))]
    # mils typed as mm: everything 39 times too big. Not the pads' distance from the origin (a long mm connector drawn
    # from pin 1, DIN41612 at 86 mm, is still mm) and not the spacing alone (a 2-terminal 18650 holder has its two
    # 6 x 8 mm pads 77 mm apart). Any of: a pad or hole over 60; the table over 200 across (a 288-pin DIMM is 122 mm);
    # the closest two pads the spec's pitch in mils; the closest two pads over 10 apart, the table over 60 across and
    # pads more than a quarter of that spacing (mm parts that far apart have small pads: holders, axial leads).
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    at = sorted({(p["x"], p["y"]) for p in raw if num(p.get("x")) and num(p.get("y"))})
    gap = None                                             # the closest two pad centres
    for i, (ax, ay) in enumerate(at):
        for bx, by in at[i + 1:]:
            if gap is not None and bx - ax >= gap:
                break
            gap = math.hypot(bx - ax, by - ay) if gap is None else min(gap, math.hypot(bx - ax, by - ay))
    big = max(sizes, default=0)
    span = max(max(a) - min(a) for a in zip(*at)) if at else 0
    sp = spec.get("pitch")
    what = None
    if big > 60:
        what = f"pad / hole sizes up to {big:g}"
    elif span > 200:
        what = f"pads spread over {span:g}"
    elif gap and num(sp) and sp > 0 and abs(gap * UNIT["mil"] - sp) <= 0.03 * sp:
        what = f"the closest pads {gap:g} apart, the spec's {sp:g} mm pitch in mils,"
    elif gap and gap > 10 and span > 60 and big > 0.25 * gap:
        what = f"no two pads closer than {gap:g} (pads up to {big:g})"
    if raw and unit == "mm" and what:
        add("error", "units", f"pad_table {what} with unit mm: that looks like mils (set unit to mil)")
    # and inches typed as mm: everything 25.4 times too small (a 5.08 mm 2-pin connector became 0.2 mm across). The
    # closest pads the spec's pitch in inches, or no pad or hole 0.15 mm in its larger size (the smallest lands, WLCSP
    # and 008004, are 0.2 mm or so)
    tiny = max((max(abs(p.get(k) or 0) for k in ("w", "h", "d", "drill")) for p in raw if not p.get("polygon")), default=None)
    inch = None
    if gap and num(sp) and sp > 0 and abs(gap * UNIT["in"] - sp) <= 0.03 * sp:
        inch = f"the closest pads {gap:g} apart, the spec's {sp:g} mm pitch in inches,"
    elif tiny is not None and 0 < tiny < 0.15 and not any(p.get("polygon") for p in raw):
        inch = f"no pad or hole bigger than {tiny:g}"
    if raw and unit == "mm" and inch and not what:
        add("error", "units", f"pad_table {inch} with unit mm: that looks like inches (set unit to in)")
    # any other unit label: the same size checks on the values converted to mm (review 196 R-RD-3: a DIP-8 table in mm
    # labelled "in" built 40.6 mm pads 193 mm apart; one labelled "mil" 0.04 mm pads)
    f = UNIT.get(unit)
    wrong = None
    if raw and unit != "mm" and f:
        if big * f > 60:
            wrong = f"pad / hole sizes up to {big * f:g} mm"
        elif span * f > 200:
            wrong = f"pads spread over {span * f:g} mm"
        elif gap and gap * f > 10 and span * f > 60 and big > 0.25 * gap:
            wrong = f"no two pads closer than {gap * f:g} mm (pads up to {big * f:g} mm)"
        elif tiny is not None and 0 < tiny * f < 0.15 and not any(p.get("polygon") for p in raw):
            wrong = f"no pad or hole bigger than {tiny * f:.3g} mm"
        if wrong:
            add("error", "units", f"pad_table {wrong} with unit {unit}: that is implausible for a land; is the table "
                                  "in another unit (mm)?")
    # every unit label: the closest pads a whole number of the spec's pitches apart (SOT-23: two) in the unit the table
    # gives, or in none; fitting only in another unit is the unit mislabelled
    if raw and f and gap and num(sp) and sp > 0 and not wrong and not (unit == "mm" and (what or inch)):
        fits = lambda g: any(abs(gap * g - k * sp) <= 0.03 * k * sp for k in (1, 2, 3, 4))
        other = [u for u, g in UNIT.items() if u != unit and fits(g)]
        if not fits(f) and other:
            wrong = other[0]
            add("error", "units", f"pad_table the closest pads {gap:g} {unit} apart ({gap * f:g} mm) are no whole "
                                  f"number of the spec's {sp:g} mm pitch, and are in {other[0]}: is the table in "
                                  f"{other[0]} (set unit to {other[0]})?")
    # the table's extent in mm against the read's own body (a separate number, its unit read on its own): 25.4 times
    # too big is far past any lead or holder beyond its body (DO-35 on a 25.4 mm pitch: 7 x its 4 mm body)
    bodies = [_body_nom(spec.get(k)) for k in ("body_length", "body_width")]
    cu_pads = [q for q in pads if q.get("kind") != "np_thru_hole"]
    if raw and cu_pads and all(bodies) and not wrong and not (unit == "mm" and (what or inch)):
        boxes = [pad_bbox(q) for q in cu_pads]
        ext = max(max(b[2] for b in boxes) - min(b[0] for b in boxes), max(b[3] for b in boxes) - min(b[1] for b in boxes))
        if ext > 30 and ext > 10 * max(bodies):
            wrong = "extent"
            add("error", "units", f"pad_table pads spread over {ext:g} mm for a {bodies[0]:g} x {bodies[1]:g} mm body: "
                                  f"that is implausible; is the table's unit ({unit}) right?")
    if raw and unit == "mil" and sizes and max(sizes) < 4 and not wrong:
        add("warning", "units", f"pad_table unit is mil but no pad or hole is bigger than {max(sizes):g} mil "
                                f"({max(sizes) * 0.0254:.3f} mm): is the table in mm?")
    for p in pads:                                         # a size is only above 0 by the schema: under 0.00005 mm it
        if not p.get("poly") and not min(p["w"], p["h"]) >= MIN_TABLE_PAD:    # rounds to 0 and cannot be written
            add("error", "size", f"pad {p['num'] or '(hole)'} ({p['_src']}): size {p['w']:g} x {p['h']:g} mm: no pad or "
                                 f"hole is under {MIN_TABLE_PAD:g} mm (check w / h / d / drill and the table's unit)")
            break
    # a pad with no number is not a numbered pin, whatever its role: the check read is told to give "number": "" to a
    # pad the pages do not number (crosscheck.SYSTEM_PADS), and ESP32-S3-MINI-1's 8 unnumbered centre GND pads, sent
    # so as thermal (MCP test 2026-12-15), made "pin_count is 65 but the table has 66 numbered pins"
    pins = [p for p in pads if p["role"] in PIN_ROLES and p["num"].strip()]
    nums = [p["num"] for p in pins]
    distinct = sorted(set(nums), key=lambda s: (len(s), s))
    # the exposed pad numbered pin_count + 1, as the read is asked to number it (datasheet prompt), is not one pin too
    # many: FDMT800100DC, benchmark 2026-10-24, pins 1-8 and the drain pad 9 of onsemi's recommended land
    cnt = spec.get("pin_count")
    ep = str(cnt + 1) if isinstance(cnt, int) and not isinstance(cnt, bool) else None
    big = lambda q: abs((q.get("w") or 0) * (q.get("h") or 0))
    areas = sorted(big(q) for q in pins)
    if ep in distinct and len(distinct) == cnt + 1 and all(
            q["role"] == "thermal" or areas and big(q) > 2 * areas[len(areas) // 2] for q in pins if q["num"] == ep):
        distinct = [d for d in distinct if d != ep]
    if spec.get("pin_count") and len(distinct) != spec["pin_count"]:
        add("error", "count", f"pin_count is {spec['pin_count']} but the table has {len(distinct)} numbered pins "
                              f"(mounting pads, shield tabs and holes not counted)")
    ints = sorted(int(n) for n in distinct if n.isdigit())
    if ints and len(ints) == len(distinct) and ints[0] >= 1:
        have, missing = set(ints), []                      # the first 11 only: a pad numbered 9999999999999999
        for i in range(1, ints[-1] + 1):                   # (a date or part code read as a number) is not a set
            if i not in have:                              # of 10^16 numbers
                missing.append(i)
                if len(missing) > 10:
                    break
        if missing:
            add("warning", "numbers", f"pin numbers skip {', '.join(map(str, missing[:10]))}{' ...' if len(missing) > 10 else ''}")
    same = [set(map(str, g)) for g in spec.get("same_net") or []]
    for n in sorted({n for n in nums if nums.count(n) > 1}):
        locs = [p for p in pins if p["num"] == n]
        same_place = lambda q, r: all(abs(q[k] - r[k]) < 1e-6 for k in ("x", "y", "w", "h"))
        if any(same_place(q, r) for i, q in enumerate(locs) for r in locs[i + 1:]):
            # a copy of the same pad (place and size): a misread row. Same number, same place, another size (an
            # exposed pad drawn twice for its thermal vias) is one net and is fine.
            add("error", "numbers", f"pad {n} is listed twice at the same place")
    if pin_one(nums) is None and not no_pin_one_needed(nums):     # 1, A1, a lettered connector's first contact (C1)
        add("error", "pin1", "no pad numbered 1 (or A1)")
    # overlaps between different pads
    cu = [p for p in pads if p["kind"] != "np_thru_hole"]
    for i, a in enumerate(cu):
        for b in cu[i + 1:]:
            if a["num"] and a["num"] == b["num"]:
                continue
            if any({a["num"], b["num"]} <= g for g in same):
                continue
            if a.get("poly") or b.get("poly"):
                ax1, ay1, ax2, ay2 = pad_bbox(a)
                bx1, by1, bx2, by2 = pad_bbox(b)
                hit = (min(ax2, bx2) - max(ax1, bx1) > 0.005 and min(ay2, by2) - max(ay1, by1) > 0.005 and
                       min(_pad_dist(b["x"], b["y"], a), _pad_dist(a["x"], a["y"], b)) == 0)
            else:                                          # round and rounded corners: boxes that meet only at a
                hit = _pad_gap(a, b) < -0.005              # corner are not an overlap (NSJ12HF-1 G / S2: 0.198 mm)
            if hit:
                add("error", "overlap", f"pads {a['num'] or '(hole)'} ({a['_src']}) and {b['num'] or '(hole)'} ({b['_src']}) overlap: "
                                        "check their x/y (list same-net pads in same_net)")
    # drill vs pad
    for p in pads:
        if p["kind"] == "thru_hole" and p.get("poly"):
            ring = _poly_ring(p)
            if ring < TH_RING_MIN - 1e-6:
                add("error", "drill", f"pad {p['num']} ({p['_src']}): the hole at {p['x']:g}, {p['y']:g} with its "
                                      f"{TH_RING_MIN} mm ring is not inside the polygon (ring {max(ring, 0):.3f} mm): "
                                      "check the pad's x/y and drill")
        elif p["kind"] == "thru_hole":
            ring = min(p["w"] - p["drill"][0], p["h"] - p["drill"][1]) / 2
            if ring <= 0:
                add("error", "drill", f"pad {p['num']} ({p['_src']}): drill {p['drill'][0]:g} is not smaller than the pad")
            elif ring < TH_RING_MIN - 1e-6:
                add("warning", "drill", f"pad {p['num']} ({p['_src']}): annular ring {ring:.3f} mm < {TH_RING_MIN} mm")
    # pitch regularity along rows and columns of equal pads
    row_pitches = []
    for axis in (0, 1):
        key = "y" if axis == 0 else "x"
        along = "x" if axis == 0 else "y"
        groups = {}
        for p in pins:
            groups.setdefault((round(p[key], 2), round(p["w"], 3), round(p["h"], 3)), []).append(p)
        for g in groups.values():
            g = sorted({round(p[along], 4): p for p in g}.values(), key=lambda p: p[along])
            if len(g) < 3:
                continue
            steps = [round(b[along] - a[along], 4) for a, b in zip(g, g[1:])]
            counts = {}
            for st in steps:
                counts[round(st, 2)] = counts.get(round(st, 2), 0) + 1
            sp = spec.get("pitch")
            if sp and any(abs(st - sp) <= 0.011 for st in steps):
                base = sp                                  # the spec's pitch, when this row uses it
            else:
                base, cnt = max(counts.items(), key=lambda kv: (kv[1], -kv[0]))
                if cnt < 2 or base <= 0:
                    continue                               # no clear pitch in this row (pads microns apart: overlap)
            off = lambda st: abs(st - round(st / base) * base)
            bad = [(a, b, st) for (a, b), st in zip(zip(g, g[1:]), steps)
                   if (st < 1.5 * base and abs(st - base) > 0.011) or (st >= 1.5 * base and 0.011 < off(st) < 0.1 * base)]
            for a, b, st in bad[:3]:
                add("warning", "pitch", f"pads {a['num']} and {b['num']} are {st:g} mm apart but the row pitch is {base:g} mm "
                                        f"({b['_src']}): misread coordinate?")
            row_pitches.append((base, g[0]["num"], g[-1]["num"]))
    if spec.get("pitch") and row_pitches and not any(abs(b - spec["pitch"]) <= 0.011 for b, _, _ in row_pitches):
        b, a, z = max(row_pitches, key=lambda r: r[0])
        add("warning", "pitch", f"no row of pads has the spec's {spec['pitch']:g} mm pitch (pads {a}..{z}: {b:g} mm)")
    # symmetry about the package centre
    cu_all = [p for p in pads if p["role"] != "npth"]
    if len(cu_all) >= 4 and t:
        best = None                                        # mirrored about the package centre (0, 0 before any origin shift)
        for name, fx, fy in (("left/right", -1, 1), ("top/bottom", 1, -1), ("180 deg", -1, -1)):
            if all(abs(fx * p["x"] - p["x"]) < 0.02 and abs(fy * p["y"] - p["y"]) < 0.02 for p in cu_all):
                continue                                   # every pad on the mirror line: says nothing
            odd = []
            for p in cu_all:
                if not any(abs(q["x"] - fx * p["x"]) < 0.02 and abs(q["y"] - fy * p["y"]) < 0.02 and
                           abs(pad_bbox(q)[2] - pad_bbox(q)[0] - (pad_bbox(p)[2] - pad_bbox(p)[0])) < 0.02 and
                           abs(pad_bbox(q)[3] - pad_bbox(q)[1] - (pad_bbox(p)[3] - pad_bbox(p)[1])) < 0.02 for q in cu_all):
                    odd.append(p)
            if best is None or len(odd) < len(best[1]):
                best = (name, odd)
        name, odd = best if best is not None else ("", [])   # every pad on every mirror line (all at one point)
        if odd and len(odd) <= max(2, len(cu_all) // 10):
            add("warning", "symmetry", f"the pads are {name} symmetric except " +
                ", ".join(f"pad {p['num'] or '(hole)'} at ({p['x']:g}, {p['y']:g}) ({p['_src']})" for p in odd[:4]) +
                ": probably a misread number")
        elif odd:
            add("info", "symmetry", "the pad pattern is not symmetric about the package centre (normal for many connectors; "
                                    "if this part is symmetric, check center_at / origin)")
    # pin 1 location
    one = pin_one([p["num"] for p in pins])
    p1 = next((p for p in pins if one and p["num"] == one), None)
    if p1 is not None:
        row = [p for p in pins if abs(p["y"] - p1["y"]) < 0.01]
        col = [p for p in pins if abs(p["x"] - p1["x"]) < 0.01]
        ends = lambda g, k: abs(p1[k] - min(q[k] for q in g)) < 0.01 or abs(p1[k] - max(q[k] for q in g)) < 0.01
        mid_r, mid_c = len(row) >= 3 and not ends(row, "x"), len(col) >= 3 and not ends(col, "y")
        if (mid_r and (mid_c or len(col) == 1)) or (mid_c and len(row) == 1):     # a single row/column counts too
            add("warning", "pin1", f"pad {p1['num']} is in the middle of its row: pin 1 is normally at an end (check numbering)")
        if t.get("origin") == "pin1":
            src = next(r for r in raw if _num(r.get("number")) == p1["num"])
            if abs(src["x"]) > 1e-6 or abs(src["y"]) > 1e-6:
                add("error", "pin1", f"the drawing's origin is pin 1 but pad {p1['num']} is at ({src['x']:g}, {src['y']:g}) "
                                     f"{unit}: origin or pad coordinates misread")
    return out


# ---------------------------------------------------------------- S-expression output
def _n(x):
    return _F().n(x)


def _q(s):
    return _F().q(s)


def pad_sexpr(p):
    kind, shape = p["kind"], p["shape"]
    at = f"(at {_n(p['x'])} {_n(p['y'])}{' ' + _n(p['rot']) if p.get('rot') else ''})"
    if kind == "smd":
        lay = ["F.Cu"] + (["F.Paste"] if p.get("paste") == "full" else []) + ["F.Mask"]
    elif p.get("via"):
        lay = ["*.Cu"]
    else:
        lay = ["*.Cu", "*.Mask"]
    if p.get("layers"):
        lay = p["layers"]
    s = f'  (pad {_q(p["num"])} {kind} {shape} {at}'
    if shape == "custom":
        ax, ay, size = p["anchor"]
        s = f'  (pad {_q(p["num"])} {kind} custom (at {_n(ax)} {_n(ay)}) (size {_n(size)} {_n(size)})'
    else:
        s += f' (size {_n(p["w"])} {_n(p["h"])})'
    if p.get("drill"):
        dw, dh = p["drill"]
        s += f" (drill {_n(dw)})" if abs(dw - dh) < 1e-9 else f" (drill oval {_n(dw)} {_n(dh)})"
    s += " (layers " + " ".join(_q(l) for l in lay) + ")"
    if shape == "roundrect":
        s += f" (roundrect_rratio {_n(min(0.25, 0.25 / min(p['w'], p['h'])))})"
    if p.get("mask_margin") is not None:
        s += f" (solder_mask_margin {_n(p['mask_margin'])})"
    if p.get("paste_margin") is not None:
        s += f" (solder_paste_margin {_n(p['paste_margin'])})"
    if shape == "custom":
        ax, ay, _ = p["anchor"]
        pts = " ".join(f"(xy {_n(x - ax)} {_n(y - ay)})" for x, y in p["poly"])
        s += f"\n    (options (clearance outline) (anchor circle))\n    (primitives (gr_poly (pts {pts}) (width 0) (fill yes)))"
    return s + ")"


def _paste_windows(p, cov=0.65, grid=None):
    """Split a big pad's paste into windows of about 1.2 mm (KLC F6.3 style), coverage ~cov of the copper."""
    x1, y1, x2, y2 = pad_bbox(p)
    w, h = x2 - x1, y2 - y1
    gx = (grid[0] if isinstance(grid, list) else grid) if grid else max(1, min(6, math.ceil(w / 1.2 - 1e-9)))
    gy = (grid[1] if isinstance(grid, list) else grid) if grid else max(1, min(6, math.ceil(h / 1.2 - 1e-9)))
    area = _poly_area(p["poly"]) if p.get("poly") else w * h
    sw, sh = w * math.sqrt(cov) / gx, h * math.sqrt(cov) / gy
    wins = []
    for i in range(gx):
        for j in range(gy):
            cx, cy = x1 + (i + 0.5) * w / gx, y1 + (j + 0.5) * h / gy
            if p.get("poly"):                               # keep windows wholly inside the polygon
                corners = [(cx + a * sw / 2, cy + b * sh / 2) for a in (-1, 1) for b in (-1, 1)]
                if not all(_pt_in_poly(x, y, p["poly"]) and _pad_dist(x, y, p) == 0 for x, y in corners):
                    continue
            wins.append((_r4(cx), _r4(cy), round(sw, 3), round(sh, 3)))
    if p.get("poly") and wins:                              # scale up to reach the coverage over the polygon
        k = min(math.sqrt(cov * area / sum(a[2] * a[3] for a in wins)), w / gx / sw * 0.95, h / gy / sh * 0.95)
        trial = [(x, y, round(a * k, 3), round(b * k, 3)) for x, y, a, b in wins]
        if all(all(_pt_in_poly(x + s * a / 2, y + t * b / 2, p["poly"]) for s in (-1, 1) for t in (-1, 1)) for x, y, a, b in trial):
            wins = trial
    return wins, (gx, gy)


def _thermal_vias(p, tv, notes=None):
    """A grid of vias (same number as the pad) centred on the pad (polygon pads: on their anchor); vias that would
    stick out of the copper are left out and listed in notes."""
    skipped = []
    x1, y1, x2, y2 = pad_bbox(p)
    nx, ny = tv.get("nx", 2), tv.get("ny", 2)
    if nx * ny > MAX_VIAS:
        raise ValueError(f"pad {p['num']} ({p['_src']}): thermal_vias {nx} x {ny} is over {MAX_VIAS} vias on one pad: "
                         "check nx / ny")
    pitch = tv.get("pitch")
    dx = pitch or (x2 - x1) / nx
    dy = tv.get("pitch_y") or pitch or (y2 - y1) / ny
    out = []
    for i in range(nx):
        for j in range(ny):
            x, y = p["x"] + (i - (nx - 1) / 2) * dx, p["y"] + (j - (ny - 1) / 2) * dy
            d = tv.get("diameter", tv["drill"] + 0.3)
            ring = [(x + d / 2 * math.cos(k * math.pi / 4), y + d / 2 * math.sin(k * math.pi / 4)) for k in range(8)]
            if not all(_pad_dist(a, b, p) <= 1e-6 for a, b in ring + [(x, y)]):    # (a via may touch the edge)
                skipped.append((round(x, 3), round(y, 3)))
                continue
            out.append({"num": p["num"], "kind": "thru_hole", "shape": "circle", "x": _r4(x), "y": _r4(y), "w": d, "h": d,
                        "drill": (tv["drill"], tv["drill"]), "via": True, "role": "thermal_via", "_src": p["_src"]})
    if skipped and notes is not None:
        notes.append(f"pad {p['num']}: {len(skipped)} of {nx * ny} thermal vias left out (outside the copper at {skipped[:4]})")
    return out


def _clip_any(a, b, pads, c, min_len=0.2):
    """Pieces of the segment a-b that stay at least c from every pad (sampled every 0.01 mm)."""
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    n = max(2, int(L / 0.01))
    lo_x, hi_x, lo_y, hi_y = min(a[0], b[0]) - c, max(a[0], b[0]) + c, min(a[1], b[1]) - c, max(a[1], b[1]) + c
    pads = [p for p in pads if not (pad_bbox(p)[0] > hi_x or pad_bbox(p)[2] < lo_x or pad_bbox(p)[1] > hi_y or pad_bbox(p)[3] < lo_y)]
    ok = []
    for k in range(n + 1):
        t = k / n
        x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        ok.append(all(_pad_dist(x, y, p) >= c for p in pads))
    pieces, start = [], None
    for k, v in enumerate(ok + [False]):
        if v and start is None:
            start = k
        if not v and start is not None:
            t0, t1 = start / n, (k - 1) / n
            if (t1 - t0) * L >= min_len:
                pieces.append(((a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0),
                               (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)))
            start = None
    return [((_r4(p[0]), _r4(p[1])), (_r4(q[0]), _r4(q[1]))) for p, q in pieces]


def _pin1_mark(p1, pads, box, c):
    """A filled silk triangle next to pin 1, outside the silk outline when possible, pointing at the pad."""
    from .footprint_check import _point_in_poly
    x1, y1, x2, y2 = pad_bbox(p1)
    s, depth = 0.24, 0.33
    cands = []
    for d in ((-1, 0), (0, -1), (0, 1), (1, 0)):
        for push in (True, False):
            if d[0]:
                edge = x1 if d[0] < 0 else x2
                ax = edge + d[0] * (c + 0.02)
                if push and box:
                    ax = min(ax, box[0] - 0.15) if d[0] < 0 else max(ax, box[2] + 0.15)
                tri = [(ax, p1["y"]), (ax + d[0] * depth, p1["y"] - s), (ax + d[0] * depth, p1["y"] + s)]
            else:
                edge = y1 if d[1] < 0 else y2
                ay = edge + d[1] * (c + 0.02)
                if push and box:
                    ay = min(ay, box[1] - 0.15) if d[1] < 0 else max(ay, box[3] + 0.15)
                tri = [(p1["x"], ay), (p1["x"] - s, ay + d[1] * depth), (p1["x"] + s, ay + d[1] * depth)]
            cands.append((0 if push else 1, math.hypot(tri[0][0] - p1["x"], tri[0][1] - p1["y"]), len(cands), tri))
    for *_, tri in sorted(cands):
        segs = list(zip(tri, tri[1:] + tri[:1]))
        clear = all(min(_pad_dist(x, y, p) for p in pads) >= c
                    for a, b in segs for x, y in ((a[0] + (b[0] - a[0]) * k / 20, a[1] + (b[1] - a[1]) * k / 20) for k in range(21)))
        if clear and not any(_point_in_poly(p["x"], p["y"], tri) for p in pads):
            return [(_r4(x), _r4(y)) for x, y in tri]
    return None


def _two_ends(spec, pads):
    """The pads 1 and 2 of a polarized land whose pins they are (an LED, a diode or a tantalum on the pads of its sheet's
    table; mounting pads aside), or None. "polarized" is the read's word that pin 1 is the cathode or the +
    (package_schema.json)."""
    pins = sorted((p for p in pads if p["role"] in PIN_ROLES), key=lambda p: p["num"])
    return pins if spec.get("polarized") is True and [p["num"] for p in pins] == ["1", "2"] and all(p["kind"] == "smd" for p in pins) else None


def _polar_mark(one, two, box, c):
    """The mark footprint_gen draws on a polarized two-pad part, for pads of any size on either axis: [(from, to)], a
    bracket that closes at pad 1's end and is open at pad 2's. box: the body outline on silk, or None."""
    rects = [(x1 - c, y1 - c, x2 + c, y2 + c) for x1, y1, x2, y2 in (pad_bbox(one), pad_bbox(two))]
    out = [f(r[k] for r in rects + ([box] if box else [])) for k, f in enumerate((min, min, max, max))]
    flat = abs(one["x"] - two["x"]) >= abs(one["y"] - two["y"])       # the line through the pads lies along x
    ax, side = (0, 1) if flat else (1, 0)
    near = 0 if (one["x"], one["y"])[ax] < (two["x"], two["y"])[ax] else 2
    end, mid = out[ax + near], (two["x"], two["y"])[ax]
    far = (max if near == 0 else min)([mid] + ([box[ax + 2 - near]] if box else []))
    at = lambda a, b: (_r4(a), _r4(b)) if flat else (_r4(b), _r4(a))
    return [(at(end, out[side]), at(end, out[side + 2])), (at(end, out[side]), at(far, out[side])), (at(end, out[side + 2]), at(far, out[side + 2]))]


def _emit(spec, pads, body, rep, excess, extra_rects=(), keepouts=(), corner_mark=None, courtyard_union=True):
    """Common writer: fab (body + pin-1 chamfer), silk (body outline cut back from the pads + pin-1 mark),
    courtyard (union outline or rectangle), pads, keep-out zones. Returns kicad_mod text; fills rep."""
    F = _F()
    copper = pads
    one = pin_one([p["num"] for p in pads if p["role"] in PIN_ROLES])
    p1 = next((p for p in pads if one and p["num"] == one and p["role"] in PIN_ROLES), None) or \
        next((p for p in pads if p["role"] in PIN_ROLES), pads[0])
    # ---- courtyard
    rects = [pad_bbox(p) for p in pads] + ([body] if body else []) + list(extra_rects)
    if not (isinstance(excess, (int, float)) and 0 <= excess <= MAX_EXCESS):       # (nan fails every comparison)
        raise ValueError(f"courtyard_excess {excess!r}: the courtyard's margin is in mm, 0 to {MAX_EXCESS:g}")
    xs = [v for r in rects for v in (r[0], r[2])] + [pt[0] for k in keepouts for pt in k["pts"]]
    ys = [v for r in rects for v in (r[1], r[3])] + [pt[1] for k in keepouts for pt in k["pts"]]
    across = max(max(xs) - min(xs), max(ys) - min(ys)) if all(math.isfinite(v) for v in xs + ys) else math.inf
    if across > MAX_EXTENT:
        raise ValueError(f"the pads, body and keep-outs would be {across:.6g} mm across, over {MAX_EXTENT:g} mm: that "
                         "looks like mils or 0.01 mm units (or a slipped digit); the spec is in millimetres")
    if max(abs(v) for v in xs + ys) > MAX_EXTENT:          # a small part a metre from its own origin (center_at)
        raise ValueError(f"the pads, body and keep-outs reach {max(abs(v) for v in xs + ys):.6g} mm from the origin, "
                         f"over {MAX_EXTENT:g} mm: check center_at and the table's unit")
    grown = [(_rdn(r[0] - excess), _rdn(r[1] - excess), _rup(r[2] + excess), _rup(r[3] + excess)) for r in rects]
    bb = (min(r[0] for r in grown), min(r[1] for r in grown), max(r[2] for r in grown), max(r[3] for r in grown))
    outline = union_outline(grown) if courtyard_union and len(grown) > 1 else None
    if outline is None or len(outline) <= 4:
        outline = None
    rep["courtyard"] = (round(bb[2] - bb[0], 2), round(bb[3] - bb[1], 2))
    rep["courtyard_bbox"] = tuple(round(v, 2) for v in bb)
    rep["courtyard_shape"] = f"union outline, {len(outline)} corners" if outline else "rectangle"
    attr = "through_hole" if any(p["kind"] == "thru_hole" and p["role"] in PIN_ROLES and not p.get("via") for p in pads) \
        else "smd"                                         # KiCad: THT shield / mounting pads alone don't make it THT
    density = rep["density"]
    c = F.SILK_PAD_CLEAR + F.SILK_W / 2
    holes = [dict(p, shape="circle", w=p["drill"][0], h=p["drill"][1]) for p in pads if p["kind"] == "np_thru_hole"]
    o = F.SILK_FAB_OFFSET
    silk_box = (body[0] - o, body[1] - o, body[2] + o, body[3] + o) if body else None
    ends = _two_ends(spec, pads)                           # (the tag says that the land is marked: footprint_rules)
    other = [p for p in copper if p["num"] not in ("1", "2")] + holes
    mark = [_clip_any(a, b, other, c) for a, b in _polar_mark(*ends, silk_box, c)] if ends else []
    if ends and len(mark[0]) != 1:                         # (a mounting pad stands where the bracket closes)
        ends = None
    tags = " ".join(filter(None, [spec["package_type"], rep.get("ipc_family", ""), "polarized" if ends else "", f"IPC-7351B density-{density}"]))
    top, bot = bb[1], bb[3]
    out = [f'(footprint {_q(spec["name"])} (version 20221018) (generator "ecadlib_footprint_gen")',
           '  (layer "F.Cu")',
           f'  (descr {_q(rep["descr"])})',
           f'  (tags {_q(tags)})',
           f'  (attr {attr})',
           F.text("reference", "REF**", _r4((bb[0] + bb[2]) / 2), _r4(top - 0.7), "F.SilkS"),
           F.text("value", spec["name"], _r4((bb[0] + bb[2]) / 2), _r4(bot + 0.7), "F.Fab")]
    if body:
        bx, by = (body[2] - body[0]) / 2, (body[3] - body[1]) / 2
        out.append(F.text("user", "${REFERENCE}", _r4((body[0] + body[2]) / 2), _r4((body[1] + body[3]) / 2), "F.Fab",
                          size=math.floor(100 * min(1.0, max(0.25, 0.5 * max(bx, by)))) / 100))
        # fab: body with the corner nearest pin 1 chamfered
        ch = min(1.0, 0.25 * min(body[2] - body[0], body[3] - body[1]))
        corners = [(body[0], body[1]), (body[2], body[1]), (body[2], body[3]), (body[0], body[3])]
        k = min(range(4), key=lambda i: math.hypot(corners[i][0] - p1["x"], corners[i][1] - p1["y"]))
        pts = []
        for i in range(4):
            if i != k:
                pts.append(corners[i]); continue
            prev, nxt = corners[i - 1], corners[(i + 1) % 4]
            u = lambda a, b: ((b[0] - a[0]) / (math.hypot(b[0] - a[0], b[1] - a[1]) or 1), (b[1] - a[1]) / (math.hypot(b[0] - a[0], b[1] - a[1]) or 1))
            d1, d2 = u(corners[i], prev), u(corners[i], nxt)
            pts += [(corners[i][0] + d1[0] * ch, corners[i][1] + d1[1] * ch), (corners[i][0] + d2[0] * ch, corners[i][1] + d2[1] * ch)]
        out.append(F.poly([(_r4(x), _r4(y)) for x, y in pts], "F.Fab", F.FAB_W))
    # ---- silk: body outline pushed out 0.11 mm, cut back from every pad (and hole) by 0.2 mm + half the line
    if body and not ends:
        sb = silk_box
        box = [((sb[0], sb[1]), (sb[2], sb[1])), ((sb[2], sb[1]), (sb[2], sb[3])), ((sb[2], sb[3]), (sb[0], sb[3])), ((sb[0], sb[3]), (sb[0], sb[1]))]
        for a, b in box:
            for s, e in _clip_any(a, b, copper + holes, c):
                out.append(F.line(s[0], s[1], e[0], e[1], "F.SilkS", F.SILK_W))
    if corner_mark is not None:                             # BGA: KiCad-style triangle outside the A1 corner of the silk
        out.append(F.poly(corner_mark, "F.SilkS", F.SILK_W, fill="solid"))
    elif ends:
        out += [F.line(a[0], a[1], b[0], b[1], "F.SilkS", F.SILK_W) for part in mark for a, b in part]
    else:
        tri = _pin1_mark(p1, copper, silk_box, c)
        if tri:
            out.append(F.poly(tri, "F.SilkS", F.SILK_W, fill="solid"))
        else:
            rep.setdefault("notes", []).append("no room for a pin-1 mark on the silkscreen")
    # ---- courtyard
    if outline:
        out.append(F.poly(outline, "F.CrtYd", F.CRT_W))
    else:
        out.append(F.rect(bb[0], bb[1], bb[2], bb[3], "F.CrtYd", F.CRT_W))
    # ---- pads, paste windows
    for p in pads:
        out.append(pad_sexpr(p))
        for (x, y, w, h) in p.get("windows", []):
            out.append(F.pad("", x, y, w, h, layers=("F.Paste",)))
    for k in keepouts:
        rules = set(k["rules"])
        ko = " ".join(f"({r} {'not_allowed' if r in rules else 'allowed'})" for r in ("tracks", "vias", "pads", "copperpour", "footprints"))
        pts = " ".join(f"(xy {_n(x)} {_n(y)})" for x, y in k["pts"])
        lay = " ".join(_q(l) for l in k["layers"])
        out.append(f'  (zone (net 0) (net_name "") (layers {lay}) (hatch edge 0.5) (connect_pads (clearance 0)) (min_thickness 0.25)'
                   f' (keepout {ko}) (fill (thermal_gap 0.5) (thermal_bridge_width 0.5)) (polygon (pts {pts})))')
    if spec.get("model_3d"):
        out.append(f'  (model {_q(spec["model_3d"])} (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))')
    F.clear_reference(out)                                 # REF** off the pin-1 mark (KiCad DRC silk_overlap)
    out.append(")")
    return "\n".join(out) + "\n"


THERMAL_SIDE = 2.5            # mm: an SMD pad at least this wide both ways is a tab / thermal pad (DPAK, D2PAK, PowerPAK)
THERMAL_AREA = 2.5            # an exposed pad: the biggest pad, among the others, this many times the next one's area


def _thermal(p, pads):
    """True for a big SMD pad whose paste should be split into windows (KLC F6.3, IPC-7525: 50-80 % on thermal pads):
    a tab / thermal pad at least THERMAL_SIDE mm both ways, or an exposed pad (the biggest SMD pad, THERMAL_AREA times
    the next, with its centre among the other pads, as on QFN / DFN / SOIC-EP). A SOT-223 tab (2.15 mm) keeps full
    paste, as KiCad's."""
    if p["kind"] != "smd" or p.get("role") in ("mount", "mp", "shield"):
        return False
    rot = p.get("rot") or 0
    if not p.get("poly") and abs(rot / 90 - round(rot / 90)) > 1e-6:
        return False                    # the windows are axis-aligned: a pad at 45 deg keeps its full paste
    x1, y1, x2, y2 = pad_bbox(p)
    if min(x2 - x1, y2 - y1) >= THERMAL_SIDE - 1e-9:
        return True
    smd = [q for q in pads if q["kind"] == "smd" and q is not p and q.get("num")]
    if len(smd) < 2:
        return False
    area = lambda q: (lambda b: (b[2] - b[0]) * (b[3] - b[1]))(pad_bbox(q))
    if area(p) < THERMAL_AREA * max(area(q) for q in smd) or min(x2 - x1, y2 - y1) < 1.0:
        return False
    xs, ys = [q["x"] for q in smd], [q["y"] for q in smd]
    return min(xs) < p["x"] < max(xs) and min(ys) < p["y"] < max(ys)


def _finish_pads(pads, notes=None):
    """Custom-pad anchors, paste windows and thermal vias."""
    out = []
    for p in pads:
        if p.get("poly") and p.get("drill"):           # the hole stays at the table's x/y, the anchor round it
            p["anchor"] = (p["x"], p["y"], _r4(min(p["drill"]) + 2 * TH_RING_MIN))
        elif p.get("poly"):
            d, ax, ay = _interior_point(p["poly"])
            p["anchor"] = (_r4(ax), _r4(ay), round(max(0.05, min(1.6 * d, 1.0)), 3))
            p["x"], p["y"] = _r4(ax), _r4(ay)
    for p in pads:
        if p.pop("_paste_default", False) and p.get("paste") == "full" and _thermal(p, pads):
            p["paste"] = "grid"
            if notes is not None:
                notes.append(f"pad {p.get('num')}: thermal pad, paste split into windows (65 % of the copper, KLC F6.3)")
        if p["kind"] == "smd" and p.get("paste") == "grid":
            wins, g = _paste_windows(p, p.get("paste_coverage", 0.65), p.get("paste_grid"))
            p["windows"] = wins
        out.append(p)
        if p.get("thermal_vias"):
            out += _thermal_vias(p, p["thermal_vias"], notes)
    return out


# ---------------------------------------------------------------- builders
def _bga(spec, density):
    F = _F()
    rows, cols, e = spec["rows"], spec["cols"], spec["pitch"]
    ey = spec.get("pitch_y") or e
    big = [f"{k} {v:g}" for k, v in (("pitch", e), ("pitch_y", ey)) if v > 5] + \
        [f"{k} {_dim(spec[k])[2]:g}" for k in ("body_length", "body_width", "ball_diameter", "land_diameter")
         if spec.get(k) and _dim(spec[k])[2] > 60]
    if big:                                               # footprint_gen.sanity's 60 mm; no ball pitch is over 5 mm
        raise ValueError(f"{', '.join(big)} mm: that looks like mils or 0.01 mm units; the spec is in millimetres")
    balls = bga_balls(spec)
    if spec.get("pin_count") and spec["pin_count"] != len(balls):
        raise ValueError(f"pin_count is {spec['pin_count']} but the {rows} x {cols} grid minus depopulated balls leaves "
                         f"{len(balls)} balls (check depopulated / ball_map)")
    land, rule = bga_land(spec)
    if land < 0.05:
        raise ValueError(f"land {land:g} mm: ball_diameter / land_diameter must be a real size (> 0.05 mm)")
    style = spec.get("land_style", "NSMD")
    cu, mask = (land, NSMD_MASK) if style == "NSMD" else (round(land + 2 * SMD_GROW, 3), -SMD_GROW)
    smd_note = None
    if style == "SMD" and cu >= min(e, ey) - 0.1 and land < min(e, ey) - 0.1:
        # TPS628436YKA (0.35 mm WCSP, 0.2 mm land read as SMD-defined): the copper an SMD-defined land needs around its
        # mask opening doesn't fit the pitch, the land itself does. Fine-pitch WCSP lands are copper-defined in practice
        smd_note = (f"SMD-defined land {land:g} mm needs {cu:g} mm copper, too big for {min(e, ey):g} mm pitch: "
                    f"built copper-defined (NSMD) at {land:g} mm")
        style, cu, mask = "NSMD", land, NSMD_MASK
    if cu >= min(e, ey) - 0.1:                            # the copper, which SMD-defined lands make bigger than the land
        raise ValueError(f"land {land:g} mm{f' (copper {cu:g} mm, SMD-defined)' if cu != land else ''} leaves less than "
                         f"0.1 mm between pads at {min(e, ey):g} mm pitch: check ball_diameter / pitch (mils?)")
    pads = []
    for name, i, j in balls:
        p = {"num": name, "kind": "smd", "shape": "circle", "x": _r4((j - (cols - 1) / 2) * e), "y": _r4((i - (rows - 1) / 2) * ey),
             "w": cu, "h": cu, "role": "pin", "paste": "full", "mask_margin": mask, "_src": name}
        if style == "SMD":
            p["paste_margin"] = -SMD_GROW
        pads.append(p)
    bx, by, turned = bga_body(spec, land)
    gx, gy = (cols - 1) * e / 2, (rows - 1) * ey / 2
    if gx + land / 2 > bx or gy + land / 2 > by:
        raise ValueError(f"the {rows} x {cols} grid at {e:g} mm pitch ({2 * gx:.2f} x {2 * gy:.2f} mm) doesn't fit the "
                         f"{2 * bx:g} x {2 * by:g} mm body: rows/cols swapped or pitch misread?")
    body = (-bx, -by, bx, by)
    o = F.SILK_FAB_OFFSET
    sx, sy = bx + o, by + o
    mark = [(-sx, -sy), (-sx - 0.5, -sy), (-sx, -sy - 0.5)]
    nominal = f"{rows}x{cols} grid, {len(balls)} balls, pitch {e:g}{'/' + format(ey, 'g') if ey != e else ''} mm"
    rep = {"name": spec["name"], "type": "bga", "density": density, "ipc_family": "bga", "land": land, "land_rule": rule,
           "land_style": style, "copper": cu, "balls": len(balls), "grid": (rows, cols),
           "Z": round(2 * gx + cu, 4), "G": round(min(e, ey) - cu, 4), "X": cu}
    rep["descr"] = (f"{spec.get('description', spec['name'])} | {nominal}, {style} land {land:g} mm ({rule})"
                    + (f" | src {spec['source']['datasheet']}" if spec.get("source", {}).get("datasheet") else ""))
    for n in (turned, smd_note):
        if n:
            rep.setdefault("notes", []).append(n)
    txt = _emit(spec, pads, body, rep, spec.get("courtyard_excess", BGA_EXCESS[density]), corner_mark=mark, courtyard_union=False)
    return txt, rep, pads


def header_body(spec):
    """(size along x, size along y, note or None) of a pin header's body, as _header draws it and step_gen models it:
    body_length x body_width (default cols x rows pitches), its long side running with the pin rows (down y), as
    table_layout lays a connector's. A datasheet gives a 1 x 10 header's body as 25.4 x 2.54 whatever the schema's x
    says; drawn as read, the body crossed the pins and the courtyard became a 26 mm cross."""
    cols, rows, e = spec.get("cols", 1), spec["rows"], spec["pitch"]
    bl = _dim(spec["body_length"])[1] if spec.get("body_length") else cols * e
    bw = _dim(spec["body_width"])[1] if spec.get("body_width") else rows * e
    if (rows > cols and bl > bw) or (cols > rows and bw > bl):
        return bw, bl, f"body {bl:g} x {bw:g} mm turned to run with the {cols} x {rows} pin rows"
    return bl, bw, None


def _header(spec, density):
    cols, rows, e = spec.get("cols", 1), spec["rows"], spec["pitch"]
    if cols not in (1, 2):
        raise ValueError("pin_header: cols is 1 or 2 (use connector with a pad_table for anything else)")
    if not (isinstance(rows, int) and not isinstance(rows, bool) and 1 <= rows <= MAX_HEADER_ROWS):
        raise ValueError(f"pin_header: rows must be a whole number from 1 to {MAX_HEADER_ROWS} (got {rows!r})")
    if not 0 < e <= MAX_HEADER_PITCH:
        raise ValueError(f"pin_header: pitch {e:g} mm: that looks like mils or 0.01 mm units; the spec is in "
                         "millimetres (2.54 for a 100 mil header)")
    n = rows * cols
    if spec.get("pin_count") and spec["pin_count"] != n:
        raise ValueError(f"pin_count is {spec['pin_count']} but {cols} x {rows} = {n}")
    key = min(HEADER_TH, key=lambda k: abs(k - e))
    pads, extra = [], []
    if spec.get("mount", "tht") == "tht":
        drill = _dim(spec["drill"])[1] if spec.get("drill") else HEADER_TH[key][0] if abs(key - e) < 0.01 else None
        table = abs(key - e) < 0.01 and abs(drill - HEADER_TH[key][0]) < 1e-6 if drill is not None else False
        dia = _dim(spec["land_diameter"])[1] if spec.get("land_diameter") else HEADER_TH[key][1] if table else None
        if drill is None:
            raise ValueError(f"no default drill for a {e:g} mm pitch header: give drill (and land_diameter)")
        if dia is None:                                 # a custom drill gets its own land, not the table's
            dia = round(min(drill + 2 * TH_RING, e - 0.5), 2)
        if (dia - drill) / 2 < TH_RING_MIN - 1e-6:
            raise ValueError(f"pin_header: drill {drill:g} mm leaves a {(dia - drill) / 2:.3f} mm ring in a {dia:g} mm land "
                             f"(need >= {TH_RING_MIN} mm): drill and land_diameter are in mm, not mils")
        for k in range(n):
            r, c = divmod(k, cols)
            pads.append({"num": str(k + 1), "kind": "thru_hole", "shape": "rect" if k == 0 else "circle", "x": _r4(c * e),
                         "y": _r4(r * e), "w": dia, "h": dia, "drill": (drill, drill), "role": "pin", "_src": f"pin {k + 1}"})
        cx, cy = (cols - 1) * e / 2, (rows - 1) * e / 2
        family = "pin_header_tht"
    else:
        land = spec.get("land")
        if _F().lead_land(spec):
            ll, lw, lc = land["pad_length"], land["pad_width"], land["pad_center"]
        elif abs(key - e) < 0.01 and key in (HEADER_SMD1 if cols == 1 else HEADER_SMD):
            ll, lw, lc = (HEADER_SMD1 if cols == 1 else HEADER_SMD)[key]     # single-row headers have their own land
        else:
            raise ValueError(f"no default SMD land for a {e:g} mm header: give land (pad_length, pad_width, pad_center)")
        for k in range(n):
            if cols == 2:
                r, c = divmod(k, 2)
                side = -1 if c == 0 else 1
            else:                                          # single row SMD: alternate sides, pin 1 on pin1_side
                r = k
                side = (-1 if k % 2 == 0 else 1) * (1 if spec.get("pin1_side", "left") == "left" else -1)
            pads.append({"num": str(k + 1), "kind": "smd", "shape": "rect", "x": _r4(side * lc),
                         "y": _r4((r - (rows - 1) / 2) * e), "w": ll, "h": lw, "role": "pin", "paste": "full", "_src": f"pin {k + 1}"})
        cx, cy = 0.0, 0.0
        family = "pin_header_smd"
        if spec.get("lead_span"):
            ls = _dim(spec["lead_span"])[1] / 2
            extra.append((-ls, -(rows - 1) * e / 2 - lw / 2, ls, (rows - 1) * e / 2 + lw / 2))
    bl, bw, turned = header_body(spec)
    body = (_r4(cx - bl / 2), _r4(cy - bw / 2), _r4(cx + bl / 2), _r4(cy + bw / 2))
    rep = {"name": spec["name"], "type": "pin_header", "density": density, "ipc_family": family}
    if turned:
        rep["notes"] = [turned]
    rep["descr"] = (f"{spec.get('description', spec['name'])} | {cols}x{rows} pins, pitch {e:g} mm"
                    + (f", drill {pads[0]['drill'][0]:g} mm, pad {pads[0]['w']:g} mm" if pads[0].get("drill") else
                       f", pads {pads[0]['w']:g}x{pads[0]['h']:g} mm"))
    txt = _emit(spec, pads, body, rep, spec.get("courtyard_excess", CONN_EXCESS[density]), extra_rects=extra)
    return txt, rep, pads


def table_geometry(spec):
    """pad_table -> (pads, body, keepouts, info, problems, notes) in the footprint's frame (origin applied, polygon
    anchors, paste windows and vias added). Raises ValueError when check_pad_table finds an error."""
    pads, body, keepouts, info = table_layout(spec)
    tht_pad_size(pads, spec.get("pitch"))
    problems = check_pad_table(spec, pads)
    errs = [p for p in problems if p["level"] == "error"]
    if errs:
        raise ValueError("the pad table doesn't add up: " + "; ".join(p["message"] for p in errs))
    t = spec["pad_table"]
    turned, body = _pin1_upper_left(pads, body, keepouts)
    has_th = any(p["kind"] == "thru_hole" and p["role"] in PIN_ROLES for p in pads)
    if t.get("footprint_origin", "pin1" if has_th else "center") == "pin1":
        one = pin_one([p["num"] for p in pads if p["role"] in PIN_ROLES])
        p1 = next((p for p in pads if one and p["num"] == one and p["role"] in PIN_ROLES), None)
        if p1 is None:
            raise ValueError("footprint_origin pin1 but there is no pad 1")
        ox, oy = p1["x"], p1["y"]
        for p in pads:
            p["x"], p["y"] = _r4(p["x"] - ox), _r4(p["y"] - oy)
            if p.get("poly"):
                p["poly"] = [(_r4(x - ox), _r4(y - oy)) for x, y in p["poly"]]
        if body:
            body = (_r4(body[0] - ox), _r4(body[1] - oy), _r4(body[2] - ox), _r4(body[3] - oy))
        for k in keepouts:
            k["pts"] = [(_r4(x - ox), _r4(y - oy)) for x, y in k["pts"]]
    notes = [turned] if turned else []
    pads = _finish_pads(pads, notes)
    return pads, body, keepouts, info, problems, notes


def _pin1_upper_left(pads, body, keepouts):
    """Turn a pad table whose pin 1 lies right of the pins' centre and not above it half a turn about the origin, so
    pin 1 sits upper left (IPC-7351B zero orientation, KLC F1.2). A half turn changes no connection, only the angle
    the part is placed at. S28B-PHDSS (live benchmark 2026-10-21): JST draws its side-entry layout with No. 1 at
    the right end of the lower row; KiCad, like any IPC library, has it upper left. Returns (note or None, body);
    pads and keepouts are changed in place."""
    pins = [p for p in pads if p["role"] in PIN_ROLES]
    p1 = next((p for p in pins if p["num"] in ("1", "A1")), None)
    if p1 is None or len(pins) < 2:
        return None, body
    xs, ys = [p["x"] for p in pins], [p["y"] for p in pins]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    # y grows downwards here (KiCad): right of centre and not above it, or on the centre line and below it (a single
    # column, 1 x N, drawn with pin 1 at the bottom)
    if not (p1["x"] > cx + 1e-6 and p1["y"] >= cy - 1e-6 or abs(p1["x"] - cx) <= 1e-6 and p1["y"] > cy + 1e-6):
        return None, body
    cx = cy = 0.0         # the half turn is about the frame's origin, the package centre: the pins' middle is off it
                          # when the pads differ (an LED's 1.0 and 2.1 mm pads: the origin ended 0.55 mm off the body)
    for p in pads:
        p["x"], p["y"] = _r4(2 * cx - p["x"]), _r4(2 * cy - p["y"])
        if p.get("poly"):
            p["poly"] = [(_r4(2 * cx - x), _r4(2 * cy - y)) for x, y in p["poly"]]
    if body:
        body = (_r4(2 * cx - body[2]), _r4(2 * cy - body[3]), _r4(2 * cx - body[0]), _r4(2 * cy - body[1]))
    for k in keepouts:
        k["pts"] = [(_r4(2 * cx - x), _r4(2 * cy - y)) for x, y in k["pts"]]
    return "turned half a turn so pin 1 is upper left (IPC-7351B zero orientation); no connection changes", body



def _table(spec, density):
    pads, body, keepouts, info, problems, notes = table_geometry(spec)
    t_ = spec["package_type"]
    exc = spec.get("courtyard_excess", (CONN_EXCESS if t_ == "connector" else CUSTOM_EXCESS)[density])
    pins = len({p["num"] for p in pads if p["role"] in PIN_ROLES and p["num"].strip()})
    rep = {"name": spec["name"], "type": t_, "density": density, "ipc_family": t_, "land_source": "datasheet",
           "table_checks": [p for p in problems if p["level"] != "error"],
           "units": f"{info['unit']} (x{info['factor']:g} to mm)", "notes": notes}
    rep["descr"] = (f"{spec.get('description', spec['name'])} | {pins} pins"
                    + (f", {sum(1 for p in pads if p['role'] in ('mount', 'shield'))} mounting/shield pads" if any(p['role'] in ('mount', 'shield') for p in pads) else "")
                    + (f" | src {spec['source']['datasheet']}" if spec.get("source", {}).get("datasheet") else "")
                    + " | land pattern from the datasheet drawing")
    txt = _emit(spec, pads, body, rep, exc, keepouts=keepouts)
    return txt, rep, pads


BUILDERS = {"bga": _bga, "pin_header": _header, "connector": _table, "custom": _table}


def build(spec, density=None):
    """(kicad_mod text, report) for the advanced package types."""
    density = density or spec.get("density", "B")
    txt, rep, pads = BUILDERS[spec["package_type"]](spec, density)
    rep["pads"] = [{"num": p["num"], "x": p["x"], "y": p["y"], "w": p["w"], "h": p["h"], "kind": p["kind"], "shape": p["shape"],
                    **({"drill": p["drill"]} if p.get("drill") else {}), "role": p["role"]}
                   for p in pads if not p.get("via")]
    from . import footprint_check
    same = [list(map(str, g)) for g in spec.get("same_net") or []]
    rep["checks"] = [{"level": l, "rule": r_, "message": m} for l, r_, m in footprint_check.check(txt, same_net=same)]
    return txt, rep
