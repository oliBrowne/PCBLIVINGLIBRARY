"""Altium Database Library (DbLib) rows and INI text.

Altium .SchLib/.PcbLib are binary OLE compound files; the parts *database* Altium reads through a .DbLib file
(OLE DB / ODBC) is built from the rows here. `ecadlib dblib-sync` (altium_dblib_sync) writes the library from a
librarian plan.json: the .xlsx tables, the .DbLib next to them and the parts' model files.

Column names use Altium's reserved DbLib names ([Library Ref], [Library Path], [Footprint Ref],
[Footprint Path], [Description]) plus parameters (Part Number = key, Value, Comment, Manufacturer,
Manufacturer Part Number, Supplier 1/Supplier Part Number 1, ComponentLink1URL/Description).
See docs/altium.md for what is verified vs assumed about the .DbLib INI keys."""
import re, sys

import pandas as pd

from .altium_lib import file_stem, lib_name, not_cp1252, storable
from .bom_triage import placeholder_mpn, ref_keys
from .kicad_index import CHIP_CODES, norm_mpn, package_of, parse_value, r_in_front, two_readings, unglue

PLAIN_VALUE = re.compile(r"(\d+(?:[.,]\d+)?\s*[pnuµμmkKMGR]?|\d+[pnuµμmkKMGR]\d+)\s*(?:F|H|Ω|R|ohms?)?", re.I)   # '4k7',
                                                                  # '100nF': only a value (not '100nF 50V')

COLUMNS = ["Part Number", "Library Ref", "Library Path", "Footprint Ref", "Footprint Path",
           "Description", "Value", "Comment", "Manufacturer", "Manufacturer Part Number",
           "Supplier 1", "Supplier Part Number 1", "Supplier 2", "Supplier Part Number 2",
           "ComponentLink1Description", "ComponentLink1URL", "ComponentLink2Description", "ComponentLink2URL"]
RESERVED = {"Library Ref", "Library Path", "Footprint Ref", "Footprint Path", "Description"}
CATEGORY = {"R": "Resistors", "C": "Capacitors", "L": "Inductors", "D": "Diodes", "Q": "Transistors",   # whole prefix:
            "Y": "Crystals", "J": "Connectors", "P": "Connectors", "U": "ICs",                         # LED1 is not an L,
            "LED": "Diodes", "IC": "ICs", "CN": "Connectors", "JP": "Connectors"}                      # CN1 not a C
GENERIC_SYMBOL = {"Resistors": "Resistor", "Capacitors": "Capacitor", "Inductors": "Inductor"}
# what a source's category says (EasyEDA / LCSC "Resistors, R0603", "Chip Resistor - Surface Mount") or a chip
# footprint / package (R_0603_1608Metric, R0603), for a line whose designator says nothing (the menu's "Add part from
# MPN" writes U1, U2 ...). The category noun ends the phrase: "MOSFET driver", "Resistor Networks" are not one.
KIND_WORDS = (("Resistors", r"resistors?"), ("Capacitors", r"capacitors?"), ("Inductors", r"inductors?|ferrite beads?"),
              ("Crystals", r"crystals?"), ("Connectors", r"connectors?"))
KIND_FP = {"R": "Resistors", "C": "Capacitors", "L": "Inductors"}
IC_PACKAGE = (r"(?i)(?:SOT|SOIC|H?T?SSOP|V?SSOP|MSOP|SOP|[VWU]?QFN|[VWU]?DFN|[VWU]?SON|[LT]?QFP|F?BGA|LGA|W?LCSP|"
              r"P?DIP|TO-|SC-?70|SOD)")
CHIP_SIZES = "01005|0201|0402|0603|0805|1008|1206|1210|1812|2010|2220|2512"


# a distributor's own category name (LCSC / Mouser / JLCPCB write it inside the text: "... 0402 Multilayer Ceramic
# Capacitors MLCC - SMD/SMT ROHS", "... N-Channel SOT-23 MOSFETs ROHS"), matched as written (title case, whole words)
SOURCE_CATEGORY = (("Capacitors", r"Multilayer Ceramic Capacitors|Ceramic Capacitors|Aluminum Electrolytic Capacitors|"
                                  r"Tantalum Capacitors|Film Capacitors|Polymer Capacitors"),
                   ("Inductors", r"Power Inductors|Ferrite Beads|Inductors \(SMD\)"),
                   ("Transistors", r"MOSFETs|Bipolar Transistors|Digital Transistors|JFETs|IGBTs"),
                   ("Diodes", r"Light Emitting Diodes|LEDs|LED Indication - Discrete|Schottky (?:Barrier )?Diodes|Zener Diodes|Switching Diodes|"
                              r"Rectifiers|TVS Diodes|ESD and Surge Protection \(TVS/ESD\)"),
                   ("Crystals", r"Crystals"),
                   ("Connectors", r"USB Connectors|Pin Headers|Female Headers|Wire To Board Connector|"
                                  r"Board to Board Connectors|IDC Connectors|Screw Terminal Blocks"))
# DigiKey's all-caps description codes: "CAP CER 0.1UF 16V X7R 0402", "MOSFET N-CH 30V 5.7A SOT23-3"
DIGIKEY_CODE = (("Capacitors", r"CAP (?:CER|TANT|ALUM|FILM|POLY)"), ("Resistors", r"RES(?: SMD| THICK| THIN)? \d"),
                ("Inductors", r"(?:FIXED )?IND \d|FERRITE BEAD"), ("Transistors", r"MOSFET [2NP]|TRANS (?:NPN|PNP|2NPN|2PNP)"),
                ("Diodes", r"LED [A-Z]|DIODE |TVS DIODE"), ("Crystals", r"CRYSTAL \d"), ("Connectors", r"CONN "))
PASSIVE_KINDS = ("Resistors", "Capacitors", "Inductors")


def source_kind(descriptions=()):
    """The table a source's own category name or DigiKey code says, else None."""
    for d in descriptions:
        t = re.sub(r"\s+", " ", str(d or "")).strip()
        for cat, rx in DIGIKEY_CODE:
            if t == t.upper() and re.match(rf"(?:{rx})", t):
                return cat
        for cat, rx in SOURCE_CATEGORY:
            if re.search(rf"(?<![\w-])(?<!(?i:for) )(?<!(?i:with) )(?<!(?i:of) )(?<!(?i:integrated) )(?<!(?i:internal) )(?<!(?i:built-in) )(?:{rx})(?![\w-])", t):   # not "driver for MOSFETs"
                return cat
    return None


# '10 OHM', '1 uF', '2.2 KOHM': a number and its unit apart. A kilo-ohm only: DigiKey's upper-case 'MOHM' is milliohms
# (an inductor's DCR, '425 MOHM'), so an M before OHM is never read as a value
_UNIT_WORD = re.compile(r"(?:k?(?:ohms?|Ω)|[pnuµμm]?[fh])", re.I)
_BEAD = re.compile(r"bead|ferrite", re.I)


def description_value(desc, cat):
    """The value a resistor / capacitor / inductor line's description names when its BOM has no Value column
    ('RES 10K OHM 1% 0603' -> '10K', 'CAP CER 0.1UF 16V X7R' -> '0.1UF', 'FIXED IND 4.7UH 800MA' -> '4.7UH'), as the
    description spells it. Only a value in the part's own unit counts (16V, 800mA, 1/10W, 1%, X7R, 0402 are none of
    it; a bead's impedance is its value). None, or two different values ('4.7K or 10K'): '' -- nothing is guessed."""
    found = description_values(desc, cat)
    return next(iter(found.values())) if len(found) == 1 else ""


# units written out in words: '10 KILO OHM', '1 Meg', '0.47 microfarad', '4.7 MFD' (micro in every old list)
_SPELLED = [(re.compile(rf"(?i)(?<=\d)\s*-?\s*(?:{word})(?![a-z])"), unit) for word, unit in (
    (r"kilo[\s-]*ohms?", "kohm"), (r"meg(?:a?[\s-]*ohms?)?", "Mohm"), (r"micro[\s-]*farads?|mfd", "uF"), (r"nano[\s-]*farads?", "nF"),
    (r"pico[\s-]*farads?|mmfd", "pF"), (r"micro[\s-]*henr(?:y|ys|ies)", "uH"), (r"nano[\s-]*henr(?:y|ys|ies)", "nH"))]
