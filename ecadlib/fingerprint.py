"""Part fingerprint: one canonical, tool-neutral description of a part, the thing change control compares (#105).

    from ecadlib import fingerprint as FP
    fp = FP.of_item(item, base)                       a plan item: its .SchLib / .PcbLib and its fields
    fp = FP.of_kicad(chain_or_symbol, kicad_mod_text)  a KiCad symbol (+ footprint), e.g. one cached in a schematic
    fp = FP.of_files("X.PcbLib", "Lib.kicad_sym:Name", ...)   any mix of files
    FP.hashes(fp)  ->  {"eid", "gid", "mid", "cid", "digest"}

Built on the readers ecadlib.parity already trusts (kicad_footprint / altium_footprint / kicad_symbol / altium_symbol),
so KiCad and Altium copies of the same part give the same electrical and geometry fingerprint:

  identity    MPN, manufacturer, and the value as a number (100nF = 0.1uF = 100n), its unit and what follows it (a
              rating, a tolerance) from the part's fields
  symbol      pins {number: canonical name, electrical type}, plus what is not electrical: the name as written (RESET#
              or ~{RESET}), hidden, hidden net, unit, pin shape, position, length, end (where a wire meets it); every
              copy of the number ("inst": stacked pins, a power pin in each unit, De Morgan views) with its unit, body
              style and KiCad alternate functions; "stacks": the pins that share one end, per unit and body style
              (they are connected); units and display modes; a digest of the symbol graphics
  footprint   pads (number, position, size, rotation, shape, corner %, side, drill and slot, copper offset, copper
              layers, paste and mask on/off and margins, custom outline and a digest of its shape; KiCad zone
              connection, pin function / type, fabrication property), paste / mask windows, footprint copper (every
              track, arc, fill, region, text and via on any copper layer that is not part of a pad, and keep-outs),
              courtyard extent; KiCad attributes, footprint-wide settings and zones; and what is not geometry:
              silkscreen, fab drawing, texts and Edge.Cuts as digests and counts
  model       the 3D model: KiCad (model file, offset, rotation, scale) or Altium bodies (height, standoff, 2D offset,
              rotations, z offset, embedded STEP name and checksum)
  fields      every other parameter (description, datasheet, supplier numbers, ...)
  kicad       of_item: the .kicad_mod the KiCad publishers ship besides the .PcbLib (its footprint and 3D model); eid
              and gid take its pads and land in only where they differ from the .PcbLib's

Hashes (sha256 over the canonical JSON):
  eid     electrical: identity + pins (canonical name, type) + stacked pins + pad numbers + pin -> pad map + the
          footprint copper besides the pads (it can join two pads) when there is any
  gid     land pattern: every pad, window, footprint copper and the courtyard
  mid     3D model (tool-specific: KiCad points at a STEP file, Altium embeds bodies, so it is kept out of gid)
  cid     cosmetic: names as written, pin geometry and shapes, symbol graphics, silk, fab, texts, other fields
  digest  everything, including the details the cross-tool hashes leave out (KiCad's finer pin types, hidden pins)
eid and gid are the same for a part written as KiCad and as Altium (tests/test_change_control.py runs that over the
parity survey and the demo library); mid and cid are compared within one tool.

Conventions (parity's, applied once): mm in KiCad's frame (y down) for footprints, pad (w, h, rotation) reduced to
rotation in [0, 90), and every length quantised to Altium's internal unit (2.54 nm) with altium_lib.mm, the exact
rational conversion the writer uses, so a KiCad 0.9525 and the Altium unit it was written as land on the same number.
Pin names: active-low notations (Altium R\\E\\S\\E\\T\\, KiCad ~{RESET}, RESET#, /RESET, nRESET, RESET_N) and case are
one canonical name; the spelling is cosmetic on a visible signal pin. A hidden or power pin's name is the net it
joins, so its exact spelling is kept and a change to it is electrical (change_diff). Pin types: Altium's eight
electrical types; KiCad's finer ones (power_in / power_out, tri_state, free ...) are kept as `ktype` and compared
KiCad to KiCad."""
import copy, hashlib, json, re
from pathlib import Path

from . import altium_lib as AL, parity as PA, sexpr

SCHEMA = 10                                   # 3: a hidden pin's net as written (case and spelling); 4: pin ends
#                                               and the pins that share one ("stacks"); 5: a pad at 89.9996 deg is
#                                               at 90, stacked pads in content order, a pin table's first instance;
#                                               6: a KiCad pad's own paste ratio, clearance and thermal settings;
#                                               7: a KiCad 3D model hidden as (hide yes) (KiCad 8+), not only bare hide
#                                               8: footprint copper besides the pads as primitives (text, arcs, vias,
#                                               inner layers and keep-outs too; before, "copper" was always empty and
#                                               inner copper and keep-outs were "other" drawing), and the fields a
#                                               .SchLib symbol carries itself (symbol "file"). A part with no such
#                                               copper keeps its eid, gid, mid and cid; only "schema" and the digest
#                                               move, and the ledger reads an older release again from its snapshot;
#                                               9: a curved, cut or slanted pad as the shape it is, paste on plated
#                                               holes and by a ratio as openings, an Altium pad's regions as one pad,
#                                               copper round an unplated hole; 10: values read as lists write them
#                                               ('100p0603' is 100 pF, '0603R' no number). Raise it whenever a Value is
#                                               read otherwise: 0.4.2 and older stop at a line of their own schema whose
#                                               number is not the one they read (tests/test_values_as_written_1224.py)
ETYPE_NAME = {0: "input", 1: "io", 2: "output", 3: "open_collector", 4: "passive", 5: "hiz", 6: "open_emitter", 7: "power"}
MPN_KEYS = ("manufacturer part number", "manufacturer part number 1", "mpn", "mfr part number", "manufacturer_part_number",
            "manufacturerpartnumber", "manufacturer part #", "mfr. part number", "mfr part #", "mfr. #", "mpn1", "mfr_pn",
            "part number", "partnumber")
MFR_KEYS = ("manufacturer", "manufacturer 1", "mfr", "mfg", "manufacturer name", "manufacturer_name")
VALUE_KEYS = ("value",)
SCH_MM = 0.254                                # Altium schematic unit (10 mil) in mm


# ---------------------------------------------------------------- quantising (the one place)
def qmm(v):
    """A length in mm on Altium's internal grid (2.54 nm), as a readable float."""
    if v is None:
        return None
    return round(AL.to_mm(AL.mm(repr(float(v)) if isinstance(v, float) else v)), 7)


def qdeg(a, period=360.0):
    if a is None:
        return None
    a = round(float(a) % period, 3)
    return 0.0 if abs(a - period) < 1e-6 else a


def qpt(p):
    return [qmm(p[0]), qmm(p[1])]


def qbox(b):
    return [qmm(v) for v in b] if b else None


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


# ---------------------------------------------------------------- pin names
def _overbar_runs(name):
    """Altium 'R\\E\\S\\E\\T\\' (a backslash after each overlined character) -> KiCad '~{RESET}' runs."""
    return re.sub(r"((?:[^\\]\\)+)", lambda m: "~{" + m.group(1).replace("\\", "") + "}", name)


def canon_pin_name(name):
    """The name as a signal: active-low notation and case folded. 'RESET#', '~{RESET}', 'R\\E\\S\\E\\T\\', '/RESET',
    'nRESET' and 'RESET_N' -> '~RESET'; 'Vin' -> 'VIN'; KiCad's '~' (no name) -> ''."""
    from .house_style import pin_low
    n = str(name or "").strip()
    if n == "~":
        return ""
    while re.search(r"[_^]\{[^{}]*\}", n):
        n = re.sub(r"[_^]\{([^{}]*)\}", r"\1", n)      # KiCad's subscript 'V_{DD}' is the pin 'VDD' (the Altium symbol writes it plain)
    if "\\" in n:
        n = _overbar_runs(n)
    m = re.fullmatch(r"~\{([^{}]*)\}", n)
    if m:
        return "~" + m.group(1).strip().upper() if m.group(1).strip() else ""
    base, style = pin_low(n)
    if style and style != "overbar":
        return "~" + base.upper()
    if "~{" in n:                              # a partly overlined name: keep where the bar is
        return re.sub(r"~\{([^{}]*)\}", lambda q: "~{" + q.group(1).upper() + "}", n).upper()
    return n.upper()


