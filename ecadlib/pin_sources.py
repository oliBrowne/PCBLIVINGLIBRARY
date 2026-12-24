"""Further ways of READING the same evidence pin_text reads: the datasheet's own text layer. No model, no network.

check_pdf(pdf_bytes, pins, ...) is pin_text.check_pdf first. A "disagreed" or a doubt from that plain check always
stands. Where its verdict is "unchecked" WITHOUT a doubt (no pin table found in the text as pypdf hands it over),
EVERY further reader below is asked, and their verdicts are taken together (_together):
  * one of them disagrees or has a doubt -> "unchecked" WITH a doubt (never "disagreed", never "agreed"), whatever
    another reader agrees with: one PDF must not confirm two different pin maps. The one exception: what the printed
    lines say about the page of a device-per-column table is settled by this part's own column of that table;
  * else one of them agrees -> "agreed"; else the plain verdict, with the reason a reader refused for when it has one;
  * a reader that raises confirms nothing and lets no other reader confirm: the plain verdict stands.

  visual lines   pypdf follows the PDF's content stream, which glues a table's cells ("422" for three number cells,
                 "1V DD", "7T 2 OUT") and spaces out a name's letters ("A L E R T"). visual_texts() builds each page's
                 text again from where the glyphs are printed (pypdfium2's character boxes): characters on one
                 baseline make a line, a gap wider than a fraction of the type size starts a new cell. The SAME
                 pin_text.check then runs on it, every guard unchanged.
  device column  a pin table with one number column per DEVICE of a family (MCP6001 | MCP6001R | MCP6001U, OPA350 |
                 OPA2350): this part's column is the one under the longest printed device name that begins its part
                 number. The other devices' number cells are taken out of the page's lines (by where they stand under
                 the header's names) and the same check runs on what is left: nothing of another device's column is
                 used. See _own_column for what makes a line such a header.
  pin lists      "NAME (Pin N): ..." / "NAME (Pins 3, 5, 8): ..." paragraphs (Linear / Analog Devices; a device
                 qualifier "(Pin 6 - LTC6655LN)" picks the entry of this part's device) and "N: Name" / "N. Name" /
                 "N) Name" lists under a heading with "Pin" in it (Toshiba's couplers), read as the pin table they
                 are when they give exactly this part's pin numbers, each once (_listed_pins).
  crystal pads   a crystal's or resonator's sheet has no pin table: a note ("#2 and #4 are connected to the cover"), a
                 terminal list ("(1) Input (2) GND (3) Output") or the connection drawing's labels say which pads
                 are the crystal's. crystal_pads() reads each pad's role from them and the symbol must give the same
                 role to every pad (another role for a pad: the reader disagrees). Asked only for a part the part
                 search's description calls a crystal, never an oscillator; the standard pattern only.

An agreement still has to pass these before it counts (_one_table: a further reader's; _held: every one, a library
symbol's too, check_library):
  one table      a printed line that says a pin table's heading twice ("Pin Name Pin Name", "PIN NO. NAME PIN NO.
                 NAME") runs two tables, or one table's columns for two packages, together: pin_text's row reader
                 takes one number per line, so either package's numbers would agree. Nothing is confirmed from such a
                 page. Nor from a page whose rows give one of the symbol's numbers the name of ANOTHER of its pins
                 (two tables on different baselines read as one interleaved table): a doubt.
  other devices  pin_text's own refusal of a table titled for other devices, asked again on the reader's text.
  other packages a table (or its agreeing column, or a drawing's page) headed for other packages than this part's.
  said low       a row that calls its pin active low in words beside a name with no mark: not confirmed.
  bars           the active-low bars as DRAWN on the page (bar_words: which characters of a word a drawn line runs
                 over). pin_text compares whole-name bars only; a name of several functions ("ALERT/TACH", the bar
                 over ALERT alone) is compared here function by function with the symbol's marks ("~{ALERT}/TACH"):
                 a partly barred name the symbol does not mark the same way is a doubt, a symbol with a mark on one
                 function whose row does not show exactly those bars is unchecked, bars that cannot be read confirm
                 nothing.

Before any of that, a pinout drawing that pin_text's figure reader read only in part (fewer numbers paired than the
symbol has leads, its exposed pad not counted) and that agrees with the symbol on every pair it did read is left out
of the plain check: with one name on several pins (GND on 3, 4, 5 and 8) its unread numbers counted as "printed with
other numbers", a false "disagreed" (LTC6655). A part-read drawing that pairs any number with another name stays in,
and still disagrees.
"""
import re

from . import pin_grid as PG
from . import pin_text as PT

PAGES = 80                # as pin_text.page_texts: the pages a pin table is looked for on
GAP = 0.15                # of the type size: a wider gap between two characters on a line is a space (a word space is
#                           0.25 to 0.33 of it, the room between two letters of a word under 0.1)
LINE = 0.45               # of the type size: characters whose middles are nearer than this are on one line (a
#                           subscript sits about 0.25 lower, the next line of a table a whole size)
_VISUAL = {}              # sha256 of a PDF -> visual_texts (the last few PDFs)
_BREAK_HYPHEN = (chr(0xFFFE), chr(2))            # how pdfium gives a hyphen it takes for a word break
_NO_CHAR = "\r\n\x00" + chr(0xFFFE) + chr(0xFFFF)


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
        if c in _BREAK_HYPHEN and not raw.FPDFText_IsGenerated(tp.raw, k):
            c = "-"                                    # a '-' that ends a line of the stream ('VIN-' in a table's cell):
            #                                            pdfium hands it over as a word-break hyphen
        if not c or c in _NO_CHAR:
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


_BARS = {}                # (sha256 of a PDF, page) -> bar_words' lines of that page (the last pages asked for)


def bar_words(pdf_bytes, pages):
    """{page: lines} for the 1-based pages: each printed line its words left to right, [(x, word, barred, over)], the
    words as visual_texts splits them (pin_text.bar_rows takes pdfium's own words, which follow the content stream: a
    column of pin numbers written in one go is one word there, '12345678', and the bar over a name on the row of pin 6
    is then not found).
    barred: as bar_rows says it of the whole word: a thin line drawn over it (over its own letters when a smaller
    subscript follows), a font that draws the bar, or overline characters in the text.
    over: for each character of the word, is a bar over it: a drawn line over its middle (a line just above the word
    and no longer than the word allows: a table's rule runs far past), or an overline character the text carries on
    that letter (_char_marks: 'A' + a combining overline, a macron round it)? A word a line or a font bars as a whole
    has every character set. A bar over ONE function of a name ('ALERT/TACH' with the bar over ALERT) is in `over`
    only; `barred` is about the whole word, and is also set (as pin_text sets it) when only some letters carry an
    overline character: `over` then says which.
    A page that cannot be read is left out, {} when the PDF cannot be opened: its bars are then not known, which is
    not the same as 'no bar drawn'."""
    import hashlib
    try:
        sha = hashlib.sha256(bytes(pdf_bytes)).hexdigest()
    except Exception:
        return {}
    want = [p for p in pages if isinstance(p, int)]
    out = {p: _BARS[(sha, p)] for p in want if (sha, p) in _BARS}
    if len(out) == len(want):
        return out
    try:
        import ctypes
        from . import pdf_overline as OV
        doc, raw = _open(pdf_bytes)
    except Exception:
        return out
    try:
        for p in want:
            if p in out or not 1 <= p <= len(doc):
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

                def boxes(word):
                    return [_framed(tp.get_charbox(ch[5]), frame) for ch in word]

                def under(word):
                    box = boxes(word)
                    held = type("Boxes", (), {"get_charbox": staticmethod(lambda i: box[i])})
                    return bool(box) and OV._under_bar(held, drawn, 0, len(box))

                def over(word):
                    box = boxes(word)
                    left, right = min(b[0] for b in box), max(b[2] for b in box)
                    top, bot = max(b[3] for b in box), min(b[1] for b in box)
                    high = max(top - bot, 1.0)
                    near = [q for q in drawn if q[2] - q[0] <= 1.2 * (right - left) + 4.0
                            and top - 0.3 * high <= q[1] <= top + 0.8 * high]
                    return tuple(any(q[0] <= (b[0] + b[2]) / 2 <= q[2] for q in near) for b in box)
                lines = []
                for ln in _lines(chars):
                    row = []
                    for word in _words(ln):
                        text = "".join(ch[4] for ch in word)
                        core = [ch for ch in word if ch[4] not in "̅¯"]
                        if not re.search(r"[A-Za-z0-9]", text) or not core:
                            row.append((word[0][0], text, False, (False,) * len(text)))
                            continue
                        head = next((k for k, ch in enumerate(core) if ch[3] < 0.9 * core[0][3]), len(core))
                        whole = all(font_bar(ch[5]) for ch in core) or bool(drawn) and under(core) \
                            or bool(drawn) and 0 < head < len(core) and all(ch[3] < 0.9 * core[0][3] for ch in core[head:]) \
                            and under(core[:head])                 # a font or a line bars the word as a whole
                        barred = bool(re.search("[̅¯]", text)) or whole
                        if barred or len(core) != len(word):
                            text = "".join(ch[4] for ch in core)
                        lined = over(core) if drawn else (False,) * len(core)
                        row.append((word[0][0], text, barred, (True,) * len(core) if whole else
                                    tuple(a or b for a, b in zip(lined, _char_marks(word)))))
                    if row:
                        lines.append(row)
                out[p] = lines
                if len(_BARS) > 24:
                    _BARS.clear()
                _BARS[(sha, p)] = lines
            except Exception:
                continue
    finally:
        doc.close()
    return out


def _char_marks(word):
    """One word's characters (_page_chars) -> for each that is no overline character itself: does the text carry an
    overline character on it? In the order the text gives them: a combining overline or a macron right after the
    letter ('R' + overline, Allegro's 'R¯'), or a macron right before it ('¯R¯': one round each letter). Where the
    marks stand some other way, some letters of a name come out marked and some not: what that marks is then not
    known (_word_parts), never 'no bar'."""
    seq = sorted(word, key=lambda ch: ch[5])
    marked = set()
    for k, ch in enumerate(seq):
        if ch[4] in "̅¯":
            continue
        if k + 1 < len(seq) and seq[k + 1][4] in "̅¯" or k and seq[k - 1][4] == "¯":
            marked.add(ch[5])
    return tuple(ch[5] in marked for ch in word if ch[4] not in "̅¯")


def visual_bars(pdf_bytes, pages):
    """pin_text.bar_rows for the page's printed lines: {page: lines}, each line its words left to right, [(x, word,
    barred)] (bar_words without the character-by-character part). {} when the PDF cannot be read."""
    return {p: [[w[:3] for w in ln] for ln in lines] for p, lines in bar_words(pdf_bytes, pages).items()}


# ---------------------------------------------------------------- one table, or two that the lines run together?
# pin_text's row reader takes ONE run of number cells per line and the words by it. On the page's printed lines that
# is not enough to know whose numbers a row gives (review 2026-12-09, HIGH 2 and 3):
#   - two packages' tables side by side come out as one line a row, '2 IN- 2 OUT': both names are 'by' the number 2;
#   - a table with a Pin / Name pair of columns per package ('Pin Name Pin Name Description', Cypress): only the
#     first pair's numbers are ever the row's;
#   - side by side with rows on other baselines, or one below the other, the two tables' rows come in turn ('1 OUT',
#     '1 VDD', '2 IN-', '2 OUT'): each name is printed with either package's number somewhere.
# The heading tells the first two (_repeated_heading), the rows the third (_second_names).
_HEADING = re.compile(r"(?i)^(?:pin|terminal|lead|ball|pad|no|n[°º]|num|number|name|symbol|signal|function|description|"
                      r"type|configuration|assignment|designation|mnemonic)$")


def _repeated_heading(text):
    """The first printed line of a page's text that says a table heading twice: the same two heading words, one after
    the other, twice on the line ('PIN NAME PIN NAME', 'Pin No. Symbol Pin No. Symbol', '... Pin Functions ... Pin
    Functions'); None when no line does. 'Pin Name Pin Type Description' (the pin's name, the pin's type) repeats no
    pair."""
    for line in str(text or "").splitlines():
        words = []
        for w in line.split():
            w = w.strip(".:;,()|*").lower().rstrip("#")
            words.append(w[:-1] if len(w) > 3 and w.endswith("s") else w)
        pairs = [(a, b) for a, b in zip(words, words[1:]) if _HEADING.match(a) and _HEADING.match(b)]
        if len(set(pairs)) < len(pairs):
            return line
    return None


def _other_titles(lines, part):
    """{line index: does this pin-table title name only OTHER devices than `part`} for the lines that are such a
    title ('Pin Functions - UCC27512'); a title that names a package ('Pin Functions: SOT23-5') names no device."""
    out = {}
    for k, line in enumerate(lines):
        devices = {d for d in PT._titled_for(line) if not PT._family(d) and not PT.package_words(d)}
        if devices:
            out[k] = not PT._is_part(devices, part)
    return out


_TYPE_WORD = r"(?:AI|AO|AIO|DI|DO|DIO|PI|PO|IO|OD|OC|AP|DP|PWR|GND|ANALOG|DIGITAL|POWER|GROUND|INPUT|OUTPUT|SUPPLY|SIGNAL|[IOPGADS])"
_TYPE_CELL = re.compile(r"(?i)^(?:" + _TYPE_WORD + r"(?:[/,&]" + _TYPE_WORD + r")*,?|[-\u2013\u2014])$")   # a pin table's type column
_NO_PIN = re.compile(r"^[-\u2013\u2014]+$")
_PIN_LIKE = re.compile(r"^[~/\\]?[A-Z][A-Z0-9_/+#\-]{0,9}$")          # a cell that may be a pin's name (BYP, NR, SENSE, OUT-)


def _second_names(text, col, pins, part=None, known=False):
    """The rows of a page's text (pin_text._rows) that give one of this symbol's pin numbers, in number column `col`,
    the name of ANOTHER of the symbol's pins as the row's own name (its leading words), as ['N NAME']: the rows of a
    second table (another package's, another device's) that the page prints beside or below the one the pins agreed
    with. Rows under a pin-table title that names only other devices are that device's (_other_titles), told apart
    by the title. A number in a sentence ('3 V VDD supply') names no row.
    The row's name is another pin's too when only its class is (VI / VO read from a table that prints IN / OUT: the
    sibling's table prints them the other way round; pin_text.loose_names), after a type cell ('1 I IN+'), and when
    the row calls a pin the symbol names not connected ('4 NC' of the fixed version over '4 FB' of the adjustable).
    A row whose name is none of the symbol's ('4 BYP' over '4 FB') counts where the page prints the pins twice: at
    least half of the named pins, and two, each with their own number in two rows (else it may be any numbered line).
    A row with fewer number cells than the agreeing table has is read in its last one; a no-connect row of that same
    table with fewer (_breaks: no heading between) is another column's, and left out only when the agreeing column is
    known to be this part's (known: the header names it): under 'ADJ | FIXED' the row 'NC - 4' may be this part's. A
    list that numbers three pins or more above this symbol's highest, and gives some of the symbol's names there, is a
    bigger package's (a 20-pin LCCC drawing over an 8-pin table); one that has all the names within this symbol's
    numbers is this package's own, whatever stands under it. A drawing's line whose left label carries its own pin's
    number ('3IN+ 4 IN-') gives the number after it to the label on the right, also one the symbol has no pin of
    ('2GND 5 NC', '3IN+ 4 BYP')."""
    at, own = [], {}
    rows, lines = PT._rows(text, at), PT._joined_lines(text)
    for n, nm in pins:
        if PT.norm_name(nm) and not PT.NC.match(str(nm or "").strip()):
            own.setdefault(PT.norm_name(nm), set()).add(str(n).strip())
    loose = PT.loose_names([(n, nm) for n, nm in pins if PT.norm_name(nm) in own])
    classes = {PT.loose_class(nm): PT.norm_name(nm) for _, nm in pins if PT.norm_name(nm) in loose and PT.loose_class(nm)}
    named = {n for ns in own.values() for n in ns}
    numbers = {str(n).strip() for n, _ in pins}
    other = _other_titles(lines, part) if part else {}
    out, others, twice = [], [], {}
    cut = PT._breaks(text, rows)
    table = lambda k: sum(1 for b in cut if b <= k)        # which table of the page row k stands in
    wide = {}
    for k in {k for ks in _pin_rows(rows, col, pins).values() for k in ks}:      # ... and how many number cells its rows
        wide[table(k)] = max(wide.get(table(k), 0), len(rows[k][1]))             # of this symbol's pins have
    most = max((int(n) for n in numbers), default=0) if all(n.isdigit() for n in numbers) else 0
    above = [table(k) for k, (_, nums) in enumerate(rows) if most and nums[0][0] == 0 and len(nums) == 1
             and any(n.isdigit() and int(n) > most for n in PT._numbers(nums[0][1]))]
    bigger = {t for t in above if above.count(t) >= 3 and t not in wide}
    for t in list(bigger):
        at_nums = {nm: set() for nm in own}                # the numbers that table gives the symbol's names
        for k, (cells, nums) in enumerate(rows):
            if table(k) == t and nums[0][0] == 0:
                for nm in {PT.norm_name("".join(cells[nums[-1][0] + 1:][:j])) for j in (1, 2, 3)} & set(own):
                    at_nums[nm] |= {int(n) for n in PT._numbers(nums[0][1]) if n.isdigit()}
        if not any(n > most for ns in at_nums.values() for n in ns) or all(any(n <= most for n in ns) for ns in at_nums.values()):
            bigger.discard(t)

    def glued(cell):
        """'3IN+' is pin 3's own label: its number and the name the symbol gives it."""
        m = re.match(r"^(\d{1,3})(\D.*)$", cell)
        return bool(m) and any(m.group(1) in own[nm] and (PT.norm_name(m.group(2)) == nm or PT.loose_class(m.group(2))
                               and classes.get(PT.loose_class(m.group(2))) == nm) for nm in own)
    theirs = bool(part) and _nc_of_others(text, part)
    for k, ((cells, nums), li) in enumerate(zip(rows, at)):
        if table(k) in bigger:
            continue
        num = nums[min(col, len(nums) - 1)][1] if nums else ""
        if not num or col >= len(nums) and any(_NO_PIN.match(c) for c in cells[max(nums[0][0] - 1, 0):nums[-1][0] + 2]):
            continue                                       # (a dash: this package has no such pin)
        words = cells[:nums[0][0]] or cells[nums[-1][0] + 1:][:5]
        drawn = len(nums) == 1 and nums[0][0] == 1 and glued(cells[0])
        if drawn:
            words = cells[2:][:3]
        while len(words) > 1 and _TYPE_CELL.match(words[0]) and PT.norm_name(words[0]) not in own:
            words = words[1:]
        words = words[:3] if nums[0][0] == 0 else words
        spelt = ["".join(words[:j]) for j in range(1, min(len(words), 3) + 1)]
        lead = {PT.norm_name(w) for w in spelt} & set(own) or {classes[c] for c in map(PT.loose_class, spelt) if c in classes}
        if other.get(max((t for t in other if t < li), default=-1)):
            continue
        if not lead:
            if any(PT.NC.match(w) for w in spelt):
                if drawn and theirs:                       # (the drawing of the device whose pins the text says these are)
                    continue
                if known and nums[0][0] and len(nums) < wide.get(table(k), 0):
                    continue
                out += [f"{n} NC" for n in PT._numbers(num) if n in named]
            elif drawn:                                # (part of the symbol's name for that pin is that name: 'IN-' for
                out += [f"{n} {words[0]}" for n in PT._numbers(num) if n in named and words and _PIN_LIKE.match(words[0])     # IN-/SD)
                        and not any(n in ns and (nm.startswith(w) or w.startswith(nm)) for nm, ns in own.items() for w in map(PT.norm_name, spelt))]
            elif words and _PIN_LIKE.match(words[0]):
                others += [f"{n} {words[0]}" for n in PT._numbers(num) if n in named]
            continue
        for n in PT._numbers(num):
            if n in numbers and not any(n in own[nm] for nm in lead):
                out.append(f"{n} {sorted(lead)[0]}")
            elif n in numbers and not drawn:           # (a drawing beside the table is no second table)
                twice[n] = twice.get(n, 0) + 1
    return out + (others if sum(k > 1 for k in twice.values()) >= max(2, len(named) / 2) else [])