# 'CAP CER 104 50V', 'MLCC 0603 X7R 104': a capacitor's three digit code right behind its words, not '105 C' or '-55 to 125', or at the start with its
# tolerance ('104K 50V')
_CAP_CODE = re.compile(r"(?i)(?<![\w-])((?:(?:CAP(?:ACITORS?)?|CER(?:AMIC)?|MLCC|SM[DT]|CHIP|\d{4}|[XYZ]\d[A-Z]|C0G|NP0|\d+V)[\s,]+)+|^\s*(?=\d{3}[JKM](?!\w)))(\d{2}[1-7])"
                       r"(?:[JKM](?!\w)|(?=\s*(?:$|[,;/)]|\d|[XYZ]\d|C0G|NP0|SM[DT]|[JKM]\b)))")
_ODD_OHMS = re.compile(r"(?i)\d+(?:\.\d+)?(?:m?r|e)|\d+r\d+")         # '22r', '0.1r', '20mR', '22E', '4r7'
# 'same part as R18/R19', 'CH2 shunt (as R2)', 'dropper (with R75 470R)', 'across C12 10uF': other parts of the board and their
# value, not 0.18 ohm ('SHUNT R10 1%' is one)
_OTHER_PART = re.compile(r"(?i)(?<![\w-])(?:(as|like|for|replac(?:es|ing))|than|see|with|across|near|from|of|to)\s+(?:the\s+)?"
                         r"(?:R|C|L|FB)[1-9]\d{0,3}(?![\w.])(?:\s*(?:[/,&+-]|and|or|to)\s*(?:R|C|L|FB)[1-9]\d{0,3}(?![\w.]))*"
                         r"(?(1)|(?:\s*[=:(]?\s*\d+(?:[.,]\d+)?\s?(?:[km]?(?:r|ohms?|Ω)|k|[pnuµμm]?[fh])\d*(?![A-Za-z\d]))?)")


def _apart(word):
    """The parts of one word of a description: '0603,10k' -> '0603', '10k'; '50V/X7R' -> '50V', 'X7R'; '10k1%/0603', '10k1/4W' -> '10k', '1%', '0603' ..."""
    while re.match(r"(?:\d{4,}|\D[^,]*),", word):
        head, _, word = word.partition(",")
        yield from _apart(head)
    cut = unglue(word)
    parts = word.split("/") if cut == word else re.split(r" |/(?!\d+W)", cut)
    if len(parts) == 1:
        yield word.replace("\ue001", "/")
    for part in parts if len(parts) > 1 else ():
        yield from _apart(part)