def kicad_ktype(t):
    return str(t or "passive")


def coarse_type(t):
    """KiCad type name or Altium ETYPE number -> one of ETYPE_NAME's names."""
    if isinstance(t, int):
        return ETYPE_NAME.get(t, f"type {t}")
    return ETYPE_NAME.get(PA.kicad_type(t), "passive")


# ---------------------------------------------------------------- identity and fields
def _pick_key(params, keys):
    """The first of keys (in their order) the part has a value for -> (its key as written, value), else (None, "")."""
    low = {}
    for k, v in (params or {}).items():
        low.setdefault(str(k).strip().lower(), (k, v))
    for k in keys:
        if k in low and str(low[k][1] or "").strip() not in ("", "~", "*"):
            return low[k][0], str(low[k][1]).strip()
    return None, ""


def _pick(params, keys):
    return _pick_key(params, keys)[1]


def value_number(v):
    """'100nF' / '0.1uF' / '100n' -> 1e-07 (6 significant digits), else None."""
    from .kicad_index import parse_value
    try:
        x = parse_value(v)
    except Exception:
        return None
    return float(f"{x:.6g}") if x is not None else None


def value_parts(v):
    """A value's unit ('F', 'H', 'R', 'V', 'W', 'A', 'Hz', '' when not stated) and the rest of it, canonical:
    '100nF 50V X7R' -> ('F', '50V X7R'), '10k 1%' -> ('', '1%'), '0.1uF/16V' -> ('F', '16V'). (None, None) when the
    value does not start with a number."""
    from .kicad_index import split_value
    try:
        x, unit, rest = split_value(v)
    except Exception:
        return None, None
    if x is None:
        return None, None
    toks = []
    for t in re.split(r"[\s/,;]+", rest):
        if not t:
            continue
        y, u, left = split_value(t)
        toks.append(f"{y:.6g}{u}" if y is not None and not left else t.upper())
    return unit, " ".join(toks)


def identity(params):
    """{mpn, manufacturer, value, value_num, value_unit, value_rest} from a part's fields (any of the usual column
    names)."""
    v = _pick(params, VALUE_KEYS)
    unit, rest = value_parts(v)
    return {"mpn": _pick(params, MPN_KEYS), "manufacturer": _pick(params, MFR_KEYS), "value": v, "value_num": value_number(v),
            "value_unit": unit, "value_rest": rest}


def other_fields(params):
    """Every field but the ones identity() took. A second MPN or manufacturer column (MPN next to Manufacturer Part
    Number) stays a field; change_diff compares it with the identity."""
    skip = {str(k).strip().lower() for k in (_pick_key(params, keys)[0] for keys in (MPN_KEYS, MFR_KEYS)) if k is not None}
    skip |= set(VALUE_KEYS)
    return {str(k): str(v) for k, v in sorted((params or {}).items()) if str(k).strip().lower() not in skip}


# ---------------------------------------------------------------- footprints
def _canon_pads(pads):
    out = []
    for p in pads:
        d = p.get("drill")
        q = {"num": str(p.get("num") or ""), "x": qmm(p["x"]), "y": qmm(p["y"]), "w": qmm(p["w"]), "h": qmm(p["h"]),
             "rot": qdeg(p["rot"], 90.0), "shape": p["shape"], "corner": int(round(p.get("corner") or 0)),
             "side": p["side"], "drill": [qmm(d[0]), qmm(d[1]), qdeg(d[2], 180.0)] if d else None,
             "offset": qpt(p.get("offset") or (0, 0)), "paste": p.get("paste"), "mask": bool(p.get("mask")),
             "paste_margin": qmm(p.get("paste_margin")) if p.get("paste_margin") else None,
             "mask_margin": qmm(p.get("mask_margin")) if p.get("mask_margin") else None,
             "outline": qbox(p.get("outline")) if p["shape"] == "custom" else None,
             "cu": p.get("cu"), **{k: p.get(k) for k in PAD_TOOL_KEYS}}
        if p["rot"] is not None and q["rot"] == 0.0 and float(p["rot"]) % 90.0 > 45.0:   # 89.9996 deg rounds to 90,
            q["w"], q["h"] = q["h"], q["w"]                                           # a quarter turn: w and h swap
        if p.get("bare"):                      # an unplated hole only: size, shape and mask follow the drill
            q.update(w=None, h=None, rot=0.0, shape="hole", corner=0, mask=None, mask_margin=None, cu=None, cu_in=None)
        if q["shape"] == "round" and q["w"] == q["h"]:
            q["rot"] = 0.0
        out.append(q)
    # pads that share a number and a centre (a pad shape built of stacked pads) in a fixed order whatever the file's:
    # the rest of the pad decides, so the same pads written in another order are the same fingerprint
    return sorted(out, key=lambda q: (q["num"], q["x"] or 0, q["y"] or 0, json.dumps(q, sort_keys=True, default=str)))


# per-pad details one tool has and the other has not (kept out of gid, compared within one tool):
# cu_in  KiCad copper on the inner layers (*.Cu) or only outside (F&B.Cu); zone  KiCad zone_connect (-1 = the
# footprint's); pintype / pinfunc  KiCad's pad pin type and function; prop  KiCad fabrication property (heatsink,
# fiducial, testpoint ...); prim  a digest of a custom pad's copper shape ("k:" KiCad primitives, "a:" Altium regions);
# kset  a KiCad pad's own settings beyond its margins (paste ratio, clearance, thermal bridges: _K_PAD_SETTINGS)
PAD_TOOL_KEYS = ("cu_in", "zone", "pintype", "pinfunc", "prop", "prim", "kset")
_K_PAD_SETTINGS = ("solder_paste_margin_ratio", "solder_paste_ratio", "clearance", "thermal_bridge_width",
                   "thermal_width", "thermal_gap", "thermal_bridge_angle")


def _k_cu(p, layers):
    """A KiCad pad's copper layers -> (outer layers ["B", "F"], inner layers too); only a hole -> (None, None). *.Cu and F&B.Cu
    are both sides (kicad_import writes either as an Altium multi-layer pad); they differ only on the inner layers."""
    from .kicad_import import bare_hole
    if bare_hole(p):
        return None, None
    s = set()
    for l in layers:
        if not l.endswith(".Cu"):
            continue
        s |= {"*.Cu": {"F", "B", "in"}, "F&B.Cu": {"F", "B"}, "F.Cu": {"F"}, "B.Cu": {"B"}}.get(l, {"in"})
    return sorted(s - {"in"}), "in" in s


def _k_prim(p, rot):
    """A custom pad's primitives and anchor -> digest, turned with the pad into the footprint's frame (so a pad rotated
    180 degrees, which canon_pad folds to 0, is another shape) and relative to the pad's position."""
    recs = [["anchor", str((sexpr.first(sexpr.first(p, "options") or [], "anchor") or [None, "circle"])[1])]]
    for g in (sexpr.first(p, "primitives") or [])[1:]:
        if not isinstance(g, list) or not g:
            continue
        raw = [(float(n[1]), float(n[2])) for n in (sexpr.first(g, k) for k in ("start", "mid", "end", "center")) if n]
        if sexpr.first(g, "pts"):
            raw += [(float(a[1]), float(a[2])) for a in sexpr.find(sexpr.first(g, "pts"), "xy")]
        fill = sexpr.first(g, "fill")
        recs.append([g[0], [[round(v, 4) + 0.0 for v in PA._turn(q, rot)] for q in raw], _k_width(g),
                     bool(fill is None and g[0] == "gr_poly" or fill and fill[1] in ("yes", "solid"))])
    return "k:" + digest(recs)


