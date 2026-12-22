"""Find duplicate parts across a plan and the libraries you already have; optionally merge plan references.

    python3 -m ecadlib.dedupe out/librarian/plan.json [--lib out/altium_models --lib out/altium/ecadlib.DbLib ...]
        [--a365 out/a365_state.json] [--config dedupe.json] [--keep NAME] [--merge [--kinds mpn,footprint,symbol]]
        [--bom BOM.csv] [-o out/librarian/dedupe]
    (or: ecadlib dedupe PLAN ...)

What it compares (each plan item, plus everything under --lib: .SchLib, .PcbLib, .kicad_mod, .DbLib with its SQLite
or Excel file, .sqlite/.db/.xlsx tables, and the Altium 365 component list from a check-a365 --state file, which is
read from <plan dir>/a365_state.json when present):
  mpn        same normalised MPN under different part names. Normalising upper-cases, strips packaging suffixes
             (/TR, -TR, T&R, -REEL7, #TRPBF, (LF)(SN), NXP ',115', ...) and then all punctuation. Suffixes without a
             separator (TI's ...RGTR vs ...RGTT) are NOT stripped by default; add patterns in the config.
  footprint  identical footprint geometry under different footprint names: pads (number, position, effective size,
             drilled or not) to 0.01 mm, the courtyard box to 0.05 mm, and whether the silkscreen / fab drawing marks
             an orientation (a polarity or pin-1 mark: the drawing is not the same turned 180 degrees about the
             pads); .PcbLib and .kicad_mod hash alike (KiCad's y axis is flipped). Same name with different geometry
             is reported as a conflict. Footprints with the same geometry are still kept apart when the parts using
             them are of different kinds (their plan folders: an inductor is never put on an LED's footprint, a
             resistor never on a capacitor's 3D body) or their 3D bodies differ in height by more than 0.05 mm.
  symbol     identical symbol pinout under different symbol names: designator prefix plus (pin number, pin name,
             electrical type) for every pin. Symbols with fewer than symbol_min_pins (default 3) pins are not compared: every
             resistor and capacitor would match.
Each group gets a recommended keeper: --keep wins, then an Altium 365 component, then an existing library entry,
then the one most plan items use, a plan item that is ready, a part from the official KiCad library, the shortest
name. --merge rewrites the plan (the first copy is saved as plan.json.pre-dedupe, later ones timestamped): a duplicate plan item gets
`duplicate_of` and status `duplicate` (altium365 push skips it, release_check keeps it), a duplicate footprint or
symbol reference is pointed at the keeper's ref and file (`merged_from` keeps the old one). Library files, DbLib rows
and workspace components are never changed or deleted; they are only reported. Approvals of a rewritten item go
stale, as for any other change.
Outputs: <out>.md, <out>.csv (one row per group member), <out>_map.csv (kind, from, to: the libref / footprint /
part-number mapping for BOMs), and with --bom a copy of the BOM with its LibRef and Footprint columns remapped.
Config (dedupe.json next to the plan, or --config): {"strip_suffixes": [regex, ...], "default_suffixes": true,
"symbol_min_pins": 3, "keep": [names], "ignore": [names]}. Exit codes: 0 no duplicates, 1 duplicates found, 2 error."""
import argparse, configparser, contextlib, csv, datetime, hashlib, json, math, os, re, shutil, sqlite3, sys
from pathlib import Path, PureWindowsPath

from . import altium_lib as AL, sexpr
from . import sheetsafe as SS
from .kicad_index import norm_mpn, parse_value
from .fsutil import write_text_atomic

DEFAULT_SUFFIXES = [
    r"#(TRM?)?PBF$", r"#TRM?$",                               # Analog Devices / Linear Technology (TRM: mini reel)
    r"(?<=[0-9A-Z])TRPBF$", r"(?<=\d[A-Z])PBF$|(?<=\d)PBF$",  # Infineon/IR lead-free (+ tape and reel)
    r"(\((LF|SN|PBF|PB-?FREE)\))+$",                         # JST (LF)(SN)
    r"[-/ _](TR|T/R|T&R|TR7|TR13|R7|R13|RL|RL7|TAPE|REEL|CT|CUT ?TAPE|BULK|TRAY|TUBE)$",
    r"-?REEL(7|13)?$", r"(T&R|T/R)$", r",\d{3}$",           # ADI -REEL7 / -RL7, NXP packing code ,115
]
CONFIG = {"strip_suffixes": [], "default_suffixes": True, "symbol_min_pins": 3, "keep": [], "ignore": []}
MPN_COLS = ("Manufacturer Part Number", "MPN", "Mfr Part Number")


def load_config(path=None, base=None):
    f = Path(path) if path else (Path(base) / "dedupe.json" if base else None)
    if path and not f.exists():               # a typo must not fall back to the default rules
        raise FileNotFoundError(f"--config {path}: not found")
    raw = json.loads(f.read_text(encoding="utf-8")) if f and f.exists() else {}
    bad = set(raw) - set(CONFIG)
    if bad:
        raise ValueError(f"{f}: unknown keys {sorted(bad)}; known: {sorted(CONFIG)}")
    cfg = {**CONFIG, **raw}
    cfg["patterns"] = [re.compile(p, re.I) for p in (DEFAULT_SUFFIXES if cfg["default_suffixes"] else []) + list(cfg["strip_suffixes"])]
    return cfg


def _name_mpn(name, value):
    """The MPN of a part that has none: its name (a DbLib Part Number) when it is named after its part number
    ('LM358DR', Value LM358DR); none for a passive named by its value ('CAP-0603-2.2u', Value 2.2u), as the key strips
    the punctuation and 2.2u would be 22u."""
    return "" if parse_value(str(value or "")) is not None else name


def mpn_key(s, cfg=None):
    """'LM1117MPX-3.3/NOPB/TR' -> 'LM1117MPX3.3NOPB'; '' for an empty MPN or a placeholder ('N/A', 'TBD'): parts whose
    MPN cell says N/A are not one part."""
    from .bom_triage import placeholder_mpn
    if placeholder_mpn(s):
        return ""
    pats = (cfg or load_config())["patterns"]
    s = str(s or "").strip().upper()
    for _ in range(4):                                       # suffixes can stack: -TR then (LF)
        before = s
        for p in pats:
            t = p.sub("", s).strip()
            if len(norm_mpn(t)) >= 3:                        # never strip a part number down to nothing
                s = t
        if s == before:
            break
    return norm_mpn(s)


# ---------------------------------------------------------------- geometry and pinout fingerprints
def _q(v, step=0.01):
    """Quantise to step, robust to the 1e-5 mm noise of mil/internal-unit conversion."""
    return math.floor(v / step + 0.501) * step


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:16]