def _numbers(desc, cat, loose=False):
    """Every number of a description that reads as a value of the kind: [{(category, value '%.6g'): its spelling}], one dict
    a number with each way it can be read. A comma between digits is a decimal one ('4,7k'; '0603,10k' is two cells);
    '4,700PF' and '4 700 pF' are 4.7 pF or 4.7 nF, '5MOHM' in capitals milliohms (DigiKey) or megohms: both."""
    from .librarian import passive_value
    from .mpn_decode import value_reads
    from .stdparts import CAPITAL_M
    desc = _OTHER_PART.sub(" ", str(desc or ""))
    for word, unit in _SPELLED:
        desc = word.sub(unit, desc)
    if loose and cat == "Capacitors":
        desc = _CAP_CODE.sub(lambda m: f"{m[1]}{int(m[2][:2]) * 10 ** int(m[2][2])}pF", desc)
    loose, toks, numbers = loose and cat == "Resistors", [], []
    text = re.sub(r"(?<![\w.,])[1-9]\d{0,2}(?:[ \u00a0]\d{3})+(?!\d)", lambda m: re.sub(r"\s", "\ue000", m.group(0)), desc)
    text = re.sub(r"(?<![\w.,])\d{1,3}(?:,\d{3}){2,}(?![\d,])", lambda m: m.group(0).replace(",", ""), text)      # '1,000,000 OHM'
    if loose:                                             # '10 k', '22 r', '20 mOhm' (not '890/R')
        text = re.sub(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s+(k|m?r|mohms?)(?![A-Za-z\d])", r"\1\2", text, flags=re.I)
    text = re.sub(r"(?i)(?<=[-_]\d)/(?=\d+W(?![A-Za-z\d]))", "\ue001", text)    # '10K-1%-1/16W' is one word, not '10K-1%-1' and '16W'
    for t in (t for word in re.split(r"[\s;()\[\]]+|(?<!\d),|,(?!\d)", text) for t in _apart(word)):
        m = re.match(r"\d+,\d+", t)                                  # ('10,22k': no value has four digits)
        toks += [t] if t and not (m and len(m.group(0).replace(",", "").strip("0")) > 3 and not two_readings(t)) else []
    cats = (cat, "Resistors") if cat == "Inductors" and _BEAD.search(str(desc or "")) else (cat,)
    for i, t in enumerate(toks):
        if re.fullmatch(r"\d+(?:[.,]\d+|(?:\ue000\d{3})+)?", t) and i + 1 < len(toks) and _UNIT_WORD.fullmatch(toks[i + 1]):
            t = f"{t} {toks[i + 1]}"
        m = re.match(r"\d{1,3}(?:\ue000\d{3})+", t)                # ('10 000 ohm'; '4 700 ohm' can be two numbers too)
        reads = two_readings(t) or [t.replace("\ue000", "")] + ([t[m.end() - 3:]] if m and t[m.end() - 3:m.end()] != "000" else [])
        if CAPITAL_M.search(t) and cat != "Inductors":
            reads = [r.replace("MOHM", big + "ohm") for r in reads for big in "mM" if "MOHM" in r]
        number = {}
        for t in reads:
            for c in cats:
                raw = t.replace(" ", "")
                v = passive_value(raw, c)
                if v is None and c != "Resistors":                    # '0.1UF', '4.7UH': BOM capitals
                    v = passive_value(raw.lower(), c)
                if v is None and loose and (_ODD_OHMS.fullmatch(raw) or re.fullmatch(r"\d+(?:\.\d+)?m[Oo]hms?", raw)):
                    v = next(iter(value_reads(raw, c)), None)
                if v is not None:
                    number.setdefault((c, f"{v:.6g}"), t)
                    break
        numbers += [number] if number else []
    return numbers


def description_values(desc, cat, loose=False):
    """Every value description_value reads in a description: {(category, value '%.6g'): its spelling}. loose: a
    resistor's odd spellings too ('22r', '10 k', '20 mOhm', '22E') and a capacitor's code ('CAP CER 104'), for a comparison
    only (a hold), never for a Value.
    A number that reads two ways gives both values, so it fills nothing and clashes only with a value that is neither."""
    found = {}
    for number in _numbers(desc, cat, loose):
        for k, said in number.items():
            found.setdefault(k, said)
    return found


def description_agrees(desc, cat, value):
    """Whether every value a description names can be read as this one; None when it names none."""
    said = [x for n in _numbers(desc, cat) if (x := [float(v) for c, v in n if c == cat])]
    return all(any(abs(x - value) <= 1e-6 * max(abs(x), abs(value), 1e-15) for x in n) for n in said) if said else None


def kind_of(descriptions=(), footprints=()):
    """Resistors / Capacitors / Inductors / Crystals / Connectors / Transistors / Diodes from a source's category
    words or a chip footprint, else None."""
    semi = any(re.match(IC_PACKAGE, str(f or "").rpartition(":")[2].strip()) for f in footprints)
    got = source_kind(descriptions)
    if got and not (semi and got in PASSIVE_KINDS):     # a MOSFET is in a SOT-23; a "capacitor" in one is not a capacitor
        return got
    for d in descriptions if not semi else ():  # an SOT-23 / MSOP part is not filed by its words ("Precision
        parts = [p.strip() for p in re.split(r",|;| - ", re.sub(r"\([^)]*\)", "", str(d or "")))]
        for cat, rx in KIND_WORDS:
            if re.fullmatch(rf"(?:[\w/&-]+\s+){{0,3}}(?i:{rx})(?:\s+[A-Z]{{2,5}})?", parts[0]):
                return cat                  # Matched Resistors", "Programmable Resistor" are ICs)
    if any(re.fullmatch(CHIP_SIZES, str(f or "").strip()) for f in footprints):
        for cat, rx in KIND_WORDS[:3]:      # a bare chip size (LCSC's package "0603") and the noun anywhere in the
            if any(re.search(rf"\b(?i:{rx})\b", str(d or "")) for d in descriptions):     # text: "... Chip Resistor"
                return cat
    for f in footprints:                    # not "easyeda:C7593": that is an LCSC part number (an NE555), not C 7593
        lib, _, name = str(f or "").rpartition(":")
        if lib.lower() not in ("easyeda", "lcsc") and re.match(
                rf"^([RCL])(?:{CHIP_SIZES}|_(?:{CHIP_SIZES})_\d{{4,5}}Metric)(?:_|$)", name.split(" ")[0]):
            return KIND_FP[name[0]]
    return None


def sensor_folder(ln, t, mpn, cat, fp=""):
    """'Thermistors' / 'Varistors' for a line stdparts.sensor_kind calls one (its words, its part number's series or
    a TH / NTC / PTC designator), else None. Only a line filed as a resistor or as nothing yet (R, U?, no designator):
    an IC whose text says 'NTC input' is no thermistor, nor a part on an IC package. t: the line's part search row."""
    from . import stdparts as SP
    got = t if t is not None else {}
    lands = [fp, got.get("local_footprint"), got.get("package")]
    if cat not in ("Resistors", "ICs", "Misc") or any(re.match(IC_PACKAGE, str(f or "").rpartition(":")[2].strip())
                                                      for f in lands if isinstance(f, str)):
        return None
    words = (ln.get("value"), ln.get("description"), got.get("src_description")) if cat != "ICs" else ()
    kind = SP.sensor_kind(words, "" if placeholder_mpn(mpn) else mpn, ln.get("designator", ""))
    return SP.SENSOR_FOLDER.get(kind) if kind not in (None, "conflict") else None


def _safe_name(s, notes):
    """lib_name(s), or for a name Altium can't store (CJK text) the same name with those characters as '_' and a note
    saying so: one such part must not stop the whole library. The part is then held (df.attrs["unstorable"],
    altium365.plan -> release check). Look-alikes cp1252 holds (Greek mu, fullwidth, zero-width) are mapped by
    altium_lib.storable first and need no note."""
    try:
        return lib_name(s)
    except ValueError as e:
        t = re.sub(r"[\x00-\x1f\x7f]", "_", storable(s))
        safe = "".join("_" if not_cp1252(ch) else ch for ch in t)
        notes.append(f"{e}: named {safe!r} instead")
        return lib_name(safe)


IPC_IC = re.compile(r"^(SOIC|QFP|QFN|SON|DFN|SOT)(\d{2,3})P(\d{3,4})X(\d{3,4})(?:X(\d{2,4}))?(?:X\d{2,4})?-(\d{1,3})[NLM]?$",
                    re.I)


def _ipc_land(name):
    """An IPC-7351 IC land name (Altium's footprint wizard) written the way the free-text reader takes it: family,
    pitch, pins and body ('QFP50P900X900X160-48N' -> 'QFP-48 7x7mm P0.5mm', the 9 mm lead span less the leads;
    'SOIC127P600X175-8N' -> 'SOIC-8 (3.9mm Width) P1.27mm' from its 6 mm span; 'QFN50P300X300X100-17N' ->
    'QFN-16-1EP 3x3mm P0.5mm', the odd pin its thermal pad; 'SOT95P280X145-5N' -> 'SOT-23-5'). Other names: None."""
    m = IPC_IC.match(name)
    if not m:
        return None
    fam, pitch, d1, d2, d3, pins = m.group(1).upper(), int(m.group(2)) / 100, int(m.group(3)) / 100, \
        int(m.group(4)) / 100, m.group(5), int(m.group(6))
    if fam == "SOT":                            # SOT{pitch}P{span}X{height}-{pins}
        if abs(pitch - 0.95) > 0.01 or pins not in (3, 5, 6):
            return None
        return ("TSOT-23" if d2 <= 1.1 else "SOT-23") + ("" if pins == 3 else f"-{pins}")
    ep = "-1EP" if pins % 2 else ""             # IPC counts the thermal pad as a pin
    pins -= pins % 2
    if fam == "QFP":                            # QFP{pitch}P{span}X{span}X{height}-{pins}: body = span less 2 mm
        body = f" {d1 - 2:g}x{d2 - 2:g}mm"
    elif fam == "SOIC":                         # SOIC{pitch}P{span}X{height}-{pins}: JEDEC body for the span
        w = next((w for span, w in ((6.0, 3.9), (7.9, 5.3), (10.3, 7.5)) if abs(d1 - span) <= 0.25), None)
        body = f" ({w if w else round(d1 - 2.1, 2)}mm Width)"
    else:                                       # QFN / SON / DFN{pitch}P{body}X{body}X{height}-{pins}
        if not d3:
            return None
        body = f" {d1:g}x{d2:g}mm"
    return f"{fam}-{pins}{ep}{body} P{pitch:g}mm"


def _land_canon(name):
    """A footprint field as the package it names: a known alias as its land ('DO-214AC' -> 'D_SMA', 'TO-236' ->
    'SOT-23'), a distributor's pins-first name the family's way ('48-LQFP' -> 'LQFP-48', '8-SOIC'), ST's 'SO8N', an
    IPC-7351 name (_ipc_land, R-B2-5)."""
    from . import stdparts as SP
    name = _ipc_land(name) or name
    key = SP._norm(name)
    hit = SP.ALIASES.get(key) or SP.DIODE_ALIASES.get(key)
    if hit and key not in SP.AMBIGUOUS:
        return hit
    fams = "|".join(sorted(SP.FAMILIES, key=len, reverse=True))
    name = re.sub(rf"^(\d{{1,3}})[-_ ]?({fams})(?![A-Za-z0-9])", r"\2-\1", name, flags=re.I)
    return re.sub(r"^(SO-?\d{1,2})N(?![A-Za-z0-9])", r"\1", name, flags=re.I)


def _ic_land(name):
    """IC family attributes of a land name (stdparts' free-text reading), the family written one way: SO / SOP-8/14/16
    are JEDEC SOIC unless a body says otherwise, a bare 'QFP' is any QFP of the count. -> dict or None."""
    from . import stdparts as SP
    a = SP._free_attrs(name)
    if not a:
        return None
    if a["fam"] == "SO" or a["fam"] == "SOP" and a["pins"] in (8, 14, 16):
        a["fam"] = "SOIC"
    a["leadless"] = a["fam"] in SP.NO_LEAD
    a["width"] = _body_width(name, a)
    return a


def _body_width(name, attrs):
    """The body width (mm) a land name states, or None: a distributor's '(0.209", 5.30mm Width)', '208 mil', EasyEDA's
    'L5.0-W4.0', or the first figure of a KiCad-style 'W x L' body ('TSSOP-8_4.4x3mm' is 4.4 wide, 3 long)."""
    t = str(name or "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*mm\s*Width", t, re.I)
    if m:
        return float(m.group(1))
    m = re.search(r"(?<![\d.])(0?\.\d{2,3})\s*(?:\"|''|in\b|inch)", t, re.I)
    if m:
        return round(float(m.group(1)) * 25.4, 2)
    if attrs.get("body_w"):
        return attrs["body_w"]
    m = re.search(r"(?<![A-Z])L\d+(?:\.\d+)?-W(\d+(?:\.\d+)?)", t)
    if m:
        return float(m.group(1))
    m = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX\u00d7*]\s*\d+(?:\.\d+)?", t)
    return float(m.group(1)) if m else None


def _family_width(attrs):
    """The one body width a body-less IC name can mean: JEDEC's 3.9 mm SOIC (7.5 mm for SOIC-W), else the width when
    every KiCad package of that family and pin count has the same one ('LQFP-48' is 7 mm; 'QFN-20' is 3, 3.5, 4 or
    5 mm: None, the name does not say which land)."""
    from . import stdparts as SP
    if attrs["fam"] == "SOIC":
        return 7.5 if attrs["w"] else 3.9
    fams = SP.QUAD_LEADED if attrs["fam"] == "QFP" else {attrs["fam"]}
    ws = {float(SP.NAME_RE.match(n).group("a")) for g, n in SP._generic()
          if g["fam"] in fams and g["pins"] == attrs["pins"] and g["w"] == attrs["w"]}
    return ws.pop() if len(ws) == 1 else None


