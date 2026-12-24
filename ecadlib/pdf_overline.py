"""Pin names a datasheet prints with a bar over them (active low), read from the PDF's own text layer, in code.

A PDF's text gives SHDN for a pin printed with a bar over it: the bar is either a font of its own (Linear's
LinearHelvCondOvr: the letters are drawn with the bar) or a thin line drawn over the letters (TI, Analog Devices),
or a combining overline after each letter. The model reading the page images often copies the letters only, so the
symbol lost the bar (LT3652's SHDN, CHRG, FAULT; TPS70345's EN, RESET; full review 2026-11-10, 3.4).

overlined(data, pages) -> {name: (times printed with a bar, times printed without)} for whole words of 2 or more
letters / digits ('/' and '-' inside kept: DIS/FLT) on those pages. mark(pins, counts) gives a pin ~{NAME} when its
name, as read with no active-low mark, is printed with a bar twice or more and more often than without (a name also
used plainly, such as a gate driver's HO and LO in a figure with bars over other names, is left as read)."""
import re

FONT_BAR = re.compile(r"ovr|overline|overbar", re.I)
WORD = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9/\-]*[A-Za-z0-9])?")
MAX_PAGES = 60


def _apply(m, x, y):
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


def _then(m, n):
    """The matrix that applies m, then n."""
    a, b, c, d, e, f = m
    return (a * n[0] + b * n[2], a * n[1] + b * n[3], c * n[0] + d * n[2], c * n[1] + d * n[3],
            e * n[0] + f * n[2] + n[4], e * n[1] + f * n[3] + n[5])


def _bars(page):
    """Thin horizontal strokes on the page, one per sub-path: (left, bottom, right, top) in page points. A PDF often
    draws every bar on a page as one path object (LTC4060: one object spanning the page), and a figure's bars sit in
    a form of their own with its own placement (TPS70345's application circuit), so each sub-path is read point by
    point and placed through every matrix above it."""
    return _joined(_strokes(page)[0])


def _strokes(page):
    """The thin strokes of a page, one per sub-path -> (horizontal ones, vertical ones), each (left, bottom, right,
    top) in page points and not yet joined. A vertical stroke is the bar of a name set vertically (a four-sided
    outline's top and bottom rows: ATmega328P's RESET)."""
    import ctypes
    import pypdfium2.raw as R
    out, up_down, forms = [], [], {0: (1, 0, 0, 1, 0, 0)}
    x, y = ctypes.c_float(), ctypes.c_float()
    for o in page.get_objects(max_depth=4):
        lv = getattr(o, "level", 0)
        up = forms.get(lv, (1, 0, 0, 1, 0, 0))        # the placement of the form this object sits in
        if o.type == R.FPDF_PAGEOBJ_FORM:
            forms[lv + 1] = _then(o.get_matrix().get(), up)
            continue
        if o.type != R.FPDF_PAGEOBJ_PATH:
            continue
        m = _then(o.get_matrix().get(), up)           # the path's points are in its own space
        n = R.FPDFPath_CountSegments(o.raw)
        if n <= 0 or n > 20000:
            continue
        pts = []

        def flush():
            if len(pts) >= 2:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                if max(ys) - min(ys) < 1.2 and max(xs) - min(xs) > 1.0:
                    out.append((min(xs), min(ys), max(xs), max(ys)))
                elif max(xs) - min(xs) < 1.2 and max(ys) - min(ys) > 1.0:
                    up_down.append((min(xs), min(ys), max(xs), max(ys)))
        for i in range(n):
            seg = R.FPDFPath_GetPathSegment(o.raw, i)
            if not R.FPDFPathSegment_GetPoint(seg, ctypes.byref(x), ctypes.byref(y)):
                continue
            if R.FPDFPathSegment_GetType(seg) == R.FPDF_SEGMENT_MOVETO:
                flush()
                pts = []
            pts.append(_apply(m, x.value, y.value))
        flush()
    return out, up_down


