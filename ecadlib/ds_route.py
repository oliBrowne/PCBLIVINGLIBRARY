"""Cheaper datasheet reads: only the pages that matter, a model per part, and what each part cost.

Used by datasheet.Reader (and so by the librarian, `ecadlib datasheet batch` and the workspace tools):

* pick_pages: for every PDF with a text layer, the pages most likely to hold the package drawing (for THIS part's
  package), the land pattern, the pin table and the ordering information that maps the MPN suffix to a package,
  within [datasheet] page_budget pages. levels() gives the widening steps: budget -> 3x budget -> the whole PDF.
* Router: [datasheet] route = "single" (one model for everything, as before) or "ladder" (a cheaper model for
  simple packages, escalating up [datasheet] ladder). difficulty() picks the first rung from the package family,
  pin count and page count.
* assess / next_step: after an answer, datasheet's own checks (schema_check, sanity, check_pins, self_check, the
  page citations) say ok / incomplete / failed. Incomplete widens the pages first; failed moves to the next model;
  the top of the ladder with every page is the last try, and its answer is kept with its review items, unless it
  still fails a check that can build the part wrong (hold_reasons): then it is held and nothing is built.
* usage_usd / Ledger: USD per attempt from the API usage block (or an estimate), appended to
  <out>/datasheet/cost.jsonl; summarize() feeds the librarian review, `ecadlib status` and the estimate.

Prices: datasheet.PRICES (from the claude-api skill's model table, cached 2026-12-10), plus the cache-read prices
and the Haiku 5.5 long-prompt tier listed here."""
import argparse, copy, datetime, io, json, math, re, sys
from pathlib import Path

from .holds import DOUBTED, HARD, NO_EP, TOO_FAR, code_of

# Cache reads where the model table gives a price that is not 0.1x input; Haiku 5.5 is dearer above 100K prompt tokens.
CACHE_READ = {"claude-opus-5-6": 0.20, "claude-opus-5-5": 0.20, "claude-sonnet-5-5": 0.20, "claude-sonnet-5-6": 0.10,
              "claude-fable-5-2": 0.20, "claude-fable-5-1": 0.25}
LONG_PROMPT = {"claude-haiku-5-5": (100_000, (0.50, 2.50))}
LADDER = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]

# ---------------------------------------------------------------- page picking
_DASH = str.maketrans({"−": "-", "–": "-", "—": "-", " ": " ", "µ": "u", "μ": "u",        # "µTFBGA36" (ST) is uTFBGA
                       "²": "2"})                     # D²PAK
FAMILY = {  # package family words -> a canonical family (SOIC-8 / SO8 / SOP-8 are one package)
    "SOIC": "SO", "SOICW": "SO", "SOP": "SO", "SO": "SO", "PSOP": "SO", "PDSO": "SO", "SSOP": "SSOP", "QSOP": "SSOP", "TSSOP": "TSSOP",
    "HTSSOP": "TSSOP", "MSOP": "MSOP", "VSSOP": "MSOP", "TSOP": "TSOP", "SOT": "SOT", "TSOT": "SOT", "SOD": "SOD",
    "SC": "SC", "TO": "TO", "DO": "DO", "DPAK": "TO252", "D2PAK": "TO263", "SMA": "SMA", "SMB": "SMB", "SMC": "SMC",
    "QFN": "QFN", "VQFN": "QFN", "WQFN": "QFN", "UQFN": "QFN", "HVQFN": "QFN", "UFQFPN": "QFN", "VFQFPN": "QFN",
    "DFN": "SON", "SON": "SON", "WSON": "SON", "VSON": "SON", "HVSON": "SON", "USON": "SON", "XSON": "SON",
    "QFP": "QFP", "LQFP": "QFP", "TQFP": "QFP", "PQFP": "QFP", "HTQFP": "QFP", "BGA": "BGA", "UFBGA": "BGA",
    "LFBGA": "BGA", "TFBGA": "BGA", "UTFBGA": "BGA", "VFBGA": "BGA", "WFBGA": "BGA", "FBGA": "BGA", "MBGA": "BGA",
    "PBGA": "BGA", "CABGA": "BGA", "FCBGA": "BGA", "UBGA": "BGA",
    "UDFN": "SON", "USOIC": "SO", "UCSP": "CSP",                               # "µDFN" (the µ reads as u)
    "WLCSP": "CSP", "CSP": "CSP", "WCSP": "CSP", "DSBGA": "CSP", "DIP": "DIP", "PDIP": "DIP",
    "SIP": "SIP", "LGA": "LGA", "TDFN": "SON", "TQFN": "QFN"}                     # Maxim's TDFN-12, TQFN-20
NEEDS_NUM = {"SO", "SC", "TO", "DO", "SOT", "SOD", "SIP", "SMA", "SMB", "SMC"}   # too common as plain words
_FAM_RX = re.compile(r"(?<![A-Z0-9])(" + "|".join(sorted(FAMILY, key=len, reverse=True)) + r")(\s?-\s?|\s)?(\d{1,3})?(?:\s?-\s?(\d{1,3}))?(?![0-9])")
_PKG_WORDS = (r"MICRO|FINELINE|FINE|PITCH|PLASTIC|CERAMIC|MOLDED|THIN|VERY|SHRINK|SMALL|OUTLINE|QUAD|DUAL|FLAT|"
              r"LOW|PROFILE|LOW-PROFILE|POWER|THERMALLY|ENHANCED|EXPOSED|PAD|WAFER|LEVEL|CHIP|SCALE|HEAT|SINK|NO-LEAD")
_COUNT_FAM_RX = re.compile(r"(?<![A-Z0-9.])(\d{1,3})[ \t]?-?[ \t]?(?:PIN|LEAD|BALL|TERMINAL)S?,?[ \t]+"   # "256-Pin
                           rf"(?:(?:{_PKG_WORDS})[ \t]+){{0,3}}(" +    # Micro FineLine BGA" (Altera), "14 LEAD PLASTIC SOIC"
                           "|".join(sorted(FAMILY, key=len, reverse=True)) + r")(?![A-Z])")
_COUNT_RX = re.compile(r"(?<![\d.])(\d{1,3})\s?-?\s?(?:pin|lead|ball|terminal)s?\b", re.I)
# what follows a number after a family word when the number is a body size, not a pin count (upper-cased text):
# "QFN 3x3", "LQFP 10.0 x 10.0", and a width with its unit: "SOIC 208-mil", "SOIC 300mil", "QFN 4mm x 4mm" (W25Q64JV's
# "10.1 8-Pin SOIC 208-mil" read as SO208, so the part's own drawing page counted as another package's: 2026-12-06)
_BODY_SIZE = re.compile(r"\s?(?:[.,]\d|[xX×]\s?\d|-?\s?(?:MILS?\b(?!\s?-?\s?STD)|MM\b))")
_DWG_ID = re.compile(r"(?<![A-Z0-9-])([A-Z]{1,4})(0\d{3})[A-Z](?![A-Za-z0-9])")   # TI drawing numbers: D0014A, RGE0024B
                                                                                # (pins padded to 4 digits: never UCC1895J)
# TI's "GENERIC PACKAGE VIEW" page names its package by designator and pin count only ("RGE 24 VQFN - 1 mm max height"),
# with no drawing number: MSP430FR2633IRHBR (clear-rate run 2026-12-01) was sent the RGE-24 view, not its RHB-32 outline
_GENERIC_VIEW = re.compile(r"(?:^|height)([A-Z]{1,4}) (\d{1,3})(?![\d.])", re.M)   # (on such a page only)
_SEC_NO = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?|[A-Z]\.\d+(?:\.\d+)*)\s+")   # "6 ", "6.2 ", "62.1. ", "A.3 "
CONTINUED = re.compile(r"\bcontinued\b|\(cont(?:\.|inued)?\)", re.I)
THREE_PIN = {"SOT23", "SOT323", "SOT523", "SOT416", "SOT346", "SC59", "SC70", "SC75", "SC89", "TO92", "SOT89"}
OUTLINE_FAMS = {"SOT", "SOD", "SC", "TO", "DO", "TO252", "TO263"}             # first number names the outline, not pins
# the remark under a drawing: on an image-only drawing (XINGLIGHT XL-2835WWC-02 p7) it is the page's only text
DIM_REMARK = re.compile(r"all (?:linear )?dimensions are in (?:mm|millimet)|"
                        r"tolerance is\s*[±+]\s*\d*\.?\d+\s*mm unless otherwise (?:noted|specified)", re.I)
NOT_DRAWING = re.compile(r"\btape\b|\breels?\b|carrier|emboss|packing|packaging|reliability", re.I)   # same remark
CATS = {
    "drawing": re.compile(r"package (outline|drawing|dimensions?|information|details)|outline dimensions?|dimensions shown in|mechanical (data|drawing|"
                          r"dimensions?)|physical dimensions?|shape (&|and) dimensions|case outline|packaging information|"
                          r"dimensions\s*(-|in)\s*(mm|millimet)|chip resistor outlines|package profile|外形尺寸|封装尺寸|"
                          r"appearance (?:drawing|(?:(?:&|and) )?dimensions?)|style (?:&|and) dimensions?|"   # Murata's headings
                          r"package (?:type )?(?:specifications?|information)|外[觀观]尺寸|"
                          + DIM_REMARK.pattern, re.I),
    "land": re.compile(r"land pattern|board layout|etch and via\s+pattern|"
                       r"thermal (?:pad areas?|lands?)\b(?=[\s\S]{0,80}?\d\s*(?:mm|mils?)?\s*[x×]\s*\d)|"   # PowerPAD lands in
                       # prose, with a size ("Thermal Land 299 mils x 510 mils", OPA569DWP p19), not layout advice
                       r"recommended (footprint|land|pcb|solder|pad)|recommended minimum pads?|"   # Vishay
                       r"(?:standard|reference) land dimensions?|(suggested|recommended) pad layout|"
                       r"soldering footprint|solder lands|\bfootprint\b(?<!small footprint)(?<!smallest footprint)"
                       r"(?<!compact footprint)(?<!tiny footprint)(?<!profile footprint)|"
                       r"pad layout|soldering pad|焊盘|"
                       r"recommended\s+(?:pcb\s+)?mounting\s+pads?", re.I),   # Panasonic (AQY282GS)
    "pinout": re.compile(r"pin (configurations?|functions?|descriptions?|assignments?|definitions?|summary\b(?! table))|pinning information|"
                         # Microchip's headings: "Pin Diagrams", "Pin Allocation Tables", "TABLE 3-1: 36-QFN PIN LIST"
                         # (PIC16F18446 p6-9 and USB2514B p9-11 were never sent: 1000-part review 2026-12-06)
                         r"pin (diagrams?|allocation tables?|lists?|layouts?)|"
                         r"\bpinouts?\b|\d-pin diagrams?|lead assignments?|terminal functions?|terminal configuration|signal descriptions?|"   # TI MSP430:
                         r"\(top view\)|top view|引脚", re.I),     # "Table 7-1. Signal Descriptions", the ball-name table
    "ordering": re.compile(r"ordering information|order(ing)? code|orderable|package option addendum|device comparison|"
                           r"ordering|part number|订购|订货", re.I)}
TABLE = {"drawing": re.compile(r"\b(min\.?|minimum)\b[\s\S]{0,80}\b(max\.?|maximum)\b", re.I),
         "pinout": re.compile(r"\bpin\s*(no\.?|number|#)|\bno\.\s+name\b|\bname\s+(type|i/o)\b|pin name|"
                              r"(?-i:\bTERMINAL\b[\s\S]{0,60}?\bNAME\b[\s\S]{0,20}?\bNO\.)", re.I)}   # "TERMINAL I/O DESCRIPTION
                                                                                  # NAME NO." (TI's terminal tables)
_SPACES = re.compile(r"[ \t\u00a0]{2,}")
CAPTION = re.compile(r"package\s+(?:name|outline|drawing|dimensions?)|\boutline\b", re.I)
DIM_HEADING = re.compile(r"^[^\w\n]{0,4}(?:\d{1,2}[.)]? )?(?:ll)?dimensions[ \t]*$", re.I | re.M)   # a drawing page headed
DIM_HEADING_MAX = 1200                                # only "Dimensions" (ROHM RV1C001ZP p10; "ll" is its bullet): short text
DSBGA_BOX = re.compile(r"\bD\s*:\s*Max\s*=[\s\S]{0,160}?\bE\s*:\s*Max\s*=[\s\S]{0,160}?\d\.\d+\s*mm,?\s*Min\s*=", re.I)
                                                      # "D: Max = \nE: Max = \n3.036 mm, Min = \n..." (the values may follow)
DIM_SYMS = re.compile(r"(?<![A-Za-z0-9])(A1|A2|D1|E1|D2|E2)(?![A-Za-z0-9])")
NOISE = re.compile(r"tape and reel|reel dimensions|carrier tape|package materials information|revision history|"
                   r"important notice|tape dimensions|stencil design", re.I)
STOP = {"ACTIVE", "NRND", "OBSOLETE", "ROHS", "GREEN", "LEVEL", "TAPE", "REEL", "TUBE", "TRAY", "TBD", "YES", "NO",
        "PB", "FREE", "MSL", "LIFEBUY", "PREVIEW", "NIPDAU", "SNAGCU", "SN", "CU", "AU", "MM", "MAX", "MIN", "TYP", "UNIT",
        "PCS", "QTY", "LF", "TR", "PART", "NUMBER", "DEVICE", "PACKAGE", "PINS", "PIN", "TYPE", "TEMP", "RANGE"}


# a drawing page that also holds the reel box: ROHM's "Physical Dimension Tape and Reel Information" (BDxxKA5 p13,
# daily test 2026-12-03, its only drawing page, was never sent)
_DWG_AND_REEL = re.compile(r"(?:physical dimensions?|package (?:outline|drawing|dimensions?)|outline dimensions?)"
                           r"[ \t,/&]*(?:and[ \t]+)?tape and reel", re.I)


def _noise(t, vs=()):
    """A tape-and-reel / revision / notice page. "Tape and Reel" on a line that names this part is an ordering-guide
    row ("ADAU1702JSTZ-RL ... 48-Lead LQFP in 13" Tape and Reel"), not the subject of the page: ADAU1702 p52 holds
    the drawing above it."""
    if _DWG_AND_REEL.search(t):
        return False
    rows = None
    for m_ in NOISE.finditer(t):
        if m_.group(0).lower() != "tape and reel":
            return True
        ln = t[t.rfind("\n", 0, m_.start()) + 1:t.find("\n", m_.end()) % (len(t) + 1)]
        if rows is None:                              # an ordering table on the page ("ORDERING GUIDE")
            rows = bool(CATS["ordering"].search(t))
        if not rows or re.search(r"figure|outline|drawing|dimension", ln, re.I) or \
                not any(v in re.sub(r"\s+", "", ln).upper() for v in vs):   # (a reel figure's caption may name
            return True                               # the part too: "Figure 14. Tape and reel STULPI01A ...")
    return False


def _line_key(ln):
    return re.sub(r"\d+", "#", " ".join(ln.split()))


