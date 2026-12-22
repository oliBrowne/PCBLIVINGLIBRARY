"""The parts workbook of a DbLib, which people work in too (their own sheets, columns, colours, notes), changed in place:
ecadlib writes the cells of its own rows into the XML of the .xlsx and leaves everything else in the file as it is. A program
that reads a whole workbook and writes it anew loses what it does not know (a picture in a cell, a sparkline, a sensitivity
label) and the results of the formulas, which are all Altium sees of them (audit 2026-12-21, X3; review 2026-12-22)."""
import bisect, datetime, html, io, itertools, posixpath, re, shutil, zipfile
from pathlib import Path

from .fsutil import StateError

ROWS, COLS = 1048576, 16384
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TYPES = "[Content_Types].xml"


class Row(dict):
    """One table row, {column: text}; at: (sheet title, row number) where it stands in the workbook, None: not in it."""
    at = None

    def copy(self):
        r = Row(self)
        r.at = self.at
        return r


def shown(v):
    """The text of a cell's value as openpyxl reads it; of a formula: the formula."""
    if hasattr(v, "ref"):                               # an array formula, a data table
        return getattr(v, "text", None) or f"=TABLE({v.ref})"
    return "" if v is None else str(v)


def header(cells, own=lambda heading: False):
    """{column name, case-folded: (column number, heading)} of a header row, and [(heading left over, the one it clashes with)]:
    ACE, which reads the sheet for Altium, ignores case and gives a name used twice to the first column. A column ecadlib made
    (own) keeps the name when a person puts theirs to the left of it."""
    out, twins = {}, []
    for c in sorted(cells):
        h = shown(cells[c].value)
        k = h.casefold()
        if k not in out:
            out[k] = (c, h)
        elif own(h) and not own(out[k][1]):
            twins.append((out[k][1], h))
            out[k] = (c, h)
        elif own(out[k][1]) and h != out[k][1]:
            twins.append((h, out[k][1]))
    return out, twins


# ------------------------------------------------------------------ XML, changed as text: the rest stays as it was written
P = r"(?:[\w.-]+:)?"                                    # a tag's namespace prefix
A = r"""[^<>"'/]*(?:(?:"[^"]*"|'[^']*')[^<>"'/]*)*"""      # its attributes


def _tags(names):
    """The elements of these names: [1] the name as written, [2] the attributes, [3] what is inside (None: <name/>)."""
    return re.compile(rf"<({P}(?:{names}))(?=[\s/>])({A})(?:/>|>(.*?)</\1\s*>)", re.S)


def _get(attrs, name):
    m = re.search(rf"""(?<![\w:.-]){name}\s*=\s*(?:"([^"]*)"|'([^']*)')""", attrs)
    return html.unescape(m[1] if m[1] is not None else m[2]) if m else None


def _set(attrs, name, value):
    """The attributes with this value for `name`; None: without it."""
    attrs = re.sub(rf"""\s*(?<![\w:.-]){name}\s*=\s*(?:"[^"]*"|'[^']*')""", "", attrs)
    return attrs if value is None else f'{attrs.rstrip()} {name}="{html.escape(str(value))}"'


def _element(tag, attrs, body=None):
    return f"<{tag}{attrs}/>" if body is None else f"<{tag}{attrs}>{body}</{tag}>"


def _append(x, root, made):
    """The part x with the element made(namespace prefix) as the last one in `root`."""
    m = re.search(rf"<(({P}){root})(?=[\s/>])({A})(?:/>|>(.*)</\1\s*>)", x, re.S)
    return x[:m.start()] + _element(m[1], m[3], (m[4] or "") + made(m[2])) + x[m.end():]


