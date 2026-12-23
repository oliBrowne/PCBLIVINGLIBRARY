"""Where a maker keeps its own datasheets: links built from a part number, or from the file name of a distributor's copy.

datasheet.datasheet_urls tries these after every link somebody gave (the BOM, a part search, a KiCad symbol), so they
matter when a part search gave no link, a dead one, or only a distributor's copy its site refuses. A pattern is here only
when links to that maker in our own data (the 998-line BOM's part-search answers of 2026-11-17, the PDFs fetched by hand
on 2026-11-19 and 2026-12-07) or a web search show it; tests/test_maker_links_1222.py lists a real link for each.

A guess can be wrong, so it must fail safe: a stem the maker has no file for is a 404, and a PDF a guess finds is kept
only when it is the part's own (`check`). It is asked for once, by ecadlib's own request (PdfStore._download, once): a
site that refuses it is not asked another way, nor the Internet Archive, and the link is never sent to be read unseen."""
import re

from . import providers as P

_ARTICLE = re.compile(r"[A-Z0-9][A-Z0-9._-]*\+?")          # (a Mini-Circuits number ends in +: LFCN-1000+)


def _core(s):
    """The part number up to the end of its numeric core, as datasheet.mentions_part reads it: NLAS4684 of NLAS4684MR2G."""
    from .datasheet import _numeric_core
    key = re.sub(r"[^A-Z0-9]", "", s)
    n = _numeric_core(s, key)
    return key[:n] if n and n >= 5 else ""            # (1N40 of 1N4007G, 2N39 of 2N3904BU: no file of that name)


def _chip(s, packages):
    """A chip's number without its package code: with the die's letter when one stands before the code (PCAL6408APW ->
    PCAL6408A, then PCAL6408), else the number alone (PCA9552BS -> PCA9552: BS is the package)."""
    core = _core(s)
    m = re.match(rf"([A-C]\d?)(?=(?:{packages})(?:[TR-]|$)|-|$)", s[len(core):]) if core and s.startswith(core) else None
    if not core:                                       # too short to cut to its digits: LM75BDP -> LM75B
        m = re.match(rf"([A-Z]{{2,}}\d{{2}}[A-C])(?:{packages})(?:TR|$)", s)
        return [m.group(1)] if m else []
    return [core + m.group(1), core] if m else [core]


# Nexperia was NXP's discretes and logic until 2017, and BOMs give either name for both (providers.same_maker): each site is
# asked only for what it has, and both only when the number starts with neither
_NEXPERIAS = (r"74|HEF|[12]N\d|B(?:A[STVW]|C\d|C[VWX]|SS|UK|Z[TVX]|T\d)|P(?:BSS|DT|ESD|M[BDENPV]|SMN|TVS|U[MD]|CMF|SSI|RTR)|IP4|"
              r"NMUX|GAN")
_NXPS = r"LPC|MC|MK|MIMX|MMA|MPX|MPL|MFRC|PC[AFTU]|PN\d|TJA|UJA|TEA|TFA|SGTL|SC\d|S32|S9|SA\d|NT\dH|NTAG|KTY|BGA|DSP|CBTL"
# Nexperia's packages for logic: 74HC161PW and 74LVC2T45DC are in 74HC161 and 74LVC2T45
_LOGIC = r"(?:DB|DC|DP|D|PW|BQ|BX|BZ|GM|GN|GS|GT|GV|GW|GX|GF)"


def _nexperia(s):
    if re.match(_NXPS, s):
        return []
    base = re.sub(r",\d{3}$|/.*$", "", s)              # the reel code: BSS138BK,215, BSS138AKA/LF1R
    m = re.fullmatch(rf"(74(?:(A?HC)T?|[A-Z]+))(\d[0-9A-Z]*?\d*A?){_LOGIC}?(?:[JHX]|(-Q100)[JHX]?)?", base)
    if m:
        family, joint, number, car = m.groups()
        end, one = "_Q100" if car else "", family + number
        # one sheet for the HC and the HCT part (74HC_HCT595), or the part's own (74HC161)
        return ([f"74{joint}_{joint}T{number}{end}"] if joint else []) + [one + end]
    m = re.match(rf"HEF4\d{{3}}B|NMUX\d+(?={_LOGIC}$)", base)    # HEF4051BT, NMUX1308PW
    if m:
        return [m.group()]
    m = re.match(r"(BZ[VXT]\d{2,3}[HWJ]?)-?[ABC]\d", base)    # a Zener is in its series' sheet: BZV55-B10 -> BZV55_SER
    if m:
        return [m.group(1) + "_SER", base]
    return [base, re.sub(r"(?<=[A-Z0-9])[RXFJHZ]$", "", base)]   # its one-letter form: PMV16XNR, BUK7M10-40EX


