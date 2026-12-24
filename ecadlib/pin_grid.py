"""A pin table read by its RULED LINES: which cell of the table each word stands in. No model, no network.

pin_text reads a table line by line, and a table whose cells wrap loses its rows there: a list of pins over two lines
('1, 6, 11,' / '15, 20'), a name broken by a narrow column ('GND/HEATSI' / 'NK', 'AIN6/IOUT/VBIAS/' / 'REFIN2(+)'), a
ball column with one ball a line, a range of names beside a range of numbers. Nearly every maker draws the table's
lines, and they say where a cell starts and ends. This reader takes the lines from the PDF (path objects), puts each
printed word in the cell between them and reads the table column by column:
  tables(pdf_bytes)      [{page, pages, heads, rows}] of every ruled table with a column headed 'NAME' / 'SYMBOL' /
                         'MNEMONIC' and one or more columns of pin numbers (_page_tables)
  check(pdf_bytes, pins) those tables against a symbol's pins

Stricter than pin_text where it can be: it agrees only when the numbers of ONE column, over the whole table (all its
pages), are exactly the symbol's, each given to one name, and every name is the symbol's, active-low marks compared
function by function. The one exception is the exposed pad, which a table prints by name with no number.
  which column   a table with several number columns: the one whose heading names this part's package and no other
                 does; else the only one that holds exactly these pin numbers, every other column another set.
  which row      a number two rows claim ('OVP 8 (For TPS26630 Only)', 'PLIM 8 (For TPS26632, TPS26633 Only)') is the
                 row's whose devices are this part's; rows that do not say so leave a doubt.
  which table    two whole tables that give these numbers different names: a doubt, unless the other's title names
                 other devices only.
  name ranges    'OUTB0-OUTB7 | 9, 12, ... 30' gives no name a number of its own (MAX7219: 'DIG 0-DIG 7 | 2, 3, 5-8,
                 10, 11', and DIG 4 is pin 3): read in order, and believed only when a drawing or list in the text
                 prints each of those names with that number."""
import re

from . import pin_text as PT

PAGES = 80
NEAR = 3.0                # pt: two ends nearer than this meet
HEAD = 45                 # pt: a table heading is no higher than this
GAP = 10                  # pt: rows drawn as boxes of their own stand no further apart than this
LONG = 60                 # pt: a horizontal line that hangs on no vertical one is a table's when this long
VIA = "the table's ruled lines"
_SEEN = {}                # sha256 of a PDF -> tables (the last few)
_NAME_HEAD = re.compile(r"(?i)^(?:(?:pin|pad|ball|bump|terminal|signal|lead)\s*)?(?:names?|symbols?|mnemonics?)"
                        r"(?:\s*\(?[\d*]\)?)?$|^(?:signal|mnemonic)s?$")
_NOTE = re.compile(r"(?<=.)(?:\[\d\]|\(\d\)(?:\(\d\))*)$")        # a footnote's mark on a cell: '6[1]', 'NC(1)'
_NUMBER = re.compile(r"^(?:\d{1,3}|[A-Z]{1,2}\d{1,2})$")
_RUN = re.compile(r"^(\d{1,3})[-–—](\d{1,3})$")
_PAD = re.compile(r"(?i)^(?:PowerPAD(?:TM)?|(?:exposed|e|thermal|die|center|centre|power)?[\s-]*(?:thermal|die)?[\s-]*pad(?:dle)?|"
                  r"E\.?P\.?(?:AD)?|TP|DAP|mb|mounting\s+base|tab|flag|slug|bottom)\b")
_DEVICE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{1,6}\d{2,}[A-Za-z0-9]*")
_TIED_TO = re.compile(r"(?i)\b(?:connect|solder|tie|short)\w*\b[^.]*?\bto\s+([^.]*)")
_TITLE_LINES = 60         # pt over a table: its title


# ---------------------------------------------------------------- the lines a page draws
def _rules(page, turned=None):
    """The straight horizontal and vertical lines of a page's paths, long ones only: ([(x0, x1, y)], [(y0, y1, x)]).
    A filled or stroked rectangle gives its four sides (a table drawn box by box, a shaded row)."""
    import ctypes
    import pypdfium2.raw as R
    from . import pdf_overline as OV
    across, up, forms = [], [], {0: (1, 0, 0, 1, 0, 0)}
    x, y = ctypes.c_float(), ctypes.c_float()
    for o in page.get_objects(max_depth=4):
        lv = getattr(o, "level", 0)
        above = forms.get(lv, (1, 0, 0, 1, 0, 0))
        if o.type == R.FPDF_PAGEOBJ_FORM:
            forms[lv + 1] = OV._then(o.get_matrix().get(), above)
            continue
        if o.type != R.FPDF_PAGEOBJ_PATH:
            continue
        n = R.FPDFPath_CountSegments(o.raw)
        if not 0 < n <= 20000:
            continue
        m, start, last = OV._then(o.get_matrix().get(), above), None, None

        def line(a, b):
            if abs(a[1] - b[1]) <= 0.6 and abs(a[0] - b[0]) >= 8:
                across.append((min(a[0], b[0]), max(a[0], b[0]), (a[1] + b[1]) / 2))
            elif abs(a[0] - b[0]) <= 0.6 and abs(a[1] - b[1]) >= 5:
                up.append((min(a[1], b[1]), max(a[1], b[1]), (a[0] + b[0]) / 2))
        for i in range(n):
            seg = R.FPDFPath_GetPathSegment(o.raw, i)
            if not R.FPDFPathSegment_GetPoint(seg, ctypes.byref(x), ctypes.byref(y)):
                continue
            at, kind = OV._apply(m, x.value, y.value), R.FPDFPathSegment_GetType(seg)
            if kind == R.FPDF_SEGMENT_MOVETO:
                start = at
            elif kind == R.FPDF_SEGMENT_LINETO and last:
                line(last, at)
            last = at
            if R.FPDFPathSegment_GetClose(seg) and start:
                line(at, start)
                last = start
    return across, up


def _runs(lines):
    """Lines [(a, b, at)] joined where they continue each other: [(a, b, at)]."""
    out = []
    for a, b, at in sorted(lines, key=lambda q: (round(q[2] / 1.5), q[0])):
        for k in range(len(out) - 1, max(len(out) - 40, -1), -1):
            p = out[k]
            if abs(p[2] - at) <= 1.5 and a <= p[1] + NEAR and b >= p[0] - NEAR:
                out[k] = (min(a, p[0]), max(b, p[1]), p[2])
                break
        else:
            out.append((a, b, at))
    return out


def _table_lines(across, up):
    """A page's lines that may be a table's: the vertical ones, and the horizontal ones that run from one vertical
    line to another, or are long (LONG) and end where the horizontal lines of three or more heights end (a table
    with no outer or no vertical lines). The bar over a name, an underline and a drawing's strokes end anywhere."""
    up = [u for u in _runs(up) if u[1] - u[0] >= 8]
    ends = {}
    for a, b, y in across:
        for x in (a, b):
            for k in (round(x / 2) - 1, round(x / 2), round(x / 2) + 1):
                ends.setdefault(k, set()).add(round(y))
    at_up = lambda x, y: any(abs(u[2] - x) <= NEAR and u[0] - NEAR <= y <= u[1] + NEAR for u in up)
    many = lambda x: len(ends.get(round(x / 2), ())) >= 3
    kept = _runs([q for q in across if all(many(x) or at_up(x, q[2]) for x in q[:2])])
    return [q for q in kept if q[1] - q[0] >= LONG or at_up(q[0], q[2]) and at_up(q[1], q[2])], up


