"""Which of a page's pinout drawings is this part's, told by the drawings' own captions (diagnosis of the held parts,
2026-12-23: LT1761-BYP / -SD / -X side by side, MCP41X1 beside MCP41X2, MIC20X7/20X8 over MIC20X9 over MIC2009A). Without
it a sister's drawing on the page is a second pinout nobody can choose between, and the part is held.

own_drawing(data, page, part, packages, n, texts) -> Own or None. Everything has to fit, or nothing is chosen:
  - every numbered outline of the page stands under a caption (or every one over a caption: one of the two layouts, never
    both), and every caption has an outline; only this part's own heading over the whole page has none;
  - exactly one caption fits the part's number (fits()): an X is one digit of it, and '-X' a voltage; the others are
    positively other devices' (an X that would stand for a letter refuses the page);
  - what the part's number says after the caption's name is no variant of its own (variant()): the PDF prints the device
    by that name and no longer one that the part's number also begins with (MIC2009A for MIC2009AYM6 under 'MIC20X9');
    What follows its hyphen is a reel, a printed voltage or a defined grade (_suffix_told), or the caption prints it too, and so is
    what follows a package's code ('103E/SN-R'); no piece of it stands beside the words for a reversed pinout (turned_suffix);
  - no other device's name stands as near to the outline as its caption does, in whatever kind of line (a range of
    devices, a sentence): a caption that names_of() cannot read is so no hole;
  - of the caption's outlines exactly one has this part's number of pins and its package printed at it.
The names are then placed by their printed numbers in that drawing alone (words(): the page without what stands at the
sisters' outlines), by pin_drawing.placed_names, which every drawing passes. Text layer only: a scan's is no proof (pin_sources.scanned)."""
import re
from collections import namedtuple

Own = namedtuple("Own", "page caption box words")

_NAME = re.compile(r"\d{0,2}[A-Z]{1,6}\d[A-Z0-9]*(?:-[A-Z0-9]+(?:\.[A-Z0-9]+)?)?")
_WORD = re.compile(r"\(?[A-Z][A-Za-z]*\)?|\(?\d{1,3}-(?:Pin|Lead|PIN|LEAD)\)?|and|or|&")
_VOLTS = re.compile(r"\d{1,2}(?:\.\d{1,2})?")
_HYPHENS = re.compile("[\u2010-\u2015\u2212\ufe58\ufe63\uff0d\u00ad\ufffe\x02]")      # (pdfium: a hyphen at a line's end)
LEVEL = 6.0                  # pt: captions this near in height stand in one row


def page_texts(data):
    """Every page's text as pdfium gives it, the first PD.LOOK_IN pages ([]: unreadable). Not pypdf's: it prints a
    kerned number with a space in it ('L T1761ES5-3.3', every Linear Technology sheet)."""
    from .pin_drawing import LOOK_IN
    try:
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(data)
        return [_HYPHENS.sub("-", doc[i].get_textpage().get_text_range()) for i in range(min(len(doc), LOOK_IN))]
    except Exception:
        return []


def names_of(text, part="", labels=()):
    """The device names a caption prints ('MIC20X7/20X8 Family' -> MIC20X7, MIC20X8); [] when the line is none (a
    sentence, a pin's label, a package)."""
    from . import pin_drawing as PD
    text = re.sub(r"\s+(?=[-.])", "", " ".join(_HYPHENS.sub("-", str(text or "")).split()))
    text = re.sub(PD._NUMBERED, "", text, flags=re.I)
    text = re.sub(r"(?<=[A-Z0-9])x+(?![a-z])", lambda m: m.group().upper(), text)
    head = re.match(r"[A-Z0-9][A-Z0-9.\-]*(?:(?:/|, ?| and | & )[A-Z0-9][A-Z0-9.\-]*)*", text)
    if not head or not _NAME.match(text) or "#" in text or not re.match(r"[\s(]|$", text[head.end():]):
        return []
    items, out = re.split(r"/|, ?| and | & ", head.group()), []
    for it in items:
        if out and re.fullmatch(r"\d[\dX]*[A-Z]?", it) and len(it) < len(out[0]):    # 'MIC20X7/20X8': the end of the first
            it = out[0][:len(out[0]) - len(it)] + it
        if not _NAME.fullmatch(it) or not _devices(it, part, labels):
            return []
        out.append(it)
    rest = text[head.end():].split()
    return out if len(rest) <= 6 and all(_WORD.fullmatch(w) for w in rest) else []