def _nxp(s):
    """A chip's number (PCA9552, PCAL6408A), or for an LPC microcontroller its group: LPC1112 is in LPC111x, LPC55S69 in
    LPC55S6x."""
    if re.match(_NEXPERIAS, s):
        return []
    m = re.match(r"LPC\d{2}[A-Z]?\d{1,2}(?![\dX])", s)
    return [m.group()[:-1] + "x"] if m else _chip(s, "BS|PW|TW|TL|TS|T|DP|DC|D|P|HK|HF|HN|GM")


def _diodes(s):
    base = re.sub(r"(?:-(?:7|13)[A-Z]?)?(?:-F)?$", "", s)     # BSS138-7-F, SBR3U40P1-7
    if re.match(r"(?:AP|AH|AL|AS|AZ|PAM|PI\d[A-Z])\d{3}", base):   # a chip: AP2112K-3.3 -> AP2112, AP7361C-33E -> AP7361C
        return _chip(base, "[A-Z0-9]+")
    return [re.sub(r"T[AC]$", "", base), base]         # Zetex's reels: ZXMN3A01FTA


def _onsemi(s):
    """A discrete's file keeps the reel (mmbt3904lt1) or only the package (ntr4003n); a chip's is the number
    (mc74hc595a, ncp1117). The car versions (SZ..., NSV...) are in the plain one's sheet."""
    s = re.sub(r"^(?:SZ|NSV)(?=[A-Z0-9]{5})", "", s)
    gate = re.match(r"NC7[A-Z]+[A-Z0-9]*?\d(?=[A-Z]\d?[A-Z]?X$)", s)       # NC7NZ17K8X, NC7SZ125P5X
    if gate:
        return [gate.group()]
    if re.match(r"(?:MC|LM|TL|UC)\d|NC[A-Z]|NC7|NL[ASUVX]|CAT|FS[AU]|FAN|FUSB|MAX", s):
        cut = re.sub(r"(?:DT|DW|DM|DB|D|M)?(?:T\d|TR|R2|RL)G$", "", s)
        return ([cut] if cut != s else []) + _chip(s, "DT|DW|DM|DB|D|P|N|MN|MU")
    s = re.sub(r"-F\d{3}$", "", s)                     # Fairchild's packing: FDP075N15A-F102
    own, plain = re.sub(r"G$", "", s), re.sub(r"(?:T\d|TR|R2|RL)G$", "", s)
    # a part first sold on the bigger reel keeps it (mra4003t3), the others are in the small reel's file (mm5z4678t1)
    return [own, plain + "T1"] if re.search(r"T[2-5]G$", s) else [own, plain]


def _st(s):
    m = re.match(r"STM(?:32|8)[A-Z0-9]{6,8}?(?=[A-Z]\d(?:TR)?$)", s)     # STM32F103C8T6 -> stm32f103c8
    return [m.group()] if m else [re.sub(r"TR$", "", s), _core(s)]


def _molex(s):
    """10 digits, one leading zero dropped: 0874380443 -> 874380443; the old dashed form 22-23-2021 is 0022232021."""
    d = re.sub(r"-", "", s)
    if not re.fullmatch(r"\d{8,10}", d) or not re.fullmatch(r"\d{8,10}|\d{2}-\d{2}-\d{4}|\d{5}-\d{4}", s):
        return []
    d = d.zfill(10)
    return [d[1:] if d[0] == "0" else d]


def _wurth(s):
    return [s] if re.fullmatch(r"\d{6}[A-Z0-9]{2,8}", s) else []


def _bourns(s):
    first = s.split("-")[0]
    return [first, re.sub(r"[A-Z]$", "", first)] if re.search(r"\d", first) else []   # PEC11R; 3362P -> 3362


def _omron(s):
    seg = s.split("-")
    return ["_".join(seg[:2]) if len(seg) > 2 and re.fullmatch(r"\d", seg[1]) else seg[0]]   # G5V-1-DC5, B3FS-1000P