def _pad_tuple(num, x, y, w, h, rot, hole):
    """A pad turned 180 degrees is the same pad, and one turned 90 is the same pad with width and height swapped, so
    the rotation is folded into [0, 90) and w/h swap for every angle in [90, 180) (not only 90 itself): a 1x2 pad at
    135 degrees is a 2x1 pad at 45, and is NOT the 1x2 pad at 45 (its long side runs the other diagonal). The angle is
    rounded to 0.1 degree first so 359.99999 is 0 and 89.99999 is 90."""
    r = round(float(rot), 1) % 180.0
    if r >= 90.0:
        w, h, r = h, w, r - 90.0
    r = round(r, 1) % 90.0
    return (str(num), round(_q(x), 2), round(_q(y), 2), round(_q(w), 2), round(_q(h), 2), round(r, 1) + 0.0, bool(hole))


_ALTIUM_SHAPE = {1: "round", 2: "rect", 9: "roundrect"}                 # altium_lib.SHAPE; octagonal etc.: other
_KICAD_SHAPE = {"circle": "round", "oval": "round", "rect": "rect", "roundrect": "roundrect"}


def _pad_kind(num, shape, drill=0.0, slot=0.0, axis=0.0):
    """What the pad tuple leaves out but a board can't do without: the pad shape and the hole (diameter, or a slot's
    width and length, and for a slot the direction its long side runs on the board, degrees mod 180). Two footprints
    with the same pads but a 0.8 vs 1.0 mm drill, or a slot across instead of along, are not the same footprint.
    slot: the slot's other size (KiCad's (drill oval W H) gives W as drill and H as slot, either may be the longer)."""
    if not drill:
        return (str(num), shape, 0, 0)
    d = sorted((round(_q(drill), 2), round(_q(slot or drill), 2)))
    if d[0] == d[1]:
        return (str(num), shape, *d)
    a = round(float(axis), 0) % 180.0
    return (str(num), shape, *d, a + 0.0)


def _box(xs, ys):
    return [round(_q(v, 0.05), 2) for v in (min(xs), min(ys), max(xs), max(ys))] if xs else None


MARK_TOL = 0.03                                     # mm: two drawing points this close are the same point


def _oriented(marks, pads):
    """True when the drawing marks a direction: the silkscreen / fab primitives (each a list of points in mm) are not
    the same set when turned 180 degrees about the pads' centre. A resistor's two silk lines and its fab box turn into
    themselves; an LED's cathode bar, a diode's band or an IC's pin-1 bevel do not. Format-free, so a .PcbLib and
    the .kicad_mod it came from agree (a rectangle is 4 tracks in one and an fp_rect in the other: both turn alike)."""
    if not marks or not pads:
        return False
    cx = sum(p[1] for p in pads) / len(pads)
    cy = sum(p[2] for p in pads) / len(pads)
    norm = lambda pts: sorted((round(x, 3), round(y, 3)) for x, y in pts)
    prims = [(kind, norm(pts)) for kind, pts in marks]
    left = [(kind, norm([(2 * cx - x, 2 * cy - y) for x, y in pts])) for kind, pts in marks]
    close = lambda a, b: len(a) == len(b) and all(abs(p[0] - q[0]) <= MARK_TOL and abs(p[1] - q[1]) <= MARK_TOL
                                                  for p, q in zip(a, b))
    for kind, pts in prims:
        hit = next((i for i, (k, q) in enumerate(left) if k == kind and close(pts, q)), None)
        if hit is None:
            return True
        left.pop(hit)
    return False


def _arc_pts(cx, cy, r, a0, a1):
    """Centre and end points of an arc (degrees, counter-clockwise); a full circle is its centre."""
    if abs((a1 - a0) % 360) < 1e-6:
        return [(cx, cy)]
    return [(cx, cy)] + [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in (a0, a1)]


def _mark_layer(layer, courtyard):
    """Silkscreen and mechanical (fab / assembly) layers of a .PcbLib, not the courtyard."""
    return layer != courtyard and (layer in (AL.TOP_OVERLAY, AL.BOTTOM_OVERLAY) or 57 <= layer <= 72 or layer > AL.MULTI)


def body_height(fp):
    """Highest 3D body of a .PcbLib footprint in mm (its OVERALLHEIGHT), else its HEIGHT parameter, else None."""
    hs = []
    for r in fp["records"]:
        if r["type"] == "body":
            m = re.search(r"OVERALLHEIGHT=([-\d.]+)mil", r.get("params") or "")
            if m and float(m.group(1)) > 0:
                hs.append(float(m.group(1)) * 0.0254)
    if not hs:
        m = re.fullmatch(r"([-\d.]+)mil", str((fp.get("params") or {}).get("HEIGHT") or ""))
        if m and float(m.group(1)) > 0:
            hs.append(float(m.group(1)) * 0.0254)
    return round(max(hs), 3) if hs else None


def fp_geometry_pcblib(fp, courtyard=AL.MECH15):
    """courtyard: the layer id the library rules draw courtyards on; Mechanical 15 (ecadlib's own) when nothing is there."""
    recs = [r for r in fp["records"] if r["type"] == "pad"]
    pads = [_pad_tuple(r["designator"], AL.to_mm(r["x"]), AL.to_mm(r["y"]), AL.to_mm(r["w"]), AL.to_mm(r["h"]), r["rot"], r["hole"] > 0)
            for r in recs]
    kinds = [_pad_kind(r["designator"], _ALTIUM_SHAPE.get(r.get("shape"), "other"), AL.to_mm(r["hole"]),
                       AL.to_mm(r.get("slot") or 0) if r.get("hole_shape") == 2 else 0.0,
                       float(r.get("rot") or 0) + float(r.get("hole_rot") or 0)) for r in recs]   # slot runs at pad + hole rot
    xs, ys = [], []
    shapes = ("track", "arc", "region", "fill")
    if not any(r["layer"] == courtyard for r in fp["records"] if r["type"] in shapes):
        courtyard = AL.MECH15
    for r in fp["records"]:
        if r["layer"] != courtyard:
            continue
        if r["type"] == "track":
            xs += [AL.to_mm(r["x1"]), AL.to_mm(r["x2"])]; ys += [AL.to_mm(r["y1"]), AL.to_mm(r["y2"])]
        elif r["type"] == "arc":
            xs += [AL.to_mm(r["cx"] - r["r"]), AL.to_mm(r["cx"] + r["r"])]; ys += [AL.to_mm(r["cy"] - r["r"]), AL.to_mm(r["cy"] + r["r"])]
        elif r["type"] in ("region", "fill"):
            pts = r.get("pts") or [(r["x1"], r["y1"]), (r["x2"], r["y2"])]
            xs += [AL.to_mm(p[0]) for p in pts]; ys += [AL.to_mm(p[1]) for p in pts]
    marks = []
    for r in fp["records"]:
        if r["type"] not in shapes or not _mark_layer(r["layer"], courtyard):
            continue
        mm = AL.to_mm
        if r["type"] == "track":
            marks.append(("line", [(mm(r["x1"]), mm(r["y1"])), (mm(r["x2"]), mm(r["y2"]))]))
        elif r["type"] == "arc":
            marks.append(("arc", _arc_pts(mm(r["cx"]), mm(r["cy"]), mm(r["r"]), r["a0"], r["a1"])))
        elif r["type"] == "fill":
            x1, y1, x2, y2 = mm(r["x1"]), mm(r["y1"]), mm(r["x2"]), mm(r["y2"])
            marks.append(("area", [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]))
        elif r.get("pts"):
            marks.append(("area", [(mm(p[0]), mm(p[1])) for p in r["pts"]]))
    return {"pads": sorted(pads), "courtyard": _box(xs, ys), "kinds": sorted(kinds), "oriented": _oriented(marks, pads)}


