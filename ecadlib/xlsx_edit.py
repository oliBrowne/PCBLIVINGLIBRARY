"""The parts workbook of a DbLib, which people work in too (their own sheets, columns, colours, notes), changed in
place: ecadlib writes the cells of its own rows and nothing else. A workbook rebuilt from the rows ecadlib understands
loses everything it does not (code audit 2026-12-21, X3)."""
import datetime, re, shutil, zipfile
from pathlib import Path


class Row(dict):
    """One table row, {column: text}; at: (sheet title, row number) where it stands in the workbook, None: not in it."""
    at = None

    def copy(self):
        r = Row(self)
        r.at = self.at
        return r


def grid(ws):
    """{row: {column: cell}} of the cells that hold something (a sheet formatted down to its last row has a million)."""
    out = {}
    for (r, c), cell in ws._cells.items():
        if cell.value is not None:
            out.setdefault(r, {})[c] = cell
    return out


def header(cells, own=lambda heading: False):
    """{column name, case-folded: (column number, heading)} of a header row, and [(heading left over, the one it clashes with)]:
    ACE, which reads the sheet for Altium, ignores case and gives a name used twice to the first column. A column ecadlib made
    (own) keeps the name when a person puts theirs to the left of it."""
    out, twins = {}, []
    for c in sorted(cells):
        h = str(cells[c].value)
        k = h.casefold()
        if not h:
            continue
        if k not in out:
            out[k] = (c, h)
        elif own(h) and not own(out[k][1]):
            twins.append((out[k][1], h))
            out[k] = (c, h)
        elif own(out[k][1]) and h != out[k][1]:
            twins.append((h, out[k][1]))
    return out, twins


# ------------------------------------------------------------------ rows taken out of a sheet
_REF = re.compile(r"^((?:'(?:[^']|'')+'|[^'!]+)!)?(\$?[A-Z]{1,3}\$?)(\d+)(?::(\$?[A-Z]{1,3}\$?)(\d+))?$", re.I)


def _shift(ref, gone):
    """A cell or range reference after the rows `gone` left its sheet, as Excel changes it; None: nothing of it is left."""
    m = _REF.match(ref)
    if not m:
        return ref                                      # a whole column, a name
    sheet, c1, r1, c2, r2 = m.groups()
    up = lambda n: n - sum(g < n for g in gone)
    if not c2:
        return None if int(r1) in gone else f"{sheet or ''}{c1}{up(int(r1))}"
    a, b = sorted((int(r1), int(r2)))
    left = b - a + 1 - sum(a <= g <= b for g in gone)
    return f"{sheet or ''}{c1}{up(a)}:{c2}{up(a) + left - 1}" if left else None


def _formula(text, here, title, gone):
    """The formula `text` of a cell on sheet `here` after the rows `gone` left the sheet `title`."""
    from openpyxl.formula.tokenizer import Tokenizer, TokenizerError
    try:
        tok = Tokenizer(text)
    except TokenizerError:
        return text
    for t in tok.items:
        if t.type != "OPERAND" or t.subtype != "RANGE":
            continue
        sheet = t.value.rpartition("!")[0].strip("'").replace("''", "'")
        if (sheet or here).casefold() == title.casefold():
            t.value = _shift(t.value, gone) or "#REF!"
    return "=" + "".join(t.value for t in tok.items)


def drop_rows(wb, ws, gone):
    """Take the rows `gone` out of a sheet as Excel does: what is below moves up with its height, links and merged
    cells, and the formulas of the workbook follow it (openpyxl moves only the cells)."""
    if not gone:
        return
    gone = sorted(set(gone))
    dims = {r: d for r, d in ws.row_dimensions.items() if r not in gone}
    merged = [str(m) for m in ws.merged_cells.ranges]
    for m in merged:
        ws.unmerge_cells(m)
    for r in reversed(gone):
        ws.delete_rows(r)
    for r in list(ws.row_dimensions):
        del ws.row_dimensions[r]
    for r, d in dims.items():
        d.index = r - sum(g < r for g in gone)
        ws.row_dimensions[d.index] = d
    for m in merged:
        if (m := _shift(m, gone)) and ":" in m and len(set(m.split(":"))) == 2:
            ws.merge_cells(m)
    for t in [*ws.tables.values(), ws.auto_filter]:
        for o in (t, getattr(t, "autoFilter", None)):
            if o is not None and o.ref:
                o.ref = _shift(o.ref, gone) or o.ref
    for s in wb.worksheets:
        for c in list(s._cells.values()):
            if s is ws and c.hyperlink is not None:
                c.hyperlink.ref = c.coordinate
            if c.data_type != "f":
                continue
            v = c.value
            if isinstance(v, str):
                c.value = _formula(v, s.title, ws.title, gone)
            elif getattr(v, "text", None):              # an array formula: its text, and the cells it fills
                v.text = _formula(v.text, s.title, ws.title, gone)
                if s is ws and v.ref:
                    v.ref = _shift(v.ref, gone) or v.ref
    for d in [*wb.defined_names.values(), *(d for s in wb.worksheets for d in s.defined_names.values())]:
        if d.attr_text:
            d.attr_text = _formula("=" + d.attr_text, "", ws.title, gone)[1:]