def _carried(across, up):
    """A table that draws its vertical lines in the heading only (NXP: 'Symbol | Pin | Description' boxed, the rows
    under lines from side to side): the heading's vertical lines carried down to the last line of the same two ends,
    and one row step more (the last row of a page has no line under it). -> (across, up, [where a step was added])."""
    across, up, ends = list(across), list(up), []
    for y in sorted({round(u[0], 1) for u in up}):
        feet = [u for u in up if abs(u[0] - y) <= NEAR]
        base = [q for q in across if abs(q[2] - y) <= NEAR and all(q[0] - NEAR <= u[2] <= q[1] + NEAR for u in feet)]
        if len({round(u[2] / 4) for u in feet}) < 2 or not base:
            continue
        a, b, low = base[0]
        under = sorted((q[2] for q in across if abs(q[0] - a) <= NEAR and abs(q[1] - b) <= NEAR and q[2] < low - NEAR), reverse=True)
        steps = [p - q for p, q in zip([low] + under, under)]
        while steps and max(steps) > 4 * sorted(steps)[len(steps) // 2]:       # a line far below is another table's
            cut = next(k for k, d in enumerate(steps) if d > 4 * sorted(steps)[len(steps) // 2])
            under, steps = under[:cut], steps[:cut]
        if len(under) < 2 or any(a + NEAR < u[2] < b - NEAR and u[1] <= low + NEAR and u[1] > under[-1] + NEAR for u in up):
            continue
        end = under[-1] - sorted(steps)[len(steps) // 2]
        across.append((a, b, end))
        ends.append(end)
        up += [(end, low, u[2]) for u in feet]
    for y in sorted({round(u[1], 1) for u in up}):     # ... and the other way round (Analog Devices: the rows are divided,
        tops = [u for u in up if abs(u[1] - y) <= NEAR]     # the heading over them is not): carried up into the heading
        base = [q for q in across if abs(q[2] - y) <= NEAR and all(q[0] - NEAR <= u[2] <= q[1] + NEAR for u in tops)]
        if len({round(u[2] / 4) for u in tops}) < 2 or not base:
            continue
        a, b, _ = max(base, key=lambda q: q[1] - q[0])
        over = [q[2] for q in across if abs(q[0] - a) <= NEAR and abs(q[1] - b) <= NEAR and y + NEAR < q[2] <= y + HEAD]
        if over and not any(a + NEAR < u[2] < b - NEAR and u[0] < max(over) - NEAR and u[1] > y + NEAR for u in up):
            up += [(y, max(over), u[2]) for u in tops]
    return across, _runs(up), ends


_HEAD_WORD = re.compile(r"(?i)^(?:PINS?|TERMINALS?|BALLS?|BUMPS?|LEADS?|PADS?|NO\.?|NOS\.?|NUMBERS?|#|I/O|TYPE)$")


def _divided(words, across, up):
    """A name column and its number columns that stand in one box ('NAME NO.' with no line between them, older TI
    sheets): a line drawn down each gap that runs between the heading's words and through every row under it."""
    cells = {}
    for w in words:
        at = _cell_of(w, across, up)
        if at:
            cells.setdefault(at, []).append(w)
    more = []
    for head, ws in cells.items():
        lines = _printed_rows(ws)
        said = [w["text"] for w in lines[-1]]
        if len(said) < 2 or not any(_NAME_HEAD.match(t) for t in said) or \
                not all(_NAME_HEAD.match(t) or _HEAD_WORD.match(t) or PT._family(t) for t in said):
            continue
        low, inside = head[2], [lines[-1]]
        while True:
            nxt = next((at for at in cells if at[:2] == head[:2] and abs(at[3] - low) <= NEAR), None)
            if nxt is None:
                break
            inside.append(cells[nxt])
            low = nxt[2]
        if len(inside) < 3:
            continue
        spans = sorted((w["x0"], w["x1"]) for ln in inside for w in ln)
        gaps, end = [], spans[0][1]
        for x0, x1 in spans:
            if x0 - end >= 3:
                gaps.append((end + x0) / 2)
            end = max(end, x1)
        tops = lines[-1]
        cuts = []
        for a, b in zip(tops, tops[1:]):
            got = [g for g in gaps if a["x1"] <= g + 2 and g - 2 <= b["x0"]]
            if len(got) == 1:
                cuts.append(got[0])
            elif not (_HEAD_WORD.match(a["text"]) and (_NAME_HEAD.match(b["text"]) or _HEAD_WORD.match(b["text"]))):
                break
        else:
            more += [(low, lines[-1][0]["y"] + lines[-1][0]["size"], g) for g in cuts]
    return across, up + more


# ---------------------------------------------------------------- words into cells
def _cell_of(w, across, up):
    """The cell a word stands in: (left, right, bottom, top), the nearest lines around its middle; None where a side
    is open above or below. A side with no line left or right is open (None there): a table with no outer lines."""
    x, y = (w["x0"] + w["x1"]) / 2, w["y"]
    over = min((q[2] for q in across if q[0] - NEAR <= x <= q[1] + NEAR and q[2] > y), default=None)
    under = max((q[2] for q in across if q[0] - NEAR <= x <= q[1] + NEAR and q[2] <= y), default=None)
    if over is None or under is None:
        return None
    left = max((u[2] for u in up if u[0] - NEAR <= y <= u[1] + NEAR and u[2] <= x), default=None)
    right = min((u[2] for u in up if u[0] - NEAR <= y <= u[1] + NEAR and u[2] > x), default=None)
    r = lambda v: None if v is None else round(v / 2) * 2
    return r(left), r(right), round(under, 1), round(over, 1)


def _printed_rows(words):
    """A cell's words -> its printed lines, top to bottom, each its words left to right."""
    out = []
    for w in sorted(words, key=lambda w: (-w["y"], w["x0"])):
        if out and abs(out[-1][0]["y"] - w["y"]) <= 0.45 * max(w["size"], out[-1][0]["size"]):
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(ln, key=lambda w: w["x0"]) for ln in out]


def _said(words):
    return " ".join(w["text"] for ln in _printed_rows(words) for w in ln)


def numbers(text):
    """A number cell's pins: ['1', '6', '11', '15', '20'] for '1, 6, 11, 15, 20'; [] for a dash; None for a cell that is
    no list of pins. '5-8' is written out."""
    out = []
    text = re.sub(r"\bN/A\d?(?![A-Za-z])", " ", str(text or ""))
    for t in re.split(r"[\s,;/]+|\band\b", text.strip()):
        t = _NOTE.sub("", t)
        if not t or t in PT.EMPTY:
            continue
        m = _RUN.match(t)
        if m and 0 < int(m.group(1)) < int(m.group(2)) <= 300:
            out += [str(k) for k in range(int(m.group(1)), int(m.group(2)) + 1)]
        elif _NUMBER.match(t):
            out.append(t)
        else:
            return None
    return out


def _is_numbers(text):
    return numbers(text) is not None or bool(_PAD.match(text.strip()))


def _split(name, parts):
    """One name cell and the number cells beside it (their words, one list a column) -> [(name lines, [each column's
    words])] rows, or None. One row, or, where the cell holds several rows no line is drawn between, one for each name
    line with a number (or dash) printed beside it, two or more. A number line beside no name goes on with a list
    ('5, 8,' over '11'); a name line with no number beside it with a name that hands over ('A/', 'A or') or it starts
    with a bracket or a slash itself. Any other line: whose it is is not drawn, None."""
    names, cols = _printed_rows(name), [_printed_rows(p) for p in parts]
    beside = lambda ln, col: next((q for q in col if abs(q[0]["y"] - ln[0]["y"]) <= 0.35 * ln[0]["size"]), None)
    paired = [ln for ln in names if any(beside(ln, c) for c in cols)]
    if len(names) < 2 or len(paired) < 2:
        return [(names, parts)]
    rows = []
    for ln in names:
        if ln in paired:
            rows.append(([ln], [list(beside(ln, c) or ()) for c in cols]))
        elif rows and (re.search(r"(?i)[/&,]$|^or$|^and$", rows[-1][0][-1][-1]["text"]) or re.match(r"[(/\[]", ln[0]["text"])):
            rows[-1][0].append(ln)
        else:
            return None
    for k, col in enumerate(cols):
        last = None
        for q in col:
            own = next((r for r in rows if beside(r[0][0], [q])), None)
            if own is None:
                if last is None or not last[1][k][-1]["text"].endswith(","):
                    return None
                last[1][k].extend(q)
            else:
                last = own
    return rows if len(rows) > 1 else [(names, parts)]


def _page_tables(words, across, up, page=0):
    """A page's words ({x0, x1, y, size, text, barred, over}) and lines -> its pin tables: [{page, heads: [each number
    column's heading], rows: [{name: [lines of words], nums: [each column's text], say: the row's other text}], title,
    unclear}]. A table hangs from its name column: the cell headed 'NAME' / 'SYMBOL' and the cells of the same left
    and right side under it, each starting where the one above ends."""
    across, up, ends = _carried(*_table_lines(across, up))
    across, up = _divided(words, across, up)
    cells = {}
    for w in words:
        at = _cell_of(w, across, up)
        if at:
            cells.setdefault(at, []).append(w)
    text = {at: _said(ws) for at, ws in cells.items()}
    near = lambda a, b: a == b or a is not None and b is not None and abs(a - b) <= NEAR
    out, ended = [], []
    for head in sorted((at for at in cells if _NAME_HEAD.match(text[at])), key=lambda at: -at[3]):
        same = sorted((at for at in cells if near(at[0], head[0]) and near(at[1], head[1]) and at[3] <= head[2] + NEAR),
                      key=lambda at: -at[3])
        body, low, follows = [], head[2], False
        for at in same:
            if _NAME_HEAD.match(text[at]):
                follows = True
                break
            if at[3] < low - GAP:                      # not where the one above ends: an empty name cell, or the end
                if not any(c[2] - NEAR <= at[3] and c[3] <= low + NEAR and c is not at for c in cells):
                    break
            body.append(at)
            low = at[2]
        if follows and len(body) > 2 and not any(    # the next table's title, in the gap between two tables whose columns
                at[3] <= body[-1][3] + NEAR and at[2] >= body[-1][2] - NEAR and at not in body and _is_numbers(text[at])
                for at in cells):                      # line up: it stands where a row would, and has no number
            body = body[:-1]
        if not body or len(body) < 2 and len(_printed_rows(cells[body[0]])) < 3:
            continue
        top, bottom = body[0][3], body[-1][2]
        mine = [at for at in cells if at[3] <= top + NEAR and at[2] >= bottom - NEAR and at not in body]
        columns = {}
        for at in mine:
            if at[0] is None and at[1] is None:
                continue
            key = next((k for k in columns if near(k[0], at[0]) and near(k[1], at[1])), (at[0], at[1]))
            columns.setdefault(key, []).append(at)
        if any(abs(bottom - e) <= 0.2 for e in ends) and len(body) > 2:      # the step added under the last line: a row
            step = [at for ats in columns.values() for at in ats if at[2] <= bottom + 0.2]      # only when it has the
            others = {k for k, ats in columns.items() if all(_is_numbers(text[at]) for at in ats if at not in step)}
            if any(at in step and not _is_numbers(text[at]) for k in others for at in columns[k]) \
                    or not any(at in step for k in others for at in columns[k]):   # numbers a row has (a note, the page's foot)
                body = body[:-1]
                columns = {k: [at for at in ats if at not in step] for k, ats in columns.items()}
        nums = [k for k, ats in columns.items() if ats and all(_is_numbers(text[at]) for at in ats)
                and sum(len(numbers(text[at]) or ()) for at in ats) >= 2]
        dashes = [k for k, ats in columns.items() if k not in nums and ats and all(numbers(text[at]) == [] for at in ats)]
        if not nums:
            continue
        nums = sorted(nums + dashes, key=lambda k: k[0] if k[0] is not None else -1)
        above = min((y for y, l, r in ended if y >= head[2] and near(l, head[0]) and near(r, head[1])), default=9999)
        ended.append((bottom, *head[:2]))              # (above: where the table over this one, its columns in line, ends)
        heads, feet, sides = [], [], [head[:2]] + nums
        all_left = min(-1 if a is None else a for a, _ in sides)
        all_right = max(9999 if b is None else b for _, b in sides)
        for l, r in nums:                              # every cell over the column, up to the table's own top
            lo, hi = l if l is not None else -1, r if r is not None else 9999
            left, right = (lambda at: at[0] if at[0] is not None else -1), (lambda at: at[1] if at[1] is not None else 9999)
            ups = [at for at in cells if at[2] >= top - NEAR and left(at) <= lo + NEAR and right(at) >= hi - NEAR]
            said, edge = [], top
            ups = [at for at in ups if at[3] <= above + NEAR]
            for at in sorted(ups, key=lambda at: at[2]):
                if abs(at[2] - edge) <= GAP:
                    if left(at) < all_left - NEAR or right(at) > all_right + NEAR:       # a title runs across it all, and so
                        if at[2] - top > NEAR or at[3] - at[2] > 2 * GAP + 16:           # may a line under the heading
                            break                                                        # ('Left side of the chip')
                        edge = at[3]
                        continue
                    said.insert(0, text[at])
                    edge = at[3]
            heads.append(" ".join(said))
            feet.append(said[-1] if said else "")
        gone = {k for k, h in zip(nums, heads) if k in dashes and not any(PT._family(w) for w in re.split(r"[\s,/()]+", h))}
        feet = [h for k, h in zip(nums, feet) if k not in gone]
        heads = [h for k, h in zip(nums, heads) if k not in gone]     # a column of dashes: a package's this page has no
        nums = [k for k in nums if k not in gone]                     # pin of, or none of pin numbers at all
        rows, unclear = [], False
        for at in body:
            beside, spans = [], False
            for k in nums:
                got = [c for c in columns[k] if min(c[3], at[3]) - max(c[2], at[2]) > NEAR]
                spans = spans or any(c[3] > at[3] + NEAR or c[2] < at[2] - NEAR for c in got)
                beside.append(sorted(got, key=lambda c: -c[3]))
            rest = [w for k, ats in columns.items() if k not in nums for c in ats
                    if min(c[3], at[3]) - max(c[2], at[2]) > NEAR for w in cells[c]]
            if spans:                                  # one number cell beside two names: whose it is, is not drawn
                unclear = True
                continue
            split = _split(cells[at], [[w for c in got for w in cells[c]] for got in beside])
            if split is None:
                unclear = True
                continue
            tops = [name[0][0]["y"] + 0.4 * name[0][0]["size"] for name, _ in split] if len(split) > 1 else [at[3]]
            for (name, parts), hi, lo in zip(split, tops, tops[1:] + [at[2]]):       # (several rows in one cell: each its
                say = _said([w for w in rest if len(split) == 1 or lo < w["y"] <= hi])         # own part of the description)
                rows.append({"name": name, "nums": [_said(p) for p in parts], "say": say})
        over = [w for w in words if top < w["y"] <= min(head[3] + _TITLE_LINES + 40, above)]
        title = "\n".join(" ".join(w["text"] for w in ln) for ln in _printed_rows(over))
        if rows:
            out.append({"page": page, "pages": [page], "heads": heads, "feet": feet, "rows": rows, "title": title, "unclear": unclear,
                        "sides": (head[0], [k[0] for k in nums], [k[0] for k in columns if k not in nums])})
    return out


def _page_words(pdf_bytes, pages):
    """{page: [words]} as _page_tables takes them; a page whose bars cannot be read is left out."""
    from . import pin_sources as PS
    placed, barred = PS.visual_lines(pdf_bytes, pages), PS.bar_words(pdf_bytes, pages)
    out = {}
    for p in pages:
        if p not in placed or p not in barred or len(placed[p]) != len(barred[p]):
            continue
        words = []
        for a, b in zip(placed[p], barred[p]):
            if len(a) != len(b):
                break
            words += [{"x0": q[0], "x1": q[1], "size": q[3], "y": q[4], "text": r[1], "barred": r[2], "over": r[3]}
                      for q, r in zip(a, b)]
        else:
            out[p] = words
    return out


def tables(pdf_bytes):
    """Every ruled pin table of a PDF, one that goes on over the next page(s) joined (the same headings, and no pin
    number twice in any column)."""
    import hashlib
    from . import pin_sources as PS
    key = hashlib.sha256(bytes(pdf_bytes)).hexdigest()
    if key in _SEEN:
        return _SEEN[key]
    texts = PS.visual_texts(pdf_bytes)
    head = re.compile(r"(?im)\b(?:names?|symbols?|mnemonics?|signals?)\b")
    likely = [p for p, t in sorted(texts.items()) if head.search(str(t or "")) and re.search(r"(?i)\b(?:pins?|terminals?|"
              r"balls?|bumps?|pads?|leads?)\b", str(t or ""))][:40]
    found = []
    if likely:
        doc, raw = PS._open(pdf_bytes)
        try:
            words = _page_words(pdf_bytes, likely)
            for p in likely:
                if p not in words:
                    continue
                chars, frame = PS._page_chars(doc[p - 1].get_textpage(), raw)
                if frame[0] != (1, 0):                 # a table set sideways: left to the other readers
                    continue
                found += _page_tables(words[p], *_rules(doc[p - 1]), page=p)
        finally:
            doc.close()
    out = _two_up(_join(found))
    if len(_SEEN) > 4:
        _SEEN.clear()
    _SEEN[key] = out
    return out


_ABSENT = re.compile(r"(?i)^(?:missing|no\s*pin|pin\s*(?:removed|omitted|missing)|not\s*present|depopulated|omitted|removed)(?:\s*pins?)?$")


def _column(t, k):
    """{number: [rows]} of a table's number column k; the rows whose cell there names the exposed pad: (map, pads)."""
    got, pads = {}, []
    for r in t["rows"]:
        n = numbers(r["nums"][k])
        if n and _ABSENT.match(" ".join(w["text"] for ln in r["name"] for w in ln)):
            continue                                   # 'Missing 2, 13': a lead left out of the package, for creepage
        if n is None or _pad_words(r)[0] and (n or all(numbers(c) is not None for c in r["nums"])):
            pads.append(r)                             # (a dash here and the pad under another column: that package's)
        for x in dict.fromkeys(n or ()):
            got.setdefault(x, []).append(r)
    return got, pads


def _pad_words(row):
    """Does a row's name cell name the exposed pad, and what other name does it give: (True, '') for 'PowerPAD',
    (True, 'SGND') for 'SGND EPAD', (False, 'GND') for 'GND'."""
    words = [w["text"] for ln in row["name"] for w in ln]
    for k in range(len(words)):
        if _PAD.match(" ".join(words[k:])) and (k == 0 or re.fullmatch(_PAD.pattern + r"\W*", " ".join(words[k:]))):
            return True, "" if k == 0 else "".join(words[:k])
    return False, "".join(words)


def _join(found):
    out = []
    key = lambda t: [re.sub(r"[^A-Z0-9]", "", re.sub(r"(?i)\(\d\)|continued", "", h).upper()) for h in t["feet"]]
    for t in found:
        last = next((o for o in reversed(out) if key(o) == key(t)), None)      # (its own part of the page before)
        if last and t["page"] - last["pages"][-1] in (0, 1) \
                and all(not set(_column(last, k)[0]) & set(_column(t, k)[0]) for k in range(len(t["heads"]))) \
                and not (PT._titled_for(t["title"]) - PT._titled_for(last["title"])):
            last["rows"] = last["rows"] + t["rows"]
            last["pages"] = last["pages"] + [t["page"]] * (t["page"] != last["pages"][-1])
            last["unclear"] = last["unclear"] or t["unclear"]
            continue
        out.append(dict(t))
    return out


def _two_up(found):
    """One table printed in halves side by side to save room ('Pin NUM | Pin Name | Pin NUM | Pin Name', LAN8720A) put
    together. It was found once from each name column, each time with every number column. Only a table of nothing but
    these columns, number and name in turn from the left edge to the right (which name is a number's is then plain), all
    number columns headed alike, whose numbers are 1 to N, each printed once: two packages' columns both have a pin 1."""
    out, done = [], []
    left = lambda x: -1 if x is None else x
    for t in found:
        if any(t is d for d in done):
            continue
        half = [o for o in found if o["pages"] == t["pages"] and o["title"] == t["title"] and o["heads"] == t["heads"]
                and [r["nums"] for r in o["rows"]] == [r["nums"] for r in t["rows"]]]
        names, nums = sorted(left(o["sides"][0]) for o in half), [left(x) for x in t["sides"][1]]
        turns = [k for _, k in sorted([(x, "name") for x in names] + [(x, "num") for x in nums])]
        cells = [c for r in t["rows"] for c in r["nums"] if c.strip() and not _PAD.match(c.strip())]
        every = [x for c in cells for x in (["?"] if numbers(c) is None else numbers(c))]
        if len(half) < 2 or len(half) != len(nums) or len({" ".join(h.split()).upper() for h in t["heads"]}) != 1 \
                or turns != turns[:2] * len(half) or len(set(turns[:2])) != 2 or any(o["unclear"] for o in half) \
                or any(sorted(left(x) for x in o["sides"][2]) != [x for x in names if x != left(o["sides"][0])] for o in half) \
                or sorted(every) != sorted(str(n) for n in range(1, len(every) + 1)):
            out.append(t)
            continue
        rows = [{**r, "nums": [r["nums"][k]], "say": ""} for k, o in enumerate(sorted(half, key=lambda o: left(o["sides"][0])))
                for r in o["rows"]]
        if not all(r["nums"][0].strip() for r in rows):     # (a name with no number beside it: the pad's, perhaps)
            out.append(t)
            continue
        done += half
        out.append({**t, "heads": t["heads"][:1], "feet": t["feet"][:1], "rows": rows})
    return out


# ---------------------------------------------------------------- the symbol against a table
def _name_text(row):
    return "".join(w["text"] for ln in row["name"] for w in ln)


def _spelt(row):
    """The names a row's name cell may spell: as printed, and without a footnote's mark."""
    s, (pad, own) = _name_text(row), _pad_words(row)
    lines = ["".join(w["text"] for w in ln) for ln in row["name"]]       # a function a line: 'P0.00' over 'XL1'
    return [s] + (["/".join([ln.removesuffix("/") for ln in lines[:-1]] + lines[-1:])] if len(lines) > 1 else []) + ([_NOTE.sub("", s)] if _NOTE.search(s) else []) + ([own] if pad and own else [])


def _for_part(row, part):
    """Does the row say which devices it is for: True (this part's), False (others only), None (it does not say)?
    Only a bracket or sentence with 'only' / 'for' and device names counts, and a device in brackets in the name cell."""
    p = re.sub(r"[^A-Z0-9]", "", str(part or "").upper())
    if not p:
        return None
    said = re.findall(r"\(([^()]*)\)", " ".join(w["text"] for ln in row["name"] for w in ln))
    said += [m for m in re.findall(r"(?i)\(([^()]*)\)", row["say"]) if re.search(r"(?i)\bonly\b|^\s*for\b", m)]
    devices = {d.upper() for m in said for d in _DEVICE.findall(m) if not PT.package_words(d) and not PT._family(d)}
    if not devices:
        return None
    return any(p.startswith(d) or d.startswith(p) for d in devices)


def _pick(rows, part):
    """The one row of those that claim a number: the only one, or the only one that is not another device's."""
    left = [r for r in rows if _for_part(r, part) is not False]
    mine = [r for r in left if _for_part(r, part)] or left
    names = {PT.norm_name(_spelt(r)[-1]) for r in mine}
    return mine[0] if len(names) == 1 else None


def _signed_rail(name):
    """'+' / '-' for a rail spelt with its sign and no more (V+, VS+, +VS; V-, VS-, -VS), else None. MAX232's charge
    pump outputs: KiCad's VS+ is the sheet's V+, though VCC is a supply of the part too."""
    s = PT.norm_name(name)
    return "+" if s in ("V+", "VS+", "+VS", "+V") else "-" if s in ("V-", "VS-", "-VS", "-V") else None


_RESERVED = re.compile(r"(?i)^\W*(?:reserved|rsvd)")


_LOW_N = re.compile(r"(?:(?<=/)|^)n(?=[A-Z][A-Z0-9_]+(?:/|$))")


def _low_n(want, row):
    """Is the symbol's name the row's with its bars printed as a small n before the capitals, function by function
    ('LED2/nINTSEL' for LED2/~{INTSEL}, 'nRST' for ~{RST})? Each such function must have the symbol's bar, and no other."""
    from . import pin_sources as PS
    cell = _name_text(row)
    if not _LOW_N.search(cell):
        return False
    return PS._name_parts(want) == [(PT.norm_name(_LOW_N.sub("", p)), bool(_LOW_N.match(p))) for p in cell.split("/")]


def same_name(want, row, loose, names, signed=True):
    """Is a symbol's pin name the row's? Letter for letter (norm_name), by its class where the symbol has one name of
    that class (loose), a signed rail's other spelling, or its bar printed as a small n. -> True / False"""
    if _low_n(want, row):
        return True
    for s in _spelt(row):
        got = PT.norm_name(s)
        if got == PT.norm_name(want) or got in PT.TERMINAL_ALT.get(PT.norm_name(want), ()):
            return True
        if PT.NC.match(want) and PT._NC_ROW.match(s.strip(" .,;:")) and bool(_RESERVED.match(want)) == bool(_RESERVED.match(s)):
            return True                                # ('NC' on a pin the sheet calls reserved is another statement)
        if PT.norm_name(want) in loose and PT.loose_class(want) and PT.loose_class(want) == PT.loose_class(got):
            return True
        if signed and _signed_rail(want) and _signed_rail(want) == _signed_rail(got) \
                and sum(1 for n in names if _signed_rail(n) == _signed_rail(want)) == 1:
            return True
    return False


_BRACKET = re.compile(r"^[^()]*[A-Za-z][^()]*\([A-Za-z][\w/]*\)$")


def _opened(row):
    """The row with a second function printed in brackets or behind 'or' set out by slashes, as symbols write it ('/WP
    (IO2)' -> '/WP/IO2'; '/HOLD or /RESET (IO3)' -> three functions, a slash behind 'or' read as the active-low mark
    it is). None for a cell without such a bracket ('NC (1)')."""
    words = [w for ln in row["name"] for w in ln]
    if not _BRACKET.match(_name_text(row)):
        return None
    out = []
    for w in words:
        t, over = w["text"], (tuple(w["over"]) + (False,) * len(w["text"]))[:len(w["text"])]
        if t.lower() == "or" and out:
            out.append({**w, "text": "/", "barred": False, "over": ()})
            continue
        if t.startswith("/") and out and out[-1]["text"] == "/":
            t, over = t[1:], (True,) * (len(t) - 1)
        keep = [("/" if c == "(" else c, o) for c, o in zip(t, over) if c != ")"]
        out.append({**w, "text": "".join(c for c, _ in keep), "over": tuple(o for _, o in keep)})
    return {**row, "name": [out]}


def _some_functions(want, row):
    """Does a library symbol name some of the functions a pin's cell prints a line each, the first one first and each
    marked as printed ('P0.14' for 'P0.14' over 'TRACEDATA[3]', 'P0.21/~{RESET}' for 'P0.21' over 'nRESET')? A
    function it leaves out has no mark."""
    from . import pin_sources as PS
    if len(row["name"]) < 2:
        return False
    words = [(w["x0"], w["text"], w["barred"], w["over"]) for k, ln in enumerate(row["name"])
             for w in ([{"x0": 0, "text": "/", "barred": False, "over": ()}] if k else []) + ln]
    seen, mine = PS._run_parts(words)[1], PS._name_parts(want)
    same = lambda a, b: b[1] is not None and a[1] == b[1] and (a[0] == b[0] or a[1] and b[0] == "N" + a[0])
    left = [b for b in seen if not any(same(a, b) for a in mine)]
    return bool(mine and seen) and same(mine[0], seen[0]) and all(any(same(a, b) for b in seen) for a in mine) \
        and not any(b[1] is not False for b in left)


def _marks(want, row, names):
    """The active-low marks of the row's printed name against the symbol's, function by function: None when they
    are the same; 'lost' when the page marks one the symbol does not; 'more' when the symbol marks one the page does
    not; 'unclear'."""
    from . import pin_sources as PS
    words = [(w["x0"], w["text"], w["barred"], w["over"]) for ln in row["name"] for w in ln]
    if _NOTE.search(words[-1][1]) and _NOTE.sub("", words[-1][1]):
        t = _NOTE.sub("", words[-1][1])
        words[-1] = (words[-1][0], t, words[-1][2], tuple(words[-1][3])[:len(t)])
    if not any(w[2] or any(w[3]) for w in words) and re.sub(r"\s+", "", want) in ("".join(w[1] for w in words), _spelt(row)[1] if len(row["name"]) > 1 else None):
        return None                                    # the very same characters ('/RST/C2CK'), and no bar drawn
    mine, seen = PS._name_parts(want, names), PS._run_parts(words)[1]
    if len(mine) != len(seen):
        seen = [("", s) for s in {s for _, s in seen}] if len({s for _, s in seen}) == 1 else seen
        mine = [("", s) for s in {s for _, s in mine}] if len({s for _, s in mine}) == 1 else mine
        if len(mine) != len(seen):
            return "unclear"
    for (_, a), (_, b) in zip(mine, seen):
        if b is None:
            return "unclear"
        if a != b:
            return "lost" if b else "more"
    return None


def _series(row, k):
    """A row that names a range ('OUTB0-OUTB7') and lists as many rising numbers in column k -> {number: name}, or
    None. '{}' for a range that cannot be read so."""
    many = _name_text(row).split(",")
    if len(many) > 1 and all(many):                    # 'PLL_MODE0, PLL_MODE1 | 38, 39'
        n = numbers(row["nums"][k]) or []
        return dict(zip(n, many)) if len(n) == len(many) == len(set(n)) else {}
    s = re.sub(r"[–—…]|\.\.", "-", _name_text(row))
    m = re.match(r"^(.+?)(?:-|\bto\b)(.+)$", s) if "-" in s else None
    names = PT._name_series(m.group(1), m.group(2)) if m else None
    if not names:
        return None
    n = numbers(row["nums"][k]) or []
    if len(n) != len(names) or not all(x.isdigit() for x in n) or any(int(a) >= int(b) for a, b in zip(n, n[1:])):
        return {}
    return dict(zip(n, names))


_ANY = re.compile(r"^([A-Z][A-Z_]*)[xn]$")


def _placeholder(row, k, by):
    """The pins a row names by a placeholder ('IOx | 3, 5') when the symbol gives each of them the name with a number of its
    own in its place -> [(number, name)], or [] ('x' or 'n' in lower case after capitals, two pins or more)."""
    m, n = _ANY.match(_name_text(row)), numbers(row["nums"][k]) or []
    if not m or len(set(n)) < 2 or not all(x in by for x in n):
        return []
    names = [by[x][0] for x in n]
    ok = all(re.fullmatch(re.escape(m.group(1)) + r"\d{1,2}", nm) for nm in names) and len(set(names)) == len(names)
    return list(zip(n, names)) if ok else []


def _captioned(pdf_bytes, page, pins, part, package):
    """Does the pinout drawing captioned with this part's package ('DRL Package' over '5-Pin SOT', 'Top View') on a page
    print every pin of the symbol beside its number? The page's drawings must be told apart by their captions: each says
    how many pins it has, and between it and the next one under it, or the title of a table, stand the numbers 1 to that
    count, each once. So a neighbour's drawing, one captioned underneath, or numbers of another figure confirm nothing.
    Two rows of pins only, the names outside, the numbers inside."""
    from . import pin_sources as PS
    placed = [w for ln in PS.visual_lines(pdf_bytes, [page]).get(page) or () for w in ln]
    chunks = []                                        # [x0, x1, y, size, text]: words set close on one line
    for w in sorted(placed, key=lambda w: (-round(w[4]), w[0])):
        c = chunks[-1] if chunks else None
        if c and abs(c[2] - w[4]) <= 0.2 * w[3] and 0 <= w[0] - c[1] <= 1.0 * w[3]:
            c[1], c[4] = w[1], f"{c[4]} {w[2]}"
        else:
            chunks.append([w[0], w[1], w[4], w[3], w[2]])
    mid = lambda c: (c[0] + c[1]) / 2
    caps = []
    for c in chunks:
        if not re.fullmatch(r"(?i)\S+(?:,? (?:and |or )?\S+)? package", c[4]):
            continue
        under = [d for d in chunks if d is not c and 0 < c[2] - d[2] <= 3 * c[3] and abs(mid(d) - mid(c)) <= c[3]]
        count = [int(m.group(1)) for d in under for m in [re.match(r"(\d{1,2})[- ]pins?\b", d[4], re.I)] if m]
        if len(count) != 1 or not any(re.fullmatch(r"(?i)top view", d[4]) for d in under):
            return False
        text = " ".join([c[4]] + [d[4] for d in sorted(under, key=lambda d: -d[2])])
        caps.append({"x": mid(c), "y": min(d[2] for d in under), "count": count[0], "own": column_is(text, part, package) is True, "words": []})
    if len([c for c in caps if c["own"]]) != 1:
        return False
    apart = [abs(a["x"] - b["x"]) for a in caps for b in caps if abs(a["x"] - b["x"]) > 60]
    wide = min(apart) / 2 if apart else 150
    stop = max([c[2] for c in chunks if PS._PIN_TITLE.match(c[4]) and c[2] < min(q["y"] for q in caps)] or [0])
    for w in placed:
        over = [c for c in caps if c["y"] > w[4] > stop and abs((w[0] + w[1]) / 2 - c["x"]) < wide]
        if over:
            min(over, key=lambda c: c["y"])["words"].append(w)
    for c in caps:
        if sorted(int(w[2]) for w in c["words"] if re.fullmatch(r"\d{1,2}", w[2])) != list(range(1, c["count"] + 1)):
            return False
    mine = next(c for c in caps if c["own"])
    got = {}
    for w in mine["words"]:
        if not re.fullmatch(r"\d{1,2}", w[2]):
            continue
        line = sorted((q for q in mine["words"] if abs(q[4] - w[4]) <= 0.8 * w[3]), key=lambda q: q[0])
        at = [i for i, q in enumerate(line) if re.fullmatch(r"\d{1,2}", q[2])]
        left, right = "".join(q[2] for q in line[:at[0]]), "".join(q[2] for q in line[at[-1] + 1:])
        if len(at) > 2 or len(at) == 2 and at[1] != at[0] + 1 or len(at) == 1 and bool(left) == bool(right):
            return False                               # (a word between the numbers, or names on both sides of one)
        got[w[2]] = left if len(at) == 2 and line[at[0]] is w else right if len(at) == 2 else left or right
    return len(got) == mine["count"] and {n: PT.norm_name(nm) for n, nm in pins} == {n: PT.norm_name(nm) for n, nm in got.items()}


def _drawn(pdf_bytes, pairs):
    """Is each (number, name) printed beside each other somewhere in the PDF's lines, as a drawing or a list does?"""
    from . import pin_sources as PS
    want, seen = {(n, PT.norm_name(nm)) for n, nm in pairs}, set()
    for t in PS.visual_texts(pdf_bytes).values():
        for line in str(t or "").splitlines():
            cells = line.split()
            for a, b in zip(cells, cells[1:]):
                for n, nm in ((a, b), (b, a)):
                    if (n, PT.norm_name(nm)) in want:
                        seen.add((n, PT.norm_name(nm)))
    return want <= seen


def _by_name(text, pins):
    """'to pin 4' -> 'to GND', the symbol's name for that pin."""
    names = {str(n): nm for n, nm in pins}
    return re.sub(r"(?i)\bpins?\s+(\d{1,3})\b", lambda m: names.get(m.group(1)) or m.group(), text)


def _pad_is(ep, pads, pins):
    """Does one of a table's exposed-pad rows give the pad the symbol's name for it? The row's own name ('GND |
    PowerPAD', 'D | mb'); the symbol's name for the pad is itself a pad's ('EP'); or the row says the pad is connected
    to it ('Connect PowerPAD to GND plane') and to no other pin of the symbol."""
    from .eval.score import active_low
    if active_low(ep):
        return False
    name = PT.norm_name(ep)
    others = {PT.norm_name(nm) for _, nm in pins} - {name}
    for r in pads:
        pad, own = _pad_words(r)
        own = {PT.norm_name(own), PT.norm_name(_NOTE.sub("", own))}
        if name in own or PT.loose_class(name) == "neg" and "neg" in {PT.loose_class(o) for o in own}:
            return True
        if not pad or own - {""}:
            continue
        if _PAD.match(ep):
            return True
        m = _TIED_TO.search(r["say"])                  # the first pin named after 'connected to'
        to = [PT.norm_name(t.strip("().,;:")) for t in _by_name(m.group(1), pins).split()] if m else []
        first = next((t for t in to if t == name or t in others or t == "GROUND"), None)
        if first == name or first == "GROUND" and PT.loose_class(name) == "neg":
            return True
    return False


_PINNISH = re.compile(r"(?i)\b(?:pins?|no|nos|number|balls?|bumps?|terminals?|leads?|pads?)\b|#")
_NOT_PINS = re.compile(r"(?i)\b(?:notes?|bytes?|bits?|min|max|typ|units?|address|value|qty)\b")


def _head_devices(head):
    """The device names a column's heading prints ('TPS2051B', 'F320' of "'F320"), a package's or a code aside."""
    return {t.upper() for t in re.findall(r"(?<![A-Za-z0-9\-])[A-Za-z]{1,8}\d{2,}[A-Za-z0-9]*", head)
            if not PT._family(t) and not PT.package_words(t) and not PT._PACKAGE_COUNT.match(t.upper())}


def _own_device(said, part):
    """The one of the device names `said` that is this part's: the longest that begins its number (pin_sources.device_of:
    of XPS2051 and XPS2051B, an XPS2051BDR is the second); where none does, the longest its number holds ('F320 of
    C8051F320). None when no name is, or which one is not clear."""
    from . import pin_sources as PS
    p = re.sub(r"[^A-Z0-9]", "", str(part or "").upper())
    plain = {t: re.sub(r"X+$", "", t) for t in said}
    if not p or not said:
        return None
    if any(len(n) >= 3 and p.startswith(n) for n in plain.values()):
        got = PS.device_of(sorted(set(plain.values())), part)
        return next((t for t, n in plain.items() if n == got), None)
    held = [t for t, n in plain.items() if len(n) >= 3 and re.search(re.escape(n) + r"(?!\d)", p)]
    most = max((len(plain[t]) for t in held), default=0)
    held = [t for t in held if len(plain[t]) == most]
    return held[0] if len(held) == 1 else None


_LEADED = {"SOT25": "SOT23", "SOT26": "SOT23", "SOT23-5": "SOT23", "SOT23-6": "SOT23"}     # makers' names for SOT-23 with 5 and 6 leads


_NO_PAD = {"SOT23", "TSOT23", "SC70", "SC88", "SC59", "SC74", "SOT323", "SOT353", "SOT363", "SOT553", "SOT563"}    # never made with an exposed pad


def _mine(package):
    return PT.column_families([re.sub(r"-\d+EP(?![A-Za-z0-9])", "", str(p or "")) for p in package or ()])


def _heads(t, k):
    """The package families a number column's heading names."""
    return _head_families(t["heads"][k])


def _head_families(head):
    words = (_NOTE.sub("", w) for w in re.split(r"[\s,/()]+", head))
    return {_LEADED.get(w.upper(), PT._family(w)) for w in words} - {""}


_ONLY_IN = re.compile(r"(?i)^\W*(?:(?:for|in)\s+(?:the\s+)?)?([A-Z0-9][\w-]*(?:\s*(?:,|/|&|\band\b|\bor\b)\s*[A-Z0-9][\w-]*)*)\s+packages?\s+only\b")


def _said_others(row, k, part, package):
    """Does an exposed-pad row with a dash in column k open with the packages it is for, every one of them told and none
    this part's ('Pad | - | DRB package only.' for a TSSOP-8)?"""
    said = _ONLY_IN.match(row["say"]) if row["nums"][k].strip() and numbers(row["nums"][k]) == [] else None
    words = re.split(r"(?i)\s*(?:,|/|&|\band\b|\bor\b)\s*", said.group(1)) if said else ()
    return any(words) and all(column_is(w, part, package) is False for w in words if w)


def _others_pad(row, k):
    """Is an exposed-pad row another package's: a printed dash in column k, and the pad's number in another column
    ('9 | - | EP' of a sheet with a DFN and a SOT-23 column)?"""
    return bool(row["nums"][k].strip()) and numbers(row["nums"][k]) == [] and any(numbers(c) for c in row["nums"])


def _dashes_are_nc(t, k):
    """Has column k a dash, and only on rows of no-connects?"""
    left = [r for r in t["rows"] if numbers(r["nums"][k]) == []]
    return bool(left) and all(PT._NC_ROW.match(_name_text(r).strip(" .,;:")) for r in left)


def _leads(package):
    """The lead counts a part's package words give ('SOT-23-5' -> {5}, 'DFN-6-1EP_...' -> {6})."""
    texts = [re.sub(r"\([^)]*\)", " ", str(p or "").split(":")[-1]).split("_") for p in package or ()]
    return {int(n) for ts in texts for t in ts for _, n in PT.package_words(re.sub(r"-\d+EP\b", "", t)) if n}


_COUNT = re.compile(r"(?i)(?<![\w.])(\d{1,3})[\s-]*(?:pins?|leads?|ld|balls?)\b")


def column_is(head, part, package):
    """Whose package a number column's heading names: True (this part's), False (another's only), None (it names none
    that is known here: 'ADJ', 'YPB', no heading). By the package's name, by a TI package code ('DBV, DCK': the
    code this part's number ends in, or one whose package is this part's), and never by another lead count
    ('SOT-23-3' for a SOT-23-5)."""
    from . import mpn_decode as MD, pin_sources as PS
    head, leads = _NOTE.sub("", head), _leads(package)
    counts = {int(n) for _, n in PT.package_words(head) if n} | {int(n) for n in _COUNT.findall(head)}
    if leads and counts and not leads & counts:
        return False
    named, mine = _head_families(head), _mine(package)
    if named & mine:
        return True
    if re.search(r"(?<![\w-])SOT(?![\w-])", head) and any(re.match(r"T?SOT", f) for f in mine):
        return True                                    # ('WSON | SC70 | SOT': the SOT of the three)
    codes = {w for w in re.split(r"[^A-Za-z0-9]+", head) if w in MD.TI_CODES}
    own = MD._ti_code(re.sub(r"(?:G4|Q1)$", "", re.sub(r"[^A-Z0-9]", "", str(part or "").upper())))
    if own in codes:
        return True
    for c in codes:                                    # (a code of two bodies, DGK's 'TSSOP, MSOP', says neither)
        form = MD.TI_CODES[c]
        for text in form.values() if isinstance(form, dict) else [form] if form else []:
            body = PS._bodies(re.sub(r"\([^)]*\)", " ", text.replace("{n}-", "")))
            if len(body) == 1 and body & PS._own_bodies(package):
                return True
    return False if named or codes else None


def _own_columns(t, want, package, part=None):
    """The number columns of table t that may be this part's: ([k], a reason when none can be told). A column whose
    heading names neither pins nor a package holds something else's numbers. Of several columns only the one its heading
    identifies, by this part's device name or its package: that a column holds exactly the read's numbers says which
    column was read, not whose it is (review 2026-12-22: 'PIN XPS2051 | PIN XPS2051B', 'ADJ | FIXED', 'DRL | DRY').
    Where every column gives every row the same numbers, whose is whose does not matter."""
    heads, every = [_heads(t, k) for k in range(len(t["heads"]))], range(len(t["heads"]))
    if not any(heads) and (any(_NOT_PINS.search(h) for h in t["heads"]) or not any(_PINNISH.search(h) for h in t["heads"])):
        return [], ""
    whose = [column_is(t["heads"][k], part, package) for k in every]
    devices, left, by_device = [_head_devices(h) for h in t["heads"]], list(every), False
    if any(devices) and (part or len(t["heads"]) > 1):  # a column per device: only this part's
        own = _own_device(set().union(*devices), part)
        left = [k for k in every if own in devices[k]] if own else [k for k in every if not devices[k] and whose[k]]
        by_device = bool(own)
        if not left:
            return [], "its number columns are headed for other devices"
    if len(t["heads"]) == 1:
        if whose[0] is False and (package or part):
            return [], "its number column is headed for another package"
        return [k for k in left if want <= set(_column(t, k)[0])], ""
    lists = [[numbers(r["nums"][k]) for r in t["rows"]] for k in left]
    if all(x == lists[0] for x in lists) and any(whose[k] is not False for k in left):
        return sorted((k for k in left if whose[k] is not False), key=lambda k: not whose[k])[:1], ""
    mine = [k for k in left if whose[k]]
    if not mine and by_device and len(left) == 1 and whose[left[0]] is None:
        mine = left                                    # (one column of this device, and no word of a package)
    if len(mine) > 1 and _leads(package):              # '80 LQFP', '64 LQFP': the one with this package's lead count
        mine = [k for k in mine if len(_column(t, k)[0]) in _leads(package)]
    if len(mine) == 1:
        return [k for k in mine if want <= set(_column(t, k)[0])], ""
    if mine:
        return [], "several of its columns name this part's package"
    if all(w is False for w in whose):
        return [], "none of its columns names this part's package"
    return [], "which of its number columns is this part's is not in the text"


def own_column(pdf_bytes, page, cells, package, part=None):
    """Do the ruled lines of the page's pin table tell that these pins were read in this part's column? cells: {(number,
    name): the number cells of the pin's row, as the text reads them}. The column its heading identifies (_own_columns)
    has every one of the numbers, each on a row of these very cells."""
    try:
        found = [t for t in tables(pdf_bytes) if page in t["pages"] and len(t["heads"]) > 1] if cells else []
    except Exception:
        return False
    for t in found:
        for k in _own_columns(t, {n for n, _ in cells}, package, part)[0]:
            got = _column(t, k)[0]
            row = lambda r: sorted(sorted(numbers(c)) for c in r["nums"] if numbers(c))
            if all(any(row(r) == sorted(sorted(PT._numbers(c)) for c in seen) for r in got.get(n, ())) for (n, _), seen in cells.items()):
                return True
    return False


_PAD_WORDS = r"(?:(?:exposed|thermal|die|cent(?:er|re))[\s-]+(?:(?:thermal|die|cent(?:er|re)|metal)\s+)?(?:pad(?:dle)?)|PowerPAD(?:TM|™)?|E-?PAD)"
_PAD_TO = re.compile(r"(?i)" + _PAD_WORDS + r"\b(?:(?!\bnot\b|\bor\b)[^.;:]){0,80}?\b(?:connect|solder|tie|short)\w*\b(?:(?!\bnot\b)[^.;:]){0,40}?\bto\s+([^.;:]{1,60})"
                     r"|(?<!not )\b(?:connect|solder|tie)\s+(?:the\s+)?" + _PAD_WORDS + r"\s+(?:directly\s+)?to\s+([^.;:]{1,60})"
                     r"|\bconnected\s+to\s+both\s+(?:the\s+)?([^.;:]{1,20}?)\s+pins?\s+and\s+(?:the\s+)?" + _PAD_WORDS)


def pad_nets(texts, pins):
    """The nets a PDF's sentences connect the exposed pad to ('The exposed pad must be connected to GND', 'die supply
    ground is connected to both the VSS pin and the exposed center pad'), as norm_names of the pins: the first of them
    named after 'to'; 'ground' in words is the symbol's only ground name. A sentence that names none of them (the pad
    soldered 'to the PCB') says nothing."""
    norm = {PT.norm_name(n) for _, n in pins if n}
    grounds = {n for n in norm if PT.loose_class(n) == "neg" or re.fullmatch(r"[APSD]?GND|VSS[AD]?", n)}
    out = set()
    for t in texts:
        for m in _PAD_TO.finditer(re.sub(r"\s+", " ", str(t or ""))):
            for w in _by_name(next(g for g in m.groups() if g), pins).split():
                n = PT.norm_name(w.strip("(),"))
                if n in norm:
                    out.add(n)
                    break
                if n in ("GROUND", "GND"):
                    out |= grounds if len(grounds) == 1 else {"?"}
                    break
    return out


def compare(t, pins, part=None, package=(), blank=True, drawn=None, nets=None, pin_count=None, captioned=None, barred=()):
    """One table against the symbol: {'status': 'agreed' | 'differs' | 'other', ...}. 'other': not a whole table of
    these pins (another package's, a list of some of them): it says nothing. drawn: asked for the pairs a range of
    names was read to (_drawn); captioned: asked for the names a placeholder stands for (_captioned)."""
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins if str(n).strip()]
    by = {}
    for n, nm in pins:
        by.setdefault(n, []).append(nm)
    if any(len(set(v)) > 1 for v in by.values()) or blank and not all(v[0] for v in by.values()):
        return {"status": "other"}                     # a number with two names, a read's pin with none: not for this reader
    called = {PT.norm_name(nm) for v in by.values() for nm in v} - {""}
    printed = {PT.norm_name(s) for r in t["rows"] for s in _spelt(r)}
    printed |= {PT.norm_name(x) for r in t["rows"] for x in _name_text(r).split(",")}
    printed |= {PT.norm_name(x) for r in t["rows"] for k in range(len(t["heads"])) for x in (_series(r, k) or {}).values()}
    printed |= {PT.norm_name(nm) for r in t["rows"] for k in range(len(t["heads"])) for _, nm in _placeholder(r, k, by)}
    if 2 * len(called & printed) < len(called):
        return {"status": "other"}                     # few of the names: another device's, or no pin table at all
    ep = PT._ep_pin(list(dict.fromkeys(pins)))         # (a count may or may not have the pad in it)
    if isinstance(pin_count, int) and len(by) not in (pin_count, pin_count + 1):
        return {"status": "other"}                     # not the package's number of pins
    families = PT.package_families(package)
    if families and not any(re.search("BGA|CSP|LGA", f) for f in families) and not all(n.isdigit() for n in by):
        return {"status": "other"}                     # balls on a package with none
    tries = [set(by)] + ([set(by) - {ep[0]}] if ep else [])
    idle = {n for n, v in by.items() if PT.NC.match(v[0])}
    if idle and len(by) - len(idle) > 2:
        tries.append(set(by) - idle)
    why = ""
    for want in tries:
        ks, said = _own_columns(t, want, package, part)
        if idle and not idle & want:                   # a no-connect with a dash for its number: only in this package's
            ks = [k for k in ks if _heads(t, k) & _mine(package) and _dashes_are_nc(t, k)       # own column, with no other
                  and drawn and drawn([(n, by[n][0]) for n in idle])]                 # row left out and the pin drawn as one
        why = why or said
        for k in ks:
            got, pads = _column(t, k)
            if set(got) != want:
                continue
            if t["unclear"]:
                return {"status": "differs", "why": "some of its rows cannot be told apart"}
            pad = ep if want == set(by) - {ep and ep[0]} else None
            theirs = [r for r in pads if _said_others(r, k, part, package)]
            pads = [r for r in pads if r not in theirs]
            if pad and (theirs and not pads or _mine(package) and _mine(package) <= _NO_PAD):
                return {"status": "other", "why": f"the symbol has a pad {pad[1]}={pad[0]}, and this part's package has none"}
            if not pad and _heads(t, k) & families & _NO_PAD:            # a dash for the pad under a package never made with
                pads = [r for r in pads if not _others_pad(r, k)]        # one, its number under another: that package's row
            tab = lambda r: re.match(r"(?i)\W*(?:mb|mounting|tab)\b", r["nums"][k]) and PT.norm_name(_pad_words(r)[1]) in called
            if not pad and not all(tab(r) for r in pads):                # (a D2PAK's tab is its pin 2: 'mb D' beside '2 D')
                return {"status": "other", "pad": True, "why": "it prints an exposed pad, and the symbol has no pin for it"}
            if not pad and not pads and not (_heads(t, k) & families & _NO_PAD) and pad_nets([r["say"] for r in t["rows"]], pins):
                return {"status": "other", "pad": True, "why": "one of its rows ties an exposed pad to a pin, and the symbol has no pin for the pad"}
            return _against(t, k, got, pads, by, pad, pins, part, drawn, nets, blank, captioned, barred)
    return {"status": "other", "why": why}


def _merged(got, by, part):
    """Why one name of the symbol stands on rows that print different names, or None. A name matched by its class (VDD
    for the row's VCC) is one pin's other spelling: not two pins' ('V+' for the rows V+ and VCC), nor one the column
    prints on another row, nor one whose class the column has two names of."""
    rows = {n: _pick(rs, part) for n, rs in got.items()}
    said = {n: {PT.norm_name(s) for q in (r, _opened(r)) if q for s in _spelt(q)} for n, r in rows.items() if r}
    for n, printed in said.items():
        nm = by[n][0]
        want = PT.norm_name(nm)
        if not want or PT.NC.match(nm) or want in printed or want in PT.TERMINAL or want in PT.TERMINAL_ALT:
            continue
        kind, sign = PT.loose_class(want), _signed_rail(want)
        if not any(kind and PT.loose_class(p) == kind or sign and _signed_rail(p) == sign for p in printed):
            continue                                   # not matched by its class: compared letter for letter
        for m, other in said.items():
            if m == n or other & printed:
                continue
            if want in other or PT.norm_name(by[m][0]) == want:
                return f"it names pin {n} {_name_text(rows[n])} and pin {m} {_name_text(rows[m])}, and the symbol has {nm} for pin {n}"
            if not by[m][0] and kind in ("pos", "neg") and any(PT.loose_class(p) == kind for p in other):
                return f"it has two supply names, {_name_text(rows[n])} on pin {n} and {_name_text(rows[m])} on pin {m}, and the symbol {nm} only"
    return None


def _against(t, k, got, pads, by, ep, pins, part, drawn, nets=None, blank=True, captioned=None, barred=()):
    from . import pin_sources as PS
    from .eval.score import active_low
    names = list(dict.fromkeys(nm for _, nm in pins))
    held = _merged(got, by, part)
    if held:
        return {"status": "differs", "why": held}
    first = lambda nm: PT.norm_name(nm.split("/")[0])
    names_once = lambda nm: sum(first(o) == first(nm) for _, o in pins) == 1     # ('VDD' for 'VDD' over 'IO' beside a VDD: no)
    partly = set()
    loose, wrong, lost, more, ranged, said = PT.loose_names(pins), [], [], [], [], []
    shown = None                                       # (is the drawing captioned for this package asked, and what it says)
    for n in sorted(got, key=lambda x: (len(x), x)):
        nm, row = by[n][0], _pick(got[n], part)
        if row is None:
            return {"status": "differs", "why": f"two rows give pin {n} different names and do not say which device each is for"}
        if not nm:                                     # (a KiCad symbol's gate pin, drawn with no name: not compared)
            continue
        series = _series(row, k)
        if series is not None:
            if not series:
                return {"status": "other", "why": "a range of names beside numbers that are not in one rising row"}
            if PT.norm_name(series[n]) != PT.norm_name(nm):
                wrong.append((n, nm, series[n]))
            ranged.append((n, nm))
            continue
        if (n, nm) in _placeholder(row, k, by):        # 'IOx | 3, 5': which is IO1 only this package's own drawing says
            shown = bool(captioned and captioned()) if shown is None else shown
            if not shown:
                wrong.append((n, nm, _name_text(row)))
            continue
        if not same_name(nm, row, loose, names):
            out = _opened(row)
            row = out if out and same_name(nm, out, loose, names) else row
        if not same_name(nm, row, loose, names) and not (not blank and _some_functions(nm, row) and names_once(nm)):
            wrong.append((n, nm, _name_text(row)))
            continue
        if not same_name(nm, row, loose, names):
            partly.add(nm)
        m = None if PT.NC.match(nm) or nm in partly else _marks(nm, row, names)
        if m:
            (lost if m == "lost" else more).append((n, nm))
        if n not in barred and not PT.NC.match(nm) and PS._SAID_LOW.search(row["say"]) and PS._unmarked(nm, names):
            said.append((n, nm))
        if PT.NC.match(nm) and PT._TIE.search(row["say"]) and not PT._NOT_TIE.search(row["say"]):
            return {"status": "differs", "why": f"pin {n} must be connected ('{row['say'][:50]}') and the symbol calls it not connected"}
    if ep and not _pad_is(ep[1], pads, [p for p in pins if p != ep]) and not (
            not pads and nets and not active_low(ep[1]) and nets() == {PT.norm_name(ep[1])}):    # (no pad row: a sentence of the PDF may say it)
        return {"status": "other", "why": f"it does not print the exposed pad {ep[1]}={ep[0]} as this part's"}
    if wrong:
        return {"status": "differs", "wrong": wrong, "why": "it names " + ", ".join(f"pin {n} {p}" for n, _, p in wrong[:4])
                + f", and the symbol {', '.join(nm for _, nm, _ in wrong[:4])}"}
    if lost:
        return {"status": "differs", "why": f"it marks {', '.join(f'pin {n} {nm}' for n, nm in lost[:4])} active low, and the "
                                            "symbol does not"}
    if more:
        return {"status": "other", "why": f"it does not show the active-low mark of {', '.join(f'pin {n} {nm}' for n, nm in more[:4])}"}
    if said and not any(w["barred"] or any(w["over"]) for r in t["rows"] for ln in r["name"] for w in ln):
        return {"status": "other", "why": f"its row calls {', '.join(f'pin {n} {nm}' for n, nm in said[:4])} active low, and "
                                          "neither the symbol nor the printed name has a mark"}
    if ranged and not (drawn and drawn(ranged)):
        return {"status": "other", "why": f"it names {', '.join(nm for _, nm in ranged[:3])} ... by a range only, and nothing "
                                          "else in the PDF prints each with its number"}
    return {"status": "agreed", "column": k, "head": t["heads"][k]}


def _titled_other(t, part, package):
    """Is the table titled for another package or device than this part's, by name or by a maker's code ('Pin Functions:
    DCK Package' for a DBV part, 'Pin Functions (TPS2042B and TPS2052B)' for a TPS2051B)? Where several number columns
    name packages themselves, they say whose is whose and the title names them all."""
    from . import pin_sources as PS
    lines = [ln for ln in str(t["title"] or "").splitlines() if PS._PIN_TITLE.search(ln)]
    if len(t["heads"]) > 1 and any(column_is(h, part, package) is not None for h in t["heads"]):
        return False
    return bool(lines) and bool(PS._list_heading(lines, part, package))


def _contradicts(t, pins, part, package):
    """A table that is not a whole table of these pins (it leaves out some, a no-connect say) and yet gives one of their numbers the name of ANOTHER pin of the symbol, in the column that is this part's -> what it says, or None. It is
    this part's own table as far as anyone can tell, and the read is another's (stress test 2026-12-22: the part's own
    table without its NC pin was passed over, and the other package's table under it confirmed the read)."""
    by = {}
    for n, nm in pins:
        by.setdefault(str(n).strip(), str(nm or "").strip())
    names = [nm for nm in by.values() if nm]
    printed = {PT.norm_name(s) for r in t["rows"] for s in _spelt(r)}
    called = {PT.norm_name(nm) for nm in names if not PT.NC.match(nm)}
    if 2 * len(called & printed) < len(called) or t["unclear"]:
        return None
    ks, _ = _own_columns(t, set(), package, part)
    if len(ks) != 1:
        return None
    loose, col = PT.loose_names(pins), _column(t, ks[0])[0]
    if not set(col) <= set(by):                        # pins this part has not: a larger package's table (W25Q128's SO-16
        return None                                    # beside its SO-8)
    for n, nm in by.items():
        row = _pick(col.get(n) or (), part) if col.get(n) else None
        if not nm or row is None or same_name(nm, row, loose, names) or _some_functions(nm, row):
            continue
        said = {PT.norm_name(s) for s in _spelt(row)}
        if any(PT.norm_name(o) in said for m, o in by.items() if m != n and not PT.NC.match(o)):
            return f"it gives pin {n} the name {_name_text(row)}, and the symbol has {nm} there"
    return None


def check(pdf_bytes, pins, part=None, package=(), blank=True, pin_count=None, rows=(), barred=()):
    """The PDF's ruled pin tables against a symbol's pins -> a verdict as pin_text.check gives it, or None when no
    whole table of these pin numbers is found. 'agreed' only when a table agrees and no other table of this part says
    otherwise (one titled for another device or package is not asked). rows: what another reader held against the no-connect
    pins; the agreement counts only when the table explains each of them (_rows_of_others). barred: as pin_text.check_pdf's."""
    from . import pin_sources as PS
    if not pdf_bytes or len(pins or ()) < 3 or not [1 for _, nm in pins if str(nm or "").strip() and not PT.NC.match(str(nm))]:
        return None
    try:
        all_tables = tables(pdf_bytes)
    except Exception:
        return None
    agreed, against, other = None, None, None
    for t in all_tables:
        titled = PT._titled_for(t["title"])
        if part and titled and PT._others_only(t["title"], part) or _titled_other(t, part, package):
            continue
        got = compare(t, pins, part, package, blank, pin_count=pin_count, barred=barred, drawn=lambda pairs: _drawn(pdf_bytes, pairs),
                      captioned=lambda: any(_captioned(pdf_bytes, p, [(str(n).strip(), str(nm or "")) for n, nm in pins], part, package) for p in t["pages"]),
                      nets=lambda: pad_nets([*PT.page_texts(pdf_bytes).values(), *PS.visual_texts(pdf_bytes).values()],
                                            [(str(n).strip(), str(nm or "")) for n, nm in pins]))
        if got["status"] == "agreed" and agreed is None:
            agreed = (t, got)
        elif got["status"] == "differs" and against is None:
            against = (t, got)
        elif got["status"] == "other" and against is None and (said := _contradicts(t, pins, part, package)):
            against = (t, dict(got, why=said))
        elif got.get("why") and other is None:
            other = (t, got)
    if against:
        t, got = against
        return {"status": "unchecked", "doubt": True, "page": t["page"], "why": f"page {t['page']}'s ruled pin table: {got['why']}"}
    if not agreed:
        return {"status": "unchecked", "page": other[0]["page"], "why": f"page {other[0]['page']}'s ruled pin table: "
                f"{other[1]['why']}", **({"left_out": True} if other[1].get("pad") else {})} if other else None
    t, got = agreed
    if rows and not _rows_of_others(t, got["column"], rows):
        return None
    held = _barred_elsewhere(pdf_bytes, t, [p for p in pins if str(p[0]) not in barred], got["column"], part)
    own = _own_device(set().union(*map(_head_devices, t["heads"])), part) if len(t["heads"]) > 1 else None
    if own and own in _head_devices(got["head"]) and re.sub(r"[^A-Z0-9]", "", str(part).upper()).startswith(own) \
            and PS._variant_unsaid(own, part, PT.page_texts(pdf_bytes), package):
        held = f"its {own} column agrees, but the PDF does not say what the letters after {own} in {part} stand for"
    if held:
        return {"status": "unchecked", "doubt": True, "page": t["page"], "why": held}
    pages = f" (pages {t['pages'][0]} to {t['pages'][-1]})" if len(t["pages"]) > 1 else ""
    head = f", its '{got['head'][:40]}' column" if len(t["heads"]) > 1 else ""
    return {"status": "agreed", "page": t["page"], "pages": t["pages"], "column": got["column"], "pins": len({str(n) for n, nm in pins if str(nm or "").strip()}),
            "where": f"ruled pin table{pages}{head}", "above": t["title"], "head": got["head"] if len(t["heads"]) > 1 else "", "via": VIA}


def _sisters_mark(t, k, name, part):
    """Does the agreeing table itself say that the barred `name` is a sister device's ('~{EN} | 4 | -' over 'EN | - | 4' under
    'TPS2041B | TPS2051B')? Its columns are headed by device; the one row that prints the name barred has a printed dash in
    every column of this part's device and its numbers under other devices only; the one row that prints it plain has this
    part's number there, the very number the sister's has."""
    devices = [_head_devices(h) for h in t["heads"]]
    own = _own_device(set().union(*devices), part)
    if not own or devices[k] != {own}:
        return False
    rows = [r for r in t["rows"] if PT.norm_name(_name_text(r)) == name]
    marks = [[w["barred"] for ln in r["name"] for w in ln] for r in rows]
    if len(rows) != 2 or sorted(map(all, marks)) != [False, True] or sorted(map(any, marks)) != [False, True]:
        return False
    low, plain = rows if all(marks[0]) else rows[::-1]
    theirs = [j for j, c in enumerate(low["nums"]) if numbers(c)]
    return bool(theirs) and all(devices[j] and own not in devices[j] for j in theirs) \
        and all(low["nums"][j].strip() and numbers(low["nums"][j]) == [] for j, d in enumerate(devices) if own in d) \
        and bool(numbers(plain["nums"][k])) and any(numbers(low["nums"][j]) == numbers(plain["nums"][k]) for j in theirs)


def _rows_of_others(t, k, said):
    """Are the rows a line-by-line reader held against no-connect pins, [(number, the row's name as it read it)], rows the
    ruled table that agrees in column k gives to another column: a printed dash in the agreeing column, the
    number in another ('Out A | - | 1 | 1 | 1' for pin 1, the dash lost on the line)? And is the column headed for
    this part, with every one of the pins on a no-connect row of its own?"""
    if len(t["heads"]) < 2 or not t["heads"][k]:
        return False
    own = _column(t, k)[0]
    for n, name in said:
        name = PT.norm_name("".join(x for x in name.split() if x not in PT.EMPTY))
        rows = [r for r in t["rows"] if name and PT.norm_name(_name_text(r)) == name]
        if len(rows) != 1 or not rows[0]["nums"][k].strip() or numbers(rows[0]["nums"][k]) != [] \
                or not any(n in (numbers(c) or ()) for c in rows[0]["nums"]) \
                or not own.get(n) or not all(PT._NC_ROW.match(_name_text(r).strip(" .,;:")) for r in own[n]):
            return False
    return True


def _barred_elsewhere(pdf_bytes, t, pins, k, part=None):
    """The page draws a bar over a name the symbol (and the table's row) has without one: which is right is not
    settled, unless the table (its column k agrees) gives the barred name to a sister device (_sisters_mark). None when no
    name is so."""
    from . import pin_sources as PS
    from .eval.score import active_low
    names = [nm for _, nm in pins]
    plain = {PT.norm_name(nm) for nm in names} - {PT.norm_name(nm) for nm in names if active_low(nm, names)}
    plain = {nm for nm in plain if not _sisters_mark(t, k, nm, part)}
    pages = list(dict.fromkeys(t["pages"]))
    seen = PS.bar_words(pdf_bytes, pages)
    if set(seen) != set(pages):
        return f"the bars drawn on page {t['page']} could not be read"
    for p in pages:
        for line in seen[p]:
            for _, text, barred, _ in line:
                if barred and PT.norm_name(text.strip(",;:()")) in plain:
                    return f"page {p} prints {text} with an active-low bar somewhere, and the table's row and the symbol have none"
    return None