def fp_geometry_kicad(text):
    t = sexpr.parse(text)
    pads, kinds = [], []
    for p in sexpr.find(t, "pad"):
        layers = (sexpr.first(p, "layers") or ["layers"])[1:]
        if p[2] != "np_thru_hole" and not any(str(x).endswith(".Cu") for x in layers):
            continue                                       # paste-only apertures: no copper, not in the PcbLib
        at, size = sexpr.first(p, "at"), sexpr.first(p, "size")
        rot = float(at[3]) if len(at) > 3 else 0.0
        w, h = float(size[1]), float(size[2] if len(size) > 2 else size[1])
        pads.append(_pad_tuple(p[1], float(at[1]), -float(at[2]), w, h, rot, p[2] in ("thru_hole", "np_thru_hole")))
        dr = [x for x in (sexpr.first(p, "drill") or ["drill"])[1:] if not isinstance(x, list)]
        nums = [float(x) for x in dr if x != "oval"]
        oval = "oval" in dr and len(nums) > 1
        kinds.append(_pad_kind(p[1], _KICAD_SHAPE.get(p[3], "other"), nums[0] if nums else 0.0,
                               nums[1] if oval else 0.0, rot + (90.0 if oval and nums[1] > nums[0] else 0.0)))
    cy = sexpr.courtyard_bbox(t)
    return {"pads": sorted(pads), "courtyard": _box([cy[0], cy[2]], [-cy[3], -cy[1]]) if cy else None, "kinds": sorted(kinds),
            "oriented": _oriented(_kicad_marks(t), pads)}


def _kicad_marks(t):
    """The silkscreen and fab primitives of a .kicad_mod as (kind, [points in mm, y up]), as _oriented takes them;
    the kinds match fp_geometry_pcblib's for the same drawing (a rectangle as 4 lines, a filled polygon as an area)."""
    out = []
    pt = lambda g, k: (float(sexpr.first(g, k)[1]), -float(sexpr.first(g, k)[2])) if sexpr.first(g, k) else None
    for kind in ("fp_line", "fp_rect", "fp_poly", "fp_circle", "fp_arc"):
        for g in sexpr.find(t, kind):
            if (sexpr.first(g, "layer") or [None, None])[1] not in ("F.SilkS", "B.SilkS", "F.Fab", "B.Fab"):
                continue
            if kind == "fp_line" and pt(g, "start") and pt(g, "end"):
                out.append(("line", [pt(g, "start"), pt(g, "end")]))
            elif kind == "fp_rect" and pt(g, "start") and pt(g, "end"):
                (x1, y1), (x2, y2) = pt(g, "start"), pt(g, "end")
                fill = (sexpr.first(g, "fill") or [None, None])[1] in ("solid", "yes")
                if fill:
                    out.append(("area", [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]))
                else:
                    out += [("line", [a, b]) for a, b in (((x1, y1), (x2, y1)), ((x2, y1), (x2, y2)), ((x2, y2), (x1, y2)),
                                                           ((x1, y2), (x1, y1)))]
            elif kind == "fp_poly":
                xy = [(float(p[1]), -float(p[2])) for p in sexpr.find(sexpr.first(g, "pts") or [], "xy")]
                if xy:
                    out.append(("area", xy))
            elif kind == "fp_circle" and pt(g, "center"):
                out.append(("arc", [pt(g, "center")]))
            elif kind == "fp_arc" and pt(g, "start") and pt(g, "end"):
                if pt(g, "mid"):                       # KiCad 6+: start, mid, end on the arc -> its centre
                    (ax, ay), (bx, by), (ex, ey) = pt(g, "start"), pt(g, "mid"), pt(g, "end")
                    d = 2 * (ax * (by - ey) + bx * (ey - ay) + ex * (ay - by))
                    if abs(d) < 1e-12:
                        out.append(("line", [pt(g, "start"), pt(g, "end")]))
                        continue
                    ux = ((ax * ax + ay * ay) * (by - ey) + (bx * bx + by * by) * (ey - ay) + (ex * ex + ey * ey) * (ay - by)) / d
                    uy = ((ax * ax + ay * ay) * (ex - bx) + (bx * bx + by * by) * (ax - ex) + (ex * ex + ey * ey) * (bx - ax)) / d
                    out.append(("arc", [(ux, uy), (ax, ay), (ex, ey)]))
                else:                                  # KiCad 5: start = centre, end = first point, angle
                    (cx, cy), (ex, ey) = pt(g, "start"), pt(g, "end")
                    a = -float((sexpr.first(g, "angle") or [None, 0])[1])      # y flipped: the sweep turns the other way
                    r, a0 = math.hypot(ex - cx, ey - cy), math.degrees(math.atan2(ey - cy, ex - cx))
                    out.append(("arc", _arc_pts(cx, cy, r, a0, a0 + a)))
    return out


_CU_PASTE_MASK = (AL.TOP, AL.BOTTOM, AL.TOP_PASTE, AL.BOTTOM_PASTE, AL.TOP_SOLDER, AL.BOTTOM_SOLDER)


