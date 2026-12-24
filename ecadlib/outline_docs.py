"""Package drawings a datasheet keeps in a separate document.

Some family datasheets print no package drawing at all, only the drawing's document number: NXP's Kinetis sheets
("To find a package drawing, go to nxp.com and search for the drawing's document number": 80-pin LQFP 98ASS23174W),
Microchip's ("C04-..." in the Microchip Packaging Specification). refs() finds the numbers printed for THIS part's
package when the PDF has no drawing of it; Reader.job then gets each document (the [datasheet] folder first, as
<number>.pdf, then the maker's package-information link, with the same download ways as datasheets) and appends it
to the datasheet, so the page picker and the read see the drawing like any other page. The read's review names the
document."""
import io, re

from . import ds_route as DR

# (document number pattern, the maker whose links are tried, the word its line must have: Maxim's bare numbers are
# documents only as "Outline Number 21-0664" / "Land Pattern Number 90-0397", MAX22201's Package Information)
CODES = [(re.compile(r"(?<![A-Z0-9])(98A[A-Z]{2,3}\d{5}[A-Z])(\d)?(?![A-Z0-9])"), "nxp", None),   # 98ASS23174W(1)
         (re.compile(r"(?<![A-Z0-9])(C04-\d{3,5}[A-Z]?)(?![A-Z0-9])"), "microchip", None),       # C04-076
         (re.compile(r"(?<![A-Z0-9-])(21-\d{4,6}[A-Z]?)(?![A-Z0-9])"), "maxim", re.compile(r"OUTLINE")),
         (re.compile(r"(?<![A-Z0-9-])(90-\d{4,6}[A-Z]?)(?![A-Z0-9])"), "maxim", re.compile(r"LAND\s*PATTERN"))]
LINKS = {"nxp": ["https://www.nxp.com/docs/en/package-information/{code}.pdf"],
         "microchip": [],                                # versioned Packaging Specification: the folder or web search
         "maxim": {"21": ["https://pdfserv.maximintegrated.com/package_dwgs/{code}.PDF"],
                   "90": ["https://pdfserv.maximintegrated.com/land_patterns/{code}.PDF"]}}
# Analog Devices now keeps Maxim's outline documents in a folder per package family:
# analog.com/media/en/package-pcb-resources/package/pkg_pdf/soic/21-0111.pdf (tqfp/21-0087, sc70/21-0076, ...)
ADI_PKG = "https://www.analog.com/media/en/package-pcb-resources/package/pkg_pdf/{folder}/{code}.pdf"
ADI_FOLDERS = {"SO": ["soic"], "SOIC": ["soic"], "SSOP": ["ssop"], "QSOP": ["qsop"], "TSSOP": ["tssop"],
               "QFN": ["tqfn", "qfn"], "TQFN": ["tqfn"], "DFN": ["tdfn", "udfn"], "TDFN": ["tdfn"], "SC70": ["sc70"],
               "TQFP": ["tqfp"], "QFP": ["tqfp"], "UMAX": ["umax"], "SOT23": ["sot23", "sot"], "PDIP": ["pdip"], "DIP": ["pdip"]}
# ... and its land patterns (land-pattern/tqfn/90-0053.pdf, tdfn/90-100072.pdf); an SO's body width is in the folder's
# name (soicn/90-0096.pdf, soicw/90-0107.pdf), and the table does not say it: both are asked for
ADI_LAND = "https://www.analog.com/media/en/package-pcb-resources/land-pattern/{folder}/{code}.pdf"
ADI_LAND_FOLDERS = {"soic": ["soicn", "soicw"]}
# Maxim's package table rows: "16 SO W16#2 21-0042 90-0107" (pin count, family, package code, outline, land pattern)
# under a header "PACKAGE TYPE | PACKAGE CODE | OUTLINE NO. | LAND PATTERN NO."
MAXIM_ROW = re.compile(r"(?<![\w.-])(\d{1,3})\s+(SO|SOIC|SSOP|QSOP|TSSOP|PDIP|DIP|TQFN|QFN|TDFN|DFN|UMAX|µMAX|SOT23|SC70|"
                       r"TQFP|LQFP)(?:-EP)?(?![A-Z0-9])")
HEADER_BACK = 12          # lines above a table row its column header ("OUTLINE NO.") may be on
BACK = 3                # lines above a number its package name may be on (Maxim: name, package code, outline number)
MAX_DOCS = 2
CAPTION_ONLY = 400                                       # characters: a drawing page's caption, header and footer
# a page of little text captioned as a picture of a circuit board ("Figure 16. Printed Circuit Board for DFN Device",
# MC33063MNTXG) is no drawing of the package, unless it also says an outline, dimensions or a land
BOARD_PICTURE = re.compile(r"\b(?:printed\s+circuit|evaluation|demo(?:nstration)?)\s+boards?\b", re.I)
MAY_DRAW = re.compile(r"outline|dimension|mechanical|drawing|details|\bcase\b|\bland\b|footprint|\bpads?\b|\bmm\b|"
                      r"\binch(?:es)?\b|recommended|mounting|solder", re.I)