def _boilerplate(texts):
    """The lines (page numbers aside) printed on at least half the pages: the running header and footer."""
    if len(texts) < 6:
        return set()
    seen = {}
    for t in texts:
        for k in {_line_key(ln) for ln in norm_text(t).splitlines()} - {""}:
            seen[k] = seen.get(k, 0) + 1
    return {k for k, v in seen.items() if v >= max(3, len(texts) // 2)}


def _words(t):
    return [re.sub(r"\d+", "#", w) for w in norm_text(t).split()]


def _running_words(texts):
    """The words (numbers aside) printed on at least half the pages: the running header's and footer's."""
    if len(texts) < 6:
        return set()
    seen = {}
    for t in texts:
        for w in set(_words(t)):
            seen[w] = seen.get(w, 0) + 1
    return {w for w, v in seen.items() if v >= max(3, len(texts) // 2)}


_DASH_RX = re.compile("[" + "".join(map(chr, _DASH)) + "]")


def norm_text(t):
    t = t or ""
    return t.translate(_DASH) if _DASH_RX.search(t) else t   # (translate is slow, and most text holds none of them)


# an IPC-7351 land name: "SOIC127P1030X265-20M" is a 20-pin SOIC (its 127 is the 1.27 mm pitch, not a pin count:
# A2982 p7, held-out test 2026-11-12, read as SO127 and so as another package's drawing); "SOT95P280X145-5N" names
# no outline number, so it gives nothing
_IPC_NAME = re.compile(r"(?<![A-Z0-9])(SOIC|SOP|QFP|QFN|SON|DFN|TSOP|SOT|SOD|TO)\d{2,4}P\d{2,5}X\d{2,5}(?:X\d{2,5})?"
                       r"-(\d{1,3})[A-Z]{0,2}(?![A-Z0-9])")
# an outline's lead count: "SOT-23-3", "TSOT-23-5", "TO-220-5", "5-Lead SOT-23" -> {'SOT23': {3}} (package_tokens
# keeps the outline only, so RT9742SNGV's SOT-23-3 drawing and its TSOT-23-5 one were one package: held-out test
# 2026-11-12, the TSOT-23-5 pages were sent and the SOT-23-3 one was not)
_OUTLINE_N = re.compile(r"(?<![A-Z0-9])T?(SOT|SC|TO)\s?-?\s?(\d{2,3})\s?-\s?(\d{1,2})(?![0-9.])")
_N_OUTLINE = re.compile(r"(?<![\d.])(\d{1,2})\s?-?\s?(?:PIN|LEAD)S?,?\s+T?(SOT|SC|TO)\s?-?\s?(\d{2,3})(?![0-9])")


def _ipc_pins(m):
    """An IPC name -> 'FAM-N' for package_tokens. IPC counts a no-lead package's thermal pad as a pin
    (QFN50P500X500X100-33N is a QFN-32): an odd count there drops it."""
    fam, n = m.group(1), int(m.group(2))
    if FAMILY.get(fam) in OUTLINE_FAMS:
        return ""
    if fam in ("QFN", "SON", "DFN") and n % 2:
        n -= 1
    return f"{fam}-{n}"


TAB_OUTLINES = ("TO",)                                # a lead count one off is the same body: makers count the tab or not


def outline_counts(text):
    """The lead counts printed with an outline name -> {outline token: {counts}} (outline_counts('SOT-23-3') ->
    {'SOT23': {3}}); {} when the text numbers no outline's leads."""
    up, out = norm_text(text).upper(), {}
    for m in _OUTLINE_N.finditer(up):
        out.setdefault(m.group(1) + m.group(2), set()).add(int(m.group(3)))
    for m in _N_OUTLINE.finditer(up):
        out.setdefault(m.group(2) + m.group(3), set()).add(int(m.group(1)))
    return out


# numbers that are no pin count: a body width in mils ("8-Pin SOIC 208-mil", "JEDEC 208MIL BROAD": Winbond's and ISSI's
# drawing pages were read as a 208-pin package and left out, W25Q64JVSSIQ and IS25LP128F, 2026-12-22) and a temperature
# ("8-LEAD PLASTIC MSOP -40 \u00b0C to 85 \u00b0C" was a 40-pin MSOP: LTC6655's own drawing, "8-Lead MSOP", was another package's)
_NOT_COUNT = re.compile(r"(?<![\d.])\d{3}\s?-?\s?MILS?\b|[-+\u00b1]?\s?\d{1,3}\s?[\u00b0\u00ba\u02da]\s?[CF]?|"
                        r"(?<![A-Z0-9])-\s?\d{2}(?=\s?C?\s(?:TO|~)\s?\+?\s?\d)")
_WORD_TO = re.compile(r"\bto(?=\s+[-+]?\s?\d|\d(?![\d-]))|(?<=\d-)to(?=-\d)")   # "2.7 to 5 V", "connect to5" (a pin number
                                                      # set beside it) and "3-to-8 line": no TO-5, no TO-8. "to-220" is one


_FAM_ANY = re.compile("|".join(sorted(w for w in FAMILY if not any(o != w and o in w for o in FAMILY))) + "|GRID")


def package_tokens(text):
    """'SOIC-8_3.9x4.9mm' -> {'SO8'}, 'SOT-223-3_TabPin2' -> {'SOT223'}, 'LQFP-32_7x7mm' -> {'QFP32'}; a family
    without a number ('WSON') gives the family alone, unless the text also numbers it ("LQFP144, 144-lead LQFP" is
    QFP144 only: a family-only token would match every other LQFP)."""
    out = set()
    if not _FAM_ANY.search((text or "").upper()):     # no package word at all: most lines of a long PDF
        return out
    up = _NOT_COUNT.sub(" ", _WORD_TO.sub("~", norm_text(text)).upper())
    up = re.sub(r"BALL[\s-]*GRID[\s-]*ARRAY", "BGA", up)   # "256-Pin Micro FineLine Ball-Grid Array"
    up = _IPC_NAME.sub(_ipc_pins, up)
    counted = {}                                      # "64-PIN LQFP": the count before the family (SAM E70 bookmarks)
    for m in _COUNT_FAM_RX.finditer(up):
        counted[m.start(2)] = m.group(1)
    for m in _FAM_RX.finditer(up):
        fam, sep, n1 = FAMILY[m.group(1)], m.group(2) or "", m.group(3)
        if fam[-1].isdigit() and n1:                  # DPAK -> TO252 already names the outline: "DPAK - 5 Leads"
            counted.pop(m.start(1), None)             # is TO252, not "TO2525"
            n1, sep = None, ""
        if n1 and _BODY_SIZE.match(up[m.end(3):]):    # "QFN 3x3", "LQFP 10.0 x 10.0", "SOIC 208-mil": a body size
            n1, sep = None, ""
        if fam in OUTLINE_FAMS:                       # SOT's number names the outline, not the pin count
            counted.pop(m.start(1), None)
        # "TO-220", "SO8"; never "to 85" or "SO 2". Only the short words are prose: "SOIC 8" (TI's ordering rows,
        # "SOIC D 8") is a SOIC, which round 1 of compartmental testing found read as no package (open item 12)
        if fam in NEEDS_NUM and m.group(1) in NEEDS_NUM and (not n1 or sep.strip() == "" and sep):
            if n1 or not counted.get(m.start(1)):
                continue
        n1 = n1 or counted.get(m.start(1))
        out.add(fam + (n1 or ""))
    return {t for t in out if re.search(r"\d$", t) or not any(o != t and re.sub(r"\d+$", "", o) == t for o in out)}


_FAM_MIL = re.compile(r"(?<![A-Z0-9])(" + "|".join(sorted(FAMILY, key=len, reverse=True)) +
                      r")(?:\s?-\s?|\s)?(\d{3})\s?-?\s?MILS?\b(?!\s?-?\s?STD)(?!\s?-?\s?PITCH)")
_ANY_MIL = re.compile(r"(?<![\d./])((?:\d{3}\s?/\s?)*\d{3})\s?-?\s?MILS?\b(?!\s?-?\s?STD)(?!\s?-?\s?PITCH)")   # "208MIL",
#                                                       "150/208-mil"; not a pitch ("8-Lead PDIP (100 mil pitch)")
MIL_TOL = 10                                          # "150-mil" and "154 mil", "200mil" and "208-mil": one body (the
                                                      # 5.3 mm EIAJ SOIC is printed both ways); 150, 173, 208 and 300
                                                      # stay apart


def body_mils(text):
    """The body widths in mil printed right after a package family word -> {family: {widths}}: "8-Pin SOIC 208-mil"
    -> {'SO': {208}}, "SOP 150mil" -> {'SO': {150}}. Serial flash and EEPROM datasheets tell a family's packages
    apart by width: an 8-pin SOIC of 150 mil and one of 208 mil are two footprints."""
    out = {}
    for m in _FAM_MIL.finditer(norm_text(text).upper()):
        out.setdefault(FAMILY[m.group(1)], set()).add(int(m.group(2)))
    return out


def _other_width(own_mils, text, title=False):
    """The text names one of the part's package families with body widths, none of them the part's (own_mils: the
    width its ordering key prints): "3.4 Pin Configuration SOIC 300-mil" for a part ordered as "SS = 8-pin SOIC
    208-mil". Such a page is another package's. No width known for the part, or none on the page: False.
    title: the text is one title (a bookmark, a picture page's caption), and a width anywhere in it is the width of
    the family it names: ISSI prints it before the family word ("10.4 8-PIN JEDEC 150MIL BROAD SMALL OUTLINE
    INTEGRATED CIRCUIT (SOIC) PACKAGE (N)"), which body_mils does not tie to the family (review 2026-12-09: a 208-mil
    part's datasheet that also draws the 150-mil SOIC had both pictures scored its own drawing)."""
    if not own_mils:
        return False
    got = body_mils(text)
    if title and not any(got.get(f) for f in own_mils):
        wide = {int(w) for m in _ANY_MIL.finditer(norm_text(text).upper()) for w in re.findall(r"\d{3}", m.group(1))}
        got = {_fam_n(x)[0]: wide for x in package_tokens(text)} if wide else {}
    named = [f for f in own_mils if got.get(f)]
    return bool(named) and not any(abs(a - b) <= MIL_TOL for f in named for a in got[f] for b in own_mils[f])


def _tok_match(own, page_toks):
    """A page token matches when it is the same package (family + number), or the same family when one side has none."""
    for a in own:
        for b in page_toks:
            if a == b:
                return True
            fa, fb = re.sub(r"\d+$", "", a), re.sub(r"\d+$", "", b)
            if fa == fb and (fa == a or fb == b) and fa not in OUTLINE_FAMS:
                return True
    return False


def _fam_n(t):
    """'QFP144' -> ('QFP', '144'), 'TO252' -> ('TO252', ''): an outline family's number is its name, not a pin count."""
    f = re.sub(r"\d+$", "", t)
    return (t, "") if f in OUTLINE_FAMS else (f, t[len(f):])


SAME_OUTLINE = [{"SOT23", "SOT25", "SOT26", "SOT753", "SOT457", "SC74", "SOT346", "SC59"},   # one body under the
                {"SC70", "SC88", "SOT323", "SOT353", "SOT363"},                            # makers' names
                {"SOT89", "SC62"}, {"SOT223", "SC73"}, {"SOT416", "SC75"}, {"SOT523", "SC89"}]


def _agree(hint, toks, alt=()):
    """The ordering lines' packages for this part that agree with a hint naming one (family, and pin count where both give
    one): a PDF line that names another package (AUIPS6011R's TO220 next to its DPAK, 16550's "44-Pin PDIP" printed
    for the 40-pin one) never outvotes the package asked for. No hint, or a hint with no family: all of them."""
    hs = [_fam_n(h) for h in hint]
    if not hs:
        return toks

    def fits(f, n, hf, hn):
        if f == hf:
            return not n or not hn or n == hn or n in alt
        return {f, hf} == {"BGA", "CSP"} or any(f in g and hf in g for g in SAME_OUTLINE)
    return {t for t in toks for f, n in [_fam_n(t)] if any(fits(f, n, hf, hn) for hf, hn in hs)}


def mpn_variants(part):
    p = re.sub(r"\s+", "", str(part or "")).upper()
    out = {p} if len(p) >= 4 else set()
    if len(p) > 7 and p[-1] in "RTG":                 # a tape-and-reel / lead-free suffix the ordering table may leave off
        out.add(p[:-1])
    return out


MPN_TAIL = re.compile(r"\d([A-Z]{3,5})$")
TAIL_WORDS = {"ADJ", "FIX", "TAPE", "REEL", "TRAY", "TUBE", "LEAD", "FREE", "PBF", "ROHS", "AUTO"}
TEMP_LETTERS = "ICEAM"                                # a temperature-range letter before the package code


def mpn_tail_codes(texts, part):
    """The package code at the end of an MPN, when a page prints it as a word: MSP430F5333IZQW -> {'ZQW'} (TI's
    signal table heads its ball column "ZCA, ZQW"; the ordering addendum no longer lists ZQW, so nothing else ties
    the ball-name table to the part: held-out test 2026-11-12). The letters after the last digit, less a
    temperature-range letter, at least 3 of them; set() when no page prints them, or when a page prints the part
    number (as is, or with up to 3 option letters before the code): then its ordering lines are the source."""
    p = re.sub(r"\s+", "", str(part or "")).upper()   # (after a hyphen it is an option: AMS1117-ADJ)
    m = MPN_TAIL.search(p)
    if not m:
        return set()
    tail = m.group(1)
    near = re.compile(re.escape(p[:m.start(1)]) + r"[A-Z]{0,3}" + re.escape(tail))
    if any(near.search(re.sub(r"\s+", "", norm_text(t)).upper()) for t in texts or []):
        return set()                                  # the PDF prints the part number itself, or with an option
        # letter or two (OPA569DWP as OPA569AIDWP): its ordering lines decide, and "DWP" would make the addendum
        # page the drawing (held-out pick comparison 2026-11-13)
    cands = [c for c in (tail, tail[1:] if tail[0] in TEMP_LETTERS else "") if len(c) >= 3 and c not in FAMILY
             and c not in TAIL_WORDS and c not in STOP]    # a family word (XYZ123QFN) names every QFN
    for c in cands:
        rx = re.compile(rf"(?<![A-Z0-9]){c}(?![A-Z0-9])")
        if any(rx.search(norm_text(t).upper()) for t in texts or []):
            return {c}
    return set()


MPN_SLASH = re.compile(r"/([A-Z]{2,3})$")              # Microchip: PIC16F18446-I/SS, MCP6001T-I/OT


def slash_code(texts, part):
    """Microchip's package code after the MPN's slash and the package its drawing heading prints for it: "20-Lead
    Plastic Shrink Small Outline (SS) - 5.30 mm Body [SSOP]" -> ({'SS'}, {'SSOP'}) for PIC16F18446-I/SS (2026-12-22:
    the ordering page spells the package out only as a key, so the SOIC's land pattern was sent for the SSOP, and the
    "20-Pin PDIP, SOIC, SSOP" pin diagram was not). No package when the headings give several; (set(), set()) when
    none prints the code."""
    m = MPN_SLASH.search(re.sub(r"\s+", "", str(part or "")).upper())
    if not m:
        return set(), set()
    rx = re.compile(rf"\bLead\b[^\n]{{0,80}}\((?:[A-Z0-9]{{1,4}}, ?)?{m.group(1)}\)", re.I)
    heads = [ln for t in texts or [] if rx.search(t or "") for ln in t.splitlines() if rx.search(ln)]
    toks = {frozenset(package_tokens(ln)) for ln in heads} - {frozenset()}
    return ({m.group(1)} if heads else set()), (set(next(iter(toks))) if len(toks) == 1 else set())


def ordering_counts(texts, part):
    """The outline lead counts the ordering lines give this part: on its own line, or in the heading above it
    ("SOT-23-5 -40 to +85C" over "AP2125K-3.3TRG1 GCG 3000/Tape & Reel": {'SOT23': {5}}; the SOT-23-3 land was sent
    for it, 2026-12-22). {} when two lines disagree."""
    vs, got = mpn_variants(part), []
    for t in texts if vs else ():
        last, t = {}, norm_text(t).upper()
        for ln in t.splitlines() if any(v in t for v in vs) else ():
            here = outline_counts(ln)
            if any(re.search(rf"(?<![A-Z0-9]){re.escape(v)}(?![A-Z0-9])", ln) for v in vs) and (here or last):
                got.append(here or last)
            if here or package_tokens(ln):
                last = here
    return got[0] if got and all(g == got[0] for g in got) else {}


def ordering_codes(texts, part):
    """Package words and drawing codes printed on the ordering-table lines that name this MPN (or, failing that, under
    the nearest package heading above them): 'AZ1117CH-3.3TRG1' -> {'SOT223'}, 'BQ771800DPJR' -> {'SON', 'DPJ'}."""
    vs = mpn_variants(part)
    toks, codes = set(), set()
    if not vs:
        return toks, codes
    head = {re.match(r"[A-Z]*", v).group(0) for v in vs}   # STULPI01A: "ULPI" is the family name, not a package code
    # a line that names this MPN as a whole word, when any does: LM358D's row, not LM358DGKR's (VSSOP) or LM358PW's
    # (round 1 of compartmental testing, open item 12); a part whose whole name is on no line with a package (a title,
    # and the table lists it only with a suffix: LM358DRG4) keeps every line that starts with it
    whole = lambda ln: any(re.search(rf"(?<![A-Z0-9]){re.escape(v)}(?![A-Z0-9])", ln) for v in vs)
    exact = any(whole(ln) and package_tokens(ln) for t in texts for ln in norm_text(t).upper().splitlines())
    for t in texts:
        last, t = set(), norm_text(t).upper()
        one = re.sub(r"\s+", "", t)
        for ln in t.splitlines() if any(v in one for v in vs) else ():   # (a page without the MPN adds nothing)
            here = package_tokens(ln)
            flat = re.sub(r"\s+", "", ln)
            if whole(ln) if exact else any(v in flat for v in vs):
                toks |= here or last
                for w in re.findall(r"(?<![A-Z0-9])([A-Z]{2,4}|\d{2}[A-Z]\d?(?:-[A-Z])?|[A-Z]{1,4}\d{4}[A-Z])(?![A-Z0-9])", ln):
                    if w not in STOP and w not in FAMILY and not any(w == v or w in h for v in vs for h in head) and (
                            any(w in v for v in vs) or re.fullmatch(r"\d{2}[A-Z]\d?(?:-[A-Z])?", w)):
                        codes.add(w)
            if here:
                last = here
    return toks, set(sorted(codes)[:6])


_KEY_ENTRY = re.compile(r"(?<![A-Za-z0-9.+-])([A-Z0-9]{1,3})\s?=\s?")
_KEY_FAM = re.compile(r"^\s*(?:(\d{1,3})\s?-?\s?(?:pins?|leads?|balls?|terminals?)?[\s,]+)?(?:[A-Za-z]+\s+){0,2}(" +   # "Micro FineLine BGA"
                      "|".join(sorted(FAMILY, key=len, reverse=True)) + r")(?:\s?-?\s?(\d{1,3}))?(?![A-Z0-9])")
_KEY_SIZE = re.compile(r"^[^=]{0,30}?\(?(\d{1,2}(?:\.\d+)?)\s?(?:mm)?\s?[x×]\s?(\d{1,2}(?:\.\d+)?)\s?mm")
_KEY_PINS = re.compile(r"^\s*(\d{1,3})\s?-?\s?(?:pins?|leads?|balls?|terminals?)\b", re.I)


def _siblings(texts, part):
    """The family's other MPNs printed in the PDF (same length, same first four characters, a few characters
    different): where they differ from this MPN is where its ordering key varies."""
    p = re.sub(r"\s+", "", str(part or "")).upper()
    if len(p) < 6:
        return p, set()
    rx = re.compile(rf"(?<![A-Z0-9-]){re.escape(p[:4])}[A-Z0-9-]{{{len(p) - 4}}}([A-Z0-9])?(?![A-Z0-9])")
    out = set()
    for t in texts:
        for m in rx.finditer(norm_text(t).upper()):
            w = m.group(0)
            if m.group(1) and m.group(1) not in "RTG":    # one character longer: only a tape-and-reel suffix
                continue
            w = w[:len(p)]
            if w != p and 0 < sum(a != b for a, b in zip(w, p)) <= max(2, len(p) // 3):
                out.add(w)
    return p, out


def ordering_key(texts, part, families=()):
    """A family datasheet's ordering-key legend ("Pin Count  J = 64 pins  N = 100 pins  Q = 144 pins", "Package Type
    A = LQFP", "PP  Package identifier ... LK = 80 LQFP (12 mm x 12 mm)") read against this MPN -> ({'QFP144'},
    [the legend entries used]). A code counts only where it sits in the MPN at a place the family's other MPNs in the
    PDF differ (the N of SAM E70's "-AN" is the temperature range on every part, not 100 pins), so no family MPNs
    printed = nothing decoded. Two entries that disagree (two pin counts, two families) leave that part undecoded.
    A pin count with no family takes the family of families (the hint's or the ordering table's) when it has one.
    -> (tokens, entries used, {token: (a, b)} the body size an entry prints, "LK = 80 LQFP (12 mm x 12 mm)")."""
    p, sibs = _siblings(texts, part)
    if not sibs:
        return set(), [], {}
    vary = {i for s in sibs for i, (a, b) in enumerate(zip(s, p)) if a != b}
    full, fams, pins, why, sizes = set(), set(), set(), [], {}
    for t in texts:
        t = norm_text(t)
        ents = list(_KEY_ENTRY.finditer(t))
        for k, m in enumerate(ents):
            code = m.group(1)
            desc = t[m.end():ents[k + 1].start() if k + 1 < len(ents) else m.end() + 60][:60]
            fm, pm = _KEY_FAM.match(desc), _KEY_PINS.match(desc)
            if not fm and not pm:
                continue
            spans = [i for i in range(len(p) - len(code) + 1) if p.startswith(code, i)]
            if not any(vary & set(range(i, i + len(code))) for i in spans):
                continue
            after = fm.group(3) if fm else None       # "S = SOIC 8"; never the 208 of "S = SOIC 208mil" (a body width)
            if after and _BODY_SIZE.match(desc[fm.end(3):].upper()):
                after = None
            n = fm and (fm.group(1) or after) or pm and pm.group(1)
            fam = fm and FAMILY[fm.group(2)]
            if fam and not n:                         # Altera's EPM1270M256: M = Micro FineLine BGA, then the pin
                for i in spans:                       # count printed in the MPN right after it (where siblings differ)
                    d = re.match(r"\d{2,4}(?![0-9])", p[i + len(code):])
                    if d and vary & set(range(i + len(code), i + len(code) + len(d.group(0)))) and any(
                            re.search(rf"(?<![\d.]){d.group(0)}\s?-?\s?(?:pin|ball|lead)s?\b", x, re.I) for x in texts):
                        n = d.group(0)            # (printed as a count: Cyclone's F17 is a 17 mm body, not 17 pins)
                        break
            if fam in NEEDS_NUM and not (fm.group(1) or after):   # "SO" / "TO" alone is a word, not a package
                fam = None
                if not pm:
                    continue
            if fam and n:
                full.add(fam + n)
                sz = _KEY_SIZE.search(desc)
                if sz:                                # two entries printing two bodies: no size (never by text order)
                    v = tuple(sorted((float(sz.group(1)), float(sz.group(2)))))
                    sizes[fam + n] = v if sizes.get(fam + n, v) == v else None
            elif fam:
                fams.add(fam)
            elif n:
                pins.add(n)
            why.append(f"{code} = {' '.join(desc.split())[:40]}")
    if len(full) > 1:
        return set(), why, {}
    fam_all = {re.sub(r"\d+$", "", x) for x in full} | fams
    pin_all = {re.sub(r"^\D+", "", x) for x in full} | pins
    if len(fam_all) > 1 or len(pin_all) > 1:          # disagreeing entries: whatever is agreed is still kept below
        fam_all = fam_all if len(fam_all) == 1 else set()
        pin_all = pin_all if len(pin_all) == 1 else set()
        full = set()
    if full:
        return full, why, {k: v for k, v in sizes.items() if k in full and v}
    if not fam_all and pin_all:
        fam_all = {re.sub(r"\d+$", "", f) for f in families}
        if len(fam_all) != 1:
            return set(), why, {}
    if not fam_all:
        return set(), why, {}
    f = next(iter(fam_all))
    return {f + next(iter(pin_all), "")}, why, {}


MARK = {"drawing": re.compile(CATS["drawing"].pattern + r"|packag(e|ing)\b|mechanical", re.I),
        "land": CATS["land"], "pinout": CATS["pinout"], "ordering": CATS["ordering"]}
MARK_W = {"drawing": 4, "land": 3, "pinout": 3, "ordering": 2}
MARK_NOISE = re.compile(NOISE.pattern + r"|thermal|temperature|marking|reliability|\besd\b|moisture|storage|package characteristics", re.I)


def page_marks(data):
    """The PDF's bookmarks (outline) as the chapter each page is in: per page, the titles from the top level down to the
    deepest bookmark that covers it ("62. Packaging Information > 62.5 LQFP100"), "" where none does. None when the
    PDF has no bookmarks or pypdf cannot read them. A bookmark covers its page up to the next bookmark at its level
    or above. A page where other bookmarks start holds each of them, as chains of their own joined by " | ", in
    document order: the section still in force at its top (unless one starts at the top), then each one that starts on
    it (SAM E70 p30: the end of 6.1.1, 6.1.2 and 6.1.3, then "6. Package and Pinout > 6.2 144-lead Package Pinout",
    never 6.2 as a child of 6.1.3; p1931: LQFP144's tables above the LFBGA144 bookmark half-way down)."""
    try:
        import logging, pypdf
        logging.getLogger("pypdf").setLevel(logging.ERROR)
        rd = pypdf.PdfReader(io.BytesIO(data))
        n, flat = len(rd.pages), []

        def walk(items, depth):
            for it in items:
                if isinstance(it, list):
                    walk(it, depth + 1)
                    continue
                try:
                    pg = rd.get_destination_page_number(it)
                except Exception:
                    continue
                if pg is not None and 0 <= pg < n:
                    try:                              # how far down the page the bookmark points (1 = the top)
                        top = getattr(it, "top", None)
                        h = float(rd.pages[pg].mediabox.height)
                        frac = min(1.0, float(top) / h) if top is not None and h > 0 else 1.0
                    except Exception:
                        frac = 1.0
                    flat.append((depth, pg, " ".join(str(getattr(it, "title", "") or "").split()), frac))
        walk(rd.outline or [], 0)
    except Exception:
        return None
    if not flat:
        return None
    chains, stack = [], []                            # each bookmark's titles from the top level down
    for depth, _, title, _ in flat:
        stack = stack[:depth] + [title]
        chains.append(" > ".join(stack))
    starts = {}
    for k, (_, pg, _, _) in enumerate(flat):
        starts.setdefault(pg, []).append(k)
    marks, cur = [], None                             # cur: the last bookmark started before this page
    for i in range(n):
        here = starts.get(i, [])
        secs = ([] if cur is None or here and flat[here[0]][3] >= 0.75 else [cur]) + here
        out = []
        for k in secs:
            c = chains[k]
            out = [o for o in out if not c.startswith(o + " > ")]   # an ancestor goes when its child is listed
            if c not in out:
                out.append(c)
        marks.append(" | ".join(out))
        if here:
            cur = here[-1]
    return marks


_STATUS = r"(?:ACTIVE|NRND|PREVIEW|OBSOLETE|LIFEBUY|Active|Preview|Obsolete)"
ADDENDUM_ROW = [                                       # TI's Package Option Addendum, one orderable part per line:
    re.compile(r"(?P<pkg>[A-Z][A-Z0-9-]{1,9})\s*\((?P<code>[A-Z0-9]{1,4})\)\s*\|?\s*(?P<pins>\d{1,4})\b"),   # HTSSOP (PWP) | 16
    re.compile(rf"\b{_STATUS}\s+(?:\S+\s+)?(?P<pkg>[A-Z][A-Z0-9-]{{1,9}})\s+(?P<code>[A-Z0-9]{{1,4}})\s+(?P<pins>\d{{1,4}})\s+\d")]  # ACTIVE HTSSOP PWP 16 2000


def _addendum_pages(texts):
    return [i for i, t in enumerate(texts or []) if re.search(r"package option addendum|orderable (device|part number)", t or "", re.I)]


def _plumber_rows(data, pages):
    """The addendum table's rows by column (pdfplumber; [] when it is not installed): [{part, package, code, pins}]."""
    try:
        import logging, pdfplumber
        logging.getLogger("pdfminer").setLevel(logging.ERROR)
    except ImportError:
        return []
    out = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for i in pages:
                for tb in pdf.pages[i].extract_tables() or []:
                    head = None
                    for row in tb:
                        cells = [" ".join(str(c or "").split()) for c in row]
                        low = [c.lower() for c in cells]
                        if any("orderable" in c for c in low) and any(re.search(r"\bpins\b", c) for c in low):
                            head = {"part": next(k for k, c in enumerate(low) if "orderable" in c),   # "Pins", or
                                    "pins": next(k for k, c in enumerate(low) if re.search(r"\bpins\b", c)),   # "Package | Pins"
                                    "drawing": next((k for k, c in enumerate(low) if "drawing" in c), None),
                                    "package": next((k for k, c in enumerate(low) if c.startswith("package") and "qty" not in c
                                                     and "drawing" not in c), None)}
                            continue
                        if not head or len(cells) <= max(v for v in head.values() if v is not None):
                            continue
                        pins = re.fullmatch(r"(?:.*\|)?\s*(\d{1,4})\s*", cells[head["pins"]])     # "16" / "VQFN (RRV) | 36"
                        pk = cells[head["package"]] if head["package"] is not None and head["package"] != head["pins"] \
                            else cells[head["pins"]].split("|")[0].strip()
                        m = re.fullmatch(r"([A-Z][A-Z0-9-]{1,9})\s*\(([A-Z0-9]{1,4})\)", pk)
                        code = cells[head["drawing"]] if head["drawing"] is not None else (m.group(2) if m else "")
                        if pins and cells[head["part"]]:
                            out.append({"part": cells[head["part"]], "package": m.group(1) if m else pk, "code": code,
                                        "pins": int(pins.group(1)), "page": i + 1})
    except Exception:                                 # a PDF pdfminer cannot read: the text lines are used instead
        return []
    return out


def ordering_facts(texts, part, data=None):
    """What the ordering table (TI's Package Option Addendum and tables like it) says about THIS part number:
    {"pins", "package", "code", "page", "how"} or None. Read in code, so no model is asked: pdfplumber's table cells when
    it is installed, else the text lines ("TPS26600PWPR ACTIVE HTSSOP PWP 16 2000 ..." / "HTSSOP (PWP) | 16"). When
    the lines for this part disagree on the pin count, None (the part is ambiguous, not this table's to decide)."""
    vs = mpn_variants(part)
    pages = _addendum_pages(texts)
    if not vs or not pages:
        return None
    hits = []
    for r in (_plumber_rows(data, pages) if data else []):
        flat = re.sub(r"\s+", "", r["part"]).upper()
        if any(flat == v or flat.startswith(v) or v.startswith(flat) and len(flat) >= len(v) - 1 for v in vs):
            hits.append(dict(r, how="pdfplumber table"))
    if not hits:
        for i in pages:
            for ln in norm_text(texts[i]).splitlines():
                first = re.sub(r"\s+", "", ln.split(" ")[0] if ln.strip() else "").upper()
                if not first or not any(first == v or first.startswith(v) or v.startswith(first) and len(first) >= len(v) - 1
                                        for v in vs):
                    continue
                for rx in ADDENDUM_ROW:
                    m = rx.search(ln)
                    if m:
                        hits.append({"part": first, "package": m["pkg"], "code": m["code"], "pins": int(m["pins"]),
                                     "page": i + 1, "how": "text line"})
                        break
    if not hits or len({h["pins"] for h in hits}) != 1:
        return None
    h = hits[0]
    return {k: h[k] for k in ("pins", "package", "code", "page", "how", "part")}


# ---------------------------------------------------------------- dimension tables read in code
# The "Symbol | millimeters Min Typ Max | inches Min Typ Max" table that ST, Nexperia, NXP, onsemi and others print next
# to the package drawing. Read by column with pdfplumber, the numbers come out exactly as printed, so the model's
# reading of the same rows can be checked (and its blanks filled) without asking a model anything.
DIM_SYM = re.compile(r"(?:[A-Za-z]{1,3}\d{0,2}|[\u03b8\u0398\u03b1]\d?)")       # A, A1, b, D2, e, HE, ccc, θ1
DIM_KEY = {"D", "E", "b", "e", "L", "D1", "E1", "HD", "HE"}
DIM_COLS = {"min": "min", "min.": "min", "nom": "nom", "nom.": "nom", "typ": "nom", "typ.": "nom", "max": "max", "max.": "max"}
ELECTRICAL = re.compile(r"\b(parameter|conditions?|test)\b", re.I)
# A land-pattern table names pads, not the part: Microchip's RECOMMENDED LAND PATTERN prints "Contact Pitch  E  1.27"
# beside C, X1 and Y1, and read as package dimensions its E (pitch) "conflicts" with the lead span E (ATECC608A
# SOIC-8 p77, MCP test 2026-12-01: a correct 6 mm span was rejected for it).
# Its own rows only: the package table of a Microchip DFN says "Contact Width b" and "Exposed Pad Width E2" too.
LAND_ROW = re.compile(r"contact pad|contact pitch|land pattern|distance between pads|center pad", re.I)
UNIT_HEAD = (("mm", re.compile(r"millimet|^mm$|\(mm\)", re.I)), ("in", re.compile(r"inch", re.I)),
             ("mil", re.compile(r"^mils?$|\(mils?\)", re.I)))


def _dim_val(c):
    c = c.replace("\u2212", "-").replace("\u2013", "-").replace("\u00b0", "").strip()
    c = re.sub(r"\s*\b(BSC|TYP|REF|BASIC)\b\.?|^\(|\)$", "", c, flags=re.I).strip()
    if c in ("", "-", "--", "\u2014"):
        return None
    try:
        return float(c.replace(",", "."))
    except ValueError:
        return "?"


def _sym(c):
    return re.sub(r"(\s*\(\d*\)?)+$", "", c.strip())     # "b(9)(11)", "A1(12)": footnote marks


def _dim_table(tb, page_unit):
    """One pdfplumber table -> {"unit", "rows": {symbol: {"min", "nom", "max", "span"}}} or None (not a dimension table)."""
    rows = [[" ".join(str(c or "").split()) for c in r] for r in tb if r]
    if not rows or any(ELECTRICAL.search(" ".join(r)) for r in rows[:4]):
        return None
    hi = next((i for i, r in enumerate(rows[:5]) if sum(c.lower() in DIM_COLS for c in r) >= 2), None)
    if hi is None:
        return None
    head = rows[hi]
    units = [None] * len(head)                        # unit per column, from a row above ("millimeters" spans 3 cells)
    for r in rows[max(0, hi - 2):hi + 1]:
        cur = None
        for k, c in enumerate(r):
            u = next((u for u, rx in UNIT_HEAD if c and rx.search(c)), None)
            cur = u or (cur if not c or c.lower() in DIM_COLS else None)
            if cur and units[k] is None:
                units[k] = cur
    groups = {}
    for k, c in enumerate(head):
        if c.lower() in DIM_COLS:
            groups.setdefault(units[k] or page_unit, {})[DIM_COLS[c.lower()]] = k
    unit = "mm" if "mm" in groups else next((u for u in groups if u), None)
    if not unit:
        return None
    cols = groups[unit]
    first = min(cols.values())
    body = rows[hi + 1:]
    sym_col = max(range(first), key=lambda k: sum(1 for r in body if k < len(r) and DIM_SYM.fullmatch(_sym(r[k]))),
                  default=None)
    if sym_col is None:
        return None
    if any(LAND_ROW.search(" ".join(r[:sym_col + 1])) for r in rows):
        return None
    out = {}
    for r in body:
        if len(r) <= max(cols.values()):
            continue
        sym = _sym(r[sym_col])
        if not DIM_SYM.fullmatch(sym):
            continue
        cell = {x: r[cols[x]] if x in cols else "" for x in ("min", "nom", "max")}
        vals = {x: _dim_val(v) for x, v in cell.items()}
        if "?" in vals.values() or all(v is None for v in vals.values()):
            continue
        filled = [x for x, v in cell.items() if v]
        out[sym] = dict(vals, span=len(filled) == 1 and not any(v.strip() in ("-", "\u2014") for v in cell.values()))
    if len(out) < 3 or not DIM_KEY & set(out):
        return None
    return {"unit": unit, "rows": out}


def _unit_rows_table(pg):
    """NXP / Nexperia's unruled table, symbols across and limits down:
         Unit A A1 bp c D E e ...
         max 1.1 0.1 0.48 ...
      mm nom ...
         min 0.9 ...
    Each number belongs to the symbol above it (nearest by x), so this needs word positions, not text lines."""
    lines, top = {}, None
    for w in sorted(pg.extract_words(), key=lambda w: w["top"]):
        if top is None or w["top"] - top > 3:         # same line: tops within 3 pt ("Unit(1)" sits 1.3 pt above "A1")
            top = w["top"]
        lines.setdefault(top, []).append(w)
    keys = sorted(lines)
    for i, k in enumerate(keys):
        ln = sorted(lines[k], key=lambda w: w["x0"])
        if not re.fullmatch(r"Unit(\(\d+\))?", ln[0]["text"]) or len(ln) < 4:
            continue
        syms = [(_sym(w["text"]), (w["x0"] + w["x1"]) / 2) for w in ln[1:]]
        if not all(DIM_SYM.fullmatch(t) for t, _ in syms):
            continue
        gap = min((b - a for (_, a), (_, b) in zip(syms, syms[1:])), default=10)
        rows, unit = {t: {"min": None, "nom": None, "max": None, "span": False} for t, _ in syms}, None
        for k2 in keys[i + 1:i + 8]:
            ln2 = sorted(lines[k2], key=lambda w: w["x0"])
            lab = [w for w in ln2 if w["text"].lower() in ("min", "nom", "max")]
            u = next((w["text"].lower() for w in ln2 if w["text"].lower() in ("mm", "inches", "inch", "mils")), None)
            if u and unit and u != unit:
                break                                 # the inch rows: the mm ones are enough
            unit = unit or u
            if not lab:
                if rows and any(v["max"] or v["min"] for v in rows.values()):
                    break
                continue
            x = DIM_COLS[lab[0]["text"].lower()]
            for w in ln2:
                if w["x0"] <= lab[0]["x1"]:
                    continue
                v = _dim_val(w["text"])
                if not isinstance(v, float):
                    continue
                c = (w["x0"] + w["x1"]) / 2
                t, d = min(((t, abs(c - sx)) for t, sx in syms), key=lambda z: z[1])
                if d < 0.6 * gap and rows[t][x] is None:
                    rows[t][x] = v
        rows = {t: v for t, v in rows.items() if any(v[x] is not None for x in ("min", "nom", "max"))}
        if (unit or "mm") == "mm" and len(rows) >= 3 and DIM_KEY & set(rows):
            return {"unit": "mm", "rows": rows}
    return None


CASE_NUMBER = re.compile(r"\bCASE\s+(?:OUTLINE\s+)?(\d{2,4}[A-Z]{0,2})(?![A-Za-z0-9])")


def case_numbers(text):
    """The outline ('CASE 846B-03', 'CASE 489AA') numbers a page prints: onsemi heads each drawing with one."""
    return sorted(set(CASE_NUMBER.findall(str(text or ""))))


def dim_tables(data, pages, texts=None):
    """Dimension tables on these pages (1-based), read by column: [{"page", "unit", "rows"}]; [] without pdfplumber,
    or when none is found (TI and ADI print the numbers on the drawing itself, so the model reads those)."""
    try:
        import logging, pdfplumber
        logging.getLogger("pdfminer").setLevel(logging.ERROR)
    except ImportError:
        return []
    want = [p for p in pages if not texts or re.search(r"\bmin", texts[p - 1] or "", re.I) and re.search(
        r"\bmax", texts[p - 1] or "", re.I)]
    out = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for p in want:
                if not 1 <= p <= len(pdf.pages):
                    continue
                pg = pdf.pages[p - 1]
                txt = (texts[p - 1] if texts else pg.extract_text()) or ""
                page_unit = "mm" if re.search(r"millimet|in mm|\(mm\)|unit: mm", txt, re.I) else None
                found = [t for t in (_dim_table(tb, page_unit) for tb in pg.extract_tables() or []) if t]
                if not found and re.search(r"^Unit\b", txt, re.M):
                    found = [t for t in [_unit_rows_table(pg)] if t]
                cases = {q: case_numbers(texts[q - 1]) for q in (p - 1, p, p + 1) if texts and 1 <= q <= len(texts)}
                cases = {q: c for q, c in cases.items() if c}
                out += [dict(t, page=p, **({"cases": cases} if cases else {})) for t in found]
    except Exception:                                 # a PDF pdfminer cannot read: the model's reading stands alone
        return []
    return out


def page_scores(texts, part=None, package=None, marks=None):
    """-> (rows, own, codes, {pdf: the packages the PDF's ordering table or ordering key names for this part, key: the
    ordering-key entries used}). Per page: {cat: score} plus 'own' (names this part's package or drawing code) and 'other' (names only another
    package). Table-of-contents pages and tape/reel/revision pages score low. marks (page_marks): the bookmark chapter
    each page is in; a page in a "Packaging Information" / "Pin Configuration" chapter scores for it, and a chapter
    titled with a package ("62.5 LQFP100") says which package the page is about, even when the page is a drawing
    with little text."""
    texts = [norm_text(t) for t in texts]             # once: the functions below then find nothing left to translate
    hint = package_tokens(package or "")
    otoks, codes = ordering_codes(texts, part)
    fx = ordering_facts(texts, part)                  # TI's addendum: this part's package designator (D, NS, PW ...)
    desig = {fx["code"].upper()} if fx and fx.get("code") else set()
    desig |= {c for c in codes if re.fullmatch(r"[A-Z]{1,4}", c)}   # "TXB0101YZP": YZP on the line naming the part
    ktoks, key, sizes = ordering_key(texts, part, hint | otoks)
    slash = False
    if not (codes or desig or otoks or ktoks):        # no ordering line for the part: its MPN's own package letters
        codes, otoks = slash_code(texts, part)
        slash = bool(codes) and not hint
        codes = codes or mpn_tail_codes(texts, part)
    hint_n = outline_counts(package or "") or ordering_counts(texts, part)   # "SOT-23-3": the
                                                      # outline's lead count, which its token drops
    otoks = _agree(hint, otoks, set(re.findall(r"\d+", package or "")))   # ("SOIC-14-16": 14 pins, 16 body; the
    own = hint | otoks | ktoks                        # ordering key is decoded from the MPN itself: it stays)
    own_counts = {int(n_) for t in own for _, n_ in [_fam_n(t)] if n_}   # pin counts (SOT23's 23 is its name)
    # the body width the ordering key prints for this part's package ("SS = 8-pin SOIC 208-mil" -> {'SO': {208}}): a
    # page that names the family at another width only is another package's (W25Q64JV's "Pin Configuration SOIC
    # 300-mil" is the 16-pin part's; W25Q16JV's "8-Pin SOIC 208-mil" drawing is not the 150-mil part's)
    own_mils = {f: w for f, w in body_mils(" ; ".join(key)).items() if any(_fam_n(t)[0] == f for t in ktoks)}
    sec_n = {}
    for x in marks or ():
        for sec in (x or "").split(" | "):
            sec_n[sec] = sec_n.get(sec, 0) + 1
    found = {"pdf": sorted(t + (" {:g}x{:g}mm".format(*sizes[t]) if t in sizes else "")   # "QFP80 12x12mm"
                           for t in otoks | ktoks if re.search(r"\d$", t)), "key": key}
    vs = mpn_variants(part)
    n, rows = len(texts), []
    first_mech = None
    boiler = running = None
    median_len = sorted(len((x or "").strip()) for x in texts)[len(texts) // 2] if texts else 0
    for i, raw in enumerate(texts):
        t = norm_text(raw)
        one = _SPACES.sub(" ", t)                     # "OUTLINE  DIMENSIONS": a heading set in spaced type (LTV-352T)
        s = {c: min(2, len(rx.findall(one))) * (3 if c != "ordering" else 2) for c, rx in CATS.items()}
        if s["drawing"] and all(DIM_REMARK.fullmatch(m_.group(0)) for m_ in CATS["drawing"].finditer(one)):
            # the dimension remark alone counts once, and not on a tape, reel or reliability page, which prints it too
            s["drawing"] = 0 if NOT_DRAWING.search(t) else 3
        if not s["drawing"] and len(t) < DIM_HEADING_MAX and DIM_HEADING.search(t) and not NOT_DRAWING.search(t):
            s["drawing"] = 3
        for c, rx in TABLE.items():
            if rx.search(t) and (c != "drawing" or (DIM_SYMS.search(t) and re.search(r"\bmm\b|millimet|\binch", t, re.I))):
                s[c] += 2                             # a dimension table: min/max with A1/D1/E1/b/e and a length unit
        flat = re.sub(r"\s+", "", t).upper()
        s["mpn"] = 4 if vs and any(v in flat for v in vs) else 0
        if s["mpn"] and s["ordering"]:
            s["ordering"] += 4
        ptoks = package_tokens(t)
        if DSBGA_BOX.search(t):                       # TI's old image-only DSBGA drawing: its only text is the size box
            s["drawing"] += 5
        has_code = any(re.search(rf"(?<![A-Z0-9]){re.escape(c)}(?![A-Z]|\d(?![\dA-Z])|-0\d\d)", t.upper())
                       for c in codes)                # ("JEDEC Equivalent: MS-001" on a PDIP page is not Microchip's MS)
        s["own"] = bool((own and _tok_match(own, ptoks)) or has_code)
        if s["own"] and not has_code and _other_width(own_mils, t):   # this family at another body width only
            s["own"] = False
        s["other"] = bool(ptoks) and not s["own"] and bool(own or codes)
        s["solo"] = s["own"] and len(ptoks) <= 1      # names this package and no other
        dwg = {m_.group(1): int(m_.group(2)) for m_ in _DWG_ID.finditer(t)}   # (as printed: "heightD0014A")
        if "GENERIC PACKAGE VIEW" in t:                 # "RGE 24 VQFN", "VQFN - 1 mm max heightRHB 32"
            dwg.update((m_.group(1), int(m_.group(2))) for m_ in _GENERIC_VIEW.finditer(t))
        mech = s["drawing"] or s["land"] or TABLE["drawing"].search(t) or "GENERIC PACKAGE VIEW" in t
        if dwg and desig:                             # TI drawing numbers (D0014A, NS0014A): SOIC-14 and SOP-14 are
            if set(dwg) & desig:                      # both "SO14", the designator tells them apart
                s["own"], s["other"], s["solo"] = True, False, len(dwg) == 1
            elif mech:
                s["own"], s["other"], s["solo"] = False, True, False
        elif dwg and own_counts and mech:             # no designator known: the drawing number's pin count (16550:
            if any(v in own_counts for v in dwg.values()) and not s["other"]:   # N0040A is the DIP-40, FN0044A
                # another package; a TSSOP-14 page's PW0014A stays another package for a SOIC-14)
                s["own"], s["other"] = True, False
                s["solo"] = s["solo"] and len(dwg) == 1
            else:
                s["own"], s["other"], s["solo"] = False, True, False
        page_n = outline_counts(t) if hint_n and s["own"] else {}
        for k, ns in hint_n.items():                  # this outline with other lead counts only (TSOT-23-5 for a
            if page_n.get(k):                         # SOT-23-3): another package's page. A count one off is the
                tol = 1 if k.startswith(TAB_OUTLINES) else 0   # same body: makers count a TO tab or not (KiCad's
                far = {c for c in page_n[k] if all(abs(c - h) > tol for h in ns)}   # TO-252-2 is ROHM's TO252-3)
                if far == page_n[k]:
                    s["own"], s["other"], s["solo"] = False, True, False
                elif far:
                    s["solo"] = False
        if re.search(r"orderable|package option addendum|ordering information", t, re.I):
            s["drawing"] //= 3                        # "Package Drawing" is a column of the ordering table there
        # TI's Package Option Addendum ("PACKAGING INFORMATION", "Addendum-Page 1") is an ordering table, never the
        # drawing, and its tape-and-reel / package-materials pages that follow name the MPN on every row. In a
        # 30-part run (2026-12-01) the addendum's leftover drawing point, times 3 for naming this package alone, tied
        # the image-only MECHANICAL DATA pages and won on its MPN and ordering points: BQ24075RGTR was sent no drawing
        # or land page (38-40), INA226AIDGSR its outline (36) but not its land pattern (37), with the tape-and-reel
        # pages (34, 35) in their place. The addendum keeps its place as the ordering page; a noise page's MPN no
        # longer counts toward its score.
        addendum = bool(re.search(r"package option addendum|addendum-page", t, re.I))
        if addendum:
            s["drawing"] = s["land"] = 0
        toc = len(re.findall(r"\.{5,}|(?:\. ){5,}", t)) >= 6
        s["noise"] = _noise(t, vs)
        if toc or s["noise"]:
            for c in CATS:
                s[c] = s[c] // 4
            if s["noise"]:
                s["mpn"] = 0
        s["toc"] = toc
        if first_mech is None and (s["drawing"] or s["land"] or addendum) and i >= n // 3:   # (TI: drawings follow it)
            first_mech = i
        s["blank"] = len(t.strip()) < 40 and not addendum   # (a short "Addendum-Page 2" is not an image drawing)
        numbered = any(re.search(r"\d", x) for x in ptoks)
        if not s["blank"] and not addendum and len(t.strip()) < 400 and 3 * len(t.strip()) < median_len:
            # an image-only page whose only text is the running header and footer (TPS2120YFPR p35, MCP test
            # 2026-12-18: TI's YFP0020 DSBGA outline, a picture under "TPS2120, TPS2121 ... Product Folder Links",
            # was never sent, so the read had the land pattern but no body size or ball diameter). Word by word:
            # the header's lines are joined differently on odd and even pages ("... 2020 www.ti.com"). Only a page
            # far shorter than the document's usual page: one whose body repeats on every page is not an image
            if running is None:
                running = _running_words(texts)
            left = [w for w in _words(t) if w not in running]
            s["blank"] = bool(running) and len("".join(left)) < 30
        if s["solo"] and not any(s[c] for c in CATS) and CAPTION.search(t) and (
                numbered or _COUNT_RX.search(t)):   # ("8-PIN JEDEC 208MIL BROAD SMALL
            # OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE (B)": IS25LP128F p176, an image under that caption)
            if boiler is None:
                boiler = _boilerplate(texts)
            body = "\n".join(ln for ln in t.splitlines() if _line_key(ln) not in boiler).strip()
            if not numbered:                          # the pin count printed apart from the family word: "10.5 8-PIN
                # JEDEC 208MIL BROAD SMALL OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE (B)" over a picture (ISSI
                # IS25LP128F p176, 2026-12-06: drawing 0, so the part's only drawing was never sent). Every count in
                # the title must be this package's: a 14-pin SOIC's page is not an 8-pin SOIC's drawing
                counts = {int(m_.group(1)) for m_ in _COUNT_RX.finditer(body)}
                numbered = bool(counts) and (not own_counts or counts <= own_counts)
            if numbered and len(body) < 120 and CAPTION.search(body) and not MARK_NOISE.search(body):
                if not has_code and _other_width(own_mils, body, title=True):   # titled with another body width:
                    s["own"], s["other"], s["solo"] = False, True, False         # that width's picture, not this part's
                else:
                    s["drawing"] = max(s["drawing"], 5)   # the running header and footer aside, an image drawing
                                                          # captioned only "Package Name TO252-3" (ROHM BD33FC0FP p35)
        s["mark"] = ""
        m = (marks[i] if marks and i < len(marks) else "") or ""
        if m and not toc and not s["noise"]:
            secs, hits, leaves = m.split(" | "), set(), []
            mine = theirs = 0                         # sections on the page about this package / only another one
            sure = False                              # one of them names this package (family and count) alone
            for sec in secs:                          # (a page where bookmarks start holds each section: page_marks)
                chain = sec.split(" > ")
                leaf = chain[-1]
                hit, named = [], package_tokens(leaf) or _COUNT_RX.search(_SEC_NO.sub("", leaf))
                wide = sec_n.get(sec, 0) > 4          # a whole chapter, not one drawing or table
                for c, rx in MARK.items():            # the deepest bookmark says what the page is ("Table 82. LQFP32 -
                    if MARK_NOISE.search(leaf) or wide and not named:   # Mechanical data"). A chapter ("Mechanical,
                        break                         # Packaging, and Orderable Information") also holds tape-and-reel
                    if rx.search(leaf) or named and any(rx.search(x) for x in chain[:-1]):   # and notice pages: it
                        hit.append(c)                 # counts only when it names a package ("62.5 LQFP100")
                hits |= set(hit)
                titled = next((x for x in reversed(chain) if package_tokens(x)), "")   # the title naming a package
                mtoks = package_tokens(titled) if titled else set()
                count = next((int(m_.group(1)) for x in reversed(chain) for m_ in [_COUNT_RX.search(_SEC_NO.sub("", x))]
                              if m_), None)   # ("6 Pin Configuration": the 6 is the chapter's number, not a pin count)
                if hit and mtoks and (own or codes):
                    if own and _tok_match(own, mtoks) and not _other_width(own_mils, titled, title=True):
                        mine += 1
                        sure = sure or len(mtoks) <= 1
                    else:
                        theirs += 1
                elif hit and count and own_counts:    # "6.2 144-lead Package Pinout": the pin count alone
                    if count in own_counts:
                        mine += 1                     # (this package's count; another package may share it: never solo)
                    else:
                        theirs += 1
                if hit:
                    leaves.append(leaf)
            for c in hits:
                s[c] += MARK_W[c]
            if mine:                                  # a section about this package is on the page
                s["own"], s["other"], s["solo"] = True, False, sure and not theirs
            elif theirs:                              # the chapter is about another package, whatever the page says
                s["own"], s["other"], s["solo"] = False, True, False
            if leaves:
                s["mark"] = " | ".join(leaves)
        if slash and not (s["drawing"] or s["land"]):   # known from a drawing's heading only: Microchip heads a pin table
            s["other"] = False                        # shared by the SSOP and the SPDIP "PDIP, SOIC" (PIC18F26K22)
        rows.append(s)
    for i, s in enumerate(rows):                      # image-only drawing pages at the back of the document
        if s["blank"] and first_mech is not None and i > first_mech - 3 and i >= n // 2 and i < n - 1:
            s["drawing"] = max(s["drawing"], 3)
    return rows, own, codes, found


def _rank(s, cat):
    v = s[cat]
    if not v:
        return 0
    if cat in ("drawing", "land") and (s["own"] or s["other"]):
        v = v * (3 if s["solo"] else 1.5) if s["own"] else v * 0.3   # a page about this package alone beats a shared one
    if cat == "pinout" and s["own"]:
        v *= 1.5
    return v


_DRAWN_PINS = re.compile(r"top view|(?:functional|connection|schematic|marking) diagram|\bschematic\b", re.I)
OTHER_MAX = 3               # drawing / land pages of an unmatched package sent when no page names this part's
TIED_IMAGES = 3             # more image-only drawing pages sent when they tie with the best one
PIN_TABLE_EXTRA = 6         # pages a "(continued)" pin table may run past the page budget
_TABLE_NO = re.compile(r"\bTable\s+(\d+(?:[-.]\d+)?)(?:\.?\s|:)", re.I)   # "Table 12. ", Microchip's "TABLE 3-1:"
_CAPTION_CONT = re.compile(r"\bTable\s+(\d+(?:[-.]\d+)?)(?:\.?\s|:)[^\n]{0,120}?(?:\bcontinued\b|\(cont(?:\.|inued)?\))",
                           re.I)


def _prints_dims(t):
    """The page prints dimensions: at least six decimal numbers (a drawing's or its table's), never a list of names."""
    return len(DIM_NUM.findall(norm_text(t or ""))) >= 6


def pick_pages(texts, budget, part=None, package=None, marks=None, first=None):
    """-> (sorted 1-based pages, {page: [why]}) or (None, {}) when there is no text layer or nothing matched.
    first: pages that go in before anything else (a wider try keeps every page the narrower one sent). Then the best
    page for each need (drawing, pin table, land pattern, ordering), then the page after the drawing (drawings and
    their tables run over), then the rest by score, up to budget pages."""
    if not texts or not any((t or "").strip() for t in texts) or budget <= 0:
        return None, {}
    rows, own, codes, found = page_scores(texts, part, package, marks)
    total = lambda i: (sum(_rank(rows[i], c) for c in CATS) + rows[i]["mpn"])
    if not any(total(i) for i in range(len(rows))):
        return None, {}
    # the family member the MPN names before its ordering suffix ("USB2514B" of USB2514B-I/M2). A family datasheet's
    # pin diagrams, one per member, tie (USB251xB p7-9), and the lowest page went: the 2-port USB2512B's for the 4-port
    # USB2514B-I/M2, whose pins 6, 7, 18 and 19 are NC there (review 2026-12-09). In a tie a pin page naming this member
    # goes first, and one naming only another member (as long, the same first four characters, a digit where this one
    # has a digit: never the family's "USB251xB") last. A list names each member in it: "ATtiny25/45/85" names the
    # ATtiny85, "ATmega16U4/32U4" the ATmega32U4, "USB2512B/12Bi" not the USB2514B
    mpn = re.sub(r"\s+", "", norm_text(str(part or ""))).upper()
    base = re.match(r"[A-Z0-9]*", mpn).group(0)
    member = [0] * len(rows)
    if base != mpn and len(base) >= 5 and re.search(r"\d", base) and re.search(r"[A-Z]", base):
        shape = "".join(r"\d" if ch.isdigit() else "[A-Z]" for ch in base[4:])
        word = re.compile(rf"(?<![A-Z0-9])({re.escape(base[:4])}{shape})((?:/[A-Z0-9]+)*)(?![A-Z0-9])")
        for i, t in enumerate(texts):
            names = set()
            if rows[i]["pinout"] and not rows[i]["noise"] and not rows[i]["toc"]:
                for m_ in word.finditer(norm_text(t or "").upper()):
                    names.add(m_.group(1))
                    if any(m_.group(1)[:k] + q == base for q in m_.group(2).split("/")[1:] for k in range(len(base))):
                        names.add(base)
            member[i] = 1 if base in names else -1 if names else 0
    keep, why = [], {}
    for q in first or []:
        if 1 <= q <= len(rows) and q not in keep and len(keep) < budget:
            keep.append(q)
            why.setdefault(q, []).append("sent on the narrower try")

    def add(i, reason):
        if 0 <= i < len(rows) and len(keep) < budget and i + 1 not in keep:
            keep.append(i + 1)
            why.setdefault(i + 1, []).append(reason)
        elif 0 <= i < len(rows) and i + 1 in keep:
            why.setdefault(i + 1, []).append(reason)

    best = {}
    for cat in ("drawing", "pinout", "land", "ordering"):
        cands = [i for i in range(len(rows)) if _rank(rows[i], cat) > 0 and not (cat in ("drawing", "land") and rows[i]["other"])]
        if cands:
            best[cat] = max(cands, key=lambda i: (_rank(rows[i], cat), total(i), member[i], -i))
            add(best[cat], cat)
            if cat == "drawing" and rows[best[cat]]["blank"]:
                # image-only drawing pages nothing tells apart (AM26LS31CD, held-out test 2026-11-12: N, D, W and J
                # drawings with no text layer, all scoring alike; the lowest page, the PDIP, was sent and the SOIC
                # was not): send every tied one, so the model reads the titles in the images
                key = (_rank(rows[best[cat]], cat), total(best[cat]))
                for i in [i for i in cands if i != best[cat] and rows[i]["blank"] and
                          (_rank(rows[i], cat), total(i)) == key][:TIED_IMAGES]:
                    add(i, "drawing (image-only, tied)")
    d = best.get("drawing")
    if d is None:
        # every drawing names a package the part's own lines do not (MP1584EN-LF-Z: "SOIC8E" on page 17, "EN" in the
        # ordering text): a few are sent rather than no drawing at all
        alt = [i for i, r in enumerate(rows) if r["other"] and not r["toc"] and not r["noise"] and r["drawing"] >= 3]
        if len(alt) <= OTHER_MAX and any(_prints_dims(texts[i]) for i in alt):   # all of them: the
            # right one may be the image-only page (NCP1117ST33T3G "TO-261-4": the SOT-223 page prints no number, and
            # the DPAK page alone was sent)
            for i in alt:
                add(i, "drawing (names another package; no page draws this one)")
    j = best["land"] + 1 if "land" in best else len(rows)   # the land's heading and text on one page, its figure on the
    if j < len(rows) and rows[j]["land"] and not rows[j]["other"] and not rows[j]["noise"] and \
            len((texts[j] or "").strip()) < 700 and len(DIM_NUM.findall(texts[j] or "")) >= 4:   # next (MPXV7002DP)
        add(j, "land (its figure)")
    if "pinout" not in best and _DRAWN_PINS.search(texts[0] or ""):
        add(0, "first page (no pin page found)")      # discretes draw their pin-out there (CSD17578Q3A, ESDA6V1L)
    # (never a table of contents or a tape-and-reel page: W25Q64JV's contents page p2 lists "8-Pin SOIC 208-mil" and
    # "Pin Configuration" and went as its second pin page, review 2026-12-09)
    pins_own = [i for i in range(len(rows)) if rows[i]["own"] and _rank(rows[i], "pinout") > 0 and i != best.get("pinout")
                and not rows[i]["toc"] and not rows[i]["noise"]]
    if pins_own:                                      # a second pin page naming this package (pinout figure + pin table)
        add(max(pins_own, key=lambda i: (rows[i]["solo"], _rank(rows[i], "pinout"), member[i], -i)), "pinout (this package)")
    if "drawing" in best:                             # the drawing's continuation (table, notes, second view)
        j = best["drawing"] + 1
        if j < len(rows) and (rows[j]["drawing"] or rows[j]["land"] or rows[j]["blank"]) and not rows[j]["other"] \
                and not rows[j]["noise"]:                 # (STULPI01A p41: the tape-and-reel outline that follows)
            add(j, "drawing (continued)")
            # image-only pages right after it: TI's land pattern page for the same package has no text layer
            # (TLC5951DAP p51, "LAND PATTERN DATA - DAP", live benchmark 2026-10-21: never sent, so the thermal land
            # was never read); up to two more, past the page budget as a continued pin table goes (12-07 run: two pin
            # pages and the ordering page had filled the budget, and p51 was left out again)
            for k in (j + 1, j + 2):
                if k < len(rows) and rows[k]["blank"] and not rows[k]["other"]:
                    if len(keep) >= budget and k + 1 not in keep and j + 1 in keep:   # (only after a page that went)
                        keep.append(k + 1)
                        why.setdefault(k + 1, []).append("drawing (continued, no text layer, over the page budget)")
                    else:
                        add(k, "drawing (continued, no text layer)")
                else:
                    break
    extra, anyone = 0, not (own or codes)
    for p in sorted({best.get("pinout"), *[q - 1 for q in keep if "pinout (this package)" in why.get(q, [])]} - {None}):
        # a part with no package token of its own: its best pin page too, but only as far as the pages say the table
        # goes on ("(continued)"): no token tells the next page apart as another member's or model's (USB2514B's pin
        # list p10-11, review 2026-12-09; MAX232E's next page is MAX203E's pin diagram)
        if not rows[p]["own"] and not anyone:
            continue
        # a pin table that runs over the following pages ("...continued": SAM E70's 144-pin table, p31-35 after the
        # p29 figure, live benchmark 2026-10-21: only the figure was sent, the read had no pins); another package's
        # page between (the BGA outline) is stepped over once
        skipped = False
        tables = set(_TABLE_NO.findall(norm_text(texts[p])))     # the tables this pin page starts or holds
        for j in range(p + 1, min(len(rows), p + 9)):
            t = norm_text(texts[j])
            if rows[j]["other"] and not skipped:
                skipped = True
                continue
            # "Table 12. Pin assignment and description (continued)" anywhere on the page, for a table the run already
            # holds: ST's text layer puts the caption after the rows (STM32G071RBT6 p43-48, clear-rate run 2026-12-01:
            # the 64-pin table's first rows were sent, the read stopped at pin 17 and built nothing)
            cont = CONTINUED.search(t[:300]) or any(m.group(1) in tables for m in _CAPTION_CONT.finditer(t))
            if rows[j]["other"] or not (TABLE["pinout"].search(t) or cont) or anyone and not (cont and rows[j]["pinout"]):
                break                                 # (no token: a continued table that is a pin table, never
                                                      # LAN8720A's "TABLE 2-9: BUFFER TYPES (CONTINUED)" after its pins)
            tables |= set(_TABLE_NO.findall(t))
            if len(keep) >= budget and j + 1 not in keep and extra < PIN_TABLE_EXTRA and cont:
                keep.append(j + 1)                    # a pin table marked "(continued)" goes in whole, past the
                why.setdefault(j + 1, []).append("pin table (continued, over the page budget)")   # budget (MSP430
                extra += 1                            # F5333IZQW: a 7-page ball table, 3 pages sent, 66 balls unnamed)
                continue
            add(j, "pin table (continued)")
    for i in sorted(range(len(rows)), key=lambda i: (-total(i), -member[i], i)):
        if total(i) <= 0 or len(keep) >= budget:
            break
        if not rows[i]["other"]:                      # a page about another package only comes with the whole PDF
            add(i, "score")
    if len(keep) < budget and 1 not in keep:          # page 1: summary, package list, often the pinout of small parts
        add(0, "first page")
    for p in keep:
        if rows[p - 1]["mark"]:
            why.setdefault(p, []).append(f"bookmark: {rows[p - 1]['mark'][:60]}")
    if own or codes:
        why["_package"] = sorted(own | codes)
    if found["key"]:
        why["_key"] = found["key"][:6]
    if found["pdf"]:                                  # what the PDF itself says this part is (not the hint):
        why["_from_pdf"] = found["pdf"]               # librarian.standard_land
    return sorted(keep), why


# a page that prints the maker's own land for the package (the heading, not "footprint" alone nor layout advice):
# TI "LAND PATTERN EXAMPLE", Diodes "Suggested Pad Layout", onsemi "RECOMMENDED SOLDERING FOOTPRINT", Nexperia
# "Footprint information for reflow soldering", LT "RECOMMENDED SOLDER PAD LAYOUT", Microchip "RECOMMENDED LAND PATTERN"
LAND_PRINTED = re.compile(r"land pattern|recommended\s+(?:soldering\s+|pcb\s+)?(?:footprint|lands?|solder(?:ing)?\s+pad)|"
                          r"(?:suggested|recommended)\s+pad\s+layout|soldering\s+footprint|"
                          r"footprint\s+(?:information\s+)?for\s+(?:reflow|wave)|solder\s+lands|"
                          r"recommended\s+(?:pcb\s+)?mounting\s+pads?", re.I)   # Panasonic (AQY282GS)
# a sentence that sends the reader elsewhere for the land ("For the land pattern, see the Mechanical ... section")
LAND_POINTER = re.compile(r"\b(?:see|refer(?:s|red)?\s+to|shown\s+in|described\s+in|given\s+in|available\s+(?:in|at|on)|"
                          r"go\s+to|visit|download)\b", re.I)
DIM_NUM = re.compile(r"(?<![\d.])\d*\.\d+(?![\d.])")
LAND_SIZES = 2              # sizes printed right after the heading (the Z / X of a two-pad layout at least)
LAND_SPAN = 600             # characters after the heading the land's sizes are looked for in


def prints_land(text):
    """The page prints a land: a land heading (LAND_PRINTED) that is not part of a sentence pointing elsewhere, with
    at least LAND_SIZES decimal sizes in the LAND_SPAN characters that follow it (body dimensions elsewhere on the
    page, an outline page's table, do not count)."""
    t = norm_text(text or "")
    for m in LAND_PRINTED.finditer(t):
        a = max(t.rfind(".", 0, m.start()), t.rfind("\n", 0, m.start())) + 1
        ends = [x for x in (t.find(".", m.end()), t.find("\n", m.end())) if x >= 0]
        if LAND_POINTER.search(t[a:min(ends) if ends else len(t)]):
            continue
        if len(DIM_NUM.findall(t[m.end():m.end() + LAND_SPAN])) >= LAND_SIZES:
            return True
    return False


PULLBACK = re.compile(r"pull[\s-]?back|\bback\s+from\s+(?:the\s+)?package\s+edge", re.I)


def pullback_pages(texts, pages):
    """The pages among `pages` (1-based, the ones a read was sent) whose text says the terminals are pulled back from
    the package edge (a no-lead package's L1: AS5055A, "Dimension L1 represents terminal full back from package edge up
    to 0.15mm", held-out test 2026-11-13). KiCad lands those as *_PullBack, which the table does not carry, and the
    read has no field for L1, so IPC pads from the body reach past the terminals. [] when none says so."""
    sent = {int(q) for q in pages or [] if isinstance(q, int) and not isinstance(q, bool)}
    return [i + 1 for i, t in enumerate(texts or []) if i + 1 in sent and PULLBACK.search(t or "")]


def land_pages(texts, pages, part=None, package=None):
    """The pages among `pages` (1-based, the ones a read was sent) that print a recommended land for this part's
    package (prints_land), not a table of contents or noise. A page about another package only (page_scores 'other')
    is left out, unless the whole PDF names one package only: then its land page is this part's even when it names
    the package another way than the hint (BCR430UW6: SC-74-6 in the BOM, SOT26 on the page). [] when nothing
    qualifies."""
    if not texts or not pages:
        return []
    rows = page_scores(texts, part, package)[0]
    lands = [i + 1 for i, raw in enumerate(texts) if not (rows[i]["toc"] or rows[i]["noise"]) and prints_land(raw)]
    sent = {int(q) for q in pages if isinstance(q, int) and not isinstance(q, bool)}
    named = set().union(*(package_tokens(norm_text(t or "")) for t in texts))    # every package the PDF names
    return [p for p in lands if p in sent and (not rows[p - 1]["other"] or len(named) <= 1)]


def levels(texts, budget, part=None, package=None, n_pages=None, marks=None):
    """The page sets to try, smallest first: [pages] for budget, 3x budget, then None (= the whole PDF). A PDF that
    fits the budget, or has no text layer, gets [None] (whole, as before)."""
    n = n_pages if n_pages is not None else len(texts or [])
    if not budget or not n or n <= budget:
        return [None], {}
    out, why = [], {}
    for b in (budget, budget * 3):
        if b >= n:
            break
        # a wider step keeps the narrower one's pages (TLC5951DAP 10-22: the 22-page try lost the land pattern pages
        # 49-52 the 6-page one had sent, so a better model never saw the thermal land) and must add pages
        got, w = pick_pages(texts, b, part, package, marks, first=out[-1] if out else None)
        if got and (not out or len(set(got) - set(out[-1])) >= max(2, budget // 2)):
            out.append(got)
            why = why or w
    return out + [None], why


# ---------------------------------------------------------------- routing
def difficulty(package=None, n_pages=None, sent_pages=None):
    """0 simple / 1 medium / 2 hard, with the reason. From the package hint (KiCad-style footprint name or package
    text): two- and three-terminal parts are simple; SOIC/SOT/QFN/DFN/DIP up to 32 pins medium; more pins, BGA/LGA/
    CSP, connectors and unknown packages hard. A long PDF (over 40 pages) or many pages sent moves a part up one."""
    h = norm_text(package or "")
    up = h.upper()
    toks = package_tokens(h)
    m = re.search(r"(?<![A-Z0-9])(?:[A-Z]+)-(\d{1,3})(?![0-9])", up)
    pins = None
    for tk in toks:
        fam, num = re.sub(r"\d+$", "", tk), re.sub(r"^\D+", "", tk)
        if num and fam not in OUTLINE_FAMS:
            pins = int(num)
    if pins is None and m and not any(re.sub(r"\d+$", "", t) in OUTLINE_FAMS for t in toks):
        pins = int(m.group(1))
    sot = re.search(r"(?<![A-Z0-9])(SOT|SC|TO)-?\d+(?:-(\d+))?", up)
    if sot and sot.group(2):
        pins = int(sot.group(2))
    elif pins is None and toks & THREE_PIN:           # SOT-23, SOT-323, TO-92 ... with no count: three leads
        pins = 3
    if re.match(r"(R|C|L|D|LED|FB|CP|Fuse|Crystal|Resonator)_", h) or re.search(r"\b(0201|0402|0603|0805|1206|1210|2512)\b", h) \
            or any(t.startswith(("SOD", "SMA", "SMB", "SMC", "DO")) for t in toks):
        tier, why = 0, "two-terminal / chip package"
    elif any(t.startswith(("BGA", "LGA", "CSP")) for t in toks) or re.search(r"connector|header|socket|terminal|usb|jack", h, re.I):
        tier, why = 2, "BGA/LGA/CSP or connector"
    elif pins is not None and pins <= 3:
        tier, why = 0, f"{pins}-pin package"
    elif pins is not None and pins <= 32 and toks:
        tier, why = 1, f"{pins}-pin {sorted(toks)[0]}"
    elif toks and pins is None and any(re.sub(r"\d+$", "", t) in OUTLINE_FAMS for t in toks):
        tier, why = 1, f"{sorted(toks)[0]} outline"
    elif pins is not None:
        tier, why = 2, f"{pins} pins"
    else:
        tier, why = 2, "package unknown"
    if tier < 2 and ((n_pages or 0) > 40 or (sent_pages or 0) > 12):
        tier, why = tier + 1, why + f"; long datasheet ({n_pages or sent_pages} pages)"
    return tier, why


class Router:
    """[datasheet] route / ladder / escalate / max_attempts. A model given explicitly (--model) means one model."""

    def __init__(self, cfg, model=None):
        cfg = cfg or {}
        self.route = cfg.get("route") or "single"
        self.escalate = bool(cfg.get("escalate", True))
        self.max_attempts = int(cfg.get("max_attempts") or 4)
        if model or self.route != "ladder":
            self.ladder = [model or cfg.get("model")]
            self.route = "single"
        else:
            self.ladder = [m for m in (cfg.get("ladder") or LADDER) if m] or [cfg.get("model")]

    def start(self, package=None, n_pages=None, sent_pages=None):
        """-> (rung index, reason)."""
        if len(self.ladder) == 1:
            return 0, "one model for every part ([datasheet] route = \"single\")"
        tier, why = difficulty(package, n_pages, sent_pages)
        return round(tier * (len(self.ladder) - 1) / 2), why

    def next_step(self, rung, level, n_levels, kind, attempts):
        """After an answer judged `kind` (ok | incomplete | failed) at (rung, level): the next (rung, level) to try,
        or None (keep this answer). Incomplete widens the pages before changing the model; failed does the opposite."""
        if kind == "ok" or not self.escalate or attempts >= self.max_attempts:
            return None
        wider = (rung, level + 1) if level + 1 < n_levels else None
        better = (rung + 1, level) if rung + 1 < len(self.ladder) else None
        nxt = (wider or better) if kind == "incomplete" else (better or wider)
        top = len(self.ladder) - 1
        if nxt and attempts + 1 >= self.max_attempts and nxt[0] < top:   # the last answer allowed goes to the top model:
            nxt = (top, n_levels - 1 if kind == "incomplete" else level)   # max_attempts never keeps a cheaper one's
        return nxt


INCOMPLETE = re.compile(r"no value printed|no nominal value printed|cited page\(s\)|pins missing|pin_count missing|"
                        r"pin count: drawing says|has no source page", re.I)
# "pad_table: copied as the model gave it; check every value" is advice for the person (every pad-table read has it),
# not a failed check: only check_pad_table's errors fail the read
FAILED = re.compile(r"^(schema:|self-check:|symbol:|footprint_gen\.build failed|altium_lib\.symbol_from_json failed|"
                    r"pad_table:(?! copied as the model gave it)|land pattern:)|min <= nom <= max violated|implausib|leads would touch| span \d|pins per side|is odd for a "
                    r"dual-row|lead_span min|^exposed_pad\.\w+ [\d.]+ >=|under \d+% of", re.I)


# A failed check that can leave the part built wrong: a dimension, pin layout, pad table or land that contradicts
# itself or the pins. The last answer of a route that still fails one is held before anything is built
# (hold_reasons). Not these, which can fail a read that is right and build nothing wrong from it:
#   schema: / footprint_gen.build failed / altium_lib...failed: the read can't be built, so no footprint comes from it
#     (the standard table may still give the land: KTY83, benchmark 2026-10-23);
#   self-check: the read against its own package name and the family's usual range (LT3652IDD's real 0.45 mm pitch,
#     benchmark 2026-10-23, was built right and counted right). One is not soft: a body far from the one the name
#     states (datasheet.TOO_FAR; a 2 x 2 mm WSON read 2 x 50.8 mm was built with its pads 25 mm out), nor an
#     exposed pad the name and the pin table both give and the read left out (datasheet.NO_EP);
#   symbol: the pins against the pads and the pin count: right parts fail them (a TO-252's cut middle lead with the
#     tab numbered 4, a BGA's unconnected balls left out of the pin table, a pin with no usable name: eval gate
#     answers scored right), and the release check holds them for a person anyway. Only a channel put on another
#     channel's pin (the numbered-bank check) is held here: it builds a symbol wired to the wrong channel.
# The two self-check phrases are named from ecadlib.holds, never copied: reworded there, the writer (datasheet.self_check)
# and this match change together, and a hard hold can't quietly become advice (tests/test_holds.py)
SOFT_FAILED = re.compile(r"^(schema:|self-check:(?!.*(?:" + re.escape(TOO_FAR) + "|" + re.escape(NO_EP) + r"))|"
                         r"footprint_gen\.build failed|altium_lib\.symbol_from_json failed|symbol:(?!.* bank has no ))", re.I)
# One build line is not soft (review 2026-11-23, 1.7): a build that succeeds with pads that touch, when the pads were
# placed from the read's dimensions (an SMA's terminal read twice was written with its two pads 0 mm apart, and the
# librarian builds that read as it is). A pad table is the maker's land copied pad by pad, where pads that meet can be
# the drawing's own (a power package's drain leads on its pad, a 0.35 mm ball grid: eval gate lands scored right): that
# stays advice, and the release check holds the footprint for a person.
SHORTS = re.compile(r"^footprint_gen\.build failed: the pads would short", re.I)
SYMBOL_FAILED = re.compile(r"^symbol:", re.I)


# an exposed pad narrower than a lead, but not under 0.2 mm and a plausible share of the body (15 % of its shorter
# side): a 1 x 1 mm DFN's real pad can be 0.275 mm beside 0.3 mm leads (27 %); a unit slip makes it far smaller, 0.057
# "mm" for 1.45, or 0.203 "mm" for a 7 x 7 QFN's 5.15 mm pad (3 %). Still a failed read, not a hold.
_EP_SMALL = re.compile(r"^exposed_pad\.\w+: ([\d.]+) mm is implausibly small for an exposed pad")


def _soft(line, spec=None):
    if code_of(line) in HARD:                         # coded a hold where it was raised (ecadlib.holds): whatever its words
        return False
    if SHORTS.match(line) and not (spec or {}).get("pad_table"):
        return False
    if SOFT_FAILED.match(line):
        return True
    m = _EP_SMALL.match(line)
    if not m or float(m.group(1)) < 0.2:
        return False
    from .datasheet import _dim
    sides = [d[1] for d in (_dim((spec or {}).get(k)) for k in ("body_length", "body_width")) if d and d[1]]
    return bool(sides) and float(m.group(1)) >= 0.15 * min(sides)


def hard_failures(why, spec=None):
    """The lines of assess()'s reasons that can make the part wrong: failed checks that are not soft, whatever the
    verdict. An 'incomplete' answer (a field left unresolved) keeps its failed lines after the incomplete ones, and
    those still count (review R-RT-1: overlapping pads plus one unresolved field was never held)."""
    return [w for w in why if not str(w).startswith("unresolved: ") and not INCOMPLETE.search(w)
            and FAILED.search(w) and not _soft(w, spec)]


def effective_kind(kind, why, spec=None):
    """assess()'s verdict for ranking a route's answers: an incomplete answer that also fails a hard check ranks with
    the failed ones, below an incomplete answer that fails nothing (Reader._walk, llm.run._better)."""
    return "failed" if kind == "incomplete" and hard_failures(why, spec) else kind


def hold_reasons(res, fp_needed=True):
    """The failed checks to hold a route's last answer for, or [] (ok, or only checks that can't make the part wrong).
    An incomplete answer is held for its hard failed checks too. fp_needed=False (the footprint comes from another
    source): only the symbol's checks count."""
    kind, why = assess(res)
    if kind == "ok":
        return []
    hard = hard_failures(why, res.get("spec"))
    # balls the footprint builds that the pin table never named, still missing after the last read (MSP430F5333IZQW,
    # held-out test 2026-11-12: 113 balls built, 47 named, the rest of the 7-page signal table never sent): the
    # symbol would leave them unconnected
    hard += [w for w in why if BALLS_UNNAMED.match(str(w)) and w not in hard]
    if kind == "incomplete":       # a pad-table numbering error never becomes copper (footprint_adv.table_geometry
        hard = [w for w in hard if not PAD_TABLE_NUMBERING.match(w)]   # refuses it): the librarian holds it, with fp-edit's fix
    if fp_needed is False:
        return [w for w in hard if SYMBOL_FAILED.match(w)]
    # a header's pads sized by KiCad's connector rule (rule_sized_copper) stand in only for a land the datasheet does
    # not print: never for one the pages read print (land_pages, in the reader's sidecar). A pad table is spared
    # datasheet.land_unread as the read's own land, but these pads have no copper of the read's own, and the note that
    # lets them build ("pad (annular ring) diameter not printed") is the read's word alone (review 4 2026-12-08)
    lp = [p for p in (res.get("sidecar") or {}).get("land_pages") or ()
          if isinstance(p, int) and not isinstance(p, bool)]
    land = [f"footprint: the pages read print a recommended land (page {', '.join(map(str, lp[:4]))}) but the read "
            "gives the header's pads no copper size, so KiCad's connector rule would stand in for the maker's land; "
            "read the pad size from that page"] if lp and (rule_sized_copper(res.get("spec") or {}) or
                                                           ring_sized_pads(res.get("spec") or {})) else []
    return hard + unread_copper(res.get("spec")) + land


BALLS_UNNAMED = re.compile(r"^symbol: pins missing .*\(balls of the ")
DIP_PLACE = re.compile(r"position|spacing|pitch|\brows?\b|count|offset|where", re.I)
# an entry that says only that the pad table's pad size is not printed, the whole of it (27C256, 110-part stand-in
# 2026-12-21: "pad_table pad size" beside "drill"): a plain DIP's is KiCad's, as its hole is
DIP_PAD_SIZE = re.compile(r"\s*(?:pad[_ ]?table[\s.:]+)?(?:copper )?pads? (?:copper )?(?:sizes?|diameters?)(?:\s*[:,(]?\s*"
                          r"(?:is |are )?not (?:printed|given|shown|specified|stated|dimensioned)\)?)?\s*\.?\s*", re.I)
# what an unresolved entry may name without holding the part: it changes no copper and no pin (and ADVISORY)
NOT_COPPER = ("description", "name", "source", "model_3d", "density", "drawing")
ONLY_LIMITS = re.compile(r"\b(min|max|tol\w*|limits?)\b", re.I)
# a feature the builder leaves out without a word when the read gives none: copper or pins change with it
FEATURES = ("exposed_pad", "land", "pad_table", "pin_positions", "pin_sides", "tab", "joined_pins", "depopulated",
            "ball_map", "same_net")


def unread_copper(spec):
    """The hold lines for what the read itself says it could not read (spec['unresolved']) and that is built all the
    same (full review 2026-11-10): a value the read gave and calls unread (a SOIC built from a lead span 'blurred,
    could be 0.236 or 0.286'), or a feature the builder simply leaves out (a QFN whose exposed pad was unresolved was
    built with no thermal pad). Not held: the advisory fields, text that names no package field, a limit left out of
    a dimension whose value was read ('body_length min/max (not printed)': a nominal-only drawing), and a plain
    dimension with no value: the builder stops on it when this package needs it, and a pad table needs none."""
    from .datasheet import SCHEMA, standard_dip_holes
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    out = []
    dip = None
    ruled = set(map(str, rule_sized_copper(spec or {})))   # a header's pad copper, sized by KiCad's rule: built, with
    for u in (spec or {}).get("unresolved") or []:          # a note saying so (librarian)
        if str(u) in ruled:
            continue
        top = named_field(u)
        if (top in ("drill", "hole", "holes", "land") or top == "pad_table" and DIP_PAD_SIZE.fullmatch(str(u))) and \
                not DIP_PLACE.search(str(u)):
            # a plain DIP's hole and pad sizes: KiCad's standard ones fill them (never where the pins are: positions, rows, pitch)
            if dip is None:                           # (the librarian puts them in: datasheet.standard_dip_holes)
                dip = bool(standard_dip_holes(spec))
            if dip:
                continue
        if top in NOT_COPPER + ADVISORY or top not in SCHEMA["properties"]:
            continue
        v = spec.get(top)
        if top == "pad_table" and "_pad_table_" not in "_" + re.sub(r"[^a-z0-9]+", "_", str(u).lower()) + "_":
            why = "the pads would be built as the read guessed them"   # some pad's place, number or size (PAD_WORD)
        elif top in FEATURES:
            why = "the part would be built without it" if v in (None, [], {}) else "it would be built as the read guessed it"
        elif num(v) or isinstance(v, dict) and (num(v.get("nom")) or num(v.get("min")) and num(v.get("max"))):
            if ONLY_LIMITS.search(str(u)):
                continue
            why = "it would be built from the value the read guessed"
        else:
            continue
        out.append(f"unresolved: {u}: the read could not read it, and {why}")
    return out


# a wire-to-board header's pitch: KiCad sizes its pads by the connector rule (JST PH, PHD, XH, EH: 2.0 to 2.5 mm).
# Not 2.54 mm: KiCad's 2.54 mm pin headers have round 1.7 mm pads on 1.0 mm holes and Molex SL round 1.74 mm, where
# the rule gives ovals 1.74 x 2.0 and 1.74 x 2.09 (0.3 mm off; review 2026-12-09). JST VH at 3.96 mm follows the rule
# (2.7 mm on 1.7 mm holes), but no wider family has been shown to, so a wider pitch is no header here
HEADER_PITCH_MAX = 2.5 + 0.01

# A header's pad-copper note is read as a whole, against the shapes below; any other wording holds the read as a
# second unknown. Three reviews (2026-12-08) of a word-by-word reading each found a note that said the copper is
# printed somewhere ("pad copper size given on the recommended footprint - not on the drawing") or doubted something
# else, and was built all the same, so a note now builds only when every clause of it is one of these:
#   the copper said missing     "pad (annular ring) diameter not printed", "pad size: not given on the drawing",
#                               "through-hole pad copper size and shape (pad_table w/h/d): not printed",
#                               "pad copper size (not printed)", "no pad size given"
#   only the hole given         "only hole sizes are given", "the PC board layout prints only the hole diameter",
#                               "page 2 gives only the hole phi0.9 +0.1/0" (with the copper named before it or not)
#   the field left null         "left null", "left blank"
# joined by ; , : or a dash, and the copper named in one of them. These are the shapes the reads give (998-part replay
# and the 110-part stand-in: 4 notes, S13B-EH's the last). A number is a page ("not printed on page 2", "page 2 gives
# only the hole") or the hole's own value, after a diameter sign or with a decimal point ("hole 1" is pin 1's hole),
# with its tolerance, which must be the read's drill (_holes_are_drill).
_NOTE_SIZE = r"(?:sizes?|diameters?|dia)"
_NOTE_COPPER = (r"(?:through[- ]hole )?(?:(?:copper )?pads? (?:[0-9]{1,3} )?(?:copper )?"
                r"(?:\((?:annular rings?|copper(?: land)?)\) )?(?:copper )?" + _NOTE_SIZE + r"(?: and shapes?)?|pads? copper|(?:copper )?(?:pads? )?annular rings?(?: " + _NOTE_SIZE +
                r")?|(?:copper )?lands? " + _NOTE_SIZE + r"(?: and shapes?)?|copper " + _NOTE_SIZE + r")")
_NOTE_FIELD = r" ?\(pad[_ ]?table(?:[._ ]?(?:w|h|d|sizes?|shape))?(?: ?[/,] ?(?:w|h|d|sizes?|shape))*\)"
_NOTE_PLACE = (r"(?:the )?(?:drawing|(?:recommended )?(?:pc board |pcb |board )?(?:layout|land pattern|footprint)|"
               r"(?:pc board|pcb|board|hole|mounting hole|drilling) (?:pattern|plan)|page(?: [0-9]+)?|datasheet|"
               r"[^\W\d_][\w/-]{2,40} \(page [0-9]+\))")        # (a figure by its own name: "Bohrplan (page 7)")
_NOTE_VERB = r"(?:printed|given|shown|specified|dimensioned|stated|indicated)"
_NOTE_NUM = r"[0-9]+(?:[.,][0-9]+)?"
_NOTE_HOLE = (r"(?:(?:\u03c6|\u03d5|\u00f8|\u2300|\u2205|phi|dia\.?|diameter) ?(?P<v>" + _NOTE_NUM +
              r")|(?P<d>[0-9]*[.,][0-9]+))(?: ?mm)?(?: ?(?:\+ ?(?P<up>" + _NOTE_NUM + r") ?/ ?(?:[-\u2212] ?(?P<lo>" +
              _NOTE_NUM + r")|0+(?:[.,]0+)?)|\u00b1 ?(?P<pm>" + _NOTE_NUM + r"))(?: ?mm)?)?")
_NOTE_JOIN = r"(?::|,| -| \u2013| \u2014)?"   # between the copper and what is said of it
_NOTE_MISS = (r"(?:(?:(?:is|are) )?not|(?:is|are)n['\u2019]t) (?:" + _NOTE_VERB + r"(?: (?:on|in) " + _NOTE_PLACE +
              r")?|(?:on|in) " + _NOTE_PLACE + r")")    # "not printed", "isn't given on the drawing", "not on page 2"
_NOTE_ONLY = (r"(?:" + _NOTE_PLACE + r" (?:gives|prints|shows) )?only (?:the )?(?:(?:mounting |mtg\.? )?holes?(?: " +
              _NOTE_SIZE + r")?(?: " + re.sub(r"\(\?P<\w+>", "(?:", _NOTE_HOLE) + r")?|(?:" +
              re.sub(r"\(\?P<\w+>", "(?:", _NOTE_HOLE) + r")(?: dia\.?(?:meter)?)? holes?)(?: (?:(?:is|are) )?" +
              _NOTE_VERB + r")?")                       # "only the hole 1.3 mm", "only the 1.3 mm hole"
_NOTE_NAMED = _NOTE_COPPER + r"(?:" + _NOTE_FIELD + r")?"
_NOTE_CLAUSE = (r"(?:" + _NOTE_NAMED + r"(?:" + _NOTE_JOIN + r" " + _NOTE_MISS + r"(?:" + _NOTE_FIELD + r")?| \((?:" +
                _NOTE_MISS + r"|" + _NOTE_ONLY + r")\)(?:" + _NOTE_FIELD + r")?)"   # "pad size (not printed)"
                r"|no " + _NOTE_COPPER + r"(?: (?:(?:is|are) )?" + _NOTE_VERB + r"(?: (?:on|in) " + _NOTE_PLACE + r")?)?"
                r"|(?:" + _NOTE_NAMED + _NOTE_JOIN + r" )?" + _NOTE_ONLY + r"|left (?:null|blank|empty))")
PAD_COPPER_NOTE = re.compile(r"(?:" + _NOTE_CLAUSE + r")(?:(?: ?[;,:] ?| [-\u2013\u2014] )" + _NOTE_CLAUSE +
                             r"){0,4}\.?", re.I)
NOTE_COPPER = re.compile(_NOTE_COPPER, re.I)
NOTE_HOLE = re.compile(_NOTE_HOLE, re.I)
NOTE_MAX = 300   # characters: the reads' notes are under 200; a longer one is not judged at all


def note_holes(t):
    """The hole values a pad-copper note gives -> [(value, [its tolerance's upper and lower ends] or [])]: 0.9 +0.1/0
    is 1.0 and 0.9, 0.9 \u00b10.05 is 0.95 and 0.85."""
    num = lambda g: float(g.replace(",", "."))
    out = []
    for m in NOTE_HOLE.finditer(t):
        v = num(m.group("v") or m.group("d"))
        if m.group("up"):
            ends = [v + num(m.group("up")), v - num(m.group("lo") or "0")]
        elif m.group("pm"):
            ends = [v + num(m.group("pm")), v - num(m.group("pm"))]
        else:
            ends = []
        out.append((v, ends))
    return out


def _drill_range(drill):
    """The read's drill as {min, nom, max} (those it gives, finite numbers in mm), or {nom} for a plain number."""
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
    if num(drill):
        return {"nom": float(drill)}
    return {k: float(drill[k]) for k in ("min", "nom", "max") if num(drill.get(k))} if isinstance(drill, dict) else {}


def _printed_hole(drill):
    """The hole the drawing prints, as numbers: the read's drill nominal and its min (a hole printed 0.9 +0.1/0 is
    read min 0.9, max 1.0, its nominal 0.9 or 0.95), never its max alone."""
    r = _drill_range(drill)
    if "nom" in r and "min" in r and not -1e-9 <= r["nom"] - r["min"] <= 0.1 + 1e-9:
        return [r["nom"]]                             # (min 0.9, nom 1.3: two holes, not one printed with its tolerance)
    return [r[k] for k in ("nom", "min") if k in r]


def _holes_are_drill(holes, drill):
    """Each hole a note gives (note_holes) is the read's drill: its value the nominal or the min, a tolerance's
    upper end the max and its lower end the min (the nominal where the read gives no such limit)."""
    r, near = _drill_range(drill), lambda a, b: b is not None and abs(a - b) <= 0.005
    printed = _printed_hole(drill)
    if any(not near(v, holes[0][0]) for v, _ in holes):   # two different holes in one note: which one is drilled?
        return False
    for v, ends in holes:
        if not any(near(v, p) for p in printed):
            return False
        if ends and not (near(ends[0], r.get("max", r.get("nom"))) and near(ends[1], r.get("min", r.get("nom")))):
            return False
    return True


def pad_copper_only(u, drill=None):
    """An unresolved note that says only that a pad's copper size is not printed (the hole is): the whole note one of
    PAD_COPPER_NOTE's shapes, the copper named in it, and every hole value it gives the read's drill (_holes_are_drill:
    one value, its nominal or min, a tolerance's ends its max and min); with no drill to check a value against, the
    note is not the copper alone. Anything else (a second unknown, the copper printed somewhere, a doubt, a mark, a
    second number) holds the read, as a word the shapes do not know."""
    t = re.sub(r"\s+", " ", str(u)).strip()
    # the pin's own diameter beside the hole ("only hole 1,3 and pin 1,0 given"), and a hole in inches with its mm
    # ("Mtg. Hole .040 (1.0) Diameter"): both say one hole
    t = re.sub(r"(?i)(?<=[0-9]) and (?:the )?pin (?:\u00f8 ?)?[0-9]+[.,][0-9]+(?= (?:given|printed|shown)\b|\))", "", t)
    t = re.sub(r"(?<![0-9])0?(\.[0-9]{2,3}) \(([0-9]+\.[0-9]+)\)(?: dia(?:meter|\.)?)?",
               lambda m: m[2] if abs(float(m[1]) * 25.4 - float(m[2])) <= 0.05 else m[0], t, flags=re.I)
    if len(t) > NOTE_MAX or not PAD_COPPER_NOTE.fullmatch(t) or not NOTE_COPPER.search(t):
        return False
    holes = note_holes(t)
    return not holes or _holes_are_drill(holes, drill)


# the label of a pad given on its own, when it prints that pad's hole: its number or a count, "hole", "drill" or a diameter
# sign, one value, its tolerance (640456-2 "dia .040 +.010/-.000", UE27AC54100 "PIN #1, hole phi0.92 +/-0.08"). A bare
# number, a post's or a lead's size ("pin 1 dia .040", with no word of a hole) and a second size are no such label.
_LABEL_NUM = r"(?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)"
_LABEL_DIA = r"(?:\u03c6|\u00d8|\u2300|\u00f8|phi|dia(?:meter|\.)?)"
HOLE_LABEL = re.compile(
    r"\s*(?:(?:pin|post|circuit|contact|no\.?)\s*#?\s*[0-9]+\s*[,:;]?\s+(?=.*(?:hole|drill)))?(?:[0-9]+\s*[x\u00d7]\s*)?"
    r"(?:(?:(?:mounting |mtg\.? |pcb |pc board |board )?(?:hole|drill)s?[ ,:]*)(?:" + _LABEL_DIA + r"\s*)?|" + _LABEL_DIA + r"\s*)"
    r"(?P<v>" + _LABEL_NUM + r")\s*(?:mm|in\.?|\")?\s*(?:(?:\u00b1|\+/-|\+)\s*" + _LABEL_NUM + r"(?:\s*/\s*-?\s*" + _LABEL_NUM + r")?)?"
    r"\s*(?:mm|in\.?|\")?\s*(?:dia\.?|holes?|typ\.?)?\s*", re.I)


def table_drill(spec):
    """The hole a read printed only in its pad table (S10B-PH-K, S28B-PHDSS: arrays of drill 0.7, label "φ0.7 +0.1/0", no
    drill of its own; 640456-2: two pads given one by one), in mm: one number when every array and pad gives the same
    drill and its label prints that number (a pad's own label as HOLE_LABEL), else None.
    The label is the drawing's own words, so the hole is the drawing's, as for a drill the read gives."""
    from .footprint_adv import UNIT
    pt = spec.get("pad_table") if isinstance(spec.get("pad_table"), dict) else {}
    dflt = pt.get("default_pad") if isinstance(pt.get("default_pad"), dict) else {}   # (S28B-PHDSS: the hole is the default's)
    holes, unit = set(), UNIT.get(pt.get("unit") or "mm")
    num = lambda m: float(m.replace(",", "."))
    if not unit:
        return None
    for a, single in [(a, False) for a in pt.get("arrays") or []] + [(p, True) for p in pt.get("pads") or []]:
        if not isinstance(a, dict):
            return None
        d = a.get("drill") if a.get("drill") is not None else dflt.get("drill")
        label = str(a.get("label") or "")
        if not isinstance(d, (int, float)) or isinstance(d, bool) or d <= 0:
            return None
        if single:
            m = HOLE_LABEL.fullmatch(label)
            if not m or abs(num(m["v"]) - d) * unit >= 0.005:
                return None
        elif not any(abs(num(m) - d) * unit < 0.005 for m in re.findall(r"(?:\d+(?:[.,]\d+)?|(?<![\d.,])[.,]\d+)", label)):
            return None
        # a label that also prints another diameter ("\u03c60.7 hole, \u03c61.4 land") prints a pad size too: the maker's, not KiCad's rule
        if any(abs(num(m) - d) * unit > 0.005 for m in
               re.findall(r"[\u03c6\u00d8\u2300\u00f8]\s*(\d*[.,]?\d+)", label)):
            return None
        holes.add(round(float(d) * unit, 3))
    return {"nom": holes.pop()} if len(holes) == 1 else None


def holed_pins(spec):
    """The pads of a read's pad table when every one is a through-hole pin with a hole and no size of its own, and every
    hole is the drill the read gives (the hole is the drawing's) with no note that doubts it; else None."""
    from . import footprint_adv as FA
    drill = spec.get("drill") or table_drill(spec)
    if not spec.get("pad_table") or not drill or any(
            re.match(r"\s*(drill|holes?)\b", str(x), re.I) for x in spec.get("unresolved") or []):
        return None
    try:
        pads = FA.table_layout(spec)[0]
    except Exception:                                 # noqa: BLE001 -- a table that cannot be laid out: not this rule
        return None
    pins = [p for p in pads if p["role"] == "pin"]
    if not pins or len(pins) != len(pads) or any(p["kind"] != "thru_hole" or not p.get("auto_size") for p in pins):
        return None
    # every pin's hole is the drill the read gives (its nominal or min): the pads are sized from the table's own
    # holes, and a table whose holes are not the read's drill is not that drawing's (review 2026-12-08)
    printed, lim = _printed_hole(drill), _drill_range(drill)
    inside = lambda d: "min" in lim and "max" in lim and lim["min"] - 0.005 <= d <= lim["max"] + 0.005 and \
        lim["max"] - lim["min"] <= 0.2 + 1e-9                 # (drilled 1.0 for a hole printed 0.9 +0.1/0)
    if not printed or any(not any(abs(d - h) <= 0.005 for h in printed) and not inside(d) for p in pins
                          for d in p.get("drill") or (None,) if d is not None) or any(not p.get("drill") for p in pins):
        return None
    return pins


RING_MIN = 0.3        # mm of copper round the hole where close pins leave less than 0.5 (a KiCad 2.54 mm header has 0.35)


def ring_sized_pads(spec):
    """Every pad of the read's pad table is a through-hole pin with one printed round hole and no copper size: the pads
    are built as the hole with 0.5 mm of copper round it (footprint_adv.tht_pad_size), and the part is released like any
    read, with a note (Oliver 2026-12-22, "Size it and release": terminal blocks, relays, buzzers and the like, whose
    drawings print the hole only). Narrower where the pins stand close, never under RING_MIN. Not a table with holes of
    more than one size, a slot, a mounting lug or a locating peg (Neutrik's XLR jacks: KiCad draws those by hand), nor a
    DIP or another package a checked table covers (those come before this), nor a hole no wider than the pin the read
    gives (the pin's size taken for the hole's: the part would not go in; stress test of #484)."""
    if not isinstance(spec, dict) or spec.get("package_type") not in ("connector", "custom"):
        return False
    pins = holed_pins(spec)
    if not pins or len({round(d, 3) for p in pins for d in p["drill"]}) != 1:
        return False
    if max(_drill_range(spec.get("terminal_width")).values(), default=0) >= max(pins[0]["drill"]) - 0.005:
        return False
    from . import footprint_adv as FA
    pads, pitch = copy.deepcopy(pins), _drill_range(spec.get("pitch")).get("nom")
    FA.tht_pad_size(pads, pitch)
    return all(min(p["w"], p["h"]) >= max(p["drill"]) + 2 * RING_MIN - 1e-9 for p in pads)


def rule_sized_pads(spec):
    """Every through-hole pin pad of the read's pad table has a hole and no size of its own, the read gives the drill
    (the hole is the drawing's) and no note doubts it, and the pins stand in straight rows at one pitch of 2.5 mm or
    less (a wire-to-board header, S28B-PHDSS; HEADER_PITCH_MAX): footprint_adv.tht_pad_size sizes them by KiCad's
    connector rule, as KiCad's own footprints of such headers are sized. Only a connector read (a TO-92 at 1.27 mm,
    an LED or a DIP drawn as a pad table are not headers: KiCad's lands for them are not that rule's), in one row or
    two rows on one grid (not staggered)."""
    pins = holed_pins(spec) if spec.get("package_type") == "connector" else None
    if not pins or len(pins) < 2:
        return False
    r3 = lambda v: round(v, 3)
    for row_of, along_of in (("y", "x"), ("x", "y")):  # rows along x (one or two y values), else along y
        rows = {}
        for p in pins:
            rows.setdefault(r3(p[row_of]), set()).add(r3(p[along_of]))
        if len(rows) <= 2:
            short, long_ = sorted(rows.values(), key=len)[0], sorted(rows.values(), key=len)[-1]
            if not short <= long_:                    # two rows off each other's grid: staggered
                return False
            break
    else:
        return False
    steps = []
    for p in pins:
        along = [abs(q["x"] - p["x"]) for q in pins if q is not p and abs(q["y"] - p["y"]) < 1e-6] + \
                [abs(q["y"] - p["y"]) for q in pins if q is not p and abs(q["x"] - p["x"]) < 1e-6]
        if not along:
            return False
        steps.append(min(along))
    return max(steps) <= HEADER_PITCH_MAX and max(steps) - min(steps) <= 0.05


def rule_sized_copper(spec):
    """The read's notes that only its pad copper is not printed (pad_copper_only), on a part whose pads KiCad's
    connector rule sizes (rule_sized_pads, ring_sized_pads): built, with a note, and released like any read (Oliver
    2026-12-08, "Yes, and release them"; 2026-12-22), not held unbuilt as a guess. [] otherwise."""
    notes = [u for u in (spec or {}).get("unresolved") or [] if named_field(u) in ("pad_table", "land_diameter") and
             pad_copper_only(u, (spec or {}).get("drill"))]
    # a second unknown in a note of its own (an ambiguous hole, another variant's drawing, mounting pegs, row spacing):
    # the read is not sure of more than the copper, so nothing stands in for it (review 2026-12-08)
    if not notes or any(str(u) not in set(map(str, notes)) for u in open_unresolved(spec)):
        return []
    return notes if rule_sized_pads(spec) or ring_sized_pads(spec) else []


# check_pad_table's numbering errors (datasheet.py writes them "pad_table: ..."): no pin 1, a pad listed twice, a count
# that is not pin_count. Geometry errors (overlaps, units) still hold the read.
PAD_TABLE_NUMBERING = re.compile(r"^pad_table: (no pad numbered 1|pad \S+ is listed twice|pin_count is )")


# unresolved fields the footprint never reads (package_schema.json: height_max is "used for 3D/descr only"): a review
# note, never a reason to send more pages or a better model
ADVISORY = ("height_max", "height", "courtyard_excess")


def unresolved_field(u):
    """'lead_span (not printed)' -> 'lead_span': the field an unresolved entry names."""
    m = re.match(r"\s*([A-Za-z_.]+)", str(u))
    return m.group(1) if m else ""


def named_field(u):
    """The package field an unresolved entry is about, however the model worded it (review 2026-11-23: only an entry
    that began with the exact field name held, so 'E (lead span): digits blurred', 'lead span blurred',
    'package.lead_span', 'Lead_span unreadable' and 'the lead span' were all built from the guessed value): the entry's
    first word when that is a field, else a field named anywhere in it with case, spaces and punctuation folded
    ('lead span' is lead_span), the longest name at the earliest place, one that changes copper before an advisory
    one; an exposed pad by its usual words (EP, thermal pad). '' when it names none."""
    from .datasheet import SCHEMA
    from .crosscheck import EP_TEXT
    known = (set(SCHEMA["properties"]) | set(ADVISORY)) - {"unresolved"}
    outline = unresolved_field(u).lower() == "pad_table.body"
    keepout = unresolved_field(u).lower() == "pad_table.keepouts"
    top = unresolved_field(u).split(".")[0].lower()
    if top in known and not outline and not keepout:
        return top
    text = "_" + re.sub(r"[^a-z0-9]+", "_", str(u).lower()).strip("_") + "_"
    found = sorted((text.find(f"_{f}_"), -len(f), f) for f in known if f"_{f}_" in text)
    copper = [f for _, _, f in found if f not in NOT_COPPER + ADVISORY]
    sized = PAD_SIZE.search(str(u))                  # a pad's own size or place unread: the pads' (PAD_SIZE)
    if (outline or BODY_ONLY.match(str(u))) and not sized and not [f for f in copper if f != "pad_table"]:
        return "body_outline"                         # the outline only: no copper (BODY_ONLY)
    if (keepout or KEEPOUT.search(str(u))) and not sized and not [f for f in copper if f != "pad_table"]:
        return "keepout"                              # an area kept clear of traces: no pad (KEEPOUT)
    if copper or found:
        return copper[0] if copper else found[0][2]
    if EP_TEXT.search(str(u)) or re.search(r"\bEP\b", str(u)):
        return "exposed_pad"
    return "pad_table" if PAD_WORD.search(str(u)) else ""


# an entry about some pad that names no field ("pad numbering", "pad 4 X position", "pad (annular ring) diameter"):
# the pads (named_field: pad_table), never the exposed pad unless EP_TEXT says so
PAD_WORD = re.compile(r"\bpads?\b", re.I)

# an entry about the part's outline that names the pads only as where the outline sits ("housing outline position
# relative to the pads (not dimensioned)", "pad_table.body position not dimensioned"): the body outline is drawn on
# silkscreen and courtyard, never copper (MCP test 2026-12-12: 1.0K-FX-10PWB-RL's honest note held the whole part as
# "the pads would be built as the read guessed them"). Not built on, but still not released without a person
# (open_unresolved: body_outline is no field it lets pass). A note that names a copper field first is that field's.
BODY_ONLY = re.compile(r"\W*(?:the\s+)?(?:component\s+|plastic\s+|connector\s+)?(?:housing|body|outline|case|"
                       r"silkscreen|courtyard)\b(?!_)", re.I)


# an entry about an area the board keeps clear ("keep-out extent of 'No conductive traces in this area' (not
# dimensioned)", "pad_table.keepouts not dimensioned"): no pad stands on it, and a datasheet that draws such an area
# without its size draws it so on every page (MCP test 2026-12-12: U.FL-R-SMT-1's honest note sent its read back as a
# 34-page wider read and held it again). Not built on (the footprint has no keep-out), not a reason to read more
# pages (assess), and still not released without a person (open_unresolved: keepout is no field it lets pass), who
# draws the area. A note that names a copper field first is that field's.
KEEPOUT = re.compile(r"\bkeep[\s_-]*outs?\b|\bno[\s_-]+(?:conductive[\s_-]+)?(?:traces?|tracks?|routing|vias?|copper)\b"
                     r"|\b(?:traces?|tracks?|routing)[\s_-]+(?:prohibited|not\s+allowed|forbidden)\b", re.I)
# ...but a note that says a pad's own size or place was not read is the pads', whatever else it names: "mounting pads:
# no copper dimension given", "pad 5: no copper extent given", "body outline and pad 3 width not dimensioned" (review
# 2026-12-15: BODY_ONLY and KEEPOUT took them for the outline or a keep-out, so the pads were built as the read guessed
# them and no wider read was asked). "housing outline position relative to the pads" names the outline's place, not a pad's
# (a pad, its number if any, then the size word within two words: "the pad frame (housing position ...)" is not one)
PAD_SIZE = re.compile(r"\bpads?(?:\s+[A-Z]{0,3}\d+(?:\s*(?:,|-|/|to|and)\s*[A-Z]{0,3}\d+)*)?[\s:]+(?:[\w-]+\s+){0,2}?"
                      r"(?:sizes?|width|length|dimensions?|extents?|positions?|place|location|shape)\b", re.I)


# an unresolved entry that says the thing does not apply to this part: nothing was guessed
NOT_APPLICABLE = re.compile(r"\bnot[\s_-]+applicable\b|\bdoes(?:\s+not|n't)\s+apply\b|(?<![\w/])n\s*/\s*a(?![\w/])|^\W*(?:none|nothing|nil)\W*$", re.I)
# 2026-11-23 review round 3 (B1): the things an unresolved entry may be about that no pad, pin or outline stands on
# (the part's weight, its marking, its thermal figures, how it is packed and ordered, its moisture level, RoHS) ...
HARMLESS_WORDS = frozenset("weight mass marking markings thermal theta rth packing packaging tape reel tray tube ordering "
                           "orderable moisture msl rohs reach halogen".split())
# ... and the words that may stand beside them, or beside "not applicable", and say nothing more. Every word of an
# entry must be one of the two: "marking code not shown" is harmless, "cathode marking not found" and "marking
# differs: datasheet is for a different part" are not
HARMLESS_FILLER = frozenset("not no none nothing nil n a an the this that of for and or in on to per is was are were it its "
                            "applicable apply does doesn t given stated shown found printed specified listed available "
                            "provided mentioned indicated included datasheet document sheet unknown missing omitted code "
                            "codes quantity qty status level sensitivity information info data details top device part "
                            "component resistance impedance characteristics ratings junction ambient case size free "
                            "compliance compliant".split())


def harmless(u):
    """Is an unresolved entry that names no package field wholly about a thing the footprint does not stand on
    (HARMLESS_WORDS), or does it only say that nothing applies ("not applicable", "N/A", "none")? Every word must be
    known: a word this does not know ("scale", "variant", "blurry", a JEDEC dimension letter: e, D, E, b, L, D2, A1) may
    be the doubt, so the entry counts."""
    words = re.findall(r"[^\W\d_]+", str(u).lower())
    if not words or not all(w in HARMLESS_WORDS or w in HARMLESS_FILLER for w in words):
        return False
    return any(w in HARMLESS_WORDS for w in words) or bool(NOT_APPLICABLE.search(str(u)))


def open_unresolved(spec):
    """The read's unresolved entries that are not clearly advisory: everything but the fields no pad and no pin
    stands on (ADVISORY, NOT_COPPER) and a limit left out of a dimension whose value was read (a nominal-only
    drawing). A read that says it could not read something is not released with no person on a footprint built from
    its own numbers, whatever agrees with it: a second read can make the same guess (review 2026-11-23).
    Round 2 of that review skipped every free-form entry without a word about the drawing, and every "n/a": "scale",
    "variant A vs B", "e", "the scan is blurry", "wrong datasheet?", "from memory" and "not applicable: pitch" stopped
    holding. Round 3 (B1) turns it round: an entry that names a field that changes copper holds, as it always did
    ("lead_span: n/a" too: a read that calls a build field not applicable has not read it), and one that names no
    field holds unless every word of it is harmless (harmless: "weight", "marking code", "thermal resistance not
    stated", "tape and reel quantity", "RoHS status", "not applicable", "N/A", "none")."""
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    out = []
    for u in (spec or {}).get("unresolved") or []:
        top = named_field(u)
        if top in NOT_COPPER + ADVISORY or not top and harmless(u):
            continue
        v = (spec or {}).get(top) if top else None
        if ONLY_LIMITS.search(str(u)) and (num(v) or isinstance(v, dict) and (num(v.get("nom")) or num(v.get("min")) and num(v.get("max")))):
            continue
        out.append(str(u))
    return out


# What a read says against itself, in its notes and unresolved entries (read_doubt; audit 2026-12-22, REL-6, DS4: "the
# requested part does not appear in this datasheet", "the pad sizes were estimated from the body" went to the side file,
# and the part was released on that read). Measured on the 495 first and second reads of the saved pool: 11 speak, each of
# them a true doubt, none of them on a part that was released. The words are kinds of doubt, never a part's.
_SHEET = r"(?:data[ -]?sheets?|documents?|pdfs?|files?|attachments?|(?:spec(?:ification)? )?sheets?|catalog(?:ue)?s?)"
_DRAWN = r"(?:drawings?|outlines?|pages?|tables?|figures?|lands?(?: patterns?)?|pin ?outs?|pin tables?)"
_PART = r"(?:part numbers?|parts?|mpns?|devices?|products?|components?|types?|variants?|order(?:ing|able)? (?:codes?|numbers?)|suffix)(?!['\u2019]s)\b"
_KIND = r"(?:parts?|devices?|products?|components?|packages?|variants?|versions?|series|famil(?:y|ies)|types?|makers?|manufacturers?|vendors?)"
_ANOTHER = rf"(?:(?:only|that of|for|of|from) )*(?:(?:an?|the|some) )?(?:different|(?:an)?other|wrong|similar|related|sister|sibling|newer|older)\b[^.;,]{{0,40}}?\b{_KIND}\b"
_NO = r"(?:not|never|(?:do|does|is|are|was|could|can)n['\u2019]t|cannot)"
#   the sheet, or the drawing it used, is another part's; or the part asked for is not in it
NOT_ITS_SHEET = re.compile(
    rf"\bwrong (?:{_SHEET}|{_DRAWN}|{_KIND})\b|\bnot the (?:requested|ordered)\b|\bno {_SHEET} (?:for|of) (?:this|the) {_PART}"
    rf"|\b{_SHEET}\b[^.;]{{0,60}}?\b(?:is|are|was|covers|describes|belongs to|for|of|from) {_ANOTHER}"
    rf"|\b(?:this|the(?: only)?) {_DRAWN}(?: used)? (?:is|are|was|shows?|belongs? to|covers?) {_ANOTHER}"
    rf"|\bnot (?:the|this|a) (?:requested )?(?:part|device|product|component)(?:['\u2019]s)? (?:own )?{_SHEET}\b|\bnot the {_SHEET} (?:of|for)\b"
    rf"|\b{_SHEET}\b[^.;,]{{0,30}}?\b{_NO} (?:apply|applicable|belong|correspond|match|for (?:this|the requested) {_PART})"
    rf"|\b(?:requested|exact|full|ordered|this|the) {_PART}[^.;]{{0,60}}?\b{_NO}(?: \w+){{0,2}}? (?:appear\w*|listed|named|mentioned|found|covered|included|contained|present|decoded|identified|in (?:it|(?:the|this|any) (?:\w+ ){{0,3}}?(?:table|list|{_SHEET})))\b"
    rf"|\b(?:does not|doesn['\u2019]t|do not|don['\u2019]t) (?:name|list|mention|cover|contain|include|describe|show)(?: (?:the|this))?(?: (?:requested|exact|full|ordered))? {_PART}"
    rf"|\b(?:no|none of the) {_DRAWN}[^.;,]{{0,20}}? (?:names?|lists?|mentions?|covers?|shows?) (?:the|this)(?: (?:requested|exact))? {_PART}"
    rf"|\b(?:instead of|rather than) (?:for )?(?:this|the requested) {_PART}"
    #   ... in other words: 'I could not find it', 'missing from this sheet', 'no mention of it', 'is absent', 'the ZZ7700 datasheet, not this part'
    rf"|\b(?:could not|couldn['\u2019]t|cannot|can['\u2019]t|did not) (?:find|locate) (?:this|the) {_PART}|\bno mention of (?:this|the) {_PART}"
    rf"|\b(?:this|the) {_PART} (?:is|was) (?:missing|absent)\b|\b(?:appears?|seems?) to be (?:the|a) {_SHEET} (?:of|for) (?!(?:the )?this {_PART})"
    rf"|\b{_SHEET}, not (?:for |of |that of )?(?:this|the) {_PART}|\bpin ?out is that of (?!(?:the )?this {_PART})"
    #   ... and in the stress test's (12-23): 'covers the ZZ7700, not this part', 'seems to be for a different regulator', 'this part has none'
    r"|, not (?:the |(?:for|of|that of) (?:the )?)?this part\b(?!['\u2019]s)|\b(?:seems?|appears?) to be (?:for|of|from|that of) (?:an?|the) (?:different|other|another|wrong)\b"
    rf"|\bthis part has none\b|\bonly (?:the|an?) [^.;,]{{1,30}}? (?:{_KIND}|siblings?|sisters?) (?:is|are|was) (?:documented|described|covered|shown|listed|drawn)\b", re.I)
#   which package, variant or drawing is this part's is not known
WHICH_UNKNOWN = re.compile(
    r"\b(?:cannot|can ?not|could not|can['\u2019]t|couldn['\u2019]t)\b[^.;,]{0,30}?\b(?:match(?:ed)?|tell|told|determined?|decided?|identif(?:y|ied)|confirm(?:ed)?|verif(?:y|ied))\b"
    r"|\b(?:unclear|unknown|not (?:clear|known|stated|said|sure|certain)|ambiguous)\b[^.;,]{0,20}? (?:which|what|whether)\b"
    r"|\bwhich\b[^.;,]{0,60}?\b(?:unclear|unknown|not (?:clear|known|stated|said))\b|\b(?:package|outline|variant|case|body) (?:may|might|could) be [^.;,]{1,30} or \w", re.I)
_CHOICE = re.compile(r"\b(?:packages?|variants?|versions?|suffix|codes?|part numbers?|outlines?|drawings?|land patterns?|pin ?outs?|pins? 1|polarity)\b", re.I)
#   a value it made up or could not read; one it took for granted (that only of the pads, the pins or the package by name)
MADE_UP = re.compile(r"\b(?:may|might|could) be (?:mirrored|reversed|swapped)\b|\bborrowed\b|\btypical ipc\b|\bipc (?:default|nominal|typical)\b|\bguess(?:ed|es|work|ing)?\b|\bestimat(?:ed?|es|ions?|ing)\b|\bfrom (?:my |general |prior )?(?:memory|knowledge|experience)\b|\beye-?ball\w*"
                     r"|\bscaled (?:from|off)\b|\bmeasured (?:off|from|on|in) the (?:drawing|picture|image|figure|page|scan)\b|\b(?:low|no|little) confidence\b"
                     r"|\bnot (?:confident|certain|sure)\b|\bunsure\b|\buncertain\b|\b(?:not|un)[ -]?(?:clearly )?(?:readable|legible)\b|\billegible\b"
                     r"|\b(?:cannot|can ?not|could not|can['\u2019]t|couldn['\u2019]t) (?:be )?(?:read|made out)\b|\bblurr(?:ed|y)\b"
                     r"|\b(?:hard|difficult) to (?:read|make out|tell)\b|\bbarely (?:readable|legible)\b|\boff by one\b|\b(?:may|might|could) be (?:off(?= by\b|\W*$|[,;.])|wrong|incorrect|misread)\b"
                     r"|\b\d+[.,]\d+(?: ?mm)? (?:may|might|could) be \d"
                     r"|\bcut[ -]?off\b|\btruncated\b|\bcropped\b|\bpoor (?:scan|copy|quality|resolution)\b|\b(?:scan|copy|quality|resolution) is (?:poor|bad|low)\b|\bapproximate\b|\broughly\b"
                     #   ... or put in the place of one it did not find
                     #   (not: 'picked the DBV column because the part number ends in DBV')
                     r"|\b(?:chose|picked|opted for|went with|going with|settled (?:on|for))\b(?![^.;]{0,60}\b(?:because|since|as) (?:the |its )?(?:part number|mpn|suffix|order(?:ing|able)? code) (?:ends|says|reads|has|names) (?!no))"
                     r"|\b(?:placeholders?|reconstructed|(?:ex|in)trapolated)\b|\bfrom (?:the )?context\b"
                     r"|\b(?:extended|adapted) (?:to|from)\b|\b(?:used|took|taken|using) [^.;]{0,60}?\binstead\b(?! of)|\bin (?:place|lieu) of (?:the |an? )?(?:missing|absent)\b"
                     r"|\b(?:unclear|not clear|ambiguous),? (?:so )?(?:I )?(?:took|used|read|assumed)\b|\bI (?:mirrored|flipped|rotated|swapped|reversed)\b(?![^.;]{0,40}\bto (?:the |a )?top[ -]view)"
                     r"|\bfrom (?:(?:an?|some) (?:similar|generic|different|other|related|sibling|sister|equivalent|comparable)\b|another (?:\w+ )?(?:part|package|variant|version|device|chip|type|size|outline|family|series|maker|manufacturer)s?\b)"
                     r"|\bderived (?:the )?(?:pads?|lands?|land pattern|footprint) from (?:the )?(?:leads?|terminals?|body|package)\b|\b(?:treated|regarded|accepted) as (?:an? )?(?:equivalent|equal|identical|the same)\b", re.I)
ASSUMED = re.compile(r"\bassum(?:ed|es|ing|ption)\b|\bpresum(?:ed|es|ably)\b|\binferred\b|\bdeduced\b|\bby analogy\b|\bprobably\b|\bpossibly\b"
                     r"|\bapproximat(?:ed|ion)\b(?! (?:by|as|with)\b)", re.I)
_ABOUT = (("pads", re.compile(r"\b(?:pads?|lands?|footprint|copper|holes?|drills?|terminals?|leads?|lead_span|pitch|electrodes?|exposed|tab)\b", re.I)),
          ("pins", re.compile(r"\b(?:pins?|pin ?outs?|polarity|cathode|anode|numbering|rows?)\b", re.I)),
          ("package", re.compile(r"\b(?:packages?|variants?|case|parts?|series|famil(?:y|ies)|devices?)\b", re.I)))
#   ... and what is no doubt: a thing no pad and no pin stands on, where the middle of a symmetric outline sits, a value
#   the maker estimates, a guess that was not made, a drawing that was not used
_ASIDE = re.compile(r"\b(?:3-?d|height|thick(?:ness)?|weight|mass|markings?|tolerances?|courtyard|silk\w*|types?|descriptions?|colou?rs?|models?|life(?:time)?|"
                    r"temperatures?|currents?|voltages?|power|inductance|capacitance|price|centred?|centered|symmetr\w*|middle)\b", re.I)
_NOT_DONE = re.compile(r"\b(?:rather than|instead of|not|never|no|nothing(?: (?:is|was|has been))?|without|avoid\w*)\s+(?:\w+\s+){0,3}$", re.I)
_BY_MAKER = re.compile(r"\s*(?:\w+\s+){0,2}?by (?:the )?(?:maker|manufacturer|vendor|supplier|datasheet)\b", re.I)
_UNUSED = re.compile(r"\b(?:not (?:used|reported|taken|needed)|unused|ignored|skipped|left (?:out|blank|empty)|omitted|disregarded)\b", re.I)
_SENTENCE = re.compile(r"(?<=[a-z0-9)\]'\"\u2019])[.!?]\s+(?=[A-Z(\"'\u2018\u201c])|;\s+|\n+")
#   a number listed only with its lead-free letter or its reel, and a symbol's own layout, are no doubt either
_TWIN = re.compile(r"\bwithout (?:the|its|an?) \W?\w{1,4}\b|\bseparately\b", re.I)
_LAYOUT = re.compile(r"\b(types?) and (?:pin )?(?:sides?|directions?)\b", re.I)
_GOES_ON = re.compile(r"(?:its?|they|their|th(?:is|ese|ose)|both|all) (?!(?:data ?sheet|document|part|sheet|pdf)s?\b)", re.I)
_CLAUSE = re.compile(r"(?<!\d),|,(?!\d)|[;:()]|\s-+\s|\b(?:and|but|so|because|since|while)\b", re.I)


#   "pins" is a doubt about which pin has which number and nothing else, for a land that brings its own numbers stands under
#   it (librarian.kicad_land_adopted). A list of what is allowed (review 2026-12-23): any other word, figure or name in the
#   sentence may be a doubt about the holes ("pin 1 to pin 2 distance guessed at 3.5") or the part ("a similar device's")
_NUMBERING = frozenset("""a an the this of for in on at to from as by and or so it its they them their all is are was were be been
    has have not no none only pin pins pinout part number numbers numbered numbering position place order sequence counted taken listed
    marked mark marking dot indicated shown printed given stated labelled labeled identified drawn pictured drawing drawings view table
    sheet datasheet page assumed assuming assumption presumed presumably probably possibly guess guessed first last left right leftmost
    rightmost top bottom upper lower corner end side front clockwise counter counterclockwise anticlockwise""".split())
_PIN_FIGURES = re.compile(r"\b(pins?|numbers?|numbered|numbering|page) (\d{1,3}(?: ?(?:[-\u2013,/]|to|and|through) ?\d{1,3})*)(?![.,]?\d)", re.I)


def _only_numbering(s):
    """A sentence that doubts nothing but which pin is number one, or in which order the pins are counted (_NUMBERING): not how
    many there are, where they stand or how far apart."""
    figures = [m.group(2) for m in _PIN_FIGURES.finditer(s)]
    rest = " ".join(re.findall(r"[^\W_]+", _PIN_FIGURES.sub(r"\1", s).lower()))
    one = "1" in figures or "first pin" in rest
    if set(rest.split()) - _NUMBERING or "number of" in rest or "pin to pin" in rest:
        return False
    if {"position", "place"} & set(rest.split()):      # ("the position of pin 2" is a place on the board)
        return one and set(figures) <= {"1"}
    return one or bool(re.search(r"\b(?:number\w*|order|sequence|\w*clockwise)\b", rest))


#   "pads" is a doubt about how large the pads, the holes or the feet on them are and nothing else, for a land from elsewhere stands
#   under it. A list of what is allowed too: "terminal functions were guessed", "the lead numbers are a similar part's" and "the
#   terminals are those of the QFN-16 variant" doubt the pins or the part, a guessed pitch or lead span which package it is
_SIZES = frozenset("""a an the this these of for in on at to from as by with and or so it its they them their both all each is are was were
    be been has have had not no none only pad pads exposed thermal land lands pattern footprint copper hole holes drill drills annular ring
    rings terminal terminals lead leads size sizes sized width widths length lengths diameter diameters dimension dimensions value values
    wide long high mm mil mils inch given printed stated shown marked listed specified dimensioned drawn found measured scaled taken read readable
    legible clear clearly blurred blurry could couldn can cannot t guess guesses guessed guesswork estimate estimated estimates assumed
    presumed presumably probably approximate approximated typical nominal default ipc memory my best general i chose picked placeholder
    placeholders scan poor off scale eyeballed
    drawing drawings picture figure page pages table scan datasheet sheet""".split())


def _only_sizes(s):
    """A sentence that doubts nothing but the sizes of the pads (_SIZES), whatever figures it gives them, or that it took them from
    the size of the body. "The terminals were guessed" and "the thermal pad is assumed" do not say that the size is meant."""
    s = re.sub(r"(?i)['\u2019]s\b|\bfrom (?:the )?body(?: (?:sizes?|width|length|dimensions?))?\b", "", s)
    words = set(re.findall(r"[^\W\d_]+", s.lower()))
    sized = words & set("size sizes width widths length lengths diameter diameters dimension dimensions wide long mm scaled measured".split())
    return not words - _SIZES and bool(sized or not words & set("exposed thermal terminal terminals lead leads".split()))


def _names_of(part):
    """[pattern] of a part's number as a note may write it: whole or without what follows its first dash; and besides with only some of the
    letters behind its figures ('TPS70345PWP' -> 'TPS70345PW' ... 'TPS70345'). Those may be a package's, which a note leaves out, or a
    version's: the MCP6001 has its supply pins the other way round than the MCP6001R. So a shorter form may make a doubt ('the TPS70345 is
    never mentioned') and never clear one: 'the pinout is that of the MCP6001' doubts an MCP6001R (review 2026-12-23)."""
    whole = str(part or "")
    short = re.sub(r"[-/_ ].*$", "", whole)
    first = next((n for n in range(5, len(short)) if short[n - 1].isdigit() and not short[n].isdigit() and sum(map(str.isdigit, short[:n])) >= 3), len(short))
    cuts = [short[:n] for n in range(len(short) - 1, first - 1, -1)]
    forms = [[re.escape(w) for w in dict.fromkeys(x) if len(w) >= 4] for x in ((whole, short), (whole, short, *cuts))]
    return [re.compile(r"(?:\b(?:(?:the |this )?(?:requested |exact )?(?:part|device)(?: number)? ))?(?<![A-Za-z0-9])(?:" + "|".join(x)
                       + r")(?![A-Za-z0-9])", re.I) for x in (forms if forms[0] != forms[1] else forms[:1]) if x]


def _doubts_in(text, part=None):
    """Every doubt of a note, in its order, with the place of its words: read_doubt."""
    own = _names_of(part)
    apart = [s for s in _SENTENCE.split(" ".join(str(text or "").split())) if s]
    #   ('Pin 1 is not marked; its position is assumed': what goes on about the sentence before is read alone, then with it)
    before = set()
    for i, one in enumerate(apart):
        heard = set()
        for said in (one, *([f"{apart[i - 1]}; {one}"] if i and _GOES_ON.match(one) else ())):
            named = [_LAYOUT.sub(r"\1", o.sub("this part", said)) for o in own] or [_LAYOUT.sub(r"\1", said)]   # ("the requested part XYZ500
            quote = lambda m: said if len(said) < 240 else "..." + said[max(0, m.start() - 90):m.end() + 140] + "..."      # does not": 'this part does not')
            for about, m in (d for s in named for d in _doubts_of(s)):
                if about not in heard | (before if said != one else set()):      # (one sentence says a thing once)
                    heard.add(about)
                    yield about, quote(m)
        before = heard


def _doubts_of(s):
    """The doubts of one sentence -> (what it is about, the match)."""
    unused = _UNUSED.search(s)
    m = NOT_ITS_SHEET.search(s)
    if m and not unused and not _TWIN.search(s[m.start():m.end() + 12]):
        yield "part", m
    m = WHICH_UNKNOWN.search(s)
    if m and _CHOICE.search(s) and not unused:
        yield "package", m
    cuts = [c.start() for c in _CLAUSE.finditer(s)]
    for words in (MADE_UP, ASSUMED):
        for m in words.finditer(s):
            if _NOT_DONE.search(s[:m.start()]) or _BY_MAKER.match(s[m.end():]):
                continue
            clause = s[max([c for c in cuts if c < m.start()], default=0):min([c for c in cuts if c >= m.end()], default=len(s))]
            for part_of in (clause, s):               # (what it is about: the clause's own words, else the sentence's)
                about = [k for k, rx in _ABOUT if rx.search(re.sub(r"(?i)\bpin (?:electrical )?types?\b", "types", part_of))]
                aside = _ASIDE.search(part_of)
                if about or aside:
                    break
            if words is ASSUMED and (aside or not about) or aside and not {"pads", "pins"} & set(about):
                continue
            about = about[0] if about else "any"
            mild = {"pins": _only_numbering, "pads": _only_sizes}.get(about)      # (what leaves another source's land standing)
            yield "package" if mild and not mild(s) else about, m


def read_doubt(text, part=None):
    """The first sentence of a read's note or unresolved entry that doubts the read itself -> (what it is about: "part",
    "package", "pins", "pads" or "any"; the sentence), or None. A doubt about this part's sheet, package, pins or pads
    only: "3D height not given", "pin 5 is not connected", "the tolerance is estimated by the maker", "the drawing for the
    8-pin variant was not used" and "left out rather than guessed" say none. part: its number, as the notes write it.
    What decides anything asks read_doubts: a note may hold more than one."""
    return next(_doubts_in(text, part), None)


def read_doubts(notes, unresolved, part=None):
    """Every doubt a read's two lists hold (read_doubt) -> [(what it is about, the sentence)], the part's own first. All of
    a note's, not its first: "Pad sizes were estimated. The datasheet is for a different part." released a part whose pads
    came from elsewhere (review 2026-12-23)."""
    said = [d for u in [*(notes if isinstance(notes, list) else [notes]), *(unresolved if isinstance(unresolved, list) else [])]
            for d in _doubts_in(u, part)]
    return sorted(dict.fromkeys(said), key=lambda d: d[0] != "part")


# spare_blank: the sizes a checked standard land brings itself, and every word an entry may have beside one of them. A list
# of what is allowed (review 2026-12-23): any other word, number or name may be a doubt about the part, not a blank
SPARE_FIELDS = ("terminal_length", "terminal_width", "inner_span", "drill", "land_diameter", "land", "pad_table")
_BLANK_WORDS = frozenset("""a an the of for in on is are was no not only pcb pwb board l b e
    lead leads terminal terminals foot feet band tip length width span size sizes hole holes diameter drill pad pads copper annular ring
    land pattern layout recommended suggested value dimension dimensions
    finished given printed dimensioned stated specified shown provided listed blank missing left out
    drawing table figure page datasheet sheet""".split())


_BLANK_ONLY = re.compile(r"(?i)\bonly\s+(?:the\s+)?(?:lead|pin)s?\s+(?:diameter|width|thickness|size)\s*[\d.,\s\u00b1\u00f8\u2013-]+(?:mm)?\b")


def spare_blank(u, more=()):
    """Is an unresolved entry nothing but a blank for a size that a standard land brings itself (SPARE_FIELDS):
    'terminal_length', 'terminal_length (lead foot length L is not given in Table 9)', 'drill (no hole size printed)'?
    Only then may the land be released with the entry open. 'pitch', 'body_width: 3.9 or 5.3', 'which of the two
    packages', 'not sure this drawing is of this part' are doubts, and so is any size a land is picked by, lead_span too.
    more: further fields the land about to be built brings itself (KiCad's plain DIP: pitch and lead_span)."""
    fields = (*SPARE_FIELDS, *more)
    text = re.sub(r"(?i)\b(?:table|figure|fig\.?|page|p\.?)\s*\d+(?:[-.]\d+)?\b", " ", _BLANK_ONLY.sub(" ", str(u)))
    if unresolved_field(u).split(".")[-1].lower() not in fields:
        return False
    rest = re.sub(r"\b(?:package\.)?(?:" + "|".join(fields) + r")\b", " ", text, flags=re.I)
    return all(w in _BLANK_WORDS for w in re.findall(r"[^\W_]+", rest.lower()))


def assess(res):
    """-> (ok | incomplete | failed, reasons) from datasheet.process()'s spec and review list. The datasheet's own
    instruction-like words, quoted into the review, are never matched: a PDF that writes "implausible" or "no value
    printed" must not hold a right part or buy more reads."""
    from .datasheet import INJECTION
    rev = [r for r in res.get("needs_review") or [] if not str(r).startswith(INJECTION) and code_of(r) not in DOUBTED]
    unres = [u for u in (res.get("spec") or {}).get("unresolved") or [] if unresolved_field(u) not in ADVISORY
             and named_field(u) != "keepout"]         # a keep-out area: more pages give it no size (KEEPOUT)
    inc = [f"unresolved: {', '.join(unres)}"] if unres else []
    inc += [r for r in rev if INCOMPLETE.search(r)]
    bad = [r for r in rev if FAILED.search(r) and r not in inc]
    if inc:
        return "incomplete", inc + bad
    if bad:
        return "failed", bad
    return "ok", []


# ---------------------------------------------------------------- cost
def prices(model, prompt_tokens=0):
    from . import datasheet as D
    p = D.price_of(model)                             # Claude's table, else ecadlib.llm (a local endpoint is $0)
    if not p:
        return None
    # by the model's plain name: a dated snapshot (claude-haiku-5-5-20260115) or a Bedrock id (us.anthropic.claude-...)
    # is the same model at the same prices, and missed this table (full review 2026-11-23, 4.3)
    lp = LONG_PROMPT.get(D.base_model(model))
    if lp and prompt_tokens > lp[0]:
        p = lp[1]
    return p


USAGE_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


def token_count(v):
    """One token count of a usage block as a whole number of 0 or more, or None when it is not a number (a gateway's
    "1e3k", NaN, a list): a billed answer with a garbled usage block has an unknown cost, never a crash or $0."""
    if v is None or v == "":
        return 0
    if isinstance(v, bool):
        return None
    try:
        f = float(v) if isinstance(v, (int, float, str)) else None
    except (TypeError, ValueError):
        return None
    if f is None or not math.isfinite(f):
        return None
    return max(0, int(f))


def usage_tokens(usage):
    """{key: count} of a usage block's USAGE_KEYS, or None when it is not a table or a count is not a number."""
    if not isinstance(usage, dict):
        return None
    got = {k: token_count(usage.get(k)) for k in USAGE_KEYS}
    return None if None in got.values() else got


def usage_usd(model, usage, batch=False):
    """USD of one response from its usage block (input, cache write 1.25x, cache read, output); half on the Batches
    API. None when the model has no known price, or when there is no usage (a gateway or server that sends none: the
    cost is unknown, not $0), or when the usage block is garbled (usage_tokens)."""
    from . import datasheet as D
    t = usage_tokens(usage or {})
    if t is None:
        return None
    tin, cw, cr, tout = (t[k] for k in USAGE_KEYS)
    if not (tin or cw or cr or tout):
        return None
    p = prices(model, tin + cw + cr)
    if not p:
        return None
    read = CACHE_READ.get(D.base_model(model), p[0] * 0.1)
    usd = (tin * p[0] + cw * p[0] * D.CACHE_WRITE + cr * read + tout * p[1]) / 1e6
    return round(usd * (D.BATCH_DISCOUNT if batch else 1.0), 6)


def estimate_usd(model, pages, batch=False, out_tokens=None):
    """Rough USD of a read without a usage block: pages x datasheet.PAGE_TOKENS in, a typical answer out."""
    from . import datasheet as D
    tin = (pages or D.URL_PAGES) * D.PAGE_TOKENS + 1500
    tout = D.OUT_TOKENS if out_tokens is None else out_tokens
    p = prices(model, tin)
    if not p:
        return tin, None
    return tin, round((tin * p[0] * (1.0 if batch else D.CACHE_WRITE) + tout * p[1]) / 1e6 * (D.BATCH_DISCOUNT if batch else 1.0), 6)


class Ledger:
    """<out>/datasheet/cost.jsonl: one line per answer that came back (synchronous or batch), with tokens and USD."""

    def __init__(self, folder):
        self.file = Path(folder) / "cost.jsonl"

    def add(self, rec):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        rec = {"at": datetime.datetime.now().isoformat(timespec="seconds"), **rec}
        with open(self.file, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        return rec


def billed_model(model, msg=None):
    """The model to price a response at: the one it says served it (a server-side fallback re-runs a declined request
    on another model, billed at that model's rates) when that model has a known price, else the one requested."""
    from . import datasheet as D
    served = msg.get("model") if isinstance(msg, dict) else None
    return served if isinstance(served, str) and served and served != model and D.price_of(served) else model


# The model column of a read your own assistant made ([datasheet] reader = "assistant", over MCP): nothing was sent to a
# paid model, so neither the configured model's name nor a price belongs on its line (2026-12-07).
ASSISTANT_LABEL = "your assistant (free)"


def attempt_record(part, name, model, msg, via, pages_sent, pages_total, verdict, nxt=None, error=None):
    batch = str(via or "").startswith("batch")
    u = (msg or {}).get("usage") or {}
    free = ((msg or {}).get("ecadlib") or {}).get("reader") == "assistant"
    if free:                                          # your assistant read it: $0, not the paid model's usage or price
        tin, tout, usd, how, model = 0, 0, 0.0, "free", ASSISTANT_LABEL
    elif u:
        usd, how = usage_usd(billed_model(model, msg), u, batch), "usage"
        t = usage_tokens(u) or {}                      # a garbled count: 0 here, the line's usd is None (unknown)
        tin = sum(t.get(k) or 0 for k in USAGE_KEYS[:3])
        tout = t.get("output_tokens") or 0
    elif ((msg or {}).get("ecadlib") or {}).get("not_sent"):   # refused before the request went out: nothing billed
        tin, tout, usd, how = 0, 0, 0.0, "not sent"
    else:
        tin, usd = estimate_usd(model, pages_sent or pages_total, batch)
        from . import datasheet as D
        tout, how = D.OUT_TOKENS, "estimate"
    rec = {"part": part, "name": name or part, "model": model, "model_served": None if free else (msg or {}).get("model"), "via": via,
           "pages_sent": pages_sent, "pages_total": pages_total, "input_tokens": tin, "output_tokens": tout,
           "usd": usd, "how": how, "verdict": verdict}
    if nxt:
        rec["next"] = nxt
    if error:
        rec["error"] = str(error)[:300]
    return rec


def read_ledger(path, problems=None):
    out = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            if problems is not None:
                problems.append(f"{path}: a damaged line was skipped")
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


def summarize(records):
    """Totals over ledger records: answers, parts, tokens, USD (live = from usage blocks), per model and per part."""
    s = {"answers": 0, "parts": 0, "input_tokens": 0, "output_tokens": 0, "usd": 0.0, "usd_estimated": 0.0,
         "escalations": 0, "by_model": {}, "by_part": {}}
    for r in records:
        s["answers"] += 1
        s["input_tokens"] += int(r.get("input_tokens") or 0)
        s["output_tokens"] += int(r.get("output_tokens") or 0)
        usd = r.get("usd") or 0.0
        s["usd" if r.get("how") == "usage" else "usd_estimated"] += usd
        s["escalations"] += 1 if r.get("next") else 0
        m = s["by_model"].setdefault(r.get("model") or "?", {"answers": 0, "usd": 0.0})
        m["answers"] += 1
        m["usd"] += usd
        p = s["by_part"].setdefault(r.get("name") or r.get("part") or "?", {"answers": 0, "usd": 0.0, "models": []})
        p["answers"] += 1
        p["usd"] += usd
        if r.get("model") not in p["models"]:
            p["models"].append(r.get("model"))
    s["parts"] = len(s["by_part"])
    for d in [s] + list(s["by_model"].values()) + list(s["by_part"].values()):
        for k in ("usd", "usd_estimated"):
            if k in d:
                d[k] = round(d[k], 4)
    return s


def review_lines(out):
    """Markdown for the librarian's review.md: what the datasheet reads of this output folder cost."""
    recs = read_ledger(Path(out) / "datasheet" / "cost.jsonl")
    if not recs:
        return []
    s = summarize(recs)
    free = sum(1 for r in recs if r.get("how") == "free")
    md = ["", "## Datasheet reads: tokens and cost", "",
          f"{s['answers']} answers for {s['parts']} parts, {s['input_tokens']:,} tokens in / {s['output_tokens']:,} out, "
          f"${s['usd']:.4f} from the API usage" + (f" + ${s['usd_estimated']:.4f} estimated" if s["usd_estimated"] else "")
          + (f"; {s['escalations']} answers led to a wider or stronger retry" if s["escalations"] else "")
          + (f"; {free} read by your assistant, free" if free else "") + ".", "",
          "| Part | Model | Pages sent | Tokens in / out | USD | How | Verdict |", "|---|---|---|---|---|---|---|"]
    for r in recs:
        usd = f"{r['usd']:.4f}" if isinstance(r.get("usd"), (int, float)) else "n/a"
        pages = f"{r.get('pages_sent') or 'all'} of {r.get('pages_total') or '?'}"
        md.append(f"| {r.get('name')} | {r.get('model')} | {pages} | {r.get('input_tokens', 0):,} / {r.get('output_tokens', 0):,} "
                  f"| {usd} | {r.get('how')} | {r.get('verdict')}{' -> ' + r['next'] if r.get('next') else ''} |")
    return md


# ---------------------------------------------------------------- `ecadlib datasheet pages`: what a read would send
def page_texts(data, limit=None):
    """Text of every page (the first `limit` only), or None when there is no pypdf or the PDF can't be read."""
    try:
        import logging, pypdf
        logging.getLogger("pypdf").setLevel(logging.ERROR)
        rd = pypdf.PdfReader(io.BytesIO(data))
        if rd.is_encrypted and not rd.decrypt(""):    # a user password: the text can't be read here
            return None
        pages = list(rd.pages)[:limit]
    except Exception:
        return None
    out = []
    for pg in pages:
        try:
            out.append(_glyph_names(pg.extract_text() or "") + _typed_on(pg))
        except Exception:
            out.append("")
    return out


def _typed_on(page):
    """Text typed onto a page as a FreeText note, which a reader sees as part of the page but pypdf's extract_text
    leaves out. A reseller's copy of a datasheet often writes the part number that way over an older one: BOOMELE's
    PJ-307C sheet (LCSC copy, MCP test 2026-12-11) shows "PJ-307C/3.5mm" in a FreeText note over a covered "PJ305C",
    so put_datasheet refused the part's own datasheet as "its first pages do not mention PJ-307C". Only FreeText,
    which is drawn on the page: a sticky note or a pop-up is hidden until opened, never the page's words."""
    words = []
    try:
        for a in page.get("/Annots") or []:
            a = a.get_object()
            if a.get("/Subtype") == "/FreeText" and not (int(a.get("/F", 0) or 0) & 2):    # flag 2: hidden
                c = a.get("/Contents")
                if c and str(c).strip():
                    words.append(" ".join(str(c).split()))
    except Exception:
        return ""
    return "".join("\n" + w for w in words)


# a TrueType subset font with no character map comes out of pypdf as its glyph names, "/g47/g72/g68/g71" for "Lead":
# in the Mac standard glyph order (glyph 3 is the space, 4 "!" ... 97 "~") a glyph's number is its character's code
# less 29. Microchip's package drawing pages are written so (MCP1725, MCP test 2026-12-01): their "8-Lead Plastic
# Small Outline (SN) [SOIC]" was not text to the page picker, so the SOIC drawing was never sent and the read failed
_GLYPHS = re.compile(r"(?:/g\d{1,3})+")
# the same fonts named another way (IRFS4115, International Rectifier, 12-07 benchmark run): "/c<n>" in the Mac order
# as "/g<n>" ("/c39/c36/c55/c40" DATE), and "/G<n>" as the plain character code ("/G73/G82/G70/G83" IRFS): its D2Pak
# outline page was not text to the page picker and was never sent on the first try. Which order such a font uses is
# not known beforehand, so each order is tried and the one whose runs read as a datasheet's words is taken
# (_GLYPH_WORDS), or none (review 12-07: letters alone are no evidence, any order gives letters)
_GLYPH_RUNS = {"/c": re.compile(r"(?:/c\d{1,3})+"), "/G": re.compile(r"(?:/G\d{1,3})+")}
_GLYPH_ORDERS = (29, 0)                     # the code's offset to its character: the Mac order, the plain code
_GLYPH_WORDS = re.compile(r"(?<![A-Za-z])(?:package|outline|dimensions?|drawing|lead|pins?|pads?|land|pattern|notes?|"
                          r"millimeters?|inch(?:es)?|view|table|code|date|part|number|marking|information|recommended|"
                          r"footprint|plastic|body|tape|reel|device|circuit|current|voltage|test|typical|fig)"
                          r"(?![A-Za-z])", re.I)


def _glyph_word(m, tag, off):
    """One run of glyph names as characters at that offset; a code outside printable ASCII is dropped."""
    return "".join(chr(int(n) + off) for n in m.group(0).split(tag)[1:] if 32 <= int(n) + off <= 126)


def _glyph_names(text):
    """The page's text with glyph-name runs written as characters, when the page's longer runs read as words in that
    order (so the font is one of these); otherwise the text as it was. A glyph outside the order (Microchip's "±"
    and "°") is dropped. "/c" and "/G" runs: in the order whose longer runs give at least two of a datasheet's
    common words, more than the other order gives (_GLYPH_WORDS)."""
    if "/g" in text:
        def word(m):
            return "".join(chr(int(n) + 29) for n in m.group(0).split("/g")[1:] if 3 <= int(n) <= 97)

        runs = [m for m in _GLYPHS.finditer(text) if m.group(0).count("/g") >= 4]
        if any(sum(c.isalpha() for c in word(m)) >= 3 for m in runs):
            text = _GLYPHS.sub(word, text)
    for tag, rx in _GLYPH_RUNS.items():
        if tag not in text:
            continue
        runs = [m for m in rx.finditer(text) if m.group(0).count(tag) >= 4]
        hits = {off: len(_GLYPH_WORDS.findall(" ".join(_glyph_word(m, tag, off) for m in runs))) for off in _GLYPH_ORDERS}
        best = max(_GLYPH_ORDERS, key=lambda o: hits[o])
        if hits[best] >= 2 and all(hits[o] < hits[best] for o in _GLYPH_ORDERS if o != best):
            text = rx.sub(lambda m, tag=tag, off=best: _glyph_word(m, tag, off), text)
    return text


def pages_main(argv=None):
    from . import datasheet as D, rules as RU
    ap = argparse.ArgumentParser(prog="ecadlib datasheet pages",
                                 description="Which pages of a datasheet PDF a read would send (first try, then wider), and "
                                             "which model the route starts on. Reads the PDF locally; sends nothing.")
    ap.add_argument("pdf", help="a local datasheet PDF")
    ap.add_argument("--part", help="manufacturer part number (finds its row in the ordering table)")
    ap.add_argument("--package", help="package hint, e.g. a KiCad footprint name such as SOT-223-3_TabPin2")
    ap.add_argument("--budget", type=int, help="pages on the first try (default: [datasheet] page_budget)")
    ap.add_argument("--rules", help="library rules file (default: ecadlib.toml found from here)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        cfg = D.settings(RU.load(a.rules, start="."))
    except RU.RulesError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    data = Path(a.pdf).read_bytes()
    if not D.is_pdf(data):
        print(f"error: {a.pdf} is not a PDF", file=sys.stderr)
        return 1
    budget = cfg["page_budget"] if a.budget is None else a.budget
    texts, n, marks = page_texts(data), D.pdf_pages(data) or 0, page_marks(data)
    lv, why = levels(texts or [], budget, a.part, a.package, n, marks) if texts else ([None], {})
    router = Router(cfg)
    rung, reason = router.start(a.package, n, len(lv[0]) if isinstance(lv[0], list) else None)
    steps = [{"pages": p if p else "all", "count": len(p) if p else n} for p in lv]
    out = {"pdf": a.pdf, "pages_total": n, "text_layer": bool(texts and any(t.strip() for t in texts)), "budget": budget,
           "steps": steps, "why": {str(k): v for k, v in why.items()}, "model": router.ladder[rung], "route": router.route,
           "start_reason": reason, "rough_tokens_first_try": steps[0]["count"] * D.PAGE_TOKENS,
           "rough_tokens_whole": n * D.PAGE_TOKENS, "bookmarks": bool(marks)}
    if a.json:
        print(json.dumps(out, indent=2))
        return 0
    print(f"{a.pdf}: {n} pages{'' if out['text_layer'] else ' (no text layer: the whole PDF is sent)'}; "
          f"[datasheet] page_budget = {budget}")
    for i, st in enumerate(steps):
        label = "first try" if i == 0 else ("then the whole PDF" if st["pages"] == "all" else "then")
        print(f"  {label:<18} {st['count']:>4} pages  {st['pages'] if st['pages'] == 'all' else ','.join(map(str, st['pages']))}")
    for k, v in why.items():
        if k == "_package":
            print(f"  this part's package: {', '.join(v)}")
        elif k == "_from_pdf":
            print(f"  package named in the PDF for this part: {', '.join(v)}")
        elif k == "_key":
            print(f"  from the ordering key: {'; '.join(v)}")
        else:
            print(f"    p{k}: {', '.join(v)}")
    print(f"  model: {router.ladder[rung]} ({reason}); rough input {out['rough_tokens_first_try']:,} tokens vs "
          f"{out['rough_tokens_whole']:,} for the whole PDF ({D.PAGE_TOKENS} per page, no key: not counted)")
    return 0