_esc = lambda text: text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
_ROW, _CELL, _F = _tags("row"), _tags("c"), _tags("f")
_AT = re.compile(rf'(<{P}(?:row|c)(?=\s)[^<>]*?\sr=")([A-Z]*)(\d+)')           # where a row or a cell says it stands
_FAR = re.compile(r"(?:'(?:[^']|'')+'|[\w.]+)!\$?\w*\$?\d*(?::\$?\w*\$?\d*)?")     # a reference to another sheet
_LINE = re.compile(r"(?<![\w:$.])\$?[a-z]{1,3}\$?(\d+)(?![\w:(.])", re.I)         # a reference to one cell: its line
# what may stand in a sheet beside its rows and does not go by line: from this sheet a line can be taken out
_NO_LINES = {"worksheet", "sheetPr", "tabColor", "outlinePr", "pageSetUpPr", "dimension", "sheetViews", "sheetView", "pane", "selection",
             "sheetFormatPr", "cols", "col", "autoFilter", "filterColumn", "filters", "filter", "customFilters", "customFilter",
             "dynamicFilter", "top10", "colorFilter", "dateGroupItem", "sortState", "sortCondition", "sheetProtection", "phoneticPr",
             "printOptions", "pageMargins", "pageSetup", "headerFooter", "oddHeader", "oddFooter", "evenHeader", "evenFooter",
             "firstHeader", "firstFooter", "ignoredErrors", "ignoredError"}


