"""Does a part's own datasheet say, in its text, that the part comes in the package its land was built for?

librarian.package_unconfirmed holds a part whose package only the BOM names (Oliver 12-06: the BOM may be wrong about its
own part). The maker's datasheet is a source of its own: "NCP662SQ15T1G ... SC-82AB" in the ordering table says what the
BOM says without having read it. confirms() reads that, in code, with no model:

  row       a line that prints this very part number (or the number and a reel / lead-free code) and a package. Every
            such line must name the land's package and no other.
  document  no line does, but the whole document prints this part number and names one package only, the land's.

Everything else is no answer, and the part stays held: a package word the tables do not know, two packages, a lead count
or a body size the text does not give (SOT-23 or SOT-23-5, SOIC-8 of 3.9 or 5.3 mm), an exposed pad (its size is in the
land's name and not in such texts). Chip sizes are never read here: '0603' is a number like any other in a text.
Package names come from the tables the rest of ecadlib reads: stdparts.ALIASES / DIODE_ALIASES (JEDEC, JEITA and maker
names -> land), librarian._FAMILY_KIND (IC families), pin_text._package_spans (how a text prints them)."""
import re

PAGES = 80             # pages read. A longer PDF's other pages may name other packages: only a row counts there
MIN_TEXT = 200         # characters: less is a scan or a cover page, which says nothing
WHERE = 60             # characters of a line kept for the note

_DASH = {ord(c): "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2212\ufffe\x02"}
# package names pin_text's reader leaves out, because a pin table's heading does not need them. One alternative each;
# what no table knows is still a package's name, another one than the land's
_MORE = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"(?P<tsot>(?i:TSOT)[- ]?(?:23|25|26)(?:[- ]?\d{1,2})?(?![A-Za-z0-9]))"
    r"|(?P<melf>(?i:(?:mini|micro|quadro)?[- ]?melf)(?![A-Za-z]))"
    r"|(?P<ll>LL-?(?:34|41)(?![A-Za-z0-9]))"
    r"|(?P<pdi>(?i:Power[ -]?DI)\W{0,3}\d{3,4}(?:-\d)?)"
    r"|(?P<sm>SM[ABCF](?:[A-Z]{1,2}|[- ](?:FL|F|G|W|Flat))?(?![A-Za-z0-9]))"
    r"|(?P<fam>(?:(?P<n1>\d{1,3})-)?(?P<f>[A-Za-z]{0,3}?(?i:TSSOP|VSSOP|SSOP|MSOP|QSOP|SOIC|TSOP|SOP|QFP))(?:-?(?P<n2>\d{1,3}))?"
    r"(?P<tail>[A-Za-z]{0,3}|-E?P|-J\d*)(?![A-Za-z0-9]))"
    r"|(?P<so>(?:\d{1,2}-)?(?:SOW-?\d{0,2}|SO-?\d{1,2}[WE]|SOJ(?:-?\d{1,2})?)(?![A-Za-z0-9]))"
    r"|(?P<other>(?:\d{1,3}-)?(?:[A-Z]{0,4}(?:QFN|DFN|BGA|LGA|LCC|QFPN)|[UVWX]?SON|X[12]SON|CSP|[WD]?LCSP|WCSP|WLP|MLP|MLF|MLPD|"
    r"LFCSP|DIP|SIP|ZIP|US8|CLCC|TO-?LL|DIPAK|D3PAK|I2PAK|IPAK|CERDIP|CerDIP|P-DIP|ChipFET|SuperSOT|TSST|"
    r"[ES]?MINI\d|[STEUV]MT\d|VS-?\d|ES6|UF6|SUPERSOT)(?:-?\d{1,4}[A-Z]{0,3}(?:-\d{1,3})?)?(?![A-Za-z0-9])))")
# what every name above and pin_text's has in it: most lines of a datasheet have none, and are not read further
_HINT = re.compile(r"(?i)SO[TDIPJWN]|S[CO]\W?\d|TO\W|TO\d|DO\W|DO\d|SM[ABCF]|MELF|LL|DI|PAK|QF|DFN|[BL]GA|LCC|CSP|WLP|ML[PF]|[DSZ]IP|US8|"
                   r"FET|TSST|MINI\d|MT\d|VS|ES6|UF6|SPT|LINE|SST|CFP|FL")
