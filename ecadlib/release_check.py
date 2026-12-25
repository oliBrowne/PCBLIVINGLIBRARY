"""Check every part of an altium365 plan before it goes to Altium 365; hold back what fails.

    python3 -m ecadlib.release_check out/librarian/plan.json [--allow PART ...] [--unallow PART ...] [-o REPORT_STEM]

Rules, per plan item:
  files     the .SchLib and .PcbLib exist and read back with altium_lib's reader (cannot be overridden)
  pins      every symbol pin has a pad with the same number and every pad a pin; unnumbered, NPTH and
            mounting pads (MP, MH, SH, MTG, ...) are allowed without a pin
  footprint footprint_check and the rule book (footprint_rules, docs/footprint-rulebook.md) on the item's .kicad_mod:
            every footprint_check error fails, and rule-book errors in FR.RELEASE_HOLDS (name, layers, type, annular
            ring, thermal vias, silkscreen text size / over pads, also on the PcbLib); a reversed diode / LED / polarized-capacitor pin map fails for every part. Parts taken from the official KiCad
            library are held only for overlapping pads, a missing courtyard and a missing pin 1 (their other
            findings are reported as warnings). Without a .kicad_mod the same three are checked on the PcbLib.
            Overlapping pads whose symbol pins share a name (USB-C A1/B12 = GND) are stacked on purpose: a warning.
            A PcbLib with no .Designator on the Top / Bottom Overlay (no reference on silk) is a warning.
            A chip land (R_0402_1005Metric ...) of another size than the MPN encodes (RC0603FR-07: 0603,
            stdparts.mpn_size) fails: the BOM's footprint and its part number name two sizes.
  height    a 3D height is present and inside the plausible range for the package family (HEIGHTS); a note to check
            (a warning) unless `[release] height = "hold"`, since a height never changes the circuit
  fields    Manufacturer, Manufacturer Part Number, a datasheet link and Description are filled in
  parity    the .kicad_mod and the .PcbLib / .SchLib read back the same (ecadlib.parity: pads, drills, paste, courtyard,
            3D, pin -> pad); `[release] parity = "warn"` reports instead of holding, "off" skips it
  verify    the item carries `verify` notes: a person has to look first (a datasheet-reader footprint, an EasyEDA
            conversion, a pinout from a family table, a KiCad symbol or footprint picked by a near name)
Failing items get status `held` and `hold_reasons`; others `ready`. `--allow PART --reason "why"` records an override in the
item (`allow.failures` = the failures it covers) and, with who / when / why, in the library's ledger; an allowed item
is `ready` while its failures stay within that list and the ledger has that record (an `allow` block written into
plan.json by hand does not count). altium365 push releases only `ready` items, and every publisher (altium365 push, dblib-sync /
altium-pkg, kicad-export) runs this check again on the files it sends (publish_problems), so a plan that says
`ready` without a check, or a file changed after one, is held there too. Exit code 0 when nothing is held, 2 otherwise."""
import argparse, datetime, json, re, sys, unicodedata
from pathlib import Path

from . import altium_lib as AL, footprint_check as FC, footprint_rules as FR
from . import holds as HL, sheetsafe as SS
from .cliutil import part_cmd
from .fsutil import write_text_atomic
from .holds import CHANGE_HOLD     # "change control:": a held change no release check or --allow clears (`part approve`)

# plausible overall height (mm) per package family: first regex (on footprint name) that matches wins
HEIGHTS = [
    (r"^LED_(0201|0402|0603|0805|1206)", 0.2, 1.4), (r"(^|[_-])01005(?!\d)", 0.1, 0.3), (r"(^|[_-])0201(?!\d)", 0.15, 0.45), (r"(^|[_-])0402(?!\d)", 0.2, 0.8),
    (r"(^|[_-])0603(?!\d)", 0.3, 1.1), (r"(^|[_-])0805(?!\d)", 0.35, 1.6), (r"(^|[_-])1206(?!\d)", 0.4, 2.0),
    (r"(^|[_-])(1210|1812|2010|2512)(?!\d)", 0.4, 3.0), (r"^CP_EIA", 0.8, 3.5),
    (r"^SOT-223", 1.4, 1.95), (r"^SOT-23", 0.8, 1.45), (r"^SOT-89", 1.3, 1.7), (r"^SOT-?(323|363|353|563|666)", 0.45, 1.1),
    (r"^(D_)?SOD-?(123|323|523|923)", 0.4, 1.4), (r"^(D_)?(SMA|SMB|SMC)\b", 1.9, 2.7),
    (r"^(TSSOP|MSOP|VSSOP|HTSSOP|TSOP)", 0.75, 1.25), (r"^SSOP", 1.2, 2.05), (r"^QSOP", 1.35, 1.75),
    (r"^(SOIC|SOP|SO)-\d+W?_((?:[5-9]|1\d)(?:\.\d+)?x|L[\d.]+-W(?:[5-9]|1\d))|^SOIC-\d+W", 1.2, 3.1),   # body 5 mm+ wide (MS-013 2.65)
    (r"^(SOIC|SOP|SO-)", 1.2, 1.85),
    (r"(QFN|DFN|[^S]SON|^SON|WSON|USON)", 0.3, 1.05), (r"^LQFP", 1.35, 1.7), (r"^TQFP", 1.0, 1.25), (r"QFP", 1.0, 4.1),
    (r"BGA", 0.4, 2.6), (r"^Crystal_SMD_(1612|2016|2520|3225|5032)", 0.35, 1.4), (r"^Crystal_SMD_HC49", 3.0, 5.0),
    (r"^USB_C_Receptacle", 2.0, 3.6), (r"^JST_SH", 1.8, 3.5), (r"^PinHeader_.*P1\.27mm", 2.0, 9.0),
    (r"^PinHeader_.*P2\.54mm", 2.5, 12.0), (r"^(ESP32|RF_Module)", 1.5, 4.0), (r"^LED_", 0.2, 6.0),
]
GENERIC_HEIGHT = (0.05, 30.0)
MECH_PAD = re.compile(r"(MP|MH|SH|MTG|MOUNT|MECH|NPTH|H)\d*", re.I)
REQUIRED = ["Manufacturer", "Manufacturer Part Number"]
UNFIXABLE = ("files",)                         # rules --allow cannot override


# A half that an ecadlib of 23 November to 15 December 2026 built from the shared store of checked parts, and a part it
# released because a store record agreed with it (store_check). No release had the store and it is gone, so nothing can
# check whether that record was withdrawn: such a part of an old plan waits for a person (store_holds)
STORE_SOURCE = re.compile(r"store:[0-9a-f]{32}@r\d+")
STORE_GONE = ("this part came from the shared store, which ecadlib no longer has (removed on 2026-12-15), so nothing can "
              "check whether its record was withdrawn: build it again (`ecadlib librarian BOM --refresh PART`) or check it "
              "against the datasheet and release it yourself")
STORE_LIFTED = ("this part was released because a shared store record agreed with it, and ecadlib no longer has the "
                "shared store (removed on 2026-12-15): the holds it lifted are back; build it again or check it against "
                "the datasheet and release it yourself")


def _built_from(item, half):
    """The source of a plan item's half; for one built from a store record, what that record was made from, when the
    item's `store` block names it (kicad:Lib:Name, standard:..., easyeda:C123)."""
    src, store = item.get("source"), item.get("store")
    s = str((src if isinstance(src, dict) else {}).get(half) or "")
    made = store.get(half) if isinstance(store, dict) else None
    return made if STORE_SOURCE.fullmatch(s) and isinstance(made, str) and made else s


def store_holds(item):
    """The `verify` notes of a part that owes the removed store: [] for any other part. The texts never change, so a
    person's --allow keeps covering them."""
    src, out, sc = item.get("source"), [], item.get("store_check")
    if isinstance(src, dict) and any(STORE_SOURCE.fullmatch(str(src.get(h) or "")) for h in ("symbol", "footprint")):
        out.append(STORE_GONE)
    if isinstance(sc, dict) and sc.get("result") == "agreed" and sc.get("lifted") and not sc.get("revoked"):
        out += [str(v) for v in (sc["lifted"] if isinstance(sc["lifted"], list) else [sc["lifted"]])] + [STORE_LIFTED]
    return out


def chip_size_problem(item):
    """R-BF-1: the built chip land's size vs the size the MPN encodes (stdparts.mpn_size) -> a message, or None.
    The land is the one the footprint source names (standard / kicad / local: ...R_0402_1005Metric); a land read from
    the part's own datasheet or EasyEDA page has no size in its name and is not compared, but for a fuse's land read
    from its datasheet with the generic two-pin symbol in place of a pin list (librarian.two_pad_symbol): nothing but
    the read and the PDF's own printed land numbers stands behind it, so a size or a leaded mount its part number
    encodes holds it, as it cannot be compared (review 2026-12-07: 0468003.NR, a 1206, and MF-R300, a radial PTC,
    were released on a read's land of another size or mount)."""
    from . import stdparts as SP
    par = {p.get("name"): p.get("value", "") for p in item.get("parameters") or [] if isinstance(p, dict)}
    mpn = str(par.get("Manufacturer Part Number") or "")
    kind, size = SP.mpn_size(mpn, str(par.get("Manufacturer") or ""))   # (a rule of another maker than the part's is
    tht = not size and SP.mpn_mount(mpn, str(par.get("Manufacturer") or ""))   # not used: round 2 of the 2026-11-23
    if not size and not tht:                                                    # review)
        return None
    src, sym = _built_from(item, "footprint"), _built_from(item, "symbol")
    if src.split(":")[0] == "datasheet" and sym in ("standard:Fuse", "standard:Polyfuse"):
        if tht:
            return (f"mount: MPN {mpn} is a through-hole (leaded) part but its footprint was built from the datasheet read "
                    f"as two SMD pads (with the generic {sym.split(':')[-1]} symbol): the read and the part number "
                    "disagree; check the datasheet and the BOM line")
        return (f"chip size: MPN {mpn} is a {size} {kind or 'part'} but its footprint was built from the datasheet read "
                f"(with the generic {sym.split(':')[-1]} symbol), which names no size to compare it with: check the land "
                f"against a {size} before releasing the part")
    if src.split(":")[0] in ("datasheet", "easyeda", "store"):   # the part's own land: a URL / an LCSC number, no size
        return None
    fp = item.get("footprint") or {}
    names = [src.split(":")[-1]] if src else [str(fp.get("kicad") or ""), str(fp.get("ref") or "")]
    for n in names:                   # any chip land name: R_0402_1005Metric, a local R0402 / CAP_0402 / RESC1005X40N
        code = _land_size(n, kind)
        if code and tht:              # a leaded-only series on a chip land (Bourns MF-R300 on an 1812 land)
            return (f"mount: MPN {mpn} is a through-hole (leaded) part but the footprint is {n}, a {code} chip land: the "
                    "BOM's footprint and its part number disagree; fix the BOM line")
        if code:
            if code != size:
                return (f"chip size: MPN {mpn} is a {size} {kind or 'part'} but the footprint is {n} ({code}): "
                        "the BOM's footprint and its part number name two sizes; fix the BOM line")
            return None
    return None


VALUE_UNIT = {"R": ("R", "resistor"), "C": ("F", "capacitor"), "L": ("H", "inductor")}
FOREIGN_UNITS = {"R": ("F", "H"), "C": ("H", "R"), "L": ("F",)}   # an inductor's folder holds beads too: '600R@100MHz'
UNIT_WORD = {"R": "a resistance", "F": "a capacitance", "H": "an inductance"}