def fp_extra_pcblib(fp):
    """What fp_hash leaves out of a .PcbLib footprint but a board gets (the .PcbLib side of fp_share.extra): copper,
    paste and mask regions / fills / tracks / arcs (custom-pad shapes, paste windows, copper graphics), pads on the
    bottom, SMD pads with paste or mask closed or with a set expansion. Sorted; empty for a plain footprint."""
    q = lambda v: round(_q(AL.to_mm(v)), 2)
    out = []
    for r in fp["records"]:
        t, lay = r["type"], r.get("layer")
        if t == "pad":
            n = str(r["designator"])
            if lay == AL.BOTTOM:
                out.append(["side", n, "B"])
            if lay in (AL.TOP, AL.BOTTOM):
                half = max(r["w"], r["h"]) // 2
                for what, mode, v in (("paste", r.get("paste_mode"), r.get("paste")), ("mask", r.get("mask_mode"), r.get("mask"))):
                    if mode == 2 and v is not None and v <= -half:
                        out.append(["closed", n, what])
                    elif mode == 2 and v:
                        out.append(["margin", n, what, q(v)])
            continue
        if lay not in _CU_PASTE_MASK:
            continue
        if t == "region" and r.get("pts"):
            out.append(["region", lay, [[q(x), q(y)] for x, y in r["pts"]]])
        elif t == "fill":
            out.append(["fill", lay, [q(r[k]) for k in ("x1", "y1", "x2", "y2")]])
        elif t == "track":
            out.append(["track", lay, [q(r[k]) for k in ("x1", "y1", "x2", "y2", "w")]])
        elif t == "arc":
            out.append(["arc", lay, [q(r[k]) for k in ("cx", "cy", "r", "w")] + [round(r["a0"], 1), round(r["a1"], 1)]])
    return sorted(out, key=repr)


def fp_key_pcblib(fp, courtyard=AL.MECH15):
    """dedupe's merge key of a .PcbLib footprint: fp_hash, folded with fp_extra_pcblib when there is any (a plain
    footprint keeps the hash it had, and the same key as its .kicad_mod)."""
    h = fp_hash(fp_geometry_pcblib(fp, courtyard))
    extra = fp_extra_pcblib(fp) if h else []
    return _digest([h, "pcblib"] + extra) if extra else h


def fp_key_kicad(text):
    """dedupe's merge key of a .kicad_mod: fp_share.digest (fp_hash plus custom copper, paste / mask and side), or None
    for a footprint without pads."""
    from . import fp_share as FS
    return FS.digest(text) if fp_hash(fp_geometry_kicad(text)) else None


def fp_hash(geom):
    if not geom or not geom["pads"]:
        return None
    # "oriented" only when set: footprints without a direction mark keep the hash they had before it was compared
    return _digest([list(p) for p in geom["pads"]] + [geom["courtyard"]] + [list(k) for k in geom.get("kinds", [])]
                   + (["oriented"] if geom.get("oriented") else []))


def _pin_name(s):
    """Case folded; an overbar is kept as active low (fingerprint.canon_pin_name): 74HC125 ~{1OE} is not 74HC126 1OE."""
    from .fingerprint import canon_pin_name
    return canon_pin_name(s)


def sym_pinout(sym):
    """(designator prefix, sorted (number, name, electrical type)) of an altium_lib read_schlib entry: a 74HC05's
    open-drain outputs are not a 74HC04's."""
    pins = sorted({(r["num"], _pin_name(r.get("name")), r.get("etype", 4)) for r in sym["records"] if r.get("RECORD") == "2"})
    des = next((r.get("TEXT", "") for r in sym["records"] if r.get("RECORD") == "34"), "")
    return re.match(r"[A-Za-z]*", des).group(0).upper() + _polarity(sym), pins


def _polarity(sym):
    """':N' / ':P' / ':NP' for a transistor symbol whose name or description says so: NMOS and PMOS (NPN and PNP)
    draw the same pins 1=G 2=S 3=D and differ only in the arrow, so the pins alone would make them one symbol."""
    text = " ".join(str(r.get(k) or "") for r in sym["records"] if r.get("RECORD") in ("1", "41")
                    for k in ("LIBREFERENCE", "COMPONENTDESCRIPTION", "TEXT"))
    nb, ne = r"(?<![A-Z0-9])", r"(?![A-Z0-9])"
    tag = "".join(c for c, w in (("N", r"N-?CH(ANNEL)?|NMOS|NFET|NPN"), ("P", r"P-?CH(ANNEL)?|PMOS|PFET|PNP"))
                  if re.search(f"{nb}({w}){ne}", text, re.I))
    return f":{tag}" if tag else ""


def sym_hash(pinout, min_pins=3):
    prefix, pins = pinout
    return _digest([prefix, [list(p) for p in pins]]) if len(pins) >= min_pins else None


