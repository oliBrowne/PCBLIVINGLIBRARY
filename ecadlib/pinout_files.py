"""A maker's pin-out file: the ball-to-signal map of an FPGA or CPLD that its datasheet leaves out.

Families with many devices and packages print no ball map in the datasheet: each device's pin-out is a file of its own,
a spreadsheet (Lattice iCE40: "iCE40 Pinout HX8K", XLSX), a text table (Altera MAX IIZ, tab separated; Xilinx package
files, columns lined up with spaces) or a PDF table (Altera MAX II: "Pin Information for the MAX II EPM240 / EPM240G
Devices"). 110-part benchmark 2026-12-07: EPM240F100, EPM1270M256, ICE40HX8K-BG121 and M2GL090T-FG484 were held
with no symbol pins, because their datasheets point to such files.

read() takes one file and gives the part's pins, or raises NotThisFile saying why. Nothing is guessed:
- the file (its text, its name, or the words of the link to it) names the device, never only its family;
- exactly one column is this package's: its code (BG121, FG484) or its pin count and kind (EPM240F100's F100 is the
  "100-Pin FBGA" column, never "100-Pin MBGA" or "100-Pin TQFP"); a file of one package may call it "Pin" or "Ball"
  when the file names the package code itself;
- every cell of that column is a ball name or a list of them (or empty: the pad is not bonded in this package), no ball
  is given twice, and the balls are the grid's own when the read gave a grid, else as many as the package has;
- every ball has a name.
A file that fails any of this gives no pins: the part stays held, never with half a symbol.

Pin names are the file's. A generic I/O name the file gives many balls ("IO") becomes the KiCad library's form
IO<bank>_<ball>, with the pin's optional function after a slash (IO1_E1/GCLK1): one name per pin, which says its bank.
"""
import io
import re

from . import footprint_adv as FA

MAX_ROWS = 20000                  # rows read from one sheet or table: a pin-out of 3000 balls has far fewer
MAX_UNZIPPED = 64 << 20           # an XLSX that unzips to more than this is no pin-out (a zip bomb is refused unread)
MAX_PDF_PAGES = 60                # a pin-out PDF is a few pages a device (MAX II EPM240: 8); a handbook is not read here
BALL = re.compile(r"[A-Z]{1,2}\d{1,2}")
EMPTY = re.compile(r"^(?:|[-–—]+|N/?A|N/?C|NONE|\*)$", re.I)   # in a package's column: not bonded in it
NOTE_MARK = re.compile(r"\s*(?:\(\d{1,2}\)|\[\d{1,2}\]|\*+)\s*$")       # a footnote mark after a name: VCCIO1 (2)

# a column's header, by what it holds (checked in this order, so "Optional Function(s)" is never the pin's name)
OPTIONAL_HDR = re.compile(r"\b(?:optional|dual|alternate|alt\.?|secondary|configuration|special)\b", re.I)
NAME_HDR = re.compile(r"\b(?:pin|pad|ball|signal|i/o)\s*(?:/\s*(?:pad|ball|pin)\s*)?(?:name|function)s?\b|"
                      r"^\s*(?:name|function|signal|pin\s*description)s?\s*$|^\s*dedicated\s+pins?\s*$", re.I)
BANK_HDR = re.compile(r"(?:^|\s)(?:i/?o\s*)?bank(?:\s*(?:number|no\.?|#))?\s*$", re.I)
GENERIC_BALL_HDR = re.compile(r"^\s*(?:pin|ball|pin\s*number|ball\s*number|pin\s*#|ball\s*#|pin/ball|ball/pin|"
                              r"package\s*pin|pin\s*no\.?|ball\s*no\.?)\s*$", re.I)