def _kicad_pad_extras(t):
    """The KiCad pad details parity's reader leaves out, in parity's pad order (window-only pads skipped)."""
    out = []
    for p in sexpr.find(t, "pad"):
        kind, shape = p[2], p[3]
        layers = [str(l) for l in (sexpr.first(p, "layers") or ["layers"])[1:]]
        if kind in ("smd", "connect") and not any(l.endswith(".Cu") for l in layers):
            continue
        at = sexpr.first(p, "at")
        rot = float(at[3]) if at and len(at) > 3 else 0.0
        cu, cu_in = _k_cu(p, layers)
        zc, prop = sexpr.first(p, "zone_connect"), sexpr.first(p, "property")
        pt, pf = sexpr.first(p, "pintype"), sexpr.first(p, "pinfunction")
        kset = {}
        for k in _K_PAD_SETTINGS:
            n = sexpr.first(p, k)
            if n and len(n) > 1:
                try:
                    kset[k] = round(float(n[1]), 6)
                except ValueError:
                    kset[k] = str(n[1])
        out.append({"cu": cu, "cu_in": cu_in, "zone": int(float(zc[1])) if zc else -1, "kset": kset,
                    "pintype": str(pt[1]) if pt else "", "pinfunc": str(pf[1]) if pf else "",
                    "prop": str(prop[1]) if prop and len(prop) > 1 else "",
                    "prim": _k_prim(p, rot) if shape == "custom" else None})
    return out


_K_FOOT_SETTINGS = ("zone_connect", "solder_mask_margin", "solder_paste_margin", "solder_paste_margin_ratio",
                    "solder_paste_ratio", "clearance", "thermal_width", "thermal_gap")


def _kicad_foot_extras(t):
    """Footprint-level KiCad details: attributes (smd / through_hole, exclude_from_bom, dnp ...), the settings every pad
    inherits (zone_connect, mask / paste margins, clearance), and zones (keepouts, copper zones)."""
    attr = sexpr.first(t, "attr")
    sets = {}
    for k in _K_FOOT_SETTINGS:
        n = sexpr.first(t, k)
        if n and len(n) > 1:
            try:
                sets[k] = round(float(n[1]), 6)
            except ValueError:
                sets[k] = str(n[1])
    zones = []
    for z in sexpr.find(t, "zone"):
        lays = [str(l) for n in (sexpr.first(z, "layer"), sexpr.first(z, "layers")) if n for l in n[1:]]
        ko = sexpr.first(z, "keepout")
        rules = sorted([str(r[0]), str(r[1])] for r in (ko or [])[1:] if isinstance(r, list) and len(r) > 1)
        pts = [[qmm(float(a[1])), qmm(float(a[2]))] for poly in sexpr.find(z, "polygon")
               for a in sexpr.find(sexpr.first(poly, "pts") or [], "xy")]
        zones.append({"keepout": bool(ko), "rules": rules, "layers": sorted(lays), "pts": pts})
    return {"attr": sorted(str(a) for a in attr[1:] if isinstance(a, str)) if attr else [], "settings": sets,
            "zones": sorted(zones, key=json.dumps)}


def _canon_land(c):
    """parity's canonical footprint dict -> the geometry part of a fingerprint."""
    return {"name": c.get("name") or "", "pads": _canon_pads(c["pads"]),
            "windows": sorted([w, qbox(b)] for w, b in c.get("windows") or [] if b),
            "copper": [],                     # the reader fills it in: _kicad_copper / _altium_copper
            "courtyard": qbox(c.get("courtyard"))}


# ---------------------------------------------------------------- footprint copper besides the pads, and keep-outs
# One entry per primitive: [kind, layer, keep-out?, ...]. Layers by KiCad's names in both tools ("F.Cu", "B.Cu",
# "In1.Cu", "*.Cu"; Altium's planes "Plane1"; "keepout" for the keep-out layer). Anything on copper can join two pads
# (a text string is copper like a track), so the whole list is in gid and eid and a change to it is electrical.
_A_KEEPOUT_FLAG = 0x200                       # record flags bit 9: a keep-out object on any layer


def _a_cu_layer(lay):
    """Altium layer number -> its copper layer name, None when it is not a copper layer."""
    if lay == AL.TOP:
        return "F.Cu"
    if lay == AL.BOTTOM:
        return "B.Cu"
    if lay == AL.MULTI:
        return "*.Cu"
    if isinstance(lay, int) and AL.TOP < lay < AL.BOTTOM:
        return f"In{lay - 1}.Cu"              # Mid-Layer 1..30
    if isinstance(lay, int) and 39 <= lay <= 54:
        return f"Plane{lay - 38}"             # Internal Plane 1..16
    return None


def _a_keepout(r):
    raw = (r.get("raw") or [b""])[0]
    return r.get("layer") == AL.KEEPOUT or len(raw) >= 3 and bool(int.from_bytes(raw[1:3], "little") & _A_KEEPOUT_FLAG)


def _a_copper_layer(r):
    """(layer name, keep-out?) of a record that is copper or a keep-out, else None."""
    if r["type"] in ("pad", "body"):
        return None
    ko = _a_keepout(r)
    name = "*.Cu" if r["type"] == "via" else _a_cu_layer(r.get("layer"))
    if name is None and not ko:
        return None
    return name or ("keepout" if r.get("layer") == AL.KEEPOUT else f"layer {r.get('layer')}"), ko


def _a_text_more(raw):
    """What else decides the copper of a text besides its string, place and size: the kind of font (stroke, TrueType,
    barcode), bold, italic and the font's name; inverted (a filled rectangle with the letters cut out) and its border;
    the inverted rectangle and the barcode's settings -> a digest. Not the text's cached extents or its repeated
    position, which Altium works out again."""
    b = raw[0] if raw else b""
    return "more:" + digest([b[40:115].hex(), b[119:124].hex(), b[133:226].hex()])


def _a_region_more(raw):
    """What a region record holds besides its outline: the bytes before its parameters (its hole count) and all that
    follows the outline (the holes) -> ["more:<digest>"], [] for a plain outline. A hole keeps the copper clear of
    what is inside it, so a region with a hole is not the region without it."""
    import struct
    b = raw[0] if raw else b""
    rest = b""
    if len(b) >= 22:
        at = 22 + struct.unpack_from("<I", b, 18)[0]
        rest = b[at + 4 + 16 * struct.unpack_from("<I", b, at)[0]:] if len(b) >= at + 4 else b""
    return ["more:" + digest([b[13:18].hex(), rest.hex()])] if rest or any(b[13:18]) else []


def _line(lay, ko, p1, p2, w):
    return ["line", lay, ko, sorted([p1, p2]), w]


def _altium_copper(fp):
    """Every record of a footprint on a copper layer that is not a pad or part of a custom pad's shape, and every
    keep-out -> sorted entries."""
    from .kicad_export import _custom_pads
    import struct
    recs = fp["records"]
    _, used = _custom_pads(recs)
    out = []
    for r in recs:
        hit = None if id(r) in used else _a_copper_layer(r)
        if not hit:
            continue
        (lay, ko), t = hit, r["type"]
        if t == "track":
            out.append(_line(lay, ko, _a_xy(r["x1"], r["y1"]), _a_xy(r["x2"], r["y2"]), qmm(AL.to_mm(r.get("w") or 0))))
        elif t == "arc":
            out.append(["arc", lay, ko, _a_xy(r["cx"], r["cy"]), qmm(AL.to_mm(r["r"])), qdeg(r["a0"]),
                        round((float(r["a1"]) - float(r["a0"])) % 360.0 or 360.0, 3), qmm(AL.to_mm(r.get("w") or 0))])
        elif t == "fill":
            raw = r["raw"][0]
            rot = struct.unpack_from("<d", raw, 29)[0] if len(raw) >= 37 else 0.0
            out.append(["rect", lay, ko, sorted([_a_xy(r["x1"], r["y1"]), _a_xy(r["x2"], r["y2"])]), qdeg(rot)])
        elif t == "region":
            kind = re.search(r"(?:^|\|)KIND=(\d+)", r.get("params") or "")
            # what a keep-out keeps out (bits: via, track, copper, SMD pad, TH pad). 31, all of them, is what a KiCad
            # keep-out converts to and is left out, so the two tools' entries stay the same
            bits = re.search(r"(?:^|\|)KEEPOUTRESTRICTIONS=(\d+)", r.get("params") or "", re.I)
            out.append(["poly", lay, ko, [_a_xy(px, py) for px, py in r.get("pts") or []]]
                       + ([f"kind {kind.group(1)}"] if kind and kind.group(1) != "0" else [])
                       + ([f"keeps out {bits.group(1)}"] if bits and bits.group(1) != "31" else [])
                       + _a_region_more(r.get("raw")))
        elif t == "text":
            out.append(["text", lay, ko, str(r.get("text") or ""), _a_xy(r["x"], r["y"]), qdeg(r.get("rot") or 0),
                        qmm(AL.to_mm(r.get("h") or 0)), qmm(AL.to_mm(r.get("w") or 0)), bool(r.get("mirror")), r.get("font"),
                        _a_text_more(r.get("raw"))])
        elif t == "via":
            raw = r["raw"][0]
            if len(raw) >= 31:                 # x, y, diameter, hole, first layer, last layer
                x, y, dia, hole = struct.unpack_from("<4i", raw, 13)
                out.append(["via", lay, ko, _a_xy(x, y), qmm(AL.to_mm(dia)), qmm(AL.to_mm(hole)), raw[29], raw[30]])
            else:
                out.append(["via", lay, ko, "raw:" + digest(raw.hex())])
        else:
            out.append([t, lay, ko, "raw:" + digest([b.hex() for b in r.get("raw") or []])])
    return sorted(out, key=json.dumps)