_LEADS = re.compile(r"(?i)(?<![\d.\-])(\d{1,2})[ -]?(?:pins?|leads?)(?![a-z])")
_FORMED = re.compile(r"(?i)(?<![a-z])(?:ammo\w*|bent|formed|form(?:ing)?|kink\w*|radial|tape|reel|taping|t&r)(?![a-z])")   # TO-92: other holes
_WORDS_EP = re.compile(r"(?i)exposed[ -]?(?:die[ -]?)?(?:thermal[ -]?)?(?:pad|paddle)|thermal[ -]?pad|power ?pad|(?<![A-Z])E-?PAD(?![A-Z])|"
                       r"(?<![A-Z0-9])EP(?![A-Z0-9])")
# a word beside the name that makes it another land (stdparts.OTHER_LAND: flat leads, a smaller namesake, formed leads)
_BEFORE = re.compile(r"(?i)(?<![a-z])(mini|micro|sub|power|flat[ -]?leads?|super|ultra|wide|thin|slim)[ -]*\Z")
_AFTER = re.compile(r"(?i)\A[ -]*(flat(?:[ -]?leads?)?|FL|full[ -]?pac?k|formed|gull[ -]?wing|thin|thk|wide|slim|modified|mod|W)(?![A-Za-z])")
# 'SOT-23 (DBV) | 5', 'SOT-23 (6)', 'SOT-23, 6 pin', 'SOT-23 3L', 'SO8 plastic ...; 8 leads'
_COUNT_AFTER = re.compile(r"\A\s*(?:\([A-Z]{1,4}\)\s*\|\s*(\d{1,3})(?![\d.])|\(\s*(\d{1,3})\s*\)|(?:\([A-Z]{1,4}\))?[\s,(/-]*(\d{1,3})[ -]?(?:pins?|leads?|ld|L)(?![A-Za-z]))",
                          re.I)
_COUNT_BEFORE = re.compile(r"(?<![\d.])(\d{1,3})[ -]*(?:pins?|leads?|ld|L)\)?,?\s+(?:(?:plastic|thin|low|profile|small|outline|quad|flat|package|"
                           r"shrink|narrow|body|surface|mount|molded|low-profile)[ ,-]*){0,7}[(\[]?\Z", re.I)
_NEXT_COUNT = re.compile(r"\A\((?:[A-Z]{1,4}),\s*(\d{1,3})\)")
_CODE_COUNT = re.compile(r"\A,\s*(\d{1,3})\)")                 # 'D (SOIC, 14) 8.65mm x 6mm'
_REEL_CODE = r"(?<=[A-Z0-9])[HE]\d{4}[A-Z]{2,4}\d?$"        # Infineon's tail (BSS84P + H6327 + XTSA2: datasheet.mentions_part)
_NUM = r"(\d{1,2}(?:\.\d{1,3})?)"
_BODY = re.compile(rf"(?<![\d.]){_NUM}\s*(?:mm)?\s*[x\u00d7]\s*{_NUM}\s*(?:mm)?(?![\d.])", re.I)
_WIDTH = re.compile(r"(?i)(?<![\d.])0?(\.1[5]\d?|\.20[89]|\.29\d|\.30\d?)\s*(?:\"|in|\u201d)|(?<![\d/])(150|208|209|300)[ -]?mils?(?![a-z])|"
                    r"(?:width|wide|body)[ :=]*(\d\.\d{1,2})\s*mm|(?<![\d.])(\d\.\d{1,2})\s*mm\s*(?:body|wide|width)|MS-?(012|013)(?!\d)")
