"""A maker's pin-out file: the ball-to-signal map of an FPGA or CPLD that its datasheet leaves out.

Families with many devices and packages print no ball map in the datasheet: each device's pin-out is a file of its own,
a spreadsheet (Lattice iCE40: "iCE40 Pinout HX8K", XLSX), a text table (Altera MAX IIZ, tab separated; Xilinx package
files, columns lined up with spaces) or a PDF table (Altera MAX II: "Pin Information for the MAX II EPM240 / EPM240G
Devices"). 110-part benchmark 2026-12-07: EPM240F100, EPM1270M256, ICE40HX8K-BG121 and M2GL090T-FG484 were held
with no symbol pins, because their datasheets point to such files.

read() takes one file and gives the part's pins, or raises NotThisFile saying why. Nothing is guessed:
- each table read is the device's own: its heading (its title, its PDF page's first lines, its sheet's name) names the
  device, never only its family, a letter-suffix variant (EPM240Z is not EPM240) or another density beside it; what
  the file's notes, its name or the link to it say is not enough;
- exactly one column is this package's: its code (BG121, FG484) or its pin count and kind (EPM240F100's F100 is the
  "100-Pin FBGA" column, never "100-Pin MBGA" or "100-Pin TQFP"); a table of one package may call it "Pin" or "Ball"
  when its heading names the package code itself, and no other package of as many balls;
- every cell of that column is a ball name or a list of them (or empty: the pad is not bonded in this package), no ball
  is given twice, and the balls are the grid's own when the read gave a grid, else as many as the package has;
- every ball has a name, on one line of its own (a PDF cell wrapped over two lines is refused), and a generic I/O
  name its bank.
A file that fails any of this gives no pins: the part stays held, never with half a symbol.

Pin names are the file's. A generic I/O name the file gives many balls ("IO") becomes the KiCad library's form
IO<bank>_<ball>, with the pin's optional function after a slash (IO1_E1/GCLK1): one name per pin, which says its bank.
"""
import io
import re

from . import footprint_adv as FA

MAX_ROWS = 20000                  # rows read from one sheet or table: a pin-out of 3000 balls has far fewer
MAX_COLS = 256                    # columns read from one row (a pin-out has a few dozen; a cell at XFD is not padded to)
MAX_CELL = 200                    # characters kept of one cell (a pin name is 40 at most: a longer one is refused)
MAX_BYTES = 16 << 20              # a pin-out file larger than this is not one (and is not held in memory to be read)
MAX_UNZIPPED = 64 << 20           # an XLSX that unzips to more than this is no pin-out (a zip bomb is refused unread)
MAX_CELLS = 500000                # cells and rows read from one file: a 3000-ball pin-out has well under 100,000 (a
                                  # file of a few KB can say a cell at row 20000, column IV on each of 64 sheets)
MAX_SHEETS = 200                  # sheets read from one workbook
MAX_PDF_PAGES = 60                # a pin-out PDF is a few pages a device (MAX II EPM240: 8); a handbook is not read here
MAX_PAGE_CHARS = 30000            # characters on one PDF page, and in one of its lines: a table page has a few thousand,
MAX_LINE_CHARS = 2000             # a table row a few hundred
MAX_RUN_CHARS = 400               # and one run of text in it (a cell): a page with a longer one is not read
CELL_TAG = re.compile(rb"<(?:[^\s/>:<!?]+:)?c[\s/>]")   # a cell in a workbook part's XML (<c r=..>, <x:c ..>)
BALL = re.compile(r"[A-Z]{1,2}\d{1,2}")
EMPTY = re.compile(r"^(?:|[-–—]+|N/?A|N/?C|NONE|\*)$", re.I)   # in a package's column: not bonded in it
# footnote marks after a name, one or several: "VCCIO1 (2)", "VCCINT (1), (2)", "(1,2)", "(Note 1)", "[3]", "*",
# a dagger, superscript digits. A bracket, parenthesis or star is a mark only set apart from the name (a space or a
# comma before it): DQ[0], BA(0), WE* and CK* are names (a mark left in a name refuses the file: MARK_LEFT)
_SPACED_MARK = r"(?:\(\s*(?:notes?\s*)?\d{1,2}(?:\s*[,;]\s*\d{1,2})*\s*\)|\[\d{1,2}(?:\s*[,;]\s*\d{1,2})*\]|\*+)"
_GLUED_MARK = r"(?:[\u2020\u2021\u00a7]+|[\u00b9\u00b2\u00b3\u2070-\u2079]+(?:,[\u00b9\u00b2\u00b3\u2070-\u2079]+)*)"
_MARK = r"(?:" + _SPACED_MARK + "|" + _GLUED_MARK + ")"
NOTE_MARK = re.compile(rf"(\s*(?:[,;]\s*)?)(?:({_SPACED_MARK})|{_GLUED_MARK})", re.I)   # one mark, with what sets it apart:
# _name takes them off one by one (a pattern for any number of them doubled its time with each: 40 marks never ended)
MARK_LEFT = re.compile(_MARK + r"|\(\s*\d|\bnotes?\s*\d", re.I)   # a mark (or half of one) still in a name: not a name
LONE_NUMBER = re.compile(r"\s\d{1,4}$")         # a name's last word a number alone ("GCLK0 13"): the next column's

# a column's header, by what it holds (checked in this order, so "Optional Function(s)" is never the pin's name)
OPTIONAL_HDR = re.compile(r"\b(?:optional|dual|alternate|alt\.?|secondary|configuration|special)\b", re.I)
NAME_HDR = re.compile(r"\b(?:pin|pad|ball|signal|i/o)\s*(?:/\s*(?:pad|ball|pin)\s*)?(?:name|function)s?\b|"
                      r"^\s*(?:name|function|signal|symbol)s?\s*$|^\s*dedicated\s+pins?\s*$", re.I)   # never a description
BANK_HDR = re.compile(r"(?:^|\s)(?:i/?o\s*)?bank(?:\s*(?:number|no\.?|#))?\s*$", re.I)
GENERIC_BALL_HDR = re.compile(r"^\s*(?:pin|ball|pin\s*number|ball\s*number|pin\s*#|ball\s*#|pin/ball|ball/pin|"
                              r"package\s*pin|pin\s*no\.?|ball\s*no\.?)\s*$", re.I)
# a document's own words, which a link's text puts between a device's family and its density ("iCE40 Pinout HX8K")
DOC_WORDS = {"PINOUT", "PINOUTS", "PIN", "PINS", "OUT", "FILE", "FILES", "PACKAGE", "PACKAGES", "INFORMATION", "INFO",
             "FOR", "THE", "OF", "DEVICE", "DEVICES", "TABLE", "TABLES", "ASSIGNMENT", "ASSIGNMENTS", "LIST", "XLSX",
             "XLS", "CSV", "TXT", "PDF", "DEDICATED"}
TYPE_HDR = re.compile(r"^\s*(?:(?:pin|ball|pad|i/?o|buffer|signal)\s*)?(?:type|direction|dir\.?)\s*$", re.I)
COUNT_KIND = re.compile(r"(\d{2,4})\s*-?\s*(?:pin|ball|lead)?s?\s+([A-Za-z][A-Za-z ]*?)\s*(?:\(\d\))?\s*$", re.I)
GENERIC_IO = re.compile(r"^(?:I/?O|GPIO|USER\s*I/?O)$", re.I)


class NotThisFile(Exception):
    """The file gives no pins for this part: why, in a reader's words."""


# ---------------------------------------------------------------- the file's tables
UTF_BOMS = ((b"\xff\xfe\x00\x00", "utf-32"), (b"\x00\x00\xfe\xff", "utf-32"), (b"\xff\xfe", "utf-16"),
            (b"\xfe\xff", "utf-16"))


def kind(data, name=""):
    """What the bytes are: "xlsx", "xls", "pdf", "text" or None (HTML, an image, an archive of another kind, or a
    message rather than a table: JSON, XML, a script, a line or two of plain text such as "Too many requests")."""
    b = bytes(data[:8]) if data else b""
    if b.startswith(b"%PDF-"):
        return "pdf"
    if b.startswith(b"PK\x03\x04"):
        return "xlsx"
    if b.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "xls"
    bom = next((enc for m, enc in UTF_BOMS if b.startswith(m)), None)
    if bom:                                           # a UTF-16 or UTF-32 text file (its NULs are no binary)
        try:
            head = bytes(data[:65536]).decode(bom, "replace").lstrip("\ufeff").encode("utf-8")
        except (LookupError, ValueError):
            return None
    else:
        head = bytes(data[:65536]) if data else b""
    low = head[:4096].lower()
    if not head or any(c < 9 or 13 < c < 32 or c == 127 for c in low[:1024]) or \
            re.search(rb"<\s*(?:!doctype|html|head|body)\b", low):
        return None                               # binary (an image, an archive) or a web page
    if low.lstrip(b"\xef\xbb\xbf \t\r\n")[:1] in (b"{", b"[", b"<") or max(head.count(b"\n"), head.count(b"\r")) < 3:
        return None                               # JSON, XML or a script, or a message of a line or two: no table
    return "text"


def is_html(data):
    """Is it a web page (the reader's miss then says so)?"""
    return bool(data) and bool(re.search(rb"<\s*(?:!doctype|html|head|body)\b", bytes(data[:4096]).lower()))


def tables(data, name="", codes=()):
    """The file's tables (codes: the part's package codes, which head a PDF table's column on a line of their own): [{"where": sheet or page, "title": text above the table, "heading": the page's own heading
    (a PDF), "rows": [[cell text]]}]. [] for a file too big to be a pin-out, or one that can't be read (never an
    error: a file found on the web is no reason to stop a library's run)."""
    if not data or len(data) > MAX_BYTES:
        return []
    k = kind(data, name)
    try:
        if k == "xlsx":
            return _xlsx(data)
        if k == "xls":
            return _xls(data)
        if k == "pdf":
            return _pdf(data, codes)
        if k == "text":
            return _text(data)
    except Exception:                                 # noqa: BLE001 -- (a MemoryError too): no tables from it
        return []
    return []


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)[:4 * MAX_CELL]).strip()[:MAX_CELL]