def value_kind_problem(item, rules=None):
    """#27: the Value written in another passive type's unit (a resistor with Value '100nF', a capacitor with '10kΩ')
    -> a message, or None. The type is the part's folder (Components/Resistors ...) and the kind its MPN encodes
    (stdparts.mpn_size: RC0603FR-07.. is a resistor). Only a stated unit is compared: a bare '10k' or '100n' is not,
    and neither are the MPN's value digits."""
    from . import rules as RU, stdparts as SP
    from .kicad_index import parse_value
    par = {p.get("name"): p.get("value", "") for p in item.get("parameters") or [] if isinstance(p, dict)}
    rules = rules or {}
    value = str(par.get(RU.canonical_param("Value", rules) if rules else "Value", par.get("Value", "")) or "").strip()
    if not value:
        return None
    try:
        _, unit = parse_value(value, with_unit=True)
    except (TypeError, ValueError):
        return None
    if unit not in UNIT_WORD:
        return None
    mpn = str(par.get(RU.canonical_param("Manufacturer Part Number", rules) if rules else "Manufacturer Part Number",
                      par.get("Manufacturer Part Number", "")) or "")
    cat = str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1]
    kinds = [(k, f"its folder is {cat}") for k in [{"Resistors": "R", "Capacitors": "C", "Inductors": "L"}.get(cat)] if k]
    mk = SP.mpn_size(mpn, str(par.get(RU.canonical_param("Manufacturer", rules) if rules else "Manufacturer",
                                      par.get("Manufacturer", "")) or ""))[0]
    if mk in VALUE_UNIT:
        kinds.append((mk, f"its MPN {mpn} is a {VALUE_UNIT[mk][1]}'s"))
    for k, why in kinds:
        if unit in FOREIGN_UNITS[k]:
            return (f"Value {value!r} is {UNIT_WORD[unit]}, but the part is a {VALUE_UNIT[k][1]} ({why}): the BOM's "
                    "value and its part do not match; fix the BOM line")
    return None


def value_number_problem(item, rules=None):
    """A generic resistor or capacitor (folder Components/Resistors or /Capacitors) is its value: a Value with no digit
    in it ('see note', 'Resistor', a KiCad 'R' left as it was) or a spreadsheet formula ('=SUM(A1)') gives a placed
    part that says nothing about which resistor it is -> a message, or None. A blank Value or a 'TBD' is
    value_link_empty's. Inductors are left out: a ferrite bead's Value is often its kind ('FerriteBead')."""
    from . import rules as RU, sheetsafe as SS
    par = {p.get("name"): p.get("value", "") for p in item.get("parameters") or [] if isinstance(p, dict)}
    value = str(par.get(RU.canonical_param("Value", rules) if rules else "Value", par.get("Value", "")) or "").strip()
    cat = str(item.get("folder") or "").rstrip("/").rsplit("/", 1)[-1]
    word = {"Resistors": "resistance", "Capacitors": "capacitance"}.get(cat)
    if not value or not word or not _filled(value):
        return None
    if SS.cell(value) != value:                       # =SUM(..), +.., @..: what a spreadsheet runs
        return f"Value {value[:40]!r} starts like a spreadsheet formula, not a {word}: fix the BOM cell"
    if word == "resistance" and re.fullmatch(r"(?i)(0\s*(r|ohm|Ω)\s*)?(jumper|bridge|link|wire)", value):
        return None                                   # a 0 ohm jumper says what it is
    words = _value_tokens(value, word)
    if re.fullmatch(NOT_FITTED, value) or (words and all(re.fullmatch(NOT_FITTED, t) for t in words)):   # 'NC 0603'
        return (f"Value {value!r} says the part is not fitted, but the library part still needs its {word}: write the "
                "value in the BOM and mark the line DNP in its own column")
    if not re.search(r"\d", value):
        return f"Value {value[:40]!r} has no number, so it names no {word}: write the value in the BOM"
    if not words:
        return (f"Value {value[:40]!r} holds only a rating, tolerance or size, no {word}: write the value in the BOM "
                "(the rating can stay beside it)")
    return None


NOT_FITTED = r"(?i)dnp|dnf|dni|nc|n\.?c\.?|np|no ?pop|not fitted"
RATING = re.compile(r"(?i)(?<![\d.])[±+-]?\s*\d+(?:\.\d+)?\s*%|±\s*\S+|\b\d+\s*/\s*\d+\s*W\b|"
                    r"(?<![\d.])1\s*/\s*(?:2|3|4|8|10|16|20)(?![\d.])|"            # a wattage with its W left off
                    r"(?<![\d.,])\d+(?:[.,]\d+)?\s*(?:m?W|k?V(?:DC|AC)?|m?A|ppm(?:/K|/°C)?)(?![A-Za-z0-9])|"
                    r"(?<![\d.,A-Za-z])\d+[VW]\d(?![A-Za-z0-9])|"                    # RKM voltage: 6V3, 2V5
                    r"\b(?:X[5-8][RSTPUV]|C0G|NP0|NPO|COG|Y5V|Z5U|AEC-?Q\d+|SMD|SMT|THT|RoHS)\b")
# E96 (which holds E12 / E24's 10, 12, 15 ... as 100, 120, 150 ...): a resistor chip code that is also a resistance in
# these series ('1210' = 1.21 kOhm) is read as the value, any other ('1206', '2512') as the size
E96 = {int(x) for x in """100 102 105 107 110 113 115 118 121 124 127 130 133 137 140 143 147 150 154 158 162 165 169 174
178 182 187 191 196 200 205 210 215 221 226 232 237 243 249 255 261 267 274 280 287 294 301 309 316 324 332 340 348 357
365 374 383 392 402 412 422 432 442 453 464 475 487 499 511 523 536 549 562 576 590 604 619 634 649 665 681 698 715 732
750 768 787 806 825 845 866 887 909 931 953 976""".split()}
E24 = {10, 11, 12, 13, 15, 16, 18, 20, 22, 24, 27, 30, 33, 36, 39, 43, 47, 51, 56, 62, 68, 75, 82, 91}


def _chip_code(token, word):
    """True when a token left in a Value cell is a chip size (0603, 1206 ...), not a value. For a resistor, a size
    that is also a series resistance ('1210') counts as the value."""
    from . import stdparts as SP
    t = token.strip(" -+.,")
    if t not in SP.IMPERIAL:
        return False
    if word != "resistance" or t.startswith("0"):
        return True
    sig = t.rstrip("0")
    return not (len(sig) <= 3 and (int(sig.ljust(3, "0")) in E96 or (len(sig) <= 2 and int(sig.ljust(2, "0")) in E24)))


def _names_value(value, word):
    """True when a resistor's / capacitor's Value cell holds something besides a rating, tolerance, dielectric or chip
    size: its value ('10k 1%', '100nF/50V', '4k7', '104') or its part number (a BOM whose Value is the MPN,
    GRM188R71H104KA93D). False for '50V', 'X7R', '1%', '1/10W', '0603', 'AEC-Q200', '50V,X7R,0603', '6V3': the rating
    column pasted into Value. word ('resistance' / 'capacitance'): a resistor's '1210' is 1.21 kOhm (_chip_code)."""
    return bool(_value_tokens(value, word))


def _value_tokens(value, word):
    """The words of a Value cell left once ratings, tolerances, dielectrics and chip sizes are taken out."""
    text = re.sub(r",(?=\s*\d+(?:\.\d+)?\s*%)", " ", unicodedata.normalize("NFKC", value))   # '10,1%': 10 and 1 %
    left = [t for t in re.split(r"[\s/_;]+|,(?!\d)", RATING.sub(" ", text)) if t.strip(" -+.,")]
    left = [p for t in left for p in (t.split("-") if re.fullmatch(r"[\d-]+", t) else [t])]   # '1206-0603'
    return [t for t in left if t.strip(" -+.,") and not _chip_code(t, word)]


def _land_size(name, kind=None):
    """The imperial chip size a land name gives, or None. KiCad's IMP_METMetric names (C_2220_5650Metric,
    L_1206_3216Metric_Pad1.22x1.90mm_HandSolder) name their imperial size first; KiCad's own metric codes are not
    always the table's (5650 for 2220, 5664 for 2225) and a pad size can read as a body, so stdparts.chip_size answers
    'conflict:...' for them. A conflict is no size read (R-FX17-2), never a size to compare. kind: what the part is, for a
    BOM cell that lost its leading zero (stdparts.other_size_name)."""
    from . import stdparts as SP
    m = re.match(r"[A-Za-z]+_(\d{4,5})_(\d{4,5})Metric(?![0-9A-Za-z])", name or "")
    if m and m.group(1) in SP.IMPERIAL and SP.METRIC.get(m.group(2), m.group(1)) == m.group(1):
        return m.group(1)
    code = SP.chip_size(name, strict=True, kind=kind)                                        # (R-B2-3)
    return None if not code or "conflict:" in code else code


def height_range(fp_name):
    """(lo, hi, family regex or None) for a footprint name. A standard-table package's own height_max (the height its
    body is built at) always sits inside the band: the family band is widened to it, never narrowed."""
    lo, hi, fam = next(((lo, hi, rx) for rx, lo, hi in HEIGHTS if re.search(rx, fp_name or "", re.I)), (*GENERIC_HEIGHT, None))
    std = _table_height(fp_name)
    return (min(lo, std), max(hi, std), fam) if std else (lo, hi, fam)


def _table_height(fp_name):
    """The standard table's height_max (mm, the largest value) for a footprint name (`Lib:` prefix and a land variant
    such as _ThermalVias allowed), or None."""
    from . import stdparts as SP
    from .footprint_gen import dim
    name = str(fp_name or "").split(":")[-1]
    try:
        pk = SP.packages()
    except (OSError, ValueError, KeyError):
        return None
    rec = pk.get(name) or pk.get(re.sub(r"_+$", "", SP.LAND_VARIANT.sub("", name).replace("__", "_")))
    hm = (rec or {}).get("height_max")
    if not hm:
        return None
    try:
        return float(dim(hm)[2]) if isinstance(hm, dict) else float(hm)
    except (TypeError, ValueError, KeyError, IndexError):
        return None


def _package_height(item, fp_name):
    """(height, label) from kicad_import.package_default_height for a standard chip size / small package, or None."""
    from .kicad_import import package_default_height
    cat = str(item.get("folder") or "").split("/")[-1]
    kind = {"Resistors": "R", "Capacitors": "C"}.get(cat)
    names = [item["footprint"].get("kicad"), item["footprint"].get("ref"), fp_name, item.get("description"), item.get("name")]
    return package_default_height(names, kind)


def _mil(s):
    m = re.match(r"\s*(-?[\d.]+)\s*mil", str(s or ""))
    return float(m.group(1)) * 0.0254 if m else None


def _path(base, p):
    return (Path(base) / p) if p and not Path(p).is_absolute() else (Path(p) if p else None)


def _kicad_mod(item, base, fp_file):
    p = _path(base, item["footprint"].get("kicad_mod"))
    if p and p.exists():
        return p
    if fp_file:                                # <models>/KiCad/<name>.kicad_mod next to <models>/PcbLib
        q = fp_file.parent.parent / "KiCad" / f"{AL.file_stem(item['footprint']['ref'])}.kicad_mod"
        return q if q.exists() else None
    return None


def _pad_rects(pads):
    """(designator, x, y, w, h, odd angle, corner radius) in mm: round pads (Altium shape 1) have round ends, rounded
    rectangles (9) a corner of corner % of half the short side."""
    out = []
    for r in pads:
        w, h = AL.to_mm(r["w"]), AL.to_mm(r["h"])
        rot = round(float(r["rot"] or 0), 1) % 180.0   # 89.99999 / 180.00001 from a double are 90 / 180, not odd
        if abs(rot - 90.0) < 0.05:                     # angles: the overlap test below skipped such pads entirely
            w, h = h, w
        rad = min(w, h) / 2 * (1.0 if r["shape"] == AL.SHAPE["round"] else
                                (r["corner"] or 0) / 100 if r["shape"] == AL.SHAPE["roundrect"] else 0.0)
        out.append((r["designator"], AL.to_mm(r["x"]), AL.to_mm(r["y"]), w, h, min(rot % 90.0, 90.0 - rot % 90.0) > 0.05, rad))
    return out


