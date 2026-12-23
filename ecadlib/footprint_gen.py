"""Parametric IPC-7351B-style footprint generator -> KiCad .kicad_mod (S-expression).

Supported package_type: chip (2-terminal R/C/L), molded, gullwing (dual-row SOIC/SOP/TSSOP/SOT), qfp, qfn (+EP);
and, in footprint_adv.py: bga (BGA/LGA/CSP), pin_header, connector and custom (explicit pad table from the
datasheet drawing: polygon pads, slots, mounting pads, keep-outs).
Input: JSON matching package_schema.json (the contract an LLM fills from a datasheet drawing).

IPC-7351B land-pattern equations (all mm; implemented in ipc_land()):

    Z = Lmin + 2*Jt + sqrt(CL^2 + F^2 + P^2)          outer pad-to-pad extent (toe)
    G = Smax - 2*Jh - sqrt(CS^2 + F^2 + P^2)          inner gap between opposing pads (heel)
    X = Wmin + 2*Js + sqrt(CW^2 + F^2 + P^2)          pad width (side)

  L  = terminal-to-terminal span (lead span E for gull-wing, body length for chip/QFN)
  S  = inner span between terminals: Smin = Lmin - 2*Tmax, Smax = Lmax - 2*Tmin
       (IPC uses an RMS tolerance for S: CS = sqrt(CL^2 + 2*CT^2) and pulls Smin/Smax
       inward by (Stol - CS)/2, so stacked worst cases do not over-shrink the heel)
  W  = terminal width; C* = max-min tolerance of each dimension
  Jt/Jh/Js = toe/heel/side solder fillet goals for the density level (FILLETS table)
  F  = PCB fabrication tolerance, P = part placement tolerance
Pad length = (Z - G)/2, pad centre = (Z + G)/4 from origin.
Courtyard = bounding box of (pads U body) + courtyard excess (density dependent).

Output targets KiCad file format version 20221018 (KiCad 7) which KiCad 8/9 load
natively and upgrade on save. (KiCad's own library is now at 20260206 / KiCad 10.)
"""
import argparse, json, math, re, sys
from pathlib import Path

# IPC-7351B fillet goals per density A/B/C (most/nominal/least):
#   (Jz, Jg, Js, courtyard excess, round-off)
# Jz is the goal at the outer end of the land (sets Z), Jg at the inner end (sets G), Js at the side (sets X).
# For most families Jz is the toe and Jg the heel; for inward-L molded parts it is the other way round.
# Values are the ones KiCad builds its library with (kicad-footprint-generator src/kilibs/config/ipc_configs/
# ipc_7351b.yaml and ipc7351B_2terminal.yaml); docs/footprint-rules.md lists the sources per family.
FILLETS = {
    # Table 3-5: rectangular end-cap chips >= 0603 (1608)
    "chip": {"A": (0.55, 0.00, 0.05, 0.50, 0.05), "B": (0.35, 0.00, 0.00, 0.25, 0.05), "C": (0.15, 0.00, -0.05, 0.10, 0.05)},
    # Table 3-6: chips < 0603 (0402, 0201) - smaller toe, 0.15 courtyard, 0.02 round-off
    "chip_small": {"A": (0.30, 0.00, 0.05, 0.20, 0.02), "B": (0.20, 0.00, 0.00, 0.15, 0.02), "C": (0.10, 0.00, -0.05, 0.10, 0.02)},
    # Table 3-2: gull-wing, pitch >= 0.625 mm (SOIC, SOT-23, SOT-223, TSSOP-0.65)
    "gullwing": {"A": (0.55, 0.45, 0.05, 0.50, 0.05), "B": (0.35, 0.35, 0.03, 0.25, 0.05), "C": (0.15, 0.25, 0.01, 0.10, 0.05)},
    # Table 3-3: gull-wing, pitch < 0.625 mm (side fillet goes negative)
    "gullwing_fine": {"A": (0.55, 0.45, 0.01, 0.50, 0.05), "B": (0.35, 0.35, -0.02, 0.25, 0.05), "C": (0.15, 0.25, -0.04, 0.10, 0.05)},
    # Table 3-15: QFN / DFN / SON with a toe fillet (no heel, negative side)
    "qfn": {"A": (0.40, 0.00, -0.04, 0.50, 0.05), "B": (0.30, 0.00, -0.04, 0.25, 0.05), "C": (0.20, 0.00, -0.04, 0.10, 0.05)},
    # Table 3-13: inward-L / molded body (tantalum, SMA/SMB/SMC, SOD-123F): big fillet at the outer
    # (heel) end, small at the inner (toe) end under the body
    "molded": {"A": (0.80, 0.25, 0.01, 0.50, 0.05), "B": (0.50, 0.15, -0.05, 0.25, 0.05), "C": (0.20, 0.07, -0.10, 0.10, 0.05)},
    # IPC-7351 (2005) Table 3-7: MELF / MiniMELF cylindrical end caps (no 7351B table in KiCad)
    "melf": {"A": (0.60, 0.20, 0.10, 0.50, 0.05), "B": (0.40, 0.10, 0.05, 0.25, 0.05), "C": (0.20, 0.02, 0.01, 0.10, 0.05)},
    # IPC-7352 flat lead (outward flat ribbon leads)
    "flat": {"A": (0.30, 0.00, 0.05, 0.20, 0.05), "B": (0.20, 0.00, 0.00, 0.15, 0.05), "C": (0.10, 0.00, 0.00, 0.10, 0.05)},
}
FAB_TOL, PLACE_TOL = 0.10, 0.05       # F and P as KiCad's generator uses them
MIN_PAD_GAP = 0.2                      # minimum copper gap between adjacent pads (solder-mask web)
MIN_EP_CLEAR = 0.2                     # exposed pad to signal pad (KLC F6.3); also KiCad's minimum heel gap / 2
SILK_W, FAB_W, CRT_W, SILK_PAD_CLEAR = 0.12, 0.10, 0.05, 0.2
SILK_CLEAR_SMALL, SILK_MIN_LEN = 0.1, 0.2   # KiCad falls back to 0.1 clearance when 0.2 leaves no line >= 0.2 long
SILK_FAB_OFFSET = 0.11                 # silk outline sits this far outside the fab body (KiCad generator default)


# ---------------------------------------------------------------- dimensions & IPC math
def dim(d):
    """Normalise a schema dimension to (min, nom, max)."""
    if d is None:
        return None
    if isinstance(d, (int, float)):
        return (d, d, d)
    if "min" in d and "max" in d:
        return (d["min"], d.get("nom", (d["min"] + d["max"]) / 2), d["max"])
    t = d.get("tol", 0.0)                                  # a one-sided min or max still wins over nom +- tol
    return (d.get("min", d["nom"] - t), d["nom"], d.get("max", d["nom"] + t))


def rup(x, g=0.01):
    return math.ceil(round(x / g, 6)) * g


def rdn(x, g=0.01):
    return math.floor(round(x / g, 6)) * g


def rnd(x, g):
    """Round to the nearest multiple of g, the way KiCad's generator does (Python round)."""
    return round(round(x / g) * g, 4)


def ipc_land(L, T, W, fillet, F=FAB_TOL, P=PLACE_TOL, S=None, min_gap=None):
    """L,T,W(,S) = (min,nom,max) tuples. Returns dict(Z,G,X,pad_len,pad_ctr) - see module docstring.
    S, when the drawing gives the inner span directly, is used as is (no RMS adjustment).
    min_gap: the heel gap G is never allowed below this (EP clearance; KiCad's gull-wing 0.4 mm floor)."""
    jz, jg, js, _, base = fillet
    CL, CW = L[2] - L[0], W[2] - W[0]
    if S is not None:
        smin, smax = S[0], S[2]
        cs = smax - smin
    else:
        CT = T[2] - T[0]
        smin, smax = L[0] - 2 * T[2], L[2] - 2 * T[0]
        cs = math.sqrt(CL ** 2 + 2 * CT ** 2)              # RMS tolerance of S
        adj = ((smax - smin) - cs) / 2
        smin, smax = smin + adj, smax - adj
    Z = rnd(L[0] + 2 * jz + math.sqrt(CL ** 2 + F ** 2 + P ** 2), base)
    G = rnd(smax - 2 * jg - math.sqrt(cs ** 2 + F ** 2 + P ** 2), base)
    X = rnd(W[0] + 2 * js + math.sqrt(CW ** 2 + F ** 2 + P ** 2), base)
    G = max(G, 0.0, min_gap or 0.0)
    return {"Z": Z, "G": G, "X": X, "pad_len": round((Z - G) / 2, 4), "pad_ctr": round((Z + G) / 4, 4),
            "Smin": smin, "Smax": smax}


# ---------------------------------------------------------------- S-expression writer
def n(x):
    s = f"{x:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def q(s):
    s = re.sub(r"\s+", " ", str(s)).strip()          # one line: KiCad's lexer doesn't take raw newlines in strings
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def line(x1, y1, x2, y2, layer, w):
    return f'  (fp_line (start {n(x1)} {n(y1)}) (end {n(x2)} {n(y2)}) (stroke (width {n(w)}) (type solid)) (layer {q(layer)}))'


def rect(x1, y1, x2, y2, layer, w):
    return f'  (fp_rect (start {n(x1)} {n(y1)}) (end {n(x2)} {n(y2)}) (stroke (width {n(w)}) (type solid)) (fill none) (layer {q(layer)}))'


def poly(pts, layer, w, fill="none"):
    xy = " ".join(f"(xy {n(x)} {n(y)})" for x, y in pts)
    return f'  (fp_poly (pts {xy}) (stroke (width {n(w)}) (type solid)) (fill {fill}) (layer {q(layer)}))'


def text(kind, val, x, y, layer, size=1.0, hide=False):
    th = round(size * 0.15, 3)
    return (f'  (fp_text {kind} {q(val)} (at {n(x)} {n(y)}) (layer {q(layer)}){" hide" if hide else ""}\n'
            f'    (effects (font (size {n(size)} {n(size)}) (thickness {n(th)}))))')


def pad(num, x, y, w, h, shape="roundrect", layers=("F.Cu", "F.Paste", "F.Mask"), extra=""):
    lay = " ".join(q(l) for l in layers)
    rr = f" (roundrect_rratio {n(min(0.25, 0.25 / min(w, h)))})" if shape == "roundrect" else ""
    return f'  (pad {q(num)} smd {shape} (at {n(x)} {n(y)}) (size {n(w)} {n(h)}) (layers {lay}){rr}{extra})'


# ---------------------------------------------------------------- package builders
def family(spec):
    """IPC-7351B lead family (FILLETS key) for a spec: `lead_type` overrides the default per package_type."""
    t = spec["package_type"]
    if spec.get("ipc_family") in FILLETS:                     # forced (ecadlib.stdparts: KiCad's force_small_pitch_ipc_definition)
        return spec["ipc_family"]
    lt = spec.get("lead_type")
    if t == "chip":
        if lt in ("molded", "melf", "flat"):
            return lt
        return "chip_small" if dim(spec["body_length"])[1] < 1.55 else "chip"
    if t == "molded":
        return lt if lt in ("melf", "flat") else "molded"
    if lt and (t in ("qfn", "qfp") or (t == "gullwing" and lt != "flat")):
        raise ValueError(f"lead_type {lt!r} doesn't apply to a {t} package"
                         + (" (only \"flat\" does)" if t == "gullwing" else ""))
    if t == "gullwing":
        if lt == "flat":
            return "flat"
        pitch = spec.get("pitch") or _min_pitch(spec)
        return "gullwing" if pitch is None or pitch >= 0.625 else "gullwing_fine"
    if t == "qfn":
        return "qfn"
    if t == "qfp":
        return "gullwing" if spec["pitch"] >= 0.625 else "gullwing_fine"
    raise ValueError(f"unsupported package_type {t}")


def _min_pitch(spec):
    pos = spec.get("pin_positions") or []
    best = None
    for side in ("L", "R"):
        ys = sorted(p["offset"] for p in pos if p["side"] == side)
        for a, b in zip(ys, ys[1:]):
            best = b - a if best is None else min(best, b - a)
    return best


def _two_terminal(spec, fil):
    L = dim(spec["body_length"])
    W = dim(spec.get("terminal_width") or spec["body_width"])
    T = spec.get("terminal_length")
    if T is None and spec.get("inner_span") is None and land_sizes_leads(spec):
        T = _land_foot(spec, L)                               # only keeps the IPC sum whole: the land replaces its pads
    r = ipc_land(L, dim(T), W, fil, S=dim(spec.get("inner_span")))
    pads = [("1", -r["pad_ctr"], 0, r["pad_len"], r["X"]), ("2", r["pad_ctr"], 0, r["pad_len"], r["X"])]
    return pads, (L[1] / 2, dim(spec["body_width"])[1] / 2), {k: r[k] for k in ("Z", "G", "X")}