# packages of one pin count that distributors suffix with it anyway (Mouser 'SOT-363-6'): the suffix says nothing
_FIXED_COUNT = {"SOT-363": 6, "SOT-353": 5, "SOT-323": 3, "SOT-563": 6, "SOT-666": 6, "SC-70": 3}
_DIP_ROW = {"0.300": 7.62, "7.62": 7.62, "0.400": 10.16, "10.16": 10.16, "0.600": 15.24, "15.24": 15.24}


def _distributor_alias(name):
    """A distributor's spelling of a land as KiCad's, or the name unchanged (R-FX17-3): DigiKey's 'TO-252-3, DPak
    (2 Leads + Tab), SC-63' and Mouser's 'DPAK-3' (terminals counted with the tab) are TO-252-2, 'D2PAK-3' TO-263-2;
    LCSC's 'TO-252-2(DPAK)' drops its bracketed alias; 'SOT-363-6' drops a count its package always has; '8-DIP
    (0.300", 7.62mm)' is DIP-8_W7.62mm; 'SOIC-Wide-16' is SOIC-16W."""
    t = str(name or "").strip()
    m = re.search(r"\((\d+)\s*Leads?\s*\+\s*Tab\)", t, re.I)
    fam = "TO-263" if re.search(r"D2\s*PAK|TO-?263", t, re.I) else "TO-252" if re.search(r"(?<![0-9A-Z])DPAK|TO-?252", t, re.I) else None
    if m and fam:
        return f"{fam}-{m.group(1)}"
    m = re.fullmatch(r"D(2)?PAK-?3", t, re.I)
    if m:
        return "TO-263-2" if m.group(1) else "TO-252-2"
    m = re.fullmatch(r"(\d{1,2})-P?DIP\s*\(\s*([\d.]+)\s*(?:\"|in)?\s*,\s*([\d.]+)\s*mm\s*\)", t, re.I) or \
        re.fullmatch(r"P?DIP-?(\d{1,2})\s*\(\s*([\d.]+)\s*(?:\"|in)?\s*,\s*([\d.]+)\s*mm\s*\)", t, re.I)
    if m and _DIP_ROW.get(m.group(2)) and _DIP_ROW.get(m.group(2)) == _DIP_ROW.get(m.group(3)):
        return f"DIP-{m.group(1)}_W{_DIP_ROW[m.group(2)]:.2f}mm"
    m = re.fullmatch(r"SOIC-?W(?:ide)?-?(\d{1,2})", t, re.I)
    if m:
        return f"SOIC-{m.group(1)}W"
    m = re.fullmatch(r"(.*?[A-Za-z0-9])\s*\(\s*[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*\s*\)", t)
    if m:                                       # 'TO-252-2(DPAK)': the name, its alias in brackets
        t = m.group(1)
    m = re.fullmatch(r"(SOT-?\d{3}|SC-?70)-(\d)", t, re.I)
    if m and _FIXED_COUNT.get(re.sub(r"^(SOT|SC)-?", r"\1-", m.group(1).upper())) == int(m.group(2)):
        return m.group(1)
    return t


QFN_LANDS = {"QFN", "VQFN", "WQFN", "UQFN", "TQFN", "HVQFN"}
# stdparts' power packages and distributors' 'Power' + leadless names ('8-PowerTDFN', 'PowerVSON-8')
POWER_LAND = re.compile(r"(?<![A-Za-z])Power[A-Z]*(?:DFN|SON|SOIC|SO|SSO|QFN)|(?<![A-Za-z])Power[-_ ]SO(?:IC|P)?[-_ ]?8(?!\d)|"
                        r"(?<![A-Za-z])SO(?:IC|P)?[-_ ]?8(?:[-_ ]?FL|[-_ ]Power)(?![a-z])|flat[-_ ]?leads?(?![a-z])|"
                        r"(?<![A-Za-z])[TH]SON(?![a-z])", re.I)      # ('Power SO8', 'SO8-FL', 'TSON SO8': no SOIC-8 either)


def lands_differ(a, b):
    """Two BOM footprint fields that name two lands (R_0603_1608Metric vs R_0402_1005Metric, SOIC-8 vs SOIC-8-1EP_..),
    not one land written two ways ('0603' vs 'Resistor_SMD:R_0603_1608Metric'; R-FX10-2: 'LQFP-48_7x7mm' vs '48-LQFP'
    or 'QFP-48', 'SOIC-8_3.9x4.9mm' vs 'SO-8' / '8-SOIC' / EasyEDA's 'SOIC-8_L5.0-W4.0-P1.27..', 'D_SMA' vs 'DO-214AC').
    IC packages compare by family, pin count, wide body, exposed pad, and body and pitch where both give them. An empty
    field says nothing."""
    from .kicad_index import EP_FAMILY, EP_HINT, EP_NAME, LAND_VARIANT
    from . import stdparts as SP
    a, b = (str(x or "").split(":")[-1].strip() for x in (a, b))
    if not a or not b or a.casefold() == b.casefold():
        return False
    if bool(LAND_VARIANT.search(a) or SP.LAND_VARIANT.search(a)) != bool(LAND_VARIANT.search(b) or SP.LAND_VARIANT.search(b)):
        return True                             # the hand-solder / thermal-via copy of a land is another land
    ca, cb = _land_canon(_distributor_alias(a)), _land_canon(_distributor_alias(b))
    if ca.casefold() == cb.casefold():
        return False
    if any(SP.POWER_PKG.search(x) or POWER_LAND.search(x) for x in (a, b)):   # PowerPAK SO-8, LFPAK56: not the SOIC
        one = lambda n: re.sub(r"SINGLE$", "", SP._norm(n))          # 'PowerPAK SO-8' is KiCad's _Single, not _Dual
        return one(ca) != one(cb)

    def ep(n, attrs):
        return bool(EP_NAME.search(n) or EP_HINT.search(n) or EP_FAMILY.search(n) or (attrs or {}).get("ep"))

    ia, ib = _ic_land(ca), _ic_land(cb)
    if ia and ib:
        if SP.NAME_RE.match(ca) and SP.NAME_RE.match(cb):
            return True                         # two KiCad names of one family: two lands
        if (ia["fam"], ia["pins"]) != (ib["fam"], ib["pins"]) and not (
                ia["pins"] == ib["pins"] and ({ia["fam"], ib["fam"]} & {"QFP"} and {ia["fam"], ib["fam"]} <= SP.QUAD_LEADED
                                              or {ia["fam"], ib["fam"]} <= QFN_LANDS)):
            return True                         # QFP is any quad flat pack; VQFN / WQFN the QFN land, lower
        wa, wb = ia["width"] or _family_width(ia), ib["width"] or _family_width(ib)
        if wa is None or wb is None or abs(wa - wb) > 0.15:
            return True                         # 5.3 mm is not 3.9 mm; a bare name of a family of several widths
        ea, eb = ep(ca, ia), ep(cb, ib)
        if ea != eb and not (ib if ea else ia)["leadless"]:
            return True                         # a bare leadless name ('QFN-20') does not say there is no pad
        if ia["body"] and ib["body"] and any(abs(x - y) > 0.15 for x, y in zip(ia["body"], ib["body"])):
            return True
        if ia["pitch"] and ib["pitch"] and abs(ia["pitch"] - ib["pitch"]) > 0.01:
            return True
        if ia["epsize"] and ib["epsize"] and any(abs(x - y) > 0.05 for x, y in zip(ia["epsize"], ib["epsize"])):
            return True
        return False
    pa = package_of(ca)
    if pa != package_of(cb):
        return True
    if pa is None:                              # no rule reads either name (TO-263 / TO-252, SOT-563 / SOT-363): one
        return SP._norm(ca) != SP._norm(cb)     # land only when they are one name ('TO-263' / 'TO263'), R-B2-2
    if bool(EP_NAME.search(ca) or EP_HINT.search(ca)) != bool(EP_NAME.search(cb) or EP_HINT.search(cb)):
        return True
    return "_" in ca and "_" in cb              # two full land names of one package: two lands ('_HandSolder')