def _number(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def _letters(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


# what a formula may hold when it reads one line of its sheet alone: [1] a text, a constant, a function, cells of another sheet;
# else a cell: [3] its column, [5] its line
_HOLDS = re.compile(rf'("[^"]*"|{_FAR.pattern}|\b(?:TRUE|FALSE)\b|\b(?!ROW|COLUMN|CELL|INDIRECT|OFFSET|_xlfn\.ANCHOR)[A-Z_][\w.]*\()|'
                    r'(\$?)\b([A-Z]{1,3})(\$?)(\d+)\b', re.I)


def _moved(x, r, to, column=lambda c: c):
    """The XML of line r, or of a cell in it, for line `to`, with the columns column(old one); its formulas read their own line."""
    ref = lambda m: m[0] if m[1] or int(m[5]) != r else f"{m[2]}{_letters(column(_number(m[3].upper())))}{m[4]}{to}"
    x = _F.sub(lambda f: _element(f[1], f[2], _esc(_HOLDS.sub(ref, html.unescape(f[3] or "")))), x)
    return _AT.sub(lambda m: f"{m[1]}{m[2] and _letters(column(_number(m[2])))}{to}", x)


# ------------------------------------------------------------------ the file
class Book:
    """An .xlsx file (its path or its bytes) open to be changed. sheets: {title: its part}; taken: the titles of other sheets (a
    chart's own); values: {title: {row: {column: cell}}}, the cells that held something when it was opened."""

    def __init__(self, file):
        import openpyxl, warnings
        data = file if isinstance(file, bytes) else Path(file).read_bytes()
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.parts = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
        self.main = next(p for kind, p in self.rels("").values() if kind == "officeDocument")
        self.sheets, self.taken, self.values, rels = {}, set(), {}, self.rels(self.main)
        for m in _tags("sheet").finditer(self.text(self.main)):
            kind, part = rels[_get(m[2], r"[\w.-]+:id")]
            if kind == "worksheet":
                self.sheets[_get(m[2], "name")] = part
            else:
                self.taken.add(_get(m[2], "name"))
        self.sst = next((p for kind, p in rels.values() if kind == "sharedStrings"), None)
        self.open, self.frame, self.changed, self.strings, self.fresh = {}, {}, {}, None, []
        self.ties, self.blank = {}, set()               # what tied() found; the sheets whose formulas lost their results
        self.heads, self.twins, self.own = {}, {}, lambda title, heading: False        # set by who reads the headings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
            for title in self.sheets:
                ws, g = wb[title], self.values.setdefault(title, {})
                ws.reset_dimensions()                   # what a file says about its size is often wrong
                for c in (c for row in ws.iter_rows() for c in row if c.value not in (None, "")):
                    g.setdefault(c.row, {})[c.column] = c

    def text(self, part):
        b = self.parts[part]
        return b if isinstance(b, str) else b.decode("utf-8-sig")

    def rels_part(self, part):
        folder, _, name = part.rpartition("/")
        return posixpath.join(folder, "_rels", f"{name}.rels")

    def rels(self, part):
        """{id: (kind, part)} of the parts a part leads to ("": the file's first ones)."""
        out, at = {}, self.rels_part(part)
        for m in _tags("Relationship").finditer(self.text(at) if at in self.parts else ""):
            if _get(m[2], "TargetMode") != "External":
                to = posixpath.join("/" + posixpath.dirname(part), _get(m[2], "Target"))
                out[_get(m[2], "Id")] = _get(m[2], "Type").rpartition("/")[2], posixpath.normpath(to).lstrip("/")
        return out

    def beside(self, title):
        """[(what, first row, last row, last column)] of the notes, links and merged cells of a sheet."""
        words = {"mergeCell": "merged cells", "hyperlink": "a link", "comment": "a note", "threadedComment": "a note"}
        out = []
        for part in [self.sheets[title], *(p for kind, p in self.rels(self.sheets[title]).values() if kind in ("comments", "threadedComment"))]:
            for m in _tags("|".join(words)).finditer(self.text(part) if part in self.parts else ""):
                ends = [re.fullmatch(r"([A-Z]+)(\d+)", x) for x in (_get(m[2], "ref") or "").split(":")]
                if all(ends):
                    out.append((words[m[1].rpartition(":")[2]], int(ends[0][2]), int(ends[-1][2]), _number(ends[-1][1])))
        return out

    def formula_parts(self):
        """The parts that can hold a formula, a name, a chart's cells or a link to a cell."""
        return [p for p in self.parts if p.startswith(posixpath.dirname(self.main) + "/") and p.endswith((".xml", ".rels")) and p != self.sst]

    def named(self, title):
        """A pattern for a sheet's name with its '!' in a formula, as XML writes it."""
        q = r"(?:'|&apos;|&#\w+;)"
        return rf"(?<![\w.]){q}?{re.escape(_esc(title.replace(chr(39), chr(39) * 2))).replace(chr(39), q)}{q}?!"

    def alone(self, title, r, v, others=(), but=r"[a-z!\[]|\d:"):
        """Does the formula v (as openpyxl reads it) read nothing of its sheet but its own line r (None: its cells, by line), and
        nothing of the sheets `others`? but: what shows that it does, when all it may hold is taken away."""
        return not hasattr(v, "ref") and not re.search(but, _HOLDS.sub(lambda m: "" if m[1] or r in (None, int(m[5])) else m[0], v), re.I) \
            and not any(re.search(html.unescape(self.named(t)), v, re.I) for t in {title, *others})

    def elsewhere(self, title):
        """What the other sheets, names, charts and links of the file read of a sheet: the references without its name."""
        found = []
        for part in (p for p in self.formula_parts() if p != self.sheets[title]):
            x = re.sub(rf"<{P}definedName(?=\s)[^>]*\"_xlnm\.[^<]*", "", self.text(part))           # (its filter, its print area)
            found += re.findall(self.named(title) + r"([\w$:]*)", x, re.I) + re.findall(rf'\ssheet="{re.escape(html.escape(title))}"', x, re.I)
        return found

    def tied(self, title):
        """{row: what of a person's keeps it where it is}: a row that holds a note, a link, merged cells or a formula that reads more
        than this row, or that a formula reads by its line, cannot go to another sheet without harm to them."""
        if title in self.ties:
            return self.ties[title]
        out = self.ties[title] = {}
        for text in self.elsewhere(title):
            out.update({int(r): "a formula reads it" for r in _LINE.findall(text)})
        rows = self.values[title]
        ours = {c for c, cell in rows.get(1, {}).items() if self.own(title, shown(cell.value))}         # (text again, once synced)
        for r, row in rows.items():
            for c, v in ((c, cell.value) for c, cell in row.items() if cell.data_type == "f"):
                here = _FAR.sub("", re.sub(html.unescape(self.named(title)), "", shown(v), flags=re.I))  # (without other sheets' cells)
                out.update({n: "a formula reads it" for n in map(int, _LINE.findall(here)) if n != r})
                if c not in ours and not self.alone(title, r, v, but=r"[a-z!\[:]"):       # (nor cells side by side: columns differ)
                    out[r] = "it holds a formula"
        for what, a, b, _ in self.beside(title):
            out.update({r: f"it holds {what}" for r in (range(a, b + 1) if b - a < 9 else [r for r in rows if a <= r <= b])})
        return out

    # -------------------------------------------------------------- rows and cells
    def lines(self, title):
        """{row number: its XML} of a sheet, to be changed; close() puts them back into the part."""
        if title not in self.open:
            x = self.text(self.sheets[title])
            m = _tags("sheetData").search(x)
            self.open[title] = {int(_get(row[2], "r")): row[0] for row in _ROW.finditer(m[3] or "")}
            self.frame[title] = x[:m.start()], m[1][:-len("sheetData")], x[m.end():]
        return self.open[title]

    def close(self):
        for title, rows in self.open.items():
            head, p, tail = self.frame[title]
            data = "".join(rows[r] for r in sorted(rows))
            at = {(_number(c), int(r)) for _, c, r in _AT.findall(data) if c} or {(1, 1)}
            size = [_letters(f(c for c, _ in at)) + str(f(r for _, r in at)) for f in (min, max)]
            head = _tags("dimension").sub(lambda m: _element(m[1], _set(m[2], "ref", ":".join(size))), head)
            self.parts[self.sheets[title]] = head + _element(f"{p}sheetData", "", data) + tail
        self.open = {}

    def row(self, title, r):
        """The attributes of a row, and its cells: {column number: XML}."""
        rows = self.lines(title)
        if 't="shared"' in rows.get(r, ""):             # a formula Excel keeps once for several cells: written out in each of them
            def full(m):
                f = _F.search(m[3] or "")
                if not f or _get(f[2], "t") != "shared":
                    return m[0]
                _, c, n = _AT.match(m[0]).groups()
                return m[0].replace(f[0], _element(f[1], "", _esc(shown(self.values[title][int(n)][_number(c)].value)[1:])))
            rows.update({n: _CELL.sub(full, x) for n, x in rows.items() if 't="shared"' in x})
        m = _ROW.fullmatch(rows.get(r, "<row/>"))
        return m[2], {_number(_AT.match(c[0])[2]): c[0] for c in _CELL.finditer(m[3] or "")}

    def write(self, title, r, attrs, cells):
        rows = self.lines(title)
        rows[r] = _element(self.frame[title][1] + "row", _set(_set(attrs, "spans", None), "r", r), "".join(cells[c] for c in sorted(cells)))
        self.changed.setdefault(title, set()).add(r)

    def fill(self, title, r, texts):
        """{column: text} into the cells of a row, as text ("=Value" is a parameter, not a formula), in the format they have; ""
        empties one."""
        attrs, cells = self.row(title, r)
        p = self.frame[title][1]
        for c, text in texts.items():
            at = _set(f' r="{_letters(c)}{r}"', "s", _get(_CELL.fullmatch(cells[c])[2], "s") if c in cells else None)
            cells[c] = _element(f"{p}c", at + ' t="s"', _element(f"{p}v", "", self.string(text))) if text else _element(f"{p}c", at)
        self.write(title, r, attrs, cells)

    def string(self, text):
        """The number of a text among the workbook's shared ones: where Excel keeps text, and its driver reads it for Altium."""
        if self.strings is None:
            if self.sst is None:
                self.sst = posixpath.join(posixpath.dirname(self.main), "sharedStrings.xml")
                self.add(self.sst, f'<sst xmlns="{MAIN}"/>', "sharedStrings")
            have = [m[0] for m in _tags("si").finditer(self.text(self.sst))]
            self.strings, self.count = {si: i for i, si in reversed(list(enumerate(have)))}, len(have)
            self.p = re.search(rf"<({P})sst\b", self.text(self.sst))[1]
        keep = ' xml:space="preserve"' if text != text.strip() or "\n" in text else ""
        si = _element(f"{self.p}si", "", _element(f"{self.p}t", keep, _esc(text)))
        if si not in self.strings:
            self.strings[si] = self.count
            self.count += 1
            self.fresh.append(si)
        return self.strings[si]

    def take_out(self, title, gone):
        """Take rows out of a sheet -> True; when anything in it or in the file goes by its lines (a formula of another one, notes,
        links, rules, pictures, tables), the rows are only emptied, so that all of it stays true -> False."""
        rows, gone = self.lines(title), sorted(gone)
        head, _, tail = self.frame[title]
        plain = {t.rpartition(":")[2] for t in re.findall(r"<([\w.:-]+)", head + tail)} <= _NO_LINES and \
            all(re.fullmatch(r"\$?[A-Z]+:\$?[A-Z]+", x) for x in self.elsewhere(title)) and \
            all(self.alone(title, r, c.value) for r, row in self.values[title].items() for c in row.values() if c.data_type == "f")
        for r in gone:
            self.row(title, r)                          # (a formula it shares with others is written out in them)
            rows.pop(r, None)
        self.changed.setdefault(title, set()).update(gone)
        if plain:
            self.open[title] = {r - (n := bisect.bisect(gone, r)): _moved(x, r, r - n) if n else x for r, x in rows.items()}
        return plain

    # -------------------------------------------------------------- sheets
    def add(self, part, xml, kind):
        """A new part of the workbook -> its relationship id."""
        rels = self.rels_part(self.main)
        rid = next(i for i in map("rId{}".format, itertools.count(1)) if f'"{i}"' not in self.text(rels))
        self.parts[part] = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + xml
        self.parts[TYPES] = _append(self.text(TYPES), "Types", lambda p: f'<{p}Override PartName="/{part}" ContentType='
                                    f'"application/vnd.openxmlformats-officedocument.spreadsheetml.{kind}+xml"/>')
        self.parts[rels] = _append(self.text(rels), "Relationships",
                                   lambda p: f'<{p}Relationship Id="{rid}" Type="{REL}/{kind}" Target="/{part}"/>')
        return rid

    def new_sheet(self, title):
        folder = posixpath.join(posixpath.dirname(self.main), "worksheets")
        part = next(p for p in (f"{folder}/sheet{n}.xml" for n in itertools.count(1)) if p not in self.parts)
        p = re.search(rf"<({P})workbook\b", self.text(self.main))[1]        # (the cells that come from another sheet have it)
        rid = self.add(part, f'<worksheet xmlns="{MAIN}"' + (f' xmlns:{p[:-1]}="{MAIN}"' if p else "") + '><dimension ref="A1"/><sheetViews>'
                       '<sheetView workbookViewId="0"><pane xSplit="1" ySplit="1" topLeftCell="B2" activePane="bottomRight" state="frozen"/>'
                       '<selection pane="topRight"/><selection pane="bottomLeft"/><selection pane="bottomRight" activeCell="B2" sqref="B2"/>'
                       '</sheetView></sheetViews><sheetData/></worksheet>', "worksheet")
        x = self.text(self.main)
        n = 1 + max(int(_get(m[2], "sheetId")) for m in _tags("sheet").finditer(x))
        self.parts[self.main] = _append(x, "sheets", lambda p: f'<{p}sheet xmlns:r="{REL}" name="{html.escape(title)}" sheetId="{n}" '
                                        f'r:id="{rid}"/>')
        self.sheets[title], self.values[title], self.heads[title] = part, {}, {}
        return title

    def rename(self, old, new):
        """Another name for a sheet; what reads it follows."""
        self.close()
        for part in self.formula_parts():
            x = self.text(part)
            y = re.sub(self.named(old), lambda m: _esc("'" + new.replace("'", "''") + "'!"), x, flags=re.I)
            y = re.sub(rf'(\ssheet="){re.escape(html.escape(old))}"', lambda m: f'{m[1]}{html.escape(new)}"', y)
            self.parts[part] = self.parts[part] if y == x else y
        self.parts[self.main] = _tags("sheet").sub(
            lambda m: _element(m[1], _set(m[2], "name", new), m[3]) if _get(m[2], "name") == old else m[0], self.text(self.main))
        self.sheets = {new if t == old else t: p for t, p in self.sheets.items()}

    # -------------------------------------------------------------- save
    def forget_results(self):
        """Take out the results of formulas that may read what was changed: Altium, which works none out, would show the old one, and
        Excel and LibreOffice work out what has none when they open the file. A row nobody touched keeps the results of the
        formulas that read nothing but that row and sheets nobody touched, a sheet nobody touched those that read its own cells."""
        touched, far, more = set(self.changed), {}, True
        while more:                                     # (a sheet with a formula to be worked out anew is touched as well)
            for title in self.sheets:
                far[title] = {}
                for r, row in self.values[title].items():
                    f = {c: v.value for c, v in row.items() if v.data_type == "f"}
                    out = {c for c, v in f.items() if not self.alone(title, r if title in touched else None, v, touched)}
                    while read := {c for c in f.keys() - out if out & {_number(m[3].upper()) for m in _HOLDS.finditer(f[c]) if m[3]}}:
                        out |= read
                    if out:
                        far[title][r] = out
            more = {t for t in far if far[t]} - touched
            touched |= more
        for title in self.sheets:
            changed = self.changed.get(title, set())
            for r in changed | far[title].keys():
                def blank(c):
                    x = re.sub(rf"<({P}v)>[^<]*</\1>", "", c[3] or "")
                    if x == c[3] or not _F.search(x) or r not in changed and _number(_AT.match(c[0])[2]) not in far[title][r]:
                        return c[0]
                    self.blank.add(title)
                    return _element(c[1], _set(c[2], "t", None), x)
                rows = self.lines(title)
                rows[r] = _CELL.sub(blank, rows[r])

    def save(self):
        """The file as it is now, as bytes."""
        self.close()
        if self.fresh:
            x = _append(self.text(self.sst), "sst", lambda p: "".join(self.fresh))
            self.parts[self.sst] = re.sub(rf"(<{P}sst)(?=[\s>])({A})", lambda m: m[1] + _set(_set(m[2], "count", None), "uniqueCount", self.count),
                                          x, count=1)
        if self.blank:                                  # to be worked out when the file is opened
            x = self.text(self.main)
            if not _tags("calcPr").search(x):
                m = [*_tags("sheets|functionGroups|externalReferences|definedNames").finditer(x)][-1]
                x = f"{x[:m.end()]}<{re.sub(r'[a-zA-Z]+$', 'calcPr', m[1])}/>{x[m.end():]}"
            self.parts[self.main] = _tags("calcPr").sub(lambda m: _element(m[1], _set(m[2], "fullCalcOnLoad", 1), m[3]), x)
        for kind, part in self.rels(self.main).values():
            if kind == "calcChain":                     # the order Excel worked the formulas out in: it makes a new one
                rels = self.rels_part(self.main)
                self.parts.pop(part, None)
                self.parts[rels] = _tags("Relationship").sub(lambda m: "" if _get(m[2], "Type").endswith("/calcChain") else m[0], self.text(rels))
                self.parts[TYPES] = _tags("Override").sub(lambda m: "" if _get(m[2], "PartName") == f"/{part}" else m[0], self.text(TYPES))
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for part, x in self.parts.items():
                z.writestr(zipfile.ZipInfo(part), x, zipfile.ZIP_DEFLATED)
        return out.getvalue()


# ------------------------------------------------------------------ ecadlib's rows
def _room(used, n, end, first):
    """The first of n free lines (or columns), from `first` to `end`: below everything, or (a stray value in the last line) below
    the last lines with room under them. used: [(first, last)]."""
    after = end + 1
    for a, b in sorted({(first - 1, first - 1), *used}, key=lambda s: -s[1]):
        if after - b > n:
            return b + 1
        after = min(after, a)
    raise StateError(f"a sheet of the parts workbook has no {n} free {'lines' if end == ROWS else 'columns'} left")


def update(book, tables, sheets, was, text=str):
    """`tables` ({sheet: (columns, [rows])}) into the workbook, changing only what differs. sheets: {sheet: the titles it has in the
    workbook, first the one to keep}; was: {title: the numbers of the rows read from it}, those no longer in `tables` go. A row
    stands where it was read (Row.at); one without a place, or from another sheet, goes below the last line, with every cell it
    has there; a column the sheet does not have goes right of the last one. text: how a value is written: as text, also over the
    same as a number or a formula (what Excel makes of 0402 or =Value typed anew), unless it has a `raw`. -> ([(Part Number, a
    cell of a person's that went with its row, which `tables` does not know)], {sheet: rows that were only emptied, above others})."""
    stay = {(r.at) for _, rows in tables.values() for r in rows if getattr(r, "at", None)}
    gone = {t: {r for r in rows if (t, r) not in stay} for t, rows in was.items()}
    raw = {}                                            # the rows that go to another sheet, as they stand
    for name, (_, rows) in tables.items():
        for at in (r.at for r in rows if getattr(r, "at", None) and r.at[0] != (sheets.get(name) or [name])[0]):
            if why := book.tied(at[0]).get(at[1]):      # (two spellings of one table: the sync leaves any other such row where it is)
                raise StateError(f"the sheets {name} and {at[0]} are one table for Altium, and line {at[1]} of {at[0]} cannot be moved by "
                                 f"ecadlib ({why}): move its rows into the other one in Excel, delete it and sync again")
            attrs, cells = book.row(*at)                # (without the attributes whose prefix the other sheet may not know)
            raw[at] = re.sub(r"""\s[\w.-]+:[\w.-]+\s*=\s*(?:"[^"]*"|'[^']*')""", "", attrs), cells
            gone[at[0]].add(at[1])
    for name, (cols, rows) in tables.items():
        titles = sheets.get(name) or [book.new_sheet(name)]
        title = titles[0]
        g, head, beside = book.values[title], dict(book.heads.get(title, {})), book.beside(title)
        top = {c: shown(cell.value) for c, cell in g.get(1, {}).items()}
        new = [r for r in rows if not getattr(r, "at", None) or r.at in raw]
        lacks = [c for c in cols if c.casefold() not in head]
        more = sum(len({c for r in book.values[t].values() for c in r}) for t in {r.at[0] for r in new if getattr(r, "at", None)})
        right = _room([(c, c) for c in {c for r in g.values() for c in r}] + [(a[3], a[3]) for a in beside], len(lacks) + more, COLS, 1)
        for c in lacks:
            head[c.casefold()], top[right], right = right, c, right + 1
        below = _room([(r, r) for r in g] + [a[1:3] for a in beside], len(new), ROWS, 2)
        place = {}                                      # (sheet, column) a cell comes from -> its column here

        def spot(src, c):
            nonlocal right
            if (src, c) not in place:
                theirs = book.values[src].get(1, {})
                h = shown(theirs[c].value) if c in theirs else ""
                k = h.casefold()
                if h and k in head and book.heads[src].get(k) == c and book.own(src, h) == book.own(title, top[head[k]]):
                    place[src, c] = head[k]
                else:                                   # a second column of one name, a person's beside ecadlib's, one without a heading
                    mine = {x for (t, _), x in place.items() if t == src}
                    free = [x for x, n in top.items() if h and n == h and x != head.get(k) and x not in mine]
                    place[src, c] = free[0] if free else right
                    top[place[src, c]] = h
                    right += not free
            return place[src, c]
        for row in rows:
            at, have = getattr(row, "at", None), {}
            if at in raw:                               # from another sheet, with every cell that holds something or stands under a heading
                attrs, cells = raw[at]
                full = book.values[at[0]][at[1]]
                to = {c: spot(at[0], c) for c in cells if c in full or c in book.values[at[0]].get(1, {})}
                book.write(title, below, attrs, {n: _moved(cells[c], at[1], below, lambda k: spot(at[0], k)) for c, n in to.items()})
                have = {n: full[c] for c, n in to.items() if c in full}
            elif at:
                have = g[at[1]]
            r = at[1] if at and at not in raw else below
            below += r == below
            change = {head[c.casefold()]: row.get(c, "") for c in cols}
            change = {c: text(v) for c, v in change.items() if str(v) != (shown(have[c].value) if c in have else "")
                      or c in have and not hasattr(v, "raw") and (have[c].data_type == "f" or not isinstance(have[c].value, str))}
            if change:
                book.fill(title, r, change)
        if named := {c: text(h) for c, h in top.items() if h and c not in g.get(1, {})}:
            book.fill(title, 1, named)
    for title in (t for t, rows in gone.items() if rows):
        book.changed.setdefault(title, set())
    book.forget_results()
    lost, emptied = [], {}
    for title, rows in ((t, rows) for t, rows in gone.items() if rows):
        known, pn = set(book.heads[title].values()), book.heads[title].get("part number")
        full = book.values[title]
        lost += [(shown(full[r][pn].value) if pn in full[r] else f"line {r}", v) for r in sorted(rows) if (title, r) not in raw
                 for c, v in full[r].items() if c not in known]
        if not book.take_out(title, rows) and min(rows) < max({*full, *book.changed[title]} - rows):
            emptied[title] = sorted(rows)
    for name in tables:                                 # a sheet an older ecadlib named in another way
        titles = sheets.get(name) or []
        for t in titles[1:]:                            # and a second one Altium does not tell from it: its rows are in the first now
            book.fill(t, 1, {c: "" for c in book.values[t].get(1, {})})
            taken = {x.casefold() for x in (*book.sheets, *book.taken, *tables)}
            book.rename(t, next(x for x in (f"{name[:28]}~{n}" for n in itertools.count(2)) if x.casefold() not in taken))
        if titles and titles[0] != name:
            book.rename(titles[0], name)
    return lost, emptied


def keep_copy(path, today=None):
    """A dated copy of the workbook beside it, before it is changed -> its path."""
    path, n = Path(path), 1
    day = (today or datetime.date.today()).isoformat()
    while (to := path.with_name(f"{path.stem} before {day}{f' ({n})' if n > 1 else ''}{path.suffix}")).exists():
        n += 1
    shutil.copy2(path, to)
    return to