def _gullwing(spec, fil):
    bw, span = dim(spec["terminal_width"]), dim(spec["lead_span"])
    T = dim(spec["terminal_length"]) if spec.get("terminal_length") is not None or not land_sizes_leads(spec) \
        else dim(_land_foot(spec, span))
    ep = spec.get("exposed_pad")
    min_gap = (dim(ep["length"])[1] if ep else 0) + 2 * MIN_EP_CLEAR    # KiCad: G >= EP + 0.4, so >= 0.4 without EP
    r = ipc_land(span, T, bw, fil, min_gap=min_gap)
    pos = spec.get("pin_positions")
    if not pos:                                               # standard dual row: 1..n/2 down the left, then up the right
        e, per = spec["pitch"], spec["pin_count"] // 2
        pos = [{"number": str(i + 1), "side": "L", "offset": (i - (per - 1) / 2) * e} for i in range(per)]
        pos += [{"number": str(per + i + 1), "side": "R", "offset": ((per - 1) / 2 - i) * e} for i in range(per)]
    pitch = _min_pitch({"pin_positions": pos})
    X = min(r["X"], rdn(pitch - MIN_PAD_GAP)) if pitch else r["X"]
    pads = [(str(p["number"]), (-1 if p["side"] == "L" else 1) * r["pad_ctr"], p["offset"], r["pad_len"], X) for p in pos]
    rep = {"Z": r["Z"], "G": r["G"], "X": X, "X_unclamped": r["X"]}
    tab = spec.get("tab")
    if tab:                                                   # SOT-223 / DPAK style wide tab on one side
        tr = ipc_land(span, dim(tab["length"]) if tab.get("length") else T, dim(tab["width"]), fil, min_gap=min_gap)
        sgn = -1 if tab.get("side", "R") == "L" else 1
        pads.append((str(tab["number"]), sgn * tr["pad_ctr"], tab.get("offset", 0.0), tr["pad_len"], tr["X"]))
        rep["tab"] = {"Z": tr["Z"], "G": tr["G"], "X": tr["X"]}
    body_x, body_y = dim(spec["body_width"])[1] / 2, dim(spec["body_length"])[1] / 2   # E1 across, D along the rows
    return pads, (body_x, body_y), rep


SIDES = ("left", "bottom", "right", "top")                 # _qfn's order: counter-clockwise from pin 1, top left


def listed_sides(spec):
    """The read's pin_sides (the pin figure's numbers along each side, "" for a lead place with no pin) as
    {side: [number or ""]}, or None when the read gave none (a side left out or null has no leads)."""
    ps = spec.get("pin_sides")
    if not isinstance(ps, dict):
        return None
    out = {s: ["" if x is None else str(x).strip() for x in ps.get(s)] if isinstance(ps.get(s), list) else []
           for s in SIDES}
    return out if any(out.values()) else None