def _joined(bars):
    """One bar for the strokes that continue each other on one line: TI draws AD-EN's bar as three (one over AD, one
    over the hyphen, one over EN; bq51051b page 4), which no single stroke covers.
    A stroke continues a bar only where it starts: at most a point past the bar's right end. Never across a gap,
    in either direction (IR2104 draws the part twice side by side with a bar over each SD, a quarter point apart in
    height; sorted by height first, the left one was 'joined' to the right one into a line 224 pt long, over neither
    name, and a symbol with no bar on that pin agreed: replay 2026-12-07). The strokes are taken left to right and
    each is tried against the bars of its own height, so pieces whose heights differ by a hair join in any order."""
    out, lines = [], {}                               # lines: height bucket -> indexes into out
    for b in sorted(bars, key=lambda b: (b[0], b[1])):
        k = int(b[1] // 0.3)
        hit = next((i for q in (k - 2, k - 1, k, k + 1, k + 2) for i in reversed(lines.get(q, ()))
                    if abs(out[i][1] - b[1]) < 0.3 and abs(out[i][3] - b[3]) < 0.3
                    and out[i][0] - 1.0 <= b[0] <= out[i][2] + 1.0), None)
        if hit is None:
            lines.setdefault(k, []).append(len(out))
            out.append(b)
        else:
            p = out[hit]
            out[hit] = (p[0], min(p[1], b[1]), max(p[2], b[2]), max(p[3], b[3]))
    return out


def _page_counts(page, counts):
    import ctypes
    import pypdfium2.raw as R
    tp = page.get_textpage()
    try:
        n = tp.count_chars()
        if not n:
            return
        text = tp.get_text_range(0, n)
        bars = _bars(page)
        fonts = {}
        buf = ctypes.create_string_buffer(256)
        flags = ctypes.c_int()

        def font_bar(i):
            R.FPDFText_GetFontInfo(tp.raw, i, buf, 256, ctypes.byref(flags))
            f = buf.value.decode("latin-1", "replace")
            if f not in fonts:
                fonts[f] = bool(FONT_BAR.search(f))
            return fonts[f]

        for m in WORD.finditer(text):
            w = m.group()
            if len(re.sub(r"[^A-Za-z0-9]", "", w)) < 2 or w.isdigit():
                continue
            nxt = text[m.end():m.end() + 1]
            if nxt == "̅":                       # combining overline: the bar is in the text itself
                barred = True
            elif all(font_bar(i) for i in range(m.start(), m.end())):
                barred = True
            elif bars:
                barred = _under_bar(tp, bars, m.start(), m.end())
            else:
                barred = False
            c = counts.setdefault(w, [0, 0])              # as printed: "fault" in a sentence is no FAULT pin
            c[0 if barred else 1] += 1
            if "/" in w and not barred:                   # a multi-function name with a bar over one function only
                at = m.start()                            # (MSP430's RST/NMI/SBWTDIO: the bar spans RST)
                for k, seg in enumerate(w.split("/")):
                    if len(re.sub(r"[^A-Za-z0-9]", "", seg)) >= 2 and not seg.isdigit():
                        hit = (all(font_bar(i) for i in range(at, at + len(seg)))      # DS3231: INT/SQW, INT in the bar font
                               or bool(bars) and _under_bar(tp, bars, at, at + len(seg)))
                        c = counts.setdefault(f"{w}{SEG}{k}", [0, 0])
                        c[0 if hit else 1] += 1
                    at += len(seg) + 1
    finally:
        tp.close()


def _under_bar(tp, bars, a, b):
    """True when one drawn line runs over the characters a..b, no longer than them (a table's rule runs far past)."""
    box = [tp.get_charbox(i) for i in range(a, b)]
    return _over(bars, min(x[0] for x in box), min(x[1] for x in box), max(x[2] for x in box), max(x[3] for x in box))


def _over(bars, l, bot, r, top):
    """One of the bars runs over the letters that fill (l, bot, r, top): from their first to their last, no longer
    than them, at their top or a little above."""
    h = max(top - bot, 1.0)
    return any(q[0] <= l + 1.5 and q[2] >= r - 1.5 and q[2] - q[0] <= 1.2 * (r - l) + 4.0
               and top - 0.3 * h <= q[1] <= top + 0.8 * h for q in bars)


_TURN = lambda q: (q[1], -q[2], q[3], -q[0])       # a box as it lies once the page is turned a quarter clockwise


def page_bars(data, page):
    """The bars of ONE page by their place, for a check of single printed words (pin_drawing compares the mark a
    pinout drawing prints on a label with the symbol's): {'h': bars over text set left to right, 'v': the same for
    text set bottom to top (the bar stands at the letters' left), 'font': boxes of the letters set in a font that
    draws the bar itself}. None when the page's drawing cannot be read: the caller must not take that for 'no bar'."""
    import hashlib
    key = (hashlib.sha256(data).hexdigest(), "bars", page)
    if key not in _SEEN:
        if len(_SEEN) > 32:
            _SEEN.clear()
        _SEEN[key] = _page_bars(data, page)
    return _SEEN[key]


def _page_bars(data, page):
    try:
        import ctypes
        import pypdfium2 as P
        import pypdfium2.raw as R
        doc = P.PdfDocument(data)
    except Exception:
        return None
    try:
        pg = doc[page - 1]
        flat, tall = _strokes(pg)
        # a vertical bar is joined as a horizontal one is, on the page turned a quarter: its pieces follow each other
        tall = [(-q[3], q[0], -q[1], q[2]) for q in _joined([_TURN(q) for q in tall])]
        tp = pg.get_textpage()
        try:
            fonts, boxes = {}, []
            buf, flags = ctypes.create_string_buffer(256), ctypes.c_int()
            for i in range(tp.count_chars()):
                R.FPDFText_GetFontInfo(tp.raw, i, buf, 256, ctypes.byref(flags))
                f = buf.value.decode("latin-1", "replace")
                if f not in fonts:
                    fonts[f] = bool(FONT_BAR.search(f))
                if fonts[f]:
                    boxes.append(tuple(round(v, 1) for v in tp.get_charbox(i)))
        finally:
            tp.close()
        return {"h": _joined(flat), "v": tall, "font": boxes}
    except Exception:
        return None
    finally:
        doc.close()


def marks(bars, parts, upright=False):
    """For ONE printed word, function by function: is it printed with a bar? parts: per function, the boxes of its
    letters [(left, bottom, right, top)]; bars: what page_bars() gives; upright: the word is set bottom to top (its
    bar stands at the letters' left). -> per function True, False, or None when that cannot be told:
      True   every letter is set in a bar font; or one bar runs over the whole word; or one bar runs over this
             function's letters as _under_bar() asks (first to last, no longer than them); or one bar of this
             function's length lies over most of it (0.6) and over little of any other function (under 0.3): a
             drawing's bar set a letter off its name (ATmega32U4's HWB) still means that name;
      None   a bar stands over part of the letters and is none of the above: whose bar it is cannot be told. Never
             read as 'no bar': a symbol that lacks the bar would agree with a page that draws it;
      False  no bar over these letters (a rule that runs far past the word is no bar)."""
    font = set(bars.get("font") or ())
    turn = _TURN if upright else (lambda q: q)
    lines = [turn(q) for q in (bars.get("v") if upright else bars.get("h")) or ()]
    ext = []
    for boxes in parts:
        b = [turn(x) for x in boxes]
        ext.append((min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)) if b else None)
    known = [e for e in ext if e]
    if not known:
        return [False] * len(parts)
    left, right, top = min(e[0] for e in known), max(e[2] for e in known), max(e[3] for e in known)
    height = max(top - min(e[1] for e in known), 1.0)
    over = lambda q, e: max(0.0, min(q[2], e[2]) - max(q[0], e[0]))
    band = lambda q, t, h: t - 0.3 * h <= q[1] <= t + 0.8 * h
    if any(band(q, top, height) and q[0] <= left + 1.5 and q[2] >= right - 1.5
           and q[2] - q[0] <= 1.2 * (right - left) + 4.0 for q in lines):
        return [True] * len(parts)
    out = []
    for boxes, e in zip(parts, ext):
        if e is None:
            out.append(False)
            continue
        if all(tuple(round(v, 1) for v in x) in font for x in boxes):
            out.append(True)
            continue
        wide, h = e[2] - e[0], max(e[3] - e[1], 1.0)
        near = [q for q in lines if band(q, e[3], h) and over(q, e) > 0 and q[2] - q[0] <= 1.2 * (right - left) + 4.0]
        mine = lambda q: q[2] - q[0] <= 1.2 * wide + 4.0 and (
            q[0] <= e[0] + 1.5 and q[2] >= e[2] - 1.5
            or over(q, e) >= 0.6 * wide and all(over(q, o) < 0.3 * (o[2] - o[0]) for o in known if o is not e))
        if any(mine(q) for q in near):
            out.append(True)
        elif any(over(q, e) > max(1.5, 0.1 * wide) for q in near):
            out.append(None)
        else:
            out.append(False)
    return out