def _has_drawing(texts, rows):
    """Does the PDF itself hold a dimension table for this part's package (or one that names no other package)?"""
    for t, r in zip(texts, rows):
        t = DR.norm_text(t)
        if DR.TABLE["drawing"].search(t) and DR.DIM_SYMS.search(t) and not r["other"] and not r["toc"]:
            return True
    return False


def _board_picture(text):
    """Is this page only a picture of a circuit board (its caption says so and nothing on it names a drawing)?"""
    t = DR.norm_text(text).strip()
    return len(t) <= CAPTION_ONLY and bool(BOARD_PICTURE.search(t)) and not MAY_DRAW.search(t)


def drawing_missing(texts, part=None, package=None):
    """Does the PDF hold no drawing of this part's package (the case for a web search for the package document,
    Reader._package_search)? True only when it can be told from the text: no dimension table of this package (or one
    naming no other package), no page captioned as a drawing of it, and no image-only page past the first (an image
    can be the drawing: CY14U256LA-BA, IR4301, benchmark 2026-10-23). A PDF with no text layer: False."""
    if not texts or not any((t or "").strip() for t in texts):
        return False
    rows = DR.page_scores(texts, part, package)[0]
    if _has_drawing(texts, rows):
        return False
    if refs(texts, part, package):                    # it names the drawing's document instead of printing it
        return True
    for i, (t, r) in enumerate(zip(texts, rows)):
        if r["toc"] or r["noise"] or _board_picture(t):
            continue
        if r["blank"] and i > 0:
            return False
        # a page captioned as this package's drawing with little else on it: an image drawing. A line pointing to
        # another document on a page of text ("Package information: see the Packaging Specification") is not one
        if r["drawing"] and not r["other"] and len(DR.norm_text(t).strip()) <= CAPTION_ONLY:
            return False
    return True


def names_it(texts, part, codes=(), own=(), url=""):
    """Is a package document found by search about this part? It names the part (datasheet.mentions_part), one of
    the document numbers the datasheet gives, or this part's package (a package information document lists packages,
    not parts). A PDF whose text can't be read counts only when its link names the part (a drawing PDF named for it)."""
    from . import datasheet as D
    said = D.mentions_part(texts, part, whole=True)
    if said or names_mask_in(texts, part):
        return True
    flat = re.sub(r"[^A-Z0-9]", "", " ".join(t or "" for t in texts).upper())
    if any(re.sub(r"[^A-Z0-9]", "", c.upper()) in flat for c in codes if c):
        return True
    codes = mpn_package_codes(part, own)              # EPM1270M256's M256: a 256-ball FineLine BGA is not it
    # no code in the MPN: a ball grid drawing that prints another maker's code for this count (FTG256) is another
    # package (pitch, body). A maker's own outline codes (ADI RW-20, LTC G48, Intel F256 for an F17 part) are not
    # the code as a whole token of the text, longest form first: "17 x 17 mm 256-ball" holds no M256 (R-FX13-5)
    up = " ".join(DR.norm_text(t or "") for t in texts).upper()
    printed = any(_token(c).search(up) for c in sorted(codes, key=len, reverse=True)) if codes \
        else not foreign_codes(texts, part, own)
    if printed and _same_package(own, set().union(*(DR.package_tokens(DR.norm_text(t or "")) for t in texts))):
        return True
    key = re.sub(r"[^A-Z0-9]", "", str(part or "").upper())
    return said is None and len(key) >= 4 and key in re.sub(r"[^A-Z0-9]", "", str(url).upper())


# ---------------------------------------------------------------- a searched drawing must be this part's body (R-FX19-1)
# A family and a pin count do not make a package: a QFP100 is 14 x 14 / 0.5 mm or 14 x 20 / 0.65 mm, a TSSOP28 4.4 or
# 6.1 mm wide. What the part's own datasheet prints for its package (body size, pitch, an outline code such as NXP's
# SOT407-1) is what a drawing found by web search, and the read built from it, must match.
_SIZE = re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d{1,2})?)\s?(?:mm)?\s?[x×]\s?(\d{1,2}(?:\.\d{1,2})?)"
                   r"(?:\s?(?:mm)?\s?[x×]\s?\d{1,2}(?:\.\d{1,2})?)?\s?mm\b", re.I)
_PITCH = re.compile(r"(?<![\d.])(\d?\.\d{1,3})\s?(?:mm)?\s?(?:(?:lead|ball|pin|terminal)s?\s)?pitch\b|"
                    r"\bpitch\s?(?:of\s|=\s?|:\s?)?(\d?\.\d{1,3})\s?mm\b", re.I)
_OUTLINE = re.compile(r"(?<![A-Z0-9])(SOT\d{3,4}-\d{1,2})(?![0-9])")     # NXP / Nexperia outline versions
_FAM_PAREN = re.compile(r"(?<![A-Z0-9])([A-Z]{2,7})\s?\((\d{1,4})\)")      # TI's "TSSOP (20)": TSSOP20


def _pkg_toks(ln):
    """The packages a line names, an outline code (SOT407-1) not one of them and TI's "TSSOP (20)" as TSSOP20."""
    up = _FAM_PAREN.sub(r"\1\2", _OUTLINE.sub(" ", DR.norm_text(ln).upper()))
    return DR.package_tokens(up)


