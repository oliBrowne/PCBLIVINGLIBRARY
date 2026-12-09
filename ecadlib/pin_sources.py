"""Further ways of READING the same evidence pin_text reads: the datasheet's own text layer. No model, no network.

check_pdf(pdf_bytes, pins, ...) is pin_text.check_pdf first. Where that verdict is "unchecked" WITHOUT a doubt (no pin
table found in the text as pypdf hands it over), the further readers below are tried in turn, and only an "agreed"
from one of them counts: a doubt or a disagreement that only a further reader sees leaves the verdict "unchecked" as
it was (never "disagreed", never "agreed"). A "disagreed" or a doubt from the plain check always stands.

  visual lines   pypdf follows the PDF's content stream, which glues a table's cells ("422" for three number cells,
                 "1V DD", "7T 2 OUT") and spaces out a name's letters ("A L E R T"). visual_texts() builds each page's
                 text again from where the glyphs are printed (pypdfium2's character boxes): characters on one
                 baseline make a line, a gap wider than a fraction of the type size starts a new cell. The SAME
                 pin_text.check then runs on it, every guard unchanged.
"""
import re

from . import pin_text as PT

PAGES = 80                # as pin_text.page_texts: the pages a pin table is looked for on
GAP = 0.15                # of the type size: a wider gap between two characters on a line is a space (a word space is
#                           0.25 to 0.33 of it, the room between two letters of a word under 0.1)
LINE = 0.45               # of the type size: characters whose middles are nearer than this are on one line (a
#                           subscript sits about 0.25 lower, the next line of a table a whole size)
_VISUAL = {}              # sha256 of a PDF -> visual_texts (the last few PDFs)


def _page_chars(tp, raw):
    """A text page's characters as (x0, x1, middle y, type size, character, index), in the frame the page's text is
    read in, and that frame (along, down): the page directions a line runs in and the next line lies in.
    The box is the character's advance box (pdfium's 'loose' box): two letters of one word touch, whatever ink each
    has. A real space of the text is kept as ' ' (it ends a cell however narrow it is set); spaces pdfium made up are
    not. Text is read in ONE direction per page: upright when half of the page's characters or more are; turned a
    quarter or half turn when two thirds of them are turned that one way (a pin table set landscape on a portrait
    page: the PSoC 4200's), and then the upright rest (a running header) is left out. Text turned any other way (a
    QFN drawing's top row on an upright page) is left out, as pin_text.glyph_runs leaves it out."""
    import math
    n = tp.count_chars()
    text = tp.get_text_range(0, n) if n else ""
    if len(text) != n:                                 # a character outside the basic plane: one by one
        text = [tp.get_text_range(k, 1) for k in range(n)]
    seen = []                                          # (turn 0-3, box, character, index)
    for k in range(n):
        c = text[k]
        if not c or c in "\r\n\x00￾￿":
            continue
        if not c.strip() and raw.FPDFText_IsGenerated(tp.raw, k):
            continue
        q = raw.FPDFText_GetCharAngle(tp.raw, k) / (math.pi / 2)
        if abs(q - round(q)) > 0.02:                   # not a quarter turn: slanted text
            continue
        box = tp.get_charbox(k, loose=True)
        if box[3] - box[1] <= 0 or box[2] < box[0]:
            box = tp.get_charbox(k)
            if box[3] - box[1] <= 0 or box[2] < box[0]:
                continue
        seen.append((int(round(q)) % 4, box, c if c.strip() else " ", k))
    upright = ((1, 0), (0, -1))
    inked = [s for s in seen if s[2] != " "]
    if not inked:
        return [], upright
    count = [sum(1 for s in inked if s[0] == t) for t in range(4)]
    turn = 0
    if 2 * count[0] < len(inked):
        turn = max(range(4), key=lambda t: count[t])
        if not turn or 3 * count[turn] < 2 * len(inked):
            turn = 0                                   # no one direction: the upright text only
    mine = [s for s in seen if s[0] == turn]
    along = (1, 0)
    if turn:                                           # which way the turned text runs, from the text itself: the step
        votes = {}                                     # from each character to the next one of its word
        for a, b in zip(mine, mine[1:]):
            if b[3] != a[3] + 1 or a[2] == " " or b[2] == " ":
                continue
            dx = (b[1][0] + b[1][2] - a[1][0] - a[1][2]) / 2
            dy = (b[1][1] + b[1][3] - a[1][1] - a[1][3]) / 2
            step = (0, 1 if dy > 0 else -1) if abs(dy) >= abs(dx) else (1 if dx > 0 else -1, 0)
            votes[step] = votes.get(step, 0) + 1
        if not votes:
            return [], upright
        along = max(votes, key=votes.get)
        if 5 * votes[along] < 4 * sum(votes.values()):
            return [], upright
    frame = (along, (along[1], -along[0]))             # the next line lies a quarter turn clockwise of the text's run
    out = []
    for _, box, c, k in mine:
        x0, y0, x1, y1 = _framed(box, frame)
        if y1 - y0 > 0:
            out.append((x0, x1, (y0 + y1) / 2, y1 - y0, c, k))
    return out, frame