# a document's own words, which a link's text puts between a device's family and its density ("iCE40 Pinout HX8K")
DOC_WORDS = {"PINOUT", "PINOUTS", "PIN", "PINS", "OUT", "FILE", "FILES", "PACKAGE", "PACKAGES", "INFORMATION", "INFO",
             "FOR", "THE", "OF", "DEVICE", "DEVICES", "TABLE", "TABLES", "ASSIGNMENT", "ASSIGNMENTS", "LIST", "XLSX",
             "XLS", "CSV", "TXT", "PDF", "DEDICATED"}
COUNT_KIND = re.compile(r"(\d{2,4})\s*-?\s*(?:pin|ball|lead)?s?\s+([A-Za-z][A-Za-z ]*?)\s*(?:\(\d\))?\s*$", re.I)
GENERIC_IO = re.compile(r"^(?:I/?O|GPIO|USER\s*I/?O)$", re.I)


class NotThisFile(Exception):
    """The file gives no pins for this part: why, in a reader's words."""


# ---------------------------------------------------------------- the file's tables
def kind(data, name=""):
    """What the bytes are: "xlsx", "xls", "pdf", "text" or None (HTML, an image, an archive of another kind)."""
    b = bytes(data[:8]) if data else b""
    if b.startswith(b"%PDF-"):
        return "pdf"
    if b.startswith(b"PK\x03\x04"):
        return "xlsx"
    if b.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "xls"
    head = bytes(data[:4096]).lower() if data else b""
    if not head or any(c < 9 or 13 < c < 32 or c == 127 for c in head[:1024]) or \
            re.search(rb"<\s*(?:!doctype|html|head|body)\b", head):
        return None                               # binary (an image, an archive) or a web page
    return "text"


def tables(data, name=""):
    """The file's tables: [{"where": sheet or page, "title": text above the table, "rows": [[cell text]]}]."""
    k = kind(data, name)
    if k == "xlsx":
        return _xlsx(data)
    if k == "xls":
        return _xls(data)
    if k == "pdf":
        return _pdf(data)
    if k == "text":
        return _text(data)
    return []


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def _xlsx(data):
    import zipfile
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED or "xl/workbook.xml" not in z.namelist():
            return []
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        return []
    out = []
    try:
        for ws in wb.worksheets:
            rows = []
            for r in ws.iter_rows(values_only=True):
                rows.append([_cell(v) for v in r])
                if len(rows) >= MAX_ROWS:
                    break
            out.append({"where": f"sheet {ws.title}", "title": _title(ws.title, rows), "rows": _trim(rows)})
    except Exception:
        return []
    finally:
        wb.close()
    return out


def _xls(data):
    try:
        import xlrd
        wb = xlrd.open_workbook(file_contents=bytes(data), on_demand=True)
    except Exception:
        return []
    out = []
    try:
        for i in range(wb.nsheets):
            sh = wb.sheet_by_index(i)
            rows = [[_cell(sh.cell_value(r, c)) for c in range(sh.ncols)] for r in range(min(sh.nrows, MAX_ROWS))]
            out.append({"where": f"sheet {sh.name}", "title": _title(sh.name, rows), "rows": _trim(rows)})
    except Exception:
        return []
    finally:
        wb.release_resources()
    return out


def _title(name, rows):
    """A sheet's own words: its name and the text of its first rows above the table (a title line)."""
    return " ".join([str(name)] + [" ".join(c for c in r if c) for r in rows[:3]])


def _trim(rows):
    width = max((max((i + 1 for i, c in enumerate(r) if c), default=0) for r in rows), default=0)
    return [(r + [""] * width)[:width] for r in rows]


def _decode(data):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return bytes(data).decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