# ------------------------------------------------------------------ cells
def put_text(ws, r, c, text):
    """`text` into a cell as text ("=Value" is a parameter, not a formula); "" empties it."""
    from openpyxl.cell.cell import TYPE_STRING, MergedCell
    cell = ws.cell(r, c)
    if isinstance(cell, MergedCell):                    # inside merged cells there is no cell to write
        for m in [str(m) for m in ws.merged_cells.ranges if cell.coordinate in m]:
            ws.unmerge_cells(m)
        cell = ws.cell(r, c)
    cell.value = text or None
    if text:
        cell.data_type = TYPE_STRING


def move_cell(src, ws, r, c):
    """The cell `src` of another sheet as it is (number, date, colour, note, link) at (r, c) of ws; a formula follows."""
    from copy import copy
    from openpyxl.formula.translate import Translator
    to = ws.cell(r, c)
    v = src.value
    if src.data_type == "f" and isinstance(v, str):
        v = Translator(v, origin=src.coordinate).translate_formula(to.coordinate)
    to.value = v
    to.data_type = src.data_type
    to._style = copy(src._style)
    if src.comment:
        to.comment = copy(src.comment)
    if src.hyperlink is not None:
        link = copy(src.hyperlink)
        link.ref = to.coordinate
        to._hyperlink = link


def update(wb, tables, sheets, was, text=str):
    """`tables` ({sheet: (columns, [rows])}) into the open workbook, changing only what differs. sheets: {sheet: the
    titles it has in the workbook, first the one to keep}; was: {title: the numbers of the rows read from it}, those
    no longer in `tables` go. A row stands where it was read (Row.at); one without a place, or from another sheet, goes
    below the last line, with the cells a person filled in; a column the sheet does not have goes right of the last
    one. text: how a value is written."""
    stay_at, heads = {}, wb.heads
    for name, (cols, rows) in tables.items():
        titles = sheets.get(name) or []
        ws = wb[titles[0]] if titles else wb.create_sheet(name)
        g = grid(ws)
        head = dict(heads.get(ws.title, {}))
        width = max((c for r in g.values() for c in r), default=0)
        for col in cols:
            if str(col).casefold() not in head:
                width += 1
                put_text(ws, 1, width, text(col))
                head[str(col).casefold()] = width
        if not titles:
            ws.freeze_panes = "B2"
        last, stay = max([1, *g]), set()
        for row in rows:
            at = row.at if isinstance(row, Row) and row.at else None
            here = bool(at) and at[0] == ws.title
            if here:
                r = at[1]
                stay.add(r)
            else:
                last = r = last + 1
            src, src_head = (wb[at[0]], heads[at[0]]) if at and not here else (None, {})
            for col in cols:
                c, want = head[str(col).casefold()], str(row.get(col, ""))
                old = ws._cells.get((r, c)) if here else None
                if old is not None and old.value is not None and str(old.value) == want:
                    continue
                from_c = src_head.get(str(col).casefold())
                s = src._cells.get((at[1], from_c)) if from_c else None
                if s is not None and s.value is not None and str(s.value) == want:
                    move_cell(s, ws, r, c)
                elif want or (old is not None and old.value is not None):
                    put_text(ws, r, c, text(want))
        stay_at[ws.title] = stay
    for title, stay in stay_at.items():                 # last: a row that moved was copied from its old place
        drop_rows(wb, wb[title], was.get(title, set()) - stay)
    for name in tables:                                 # a sheet an older ecadlib named in another way
        titles = sheets.get(name) or []
        for t in titles[1:]:
            wb.remove(wb[t])
        if titles and titles[0] != name:
            wb[titles[0]].title = name


# ------------------------------------------------------------------ what openpyxl does not write back
def _extras(path):
    """What a workbook holds besides cells, by kind: pictures, charts and shapes counted (their anchors), the rest by
    being there."""
    out = {}
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            m = re.match(r"xl/(?:(drawings)/drawing[^/]*\.xml|(threadedComments|ctrlProps|activeX|slicers|timelines|embeddings|"
                         r"queryTables|diagrams)/[^/]+|(connections)\.xml|(model)/.+)$", n)
            if re.match(r"xl/worksheets/[^/]+\.xml$", n):
                out["ext"] = out.get("ext", 0) + len(re.findall(rb"<(?:\w+:)?ext\b[^>]*\buri=", z.read(n)))
            if m:
                k = next(filter(None, m.groups()))
                out[k] = out.get(k, 0) + (len(re.findall(rb"<(?:\w+:)?(?:twoCell|oneCell|absolute)Anchor\b", z.read(n)))
                                          if k == "drawings" else 1)
    return out


NAMES = {"drawings": "pictures, charts or shapes", "threadedComments": "comment threads", "ctrlProps": "form controls",
         "activeX": "form controls", "slicers": "slicers", "timelines": "timelines", "embeddings": "embedded files",
         "queryTables": "data queries", "connections": "data connections", "model": "a data model", "diagrams": "diagrams",
         "ext": "newer conditional formats, drop-down lists or sparklines"}


def keep_copy(path, new, keep=False, today=None):
    """Before `new` replaces the workbook `path`: what `new` lost of it (openpyxl cannot write everything Excel can) ->
    (the names of it, the dated copy of the old file kept beside it), or ([], None). keep: a copy in any case."""
    path = Path(path)
    was, now = _extras(path), _extras(new)
    lost = [k for k in was if now.get(k, 0) < was[k]]
    if not lost and not keep:
        return [], None
    day, n = (today or datetime.date.today()).isoformat(), 1
    while (to := path.with_name(f"{path.stem} before {day}{f' ({n})' if n > 1 else ''}{path.suffix}")).exists():
        n += 1
    shutil.copy2(path, to)
    return list(dict.fromkeys(NAMES[k] for k in lost)), to