def _facts_of(lines):
    bodies, pitches, outlines = set(), set(), set()
    for ln in lines:
        for m in _SIZE.finditer(ln):
            a, b = sorted((float(m.group(1)), float(m.group(2))))
            if a > 0:
                bodies.add((a, b))
        for m in _PITCH.finditer(ln):
            v = float(m.group(1) or m.group(2))
            if 0.1 <= v <= 5.08:
                pitches.add(v)
        outlines |= set(_OUTLINE.findall(ln.upper()))
    return {"bodies": sorted([list(b) for b in bodies]), "pitches": sorted(pitches), "outlines": sorted(outlines)}


def printed_body(texts, part=None, own=()):
    """What a PDF prints for this part's package (own: its package tokens, QFP100): {"bodies": [[short, long] mm],
    "pitches": [mm], "outlines": [SOT407-1]}, from the lines that name this package (or the part) and no other
    package, and the line after such a line when it names no package (a wrapped ordering row). Empty lists: nothing
    printed. "LPC1768FBD100 LQFP100 ... body 14 x 14 x 1.4 mm SOT407-1" -> [[14, 14]], [], [SOT407-1]."""
    key = re.sub(r"[^A-Z0-9]", "", re.split(r"[#/]", str(part or "").upper())[0])
    out = []
    for t in texts or ():
        lines = DR.norm_text(t or "").splitlines()
        for k, ln in enumerate(lines):
            toks = _pkg_toks(ln)
            named = len(key) >= 4 and key in re.sub(r"[^A-Z0-9]", "", ln.upper())
            if toks:
                if not own or not all(_same_package(own, {x}) for x in toks):
                    continue                          # another package (or one of several) on this line
            elif not named:
                continue
            out.append(ln)
            if k + 1 < len(lines) and not _pkg_toks(lines[k + 1]):
                out.append(lines[k + 1])
    return _facts_of(out)


def _near(a, b, rel=0.05, ab=0.2):
    return abs(a - b) <= max(ab, rel * max(a, b))


def _body_in(body, bodies):
    return any(_near(body[0], o[0]) and _near(body[1], o[1]) for o in bodies)


def body_mismatch(found, facts):
    """Why a package document's printed body (printed_body of it) is not the one the part's datasheet prints (facts),
    or None: a different outline code, no printed body size or pitch among the datasheet's."""
    if not facts:
        return None
    if facts["outlines"] and found["outlines"] and not set(facts["outlines"]) & set(found["outlines"]):
        return f"it prints outline {', '.join(found['outlines'])}, the datasheet {', '.join(facts['outlines'])}"
    if facts["bodies"] and found["bodies"] and not any(_body_in(b, facts["bodies"]) for b in found["bodies"]):
        return (f"it prints body {' / '.join(f'{a:g} x {b:g} mm' for a, b in found['bodies'])}, the datasheet "
                f"{' / '.join(f'{a:g} x {b:g} mm' for a, b in facts['bodies'])}")
    if facts["pitches"] and found["pitches"] and not any(abs(p - q) <= 0.01 for p in found["pitches"]
                                                         for q in facts["pitches"]):
        return (f"it prints pitch {' / '.join(f'{p:g}' for p in found['pitches'])} mm, the datasheet "
                f"{' / '.join(f'{p:g}' for p in facts['pitches'])} mm")
    return None


def body_tied(found, facts):
    """Does a package document print something of this part's own body (the datasheet's outline code, a body size
    it prints, or its pitch when it prints no body)?"""
    if not facts:
        return False
    if set(facts["outlines"]) & set(found["outlines"]):
        return True
    if facts["bodies"]:
        return any(_body_in(b, facts["bodies"]) for b in found["bodies"])
    return any(abs(p - q) <= 0.01 for p in found["pitches"] for q in facts["pitches"])


def outline_named(own):
    """Is this part's package an outline whose name is its body (DO-34, SOT-223, TO-220, SOD-123: the number names
    the outline, not a pin count)? Then a document of that outline is of this body, whatever else it prints."""
    return bool(own) and all(t in DR.OUTLINE_FAMS or re.sub(r"\d+$", "", t) in DR.OUTLINE_FAMS and re.search(r"\d$", t)
                             for t in own)


def has_facts(facts):
    return bool(facts and (facts.get("bodies") or facts.get("pitches") or facts.get("outlines")))


def read_mismatch(crit, facts):
    """Why a read (crosscheck.critical of its spec) is not the body or pitch the part's datasheet prints, or None."""
    if not has_facts(facts):
        return None

    def nom(v):                                       # crosscheck.critical gives (min, nom, max)
        if isinstance(v, (list, tuple)):
            got = [x for x in v if isinstance(x, (int, float))]
            v = v[1] if len(v) == 3 and isinstance(v[1], (int, float)) else (sum(got) / len(got) if got else None)
        return v
    bl, bw = nom(crit.get("body_length")), nom(crit.get("body_width"))
    if facts["bodies"] and isinstance(bl, (int, float)) and isinstance(bw, (int, float)) and bl > 0 and bw > 0 \
            and not _body_in(sorted((bl, bw)), facts["bodies"]):
        return (f"the read's body {bl:g} x {bw:g} mm is not the datasheet's "
                f"{' / '.join(f'{a:g} x {b:g} mm' for a, b in facts['bodies'])}")
    p = nom(crit.get("pitch"))
    if facts["pitches"] and isinstance(p, (int, float)) and p > 0 and not any(abs(p - q) <= 0.01 for q in facts["pitches"]):
        return f"the read's pitch {p:g} mm is not the datasheet's {' / '.join(f'{q:g}' for q in facts['pitches'])} mm"
    return None