def _second_pairs(text, col, pins):
    """The rows of a page's text (pin_text._rows) that give one of this symbol's pin numbers in number column `col`
    and then, after the row's own number and name, print ANOTHER pin-number cell of this symbol with one of the
    symbol's names right after or right before it, as ['2 IN- ... 2 OUT']: two tables side by side on one printed
    line, whatever their headings say (second review 2026-12-09, HIGH 3: '2 IN- 2 OUT' under 'Pin Label Pin Label',
    under two package titles, under no heading at all; the right-hand table printing its name first, '1 OUT VDD
    1'). The row reader takes the first number and the words by it: either table's numbers would agree."""
    numbers = {str(n).strip() for n, _ in pins}
    names = {PT.norm_name(nm) for _, nm in pins} - {""}
    out = []
    for cells, nums in PT._rows(text):
        if col >= len(nums) or not set(PT._numbers(nums[col][1])) & numbers:
            continue
        rest = cells[nums[-1][0] + (2 if nums[0][0] == 0 else 1):]     # (number first: its name is the next cell)
        for k, cell in enumerate(rest):
            if not PT._CELL_NUM.match(cell) or not set(PT._numbers(cell)) & numbers:
                continue
            by = {PT.norm_name("".join(rest[k + 1:k + 1 + j])) for j in (1, 2, 3)} \
                | {PT.norm_name("".join(rest[max(k - j, 0):k])) for j in (1, 2, 3)}
            if by & names:
                out.append(" ".join(cells[:nums[-1][0] + 2]) + " ... " + " ".join(rest[max(k - 1, 0):k + 2]))
                break
    return out


def _column_known(v, text="", pins=(), part=None, package=()):
    """Does the table's header tell that the agreeing number column is this part's: the verdict says so (its package's or
    its device's column), or every line of the page's text with one package name or package code for each number column
    ('NAME DBV DRY', 'DFN SOT-23-5 Symbol') has this part's over that column (pin_grid.column_is)? True too where every
    column has the same numbers. None: the table has one number column."""
    if "the header names one " in f"{v.get('where') or ''} {v.get('via') or ''}":
        return True
    from . import mpn_decode as MD
    each, head = _own_rows(text, v.get("column") or 0, pins)
    each = _but_the_tab(text, each)
    col, width = v.get("column") or 0, max(map(len, each.values()), default=0)
    if width < 2:
        return None
    if all(len(c) == width and len({tuple(PT._numbers(x)) for x in c}) == 1 for c in each.values()):
        return True                                    # (every column has the same numbers: whose is whose does not matter)
    said = []
    for line in head:
        words = line.split()
        named = [i for i, w in enumerate(words) if PT._family(w) or w in MD.TI_CODES]
        if len(named) == width and named[-1] - named[0] == width - 1 and len(words) <= width + 6 and "," not in line:
            said.append(PG.column_is(words[named[col]], part, package))
    if said:
        return all(said)
    # a heading over several lines ('D, DB, N,' 'NS, PW, J,' 'or W' over one column and 'FK' over the next): which name
    # stands over which column is not in the text, but this part's package is one of them, and every other column goes
    # past its last pin by more than an exposed pad (TI's '1A 1 2 ... VCC 14 20': SOIC-14 and LCCC-20)
    top = lambda k: max((int(x) for c in each.values() for x in PT._numbers(c[k])), default=0)
    leads = PG._leads(package)
    return len(leads) == 1 and all(len(c) == width for c in each.values()) and top(col) <= max(leads) \
        and all(top(k) > max(leads) + 1 for k in range(width) if k != col) and _heads_name(
            _own_rows(text, col, pins, top=True)[1], part, package)


def _heads_name(head, part, package):
    """Do the lines over a pin table's rows name this part's package among its columns' names, and nothing but package
    names and codes, header words, titles and sentences? A device's name ('XYZ6001U XYZ6002') or another column's ('PAGE')
    says no."""
    from . import mpn_decode as MD
    named = False
    for line in head:
        words = [w for w in re.split(r"[\s,/]+", re.sub(r"\(\d\)", " ", line.replace("I/O", " "))) if w]
        if not words or _PIN_TITLE.search(line) or len(words) > 6:
            continue
        for w in words:
            if PT._family(w) or PT.package_words(w) or w in MD.TI_CODES:
                named = named or PG.column_is(w, part, package) is True
            elif not (_HEADED.match(w) or w.lower() in ("or", "and") or re.fullmatch(r"[A-Z]{1,3}", w)):   # (a code: 'NS', 'FK')
                return False
    return named


def _own_rows(text, col, pins, top=False):
    """The agreeing table of a page's text: ({(number, name): the number cells of its row}, the printed lines over its first
    row, back to the table before; top: over the table's first row, whichever pin's). The table is the stretch of rows between two headings (pin_text._breaks) that has
    a row for every pin; where none has, every row that names a pin with its number."""
    at = []
    rows, lines, cut = PT._rows(text, at), PT._joined_lines(text), PT._breaks(text)
    table = lambda k: sum(1 for b in cut if b <= k)
    hits = {pin: ks for pin, ks in _pin_rows(rows, col, pins).items() if ks}
    if not hits:
        return {}, []
    whole = set.intersection(*[{table(k) for k in ks} for ks in hits.values()])
    if whole:
        hits = {pin: [k for k in ks if table(k) in whole] for pin, ks in hits.items()}
    first = min(k for ks in hits.values() for k in ks)
    while top and first and table(first - 1) == table(first) and at[first] - at[first - 1] <= 3:
        first -= 1                                     # (top: rows of pins not asked for stand over them)
    cells = lambda k: [x for _, x in rows[k][1] if x]
    return {pin: max((cells(k) for k in ks), key=len) for pin, ks in hits.items()}, \
        lines[at[first - 1] + 1 if first else 0:at[first]]


def _but_the_tab(text, each):
    """_own_rows' rows without the pin that is the metal tab: the table calls it TAB in every number column, beside the
    lead it is joined to ('OUTPUT 2, TAB 2, TAB 2, TAB'), and only a drawing of the page gives it a number of its own (TI's
    LM317 in SOT-223: 'OUTPUT 4'). Only when it is the one pin with fewer number cells, numbered after every lead, and
    called as that lead is."""
    width = max(map(len, each.values()), default=0)
    short = [pin for pin, cells in each.items() if len(cells) < width]
    if width < 2 or len(short) != 1:
        return each
    n, nm = short[0]
    leads = {m: x for m, x in each if m != n}
    twin = [m for m, x in leads.items() if PT.norm_name(x) == PT.norm_name(nm)]
    if len(twin) != 1 or not n.isdigit() or not all(m.isdigit() and int(m) < int(n) for m in leads):
        return each
    row = re.compile(rf"\s*{re.escape(nm)}\s+" + r"\s+".join([rf"{twin[0]}\s*(?:,|/|and|&)\s*TAB"] * width) + r"(?![\w,])", re.I)
    return {k: v for k, v in each.items() if k != short[0]} if any(row.match(ln) for ln in str(text or "").splitlines()) else each


def _uneven_columns(text, col, pins):
    """The rows of an agreeing table with two number columns or more that have a number for one column only ('FB 4 -' beside
    'NC - 4' under ADJ | FIXED), as ['4 FB']: the columns are not alike, so whose the agreeing one is matters. [] when
    most of the pins' rows have one number."""
    each = {pin: len(cells) for pin, cells in _but_the_tab(text, _own_rows(text, col, pins)[0]).items()}
    wide = max((w for w in set(each.values()) if 2 * sum(e >= w for e in each.values()) >= len(each)), default=0)
    return [f"{n} {nm}" for (n, nm), w in each.items() if w < wide] if wide > 1 else []


def _two_rails(text, col, pins):
    """Two pins of one symbol name (a supply, an input or an output matched by its class only) whose rows print different
    names ('VS' on the rows V+ and VCC), as 'pin 1 V+ and pin 2 VCC', or ''. An amplifier's many + and - are no such pins."""
    rows, by = PT._rows(text), {}
    for (n, nm), ks in _pin_rows(rows, col, pins).items():
        kind = PT.loose_class(nm)
        if ks and kind not in (None, "+", "-"):
            said = {w for k in ks for w in PT._row_names(*rows[k]) if PT.loose_class(w) == kind}
            for m, other in by.setdefault(PT.norm_name(nm), []):
                if said and other and not said & other:
                    return f"pin {m} {min(other)} and pin {n} {min(said)}"
            by[PT.norm_name(nm)].append((n, said))
    return ""


_NC_FOR = re.compile(r"((?:[A-Z]{1,6}\d{2,}[A-Za-z0-9]*(?:\s*(?:,|/|&|and)\s*)*)+)\s*:\s*([^:]*)")


def _nc_of_others(text, part):
    """Does the page's text say in words that the pins it calls not connected are another device's ('SN65HVD232: No
    Connect'), and what they are for this one's ('SN65HVD230 and SN65HVD231: reference output')?"""
    said = [(set(_DEVICE_WORD.findall(m.group(1))), bool(re.match(r"(?i)no(?:t|\s+internal(?:ly)?)?\s*connect", m.group(2))))
            for m in map(_NC_FOR.search, str(text or "").splitlines()) if m]
    mine = device_of(sorted(set().union(*[d for d, _ in said])), part) if said else None
    return bool(mine) and any(nc for _, nc in said) and not any(nc and mine in d for d, nc in said) \
        and any(mine in d and not nc for d, nc in said)


def _foreign_entries(text, col, pins, part):
    """The pins whose every row on the page is a paragraph for another device ('OUT (Pin 1 - ABC6001U): ...' for an
    ABC6001T), as ['1 OUT']: device names inside the brackets of the paragraph's head, none of them this part's."""
    at = []
    rows, lines = PT._rows(text, at), PT._joined_lines(text)

    def devices(line):
        head = line.split(":")[0]
        if not _PROSE_ANY.search(head):
            return set()
        return {d for b in re.findall(r"\(([^()]*)", head) for d in _DEVICE_WORD.findall(b) if not PT._family(d) and not PT.package_words(d)}
    said = {k: devices(lines[at[k]]) for k in range(len(rows))}
    mine = device_of(sorted(set().union(*said.values())), part) if any(said.values()) else None
    return [f"{n} {nm}" for (n, nm), ks in _pin_rows(rows, col, pins).items() if ks and all(said[k] and mine not in said[k] for k in ks)]


_TWICE = ("page {}'s table agrees, but the page also prints {} (a second table: another package or device?): which table is "
          "this part's is not in the text")


def _one_table(texts, v, pins, part, package=()):
    """A further reader's agreement `v` with rows of the printed lines `texts` -> None when it stands, else the
    verdict in its place (marked refused): 'unchecked' when a line of its page says a table heading twice (which
    numbers are this part's the row reader cannot tell); with a doubt when a row of the page carries a second pin
    number and name of the symbol's after its own (_second_pairs: two tables side by side), or when its rows give a
    pin number another of the symbol's names as well (_second_names: a second table beside or below): which table
    is this part's is not in the text."""
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins or ()]
    for p in _pages(v):
        line = _repeated_heading(texts.get(p))
        if line:
            return {"status": "unchecked", "page": p, "refused": True,
                    "why": f"page {p} prints a table heading twice on one line ('{line[:60]}'): two tables side by side, "
                           "or a pair of columns per package, which a reader of one number column per line cannot tell apart"}
    for p in _pages(v):
        beside = _second_pairs(texts.get(p), v.get("column") or 0, pins)
        if beside:
            return {"status": "unchecked", "page": p, "doubt": True, "refused": True,
                    "why": f"page {p}'s table agrees, but its rows carry a second pin number and name on the same line "
                           f"('{beside[0][:60]}': two tables side by side, another package or device?): which table is "
                           "this part's is not in the text"}
        twice = _second_names(texts.get(p), v.get("column") or 0, pins, part, _column_known(v, texts.get(p), pins, part, package))
        if twice:
            return {"status": "unchecked", "page": p, "doubt": True, "refused": True,
                    "twice": True, "why": _TWICE.format(p, ", ".join(twice[:4]))}
    return None


def _contradicted(v):
    """What the rest of the PDF's text says against a reader whose own table agreed (this part's device column, its
    pin list), as that agreement refused with a doubt: one PDF's text gives two pin maps (_together keeps it)."""
    return {"status": "unchecked", "doubt": True, "refused": True, "page": v.get("page"), "why": v.get("why")}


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
        held = _one_table(texts, v, pins, kw.get("part"), kw.get("package") or ()) or _held(pdf_bytes, v, pins, kw.get("part"), package=kw.get("package"))
        if held:
            return held
        several = _several_columns(texts, v, pins)
        if several and not _column_known(v, texts.get(v.get("page")), pins, kw.get("part"), kw.get("package") or ()):
            w = PG.check(pdf_bytes, pins, kw.get("part"), kw.get("package") or ()) or {}
            if w.get("status") != "agreed" or v.get("page") not in w["pages"]:
                return {"status": "unchecked", "page": v.get("page"), "refused": True,
                        "why": f"page {v.get('page')}'s printed lines agree, but its pin table has several number columns ('{several[:60]}') "
                               "and the text does not say which is this part's"}
    return v