_NARROW = {"15": 3.9, "150": 3.9, "20": 5.3, "208": 5.3, "209": 5.3, "29": 7.5, "30": 7.5, "300": 7.5, "012": 3.9, "013": 7.5}
# one outline under several names -> (group, lead count that name fixes or None). The names of one group are one body;
# the lead count tells its lands apart. Only what stdparts' tables file under a land is a group here
_COUNTED = {"SOT-23": ("SOT23", 3), "SOT-23-5": ("SOT23", 5), "SOT-23-6": ("SOT23", 6), "TSOT-23-5": ("TSOT23", 5),
            "TSOT-23-6": ("TSOT23", 6), "SOT-323_SC-70": ("SC70", 3), "SOT-353_SC-70-5": ("SC70", 5),
            "SOT-363_SC-70-6": ("SC70", 6), "SOT-89-3": ("SOT89", 3), "TO-252-2": ("TO252", 2), "TO-263-2": ("TO263", 2),
            "TO-220-3_Vertical": ("TO220", 3), "TO-92_Inline": ("TO92", 3)}
_BARE = {"SOT23": "SOT23", "TSOT23": "TSOT23", "SC70": "SC70", "SOT89": "SOT89", "TO252": "TO252", "DPAK": "TO252",
         "TO263": "TO263", "D2PAK": "TO263", "TO220": "TO220", "TO92": "TO92"}   # the family's name alone: no count
_SAME_NAME = {"SOD80C": "SOD80", "TO226": "TO92", "TO226AA": "TO92", "SOT54": "TO92", "SOT25": "SOT235", "SC62": "SOT89"}
_BODY_ONE = ("TSSOP", "MSOP")       # families whose body follows from the lead count, when KiCad has one land for it


def norm_line(s):
    return str(s or "").translate(_DASH)


def page_texts(data, limit=PAGES):
    """(the text of each page, whether that is every page) by pdfium (a datasheet in well under a second), else by the
    datasheet reader's pypdf (its first 40 pages); ([], False) for a PDF that cannot be read."""
    try:
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(bytes(data))
        try:
            out = []
            for i in range(min(len(doc), limit)):
                page = doc[i]
                tp = page.get_textpage()
                out.append(tp.get_text_range())
                tp.close()
                page.close()
            return out, len(doc) <= limit
        finally:
            doc.close()
    except Exception:                                  # noqa: BLE001 -- not installed, or a PDF it does not open
        from . import ds_route as DR
        n = min(limit, 40)
        got = DR.page_texts(data, n + 1) or []
        return got[:n], 0 < len(got) <= n


# ---------------------------------------------------------------- what package a land is, and what a line names
def land_shape(built):
    """What a text must say for this land: ('name', land), ('count', group, leads) or ('ic', kind, leads, body, pitch);
    None for a land no text settles: a chip size, an exposed pad, a tab numbered one way or another, any land the
    checked table does not have."""
    from . import stdparts as SP
    from .librarian import _FAMILY_KIND
    if built not in SP.packages() or "TabPin" in built:
        return None
    if built in _COUNTED:
        return ("count",) + _COUNTED[built]
    if built in SP.DIODE_ALIASES.values() or built == "D_PowerDI-123":
        return ("name", built)
    if built in {v for v in SP.ALIASES.values() if v}:
        return ("name", built)
    m = SP.NAME_RE.match(built)
    if not m or m.group("ep") or m.group("rest") or _FAMILY_KIND.get(m.group("fam")) in (None, "QFN", "DFN", "DIP"):
        return None
    return ("ic", _kind(m.group("fam"), float(m.group("a"))), int(m.group("pins")),
            (float(m.group("a")), float(m.group("b"))), float(m.group("p")))


def _kind(fam, width=None):
    from .librarian import _FAMILY_KIND
    k = _FAMILY_KIND.get(str(fam).upper())
    if k == "TSSOP" and width and width <= 3.1:
        return "MSOP"
    return "QSOP" if k == "SSOP" and width and width <= 4.0 else k