def _framed(box, frame):
    """A box in page points -> (x0, y0, x1, y1) in the frame the page's text is read in (upright text: unchanged)."""
    (ax, ay), (dx, dy) = frame
    xs = [x * ax + y * ay for x in (box[0], box[2]) for y in (box[1], box[3])]
    ys = [-(x * dx + y * dy) for x in (box[0], box[2]) for y in (box[1], box[3])]
    return min(xs), min(ys), max(xs), max(ys)


def _lines(chars):
    """Characters -> lines, top to bottom, each its characters left to right. A character joins the line whose
    middle is nearest, within LINE of the larger type size of the two; a line's middle is that of its largest type
    (a superscript note mark printed first does not set it)."""
    lines = []                                         # [middle y, size, [chars]]
    for ch in sorted(chars, key=lambda r: (-r[2], r[0])):
        if ch[4] == " ":
            continue
        best = None
        for ln in lines[-6:]:                          # sorted top to bottom: only the last lines can be near
            d = abs(ln[0] - ch[2])
            if d <= LINE * max(ln[1], ch[3]) and (best is None or d < best[0]):
                best = (d, ln)
        if best is None:
            lines.append([ch[2], ch[3], [ch]])
            continue
        ln = best[1]
        ln[2].append(ch)
        if ch[3] > 1.05 * ln[1]:
            ln[0], ln[1] = ch[2], ch[3]
    for sp in (ch for ch in chars if ch[4] == " "):    # a real space, on the line it is printed in
        for ln in lines:
            if abs(ln[0] - sp[2]) <= LINE * max(ln[1], sp[3]):
                ln[2].append(sp)
                break
    return [sorted(ln[2], key=lambda r: (r[0], r[1])) for ln in sorted(lines, key=lambda l: -l[0])]


def _words(chars):
    """One line's characters, left to right -> its words, each the list of its characters: a new word where a real
    space is printed or where the gap to the character before is wider than GAP of the type size."""
    out, prev, fresh = [], None, True
    for ch in chars:
        x0, x1, size, c = ch[0], ch[1], ch[3], ch[4]
        if c == " ":
            fresh = True
            continue
        if fresh or prev is None or x0 - prev[0] > GAP * max(size, prev[1]):
            out.append([])
        out[-1].append(ch)
        fresh = False
        if prev is None or x1 >= prev[0]:
            prev = (x1, size)
    return out


def _line_text(chars):
    """One line's characters -> its text, a space between its words."""
    return " ".join("".join(ch[4] for ch in w) for w in _words(chars))


def _open(pdf_bytes):
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    return pdfium.PdfDocument(bytes(pdf_bytes)), raw


def visual_texts(pdf_bytes, limit=PAGES):
    """{page: text} of a PDF as its pages show it: each line of text is one printed line, read left to right, its
    cells apart (pypdfium2's character boxes; see the module doc and _page_chars). {} when the PDF cannot be read."""
    import hashlib
    if not pdf_bytes:
        return {}
    key = (hashlib.sha256(bytes(pdf_bytes)).hexdigest(), limit)
    if key in _VISUAL:
        return dict(_VISUAL[key])
    try:
        doc, raw = _open(pdf_bytes)
    except Exception:
        return {}
    out = {}
    try:
        for i in range(min(len(doc), limit)):
            try:
                chars, _ = _page_chars(doc[i].get_textpage(), raw)
                out[i + 1] = "\n".join(t for t in (_line_text(ln) for ln in _lines(chars)) if t)
            except Exception:
                out[i + 1] = ""
    finally:
        doc.close()
    if len(_VISUAL) > 4:
        _VISUAL.clear()
    _VISUAL[key] = out
    return dict(out)