def _several_columns(texts, v, pins):
    """The printed line that shows the agreeing table has two number columns or more, or '' (LINES_CONFIRM): a line of
    the table, or up to NEAR_HEADER lines over it, with two pin cells side by side, an empty cell's dash counted as one, or a
    header that names two devices, two packages or two pin-number columns. A page whose lines are not found again: said so too."""
    from . import mpn_decode as MD
    numbers = {str(n).strip() for n, _ in pins}
    names = {PT.norm_name(nm) for _, nm in pins} - {""}
    found = False
    for p in _pages(v):
        said = [ln.split() for ln in str(texts.get(p) or "").splitlines()]
        rows = [k for k, ws in enumerate(said) if any(w.strip(",") in numbers for w in ws)
                and any(PT.norm_name("".join(ws[i:j]).strip(",")) in names or PT.norm_name(ws[i].strip(",")) in names
                        for i in range(len(ws)) for j in range(i + 1, i + 4))]
        if not rows:
            continue
        found = True
        for k in range(max(0, rows[0] - NEAR_HEADER), rows[-1] + 1):
            ws = said[k]
            cell = [bool(_PLAIN_CELL.match(w)) or w in PT.EMPTY for w in ws]
            pairs = [i for i in range(len(ws) - 1) if cell[i] and cell[i + 1] and not ws[i].endswith(",")]
            if k >= rows[0] and any(ws[i] not in PT.EMPTY or ws[i + 1] not in PT.EMPTY for i in pairs):
                return " ".join(ws)
            heads = [w.strip("(),;:") for w in ws]
            if k < rows[0] and len(ws) <= 14 and (
                    len({w for w in ws if _DEVICE_WORD.fullmatch(w) and not PT._family(w)}) >= 2
                    or len({PT._family(w) for w in heads} - {""}) >= 2 or sum(w in MD.TI_CODES and len(w) > 1 for w in heads) >= 2
                    or sum(bool(re.fullmatch(r"(?i)no\.?|number|pins?#?", w)) for w in heads) >= 3):
                return " ".join(ws)
    return "" if found else "its lines were not found again"


def visual_lines(pdf_bytes, pages):
    """{page: lines} for the 1-based pages: each printed line its words left to right, [(x0, x1, word, type size,
    y)] in the frame the page's text is read in, y the height the word stands at (visual_texts is these words
    joined). {} when the PDF cannot be read."""
    try:
        doc, raw = _open(pdf_bytes)
    except Exception:
        return {}
    out = {}
    try:
        for p in pages:
            if not isinstance(p, int) or not 1 <= p <= len(doc):
                continue
            try:
                chars, _ = _page_chars(doc[p - 1].get_textpage(), raw)
                out[p] = [[(w[0][0], max(ch[1] for ch in w), "".join(ch[4] for ch in w), max(ch[3] for ch in w), w[0][2])
                           for w in _words(ln)] for ln in _lines(chars)]
            except Exception:
                continue
    finally:
        doc.close()
    return out


_DEVICE_WORD = re.compile(r"[A-Z]{1,6}\d{2,}[A-Za-z0-9]*")       # a device name as a header prints it (pin_text._DEVICE)
_HEAD_WORD = re.compile(r"(?i)^(?:PINS?|NAMES?|NO\.?|NUMBER|SYMBOL|FUNCTION|DESCRIPTION|TYPE|I/O|DEVICE)$")
_PLAIN_CELL = re.compile(r"^\d{1,3},?$")                           # a pin number, or one of a list ('1,' of '1, 5, 8')
_LIST_NAME = re.compile(r"(?<=[^\d\s,]),$")                       # 'VOUT,' of a name cell that lists 'VOUT, VOUTA'


def device_of(names, part):
    """The one printed device name that is this part's: the longest of `names` that begins the part number (letters
    and digits compared; an X in a printed name stands for any one character, 'MCP41X1'; a trailing lower-case x is
    the name's own wildcard, 'TL071x'). None when no name begins it, or when the longest one is printed twice (one
    device over two columns: which is this part's is not in the name). None too when the part's number goes on in a digit
    right after the name ('MCP602' and MCP6021: another device; a name's own trailing x is its wildcard), and when the
    header names a variant of this device by one more letter ('MCP6001', 'MCP6001U') and the part number goes on in a
    letter that is neither (MCP6001R; T is tape and reel)."""
    p = re.sub(r"[^A-Z0-9]", "", str(part or "").upper())

    def key(name):
        return re.sub(r"[^A-Z0-9]", "", re.sub(r"x+$", "", str(name)).upper())

    def begins(name):
        n = key(name)
        return 4 <= len(n) <= len(p) and all(a == b or a == "X" for a, b in zip(n, p))
    hits = [n for n in names if begins(n)]
    if not hits:
        return None
    best = max(len(key(n)) for n in hits)
    longest = [n for n in hits if len(key(n)) == best]
    if len(longest) != 1:
        return None
    name, raw = longest[0], str(part or "").upper()
    ends = [m.end() for m in re.finditer(r"[A-Z0-9]", raw)][best - 1]
    after = raw[ends:ends + 1]
    if after.isdigit() and key(name)[-1:].isdigit() and not str(name).endswith("x"):
        return None
    if after.isalpha() and after != "T" and any(len(key(n)) == best + 1 and key(n).startswith(key(name))
                                                and key(n)[-1].isalpha() for n in names):
        return None
    return name


NEAR_HEADER = 8           # printed lines: a table's first row stands at most this far under its header
ROW_GAP = 1.75            # a line this many of the table's row steps under the row before it is past a blank gap
FIRST_GAP = 3.0           # ... or, before two rows are known, this many type sizes under the first row


def _device_header(line):
    """The device names of a line that may be a pin table's header with one number column per device, as (x0, x1,
    name, size), or None. Such a line prints two or more different device names, each a word of its own (a title
    that lists the family, 'OPA350, OPA2350, OPA4350', has commas), and nothing else but header words (NAME, NO.,
    I/O, DESCRIPTION ...) and package names ('OPA4350 SO-14'). Whether it IS a table's header, the rows under it
    say (_own_column)."""
    devs = [w for w in line if _DEVICE_WORD.fullmatch(w[2]) and not PT._family(w[2])]
    if len({w[2] for w in devs}) < 2:
        return None
    if any(not (w in devs or _HEAD_WORD.match(w[2]) or PT._family(w[2]) or PT.package_words(w[2])) for w in line):
        return None
    return devs


def _own_column(lines, part):
    """A page's printed lines (visual_lines) -> (the page's text with the other devices' number cells taken out, this
    part's device name as the header prints it), or None when the page has no pin table headed by device names with
    one that is this part's (device_of).
    Below the header, a number cell (or a dash) that stands under the header's device and package names is this
    part's when its middle is under this part's own name (give or take one type size) and nearer to it than to any
    other device's name, and another device's otherwise: those are left out. Everything else on the line stays (the
    row's name, type, description).
    Only down to the END OF THE TABLE (second review 2026-12-09, HIGH 4: the cells of a second table lower on the
    page, another package's, that happened to stand under a sibling device's name were taken out too, and what the
    printed lines said of that table was then 'explained' by this column): the first line after a row that has no
    number cell or dash under the header's names, or is a table's title or heading (pin_text._TABLE_HEAD), or
    stands past a blank gap under the row before it (ROW_GAP of the table's row step; lines that carry where they
    stand). From there on the page's lines stay as printed, for the checks that follow to read.
    Refused (None) on anything unusual: a header name with no column of cells under it (the line is a title, not a
    header), the first row far under the header, this part's name printed over two cells of one row that are not
    one list ('1, 5, 8'), a name of the header overlapping this part's, fewer than two rows with a cell of this
    part's."""
    for i, line in enumerate(lines):
        devs = _device_header(line)
        if not devs:
            continue
        name = device_of([w[2] for w in devs], part)
        mine = next((w for w in devs if w[2] == name), None) if name else None
        if mine is None:
            continue
        room = mine[3]
        if any(w is not mine and w[0] < mine[1] and w[1] > mine[0] for w in devs):
            return None
        heads = [w for w in line if w in devs or PT._family(w[2]) or PT.package_words(w[2])]
        left, right = min(w[0] for w in heads) - room, max(w[1] for w in heads) + room
        out, rows, under, first = [" ".join(w[2] for w in ln) for ln in lines[:i + 1]], 0, {}, None
        last, step = None, None                        # where the table's last row stands, its smallest row step
        for k, ln in enumerate(lines[i + 1:], i + 1):
            celled = [w for w in ln if (w[2] in PT.EMPTY or _PLAIN_CELL.match(w[2])) and left <= (w[0] + w[1]) / 2 <= right]
            here = ln[0][4] if ln and len(ln[0]) > 4 else None
            gap = last is not None and here is not None and last - here > (ROW_GAP * step if step else FIRST_GAP * room)
            if _device_header(ln) or under and (not celled or gap or PT._TABLE_HEAD.search(" ".join(w[2] for w in ln))):
                out += [" ".join(w[2] for w in rest) for rest in lines[k:]]    # another table headed by devices, or
                break                                  # this table has ended: the rest of the page as printed
            if celled and here is not None:
                if last is not None and last - here > 0:
                    step = min(step or last - here, last - here)
                last = here
            keep, own = [], []
            for w in ln:
                mid = (w[0] + w[1]) / 2
                cell = w[2] in PT.EMPTY or bool(_PLAIN_CELL.match(w[2]))
                if cell and left <= mid <= right:
                    away = sorted((max(d[0] - mid, mid - d[1], 0), d is not mine, n) for n, d in enumerate(devs))
                    under[away[0][2]] = under.get(away[0][2], 0) + 1
                    if not away[0][1] and away[0][0] <= room and away[1][0] > away[0][0]:   # nearest to this part's
                        keep.append(w[2])
                        own.append(w[2])
                    elif devs[away[0][2]] is mine or away[1][0] <= away[0][0] and devs[away[1][2]] is mine:
                        return None                    # by this part's name but not under it: a second column of its
                    continue                           # device (two packages), or a table that is not set in columns
                keep.append(w[2])
            if any(not c.endswith(",") for c in own[:-1]):
                return None                            # two cells under this part's name on one row
            if own:
                rows += 1
                first = k if first is None else first
                keep = [_LIST_NAME.sub("", c) for c in keep]
            out.append(" ".join(keep))
        if rows >= 2 and first - i <= NEAR_HEADER and all(under.get(d, 0) >= 2 for d in range(len(devs))):
            return "\n".join(out), name
    return None


def _variant_unsaid(name, part, texts, package=()):
    """The part's number goes on after the device's printed name with letters the PDF does not explain: an ABC6001R
    (its supply pins exchanged) is given an ABC6001's column where the sheet names no R. No doubt when the letters are
    a reel's T alone, a TI package code (with R or T for the reel) of three letters or of this part's own package, or
    the number as ordered, up to its first mark, is printed in the PDF (an ordering table). But a PDF that lists the
    number both with the letters and without them in the one package ('MCP6231UT-I/OT' and 'MCP6231T-I/OT') sells two
    different parts under them, and the column's heading does not say whether their pins are the same."""
    tail = re.match(r"[A-Z]*", re.sub(r"[^A-Z0-9\-/#+,. ]", "", str(part or "").upper())[len(name):]).group(0)
    if tail in ("", "T"):
        return False
    from . import mpn_decode as MD
    for code in (tail, tail[:-1] if tail[-1] in "RT" else ""):
        if code in MD.TI_CODES:
            form = MD.TI_CODES[code]
            texts_of = list(form.values()) if isinstance(form, dict) else [form] if form else []
            if len(code) >= 3 or any(_bodies(re.sub(r"\([^)]*\)", " ", t)) & _own_bodies(package) for t in texts_of):
                return False
    whole = re.split(r"[\-/#+,. ]", str(part).upper())[0]
    rest = re.sub(r"\s+", "", str(part).upper())[len(name) + len(tail):]
    if not rest and len(tail) == 1:                    # (LMV321R under LMV321: the heading is the plain number itself)
        return True
    grade = re.fullmatch(r"-[A-Z](/[A-Z0-9]+)", rest)  # Microchip's '-I/OT': the grade and the reel's T are no other part
    end = r"(?:-[A-Z])?" + re.escape(grade.group(1)) if grade else re.escape(rest)
    plain = re.compile(rf"(?<![A-Z0-9]){re.escape(name)}T?{end}(?![A-Z0-9])")
    if rest and any(plain.search(re.sub(r"[ \t]*([-/#])[ \t]*", r"\1", str(t or "").upper())) for t in texts.values()):
        return True
    return not any(whole in str(t or "").upper() for t in texts.values())


def _device_column(pdf_bytes, pins, kw):
    """Reader 2: the same check on the printed lines with the other devices' columns taken out (_own_column). Its
    verdict is about such a page only: an agreement there, or what this part's own column says otherwise."""
    if not kw.get("part"):
        return None
    texts = visual_texts(pdf_bytes)
    likely = [p for p, t in sorted(texts.items())
              if any(len(set(_DEVICE_WORD.findall(ln))) >= 2 for ln in str(t or "").splitlines())]
    if not likely:
        return None
    lines, cut = visual_lines(pdf_bytes, likely), {}
    for p in likely:
        got = _own_column(lines.get(p) or [], kw["part"])
        if got:
            texts[p], cut[p] = got
    if not cut:
        return None
    bars = lambda pages: visual_bars(pdf_bytes, pages)
    own = PT.check({p: texts[p] for p in cut}, pins, bars=bars, **kw)      # what this part's columns say by themselves
    if own.get("status") == "disagreed" or own.get("doubt"):
        return own                                     # this part's own column says otherwise, or leaves a doubt
    v = PT.check(texts, pins, bars=bars, **kw)         # ... and with the rest of the PDF's printed lines
    if v.get("page") not in cut:                       # about a page read as the printed-lines reader reads it: that
        return None                                    # reader's own matter
    if v.get("status") != "agreed":                    # the column agrees, another page prints other numbers: an
        return _contradicted(v) if v.get("status") == "disagreed" or v.get("doubt") else None     # agreement refused
    if _variant_unsaid(cut[v["page"]], kw["part"], PT.page_texts(pdf_bytes), kw.get("package")):
        return {"status": "unchecked", "page": v["page"], "refused": True, "doubt": True,
                "why": f"page {v['page']}'s {cut[v['page']]} column agrees, but the PDF does not say what the letters after "
                       f"{cut[v['page']]} in {kw['part']} stand for"}
    v["via"] = f"the page's printed lines, the {cut[v['page']]} column of its pin table (the header names one device per column)"
    return _one_table(texts, v, pins, kw.get("part"), kw.get("package") or ()) or _held(pdf_bytes, v, pins, kw.get("part"), package=kw.get("package")) or v


_DASH = "–—−-"
_PROSE = re.compile(r"^\s*(?P<name>[A-Za-z~/#+\-][A-Za-z0-9_+\-/~#.]{0,15})\s*\(\s*Pins?\s+"
                    r"(?P<nums>\d{1,3}(?:\s*(?:,\s*and|,|and)\s*\d{1,3})*)\s*"
                    r"(?:[" + _DASH + r"]\s*(?P<dev>[A-Z]{1,6}\d{2,}[A-Za-z0-9]*)\s*)?\)\s*:")
_PROSE_ANY = re.compile(r"\(\s*Pins?\s+\d")              # any '(Pin 3' / '(Pins 3' on a line: an entry, read or not
_LISTED = re.compile(r"^\s*(?P<num>\d{1,3})\s*[:.)]\s+(?P<name>[A-Za-z~/#+\-][A-Za-z0-9_+\-/~#.]*(?: [A-Za-z0-9_+\-/~#.]+){0,2})\s*$")
_PIN_HEADING = re.compile(r"(?i)^(?!.*\b(?:tests?|circuits?|fixture|board|socket)\b).*\bpins?\b")     # (a test circuit's own numbers)
HEADING_ABOVE = 3         # printed lines: a numbered pin list starts at most this far under its 'Pin ...' heading


def _titled(above):
    """The pin-table title nearest over a pin list ('Pin Descriptions: XYZ1234B', as pin_text reads a table's), as
    a line to put over the table the list is read as: whose list it is stays in the text (_another_devices). '' when
    the lines over the list have none."""
    return next((ln.strip() + "\n" for ln in reversed(above) if PT._titled_for(ln)), "")


def _chapter_off(line):
    """A heading without its chapter's number: '6 Pin Configuration and Functions' is chapter 6, not a six-pin package."""
    return re.sub(r"(?i)^\s*\d{1,2}(?:\.\d{1,2})*\.?\s+(?=(?:pins?|terminals?)\s+[a-z])", "", line)


def _list_heading(above, part=None, package=()):
    """The heading over a pin list that says it is another package's or another device's ('PIN FUNCTIONS (SC-70)' or
    '(DCK)' for a SOT-23-5 part, 'PIN FUNCTIONS (XYZ6001U)' for an XYZ6001T), or ''. The nearest line above the list that
    speaks of pins and names one decides; with none, every line above that names a package names another one."""
    lines = [_chapter_off(ln.strip()) for ln in reversed(above) if ln.strip()]
    mine = _own_bodies(package)

    def other(ln):                                     # True: another's, False: this part's, None: it names neither
        devs = [w for w in re.split(r"[\s,/()]+", ln) if re.fullmatch(r"[A-Z]{1,6}(?:\d[A-Z]{1,2})?\d{2,}[A-Za-z0-9]*", w) and not PT._family(w)
                and not PT.package_words(w)] if part else []
        if devs and not device_of(sorted(set(devs)), part):
            return True
        said = PG.column_is(ln, part, package) if mine else None
        if re.search(r"-\d+R(?![A-Za-z0-9])", ln):       # ('SOT-23-5R': the same body with its pins the other way round)
            return True
        if said is None and mine and re.search(r"\((?!\s*(?i:cont|see|note|top|bottom|\d+\s*\)))[^)]*[A-Z]{2}[^)]*\)", ln):
            return True                                # ('PIN FUNCTIONS (KS5 Package)': of a package not known here)
        return None if said is None else not said
    for ln in lines:
        if _PIN_HEADING.search(ln) or _PIN_TITLE.search(ln):
            got = other(ln)
            if got is not None:
                return ln if got else ""
    named = [ln for ln in lines if mine and _bodies(ln)]
    return named[0] if named and not any(_bodies(ln) & mine for ln in named) else ""