def _named(key, count, diode):
    """One package name (normalised, 'SOT23', 'TO236AB', 'DO214AC') -> what it is, as land_shape writes it, the lead
    count None where the name fixes none; ('other', name) for any the tables do not give one land."""
    from . import stdparts as SP
    from .librarian import _FAMILY_KIND
    key = _SAME_NAME.get(key, key)
    if key in _BARE:
        return ("count", _BARE[key], count)
    land = SP.ALIASES.get(key) or (SP.DIODE_ALIASES.get(key) if key not in SP.ALIASES else None)
    if land in _COUNTED:
        g, n = _COUNTED[land]
        return ("count", g, n) if count in (None, n) else ("other", f"{key}-{count}")
    if land and not (land.startswith("D_") and not diode):
        return ("name", land)
    if key in _FAMILY_KIND and _FAMILY_KIND[key] not in ("QFN", "DFN", "DIP"):
        return ("ic", key, count, None, None)
    return ("other", key)


def mentions(line, diode=False):
    """Every package a line names: [(start, end, what)], what as _named gives it, an IC family with the body the line
    gives beside it."""
    from . import stdparts as SP
    from .librarian import _FAMILY_KIND
    from .pin_text import _package_spans
    line = norm_line(line)
    spans = []
    for m in _MORE.finditer(line):
        k = next(g for g in ("tsot", "melf", "ll", "pdi", "sm", "fam", "so", "other") if m.group(g))
        key = SP._norm(m.group())
        if k == "sm" and (not diode or len(key) == 4 and key[3] in "JT"):   # SMB the bus, SMA the connector: a
            continue                                   # package on a diode only; SMBJ and SMBT are series of parts
        if k == "tsot":
            d = re.fullmatch(r"TSOT(23|25|26)(\d{0,2})", key)
            n = {"25": 5, "26": 6}.get(d.group(1)) or (int(d.group(2)) if d.group(2) else None)
            spans.append((m.start(), m.end(), "TSOT23", n, None))
        elif k == "pdi":
            what = ("name", "D_PowerDI-123") if SP.POWERDI123.fullmatch(m.group()) else ("other", key)
            spans.append((m.start(), m.end(), key, None, what))
        elif k == "fam":                               # 'LQFP32', '8-SOIC'; an H is a heat-sink pad under it (HTSSOP),
            fam = m.group("f").upper()                 # any letter run on to it another land (SOIC8E, SOP-J8, SOICW)
            ok = fam in _FAMILY_KIND and not fam.startswith("H") and m.group("tail") in ("", "s")
            n = int(m.group("n1") or m.group("n2") or 0) or None
            spans.append((m.start(), m.end(), fam, n, None if ok else ("other", key)))
        elif k in ("so", "other"):
            spans.append((m.start(), m.end(), key, None, ("other", key)))
        else:
            spans.append((m.start(), m.end(), key, None, None))
    for m in SP.POWER_PKG.finditer(line):
        if re.match(r"[a-z]{2}", line[m.end():]):      # 'PowerDissipation'
            continue
        if not any(a < m.end() and m.start() < b for a, b, *_ in spans):
            spans.append((m.start(), m.end(), SP._norm(m.group()), None, ("other", SP._norm(m.group()))))
    for a, b, name, n in _package_spans(line):
        if not any(x < b and a < y for x, y, *_ in spans):
            spans.append((a, b, name, n, None))
    spans.sort(key=lambda s: s[0])
    out = []
    for i, (a, b, name, n, what) in enumerate(spans):
        before, after = line[max(0, a - 90):a], line[b:b + 90]
        if what is None:
            if n is None:
                m = _COUNT_AFTER.search(after) or _CODE_COUNT.search(after)
                m = m or _COUNT_BEFORE.search(before)
                n = int(next(g for g in m.groups() if g)) if m else None
            what = _named(name, n, diode)
            near = (_BEFORE.search(before), _AFTER.search(after))
            if any(near) and what[0] != "other" and not (what[0] == "ic" and near[0] and near[0].group(1).lower() == "thin"):
                if what[0] == "ic" and re.search(r"(?i)wide", (near[0] or near[1]).group(1)):
                    what = what[:3] + ((7.5, None), None)
                else:
                    what = ("other", f"{name} {(near[0] or near[1]).group(1)}")
        if what[0] == "ic" and what[3] is None:        # a body as printed after the name, up to the next name
            end = spans[i + 1][0] if i + 1 < len(spans) else len(line)
            what = what[:3] + (_body(line[b:min(end, b + 90)], line[(spans[i - 1][1] if i else 0):a]), None)
        out.append((a, b, what))
    if len(out) > 1:                                   # NXP's own outline number beside the package ('SO8 ... SOT96-1'),
        known = [w for _, _, w in out if w[0] == "ic"]     # one more name of the package the line names
        if known:
            out = [o for o in out if not (o[2][0] == "other" and re.fullmatch(r"SOT\d{2,4}(?:-\d)?", str(o[2][1])))]
    return out