# JST's series sheets: the series as the part number writes it (after "B" or "P" and the number of contacts) -> its
# file. SRSS (SH), ZR (ZH) and the like are how a board part of that series is ordered. Each is in the links KiCad's own
# JST footprints give (kicad-footprints 9.0.6; ZR in the part search's too, as eZR). Listed one by one: an unlisted series is no guess
_JST = {"PH": "ePH", "EH": "eEH", "XH": "eXH", "GH": "eGH", "GHS": "eGH", "PHD": "ePHD", "PHDSS": "ePHD", "ZR": "eZH eZR",
        "VH": "eVH", "SRSS": "eSH", "SURS": "eSUR", "SHLS": "eSHL", "ACHSS": "eACH", "ZESS": "eZE", "ZESK": "eZE",
        "PUDSS": "ePUD", "JWPF": "eJWPF1", "NV": "eNV", "SFHRS": "eSFH", "LEASS": "eLEA", "AUHKS": "eAUH", "XAGKS": "eXAG"}


def _jst(s):
    m = re.match(r"[A-Z]{1,2}\d{1,3}(?:B|P\d?|PS)-([A-Z]+)(?![A-Z])", s)     # BM02B-ACHSS-GAN-ETF, S4B-EH(LF)(SN), B2PS-VH
    return _JST[m.group(1)].split() if m and m.group(1) in _JST else []


def _amphenol_icc(s):
    """The drawing is numbered as the part is, without its variant: 10118193-0001LF -> 10118193."""
    m = re.fullmatch(r"(10\d{6})-[0-9A-Z]+", s)
    return [m.group(1)] if m else []


def _gct(s):
    """USB4110-GF-A -> usb4110; a card or SIM socket's drawing goes by the number too (MEM2075, SIM8051)."""
    m = re.match(r"(?:USB|MEM|SIM)\d{4}(?=-|$)", s)
    return [m.group()] if m else []


def _allegro(s):
    m = re.match(r"((?:ACS|A)\d{3,5})(KMA)?(?=[A-Z]|$)", s)       # ACS758LCB-100U-PFF-T -> ACS758
    return [m.group()] if m else []                       # the KMA package has its own sheet: ACS724KMATR-12AB-T


def _espressif(s):
    """A module's number without its flash and PSRAM (ESP32-C3-WROOM-02-N4), a chip's without its own (ESP32-S3FH4R2)."""
    base = re.sub(r"-[NH]\d+[A-Z0-9]*$", "", s)
    chip = re.match(r"ESP32-(?:S\d|C\d)(?=(?:[FHNR][A-Z0-9]*)?$)", base)
    return [chip.group()] if chip else [base] if re.match(r"ESP32-.*(?:WROOM|MINI|WROVER)", base) else []