def _fields_differ(key, a, b):
    """Two lines' Value / MPN / supplier number that name two things: 10k vs 1k, SMAJ5.0A vs SMAJ50A. One thing written
    two ways is not ('100nF' / '0.1uF', 'TPS62133RGTR' / 'tps62133-rgtr', 'C1525' / ' C1525'). An empty one says nothing."""
    a, b = str(a or "").strip(), str(b or "").strip()
    if not a or not b:
        return False
    if key == "Value":
        va, vb = parse_value(a, True), parse_value(b, True)
        if va[0] is not None and vb[0] is not None and not two_readings(a) and not two_readings(b):
            return abs(va[0] - vb[0]) > 1e-9 * max(abs(va[0]), abs(vb[0])) or bool(va[1] and vb[1] and va[1] != vb[1])
    return re.sub(r"[\s-]", "", a).casefold() != re.sub(r"[\s-]", "", b).casefold()


# 'R40A' is no unit of R40 on a resistor, and 'C1-6' may be C1 of a panel's sixth board: neither is the designator itself
_NOT_ITSELF = re.compile(r"(?i)(?<![A-Z0-9])[A-Z]+\d+(?:[A-Z]|[A-Z]?-\d+[A-Z]?)(?![A-Z0-9])")


def _two_values(cat, a, b):
    """The Values of two lines read as two different quantities of a resistor, capacitor or inductor (10k and 22k; not a
    value and a chip size or a word): both lines cannot be right about one designator."""
    from .stdparts import _line_value
    kind = {"Resistors": "R", "Capacitors": "C"}.get(cat)
    x, y = (None if str(v).strip() in CHIP_CODES else _line_value(v, kind) if kind else parse_value(v) for v in (a, b))
    return x is not None and y is not None and abs(x - y) > 1e-9 * max(abs(x), abs(y))


def prior_names(items):
    """{plan item name: {mpn, manufacturer, value, named_for, folder, land}} of an existing plan, for to_rows(prior=...)."""
    def par(i, name):
        return next((str(p.get("value") or "") for p in i.get("parameters") or []
                     if isinstance(p, dict) and p.get("name") == name), "")
    out = {}
    for i in items or []:
        if isinstance(i, dict) and i.get("name"):
            fp = i.get("footprint") if isinstance(i.get("footprint"), dict) else {}
            out[i["name"]] = {"mpn": par(i, "Manufacturer Part Number"), "manufacturer": par(i, "Manufacturer"),
                              "value": par(i, "Value"), "named_for": str(i.get("named_for") or ""), "folder": str(i.get("folder") or ""),
                              "land": str(fp.get("kicad") or fp.get("ref") or "")}
    return out


def keep_apart(lines, items):
    """Two parts of one Value and no number that were released on two lands (1N4148W on SOD-123 and on SOD-323) stay two: the
    number read from that Value would make their lines one part, so it is taken off again. items: the plan so far."""
    from .change_gate import released
    lands = {}
    for p in prior_names(i for i in items if isinstance(i, dict) and released(i)).values():
        if p["value"].strip() and not p["mpn"].strip():
            lands.setdefault(norm_mpn(p["value"]), set()).add(p["land"])
    for ln in lines:
        if ln.get("mpn_from") and len(lands.get(norm_mpn(ln["mpn"]), ())) > 1:
            del ln["mpn"], ln["mpn_from"]


def _respelt(prior, key, value, maker, folder, land):
    """The released name of this MPN when this line is that part with its value written another way (R-FL-4: 10k ->
    10K0, 100nF -> 0.1uF): same MPN, maker, folder and land, a value that reads the same but is typed otherwise than
    where the name was made (named_for: the run after the first one finds the new spelling in the plan).
    So does a part that was named by its number because nothing said its value: the BOM has a Value now, or its
    description is read better.
    A value that changed, or another maker or land, names another part: None (the naming rules as before)."""
    def typed_anew(p):
        return str(p.get("named_for") or p.get("value")).strip() != str(value).strip() and \
            not _fields_differ("Value", p.get("value"), value) and parse_value(str(p.get("value")), True)[0] is not None
    hits = [n for n, p in prior.items() if key and norm_mpn(p.get("mpn") or "") == key
            and (typed_anew(p) if str(p.get("value") or "").strip() else norm_mpn(n) == key)
            and str(p.get("manufacturer") or "").strip().casefold() == str(maker or "").strip().casefold()
            and (not p.get("folder") or str(p["folder"]).rstrip("/").split("/")[-1].casefold()
                 == str(folder).rstrip("/").split("/")[-1].casefold())
            and not lands_differ(p.get("land"), land)]
    return hits[0] if len(hits) == 1 else None


_RATING = re.compile(r"(?<![\w.,])(?:(\d{1,3})V(\d{1,2})|(\d+(?:[.,]\d+)?) ?([kKM]?Hz|V)(?:DC|AC)?)(?![A-Za-z\d])")


def _ratings(line):
    """{"V" / "Hz": {number: as written}}: the voltages and frequencies in a line's Description and the cells that say what the
    part is ('3.3V', '5V1', '12 MHz')."""
    from .bom_triage import admin_header, other_cells
    out = {}
    for text in (line.get("description"), *(v for k, v in other_cells(line).items() if not admin_header(k))):
        for m in _RATING.finditer(str(text or "")):
            whole, part, number, unit = m.groups()
            n = float(f"{whole}.{part}") if whole else float(number.replace(",", ".")) * {"k": 1e3, "M": 1e6}.get(unit[0].replace("K", "k"), 1)
            out.setdefault("V" if whole or unit == "V" else "Hz", {})[n] = m[0]
    return out