# ---------------------------------------------------------------- collecting entries
class Collector:
    """Every part / footprint / symbol we know about, from the plan and the libraries."""

    def __init__(self, cfg, log=print):
        self.cfg, self.log = cfg, log
        self.parts = []          # {name, mpn, key, origin, where, plan_index, status, symbol, footprint}
        self.footprints = []     # {ref, file, origin, hash, used_by}
        self.symbols = []        # {ref, file, origin, hash, pins, used_by}
        self.errors = []
        self._seen_files = set()
        self._cache = {}

    def _read(self, f, reader):
        key = (str(Path(f).resolve()), reader.__name__)
        if key not in self._cache:
            try:
                self._cache[key] = reader(f)
            except Exception as e:                 # unreadable library file: report, keep going
                self._cache[key] = None
                self.errors.append(f"{f}: {type(e).__name__}: {e}")
        return self._cache[key]

    def _fp_from_file(self, f, ref=None):
        """[(ref, hash, 3D height or None)] for a .PcbLib (one per footprint) or .kicad_mod (no height: its model is a
        separate file)."""
        f = Path(f)
        if f.suffix.lower() == ".kicad_mod":
            got = self._read(f, lambda p: [fp_key_kicad(Path(p).read_text(encoding="utf-8"))])   # None: unreadable
            return [(ref or f.stem, got[0], None)] if got else []
        fps = self._read(f, AL.read_pcblib) or []
        return [(fp["name"], fp_key_pcblib(fp, self.cfg.get("courtyard", AL.MECH15)), body_height(fp))
                for fp in fps if not ref or fp["name"] == ref or len(fps) == 1]

    def _sym_from_file(self, f, ref=None):
        r = self._read(Path(f), AL.read_schlib)
        syms = r[1] if r else []
        out = []
        for s in syms:
            if ref and s["name"] != ref and len(syms) > 1:
                continue
            po = sym_pinout(s)
            out.append((s["name"], sym_hash(po, self.cfg["symbol_min_pins"]), len(po[1])))
        return out

    def add_plan(self, items, base):
        base = Path(base)
        for i, it in enumerate(items):
            par = {p["name"]: p["value"] for p in it.get("parameters") or []}
            mpn = next((par[c] for c in MPN_COLS if par.get(c)), None) or _name_mpn(it["name"], par.get("Value"))
            self.parts.append({"name": it["name"], "mpn": mpn, "key": mpn_key(mpn, self.cfg), "origin": "plan", "where": "plan",
                               "plan_index": i, "status": it.get("status", ""), "symbol": (it.get("symbol") or {}).get("ref") or "",
                               "footprint": (it.get("footprint") or {}).get("ref") or "", "source": it.get("source") or {}})
            for kind in ("footprint", "symbol"):
                m = it.get(kind) or {}
                f = m.get("file") and (Path(m["file"]) if Path(m["file"]).is_absolute() else base / m["file"])
                if kind == "footprint" and not (f and f.exists()) and m.get("kicad_mod"):
                    f = base / m["kicad_mod"]
                if not (f and f.exists()):
                    continue
                self._seen_files.add(str(f.resolve()))
                got = self._fp_from_file(f, m.get("ref")) if kind == "footprint" else self._sym_from_file(f, m.get("ref"))
                for g in got[:1]:
                    if kind == "footprint":
                        self._add_model(kind, m.get("ref") or g[0], f, "plan", g[1], it["name"], it, height=g[2])
                    else:
                        self._add_model(kind, m.get("ref") or g[0], f, "plan", g[1], it["name"], it, *(g[2:]))

    def _add_model(self, kind, ref, f, origin, h, used_by=None, item=None, pins=None, height=None):
        lst = self.footprints if kind == "footprint" else self.symbols
        src = ((item or {}).get("source") or {}).get(kind) or ""
        e = next((x for x in lst if x["ref"] == ref and x["hash"] == h and x["origin"] == origin and str(x["file"]) == str(f)), None)
        if not e:
            e = {"ref": ref, "file": str(f), "origin": origin, "hash": h, "used_by": [], "source": src,
                 "kicad_mod": ((item or {}).get("footprint") or {}).get("kicad_mod") if kind == "footprint" else None}
            if pins is not None:
                e["pins"] = pins
            if kind == "footprint":
                e["height"], e["part_kinds"] = height, []
            lst.append(e)
        if used_by:
            e["used_by"].append(used_by)
        if kind == "footprint" and (item or {}).get("folder") and item["folder"] not in e["part_kinds"]:
            e["part_kinds"].append(item["folder"])      # what the parts on it are: Components/Diodes, .../Inductors

    def add_lib(self, path):
        p = Path(path)
        files = sorted(x for x in p.rglob("*") if x.is_file()) if p.is_dir() else [p]
        for f in files:
            suf = f.suffix.lower()
            if str(f.resolve()) in self._seen_files:
                continue
            if suf in (".pcblib", ".kicad_mod"):
                for ref, h, height in self._fp_from_file(f):
                    self._add_model("footprint", ref, f, "library", h, height=height)
            elif suf == ".schlib":
                for ref, h, n in self._sym_from_file(f):
                    self._add_model("symbol", ref, f, "library", h, pins=n)
            elif suf == ".dblib":
                self.add_dblib(f)
            elif suf in (".sqlite", ".db", ".xlsx") and str(f.resolve()) not in self._seen_files:
                self.add_table_file(f)
            else:
                continue
            self._seen_files.add(str(f.resolve()))

    def add_dblib(self, f):
        """A .DbLib points at its database with a Windows path; look for that file name next to the .DbLib."""
        text = Path(f).read_text(errors="replace", encoding="utf-8")
        m = re.search(r"(?:Data Source|Database|DBQ)=([^;\r\n]+)", text, re.I)
        if not m:
            self.errors.append(f"{f}: no database in ConnectionString"); return
        name = PureWindowsPath(m.group(1).strip().strip('"')).name
        db = next((c for c in (Path(m.group(1).strip()), Path(f).parent / name) if c.exists()), None)
        if not db:
            self.errors.append(f"{f}: database {name} not found next to it"); return
        if str(db.resolve()) not in self._seen_files:
            self.add_table_file(db, via=f)
            self._seen_files.add(str(db.resolve()))

    def add_table_file(self, f, via=None):
        tables = {}
        try:
            if Path(f).suffix.lower() == ".xlsx":
                import pandas as pd
                tables = {k: v.fillna("").astype(str).to_dict("records") for k, v in pd.read_excel(f, sheet_name=None, dtype=str).items()}
            else:
                with contextlib.closing(sqlite3.connect(Path(f).resolve().as_uri() + "?mode=ro", uri=True)) as con:   # closed: Windows locks open files
                    con.row_factory = sqlite3.Row
                    for (t,) in con.execute("select name from sqlite_master where type='table'"):
                        tables[t] = [dict(r) for r in con.execute(f'select * from "{t}"')]
        except Exception as e:
            self.errors.append(f"{f}: {type(e).__name__}: {e}"); return
        for t, rows in tables.items():
            for r in rows:
                pn = str(r.get("Part Number") or "").strip()
                if not pn:
                    continue
                mpn = next((str(r[c]) for c in MPN_COLS if str(r.get(c) or "").strip()), None) or (
                    _name_mpn(pn, r.get("Value")) if any(c in r for c in MPN_COLS) else pn)   # no MPN column: Part Number is it
                self.parts.append({"name": pn, "mpn": mpn, "key": mpn_key(mpn, self.cfg), "origin": "dblib",
                                   "where": f"{via or f} [{t}]", "status": "", "symbol": str(r.get("Library Ref") or ""),
                                   "footprint": str(r.get("Footprint Ref") or ""), "source": {}})

    def add_a365(self, f):
        """check-a365 / a365 pull --state ({name: snapshot}, a365 pull's with `parameters`) or a list of workspace
        component nodes (with parameters)."""
        data = json.loads(Path(f).read_text(encoding="utf-8"))
        nodes = data if isinstance(data, list) else [{"name": k, **(v if isinstance(v, dict) else {})} for k, v in data.items()]
        plan = {p["name"]: p["mpn"] for p in self.parts if p["origin"] == "plan"}
        for n in nodes:
            par = n["parameters"] if isinstance(n.get("parameters"), dict) else \
                {p["name"]: p["value"] for p in ((n.get("details") or {}).get("parameters") or [])}
            # no MPN parameter: a check-a365 state (names only) is keyed by the plan's part names, so a name the plan has
            # is that part and takes its MPN (none for a passive named by value: 'CAP-0603-2.2u' is no MPN); only a
            # name the plan does not have is taken as the MPN
            mpn = next((par[c] for c in MPN_COLS if par.get(c)), plan.get(n["name"], n["name"]))
            self.parts.append({"name": n["name"], "mpn": mpn, "key": mpn_key(mpn, self.cfg), "origin": "a365", "where": str(f),
                               "status": "released", "symbol": "", "footprint": "", "source": {}})