up, low = str.upper, str.lower
keep = lambda s: s
# (maker, label, link, stems of a part number best first, the file name's case)
PATTERNS = [
    ("Nexperia", "Nexperia", "https://assets.nexperia.com/documents/data-sheet/{}.pdf", _nexperia, up),
    ("Diodes Incorporated", "Diodes", "https://www.diodes.com/assets/Datasheets/{}.pdf", _diodes, up),
    ("onsemi", "onsemi", "https://www.onsemi.com/pdf/datasheet/{}-d.pdf", _onsemi, low),
    ("STMicroelectronics", "ST", "https://www.st.com/resource/en/datasheet/{}.pdf", _st, low),
    ("NXP", "NXP", "https://www.nxp.com/docs/en/data-sheet/{}.pdf", _nxp, keep),
    ("Molex", "Molex", "https://www.molex.com/pdm_docs/sd/{}_sd.pdf", _molex, keep),
    ("Wurth Elektronik", "Wurth", "https://www.we-online.com/components/products/datasheet/{}.pdf", _wurth, keep),
    ("Bourns", "Bourns", "https://www.bourns.com/docs/Product-Datasheets/{}.pdf", _bourns, up),
    ("Kingbright", "Kingbright", "https://www.kingbrightusa.com/images/catalog/SPEC/{}.pdf", lambda s: [s.replace("/", "-")], up),
    ("Omron", "Omron", "https://omronfs.omron.com/en_US/ecb/products/pdf/en-{}.pdf", _omron, low),
    ("JST", "JST", "https://www.jst-mfg.com/product/pdf/eng/{}.pdf", _jst, keep),
    # the next six: the shape of the links KiCad's own symbols and footprints give for the maker's parts
    ("Mini-Circuits", "Mini-Circuits", "https://www.minicircuits.com/pdfs/{}.pdf", lambda s: [s], up),
    ("Amphenol ICC", "Amphenol ICC", "https://cdn.amphenol-icc.com/media/wysiwyg/files/drawing/{}.pdf", _amphenol_icc, keep),
    ("GCT", "GCT", "https://gct.co/files/drawings/{}.pdf", _gct, low),
    ("Allegro MicroSystems", "Allegro", "https://www.allegromicro.com/-/media/files/datasheets/{}-datasheet.ashx", _allegro, low),
    ("Espressif", "Espressif", "https://www.espressif.com/sites/default/files/documentation/{}_datasheet_en.pdf", _espressif, low),
    ("Samtec", "Samtec", "https://suddendocs.samtec.com/prints/{}-mkt.pdf",
     lambda s: [s] if re.fullmatch(r"ASP-\d{6}-\d\d", s) else [], low),
    ("Nichicon", "Nichicon", "https://www.nichicon.co.jp/english/series_items/catalog_pdf/e-{}.pdf",
     lambda s: [s[:3]] if re.match(r"U[A-Z]{2}\d", s) else [], low),
    ("Same Sky", "Same Sky", "https://www.sameskydevices.com/product/resource/{}.pdf", lambda s: [s], low),
    ("CUI Devices", "Same Sky", "https://www.sameskydevices.com/product/resource/{}.pdf", lambda s: [s], low),
]
MAX_GUESSES = 2                                        # links a maker's site is asked for, for one part

# A distributor's copy often keeps the maker's own file name (mouser.com/catalog/specsheets/ds30394.pdf is
# diodes.com/assets/Datasheets/ds30394.pdf): (maker, label, what the maker's file names look like, its folder)
FOLDERS = [
    ("Diodes Incorporated", "Diodes", re.compile(r"[A-Za-z0-9_]+"), "https://www.diodes.com/assets/Datasheets/{}.pdf"),
    ("Bourns", "Bourns", re.compile(r"[A-Za-z0-9]+"), "https://www.bourns.com/docs/Product-Datasheets/{}.pdf"),
    ("JST", "JST", re.compile(r"e[A-Z]{2,4}"), "https://www.jst-mfg.com/product/pdf/eng/{}.pdf"),
    ("Schurter", "Schurter", re.compile(r"typ_[A-Za-z0-9_-]+"), "https://www.schurter.com/en/datasheet/{}.pdf"),
    ("NDK", "NDK", re.compile(r"c_[A-Za-z0-9-]+_e"), "https://www.ndk.com/images/products/catalog/{}.pdf"),
    ("Abracon", "Abracon", re.compile(r"AST[A-Z0-9]+"), "https://abracon.com/Oscillators/{}.pdf"),
]
GUESS = re.compile(r"^(?!LCSC )[\w &.-]+ (?:datasheet URL pattern|file name on the maker's site) \(")


def _is(maker, names):
    return any(P.same_maker(maker, n) for n in names if str(n or "").strip())


def urls(mpn, makers=(), links=()):
    """[(url, where)] for a part from its makers' patterns (makers: the BOM's and the part search's) and from the file
    names of the distributors' copies among its links."""
    from urllib.parse import unquote, urlparse
    from .datasheet import distributor_host
    raw = re.sub(r"\s+", "", str(mpn or "").upper())
    out = []
    for maker, label, folder_rx, link in [(m, la, rx, li) for m, la, rx, li in FOLDERS if _is(m, makers)]:
        for u in links:
            m = re.search(r"([^/]+)\.pdf$", unquote(urlparse(str(u or "")).path), re.I)
            if m and distributor_host(u) and folder_rx.fullmatch(m.group(1)):
                out.append((link.format(m.group(1)), f"{label} file name on the maker's site ({m.group(1)})"))
    if re.search(r"\d", raw):
        for maker, label, link, stems, case in PATTERNS:
            if not _is(maker, makers):
                continue
            s = raw if maker in ("Kingbright", "Nexperia") else re.sub(r",\d{3}$", "", re.split(r"[#/]", raw)[0])
            found = [b for b in dict.fromkeys(stems(s)) if b and len(b) >= 3 and _ARTICLE.fullmatch(b.upper())]
            out += [(link.format(case(b)), f"{label} datasheet URL pattern ({case(b)})") for b in found]
    of = lambda where: re.split(r" (?:datasheet URL|file name)", where)[0]
    out = list(dict.fromkeys(out))
    return [g for i, g in enumerate(out) if sum(of(w) == of(g[1]) for _, w in out[:i]) < MAX_GUESSES]