def to_rows(lines, triage=None, rules=None, prior=None):
    """{category: DataFrame of DbLib rows}. rules (ecadlib.rules): part names, footprint names, value style and
    supplier columns; None keeps ecadlib's own. df.attrs["kicad_fp"] maps a part to its footprint's original name
    when the rules renamed it; df.attrs["unstorable"] maps a part whose names Altium can't store to the reason
    (held by the release check). prior: {part name: MPN} already in the plan (prior_names), so names stay with parts."""
    from . import rules as RU
    custom = rules is not None and not RU.is_default(rules, "naming")
    tri, by_line = {}, {}
    if triage is not None:
        for _, t in triage.iterrows():
            if str(t["mpn"]):                  # an empty MPN would hand one row's footprint to every MPN-less line
                tri[str(t["mpn"])] = t
            try:                               # each BOM line's own row (R-BF-2): one MPN on an 0603 and an 0402
                by_line[int(str(t.get("line", "")).strip())] = t    # line must not take the last row's land
            except ValueError:
                pass
    holds, on, told = {}, {}, {}             # told: {part: {column: (cell, BOM line)}} of its lines with no MPN
    typed = {}                               # {part: what its part number cells hold that is no part number}
    unread = {}                              # {part: [(BOM line, why it is no generic chip or None)]} of the same lines
    spoken = {}                              # {(part, "V" / "Hz"): (_ratings, BOM line)} of its lines named by their Value
    stated = {}                              # {part: [(header, text)]} (rules.stated)
    out, seen, renamed, same_value, canon, first, notes, unstorable = {}, {}, {}, {}, {}, {}, {}, {}
    made_from = {}                           # {part: [its places in lines]}
    named_for = {}                           # {part that kept its released name: the spelling of its Value the name was made with}
    # a name already in the plan stays with its part (SYS-1): when the part released under it is still in the BOM, a
    # line added above it with another MPN takes the suffixed name instead
    number_of = lambda ln: norm_mpn("" if placeholder_mpn(ln.get("mpn", "")) else ln.get("mpn", ""))
    present = {number_of(ln) for ln in lines}
    prior = {n: (p if isinstance(p, dict) else {"mpn": str(p or "")}) for n, p in (prior or {}).items()}
    # a part made while the BOM gave no number, whose Value is the number a line gives now, is that part (audit 2026-12-22: a
    # person who typed LM358 beside the Value LM358 got a part called LM358-LM358)
    unnumbered = {norm_mpn(ln.get("value", "")) for ln in lines if not number_of(ln)}
    now = lambda p: norm_mpn(p["mpn"]) or (v if (v := norm_mpn(p.get("value") or "")) in present and v not in unnumbered else "")
    # keyed folded, as Altium compares part numbers: a new 'RES-0603-10K' must not take a released 'RES-0603-10k' (R-B2-4)
    reserved = {n.casefold(): (n, now(p)) for n, p in prior.items() if now(p) in present}
    # ... and the name of a part without a number with its Value and land: of two lines 'UART' it is the one that the name was made for
    spot = lambda value, land: (str(value or "").strip(), str(land or "").split(":")[-1].casefold())
    here = {spot(ln.get("value"), ln.get("footprint")) for ln in lines if not number_of(ln)}
    made_for = {n: at for n, p in prior.items() if not now(p) and all(at := spot(p.get("value"), p.get("land"))) and at in here}
    owner = {n.casefold(): at for n, at in made_for.items()}
    in_folder = lambda f: str(f or "").rstrip("/").split("/")[-1].casefold()
    filed = {(n, at, in_folder(prior[n].get("folder"))) for n, at in made_for.items()}
    for i, ln in enumerate(lines, 1):
        if ln.get("dnp") and not any(str(ln.get(f) or "").strip() for f in ("mpn", "value", "footprint", "lcsc",
                                                                           "libref", "description", "digikey")):
            continue                            # 'J3 | DNP | DNP | DNP': a place left empty, not a part to build
        bad = []
        prefix = re.match(r"[A-Z]+", ln.get("designator", "").upper() or "U")
        cat = CATEGORY.get(prefix.group(0) if prefix else "U", "Misc")
        mpn, lcsc = ln.get("mpn", ""), ln.get("lcsc", "")
        if placeholder_mpn(mpn):               # 'N/A' / '-' names no part: two such lines are two parts, not one
            mpn = ""
        fp = ln.get("footprint", "")
        t = by_line.get(i)
        if t is None or not mpn or str(t["mpn"]) != mpn:
            t = tri.get(mpn)
        ref, kind = (prefix.group(0) if prefix else "U"), None
        if cat in ("ICs", "Misc"):              # U? / no designator: what the part is, if the source or footprint says
            got = t if t is not None else {}
            kind = kind_of((ln.get("description"), got.get("src_description")),
                           (fp, got.get("local_footprint"), got.get("package")))
            if kind == "Resistors":             # FB1 '120R' on an R_0603 land, a BLM18 / 742792 part number: a ferrite
                from . import stdparts as SP    # bead's impedance in ohms, not a resistor (left unfiled: held)
                from . import mpn_decode as MD
                said_res = re.search(r"(?i)\bres(?:istors?)?\b", str(ln.get("description") or "")) or \
                    (MD.decode(mpn) or {}).get("kind") == "R"          # FB4 = 0R RC0603JR-070RL: a resistor fitted
                if SP.is_ferrite(ln.get("designator"), ln.get("description"), mpn) and not said_res:   # in a bead's place
                    kind = None
            if kind:
                cat, ref = kind, RU.CAT_REF[kind]
        sensor = sensor_folder(ln, t, mpn, cat, fp)
        if sensor:                              # a thermistor / varistor on a resistor's chip land is not a resistor:
            cat, ref = sensor, RU.CAT_REF[sensor]   # its own symbol, part number and name (a 10k NTC is not RES-0603-10k)
        if t is not None and isinstance(t.get("local_footprint"), str) and t["local_footprint"]:
            fp = t["local_footprint"].split(" ")[0]
        fp_ref = fp.split(":")[-1]
        pkg = package_of(fp, ln.get("description")) or ""
        value = ln.get("value", "")
        if cat in GENERIC_SYMBOL and not str(value).strip():   # no Value column: the shared symbol shows '=Value'
            value = description_value(ln.get("description"), cat) or \
                description_value(t.get("src_description") if t is not None else "", cat)   # the part search text
        if cat in GENERIC_SYMBOL and not mpn and PLAIN_VALUE.fullmatch(value.strip()):
            pv = parse_value(value)                   # 1uF / 1u / 1µF, 100nF / 0.1uF, 4k7 / 4.7k: one part, named
            if pv is not None and not two_readings(value) and not (cat == "Resistors" and r_in_front(value)):   # with the
                                                             # first spelling the BOM uses ('4,700pF' and a resistor's
                                                             # 'R100' read two ways: their own part)
                value = same_value.setdefault((cat, pkg, fp_ref, f"{pv:.6g}"), value)
        name_mpn = re.sub(r"\s+", "_", mpn.strip())   # a space in an MPN is a separator ('FC-135 32.768KA-AG0'
        if custom:                                    # -> FC-135_32.768KA-AG0, as kicad_export.kname), not dropped
            f = RU.line_fields(ln, cat, pkg, rules, ref)
            pn = (RU.component_name({**f, "mpn": name_mpn}, rules)
                  or ln.get("designator", "").split(",")[0]).replace(" ", "")
        else:                                         # an empty token drops out with its dash: IND-10uH, not IND--10uH
            pn = ("-".join(t for t in (cat[:3].upper(), pkg, value) if t)
                  if cat in GENERIC_SYMBOL and value and not (kind and value == mpn)
                  else name_mpn or value or ln.get("designator", "").split(",")[0]).replace(" ", "")
        key = norm_mpn(mpn)                     # one part however the MPN is typed: case, dashes (TPS62133-RGTR)
        if key and key in canon:
            pn = canon[key]
        else:
            folder = RU.folder_for(cat, rules) if rules is not None else cat
            was = _respelt(prior, key, value, ln.get("manufacturer", ""), folder, fp_ref) if key and prior else None
            if was and was != pn and _safe_name(was, []) == was:
                pn = was                        # the released name stays with its part (R-FL-4)
                named_for[pn] = str(prior[was].get("named_for") or prior[was]["value"] or mpn).strip()
            # no MPN: the footprint tells two parts apart unless the name has the package (RES-0603-10k) already
            ident = key or ("" if pkg and pkg in pn else fp_ref)
            at = spot(ln.get("value"), fp_ref) if ident and not key else None
            long = _safe_name(f"{pn}-{fp_ref}".replace(" ", ""), [])        # (as the second of two is named, below)
            if (long, at, in_folder(folder)) in filed and (_safe_name(pn, []), at, in_folder(folder)) not in filed:
                pn = long
            # Altium part numbers ignore case: names are compared folded, and a name spelt another way is another
            # part (RES-2512-10m is 10 mOhm, RES-2512-10M 10 MOhm), never one name in two cases (R-FX10-7, R-BF-9)
            # folded as stored: _safe_name spells Ω as Ohm, so 'RES-0Ω' and 'RES-0OHM' are one name in Altium
            ident, fold = (ident, "" if key else pn), _safe_name(pn, []).casefold()
            held = reserved.get(fold)
            mine = held and key == held[1] and (at is None or owner.get(fold, at) == at)
            if held and fold not in seen and not mine:
                seen[fold] = None               # held for the part released under this name, further down the BOM
            if mine and seen.get(fold) is None:
                seen[fold], pn = ident, held[0]     # the released part keeps its name as released
            if seen.setdefault(fold, ident) != ident:   # same synthetic PN, different part (100nF 16V vs 50V; a 10k
                pn = f"{pn}-{name_mpn or fp_ref}".replace(" ", "")              # SMD and a 10k axial): keep both
                seen.setdefault(_safe_name(pn, []).casefold(), ident)
            if key:
                canon[key] = pn
        pn = _safe_name(pn, bad)
        made_from.setdefault(pn, []).append(i - 1)
        lib_ref = _safe_name(GENERIC_SYMBOL.get(cat) or (custom and mpn and RU.symbol_name(f, rules)) or mpn or pn, bad)
        kicad_fp = fp_ref = _safe_name(fp_ref, bad)
        if custom:
            fp_ref = _safe_name(RU.footprint_name(fp_ref, rules, ref), bad)
            if fp_ref != kicad_fp:
                renamed[pn] = kicad_fp
        if bad:                                 # a name Altium can't store: the part is held (release check)
            unstorable[pn] = "; ".join(dict.fromkeys(bad))
        out.setdefault(cat, []).append({
            "Part Number": pn,
            "Library Ref": lib_ref,
            "Library Path": f"SchLib\\{file_stem(lib_ref)}.SchLib",      # altium_lib layout: one entry per file
            "Footprint Ref": fp_ref,
            "Footprint Path": f"PcbLib\\{file_stem(fp_ref)}.PcbLib" if fp_ref else "",
            "Description": ln.get("description", ""),
            "Value": value, "Comment": "=Value" if cat in GENERIC_SYMBOL else mpn,
            "Manufacturer": ln.get("manufacturer", ""), "Manufacturer Part Number": mpn,
            "Supplier 1": "LCSC" if lcsc else "", "Supplier Part Number 1": lcsc,
            "Supplier 2": "DigiKey" if ln.get("digikey") else "", "Supplier Part Number 2": ln.get("digikey", ""),
            "ComponentLink1Description": "LCSC" if lcsc else "",
            "ComponentLink1URL": f"https://www.lcsc.com/product-detail/{lcsc}.html" if lcsc else "",
            "ComponentLink2Description": "Datasheet" if lcsc else "",
            "ComponentLink2URL": f"https://www.lcsc.com/datasheet/{lcsc}.pdf" if lcsc else "",
        })
        row, des = out[cat][-1], ln.get("designator", "") or "?"
        notes.setdefault(pn, []).extend(bad)
        if RU.default_params(rules):            # what is said of the part: no default of the rules is written against it
            stated.setdefault(pn, []).extend(RU.stated(ln, t, mpn))
        if not ln.get("dnp"):
            named = ref_keys(_NOT_ITSELF.sub(" ", ln.get("designator", "")))
            for r in ref_keys(ln.get("designator", "")):
                on.setdefault(r, {}).setdefault(pn, (des, cat if r in named else "", ln.get("value", "")))
        if ln.get("bom_note"):   # a DigiKey number in the MPN column, two makers' numbers on the line: say so in the review
            notes.setdefault(pn, []).extend(n for n in ln["bom_note"].split("; ") if "order number" in n and ln.get("digikey") or "two makers" in n)
        if ln.get("bom_hold"):                  # a row read_bom could not read as the header says (shifted cells)
            holds.setdefault(pn, []).append(f"BOM line {des}: {ln['bom_hold']}")
        if row["Manufacturer Part Number"] or cat not in ("Resistors", "Capacitors"):   # a Value not read whole is a slip
            from . import stdparts as SP        # on a line with a part number too (one with none: generic_passive_hold)
            why = SP.value_hold(cat, ln.get("value", ""), ln.get("description", ""))
            if why:
                holds.setdefault(pn, []).append(f"BOM line {des}: {why}")
        for unit, now in (_ratings(ln) if ln.get("mpn_from") else {}).items():   # a name under Value is one name for the 3.3 V and
            was, odes = spoken.setdefault((pn, unit), (now, des))                  # the 5 V part (AMS1117)
            if not was.keys() & now.keys():
                holds.setdefault(pn, []).append(
                    f"BOM lines {odes} and {des} have no part number and are built as one part {pn} (same value and footprint), but are "
                    f"described differently in other columns ({next(iter(was.values()))!r} vs {next(iter(now.values()))!r}): give them part "
                    "numbers if they are two parts, or the same cells if they are one")
        if not row["Manufacturer Part Number"]:
            if ln.get("mpn_cell"):
                typed.setdefault(pn, []).append(ln["mpn_cell"])
            # 2026-11-23 review (a6 finding 4): lines with no part number become one part on value and footprint
            # alone. Every other cell they have but designator and quantity, mapped to a field or not, has to say
            # the same (a Color column's red and green, Tolerance 1% and 5%, Voltage 16V and 50V, another maker,
            # library symbol or datasheet): else held. An empty cell says nothing, as for the Description below.
            # Round 2 (I3): not the columns that say how the part is bought or where it is used (a per-row price,
            # stock, supplier name, sheet, function: bom_triage.admin_header), and not two names of the kind's
            # plain symbol (Device:R and Device:R_Small, Altium's Res1 and Res2: stdparts.plain_symbol_name).
            # Round 2 (C1): an empty cell says nothing, so a word that holds a generic part ('tantalum', 'x4',
            # 'array', 'Polarized: yes') on a later line whose first line's cell is empty was never read: the
            # librarian reads one line of the part. Every line is read here (unread: below the loop).
            from . import stdparts as SP
            from .bom_triage import admin_header, line_cells, other_cells, symbol_header, symbol_name_header
            from .mpn_decode import two_ratings
            from .providers import same_maker
            flat = lambda v: " ".join(str(v or "").split())
            mine = {"Manufacturer": ln.get("manufacturer"), "LibRef": ln.get("libref"), "Datasheet": ln.get("datasheet"),
                    **{k: v for k, v in other_cells(ln).items() if not admin_header(k)}}
            sym_kind = {"Resistors": "R", "Capacitors": "C", "Inductors": "L"}.get(cat)
            was, differ = told.setdefault(pn, {}), {}
            for k, v in mine.items():
                v = flat(v)
                if not v or v in ("~", "-"):         # (KiCad writes '~' for no datasheet)
                    continue
                old, odes = was.setdefault(k, (v, des))
                if old.casefold() != v.casefold() and not (k == "Manufacturer" and same_maker(old, v)) and not (
                        (k == "LibRef" or symbol_header(k) or symbol_name_header(k)) and SP.plain_symbol_name(old, sym_kind)
                        and SP.plain_symbol_name(v, sym_kind)):
                    differ.setdefault(odes, []).append(f"{k} {old[:40]!r} vs {v[:40]!r}")
            unread.setdefault(pn, []).append((des, SP.generic_passive_hold(      # (round 3: each cell by what its
                cat, ln.get("value", ""), ln.get("description", ""), (), line_cells(ln))     # column is, the maker too)
                or sym_kind in ("R", "C") and two_ratings(ln, sym_kind) or None))
            # round 3 (B3): a rating written in a column on what the part is for is still a rating of the part
            # ('Usage: 0.1% reference' and '5% pull-up', 'Function: 16V rail' and '50V rail' are two parts)
            rated = was.setdefault("\0ratings", ({}, des))[0]
            for k, v in other_cells(ln).items():
                figures = {}                     # (two in one cell, 'rated 50V, runs at 12V', are one line's, no two)
                for num, unit in re.findall(r"(?<![\w.])(\d+(?:\.\d+)?)\s?(%|V|W|ppm)(?![A-Za-z])", str(v)) if admin_header(k) else ():
                    figures.setdefault(unit, {})[f"{float(num):g}{unit}"] = 1
                for unit, new in figures.items():
                    old, odes = rated.setdefault((k, unit), (new, des))
                    if old != new:
                        differ.setdefault(odes, []).append(f"{k} {'/'.join(old)} vs {'/'.join(new)}")
            for odes, d in differ.items():
                holds.setdefault(pn, []).append(
                    f"BOM lines {odes} and {des} have no part number and are built as one part {pn} (same value "
                    f"and footprint), but are described differently in other columns ({'; '.join(d[:4])}"
                    f"{' ...' if len(d) > 4 else ''}): give them part numbers if they are two parts, or the same "
                    "cells if they are one")
        if pn not in first:
            first[pn] = (row, des, ln.get("footprint", ""))
        else:                                   # a second BOM line for this part: the first one wins, say what differs
            keep, kdes, kfp = first[pn]
            diff = [f"{k} {keep[k]!r} vs {row[k]!r}" for k in ("Footprint Ref", "Manufacturer", "Value",
                                                                 "Manufacturer Part Number", "Supplier Part Number 1")
                    if str(keep[k]).strip() and str(row[k]).strip() and keep[k] != row[k]]
            land = lands_differ(kfp, ln.get("footprint", "")) or lands_differ(keep["Footprint Ref"], row["Footprint Ref"])
            if land and not any(d.startswith("Footprint Ref") for d in diff):
                diff.insert(0, f"Footprint {kfp!r} vs {ln.get('footprint', '')!r}")
            if diff:
                notes[pn].append(f"BOM lines {kdes} and {des} are one part {pn} but differ ({'; '.join(diff)}): "
                                 f"using {kdes}; check the BOM")
            if land:                            # one part built on one land for lines that name two: held (R-BF-2)
                holds.setdefault(pn, []).append(
                    f"BOM lines {kdes} and {des} are one part {pn} on two footprints "
                    f"({kfp or keep['Footprint Ref']!r} vs {ln.get('footprint', '') or row['Footprint Ref']!r}): "
                    "give the lines their own MPNs or one footprint")
            other = [d for d, k in ((f"Value {keep['Value']!r} vs {row['Value']!r}", "Value"),
                                    (f"Manufacturer Part Number {keep['Manufacturer Part Number']!r} vs "
                                     f"{row['Manufacturer Part Number']!r}", "Manufacturer Part Number"),
                                    (f"Supplier Part Number 1 {keep['Supplier Part Number 1']!r} vs "
                                     f"{row['Supplier Part Number 1']!r}", "Supplier Part Number 1"))
                     if _fields_differ(k, keep[k], row[k])]
            if other:                           # one part released with one line's value / MPN / order number for
                holds.setdefault(pn, []).append(                  # lines that name two (R-BF-3): held, not a note
                    f"BOM lines {kdes} and {des} are one part {pn} but differ ({'; '.join(other)}): "
                    "fix the BOM so the lines agree, or give them their own MPNs")
            said = [re.sub(r"(?i), small symbol$", "", " ".join(str(r["Description"]).split())) for r in (keep, row)]     # (KiCad's C and C_Small)
            if not keep["Manufacturer Part Number"] and not row["Manufacturer Part Number"] and all(said) \
                    and said[0].casefold() != said[1].casefold():
                holds.setdefault(pn, []).append(      # a red and a green LED, a 50 V and a 16 V capacitor: one value
                    f"BOM lines {kdes} and {des} have no part number and are built as one part {pn} (same value "
                    f"and footprint), but are described differently ({said[0]!r} vs {said[1]!r}): give them part "
                    "numbers if they are two parts, or one description if they are one")
    for pn, each in unread.items():             # round 2 (C1): the lines with no part number built as one part
        if len(each) > 1:                       # (one line alone: librarian.passive_kind reads it and says so)
            for des, why in each:
                if why:
                    holds.setdefault(pn, []).append(
                        f"BOM line {des} is one of {len(each)} lines with no part number built as one part {pn} "
                        f"(same value and footprint), and {why}")
    said = {}                                   # a part's review names 5 of them (200 lines sharing 'R1-R9999')
    for r, parts in sorted(on.items()):         # R3 on a 10k line and on a 1k line: one of the two lines is wrong
        for pn in parts if len(parts) > 1 else ():
            if said.get(pn, 0) < 5:
                said[pn] = said.get(pn, 0) + 1
                others = [o for o in parts if o != pn]
                notes.setdefault(pn, []).append(
                    f"designator {r} is on the BOM lines of two parts ({pn} and {', '.join(others[:5])}"
                    f"{' ...' if len(others) > 5 else ''}): one board position holds one part; check the BOM")
    passive, asked = ("Resistors", "Capacitors", "Inductors"), set()
    for r, parts in sorted(on.items()):         # ... and with two values (R1 10k, R1 22k), neither line can be trusted
        if len(parts) < 2 or tuple(parts) in asked:             # (a header and its shunt, an IC and its socket, two
            continue                                            # makers of one value share a position rightly: a note)
        asked.add(tuple(parts))
        for pn, (des, kind, value) in parts.items():
            two = next((v for d, k, v in parts.values() if kind in passive and k == kind and _two_values(kind, value, v)), None)
            if two is not None and len(holds.get(pn, ())) < 5:
                holds.setdefault(pn, []).append(f"BOM line {des}: designator {r} is on another line too, with the Value {two!r} instead of "
                                                f"{value!r}: one of the two lines is wrong; fix the BOM")
                notes[pn] = [n for n in notes[pn] if not n.startswith(f"designator {r} is on the BOM lines ")]   # said once
                print(f"  warning: {holds[pn][-1]}", file=sys.stderr)
    notes = {k: list(dict.fromkeys(v)) for k, v in notes.items() if v}
    for v in notes.values():
        for n in v:
            print(f"  warning: {n}", file=sys.stderr)
    cols = columns(rules)
    res = {k: pd.DataFrame(v, columns=cols).astype(object).fillna("").drop_duplicates("Part Number") for k, v in sorted(out.items())}
    for df in res.values():
        df.attrs["kicad_fp"] = renamed
        df.attrs["unstorable"] = unstorable
        df.attrs["notes"] = notes               # {Part Number: [BOM conflicts, renamed characters]}
        df.attrs["stated"] = stated
        df.attrs["made_from"] = made_from
        df.attrs["named_for"] = named_for
        df.attrs["typed"] = {k: list(dict.fromkeys(v)) for k, v in typed.items()}
        df.attrs["holds"] = {k: list(dict.fromkeys(v)) for k, v in holds.items()}   # {Part Number: [BOM conflicts
        # that hold the part]}: altium365.plan -> item bom_holds -> release check
    return res