# ---------------------------------------------------------------- grouping
def _score_part(p, keep):
    return (p["name"] in keep, p["origin"] == "a365", p["origin"] == "dblib", p["status"] == "ready",
            str((p.get("source") or {}).get("symbol") or "").startswith("kicad:"), -len(p["mpn"]), -len(p["name"]), p["name"])


def _score_model(m, keep):
    return (m["ref"] in keep, m["origin"] == "library", len(m["used_by"]), str(m.get("source") or "").startswith("kicad:"),
            -len(m["ref"]), m["ref"])


HEIGHT_TOL = 0.05                                   # mm: 3D bodies closer than this are the same height


def _fits(a, b):
    """Two footprints with the same pads may be one: their parts are of one kind (a plan folder in common, or one of
    them used by no plan part) and their 3D bodies are as high (or one has no height)."""
    ka, kb = set(a.get("part_kinds") or ()), set(b.get("part_kinds") or ())
    if ka and kb and not ka & kb:
        return False
    ha, hb = a.get("height"), b.get("height")
    return ha is None or hb is None or abs(ha - hb) <= HEIGHT_TOL


def _compatible(members):
    """Split one geometry group (best member first) into groups whose members all fit each other (_fits)."""
    parts = []
    for m in members:
        home = next((p for p in parts if all(_fits(m, o) for o in p)), None)
        if home is None:
            parts.append([m])
        else:
            home.append(m)
    return parts


def find_groups(col, keep=(), ignore=()):
    """-> list of {kind, key, keeper, members, conflict}. members: dicts with `name` (part / ref)."""
    keep, ignore, groups = set(keep), set(ignore), []
    by = {}
    for p in col.parts:
        if p["key"] and p["name"] not in ignore:
            by.setdefault(p["key"], []).append(p)
    for k, ps in sorted(by.items()):
        names = {p["name"] for p in ps}
        if len(names) < 2:
            continue                                          # same part in the plan, the DbLib and the workspace
        rep = {}
        for p in sorted(ps, key=lambda p: _score_part(p, keep), reverse=True):
            rep.setdefault(p["name"], p)                      # one member per name, its best origin
        members = sorted(rep.values(), key=lambda p: _score_part(p, keep), reverse=True)
        groups.append({"kind": "mpn", "key": k, "keeper": members[0]["name"], "members": members})
    for kind, lst in (("footprint", col.footprints), ("symbol", col.symbols)):
        by, refs = {}, {}
        for m in lst:
            if m["ref"] in ignore:
                continue
            refs.setdefault(m["ref"], set()).add(m["hash"])
            if m["hash"]:
                by.setdefault(m["hash"], []).append(m)
        for h, ms in sorted(by.items()):
            rep = {}
            for m in ms:                                      # merge same-ref entries (plan + library copy)
                r = rep.setdefault(m["ref"], {**m, "used_by": [], "files": []})
                r["used_by"] += m["used_by"]
                if kind == "footprint":
                    r["part_kinds"] = list(dict.fromkeys((r.get("part_kinds") or []) + (m.get("part_kinds") or [])))
                    r["height"] = r.get("height") if r.get("height") is not None else m.get("height")
                if m["origin"] == "library":                  # an existing library copy: its file is the one to keep
                    r["origin"] = "library"
                    r["files"].insert(0, m["file"])
                else:
                    r["files"].append(m["file"])
            if len(rep) < 2:
                continue
            members = sorted(rep.values(), key=lambda m: _score_model(m, keep), reverse=True)
            for m in members:
                m["name"] = m["ref"]
            for n, part in enumerate(_compatible(members) if kind == "footprint" else [members]):
                if len(part) > 1:
                    groups.append({"kind": kind, "key": h if not n else f"{h}:{n}", "keeper": part[0]["ref"], "members": part})
        for ref, hs in sorted(refs.items()):
            if len(hs - {None}) > 1:
                ver = {}                                      # one member per distinct geometry / pinout
                for m in (m for m in lst if m["ref"] == ref):
                    v = ver.setdefault(m["hash"], {**m, "name": f"{ref} #{(m['hash'] or 'unhashed')[:6]}", "used_by": [], "files": []})
                    v["used_by"] += m["used_by"]; v["files"].append(m["file"])
                groups.append({"kind": f"{kind}_conflict", "key": ref, "keeper": "", "members": list(ver.values())})
    return groups


# ---------------------------------------------------------------- merge
def _rel(f, base):
    try:
        return os.path.relpath(Path(f).resolve(), Path(base).resolve()).replace(os.sep, "/")
    except ValueError:                                        # other drive on Windows
        return Path(f).resolve().as_posix()


def _same_kicad(a, b):
    """Two .kicad_mod files hold the same footprint by fp_share.digest; True when either is missing (nothing more to
    compare than the group's key)."""
    from . import fp_share as FS
    if not (a.is_file() and b.is_file()):
        return True
    return FS.digest(a.read_text(encoding="utf-8")) == FS.digest(b.read_text(encoding="utf-8"))