def _k_layers(g):
    return [str(l) for n in (sexpr.first(g, "layer"), sexpr.first(g, "layers")) if n for l in n[1:] if isinstance(l, str)]


def _is_cu(lay):
    return lay.endswith(".Cu")


def _k_cu_inside(g):
    """The copper layers named anywhere inside an item (a dimension's text, a table's cells), sorted."""
    out = set()
    for x in g[1:]:
        if isinstance(x, list) and x and isinstance(x[0], str):
            out |= {str(l) for l in x[1:] if isinstance(l, str) and _is_cu(l)} if x[0] in ("layer", "layers") else set(_k_cu_inside(x))
    return sorted(out)


def _k_more(g):
    """An item as it is written, without the id KiCad gives it anew when it is saved -> a digest. For what the reader
    has no field for (a text's knock-out, bold, mirror and font; a text box's border; an item it does not know)."""
    strip = lambda n: [strip(x) for x in n if not (isinstance(x, list) and x and x[0] in ("uuid", "tstamp"))] \
        if isinstance(n, list) else n
    return "more:" + digest(strip(g))


# top-level items of a footprint that are no drawing of their own: its side, its pads (read as pads), its 3D models
_K_NOT_COPPER = ("layer", "pad", "model")


def _kicad_copper(t):
    """A parsed .kicad_mod's graphics and texts on copper layers, its copper zones and its keep-out zones -> sorted
    entries, in _altium_copper's form where the converter writes the same thing (lines, keep-out regions)."""
    out = []
    for g in (x for x in t[1:] if isinstance(x, list) and x and isinstance(x[0], str)):
        h = g[0]
        if h in _K_GRAPHICS:
            fill = sexpr.first(g, "fill")
            for lay in (l for l in _k_layers(g) if _is_cu(l)):
                if h == "fp_line" and len(_k_pts(g)) == 2:
                    out.append(_line(lay, False, *_k_pts(g), _k_width(g)))
                else:
                    ang = sexpr.first(g, "angle")
                    out.append([h[3:], lay, False, _k_pts(g), _k_width(g),
                                bool(fill is None and h == "fp_poly" or fill and len(fill) > 1 and fill[1] in ("yes", "solid")),
                                *([round(float(ang[1]), 3)] if ang and len(ang) > 1 else [])])
        elif h in ("fp_text", "property", "fp_text_box"):
            at = sexpr.first(g, "at")
            font = sexpr.first(sexpr.first(g, "effects") or [], "font") or []
            size, thick = sexpr.first(font, "size"), sexpr.first(font, "thickness")
            text = str(g[2]) if h != "fp_text_box" and len(g) > 2 and isinstance(g[2], str) else \
                str(g[1]) if h == "fp_text_box" and len(g) > 1 and isinstance(g[1], str) else ""
            for lay in (l for l in _k_layers(g) if _is_cu(l)):
                out.append(["text", lay, False, text, qpt((float(at[1]), float(at[2]))) if at and len(at) > 2 else None,
                            qdeg(float(at[3])) if at and len(at) > 3 else 0.0,
                            [qmm(float(v)) for v in size[1:3]] if size else None,
                            qmm(float(thick[1])) if thick and len(thick) > 1 else None, _k_hidden(g),
                            h if h != "fp_text" else str(g[1]), _k_more(g)])
        elif h == "zone":
            ko = bool(sexpr.first(g, "keepout"))
            lays = sorted(_k_layers(g))
            polys = [[[qmm(float(a[1])), qmm(float(a[2]))] for a in sexpr.find(sexpr.first(poly, "pts") or [], "xy")]
                     for poly in sexpr.find(g, "polygon")]
            if ko:                             # as kicad_import writes it: the first outline on the Keep-Out layer
                out.append(["poly", "keepout", True, polys[0] if polys else []])
                out += [["poly", "keepout", True, q, "more"] for q in polys[1:]]
            elif any(_is_cu(l) for l in lays):
                out.append(["zone", " ".join(lays), False, polys])
        elif h not in _K_NOT_COPPER and _k_cu_inside(g):   # a dimension, a table, a picture, an item of a newer KiCad:
            out.append([h, " ".join(_k_cu_inside(g)), False, _k_more(g)])   # on copper it is copper, never skipped
    return sorted(out, key=json.dumps)


_K_GRAPHICS = ("fp_line", "fp_rect", "fp_poly", "fp_circle", "fp_arc", "fp_curve")


def _k_pts(g):
    pts = []
    for k in ("start", "mid", "end", "center"):
        n = sexpr.first(g, k)
        if n:
            pts.append(qpt((float(n[1]), float(n[2]))))
    if sexpr.first(g, "pts"):
        pts += [qpt((float(a[1]), float(a[2]))) for a in sexpr.find(sexpr.first(g, "pts"), "xy")]
    return pts


def _k_width(g):
    w = sexpr.first(sexpr.first(g, "stroke") or [], "width") or sexpr.first(g, "width")
    return qmm(float(w[1])) if w else 0.0


def _kicad_art(t):
    """KiCad footprint graphics and texts -> {silk: [...], fab: [...], text: [...]} (canonical, format-neutral)."""
    art = {"silk": [], "fab": [], "text": [], "other": [], "edge": []}
    for g in (x for x in t[1:] if isinstance(x, list) and x and x[0] in _K_GRAPHICS):
        lay = str((sexpr.first(g, "layer") or [None, ""])[1])
        if lay.endswith((".Cu", ".Mask", ".Paste", ".CrtYd")):
            continue                           # copper / windows / courtyard are geometry
        fill = sexpr.first(g, "fill")
        rec = [g[0], lay, _k_pts(g), _k_width(g), bool(fill and fill[1] in ("yes", "solid"))]
        art["silk" if "SilkS" in lay else "fab" if "Fab" in lay else "edge" if lay == "Edge.Cuts" else "other"].append(rec)
    for g in (x for x in t[1:] if isinstance(x, list) and x and x[0] in ("fp_text", "property", "fp_text_box")):
        if g[0] == "property" and str(g[1]) not in ("Reference", "Value"):
            continue
        at, lay = sexpr.first(g, "at"), str((sexpr.first(g, "layer") or [None, ""])[1])
        size = sexpr.first(sexpr.first(sexpr.first(g, "effects") or [], "font") or [], "size")
        kind = str(g[1]) if g[0] != "fp_text_box" else "box"
        text = str(g[2]) if len(g) > 2 and isinstance(g[2], str) else ""
        art["text"].append([kind, text, lay, qpt((float(at[1]), float(at[2]))) if at else None,
                            qdeg(float(at[3])) if at and len(at) > 3 else 0.0,
                            qmm(float(size[1])) if size else None, "hide" in g or bool(sexpr.first(g, "hide"))])
    return {k: sorted(v, key=json.dumps) for k, v in art.items()}


def _kicad_models(t):
    out = []
    for m in sexpr.find(t, "model"):
        hide = sexpr.first(m, "hide")          # KiCad 6 / 7 write a bare `hide`, KiCad 8+ (hide yes)
        rec = {"file": Path(str(m[1]).replace("\\", "/")).name.lower(),
               "hide": "hide" in m[1:] or bool(hide and PA._yes(hide))}
        for k in ("offset", "scale", "rotate"):
            xyz = sexpr.first(sexpr.first(m, k) or [], "xyz")
            rec[k] = [round(float(v), 4) for v in xyz[1:4]] if xyz else None
        out.append(rec)
    return {"tool": "kicad", "models": sorted(out, key=json.dumps)}


def _num_s(v):
    out = ("%.6f" % v).rstrip("0").rstrip(".")
    return "0" if out in ("-0", "") else out