def rows(spec):
    """(pins_left_right, pins_top_bottom) as _qfn lays a QFN / QFP out: the lead places of the longer row of each
    pair when the read listed the sides (pin_sides), else the read's split, and a split it left blank the default
    (a quarter of the pins per side; with only pins_left_right given, the rest on top/bottom, so 0 for a DFN)."""
    ls = listed_sides(spec)
    if ls:
        return max(len(ls["left"]), len(ls["right"])), max(len(ls["bottom"]), len(ls["top"]))
    n = spec["pin_count"]
    nlr = spec.get("pins_left_right", n // 4)
    return nlr, spec.get("pins_top_bottom", (n - 2 * nlr) // 2)


def side_lists(spec):
    """{side: [pad number, or "" for a lead place with no pad]} as _qfn lays the pads out: the read's pin_sides, else
    the row split numbered 1, 2, 3 ... counter-clockwise from pin 1 (left top->bottom, bottom, right, top)."""
    ls = listed_sides(spec)
    if ls:
        return ls
    nlr, ntb = rows(spec)
    out, k = {}, 1
    for s, cnt in zip(SIDES, (nlr, ntb, nlr, ntb)):
        out[s] = [str(k + i) for i in range(cnt)]
        k += cnt
    return out


def _key(s):
    return (not str(s).isdecimal(), int(s) if str(s).isdecimal() else 0, str(s))


def pin_sides_problems(spec):
    """What makes a read's pin_sides unbuildable or contradict the rest of the read -> lines (sanity's). Rows facing
    each other have as many lead places (a lead the part leaves out is a place with no pin, ""), so a short row is
    never centred on a guess; pin 1 starts the left side (the frame's top left); every pin once, pin_count of them;
    and a row split read as well (pins_left_right / pins_top_bottom) says the same: a figure with 7/5 and a split of
    6/6 is a pin read onto the wrong side, which the margins alone cannot tell (QFN-24 4x5, R-FX12-2a)."""
    ls = listed_sides(spec)
    if not ls:
        return []
    if spec.get("package_type") != "qfn":
        return [f"pin_sides is for a no-lead quad / dual package (qfn), not {spec.get('package_type')}: lay the pads "
                "out with the fields of that package type"]
    out = []
    nums = [x for s in SIDES for x in ls[s] if x]
    twice = sorted({x for x in nums if nums.count(x) > 1}, key=_key)
    if twice:
        out.append(f"pin_sides lists pin {', '.join(twice)} twice: each pin sits on one side, once")
    n = spec.get("pin_count")
    if isinstance(n, int) and not isinstance(n, bool) and len(set(nums)) != n:
        out.append(f"pin_sides lists {len(set(nums))} pins but pin_count is {n} (the exposed pad is not a side's pin)")
    for a, b in (("left", "right"), ("bottom", "top")):
        if ls[a] and ls[b] and len(ls[a]) != len(ls[b]):
            out.append(f"pin_sides: the {a} side has {len(ls[a])} lead places and the {b} side {len(ls[b])}: rows "
                       "facing each other have as many (a lead place with no pin is \"\"), so where the short row's "
                       "pins sit is not known (check the pin figure)")
    run = [x for s in SIDES for x in ls[s] if x]      # counter-clockwise from pin 1, the places with no pin left out
    if not all(x.isdecimal() for x in run) or any(int(a) >= int(b) for a, b in zip(run, run[1:])):
        out.append(f"pin_sides: the pins {' '.join(run)} do not rise counter-clockwise from pin 1 (left top to bottom, "
                   "bottom left to right, right bottom to top, top right to left), as every package numbers them: a "
                   "side written the other way round, which is implausible (check the pin figure)")
    first = next((x for x in ls["left"] if x), None)
    if "1" in nums and first != "1":
        out.append("pin_sides: pin 1 is not the first pin of the left side; the sides start from pin 1 at the top "
                   "left (left top to bottom, bottom left to right, right bottom to top, top right to left)")
    nlr, ntb = spec.get("pins_left_right"), spec.get("pins_top_bottom")
    got = rows(spec)
    for k, v, w in (("pins_left_right", nlr, got[0]), ("pins_top_bottom", ntb, got[1])):
        if isinstance(v, int) and not isinstance(v, bool) and v != w:
            out.append(f"{k} {v} disagrees with pin_sides ({w} lead places on each of those sides): the row split and "
                       "the pin figure say different things, so a pin is read onto the wrong side (check the pin "
                       "figure)")
    return out


def joined(spec):
    """(side, [the joined pins]) when the read gives joined_pins (leads that are one piece of metal with the exposed
    pad, a MOSFET's drain leads) and they are every lead of one side as the builder lays them out, else None."""
    j = spec.get("joined_pins")
    if not isinstance(j, list) or not j or spec.get("package_type") != "qfn" or not spec.get("exposed_pad"):
        return None
    try:
        sl = side_lists(spec)
    except (KeyError, TypeError):
        return None
    want = {str(x).strip() for x in j}
    for s in SIDES:
        have = [x for x in sl[s] if x]
        if have and set(have) == want and len(have) == len(j):
            return s, sorted(want, key=_key)
    return None


def joined_problems(spec):
    """joined_pins that cannot be one pad with the exposed pad -> lines (sanity's)."""
    j = spec.get("joined_pins")
    if not j:
        return []
    if spec.get("package_type") != "qfn":
        return [f"joined_pins is for a no-lead package (qfn), not {spec.get('package_type')}: give the land as a "
                "pad_table (custom) instead"]
    if not spec.get("exposed_pad"):
        return ["joined_pins names leads joined to the exposed pad, but the read gives no exposed pad"]
    if joined(spec):
        return []
    try:
        sl = side_lists(spec)
        shown = "; ".join(f"{s} {' '.join(x for x in sl[s] if x)}" for s in SIDES if any(sl[s]))
    except (KeyError, TypeError):
        shown = "not known"
    return [f"joined_pins {', '.join(map(str, j))} are not every lead of one side (the sides: {shown}): the leads "
            "that run into the exposed pad are one side's whole row (check the bottom view)"]


def ep_offset(spec):
    """(x, y) of the thermal land's centre as build() draws it: land.ep_center toward the joined side for a merged pad
    (joined), else the part's centre."""
    jn, land = joined(spec), spec.get("land") or {}
    c = land.get("ep_center") if isinstance(land, dict) else None
    if not jn or not isinstance(c, (int, float)) or isinstance(c, bool):
        return 0.0, 0.0
    sx, sy = TOWARD[jn[0]]
    return round(sx * c, 4), round(sy * c, 4)


TOWARD = {"left": (-1, 0), "right": (1, 0), "bottom": (0, 1), "top": (0, -1)}   # a side's way out, KiCad's y down


def merged_number(spec):
    """The merged pad's number: the lowest of the joined pins (KiCad's TDSON-8-1, LFPAK56: the drain is pad 5)."""
    jn = joined(spec)
    return jn[1][0] if jn else None


def _qfn(spec, fil):
    """Quad (or dual) rows: QFN/DFN toes sit at the body edge; QFP toes at the lead span."""
    e = spec["pitch"]
    body_x, body_y, T, bw = dim(spec["body_length"]), dim(spec["body_width"]), dim(spec["terminal_length"]), dim(spec["terminal_width"])
    nlr, ntb = rows(spec)
    span_x = dim(spec["lead_span"]) if spec.get("lead_span") else body_x
    span_y = dim(spec.get("lead_span_y") or spec["lead_span"]) if spec.get("lead_span") else body_y
    ep = spec.get("exposed_pad")                              # heels pulled back to keep MIN_EP_CLEAR to the EP (KLC F6.3)
    gx = dim(ep["length"])[1] + 2 * MIN_EP_CLEAR if ep else None
    gy = dim(ep["width"])[1] + 2 * MIN_EP_CLEAR if ep else None
    rx = ipc_land(span_x, T, bw, fil, min_gap=gx)             # left/right pads
    ry = ipc_land(span_y, T, bw, fil, min_gap=gy)             # top/bottom pads
    # a QFN / DFN heel pulled back to clear the EP must still land on the terminals: a DFN read with its two rows on
    # top/bottom (review 196 R-RD-4, WSON-6) had the clamp move its pads silently out past the body edge
    for cnt, r, side, g, k in ((nlr, rx, body_x, gx, "length"), (ntb, ry, body_y, gy, "width")):
        if spec["package_type"] == "qfn" and cnt and g is not None and r["G"] >= g - 1e-9 and \
                r["G"] / 2 > side[1] / 2 - T[0] / 2:
            raise ValueError(
                f"the exposed pad ({k} {dim(ep[k])[1]:g} mm) leaves the {'left/right' if r is rx else 'top/bottom'} pads "
                f"no room on the terminals: {MIN_EP_CLEAR:g} mm clear of it they start {r['G'] / 2:g} mm from the centre, "
                f"past the terminals' inner ends at the {side[1]:g} mm body's edge, which is implausible: the rows "
                "(pins_left_right / pins_top_bottom) or the exposed pad are read the other way round (check them "
                "against the drawing)")
    X = min(rx["X"], rdn(e - MIN_PAD_GAP))
    pads, sl = [], side_lists(spec)                           # each side centred on its own lead places; a place with
    for side in SIDES:                                        # no pin ("") gets no pad
        row = sl[side]
        c = len(row)
        for i, num in enumerate(row):
            if not num:
                continue
            if side == "left":                                # top->bottom
                pads.append((num, -rx["pad_ctr"], (i - (c - 1) / 2) * e, rx["pad_len"], X))
            elif side == "bottom":                            # left->right
                pads.append((num, (i - (c - 1) / 2) * e, ry["pad_ctr"], X, ry["pad_len"]))
            elif side == "right":                             # bottom->top
                pads.append((num, rx["pad_ctr"], ((c - 1) / 2 - i) * e, rx["pad_len"], X))
            else:                                             # top, right->left
                pads.append((num, ((c - 1) / 2 - i) * e, -ry["pad_ctr"], X, ry["pad_len"]))
    return pads, (body_x[1] / 2, body_y[1] / 2), {"Z": rx["Z"], "G": rx["G"], "X": X, "Zy": ry["Z"], "Gy": ry["G"]}


def corner_r(num, w, h):
    """Corner radius of a pad as pad() draws it: roundrect 25 % of the short side, capped at 0.25; EP is a plain rect."""
    return 0.0 if num is None else min(0.25 * min(w, h), 0.25)


def _clip(seg, pads, c, min_len=SILK_MIN_LEN):
    """Cut an axis-aligned silk segment wherever its centre line comes within c of a pad's real (rounded)
    outline, as KiCad measures it. pads as (num, x, y, w, h). Pieces shorter than min_len are dropped."""
    (x1, y1), (x2, y2) = seg
    horiz = abs(y1 - y2) < 1e-9
    a, b = (min(x1, x2), max(x1, x2)) if horiz else (min(y1, y2), max(y1, y2))
    keep = [(a, b)]
    for num, px, py, w, h in pads:
        r = corner_r(num, w, h)
        along, across = (px, py) if horiz else (py, px)
        half_along, half_across = (w / 2, h / 2) if horiz else (h / 2, w / 2)
        e = max(abs((y1 if horiz else x1) - across) - (half_across - r), 0)   # distance past the straight edge
        if e >= r + c:
            continue
        half = half_along - r + math.sqrt((r + c) ** 2 - e ** 2)
        lo, hi = along - half, along + half
        keep = [part for s, e_ in keep for part in ((s, min(e_, lo)), (max(s, hi), e_)) if part[1] - part[0] > 1e-6]
    keep = [(s, e) for s, e in keep if e - s >= min_len - 1e-6]
    return [((round(s, 4), y1), (round(e, 4), y1)) if horiz else ((x1, round(s, 4)), (x1, round(e, 4))) for s, e in keep]


def _left_right(spec, pads):
    """For each pad (in builder order), True when it sits in a left/right row (its length runs along X).
    Taken from how the builders lay pads out, not guessed from coordinates: the end pads of a tall dual-row part
    (DFN 2 x 4) or of a rectangular QFN have |y| > |x| but are still left/right pads."""
    t = spec["package_type"]
    if t not in ("qfn", "qfp"):
        return [True] * len(pads)                             # chips, gull-wings (and their tab): all along X
    sl = side_lists(spec)                                     # _qfn(): left, bottom, right, top; no pad on a place
    side = [s in ("left", "right") for s in SIDES for x in sl[s] if x]                     # with no pin
    return [side[i] if i < len(side) else True for i in range(len(pads))]


def one_sided_tab(spec):
    """A tab package with every lead on the one side across from its tab (TO-263, TO-252, SOT-223: tab R, leads L, as
    the read places them): its drawing's L runs from the tab's edge to the lead tips, not tip to tip."""
    tab, pos = spec.get("tab"), spec.get("pin_positions")
    if not isinstance(tab, dict) or not isinstance(pos, list) or not pos:
        return False
    sides = {p.get("side") for p in pos if isinstance(p, dict)}
    return len(sides) == 1 and None not in sides and sides != {tab.get("side", "R")}


MIN_FOOT = 0.3   # how far in from the lead tip (a two-terminal part: its body end) a maker's land read with no foot must
                 # reach. Real lands reach the foot's heel and past it (IPC's heel fillet); a land centre read as the
                 # pad's outer end shifts the pad out by half its length and stops short of it (review 2026-12-08)


def land_short(spec):
    """What of the maker's land (spec["land"]) would not solder the leads read from the same drawing, as _apply_land
    lays it: a pad (pin 1's own size included) narrower than terminal_width min, short of the lead tip (lead_span, or
    the body edge for a QFN/DFN, as _qfn takes it) or starting past the shortest foot's heel. With no foot read
    (land_sizes_leads) a pad must still reach MIN_FOOT in from the shortest lead tip. The eval scorer's maker_land
    test (eval.score covers); a 0.1 mm wide pin 1 misread for a 0.3 mm lead would become copper. -> lines."""
    land, t = spec.get("land") or {}, spec.get("package_type")
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    pl, pw, pc = (land.get(k) for k in ("pad_length", "pad_width", "pad_center"))
    if t not in ("gullwing", "qfp", "qfn", "chip", "molded") or not all(num(v) for v in (pl, pw, pc)):
        return []
    if t in ("chip", "molded"):
        return _two_terminal_land_short(spec, pl, pw, pc)
    try:
        T, b = (dim(spec[k]) if spec.get(k) else None for k in ("terminal_length", "terminal_width"))
        # a tab package (TO-263, TO-252: leads on one side, the tab on the other) has no tip-to-tip span to halve: its
        # drawing's L runs from the tab's edge to the lead tips (C3D08060G, Wolfspeed TO-263-2, benchmark 2026-10-24:
        # the maker's land was refused against a "lead tip" at L / 2), so only the pad widths are checked there
        tab = one_sided_tab(spec)
        sx = None if tab else dim(spec["lead_span"]) if spec.get("lead_span") else \
            dim(spec["body_length"]) if t == "qfn" and spec.get("body_length") else None
        sy = None if tab else dim(spec.get("lead_span_y") or spec["lead_span"]) if spec.get("lead_span") else \
            dim(spec["body_width"]) if t == "qfn" and spec.get("body_width") else None
        ntb = rows(spec)[1] if t != "gullwing" and isinstance(spec.get("pin_count"), int) else 0
    except (KeyError, TypeError, ValueError):         # a malformed dimension: sanity() / the schema check say what
        return []
    pcy = land["pad_center_y"] if num(land.get("pad_center_y")) else pc
    l1 = land["pin1_length"] if num(land.get("pin1_length")) and land["pin1_length"] > 0 else pl
    w1 = land["pin1_width"] if num(land.get("pin1_width")) and land["pin1_width"] > 0 else pw
    pads = [("pin 1 pad", l1, w1, pc + (pl - l1) / 2, sx)] if (l1, w1) != (pl, pw) else []
    pads += [("row pads" if ntb else "pads", pl, pw, pc, sx)] + ([("top/bottom row pads", pl, pw, pcy, sy)] if ntb else [])
    out, tol = [], 0.05                               # eval.score TOL["pos"]
    bare = not T and land_sizes_leads(spec)           # a gullwing built from the maker's land with no foot read: the tip
                                                      # still bounds its pads (a misread land would otherwise build)
    for what, l, w, c, span in pads:
        why = []
        if b and w < b[0] - 1e-9:
            why.append(f"{w:g} mm wide, narrower than terminal_width min {b[0]:g}")
        if span and (T or bare) and c + l / 2 < span[0] / 2 - tol:
            why.append(f"outer end at {c + l / 2:g} mm, short of the lead tip at {span[0] / 2:g}")
        if span and T and c - l / 2 > span[2] / 2 - T[0] + tol:
            why.append(f"inner end at {c - l / 2:g} mm, past the shortest foot's heel at {span[2] / 2 - T[0]:g}")
        elif span and bare and c - l / 2 > span[0] / 2 - MIN_FOOT + tol:
            why.append(f"inner end at {c - l / 2:g} mm: with no foot read it must reach {MIN_FOOT:g} mm in from the "
                       f"shortest lead tip at {span[0] / 2:g}, or the pad may miss the foot")
        if why:
            out.append(f"land pattern: the {what} ({l:g} x {w:g} mm at {c:g}) would not solder the lead read from the "
                       f"same drawing: {'; '.join(why)} (check land pad_length / pad_width / pad_center"
                       f"{' / pin1_length / pin1_width' if what == 'pin 1 pad' else ''} against the drawing)")
    return out


def _two_terminal_land_short(spec, pl, pw, pc):
    """land_short for a chip / molded part built from the maker's land with no terminal read (land_sizes_leads):
    nothing else checks that land, so its pads must reach the body's ends (a pad's outer end at least the body's
    half length min), start under the body (MIN_FOOT in from its shortest end, or a tenth of its length for the
    smallest chips: an 0201's terminal is 0.15 mm) and not meet in the middle. A read with a terminal (or inner span)
    is left as it was. -> lines."""
    if spec.get("terminal_length") is not None or spec.get("inner_span") is not None:
        return []
    try:
        L = dim(spec["body_length"]) if spec.get("body_length") else None
    except (KeyError, TypeError, ValueError):
        return []
    why, tol = [], 0.05                               # eval.score TOL["pos"]
    if L and pc + pl / 2 < L[0] / 2 - tol:
        why.append(f"outer end at {pc + pl / 2:g} mm, short of the body end at {L[0] / 2:g} (body_length min "
                   f"{L[0]:g}), and no terminal was read to check it against")
    foot = min(MIN_FOOT, L[0] / 10) if L else None
    if L and pc - pl / 2 > L[0] / 2 - foot + tol:
        why.append(f"inner end at {pc - pl / 2:g} mm: with no terminal read it must reach {foot:g} mm in from the "
                   f"body end at {L[0] / 2:g} (body_length min {L[0]:g}), or the pad may miss the terminal")
    if pc - pl / 2 <= 0:
        why.append(f"inner end at {pc - pl / 2:g} mm: the two pads meet in the middle")
    return [f"land pattern: the pads ({pl:g} x {pw:g} mm at {pc:g}) would not solder the terminals read from the same "
            f"drawing: {'; '.join(why)} (check land pad_length / pad_width / pad_center against the drawing)"] if why else []


def lead_land(spec):
    """The maker's land sizes the signal pads (pad_length, pad_width and pad_center all given), not only the thermal
    land: a land page that dimensions just the thermal pad leaves the signal pads to IPC-7351B."""
    land = spec.get("land") or {}
    return isinstance(land, dict) and all(isinstance(land.get(k), (int, float)) and not isinstance(land.get(k), bool)
                                          for k in ("pad_length", "pad_width", "pad_center"))


def land_sizes_leads(spec):
    """A gullwing read whose maker's land sizes every pad it builds: the leads' (lead_land) and a tab's, by its own
    length or the land's tab_*. Its foot length (terminal_length) then only feeds the IPC land the maker's replaces,
    so it may be left blank (LTV-352T, benchmark 2026-10-25: Lite-On prints the land, not the foot). A two-terminal
    part (chip, molded) the same way with the whole lead land: its two pads are the land's (NRS4018, Taiyo Yuden, PC
    read sample 2026-11-17: the catalogue prints the land, not the terminals); land_short then checks the land
    against the body's ends instead."""
    tab, land, t = spec.get("tab"), spec.get("land") or {}, spec.get("package_type")
    if t in ("chip", "molded"):
        return lead_land(spec)
    return t == "gullwing" and lead_land(spec) and (
        not tab or isinstance(tab, dict) and (bool(tab.get("length")) or all(land.get(k) for k in TAB_LAND)))


def _land_foot(spec, span):
    """The foot an IPC land stands in with under the maker's land (land_sizes_leads): the stretch of the lead tip the
    land's pad covers, at least 0.1 mm and at most the pad. Its pads are replaced, so it only keeps the IPC sum whole."""
    land = spec["land"]
    return min(max(span[1] / 2 - (land["pad_center"] - land["pad_length"] / 2), 0.1), land["pad_length"])


def thermal_land_small(spec):
    """The land's thermal copper (ep_across x ep_along) smaller than the package's exposed pad at its minimum, either
    way round: the copper would not cover the pad it solders, so the land was misread (a land is never smaller than
    the pad it is for). -> the reason, or None."""
    land, ep = spec.get("land") or {}, spec.get("exposed_pad") or {}
    a, b = land.get("ep_across"), land.get("ep_along")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (a, b)):
        return None
    try:
        mins = sorted(dim(ep[k])[0] for k in ("length", "width"))
    except (KeyError, TypeError):
        return None
    if all(x >= m - 0.05 for x, m in zip(sorted((a, b)), mins)):
        return None
    return (f"the thermal land {a:g} x {b:g} mm is smaller than the exposed pad's minimum {mins[0]:g} x {mins[1]:g} mm "
            "(check land.ep_across / ep_along against the land page)")


TAB_LAND = ("tab_length", "tab_width", "tab_center")


def _apply_land(spec, pads):
    """Replace the IPC-computed signal pads with the datasheet's recommended land (the tab too when the land sizes it:
    tab_length / tab_width / tab_center, else it keeps its IPC size). A pin 1
    the land draws another size (pin1_length / pin1_width) keeps the row's outer end and its lead's centre line."""
    land = spec["land"]
    lcy = land.get("pad_center_y", land["pad_center"])
    n_sig = len(pads) - (1 if spec.get("tab") else 0)
    lr = _left_right(spec, pads)
    out = []
    for i, (num, x, y, w, h) in enumerate(pads):
        ll, lw, lc, cy = land["pad_length"], land["pad_width"], land["pad_center"], lcy
        if str(num) == "1" and (land.get("pin1_length") or land.get("pin1_width")):
            l1 = land.get("pin1_length") or ll
            lc, cy = lc + (ll - l1) / 2, cy + (ll - l1) / 2
            ll, lw = l1, land.get("pin1_width") or lw
        if i >= n_sig and all(land.get(k) for k in TAB_LAND):     # the tab from the maker's tab land
            out.append((num, math.copysign(land["tab_center"], x), y, land["tab_length"], land["tab_width"]))
        elif i >= n_sig:
            out.append((num, x, y, w, h))
        elif lr[i]:                                           # left/right row: length runs along X
            out.append((num, math.copysign(lc, x), y, ll, lw))
        else:                                                 # top/bottom row (QFN/QFP)
            out.append((num, x, math.copysign(cy, y), lw, ll))
    return out


REACH_MM, REACH_FEET = 3.0, 2.5     # a gull-wing lead's reach past the body: over both is no real lead (_reach_problems)


def _reach_problems(spec):
    """A gull-wing's leads against its body, both ways (round 1 of compartmental testing, open items 14 and 16):
    - too far: the lead span past the plastic, (E max - E1 min) / 2, over REACH_MM and over REACH_FEET x the longest
      foot. No gull-wing of the checked standard table reaches over 2.3 mm (a 6.6 mm SOP-8 at 2.54 mm pitch), and the
      ones that reach furthest for their foot (a 4-lead SO, 1.5 mm for a 0.5 mm foot) are well under 3 mm: a 12 mm span
      on a 3.9 mm SOIC (pads 5.5 mm out) is a span from another row or read twice.
    - too near: two nominal feet must fit between the span and the body, E max - E1 min >= 2 x L nom, on a dual row
      (leads listed on one side only put all the room on that side); a SOIC read with D and E1 the other way round
      leaves 0.7 mm a side for a 0.835 mm foot. J leads (SOJ, PLCC: under the body) are not judged."""
    if re.search(r"SOJ|PLCC|J[- ]?lead", f"{spec.get('name') or ''} {spec.get('description') or ''}", re.I):
        return []
    try:
        span, body, foot = dim(spec["lead_span"]), dim(spec["body_width"]), dim(spec["terminal_length"])
    except (KeyError, TypeError, ValueError):
        return []
    reach = (span[2] - body[0]) / 2
    if reach > REACH_MM and reach > REACH_FEET * foot[2]:
        return [f"lead_span max {span[2]:g} mm reaches {reach:.2f} mm past body_width min {body[0]:g} mm, over "
                f"{REACH_MM:g} mm and {REACH_FEET:g} x the longest foot ({foot[2]:g} mm): no gull-wing lead reaches so "
                "far, which is implausible (a span from another row of the drawing, or read twice? check lead_span and "
                "body_width)"]
    pos = spec.get("pin_positions")
    sides = {p.get("side") for p in pos if isinstance(p, dict)} if isinstance(pos, list) else set()
    if (not sides or {"L", "R"} <= sides) and 2 * reach < 2 * foot[1] - 0.01:
        return [f"terminal_length nom {foot[1]:g} mm does not fit twice between lead_span max {span[2]:g} and "
                f"body_width min {body[0]:g} mm: are body_length and body_width (D and E1) the other way round, or the "
                "span read short? (check them against the drawing)"]
    return []


def sanity(spec):
    """Catch the usual datasheet-reading mistakes before they turn into a plausible-looking but wrong footprint.
    Returns a list of plain-language problems (empty when the numbers hang together)."""
    spec = qfp_frame(spec)[0]                         # a QFP's body in build()'s frame, however the read named it
    errs, t = [], spec["package_type"]
    nom = lambda k: dim(spec[k])[1] if spec.get(k) is not None else None
    sub = lambda k: spec.get(k) if isinstance(spec.get(k), dict) else {}
    # (the tab and a QFP's second span too: a tab of width min 2, max 1000 was a metre of copper, fuzz 2026-12-06)
    for k, v in [(k, spec.get(k)) for k in ("body_length", "body_width", "lead_span", "lead_span_y", "terminal_length",
                                            "terminal_width", "inner_span", "pitch")] + \
            [(f"tab.{k}", sub("tab").get(k)) for k in ("width", "length")]:
        lo, _, hi = dim(v) if v is not None and k != "pitch" else (v, v, v)
        if v is None:
            continue
        if lo > hi:
            errs.append(f"{k}: min {lo} is bigger than max {hi}")
        if hi > 60:
            errs.append(f"{k} = {hi}: that looks like mils or 0.01 mm units; the spec is in millimetres")
        if k in ("body_length", "body_width") and hi <= 0:     # (round 1 of compartmental testing, open item 14)
            errs.append(f"{k} {hi:g} mm: a body side must be above 0 (the drawing's {k} was not read?)")
    # a nominal outside its own min .. max: the builders draw the body, the exposed pad and the tab from nom, so
    # {"min": 2.3, "nom": 100, "max": 2.9} was a 100 mm body the min / max checks above never saw (fuzz 2026-12-06)
    for k, v in [(k, spec.get(k)) for k in ("body_length", "body_width", "lead_span", "lead_span_y", "terminal_length",
                                            "terminal_width", "inner_span")] + \
            [(f"{o}.{k}", sub(o).get(k)) for o in ("exposed_pad", "tab") for k in ("length", "width")]:
        if isinstance(v, dict) and "nom" in v:
            lo, mid, hi = dim(v)
            if lo <= hi and not lo - 1e-9 <= mid <= hi + 1e-9:
                errs.append(f"{k}: nom {mid:g} is not between its min {lo:g} and max {hi:g} (check the drawing's row)")
    off = sub("tab").get("offset")
    if isinstance(off, (int, float)) and not isinstance(off, bool) and abs(off) > 60:
        errs.append(f"tab.offset = {off:g}: that looks like mils or 0.01 mm units; the spec is in millimetres")
    # the maker's land becomes copper as given, so the same 60 mm limit holds for it: a land typed in mils put a 0603's
    # pads a metre apart and neither build() nor the checker said so (fuzz 2026-12-06)
    for k, v in sorted(sub("land").items()):
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 60:
            errs.append(f"land.{k} = {v:g}: that looks like mils or 0.01 mm units; the spec is in millimetres")
    # ... and a land under 60 mm can still sit far from the part: pads whose centres are past the leads' tips by more
    # than their own length solder nothing (pad_center 20 on a 0603). The datasheet read is held for this already
    # (datasheet._review); a hand-written spec, the UI and MCP previews come here only (fuzz 2026-12-06)
    lc, ll = sub("land").get("pad_center"), sub("land").get("pad_length")
    ok = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    # a two-terminal part's pads sit at its ends, along body_length (Quectel's YC0010AA chip antenna, 5.2 x 2.0 mm, MCP
    # test 2026-12-14: its printed land, pads 2.6 mm from the centre, was refused against the 2.2 mm body_width)
    span = "lead_span" if spec.get("lead_span") is not None else \
        "body_length" if spec.get("package_type") in ("chip", "molded") else "body_width"
    if ok(lc) and ok(ll) and spec.get(span) is not None and lc > dim(spec[span])[2] / 2 + ll:
        errs.append(f"land.pad_center {lc:g} mm puts the pads past the leads ({span} max {dim(spec[span])[2]:g} mm): "
                    "pad_center is from the part centre to each pad centre, half the centre-to-centre distance "
                    "across the rows")
    # ... and a chip's pads must reach its ends: an 0603 (1.6 mm long) read with its centre-to-centre 1.6 as pad_center
    # puts both pads clear of the part, inside the check above (review 2026-12-15)
    elif ok(lc) and ok(ll) and spec.get(span) is not None and spec.get("package_type") in ("chip", "molded") \
            and lc - ll / 2 > dim(spec[span])[2] / 2:
        errs.append(f"land.pad_center {lc:g} mm puts the pads past the part's ends (inner edge {lc - ll / 2:g} mm from "
                    f"the centre, {span} max {dim(spec[span])[2]:g} mm): pad_center is from the part centre to each "
                    "pad centre, half the centre-to-centre distance")
    ep = spec.get("exposed_pad")
    if ep and min(dim(ep["length"])[1], dim(ep["width"])[1]) < 0.1:    # as build() refuses a signal pad under 0.1 mm
        errs.append(f"the exposed pad is {dim(ep['length'])[1]:g} x {dim(ep['width'])[1]:g} mm: too small to be a pad "
                    "(check its length/width)")
    if errs:
        return errs
    L, W, T = nom("body_length"), nom("body_width"), nom("terminal_length")
    if t in ("chip", "molded") and L is not None and L < 0.2:     # the smallest chip (008004) is 0.25 mm long
        errs.append(f"body_length {L} mm is smaller than any chip part: is the drawing in inches? The spec is in millimetres")
    pos = spec.get("pin_positions") or []
    if t == "gullwing" and pos and spec.get("body_length") is not None:
        lim = dim(spec["body_length"])[2] / 2
        far = [p for p in pos if abs(p["offset"]) > lim + 1e-6]
        if far:
            errs.append(f"pin {far[0]['number']} offset {far[0]['offset']} is outside the {round(L, 3)} mm body length "
                        f"(offsets run from -{round(lim, 3)} to +{round(lim, 3)}): check the drawing")
    if t in ("chip", "molded") and T and not spec.get("inner_span") and 2 * dim(spec["terminal_length"])[0] >= dim(spec["body_length"])[2]:
        errs.append(f"terminal_length {T} is half the body length or more: it should be one end-cap/foot, not the whole part")
    if t == "gullwing":
        span = nom("lead_span")
        if span is not None and span < W + 0.1:                     # leads must stick out past the plastic
            errs.append(f"lead_span {span} is not bigger than body_width {round(W, 3)}: lead_span is the tip-to-tip size "
                        "across the leads (E), body_width the plastic (E1); are they swapped?")
        if span is not None and T and T >= span / 2:
            errs.append(f"terminal_length {T} is half the lead span or more")
        errs += _reach_problems(spec)
    if t == "qfp":                                  # each span across the body side it crosses (_qfn: X is body_length)
        for k, side, sk in (("lead_span", L, "body_length"), ("lead_span_y" if spec.get("lead_span_y") else "lead_span", W, "body_width")):
            span = nom(k)
            if span is not None and side is not None and span < side + 0.1:
                errs.append(f"{k} {span} is not bigger than {sk} {round(side, 3)}: {k} is the tip-to-tip size across the "
                            f"leads, {sk} the plastic it crosses; are they swapped?"
                            + (" (a rectangular QFP gives its top/bottom span as lead_span_y)" if sk == "body_width"
                               and k == "lead_span" else ""))
        span = nom("lead_span")
        if span is not None and T and T >= span / 2:
            errs.append(f"terminal_length {T} is half the lead span or more")
    n = spec.get("pin_count")
    if t == "gullwing" and n and not spec.get("pin_positions") and n % 2:
        errs.append(f"pin_count {n} is odd: a dual-row part needs an even count, or list the pads in pin_positions "
                    "(as for SOT-23)")
    listed = [str(p.get("number")) for p in pos if isinstance(p, dict) and str(p.get("number")).isdecimal()]
    twice = sorted({x for x in listed if listed.count(x) > 1}, key=int)
    if t == "gullwing" and twice and listed:
        # a number listed twice with another missing is a slip of the read or the hand (3, 3 for 3, 4), not two leads
        # of one pin: those are listed with every number present (full review 2026-11-10: built, with a warning)
        other = {str((spec.get(k) or {}).get("number")) for k in ("tab", "exposed_pad") if isinstance(spec.get(k), dict)}
        gone = [str(i) for i in range(1, max(max(map(int, listed)), n or 0) + 1) if str(i) not in listed
                and str(i) not in other]
        if gone:
            errs.append(f"pin_positions lists pad {', '.join(twice)} twice and has no pad {', '.join(gone[:6])}: "
                        "one of them is misnumbered; check the pad numbers against the drawing")
    dep = re.match(r"[A-Za-z][A-Za-z0-9]*?-(\d+)-(\d+)(?=_|$)", str(spec.get("name") or ""))
    if t == "gullwing" and n and not spec.get("pin_positions") and dep and n < int(dep.group(2)) and \
            int(dep.group(1)) < int(dep.group(2)):        # UCC256301's SOIC-14-16 built as 7 + 7 would be a wrong land
        errs.append(f"{spec['name']} puts {dep.group(1)} pins on {dep.group(2)} places: list the pads in pin_positions "
                    f"(a full dual row of {n} pads puts them on the wrong places)")
    errs += pin_sides_problems(spec) + joined_problems(spec)
    if t in ("qfn", "qfp") and n and not listed_sides(spec):   # (pin_sides: its own count, above)
        nlr, ntb = rows(spec)
        if 2 * nlr + 2 * ntb != n:
            errs.append(f"pin_count {n} doesn't equal 2 x {nlr} (left/right) + 2 x {ntb} (top/bottom); "
                        "set pins_left_right / pins_top_bottom")
    if t in ("gullwing", "qfp", "qfn") and spec.get("pitch") and spec.get("pin_count") and not spec.get("pin_positions"):
        n = spec["pin_count"]
        # each row against the body side it runs along: QFN / QFP left and right rows down body_width (Y), top and
        # bottom rows along body_length (X); a DFN read with the two swapped put its pads out past the terminals
        sides = [(n // 2, L, None)] if t == "gullwing" else [(rows(spec)[0], W, "body_width"), (rows(spec)[1], L, "body_length")]
        for per, side, key in sides:
            row = (per - 1) * spec["pitch"]
            if per > 1 and side is not None and row >= side:
                errs.append(f"{per} pins at {spec['pitch']} mm pitch need {row:.2f} mm, more than the {side} mm body"
                            + (f" ({key}, the side that row runs along): check pitch, pin_count and body_length / "
                               "body_width" if key else ": check pitch and pin_count"))
        tw = spec.get("terminal_width")
        if tw and dim(tw)[0] >= spec["pitch"]:
            errs.append(f"terminal_width {dim(tw)[0]} is not smaller than the {spec['pitch']} mm pitch")
    if t == "qfn" and T and T >= min(L, W) / 2:
        errs.append(f"terminal_length {T} reaches the middle of the {L} x {W} body")
    if t == "qfn" and isinstance(n, int) and "pins_left_right" not in spec and "pins_top_bottom" not in spec \
            and not listed_sides(spec) and not spec.get("pin_positions"):
        # no split given: a quarter of the pins per side is right only for a square body and a count of four sides.
        # Anything else was laid out by guess (full review 2026-11-10: 6 pins became 1+2+1+2, 10 became 2+3+2+3)
        square = L is not None and W is not None and abs(L - W) <= max(0.1, 0.05 * min(L, W))
        if n % 4 or not square:
            errs.append(f"{n} pins on a {L} x {W} mm body and no pins_left_right / pins_top_bottom: "
                        + ("the count is not a multiple of 4" if n % 4 else "the body is not square")
                        + ", so a quarter of the pins per side would be a guess. Give the split (a DFN / SON: "
                        f"pins_left_right {n // 2}, pins_top_bottom 0) or list the sides in pin_sides")
    ep = spec.get("exposed_pad")
    bx, by = (W, L) if t == "gullwing" else (L, W)            # EP length is along X: gullwing X is body_width (E1)
    if ep and (dim(ep["length"])[1] >= bx or dim(ep["width"])[1] >= by):
        errs.append("the exposed pad is as big as the body: check its length/width")
    elif ep and t == "qfn" and T:
        tmin = dim(spec["terminal_length"])[0]
        tb = rows(spec)[1] if isinstance(n, int) else spec.get("pins_top_bottom", 1)
        if dim(ep["length"])[1] + 2 * tmin > dim(spec["body_length"])[2] or (
                tb and dim(ep["width"])[1] + 2 * tmin > dim(spec["body_width"])[2]):
            errs.append("the exposed pad would overlap the terminals: check its size against the body and terminal_length")
    return errs


def qfp_frame(spec):
    """(spec, notes): a QFP read with body_length / body_width the other way round from build()'s frame (lead_span
    crosses body_length, on X; lead_span_y, or lead_span when square, crosses body_width) turned to it. JEDEC labels
    give that read (LQFP-128 14x20: body_length D1 = 20, body_width E1 = 14, lead_span E = 16, lead_span_y D = 22).
    The pads come from the spans and the row counts, so only the body (and its exposed pad) turns; only when the
    read's own spans clear the turned bodies and not the bodies as read. Every QFP check and the build use this frame."""
    if spec.get("package_type") != "qfp" or not all(spec.get(k) is not None for k in ("body_length", "body_width", "lead_span")):
        return spec, []
    try:
        L, W, sx = dim(spec["body_length"])[1], dim(spec["body_width"])[1], dim(spec["lead_span"])[1]
        sy = dim(spec.get("lead_span_y") or spec["lead_span"])[1]
        fits = lambda bx, by: sx >= bx + 0.1 and sy >= by + 0.1
        if fits(L, W) or not fits(W, L):
            return spec, []
        # the spans alone can be the read's mistake (lead_span and lead_span_y swapped: QFP-52 12x14 built every toe
        # 1 mm off): the rows must agree. The left/right rows run along body_width, so after the turn the side with
        # more pins is the longer one; with no row split, or equal rows, nothing says which way: not turned
        nlr, ntb = spec.get("pins_left_right"), spec.get("pins_top_bottom")
        if not (isinstance(nlr, int) and isinstance(ntb, int)) or nlr == ntb or (nlr > ntb) != (L > W):
            return spec, []
        ep = spec.get("exposed_pad")
        out = dict(spec, body_length=spec["body_width"], body_width=spec["body_length"])
        if isinstance(ep, dict) and ep.get("length") is not None and ep.get("width") is not None:
            el, ew = dim(ep["length"])[1], dim(ep["width"])[1]   # a pad runs with the body's long side (Y here, after
            if (el > ew) != (W > L) and el != ew:               # the turn), whichever way round the read gave it
                out["exposed_pad"] = dict(ep, length=ep["width"], width=ep["length"])
    except (TypeError, KeyError, ValueError):         # a malformed number: sanity() says what is wrong
        return spec, []
    return out, [f"body read the other way round (lead_span {round(sx, 3)} crosses the {round(W, 3)} mm side): "
                 f"body_length {round(W, 3)} on X, body_width {round(L, 3)} on Y"]


def orient_rows(spec):
    """(spec, notes): a QFN / DFN read with its two rows top and bottom (pins_left_right 0) turned 90 degrees to rows
    left and right, as the IPC zero orientation and KLC F1.2 draw it (pin 1 upper left). The land is the same, turned:
    body length and width, the exposed pad's length and width and the two row counts change places (round 1 of
    compartmental testing, open item 15: such a read built pin 1 lower left). A read that lists its sides (pin_sides)
    or places its pads (pin_positions) is built as it lists them, and so is one with the maker's land for its leads
    (its pad_center / pad_center_y are given per row as read)."""
    if spec.get("package_type") != "qfn" or listed_sides(spec) or spec.get("pin_positions") or \
            spec.get("lead_span_y") is not None or lead_land(spec):
        return spec, []
    try:
        nlr, ntb = rows(spec)
    except (KeyError, TypeError):
        return spec, []
    if nlr != 0 or not ntb:
        return spec, []
    out = dict(spec, pins_left_right=ntb, pins_top_bottom=0, body_length=spec.get("body_width"),
               body_width=spec.get("body_length"))
    ep = spec.get("exposed_pad")
    if isinstance(ep, dict) and "length" in ep and "width" in ep:
        try:                                          # a pad that does not fit between the rows as read is a read at
            room = dim(spec["body_width"])[1] - 2 * dim(spec["terminal_length"])[1]   # odds with itself: refused
            if dim(ep["width"])[1] > room + 1e-9:     # as before (sanity), never turned into a fit (test_rd4)
                return spec, []
        except (KeyError, TypeError, ValueError):
            return spec, []
        out["exposed_pad"] = dict(ep, length=ep["width"], width=ep["length"])
    return out, ["turned 90 degrees to rows left and right (pin 1 upper left): the rows were read top and bottom"]


def orient_dfn(spec):
    """(spec, notes): a two-row DFN (pins left and right only) whose rows do not fit along body_width as read but fit
    along body_length, with the body's sides changing places (and the exposed pad's with them). Makers letter the two
    sides either way round (ST's TDFN-12 2 x 3: D = 3 along the rows), while ecadlib's left and right rows run along
    body_width; the read's own numbers rule the other way out (STM6601, PC read sample 2026-11-17). A body the rows fit
    either way (square) or neither way stays as read, and so does one with its pads placed (pin_positions)."""
    if spec.get("package_type") != "qfn" or spec.get("pin_positions"):
        return spec, []
    try:
        nlr, ntb = rows(spec)
        e, L, W = spec["pitch"], dim(spec["body_length"]), dim(spec["body_width"])
        b = dim(spec["terminal_width"]) if spec.get("terminal_width") else (0, 0, 0)
    except (KeyError, TypeError, ValueError):
        return spec, []
    if ntb or nlr < 2 or not isinstance(e, (int, float)) or isinstance(e, bool) or e <= 0:
        return spec, []
    span = (nlr - 1) * e + b[2]
    if span <= W[2] + 1e-6 or span > L[2] + 1e-6:
        return spec, []
    out = dict(spec, body_length=spec["body_width"], body_width=spec["body_length"])
    ep = spec.get("exposed_pad")
    if isinstance(ep, dict) and "length" in ep and "width" in ep:
        out["exposed_pad"] = dict(ep, length=ep["width"], width=ep["length"])
    return out, [f"body_length and body_width changed places: the {nlr} pins of each left/right row ({span:.2f} mm "
                 f"at pitch {e:g}) do not fit along the {W[1]:g} mm side as read, but do along the {L[1]:g} mm one "
                 "(the maker letters the sides the other way round)"]


def orient_ep(spec):
    """(spec, notes): the spec with its exposed pad the way build() lays it. Each turn needs the read's own numbers to
    rule the other way out, never a reference footprint; the cross-check compares what is built (crosscheck.critical).
    - gullwing: a PowerPAD read long side first in a body that runs down the rows turns to run with the body
      (TLC5951DAP, benchmark 2026-10-18: 5.7 x 3.04 across the rows pushed every heel out past the body).
    - qfn with pins on two sides only (DFN): an exposed pad that cannot sit between the two rows of terminals as read
      (pad + 2 terminal lengths wider than the body, at nominal) but clears them turned, by MIN_EP_CLEAR a side, is
      turned (LT3652IDD, benchmark 2026-10-21: DFN-12 3 x 3, EP 2.38 x 1.65 read with 0.4 mm terminals; 1.65 across
      the rows). When both ways fit, or neither, the pad stays as read."""
    ep, t = spec.get("exposed_pad"), spec.get("package_type")
    if not isinstance(ep, dict) or ep.get("length") is None or ep.get("width") is None:
        return spec, []
    try:
        el, ew = dim(ep["length"])[1], dim(ep["width"])[1]
        turned = dict(spec, exposed_pad=dict(ep, length=ep["width"], width=ep["length"]))
        if t == "gullwing" and spec.get("body_length") and spec.get("body_width") and \
                el > ew and dim(spec["body_length"])[1] > dim(spec["body_width"])[1]:
            return turned, [f"exposed pad turned to run with the body: {round(ew, 3)} across the rows, "
                            f"{round(el, 3)} along them"]
        if t == "qfn" and spec.get("terminal_length") and spec.get("body_length") and rows(spec)[1] == 0:
            room = dim(spec["body_length"])[1] - 2 * dim(spec["terminal_length"])[1]     # between the two rows
            if el > room + 1e-9 and ew <= room - 2 * MIN_EP_CLEAR + 1e-9 and (not spec.get("body_width") or el < dim(spec["body_width"])[1]):
                return turned, [f"exposed pad turned to clear the terminals: {round(ew, 3)} across the rows, "
                                f"{round(el, 3)} along them ({round(el, 3)} does not fit the {round(room, 3)} mm "
                                "between the rows)"]
    except (TypeError, KeyError, ValueError):         # a malformed number: sanity() says what is wrong
        pass
    return spec, []


ADVANCED = ("bga", "pin_header", "connector", "custom")



def ep_mask(land, ew, eh):
    """(width, height, note) of the solder mask opening on a thermal land of ew x eh copper: the land's ep_mask_across x
    ep_mask_along when the datasheet draws the land solder-mask-defined (TI PowerPAD: TLC5951DAP 3.39 x 6.35 open on
    5.2 x 12.5 copper), turned when it only fits inside the copper the other way round (with a note), else the copper
    itself (with a note when a mask was read but cannot be the opening: larger than the copper, or one size only)."""
    ma, mb = (land or {}).get("ep_mask_across"), (land or {}).get("ep_mask_along")
    num = lambda v: isinstance(v, (int, float)) and v > 0
    if not (num(ma) or num(mb)):
        return ew, eh, None
    fits = lambda a, b: num(a) and num(b) and a <= ew + 1e-9 and b <= eh + 1e-9
    if fits(ma, mb):
        return (ew, eh, None) if (ma, mb) == (ew, eh) else (ma, mb, None)
    if fits(mb, ma):
        return mb, ma, (f"thermal land mask opening turned to fit its copper: {mb:g} across the rows, {ma:g} along "
                        f"them (read {ma:g} x {mb:g} on {ew:g} x {eh:g} copper)")
    return ew, eh, (f"thermal land mask opening {ma} x {mb} does not fit inside the {ew:g} x {eh:g} copper either way: "
                    "the whole land is open (check the land page)")


def non_finite(v, path=""):
    """The first NaN / infinite number anywhere in a spec, as (path, value), else None. json.loads takes NaN and
    Infinity, and the schema's minimum lets NaN through (NaN < 0 is False), so they reach the builders, where every
    comparison with NaN is False: a "nan" coordinate was written and footprint_check passed it."""
    if isinstance(v, float) and not math.isfinite(v):
        return path or "value", v
    items = v.items() if isinstance(v, dict) else enumerate(v) if isinstance(v, list) else ()
    for k, x in items:
        hit = non_finite(x, f"{path}.{k}" if path and isinstance(k, str) else f"{path}[{k}]" if path else str(k))
        if hit:
            return hit
    return None


COUNTS = ("pin_count", "pins_left_right", "pins_top_bottom", "rows", "cols")


def whole_counts(spec):
    """The spec with a count written as 8.0 or 0.0 (a whole number to the schema, a float to Python's range()) as the
    integer it is; unchanged when every count is one already."""
    fix = {k: int(spec[k]) for k in COUNTS if isinstance(spec.get(k), float) and spec[k].is_integer()}
    return dict(spec, **fix) if fix else spec


# A land drawn with its outer span (Z, Y1) or inner gap (G) across the pad rows and no centre-to-centre C (2026-12-12,
# free batch: FUSB302 MLP-14 span 2.43 with 0.58 pads, AP63205 TSOT-26 Y1 3.199, M24512 TSSOP8 7.0): the read copies
# it as printed and pad_center is worked out here, so a read that did the sum and one that left the land out agree.
LAND_SPANS = (("pad_center", "pad_outer_span", "pad_inner_gap"), ("pad_center_y", "pad_outer_span_y", "pad_inner_gap_y"))
SPAN_TOL = 0.05                                       # mm: C/2 and a span's (Z - L)/2 as printed to 0.01 .. 0.05


def land_spans(land, review):
    """land with pad_center (pad_center_y) worked out from pad_outer_span (_y) or pad_inner_gap (_y) and pad_length
    when the read gave no pad_center: (span - pad_length) / 2, (gap + pad_length) / 2. A pad_center given is kept;
    a span that puts the pads elsewhere is a review line. A pad_length the drawing leaves out is half of what the span has
    over the gap when it prints both; else nothing is worked out without it."""
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0
    if not isinstance(land, dict):
        return land
    span, gap = land.get("pad_outer_span"), land.get("pad_inner_gap")
    if land.get("pad_length") is None and land.get("pad_center") is None and num(span) and num(gap) and 0.2 <= span - gap < span:
        # (Vishay's IHLP lands print the outer span, the gap and the pads' width: the length is what is left, 2026-12-22)
        land = dict(land, pad_length=round((span - gap) / 2, 4))
        review.append(f"land: pad_length {land['pad_length']:g} mm worked out from pad_outer_span {span:g} mm and pad_inner_gap "
                      f"{gap:g} mm ((pad_outer_span - pad_inner_gap) / 2)")
    if not num(land.get("pad_length")):
        return land
    ll, land = land["pad_length"], dict(land)
    for ck, span, gap in LAND_SPANS:
        got = [(k, land[k], round((land[k] - ll) / 2 if k == span else (land[k] + ll) / 2, 4))
               for k in (span, gap) if num(land.get(k))]
        bad = [g for g in got if g[0] == span and g[2] <= ll / 2]
        for k, v, _ in bad:                           # 2 x pad_length or less: the rows would meet (C read as Z?)
            review.append(f"land pattern: {k} {v:g} mm with pad_length {ll:g} mm leaves no room between the pad rows; "
                          f"is {v:g} the centre-to-centre distance (C), not the outer edge to outer edge?")
        got = [g for g in got if g not in bad]
        if not got:
            continue
        if num(land.get(ck)):
            ref, what = land[ck], f"{ck} {land[ck]:g} mm"
        else:
            land[ck] = ref = got[0][2]
            what = f"{ck} {ref:g} mm (from {got[0][0]})"
            sign = "-" if got[0][0] == span else "+"
            review.append(f"land: {ck} {ref:g} mm worked out from {got[0][0]} {got[0][1]:g} mm and pad_length {ll:g} mm "
                          f"(({got[0][0]} {sign} pad_length) / 2)")
        for k, v, c in got:
            if abs(c - ref) > SPAN_TOL + 1e-9:
                review.append(f"land pattern: {what} but {k} {v:g} mm with pad_length {ll:g} mm puts the pad centres at "
                              f"{c:g} mm; {ck} kept: check which the land drawing prints")
    return land


def with_pad_centers(spec):
    """The spec, its land's pad_center worked out from a printed span or gap (land_spans) as the datasheet route does
    before it builds: `ecadlib footprint gen` and the web preview drew IPC pads for such a land and did not say so
    (audit 2026-12-21, DS7)."""
    land = spec.get("land")
    return dict(spec, land=land_spans(land, [])) if isinstance(land, dict) else spec


def land_lacks(spec):
    """What is said of a land whose three numbers are not all given (the pads are then IPC's, not the land's), or ''."""
    land = with_pad_centers(spec).get("land")
    given = [k for k in ("pad_length", "pad_width", "pad_center", "pad_outer_span", "pad_inner_gap") if (land or {}).get(k)]
    lacks = [k for k in ("pad_length", "pad_width", "pad_center") if k not in given]
    return f"land: no {' and no '.join(lacks)}, so the pads are IPC-7351B's and not this land's" if given and lacks else ""


def build(spec, density=None):
    """Return (kicad_mod_text, report_dict)."""
    bad = non_finite(spec)
    if bad:
        raise ValueError(f"the package numbers don't add up: {bad[0]} is {bad[1]}, not a number (check the drawing)")
    spec = with_pad_centers(whole_counts(spec))
    if spec["package_type"] in ADVANCED:
        from . import footprint_adv
        return footprint_adv.build(spec, density)
    spec, framed = qfp_frame(spec)
    spec, rowed = orient_rows(spec)
    spec, turned = orient_ep(spec)
    turned = framed + rowed + turned
    problems = sanity(spec)
    if problems:
        raise ValueError("the package numbers don't add up: " + "; ".join(problems))
    density = density or spec.get("density", "B")
    t = spec["package_type"]
    fam = family(spec)
    fil = FILLETS[fam][density]
    rep = {"name": spec["name"], "type": t, "density": density, "ipc_family": fam, **({"notes": turned} if turned else {})}
    if t in ("chip", "molded"):
        pads, (bx, by), r = _two_terminal(spec, fil)
    elif t == "gullwing":
        pads, (bx, by), r = _gullwing(spec, fil)
    else:                                                     # qfn, qfp
        pads, (bx, by), r = _qfn(spec, fil)
    rep.update(r)
    want, numbered = spec.get("pin_count"), len({p[0] for p in pads})
    # package_schema.json: signal pins, so a tab that is pin 2 again (SOT-223-3_TabPin2) is not counted twice; a spec
    # file written when this said "a tab counts" (every pad) still builds. Only with pin_positions: in the standard
    # dual row such a tab lands on the other row's leads
    if want and want == numbered != len(pads) and not spec.get("pin_positions"):
        raise ValueError(f"the tab repeats a lead number, so the {want} pad numbers are on {len(pads)} pads: a tab "
                         "that repeats a lead number needs pin_positions (in the standard dual row it lands on the "
                         "other row's leads)")
    if want and want != len(pads) and not (want == numbered and spec.get("pin_positions")):
        raise ValueError(f"pin_count is {want} but the layout gives {numbered} pad numbers"
                         f"{f' on {len(pads)} pads' if len(pads) != numbered else ''} (count each pad number once, "
                         "without an exposed pad; a tab with a number of its own counts, a tab that repeats a lead "
                         "number needs pin_positions)")
    short = [p for p in pads if min(p[3], p[4]) < 0.1]
    if short:
        why = "the exposed pad leaves no room for the pads" if spec.get("exposed_pad") else "the lead dimensions leave no room"
        raise ValueError(f"{why}: pad {short[0][0]} would be {min(short[0][3], short[0][4]):.2f} mm (check the drawing)")
    if lead_land(spec):                                       # the datasheet's recommended land pattern wins over IPC
        pads = _apply_land(spec, pads)
        lw, ll, lc = spec["land"]["pad_width"], spec["land"]["pad_length"], spec["land"]["pad_center"]
        rep.update({"Z": round(2 * lc + ll, 4), "G": round(2 * lc - ll, 4), "X": lw, "land_source": "datasheet"})
    polarized = bool(spec.get("polarized"))
    two_term = t in ("chip", "molded") or (t == "gullwing" and len(pads) == 2)

    ep = spec.get("exposed_pad")
    ep_lines = []
    ox = oy = 0.0                                             # the thermal land's centre (off it for a merged pad)
    jn = joined(spec)
    lr_all = _left_right(spec, pads)                          # (before a merge takes the joined leads out)
    if jn:
        lr_all = [s for p, s in zip(pads, lr_all) if p[0] not in jn[1]]
        ep, gone, pads = _merge(spec, jn, pads, rep)
        ox, oy = rep["ep_at"]
    if ep:
        ew, eh = dim(ep["length"])[1], dim(ep["width"])[1]
        land = spec.get("land") or {}
        if land.get("ep_across") and land.get("ep_along"):   # the maker's thermal land (TI PowerPAD: 3.4 x 5 around a
            ew, eh = land["ep_across"], land["ep_along"]      # 3 x 3 exposed pad), as KiCad draws it
            rep["ep_land"] = "datasheet"
        if jn:
            _merged_covers(jn, gone, ew, eh, ox, oy)
        given = ep.get("number") not in (None, "")                                    # (an EP read as pin 0 stays 0)
        epnum = str(ep["number"] if given else (spec.get("pin_count") or len(pads)) + 1)  # pin_positions may omit pin_count
        if not given and epnum in {p[0] for p in pads}:
            # leads numbered with gaps (SOIC-14-16: 14 leads numbered up to 16) or a tab numbered pin_count + 1: the
            # default would put the thermal pad on a lead's net. The datasheet numbers it: the read must say how
            raise ValueError(f"the exposed pad's default number {epnum} (pin_count + 1) is already a lead's number "
                             f"(pads {', '.join(sorted({p[0] for p in pads}, key=lambda s: (len(s), s)))}): give "
                             "exposed_pad.number as the datasheet numbers the thermal pad")
        lr = lr_all                                                                   # gullwing: all pads are L/R
        gaps = [abs(p[1] - ox) - p[3] / 2 - ew / 2 for p, s in zip(pads, lr) if s]    # left/right rows vs EP
        gaps += [abs(p[2] - oy) - p[4] / 2 - eh / 2 for p, s in zip(pads, lr) if not s]   # qfn top/bottom rows vs EP
        rx = [abs(p[1] - ox) - p[3] / 2 for p, s in zip(pads, lr) if s]               # the room between the rows, less
        ry = [abs(p[2] - oy) - p[4] / 2 for p, s in zip(pads, lr) if not s]           # the mask web: shorts() asks
        rep["ep_room"] = (2 * (min(rx) - MIN_PAD_GAP) if rx else None, 2 * (min(ry) - MIN_PAD_GAP) if ry else None)
        if gaps and min(gaps) < MIN_PAD_GAP - 1e-6:
            rep["warning"] = f"EP to pad gap {min(gaps):.3f} < {MIN_PAD_GAP}"
        mw, mh, why = ep_mask(land, ew, eh)
        if why:
            rep.setdefault("notes", []).append(why)
        if (mw, mh) == (ew, eh):
            ep_lines.append(pad(epnum, ox, oy, ew, eh, shape="rect", layers=("F.Cu", "F.Mask")))
        else:                                       # solder-mask-defined (TI PowerPAD land): the copper spreads heat
            ep_lines.append(pad(epnum, ox, oy, ew, eh, shape="rect", layers=("F.Cu",)))  # under the mask, the opening
            ep_lines.append(pad("", ox, oy, mw, mh, shape="rect", layers=("F.Mask",)))  # is a pad of its own, as KiCad
            rep["ep_mask"] = (mw, mh)                                                      # draws it
        cov = ep.get("paste_coverage", 0.65)                          # KLC F6.3: 50-80 %, 65 % recommended
        grid = ep.get("paste_grid")                                   # split into windows of about 1.2 mm or less
        gx = grid or max(1, min(5, math.ceil(mw / 1.2 - 1e-9)))       # paste only where the mask is open
        gy = grid or max(1, min(5, math.ceil(mh / 1.2 - 1e-9)))
        sw, sh = mw * math.sqrt(cov) / gx, mh * math.sqrt(cov) / gy
        for i in range(gx):
            for j in range(gy):
                cx, cy = ox + (i - (gx - 1) / 2) * mw / gx, oy + (j - (gy - 1) / 2) * mh / gy
                ep_lines.append(pad("", round(cx, 4), round(cy, 4), round(sw, 3), round(sh, 3), layers=("F.Paste",)))
        rep["EP"] = (ew, eh, f"paste {gx}x{gy} @ {cov:.0%}")
        rep["ep_num"] = epnum
    copper = pads + ([(None, ox, oy, ew, eh)] if ep else [])      # the copper drawn: a thermal land, not the package's pad

    # ---- courtyard: union(pads, body) + excess, rounded up to the 0.01 mm grid (KLC F5.3)
    exc = fil[3]
    px = max([abs(p[1]) + p[3] / 2 for p in copper] + [bx])
    py = max([abs(p[2]) + p[4] / 2 for p in copper] + [by])
    cx, cy = rup(px + exc), rup(py + exc)
    rep["courtyard"] = (round(2 * cx, 2), round(2 * cy, 2))

    out = [f'(footprint {q(spec["name"])} (version 20221018) (generator "ecadlib_footprint_gen")',
           '  (layer "F.Cu")',
           f'  (descr {q(descr(spec, rep))})',
           f'  (tags {q(" ".join(filter(None, [t, fam, "polarized" if polarized else "", "IPC-7351B density-" + density, JOINED_TAG + ",".join(jn[1]) if jn else ""])))})',
           '  (attr smd)',
           text("reference", "REF**", 0, -cy - 0.7, "F.SilkS"),
           text("value", spec["name"], 0, cy + 0.7, "F.Fab"),
           text("user", "${REFERENCE}", 0, 0, "F.Fab", size=math.floor(100 * min(1.0, max(0.25, 0.5 * max(bx, by)))) / 100)]

    p1 = next((p for p in pads if p[0] == "1"), None)
    if p1 is None:                                                    # e.g. A/K numbering: mark the first pad,
        p1 = pads[0]                                                  # the checker reports the missing "1"
        rep["warning"] = (rep.get("warning", "") + "; " if rep.get("warning") else "") + \
            f"no pad numbered 1; KiCad numbers pins 1, 2, ... (diodes: 1 = cathode), marked pad {p1[0]} as pin 1"
    # a polarized 2-pad part's marks are drawn with pin 1 on the left (-x) and mirrored when pin 1 is on the right
    # (a 2-lead gullwing read with the cathode right; 2-pad parts here always sit on the x axis: sides L / R)
    flip = -1 if two_term and polarized and p1[1] > 0 else 1
    turn = lambda x, y: (flip * x + 0.0, y)

    # ---- fab: body outline; pin-1 / polarity chamfer on everything except plain 2-terminal parts (KLC F5.2)
    if two_term and not polarized:
        out.append(rect(-bx, -by, bx, by, "F.Fab", FAB_W))
    else:
        ch = min(1.0, 0.25 * min(2 * bx, 2 * by))
        if two_term:                                                  # KiCad chip LED/diode marker: 0.3 .. 1.0
            ch = max(ch, min(0.3, bx, by))
        out.append(poly([turn(*v) for v in [(-bx + ch, -by), (bx, -by), (bx, by), (-bx, by), (-bx, -by + ch)]],
                        "F.Fab", FAB_W))

    # ---- silk: body outline pushed out by SILK_FAB_OFFSET, cut back to SILK_PAD_CLEAR from every pad (KLC F5.1)
    c = SILK_PAD_CLEAR + SILK_W / 2
    sx, sy = bx + SILK_FAB_OFFSET, by + SILK_FAB_OFFSET
    if two_term and polarized:
        # KiCad LED/diode style: a bracket that closes on the pin-1 (cathode / +) side, drawn with pin 1 left
        dp = [(p[0], *turn(p[1], p[2]), *p[3:]) for p in pads]       # (the pads as drawn)
        d1 = next(q for q, p in zip(dp, pads) if p is p1)
        yl = round(max(sy, max(abs(p[2]) + p[4] / 2 for p in dp) + c), 4)
        xl = -round(max(sx, -(d1[1] - d1[3] / 2) + c), 4)
        xe = max(bx, max(p[1] for p in dp))
        segs = [((xl, -yl), (xl, yl)), ((xl, -yl), (xe, -yl)), ((xl, yl), (xe, yl))]
        segs = [(turn(*a), turn(*b)) for a, b in segs]
        out += [line(a[0], a[1], b[0], b[1], "F.SilkS", SILK_W) for a, b in segs]
        silk_y = max(abs(v[1]) for sg in segs for v in sg)
    else:
        box = [((-sx, -sy), (sx, -sy)), ((sx, -sy), (sx, sy)), ((sx, sy), (-sx, sy)), ((-sx, sy), (-sx, -sy))]
        segs = [s for b in box for s in _clip(b, copper, c)]
        if not segs:                                                  # tiny part (0402): KiCad's small-part clearance
            c = SILK_CLEAR_SMALL + SILK_W / 2
            segs = [s for b in box for s in _clip(b, copper, c)]
        out += [line(a[0], a[1], b[0], b[1], "F.SilkS", SILK_W) for a, b in segs]
        silk_y = max((abs(v[1]) for sg in segs for v in sg), default=0.0)
        if not two_term:                                              # pin-1 triangle just above pad 1
            if t == "qfn" and rows(spec)[1] != 0:
                ax, ay = -sx, -sy
                for _ in pads:                                        # tiny QFN: the top row reaches the corner,
                    hit = [p for p in pads if p[2] - p[4] / 2 - c < ay and p[2] + p[4] / 2 + c > ay - 0.33 and
                           p[1] - p[3] / 2 - c < ax + 0.24 and p[1] + p[3] / 2 + c > ax - 0.24]
                    if not hit:                                       # so the triangle moves out past it (KLC F5.1)
                        break
                    ax = round(min(p[1] - p[3] / 2 for p in hit) - c - 0.24, 4)
            else:
                ax, ay = p1[1], p1[2] - p1[4] / 2 - c
            near = lambda lo, hi: any(p is not p1 and p[2] - p[4] / 2 - c < hi and p[2] + p[4] / 2 + c > lo and
                                      p[1] - p[3] / 2 - c < ax + 0.24 and p[1] + p[3] / 2 + c > ax - 0.24 for p in pads)
            low = p1[2] + p1[4] / 2 + c
            if t != "qfn" and near(ay - 0.33, ay) and not near(low, low + 0.33):     # leads on the right, tab on the left: pad 2
                out.append(pin1_triangle(ax, low, up=True))                          # is above pad 1, so it points from below
            else:                                                                    # (audit 2026-12-21, DS11)
                out.append(pin1_triangle(ax, ay))

    if silk_y + SILK_W / 2 > cy:                                      # silk outline past the courtyard (density C):
        out[5] = text("reference", "REF**", 0, -round(silk_y + SILK_W / 2 + 0.7, 4), "F.SilkS")  # keep REF** off it
    clear_reference(out)                                              # and off the pin-1 triangle
    out.append(rect(-cx, -cy, cx, cy, "F.CrtYd", CRT_W))
    out += [pad(*p) for p in pads] + ep_lines
    if spec.get("model_3d"):
        out.append(f'  (model {q(spec["model_3d"])} (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))')
    out.append(")")
    text_out = "\n".join(out) + "\n"
    rep["pads"] = [{"num": p[0], "x": p[1], "y": p[2], "w": p[3], "h": p[4]} for p in pads]
    from . import footprint_check
    rep["checks"] = [{"level": l, "rule": r_, "message": m}
                     for l, r_, m in footprint_check.check(text_out, allow_duplicate_pads=[str(spec["tab"]["number"])] if spec.get("tab") else None)]
    return text_out, rep


# the tag a merged pad's footprint carries (footprint_rules: the name counts the leads the merged pad took in)
JOINED_TAG = "joined_pins="


# a merged pad's edge may fall short of a joined lead's land by the scorer's position tolerance (eval.score TOL["pos"])
MERGE_TOL = 0.05


def _merge(spec, jn, pads, rep):
    """The leads joined to the exposed pad (joined: a MOSFET's drain leads) taken out of the pads: they and the pad are
    one pad, the maker's land's thermal land (ep_across x ep_along, ep_center off the centre toward the joined side),
    numbered with the lowest joined pin. Only the maker's land sizes it: the package outline gives the metal, not the
    land, so a read with no land is not built (datasheet.joined_to_pad holds it). -> (exposed pad, joined lead pads,
    the other pads); rep["ep_at"] = the merged pad's centre."""
    land = spec.get("land") or {}
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    side, nums = jn
    if not (num(land.get("ep_across")) and num(land.get("ep_along"))):
        raise ValueError(f"joined_pins: leads {', '.join(nums)} and the exposed pad are one pad, which only the maker's "
                         "land sizes (land.ep_across / ep_along / ep_center), and the read gives no land for it: not "
                         "built from the package outline (check the land pattern drawing)")
    rep["ep_at"] = ep_offset(spec)
    rep["merged"] = {"pins": nums, "side": side, "number": nums[0]}
    gone = [p for p in pads if p[0] in nums]
    return dict(spec["exposed_pad"], number=nums[0]), gone, [p for p in pads if p[0] not in nums]


def _merged_covers(jn, gone, ew, eh, ox, oy):
    """The merged pad must cover the land of every lead joined to it (a lead's land left bare outside the pad means the
    land's thermal pad was misread: its size or its ep_center). Raises ValueError."""
    x0, x1, y0, y1 = ox - ew / 2, ox + ew / 2, oy - eh / 2, oy + eh / 2
    for p in gone:
        out = max(x0 - (p[1] - p[3] / 2), (p[1] + p[3] / 2) - x1, y0 - (p[2] - p[4] / 2), (p[2] + p[4] / 2) - y1)
        if out > MERGE_TOL + 1e-9:
            raise ValueError(f"joined_pins: the merged pad ({ew:g} x {eh:g} mm at ({ox:g}, {oy:g})) leaves joined lead "
                             f"{p[0]}'s land {out:.3g} mm bare: the land's thermal pad and its leads do not meet, which "
                             "is implausible (check land.ep_across / ep_along / ep_center against the land drawing)")


def shorts(rep):
    """build()'s copper errors (overlapping or touching pads: a short on the board) as one sentence, or None.
    `footprint gen` refuses to write such a footprint; the librarian's release check holds it."""
    short = [c["message"] for c in rep.get("checks") or [] if c["level"] == "error" and c["rule"] == "copper"]
    if not short:
        return None
    n = rep.get("ep_num")
    ep = n and re.compile(rf"(?:\bpads {re.escape(n)} and |\band {re.escape(n)} |\bfrom pad {re.escape(n)}\b)")
    if rep.get("ep_land") == "datasheet" and ep and all(ep.search(m) for m in short):
        w, h = rep["EP"][:2]
        rx, ry = rep.get("ep_room") or (None, None)
        fits = lambda a, b: (rx is None or a <= rx + 1e-9) and (ry is None or b <= ry + 1e-9)
        clash = "; ".join(short[:3]) + (" ..." if len(short) > 3 else "")
        if fits(h, w):                          # TLC5951DAP's 5.2 x 12.5 read 12.5 x 5.2: a misread, not a land to trim
            return (f"the pads would short: the maker's thermal land ({w:g} x {h:g} mm) reaches the lead pads ({clash}); "
                    f"turned ({h:g} across the rows, {w:g} along them) it would fit: check land.ep_across / ep_along "
                    "against the land page")
        return (f"the pads would short: the maker's thermal land ({w:g} x {h:g} mm) reaches the lead pads ({clash}); "
                "a land given as a minimum copper area must be trimmed clear of the leads by hand")  # OPA569DWP p19
    return ("the pads would short: " + "; ".join(short) + " (check pitch, pin_count and terminal_length against the "
            "drawing)")


def altium_footprint(spec, density=None):
    """Altium footprint dict (altium_lib's writer model) for any spec, from the same .kicad_mod geometry:
    altium_lib.footprint_from_spec handles SMD, through-hole (round, square, slots), NPTH holes, polygon pads (anchor
    pad + copper / mask / paste regions) and keep-outs. Returns (footprint, notes)."""
    from . import altium_lib as AL
    fp, rep = AL.footprint_from_spec(spec, density)
    return fp, rep.get("altium_notes", [])


_XY = re.compile(r"\((?:start|end|xy) (-?[\d.]+) (-?[\d.]+)\)")
_W = re.compile(r"\(stroke \(width ([\d.]+)\)")


def clear_reference(out, gap=0.05):
    """Move the F.SilkS Reference (REF**) up when it would sit on silkscreen: the pin-1 triangle stands above pad 1
    and can reach past the courtyard on small parts (SC-70, 2 x 2 mm DFN); KiCad's DRC calls that silk_overlap.
    out: the footprint's lines (in place). Only F.SilkS lines, polygons and rectangles in the text's x range count."""
    k = next((i for i, l in enumerate(out) if l.lstrip().startswith("(fp_text reference")), None)
    if k is None:
        return out
    m = re.search(r"\(at (-?[\d.]+) (-?[\d.]+)", out[k])
    sz = re.search(r"\(size ([\d.]+) ([\d.]+)\)", out[k])
    x, y, h = float(m.group(1)), float(m.group(2)), float(sz.group(2)) if sz else 1.0
    th = re.search(r"\(thickness ([\d.]+)\)", out[k])
    h += float(th.group(1)) if th else 0.15                  # KiCad's DRC box takes in the stroke (ST_UQFN-6L flagged
    half_w = 0.6 * h * len("REF**") / 2                      # KiCad stroke font: about 0.6 x the height per character
    top = None
    for l in out:
        if '"F.SilkS"' not in l or "fp_text" in l:
            continue
        w = float((_W.search(l) or [0, 0.12])[1]) / 2
        pts = [(float(a), float(b)) for a, b in _XY.findall(l)]
        if pts and min(a for a, _ in pts) - w < x + half_w and max(a for a, _ in pts) + w > x - half_w:
            t = min(b for _, b in pts) - w
            top = t if top is None else min(top, t)
    # at 0.025 mm); KiCad's own SOT-23 puts REF** on its pin-1 triangle, so that one moves 0.13 mm up too
    if top is not None and y + h / 2 > top + 1e-6:
        out[k] = re.sub(r"\(at (-?[\d.]+) (-?[\d.]+)", f"(at {n(x)} {n(round(top - gap - h / 2, 4))}", out[k], count=1)
    return out


def pin1_triangle(x, y, up=False):
    """Filled silk triangle pointing down at (x, y) - the KiCad-library pin-1 convention - or up at it, from below."""
    back = y + 0.33 if up else y - 0.33
    return poly([(x, y), (x - 0.24, back), (x + 0.24, back)], "F.SilkS", SILK_W, fill="solid")


def descr(spec, r):
    s = spec.get("description", spec["name"])
    s += f" | IPC-7351B {r['ipc_family']} density {r['density']}: Z={r['Z']:.2f} G={r['G']:.2f} X={r['X']:.2f}"
    if spec.get("source", {}).get("datasheet"):
        s += f" | src {spec['source']['datasheet']}"
    return s


_VALIDATOR = []


def _validator():
    import jsonschema                                   # a runtime dependency: never skip validation silently
    if not _VALIDATOR:
        schema = json.loads((Path(__file__).with_name("package_schema.json")).read_text(encoding="utf-8"))
        cls = jsonschema.validators.validator_for(schema)
        cls.check_schema(schema)
        _VALIDATOR.append(cls(schema))
    return _VALIDATOR[0]


def schema_keys():
    """(every top-level key a package spec may have, those of them that are a toleranced dimension), from the schema."""
    props = _validator().schema["properties"]
    return set(props), {k for k, v in props.items() if v.get("$ref") == "#/$defs/dim"}


def validate(spec):
    """Raise jsonschema.ValidationError (the best match, as jsonschema.validate does) when the spec breaks the schema.
    The validator is built once: jsonschema.validate re-checks the whole schema on every call (~80 ms)."""
    import jsonschema
    _validator()
    err = jsonschema.exceptions.best_match(_VALIDATOR[0].iter_errors(spec))
    if err is not None:
        raise err


# ---------------------------------------------------------------- comparison vs a reference footprint
def compare(mine_path, ref_text):
    """Pad rows for every pad number on either side: {pad, mine, ref, d_pos, d_size} for pads on both, {pad, only:
    "mine"|"ref", at} for pads on one side. Pads sharing a number (an EP and its vias) pair up in position order."""
    from . import sexpr

    def footprint(text, what):                 # a broken file, a symbol library, an empty file: a plain error, never
        try:                                   # "every pad differs" against a footprint with no pads
            t = sexpr.parse(text)
        except ValueError as e:
            raise ValueError(f"{what} is not a KiCad footprint ({e})") from e
        if not (isinstance(t, list) and t and t[0] in ("footprint", "module")):
            raise ValueError(f"{what} is not a KiCad footprint (a .kicad_mod starts with '(footprint')")
        return t
    a, b = footprint(Path(mine_path).read_text(encoding="utf-8"), Path(mine_path).name), footprint(ref_text, "the reference")
    pa, pb = {}, {}
    for t, d in ((a, pa), (b, pb)):
        for p in sexpr.pads(t):
            if p["number"]:
                d.setdefault(p["number"], []).append(p)
    rows = []
    for k in sorted(set(pa) | set(pb), key=lambda s: (not s.isdigit(), int(s) if s.isdigit() else 0, len(s), s)):
        xs, ys = (sorted(d.get(k, []), key=lambda p: (p["x"], p["y"])) for d in (pa, pb))
        for i in range(max(len(xs), len(ys))):
            tag = k if max(len(xs), len(ys)) == 1 else f"{k}#{i + 1}"
            if i >= len(xs) or i >= len(ys):
                p, side = (xs[i], "mine") if i < len(xs) else (ys[i], "ref")
                rows.append({"pad": tag, "only": side, "at": (p["x"], p["y"], p["w"], p["h"])})
                continue
            x, y = xs[i], ys[i]
            rows.append({"pad": tag, "mine": (x["x"], x["y"], x["w"], x["h"]), "ref": (y["x"], y["y"], y["w"], y["h"]),
                         "d_pos": (round(x["x"] - y["x"], 4), round(x["y"] - y["y"], 4)),
                         "d_size": (round(x["w"] - y["w"], 4), round(x["h"] - y["h"], 4))})
    return rows, sexpr.courtyard_bbox(a), sexpr.courtyard_bbox(b)


def differs(r):
    return "only" in r or any(r["d_pos"]) or any(r["d_size"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gen", help="generate .kicad_mod from package JSON files")
    g.add_argument("specs", nargs="+")
    g.add_argument("-o", "--out", default="out/footprints/ecadlib.pretty")
    g.add_argument("--density", choices="ABC")
    g.add_argument("--rules", help="library rules file: [footprint] density (default: ecadlib.toml found from here)")
    g.add_argument("--write-failed", action="store_true",
                   help="write a footprint whose check reports an error anyway, to look at it (the command still fails)")
    c = sub.add_parser("compare", help="compare a generated footprint's pads with a reference (path or URL)")
    c.add_argument("mine")
    c.add_argument("ref")
    a = ap.parse_args(argv)

    if a.cmd == "gen":
        from jsonschema import ValidationError
        from . import rules as RU
        from .cliutil import plain, shell_word
        outdir = Path(a.out); outdir.mkdir(parents=True, exist_ok=True)
        rules = RU.load(a.rules, start=outdir)
        bad, written = 0, set()
        for sp in a.specs:
            spec = None
            try:
                spec = json.loads(Path(sp).read_text(encoding="utf-8-sig"))     # UTF-8 (Notepad's BOM too), not the locale's
                validate(spec)
                txt, rep = build(spec, RU.density_for(spec, rules, a.density))
            except (ValueError, OSError, ValidationError) as e:   # a spec that doesn't add up: say why, write nothing
                if isinstance(e, ValidationError):                # (and go on with the next spec)
                    where = "/".join(map(str, e.absolute_path))
                    e = f"the package spec isn't valid{' at ' + where if where else ''}: {e.message}"
                junk = isinstance(e, json.JSONDecodeError)
                print(f"{spec.get('name', sp) if isinstance(spec, dict) else sp}: not written: "
                      + ("not a package file" if junk else plain(e)), file=sys.stderr)
                if junk or isinstance(e, FileNotFoundError):      # `footprint gen SOIC-8`: a package's name, not a file
                    own = Path(__file__).with_name("package_specs")
                    near = sorted(f for f in own.glob("**/*.json") if f.name.lower().startswith(Path(sp).stem.lower()))
                    print("  hint: it takes a package file (the package's dimensions, as JSON); " + (
                          f"ecadlib has this one: ecadlib footprint gen {shell_word(near[0])}" if near else
                          f"ecadlib's own are in {own}: copy the nearest one and change its dimensions"), file=sys.stderr)
                bad += 1
                continue
            if shorts(rep):
                print(f"{spec['name']}: not written: {shorts(rep)}", file=sys.stderr)
                bad += 1
                continue
            errs = [c["message"] for c in rep.get("checks", []) if c["level"] == "error"]
            if errs and not a.write_failed:                           # the footprint's own check failed: no file that
                print(f"{spec['name']}: not written: {'; '.join(errs)}\n"   # looks usable is left behind
                      "  hint: fix the spec; --write-failed writes the file anyway, to look at it", file=sys.stderr)
                bad += 1
                continue
            from . import sexpr
            sexpr.parse(txt)                                          # sanity: balanced S-expression
            from .fsutil import portable_stem                            # a package named NUL: NUL_.kicad_mod
            f = outdir / f"{portable_stem(spec['name'])}.kicad_mod"
            try:                                                      # 'NUL' and 'NUL_' share one file: never let
                had = sexpr.parse(f.read_text(encoding="utf-8"))[1] if f.is_file() else spec["name"]   # one replace
            except (OSError, ValueError, IndexError):                 # the other
                had = spec["name"]
            if str(had) != spec["name"] or f.name.casefold() in written:
                print(f"{spec['name']}: not written: {f.name} already holds another package ({had})", file=sys.stderr)
                bad += 1
                continue
            written.add(f.name.casefold())
            f.write_text(txt, encoding="utf-8", newline="\n")
            p1 = rep["pads"][0]
            zgx = f"Z={rep['Z']:.2f} G={rep['G']:.2f} X={rep['X']:.2f}" if "G" in rep else f"{len(rep['pads'])} pads"
            print(f"{spec['name']:<44} {rep['ipc_family']:<13} {zgx} "
                  f"pad1 {p1['w']:.3f}x{p1['h']:.3f} @({p1['x']:.3f},{p1['y']:.3f}) "
                  f"crtyd {rep['courtyard'][0]:.2f}x{rep['courtyard'][1]:.2f}"
                  + "".join(f"  WARN {w}" for w in (rep.get("warning"), land_lacks(spec)) if w)
                  + "".join(f"\n    {c['level']}: {c['message']}" for c in rep.get("table_checks", []) if c["level"] != "info")
                  + "".join(f"\n    error: {c['message']}" for c in rep.get("checks", []) if c["level"] == "error"))
            bad += bool(errs)
        if bad:
            sys.exit(f"{bad} footprint spec(s) failed: fix them before using the footprints")
    else:
        if a.ref.startswith("http"):
            from .httpcache import CachedHTTP
            r = CachedHTTP(min_interval=0.5).get(a.ref)
            if not r.ok:
                sys.exit(f"fetch failed: {r.error or r.status}")
            ref = r.text
        else:
            ref = Path(a.ref).read_text(encoding="utf-8")
        try:
            rows, ca, cb = compare(a.mine, ref)
        except ValueError as e:
            sys.exit(f"ecadlib footprint compare: {e}")
        print(f"{'pad':>4} {'mine (x,y,w,h)':>30} {'kicad (x,y,w,h)':>30}  d_pos       d_size")
        for r in rows:
            if "only" in r:
                print(f"{r['pad']:>4} only in {'mine' if r['only'] == 'mine' else 'the reference'} {r['at']}")
            else:
                print(f"{r['pad']:>4} {str(r['mine']):>30} {str(r['ref']):>30}  {r['d_pos']} {r['d_size']}")
        if ca and cb:
            print(f"courtyard mine {ca[2]-ca[0]:.2f}x{ca[3]-ca[1]:.2f}  kicad {cb[2]-cb[0]:.2f}x{cb[3]-cb[1]:.2f}")
        bad = [r["pad"] for r in rows if differs(r)]
        if bad:
            sys.exit(f"{len(bad)} pad(s) differ: {', '.join(bad[:12])}{' ...' if len(bad) > 12 else ''}")
        print(f"OK: all {len(rows)} pads match")


if __name__ == "__main__":
    main()