def _token(code):
    """A package code as a whole token (FG484, FG-484), never inside another word or number (MM256, LEAD100)."""
    m = re.fullmatch(r"([A-Z]+)(\d+)", code)
    body = f"{m.group(1)}-?{m.group(2)}" if m else re.escape(code)
    return re.compile(rf"(?<![A-Z0-9]){body}(?!\d)")


def _counts(own):
    return {m.group() for t in own or () for m in [re.search(r"\d+$", t)] if m
            and re.sub(r"\d+$", "", t) not in DR.OUTLINE_FAMS}   # SOT23's 23 names the outline, not 23 pins


def mpn_package_codes(part, own=()):
    """Every form of the package code in an MPN whose number is this part's pin or ball count (own: BGA256 ...), the
    first the one mpn_package_code gives; [] when there is none. The code may carry an ordering tail after it (speed
    grade, temperature, lead-free, packing: EPM1270M256C5N, ICE40HX8K-BG121TR, LCMXO2-1200HC-4MG132C).
    - a later segment that starts with the code (1 to 4 letters), after a speed grade of up to 2 digits: BG121TR ->
      BG121, 4MG132C -> MG132, 10VQG64C -> VQG64, 1SBVA484E -> SBVA484;
    - in the first segment, a code after the part's own letters and number (EPM1270 | M256, 10M08SC | M153): which of
      the letters before the count are the code's is not known (10M08SC + M153), so each ending of them (up to 3) is
      a form, the shortest first. A number that only follows digits is the part number itself: 74HC14 is the 14th
      74HC logic part, and so is it after a maker's prefix (SN74HC14N, MC74HC14ADR2G). A code in the first segment is
      read for a ball / land grid only, with an ordering tail after it or not (MSP430G2553IPW20R and MSP430G2553IPW20
      are no W20, LPC1768FBD100 no D100: a leaded package's family and count are enough, R-FX16-4). The count is the
      number as printed: AT24C08's "08" is no 8."""
    counts = _counts(own)
    if not counts:
        return []
    segs = [x for x in re.split(r"[-_/#\s]+", str(part or "").strip().upper()) if x]
    for i, seg in reversed(list(enumerate(segs))):
        if i:
            m = re.match(r"\d{0,2}([A-Z]{1,4})(\d{2,4})(?!\d)", seg)     # 10VQG64C, 1SBVA484E (R-FX13-4)
            if m and m.group(2) in counts:
                return [m.group(1) + m.group(2)]
            continue
        grid = any(re.sub(r"\d+$", "", t) in ARRAYS for t in own or ())
        for m in re.finditer(r"([A-Z]+)(\d{2,4})(?!\d)", seg):
            before = seg[:m.start()]
            if re.search(r"(?:^|[A-Z])[57]4$", before):      # SN74HC14N, MC74HC14ADR2G: a 74 logic part number
                continue
            if not grid:                                  # ball / land grids only (MSP430G2553IPW20(R): TI's PW +
                continue                                  # pin count, R-FX13-5, R-FX16-4)
            if m.group(2) in counts and re.search(r"[A-Z]\d", before):
                run = m.group(1)[-3:]
                return [run[-k:] + m.group(2) for k in range(1, len(run) + 1)]
    return []


def mpn_package_code(part, own=()):
    """The package code in an MPN, when its number is this part's pin or ball count (own: BGA256 and so on):
    EPM1270M256C5N -> M256, M2GL090T-FG484 -> FG484, ICE40HX8K-BG121TR -> BG121; else None (GBU4A, LM358DR). A package
    document found by search must print it: a family and count alone matched a 1.0 mm FineLine BGA-256 for the 0.5 mm
    Micro FineLine M256, and a generic BGA layout note for BG121 (live benchmark 2026-10-24). mpn_package_codes."""
    codes = mpn_package_codes(part, own)
    return codes[0] if codes else None


def other_codes(texts, own=()):
    """Package codes a document prints for this part's count that name no package family ds_route knows (FTG256,
    FG256, M256 for a BGA256): another maker's own package code, which a part with no code of its own can't be told
    apart from. A family's own names (BGA-256, FBGA256, SOIC-14 for SO14) are not one."""
    counts = _counts(own)
    if not counts:
        return set()
    up = " ".join(DR.norm_text(t or "") for t in texts).upper()
    return {m.group(1) + m.group(2) for m in re.finditer(r"(?<![A-Z0-9])([A-Z]{1,6})-?(\d{2,4})(?![0-9])", up)
            if m.group(2) in counts and not DR.package_tokens(m.group(1) + m.group(2))}