OVERLAP = re.compile(r"pads (\S+) and (\S+) overlap")


def _same_net(msg, pin_names):
    """True when an overlap message names two pads whose symbol pins share a name (e.g. USB-C A1/B12 = GND):
    such pads are stacked on purpose and are connected anyway."""
    m = OVERLAP.search(msg)
    if not m:
        return False
    a, b = (pin_names.get(n, "").strip() for n in m.groups())
    return bool(a) and a == b and a not in ("~", m.group(1), m.group(2))


def _pcblib_minimal(fp, pin_names=None, courtyard=AL.MECH15, pin1=None):
    """Overlap, courtyard and pin 1 from the PcbLib records (used when there is no .kicad_mod)."""
    fails, warns, pads = [], [], [r for r in fp["records"] if r["type"] == "pad"]
    rects = _pad_rects([p for p in pads if p["hole"] == 0 or p["plated"]])
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            if a[0] and a[0] == b[0] or a[5] or b[5]:
                continue
            gap = FC._rect_gap(*({"x": q[1], "y": q[2], "w": q[3], "h": q[4], "r": q[6]} for q in (a, b)))
            if gap < -0.005:                       # round ends and corners: boxes meeting at a corner don't touch
                msg = f"pads {a[0]} and {b[0]} overlap"
                (warns if _same_net(msg, pin_names or {}) else fails).append(msg)
    if not any(r["layer"] == courtyard for r in fp["records"] if r["type"] in ("track", "arc", "region")):
        fails.append(f"no courtyard (Mechanical {courtyard - 56})")
    if not _has_pin1({p["designator"] for p in pads}, pin1):
        fails.append("no pin 1 pad")
    return fails, warns


def _has_pin1(nums, pin1=None):
    """A pad named as pin 1 by the rules ([footprint] pin1), or, with the default names, a connector's first lettered
    contact (C1 of a SIM socket: footprint_adv.pin_one)."""
    from .footprint_adv import no_pin_one_needed, pin_one
    if set(pin1 or ("1", "A1")) & set(nums):
        return True
    return list(pin1 or ("1", "A1")) == ["1", "A1"] and (pin_one(nums) is not None or no_pin_one_needed(nums))


def _named_contacts(nums, pin_names):
    """A connector from KiCad's own library whose contacts are named, not numbered (a 3.5 mm jack's T, TN, S; a 6-pin USB-C's
    A5, A9, A12, B5 ...): it has no pad 1 to find, and the symbol's pins are the same names, pad for pad. The pins rule above
    already holds a symbol and a footprint that do not match, so only an exact match with at least one lettered name passes
    here. A footprint with a numbered pad (a part whose pin 1 is missing, EP beside 2, 3, 4) and a pad the symbol lacks
    still hold."""
    from .footprint_adv import MOUNT
    pads = {str(n) for n in nums if n and not MOUNT.fullmatch(str(n))}
    pins = {str(n) for n in (pin_names or {}) if n and not MOUNT.fullmatch(str(n))}
    return bool(pads) and pads == pins and not any(n.isdigit() for n in pads)


EMPTY_VALUE = re.compile(r"~|-+|\?+|n/?a|none|null|tbd|tba|tbc", re.I)


def _filled(v):
    """A required field holds a value: not blank and not a stand-in for none (KiCad's "~" for no datasheet, "N/A",
    "TBD", "-"), which a BOM-only plan (`altium365 plan`) or a hand edit carries over as it is."""
    v = str(v if v is not None else "").strip()
    return bool(v) and not EMPTY_VALUE.fullmatch(v)


_LCSC_FIELDS = {"lcsc", "lcsc part", "lcsc part number", "lcsc part #", "lcsc#", "jlcpcb part", "jlcpcb part #"}


def _supplier_number(par, field, rules):
    """A required LCSC field (a house name `init` learned from a KiCad library) is filled when the part carries the LCSC
    number as `LCSC Part` or as `Supplier Part Number N` with `Supplier N` = LCSC, as the librarian writes it."""
    from . import rules as RU
    if str(RU.canonical_param(field, rules)).strip().casefold() not in _LCSC_FIELDS:
        return False
    if str(par.get("LCSC Part", "")).strip():
        return True
    return any(str(v).strip() and str(par.get("Supplier " + k[len("Supplier Part Number "):], "")).strip().casefold()
               in ("lcsc", "jlcpcb") for k, v in par.items() if k.startswith("Supplier Part Number "))


# The librarian's doubtful-source notes, each about the half (None: either) it took from the source it names:
# (half, source prefix, the note; group 1 = what the source gave). A note holds the part until a person releases it,
# or picks another symbol or footprint for that half (ecadlib resolve, the review queue's Pick: clear_doubts). ecadlib
# up to 0.3 wrote them to librarian.review only (a note, not a hold), and a part an older version finished keeps them
# there, so those count too, while that half still comes from that kind of source.
DOUBTS = (("symbol", "kicad:", re.compile(r"symbol (\S+) matched by .*check")),
          ("footprint", "kicad:", re.compile(r"footprint (\S+) chosen by (?:shortest|footprint named)")),
          (None, "easyeda:", re.compile(r"EasyEDA (\S+) conversion: ")),
          ("symbol", "standard:", re.compile(r"symbol pinout (\S+) from the .+ family table")),
          # librarian.package_unconfirmed: the land the BOM named, built with nothing else to confirm it (its source
          # whole, so the note goes once a person picks another footprint)
          ("footprint", "", re.compile(r"package: only this BOM says which package .+? has \(its .+; land built: (.+?)\) and ")),
          ("footprint", "", re.compile(r"package: KiCad's symbol \S+ names the footprint .+ \(land built: (.+?)\): ")),
          ("footprint", "", re.compile(r"package: the part search's listing of .+? says .+, which is not the land built \((.+?)\): compare")))


def _doubt(note):
    """A doubtful-source note -> (the halves it is about, the source prefix, what that source gave); else None."""
    for half, prefix, rx in DOUBTS:
        m = rx.match(str(note))
        if m:
            return ([half] if half else ["symbol", "footprint"]), prefix, m.group(1)
    return None


def doubts(item):
    """The `verify` notes that hold the item: its own, plus the doubtful-source notes an older ecadlib left in
    librarian.review (DOUBTS) while that half still comes from that kind of source, plus store_holds."""
    src, out = item.get("source") or {}, [str(v) for v in item.get("verify") or []]
    for r in (item.get("librarian") or {}).get("review") or []:
        d = _doubt(r)
        if d and str(r) not in out and any(str(src.get(h) or "").startswith(d[1]) for h in d[0]):
            out.append(str(r))
    return out + [v for v in store_holds(item) if v not in out]


_RECORD = {}                                 # {librarian_state.json path: ((mtime, size), state)}


def recorded_build(name, base="."):
    """This part's entry in the build record (librarian_state.json beside the plan); {} when there is none or it cannot
    be read. Only to look at: the entry is kept for the next call."""
    f = Path(base) / "librarian_state.json"
    try:
        st = f.stat()
        key = (st.st_mtime_ns, st.st_size)
        if (_RECORD.get(str(f)) or (None,))[0] != key:
            import json
            _RECORD.clear()                           # one folder at a time: no growth over a long-lived server
            _RECORD[str(f)] = (key, json.loads(f.read_text(encoding="utf-8")))
        rec = _RECORD[str(f)][1].get(name)
    except (OSError, ValueError, AttributeError):
        return {}
    return rec if isinstance(rec, dict) else {}


def recorded_holds(item, base="."):
    """The `verify` holds the build record (librarian_state.json beside the plan) has for this part and the plan item
    has lost. The librarian writes every hold to both files, and a person's pick (ecadlib resolve) clears both, so a
    hold in the record alone was taken out of plan.json by hand: it holds the part all the same. [] when the folder
    has no build record or it cannot be read."""
    have = {str(v) for v in item.get("verify") or []}
    return [str(v) for v in recorded_build(item.get("name"), base).get("verify") or [] if str(v) not in have]


def clear_doubts(entry, src, halves):
    """A person picked another symbol / footprint (`halves`) and it was applied: drop the doubtful-source notes about
    what that half had before from a plan item or its librarian_state entry (`verify`, and the older ecadlib's review
    notes). An EasyEDA note goes once neither half comes from EasyEDA. -> the notes dropped."""
    def gone(note):
        m = HL.ASSISTANT_PICK.match(str(note))
        if m:                                  # the pick this one replaces, or the same one, now a person's
            return m.group(1) in halves
        d = _doubt(note)
        if not d:
            return False
        hs, prefix, ref = d
        if hs == ["symbol", "footprint"]:
            return not any(str(src.get(h) or "").startswith(prefix) for h in hs)
        return hs[0] in halves and str(src.get(hs[0]) or "") != prefix + ref
    dropped = []
    for holder, key in ((entry, "verify"), (entry, "review"), (entry.get("librarian") or {}, "review")):
        notes = holder.get(key)
        if isinstance(notes, list):
            dropped += [n for n in notes if gone(n)]
            holder[key] = [n for n in notes if not gone(n)]
    return dropped


NUMBERING_WARN = re.compile(r"numbering doubles back|is not the top-left pad")
GENERATED_FP = ("datasheet:", "standard:",   # ecadlib's own generator (a datasheet read, pad table, standard family),
                "store:")                    # and an old store record's drawing, which came from a download


def _row_reversed(po):
    """One whole run of leads numbered the other way round (full review 2026-11-10: a SOIC-16 pad table with pins 9-16
    going down the right side, not up it, was 'more than two pairs out of place', so only a warning): at the best
    rotation every lead is in place but one run of 3 or more, which reads exactly backwards. That is not 'numbered
    where the pads fall': the rest of the part counts counter-clockwise and this run counts against it. -> the hold
    message, or None."""
    want, n = po["want"], len(po["want"])
    rot = [po["order"][(i + po["shift"]) % n] for i in range(n)]
    off = [i for i in range(n) if rot[i] != want[i]]
    if not off:
        return None
    a, b = off[0], off[-1]
    if b - a + 1 < 3 or b - a + 1 == n or rot[a:b + 1] != want[a:b + 1][::-1]:
        return None
    return (f"pads {want[a]}-{want[b]} are numbered the other way round: pad {want[a]} sits where pad {want[b]} "
            "belongs, counting counter-clockwise from pin 1, so those pins would land on the wrong pads; check the "
            "pad numbers on the datasheet drawing (if the drawing's top view really numbers them so, release the part "
            "with that reason)")