def _text(data):
    """A text table: tab separated (Altera's .txt pin-outs), comma separated (.csv), or columns lined up with spaces
    (Xilinx's package files: split where two or more spaces are, a header word never holding two)."""
    text = _decode(data)
    lines = text.splitlines()[:MAX_ROWS]
    if sum("\t" in ln for ln in lines) >= max(3, len(lines) // 4):
        rows = [[_cell(c.strip().strip('"')) for c in ln.split("\t")] for ln in lines]
    elif sum(ln.count(",") >= 2 for ln in lines) >= max(3, len(lines) // 4):
        import csv
        rows = [[_cell(c) for c in r] for r in csv.reader(lines)]
    else:
        rows = [[_cell(c) for c in re.split(r"\s{2,}", ln.strip())] if ln.strip() else [] for ln in lines]
    return [{"where": "the file", "title": "\n".join(lines[:8]), "rows": _trim(rows), "text": text}]


def _pdf(data):
    """A PDF's tables, page by page: each line's runs of text (land_text.placed_runs: a run ends at a wide gap) put in
    the columns its header above sets out. A header may take several lines ("100-Pin" over "FBGA"): every line above
    the first data line that holds no number and no ball name, up to a gap; a run in an upper line over two columns is a
    heading of both. A data line is one with a number or a ball name in it; a line with neither under a data line,
    whose runs all sit in its columns, goes on its cells (a list of balls broken over two lines)."""
    from . import land_text as LT
    try:
        from .datasheet import pdf_pages
        if (pdf_pages(data) or 0) > MAX_PDF_PAGES:
            return []
        runs = LT.placed_runs(data, MAX_PDF_PAGES)
    except Exception:
        return []
    out = []
    for page in sorted(runs):
        segs = [(x, x1, y, t, s) for x, y, t, s, v, places in runs[page] if not v and t.strip()
                for x1 in [max((p[0] for p in places or ()), default=x) + 0.3 * s]]
        lines = _lines(segs)
        out += [dict(t, where=f"page {page}") for t in _pdf_page_tables(lines)]
    return out


def _lines(segs):
    """Runs -> lines, top first: runs whose baselines are within a third of the text height of each other."""
    lines = []
    for x0, x1, y, t, s in sorted(segs, key=lambda r: (-r[2], r[0])):
        if lines and abs(lines[-1]["y"] - y) <= max(1.0, 0.35 * max(s, lines[-1]["h"])):
            ln = lines[-1]
            ln["runs"].append((x0, x1, t))
            if s > ln["h"]:                       # the line's height and place: its tallest run's (a lone dash is
                ln["y"], ln["h"] = y, s           # short, and sits above the line's foot)
        else:
            lines.append({"y": y, "h": s, "runs": [(x0, x1, t)]})
    for ln in lines:
        ln["runs"].sort()
    return lines


def _is_data(line):
    return any(re.fullmatch(r"\d{1,4}", w) or BALL.fullmatch(w) for _, _, t in line["runs"]
               for w in re.split(r"[\s,;]+", t.strip()) if w)


def _pdf_page_tables(lines):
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
        cols = _columns(list(reversed(head)))
        if len(cols) < 2:
            i += 1
            continue
        end = i + 1                               # the block: the lines down to a wide gap
        while end < len(lines) and lines[end]["y"] >= lines[end - 1]["y"] - 3.0 * lines[end]["h"]:
            end += 1
        spans = _spans(cols, lines[i:end])
        gaps = sorted(a["y"] - b["y"] for a, b in zip(lines[i:end], lines[i + 1:end]) if _is_data(a) and _is_data(b))
        pitch = gaps[len(gaps) // 2] if len(gaps) >= 2 else None
        rows, merged, k = [[c["label"] for c in cols]], {}, i
        while k < end:
            ln = lines[k]
            cells = _place(ln["runs"], spans, 0.5 * ln["h"])
            if cells is None:
                break                             # a run under two columns or under none: another table or the text
            lead = lines[k - 1]["y"] - ln["y"]
            tight = k > i and not _is_data(ln) and lead < (0.75 * pitch if pitch else 1.4 * ln["h"])
            open_ = [c for c, a in enumerate(rows[-1]) if a.endswith(",")] if len(rows) > 1 else []
            if len(rows) > 1 and (tight or open_ and all(c in open_ for c, b in enumerate(cells) if b)):
                for c, b in enumerate(cells):     # a line closer than the rows are to each other, or the rest of a
                    if b:                         # list of balls broken after a comma: more of the row above
                        rows[-1][c] = (rows[-1][c] + " " + b).strip()
                        merged.setdefault(len(rows) - 1, set()).add(c)
            else:
                rows.append(cells)
            k += 1
        above, a = [], j                          # the title: the lines just above the header, up to a wide gap
        while a >= 0 and len(above) < 3 and not (_is_data(lines[a]) and len(lines[a]["runs"]) > 2) and \
                lines[a]["y"] - lines[a + 1]["y"] <= 3.0 * lines[a]["h"]:   # (never another table's row)
            above.insert(0, _text_of(lines[a]))
            a -= 1
        out.append({"title": " ".join(above), "rows": rows, "merged": merged})
        i = max(k, i + 1)
    return out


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


def _place(runs, spans, tol):
    """A line's runs in the columns -> cells, or None when a run lies under two columns, or under none and not within
    tol of exactly one."""
    cells = [""] * len(spans)
    for x0, x1, t in runs:
        at = [n for n, (a, b) in enumerate(spans) if min(x1, b) > max(x0, a)] or \
            [n for n, (a, b) in enumerate(spans) if a - tol <= x1 and x0 <= b + tol]
        if len(at) != 1:
            return None
        cells[at[0]] = (cells[at[0]] + " " + t).strip()
    return cells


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


def names_device(texts, device):
    """Does any of the texts name the device: one to three words in a row that read as it (iCE40 HX8K, EPM240G,
    "EPM240 / EPM240G", M2GL090(T)), a document's own words between them skipped ("iCE40 Pinout HX8K"), a variant
    letter after it allowed (EPM240G), never another number (EPM2400 is not EPM240)."""
    if not device or len(device) < 4:
        return False
    for t in texts:
        words = [w for w in re.findall(r"[A-Z0-9]+", str(t or "").upper()) if w not in DOC_WORDS]
        for i in range(len(words)):
            joined = ""
            for w in words[i:i + 3]:
                joined += w
                if joined.startswith(device) and not joined[len(device):][:1].isdigit():
                    return True
                if not device.startswith(joined):
                    break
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
    name = re.sub(r"[^A-Z0-9]", "", re.sub(r"^sheet\s+", "", str(where or ""), flags=re.I).upper())
    return len(name) >= 4 and name != device and device.endswith(name) and bool(re.search(r"\d", name)) and \
        bool(re.search(r"[A-Z]", name))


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


def _subseq(short, word):
    it = iter(word)
    return all(c in it for c in short)


def _roles(header, pkg):
    """The name, optional-function and bank columns of a header (pkg: the package column, never one of them)."""
    name = [i for i, h in enumerate(header) if i != pkg and h and NAME_HDR.search(h) and not OPTIONAL_HDR.search(h)]
    if len(name) > 1:                             # "Pin Name" beside "Function" (a description): the one called a name
        name = [i for i in name if re.search(r"name", header[i], re.I)] or name
    opt = [i for i, h in enumerate(header) if i != pkg and h and OPTIONAL_HDR.search(h) and re.search(r"function|name", h, re.I)]
    bank = [i for i, h in enumerate(header) if i != pkg and h and BANK_HDR.match(h)]
    return (name[0] if len(name) == 1 else None), (opt[0] if len(opt) == 1 else None), (bank[0] if len(bank) == 1 else None)


def _header_at(rows, codes, count, file_named_code):
    """The header row of a table: the first of its first 40 rows with a name column and the package's column ->
    (row index, package column, name, optional, bank, why) or None. A header over two rows (a group heading above the
    package names) is read as the two rows' cells joined."""
    clash = None
    for r in range(min(len(rows), 40)):
        for header in ([rows[r]] + ([[f"{a} {b}".strip() for a, b in zip(rows[r - 1], rows[r])]] if r else [])):
            pkg, why = package_column(header, codes, count, file_named_code)
            if pkg is None:
                if why.startswith("columns ") and _roles(header, -1)[0] is not None:
                    clash = clash or why          # a header whose package columns are two: said, never chosen from
                continue
            name, opt, bank = _roles(header, pkg)
            if name is not None:
                return r, pkg, name, opt, bank, why
    return clash


def _balls(cell):
    """A package cell -> its balls ([] for a pad not bonded in this package), or None when it holds anything else."""
    cell = NOTE_MARK.sub("", cell or "").strip()
    if EMPTY.match(cell):
        return []
    parts = [p for p in re.split(r"[\s,;]+", cell.upper()) if p]
    return parts if all(BALL.fullmatch(p) and FA.ball_index(p) is not None for p in parts) else None


def _name(cell):
    return NOTE_MARK.sub("", re.sub(r"\s+", " ", cell or "")).strip()


def pins_of(table, codes, count, file_named_code):
    """One table -> ([(ball, name, optional, bank)], why) or (None, why)."""
    rows = table["rows"]
    h = _header_at(rows, codes, count, file_named_code)
    if h is None or isinstance(h, str):
        return None, h or "no header with a pin-name column and this package's column"
    r, pkg, name, opt, bank, why = h
    out, seen, merged = [], {}, table.get("merged") or {}
    for at, row in enumerate(rows[r + 1:], r + 1):
        if not any(row) or len(row) <= pkg:
            continue
        balls = _balls(row[pkg])
        if balls is None:
            if any(BALL.fullmatch(x) for x in re.split(r"[\s,;]+", str(row[pkg]).upper()) if x):
                return None, f"{why}: the cell {row[pkg]!r} is not a list of balls"
            continue                              # another table's line on the page, a note, a repeated header
        if not balls:
            continue
        nm = _name(row[name] if name < len(row) else "")
        if not nm or len(nm) > 40 or not nm.isprintable() or not re.search(r"[A-Za-z]", nm):
            return None, f"{why}: ball {balls[0]} has no usable name ({nm[:30]!r})"
        if name in merged.get(at, ()):            # a PDF line read as more of this row: a name is never wrapped
            return None, f"{why}: the name of ball {balls[0]} runs over two lines ({nm[:30]!r})"
        o = _name(row[opt]) if opt is not None and opt < len(row) else ""
        b = _name(row[bank]) if bank is not None and bank < len(row) else ""
        o, b = ("" if EMPTY.match(o) else o), ("" if EMPTY.match(b) else b)   # "—": none
        for ball in balls:
            if ball in seen:
                return None, f"{why}: ball {ball} is given twice ({seen[ball]!r} and {nm!r})"
            seen[ball] = nm
            out.append((ball, nm, o, b))
    return (out, why) if out else (None, f"{why}: no balls in it")


def named(pins):
    """[(ball, name, optional, bank)] -> [(ball, pin name)]: the file's names, but a generic I/O name the file gives
    many balls (IO) as the KiCad library writes it, IO<bank>_<ball>[/<optional function>]: one name per pin."""
    many = {n.upper() for n in {p[1] for p in pins} if GENERIC_IO.match(n) and sum(p[1] == n for p in pins) > 1}
    out = []
    for ball, n, opt, bank in pins:
        if n.upper() in many:
            digits = re.sub(r"^(?:B|BANK)\s*", "", bank.strip(), flags=re.I) if bank else ""
            n = f"IO{digits}_{ball}" + (f"/{opt}" if opt and not EMPTY.match(opt) else "")
        out.append((ball, n))
    return out


def read(data, part, codes, count=None, grid=None, said=()):
    """A downloaded pin-out file -> {"pins": [{"num", "name"}], "where", "column", "device"} for the part, or raises
    NotThisFile. codes: the MPN's package code forms (outline_docs.mpn_package_codes), the first the device's split;
    count: the package's ball count; grid: the balls the read's footprint has ([name], FA.bga_balls), or None when
    the read gave no grid; said: other words that name the file (its URL, its download name, the link's text)."""
    codes = [str(c).upper() for c in codes or () if c]
    if not codes:
        raise NotThisFile("the part number has no package code to find its column by")
    device = next((d for d in (device_of(part, c) for c in codes) if d), None)
    if not device:
        raise NotThisFile(f"no device name before the package code in {part}")
    tabs = tables(data)
    if not tabs:
        raise NotThisFile("not a spreadsheet, text table or PDF table that could be read")
    words = [t.get("title", "") for t in tabs] + [t.get("text", "")[:20000] for t in tabs] + \
        [" ".join(" ".join(r) for r in t["rows"][:6]) for t in tabs] + list(said or ())
    if kind(data) == "pdf":
        from . import ds_route as DR
        words += (DR.page_texts(data, 2) or [])
    if not names_device(words, device):
        raise NotThisFile(f"the file does not name {device}")
    file_named_code = names_code(words, device, codes)
    found, why = [], []
    for t in tabs:
        got, w = pins_of(t, codes, count, file_named_code)
        if got:
            found.append((t, got, w))
        else:
            why.append(f"{t.get('where', 'table')}: {w}")
    if not found:
        raise NotThisFile("; ".join(why[:3]) or "no table")
    own = [f for f in found if names_device([f[0].get("title", "")], device) or _tail_named(f[0].get("where", ""), device)]
    fail = None                                   # a workbook of several devices: the sheets named for this one first;
    for group in ([own] if own and len(own) < len(found) else []) + [found]:   # then every table (a PDF's tables
        pins, clash = _union([got for _, got, _ in group])                      # name the device on its first page)
        balls = [p[0] for p in pins]
        if clash:
            fail = fail or f"balls {clash[:6]} are in two tables under different names"
            continue
        if grid is not None:
            miss, extra = sorted(set(grid) - set(balls)), sorted(set(balls) - set(grid))
            if miss or extra:
                fail = fail or f"its balls are not the footprint's: missing {miss[:6]}, not on it {extra[:6]}"
                continue
        elif count is not None and len(balls) != int(count):
            fail = fail or f"{len(balls)} balls, the package has {count}"
            continue
        return {"pins": [{"num": b, "name": n} for b, n in named(pins)], "device": device,
                "where": ", ".join(t.get("where", "") for t, _, _ in group),
                "column": "; ".join(w for _, _, w in group)}
    raise NotThisFile(fail)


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
        return a if (bool(a[3]), bool(a[2])) >= (bool(b[3]), bool(b[2])) else b   # the one that says more
    for x, y in ((a, b), (b, a)):
        if GENERIC_IO.match(x[1]) and x[2] and not EMPTY.match(x[2]) and \
                y[1].upper() in (x[2].upper(), f"{x[1]}/{x[2]}".upper()):
            return x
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
    words being the link's text and its file name (they may name the device: read's `said`). On the page's own host
    (or one of hosts; a leading "www." aside) only. The link must name the device (names_device: "iCE40 Pinout HX8K")
    and say it is a pin-out (PINOUT_WORDS), or name the device and its package code in its file name. found_for: the
    page was itself found as the device's pin-out page (a document page a search gave): a link naming the device that
    is a file (.pdf, .xlsx, .xls, .csv, .txt, in its address or its text) is enough."""
    from urllib.parse import unquote, urljoin, urlparse
    from .outline_docs import _Links, PAGE_OTHER

    def host(u):
        try:
            h = (urlparse(u).hostname or "").lower()
        except ValueError:
            return None
        return h[4:] if h.startswith("www.") else h
    own = {h for h in [host(base)] + [host(u) for u in hosts or ()] if h}
    text = html.decode("utf-8", "replace") if isinstance(html, bytes) else str(html or "")
    out, seen = [], set()
    for href, said in _Links(text).links:
        try:
            url = urljoin(base, href.strip())
            u = urlparse(url)
        except ValueError:
            continue
        if u.scheme not in ("http", "https") or host(url) not in own or url in seen or url == base:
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