def _flip_layer(s):
    if s.startswith(("B.", "F.")):
        return type(s)(("F." if s[0] == "B" else "B.") + s[2:])
    return s


_PT_HEADS = ("start", "end", "mid", "center", "xy", "offset")


def unplace(node, mirror="y"):
    """A footprint placed on a board (a .kicad_pcb `footprint` node) -> the same footprint in its library frame:
    position and rotation taken off, and a bottom-side footprint turned back to the top. Inside a footprint KiCad keeps
    positions in the footprint's own frame but pad and text angles absolute (footprint angle added), and a flipped
    footprint's items are mirrored top to bottom in that frame (y negated, angles negated, B.* and F.* layers swapped).
    (KiCad's FOOTPRINT::Flip flips every child top to bottom in the footprint's frame, then a left / right flip turns the
    whole footprint 180 degrees, which only changes the footprint angle.) mirror="x" undoes a left / right mirror instead,
    for files written by other tools. Returns a new tree."""
    t = copy.deepcopy(node)
    at = sexpr.first(t, "at")
    rot = float(at[3]) if at and len(at) > 3 else 0.0
    back = str((sexpr.first(t, "layer") or [None, "F.Cu"])[1]).startswith("B.")
    axis = 2 if mirror == "y" else 1

    def angle(a):
        a = float(a) - rot
        if back:
            a = -a if mirror == "y" else 180.0 - a
        return _num_s(((a + 180.0) % 360.0) - 180.0 if abs(a) > 1e-9 else 0.0)

    def walk(n):
        for k, c in enumerate(n):
            if isinstance(c, str):
                if k and n[0] in ("layer", "layers"):
                    n[k] = _flip_layer(c) if back else c
                continue
            if not c:
                continue
            h = c[0]
            if h == "model":                   # the 3D model's offset / rotation are its own, never placed
                continue
            if h in _PT_HEADS and len(c) >= 3 and not isinstance(c[1], list):
                if back:
                    c[axis] = _num_s(-float(c[axis]))
            elif h == "at" and len(c) >= 3:
                if back:
                    c[axis] = _num_s(-float(c[axis]))
                if len(c) > 3 or back or rot:
                    a = angle(c[3] if len(c) > 3 else 0)
                    c[3:] = [a] if a != "0" else []
            walk(c)

    body = [c for c in t[2:] if not (isinstance(c, list) and c and c[0] in ("at", "layer"))]
    t[2:] = body
    walk(t)
    t[2:2] = [["layer", sexpr.Q("F.Cu")]]
    if isinstance(t[1], str) and ":" in t[1]:  # the board names it Lib:Name, the library file Name
        t[1] = type(t[1])(t[1].split(":", 1)[1])
    return t


def kicad_footprint(text):
    """A .kicad_mod (text or parsed tree, also a footprint placed on a board after unplace()) -> (land, art, model)."""
    t = sexpr.parse(text) if isinstance(text, str) else text
    if not (isinstance(t, list) and t and t[0] in ("footprint", "module")):
        raise ValueError("not a KiCad footprint (no (footprint ...) at the top)")
    c = PA.kicad_footprint(t)
    for pad, extra in zip(c["pads"], _kicad_pad_extras(t)):
        pad.update(extra)
    land = _canon_land(c)
    land["copper"] = _kicad_copper(t)
    land.update(_kicad_foot_extras(t))
    return land, _kicad_art(t), _kicad_models(t)


def _a_xy(x, y):
    return qpt(PA._a2k(x, y))


def _altium_art(fp):
    art = {"silk": [], "fab": [], "text": [], "other": []}
    skip = {AL.TOP, AL.BOTTOM, AL.MULTI, AL.TOP_PASTE, AL.BOTTOM_PASTE, AL.TOP_SOLDER, AL.BOTTOM_SOLDER, AL.MECH15}
    for r in fp["records"]:
        t, lay = r["type"], r.get("layer")
        if t in ("pad", "body", "via") or lay in skip or _a_copper_layer(r):   # copper and keep-outs: _altium_copper
            continue
        where = "silk" if lay in (AL.TOP_OVERLAY, AL.BOTTOM_OVERLAY) else "fab" if lay == AL.MECH13 else "other"
        if t == "text":
            art["text"].append([r.get("text"), lay, _a_xy(r["x"], r["y"]), qdeg(r.get("rot") or 0), qmm(AL.to_mm(r.get("h") or 0)),
                                bool(r.get("mirror"))])
            continue
        if t == "track":
            rec = ["line", lay, [_a_xy(r["x1"], r["y1"]), _a_xy(r["x2"], r["y2"])], qmm(AL.to_mm(r.get("w") or 0))]
        elif t == "arc":
            rec = ["arc", lay, [_a_xy(r["cx"], r["cy"])], qmm(AL.to_mm(r["r"])), qdeg(r["a0"]), qdeg(r["a1"]),
                   qmm(AL.to_mm(r.get("w") or 0))]
        elif t == "fill":
            rec = ["fill", lay, [_a_xy(r["x1"], r["y1"]), _a_xy(r["x2"], r["y2"])], qdeg(r.get("rot") or 0)]
        elif t == "region":
            rec = ["region", lay, [_a_xy(px, py) for px, py in r["pts"]]]
        else:
            rec = [t, lay]
        art[where].append(rec)
    return {k: sorted(v, key=json.dumps) for k, v in art.items()}


def _altium_models(fp):
    out = []
    for r in fp["records"]:
        if r["type"] != "body":
            continue
        p = AL.parse_params(r.get("params") or "") if isinstance(r.get("params"), str) else (r.get("params") or {})
        mil = lambda k: qmm(float(re.sub(r"[^0-9eE+.\-]", "", str(p.get(k) or "0")) or 0) * 0.0254)
        num = lambda k: round(float(re.sub(r"[^0-9eE+.\-]", "", str(p.get(k) or "0")) or 0), 3)
        out.append({"layer": r.get("layer"), "height": mil("OVERALLHEIGHT"), "standoff": mil("STANDOFFHEIGHT"),
                    "x": mil("MODEL.2D.X"), "y": -mil("MODEL.2D.Y") if mil("MODEL.2D.Y") else 0.0,
                    "rot": num("MODEL.2D.ROTATION"), "rx": num("MODEL.3D.ROTX"), "ry": num("MODEL.3D.ROTY"),
                    "rz": num("MODEL.3D.ROTZ"), "dz": mil("MODEL.3D.DZ"),
                    "step": str(p.get("MODEL.NAME") or "").lower(), "checksum": str(p.get("MODEL.CHECKSUM") or ""),
                    "outline": qbox(PA._bbox(PA._a2k(x, y) for x, y in r.get("pts") or []))})
    return {"tool": "altium", "models": sorted(out, key=json.dumps)}


def altium_footprint(fp):
    """One footprint from altium_lib.read_pcblib -> (land, art, model)."""
    c = PA.altium_footprint(fp)
    for pad, extra in zip(c["pads"], _altium_pad_extras(fp)):
        pad.update(extra)
    land = _canon_land(c)
    land["copper"] = _altium_copper(fp)
    land.update(attr=None, settings=None, zones=None)   # KiCad-only details: not compared for Altium
    return land, _altium_art(fp), _altium_models(fp)


def _altium_pad_extras(fp):
    """The pad details parity's Altium reader leaves out, in its pad order: copper layers and the custom copper shape."""
    from .kicad_export import _custom_pads
    recs = fp["records"]
    custom, _ = _custom_pads(recs)
    out = []
    for r in (x for x in recs if x["type"] == "pad"):
        multi = r["layer"] == AL.MULTI
        cu = (None if PA._bare_a(r) else ["B", "F"]) if multi else ["F"] if r["layer"] == AL.TOP else \
            ["B"] if r["layer"] == AL.BOTTOM else [f"layer {r['layer']}"]
        prim = None
        if id(r) in custom:
            cx, cy = PA._a2k(r["x"], r["y"])
            prim = "a:" + digest(sorted([[round(x - cx, 4) + 0.0, round(y - cy, 4) + 0.0] for x, y in (PA._a2k(px, py) for px, py in poly)]
                                        for poly in custom[id(r)]))
        out.append({"cu": cu, "cu_in": None, "zone": None, "pintype": None, "pinfunc": None, "prop": None, "prim": prim})
    return out