def _body(after, before=""):
    """(width, length) or (width, None) a text gives beside an IC family's name; None when it gives none."""
    m = _BODY.search(after)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        if 1.5 <= min(a, b) and max(a, b) <= 45:
            return (a, b)
    for t in (after, before):
        w = {_mil(x) for x in _WIDTH.finditer(t)} - {None}
        if len(w) == 1:
            return (w.pop(), None)
        if w:
            return None
    if re.search(r"(?i)(?<![a-z])narrow(?![a-z])", after):
        return (3.9, None)
    return None


def _mil(m):
    if m.group(1):
        return _NARROW.get(m.group(1)[1:3])
    if m.group(2) or m.group(5):
        return _NARROW[m.group(2) or m.group(5)]
    return float(m.group(3) or m.group(4))


# ---------------------------------------------------------------- is a mention the land's package?
def judge(what, want, counts=(), bodies=()):
    """'yes', 'no' or 'open' (the text does not tell the size variants apart) for one mention against the land's shape.
    counts / bodies: what the whole document gives for this package where the mention itself gives none."""
    if what[0] == "other" or what[0] != want[0]:
        return "no"
    if what[0] == "name":
        return "yes" if what[1] == want[1] else "no"
    if what[0] == "count":
        if what[1] != want[1]:
            return "no"
        n = what[2] or (next(iter(counts)) if len(counts) == 1 else None)
        return "open" if n is None else "yes" if n == want[2] else "no"
    n = what[2] or (next(iter(counts)) if len(counts) == 1 else None)
    body = what[3]
    kind = _kind(what[1], min(body[0], body[1] or 99) if body else None)
    if kind != want[1] and not {kind, want[1]} == {"SSOP", "QSOP"}:
        return "no"
    if n is not None and n != want[2]:
        return "no"
    if n is None:
        return "open"
    if body is None:
        fits = {_fit(b, want) for b in bodies}
        if fits:
            return fits.pop() if len(fits) == 1 else "open"
        return "yes" if want[1] in _BODY_ONE and what[1] not in ("VSSOP") and _only_land(want) else "open"
    return _fit(body, want)


def _fit(body, want):
    """A printed body against the land's: 'yes', 'no', or 'open' when it fits a land with another pitch or length too."""
    w, l = want[3]
    a, b = body
    if b is None:
        if abs(a - w) > 0.25:
            return "no"
        if want[1] == "SO" and want[4] != 1.27:        # '150 mil' and 'narrow' are JEDEC's SOIC, which has one pitch
            return "open"
        near = [(abs(g[0] - a), g) for g in _generics(want) if abs(g[0] - a) <= 0.25 and (want[1] != "SO" or g[2] == 1.27)]
    else:
        x, y, span = min(a, b), max(a, b), min(w, l)
        # TI prints the span over the leads for the width ('SOIC (14) 8.65 mm x 6 mm'): the length alone is the body's
        if not (abs(x - span) <= 0.25 and abs(y - max(w, l)) <= 0.25):
            return "no" if abs(max(w, l) - y) > 0.25 and abs(l - y) > 0.25 and abs(l - x) > 0.25 else "open"
        near = [(abs(min(g[:2]) - x) + abs(max(g[:2]) - y), g) for g in _generics(want)
                if abs(min(g[:2]) - x) <= 0.25 and abs(max(g[:2]) - y) <= 0.25]
    if any(abs(g[2] - want[4]) > 0.011 or abs(g[1] - l) > 0.25 or abs(g[0] - w) > 0.25 for _, g in near):
        return "open"
    best = min((d for d, _ in near), default=None)     # KiCad has lands a hair apart (SOIC-8 of 3.9 x 4.9 mm and SOP-8
    mine = min((d for d, g in near if g == (w, l, want[4])), default=99)    # of 3.76 x 4.96): the printed body is the
    return "yes" if best is not None and mine <= best + 0.011 else "open"   # nearer one's