def _xlsx(data):
    import zipfile
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED or "xl/workbook.xml" not in z.namelist() or \
                _xml_cells(z) > MAX_CELLS:        # (openpyxl builds a whole row before it is cut at MAX_COLS)
            return []
        marked = _superscripted(z)
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        return []
    out, left = [], [MAX_CELLS]
    try:
        for ws in wb.worksheets[:MAX_SHEETS]:
            rows = []
            try:
                ws.reset_dimensions()                 # its stated size is not trusted: rows as long as their cells
            except Exception:                         # noqa: BLE001 -- not a read-only sheet
                pass
            for r in ws.iter_rows(max_col=MAX_COLS, values_only=True):
                row = [] if r.count(None) == len(r) else [_cell(v) for v in r[:MAX_COLS]]
                if not _counted(rows, [Marked(c) if c in marked else c for c in row] if marked else row, left):
                    return []                         # more than any pin-out: no tables from it
                if len(rows) >= MAX_ROWS:
                    break
            out.append({"where": f"sheet {ws.title}", "title": _title(ws.title, rows), "rows": _trim(rows)})
    except Exception:
        return []
    finally:
        wb.close()
    return out


class Marked(str):
    """A spreadsheet cell's text with part of it set as a superscript (rich text: "VCC" and a raised footnote "1" read
    as "VCC1"): the mark can't be told from the name, so it is never a pin's name, optional function or bank."""


def _xml_cells(z):
    """The cells all of a workbook's parts hold (every part: openpyxl finds a sheet by the workbook's relations, not by
    its name), counted as they unzip (MAX_UNZIPPED at most), a UTF-16 or -32 part's too. A part with a DTD (an
    entity's text can be any size) counts as more than any pin-out."""
    import codecs
    n = 0
    for info in z.infolist():
        tail, dec, first = b"", None, True
        with z.open(info) as f:
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    break
                if first:
                    enc, first = _xml_encoding(chunk), False
                    dec = codecs.getincrementaldecoder(enc)("replace") if enc else None
                if dec:
                    chunk = dec.decode(chunk).encode("utf-8")
                buf, tail = tail + chunk, b""
                if b"<!DOCTYPE" in buf or b"<!ENTITY" in buf:
                    return MAX_CELLS + 1
                k = buf.rfind(b"<")
                if 0 <= k and len(buf) - k <= 64:     # a tag cut at the chunk's end: counted with the next
                    buf, tail = buf[:k], buf[k:]
                n += len(CELL_TAG.findall(buf))
                if n > MAX_CELLS:
                    return n
        n += len(CELL_TAG.findall(tail))
    return n


def _xml_encoding(head):
    """The encoding of an XML part by its first bytes: a UTF-16 or -32 one (by its byte-order mark, or by where its
    first character's zero bytes are, whatever that character is: "<", or a space or a line break before it) -> its
    codec, or None (UTF-8, which has no zero byte)."""
    for bom, enc in ((b"\xff\xfe\x00\x00", "utf-32-le"), (b"\x00\x00\xfe\xff", "utf-32-be"), (b"\xff\xfe", "utf-16-le"),
                     (b"\xfe\xff", "utf-16-be")):
        if head.startswith(bom):
            return enc
    h = head[:4]
    if len(h) == 4 and h[0] and not any(h[1:]):
        return "utf-32-le"
    if len(h) == 4 and not any(h[:3]) and h[3]:
        return "utf-32-be"
    if len(h) >= 2 and h[0] and not h[1]:
        return "utf-16-le"
    if len(h) >= 2 and not h[0] and h[1]:
        return "utf-16-be"
    return None


def _utf8(data):
    """An XML part's bytes in UTF-8: a UTF-16 or -32 part decoded, its declaration (which names its encoding) left
    out."""
    enc = _xml_encoding(data[:4])
    if not enc:
        return data
    text = data.decode(enc, "replace").lstrip("\ufeff")
    return re.sub(r"^\s*<\?xml[^>]*\?>", "", text).encode("utf-8")


def _superscripted(z):
    """The texts (as _cell gives them) of a workbook's strings, shared or in a sheet's cell, that set part of
    themselves as a superscript: in any of its parts, whatever the part's name or encoding (a writer may name its
    shared strings part otherwise, or write it in UTF-16; openpyxl finds it by the workbook's relations)."""
    import xml.etree.ElementTree as ET
    out = set()
    local = lambda el: el.tag.rsplit("}", 1)[-1]
    for n in z.namelist():
        data = _utf8(z.read(n))
        if b"vertAlign" not in data:
            continue
        for _, el in ET.iterparse(io.BytesIO(data)):
            tag = local(el)
            if tag in ("si", "is"):
                if any(local(v) == "vertAlign" and v.get("val") == "superscript" for v in el.iter()):
                    text = "".join((c.text or "") if local(c) == "t" else "".join(t.text or "" for t in c if local(t) == "t")
                                   for c in el if local(c) in ("t", "r"))
                    out.add(_cell(text))
                if tag == "si":
                    el.clear()
            elif tag == "row":
                el.clear()
    return out


def _counted(rows, row, left):
    """rows + row, its blank cells at the end dropped (a row is as long as its text, a blank one empty), counted
    against what is left of the file's MAX_CELLS (left[0]: one for the row, one a cell) -> False once it is spent."""
    while row and not row[-1]:
        row.pop()
    left[0] -= len(row) + 1
    if left[0] < 0:
        return False
    rows.append(row)
    return True


def _xls(data):
    """An .xls workbook's sheets, row by row. Read with its formatting: a cell with a run of its text (or all of it)
    in a font set as a superscript or subscript is Marked (a footnote mark, as in an .xlsx)."""
    try:
        import xlrd                                   # (each row as long as its own cells: ragged_rows; never stdout)
        wb = xlrd.open_workbook(file_contents=bytes(data), on_demand=True, ragged_rows=True, formatting_info=True,
                                logfile=io.StringIO())
    except Exception:                                 # (a workbook xlrd can't read with its formatting: none)
        return []
    fonts = getattr(wb, "font_list", None) or []
    xfs = getattr(wb, "xf_list", None) or []
    raised = lambda f: 0 <= f < len(fonts) and bool(getattr(fonts[f], "escapement", 0))

    def marked(sh, runs, r, c):
        if any(raised(f) for _, f in runs.get((r, c), ())):
            return True
        try:
            x = sh.cell_xf_index(r, c)
            return 0 <= x < len(xfs) and raised(xfs[x].font_index)
        except Exception:                             # noqa: BLE001 -- no formatting for it
            return False

    def cell(sh, runs, r, c):
        t = _cell(sh.cell_value(r, c))
        return Marked(t) if t and marked(sh, runs, r, c) else t
    out, left = [], [MAX_CELLS]
    try:
        for i in range(min(wb.nsheets, MAX_SHEETS)):
            sh, rows = wb.sheet_by_index(i), []
            runs = getattr(sh, "rich_text_runlist_map", None) or {}
            for r in range(min(sh.nrows, MAX_ROWS)):
                if not _counted(rows, [cell(sh, runs, r, c) for c in range(min(sh.row_len(r), MAX_COLS))], left):
                    return []
            out.append({"where": f"sheet {sh.name}", "title": _title(sh.name, rows), "rows": _trim(rows)})
            wb.unload_sheet(i)
    except Exception:
        return []
    finally:
        wb.release_resources()
    return out


def _title(name, rows):
    """A sheet's own words: its name and the text of its first rows above the table (a title line)."""
    return " ".join([str(name)] + [" ".join(c for c in r if c) for r in rows[:3]])


def _trim(rows):
    """Rows as wide as the table (its widest row's text); a blank row stays empty."""
    width = min(MAX_COLS, max((max((i + 1 for i, c in enumerate(r) if c), default=0) for r in rows), default=0))
    return [(r[:width] + [""] * (width - len(r[:width]))) if any(r) else [] for r in rows]


def _decode(data):
    b = bytes(data[:4])
    bom = next((enc for m, enc in UTF_BOMS if b.startswith(m)), None)
    if bom:
        try:
            return bytes(data).decode(bom).lstrip("\ufeff")
        except (UnicodeDecodeError, LookupError):
            return ""
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return bytes(data).decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


SPACED = re.compile(r"\S+(?: \S+)*")             # a cell of a space-aligned table: its words one space apart