def _number(part):
    """'LT1761ES5-3.3#TRMPBF' -> ('LT1761ES5', '3.3')."""
    main = re.split(r"[#/, ]", _HYPHENS.sub("-", str(part or "")).strip().upper())[0]
    core, _, suffix = main.partition("-")
    return core, suffix


def _core(name, part):
    """The letters and digits of the part's number a caption's name stands for ('MIC20X9' -> 'MIC2009'), '' when it is
    another device's, None when that cannot be told (an X where the number has a letter)."""
    n, p = name.partition("-")[0], _number(part)[0]
    first = next((i for i, c in enumerate(n) if c.isdigit()), len(n))
    unsure = False
    for i, c in enumerate(n):
        have = p[i:i + 1]
        if c == have or c == "X" and i > first and have.isdigit():
            continue
        if c == "X" and i > first and have:
            unsure = True
            continue
        return ""
    if n[-1:].isdigit() or n.endswith("X"):
        if p[len(n):len(n) + 1].isdigit():
            return ""
    return None if unsure else p[:len(n)]


def device(name, part):
    """The device's name a fitting caption stands for this part: 'MCP41X1' -> 'MCP4131'."""
    return _core(name, part) or ""


def pages_with_captions(texts, part, labels=()):
    """The pages (1-based) that speak of a pinout or a view and name this part's device and another one."""
    from . import pin_drawing as PD
    out = []
    for p, t in enumerate(texts, 1):
        if PD.PIN_TITLE.search(t) or PD.VIEW.search(t):
            said = {fits(x, part) for x in {x for ln in t.splitlines() for w in _devices(ln, part, labels) for x in names_of(w, part, labels)}}
            if True in said and False in said:
                out.append(p)
    return out


def fits(name, part):
    """True: the caption's name is this part's; False: positively another device's; None: cannot be told."""
    core, (_, mine), said = _core(name, part), _number(part), name.partition("-")[2]
    if not core:
        return None if core is None else False
    if not said:
        return True
    if re.fullmatch(r"X+(?:\.X+)?", said):                # '-X', '-X.X': a fixed voltage
        return bool(_VOLTS.fullmatch(mine))
    if "X" in said:
        return None
    return bool(mine) and said == mine


def _suffix_told(core, mine, page):
    """Does a number's text after its hyphen name nothing but what no pinout hangs on: a reel, a voltage the PDF prints, a
    temperature grade the PDF's ordering list defines ('E = -40\u00b0C to +125\u00b0C'), or a value and grade ('103E') it lists for two
    other devices too? '-SD', '-BYP', '-1' are the maker's names of other devices as often as not."""
    from .pin_drawing import _REELS

    def told(s):
        if s in _REELS:
            return True
        if re.fullmatch(r"\d{1,2}\.\d{1,2}|5|12|15", s):
            return bool(re.search(rf"(?<![\d.]){re.escape(s)}\s?V\b", page))
        if re.fullmatch(r"\d{3}[A-Z]", s):
            return len(set(re.findall(rf"(?<![A-Z0-9])([A-Z]+\d[A-Z0-9]*)-{s}(?![A-Z0-9])", page)) - {core}) >= 2
        return bool(re.fullmatch("[EICMH]", s)) and bool(re.search(
            rf"(?<![A-Z0-9]){s}\s*=\s*[^\n=]{{0,30}}?[-+]?\d+\s?\u00b0\s?C?\s*(?:TO|~)", page))
    return all(map(told, mine.split("-")))