ARRAYS = {"BGA", "LGA", "CSP"}                           # one count, many pitches and bodies: the code tells them apart
JEDEC = re.compile(r"(?<![A-Z0-9])[A-Z]-P[A-Z]{2,5}-[A-Z]\d{1,4}(?![A-Z0-9])")   # TI's R-PDSO-G14: the generic outline


def foreign_codes(texts, part, own=()):
    """other_codes that clearly name another maker's package, for a part number with no package code of its own:
    only for a ball / land grid (BGA, LGA, CSP), where one count comes in many pitches and bodies, and only a code
    whose letters the part number does not carry (Intel's F256 for EP4CE22F17C8N's F17, ADI's CC-14 for ADXL345BCCZ
    are the part's own maker's). One letter is the part's only right before a one- or two-digit number in it (Intel's
    F + body size: F17, BF14), never a letter before the device number (TMS320F28377's F: another maker's F337 is not
    its ZWT, R-FX16-4). A leaded package's family and count are enough: ADI RW-20, LTC G48, TI R-PDSO-G14
    name the right SOIC / SSOP (R-FX13-4)."""
    if not any(re.sub(r"\d+$", "", t) in ARRAYS for t in own or ()):
        return set()
    texts = [JEDEC.sub(" ", DR.norm_text(t or "").upper()) for t in texts]
    up = str(part or "").upper()
    runs = re.findall(r"[A-Z]+", up)
    def ours(code):
        letters = re.sub(r"\d+$", "", code)
        if len(letters) == 1:
            return bool(re.search(rf"{letters}\d{{1,2}}(?!\d)", up))
        return any(letters in r for r in runs)
    return {c for c in other_codes(texts, own) if not ours(c)}


def _same_package(own, toks):
    """This part's package by family and count (BGA484), never by family alone: a drawing of another BGA is not it.
    A part whose package is known only as a family (no count) matches that family."""
    counted = {t for t in own if re.search(r"\d$", t)}
    return bool(counted & toks) if counted else bool(own) and DR._tok_match(own, toks)


def refs(texts, part=None, package=None):
    """[(document number, maker, 1-based page)] the PDF prints for this part's package, when it has no drawing of
    it. A number counts only on a line (or the line before it) that names this package: a list of every package's
    document numbers gives this one's only."""
    if not texts or not any(rx.search(DR.norm_text(t).upper()) for t in texts for rx, _, _ in CODES):
        return []
    rows, own, _, _ = DR.page_scores(texts, part, package)
    if not own or _has_drawing(texts, rows):
        return []
    out, seen, table = [], set(), []
    pins = _pin_count(package, own)
    for i, t in enumerate(texts):
        lines = DR.norm_text(t).upper().splitlines()
        for k, ln in enumerate(lines):
            row = MAXIM_ROW.search(ln)
            if row and (pins is None or int(row.group(1)) != pins):
                row = None if pins is None or not MAXIM_ROW.search(ln) else "other"
            if row == "other":                        # a table row of another pin count: not this part's
                continue
            for rx, maker, need in CODES:
                if need is not None and not need.search(ln) and not (   # a table row: the column header above
                        row and any(need.search(h) for h in lines[max(0, k - HEADER_BACK):k])):
                    continue
                for m in rx.finditer(ln):
                    before = ln[:m.start()]
                    # the nearest package name above: each block of a list owns the numbers under its name
                    toks = DR.package_tokens(before) or DR.package_tokens(ln) or \
                        (DR.package_tokens(f"{row.group(2)}-{row.group(1)}") if row and row.start() < m.start() else set()) or \
                        next((t for t in map(DR.package_tokens, lines[max(0, k - BACK):k][::-1]) if t), set())
                    if toks and DR._tok_match(own, toks) and m.group(1) not in seen:
                        seen.add(m.group(1))
                        if row and row.start() < m.start() and not (DR.package_tokens(before) or DR.package_tokens(ln)):
                            table.append((ln, (m.group(1), maker, i + 1)))     # read off a package table row
                        else:
                            out.append((m.group(1), maker, i + 1))
    if table:
        lines = {ln for ln, _ in table}
        if len(lines) > 1:                            # two rows of this family and pin count (8 SO S8+2 / W8+...): the
            code = _ordered_code(texts, part, lines)  # one whose package code the part's ordering line prints
            table = [x for x in table if x[0] == code] if code else []
        out += [ref for _, ref in table]
    return out[:MAX_DOCS]


def _pin_count(package, own):
    """The part's pin count from its package text ('16-SOIC (0.295\", 7.50mm Width)' -> 16) or its tokens (SO16)."""
    m = re.match(r"\s*(\d{1,3})-", str(package or ""))
    if m:
        return int(m.group(1))
    nums = {int(re.search(r"(\d+)$", t).group(1)) for t in own or () if re.search(r"\d$", t)}
    return nums.pop() if len(nums) == 1 else None