def _pick_named(entries, name, what):
    if not entries:
        raise ValueError(f"no {what} in the file")
    if name is None:
        return entries[0]
    hit = next((e for e in entries if e["name"] == name), None) or \
        next((e for e in entries if e["name"].lower() == str(name).lower()), None)
    if hit is None:
        raise ValueError(f"{what} {name!r} not in the file (it has {', '.join(e['name'] for e in entries[:8])})")
    return hit


def pcblib(path, name=None):
    return altium_footprint(_pick_named(AL.read_pcblib(path), name, "footprint"))


# ---------------------------------------------------------------- symbols
def _k_hidden(node):
    return "hide" in node[1:] or bool(sexpr.first(node, "hide") and PA._yes(sexpr.first(node, "hide")))


def flatten(chain):
    """[symbol, parent, ...] (an `extends` chain) -> one symbol node with the parent's units and the derived properties."""
    if isinstance(chain, list) and chain and isinstance(chain[0], list) and chain[0] and chain[0][0] == "symbol":
        chain = list(chain)
    else:
        chain = [chain]
    if len(chain) == 1:
        return chain[0]
    from .kicad_import import _props
    base = chain[-1]
    props = _props(chain)
    out = [x for x in base if not (isinstance(x, list) and x and x[0] == "property")]
    out[1] = chain[0][1]
    out += [["property", k, v] for k, v in props.items()]
    return out


def kicad_symbol(sym):
    """A KiCad symbol (node or `extends` chain) -> the symbol part of a fingerprint, and its properties."""
    from .kicad_import import public_prop
    sym = flatten(sym)
    props = {str(p[1]): "" if str(p[2]) == "~" else str(p[2]) for p in map(public_prop, sexpr.find(sym, "property"))}
    pins, art, units, styles = [], [], set(), set()
    for u in sexpr.find(sym, "symbol"):
        parts = str(u[1]).rsplit("_", 2)
        unit = int(parts[-2]) if len(parts) == 3 and parts[-2].isdecimal() else 0
        style = int(parts[-1]) if len(parts) == 3 and parts[-1].isdecimal() else 1
        units.add(unit)
        styles.add(style)
        for g in u[2:]:
            if not isinstance(g, list):
                continue
            if g[0] == "pin":
                num = str((sexpr.first(g, "number") or ["", ""])[1])
                num = "" if num == "~" else num    # KiCad 9 wrote an empty name, number or field as ~, 10 as ""
                raw = str((sexpr.first(g, "name") or ["", ""])[1])
                raw = "" if raw == "~" else raw
                at = sexpr.first(g, "at")
                hidden = _k_hidden(g)
                pins.append((num, {
                    "name": canon_pin_name(raw), "raw": raw, "type": coarse_type(str(g[1])), "ktype": kicad_ktype(g[1]),
                    "hidden": hidden, "net": raw if hidden and str(g[1]) == "power_in" else None,
                    "unit": unit, "style": max(1, style), "shape": str(g[2]) if len(g) > 2 and isinstance(g[2], str) else "line",
                    "at": qpt((float(at[1]), float(at[2]))) if at else None,
                    "end": qpt((float(at[1]), float(at[2]))) if at else None,     # KiCad's (at) is the pin's end
                    "orient": int(float(at[3])) % 360 if at and len(at) > 3 else 0,
                    "len": qmm(float((sexpr.first(g, "length") or [0, 2.54])[1])),
                    "alt": sorted([canon_pin_name("" if str(a[1]) == "~" else a[1]), coarse_type(str(a[2])), kicad_ktype(a[2])]
                                  for a in sexpr.find(g, "alternate") if len(a) > 2)}))
            elif g[0] in ("rectangle", "polyline", "circle", "arc", "bezier", "text", "text_box"):
                pts = _k_pts(g)
                rad = sexpr.first(g, "radius")
                fill = (sexpr.first(sexpr.first(g, "fill") or [], "type") or [None, "none"])[1]
                art.append([g[0], unit, style, pts, qmm(float(rad[1])) if rad and not isinstance(rad[1], list) else None,
                            str(g[1]) if g[0] == "text" else "", fill, _k_width(g)])
    n_units = max(1, len([u for u in units if u > 0]))
    table = _pin_table(pins, n_units)
    sym_d = {"name": str(sym[1]), "pins": table, "stacks": stacks(table, n_units), "units": n_units,
             "modes": max(1, len([s for s in styles if s > 0])), "art": sorted(art, key=json.dumps),
             "footprint_link": (props.get("Footprint") or "").split(":")[-1]}
    return sym_d, props


def _pin_table(found, n_units):
    """[(number, pin record)] in file order -> {number: the first copy (body style 1 first), with "inst": every copy}.
    A pin number can appear more than once: stacked pins, and a multi-unit symbol's power pins repeated in each unit
    (Altium's usual layout). Every copy counts. In a one-unit symbol, unit 0 (common) and unit 1 are the same unit."""
    out = {}
    for num, rec in found:
        if n_units <= 1:
            rec["unit"] = 1
        out.setdefault(num, []).append(rec)
    table = {}
    for num, recs in out.items():
        inst = sorted(recs, key=lambda r: (r.get("style") or 1, r.get("unit") or 0, json.dumps(r, sort_keys=True, default=str)))
        table[num] = dict(inst[0], inst=inst)       # the first copy by that order, never by the file's (cid, digest)
    return table


def _natkey(s):
    return [int(t) if t.isdecimal() else t for t in re.split(r"(\d+)", str(s))]


def pin_ends(pins, n_units):
    """{(unit, body style, end): {pin numbers}}: where each pin connects. Pins that end on one spot are connected (KiCad
    and Altium join them there). A pin of unit 0 (common to all units) is in every unit. Pins with no end recorded (a
    fingerprint from before schema 4) are left out."""
    units = list(range(1, n_units + 1)) if n_units > 1 else [1]
    at = {}
    for num, p in pins.items():
        for x in p.get("inst") or [p]:
            e = x.get("end")
            if e is None:
                continue
            u = x.get("unit") or 0
            for uu in ([u] if u or n_units <= 1 else units):
                at.setdefault((uu, x.get("style") or 1, round(e[0], 4), round(e[1], 4)), set()).add(num)
    return at


def stacks(pins, n_units):
    """[[unit, body style, [pin numbers]]] for each end where pins of more than one number meet (stacked pins): they
    are connected, so the grouping is electrical (eid)."""
    return sorted(([k[0], k[1], sorted(v, key=_natkey)] for k, v in pin_ends(pins, n_units).items() if len(v) > 1),
                  key=lambda s: (s[0], s[1], _natkey(s[2][0]), len(s[2])))


_SCH_ART = {"4": "label", "6": "polyline", "7": "polygon", "8": "ellipse", "10": "round_rect", "11": "elliptical_arc",
            "12": "arc", "13": "line", "14": "rectangle", "5": "bezier", "30": "image", "28": "text_frame"}


def _sch_num(r, k):
    v = float(r.get(k) or 0) + float(r.get(k + "_FRAC") or 0) / 100000.0
    return qmm(v * SCH_MM)