def variant(name, part, texts, packages=(), sisters=()):
    """Why the part's number may be a variant that the caption does not name, else None. sisters: the other captions'."""
    from .pin_sources import _variant_unsaid
    core, (whole, mine) = _core(name, part), _number(part)
    rest, page = whole[len(core):], "\n".join(re.sub(r"[ \t]*([-/#])[ \t]*", r"\1", str(t or "").upper()) for t in texts)
    page = re.sub(r"(?<=\d) (?=\.\d)", "", page)
    alone = lambda s: re.search(rf"(?<![A-Z0-9]){re.escape(s)}(?![A-Z0-9])", page)
    if not alone(core):
        return f"the PDF does not print {core} by itself"
    from .pin_drawing import SAID_DIFFERENT, turned_suffix
    turned = turned_suffix(texts, part)
    if turned:
        return f"the PDF names {turned} beside the words for a reversed or another pinout"
    if any(SAID_DIFFERENT.search(s) and re.search(rf"(?<![A-Z0-9]){re.escape(core)}(?!\d)", s)
           for s in re.split(r"(?<=[.;:])\s+(?=[A-Z\u2022])|\n\s*\n", page)):
        return f"the PDF says that pins of a {core} differ"
    for s in re.split(r"[^A-Z0-9.]+", _HYPHENS.sub("-", str(part or "")).upper())[1:] + [rest]:     # 'XY4131/SD', and an XY4131-SD in the PDF
        if s and s != mine and re.search(rf"(?<![A-Z0-9]){re.escape(core)}[A-Z0-9]*-{re.escape(s)}(?![A-Z0-9])", page):
            return f"the PDF also names a {core}-{s}"
    if len(rest) > 1 and "-" not in name and not any(not x.startswith(core) for x in re.findall(
            rf"(?<![A-Z0-9])([A-Z]+\d[A-Z0-9]*?){re.escape(rest)}(?![A-Z0-9])", page)):
        return f"the PDF gives {rest} after no other device's name than {core}: a package, or a variant?"
    tape = re.search(r"(?<![A-Z0-9])T\s*=\s*TAPE\b", page)
    if len(rest) == 1 and not (rest == "T" and tape):     # (one letter: a grade, a turned pinout ... T where the PDF says tape)
        return f"the caption does not say what {rest} after {core} stands for"
    # (a grade the PDF defines by its temperatures is no other pinout: 'The LT1761E is 100% production tested at TA = 25°C')
    grade = lambda s: re.search(rf"(?<![A-Z0-9]){re.escape(s)}\s(?:[A-Z]+\s)?(?:IS|ARE)\s(?:100%\s)?(?:PRODUCTION\s)?(?:GUARANTEED|TESTED|SPECIFIED)\b[^;]{{0,250}}?(?:\bTEMPERATURE|°\s?C)", page)
    longer = next((core + rest[:j] for j in range(1, len(rest)) if alone(core + rest[:j]) and not grade(core + rest[:j])), None)
    if longer:
        return f"the PDF also names a {longer}"
    plain = next((core + rest[k:] for k in range(1, len(rest)) if alone(core + rest[k:])), None)
    if plain:
        return f"the PDF also lists a {plain}"
    if _variant_unsaid(core, part, dict(enumerate(texts)), packages):
        return f"the PDF does not say what follows {core} in {part}"
    kin = [s for s in sisters if _core(s, part) != ""]
    if "-" not in name:
        after = [x for s in re.split(r"[#/, ]+", _HYPHENS.sub("-", str(part or "")).strip().upper())[1:] for x in s.split("-")[1:]]
        for s in ([mine] if mine else []) + after:
            if not _suffix_told(core, s, page):
                return f"the caption does not say what -{s} after {whole} stands for"
        return f"the page also draws a {kin[0]}" if kin else None
    if "X" in name.partition("-")[2]:                     # a wildcard: this number is listed, and every other suffix is
        if not alone(f"{whole}-{mine}"):                  # one of the maker's own order codes
            return f"the PDF does not list {whole}-{mine}"
        for s in kin:
            if "-" not in s or not re.search(rf"(?<![A-Z0-9]){re.escape(core)}[A-Z0-9]+-{re.escape(s.partition('-')[2])}(?![A-Z0-9])", page):
                return f"the PDF lists no order code of the {s}"
    return None


def _thin(text):
    """A thin SOT-23 (TSOT-23) is one for PD._packages_in, which does not know the name."""
    return re.sub(r"(?i)\bTSOT(?=-?\d)", "SOT", str(text or ""))