def numbering_hold(text, src, pin_names):
    """fpgen D1: footprint_check warns when pads are numbered out of KiCad's order (pin 1 top-left, counter-clockwise).
    In a KiCad library footprint, a module, relay or power part that is legitimately numbered where the datasheet's pads
    fall, so it stays a warning there. A footprint ecadlib generated (a package family, a datasheet's pads or pad table)
    with one or two pairs of leads swapped (SOIC-8 pads 1 and 2) builds a part whose pins land on the wrong pads: held,
    unless the swapped pins are interchangeable (the same pin name, as GND / GND, VDD_1 / VDD_2, or both not
    connected), when the swap cannot change the circuit. -> the hold message, or None. Not checked: leads of mixed
    sizes, 2-row zig-zag numbering, single rows (footprint_check.perimeter_order), and more than two pairs out of place
    (numbered where they fall, not a swap) unless they are one whole run counted backwards (_row_reversed)."""
    if not str(src or "").startswith(GENERATED_FP) or not pin_names:
        return None
    po = FC.perimeter_order(text)
    if not po or not po["misplaced"]:
        return None                            # in order (perhaps turned round: the circuit is the same)
    got = dict(po["misplaced"])
    pairs = sorted({tuple(sorted((w, g), key=int)) for w, g in got.items() if got.get(g) == w}, key=lambda p: int(p[0]))
    if len(pairs) * 2 != len(got) or len(pairs) > 2:
        return _row_reversed(po)
    from . import symbol_layout as SL

    from collections import Counter
    rail = lambda nm: SL.classify({"name": SL.stack_key(nm)}) in SL.POWER_GROUPS - {"power_out"}
    stack = Counter(SL.stack_key(nm) for nm in pin_names.values() if nm and rail(nm))

    def key(n):
        nm = pin_names.get(n)
        if nm in (None, ""):
            return ("pin", n)                  # no pin of that number: never interchangeable
        if SL.classify({"name": nm, "num": n}) == "nc":
            return "NC"
        # only one supply's instances drop their index (VDD_1 / VDD_2, VSS / VSS_2): IN_1 / IN_2 and GPIO_1 / GPIO_2
        # are two signals, and VDD_18 / VDD_33 (an index beyond the count of such pins) two rails (fuzz 2026-12-06)
        m = re.search(r"[_\-](\d+)$", SL._rail(nm))
        if rail(nm) and (not m or int(m.group(1)) <= stack[SL.stack_key(nm)]):
            return ("rail", SL.stack_key(nm))
        return ("signal", SL._rail(nm) if rail(nm) else SL._key(nm))
    bad = [(a, b) for a, b in pairs if key(a) != key(b)]
    if not bad:
        return None
    return "; ".join(f"pads {a} and {b} are swapped (pin {a} {pin_names.get(a) or '?'} sits where pin {b} "
                     f"{pin_names.get(b) or '?'} belongs, counting counter-clockwise from pin 1)" for a, b in bad) + \
        ": the generated footprint would put these pins on the wrong pads; check the pad numbers on the datasheet drawing"


EP_NET = re.compile(r"(?i)^(E?PAD|EP|EPAD|EXP(OSED)?[ _]?PAD|THERMAL([ _]?PAD)?|TAB|SLUG|DAP|PGND\d*|AGND\d*|DGND\d*|GND\w*|"
                    r"VSS\w*|VEE|0V)$")


# a symbol pin that is the exposed pad itself ('EP', 'PAD', 'Exposed Pad', 'EP (V-)', 'PowerPAD'), not a lead also
# tied to it ('GND/EP' starts with its lead's name)
EP_PIN = re.compile(r"(?i)^(EPAD\d*|EP\d*|PAD|EXP(OSED)?[ _]?PAD|THERMAL[ _]?PAD|POWER[ _]?PAD|SLUG|DAP)(\W.*)?$")   # not PAD1 (a touch pad)


def ep_lead_holds(text, pin_names):
    """R-CL-2: an exposed pad numbered as a lead it does not touch (footprint_check.ep_on_lead) joins the thermal pad to
    that lead's net. A datasheet read told to number the pad pin_count + 1 does this on a part whose leads are numbered
    past pin_count (cut leads). Fine when the lead's pin is the pad's net (GND, VSS, EP, PAD, thermal: the maker's
    "EP = pin 4 GND"), held otherwise. Not for KiCad library lands (their numbering is curated). -> hold messages."""
    from . import symbol_layout as SL
    out = []
    for n in FC.ep_on_lead(text):
        nm = str(pin_names.get(n) or "")
        # the symbol gives the pad a pin of its own (EP / PAD / Exposed Pad, another number): the pad is that pin's
        # net, so a number shared with lead n is wrong whatever lead n is (a GND lead included)
        own = [(str(k), str(v)) for k, v in pin_names.items()
               if str(k) != str(n) and EP_PIN.match(SL.plain(str(v or "")).strip())]
        if own:
            out.append(f"the exposed pad is numbered {n}, the number of lead {n} ({nm or 'no pin'}), which it does not "
                       f"touch, while the symbol gives the pad its own pin {own[0][0]} ({own[0][1]}): number the pad "
                       f"{own[0][0]} as the datasheet does")
            continue
        if nm and (EP_NET.match(SL.plain(nm).strip()) or SL.classify({"name": nm, "num": n}) in ("ground", "ep")):
            continue
        out.append(f"the exposed pad is numbered {n}, the number of lead {n} ({nm or 'no pin'}), which it does not "
                   f"touch: the thermal pad would join that pin's net. Check the pad number on the datasheet (give the "
                   f"exposed pad its own number, or the GND pin's it is tied to)")
    return out


def value_link_empty(item):
    """The parameter an Altium Comment link ('=Value', '=Part Number') names, when that parameter is missing or blank:
    the generic Resistor / Capacitor / Inductor symbols show only their Value, so a 10k and a 4.7k built from a BOM
    with no Value column look the same and blank. '' when the Comment is plain text or its parameter is filled."""
    com = str(item.get("comment") or "").strip()
    m = re.fullmatch(r"=([A-Za-z][A-Za-z0-9 _]*)", com)
    if not m:
        return ""
    name = m.group(1)
    par = {p["name"]: p.get("value", "") for p in item.get("parameters") or []}
    if name != "Value" and name not in par and name not in (item.get("cleared") or []):
        return ""                                     # '=Part Number': a DbLib column, not a parameter of the plan
    return "" if _filled(par.get(name)) else name      # '~', 'N/A', 'TBD' are no value either


def unchecked(what, e):
    """The failure line for a check that raised: the part was not checked, so it is held (never passed on a warning)."""
    return f"{what} could not be checked ({type(e).__name__}: {e}): fix the file or report this; not released unchecked"


def hidden_on_no_net(syms, types=None):
    """Which pins of an Altium symbol are hidden and joined to no net: the schematic does not show them, so their pads stay unconnected and nobody
    is told ('' = none). Up to 0.4.1 the converter lost KiCad's stacked supply pins this way. Not said of a pin another gate shows in the same view, nor of one that is
    meant to stay open: called NC or NIC, or KiCad's no_connect (types: {number: KiCad type}, as the plan keeps it). Of KiCad's 22,937 symbols
    only two hide a pin on the strength of its name alone (4 NC, 2 NIC)."""
    from . import symbol_layout as SL
    lost = {}
    for recs in (s["records"] for s in syms):
        wired = {str(r.get("OWNERINDEX")) for r in recs if r.get("NAME") == "HiddenNetName" and r.get("TEXT")}
        shown = {(r["mode"], r["num"]) for r in recs if r.get("RECORD") == "2" and not r["conglomerate"] & 0x04}       # a sheet shows one view
        for i, r in enumerate(recs):
            if r.get("RECORD") == "2" and str(i) not in wired and (r["mode"], r["num"]) not in shown and (types or {}).get(r["num"]) != "no_connect":
                name = SL.plain(r.get("name") or "").strip() or "unnamed"
                if name != "NIC" and SL.classify({"name": name}) != "nc":
                    lost.setdefault(name, set()).add(r["num"])
    return lost and "hidden in the Altium symbol and joined to no net: " + ", ".join(f"{name} ({FC._ranges(nums)})" for name, nums in lost.items()) or ""


def check_item(item, base=".", rules=None):
    """-> (failures [(rule, message)], warnings [str], info {height, ...}). rules (ecadlib.rules): required fields,
    accepted pin-1 names and the courtyard layer; None = ecadlib's own.
    An entry the check cannot get through (a field of the wrong kind in plan.json, a name no library can store) is
    held as not checked ("files", which no --allow covers): one bad entry never stops the run, and never passes."""
    try:
        return _check_item(item, base, rules)
    except Exception as e:
        return [("files", unchecked("the part", e))], [], {}