def altium_symbol(entry):
    """One symbol from altium_lib.read_schlib -> the symbol part of a fingerprint, and its parameters."""
    recs = entry["records"]
    net = {int(r["OWNERINDEX"]): r.get("TEXT", "") for r in recs if r.get("RECORD") == "41" and r.get("NAME") == "HiddenNetName"
           and str(r.get("OWNERINDEX", "")).lstrip("-").isdigit()}
    pins, art, params, link, parts, modes = [], [], {}, None, 1, 1
    head = recs[0] if recs else {}
    own = {"designator": None, "comment": None, "description": head.get("COMPONENTDESCRIPTION"), "params": {}}
    try:
        parts = max(1, int(head.get("PARTCOUNT") or 1) - 1) if head.get("PARTCOUNT") else 1
        modes = max(1, int(head.get("DISPLAYMODECOUNT") or 1))
    except ValueError:
        pass
    for i, r in enumerate(recs):
        rec = r.get("RECORD")
        if rec == "2":
            hidden = bool(r["conglomerate"] & 0x04)
            d = {0: (1, 0), 1: (0, 1), 2: (-1, 0), 3: (0, -1)}[(r.get("orient") or 0) & 3]   # Altium's pin points away
            L = r.get("length") or 0                       # from the body; its end is the location plus the length
            pins.append((str(r["num"]), {
                "name": canon_pin_name(r["name"]), "raw": r["name"], "type": coarse_type(r["etype"]), "hidden": hidden,
                "net": net.get(i) if hidden and net.get(i) else None, "unit": max(0, r.get("part") or 0),
                "style": (r.get("mode") or 0) + 1, "shape": "-".join(str(s) for s in r.get("symbols") or ()) or "line",
                "at": [qmm(r["x"] * SCH_MM), qmm(r["y"] * SCH_MM)],
                "end": [qmm((r["x"] + L * d[0]) * SCH_MM), qmm((r["y"] + L * d[1]) * SCH_MM)], "orient": (r.get("orient") or 0) * 90,
                "len": qmm((r.get("length") or 0) * SCH_MM), "alt": []}))
        elif rec == "34" and own["designator"] is None:
            own["designator"] = r.get("TEXT", "")
        elif rec == "41" and r.get("NAME") == "Comment" and own["comment"] is None:
            own["comment"] = r.get("TEXT", "")
        elif rec == "41" and r.get("NAME") not in (None, "HiddenNetName", "Comment"):
            params[r["NAME"]] = r.get("TEXT", "")
            own["params"][str(r["NAME"])] = str(r.get("TEXT", ""))
        elif rec == "45" and str(r.get("MODELTYPE", "")).upper() == "PCBLIB" and (link is None or r.get("ISCURRENT") == "T"):
            link = r.get("MODELNAME")
        elif rec in _SCH_ART:
            pts = [[_sch_num(r, f"X{k}"), _sch_num(r, f"Y{k}")] for k in range(1, int(r.get("LOCATIONCOUNT") or 0) + 1)]
            if "LOCATION.X" in r or "CORNER.X" in r:
                pts += [[_sch_num(r, "LOCATION.X"), _sch_num(r, "LOCATION.Y")]]
            if "CORNER.X" in r:
                pts += [[_sch_num(r, "CORNER.X"), _sch_num(r, "CORNER.Y")]]
            art.append([_SCH_ART[rec], int(r.get("OWNERPARTID") or 0), int(r.get("OWNERPARTDISPLAYMODE") or 0), pts,
                        _sch_num(r, "RADIUS") if "RADIUS" in r else None, r.get("TEXT", ""), r.get("ISSOLID", ""),
                        r.get("LINEWIDTH", "")])
    if "Description" not in params and head.get("COMPONENTDESCRIPTION"):
        params["Description"] = head["COMPONENTDESCRIPTION"]
    table = _pin_table(pins, parts)
    # "file": what the .SchLib symbol says itself (designator prefix, comment, description, its parameters). A part's
    # identity comes from the plan, so these were never compared and an edit inside a released file went unseen.
    sym_d = {"name": entry["name"], "pins": table, "stacks": stacks(table, parts), "units": parts, "modes": modes, "art": sorted(art, key=json.dumps),
             "footprint_link": link or "", "file": dict(own, params=dict(sorted(own["params"].items())))}
    return sym_d, params


def schlib(path, name=None):
    _, entries = AL.read_schlib(path)
    return altium_symbol(_pick_named(entries, name, "symbol"))


def kicad_sym_file(path, name=None):
    """'Lib.kicad_sym' + a symbol name (default: the first) -> (symbol, properties), `extends` resolved in the file."""
    lib = sexpr.parse(Path(path).read_text(encoding="utf-8"))
    syms = {str(s[1]): s for s in sexpr.find(lib, "symbol")}
    if not syms:
        raise ValueError(f"{path}: no symbols")
    name = name or next(iter(syms))
    if name not in syms:
        raise ValueError(f"symbol {name!r} not in {path}")
    chain = [syms[name]]
    while sexpr.first(chain[-1], "extends") and len(chain) < 8:
        parent = str(sexpr.first(chain[-1], "extends")[1])
        if parent not in syms:
            sib = Path(path).with_name(f"{parent}.kicad_sym")    # KiCad 9 symdir: the parent in its own file
            if not sib.is_file():
                raise ValueError(f"{name} extends {parent}, which is not in {path}")
            syms.update({str(s[1]): s for s in sexpr.find(sexpr.parse(sib.read_text(encoding="utf-8")), "symbol")})
        chain.append(syms[parent])
    return kicad_symbol(chain)


# ---------------------------------------------------------------- the fingerprint
def build(part, symbol=None, land=None, art=None, model=None, params=None, tool="", footprint_ref=None, symbol_ref=None,
          extra=None):
    """Assemble a fingerprint. symbol: kicad_symbol / altium_symbol's first value; land, art, model: a footprint
    reader's three values; params: the part's fields (plan parameters, symbol properties)."""
    params = dict(params or {})
    fp = {"schema": SCHEMA, "part": part, "tool": tool, "identity": identity(params), "fields": other_fields(params),
          "symbol": symbol, "footprint": None, "model": model}
    if land is not None:
        fp["footprint"] = dict(land, art=art or {"silk": [], "fab": [], "text": [], "other": [], "edge": []})
        if footprint_ref:
            fp["footprint"]["name"] = footprint_ref
    if symbol is not None and symbol_ref:
        fp["symbol"] = dict(symbol, name=symbol_ref)
    if extra:
        fp.update(extra)
    fp["hashes"] = hashes(fp)
    return fp


def pin_pad_map(fp):
    """{pin number: number of pads with that number} (0 = a pin with no pad), and pad numbers no pin has."""
    sym, foot = fp.get("symbol"), fp.get("footprint")
    if not sym or not foot:
        return {}, []
    count = {}
    for p in foot["pads"]:
        count[p["num"]] = count.get(p["num"], 0) + 1
    pins = sym["pins"]
    return {n: count.get(n, 0) for n in sorted(pins)}, sorted(n for n in count if n and n not in pins)


def _pin_signals(p):
    """[name, type] of a pin, or the sorted distinct [name, type] of its copies when they differ."""
    sig = sorted({(c["name"], c["type"]) for c in p.get("inst") or [p]})
    return list(sig[0]) if len(sig) == 1 else [list(x) for x in sig]


def electrical(fp):
    sym, foot = fp.get("symbol"), fp.get("footprint")
    ident = {k: v for k, v in fp["identity"].items() if k not in ("value_unit", "value_rest")}   # change_diff compares those
    if ident.get("value_num") is not None:
        ident["value"] = None                  # the number is the value; 100nF and 0.1uF are one part
    pmap, orphans = pin_pad_map(fp)
    out = {"identity": {k: (str(v).strip().upper() if isinstance(v, str) else v) for k, v in ident.items()},
           "pins": {n: _pin_signals(p) for n, p in sorted((sym or {}).get("pins", {}).items())},
           "pads": sorted(p["num"] for p in (foot or {}).get("pads", [])), "pinmap": pmap, "orphan_pads": orphans}
    if (sym or {}).get("stacks"):                # pins that share an end are connected (left out when none do, so a
        out["stacks"] = sym["stacks"]            # symbol with no stacked pins keeps its schema 3 eid)
    if (foot or {}).get("copper"):               # copper besides the pads can join two of them (left out when there
        out["copper"] = foot["copper"]           # is none, so a footprint of pads only keeps its eid)
    return _with_kicad_pads(fp, out)


def geometry(fp):
    foot = fp.get("footprint")
    if not foot:
        return None
    out = {k: foot[k] for k in ("pads", "windows", "copper", "courtyard")}
    out["pads"] = [{k: v for k, v in p.items() if k not in PAD_TOOL_KEYS} for p in out["pads"]]
    return _with_kicad_land(fp, out)


# The .kicad_mod the KiCad publishers ship besides the .PcbLib (fp["kicad"]): eid and gid take it in only where it
# differs from the .PcbLib, so a library whose two files agree keeps the cross-tool hashes, and a disagreement is a change.
def kicad_shipped(fp):
    """-> (footprint, model) the KiCad publishers ship: fp["kicad"]'s when the item has a .kicad_mod, else the footprint
    half's."""
    k = fp.get("kicad")
    return (k.get("footprint"), k.get("model")) if k else (fp.get("footprint"), fp.get("model"))