def _sets_voltage(label):
    """Is a pin, or one function of it, an adjustable regulator's: FB, VFB1, V_ADJ, ~{ADJ}/BYP, VOSET, FEEDBACK, TRIM (not
    RESET, OFFSET, nor two functions whose letters meet: OFF_BYP)?"""
    label = str(label).upper()
    return bool(re.fullmatch(r"V?F/B\d?", label)) or any(re.search(
        r"ADJ|FEEDB|TRIM|(?<!OF)FB|(?<!RE)(?<!OFF)SET", re.sub(r"[^A-Z0-9]", "", w)) for w in re.split(r"[/()\[\],;|]", label))


def _fixed(part):
    """Does a part's number say a fixed output voltage: a piece of its own ('-3.3', '-5-TR', '/3V3'), or two digits or more
    among the letters after the device's digits ('XY4131ES33')? One digit there is as often a package's (S5)."""
    first, *rest = re.split(r"[^A-Z0-9.]+", _HYPHENS.sub("-", str(part or "")).strip().upper())
    return any(re.fullmatch(r"\d{1,2}(?:\.\d{1,2})?V?|\d{1,2}[VP]\d{1,2}", s) for s in rest) or bool(re.search(
        r"[A-Z](?:\d{1,2}[.VP]\d{1,2}|1[258]|2[58]|3[03]|50)(?!\d)", re.sub(r"^\d*[A-Z]+\d+", "", first)))


def _box(group):
    return min(z[1] for z in group), min(z[2] for z in group), max(z[1] for z in group), max(z[2] for z in group)


def _outlines(words, n):
    """Every numbered outline of the page, each once: [its numbers' places]."""
    from . import pin_drawing as PD
    nums = [w[:3] for w in words if w[0].isdecimal() and int(w[0]) >= 1]
    if not 3 <= len(nums) <= 600:
        return []
    out = [frozenset(g) for g in PD.any_outlines(words)]
    out += [frozenset(nums[i] for i in g) for g in PD.five_row(nums) + PD.whole_drawings(nums, n) if not PD.one_line(g, nums)]
    out = list(dict.fromkeys(out))
    return [g for g in out if not any(g < h for h in out)]


def _plain(text):
    """A line's letters and digits, page numbers ('8', 'page 8') apart."""
    return re.sub(r"[^A-Z0-9]", "", re.sub(r"(?<!\S)\d{1,3}(?!\S)", " ", str(text)).upper())


def running_lines(texts):
    """The lines a PDF prints on a third of its pages (at least three): its header and footer."""
    seen = {}
    for t in texts:
        for x in {_plain(x) for x in str(t or "").splitlines()} - {""}:
            seen[x] = seen.get(x, 0) + 1
    return {x for x, k in seen.items() if k >= max(3, len(texts) / 3)}


def _runs(x, running):
    """Is this a running line, or a piece of one ('DS22060B-page' of 'DS22060B-page 1')?"""
    p = _plain(x)
    return len(p) >= 4 and any(p in r for r in running)


def _body(words, running, part, labels=()):
    """The page's lines without its running ones. A line that names a device goes only with its whole row, the page's first or
    last, when that is a running line letter for letter: a caption 'XY4132' is a piece of the header 'XY4131/XY4132' too, and
    left out it gave its drawing to its neighbour."""
    from . import pin_drawing as PD
    lines, out = PD._lines(words), []
    ends = {f(ln[3] for ln in lines) for f in (min, max)} if lines else ()
    for ln in lines:
        if names_of(ln[0], part, labels) or _devices(ln[0], part, labels):
            row = sorted((q for q in lines if abs(q[3] - ln[3]) <= 2), key=lambda q: q[1])
            drop = any(abs(ln[3] - y) <= 2 for y in ends) and _plain(" ".join(q[0] for q in row)) in running
        else:
            drop = _runs(ln[0], running)
        if not drop:
            out.append(ln)
    return out


def _devices(text, part, labels=()):
    """The words of a line that look like a device's name."""
    from . import pin_drawing as PD
    from .pin_text import package_words
    text = re.sub(r"\s+(?=[-.])", "", re.sub(r"(?<=[A-Z0-9])x+(?![a-z])", lambda m: m.group().upper(), _HYPHENS.sub("-", text)))
    lead = re.match(r"\d*[A-Z]*", str(part or "").upper()).group()
    return [w for w in re.findall(r"(?<![A-Za-z0-9])[A-Z0-9][A-Z0-9.\-]{2,}(?![a-z])", text) if re.search(r"[A-WYZ]", w) and w not in labels
            and (len(re.findall(r"[0-9X]", w)) >= 3 or len(lead) > 1 and w.startswith(lead) and re.search(r"\d", w))
            and re.search(r"\d", w) and not package_words(w) and not PD._SHORT_PACKAGE.fullmatch(w)]