def _listed_pins(text, numbers, part=None, package=()):
    """A page's text -> (its pin list written as a table, 'N NAME' a line; what kind of list; the heading that says it is
    another package's or device's, or ''), or None.
    numbers: this part's pin numbers; the list must give exactly these, each once, else None (a list of some of the
    pins, of another package's pins, a second list on the page: nothing).
    (a) paragraphs that begin 'NAME (Pin N):' / 'NAME (Pins 3, 5, 8):'. An entry may be for one device of the family
        ('(Pin 6 - LTC6655LN)'): the entries of this part's device are read (device_of: the longest such name that
        begins the part number), the other devices' are not; qualifiers with none that is this part's: None. A
        '(Pin N' that is not read as an entry ('(Pin 3/Pin 5)': two packages; a second entry on the same printed
        line: two lists side by side) refuses the page.
    (b) lines 'N: Name' / 'N. Name' / 'N) Name' (a name of up to three words and nothing after it), one after the
        other, numbered 1, 2 ... in order, the first at most HEADING_ABOVE lines under a line with the word Pin (a
        features list, numbered sections: no such heading, or text after the names, or not this part's count)."""
    want = sorted(str(n) for n in numbers)
    lines = str(text or "").splitlines()
    found = [m for m in (_PROSE.match(ln) for ln in lines) if m]
    if found:
        if sum(len(_PROSE_ANY.findall(ln)) for ln in lines) != len(found):
            return None                                # a '(Pin N' that is no entry read here: what it says is not known
        devs = sorted({m.group("dev") for m in found if m.group("dev")})
        mine = device_of(devs, part) if devs else None
        if devs and not mine:
            return None
        rows = [(n, m.group("name")) for m in found if not m.group("dev") or m.group("dev") == mine
                for n in re.findall(r"\d{1,3}", m.group("nums"))]
        if sorted(n for n, _ in rows) != want:
            return None
        first = next(k for k, ln in enumerate(lines) if _PROSE.match(ln))
        return _titled(lines[:first]) + "PIN NAME\n" + "\n".join(f"{n} {nm}" for n, nm in rows), "pin list ('NAME (Pin N): ...')", \
            _list_heading(lines[:first], part, package)
    got = [_LISTED.match(ln) for ln in lines]
    blocks, k = [], 0
    while k < len(lines):
        if got[k] and got[k].group("num") == "1":
            j = k
            while j + 1 < len(lines) and got[j + 1] and int(got[j + 1].group("num")) == j + 1 - k + 1:
                j += 1
            blocks.append((k, j))
            k = j + 1
        else:
            k += 1
    full = [(a, b) for a, b in blocks if [str(i) for i in range(1, b - a + 2)] == sorted(want, key=int)
            and any(_PIN_HEADING.search(ln) for ln in [x for x in lines[:a] if x.strip()][-HEADING_ABOVE:])] \
        if all(n.isdigit() for n in want) else []
    if len(full) != 1 or len([1 for a, b in blocks if b - a + 1 == len(want)]) != 1:
        return None
    a, b = full[0]
    return _titled(lines[:a]) + "PIN NAME\n" + "\n".join(f"{got[i].group('num')} {got[i].group('name')}" for i in range(a, b + 1)), \
        "pin list ('N: Name' lines under a pin heading)", _list_heading(lines[:a], part, package)


def _pin_lists(pdf_bytes, pins, kw):
    """Reader 3: the same check with a page's pin list (_listed_pins) read as its table: in the text as pypdf gives
    it (a two-column page keeps its paragraphs there) and in the page's printed lines. Both are asked: a list that
    says otherwise in either is a disagreement, an agreement is the first one that agrees."""
    numbers = [str(n).strip() for n, _ in pins if str(n).strip()]
    best = None
    for texts, bars in ((PT.page_texts(pdf_bytes), lambda pages: PT.bar_rows(pdf_bytes, pages)),
                        (visual_texts(pdf_bytes), lambda pages: visual_bars(pdf_bytes, pages))):
        said = {}
        for p, t in sorted(texts.items()):
            got = _listed_pins(t, numbers, kw.get("part"), kw.get("package") or ())
            if got:
                texts[p], said[p] = got[0], got[1:]
        if not said:
            continue
        own = PT.check({p: texts[p] for p in said}, pins, bars=bars, **kw)     # what the lists say by themselves
        if own.get("status") == "disagreed" or own.get("doubt"):
            return own                                 # a list that gives a pin another number, or leaves a doubt
        v = PT.check(texts, pins, bars=bars, **kw)     # ... and with the rest of the PDF's text
        if v.get("page") not in said:                  # about a page that is no pin list: the reader of that page's
            continue                                   # own matter (the plain check's, the printed-lines reader's)
        if v.get("status") == "disagreed" or v.get("doubt"):
            return _contradicted(v)                    # the list agrees, another page prints other numbers
        if v.get("status") == "agreed" and best is None:
            (v["where"], head), v["via"] = said[v["page"]], "the page's text"
            if head:
                return {"status": "unchecked", "page": v["page"], "doubt": True, "refused": True,
                        "why": f"page {v['page']}'s pin list agrees, but it is headed for another package or device "
                               f"('{head[:60]}'), not this part's"}
            best = _held(pdf_bytes, v, pins, kw.get("part"), package=kw.get("package")) or v
    return best


# ---------------------------------------------------------------- crystals and resonators: the pads' roles in the text
# A crystal's sheet has no pin table. It says which pads are the crystal's in a note under the connection drawing
# ("#2 and #4 are connected to the cover.", "Pin 2 and 3 are not connected to the GND (Floating)", "#1, #3 : X'tal"),
# in a terminal list ("(1) Input (2) GND (3) Output", a ceramic resonator) or in the drawing's own labels (GND / HOT
# beside "#4" "#3" "#1" "#2"). Pad numbers count only where they are MARKED as such ("#2", "Pin 2", "(2)"): a bare
# digit is a dimension.
_PAD_MARK = r"(?:#\s*|\b(?:pins?|pads?|terminals?)\s*(?:no\.?\s*)?#?\s*)"
_PAD_SET = rf"(?P<pads>{_PAD_MARK}\d(?!\d)(?:\s*(?:,\s*and|,|and|&|/)\s*{_PAD_MARK}?\d(?!\d))*)"
_PAD_SAYS = (
    (re.compile(_PAD_SET + r"\s*(?:are|is)\s+not\s+connected\b(?!\s+(?:to|with)\s+(?!(?:the\s+|a\s+)?(?:GND|ground|case|cover|lid)\b))",
                re.I), "nc"),
    (re.compile(_PAD_SET + r"\s*(?:are|is)\s+(?:floating|left\s+open|no\s+connection)\b", re.I), "nc"),
    (re.compile(_PAD_SET + r"\s*(?:are|is)\s+(?:internally\s+)?connected\s+(?:to|with)\s+(?:the\s+|a\s+)?(?:metal\s+)?"
                           r"(?:cover|case|lid|shield|ground|GND)\b", re.I), "gnd"),
    (re.compile(_PAD_SET + r"\s*[:=]\s*(?:X'?tal|crystal|XTAL|HOT)\b", re.I), "x"),
)
# what a marked pad of a plain crystal is never said to be: a supply, an enable, an output, a thermistor (an
# oscillator's or a thermistor crystal's sheet). One such statement and the PDF's text confirms nothing.
_PAD_OTHER = re.compile(r"\b(?:V\s?CC|V\s?DD|V\s?SS|supply|power|O\.?E\.?|output|enable|S\.?T\.?|standby|E/D|"
                        r"tri-?state|thermistor|clock|CLK|control)\b", re.I)
_PAD_THEN = re.compile(_PAD_SET + r"\s*[:=]?\s*(?:are|is)?\s*(?:internally\s+)?(?:connected\s+(?:to|with)\s+)?"
                                  r"(?:the\s+|a\s+)?(?=(\S+(?:\s+\S+)?))", re.I)   # (the two words after it)
_LEGEND = re.compile(r"\((\d)\)\s*(?:[^\x00-\x7F\s]+\s*)?([A-Za-z][A-Za-z'./]*)")
_LEGEND_ROLE = {"INPUT": "x", "OUTPUT": "x", "IN": "x", "OUT": "x", "HOT": "x", "GND": "gnd", "GROUND": "gnd",
                "EARTH": "gnd", "NC": "nc", "N.C.": "nc"}
_LABEL_ROLE = {"GND": "gnd", "GROUND": "gnd", "CASE": "gnd", "COVER": "gnd", "LID": "gnd", "NC": "nc", "N.C.": "nc",
               "HOT": "x", "XTAL": "x", "X'TAL": "x", "CRYSTAL": "x"}
LABEL_NEAR = 3            # type sizes: a drawing's label belongs to a "#N" no further away than this,
LABEL_CLEAR = 1.6         # that is this many times nearer to it than any other "#N" (and the other way round),
LABEL_SPAN = 110          # all of one drawing: its labels no further apart than this (pt)
_NC_NAME = re.compile(r"\bN\.?C\b|NOT\s*CONNECTED|NO\s*CONNECT|FLOAT|^DNC$", re.I)


def _fold(text):
    """A page's text as one line, full-width forms folded ('（１）' is '(1)')."""
    import unicodedata
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text or "")))


def _pad_notes(flat):
    """[(pad numbers, role)] of a page's notes on marked pads, or None when one of them gives a pad a role no plain
    crystal's pad has (_PAD_OTHER)."""
    if any(_PAD_OTHER.search(m.group(m.lastindex)) for m in _PAD_THEN.finditer(flat)):
        return None
    return [(tuple(int(d) for d in re.findall(r"\d", m.group("pads"))), role) for rx, role in _PAD_SAYS
            for m in rx.finditer(flat)]


def _pad_legend(flat, n):
    """[(pad numbers, role)] of a page's terminal list '(1) Input (2) GND (3) Output': a run (1) .. (n), each followed
    by a role word, on a page that says 'terminal'. A run of other words is no terminal list (an ordering code's
    legend); None when a run gives a terminal a role no plain crystal's pad has."""
    if not re.search(r"terminal", flat, re.I):
        return []
    out, run = [], []
    for num, word in [(int(a), b.upper()) for a, b in _LEGEND.findall(flat)] + [(0, "")]:
        if run and num == run[-1][0] + 1:
            run.append((num, word))
            continue
        if len(run) == n:
            if any(_PAD_OTHER.search(w) and w not in _LEGEND_ROLE for _, w in run):
                return None
            if all(w in _LEGEND_ROLE for _, w in run):
                out += [((k,), _LEGEND_ROLE[w]) for k, w in run]
        run = [(num, word)] if num == 1 else []
    return out


def _pad_labels(runs, n):
    """[(pad numbers, role)] of a connection drawing's labels: each role word (GND, HOT, NC ...) paired with the '#N'
    it stands beside (each the other's nearest, within LABEL_NEAR type sizes and LABEL_CLEAR times nearer than the
    next), when the pairs are a whole set #1 .. #n of one drawing. `runs`: pin_text.glyph_runs of the page."""
    nums = [(x + 0.25 * size * len(t), y, int(t[1:]), size) for x, y, t, size in runs if re.fullmatch(r"#\d", t)]
    labels = [(x + 0.25 * size * len(t), y, _LABEL_ROLE[t.upper()], size) for x, y, t, size in runs
              if t.upper() in _LABEL_ROLE]

    def far(a, b):
        return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5

    def nearest(a, others):
        near = sorted((far(a, o), k) for k, o in enumerate(others))
        if not near or near[0][0] > LABEL_NEAR * a[3] or len(near) > 1 and near[1][0] < LABEL_CLEAR * near[0][0]:
            return None
        return near[0][1]
    pairs = []
    for k, label in enumerate(labels):
        j = nearest(label, nums)
        if j is not None and nearest(nums[j], labels) == k:
            pairs.append((nums[j][2], label))
    if sorted(p[0] for p in pairs) != list(range(1, n + 1)) \
            or max(far(a[1], b[1]) for a in pairs for b in pairs) > LABEL_SPAN:
        return []
    if n == 4:        # four pads: the drawing must number them as KiCad's four-pad crystal lands do, seen from the
        at = {num: label for num, label in pairs}      # top: #4 #3 over #1 #2. A bottom view's mirror image, or
        if not (at[1][0] < at[2][0] and at[4][0] < at[3][0] and max(at[1][1], at[2][1]) < min(at[3][1], at[4][1])):
            return []                                  # another way round, says its roles in other pad numbers
    return [((num,), label[2]) for num, label in pairs]


_LAND_VIEWS = {(4, 3, 1, 2), (3, 4, 2, 1), (1, 2, 4, 3), (2, 1, 3, 4)}     # the top view, its two mirror images (a
#                                                 bottom view, drawn either way) and the top view turned half round


def _numbered_as_the_land(runs):
    """Do a page's '#1' .. '#4' labels number a four-pad part the way KiCad's four-pad crystal lands do: seen from
    the top, #4 #3 over #1 #2? Every set of four such labels that stands as a rectangle (two on one line, two on
    another, in two columns) is read as (upper left, upper right, lower left, lower right): one of them must be that
    top view, and none may be anything but it or its mirror images. A sheet that numbers its pads another way round
    says its roles in pad numbers that are not the land's; one whose numbers are not text shows nothing."""
    marks = [(x, y, int(t[1:]), size) for x, y, t, size in runs if re.fullmatch(r"#[1-4]", t)]
    seen = set()
    for a in marks:
        for b in marks:
            if not (b[0] > a[0] + a[3] and abs(a[1] - b[1]) <= a[3]):
                continue
            for c in marks:
                if not (abs(c[0] - a[0]) <= 2 * a[3] and c[1] < a[1] - a[3]):
                    continue
                for d in marks:
                    if abs(d[0] - b[0]) <= 2 * a[3] and abs(d[1] - c[1]) <= a[3] \
                            and {a[2], b[2], c[2], d[2]} == {1, 2, 3, 4}:
                        seen.add((a[2], b[2], c[2], d[2]))
    return (4, 3, 1, 2) in seen and seen <= _LAND_VIEWS


def crystal_pads(pdf_bytes, n, compared=False):
    """What the PDF's text says each of a crystal's / resonator's n pads is: ({pad: 'x' | 'gnd' | 'nc'}, page, a
    'where' text), or None when it does not say it for every pad, or says anything that does not fit:
      - a marked pad given a supply / enable / output / thermistor role anywhere (an oscillator's sheet)
      - a pad number outside 1..n, or one pad given two roles (two models in one PDF)
      - pads no statement names are the crystal's only when there are exactly two of them and every other pad is
        named ground / case / not connected (never from '#1, #3 : X'tal' alone: a thermistor's pads nobody read
        would become the crystal's)
      - in the end exactly two crystal terminals
      - four pads: the page of a note must show its '#1' .. '#4' numbered as the land numbers them
        (_numbered_as_the_land), and so must the labelled drawing (_pad_labels). compared: the caller held the sheet's
        own pad numbers against the land's, place by place (librarian Run.crystal_by_its_land): not asked again."""
    said, first = {}, None
    drawn = dict(PT.glyph_runs(pdf_bytes))             # {page: its text where it is printed}

    def take(page, found, where):
        nonlocal first
        for pads, role in found:
            for k in pads:
                said.setdefault(k, set()).add(role)
        if found and first is None:
            first = (page, where)
    for page, text in sorted(PT.page_texts(pdf_bytes).items()):
        flat = _fold(text)
        notes, legend = _pad_notes(flat), _pad_legend(flat, n)
        if notes is None or legend is None:
            return None
        if n == 4 and (notes or legend) and not compared and not _numbered_as_the_land(drawn.get(page) or ()):
            return None                                # four pads: the sheet's numbers must be the land's (see there)
        take(page, notes, "note on the crystal's pads")
        take(page, legend, "terminal list")
    for page, runs in sorted(drawn.items()):
        take(page, _pad_labels(runs, n), "labels of the connection drawing")
    if not said or any(k < 1 or k > n for k in said) or any(len(r) != 1 for r in said.values()):
        return None
    roles = {k: next(iter(r)) for k, r in said.items()}
    rest = [k for k in range(1, n + 1) if k not in roles]
    if rest:
        if len(rest) != 2 or "x" in roles.values():
            return None
        roles.update({k: "x" for k in rest})
    if sum(1 for r in roles.values() if r == "x") != 2:
        return None
    return roles, first[0], first[1]