def _check_item(item, base=".", rules=None):
    from . import rules as RU
    rules = rules or RU.DEFAULTS
    pin1 = rules["footprint"]["pin1"]
    fails, warns, info = [], [], {}
    add = lambda rule, msg: fails.append((rule, msg))
    item = {**item, "symbol": item.get("symbol") or {}, "footprint": item.get("footprint") or {},   # publishers check a
            "parameters": [p for p in item.get("parameters") or [] if isinstance(p, dict) and p.get("name")]}  # plan as is
    sym_f, fp_f = _path(base, item["symbol"].get("file")), _path(base, item["footprint"].get("file"))
    from .held_out import not_from_here
    try:
        away = not_from_here(item, (sym_f, fp_f), base)
    except ModuleNotFoundError as e:                   # olefile: the reading of both files below says so
        if e.name != "olefile":
            raise
        away = None
    if away:                                           # a librarian run's files leave only through its own plan.json
        add("verify", away)
    syms = fps = None
    pin_names = {}
    lc = (item.get("librarian") or {}).get("land_check") or {}
    if isinstance(lc, dict) and lc.get("result") == "not compared":   # kicad_land_check: said, not a hold
        warns.append(str(lc.get("why")))
    for kind, f, reader in (("symbol", sym_f, AL.read_schlib), ("footprint", fp_f, AL.read_pcblib)):
        lib_review = [str(r) for r in (item.get("librarian") or {}).get("review") or []]
        pads_why = [r for r in lib_review if r.startswith("datasheet pad table: ")]
        refused = [r for r in lib_review if r.startswith("datasheet download refused by ")]
        if not f and refused and not pads_why:         # the maker's site would not hand the PDF over: say so, and how
            add("files", refused[0])
        elif not f and pads_why:                       # why the datasheet's footprint was not built, and its fix
            for r in (pads_why if kind == "footprint" else ["datasheet pad table: the symbol waits for the footprint"]):
                add("files", r)
        elif not f:
            add("files", f"no {kind} model (.{'SchLib' if kind == 'symbol' else 'PcbLib'})")
        elif not f.exists():
            add("files", f"{kind} file missing: {f}")
        else:
            try:
                r = reader(f)
                r = r[1] if kind == "symbol" else r
                if not r:
                    raise ValueError("library is empty")
            except ModuleNotFoundError as e:   # a package not installed (olefile): the file was never opened, so it
                if not e.name or e.name.startswith("ecadlib"):   # is not "damaged" (MCP test 2026-12-07)
                    add("files", f"{kind} file does not read back ({type(e).__name__}: {e})")
                    continue
                pkg = e.name.split(".")[0]
                add("files", f"{kind} file not checked: the Python package {pkg} is not installed (pip install {pkg})")
                continue
            except Exception as e:             # unreadable: altium_lib's reader is the gate
                add("files", f"{kind} file does not read back ({type(e).__name__}: {e})")
                continue
            from .kicad_export import _pick
            try:                               # a library of many (dedupe --merge onto a company file): the entry the
                r = [_pick(r, item[kind].get("ref"), f, kind)]          # plan names, not the first one or all of them
            except ValueError as e:
                add("files", str(e))
                continue
            # a file of one entry under another name: the DbLib row would name an entry the file does not hold
            # (_pick falls back to the only entry). Compared as the file stores names ('10mΩ' -> '10mOhm')
            from .altium_lib import lib_name
            ref = str(item[kind].get("ref") or "").strip()
            if ref and str(r[0]["name"]).strip().upper() not in (ref.upper(), lib_name(ref).upper()):
                add("files", f"{kind} {ref!r} is not in {f.name} (it holds {str(r[0]['name'])!r})")
                continue
            if kind == "symbol":
                syms = r
            else:
                fps = r
    # ---- pins vs pads
    pinless = False                            # a fiducial / unplated mounting hole: no pin, no numbered pad (below)
    if syms and fps:
        pins = {r["num"] for s in syms for r in s["records"] if r.get("RECORD") == "2"}
        pin_names = {r["num"]: r.get("name", "") for s in syms for r in s["records"] if r.get("RECORD") == "2"}
        pads = [r for r in fps[0]["records"] if r["type"] == "pad"]
        grid = FC.mount_rx([p["designator"] for p in pads]) is FC.MOUNT_GRID     # BGA: H1, H2 .. are balls, not holes
        mech = {p["designator"] for p in pads if not p["designator"] or (p["hole"] and not p["plated"])
                or MECH_PAD.fullmatch(p["designator"]) and not (grid and re.fullmatch(r"H\d+", p["designator"]))}
        numbered = {p["designator"] for p in pads} - mech
        # nothing to connect: a fiducial or an unplated mounting hole (the librarian's no_bom_part, KiCad's pinless
        # Mechanical: symbol) on a land whose pads have no number. Any numbered pad still needs its pin
        pinless = bool(item.get("no_bom_part") and not pins and pads and not any(p["designator"] for p in pads))
        if not pins and not pinless:
            add("pins", "symbol has no pins")
        from . import symbol_layout as SL          # pin 7 = SDA and WP: two nets on one pad (R-SY-3)
        for msg in SL.shared_numbers([{"num": r["num"], "name": r.get("name", "")} for s in syms for r in s["records"]
                                      if r.get("RECORD") == "2"]):
            add("pins", msg)
        lost = hidden_on_no_net(syms, item["symbol"].get("kicad_types"))
        if lost:
            add("pins", lost)
        if not pads:
            add("pins", "footprint has no pads")
        if pins - {p["designator"] for p in pads}:
            add("pins", f"symbol pins without a pad: {FC._ranges(pins - {p['designator'] for p in pads})}")
        src = item.get("source") or {}
        pair = str((item.get("librarian") or {}).get("kicad_pair") or "")
        if numbered - pins and pair and str(src.get("symbol") or "").startswith("kicad:") \
                and src.get("footprint") == f"kicad:{pair}" and not pins - numbered:
            # KiCad's own symbol names this very land in its Footprint property (KiCad drew the pair): the pads it
            # gives no pin are left off on purpose (N.C., do-not-connect, a thermal pad the datasheet lets float)
            warns.append(f"pads without a symbol pin: {FC._ranges(numbered - pins)} (KiCad's symbol for this land "
                         f"leaves them unconnected: check the datasheet before tying them to a net)")
        elif numbered - pins:
            add("pins", f"pads without a symbol pin: {FC._ranges(numbered - pins)}")
        if mech - {""}:
            warns.append(f"mechanical pads without a pin (allowed): {FC._ranges(mech - {''})}")
        # an unnumbered copper pad of ecadlib's own build (a pad table's row with no number: TI prints the PowerPAD
        # as '-') is on no net: a thermal pad left off GND. Held unless the pad table named it a mounting pad
        # (role mount, recorded by the librarian as footprint.mount_pads); the KiCad library's are curated (R-SY-2)
        bare = [p for p in pads if not p["designator"] and not (p["hole"] and not p["plated"])]
        if bare and str((item.get("source") or {}).get("footprint") or "").startswith(GENERATED_FP):
            try:
                ok = int(item["footprint"].get("mount_pads") or 0)
            except (TypeError, ValueError):
                ok = 0
            if len(bare) > ok:
                add("pins", f"{len(bare) - ok} unnumbered copper pad(s) on no net (a thermal / exposed pad needs its "
                            f"pin's number; a mounting pad role mount in the pad table)")
        links = {r["MODELNAME"] for s in syms for r in s["records"] if r.get("RECORD") == "45" and r.get("MODELNAME")
                 and str(r.get("MODELTYPE") or "PCBLIB").upper() == "PCBLIB"}
        names = {fp["name"] for fp in fps} | ({AL.lib_name(item["footprint"]["ref"])} if item["footprint"].get("ref") else set())
        if links and not links & names:        # the symbol's own link wins over a DbLib row's footprint (and in an IntLib)
            msg = (f"the symbol links footprint {', '.join(sorted(links))}, not the part's "
                   f"{item['footprint'].get('ref') or fps[0]['name']}")
            if (item.get("merged_from") or {}).get("footprint"):   # dedupe --merge: an equivalent keeper, files untouched
                warns.append(msg)
            else:
                add("pins", msg)
    # ---- footprint rules
    src = str((item.get("source") or {}).get("footprint") or "")
    kicad_lib = src.startswith("kicad:")
    kmod = _kicad_mod(item, base, fp_f) if fp_f else None
    if kmod:
        info["kicad_mod"] = str(kmod)
        try:                                   # a .kicad_mod KiCad cannot load is no release, whatever the PcbLib says
            text = kmod.read_text(encoding="utf-8")
            tree = FC.sexpr.parse(text)
            if not (isinstance(tree, list) and tree and tree[0] in ("footprint", "module")):
                raise ValueError("not a footprint")
        except Exception as e:
            add("files", f"KiCad footprint file does not read back: {kmod.name} ({type(e).__name__}: {e})")
            text, tree = None, None
        try:
            issues, nums = (FC.check(text), {p["num"] for p in FC._pad_rects(tree)}) if text is not None else ([], set())
        except Exception as e:                 # a footprint the checker cannot read was not checked: a hold, never
            issues, nums, text = [], set(), None            # a pass on the PcbLib minimum (full review 2026-11-10)
            add("files", unchecked(f"the footprint rules ({kmod.name})", e))
        numbering = None
        try:
            numbering = numbering_hold(text, src, pin_names) if text is not None and syms and any(
                r == "pin1" and NUMBERING_WARN.search(m) for _, r, m in issues) else None
            if numbering:                      # a swapped pair the generator / pad table numbered: held (fpgen D1)
                add("footprint", f"pin1: {numbering}")
            if text is not None and syms and not src.startswith(("kicad:", "local:")):
                for msg in ep_lead_holds(text, pin_names):     # R-CL-2: the thermal pad on a signal lead's number
                    add("footprint", f"pin1: {msg}")
        except Exception as e:                 # one bad file holds its own part; it does not stop the run
            add("files", unchecked(f"the pad numbering ({kmod.name})", e))
        for lvl, rule, msg in issues:
            if numbering and rule == "pin1" and NUMBERING_WARN.search(msg):
                continue                       # said by the hold above
            if rule == "pin1" and msg == "no pad numbered 1" and (pinless or _has_pin1(nums, pin1) or (
                    kicad_lib and _named_contacts(nums, pin_names))):
                continue                       # A1 counts as pin 1 (connectors, BGAs)
            if rule == "copper" and "overlap" in msg and _same_net(msg, pin_names):
                warns.append(f"{lvl} {rule}: {msg} (same pin name '{pin_names[OVERLAP.search(msg).group(1)]}': stacked on purpose)")
                continue
            hard = lvl == "error" and (not kicad_lib or (rule == "copper" and "overlap" in msg) or
                                       (rule == "courtyard" and msg.startswith("no courtyard")) or (rule == "pin1" and "no pad" in msg))
            (add("footprint", f"{rule}: {msg}") if hard else warns.append(f"{lvl} {rule}: {msg}"))
        if kmod and text is not None:          # the rule book (footprint_rules): naming, layers, type, pin map ...
            try:
                # the part's copy of a library land carries the part's name: the land's own name (source) says its convention
                own = dict(item["source"], pair=(item.get("librarian") or {}).get("kicad_pair")) if item.get("source") else None
                book = FR.check(text, filename=kmod.name, symbol_pins=pin_names if syms else None, geometry=False,
                                device=FR.polar_device(item.get("description"), item.get("folder")),
                                source=own)            # (`altium365 plan` on a folder: none)
            except Exception as e:             # a rule-book crash must not hide the other rules, nor pass the part
                book = []
                add("files", unchecked(f"the footprint rule book ({kmod.name})", e))
            for lvl, rule, msg in book:
                if rule == "connect":
                    continue                   # the pins rule above already compares the Altium symbol and footprint
                if fps and msg.startswith("in the Altium export"):
                    continue                   # the PcbLib itself is checked below
                if FR.UNMARKED in msg and any(str(v).startswith("polarity: ") for v in item.get("verify") or ()):
                    continue                   # the datasheet read's own hold says it (librarian.polarity_unmarked)
                hard = lvl == "error" and (rule == "pinmap" or (not kicad_lib and rule in FR.RELEASE_HOLDS) or
                                           (msg.startswith(FR.UNMARKED) and not src.startswith("local:")))
                (add("footprint", f"{rule}: {msg}") if hard else warns.append(f"{lvl} {rule}: {msg}"))
    if not kmod and fps:
        mf, mw = _pcblib_minimal(fps[0], pin_names, RU.layer_id(rules["layers"]["courtyard"]), pin1)
        for m in mf:
            add("footprint", m)
        warns += [f"{m} (same pin name: stacked on purpose)" for m in mw]
        warns.append("no .kicad_mod: only overlap, courtyard and pin 1 checked (on the PcbLib)")
    chip = chip_size_problem(item)
    if chip:
        add("footprint", chip)
    if fps:                                    # silkscreen text as Altium shows it: size, over pads, over the body
        for lvl, msg in FR.pcblib_text_issues(fps[0]):
            hard = lvl == "error" and not kicad_lib
            (add("footprint", f"silktext: {msg}") if hard else warns.append(f"{lvl} silktext: {msg}"))
        des = [r.get("layer") for r in fps[0]["records"] if r["type"] == "text" and r.get("text") == ".Designator"]
        if not any(l in (AL.TOP_OVERLAY, AL.BOTTOM_OVERLAY) for l in des):
            warns.append("warning silktext: no .Designator on Top / Bottom Overlay: the board shows no reference on silk"
                         + (f" (it is on {', '.join(sorted({RU.layer_name(l) for l in des}))}; see [layers] designator)"
                            if des else ""))
    # ---- KiCad and Altium read back the same (ecadlib.parity)
    mode = (rules.get("release") or {}).get("parity", "hold")
    if mode != "off" and kmod and fps:
        from . import parity as PY
        try:
            diffs = PY.release_diffs(text, fps[0], syms, rules)
        except Exception as e:                 # a parity crash must not hide the other rules; with parity = "hold"
            diffs = []                         # a comparison that did not run holds the part like one that failed
            msg = unchecked("the KiCad / Altium comparison", e)
            (add("files", msg) if mode == "hold" else warns.append(f"parity: {msg}"))
        for d in diffs:
            (add("parity", d["msg"]) if d["level"] == "error" and mode == "hold" and parity_holds(d["msg"])
             else warns.append(f"parity: {d['msg']}"))
        info["parity"] = "mismatch" if any(d["level"] == "error" for d in diffs) else "match"
    # ---- 3D height: a note to check unless [release] height = "hold" (a height is mechanical, never electrical)
    hold_h = (rules.get("release") or {}).get("height", "warn") == "hold"
    height = (lambda m: add("height", m)) if hold_h else (lambda m: warns.append(f"height: {m}"))
    missing = height if not allow_missing_3d(rules) else (lambda m: warns.append(f"height: {m} ([release] "
                                                                                 "allow_missing_3d: a note)"))
    if fps:
        bodies = [AL.parse_params(r["params"]) for r in fps[0]["records"] if r["type"] == "body"]
        hs = [h for h in (_mil(b.get("OVERALLHEIGHT")) for b in bodies) if h]
        h = max(hs) if hs else _mil(fps[0]["params"].get("HEIGHT"))
        if not bodies and h:
            warns.append("height only as the footprint HEIGHT parameter; no 3D body")
        lo, hi, fam = height_range(item["footprint"].get("kicad") or item["footprint"].get("ref") or fps[0]["name"])
        info["height"] = h
        default = any("package default" in str(n) for n in (item.get("librarian") or {}).get("notes") or [])
        pd = None if h else _package_height(item, fps[0]["name"])
        if not h and pd:
            warns.append(f"HEIGHT from package default {pd[0]} mm ({pd[1]}), verify: the PcbLib has no 3D height (no API key "
                         "for the datasheet, no KiCad model)")
            info["height"] = pd[0]
        elif not h:
            missing("no 3D height (no 3D body and no HEIGHT)")
        elif default:
            warns.append(f"3D height {h:.2f} mm is the package default, verify against the datasheet")
            if not lo - 0.01 <= h <= hi + 0.01:
                warns.append(f"3D height {h:.2f} mm outside {lo}-{hi} mm for {fam or 'any package'}")
        elif not lo - 0.01 <= h <= hi + 0.01:
            height(f"3D height {h:.2f} mm outside {lo}-{hi} mm for {fam or 'any package'}")
        elif not fam:
            warns.append(f"no height range for package '{item['footprint'].get('ref')}'; only checked {lo}-{hi} mm")
    # ---- fields
    par = {p["name"]: p.get("value", "") for p in item["parameters"]}
    for k in rules["parameters"]["required"]:         # default: REQUIRED, then the datasheet link and Description
        if item.get("no_bom_part") and RU.canonical_param(k, rules) in (
                RU.canonical_param("Manufacturer", rules), RU.canonical_param("Manufacturer Part Number", rules)):
            continue                                  # a mounting hole / test pad: copper only, no maker part to name
        if k == "Datasheet":
            if not any(_filled(par.get(x)) for x in ("ComponentLink2URL", "Datasheet", RU.canonical_param("Datasheet", rules))):
                if (rules.get("release") or {}).get("datasheet", "warn") != "hold":
                    warns.append("no datasheet link: add one so the part can be checked against its datasheet "
                                 "([release] datasheet = \"hold\" holds the part instead)")
                else:
                    add("fields", "no datasheet link")
        elif k == "Description":
            if not str(item.get("description") or "").strip():
                add("fields", "Description is empty")
            elif str((item.get("field_sources") or {}).get("Description", "")).startswith("the datasheet read's one-line"):
                warns.append(f"Description \"{item['description']}\" is the datasheet read's own one-line summary (no part "
                             "search, KiCad or EasyEDA text had one): check it against the sheet")
            elif str((item.get("field_sources") or {}).get("Description", "")).startswith("written by ecadlib"):
                warns.append(f"Description \"{item['description']}\" was written by ecadlib from the category and "
                             "package (no source had one): check it")
        elif not _filled(par.get(RU.canonical_param(k, rules), par.get(k, ""))) and not _supplier_number(par, k, rules):
            if RU.canonical_param(k, rules) == "Manufacturer" and \
                    (rules.get("release") or {}).get("manufacturer", "warn") != "hold":   # also under its house name
                warns.append(f"{k} is empty: no source named the maker; fill it before ordering "
                             "([release] manufacturer = \"hold\" holds the part instead)")
            elif RU.canonical_param(k, rules) == RU.canonical_param("Manufacturer Part Number", rules) and \
                    (rules.get("release") or {}).get("mpn", "warn") != "hold" and (generic_passive(item) or named_connector(item)):
                built = "generic part built from its value and size" if generic_passive(item) else \
                    "connector built from the footprint its line names"
                warns.append(f"{k} is empty: a {built}; fill it before ordering ([release] mpn = \"hold\" holds the part instead)")
            elif RU.canonical_param(k, rules) == RU.canonical_param("Manufacturer Part Number", rules) and \
                    (item.get("generic_hold") or two_readings(item)):     # a no-MPN R / C whose BOM line is not understood whole
                hold = item.get("generic_hold") or two_readings(item)     # (librarian.passive_kind): names the word
                add("fields", f"{k}: {hold}" if hold.startswith("the part number cell") else f"{k} is empty: {hold}")
            elif RU.canonical_param(k, rules) == RU.canonical_param("Manufacturer Part Number", rules) and \
                    (item.get("librarian") or {}).get("connector_doubt"):
                add("fields", f"{k} is empty: {item['librarian']['connector_doubt']}")
            elif RU.canonical_param(k, rules) == RU.canonical_param("Manufacturer Part Number", rules) and item.get("mpn_cell"):
                add("fields", f"{k}: the part number cell says {', '.join(repr(x[:60]) for x in item['mpn_cell'][:3])}, which "
                              "is not read as a maker's part number: put the part's number in it; if it is the number, "
                              "check the part and release it yourself")
            else:
                from .bom_triage import no_part_number, value_number
                from .kicad_index import parse_value
                v = str(par.get("Value") or "").strip()       # 'USB4105-GF-A' under Value and no part number: say so
                typed = RU.canonical_param(k, rules) == RU.canonical_param("Manufacturer Part Number", rules) and \
                    re.fullmatch(r"(?=.*[A-Za-z])(?=.*\d).{5,}", v) and parse_value(v) is None and not no_part_number(v)
                add("fields", f"{k} is empty" + ("" if not typed else f": the Value says {v[:60]!r}: " + (
                    "the x stands for what is left open (another x is another part): put the whole part number in the part "
                    "number column" if value_number(v)[1] else "if that is the part's number, put it in the part number column")))
    link = value_link_empty(item)
    if link:                                          # Comment '=Value' with no Value: the placed part shows nothing
        add("fields", f"{link} is empty: the part's Comment shows it ('={link}'), so the placed part would show no "
                      f"value; add a {link} column to the BOM or write the value in the description")
    kind = value_kind_problem(item, rules) or value_number_problem(item, rules)
    if kind:
        add("fields", kind)
    mpn = str(par.get(RU.canonical_param("Manufacturer Part Number", rules), par.get("Manufacturer Part Number", "")) or "")
    if SS.cell(mpn) != mpn:                           # =cmd|'/c calc'!A1, +SUM(..), @SUM(..): what a spreadsheet runs
        add("fields", f"Manufacturer Part Number {mpn[:40]!r} starts like a spreadsheet formula, not a part number: "
                      "fix the BOM cell")
    for v in doubts(item):
        add("verify", v)
    for v in recorded_holds(item, base):              # a hold cleared in plan.json only: still in the build record
        add("verify", f"{v} (this hold was taken out of plan.json but is still in the build record "
                      "librarian_state.json: a hold is lifted by fixing the part or with --allow, not by editing the plan)")
    for v in item.get("name_problems") or []:         # altium365.plan: a name Altium can't store (altium_export._name)
        add("fields", v)
    for v in item.get("bom_holds") or []:             # altium365.plan: BOM lines of this part that disagree on what is
        add("verify", v)                              # built (two footprints, two values): a person fixes the BOM
    return fails, warns, info