def _assign(caps, outs, down):
    """{outline: caption} when every outline stands under a caption (down) or over one (not down), else None. caps:
    [(line, names)]. In a row of captions an outline is the one's whose place both rules give: the nearest middle, and the
    last that begins left of the outline's middle (a caption centred over it, or set at the corner of its box)."""
    got = {}
    for k, g in enumerate(outs):
        l, b, r, t = _box(g)
        rows = [c for c in caps if (c[0][3] > t if down else c[0][3] < b)]
        if not rows:
            return None
        level = (min if down else max)(c[0][3] for c in rows)
        row = sorted((c for c in rows if abs(c[0][3] - level) <= LEVEL), key=lambda c: c[0][1])
        mid = (l + r) / 2
        near = min(row, key=lambda c: abs((c[0][1] + c[0][2]) / 2 - mid))
        last = [c for c in row if c[0][1] <= mid]
        if len(row) > 1 and (not last or last[-1] is not near):
            return None
        got[k] = near
    return got


def _chosen(words, part, n, texts, packages, labels, running):
    """(outline, its caption's name, every outline) of the page's one drawing for this part, else why none."""
    from . import pin_drawing as PD
    outs = _outlines(words, n)
    if len(outs) < 2:
        return "the page draws no two outlines"
    lines = _body(words, running, part, labels)
    top = max(_box(g)[3] for g in outs)
    caps = [(ln, nm) for ln, nm in ((ln, names_of(ln[0], part, labels)) for ln in lines) if nm]
    found = []
    for down in (True, False):
        # this part's own heading over the page ('MCP413X/415X') names no single drawing; no other caption goes without
        use = list(caps)
        while True:
            got = _assign(use, outs, down)
            owned = {id(c) for c in got.values()} if got else set()
            idle = [c for c in use if id(c) not in owned]
            if got is None or not idle:
                break
            high = max([top] + [c[0][3] + LEVEL for c in use if id(c) in owned])
            over = [c for c in idle if c[0][3] > high and any(fits(x, part) for x in c[1])]
            if len(over) != len(idle):
                got = None
                break
            use = [c for c in use if id(c) in owned]
        if got:
            found.append(got)
    if len(found) != 1:
        return "the captions and the outlines do not go together one way only"
    got = found[0]
    used = {id(c): c for c in got.values()}.values()
    said = [(c, {fits(x, part) for x in c[1]}) for c in used]
    mine = [c for c, s in said if True in s]
    if len(mine) != 1 or any(None in s for _, s in said):
        return f"{len(mine)} captions fit {part}"
    cap = mine[0]
    said_too = _HYPHENS.sub("-", "\n".join(map(str, texts))).upper()
    for w in re.findall(r"[A-Z0-9]+", re.sub(r"\s+(?=[-.])", "", _HYPHENS.sub("-", cap[0][0])).upper().partition(" ")[2]):        # 'XY4131 SD', and an XY4131-SD in the PDF
        if any(re.search(rf"(?<![A-Z0-9]){re.escape(device(x, part) or x)}[A-Z0-9]*[ \t]*-[ \t]*{w}(?![A-Z0-9])", said_too) for x in cap[1]):
            return f"'{cap[0][0]}' may name another variant"
    name = [x for x in cap[1] if fits(x, part)]
    sisters = [x for c in used for x in c[1] if x not in name]
    why = "a caption names this part twice" if len(name) != 1 else variant(name[0], part, texts, packages, sisters)
    if why:
        return why
    # its outlines with this part's number of pins and its package's name at them
    own = [k for k, c in got.items() if c is cap and len(outs[k]) == n]
    boxes = [_box(g) for g in outs]
    pack = [ln for ln in lines if PD._packages_in(_thin(ln[0])) and len(ln[0].split()) <= 9]

    def package(k):
        """The package names printed nearest to an outline, and to no other as near; '' when none are."""
        near = sorted((PD._from_box(boxes[k], ln), ln[0]) for ln in pack if PD._from_box(boxes[k], ln) <= PD.HEADED / 2
                      and all(PD._from_box(b, ln) > PD._from_box(boxes[k], ln) for j, b in enumerate(boxes) if j != k))
        return _thin(near[0][1]) if near else _thin(cap[0][0]) if PD._packages_in(_thin(cap[0][0])) else ""
    mine_pk = [_thin(p) for p in packages or ()]
    classes = {c for p in mine_pk for c, _ in PD._packages_in(p)} - {None}
    fit = []
    for k in own:
        t = package(k)
        if t and PD.another_package(t, mine_pk):
            continue
        if not t or not {c for c, _ in PD._packages_in(t)} & classes:
            return "an outline under the caption names no package"
        fit.append(k)
    if len(fit) != 1:
        return f"{len(fit)} outlines under the caption are this package's"
    k, far = fit[0], PD._from_box(boxes[fit[0]], cap[0])
    # no other device's name nearer to the outline than its caption, whatever kind of line it stands in
    for ln in lines:
        if ln is not cap[0] and PD._from_box(boxes[k], ln) <= far + 1.0 and _devices(ln[0], part, labels):
            return f"'{ln[0]}' stands as near to the outline as its caption"
    return (outs[k], name[0], outs) if far <= PD.HEADED else "the caption is far from the outline"