SEG = "|"                   # counts key of one function of a '/' name: "RST/NMI/SBWTDIO|0" is RST


_SEEN = {}


_CAPTION = re.compile(r"^\s*(Table\s+\d+(?:[-.]\d+)*)\b(.*)$", re.I | re.M)


def with_gaps(pages, data):
    """The pages a read was sent, and a single page left out between two of them when it goes on with the table the page
    before it has: 'Table 7. Pin Function Descriptions (Continued)' between Table 7's first and last page (AD7124-4, whose
    CS and SYNC rows were on it). Only the bars are looked for there. Any other page may be a sister part's, with a bar
    over a name this part prints plain (stress test 2026-12-23)."""
    if not isinstance(pages, list):
        return None
    had = {p for p in pages if isinstance(p, int) and not isinstance(p, bool)}
    gaps = {p + 1 for p in had if p + 2 in had} - had
    if gaps:
        from .pin_text import page_texts
        text = page_texts(data) or {}
        tables = lambda p, more="": {" ".join(m[1].lower().split()) for m in _CAPTION.finditer(str(text.get(p) or ""))
                                     if re.search(more, m[2], re.I)}
        gaps = {p for p in gaps if tables(p, r"\(\s*cont(?:inued|'?d)?\.?\s*\)") & tables(p - 1)}
    return sorted(had | gaps)