def two_readings(item):
    """Why a resistor that an older version released with a Value like 'R100' is held now (generic_passive_hold: 100 ohm or 0.1 ohm), or None. Only
    that: a word that version did not know either held the part for its empty part number, and a release-anyway is matched on that hold's very words."""
    from .altium_export import description_value
    from .kicad_index import r_in_front
    from .stdparts import generic_passive_hold
    value = next((str(p.get("value") or "") for p in item.get("parameters") or [] if p.get("name") == "Value"), "")
    folder = str(item.get("folder") or "")
    if not (item.get("librarian") or {}).get("passive") or "Resistor" not in folder or \
            not r_in_front(value.strip() or description_value(str(item.get("description") or ""), "Resistors")):
        return None
    return generic_passive_hold(folder, value, "", [item.get("description")])


def generic_passive(item):
    """A resistor or capacitor the librarian built as a generic passive (its value and its size, no maker's part):
    such a part may wait for its MPN without being held (`[release] mpn`). Inductors and beads are not: their land
    and height follow the maker's part.
    Review 2026-11-23 (1.1): only a part whose BOM line was understood whole. The librarian records why not in
    item['generic_hold'] (it reads every cell of the line); here the item's own Value must be understood whole too and
    its description must not say polarized or more than two terminals, so a plan from any route is judged the same."""
    from . import stdparts as SP
    from .kicad_index import parse_value
    lib = item.get("librarian") or {}
    sym = str((item.get("symbol") or {}).get("ref") or "")
    kind = sym, str(item.get("folder") or "").replace("\\", "/").split("/")[-1]
    value = next((str(p.get("value") or "") for p in item.get("parameters") or [] if p.get("name") == "Value"), "")
    name, land = str(item.get("name") or ""), item.get("footprint") or {}
    fp = " ".join(str(x or "") for x in (land.get("kicad"), (item.get("source") or {}).get("footprint") if land.get("ref") == name else land.get("ref")))
    #   (a line without a footprint: the land has the part's own name, 'CAP-Non-PolarizedCapacitor0.1uF...')
    return bool(lib.get("passive")) and bool((item.get("footprint") or {}).get("file")) and \
        bool({"Resistor", "Capacitor", "Resistors", "Capacitors"} & set(kind)) and \
        not re.search(r"polar|tantal|elec|\bCP\b|^CP_|_CP_|CP_Elec|CP_EIA", sym + " " + fp, re.I) and \
        (parse_value(value) is not None or SP.stated_value(value, "C" if {"Capacitor", "Capacitors"} & set(kind) else "R")) and \
        not re.search(r"--|-$|^-", name) and \
        not item.get("generic_hold") and not SP.generic_passive_hold(kind[1], value, "", [item.get("description")])
    #   (a value read, a name with no gap, every word of the line understood)


def named_connector(item):
    """A plug, socket or pin header without a part number whose every line names its KiCad footprint and says nothing else of it: the
    librarian compared them with the footprint item['librarian']['connector'], the part still has that one, and its symbol goes with it."""
    from .connectors import pair
    src = item.get("source") or {}
    return bool((item.get("librarian") or {}).get("connector") == src.get("footprint") and pair(src.get("symbol"), src.get("footprint")))


def publish_problems(item, base=".", rules=None, policy=None, warned=None):
    """Why a publisher (altium365 push, dblib-sync / altium-pkg, kicad-export) must not send this part's files: the
    release check run again now, on the files as they are, less the failures the item's --allow covers. [] = it may
    go. A plan's `status` alone is never enough: `altium365 plan --models`, a triage plan or a hand edit can say
    `ready` for a part nothing checked, and a file can change after its check. rules: loaded (RU.resolve) once by
    the caller. warned: a list that takes (name, the check's warnings), for parity.paste_note."""
    st = item.get("status", "ready")
    if st not in PUBLISHABLE:                  # a status no writer gives a releasable part ('draft', 'Ready', 'duplicate')
        if st == "duplicate":
            return [f"duplicate of {item.get('duplicate_of') or '?'} (dedupe)"]
        if st == "awaiting_approval":          # it passed: what it waits for is a person, not another check
            return ["awaiting approval"]
        return [f"status: {st!r} is not ready: run ecadlib release-check on the plan"]
    fails, warns, _ = check_item(item, base, rules)
    if warned is not None:
        warned.append((item.get("name"), warns))
    covered = set(allow_of(item, base).get("failures", []))   # only a release-anyway the ledger records (2026-11-23)
    out = [m for m in (f"{r}: {m}" for r, m in fails) if m not in covered or m.startswith(UNFIXABLE)]
    if out and (item.get("allow") or {}).get("failures") and not allow_of(item, base):
        out.append(f"verify: {_not_recorded(item['allow'])}")
    from .approvals import load_policy, policy_file, push_block   # sign-off, checked again on the files as they
    if policy is None:                         # are now, for every route (kicad-export, dblib-sync, ...), not only the
        try:                                   # Altium 365 push. policy: the caller's explicit policy ({} = none), as
            policy = load_policy(base)         # push_block; None = the policy in force now (approvals.json beside the
        except Exception as e:                 # plan, else [release.approvals]), as the Altium 365 push loads it: one
            where = policy_file(base) or "ecadlib.toml [release.approvals]"   # added after the release check
            return out + [f"sign-off: the approval policy {where} cannot be read ({e}): fix it, then publish again"]
    block = push_block(item, policy, base)     # holds here too. No policy now: the release check's snapshot decides
    return out + ([f"sign-off: {block}"] if block else [])


PUBLISHABLE = ("ready",)                      # change_gate.RELEASED_STATUSES: what a publisher may send (re-checked)