def own_drawing(data, page, part, packages, n, texts, labels=(), words_of=None, trace=None):
    """The one drawing of the page (1-based) that is captioned as this part's among sisters', as Own(page, the caption's
    name, the box of its numbers, the page's words without the sisters' drawings), or None (see the module doc).
    n: the part's number of pins; texts: every page's text; labels: the names of its pins (no device's)."""
    from . import pin_drawing as PD
    if not part or n < 3 or not any(str(p or "").strip() for p in packages or ()):
        return None
    words = (words_of or PD.page_words)(data, page)
    labels = {str(x or "").upper() for x in labels}
    got = _chosen(words, part, n, texts, packages, labels, running_lines(texts))
    if isinstance(got, str):
        if trace is not None:
            trace.append((page, got))
        return None
    own, name, outs = got
    if any(map(_sets_voltage, labels)) and _fixed(part) and not (
            _fixed(name) and name.partition("-")[2] == _number(part)[1]):
        return None                                   # (an adjustable device's drawing for a fixed voltage's number: only a
        #                                                caption with that very voltage is this part's)
    mine, others = _box(own), [_box(g) for g in outs if g is not own]
    at = lambda b, w: PD._from_box(b, (w[0], w[3], w[4], w[2]))
    reach = PD.HEADED / 2                              # (a word farther from every outline stays, and may object)
    keep = [w for w in words if min(at(b, w) for b in others) >= min(at(mine, w), reach)]
    return Own(page, name, mine, keep)


def own_page(data, pages, part, packages, n, labels=(), words_of=None, texts=None, trace=None):
    """own_drawing() on the one page of `pages` that has it, when no other page of them puts another name that fits this
    part at an outline (MIC2005A on one page, MIC20X5 on the next); else None."""
    from . import pin_drawing as PD
    words_of = words_of or PD.page_words
    texts = page_texts(data) if texts is None else texts
    labels = {str(x or "").upper() for x in labels}
    got = [x for x in (own_drawing(data, p, part, packages, n, texts, labels, words_of, trace) for p in pages) if x]
    if len(got) != 1:
        return None
    running = running_lines(texts)
    # (a family's name over the chosen page, which its sisters there bear too, is no single drawing's: 'MIC20XX Family')
    here = {x for ln in _body(words_of(data, got[0].page), running, part, labels) for x in names_of(ln[0], part, labels)}
    family = {x for x in here if "X" in x and any(fits(x, s) for s in here if fits(s, part) is False)} - {got[0].caption}
    for p in pages:
        if p == got[0].page:
            continue
        words = words_of(data, p)
        boxes = [_box(g) for g in _outlines(words, n)]
        for ln in _body(words, running, part, labels) if boxes else ():
            if min(PD._from_box(b, ln) for b in boxes) <= PD.HEADED and \
                    any(fits(x, part) is not False and x != got[0].caption and x not in family for x in names_of(ln[0], part, labels)):
                return None
    mine = _at_numbers(got[0].words, [g for g in _outlines(got[0].words, n) if len(g) == n and _box(g) == got[0].box])
    plain = lambda x: _core(x, part) == device(got[0].caption, part) and "-" not in x
    for p, text in enumerate(texts, 1):                # any other page with a name that fits this part at an outline
        if p in pages or not any(fits(x, part) is not False for w in _devices(text, part, labels) for x in names_of(w, part, labels)):
            continue
        words = words_of(data, p)
        outs = _outlines(words, n)
        for ln in _body(words, running, part, labels) if outs else ():
            for x in names_of(ln[0], part, labels):
                near = [g for g in outs if PD._from_box(_box(g), ln) <= PD.HEADED] if fits(x, part) is not False else []
                if near and not plain(x):
                    return None
                for g in near:
                    theirs = _at_numbers(words, [g]) if len(g) == n else {}
                    pack = [_thin(q[0]) for q in PD._lines(words) if PD._from_box(_box(g), q) <= PD.HEADED / 2 and PD._packages_in(_thin(q[0]))]
                    if any(k in mine and mine[k] != v for k, v in theirs.items()) and \
                            not (pack and all(PD.another_package(q, [_thin(k) for k in packages or ()]) for q in pack)):
                        return None
    return got[0]