def overlined(data, pages=None):
    """{name as printed: [printed with a bar, printed without]} over the 1-based pages (None: the first MAX_PAGES).
    Kept for the PDF and pages last asked for: the first read's symbol and its cross-check ask the same."""
    import hashlib
    key = (hashlib.sha256(data).hexdigest(), tuple(pages) if pages else None)
    if key not in _SEEN:
        if len(_SEEN) > 32:
            _SEEN.clear()
        _SEEN[key] = _overlined(data, pages)
    return {k: list(v) for k, v in _SEEN[key].items()}


def _overlined(data, pages=None):
    try:
        import pypdfium2 as P
    except ImportError:
        return {}
    counts = {}
    try:
        doc = P.PdfDocument(data)
    except Exception:
        return {}
    try:
        n = len(doc)
        for p in (pages or range(1, min(n, MAX_PAGES) + 1)):
            if isinstance(p, int) and 1 <= p <= n:
                try:
                    _page_counts(doc[p - 1], counts)
                except Exception:
                    continue
    finally:
        doc.close()
    return counts


def mark(pins, counts, rows=None):
    """pins [{num, name, ...}] -> (pins with ~{NAME} where the datasheet prints NAME with a bar, [names marked]).
    rows: {pin number: True} for the pins whose own row in the PDF prints the name with a bar (pin_text.row_bars,
    D2 F2): such a pin is marked whatever the counts over the whole PDF say (RESET barred in its table row and plain
    as often elsewhere). A bar is only ever added; a name the counts would not mark gets one only from its own row."""
    from .eval.score import active_low
    from .house_style import pin_low
    names = [p.get("name") for p in pins]
    # a name the pin table already gives barred on another pin (RESET beside ~{RESET}, /RESET, RESET_N: a supervisor's
    # complementary outputs) is the active-high twin: the bar the PDF prints belongs to the other pin
    twins = {pin_low(n)[0].strip().upper() for n in names if active_low(n, names)}
    out, done = [], []
    for p in pins:
        name = str(p.get("name") or "").strip()
        if "~{" in name and "/" not in name:          # its bar is given, over part of the name: no second one round it
            out.append(p)
            continue
        if not re.search(r"[^\W\d_]", name):          # a pin named by its number: a line over the digits is the drawing's
            out.append(p)
            continue
        c = counts.get(name)
        if name and (rows or {}).get(str(p.get("num") or "").strip()) and not active_low(name, names):
            p = dict(p, name="~{" + name + "}")
            done.append(name)
        elif name and c and c[0] >= 2 and c[0] > c[1] and not active_low(name, names) and name.upper() not in twins:
            p = dict(p, name="~{" + name + "}")
            done.append(name)
        elif name and "/" in name and not active_low(name, names):
            # one function of a multi-function name, barred wherever the name is printed (once is enough: a
            # ball table prints each name once; a bar over exactly one function of it is no figure's stray line)
            segs = name.split("/")
            # (one plain print among many barred ones, in a figure, takes nothing back: DS3231's INT/SQW, 22 to 1)
            seen = [counts.get(f"{name}{SEG}{k}") or [0, 1] for k in range(len(segs))]
            hit = [k for k, sg in enumerate(segs) if (seen[k][0] >= 1 and seen[k][1] == 0 or seen[k][1] and seen[k][0] >= 4 * seen[k][1])
                   and sg.strip().upper() not in twins]
            if hit and len(hit) < len(segs):
                p = dict(p, name="/".join("~{" + sg + "}" if k in hit else sg for k, sg in enumerate(segs)))
                done.append(name)
        out.append(p)
    return out, done