def _ordered_code(texts, part, lines):
    """Of several table rows, the one whose package code (W16#2, S16+1) the part's own ordering line prints."""
    key = re.sub(r"[^A-Z0-9]", "", re.split(r"[#+/]", str(part or "").upper())[0])
    said = [ln for t in texts for ln in DR.norm_text(t or "").upper().splitlines()
            if len(key) >= 4 and key in re.sub(r"[^A-Z0-9]", "", ln) and ln not in lines]
    hits = []
    for ln in lines:
        code = (ln.split()[2:3] or [""])[0]           # '16 SO W16#2 21-0042 90-0107': W16#2
        base = re.sub(r"[#+-]\d*$", "", code)
        if base and any(re.search(rf"(?<![A-Z0-9]){re.escape(base)}(?![A-Z0-9])", s) for s in said):
            hits.append(ln)
    return hits[0] if len(hits) == 1 else None


def links(code, maker, texts=()):
    """The links to try for a document number; texts: the datasheet's pages, whose package table row with the number
    names the family folder Analog Devices keeps Maxim's outline documents in."""
    urls = LINKS.get(maker, [])
    if isinstance(urls, dict):                        # Maxim: outline (21-) and land pattern (90-) documents
        urls = urls.get(code.split("-")[0], [])
    out = [u.format(code=code) for u in urls]
    if maker == "maxim" and code.startswith("21-"):
        for folder in families(texts, code):
            out.append(ADI_PKG.format(folder=folder, code=code))
    if maker == "maxim" and code.startswith("90-"):
        for folder in families(texts, code):
            out += [ADI_LAND.format(folder=f, code=code) for f in ADI_LAND_FOLDERS.get(folder, [folder])]
    return out


def families(texts, code):
    """ADI's folders for the package family on the line that prints this document number ('16 SO ... 21-0042' -> soic)."""
    out = []
    for t in texts or ():
        for ln in DR.norm_text(t or "").upper().splitlines():
            if code.upper() not in ln:
                continue
            row = MAXIM_ROW.search(ln)
            fams = [row.group(2).replace("µ", "U")] if row else [re.sub(r"\d+$", "", x) for x in DR.package_tokens(ln)]
            for f in fams:
                for folder in ADI_FOLDERS.get(f, []):
                    if folder not in out:
                        out.append(folder)
    return out[:3]


def append(data, extra):
    """The datasheet's PDF with the outline documents' pages after its own -> bytes, or None when pypdf can't."""
    try:
        import pypdf
        w = pypdf.PdfWriter()
        for b in (data, *extra):
            w.append(pypdf.PdfReader(io.BytesIO(b)), import_outline=False)
        buf = io.BytesIO()
        w.write(buf)
        return buf.getvalue()
    except Exception:
        return None


# ---------------------------------------------------------------- a series drawing named by a mask (Samtec's footprint)
# A connector maker's land drawing is often one document for a whole series, named by the part number with its
# variable fields masked: "FTSH-1XX-XX-XXX-DV-XXX" covers FTSH-105-01-F-DV-K. The part is that series when every
# fixed character of the mask is the part's own, token by token; a mask that fixes only the series name (or fixes
# a field the part does not have) is not a match. Nothing but the part's own number and these masks counts.
_MASK_TOK = re.compile(r"[0-9]*X+[0-9X]*")                 # a masked field: digits and X, at least one X
_DOC_WORDS = {"FOOTPRINT", "FOOTPRNT", "MKT", "PRINT", "PRINTS", "DRAWING", "DRAWINGS", "DWG", "LAYOUT", "LAND", "PATTERN",
              "PCB", "PDF", "REV", "STENCIL", "RECOMMENDED"}


def mask_fits(mask, part):
    """Does a masked part number (tokens, upper case: FTSH 1XX XX XXX DV XXX) cover this part (tokens: FTSH 105 01 F DV K)?
    The first token (the series) is the part's own exactly; a masked field (digits and X) may stand for any field of
    the part; every other token equals the part's; the part has no token the mask lacks; and at least two tokens of
    the mask carry something fixed, so the series name alone is never a match. Trailing masked fields of the mask the
    part has no field for (options the part does not use) are allowed."""
    if len(mask) < 2 or not part or mask[0] != part[0] or len(part) > len(mask):
        return False
    fixed = 0
    for i, m in enumerate(mask):
        masked = i > 0 and _MASK_TOK.fullmatch(m) is not None
        if i >= len(part):
            if not masked or set(m) != {"X"}:
                return False
            continue
        if masked:
            if not m.strip("X") and len(m) < len(part[i]):
                return False                          # "X" stands for no more than one character
            if m.strip("X"):                          # "1XX": the digits are fixed, the length is the part's
                if len(m) != len(part[i]) or any(a != "X" and a != b for a, b in zip(m, part[i])):
                    return False
                fixed += 1
        elif m != part[i]:
            return False
        else:
            fixed += 1
    # something fixed after the series and its digits must be a letter field (Samtec's -DV: a mask hiding every option
    # would cover the -DH sibling's land too)
    return fixed >= 2 and any(m.isalpha() and not _MASK_TOK.fullmatch(m) for m in mask[1:])


def _toks(text):
    return [t for t in re.split(r"[^A-Z0-9]+", str(text or "").upper()) if t]