def change_hold(it, base=".", ledger=None, revert=""):
    """Why a part waits for `ecadlib part approve` with no released revision to fall back on (a new part held against
    the released part whose MPN it carries, adopted files waiting for approval; a part whose BOM line was corrected,
    since the released revision is the old line's part), or None. The release check never clears this: only an
    approval does (or, for a corrected line, a reject, or the line put back). Read from the item's change block and from
    the library's held proposals, so a plan edited by hand does not drop it. revert: the part a person puts an
    older revision back of, which ends the waiting change of its corrected line."""
    ch = it.get("change") or {}
    if ch.get("state") == "held" and ch.get("base") is None:
        return ch.get("summary") or "a held change"
    try:
        from . import ledger as LG
        lg = ledger if ledger is not None else LG.Ledger(Path(base))
        prop = lg.proposal(it["name"]) if (lg.store / "proposed").is_dir() else None
        if prop and prop.get("base") is None and not lg.head(it["name"]):
            return "; ".join(c.get("text", "") for c in (prop.get("changes") or [])[:3]) or "a held change"
        if prop and prop.get("edited") and not prop.get("rejected") and it["name"] != revert \
                and prop.get("base") == (lg.head(it["name"]) or {}).get("revision"):
            return (f"the BOM line changed ({prop['edited']}) and released r{prop['base']} is the old line's part: approve "
                    f"the change built from the new line, or reject it to keep r{prop['base']} for that line")
    except Exception:                          # a damaged ledger: the item's own block above decides
        pass
    return None


ALLOW_EVENT, UNALLOW_EVENT = "release_anyway", "release_anyway_withdrawn"   # ledger lines (review 2026-11-23, 2.4)
_ALLOWS = {}                                   # ledger path -> ((mtime, size), {part: its last such line})


def allow_events(base="."):
    """{part: the last release-anyway line of the library's ledger (ALLOW_EVENT, or UNALLOW_EVENT when it was taken
    back)}. Read once per state of the file, so a publisher checking 500 parts reads the ledger once. A ledger that
    cannot be read records nothing: every release-anyway of the plan then does not count (held)."""
    from . import ledger as LG
    f = Path(base) / LG.LEDGER
    try:
        st = f.stat()
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    hit = _ALLOWS.get(str(f))
    if hit and hit[0] == key:
        return hit[1]
    out = {}
    try:
        for e in LG.Ledger(Path(base)).lines():
            if e.get("event") in (ALLOW_EVENT, UNALLOW_EVENT) and e.get("part"):
                out[e["part"]] = e
    except Exception:                          # a damaged ledger: nothing in it is proof
        out = {}
    _ALLOWS[str(f)] = (key, out)
    return out


def allow_of(item, base="."):
    """The item's release-anyway (its `allow` block) when the library's ledger records it, else {}. Review 2026-11-23
    (2.4): plan.json alone is not proof, since anything that can write the file can write the block. It counts only
    when the part's last release-anyway line in library.ledger.jsonl (record_allow: who, when, why, which failures)
    is by the same person and covers every failure the block lists."""
    a = item.get("allow")
    if not isinstance(a, dict) or not a.get("failures"):      # a block that covers nothing releases nothing
        return {}
    e = allow_events(base).get(item.get("name"))
    if not e or e.get("event") != ALLOW_EVENT:
        return {}
    listed = a.get("failures") if isinstance(a.get("failures"), list) else []
    if not set(map(str, listed)) <= set(map(str, e.get("failures") or [])):
        return {}
    if str(a.get("user") or "") != str(e.get("by") or ""):
        return {}
    return a


def record_allow(items, base, names, who, reason="", via="release-check --allow"):
    """Write each release-anyway given now into the library's ledger: one ALLOW_EVENT line per part with who, when
    (the line's `at`), why and the failures it covers. Only this line makes the plan's `allow` block count
    (allow_of). The reason is also kept in the block. Callers hold the library lock; when another run holds it (the
    web UI's decision recorded during a librarian run) the line is appended only onto a whole ledger. -> the lines"""
    from . import ledger as LG
    names = set(names or ())
    sel = [i for i in items if i.get("name") in names and (i.get("allow") or {}).get("failures")]
    if not sel:                                # nothing covered (only failures no --allow can cover): nothing to prove
        return []
    reason = " ".join(str(reason or "").split())[:500]
    lg, key, out = LG.Ledger(Path(base)), None, []
    try:
        key = LG.lock(Path(base), wait=2)
    except LG.LedgerError:                     # a run is changing the library: its own lines are whole lines, so one
        try:                                   # more whole line after a whole ledger harms none of them
            whole = not lg.path.is_file() or lg.path.stat().st_size == 0 or lg.path.read_bytes()[-1:] == b"\n"
        except OSError:
            whole = False
        if not whole:
            raise ValueError("another ecadlib command is writing this library's ledger right now; release the part "
                             "again in a minute") from None
    try:
        last = allow_events(base)
        for it in sel:
            if reason:
                it["allow"]["reason"] = reason
            e = last.get(it["name"]) or {}
            if e.get("event") == ALLOW_EVENT and (e.get("by"), e.get("reason"), e.get("failures")) == \
                    (str(who or ""), reason, list(it["allow"].get("failures") or [])):
                continue                       # the same release anyway given again (a re-run): one line says it
            out.append(lg.append({"event": ALLOW_EVENT, "part": it["name"], "by": str(who or ""), "reason": reason,
                                  "failures": list(it["allow"].get("failures") or []), "via": via,
                                  "writer": "release-allow"}))
    finally:
        if key is not None:
            LG.unlock(key)
    return out


def record_unallow(base, names, who="", via="release-check --unallow"):
    """A release-anyway taken back: an UNALLOW_EVENT line, so the earlier line no longer counts for a block put back
    into plan.json by hand. Nothing is written for a part the ledger has no release-anyway of."""
    from . import ledger as LG
    had = allow_events(base)
    names = [n for n in dict.fromkeys(names or ()) if (had.get(n) or {}).get("event") == ALLOW_EVENT]
    if not names:
        return []
    lg, key = LG.Ledger(Path(base)), None
    try:
        key = LG.lock(Path(base), wait=2)
    except LG.LedgerError:
        pass
    try:
        return [lg.append({"event": UNALLOW_EVENT, "part": n, "by": str(who or ""), "via": via,
                           "writer": "release-allow"}) for n in names]
    finally:
        if key is not None:
            LG.unlock(key)


NOT_RECORDED = ("the plan says this part was released anyway{who}, but the library's ledger (library.ledger.jsonl) "
                "has no record of it, so that does not count: release it again with `ecadlib review` or `ecadlib "
                "release-check --allow`, with your reason")


def _not_recorded(a):
    a = a if isinstance(a, dict) else {}
    who = " ".join(str(x) for x in (a.get("user") or "", a.get("date") or "") if x)
    return NOT_RECORDED.format(who=f" ({who})" if who else "")


def record_releases(items, base, names, who=None, log=None):
    """Parts a person released with --allow (also review's release anyway and the web UI / MCP release check): record
    revision 1 in the ledger now, as the librarian's baseline would, so the release is the files as they are at this
    moment and no later writer has to guess. A new part carrying the MPN of a released one is compared with it first
    (it may be held: its status is updated in `items`). A lost ledger history is refused (LedgerError). -> ledger rows"""
    from . import change_gate as CG
    names = set(names or ())
    sel = [i for i in items if i.get("name") in names and CG.released(i)]
    if not sel:
        return []
    g = CG.Guard(Path(base), "release-allow", user=who, log=log or (lambda *a, **k: None))
    try:
        return g.baseline(sel)
    finally:
        g.close()


def apply(items, base=".", allow=(), unallow=(), who="--allow", rules=None, change_holds=True, ai=None, revert=""):
    """Run check_item on every item, set status ready / held, record --allow overrides. Returns report rows.
    rules: a loaded rules dict, a path, or None to use the ecadlib.toml found from `base` (defaults when none).
    change_holds: a part waiting for `ecadlib part approve` with no released revision (change_hold) stays held with
    its "change control:" reason, whatever the check finds and whatever --allow says. Only `part approve` passes False,
    while it checks the version it is about to release (`part revert` passes revert: see change_hold).
    ai: {part name: the "verify:" looks the AI reviewer passed this run} (ecadlib.ai_review.review), given only by the
    librarian run that read the answers; a part whose every failure is one of them is ready ("ai_reviewed")."""
    from . import ledger as LG, rules as RU
    rules = RU.resolve(rules, base)
    rows, today = [], datetime.date.today().isoformat()
    lg = LG.Ledger(Path(base)) if change_holds else None
    first = {}                                 # a part named like an earlier one, in any case: Altium Part Numbers and
    clash = {}                                 # Windows file names ignore case, so dblib-sync would refuse it later
    for it in items:
        k = str(it.get("name") or "").casefold()
        if k in first:
            clash[id(it)] = first[k]
        else:
            first[k] = it.get("name")
    for it in items:
        fails, warns, info = check_item(it, base, rules)
        if id(it) in clash:
            same = "the same name" if clash[id(it)] == it["name"] else "a name that differs only in case"
            fails = list(fails) + [("files", f"another part in the plan, {clash[id(it)]!r}, has {same} (Altium part "
                                             "numbers and file names ignore case): rename one of them")]
        msgs = [f"{r}: {m}" for r, m in fails]
        forged = None
        if it["name"] in unallow:
            it.pop("allow", None)
        elif (it.get("allow") or {}).get("failures") and it["name"] not in allow and not allow_of(it, base):
            forged = it.pop("allow")           # review 2026-11-23 (2.4): an allow block the ledger does not record (a
                                               # hand edit, a tool that wrote the plan) releases nothing
        if it["name"] in allow:
            fixable = [m for m in msgs if not m.startswith(UNFIXABLE)]
            old = it.get("allow") or {}
            same = old.get("by") == who and old.get("failures") == fixable and old.get("date")
            it["allow"] = {"by": who, "date": old["date"] if same else today, "failures": fixable}   # a re-run keeps the first date
            for k in ("hold_reasons", "release_check"):     # the key order a librarian re-run writes: no plan.json churn
                if k in it:
                    it[k] = it.pop(k)
        covered = set((it.get("allow") or {}).get("failures") or [])
        looked = {m for m in (ai or {}).get(it.get("name"), ()) if str(m).startswith("verify: ")}
        hard = [m for m in msgs if m.startswith(UNFIXABLE)]
        open_ = [m for m in msgs if m not in covered or m.startswith(UNFIXABLE)]   # never covered, by hand neither
        open_.sort(key=lambda m: "copper not written to the .PcbLib" not in m)       # what no new build cures is said first
        if not msgs:
            it["status"], result = "ready", "pass"
        elif it.get("allow") and not open_:
            it["status"], result = "ready", "allowed"
        elif looked and all(m in looked for m in msgs):      # ecadlib.ai_review: every hold was a look it passed
            it["status"], result = "ready", "ai_reviewed"
        else:
            it["status"], result = "held", "held"
        it["hold_reasons"] = open_ if result == "held" else []
        if result == "held" and it.get("allow"):
            it["hold_reasons"] = [m + (" (cannot be overridden)" if m in hard else " (not covered by --allow)") for m in open_]
        if result == "held" and forged is not None:
            it["hold_reasons"] = it["hold_reasons"] + [f"verify: {_not_recorded(forged)}"]
        held_change = change_hold(it, base, lg, revert) if change_holds else None
        if held_change:                        # waits for `ecadlib part approve`: never ready from here
            it["status"], result = "held", "held"
            it["hold_reasons"] = [h for h in it["hold_reasons"] if not h.startswith(CHANGE_HOLD)] + [
                f"{CHANGE_HOLD} {held_change}; a person approves it ({part_cmd('show', Path(base) / 'plan.json', it['name'])})"]
        it["release_check"] = {"result": result, "failures": msgs, "warnings": warns, **{k: v for k, v in info.items() if k in ("height", "parity")}}
        rows.append({"name": it["name"], "status": it["status"], "result": result,
                     "symbol_source": (it.get("source") or {}).get("symbol") or "", "footprint_source": (it.get("source") or {}).get("footprint") or "",
                     "height_mm": f"{info['height']:.2f}" if info.get("height") else "", "failures": "; ".join(msgs),
                     "warnings": "; ".join(warns), "allowed": "ai reviewer" if result == "ai_reviewed" else
                     "yes" if it.get("allow") else ""})
    from .approvals import post_check          # sign-off policy (approvals.json next to the plan) and dedupe status
    post_check(items, base, rows)
    return rows