def _crystal(pdf_bytes, pins, description, compared=False):
    """The symbol of a crystal or resonator (the part search's description says so: pin_drawing.kind_of; never an
    oscillator) against crystal_pads: every pad's ROLE must be the text's (crystal terminal, ground / case, not
    connected), else 'disagreed' (the text gives a pad another role). A read that names any pin something else (VCC,
    OE, a name that says nothing) is not compared; one whose crystal is not on the standard pads is agreed with only
    where the caller has compared how the land numbers its pads (compared: crystal_pads)."""
    from . import pin_drawing as PD
    n = len(pins or ())
    if PD.kind_of(description) != "crystal" or n not in (3, 4) \
            or sorted(str(num) for num, _ in pins) != [str(k) for k in range(1, n + 1)]:
        return None
    mine = {}
    for num, name in pins:
        role = PD.xtal_role(num, name)
        if role is None or "~{" in str(name or ""):            # (a barred name: no crystal's pad)
            return None
        mine[int(num)] = "x" if role == "x" else "nc" if _NC_NAME.search(str(name or "")) else "gnd"
    got = crystal_pads(pdf_bytes, n, compared)
    if not got:
        return None
    if got[0] != mine:                                 # the text says which pads are the crystal's, and not as the read
        role = {"x": "the crystal's", "gnd": "ground / case", "nc": "not connected"}
        diff = [f"pad {k} is {role[got[0][k]]}" for k in sorted(mine) if got[0][k] != mine[k]]
        return {"status": "disagreed", "page": got[1],
                "why": f"page {got[1]}'s {got[2]} gives the pads other roles than the symbol ({', '.join(diff)})"}
    # only the standard pattern (pin_drawing.XTAL_PADS: the crystal on pads 1 and 3), the one KiCad's generic crystal
    # lands and symbols are numbered for. A sheet that puts the crystal on other pads (1 and 4, two pads of one side)
    # may well be right, but then how the land numbers its pads decides the board, and nothing here compares that
    if not compared and sorted(k for k, r in mine.items() if r == "x") != sorted(int(k) for k in PD.XTAL_PADS.get(n) or ()):
        return None
    return {"status": "agreed", "pins": n, "page": got[1], "where": got[2], "via": "the page's text"}


# ---------------------------------------------------------------- a mark on ONE function of a name
# pin_text compares a name's active-low mark as a whole (_marks: 'the word has a bar or it has none'). A pin with two
# functions is printed 'ALERT/TACH' with the bar over ALERT only (EMC2101, review 2026-12-09 CRITICAL 1): no bar over
# the WORD, so a read that lost the bar agreed. What a reader agreed with is therefore compared once more, function
# by function ('/' separates them), against the marks its page prints (bar_words): a drawn bar, overline characters
# letter by letter, a mark the text prints on one function ('ALERT#/TACH', '/ALERT/TACH', 'nALERT/TACH'), the
# functions printed as one word or as several ('ALERT / TACH': second review 2026-12-09, HIGH 2).
RUN = 12                  # words: a name rebuilt from consecutive words of its row is no longer than this


def _name_parts(name, names=()):
    """A symbol pin name's functions as [(name to compare, marked active low?)]: '~{ALERT}/TACH' is ALERT (marked)
    and TACH (not); one mark over the whole name (~{CS/SS}, /EN, RESET#) marks every function."""
    from .eval.score import active_low
    s = str(name or "").strip()
    whole = active_low(s, names)
    pieces, depth = [""], 0
    for c in s:
        if c == "/" and not depth:
            pieces.append("")
            continue
        depth += (c == "{") - (c == "}" and depth > 0)
        pieces[-1] += c
    for k in range(len(pieces) - 1, 1, -1):            # 'DOUT//RDY': the first slash parts two functions, the second marks
        if not pieces[k - 1].strip() and pieces[k].strip() and any(p.strip() for p in pieces[:k - 1]):     # RDY active low
            pieces[k - 1:k + 1] = ["/" + pieces[k].strip()]
    out = []
    lead = len(pieces) > 1 and not pieces[0].strip() and bool(pieces[1].strip())
    for k, piece in enumerate(pieces):                 # ('/ALERT/TACH': the slash before the first function marks that one, as
        low = whole or active_low(piece) or lead and k == 1                                # _run_parts reads it on the page)
        out += [(PT.norm_name(p), low) for p in piece.split("/") if PT.norm_name(p)]
    return out


def _word_parts(text, barred, over):
    """A printed word's functions (bar_words: its text, is the whole word barred, each character under a bar?) as
    [(name to compare, state)]: True when a bar is over every letter and digit of that function (or it is printed
    with a mark of its own: EN#, nCS), False when over none, None when over some of them (what that marks is not
    known). A word called barred with no character set is barred as a whole."""
    from .eval.score import active_low
    if barred and not any(over):
        over = (True,) * len(text)
    out, at = [], 0
    for part in str(text).split("/"):
        hit = [bool(over[k]) for k in range(at, min(at + len(part), len(over))) if text[k].isalnum()]
        at += len(part) + 1
        name = PT.norm_name(part.strip(",;:()"))
        if name:
            out.append((name, True if hit and all(hit) or active_low(part.strip(",;:()")) else False if not any(hit) else None))
    return out


def _row_parts(lines, name, num):
    """The states (_word_parts) of each copy of `name` printed AS ONE WORD by pin `num`'s number: on a line of
    bar_words, the copies nearest the number, within three words of it (as pin_text._drawn_low finds a pin's row)."""
    target, out = PT.norm_name(name), []
    for line in lines:
        at = [i for i, w in enumerate(line) if str(num) in PT._numbers(PT._bar_num(w[1]))]
        mine = [(min(abs(i - k) for k in at), w) for i, w in enumerate(line)
                if at and i not in at and PT.norm_name(w[1].strip(",;:()")) == target]
        near = min((d for d, _ in mine), default=9)
        if near <= 3:
            out += [[state for _, state in _word_parts(*w[1:])] for d, w in mine if d == near]
    return out


def _run_parts(words):
    """Consecutive words of a printed line (bar_words) read as ONE name -> (the name as printed, its functions
    [(name to compare, state)]). The words' letters are put together and split at '/' again, so 'ALERT / TACH',
    'ALERT /TACH' and 'A L E R T/TACH' are the two functions ALERT and TACH. A function's state: True when a bar is
    over every letter and digit of it (a drawn line, an overline character on each), or the text prints a mark of
    its own on it ('ALERT#', 'nALERT', '~ALERT', and a '/' before the first function: '/ALERT/TACH'); False when
    none of that; None when it cannot be told (a bar over some of its letters; a '/' after the last function, which
    some sheets print behind an active-low name)."""
    from .eval.score import active_low
    text, over = "", []
    for _, word, barred, flags in words:
        flags = tuple(flags)[:len(word)] + (False,) * (len(word) - len(flags))
        over += (True,) * len(word) if barred and not any(flags) else flags
        text += word
    shown = text.strip(",;:()")
    out, at = [], 0
    for part in text.split("/"):
        hit = [bool(over[k]) for k in range(at, at + len(part)) if text[k].isalnum()]
        at += len(part) + 1
        raw = part.strip(",;:()")
        if PT.norm_name(raw):
            lead = not out and shown.startswith("/")
            out.append((PT.norm_name(raw), True if hit and all(hit) or active_low(raw) or lead else False if not any(hit) else None))
    if out and shown.endswith("/") and not out[-1][1]:
        out[-1] = (out[-1][0], None)
    return shown, out


def _printed_parts(lines, name, num):
    """Every copy of `name` printed by pin `num`'s number, rebuilt from the row's consecutive words (_run_parts):
    on each line of bar_words that has the number as a cell, the runs of up to RUN words that read as the name
    (letters and digits compared, as pin_text compares names), each taken as long as it reads so (a mark printed as
    a word of its own before or after belongs to it); the copies nearest the number count, within three words."""
    target, out = PT.norm_name(name), []
    for line in lines:
        at = {i for i, w in enumerate(line) if str(num) in PT._numbers(PT._bar_num(w[1]))}
        if not at:
            continue
        runs = []
        for i in range(len(line)):
            text = ""
            for j in range(i, min(len(line), i + RUN)):
                if j in at:
                    break
                text += line[j][1]
                if target in (PT.norm_name(text), PT.norm_name(text.strip(",;:()"))):
                    runs.append((i, j))
        runs = [r for r in runs if not any(q != r and q[0] <= r[0] and r[1] <= q[1] for q in runs)]
        far = {r: min(abs(q - k) for q in range(r[0], r[1] + 1) for k in at) for r in runs}
        near = min(far.values(), default=9)
        if near <= 3:
            out += [_run_parts(line[i:j + 1]) for i, j in runs if far[(i, j)] == near]
    return out


def _part_bars(pins, lines):
    """The marks a page prints on PART of a name (bar_words' lines) against the symbol's pins -> None when nothing is
    in doubt, else (is it a doubt about the read?, why):
      - a word a bar covers only in part (a drawn line, overline characters on some of its letters), which is a
        pin's name or holds one as a function (or one of a pin's functions): unless it is that pin's whole name and
        the bar is over exactly the functions the symbol marks, the page draws a mark the symbol does not have (a
        doubt), whichever line of the page prints it;
      - a symbol pin with a mark on one function only ('~{ALERT}/TACH'): the row of its number must print the name
        AS ONE WORD with the bar over exactly those functions, every copy the same; else its mark is not confirmed
        (no doubt: as pin_text._marks leaves a barred name the page shows no bar for). A name spread over several
        words confirms no mark of one function;
      - every symbol pin whose name has two or more functions ('ALERT/TACH', marked or not): its name is rebuilt
        from the consecutive words of its row (_printed_parts) and each function's printed mark worked out
        (_run_parts). A function the page marks and the symbol does not: a doubt. The name not found by its
        number, a mark that cannot be told, a mark of the symbol's the row does not print: not confirmed (no
        doubt). This comparison only ever refuses."""
    from .eval.score import active_low
    names = [nm for _, nm in pins]
    mine = [(str(n).strip(), nm, _name_parts(nm, names)) for n, nm in pins if PT.norm_name(nm)]
    for line in lines:
        for _, text, barred, over in line:
            hit = [bool(o) for o, c in zip(over, text) if c.isalnum()]
            if not any(hit) or barred and all(hit):    # no bar; or one over the whole word (pin_text's own matter)
                continue
            parts = _word_parts(text, barred, over)
            forms = {nm for nm, _ in parts} | {"".join(nm for nm, _ in parts)}
            inner = not hit[0] and not hit[-1]         # (a line of a block diagram crosses the 'H' of 'CH7*')
            for n, name, want in mine:
                if not forms & ({nm for nm, _ in want} | {PT.norm_name(name)}) or parts == want:
                    continue
                row = _printed_parts([ln for ln in lines if ln is not line], name, n) if inner and len(parts) == 1 else ()
                drawn = [nm for nm, state in parts if state]
                if drawn and all(state is not None for _, state in parts) and all((nm, True) in want for nm in drawn) \
                        and not any((nm, not state) in want for nm, state in parts):
                    continue                           # the barred function is the one the symbol marks ('CS/SHDN' run on to the next word)
                if row and not any(low for _, low in want) and all(state is False for _, got in row for _, state in got):
                    continue                           # the pin's own row prints the name with no bar at all
                marked = "".join(c if o else "_" for c, o in zip(text, over))
                return True, f"a bar is drawn over part of '{text}' ({marked}), and the symbol's pin {n} {name} " \
                             "does not mark that part active low"
    quiet = None                                       # the first thing that is not confirmed (no doubt about the read)
    for n, name, want in mine:
        if len(want) < 2:
            continue
        marks = [low for _, low in want]
        if any(marks) and not active_low(name, names):
            seen = _row_parts(lines, name, n)
            if not seen or any(got != marks for got in seen):
                quiet = quiet or (False, f"the symbol marks one function of pin {n} {name} active low, and the row of pin "
                                         f"{n} does not print the name with a bar over just that function")
        copies = _printed_parts(lines, name, n)
        if not copies:
            quiet = quiet or (False, f"the symbol's pin {n} {name} names {len(want)} functions, and the row of pin {n} does "
                                     "not print that name where its active-low marks could be compared function by function")
        for shown, got in copies:
            if [nm for nm, _ in got] != [nm for nm, _ in want]:
                quiet = quiet or (False, f"the row of pin {n} prints '{shown}', which does not read as the functions of "
                                         f"the symbol's pin {n} {name}: its active-low marks cannot be compared")
                continue
            more = [nm for (nm, state), low in zip(got, marks) if state and not low]
            if more:
                return True, f"the row of pin {n} prints '{shown}' with an active-low mark on {', '.join(more)}, and the " \
                             f"symbol's pin {n} {name} does not mark {'that function' if len(more) == 1 else 'those functions'} active low"
            if [state for _, state in got] != marks:
                quiet = quiet or (False, f"the active-low marks of pin {n} {name} are not printed function by function "
                                         f"as the symbol has them on the row of pin {n} ('{shown}')")
    return quiet


def _pages(v):
    """The page(s) of an agreement: the ruled-table reader lists them, a table read over two pages names both in its 'where'."""
    if v.get("pages"):
        return list(v["pages"])
    m = re.search(r"\(pages (\d+) and (\d+)\)", str(v.get("where") or ""))
    return [int(m.group(1)), int(m.group(2))] if m else [v.get("page")]


def _bars_agree(pdf_bytes, v, pins, plain=False):
    """A reader's agreement `v` against the marks printed on part of a name on its page(s) (_part_bars) -> None when
    it stands, else the verdict in its place: 'unchecked', with a doubt when the page prints a mark the symbol lacks.
    A page whose bars cannot be read (bar_words leaves it out, or breaks) confirms nothing for a further reader.
    plain: `v` is pin_text's own agreement, which compared each whole name's bar with what it could read itself: its
    page's bars not read here leaves that as it is, except for a name of two or more functions, whose marks are
    then not known function by function (_part_bars finds no row for it)."""
    pages = _pages(v)
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins or ()]
    try:
        try:
            seen = bar_words(pdf_bytes, pages)
            lines = [ln for p in pages for ln in seen[p]]
        except Exception:
            if not plain:
                raise
            lines = []
        got = _part_bars(pins, lines)
    except Exception:
        return {"status": "unchecked", "page": pages[0],
                "why": f"the bars drawn on PDF page {pages[0]} could not be read, so its active-low marks are not known"}
    if not got:
        return None
    out = {"status": "unchecked", "page": pages[0], "why": f"the pin numbers agree with page {pages[0]}, but {got[1]}"}
    if got[0]:
        out["doubt"] = True
    return out


def _part_read(figure, pins, pin_count=None):
    """Is this pinout drawing (pin_text.figure_lines' text, 'NAME NUMBER' a line) one the figure reader read only
    in part, and nothing against the symbol: fewer lines than the symbol has LEADS, and every number it pairs is
    paired with the name the symbol gives that pin? Such a drawing says nothing either way (see the module doc).
    The read's exposed pad (pin_text._ep_pin: the one pin numbered above every lead) is no lead: a drawing that
    pairs every lead is a whole drawing, whatever it prints for the pad (MP1584EN: review 2026-12-09)."""
    rows = [ln.split() for ln in str(figure or "").splitlines() if ln.split()]
    numbered = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins if str(n).strip()]
    names = {}
    for n, nm in numbered:
        names.setdefault(n, set()).add(PT.norm_name(nm))
    if not rows or len(rows) >= len(numbered) - (1 if PT._ep_pin(numbered, pin_count) else 0):
        return False
    return all(len(r) >= 2 and PT.norm_name("".join(r[:-1])) in names.get(r[-1], ()) for r in rows)


def _plain(pdf_bytes, pins, kw, lifted=None):
    """pin_text.check_pdf, and where its verdict is a doubt or a disagreement while the PDF has a part-read drawing
    that agrees with the symbol as far as it was read (_part_read): the same check without such drawings.
    lifted: a list that is given pin_text's own verdict when it was set aside so (_together: no further reader's
    objection is then left unheard)."""
    v = PT.check_pdf(pdf_bytes, pins, **kw)
    if not pdf_bytes or not (v.get("status") == "disagreed" or v.get("doubt")):
        return v
    try:
        figures = PT.page_figures(pdf_bytes)
        whole = [(pg, f) for pg, f in figures if not _part_read(f, pins, kw.get("pin_count"))]
        if len(whole) == len(figures):
            return v
        out = PT.check(PT.page_texts(pdf_bytes), pins, figures=whole, bars=lambda pages: PT.bar_rows(pdf_bytes, pages), **kw)
        if lifted is not None and not (out.get("status") == "disagreed" or out.get("doubt")):
            lifted.append(v)
        return out
    except Exception:
        return v


LINES, COLUMN, LISTS, PADS = ("the page's printed lines", "this part's column of a device-per-column pin table",
                              "a pin list in the text", "the text on the crystal's pads")