def _text(data):
    """A text table: tab separated (Altera's .txt pin-outs), comma separated (.csv), or columns lined up with spaces
    (Xilinx's package files: split where two or more spaces are, a header word never holding two; where each cell
    starts is kept, pins_of cuts the rows at the header's columns). Its title: the file's first lines."""
    from itertools import islice
    lines = [ln[:4 * MAX_LINE_CHARS] for ln in _decode(data).splitlines()[:MAX_ROWS]]
    spans, rows, left = None, [], [MAX_CELLS]
    if sum("\t" in ln for ln in lines) >= max(3, len(lines) // 4):
        cut = ([_cell(c.strip().strip('"')) for c in ln.split("\t", MAX_COLS)[:MAX_COLS]] for ln in lines)
    elif sum(ln.count(",") >= 2 for ln in lines) >= max(3, len(lines) // 4):
        import csv
        cut = ([_cell(c) for c in r[:MAX_COLS]] for r in csv.reader(lines))
    else:
        spans = []
        cut = ([(m.start(), m.end(), _cell(m.group())) for m in islice(SPACED.finditer(ln), MAX_COLS)] for ln in lines)
    for row in cut:
        n = len(rows)
        if not _counted(rows, [c for _, _, c in row] if spans is not None else row, left):
            return []                                 # more than any pin-out: no table from it
        if spans is not None:
            spans.append(row[:len(rows[n])])
    t = {"where": "the file", "title": "\n".join(lines[:8]), "rows": _trim(rows)}
    if spans is not None:
        t["spans"] = spans
    return [t]


def _pdf(data, codes=()):
    """A PDF's tables, page by page: each line's runs of text (a run ends at a wide gap) put in the columns its header
    above sets out (_pdf_page_tables). Each table's heading is its page's first lines, or, when they name no device,
    the last page's that did (a pin-out's later pages carry on the first page's device)."""
    from .datasheet import pdf_pages
    if (pdf_pages(data) or 0) > MAX_PDF_PAGES:
        return []
    runs = _pdf_runs(data)
    if runs is None:                              # pdfium can't read it: pypdf's runs, as the PDF writes them
        from . import land_text as LT
        runs = LT.placed_runs(data, MAX_PDF_PAGES)
    out, heading = [], ""
    for page in sorted(runs):
        segs = [(x, max((p[0] for p in places or ()), default=x) + 0.3 * s, y, t, s, r[6] if len(r) > 6 else None)
                for r in runs[page] for x, y, t, s, v, places in [r[:6]] if not v and t.strip()]
        lines = _lines(segs)
        tabs = _pdf_page_tables(lines, codes)
        first = min((t.pop("at") for t in tabs), default=len(lines))
        top = " ".join(_text_of(ln) for ln in lines[:min(3, first)])   # (above its first table: never its rows)
        if re.search(r"[A-Za-z]{2,}\d", top) or not heading:
            heading = top                         # (a device's name: letters and a number)
        out += [dict(t, where=f"page {page}", heading=heading) for t in tabs]
    return out


NOTE_GLYPHS = set("0123456789*\u2020\u2021\u00a7")   # a footnote mark: a digit, *, dagger, double dagger, section


def _pdf_runs(data):
    """{page: [(x, y, text, size, vertical, places)]} as land_text.placed_runs gives them, read here with two changes:
    a page or a line too long for a table is not read (the run maker's cost grows with a line's length squared), and a
    footnote mark set small and raised at the end of a word ("VCCINT" and a superscript 1) is left out, as "(1)" is
    (NOTE_MARK). None when pdfium can't read the file."""
    import ctypes
    import math
    from . import land_text as LT
    ox, oy = ctypes.c_double(), ctypes.c_double()
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw as raw
        doc = pdfium.PdfDocument(data)
    except Exception:                             # noqa: BLE001
        return None
    out = {}
    try:
        for i in range(min(len(doc), MAX_PDF_PAGES)):
            try:
                tp = doc[i].get_textpage()
                n = tp.count_chars()
                if n > MAX_PAGE_CHARS:
                    continue                      # no table page
                chars, line = [], 0
                for k in range(n):
                    c = tp.get_text_range(k, 1)
                    line = 0 if c in "\r\n" else line + 1
                    if line > MAX_LINE_CHARS:
                        raise ValueError("a line longer than a table row")
                    left, bottom, right, top = tp.get_charbox(k)
                    raw.FPDFText_GetCharOrigin(tp.raw, k, ctypes.byref(ox), ctypes.byref(oy))
                    ch = (c, left, bottom, right, top, raw.FPDFText_GetCharAngle(tp.raw, k),
                          raw.FPDFText_GetFontSize(tp.raw, k), oy.value)
                    if not all(math.isfinite(v) for v in ch[1:]):
                        raise ValueError("a glyph with no place")   # (its runs can't be made: the page is not read)
                    chars.append(ch)
                out[i + 1] = _runs(_drop_raised(chars))
            except Exception:                     # noqa: BLE001 -- a page that can't be read: none of its tables
                continue
    finally:
        doc.close()
    return out


def _runs(chars):
    """land_text._runs_of, the same runs at a cost that grows with a run's length, not its square (the run's median
    glyph height kept sorted as it grows); a run longer than MAX_RUN_CHARS refuses the page (no table cell is)."""
    import bisect
    runs, cur, tall, last = [], [], [], [None]

    def flush():
        txt = "".join(c[0] for c in cur).strip()
        if txt:
            boxes = [c for c in cur if not c[0].isspace()]
            vert = sum(1 for c in boxes if 0.785 < (c[5] % 3.1416) < 2.356) > len(boxes) / 2
            hgt = sorted((c[3] - c[1]) if vert else (c[4] - c[2]) for c in boxes)[len(boxes) // 2]
            x0, y0 = min(c[1] for c in boxes), min(c[2] for c in boxes)
            places = [((c[1] + c[3]) / 2, (c[2] + c[4]) / 2) for c in cur if not c[0].isspace()]
            words, w = [], None                   # its words' extents [(left, right, word)], for a run that heads
            for c in cur:                         # two columns (_split_heads)
                if c[0].isspace():
                    w = None
                elif w is None:
                    w = [c[1], c[3], c[0]]
                    words.append(w)
                else:
                    w[0], w[1], w[2] = min(w[0], c[1]), max(w[1], c[3]), w[2] + c[0]
            runs.append((x0, y0, txt, max(hgt / 0.7, 1.0), vert, places, [tuple(w) for w in words]))
        cur.clear()
        tall.clear()
        last[0] = None
    for ch in chars:
        c, l, b, r, t, a = ch
        if c in "\r\n":
            flush()
            continue
        p = last[0]
        if cur and not c.isspace() and p is not None:
            h = max(tall[len(tall) // 2], t - b, r - l, 1.0)
            if max(l - p[3], p[1] - r, b - p[4], p[2] - t) > 1.2 * h:
                flush()
        cur.append(ch)
        if len(cur) > MAX_RUN_CHARS:
            raise ValueError("a run of text longer than a table cell")
        if not c.isspace():
            bisect.insort(tall, max(t - b, r - l))
            last[0] = ch
    flush()
    return runs


def _drop_raised(chars):
    """Characters [(char, left, bottom, right, top, angle[, font size, baseline])] -> [(char, left, bottom, right,
    top, angle)] without the footnote marks set small and raised at the end of a word: NOTE_GLYPHS (and a comma
    between two of them: "1,2") right after a glyph of the word (a space between them allowed), each set under 0.8 of
    the word's font size with its baseline lifted by more than a quarter of it (by the glyph's box against the word's
    last glyph's, when the font size is not known), and nothing of the word after them (a space, a line's end or a
    wide gap next). A raised glyph with more of the word after it is kept (not a mark)."""
    out, ref, pend = [], None, []
    for ch in chars:
        c, left, bottom, right, top = ch[:5]
        if c in "\r\n":
            pend, ref = [], None
            out.append(ch[:6])
            continue
        if c.isspace():
            if pend:
                pend, ref = [], None              # the marks ended the word: left out
            out.append(ch[:6])
            continue
        h = ref[4] - ref[2] if ref is not None else 0
        last = pend[-1] if pend else ref
        size = ref[6] if ref is not None and len(ref) > 7 and len(ch) > 7 and ref[6] > 0 else None
        if ref is not None and left - last[3] > 1.2 * max(size or h, 1.0):
            pend, ref = [], None                  # a wide gap: the word ended (its marks left out)
        elif ref is not None and (c in NOTE_GLYPHS or c == "," and pend) and (
                size and ch[6] < 0.8 * size and ch[7] > ref[7] + 0.25 * size and left - last[3] < 0.5 * size or
                not size and h > 0 and top - bottom < 0.8 * h and bottom > ref[2] + 0.25 * h and
                left - last[3] < 0.5 * h):
            pend.append(ch)
            continue
        out += [p[:6] for p in pend]              # more of the word after them: no mark
        pend = []
        out.append(ch[:6])
        ref = ch
    return out


def _lines(segs):
    """Runs [(x0, x1, y, text, size[, words])] -> lines, top first: runs whose baselines are within a third of the
    text height of each other. A run's words' extents, when known, are kept by the run (line["words"])."""
    lines = []
    for seg in sorted(segs, key=lambda r: (-r[2], r[0])):
        x0, x1, y, t, s = seg[:5]
        if lines and abs(lines[-1]["y"] - y) <= max(1.0, 0.35 * max(s, lines[-1]["h"])):
            ln = lines[-1]
            ln["runs"].append((x0, x1, t))
            if s > ln["h"]:                       # the line's height and place: its tallest run's (a lone dash is
                ln["y"], ln["h"] = y, s           # short, and sits above the line's foot)
        else:
            ln = {"y": y, "h": s, "runs": [(x0, x1, t)]}
            lines.append(ln)
        if len(seg) > 5 and seg[5]:
            ln.setdefault("words", {})[(x0, x1, t)] = seg[5]
    for ln in lines:
        ln["runs"].sort()
    return lines


def _is_data(line):
    return any(re.fullmatch(r"\d{1,4}", w) or BALL.fullmatch(w) for _, _, t in line["runs"]
               for w in re.split(r"[\s,;]+", t.strip()) if w) and not _head_row([t for _, _, t in line["runs"]])


def _head_words(line, codes=()):
    """Does a PDF line hold a column's heading (a header's line, never a row's wrapped cell)? A code-shaped word alone
    (F100 over a column) counts only on a line of two runs or more, all of them headings or such words, or when it is
    the part's own package code (codes): another lone one (GCLK2) can be the top line of the first row's wrapped
    cell."""
    runs = [t for _, _, t in line["runs"]]
    word = lambda t: _head_cell(t, codes) or re.search(r"(?i)\b(?:number|orientation|function\(?s?\)?|name|bank|type|"
                                                r"optional|package|pins?|balls?|pads?|signals?|description|no\.)\b", t)
    code = lambda t: re.fullmatch(r"[A-Z]{1,4}\d{1,4}", t.strip())
    return any(word(t) for t in runs) or len(runs) >= 2 and all(word(t) or code(t) for t in runs)


def _pdf_page_tables(lines, codes=()):
    out, i = [], 0
    while i < len(lines):
        if not _is_data(lines[i]):
            i += 1
            continue
        head, j = [], i - 1                       # the header: the non-data line just above (no wide gap), and
        while j >= 0 and len(head) < 3 and not _is_data(lines[j]) and not CAPTION.match(_text_of(lines[j])) and \
                lines[j]["y"] - (head[-1] if head else lines[i])["y"] <= (1.6 if head else 3.2) * lines[j]["h"]:
            head.append(lines[j])                 # the lines stacked tight above it ("100-Pin" over "FBGA"), never
            j -= 1                                # a caption or a section heading
        top = head.pop(0) if len(head) >= 2 and not _head_words(head[0], codes) and _head_words(head[1], codes) \
            else None
        end = i + 1                               # the block: the lines down to a wide gap
        while end < len(lines) and lines[end]["y"] >= lines[end - 1]["y"] - 3.0 * lines[end]["h"]:
            end += 1
        cols = _columns(_split_heads(list(reversed(head)), lines[i:end]))
        if len(cols) < 2:
            i += 1
            continue
        spans = _spans(cols, lines[i:end] + ([top] if top else []))
        gaps = sorted(a["y"] - b["y"] for a, b in zip(lines[i:end], lines[i + 1:end]) if _is_data(a) and _is_data(b))
        pitch = gaps[len(gaps) // 2] if len(gaps) >= 2 else None
        rows, merged, k, last = [[c["label"] for c in cols]], {}, i, None
        if top:                                   # (a line the first row's wrapped cell starts on: never a header's)
            cells = _place(top["runs"], spans, 0.5 * top["h"], top.get("words"))
            rows.append(cells or [""] * len(cols))
            if cells is None:                     # (its text under no column: the row can't be read)
                merged[1] = set(range(len(cols)))
            last = "top"
        while k < end:
            ln = lines[k]
            cells = _place(ln["runs"], spans, 0.5 * ln["h"], ln.get("words"))
            if cells is None:
                break                             # a run under two columns or under none: another table or the text
            tight = k > i and lines[k - 1]["y"] - ln["y"] < (0.75 * pitch if pitch else 1.4 * ln["h"])
            data = _is_data(ln)
            open_ = [c for c, a in enumerate(rows[-1]) if a.endswith(",")] if len(rows) > 1 else []
            listed = [c for c in open_ if re.fullmatch(r"(?:[A-Z]{1,2}\d{1,2}\s*,\s*)+", rows[-1][c])]
            if last == "top" and data:            # the row whose top line came before: its wrapped columns merged
                _join(rows, merged, cells, top=True)
                last = "data"
            elif len(rows) > 1 and (tight and not data and last in ("data", "more") or
                                    data and open_ and all(c in open_ for c, b in enumerate(cells) if b) or
                                    data and any(cells[c] for c in listed)):   # a ball list broken after a comma:
                                                  # the rest of the row's line, a name beside it too (merged: refused)
                _join(rows, merged, cells)        # closer than the rows are to each other: more of the row above (a
                last = "more"                     # wrapped cell set at the top), or a ball list broken after a comma
            elif data and tight and last == "own":
                _join(rows, merged, cells, top=True)   # the line above, a row's pitch from the one before it and
                last = "data"                     # close to this one: the top of this row's wrapped cell (set at the
            else:                                 # bottom, Excel's way)
                rows.append(cells)
                last = "data" if data else "own"  # (a line of its own: a row with no ball, "Multiple | NC")
            k += 1
        above, a = [], j                          # the title: the lines just above the header, up to a wide gap
        while a >= 0 and len(above) < 3 and not (_is_data(lines[a]) and len(lines[a]["runs"]) > 2) and \
                lines[a]["y"] - lines[a + 1]["y"] <= 3.0 * lines[a]["h"]:   # (never another table's row)
            if a >= 1 and _is_data(lines[a - 1]) and \
                    lines[a - 1]["y"] - lines[a]["y"] < lines[a]["y"] - lines[a + 1]["y"]:
                break                             # nearer the table above: its caption, set under it
            above.insert(0, _text_of(lines[a]))
            a -= 1
        out.append({"title": " ".join(above), "rows": rows, "merged": merged, "wraps": True, "at": j + 1})
        i = max(k, i + 1)
    return out


def _split_heads(head, block):
    """Header lines whose run heads two columns of the rows below -> the lines with that run cut between them. Two
    headings set closer than a wide gap read as one run (Intel's "100-Pin FBGA 100-Pin MBGA"), while the balls under
    them stay apart: under the run, the block's data lines' runs fall in groups that no run joins, with two runs under
    it on a line in two lines or more. It is cut between its words where the words before the cut end before the right
    group starts and those after it start after the left group ends, each part a column's heading of its own
    (_head_cell), and left whole unless exactly one such cut does it (a heading over both columns is not cut)."""
    data = [ln for ln in block if _is_data(ln)]
    out = []
    for ln in head:
        runs = []
        for run in ln["runs"]:
            runs += _cut_head(run, (ln.get("words") or {}).get(run), data)
        out.append(dict(ln, runs=sorted(runs)) if len(runs) != len(ln["runs"]) else ln)
    return out


def _cut_head(run, words, data):
    """One header run -> its parts, one over each group of the rows' runs under it (_split_heads)."""
    import itertools
    x0, x1, _ = run
    if not words or not 2 <= len(words) <= 12:
        return [run]
    mine = lambda a, b: min(b, x1) - max(a, x0) > 0.5 * (b - a)    # a run mostly under it
    if sum(1 for ln in data if sum(1 for a, b, _ in ln["runs"] if mine(a, b)) >= 2) < 2:
        return [run]
    groups = []
    for a, b in sorted((a, b) for ln in data for a, b, _ in ln["runs"] if mine(a, b)):
        if groups and a <= groups[-1][1]:
            groups[-1][1] = max(groups[-1][1], b)
        else:
            groups.append([a, b])
    if not 2 <= len(groups) <= 4:
        return [run]
    at = [[k for k in range(1, len(words)) if words[k - 1][1] <= h[0] and words[k][0] >= g[1]]
          for g, h in zip(groups, groups[1:])]
    fits = []
    for cuts in itertools.product(*at):
        if list(cuts) != sorted(set(cuts)):
            continue
        parts = [words[a:b] for a, b in zip((0,) + cuts, cuts + (len(words),))]
        if all(_head_cell(" ".join(w[2] for w in p)) for p in parts):
            fits.append(parts)
    if len(fits) != 1:
        return [run]
    return [(p[0][0], p[-1][1], " ".join(w[2] for w in p)) for p in fits[0]]


def _join(rows, merged, cells, top=False):
    """A line read as part of the last row: after it, or (top) as its top, the row's text after it. The columns the
    wrapped text is in are noted (merged): pins_of takes no name, optional function or bank from two lines."""
    at = len(rows) - 1
    row = rows[at]
    rows[at] = [(a + " " + b).strip() if a and b else (a or b) for a, b in zip(row, cells)]   # the earlier line first
    merged.setdefault(at, set()).update(c for c, v in enumerate(row if top else cells) if v)


CAPTION = re.compile(r"(?i)^\s*(?:figure|fig\.|table|note|notes)\b|^\s*\d+(?:\.\d+)+\s")


def _text_of(line):
    return " ".join(t for _, _, t in line["runs"])


def _columns(head):
    """Header lines, top first -> columns [{x0, x1, label}] left to right. The lowest line's runs set the columns; a
    run above joins the column it lies over, or heads every column it spans, or starts a column of its own."""
    cols = []
    for ln in reversed(head):
        for x0, x1, t in ln["runs"]:
            over = [c for c in cols if min(x1, c["x1"]) - max(x0, c["x0"]) > 0.2 * min(x1 - x0, c["x1"] - c["x0"])]
            if not over:
                cols.append({"x0": x0, "x1": x1, "parts": [t]})
            else:
                for c in over:
                    c["parts"].insert(0, t)
                    if len(over) == 1:
                        c["x0"], c["x1"] = min(c["x0"], x0), max(c["x1"], x1)
    cols.sort(key=lambda c: c["x0"])
    for c in cols:
        c["label"] = " ".join(c["parts"])
    return cols


def _spans(cols, block):
    """The columns' extents: each header's own, widened by the runs below that lie under it and under no other header
    (a wide column's text set flush left under a centred heading), read down to the first line with a run under two."""
    spans = [[c["x0"], c["x1"]] for c in cols]
    for ln in block:
        hits = [[n for n, c in enumerate(cols) if min(x1, c["x1"]) > max(x0, c["x0"])] for x0, x1, _ in ln["runs"]]
        if any(len(h) > 1 for h in hits):
            break
        for (x0, x1, _), h in zip(ln["runs"], hits):
            if h:
                spans[h[0]] = [min(spans[h[0]][0], x0), max(spans[h[0]][1], x1)]
    return spans


def _place(runs, spans, tol, words=None):
    """A line's runs in the columns -> cells, or None when a run lies under two columns, or under none and not within
    tol of exactly one. A run of ball or pin numbers under two columns is cut where the next column starts (_cut_run;
    words: the runs' words' extents)."""
    cells = [""] * len(spans)
    for run in runs:
        x0, x1, t = run
        at = [n for n, (a, b) in enumerate(spans) if min(x1, b) > max(x0, a)] or \
            [n for n, (a, b) in enumerate(spans) if a - tol <= x1 and x0 <= b + tol]
        parts = [(at[0], t)] if len(at) == 1 else _cut_run((words or {}).get(run), spans, at)
        if not parts:
            return None
        for n, text in parts:
            cells[n] = (cells[n] + " " + text).strip()
    return cells


NUMBER_WORD = re.compile(r"(?:[A-Z]{1,2}\d{1,2}|\d{1,4})[,;]?")   # a ball or a pin number in a list


def _cut_run(words, spans, at):
    """A run of ball and pin numbers alone that lies under two columns side by side (a long list set up to the next
    column, read as one run with its first ball: "10, 26, 47, ..., 135 A1, A16, B2,") -> [(column, its text)]: cut
    before the first word set at the next column's start, the word before it ending before that start. None when it
    can't be cut so (a name, or a word across the start)."""
    if not words or len(at) < 2 or at != list(range(at[0], at[-1] + 1)) or \
            not all(NUMBER_WORD.fullmatch(w[2]) for w in words):
        return None
    out, k = [], 0
    for n, m in zip(at, at[1:]):
        start = spans[m][0]
        j = next((i for i in range(k, len(words)) if words[i][0] >= start - 0.5), None)
        if j is None or j == k or words[j - 1][1] > start:
            return None
        out.append((n, " ".join(w[2] for w in words[k:j])))
        k = j
    return out + [(at[-1], " ".join(w[2] for w in words[k:]))]


# ---------------------------------------------------------------- the device, the package column, the pins
def device_of(part, code):
    """The device an MPN names before its package code, its speed grade after a dash left out: EPM240 of
    EPM240F100C5N (F100), ICE40HX8K of ICE40HX8K-BG121, M2GL090T of M2GL090T-FG484, XC7A35T of XC7A35T-1CSG324C.
    None when the code is not in it."""
    mpn, c = str(part or "").upper(), str(code or "").upper()
    m = re.search(r"(?<=[A-Z0-9_\-/ ])" + re.escape(c), mpn) if c else None
    if not m:
        return None
    head = re.sub(r"[-_ /]+\d{0,2}[A-Z]?$", "", mpn[:m.start()]) if re.search(r"[-_ /]\d{0,2}[A-Z]?$", mpn[:m.start()]) \
        else mpn[:m.start()]
    key = re.sub(r"[^A-Z0-9]", "", head)
    return key or None


def names_device(texts, device, codes=()):
    """Do the texts name the device: one to three words in a row that read as it (iCE40 HX8K, "EPM240 / EPM240G"), a
    document's own words between them skipped ("iCE40 Pinout HX8K"). A letter after it only with the package code
    (Xilinx's "xc7a35tcsg324"), or beside the device named bare: EPM240Z, EPM240G or M2GL090TS alone is another device's
    file. Never another number (EPM2400 is not EPM240)."""
    if not device or len(device) < 4:
        return False
    for words in _word_lists(texts):
        for i in range(len(words)):
            joined = ""
            for w in words[i:i + 3]:
                joined += w
                if joined.startswith(device):
                    rest = joined[len(device):]
                    if not rest or any(rest.startswith(c) for c in codes or ()):
                        return True
                if not device.startswith(joined):
                    break
    return False


def _word_lists(texts):
    return [[w for w in re.findall(r"[A-Z0-9]+", str(t or "").upper()) if w not in DOC_WORDS] for t in texts]


def _names_other(texts, device):
    """Do the texts name another device of the device's family: one to three words in a row that begin as the device
    does (three characters or more, a letter among them) and part from it at a digit, both there with a digit or the
    device ended (EPM570 or EPM2400 of EPM240, ICE40HX4K of ICE40HX8K, M2GL150T of M2GL090T, XC7A100T of XC7A35T)."""
    for words in _word_lists(texts):
        for i in range(len(words)):
            joined = ""
            for w in words[i:i + 3]:
                if len(joined) >= len(device) and w.isdigit():
                    break                         # the device's name ended: a count after it ("EPM240 Device, 100-Pin")
                joined += w
                n = next((k for k, (a, b) in enumerate(zip(joined, device)) if a != b), min(len(joined), len(device)))
                if n >= 3 and re.search(r"[A-Z]", device[:n]) and n < len(joined) and joined[n].isdigit() and \
                        (n == len(device) or device[n].isdigit()):
                    return True
                if not device.startswith(joined):
                    break
    return False


def _names_variant(texts, device, codes=()):
    """Do the texts name another device beside this one -> that word, or None. Another device: the device with
    letters after it (EPM240Z, M2GL090TS), or a word of letters and digits with the device's last number in it
    under other letters (5M240Z or 5M240ZM100 of EPM240; EPM240Z or 5M240Z of EPM240G; M2S090T of M2GL090T). Never
    a part of the device's own name (HX8K of ICE40HX8K, EPM240 of EPM240G), the device with a package code after it
    (EPM240F100, EPM240T100: a code's letters as many as the part's own code has), a package code or a ball (F256,
    C8), nor a device listed with this one ("EPM240 / EPM240G", "EPM240, EPM240G and EPM240Z": one pin-out for
    all)."""
    last = re.findall(r"\d+", device)
    if not last:
        return None
    num = last[-1]
    shapes = {len(re.sub(r"\d+$", "", c)) for c in codes or () if re.sub(r"\d+$", "", c)}
    coded = lambda rest: any(rest.startswith(c) for c in codes or ()) or any(
        re.match(r"[A-Z]{%d}\d{2,4}(?![0-9])" % k, rest) for k in shapes)
    for t in texts:
        u = str(t or "").upper()
        for m in re.finditer(r"(?<![A-Z0-9])([0-9A-Z]+)", u):
            w = m.group(1)
            if w == device or len(w) < 4 or w in device or re.fullmatch(r"[A-Z]{1,5}\d{1,4}", w) or \
                    w in (codes or ()):
                continue
            if w.startswith(device):
                rest = w[len(device):]
                if not rest[0].isalpha() or coded(rest):
                    continue                      # (a number after it: _names_other's; a package code: its own)
            elif not any(n.group() == num and re.search(r"[A-Z]", w[:n.start()])
                         for n in re.finditer(r"\d+", w)):
                continue
            if _listed(u, w, device, coded):
                continue
            return w
    return None


LIST_SEP = r"\s*(?:[/,&]|\bAND\b|\bOR\b)\s*"


def _listed(u, w, device, coded):
    """Are the word w and the device named in one list in the text u ("EPM240 / EPM240G", "EPM240, EPM240G and
    EPM240Z"): their words with list marks alone between them, the device's bare or with a package code after it."""
    for m in re.finditer(r"[0-9A-Z]+(?:" + LIST_SEP + r"[0-9A-Z]+)+", u):
        words = re.split(LIST_SEP, m.group())
        if w in words and any(x == device or x.startswith(device) and coded(x[len(device):]) for x in words):
            return True
    return False


def _tail_other(where, device):
    """A sheet named for another density of the device's family: the shape of the device's own end (HX4K beside
    ICE40HX8K: letters where its letters are, digits where its digits are), another name."""
    name = _sheet_name(where)
    if not 3 <= len(name) < len(device) or not re.search(r"\d", name) or not re.search(r"[A-Z]", name):
        return False
    tail = device[-len(name):]
    return name != tail and re.sub(r"\d", "9", name) == re.sub(r"\d", "9", tail)


def _other_package(texts, codes, count, grid=None):
    """Do the texts name another package of as many balls (FCV484 beside FG484, WB9 beside FB9): a word of letters and
    the count, never a ball of the read's grid (C9)."""
    if not count:
        return False
    mine, balls = {re.sub(r"\d+$", "", c) for c in codes}, {str(b).upper() for b in grid or ()}
    for words in _word_lists(texts):
        for w in words:
            m = re.fullmatch(r"([A-Z]{1,5})(\d{1,4})", w)
            if m and int(m.group(2)) == int(count) and m.group(1) not in mine and w not in balls:
                return True
    return False


def names_code(texts, device, codes):
    """Do the texts name the package code, as a word of its own (BG121, "100-Pin FBGA" never) or right after the
    device's name (Xilinx's "xc7a35tcsg324")?"""
    for t in texts:
        for w in re.findall(r"[A-Z0-9]+", str(t or "").upper()):
            for c in codes:
                at = w.find(c)
                if at >= 0 and not w[at + len(c):][:1].isdigit() and (at == 0 or w[:at].endswith(device)):
                    return True
    return False


def _tail_named(where, device):
    """A sheet named for the device's density alone ("HX8K" of ICE40HX8K): the end of the device's name, letters and
    digits both, 4 characters or more."""
    name = _sheet_name(where)
    return len(name) >= 4 and name != device and device.endswith(name) and bool(re.search(r"\d", name)) and \
        bool(re.search(r"[A-Z]", name))


def _sheet_name(where):
    """A workbook sheet's name, its letters and digits alone ("" for a PDF's page or a text file)."""
    m = re.match(r"sheet\s+(.*)$", str(where or ""), re.I | re.S)
    return re.sub(r"[^A-Z0-9]", "", m.group(1).upper()) if m else ""


def _kind_letters(text):
    return re.sub(r"[^A-Z]", "", text.upper())


def package_column(header, codes, count, file_named_code):
    """Which column of a header row is the package's -> (index, why) or (None, why). By its code (BG121), else by its pin
    count and kind (F100 -> "100-Pin FBGA": the code's letters, the first one first, in the kind's letters: F in
    FBGA or FineLine BGA, M in MBGA or Micro FineLine BGA), else a generic "Pin" / "Ball" column when the file names the
    package code itself (a file of one package). Two columns that fit: None."""
    codes = [c.upper() for c in codes or () if c]
    by_code = [i for i, h in enumerate(header) if h and any(
        re.search(r"(?<![A-Z0-9])" + re.escape(c) + r"(?![0-9])", h.upper().replace(" ", "")) or
        re.search(r"(?<![A-Z0-9])" + re.escape(c) + r"(?![0-9])", h.upper()) for c in codes)]
    if len(by_code) == 1:
        return by_code[0], f"column {header[by_code[0]]!r}"
    if len(by_code) > 1:
        return None, f"columns {[header[i] for i in by_code]} all name the package"
    found = []
    for i, h in enumerate(header):
        m = COUNT_KIND.search(h or "")
        if not m or count is None or int(m.group(1)) != int(count):
            continue
        kind_ = _kind_letters(m.group(2))
        for c in codes:
            letters = re.sub(r"\d+$", "", c)
            if letters and kind_.startswith(letters[0]) and _subseq(letters, kind_):
                found.append(i)
                break
    if len(found) == 1:
        return found[0], f"column {header[found[0]]!r} (the code {codes[0] if codes else ''}: its count and kind)"
    if len(found) > 1:
        return None, f"columns {[header[i] for i in found]} all fit the package's count and kind"
    generic = [i for i, h in enumerate(header) if h and GENERIC_BALL_HDR.match(h)]
    if len(generic) == 1 and file_named_code:
        return generic[0], f"column {header[generic[0]]!r} (the file names the package)"
    return None, "no column of this package"


def _head_cell(cell, codes=(), count=None):
    """Is the cell a column's heading: a pin name's, a bank's, a ball number's, an optional function's, a pin type's,
    a package's (by its code or its count and kind)?"""
    c = str(cell or "").strip()
    if not c or len(c) > 60:
        return False
    return bool(NAME_HDR.search(c) or BANK_HDR.match(c) or GENERIC_BALL_HDR.match(c) or TYPE_HDR.match(c) or
                OPTIONAL_HDR.search(c) and re.search(r"function|name", c, re.I) or
                re.match(r"\s*(?:pad|pin|ball)\s*(?:number|no\.?|#)", c, re.I) or
                re.match(r"\s*\d{1,4}\s*-?\s*(?:pin|ball|lead)s?\b", c, re.I) or
                any(re.fullmatch(re.escape(k) + r"(?:\s*\(\d\))?", c.upper()) for k in codes))


def _head_row(row, codes=(), count=None):
    """Is the row a header: two of its cells or more head columns?"""
    return sum(_head_cell(c, codes, count) for c in row) >= 2


OTHER_HEAD = re.compile(r"(?i)\b(?:type|direction|dir\.|description|bank|optional|function\(?s?\)?|name|"
                        r"differential|polarity)\b")


def _two_headings(header, pkg, name, opt, bank):
    """A header cell of the columns read that holds a second column's heading -> its text, or None: a name's,
    optional function's or bank's with a package's ("Optional Function(s) 100-Pin TQFP"), a code-shaped word
    (GCLK2: a wrapped cell's top line) or another role's word ("PIN NAME TYPE"); the package's with another role's
    words before it. Columns set closer than a run's gap are read as one."""
    for c, role in ((name, "name"), (opt, "optional"), (bank, "bank"), (pkg, "package")):
        h = header[c] if c is not None and c < len(header) else ""
        if not h:
            continue
        if role == "package":
            m = COUNT_KIND.search(h)
            if m and OTHER_HEAD.search(h[:m.start()]):
                return h
            continue
        if COUNT_KIND.search(h) or re.search(r"\b[A-Z]{1,5}\d{1,4}\b", h):
            return h
        words = {w.lower().rstrip(".") for w in re.findall(r"[A-Za-z]+\.?", h)}
        other = {"name": {"type", "direction", "dir", "description", "bank", "optional", "differential",
                          "polarity"},
                 "optional": {"type", "direction", "dir", "description", "bank", "name", "differential", "polarity"},
                 "bank": {"type", "direction", "dir", "description", "name", "function", "functions", "optional",
                          "pin", "ball", "pad", "signal"}}[role]
        if words & other:
            return h
    return None


def _subseq(short, word):
    it = iter(word)
    return all(c in it for c in short)


def _roles(header, pkg, lower=None):
    """The name, optional-function and bank columns of a header (pkg: the package column, never one of them). lower: a
    two-row header's lower row, whose own label decides what a column is not (a bank's under a heading above it)."""
    name = [i for i, h in enumerate(header) if i != pkg and h and NAME_HDR.search(h) and not OPTIONAL_HDR.search(h)
            and not (lower and i < len(lower) and (BANK_HDR.search(lower[i]) or OPTIONAL_HDR.search(lower[i]) or
                                                     GENERIC_BALL_HDR.match(lower[i]) or TYPE_HDR.match(lower[i])))]
    if len(name) > 1:                             # "Pin Name" beside "Function" (a description): the one called a name
        name = [i for i in name if re.search(r"name", header[i], re.I)] or name
    opt = [i for i, h in enumerate(header) if i != pkg and h and OPTIONAL_HDR.search(h) and re.search(r"function|name", h, re.I)]
    bank = [i for i, h in enumerate(header) if i != pkg and h and BANK_HDR.match(h)]
    return (name[0] if len(name) == 1 else None), (opt[0] if len(opt) == 1 else None), (bank[0] if len(bank) == 1 else None)


def _header_at(rows, codes, count, file_named_code, spaced=False):
    """The header row of a table: the first of its first 40 rows with a name column and the package's column ->
    (row index, package column, name, optional, bank, why) or None. A header over two rows (a group heading above the
    package names) is read as the two rows' cells joined, never in a space-aligned table (spaced: its cells are its
    words in order, not under each other)."""
    clash = None
    for r in range(min(len(rows), 40)):
        two = r and not spaced and sum(bool(c) for c in rows[r - 1]) >= 2 and \
            not any(_balls(c) for c in rows[r] if c)    # (a title above the header is one cell; a row with a ball is
                                                  # no header's lower line)
        for header in ([rows[r]] + ([[f"{a} {b}".strip() for a, b in zip(rows[r - 1], rows[r])]] if two else [])):
            pkg, why = package_column(header, codes, count, file_named_code)
            if pkg is None:
                if why.startswith("columns ") and _roles(header, -1)[0] is not None:
                    clash = clash or why          # a header whose package columns are two: said, never chosen from
                continue
            name, opt, bank = _roles(header, pkg, rows[r] if header is not rows[r] else None)
            if name is not None:
                return clash or (r, pkg, name, opt, bank, why)   # (never a header below one with two such columns)
    return clash


def _balls(cell):
    """A package cell -> its balls ([] for a pad not bonded in this package), or None when it holds anything else."""
    cell = _name(cell)
    if EMPTY.match(cell):
        return []
    parts = [_ball_key(p) for p in re.split(r"[\s,;]+", cell.upper()) if p]      # (A01 is ball A1)
    return parts if all(BALL.fullmatch(p) and FA.ball_index(p) is not None for p in parts) else None


def _name(cell):
    """A cell's text without the footnote marks it ends with."""
    text = re.sub(r"\s+", " ", cell or "").rstrip()
    cut = end = None                                  # the marks read last run from `cut` to `end`
    for m in NOTE_MARK.finditer(text):
        if m.start() != end:
            cut = None
        if cut is None and (m[1] or not m[2]):        # the first one is set apart from the name
            cut = m.start()
        end = m.end()
    return (text[:cut] if cut is not None and end == len(text) else text).strip()


SPACED_NAME = re.compile(r"[^\s()]+(?:\s+\([^()]+\))*")       # a name: one word, other names in brackets after it
NC_WORDS = re.compile(r"(?i)no\s+connect(?:ion)?|do\s+not\s+(?:use|connect)|not\s+connected")   # a name of words
SPACED_BANK = re.compile(r"(?i)(?:i/?o\s*)?bank\s*\d+[A-Z]?")        # a bank of words: "Bank 1", "I/O Bank 3A"
BALL_LIST = re.compile(r"(?i)[A-Z]{1,2}\d{1,2}(?:\s*[,;]\s*[A-Z]{1,2}\d{1,2})*\s*[,;]?")   # balls, a comma between


class _Refused(Exception):
    """A table of the device's, with a pin-name column and this package's column, that can't be read whole: the file
    gives no pins (another of its tables is never read in its place)."""


LONE_NOTE = re.compile(r"\s*(?:" + _MARK + r"|notes?\s*:?\s*\d{0,2}\s*:?)\s*", re.I)   # the whole line: a mark, "Notes:"


def pins_of(table, codes, count, file_named_code):
    """One table -> ([(ball, name, optional, bank)], why), or (None, why) when it has no header with a pin-name column
    and this package's column, or no ball in that column. Raises _Refused when it has them but a row can't be read:
    a cell that is not a list of balls, a ball with no name or given twice, a name, optional function or bank that a
    PDF wraps over two lines (joined: merged; or left on a line of its own next to the row: no ball in it, nothing
    but that column's text), a row's text across two of a space-aligned header's columns, two columns of this
    package."""
    rows = table["rows"]
    h = _header_at(rows, codes, count, file_named_code, spaced=table.get("spans") is not None)
    if h is None:
        return None, "no header with a pin-name column and this package's column"
    if isinstance(h, str):
        raise _Refused(h)
    r, pkg, name, opt, bank, why = h
    both = _two_headings(rows[r], pkg, name, opt, bank)
    if both:                                      # two columns set close run together (or a wrapped cell read in)
        raise _Refused(f"{why}: its header cell {both!r} holds two columns' headings")
    if table.get("spans") is not None:            # a space-aligned table: its rows cut at the header's columns
        rows = _recut(table["spans"], rows, r)
        if rows is None:
            raise _Refused(f"{why}: a row's cell lies across two of the header's columns")
    head = [_norm(c) for c in rows[r]]
    body = []
    for at, row in enumerate(rows[r + 1:], r + 1):
        if not any(row):
            continue
        if _head_row(row, codes, count):          # another header below: the same one again (a table carried on), or
            if [_norm(c) for c in row] != head:   # another table's, whose columns are not this one's
                raise _Refused(f"{why}: row {at + 1} is another table's header ({' | '.join(c for c in row if c)[:80]})"
                               ": two tables in one")
            continue
        if len(row) > pkg:
            body.append((at, row))
    balls_at = {}
    for at, row in body:
        balls = _balls(row[pkg])
        if balls is None and any(BALL.fullmatch(x) for x in re.split(r"[\s,;]+", str(row[pkg]).upper()) if x):
            raise _Refused(f"{why}: the cell {row[pkg]!r} is not a list of balls")
        balls_at[at] = balls or []
    if table.get("wraps"):                        # a PDF: a cell's other line not joined to its row
        _lone_lines(body, balls_at, pkg, {name: "name", opt: "optional function", bank: "bank"}, why)
    out, seen, merged = [], {}, table.get("merged") or {}
    for at, row in body:
        balls = balls_at[at]
        if not balls:
            continue                              # another table's line on the page, a note, a pad not bonded here
        nm = _name(row[name] if name < len(row) else "")
        if not nm or len(nm) > 40 or not nm.isprintable() or not re.search(r"[A-Za-z]", nm) or MARK_LEFT.search(nm) \
                or isinstance(row[name], Marked) or LONE_NUMBER.search(nm):
            raise _Refused(f"{why}: ball {balls[0]} has no usable name ({nm[:30]!r})")
        wrapped = {name, opt, bank} & set(merged.get(at, ()))
        if wrapped:                               # a PDF line read as part of this row: a name is never wrapped
            c = name if name in wrapped else opt if opt in wrapped else bank
            what = {name: "name", opt: "optional function", bank: "bank"}[c]
            raise _Refused(f"{why}: the {what} of ball {balls[0]} runs over two lines ({row[c][:30]!r})")
        if not SPACED_NAME.fullmatch(nm) and not NC_WORDS.fullmatch(re.sub(r"\s*\([^()]*\)", "", nm)):
            raise _Refused(f"{why}: ball {balls[0]}'s name {nm[:30]!r} is two words (a column set close to the names "
                           "runs into them)")
        if len(balls) > 1 and not BALL_LIST.fullmatch(_name(row[pkg])):
            raise _Refused(f"{why}: the cell {row[pkg][:30]!r} holds balls with no comma between them (two packages' "
                           "columns run together)")
        o = _name(row[opt]) if opt is not None and opt < len(row) else ""
        b = _name(row[bank]) if bank is not None and bank < len(row) else ""
        if MARK_LEFT.search(f"{o} {b}") or LONE_NUMBER.search(o) or any(
                isinstance(row[c], Marked) for c in (opt, bank) if c is not None and c < len(row)):
            raise _Refused(f"{why}: ball {balls[0]}'s optional function or bank holds a note's mark ({o or b!r})")
        if re.search(r"[^\s,;/]\s+[^\s,;/]", o) or re.search(r"\s", b) and not SPACED_BANK.fullmatch(b):
            raise _Refused(f"{why}: ball {balls[0]}'s optional function or bank is two words ({o if o else b!r}: a "
                           "column set close to it runs into it)")
        o, b = ("" if EMPTY.match(o) else o), ("" if EMPTY.match(b) else b)   # "—": none
        for ball in balls:
            if ball in seen:
                raise _Refused(f"{why}: ball {ball} is given twice ({seen[ball]!r} and {nm!r})")
            seen[ball] = nm
            out.append((ball, nm, o, b))
    return (out, why) if out else (None, f"{why}: no balls in it")


def _norm(cell):
    return re.sub(r"\s+", " ", str(cell or "")).strip().upper()


def _lone_lines(body, balls_at, pkg, roles, why):
    """A PDF table's line with no ball, next to a ball's row, that holds text in the name, optional-function or bank
    column, nothing in the package's column and nothing in a column whose every cell is a short word (a pad's number,
    another package's ball, its type): the other line of a cell the row wraps (set at the top of the row or at its
    bottom), never a row of its own (a pad not bonded in this package fills its number). Raises _Refused. A line that
    is nothing but a note's mark is passed over."""
    roles = {c: w for c, w in roles.items() if c is not None}
    width = max((len(row) for _, row in body), default=0)
    shown = [row for at, row in body if balls_at[at]]
    token = {c for c in range(width) if c not in roles and c != pkg and
             sum(bool(row[c]) for row in shown if c < len(row)) >= max(1, len(shown) // 2) and
             all(re.fullmatch(r"[\w./+#-]{1,8}", row[c]) for row in shown if c < len(row) and row[c])}
    for k, (at, row) in enumerate(body):
        filled = {c for c, v in enumerate(row) if v}
        if balls_at[at] or not filled & set(roles) or row[pkg] or filled & token or \
                LONE_NOTE.fullmatch(" ".join(c for c in row if c)):
            continue
        near = [balls_at[b][0] for b, _ in body[max(0, k - 1):k + 2] if balls_at[b]]
        if near:
            c = min(filled & set(roles))
            raise _Refused(f"{why}: a line next to ball {near[0]}'s row has text in its {roles[c]} column and no ball "
                           f"({row[c][:30]!r}): one cell over two lines")


def _recut(spans, rows, r):
    """A space-aligned table's rows below its header (row r) cut at the header's columns (where its cells start): a
    name as wide as its column leaves one space before the next ("IO_L24N_T3_RS0_FCS_B_14 0" is two cells) -> rows,
    or None when a row with a ball in it has a cell across a column's start with no space there, or two cells in one
    column. A row with no ball in it that can't be cut (a note under the table) is left empty."""
    starts = [a for a, _, _ in spans[r]]
    out = [list(x) for x in rows[:r + 1]]
    for k in range(r + 1, len(spans)):
        cut = _cut(spans[k], starts)
        if cut is None:
            if any(BALL.fullmatch(w) for w in re.split(r"[\s,;]+", " ".join(c for _, _, c in spans[k]).upper()) if w):
                return None
            cut = [""] * len(starts)
        out.append(cut)
    return out


def _cut(cells, starts):
    row, todo = [""] * len(starts), list(cells)
    while todo:
        a, b, t = todo.pop(0)
        col = max((j for j, s0 in enumerate(starts) if s0 <= a + 1), default=None)
        if col is None:
            return None
        nxt = starts[col + 1] if col + 1 < len(starts) else None
        if nxt is not None and b > nxt:           # it runs into the next column: cut there, at a space
            p = nxt - a
            if not 0 < p < len(t) or t[p - 1] != " ":
                return None
            todo.insert(0, (nxt, b, t[p:]))
            t = t[:p - 1]
        if row[col]:
            return None
        row[col] = t
    return row


BANK_NUMBER = re.compile(r"(?i)(?:i/?o\s*)?(?:bank\s*|b(?=\d))?(\d+[A-Z]?)")   # a bank's number in its cell


def named(pins):
    """[(ball, name, optional, bank)] -> [(ball, pin name)]: the file's names, but a generic I/O name the file gives
    many balls (IO) as the KiCad library writes it, IO<bank>_<ball>[/<optional function>]: one name per pin."""
    many = {n.upper() for n in {p[1] for p in pins} if GENERIC_IO.match(n) and sum(p[1] == n for p in pins) > 1}
    out = []
    for ball, n, opt, bank in pins:
        if n.upper() in many:
            if not bank:                          # (a bank given on a group's first row only, or none at all)
                raise NotThisFile(f"ball {ball} is a general I/O pin whose bank the file does not give")
            m, b = BANK_NUMBER.fullmatch(bank.strip()), bank.strip()   # its number: B1, Bank 1, I/O Bank 3A, 1A,
            if m:                                 # 14; else a bank named in one word (Bottom, BL) as it is
                b = m.group(1).upper()
            elif not re.fullmatch(r"[A-Za-z0-9]+", b) or re.fullmatch(r"(?i)bank|b|io", b):
                raise NotThisFile(f"ball {ball} is a general I/O pin whose bank {bank[:30]!r} is no bank's name")
            n = f"IO{b}_{ball}" + (f"/{opt}" if opt and not EMPTY.match(opt) else "")
        out.append((ball, n))
    return out


SUPPLY_WORDS = ("VCC", "VDD", "VSS", "GND")           # a datasheet's VCC for a file's VCCINT, its GND for GNDIO


def clashes(own, pins):
    """The first ball the datasheet's own read names otherwise than the pin-out file -> (ball, the read's name, the
    file's name), or None. own: the read's [(num, name)] (a number that is no ball is passed over); pins: read()'s.
    A ball the file does not give is a clash. Names agree when every word of the read's is the file's: the file's
    I/O name in KiCad's form (IO1_B3/GCLK0) stands for the read's plain one (IO/GCLK0, I/O, or GCLK0 alone), a word may
    lack the file's trailing number (VCCIO for VCCIO1), and a supply word may be the start of the file's (GND for
    GNDIO)."""
    by = {_ball_key(p["num"]): str(p["name"]) for p in pins}
    for num, name in own:
        ball = _ball_key(num)
        if not BALL.fullmatch(ball) or FA.ball_index(ball) is None or not str(name or "").strip():
            continue
        f = by.get(ball)
        if f is None or re.search(r"\s", f) and not NC_WORDS.fullmatch(f) or \
                not _agrees(_name_words(str(name), ball), _name_words(f, ball)):
            return ball, str(name), f if f is not None else "not in it"
    return None


def _ball_key(b):
    return re.sub(r"^([A-Z]{1,2})0+(?=\d)", r"\1", str(b or "").strip().upper())


def _name_words(name, ball):
    """A pin name -> its words, upper case: an active-low name written one way (X#: ~{X}, X#, nX, Xn, /X, X*), an I/O
    pin's KiCad name (IO1_B3) as IO."""
    t = re.sub(r"~\{([^}]*)\}", r"\1#", str(name or ""))          # a bar over a name
    t = re.sub(r"^/([A-Za-z][A-Za-z0-9_]*)", r"\1#", t.strip())   # a slash before it, the name's first word
    t = re.sub(r"\bI/O\b", "IO", t, flags=re.I)
    words = set()
    for w in re.split(r"[/,;\s]+", t):
        low = re.fullmatch(r"n([A-Z][A-Z0-9_]*)|([A-Z][A-Z0-9_]*[A-Z0-9_])n|([A-Za-z][A-Za-z0-9_]*)\*", w)
        if low:
            w = next(g for g in low.groups() if g) + "#"
        w = re.sub(r"[^A-Z0-9_#]", "", w.upper())
        if not w:
            continue
        words.add("IO" if re.fullmatch(rf"IO\d*[A-Z]?(?:_{ball})?|IO\d*[A-Z]?_[A-Z]{{1,2}}\d{{1,2}}", w) else w)
    return words


def _agrees(read, file):
    """Do the datasheet read's name words agree with the file's: each is one of the file's, or the file's with a
    number after it where the read's word ends in a letter (VCCIO for VCCIO1, never CLK1 for CLK10), or a supply word
    the file's starts with (GND for GNDIO). A file's word that is a number alone never agrees (another column's)."""
    want, have = read - {"IO"}, file - {"IO"}
    if any(h.isdigit() for h in have):
        return False
    if not want:                                      # the read says only "IO": the file's must be an I/O pin too
        return "IO" in file
    for w in want:
        if w in have or not w[-1:].isdigit() and any(re.fullmatch(re.escape(w) + r"\d+", h) for h in have) or \
                w in SUPPLY_WORDS and any(h.startswith(w) for h in have):
            continue
        return False
    return True


def read(data, part, codes, count=None, grid=None):
    """A downloaded pin-out file -> {"pins": [{"num", "name"}], "where", "column", "device"} for the part, or raises
    NotThisFile. codes: the MPN's package code forms (outline_docs.mpn_package_codes), the first the device's split;
    count: the package's ball count; grid: the balls the read's footprint has ([name], FA.bga_balls), or None when
    the read gave no grid. Only the tables whose own heading names the device are read (_ours: their title, their
    PDF page's heading, their sheet's name), and all of them together must give one pin a ball: what a file's notes,
    its name or the link to it say is not enough (a migration note in another density's file, a workbook of several
    densities whose sheet for this one doesn't read). A generic "Pin" or "Ball" column is this package's only when
    the table's own heading names the package code and no other package of as many balls."""
    codes = [str(c).upper() for c in codes or () if c]
    if not codes:
        raise NotThisFile("the part number has no package code to find its column by")
    device = next((d for d in (device_of(part, c) for c in codes) if d), None)
    if not device:
        raise NotThisFile(f"no device name before the package code in {part}")
    tabs = tables(data, codes=codes)
    if not tabs:
        raise NotThisFile("not a spreadsheet, text table or PDF table that could be read")
    found, why = [], []
    for t in tabs:
        where, texts = t.get("where", "table"), _heading_texts(t)
        mine = _ours(t, device, codes)
        if mine is not True:
            why.append(f"{where}: {mine}")
            continue
        own_code = names_code(texts, device, codes) and not _other_package(texts, codes, count, grid)
        try:
            got, w = pins_of(t, codes, count, own_code)
        except _Refused as e:                     # one of the device's own tables can't be read: nothing is
            raise NotThisFile(f"{where}: {e}") from None   # taken from the rest
        if got:
            found.append((t, got, w))
        else:
            why.append(f"{where}: {w}")
    if not found:
        raise NotThisFile("; ".join(dict.fromkeys(why[:6])) or "no table")
    pins, clash = _union([got for _, got, _ in found])
    if clash:
        raise NotThisFile(f"balls {clash[:6]} are in two of its tables under different names")
    balls = [p[0] for p in pins]
    if grid is not None:
        miss, extra = sorted(set(grid) - set(balls)), sorted(set(balls) - set(grid))
        if miss or extra:
            raise NotThisFile(f"its balls are not the footprint's: missing {miss[:6]}, not on it {extra[:6]}")
    elif count is not None and len(balls) != int(count):
        raise NotThisFile(f"{len(balls)} balls, the package has {count}")
    return {"pins": [{"num": b, "name": n} for b, n in named(pins)], "device": device,
            "where": ", ".join(dict.fromkeys(t.get("where", "") for t, _, _ in found)),
            "column": "; ".join(dict.fromkeys(w for _, _, w in found))}


def _heading_texts(table):
    return [table.get("title", ""), table.get("heading", ""), table.get("where", "")]


def _ours(table, device, codes):
    """Is a table the device's own -> True, or why not. Its heading (title, page heading, sheet name) names the device
    (names_device), or its sheet is named for the device's density alone (_tail_named), and names no other device of
    the family (a file of two densities' pins is not read: which rows are whose is not said)."""
    texts, where = _heading_texts(table), table.get("where", "")
    if not (names_device(texts, device, codes) or _tail_named(where, device)):
        return f"its heading does not name {device}"
    if _names_other(texts, device) or _tail_other(where, device):
        return f"its heading names another device of the family beside {device}"
    other = _names_variant(texts, device, codes)
    if other:
        return f"its heading names {other} beside {device}"
    return True


def _union(groups):
    """Several tables' pins [(ball, name, optional, bank)] -> (one list, the balls two tables give different pins). A
    ball in two tables (Altera's dedicated pins list the clock and JTAG pins again) is one pin when the names agree,
    or one table's row is a general I/O whose optional function the other names ("IO" + "GCLK0" beside "IO/GCLK0" or
    "GCLK0"): the I/O row, with its bank, is kept."""
    out, at, clash = [], {}, []
    for got in groups:
        for p in got:
            if p[0] not in at:
                at[p[0]] = len(out)
                out.append(p)
                continue
            q = out[at[p[0]]]
            keep = _same_pin(q, p)
            if keep is None:
                clash.append(p[0])
            else:
                out[at[p[0]]] = keep
    return out, sorted(set(clash))


def _same_pin(a, b):
    """Two rows for one ball -> the row to keep, or None when they are not the same pin."""
    na, nb = a[1].upper(), b[1].upper()
    if na == nb:
        if a[3] and b[3] and a[3].upper() != b[3].upper() or a[2] and b[2] and a[2].upper() != b[2].upper():
            return None                           # one name in two banks, or with two optional functions
        return (a[0], a[1], a[2] or b[2], a[3] or b[3])   # what each table says of it, together
    for x, y in ((a, b), (b, a)):
        if GENERIC_IO.match(x[1]) and x[2] and not EMPTY.match(x[2]) and \
                y[1].upper() in (x[2].upper(), f"{x[1]}/{x[2]}".upper()):
            if x[3] and y[3] and x[3].upper() != y[3].upper():
                return None
            return (x[0], x[1], x[2], x[3] or y[3])
    return None


# ---------------------------------------------------------------- the symbol's pin kinds, and where the file is linked
GROUND = re.compile(r"^(?:[A-Z]*GND\w*|[AD]?VSS\w*|VEE\w*)$", re.I)
POWER = re.compile(r"^(?:[AD]?V(?:CC|DD|PP)\w*|VIO\w*|VQPS\w*|VREF\w*)$", re.I)
NO_CONNECT = re.compile(r"^(?:N\.?C\.?|DNC|DNU|NO[\s_]?CONNECT)$", re.I)


def pin_kind(name):
    """(electrical type, side) of a pin by its name, by the house rule: supplies on top, grounds at the bottom, the
    rest (the device's I/O, which the file does not say the direction of) as I/O on the left; a no-connect right."""
    n = str(name or "").split("/")[0].strip()
    if GROUND.match(n):
        return "power_in", "bottom"
    if POWER.match(n):
        return "power_in", "top"
    if NO_CONNECT.match(n):
        return "nc", "right"
    return "io", "left"


PINOUT_WORDS = re.compile(r"(?i)\bpin[\s_-]?outs?\b|\bpin\s+(?:information|assignments?|lists?|tables?|descriptions?|"
                          r"maps?)\b|\bpackage\s+pins?\b|\bball\s*(?:maps?|outs?)\b|\bppat\b|\bpinouts?(?=[^a-z])")
FILE_TAIL = re.compile(r"(?i)\.(?:xlsx|xls|csv|txt|pdf)$")


def page_links(html, base, device, codes=(), hosts=(), found_for=False):
    """The links of a web page (html, served from base) that can be the device's pin-out file -> [(url, words)], the
    words being the link's text and its file name. On the page's own host
    (or one of hosts; a leading "www." aside) only. The link must name the device (names_device: "iCE40 Pinout HX8K")
    and say it is a pin-out (PINOUT_WORDS), or name the device and its package code in its file name. found_for: the
    page was itself found as the device's pin-out page (a document page a search gave): a link naming the device that
    is a file (.pdf, .xlsx, .xls, .csv, .txt, in its address or its text) is enough."""
    from urllib.parse import unquote, urldefrag, urljoin, urlparse
    from .outline_docs import _Links, MAX_PAGE_HTML, PAGE_OTHER

    def host(u):                                  # (its port too: another port of the host is another server)
        try:
            p = urlparse(u)
            h, port = (p.hostname or "").lower(), p.port
        except ValueError:
            return None
        return (h[4:] if h.startswith("www.") else h) + (f":{port}" if port else "")
    own = {h for h in [host(base)] + [host(u) for u in hosts or ()] if h}
    text = html.decode("utf-8", "replace") if isinstance(html, bytes) else str(html or "")
    out, seen = [], set()
    for href, said in _Links(text[:MAX_PAGE_HTML]).links:
        try:                                      # (its #part dropped, a space in it written %20: one file once)
            url = re.sub(r"\s", lambda m: "%{:02X}".format(ord(m.group())), urldefrag(urljoin(base, href.strip()))[0])
            u = urlparse(url)
        except ValueError:
            continue
        if u.scheme not in ("http", "https") or host(url) not in own or url in seen or \
                url == urldefrag(str(base or ""))[0]:
            continue
        name = unquote(u.path.rsplit("/", 1)[-1])
        words = f"{said} {name}".strip()
        if not names_device([said, re.sub(r"[_.-]+", " ", name)], device) or PAGE_OTHER.search(words) and \
                not PINOUT_WORDS.search(words):
            continue
        filed = bool(FILE_TAIL.search(name) or FILE_TAIL.search(said.strip()))
        if not (PINOUT_WORDS.search(words) or names_code([name], device, codes) or found_for and filed):
            continue
        seen.add(url)
        out.append((url, words))
    return out