class _Turned:
    """A page (or one of its top-level objects) as pdf_overline._bars reads it, with every point placed in the frame
    the page's text is read in: _bars finds the strokes that lie ALONG the text, whichever way the text runs."""

    def __init__(self, inner, frame):
        self._inner, self._frame = inner, frame

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def get_objects(self, *a, **k):
        for o in self._inner.get_objects(*a, **k):
            yield _Turned(o, self._frame) if not getattr(o, "level", 0) else o

    def get_matrix(self):
        from . import pdf_overline as OV
        (ax, ay), (dx, dy) = self._frame
        m = OV._then(self._inner.get_matrix().get(), (ax, -dx, ay, -dy, 0, 0))
        return type("Placed", (), {"get": staticmethod(lambda: m)})()


def visual_bars(pdf_bytes, pages):
    """pin_text.bar_rows for the page's printed lines: {page: lines}, each line its words left to right, [(x, word,
    barred)], the words as visual_texts splits them (bar_rows takes pdfium's own words, which follow the content
    stream: a column of pin numbers written in one go is one word there, '12345678', and the bar over a name on the
    row of pin 6 is then not found). barred as bar_rows says it: a thin line drawn over the word (over its own letters
    when a smaller subscript follows), a font that draws the bar, or overline characters in the text. {} when the
    PDF cannot be read."""
    try:
        import ctypes
        from . import pdf_overline as OV
        doc, raw = _open(pdf_bytes)
    except Exception:
        return {}
    out = {}
    try:
        for p in pages:
            if not isinstance(p, int) or not 1 <= p <= len(doc):
                continue
            try:
                page = doc[p - 1]
                tp = page.get_textpage()
                chars, frame = _page_chars(tp, raw)
                drawn = OV._bars(page if frame[0] == (1, 0) else _Turned(page, frame))
                buf, flags = ctypes.create_string_buffer(256), ctypes.c_int()

                def font_bar(k):
                    raw.FPDFText_GetFontInfo(tp.raw, k, buf, 256, ctypes.byref(flags))
                    return bool(OV.FONT_BAR.search(buf.value.decode("latin-1", "replace")))

                def under(word):
                    box = [_framed(tp.get_charbox(ch[5]), frame) for ch in word]
                    held = type("Boxes", (), {"get_charbox": staticmethod(lambda i: box[i])})
                    return bool(box) and OV._under_bar(held, drawn, 0, len(box))
                lines = []
                for ln in _lines(chars):
                    row = []
                    for word in _words(ln):
                        text = "".join(ch[4] for ch in word)
                        core = [ch for ch in word if ch[4] not in "̅¯"]
                        if not re.search(r"[A-Za-z0-9]", text) or not core:
                            row.append((word[0][0], text, False))
                            continue
                        head = next((k for k, ch in enumerate(core) if ch[3] < 0.9 * core[0][3]), len(core))
                        barred = bool(re.search("[̅¯]", text)) or all(font_bar(ch[5]) for ch in core) \
                            or bool(drawn) and under(core) \
                            or bool(drawn) and 0 < head < len(core) and all(ch[3] < 0.9 * core[0][3] for ch in core[head:]) \
                            and under(core[:head])
                        row.append((word[0][0], re.sub("[̅¯]", "", text) if barred else text, barred))
                    if row:
                        lines.append(row)
                out[p] = lines
            except Exception:
                continue
    finally:
        doc.close()
    return out


def _visual(pdf_bytes, pins, kw):
    """Reader 1: the same check on the page's printed lines, the bars over active-low names read on those lines too.
    The pinout drawings (page_figures) are not read again: the plain check has read them, and one that agreed or
    raised a doubt ended the matter there."""
    texts = visual_texts(pdf_bytes)
    if not any(str(t or "").strip() for t in texts.values()):
        return None
    v = PT.check(texts, pins, bars=lambda pages: visual_bars(pdf_bytes, pages), **kw)
    if v.get("status") == "agreed":
        v["via"] = "the page's printed lines"
    return v


READERS = (_visual,)


def check_pdf(pdf_bytes, pins, pin_count=None, part=None, package=(), blank=False):
    """pin_text.check_pdf, then the further readers of this module where it found no pin table (see the module doc).
    The verdict is pin_text's own unless a further reader agreed: then that reader's, with 'via' saying how the text
    was read."""
    kw = dict(pin_count=pin_count, part=part, package=package, blank=blank)
    v = PT.check_pdf(pdf_bytes, pins, **kw)
    if not pdf_bytes or v.get("status") != "unchecked" or v.get("doubt"):
        return v
    for reader in READERS:
        try:
            w = reader(pdf_bytes, pins, kw)
        except Exception:                              # a reader that breaks confirms nothing
            continue
        if w and w.get("status") == "agreed":
            return w
    return v