# ---------------------------------------------------------------- whose package is the agreeing table for? (audit 2026-12-21)
# Package names that are one body, or one body in several makes: a table headed VSSOP may be an MSOP part's. Two names
# of different rows are different packages, whose pins may be numbered otherwise. A name in no row says nothing.
_BODIES = ({"SOIC", "SO", "SOP", "SOIJ", "HSOIC", "HSOP"}, {"MSOP", "VSSOP", "HVSSOP", "USOP", "UMAX"}, {"TSSOP", "HTSSOP"},
           {"SSOP", "QSOP"}, {"DIP", "PDIP", "CDIP"},
           {"QFN", "VQFN", "WQFN", "UQFN", "TQFN", "HVQFN", "DHVQFN", "X2QFN", "DFN", "TDFN", "WDFN", "UDFN", "SON", "WSON", "VSON",
            "USON", "X2SON", "LFCSP", "LCC", "MLF", "MLP", "SOT883", "LGA", "SOT553", "SOT563", "SOT5X3"},
           {"BGA", "DSBGA", "WCSP", "CSP", "WLCSP", "UBGA", "FBGA"}, {"QFP", "TQFP", "LQFP", "HTQFP"}, {"LCCC", "PLCC"}, {"CFP"},
           {"SOT23", "TSOT23", "TSOT", "SOT25", "SOT26", "SC59", "SC74", "SC74A", "SOT753", "SOT457", "SOT346", "SST3", "SMT3",
            "TO236", "TO236AB", "TSOP5", "TSOP6", "TSOP"},
           {"SOT323", "SC70", "SOT353", "SC88A", "SOT363", "SC88", "UMT3"}, {"SOT416", "SC75", "EMT3", "SOT523"}, {"SOT723", "VMT3"},
           {"TO92", "TO226", "TO226AA", "SOT54", "SC43", "ELINE"}, {"SOT89", "SC62", "TO243", "TO243AA", "MPT3"},
           {"SOT223", "SC73", "TO261", "TO261AA"}, {"DPAK", "TO252", "TO252AA", "CPT3"}, {"D2PAK", "TO263", "TO263AB"},
           {"TO220", "TO220AB"}, {"TO247"}, {"TO39"}, {"TO18"}, {"TO3"})
_HEADED = re.compile(r"(?i)^(?:PINS?|NAMES?|NO\.?|NUMBER|SYMBOL|MNEMONIC|FUNCTION|DESCRIPTION|TYPE|I/O|TERMINAL|\(\d\))$")
_PIN_TITLE = re.compile(r"(?i)\b(?:pin|terminal)s?\s*-?\s*(?:functions?|descriptions?|configurations?|assignments?|definitions?|outs?|connections?)\b")


def _bodies(text):
    """The package bodies a text names, as rows of _BODIES: {row number}. A name cut in two by its cell ('SOT' over
    '23-5', 'TO') may be any of its family."""
    cut = {t for t in re.split(r"[\s,/()]+", str(text or "").upper()) if t in ("SOT", "SC", "SOT-", "SC-", "TO-")}
    if cut:
        return {k for k, body in enumerate(_BODIES) if any(b.startswith(("SOT", "SC", "TO", "TSOT")) for b in body)} | _bodies(
            re.sub(r"(?i)(?<![A-Za-z0-9])(?:SOT|SC|TO)-?(?![A-Za-z0-9-])", " ", text))
    names = {name for name, _ in PT.package_words(text)}
    names |= {PT._family(t) for t in re.split(r"[\s,/()_:]+", str(text or "")) if t.isupper()}
    names |= {m.upper() for m in re.findall(r"(?<![A-Za-z0-9])(HSOIC|HSOP)(?![A-Za-z])", str(text or ""))}      # (no family of pin_text's)
    return {k for k, body in enumerate(_BODIES) if names & body}


def _spelled(text):
    """A text with its body beside each of NXP's and Nexperia's outline numbers: 'SOT402-1' -> 'SOT402-1 (TSSOP-14)'."""
    from . import package_text as PX
    kind = {3.0: "MSOP", 3.9: "SOIC", 7.5: "SOIC", 4.4: "TSSOP", 5.3: "SSOP"}
    body = lambda m: next((f"{m.group()} ({kind[w]}-{n})" for n, w, _ in [PX._DRAWN.get(m.group().replace("-", ""), (0, 0, 0))] if n), m.group())
    return re.sub(r"\bSOT\d{2,4}-\d(?!\d)", body, str(text or ""))


def _own_bodies(package):
    """This part's package bodies: what its land, the listing's case and its device package name; a text that names a
    group ('8-TSSOP, 8-MSOP') counts only when no other names one body."""
    each = [_bodies(re.sub(r"\([^)]*\)", " ", str(t or "").split(":")[-1]).replace("_", " ")) for t in package or ()]
    alone = set().union(*[b for b in each if len(b) == 1])
    return alone or set().union(*each)


def _coded(line, package, part=None):
    """Whose package a heading names by its maker's code ('Pin Functions: DCK Package', 'DCK PACKAGE (TOP VIEW)'), as
    pin_grid.column_is says it: True (this part's), False (another's), None (no code there)."""
    return PG.column_is(_chapter_off(line), part, package) if _PIN_TITLE.search(line) or re.search(r"(?i)\bpackages?\b", line) else None


def _head_blocks(lines, rows_at, package=(), part=None):
    """The headings of a table's text -> [(line number of its last line, its lines)]: a pin table's title, its row of
    column names, and a short line right over or under one of them that names a package ('TO-92', 'DCK PACKAGE')."""
    head = {k for k, ln in enumerate(lines) if k not in rows_at and (
        _PIN_TITLE.search(ln) or ln.split() and sum(bool(_HEADED.match(w)) for w in ln.split()) >= 1
        and all(_HEADED.match(w) or PT._family(w) or PT.package_words(w) for w in ln.split()))}
    for k, ln in enumerate(lines):
        if k not in head and k not in rows_at and {k - 1, k + 1} & head and len(ln.split()) <= 4 \
                and (_bodies(ln) or _coded(ln, package, part) is not None) and not re.match(r"(?i)\s*fig", ln):
            head = head | {k}
    out = []
    for k in sorted(head):
        if out and not any(out[-1][0] < r < k for r in rows_at):
            out[-1] = (k, out[-1][1] + [lines[k]])
        else:
            out.append((k, [lines[k]]))
    return out


def _pin_rows(rows, col, pins):
    """{(number, name): the rows (pin_text._rows) that name the pin with its number in column `col`}, as
    pin_text.check matches them; the no-connects and unnamed pins aside."""
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins or ()]
    pins = [(n, nm) for n, nm in pins if nm and not PT.NC.match(nm)]
    loose, index = PT.loose_names(pins), PT._index(rows)
    return {(n, nm): [k for k in PT._naming(rows, nm, PT.norm_name(nm) in loose, index=index)
                      if col < len(rows[k][1]) and n in PT._numbers(rows[k][1][col][1])] for n, nm in pins}


def _page_of_another(page_text, mine, package, part=None):
    """The line of a page that names another package ('TO-92 bottom view', 'DCK PACKAGE (TOP VIEW)') when no line of it
    names this part's, or ''. A figure's or table's caption counts when it speaks of pins, a view or a package."""
    lines = [" ".join(ln.split()) for ln in str(page_text or "").splitlines() if ln.strip()]
    if any(_bodies(ln) & mine or _coded(ln, package, part) for ln in lines):
        return ""
    return next((ln for ln in lines if ({name for name, _ in PT.package_words(ln)} & set().union(*_BODIES) or _coded(ln, package, part) is False)
                 and (not re.match(r"(?i)\W*(?:fig|table)", ln) or re.search(r"(?i)\bpin|\bview\b|\bpackages?\b", ln))), "")


_LEADS_LAST = re.compile(r"(?:[A-Z]{0,4}(?:DFN|QFN|SON|SOP|SOIC|DIP)-?|SOT-?23-)(\d{1,2})$")          # ('DFN5', 'SOT-23-5')
_FOOTNOTE = re.compile(r"(?m)^\s*\(?\d{1,2}[.)]\s+\S.*\b(?:in|on|for|of) (?:the )?\(?([A-Z][A-Z0-9-]*)\)? packages?\.\s*$")


def _without_footnotes(text, pins):
    """`text` without the footnotes about a package with fewer leads than this drawing numbers: a five-lead DFN5 is not the
    drawing whose pin 8 agreed ('1. Signal not connected in the DFN5 package.' under ST's 8-pin drawing, M24C02). Only a
    numbered sentence that ends in that package's name, never a heading: there the number may be the body's size ('QFN-3 x 3').
    One lead fewer stays: the exposed pad may be numbered as the lead after the last."""
    most = max([int(n) for n, _ in pins or () if str(n).isdigit()] or [0])

    def small(m):
        said = _LEADS_LAST.match(m.group(1))
        alone = _bodies(m.group(0)) == _bodies(m.group(1))        # (a sentence that names a second package says more)
        return "" if said and alone and int(said.group(1)) < most - 1 else m.group(0)
    return _FOOTNOTE.sub(small, str(text or ""))


def _another_package(v, pins, package, page_text="", part=None):
    """Why an agreeing table (or drawing) is another package's than this part's, or None: its own heading, or the
    header over the column that agreed, names packages (by name, _BODIES, or by a maker's code) and none of them is this
    part's, or says the pins are reversed; or the heading names none, and its page names another package and never this
    part's (_page_of_another). A part whose package is not known is not judged here. v: the verdict, with the table's
    heading and rows as 'above'; page_text: the page's text, for a drawing, which has no heading of its own: every
    package its page names is then another one."""
    mine = _own_bodies(package)
    if not mine or "the header names one package per column" in str(v.get("where") or ""):
        return None
    v, page_text = {**v, **{k: _spelled(v[k]) for k in ("above", "head") if v.get(k)}}, _spelled(page_text)
    page_text = _without_footnotes(page_text, pins)
    why = "page {}'s {} agrees, but it is headed for another package ('{}'), not this part's"
    if v.get("where") == "pin drawing":
        said = _bodies(page_text)
        return why.format(v.get("page"), "pin drawing", next(ln.strip() for ln in str(page_text).splitlines() if _bodies(ln))[:60]) \
            if said and not said & mine else None
    other = _page_of_another(page_text, mine, package, part)
    other = f"page {v.get('page')}'s table agrees, but its page names another package ('{other[:60]}') and never this part's" if other else None
    if v.get("via") == PG.VIA:                         # (that reader hands over the table's title alone, and picks its
        text = str(v.get("above") or "")               # column by the package itself; a column's own heading comes first)
        said = _bodies(v.get("head") or "") or _bodies(text)
        if not said:
            return None if True in (PG.column_is(t, part, package) for t in (v.get("head") or "", text)) else other
        return None if said & mine else why.format(v.get("page"), "table", text.strip()[:60])
    text, col, at = str(v.get("above") or page_text or ""), v.get("column") or 0, []
    rows, lines = PT._rows(text, at), PT._joined_lines(text)
    hits = [ks for ks in _pin_rows(rows, col, pins).values() if ks]
    blocks = _head_blocks(lines, {at[k] for ks in hits for k in ks}, package, part)
    under = lambda k: sum(1 for b, _ in blocks if b < at[k]) - 1                # the heading a row stands under
    whole = set.intersection(*[{under(k) for k in ks} for ks in hits]) if hits else set()   # ... with every pin's row
    if not whole or -1 in whole:
        return other
    bad = ""
    for b in sorted(whole):
        head, cells = "\n".join(blocks[b][1]), [rows[k][1] for ks in hits for k in ks if under(k) == b]
        said, width = _bodies(head), max(map(len, cells))
        named = PT._package_header(head, width) if width > 1 else None
        if named:                                      # a column per package: the agreeing one, and those that print the same
            cells = [[set(PT._numbers(c)) for _, c in row] for row in cells if len(row) == width]
            said = set().union(*[_bodies(named[c][1]) for c in range(width) if all(r[c] == r[col] for r in cells)])
        turned = next((ln.strip() for ln in blocks[b][1] if re.search(r"(?i)\breversed?\s+(?:pin|lead)", ln)), "")
        if turned:
            return f"page {v.get('page')}'s table agrees, but it is headed for a reversed pinout ('{turned[:60]}'): whether this part has it is not known"
        whose = {ln: _coded(ln, package, part) for ln in blocks[b][1]} if not said else {}      # ('Pin Functions: DCK Package')
        if said & mine or True in whose.values():
            return None
        coded = [ln for ln, own in whose.items() if own is False]
        if not said and not coded:
            return other
        bad = bad or next(ln.strip() for ln in reversed(blocks[b][1]) if ln in coded or _bodies(ln))
    return why.format(v.get("page"), "table", bad[:60])


# ---------------------------------------------------------------- a row that calls its pin active low in words
# The bar over a name may be part of a picture, or drawn in a way no reader here sees: the row still says 'Active-low
# reset output'. A name with no mark is then not confirmed (audit 2026-12-21, REL-14). Not when the name says it in
# its letters (RESETB, CSN), nor when the page draws bars that are read: the maker marks its names, and not this one.
_SAID_LOW = re.compile(r"(?i)\bactive[\s-]*low\b|\blow[\s-]*active\b|\bactive\s+when\s+low\b")
_LOW_LETTERS = re.compile(r"(?i)^N(?:RST|RESET|CS|SS|OE|WE|CE|INT|IRQ|EN|SHDN|ALERT|FAULT|FLT|PG|MR|LDAC|CLR)|"
                          r"(?:RST|RESET|CS|SS|OE|WE|CE|INT|IRQ|EN|SHDN|ALERT|FAULT|FLT|PG|MR|LDAC|CLR|SYNC)(?:N|B|L|BAR)$")


def _unmarked(name, names=()):
    """No function of the pin's name is marked active low, by a sign or by its letters."""
    return not any(low or _LOW_LETTERS.search(part) for part, low in _name_parts(name, names))


def _said_low(pdf_bytes, v, pins, page_text="", barred=()):
    """The pins an agreeing table's own row calls active low while neither the symbol nor the page marks the name."""
    at, col, text = [], v.get("column") or 0, str(v.get("above") or page_text or "")
    if not _SAID_LOW.search(text):
        return []
    rows, lines, names = PT._rows(text, at), PT._joined_lines(text), [nm for _, nm in pins]
    out = [f"pin {n} {nm}" for (n, nm), ks in _pin_rows(rows, col, pins).items() if n not in barred and _unmarked(nm, names)
           and any(_SAID_LOW.search(lines[at[k]]) for k in ks)]
    if not out:
        return []
    try:
        seen = bar_words(pdf_bytes, _pages(v))
    except Exception:
        seen = {}
    mine = {part for nm in names for part, _ in _name_parts(nm)}                # (a bar over a pin's name: no other line)
    drawn = any(state and part in mine for page in seen.values() for ln in page for _, text, barred, over in ln
                if barred or any(over) for part, state in _word_parts(text, barred, over))
    return [] if drawn else out


_LOW_TOO = re.compile(_SAID_LOW.pattern + r"|(?i:\basserted\s+(?:when\s+)?low\b|\blow[\s-]+(?:true|asserted)\b|\bnegative[\s-]+(?:true|logic)\b|"
                      r"\binverted\s+(?:logic|input|enable|reset|shutdown|chip)\b)")
_EITHER = re.compile(r"(?i)\bactive[\s-]*high\s*(?:\([^)]*\)\s*)?(?:or|/)\s*(?:an?\s+)?active[\s-]*low\b|\bactive[\s-]*low\s*(?:\([^)]*\)\s*)?(?:or|/)\s*(?:an?\s+)?active[\s-]*high\b")
_DONE_LOW = r"(?:\blow\b|=\s*[0L]\b|\bL\s*=)"
_ON, _OFF = r"(?:enabl|activat|select|turns?\b[^.;]{0,30}\bon\b|start|on\b\s*(?:[,;.)]|$))", r"(?:shut|turns?\b[^.;]{0,30}\boff\b|disabl|power(?:s|ed)?[\s-]+down|standby|sleep)"
# a function's names, its word, and what a low level on it then does when it is active low
_WHEN_LOW = [(re.compile(rf"^(?:{a})$"), re.compile(rf"(?i)\b(?:{w})[\s-]+(?:input|pin|output|signal)\b"), re.compile(rf"(?i){_DONE_LOW}[^.;]{{0,30}}?\b{d}"))
             for a, w, d in (("EN|ENABLE|ON|CE|OE|CS|SS|G", "enable|chip[\\s-]+(?:enable|select)|output[\\s-]+enable|slave[\\s-]+select", _ON),
                             ("SHDN|SD|SHUTDOWN|PD|STBY|SLEEP|OFF", "shut[\\s-]?down|power[\\s-]?down|standby|sleep", _OFF),
                             ("RST|RESET|MR|CLR", "reset|clear", r"(?:reset|clear)"))]
# the same with the level said by a voltage or the ground, and the other way round: a high level that does the opposite. Nothing
# of the other level, and no other sentence or heading, stands between ('Drive EN high to turn on the regulator and low to turn it off')
# (below / above a voltage only: 'below 135\u00b0C, the output is turned on')
_VOLTAGE = r"\s+(?:about\s+)?(?:[\d.]+\s*m?V\b|V_?(?:I[LH]|EN|TH)\w*)"
_BELOW = rf"(?:\blow\b|\b(?:below|under|less\s+than){_VOLTAGE}|\b(?:to|at|=)\s*(?:the\s+)?(?:GND|ground)\b|=\s*(?:0\b(?!\.)|L\b)|\bL\s*=)"
_ABOVE = rf"(?:\bhigh\b|\b(?:above|over|greater\s+than){_VOLTAGE}|=\s*(?:1\b(?!\.\d|\s?[a-zA-Z\u00b5\u03bc\u03a9\uf000-\uf0ff])|H\b)|\bH\s*=)"
_REST = r"(?:(?!\b(?:low|high|below|above|on|off|not|from|disabl\w*)\b|(?-i:\n[A-Z]))(?:[^.;]|\.(?=\d))){0,40}?"
_TURN_ON, _TURN_OFF = (rf"(?:\bturn(?:s|ing|ed)?\b{_REST}\b{w}\b|{x})" for w, x in (
    ("on", r"\b(?:enabl|activat|select|start)|=\s*(?:on|enabled)\b"), ("off", r"\b(?:shut|disabl|power(?:s|ed)?[\s-]+down|standby|sleep)|=\s*(?:off|shut\w*|disabled)\b")))