def headed_pages(pages, part, packages, texts, labels=()):
    """`pages` (1-based) without those whose pinouts are all captioned as other devices' ('Figure 2. XY488/XY490 Pin
    Configuration'), when the captions of exactly one page all name this part ('Figure 1. XY481/XY485 Pin Configuration')
    and no variant of it is in doubt (variant()); else `pages` as it is. Only numbered figures' captions that speak of pins
    count; one whose names cannot be told leaves its page in. A page left out can no longer object, and none confirms by it."""
    from . import pin_drawing as PD
    said, mine, sisters = {}, set(), []
    for p in pages:
        said[p] = []
        for ln in PD.titles(texts[p - 1], PD.PIN_TITLE) if 0 < p <= len(texts) else ():
            if not re.match(r"(?i)fig(?:ure|\.)? ?\d", ln):
                continue
            names = names_of(ln, part, labels)
            got = {fits(x, part) for x in names}
            said[p].append(True if True in got else None if None in got or not names else False)
            mine |= {x for x in names if fits(x, part)}
            sisters += [x for x in names if fits(x, part) is False]
    own = [p for p in pages if said[p] and all(x is True for x in said[p])]
    if len(own) != 1 or len(mine) != 1:
        return list(pages)
    bare = re.sub(r"\+T?$", "", str(part))              # (Maxim's mark for lead-free, and its reel: no variant)
    if variant(mine.pop(), bare, texts, packages, sisters):
        return list(pages)
    return [p for p in pages if not said[p] or any(x is not False for x in said[p])]


def _at_numbers(words, groups):
    """{number: the word printed beside it} of outlines' numbers: the nearest on its line that is no number."""
    out = {}
    for g in groups:
        for num, x, y in g:
            row = [w for w in words if abs(w[2] - y) <= 3 and not w[0].isdecimal() and re.search(r"[A-Za-z]", w[0])]
            w = min(row, key=lambda w: min(abs(w[3] - x), abs(w[4] - x)), default=None)
            if w and min(abs(w[3] - x), abs(w[4] - x)) <= 60:
                out[num] = re.sub(r"[^A-Z0-9]", "", w[0].upper())
    return out


CHOICE = re.compile(r"(?i)\b(?:variants?|differs?|infer(?:red)?|which (?:family )?drawing|two drawings|several drawings)\b")
_ABOUT = re.compile(r"(?i)\b(?:drawings?|variants?)\b")


def only_choice(notes):
    """Do a second read's doubts say only that several devices' drawings stand on the page and which one it took: every
    sentence with a word of doubt has none but CHOICE's, and speaks of drawings or variants? That question the captions
    answer (own_page). Any other doubt (a label hard to read, a guess) stays one."""
    from .pin_drawing import DOUBT
    for s in re.split(r"(?<=[.;])\s+", str(notes or "")):
        if DOUBT.search(s) and (DOUBT.search(CHOICE.sub(" ", s)) or not _ABOUT.search(s)):
            return False
    return True