def merge(items, groups, base, kinds=("mpn", "footprint", "symbol"), who="ecadlib dedupe", keep_held=False):
    """Rewrite plan references to each group's keeper. Returns the mapping rows {kind, from, to, file, parts}.
    keep_held: a held part keeps its own files (Workspace.find_duplicates, which an assistant can call)."""
    by = {i["name"]: i for i in items}
    mapping, today = [], datetime.date.today().isoformat()
    for g in groups:
        if g["kind"] not in kinds:
            continue
        keeper = next(m for m in g["members"] if m["name"] == g["keeper"])
        if g["kind"] == "mpn":
            for m in g["members"][1:]:
                it = by.get(m["name"])                       # the plan item of that name, whatever origin ranked first
                mapping.append({"kind": "part", "from": m["name"], "to": keeper["name"], "file": "",
                                "parts": m["name"] if it else "", "note": "" if it else f"{m['origin']} entry: not changed"})
                if it and it["name"] != keeper["name"]:
                    it["duplicate_of"], it["status"] = keeper["name"], "duplicate"
                    it["dedupe"] = {"by": who, "date": today, "mpn_key": g["key"], "keeper_origin": keeper["origin"]}
            continue
        kind = g["kind"]
        ext = ".pcblib" if kind == "footprint" else ".schlib"        # a plan item needs the Altium file, not a .kicad_mod
        kfile = next((f for f in keeper.get("files") or [keeper["file"]] if f.lower().endswith(ext)), None)
        kmod = next((i["footprint"].get("kicad_mod") for i in items if kind == "footprint" and kfile
                     and (i.get("footprint") or {}).get("ref") == keeper["ref"] and i["footprint"].get("kicad_mod")
                     and Path(_rel(kfile, base)) == Path(i["footprint"].get("file") or "")), None)
        for m in g["members"][1:]:
            if not kfile:
                mapping.append({"kind": kind, "from": m["ref"], "to": keeper["ref"], "file": "", "parts": "",
                                "note": f"keeper has no {'.PcbLib' if kind == 'footprint' else '.SchLib'}: not changed"})
                continue
            changed, held = [], []
            for name in m["used_by"]:
                it = by.get(name)
                if not it or (it.get(kind) or {}).get("ref") != m["ref"]:
                    continue
                if keep_held and it.get("status") == "held":   # its own file may be what holds it (missing, a failed
                    # check): on the keeper's file it went ready with nobody asked (MCP review 2026-12-22)
                    held.append(name)
                    continue
                if kind == "footprint" and kmod and not _same_kicad(Path(base) / kmod, Path(base) / str(it[kind].get("kicad_mod") or "")):
                    mapping.append({"kind": kind, "from": m["ref"], "to": keeper["ref"], "file": "", "parts": "",
                                    "note": f"{name}: its .kicad_mod differs from the keeper's (custom copper, paste / "
                                            "mask or side, fp_share.digest): not changed"})
                    continue
                old = dict(it[kind])
                new = {"ref": keeper["ref"], "file": _rel(kfile, base)}
                if kmod:
                    new["kicad_mod"] = kmod
                it[kind] = new
                it.setdefault("merged_from", {})[kind] = {**old, "by": who, "date": today}
                changed.append(name)
            mapping.append({"kind": kind, "from": m["ref"], "to": keeper["ref"], "file": _rel(kfile, base),
                            "parts": ", ".join(changed), "note": f"held, so not changed: {', '.join(held)}" if held else
                            "" if changed else "library only: not changed"})
    return mapping


def remap_bom(bom, mapping, out, columns=None):
    """Copy of the BOM with LibRef / Footprint cells mapped to the keepers (other columns untouched). columns: the
    rules' [bom] columns, as read_bom uses them (None: from the ecadlib.toml found from the BOM's folder). The copy
    keeps a CSV's delimiter, and a workbook's hidden columns under a '<hidden> ' header (read_bom leaves them out)."""
    from . import bom_triage as T
    import pandas as pd
    p = Path(bom)
    if columns is None:
        from . import rules as RU
        try:
            columns = RU.bom_columns(RU.load(None, start=p.parent))
        except Exception as e:                    # a broken ecadlib.toml: the fuzzy header guess alone
            print(f"  warning: rules for {p.name} not loaded ({e}); BOM columns guessed", file=sys.stderr)
    widths = []                                    # a CSV's cells per row, before the reader pads them
    raw = (T._read_excel(p, columns, widths, keep_hidden=True) if p.suffix.lower() in (".xlsx", ".xlsm", ".xls")   # the BOM sheet,
           else T._read_csv(p, widths)).fillna("")  # as read_bom picks it (not a cover sheet), hidden columns kept in the copy
    view = raw.copy()
    for j in raw.attrs.get("hidden_cols") or ():   # ... but not read as LibRef / Footprint, as read_bom does not read them
        view.iloc[:, j] = ""
    hdr = T.header_row(view, columns)
    headers = [str(h).strip() for h in view.iloc[hdr]]
    cols = T.apply_columns(T.map_headers(headers), headers, columns)
    m = {k: {r["from"]: r["to"] for r in mapping if r["kind"] == k and r.get("file") != ""}   # "": a keeper the merge
         for k in ("symbol", "footprint")}                                                # did not adopt, cell kept
    n = 0
    for field, kind in (("libref", "symbol"), ("footprint", "footprint")):
        if field not in cols:
            continue
        j = headers.index(cols[field])
        for i in range(hdr + 1, len(raw)):
            v = str(raw.iat[i, j]).strip()
            lib, _, ref = v.rpartition(":")
            if ref in m[kind]:
                raw.iat[i, j] = (f"{lib}:" if lib else "") + m[kind][ref]
                n += 1
    for j in raw.attrs.get("hidden_cols") or ():   # a CSV cannot hide a column: '<hidden> MPN', never read as the MPN
        raw.iat[hdr, j] = f"{T.HIDDEN_HEADER} {str(raw.iat[hdr, j]).strip()}".rstrip()
    out = Path(out)
    if raw.attrs.get("text") and len(widths) == len(raw):   # a CSV: each row as wide as it was. Padded to the widest
        import csv                                 # row, the header gains an empty cell and read_bom no longer sees a
        with open(out, "w", newline="", encoding="utf-8-sig") as f:   # row shifted by an unquoted comma as too wide:
            w = SS.writer(f, delimiter=raw.attrs.get("delimiter") or ",", lineterminator="\n")   # the copy lost its hold
            for cells, k in zip(raw.values.tolist(), widths):
                w.writerow(cells[:k])
        return out, n
    SS.frame(raw).to_csv(out, header=False, index=False, sep=raw.attrs.get("delimiter") or ",", encoding="utf-8-sig")
    return out, n


# ---------------------------------------------------------------- reports & CLI
def report_rows(groups):
    rows = []
    for gi, g in enumerate(groups, 1):
        for m in g["members"]:
            rows.append({"group": gi, "kind": g["kind"], "key": g["key"], "member": m["name"],
                         "keeper": "yes" if g["keeper"] and m["name"] == g["keeper"] else "",
                         "origin": m["origin"], "where": m.get("where") or "; ".join(m.get("files") or [m.get("file", "")]),
                         "mpn": m.get("mpn", ""), "used_by": ", ".join(m.get("used_by") or []), "status": m.get("status", "")})
    return rows