def guessed(where):
    """Was this link built from a pattern (here or datasheet.MAKER_URLS), not given by anybody?"""
    return bool(GUESS.match(str(where or "")))


def names_whole(url, mpn):
    """Is a guessed link's file named for the whole part number (Molex's, Würth's one-part drawings), or for the JST
    series the part number states? Then a PDF with no readable text (a drawing, JST's garbled fonts) is still its own."""
    from urllib.parse import unquote, urlparse
    path = urlparse(str(url or ""))
    stem = re.sub(r"(?i)(?:_sd)?\.pdf$", "", unquote(path.path).rsplit("/", 1)[-1])
    key = lambda t: re.sub(r"[^A-Z0-9]", "", str(t).upper()).lstrip("0")
    s = re.split(r"[#/]", str(mpn or "").upper())[0]
    if (path.hostname or "").endswith("jst-mfg.com"):
        return stem in _jst(s)
    return bool(key(stem)) and key(stem) == key(s)


# what an ordering number adds to the number a sheet is headed by, that says nothing of the part: its reel, its plating (never J:
# Nexperia names the package with it, BAT54J is no BAT54)
_REEL = re.compile(r"(?:T\d|TR|R2|RL7?|R7|REEL7?|T[AC]|R|X|(?:7|13)F?|G|LF|PBF|E3|SN)*")
_REPLACES = re.compile(r"\b(?:replac\w*|supersed\w*|substitut\w*|successors?|alternatives?|equivalents?|instead of)\b(.*)", re.I)


def _own_words(text):
    """A page's text without its lines on the part it replaces ("Replaces PMV16XN"), and the next when the line ends
    before the number."""
    out, drop = [], False
    for line in (text or "").splitlines():
        m = _REPLACES.search(line)
        if not m and not drop:
            out.append(line)
        drop = bool(m) and not re.search(r"\d", m.group(1))
    return "\n".join(out)


def _printed(texts, mpn):
    """Is the part number itself printed, whole or without only its reel or plating code (PMV16XN for PMV16XNR)? Not
    the number of a relative in another package (MMBT2222A, for MMBT2222AWT1G)."""
    from .datasheet import _numeric_core
    main = re.sub(r",\s*(?:\d{3}|[A-Z][A-Z0-9(]{0,5}\)?)$", "", re.split(r"[#/]", str(mpn or "").strip().upper())[0])
    key = re.sub(r"[^A-Z0-9]", "", main)
    n = max(4, _numeric_core(main, key) or 0)
    words = (re.sub(r"[^A-Z0-9]", "", w) for t in texts
             for w in re.findall(r"[A-Z0-9]+(?:[-.\u2010-\u2212][A-Z0-9]+)*", t.upper()))
    coded = re.search(r",\s*\d{3}$", str(mpn or "").strip())      # the reel is said after the comma: a letter before it is the part's
    return any(len(w) >= n and key.startswith(w) and (w == key if coded else _REEL.fullmatch(key[len(w):])) for w in words)


def check(data, url, final, mpn, said):
    """A guessed link's PDF (final: the address it came from, after any redirect; said: datasheet.mentions_part of its
    first pages) is the part's own sheet, else DatasheetError. With no text to tell by, only when its file is named for
    the part (names_whole). A sheet that names the part only as the one it replaces is another's. One that prints
    only its family's number may be of its other packages: "doesn't mention", so it is read last, and flagged."""
    from . import datasheet as D, ds_route as DR
    whole, no = names_whole(final, mpn), D.DatasheetError(f"{url}: a guessed link, and its PDF does not name {mpn}")
    if said is None and whole:
        return
    if not said:
        raise no
    texts = [_own_words(t) for t in DR.page_texts(data) or []]
    if not D.mentions_part(texts[:D.MENTION_DEEP], mpn):
        raise no
    if not whole and not _printed(texts, mpn):
        raise D.DatasheetError(f"the PDF at {url} doesn't mention {mpn} itself, only its family (a guessed link)")