def _generics(want):
    """(width, length, pitch) of every KiCad land of this outline kind and lead count without an exposed pad."""
    from . import stdparts as SP
    out = []
    for g, n in SP._generic():
        if g["pins"] != want[2] or g["ep"]:
            continue
        m = SP.NAME_RE.match(n)
        w = float(m.group("a"))
        if _kind(g["fam"], w) == want[1]:
            out.append((w, float(m.group("b")), g["pitch"]))
    return out


def _only_land(want):
    got = [g for g in _generics(want) if want[1] != "MSOP" or g[0] > 2.9]    # (the 2.3 x 2 mm VSSOP is no MSOP)
    return bool(got) and all(abs(g[0] - want[3][0]) <= 0.1 and abs(g[1] - want[3][1]) <= 0.1 and abs(g[2] - want[4]) < 0.011 for g in got)


# ---------------------------------------------------------------- is a line about this part?
_TOKEN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9][A-Za-z0-9\-/.,+#]{2,}")


def _forms(mpn):
    """The part number and what is left of it without its packing codes (dedupe.DEFAULT_SUFFIXES, the discretes' reel
    and lead-free marks of librarian._PACK_TOKEN): '2N7002-7-F' -> 2N7002-7-F, 2N7002; 'BC817-40,215' -> .., BC817-40.
    A letter that may be a package or another part (BC847B + W, LM358 + D) is never taken off."""
    from .dedupe import DEFAULT_SUFFIXES
    from .kicad_index import norm_mpn
    from .librarian import _PACK_TOKEN
    s = str(mpn or "").strip().upper().rstrip(".,/-+")
    out, seen = set(), [s]
    while seen:
        t = seen.pop()
        k = norm_mpn(t)
        if len(k) < 4 or not re.search(r"\d", k) or k in out:
            continue
        out.add(k)
        for p in list(DEFAULT_SUFFIXES) + [rf"(?<=[A-Z0-9])(?:{_PACK_TOKEN})$", _REEL_CODE]:
            u = re.sub(p, "", t, flags=re.I)
            if u != t:
                seen.append(u.rstrip(".,/-+"))
    return out


def names_this(line, forms, _cache={}):
    """How a line prints this part number: "alone" (itself, or with a packing code), "beside" when it also prints a
    longer number that begins with it (BC846 and BC846W: the package may be the other's), or None."""
    up = line.upper()
    if not any(f[:3] in up for f in forms):
        return None
    mine = longer = False
    for m in _TOKEN.finditer(line):
        t = m.group()
        if not re.search(r"\d", t):
            continue
        got = _cache.get(t)
        if got is None:
            if len(_cache) > 20000:
                _cache.clear()
            got = _cache[t] = _forms(t)
        if got & forms:
            mine = True
        elif any(k.startswith(f) and k[len(f):len(f) + 1].isalpha() for k in got for f in forms):
            longer = True
    return ("beside" if longer else "alone") if mine else None


def scan(texts, mpn, diode=False):
    """What the PDF's text says of packages, for decide(): {"text": is there any, "named": is this part number printed,
    "rows": [(page, line, what)] for each package on a line with it, "beside": those of these lines that print a longer
    number too, "every": the same for every line, "pads": does any line speak of an exposed pad, "leads": the lead
    counts it prints}."""
    texts = [norm_line(t) for t in texts or ()]
    out = {"text": sum(map(len, texts)) >= MIN_TEXT, "named": False, "rows": [], "every": [], "pads": False,
           "beside": set(), "leads": set()}
    forms = _forms(mpn)
    for i, t in enumerate(texts if out["text"] else (), 1):
        for line in t.splitlines():
            mine = names_this(line, forms)
            got = [(i, line, w) for _, _, w in mentions(line, diode)] if _HINT.search(line) else []
            out["named"] |= bool(mine)
            if mine == "beside":
                out["beside"].add(line)
            out["every"] += got
            out["rows"] += got if mine else []
            out["pads"] = out["pads"] or bool(_WORDS_EP.search(line))
            out["leads"] |= {int(m.group(1)) for m in _LEADS.finditer(line)}
    return out


def decide(found, built, whole=True, three=False):
    """confirms() on what scan() found."""
    want = land_shape(built)
    if not want:
        return False, "a text cannot tell this land from the others of its kind"
    if not found["text"]:
        return False, "the PDF has no text to read"
    if not found["named"]:
        return False, "the PDF does not print this part number"
    every, rows = found["every"], found["rows"]
    if not every:
        return False, "the PDF names no package"
    same = [w for _, _, w in every if w[0] == want[0] and (w[0] == "count" and w[1] == want[1] or
                                                          w[0] == "ic" and _kind(w[1]) == want[1])]
    counts = {w[2] for w in same if w[2]}
    bodies = {w[3] for w in same if want[0] == "ic" and w[3] and w[2] in (None, want[2])}
    if three and not counts and want[0] == "count" and want[2] == 3 and not found["leads"] - {1, 2, 3}:
        counts = {3}                                   # (a sheet that speaks of 6 leads may be a dual part's)
    said = lambda v, k: ", ".join(sorted({_say(w) for _, _, w, x in v if x == k})[:4])
    lead_form = lambda ln: want[:2] == ("count", "TO92") and _FORMED.search(ln)

    def judged(got):
        out = []
        for p, ln, w in got:
            x = judge(w, want, counts, bodies)
            out.append((p, ln, w, "open" if x == "yes" and (ln in found["beside"] or lead_form(ln)) else x))
        return out
    if want[0] == "ic" and found["pads"]:              # Linear's ordering table calls its MSE package (a pad under it)
        return False, "the PDF speaks of an exposed pad, and a package's name need not say it has one"   # 'MSOP' too
    if rows:
        v = judged(rows)
        if any(x[3] == "no" for x in v):
            return False, f"the PDF names {said(v, 'no')} on a line with this part number"
        yes = next((x for x in v if x[3] == "yes"), None)     # (another line may name the family alone: 'SOT-23' in
        if yes:                                               # TI's reel table beside 'SOT-23 (DBV) | 6' in its list)
            return True, f"page {yes[0]} lists it with that package ({' '.join(yes[1].split())[:WHERE]!r})"
        return False, f"the PDF's {said(v, 'open')} does not say which size of it the part has"
    if not whole:
        return False, "only a part of this long PDF was read, and no line of it names the part's package"
    v = judged(every)
    if any(x[3] == "no" for x in v):
        return False, f"the PDF names {said(v, 'no')} and does not say which package this part has"
    yes = [x for x in v if x[3] == "yes"]
    if yes and yes[0][0] > 1 and len({x[0] for x in yes}) == 1:
        return False, f"the PDF names {said(v, 'yes')} on page {yes[0][0]} only, which need not be this part's package"
    if yes:
        return True, f"it prints this part number and names this package only (page {yes[0][0]})"
    return False, f"the PDF's {said(v, 'open')} does not say which size of it the part has"


def confirms(texts, mpn, built, diode=False, whole=True, three=False):
    """(True, how) when the text of the part's datasheet (its pages, whole: all of them) says the part comes in the
    package of the land built, else (False, why). diode: read the diode package names (SMA, SMB ...). three: the part
    is a transistor or diode, where a bare 'SOT-23' is the three-lead package unless the text counts other leads."""
    if not land_shape(built):
        return decide({}, built)
    return decide(scan(texts, mpn, diode or built.startswith("D_")), built, whole, three)


def _say(w):
    if w[0] == "ic":
        return f"{w[1]}{f'-{w[2]}' if w[2] else ''}"
    return f"{w[1]}{f'-{w[2]}' if w[0] == 'count' and w[2] else ''}"