def columns(rules=None):
    """COLUMNS with the rules' number of supplier slots (2 = COLUMNS as is)."""
    n = (rules or {}).get("parameters", {}).get("supplier_slots", 2)
    sup = [c for i in range(1, n + 1) for c in (f"Supplier {i}", f"Supplier Part Number {i}")]
    return COLUMNS[:10] + sup + COLUMNS[14:] if n != 2 else list(COLUMNS)


def excel_connection(xlsx_path):
    return (f'Provider=Microsoft.ACE.OLEDB.12.0;Data Source={xlsx_path};'
            'Extended Properties="Excel 12.0 Xml;HDR=YES;IMEX=1";Persist Security Info=False')


def dblib_links(conn_str, last_table, left_quote="[", right_quote="]", db_type="", db_path="", relative=False,
                search_path="", extra=()):
    """[OutputDatabaseLinkFile] + [DatabaseLinks] lines. db_type/db_path/relative are what Altium's DbLib editor
    writes for its Access/Excel fast connection (LibraryDatabaseType=Microsoft Excel, LibraryDatabasePath=x.xls,
    DatabasePathRelative=1); extra = (key, value) pairs appended to [DatabaseLinks] (SVNRepositoryURL ...)."""
    return (["[OutputDatabaseLinkFile]", "Version=1.1", "[DatabaseLinks]", f"ConnectionString={conn_str}",
             "AddMode=3", "RemoveMode=1", "UpdateMode=2", "ViewMode=0",
             f"LeftQuote={left_quote}", f"RightQuote={right_quote}", "QuoteTableNames=1", "UseTableSchemaName=0",
             "DefaultColumnType=VARCHAR(255)", f"LibraryDatabaseType={db_type}", f"LibraryDatabasePath={db_path}",
             f"DatabasePathRelative={int(relative)}", "TopPanelCollapsed=0", f"LibrarySearchPath={search_path}",
             "OrcadMultiValueDelimiter=,", "SearchSubDirectories=0", "SchemaName=", f"LastFocusedTable={last_table}"]
            + [f"{k}={v}" for k, v in extra])