def write_reports(groups, mapping, stem, plan, errors=()):
    stem = Path(stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    rows = report_rows(groups)
    fields = ["group", "kind", "key", "member", "keeper", "origin", "where", "mpn", "used_by", "status"]
    with open(stem.with_suffix(".csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = SS.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    mp = stem.parent / f"{stem.name}_map.csv"
    with open(mp, "w", newline="", encoding="utf-8") as f:
        w = SS.DictWriter(f, fieldnames=["kind", "from", "to", "file", "parts", "note"]); w.writeheader(); w.writerows(mapping)
    count = lambda k: sum(g["kind"] == k for g in groups)
    md = [f"# Duplicates - `{plan}`", "",
          f"{count('mpn')} part groups (same MPN), {count('footprint')} footprint groups (same geometry), "
          f"{count('symbol')} symbol groups (same pinout); {count('footprint_conflict') + count('symbol_conflict')} name conflicts.", ""]
    for gi, g in enumerate(groups, 1):
        title = {"mpn": f"MPN `{g['key']}`", "footprint": "footprint geometry", "symbol": "symbol pinout",
                 "footprint_conflict": f"footprint `{g['key']}`: same name, different geometry",
                 "symbol_conflict": f"symbol `{g['key']}`: same name, different pinout"}[g["kind"]]
        md += [f"## {gi}. {title}" + (f" -> keep **{g['keeper']}**" if g["keeper"] else ""), ""]
        for m in g["members"]:
            where = m.get("where") or ", ".join(m.get("files") or [m.get("file", "")])
            md.append(f"- {'**keep** ' if g['keeper'] and m['name'] == g['keeper'] else ''}`{m['name']}` ({m['origin']}"
                      + (f", MPN {m['mpn']}" if m.get("mpn") and m["mpn"] != m["name"] else "")
                      + (f", used by {', '.join(m['used_by'])}" if m.get("used_by") else "") + f"): {where}")
        md.append("")
    if mapping:
        md += ["## Mapping (written to the plan with --merge; library files are never changed)", "",
               "| Kind | From | To | Plan items | Note |", "|---|---|---|---|---|"]
        md += [f"| {r['kind']} | {r['from']} | {r['to']} | {r['parts'] or '-'} | {r['note'] or '-'} |" for r in mapping]
    if errors:
        md += ["", "## Could not read", ""] + [f"- {e}" for e in errors]
    stem.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return stem, mp


def backup(plan):
    """Copy the plan before --merge rewrites it. The first copy is plan.json.pre-dedupe and is never overwritten (a
    second merge used to replace the original with the already merged plan); later ones get a UTC timestamp."""
    plan = Path(plan)
    first = plan.with_name(plan.name + ".pre-dedupe")
    dst = first
    if first.exists():
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
        dst, n = plan.with_name(f"{first.name}-{stamp}"), 1
        while dst.exists():
            n += 1
            dst = plan.with_name(f"{first.name}-{stamp}-{n}")
    shutil.copyfile(plan, dst)
    return dst


def run(plan, libs=(), a365=None, config=None, keep=(), do_merge=False, kinds=("mpn", "footprint", "symbol"), out=None,
        bom=None, who="ecadlib dedupe", log=print, keep_held=False):
    plan = Path(plan)
    base = plan.parent
    cfg = load_config(config, base)
    from . import rules as RU                 # house rules may draw the courtyard on another mechanical layer
    cfg["courtyard"] = RU.layer_id(RU.load(None, start=base)["layers"]["courtyard"])
    items = json.loads(plan.read_text(encoding="utf-8"))
    if not isinstance(items, list) or not all(isinstance(it, dict) for it in items):   # some other JSON file
        raise ValueError(f"{plan}: not a librarian plan (expected a list of parts; plan.json is written by "
                         "`ecadlib librarian`)")
    col = Collector(cfg, log)
    col.add_plan(items, base)
    for lib in libs:
        if not Path(lib).exists():
            raise FileNotFoundError(f"--lib {lib}: not found")
        col.add_lib(lib)
    a365 = a365 or (base / "a365_state.json" if (base / "a365_state.json").exists() else None)
    if a365:
        col.add_a365(a365)
    groups = find_groups(col, list(keep) + cfg["keep"], cfg["ignore"])
    change = []
    if do_merge:
        backup(plan)
        from . import change_gate as CG        # change control (#105): a merge that changes a released part is held
        gate = CG.Guard(base, "dedupe-merge", log=log)
        gate.begin(items)
        mapping = merge(items, groups, base, kinds, who, keep_held)
        change = gate.settle(items)
        write_text_atomic(plan, json.dumps(items, indent=2))
    else:
        mapping = merge(json.loads(json.dumps(items)), groups, base, kinds, who, keep_held)   # dry run on a copy: what would change
    stem, mp = write_reports(groups, mapping, out or base / "dedupe", plan, col.errors)
    bom_out = remap_bom(bom, mapping, Path(stem).parent / f"{Path(bom).stem}_deduped.csv") if bom else None
    return {"groups": groups, "mapping": mapping, "report": stem.with_suffix(".md"), "map": mp, "bom": bom_out,
            "errors": col.errors, "items": items, "change": change}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Find duplicate parts, footprints and symbols across a plan and existing libraries")
    ap.add_argument("plan")
    ap.add_argument("--lib", action="append", default=[], help="library file or folder (.SchLib .PcbLib .kicad_mod .DbLib .sqlite .xlsx); repeatable")
    ap.add_argument("--a365", help="check-a365 --state file or a JSON list of workspace components (default <plan dir>/a365_state.json)")
    ap.add_argument("--config", help="dedupe config JSON (default <plan dir>/dedupe.json)")
    ap.add_argument("--keep", action="append", default=[], help="force this part / footprint / symbol name as keeper (repeatable)")
    ap.add_argument("--merge", action="store_true", help="rewrite the plan's references to the keepers")
    ap.add_argument("--kinds", default="mpn,footprint,symbol", help="what --merge rewrites (default %(default)s)")
    ap.add_argument("--bom", help="also write a copy of this BOM with LibRef / Footprint mapped to the keepers")
    ap.add_argument("-o", "--out", help="report stem (default <plan dir>/dedupe)")
    a = ap.parse_args(argv)
    from .approvals import cli_plan_lock
    try:
        with cli_plan_lock(a.plan) if a.merge else contextlib.nullcontext():   # the web UI may be recording into this plan
            r = run(a.plan, a.lib, a.a365, a.config, a.keep, a.merge, tuple(k for k in a.kinds.split(",") if k), a.out, a.bom)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        from .cliutil import refuse
        return refuse("dedupe", e, "check the plan, --lib, --a365 and --config paths (`ecadlib dedupe -h`)")
    for g in r["groups"]:
        print(f"  {g['kind']:<18} keep {g['keeper'] or '-':<28} " + ", ".join(m["name"] for m in g["members"] if m["name"] != g["keeper"]))
    for e in r["errors"]:
        print(f"  unreadable: {e}")
    for c in r.get("change") or []:
        if c["action"] == "hold":
            print(f"  held: {c['part']} is released (r{c['revision']}); merging changes it: {c['summary']} "
                  f"(ecadlib part show {a.plan} {c['part']})")
    acted = [m for m in r["mapping"] if m["parts"]]
    print(f"{len(r['groups'])} groups; {len(acted)} plan rewrites {'applied' if a.merge else 'proposed (use --merge)'}"
          f" -> {r['report']}, {r['map']}" + (f", BOM {r['bom'][0]} ({r['bom'][1]} cells)" if r["bom"] else ""))
    return 1 if r["groups"] else 0


if __name__ == "__main__":
    sys.exit(main())