_LEVEL_LOW = [[re.compile(rf"(?i){x}") for level, what in ways for x in (
    level + _REST + what, rf"{what}\w*{_REST}\b(?:when|if|while|by|with)\b{_REST}{level}")] for ways in (
    ((_BELOW, _TURN_ON), (_ABOVE, _TURN_OFF)), ((_BELOW, _TURN_OFF), (_ABOVE, _TURN_ON)), ((_BELOW, r"\b(?:reset|clear)"),))]
_LEVEL_LOW = [(rx, word, [done] + more) for (rx, word, done), more in zip(_WHEN_LOW, _LEVEL_LOW)]
_RAIL = re.compile(r"^(?:[APD]?V?GND\d?|[APDI]?V(?:IN|OUT|DD|CC|SS|EE|BAT|REF|O|I|S)?[A-Z]?\d?|IN|OUT|NC)$")


def low_unmarked(pdf_bytes, pins, texts=()):
    """The pins the symbol gives no active-low mark while the PDF, on any page, calls them active low or prints their name
    with a mark or a bar, 'pin 3 EN' each. For a drawing that stands on its own where the pin table did not agree
    (drawing_caption): the bar may be missing in it alone. Words: a sentence, or a table's row, that says active low (or what
    a low level does: _WHEN_LOW) and names the pin. Several names in it: all of them, or, where one is marked already, the
    nearest before the words and the one right after them. None in it: the last one before."""
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins or ()]
    every, bare, low = [nm for _, nm in pins], {}, set()
    for n, nm in pins:
        parts = _name_parts(nm, every)
        if nm and not PT.NC.match(nm) and not nm.endswith("/") and not any(m or _LOW_LETTERS.search(p) for p, m in parts):
            bare.update({p: n for p, _ in parts if not _RAIL.match(p)})
    marked = {p for nm in every for p, m in _name_parts(nm, every) if m or nm.endswith("/")}            # ('FAULT/': Micrel's mark)
    if not bare:
        return []
    pages = PT.page_texts(pdf_bytes)
    token = re.compile(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9]*(?![A-Za-z0-9])")
    for text in ("\n".join(map(str, pages.values())), "\n".join(map(str, texts or ()))):          # (a row may go on on the next page)
        last = ""
        for s in re.split(r"(?<=[.;])\s+", _EITHER.sub(" ", text)):
            hits = [m.span() for m in _LOW_TOO.finditer(s)]
            names = [(m.start(), PT.norm_name(m.group())) for m in token.finditer(s)]
            names = [(at, x) for at, x in names if x in bare or x in marked]
            if hits and not names:                     # ('EN | Enable. Active-low input.': the row's name stands before the sentence)
                ago = [PT.norm_name(m.group()) for m in token.finditer(last[-200:])]
                low |= {x for x in [x for x in ago if x in bare or x in marked][-1:] if x in bare}
            row = last[-200:] + " " + s                # the same cell: 'EN | Enable input. Logic low turns on the switch.'
            before_it = [(m.start(), PT.norm_name(m.group())) for m in token.finditer(row)]
            before_it = [(at, x) for at, x in before_it if x in bare or x in marked]
            for rx, _, done in _LEVEL_LOW:
                for m in (m for d in done for m in d.finditer(row) if m.end() > len(row) - len(s)):
                    low |= {x for x in [x for at, x in before_it if at < m.start()][-1:] if x in bare and rx.match(x)}
            last = row
            for a, b in hits:
                before, after = [x for at, x in names if at < a], [(at, x) for at, x in names if b <= at <= b + 40]
                own = bool(before) and before[-1] in marked             # (that one's own row: the next line is another pin's)
                close = before[-1:] + [x for at, x in after[:1] if not own or "\n" not in s[b:at]]
                low |= {x for x in (close if len(s) > 300 or any(x in marked for _, x in names) else [x for _, x in names]) if x in bare}
            for x in bare:
                for rx, word, done in _LEVEL_LOW:
                    if rx.match(x) and (hits and word.search(s) and not any(y in marked for _, y in names) or any(d.search(s) for d in done) and
                                        (word.search(s) or any(y == x for _, y in names))):
                        low.add(x)
    from .eval.score import active_low
    from .house_style import pin_low
    written = re.compile(r"[!*\\](\w+)|(\w+)(?:_[LNB]|[-_]?BAR|\\)|n([A-Z]\w+)")       # (marks that active_low does not take for one)
    has = [p for p, t in pages.items() if any(x in str(t or "").upper().replace("\u0305", "") for x in bare)]
    for page in bar_words(pdf_bytes, has).values():
        for ln in page:
            for _, w, barred, over in ln:
                w = w.strip(",;:()")
                own = written.fullmatch(w)
                low |= {PT.norm_name(x) for x in ([pin_low(w)[0]] if active_low(w) else []) + ([next(filter(None, own.groups()))] if own else [])
                        + ([w] if "\u0305" in w else [])} & set(bare)
                low |= {x for x, state in _word_parts(w, barred, over) if state and x in bare}
    return [f"pin {bare[x]} {x}" for x in sorted(low)]


_SAID_HIGH = re.compile(r"(?i)\bactive[\s-]*high\b|\bhigh[\s-]*active\b|\bactive\s+when\s+high\b|\basserted\s+(?:when\s+)?high\b|"
                        r"\bhigh[\s-]+(?:true|asserted)\b|\bpositive[\s-]+(?:true|logic)\b")
# what a high level does when the function is active high: _LEVEL_LOW's ways the other way round
_LEVEL_HIGH = [(rx, word, [re.compile(rf"(?i){x}") for level, what in ways for x in (
    level + _REST + what, rf"{what}\w*{_REST}\b(?:when|if|while|by|with)\b{_REST}{level}")]) for (rx, word, _), ways in zip(_WHEN_LOW, (
        ((_ABOVE, _TURN_ON), (_BELOW, _TURN_OFF)), ((_ABOVE, _TURN_OFF), (_BELOW, _TURN_ON)), ((_ABOVE, r"\b(?:reset|clear)s?\s+(?:the|all)\b"),)))]
_HIGHER = re.compile(r"(?i)\b(?:high|above|over|greater)\b|=\s*[1H]\b(?!\.\d)|\b[H1]\s*=")


def high_said(pdf_bytes, pins, says, texts=(), names=()):
    """Of the pins {number: name} whose symbol has an active-low bar that the maker's table and drawing print nowhere, those
    the PDF's words call active high: '3 EN' each. says: {number: its table row's words}; names: every pin's. The bar is KiCad's and stays unless the
    sheet objects, so this looks wider than low_unmarked does the other way: any doubt is an objection.
      - its row says active high, or what a high level does, and not that it is active low;
      - a sentence says active high (and not low, a choice or a polarity bit) beside the pin's name or its function's, or with none of names
        (then: after the last one of these), or says that the pin goes high when something happens;
      - a sentence says of an enable, shutdown or reset pin what a high level does when it is active high."""
    out, bare = set(), {}
    for n, nm in pins.items():
        bare.update({p: n for p, low in _name_parts(nm) if low})
    for n, say in says.items():
        say = _EITHER.sub(" ", str(say))
        own = [p for p, k in bare.items() if k == n]
        low = _LOW_TOO.search(say) or any(rx.match(p) and any(d.search(say) for d in done) for p in own for rx, _, done in _LEVEL_LOW)
        if own and (_SAID_HIGH.search(say) or _HIGHER.search(say) and not low):
            out.add(n)
    if not bare:
        return []
    spelt = {x for p in bare for x in (p, p.title())}  # ('Alert' too; never the word 'on')
    token = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(map(re.escape, spelt)) + r")(?![A-Za-z0-9])")
    any_name = {p for nm in names for p, _ in _name_parts(nm)}
    word_of = re.compile(r"(?<![A-Za-z0-9])[A-Z][A-Za-z0-9]*(?![A-Za-z0-9])")
    goes = {p: re.compile(rf"(?i)(?<![A-Za-z0-9]){re.escape(p)}(?:\s+(?:pin|output|signal))?\s+(?:goes|becomes|is\s+(?:driven|pulled|asserted|set))\s+"
                          r"(?:logic\s+)?high\s+(?:when|if|on|upon|to)\b") for p in bare if not any(rx.match(p) for rx, _, _ in _LEVEL_HIGH)}
    for text in ("\n".join(map(str, PT.page_texts(pdf_bytes).values())), "\n".join(map(str, texts or ()))):
        last = ""
        for s in re.split(r"(?<=[.;])\s+", _EITHER.sub(" ", text)):
            named = {bare[PT.norm_name(m.group())] for m in token.finditer(s)}
            if _SAID_HIGH.search(s) and not _LOW_TOO.search(s):
                pins_in = [(m.start(), PT.norm_name(m.group())) for m in word_of.finditer(s) if PT.norm_name(m.group()) in any_name | set(bare)]
                for h in _SAID_HIGH.finditer(s):      # (a table without full stops is one sentence: the names on that line, the last before it and the next)
                    a, b = s.rfind("\n", 0, h.start()) + 1, (s + "\n").index("\n", h.end())
                    near = [x for at, x in pins_in if a <= at < b] + [x for at, x in pins_in if at < h.start()][-1:] + \
                        [x for at, x in pins_in if h.end() <= at <= h.end() + 40][:1]
                    out |= {bare[x] for x in near if x in bare} | {n for p, n in bare.items() for rx, word, _ in _LEVEL_HIGH
                                                                   if rx.match(p) and word.search(s[max(0, h.start() - 80):h.end() + 80])}
                if not pins_in:
                    out |= {bare[PT.norm_name(m.group())] for m in list(token.finditer(last[-200:]))[-1:]}
            out |= {bare[p] for p, rx in goes.items() if rx.search(s)}
            for p, n in bare.items():
                out |= {n for rx, word, done in _LEVEL_HIGH if rx.match(p) and (n in named or word.search(s)) and any(d.search(s) for d in done)}
            last = last[-200:] + " " + s
    return [f"{n} {p}" for p, n in bare.items() if n in out]


# Off (stress test 2026-12-22): an agreement of the printed lines confirms nothing, only what they object to is heard. Of a
# table with a number column per device their rows lose the dashes of the empty cells, so a read of the sister device's
# column was confirmed (MCP6001R's for an MCP6001: the supply pins exchanged). On again when the column is tied to the part.
LINES_CONFIRM = False


def _held(pdf_bytes, v, pins, part, plain=False, package=(), barred=()):
    """The guards every agreement with the PDF's text passes -> None when it stands, else the verdict in its place
    ('unchecked', marked refused): a table titled for another device (_another_devices) or headed for another package
    (_another_package), a second table on its page, a row that calls its pin active low in words (_said_low), the
    marks printed on part of a name (_bars_agree). plain: the agreement is pin_text's own (check_pdf), not a further
    reader's."""
    if _another_devices(v, pins, part):
        return {"status": "unchecked", "page": v.get("page"), "refused": True,
                "why": f"page {v.get('page')}'s table agrees, but its title names other devices than {part}"}
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins or ()]
    texts = PT.page_texts(pdf_bytes)
    if part and not v.get("above"):                    # a table read as a drawing, by where its words stand: no heading of its own
        titles = [_other_titles(str(texts.get(p) or "").splitlines(), part) for p in _pages(v)]
        if any(titles) and all(all(t.values()) for t in titles if t):
            return {"status": "unchecked", "page": v.get("page"), "doubt": True, "refused": True,
                    "why": f"page {v.get('page')}'s pins agree, but the page's pin table is titled for other devices than {part}"}
    here = "\n".join(str(texts.get(p) or "") for p in _pages(v))
    why = _another_package(v, pins, package, here, part)
    if why:
        return {"status": "unchecked", "page": v.get("page"), "doubt": True, "refused": True, "another": True, "why": why}
    ruled = lambda p: PG.own_column(pdf_bytes, p, _own_rows(texts.get(p), v.get("column") or 0, pins)[0], package, part)
    if plain and str(v.get("where") or "").startswith("pin table"):
        for p in _pages(v):
            theirs = _foreign_entries(texts.get(p), v.get("column") or 0, pins, part)
            if theirs:
                return {"status": "unchecked", "page": p, "doubt": True, "refused": True,
                        "why": f"page {p}'s pin list agrees, but its text gives {', '.join(theirs[:4])} for another device than {part}"}
            rails = _two_rails(texts.get(p), v.get("column") or 0, pins)
            if rails:
                return {"status": "unchecked", "page": p, "doubt": True, "refused": True,
                        "why": f"page {p}'s table names {rails}, and the symbol gives both one name"}
            known = _column_known(v, texts.get(p), pins, part, package)
            uneven = [] if known else _uneven_columns(texts.get(p), v.get("column") or 0, pins)
            if uneven or known is False:                                  # (the table's ruled lines may tell the column by its heading)
                known = ruled(p)
                if not known:
                    what = f"another of its number columns has no number for {', '.join(uneven[:4])}" if uneven else \
                        "in a number column that is not headed for this part's package"
                    return {"status": "unchecked", "page": p, "doubt": True, "refused": True,
                            "why": f"page {p}'s table agrees, but {what}: which column is this part's package or variant is not in the text"}
            twice = _second_names(texts.get(p), v.get("column") or 0, pins, part, known)
            if twice and not known and all(t.endswith(" NC") for t in twice) and ruled(p):
                twice = _second_names(texts.get(p), v.get("column") or 0, pins, part, True)
            if twice:
                return {"status": "unchecked", "page": p, "doubt": True, "refused": True, "twice": True, "why": _TWICE.format(p, ", ".join(twice[:4]))}
    low = _said_low(pdf_bytes, v, pins, here, barred)
    if low:
        return {"status": "unchecked", "page": v.get("page"), "refused": True,
                "why": f"the pin numbers agree with page {v.get('page')}, but its text calls {', '.join(low[:4])} active low, and "
                       "neither the symbol nor the name as the page's text prints it has a mark (a bar drawn as a picture?)"}
    held = _bars_agree(pdf_bytes, v, pins, plain)
    return dict(held, refused=True) if held else None


def _together(said, lifted=False):
    """The further readers' verdicts [(which reader, verdict or None)] as one, or None when the plain verdict stands
    as pin_text gives it.
      - An agreement a reader's own guards refused with a doubt (marked refused: the marks on part of a name, a
        second table beside or below the agreeing one, this part's device column or pin list agreeing while another
        page prints other numbers) keeps that doubt: 'unchecked' with a doubt.
      - A reader's own objection (it reads the text otherwise: 'disagreed', or a doubt) makes the verdict 'unchecked'
        with a doubt only when (a) another further reader AGREED: one PDF must not confirm two different pin maps
        (review 2026-12-09, HIGH 4), or (b) `lifted`: pin_text's own disagreement or doubt was set aside for a
        part-read drawing (_plain), and nothing may then be more lenient than pin_text was. Never 'disagreed': these
        readers are newer than the plain check. An objection by itself changes nothing (second review 2026-12-09,
        MEDIUM 6: the printed lines read a pinout drawing as a two-column table and 'doubted' right reads that the
        plain check leaves to the drawing check).
      - The one objection that is explained: the printed-lines reader's about a page whose table has one number
        column per device, when the device-column reader agrees on that same page (it read all the devices' columns
        as one table's).
      - Else the first agreement; else, when a guard refused an agreement without a doubt, 'unchecked' with its
        reason."""
    agreed = [(how, w) for how, w in said if w and w.get("status") == "agreed"]
    kept = [(how, w) for how, w in said if w and w.get("refused") and w.get("doubt")]
    against = [(how, w) for how, w in said if w and not w.get("refused") and (w.get("status") == "disagreed" or w.get("doubt"))]
    column = [w for how, w in agreed if how == COLUMN]
    if column:
        against = [(how, w) for how, w in against if not (how == LINES and w.get("page") in _pages(column[0]))]
    if not (agreed or lifted):
        against = []                                   # an objection by itself: the plain verdict, as pin_text gives it
    if kept or against:
        how, w = (kept + against)[0]
        first = f"{agreed[0][0]} agrees (page {agreed[0][1].get('page')}), but " if agreed else ""
        return {"status": "unchecked", "doubt": True, "page": w.get("page"),
                "why": f"{first}{how} says otherwise: {w.get('why')}"}
    if agreed:
        return agreed[0][1]
    refused = [w for _, w in said if w and w.get("refused")]
    return {k: x for k, x in refused[0].items() if k != "refused"} if refused else None


def _numbers_only(pins):
    """Does the symbol name its pins by nothing but numbers ('1', '2', '3': a read that copied the pin numbers; the
    no-connects and unnamed pins aside)? Such a name is printed by its own number in any numbered list: it agrees
    with every table and confirms nothing."""
    names = [PT.norm_name(nm) for _, nm in pins or () if not PT.NC.match(str(nm or "").strip())]
    return not any(nm and not re.fullmatch(r"[0-9]+", nm) for nm in names)