def table_section(i, table):
    return [f"[Table{i}]", "SchemaName=", f"TableName={table}", "Enabled=True", "UserWhere=0", "UserWhereText="]


def fieldmap_section(i, table, column, key="Part Number"):
    ftype = 0 if column == key else 1                                   # observed: key column FieldType=0
    pname = f"[{column}]" if column in RESERVED else column
    return [f"[FieldMap{i}]",
            f"Options=FieldName={table}.{column}|TableNameOnly={table}|FieldNameOnly={column}|FieldType={ftype}|"
            f"ParameterName={pname}|VisibleOnAdd=False|AddMode=0|RemoveMode=0|UpdateMode=0"]


def dblib_text(conn_str, tables, left_quote="[", right_quote="]", excel=False, columns=COLUMNS, **links):
    """INI layout copied from real-world .DbLib files (see docs/altium.md, 'verified'). tables: table names, or
    {table: columns}; excel adds the '$' Altium's Excel provider puts after sheet names."""
    cols = tables if isinstance(tables, dict) else {t: columns for t in tables}
    names = [t + ("$" if excel else "") for t in cols]
    L = dblib_links(conn_str, names[0], left_quote, right_quote, **links)
    for i, tn in enumerate(names, 1):
        L += table_section(i, tn)
    fm = 0
    for tn, cs in zip(names, cols.values()):
        for c in cs:
            fm += 1
            L += fieldmap_section(fm, tn, c)
    return "\r\n".join(L) + "\r\n"