def _with_kicad_pads(fp, out):
    kfoot = (fp.get("kicad") or {}).get("footprint")
    if kfoot and sorted(p["num"] for p in kfoot["pads"]) != out["pads"]:
        out["kicad_pads"] = sorted(p["num"] for p in kfoot["pads"])
    if kfoot and (kfoot.get("copper") or []) != (out.get("copper") or []):
        out["kicad_copper"] = kfoot.get("copper") or []
    return out


def _with_kicad_land(fp, out):
    kfoot = (fp.get("kicad") or {}).get("footprint")
    land = kfoot and geometry({"footprint": kfoot})     # the same reduction as the .PcbLib's land
    if land and land != out:
        out = dict(out, kicad=land)
    return out


def cosmetic(fp):
    sym, foot = fp.get("symbol") or {}, fp.get("footprint") or {}
    return {"fields": fp.get("fields"), "value": fp["identity"].get("value"),
            "names": {n: [p.get("raw"), p.get("shape"), p.get("at"), p.get("orient"), p.get("len")]
                      for n, p in sorted(sym.get("pins", {}).items())},
            "symbol_art": sym.get("art"), "symbol_name": sym.get("name"), "footprint_name": foot.get("name"),
            "art": foot.get("art")}


def hashes(fp):
    body = {k: v for k, v in fp.items() if k != "hashes"}
    return {"eid": digest(electrical(fp)), "gid": digest(geometry(fp)), "mid": digest(fp.get("model")),
            "cid": digest(cosmetic(fp)), "digest": digest(body)}


# ---------------------------------------------------------------- entry points
def _resolve(base, p):
    if not p:
        return None
    p = Path(p)
    return p if p.is_absolute() else Path(base) / p


def item_params(item):
    out = {p["name"]: str(p.get("value", "")) for p in item.get("parameters") or []}
    for k in item.get("cleared") or []:
        out.pop(k, None)
    for k in ("description", "comment"):
        if item.get(k):
            out.setdefault(k.capitalize(), item[k])
    return out


def kicad_mod_path(item, base="."):
    """The .kicad_mod the KiCad publishers ship for a plan item (release_check._kicad_mod's rule): footprint.kicad_mod,
    else <models>/KiCad/<footprint ref>.kicad_mod next to <models>/PcbLib. -> Path, or None when there is no such file."""
    half = item.get("footprint") or {}
    p = _resolve(base, half.get("kicad_mod"))
    if p and p.is_file():
        return p
    q = _resolve(base, kicad_mod_beside(half))
    return q if q and q.is_file() else None


def kicad_mod_beside(half):
    """The conventional .kicad_mod path (relative like the .PcbLib's) of a footprint half without a kicad_mod key."""
    if half.get("kicad_mod") or not half.get("file") or not half.get("ref"):
        return None
    f = Path(half["file"])
    try:
        stem = AL.file_stem(half["ref"])
    except ValueError:                         # a name Altium cannot store (a workspace footprint): no such file
        return None
    return (f.parent.parent / "KiCad" / f"{stem}.kicad_mod").as_posix()


def of_item(item, base="."):
    """A plan item -> its fingerprint: the .SchLib and .PcbLib it releases (the item's refs pick the entries), the
    .kicad_mod the KiCad publishers ship (fingerprint["kicad"]: its footprint and 3D model; the footprint half itself
    when there is no .PcbLib), its parameters, description and comment. A missing file leaves that half empty (None)."""
    sym = land = art = model = None
    notes = []
    sf = _resolve(base, (item.get("symbol") or {}).get("file"))
    ff = _resolve(base, (item.get("footprint") or {}).get("file"))
    if sf and sf.is_file():
        try:
            _, entries = AL.read_schlib(sf)
            ref = (item.get("symbol") or {}).get("ref")
            e = next((x for x in entries if x["name"] == ref), entries[0] if entries else None)
            if e:
                sym, _ = altium_symbol(e)
        except (ValueError, OSError) as ex:
            notes.append(f"symbol unreadable: {ex}")
    if ff and ff.is_file():
        try:
            entries = AL.read_pcblib(ff)
            ref = (item.get("footprint") or {}).get("ref")
            e = next((x for x in entries if x["name"] == ref), entries[0] if entries else None)
            if e:
                land, art, model = altium_footprint(e)
        except (ValueError, OSError) as ex:
            notes.append(f"footprint unreadable: {ex}")
    extra, fref = {}, (item.get("footprint") or {}).get("ref")
    kf = kicad_mod_path(item, base)
    if kf:                                     # what kicad-export, kicad-pcm and kicad-dblib --export ship
        try:
            kl, ka, km = kicad_footprint(kf.read_text(encoding="utf-8"))
            if ff is None:                     # a part with no .PcbLib at all: the .kicad_mod is its footprint
                land, art, model = kl, ka, km  # (a .PcbLib gone missing stays "footprint removed")
            else:
                extra["kicad"] = {"footprint": dict(kl, art=ka, name=fref or kl.get("name") or ""), "model": km}
        except (ValueError, OSError, IndexError, TypeError, KeyError, UnicodeDecodeError) as ex:
            notes.append(f"KiCad footprint unreadable: {ex}")
            # never the .PcbLib in its place: what the KiCad publishers would ship is a file that does not load
            extra["kicad"] = {"footprint": None, "model": None, "unreadable": f"{kf.name}: {type(ex).__name__}: {ex}"[:300]}
    if notes:
        extra["notes"] = notes
    fp = build(item.get("name") or "", sym, land, art, model, item_params(item), "altium",
               footprint_ref=fref, symbol_ref=(item.get("symbol") or {}).get("ref"), extra=extra or None)
    return fp


def of_kicad(symbol=None, kicad_mod=None, params=None, part=None, footprint_ref=None):
    """A KiCad symbol (node / chain / None) and footprint (.kicad_mod text / tree / None) -> fingerprint. The symbol's
    properties are the fields unless params is given."""
    sym, props = kicad_symbol(symbol) if symbol is not None else (None, {})
    land = art = model = None
    if kicad_mod is not None:
        land, art, model = kicad_footprint(kicad_mod)
    fields = dict(props if params is None else params)
    for k in ("Reference", "Footprint", "Datasheet", "ki_keywords", "ki_fp_filters", "ki_description", "ki_locked"):
        if params is None and k not in ("Datasheet",):
            fields.pop(k, None)
    return build(part or (sym or {}).get("name") or (land or {}).get("name") or "", sym, land, art, model, fields, "kicad",
                 footprint_ref=footprint_ref)


def spec_file(spec):
    """'X.PcbLib[:Name]', 'X.SchLib[:Name]', 'X.kicad_mod', 'Lib.kicad_sym[:Name]' -> (Path, Name or None); None when
    spec names no library file. The file ends at the first library extension, so a drive letter (C:\\lib\\X.SchLib,
    C:/lib/X.SchLib:Name) is part of the path, not a :Name."""
    m = re.match(r"(.+?\.(?:PcbLib|SchLib|kicad_mod|kicad_sym))(?::(.+))?$", str(spec), re.I)
    return (Path(m.group(1)), m.group(2)) if m else None


def of_files(*paths, part=None, params=None):
    """Any mix of 'X.PcbLib[:Name]', 'X.SchLib[:Name]', 'X.kicad_mod', 'Lib.kicad_sym[:Name]' -> one fingerprint."""
    sym = land = art = model = None
    props, tool = {}, set()
    for spec in paths:
        f = spec_file(spec)
        if not f:
            raise ValueError(f"{spec}: give a .PcbLib, .SchLib, .kicad_mod or .kicad_sym (optionally :NAME)")
        path, name = f
        if not path.is_file():
            raise FileNotFoundError(f"{path}: no such file")
        ext = path.suffix.lower()
        if ext == ".pcblib":
            land, art, model = pcblib(path, name); tool.add("altium")
        elif ext == ".schlib":
            sym, props = schlib(path, name); tool.add("altium")
        elif ext == ".kicad_mod":
            land, art, model = kicad_footprint(path.read_text(encoding="utf-8")); tool.add("kicad")
        else:
            sym, props = kicad_sym_file(path, name); tool.add("kicad")
            for k in ("Reference", "Footprint", "ki_keywords", "ki_fp_filters", "ki_description", "ki_locked"):
                props.pop(k, None)
    return build(part or (sym or {}).get("name") or (land or {}).get("name") or "", sym, land, art, model,
                 props if params is None else params, "+".join(sorted(tool)))