def _split(failures):
    """A report row's "rule: msg; rule: msg" back into reasons (messages may contain "; " themselves)."""
    return [x for x in re.split(r"; (?=(?:%s): )" % "|".join(RULES), failures or "") if x]


RULES = ("files", "pins", "footprint", "height", "fields", "parity", "verify")   # check_item's add()


def parity_holds(msg):
    """Whether a KiCad / Altium parity difference holds the part. A 3D model on one side only is mechanical, never
    electrical: like a missing 3D height (rule since #137) it is a note to check, not a hold."""
    return not str(msg or "").startswith("3D model presence")


def allow_missing_3d(rules):
    """[release] allow_missing_3d = true (off by default): a part with no 3D height at all is never held for it, even
    with [release] height = "hold". A height that is there but implausible is still judged by [release] height."""
    return (rules.get("release") or {}).get("allow_missing_3d") is True


def plan_items(plan):
    """{name: item} of the plan file ({} when it cannot be read)."""
    try:
        items = json.loads(Path(str(plan)).read_text(encoding="utf-8")) if plan else []
    except (OSError, ValueError):
        items = []
    return {it.get("name"): it for it in items if isinstance(it, dict)} if isinstance(items, list) else {}


def reader_said(plan):
    """{part: [the librarian's own lines on why the datasheet reader built nothing]} from the plan file: a cross-check
    that disagreed, or a read that failed (its checks, a size the datasheet does not print). {} when there is none."""
    out = {}
    for it in plan_items(plan).values():
        lib = it.get("librarian") if isinstance(it.get("librarian"), dict) else {}
        lines = [str(x) for x in lib.get("review") or [] if str(x).startswith("cross-check disagree")]
        lines += [str(x) for x in lib.get("tried") or [] if re.match(r"datasheet(?: reader)?: failed \(", str(x))]
        if lines:
            out[it.get("name")] = lines
    return out


def with_reader(reasons, said):
    """A held part's explained reasons, with what the datasheet reader said first when the part has no symbol or no
    footprint and the reader already tried: "let the datasheet reader draw one" is no next step then. MCP1725 (the two
    reads disagreed), ESP32-S3-MINI-1 (its read failed a count check) and R-78E (no pad size printed) said only that
    (MCP test 2026-12-15); the reason was in review.md alone."""
    from . import messages as M
    if not said or not any(e["code"] in M.TRIED for e in reasons):
        return reasons
    out = M.explain_all(said)
    for e in reasons:
        if e["code"] in M.TRIED and not e.get("again"):       # (KiCad's server did not send its file: run again)
            text, fix = M.TRIED[e["code"]]
            e = dict(e, text=text, fix=fix)
        out.append(e)
    return out


def write_report(rows, stem, plan=""):
    stem = Path(stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    with open(stem.with_suffix(".csv"), "w", newline="", encoding="utf-8-sig") as f:
        cols = list(dict.fromkeys(k for r in rows for k in r)) or ["name", "status"]   # only some rows carry `approval`
        w = SS.DictWriter(f, fieldnames=cols, restval="")
        w.writeheader(); w.writerows(rows)
    from . import messages as M
    held = [r for r in rows if r["status"] == "held"]
    allowed = sum(r["result"] == "allowed" for r in rows)
    where = Path(str(plan)).parent.name if plan else ""
    md = [f"# Release check{': ' + where if where else ''}", "",
          f"**{M.plural(len(rows), 'part')}: {M.counts(r['status'] for r in rows)}.**"
          + (f" {allowed} of the ready ones {'was' if allowed == 1 else 'were'} released anyway." if allowed else ""), "",
          ("Held parts stay out of the library until they are fixed or released anyway." if held
           else "Nothing is held."), ""]
    if held:
        md += [f"## Held ({len(held)})", ""]
        said, items = reader_said(plan), plan_items(plan)
        for r in held:
            md += [f"### {r['name']}", ""]
            for e in with_reader(M.explain_all(_split(r["failures"]), items.get(r["name"])), said.get(r["name"])):
                md.append(f"- {e['text']}" + (f" {e['note']}" if e["note"] else "") + f"  \n  **Next:** {e['fix']}")
            md.append("")
    rest = [r for r in rows if r["status"] != "held"]
    if rest:
        md += [f"## Not held ({len(rest)})", "", "| Part | Status | Symbol from | Footprint from | Height |", "|---|---|---|---|---|"]
        md += [f"| {r['name']} | {M.status_word('allowed' if r['result'] == 'allowed' else r['status'])} | {M.source_word(r['symbol_source'])} | "
               f"{M.source_word(r['footprint_source'])} | {r['height_mm'] + ' mm' if r['height_mm'] else '-'} |" for r in rest]
        md.append("")
    warned = [r for r in rows if r["warnings"]]
    if warned:
        md += ["## Warnings (not held)", ""] + [f"- **{r['name']}**: {M.clean(r['warnings'])}" for r in warned]
    stem.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return stem


def print_result(rows, plan, stem, t=None):
    """The terminal view: one row per part (status, name, the reason in plain words), then the summary."""
    from . import messages as M, term as TM
    t = t or TM.Term()
    table, items = [], plan_items(plan)
    for r in rows:
        st = r["status"]                    # a pass that waits for sign-off (or is a duplicate) is not ready
        word = "released anyway" if r["result"] == "allowed" and st == "ready" else None
        reasons = _split(r["failures"]) if r["status"] == "held" else []
        why = M.explain_all(reasons, items.get(r["name"]))
        first = why[0]["text"] + (f" (+{len(why) - 1} more)" if len(why) > 1 else "") if why else ""
        table.append([t.status(st, word), r["name"], first])
        if t.verbose:                       # -v: every reason, each with its next step
            for k, e in enumerate(why):
                table += ([["", "", e["text"]]] if k else []) + [["", "", f"fix: {e['fix']}"]]
    t.table(table)
    from .parity import paste_note
    if less := paste_note((r["name"], [r["warnings"]]) for r in rows if r["status"] == "ready"):
        t.note(*less)
    held = [r["name"] for r in rows if r["status"] == "held"]
    from .cliutil import shell_word
    qp = shell_word(plan)                            # a folder with a space stays one word when pasted
    nxt = [(f"ecadlib review {qp}", "go through the held parts one by one")] if held else []
    if any(r["status"] == "awaiting_approval" for r in rows):
        nxt.append((f"ecadlib approve {qp} status", "who still has to sign off"))
    if not held:
        nxt.append((f"ecadlib kicad-export {qp} -o kicad --name mylib", "write the KiCad library"))
    t.summary(M.counts(r["status"] for r in rows) + (f"  (held: {', '.join(held[:5])}{' ...' if len(held) > 5 else ''})" if held else ""),
              written=[(str(stem.with_suffix(".md")), "release check report"), (str(plan), "library plan, statuses updated")],
              next=nxt)


def ask_reason(given, names, inp=input):
    """The reason for a release anyway: --reason, else asked for where a person is at a terminal. "" = none given."""
    reason = " ".join(str(given or "").split())
    if reason or sys.stdin is None or not sys.stdin.isatty():
        return reason
    try:
        return " ".join(inp(f"Why release {', '.join(names)} anyway? (recorded with your name) > ").split())
    except (EOFError, KeyboardInterrupt):
        return ""


def main(argv=None):
    import json
    ap = argparse.ArgumentParser(description="Check every plan item before it goes to Altium 365; hold back what fails")
    ap.add_argument("plan")
    ap.add_argument("--allow", action="append", default=[], help="part name to release despite its current failures (repeatable)")
    ap.add_argument("--unallow", action="append", default=[], help="remove an earlier --allow")
    ap.add_argument("-o", "--out", help="report stem (.md and .csv); default <plan dir>/release_check")
    ap.add_argument("--user", help="who gives the --allow (default: git config user.name/email); see approvals")
    ap.add_argument("--reason", help="why you release the --allow parts anyway (asked for in a terminal when left out); "
                                     "recorded with your name in the library's ledger")
    ap.add_argument("--rules", help="library rules file (default: ecadlib.toml found from the plan's folder or here)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON (plan, report, counts, rows)")
    a = ap.parse_args(argv)
    plan = Path(a.plan)
    from .fsutil import require_file
    require_file(plan)                         # before the lock and approvals: a mistyped path leaves nothing behind
    from .approvals import cli_plan_lock, load_policy, policy_error
    try:
        load_policy(plan.parent)               # a broken approvals file: say so, before anything is changed
    except ValueError as e:
        return policy_error("release-check", e)
    with cli_plan_lock(plan):                  # the web UI may be recording into this plan right now
        items = json.loads(plan.read_text(encoding="utf-8"))
        from .kicad_export import PlanError, check_plan
        try:                                   # {} / null / an entry without a name: refused, the plan not rewritten
            check_plan(items, plan)
        except PlanError as e:
            print(f"ecadlib release-check: {e}\n  hint: is this the right file? plan.json is written by "
                  f"`ecadlib librarian`", file=sys.stderr)
            return 2
        unknown = set(a.allow + a.unallow) - {i["name"] for i in items}
        if unknown:
            sys.exit(f"not in the plan: {', '.join(sorted(unknown))}")
        reason = ask_reason(a.reason, a.allow) if a.allow else ""
        if a.allow and not reason:             # review 2026-11-23 (2.4): who, when and why, or nothing is released
            print("ecadlib release-check: --allow needs your reason: add --reason \"why these parts may go out "
                  "despite the check\" (it is recorded with your name in the library's ledger)", file=sys.stderr)
            return 2
        rows = apply(items, plan.parent, a.allow, a.unallow, rules=a.rules)
        if a.allow:                            # record the person, so approvals can refuse self-approval
            from .approvals import identity, post_check, stamp_allow
            who = identity(a.user, cwd=plan.parent)
            stamp_allow(items, a.allow, who)
            record_allow(items, plan.parent, a.allow, who, reason)  # the proof the plan's allow block needs (allow_of)
            post_check(items, plan.parent, rows)
            record_releases(items, plan.parent, a.allow, who)       # change control: revision 1 of what was released
        if a.unallow:
            from .approvals import identity
            record_unallow(plan.parent, a.unallow, identity(a.user, cwd=plan.parent))
        write_text_atomic(plan, json.dumps(items, indent=2))
        from .librarian import refresh_review
        refresh_review(plan, items)
        if a.allow or a.unallow:
            from . import timing
            timing.mark_review(plan.parent, "allow")
        stem = write_report(rows, a.out or plan.parent / "release_check", plan)
    held = sum(r["status"] == "held" for r in rows)
    if a.json:                                 # stable shape: docs/command-line.md "Machine-readable output (--json)"
        st = ("ready", "held", "awaiting_approval", "duplicate")
        print(json.dumps({"plan": str(plan), "report": str(stem.with_suffix(".md")),
                          "counts": {s: sum(r["status"] == s for r in rows) for s in st}, "rows": rows}, indent=2, default=str))
        return 2 if held else 0
    print_result(rows, plan, stem)
    return 2 if held else 0


if __name__ == "__main__":
    sys.exit(main())