def names_mask(text, part):
    """Does a name or line of text print a masked number of this part's series (mask_fits)? In a file name the words
    around it (footprint, mkt, a revision) are dropped: ftsh-1xx-xx-xxx-dv-xxx-footprint.pdf."""
    ptoks = _toks(re.split(r"[#/]", str(part or ""))[0])
    toks = _toks(text)
    if len(ptoks) < 3 or not toks:
        return False
    for i, t in enumerate(toks):
        if t != ptoks[0]:
            continue
        run = []
        for u in toks[i:]:
            if u in _DOC_WORDS or not re.fullmatch(r"[A-Z0-9]+", u):
                break
            run.append(u)
        if any(_MASK_TOK.fullmatch(u) for u in run[1:]) and mask_fits(run, ptoks):
            return True
    return False


MASK_TITLE = re.compile(r"\b(?:LAYOUT|LAND|FOOTPRINT|PATTERN)\b[^.]{0,40}\bFOR\b|\bFOR\b[^.]{0,20}$|^[^.]{0,40}\b(?:LAYOUT|FOOTPRINT|LAND PATTERN)\b")
MASK_NOT_TITLE = re.compile(r"\b(?:MATES?|MATING|EXCEPT|NOT|WITH|AND|OR)\b")


def names_mask_in(texts, part):
    """Does a document print a masked number of this part's series (RECOMMENDED PCB LAYOUT FOR FTSH-1XX-XX-XXX-DV-XXX)
    on a line of its own text?"""
    for t in texts or ():
        for ln in DR.norm_text(t or "").upper().splitlines():
            if len(ln) > 300 or MASK_NOT_TITLE.search(ln) or not MASK_TITLE.search(ln):
                continue                              # a title line ("LAYOUT FOR <mask>"), not a mention of the series
            for m in re.finditer(r"(?<![A-Z0-9-])[A-Z0-9]+(?:-[A-Z0-9]+){2,12}(?![A-Z0-9-])", ln):
                if "X" in m.group() and names_mask(m.group(), part):
                    return True
    return False


# ---------------------------------------------------------------- a sentence sending the reader elsewhere for the land
LAND_WORDS = re.compile(r"\b(?:land\s+(?:size|pattern|guideline)s?|footprint|pcb\s+layout|pad\s+layout|mounting\s+pads?)\b",
                        re.I)
_SENT = re.compile(r"[^.;]*[.;]|[^.;]+$")
_HERE = re.compile(r"\b(?:below|above|following|next\s+page|this\s+page|fig(?:ure)?\.?\s*\d|table\s*\d)", re.I)  # same page


def land_pointers(texts):
    """[(page, sentence)] where the datasheet sends the reader elsewhere for the land (DR.LAND_POINTER beside a land
    word), the sentence joined over line breaks: "Recommended land size, soldering by reflow are given in page 18, 19."
    A sentence that itself prints dimensions is not a pointer (DR.prints_land says so of the page)."""
    out = []
    for i, t in enumerate(texts or (), 1):
        flat = re.sub(r"\s+", " ", re.sub(r"(?i)\b(fig|no|pp?)\.", r"\1", DR.norm_text(t or "")))
        for m in _SENT.finditer(flat):
            s = m.group().strip()
            if LAND_WORDS.search(s) and DR.LAND_POINTER.search(s) and not _HERE.search(s) and len(s) <= 240 and \
                    len(DR.DIM_NUM.findall(s)) < 2:
                out.append((i, s))
    return out[:3]


def land_unprinted(texts):
    """True when the PDF's text can be read and no page of it prints a land (ds_route.prints_land)."""
    if not texts or not any((t or "").strip() for t in texts):
        return False
    return not any(DR.prints_land(t) for t in texts)


# ---------------------------------------------------------------- the drawing a maker's product page lists (no search)
# A connector maker's datasheet can be a product sheet with photos only, its drawing a PDF of its own that the product
# page lists beside it (Neutrik, benchmark 2026-12-08: the page of NC3FBH2-DA links "st-nc3fbh2-da.PDF",
# "NC3FBH2-DA-3.pdf" or "Drawing-NC3FBH2-DA.pdf" next to its 3D model, certificates, manuals and a catalogue section)
PAGE_DRAWING = re.compile(r"(?i)drawing|dimension|outline|mechanical|pcb|layout|footprint|(?<![a-z0-9])st[-_ ]")
PAGE_OTHER = re.compile(r"(?i)(?<![a-z0-9])3d|(?<![a-z])step(?![a-z])|\bstp\b|\biges?\b|certific|declaration|"
                        r"conformit|rohs|(?<![a-z])reach(?![a-z])|manual|guide|catalog|brochure|flyer|"
                        r"(?<!cross-)(?<!cross_)(?<!cross )(?<!cross)section|circuit|notice|\bpcn\b|warranty|"
                        r"instruction|(?<![a-z])press(?![a-z])|news|price|packing|label|(?<![a-z])order")
PAGE_LAND = re.compile(r"(?i)land|footprint|layout|pad[-_ ]?pattern|\\bpcb\\b")
MAX_PAGE_DRAWINGS = 2
MAX_PAGE_HTML = 4_000_000          # characters of a product page read for its links (a real page is well under 1 MB)
# what may follow the part number in a drawing's file name: a number (a sheet or revision), a revision, or a drawing
# word. Anything else names another part ("st-nc3fbh2-da.PDF" is NC3FBH2-DA's drawing, never NC3FBH2's)
_NAME_TAIL = re.compile(r"\d+|REV[A-Z0-9]*|V\d+|PDF|DRAWINGS?|DWG|DIMS?|DIMENSION(?:S|AL)?|OUTLINES?|MECH(?:ANICAL)?|PCB|"
                        r"LAYOUT|FOOTPRINT|LAND(?:PATTERN)?|PATTERN|PACKAGE|PKG")