def _stands(pdf_bytes, v, pins, part, package, barred=()):
    """pin_text.check_pdf's agreement `v` past the guards (_held) -> `v`, or the verdict in its place. The ruled-table
    reader's (pin_grid) compares devices and marks itself: only its table's package is asked here."""
    try:
        if v.get("via") == PG.VIA:
            texts = PT.page_texts(pdf_bytes)
            why = _another_package(v, [(str(n).strip(), str(nm or "").strip()) for n, nm in pins], package,
                                   "\n".join(str(texts.get(p) or "") for p in _pages(v)), part)
            return {"status": "unchecked", "page": v.get("page"), "doubt": True, "another": True, "why": why} if why else v
        held = _held(pdf_bytes, v, pins, part, plain=True, package=package, barred=barred)
    except Exception:
        held = {"status": "unchecked", "page": v.get("page"), "doubt": True,
                "why": f"page {v.get('page')}'s table agrees, but its title and active-low marks could not be checked"}
    return {k: x for k, x in held.items() if k != "refused"} if held else v


def check_library(pdf_bytes, pins, part=None, package=(), barred=()):
    """pin_text.check_pdf for a library's symbol (a KiCad symbol matched by name, a standard pinout): its agreement
    passes the same guards a datasheet read's does (_stands), and no further reader is asked. barred: the numbers of
    pins given without the bar the symbol has (maker_names): words that call those active low are no objection."""
    v = PT.check_pdf(pdf_bytes, pins, part=part, package=package, **({"barred": barred} if barred else {}))
    return _heard(pdf_bytes, _stands(pdf_bytes, v, pins, part, package, barred), pins, part) if pdf_bytes and v.get("status") == "agreed" else v


def _heard(pdf_bytes, v, pins, part):
    """The agreement `v` of one page while no other page's words speak against it (pin_drawing.denied: 'gate and source are
    swapped', 'pin 1 is the source'), else the doubt in its place."""
    from . import pin_drawing as PD
    if v.get("status") != "agreed":
        return v
    try:
        why = PD.denied(PT.page_texts(pdf_bytes), part, {str(n).strip(): str(nm or "").strip() for n, nm in pins or ()})
    except Exception as e:                             # (words that could not be read confirm nothing)
        why = f"its words could not be searched for another pinout ({type(e).__name__})"
    return {"status": "unchecked", "page": v.get("page"), "doubt": True, "why": f"page {v.get('page')} agrees, but {why}"} if why else v


def _see_through(picture):
    """Is a picture a watermark, the page showing through it (its mean opacity under a half)? One that cannot be drawn is
    taken to cover what is under it."""
    try:
        bitmap = picture.get_bitmap(render=True)
        alpha = bytes(bitmap.buffer)[3::4]
        return bitmap.n_channels == 4 and sum(alpha) < 128 * len(alpha)
    except Exception:
        return False


def _hidden_words(page, names):
    """Of a page's pieces of text: (how many a person does not see, how many they do, is one of `names` among the hidden).
    Not seen: drawn invisible or as a clip, under a point tall, under a picture laid over it (a scan may be cut
    into strips or tiles, so what the pictures cover is added up), or white on a picture. Pictures and words inside a form are
    measured where the form puts them on the page."""
    import ctypes
    import pypdfium2.raw as raw
    from .pdf_overline import _apply, _then
    here = (1, 0, 0, 1, 0, 0)
    forms, pictures, words = {0: here}, [], []

    def place(o, up):
        x0, y0, x1, y1 = o.get_bounds()
        at = [_apply(up, x, y) for x in (x0, x1) for y in (y0, y1)]
        return min(x for x, _ in at), min(y for _, y in at), max(x for x, _ in at), max(y for _, y in at)

    def shared(a, b):
        return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    rgba = [ctypes.c_uint() for _ in range(4)]
    layer = page.get_textpage()
    for k, o in enumerate(page.get_objects(max_depth=6)):
        up = forms.get(getattr(o, "level", 0), here)
        if o.type == raw.FPDF_PAGEOBJ_FORM:
            forms[getattr(o, "level", 0) + 1] = _then(o.get_matrix().get(), up)
        elif o.type == raw.FPDF_PAGEOBJ_IMAGE:
            pictures.append((k, place(o, up), o))
        elif o.type == raw.FPDF_PAGEOBJ_TEXT:
            size = raw.FPDFTextObj_GetText(o, layer, None, 0)
            buffer = (ctypes.c_ushort * (size // 2 + 1))()
            raw.FPDFTextObj_GetText(o, layer, buffer, size)
            text = "".join(map(chr, buffer)).strip("\0 ")
            if text:
                white = raw.FPDFPageObj_GetFillColor(o, *map(ctypes.byref, rgba)) and min(c.value for c in rgba[:3]) > 240
                mode = raw.FPDFTextObj_GetTextRenderMode(o)
                words.append((k, place(o, up), text, mode in (raw.FPDF_TEXTRENDERMODE_INVISIBLE, raw.FPDF_TEXTRENDERMODE_CLIP), white))
    clear = {}

    def covers(j, picture):                            # drawn only for a picture that lies over words
        if j not in clear:
            clear[j] = _see_through(picture)
        return not clear[j]
    names = {PT.norm_name(nm) for nm in names} - {""}
    hidden = seen = 0
    named = False
    for k, box, text, unseen, white in words:
        area = max((box[2] - box[0]) * (box[3] - box[1]), 1e-6)
        over = [(j, shared(box, at), o) for j, at, o in pictures if shared(box, at) > 0]
        if unseen or (max if len(text) < 3 else min)(box[2] - box[0], box[3] - box[1]) < 1 and re.search(r"\w", text) \
                or white and sum(part for _, part, _ in over) > area / 2 \
                or sum(part for j, part, o in over if j > k and covers(j, o)) > area / 2:
            hidden += 1
            named = named or any(PT.norm_name(t.strip(",;:()")) in names for t in text.split())
        else:
            seen += 1
    return hidden, seen, named


def scanned(pdf_bytes, pages, names=()):
    """The first of these pages whose words are not what a person sees on it, as on a scan with the words OCR read laid
    over it: most of its pieces of text are hidden, or one that says one of `names` (the pins') is. None when none is. A
    maker's watermark over printed text (Everlight's EL357N sheet) hides nothing."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        for p in pages:
            hidden, seen, named = _hidden_words(doc[p - 1], names)
            if named or hidden > seen:
                return p
        return None
    finally:
        doc.close()


def check_pdf(pdf_bytes, pins, pin_count=None, part=None, package=(), blank=False, description=None):
    """What the PDF's text says of a datasheet read's pins (_check_pdf). On a scanned page the text is what OCR made of the
    picture, the bar over a name is not in it, and the reader was given the same words: it may object to a read, but its
    agreement is no second look (stress test 2026-12-22: 21 of 26 reads that followed a wrong OCR text went out)."""
    v = _check_pdf(pdf_bytes, pins, pin_count, part, package, blank, description)
    if pdf_bytes and part and v.get("status") == "unchecked" and \
            (not v.get("doubt") and not v.get("refused") or v.get("twice")):
        try:
            from . import case_style as CS, diode_symbol as DS
            v = _captioned(pdf_bytes, v, pins, part, package) or (None if v.get("doubt") else CS.check(pdf_bytes, pins, part, package)
                                                                      or DS.check(pdf_bytes, pins, part, package)
                                                                      or _trimmer(pdf_bytes, pins, part)) or v
        except Exception:                              # (a drawing that cannot be read so confirms nothing)
            pass
    if not pdf_bytes or v.get("status") != "agreed":
        return v
    left = _pad_left_out(pdf_bytes, v, pins, pin_count, part, package)
    if left:
        return {"status": "unchecked", "page": left["page"], "doubt": True, "why": f"the leads agree, but {left['why']}"}
    try:
        page = scanned(pdf_bytes, _pages(v), [nm for _, nm in pins or ()])
    except Exception:                                  # (a page that cannot be looked at confirms nothing)
        page = _pages(v)[0]
    return {"status": "unchecked", "page": page, "why": f"page {page} is a scan, or its words are hidden: such text is what "
            "OCR read from the picture, no separate proof of the pin names"} if page else _heard(pdf_bytes, v, pins, part)


def _pad_left_out(pdf_bytes, v, pins, pin_count, part, package):
    """Another reader's agreement on the leads of a symbol without an exposed pad (a drawing seen from above, printed lines
    that give the pad no number) proves no pad away: pin_grid's verdict when the ruled pin table of these very pins has
    a row for one (MP1584EN's 'GND, Exposed Pad | 5'), else None."""
    if v.get("via") == PG.VIA or PT._ep_pin([(str(n).strip(), str(nm or "").strip()) for n, nm in pins or ()], pin_count):
        return None
    try:
        w = PG.check(pdf_bytes, pins, part, package, True, pin_count)
    except Exception:
        return None
    return w if w and w.get("left_out") else None


def _check_pdf(pdf_bytes, pins, pin_count=None, part=None, package=(), blank=False, description=None):
    """pin_text.check_pdf, then the further readers of this module where it found no pin table (see the module doc).
    pin_text's own agreement passes the guards a further reader's passes (_held: a table titled for another device,
    the marks on one function of a name); refused there, it is 'unchecked' (with a doubt when the page prints a mark
    the symbol lacks), and a guard that breaks confirms nothing.
    Else the verdict is pin_text's own unless a further reader agreed and none said otherwise (_together): then that
    reader's, with 'via' saying how the text was read. Every reader is asked; one that breaks was not heard, and
    then nothing is confirmed (the plain verdict stands as it was). A symbol named by numbers only (_numbers_only)
    is not put to the further readers."""
    pins, ordered = PT.carried_orders(pdf_bytes, pins)
    kw = dict(pin_count=pin_count, part=part, package=package, blank=blank, **({"ordered": ordered} if ordered else {}))
    lifted = []
    v = _plain(pdf_bytes, pins, kw, lifted)
    if pdf_bytes and v.get("status") == "agreed":
        return _stands(pdf_bytes, v, pins, part, package)
    if not pdf_bytes or v.get("status") != "unchecked" or v.get("doubt") or _numbers_only(pins):
        return v
    try:
        lines = _visual(pdf_bytes, pins, dict(kw))
        if not LINES_CONFIRM and lines and lines.get("status") == "agreed":
            lines = None
        said = [(LINES, lines), (COLUMN, _device_column(pdf_bytes, pins, dict(kw))),
                (LISTS, _pin_lists(pdf_bytes, pins, dict(kw))), (PADS, _crystal(pdf_bytes, pins, description))]
        return _together(said, bool(lifted)) or v
    except Exception:
        return v


def _captioned(pdf_bytes, v, pins, part, package):
    """The pinout drawing that its caption gives to this part among its sisters' on one page (drawing_caption), every pin's
    name placed by its printed number in that drawing alone -> 'agreed', or None. It answers one doubt only: the names that
    `v` found a second time are the sisters', on that very page (_TWICE); any other stands."""
    from . import drawing_caption as DC, pin_drawing as PD, pdf_overline as PO
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins or ()]
    package, names = [str(p) for p in package or () if p], [nm for _, nm in pins]
    if sorted(n for n, _ in pins) != sorted(str(k) for k in range(1, len(pins) + 1)) or not all(names) or _numbers_only(pins) \
            or not package:
        return None
    texts = DC.page_texts(pdf_bytes)
    pages = DC.pages_with_captions(texts, part, names)
    own = DC.own_page(pdf_bytes, pages, part, package, len(pins), names, texts=texts) if pages else None
    if own is None or v.get("twice") and v.get("page") != own.page:
        return None
    found, mapping = [], dict(pins)
    if PD.placed_names(pdf_bytes, [own.page], mapping, dual=PD.dual_row(package) and len(pins) % 2 == 0, quad=PD.quad_row(package),
                       words_of=lambda d, p: own.words, bars_of=PO.page_bars, pins=pins, packages=package, found=found) or not found:
        return None
    look = PD.Pages(pdf_bytes, part, package)
    if PD.another_name(look, part, package, [own.page], found, names) or PD.denied(look.texts, part, mapping) or \
            low_unmarked(pdf_bytes, pins, texts):
        return None
    # (above: the device the caption stands for, for librarian's question whose drawing it is: pin_text.sister_doubt)
    return {"status": "agreed", "page": own.page, "pins": len(pins), "where": f"pinout drawing captioned {own.caption}",
            "above": DC.device(own.caption, part)}


_TRIMMER = {"CCW": "CCW", "CW": "CW", "WIPER": "WIPER", "W": "WIPER"}


def _trimmers_model(texts, part):
    """Does the sheet print this trimmer's model ('TC33X', the number up to its first hyphen), or its series alone ('TC33',
    '3214') and no other letter's model of it?"""
    from . import drawing_caption as DC
    model = re.split(r"[^A-Z0-9]", DC._HYPHENS.sub("-", str(part or "")).strip().upper())[0]
    series = re.match(r"[A-Z]{1,5}\d{2,}|\d{4}", model)
    page = DC._HYPHENS.sub("-", "\n".join(map(str, texts))).upper()
    if not series or not re.search(rf"(?<![A-Z0-9]){series.group()}", page):
        return False
    said = set(re.findall(rf"(?<![A-Z0-9]){series.group()}[A-Z0-9]*", page))
    return model in said or said == {series.group()}


def _trimmer(pdf_bytes, pins, part):
    """A three-pin potentiometer's symbol against the one schematic of its sheet that prints CCW, WIPER and CW each beside its
    own circled number (Bourns' trimmers) -> 'agreed', or None. The three words stand once in the whole PDF, on one page;
    each has one of 1, 2, 3 within three letters' height, no other number nearer than three times as far, and is that
    number's nearest of the three; the sheet is this part's (_trimmers_model); and the numbers are of one size, the wiper's between the two ends'."""
    from . import drawing_caption as DC, pin_drawing as PD
    want = {str(n).strip(): _TRIMMER.get(str(nm or "").strip().upper()) for n, nm in pins or ()}
    if len(pins or ()) != 3 or set(want) != {"1", "2", "3"} or set(want.values()) != {"CCW", "WIPER", "CW"}:
        return None
    texts = DC.page_texts(pdf_bytes)
    if not _trimmers_model(texts, part):
        return None
    said = [(p, m.group()) for p, t in enumerate(texts, 1) for m in re.finditer(r"(?i)\b(?:CCW|CW|WIPER)\b", t)]
    if len(said) != 3 or len({p for p, _ in said}) != 1 or {w.upper() for _, w in said} != {"CCW", "CW", "WIPER"}:
        return None
    words = PD.page_words(pdf_bytes, said[0][0])
    labels = {w[0].upper(): w for w in words if w[0].upper() in ("CCW", "CW", "WIPER")}
    nums = [w for w in words if re.fullmatch(r"\d+", w[0])]
    if len(labels) != 3 or len(nums) < 3:
        return None
    away = lambda w, q: (max(w[3] - q[4], q[3] - w[4], 0.0) ** 2 + (w[2] - q[2]) ** 2) ** 0.5
    own = {}
    for name, w in labels.items():
        near = sorted(nums, key=lambda q: away(w, q))
        first = away(w, near[0])
        if first > 3 * w[5] or away(w, near[1]) < 3 * max(first, w[5]) or min(labels.values(), key=lambda x: away(x, near[0])) is not w:
            return None
        own[name] = near[0]
    high = [q[5] for q in own.values()]
    a, b, c = (own[k][1] for k in ("CCW", "WIPER", "CW"))
    if max(high) > 1.1 * min(high) or not min(a, c) < b < max(a, c) or {q[0]: k for k, q in own.items()} != want:
        return None
    return {"status": "agreed", "page": said[0][0], "pins": 3, "where": "schematic's numbered terminals"}


def _another_devices(v, pins, part):
    """Is the table a further reader agreed with titled for other devices than this part ('Pin Functions - UCC27512'
    over a table that a UCC27511's read fits name for name, both tables on one page)? Its heading (the verdict's
    'above': the lines over its first row, and its rows) has a pin-table title that names devices, none of which
    begins this part's number, and a pin's rows all stand under such a title (the nearest title over a row is its
    table's). A pin whose row is not found in the heading: any such title refuses. A title that names a package
    ('Pin Functions: SOT23-5') names no device."""
    if not part:
        return False
    lines = str(v.get("above") or "").splitlines()
    other = _other_titles(lines, part)                 # line index of a title -> does it name only other devices
    if not any(other.values()):
        return False
    heads = [[PT.norm_name(t.strip(",;:()")) for t in line.split()[:4]] for line in lines]
    hits, at = {}, []
    if PT._joined_lines(v["above"]) == lines:              # (a name found by its class only: '-' printed '-IN A')
        hits = _pin_rows(PT._rows(v["above"], at), v.get("column") or 0, pins)
    for num, name in pins:
        want = PT.norm_name(name)
        if not want:                                   # a library symbol's pin with no name: nothing to look for
            continue
        rows = [k for k, head in enumerate(heads) if k not in other and str(num) in head and want in head] \
            or [at[k] for k in hits.get((str(num).strip(), str(name or "").strip()), ()) if at[k] not in other]
        if not rows:
            return True
        if all(other.get(max((t for t in other if t < k), default=-1)) for k in rows):
            return True
    return False