def names_part(text, key, name=False):
    """Does text name the part (key: its letters and digits, upper case) as a whole? Its letters and digits make up a
    run of whole tokens, and what follows the run is a number, a revision or a drawing word (_NAME_TAIL): in a file
    name (name=True) everything after it, in a link's text only what is joined to it by - _ . or / ("NC3FBH2-DA
    drawing" names NC3FBH2-DA, not NC3FBH2)."""
    up = str(text or "").upper()
    toks = [(m.group(), m.start(), m.end()) for m in re.finditer(r"[A-Z0-9]+", up)]
    for i in range(len(toks)):
        got, j = "", i
        while j < len(toks) and len(got) < len(key):
            got, j = got + toks[j][0], j + 1
        if got != key:
            continue
        k = j
        while k < len(toks) and (name or up[toks[k - 1][2]:toks[k][1]] in ("-", "_", ".", "/")):
            if not _NAME_TAIL.fullmatch(toks[k][0]):
                break
            k += 1
        else:
            return True
    return False


class _Links:
    """A page's links (<a href>) with their text and title / aria-label / download words, read once front to back
    (html.parser: a page whose links are never closed is not scanned again from each one)."""

    def __init__(self, text):
        from html.parser import HTMLParser
        self.links, self._open = [], None
        outer = self

        class P(HTMLParser):
            def handle_starttag(self, tag, attrs):
                if tag == "a":
                    outer._close()
                    outer._open = (dict((k.lower(), v or "") for k, v in attrs), [])

            def handle_endtag(self, tag):
                if tag == "a":
                    outer._close()

            def handle_data(self, data):
                if outer._open is not None and sum(map(len, outer._open[1])) < 2000:
                    outer._open[1].append(data)

        p = P(convert_charrefs=True)
        try:
            p.feed(text)
            p.close()
        except Exception:                             # noqa: BLE001 -- what was read before a parse error is kept
            pass
        self._close()

    def _close(self):
        if self._open is not None:
            a, words = self._open
            self.links.append((a.get("href") or "", " ".join(words + [a.get(k) or "" for k in ("title", "aria-label",
                                                                                                  "download")])))
            self._open = None


def page_drawings(html, base, part, have=(), hosts=(), land_only=False):
    """The PDFs a maker's product page (html, served from base) links to that can be the part's own drawing, best
    first: on the page's own host (base's, or one of hosts: where the BOM's link pointed; a leading "www." aside), the
    whole part number in the file name or the link's text (names_part: a sibling's drawing is not the part's), never
    the datasheet itself (have: its links) and never a 3D model, certificate, manual, catalogue, notice or packing
    document; those whose name or text says drawing (or Neutrik's "st-") first, then those named for the part in the
    file name. At most MAX_PAGE_DRAWINGS."""
    from urllib.parse import unquote, urljoin, urlparse
    text = html.decode("utf-8", "replace") if isinstance(html, bytes) else str(html or "")
    key = re.sub(r"[^A-Z0-9]", "", re.split(r"[#/]", str(part or "").strip().upper())[0])
    flat = lambda t: re.sub(r"[^A-Z0-9]", "", str(t or "").upper())

    def host(u):
        try:
            h = (urlparse(u).hostname or "").lower().rstrip(".")
        except ValueError:
            return ""
        return h[4:] if h.startswith("www.") else h
    own = {h for h in map(host, (base, *hosts)) if h}
    if len(key) < 4 or not own:
        return []
    seen = {flat(h) for h in have if h}
    found = []
    for href, said in _Links(text[:MAX_PAGE_HTML]).links:
        try:                                          # a malformed link ("http://[::1/...") is skipped, not a crash
            url = urljoin(base, href.split("#", 1)[0].strip())
            path, scheme = urlparse(url).path, urlparse(url).scheme.lower()
        except ValueError:
            continue
        if scheme not in ("http", "https") or not re.search(r"\.pdf$", path, re.I) or host(url) not in own or \
                flat(url) in seen:
            continue
        name = unquote(path.rsplit("/", 1)[-1])
        stem = re.sub(r"(?i)\.pdf$", "", name)
        by_name = names_part(stem, key, name=True) or names_mask(stem, part)
        if not (by_name or names_part(said, key) or names_mask(said, part)) or PAGE_OTHER.search(name) or \
                PAGE_OTHER.search(said):
            continue
        if land_only and not PAGE_LAND.search(name + " " + said):
            continue                                  # the sheet has its drawing: only a land document is wanted
        found.append((url, not (PAGE_DRAWING.search(name) or PAGE_DRAWING.search(said)), not by_name))
        seen.add(flat(url))
    return [u for u, *_ in sorted(found, key=lambda f: f[1:])][:MAX_PAGE_DRAWINGS]
