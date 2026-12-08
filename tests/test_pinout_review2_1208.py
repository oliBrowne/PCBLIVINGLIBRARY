"""Pin-out files, second review (2026-12-08): what a hostile or odd file costs, and review lines that say what they
are whatever the file's own words."""
import io
import tempfile
import zipfile

from ecadlib import messages as M, pinout_files as P
from tests import test_pinout_files_1208 as T
from tests.fixtures_lite import lite
from tests.test_pinout_review_1208 import pinout_lines, search_reader

PROV = {"sha256": "ab" * 32}


def far_cell_xlsx(sheets, row=20000, col="IV"):
    """A workbook of a few KB whose every sheet holds one cell, far out (row 20000, column IV)."""
    ns = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
    sheet_rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
                   'content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
                   'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/'
                   'workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.'
                             f'openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, sheets + 1))
                   + "</Types>")
        z.writestr("_rels/.rels", f'<?xml version="1.0" encoding="UTF-8"?><Relationships {ns}><Relationship Id="rId1" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                   'Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.'
                   'openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/'
                   'officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="S{i}" sheetId="{i}" r:id="rId{i}"/>' for i in range(1, sheets + 1))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", f'<?xml version="1.0" encoding="UTF-8"?><Relationships {ns}>'
                   + "".join(f'<Relationship Id="rId{i}" Type="{sheet_rel}" Target="worksheets/sheet{i}.xml"/>'
                             for i in range(1, sheets + 1)) + "</Relationships>")
        for i in range(1, sheets + 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://'
                       f'schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="{row}"><c r="{col}{row}" '
                       't="inlineStr"><is><t>x</t></is></c></row></sheetData></worksheet>')
    return b.getvalue()


def test_a_cell_far_out_is_never_padded_to():
    tabs = P.tables(far_cell_xlsx(1))
    assert len(tabs) == 1 and len(tabs[0]["rows"]) == 20000, len(tabs)
    assert sum(len(r) for r in tabs[0]["rows"]) == P.MAX_COLS          # the one row with text; the blank ones empty


def test_a_file_with_more_cells_than_any_pinout_gives_no_tables():
    assert P.tables(far_cell_xlsx(64)) == []                           # 64 sheets of 20,000 rows
    line = "a  " * 266 + "\n"                                          # 266 space-aligned cells a line
    assert P.tables(("EPM240 pin-out\n" + line * 2000).encode()) == []
    assert P.tables(("EPM240 pin-out\n" + "\t".join("a" * 300) + "\n") .encode() * 3000) == []


@lite
def test_an_xls_sheet_is_read_row_by_row_and_counted(monkeypatch):
    import xlrd

    class Sheet:
        name, nrows = "EPM240", 5000

        def row_len(self, r):
            return 256 if r % 2 else 0                                 # every other row a cell at column IV

        def cell_value(self, r, c):
            return "x" if c == 255 else ""

    class Book:
        nsheets, unloaded = 3, []

        def sheet_by_index(self, i):
            return Sheet()

        def unload_sheet(self, i):
            self.unloaded.append(i)

        def release_resources(self):
            pass
    opened = []
    monkeypatch.setattr(xlrd, "open_workbook", lambda **k: opened.append(k) or Book())
    monkeypatch.setattr(P, "MAX_CELLS", 2_000_000)
    tabs = P.tables(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 100)
    assert opened[0]["ragged_rows"] is True and len(tabs) == 3 and Book.unloaded == [0, 1, 2]
    assert all(r == [] for r in tabs[0]["rows"][0::2]) and len(tabs[0]["rows"][1]) == 256
    monkeypatch.setattr(P, "MAX_CELLS", 1_000_000)                     # 3 sheets of 2500 x 257: over it
    assert P.tables(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 100) == []


def test_a_files_own_words_never_change_what_its_review_line_is():
    for note in ("A1 (not checked (engineering samples))", "B1 pads B1 and B2 overlap"):
        rows = T.altera_rows()
        rows[0][5] = note                                              # a package cell that is not a list of balls
        with tempfile.TemporaryDirectory() as d:
            ext, lines = pinout_lines(search_reader(d, {T.TXT: T.altera_txt(rows=rows)}, []), PROV)
        assert ext["pins"] == [] and M.explain(lines[0])["code"] == "datasheet.pinout_missing", lines
        assert M.explain("datasheet read: " + lines[0])["code"] == "datasheet.pinout_missing"
    xl = T.lattice_xlsx([("HX8K", T.lattice_rows())])
    zin, b = zipfile.ZipFile(io.BytesIO(xl)), io.BytesIO()
    with zipfile.ZipFile(b, "w") as zout:                              # a sheet's name with a line break in it
        for i in zin.infolist():
            body = zin.read(i.filename)
            zout.writestr(i, body.replace(b'name="HX8K"', b'name="HX8K&#10;BG121"') if i.filename == "xl/workbook.xml"
                          else body)
    url = "https://www.maker.example/docs/ice40hx8k.xlsx"
    job = {"part": "ICE40HX8K-BG121", "url": "https://x.example/ds.pdf", "links": [], "base_prov": PROV,
           "package": "BGA-121", "src_hash": PROV["sha256"]}
    ext = T.bga_ext()
    ext["package"].update(pin_count=121, rows=11, cols=11, name="BGA-121")
    with tempfile.TemporaryDirectory() as d:
        ext2, lines = search_reader(d, {url: b.getvalue()}, [], found=(url,))._pinout_pins(job, ext)
    assert len(ext2["pins"]) == 121 and "\n" not in lines[0] and "sheet HX8K BG121" in lines[0], lines
    assert M.explain(lines[0])["code"] == M.explain("datasheet read: " + lines[0])["code"] == "datasheet.pinout_file"


# ---------------------------------------------------------------- wrong pins a file's layout could give (refused)
from tests.test_pinout_review_1208 import wrapped_opt  # noqa: E402

BG = T.BG
NINE = [("A1", "GND", "", "Ground"), ("A2", "VCC", "", "Power Supply"), ("A3", "CLK", "I", "Serial Clock Input"),
        ("B1", "/CS", "I", "Chip Select Input"), ("B2", "DO (IO1)", "I/O", "Data Output (Data Input Output 1)"),
        ("B3", "DI (IO0)", "I/O", "Data Input (Data Input Output 0)"),
        ("C1", "/WP (IO2)", "I/O", "Write Protect Input (Data Input Output 2)"),
        ("C2", ("/HOLD", "(IO3)"), "I/O", ("Hold or Reset Input (Data", "Input Output 3)")),
        ("C3", "/RESET", "I", "Reset Input")]


def pdf_runs(pages, size=8):
    """pages: [[(x, y, text) or (x, y, text, size)]] -> PDF bytes (Helvetica)."""
    import pypdf
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = pypdf.PdfWriter()
    fref = w._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"):
                                           NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")}))
    for runs in pages:
        page = w.add_blank_page(612, 792)
        cs = DecodedStreamObject()
        esc = lambda t: t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        cs.set_data("".join(f"BT /F1 {r[3] if len(r) > 3 else size} Tf 1 0 0 1 {r[0]} {r[1]} Tm ({esc(r[2])}) Tj ET\n"
                            for r in runs).encode("latin-1"))
        page[NameObject("/Contents")] = w._add_object(cs)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): fref})})
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def refused(data, part, codes, count, grid, says):
    try:
        got = P.read(data, part, codes, count, grid=grid)
    except P.NotThisFile as e:
        assert says in str(e), e
        return
    raise AssertionError(f"read: {got['pins'][:4]}")


def nine_table(rows=NINE, align="top", first_wrap=False):
    """A datasheet's BG9 ball table set compactly (rows 12 pt apart, 8 pt text, a wrapped cell's other line 9.6 pt
    from its first), its wrapped cells set at the top of the row or at its bottom (Excel's way)."""
    runs = [(80, 670 if first_wrap else 660, "3.7 Ball Description XYZ123 BG9"), (88, 640, "BALL NO."),
            (161, 640, "PIN NAME"), (244, 640, "I/O"), (376, 640, "FUNCTION")]
    y = 628 if first_wrap else 626
    for ball, name, io_, fn in rows:
        n1, n2 = name if isinstance(name, tuple) else (name, None)
        f1, f2 = fn if isinstance(fn, tuple) else (fn, None)
        if n2 and align == "bottom":
            runs += [(167, y, n1), (278, y, f1)]
            y -= 9.6
            n1, f1 = n2, f2
        runs += [(104, y, ball), (167, y, n1), (278, y, f1)] + ([(249, y, io_)] if io_ else [])
        if n2 and align == "top":
            runs += [(167, y - 9.6, n2), (278, y - 9.6, f2)]
            y -= 9.6
        y -= 16 if first_wrap else 12
    return pdf_runs([runs])


def test_two_tables_in_one_sheet_or_one_pdf_block_give_no_pins():
    power = [b for i, b in enumerate(BG) if i % 10 in (8, 9)] + ["F6"]
    io_ = [b for b in BG if b not in power]
    rows = [["iCE40 HX8K BG121 Pinout"], [], ["Supply and ground balls"], ["BG121", "Pin Name"]]
    rows += [[b, "GND" if i % 2 else "VCC"] for i, b in enumerate(power)]
    rows += [[], ["I/O balls"], ["BG121", "Pin Type", "Pin Name", "Bank"]]
    rows += [[b, "PIO", f"IOT_{200 + i}", str(i % 4)] for i, b in enumerate(io_)]
    for data in (T.lattice_xlsx([("HX8K", rows)]), "\r\n".join(",".join(str(c) for c in r) for r in rows).encode()):
        refused(data, "ICE40HX8K-BG121", ["BG121"], 121, BG, "another table's header")
    runs = [(80, 720, "XYZ123 BG9 Ball Descriptions"), (88, 690, "BALL NO."), (161, 690, "PIN NAME"), (244, 690, "TYPE")]
    y = 674
    for ball, name in (("A1", "GND"), ("A2", "VCC"), ("C3", "VSS")):
        runs += [(104, y, ball), (167, y, name), (249, y, "PWR")]
        y -= 14
    runs += [(92, y - 6, "I/O balls"), (88, y - 20, "BALL NO."), (161, y - 20, "TYPE"), (244, y - 20, "PIN NAME")]
    y -= 36
    for ball, typ, name in (("A3", "Input", "CLK"), ("B1", "Input", "/CS"), ("B2", "Bidir", "DO"), ("B3", "Bidir", "DI"),
                            ("C1", "Bidir", "/WP"), ("C2", "Bidir", "/HOLD")):
        runs += [(104, y, ball), (167, y, typ), (249, y, name)]
        y -= 14
    refused(pdf_runs([runs]), "XYZ123BG9", ["BG9"], 9, T.BALLS9, "another table's header")


def test_a_header_repeated_further_down_is_passed_over():
    rows = T.lattice_rows()
    rows = rows[:40] + [[], rows[2]] + rows[40:]                     # the header again (a printed page's top)
    got = P.read(T.lattice_xlsx([("HX8K", rows)]), "ICE40HX8K-BG121", ["BG121"], 121, grid=BG)
    assert len(got["pins"]) == 121


def test_a_cell_wrapped_beside_a_wrapped_description_gives_no_pins():
    for align in ("top", "bottom"):                                  # the name's other line beside the description's
        refused(nine_table(align=align), "XYZ123BG9", ["BG9"], 9, T.BALLS9, "one cell over two lines")
    rows = [r if r[0] != "C2" else ("C2", "/HOLD (IO3)", "I/O", ("Hold or Reset Input (Data", "Input Output 3)"))
            for r in NINE]                                           # the description alone wrapped: read
    got = P.read(nine_table(rows), "XYZ123BG9", ["BG9"], 9, grid=T.BALLS9)
    assert {p["num"]: p["name"] for p in got["pins"]}["C2"] == "/HOLD (IO3)"


def test_the_first_rows_wrapped_cell_is_never_part_of_the_header():
    rows = [("A1", ("RESET#/", "HOLD#"), "I", ("Reset or Hold Input (Data Input", "Output 3)"))] + \
           [r if r[0] != "C2" else ("C2", "GND", "", "Ground") for r in NINE[1:]]
    refused(nine_table(rows, align="bottom", first_wrap=True), "XYZ123BG9", ["BG9"], 9, T.BALLS9,
            "the name of ball A1 runs over two lines")
    refused(pdf_runs(altera_first_row_wrapped()), "EPM240F100C5N", ["F100"], 100, T.FBGA, "runs over two lines")


def altera_first_row_wrapped():
    """Altera's I/O table laid out 45 rows a page under its two-line header, the first row of the second page with
    its optional function wrapped over two lines and the rest of that row set on the lower line."""
    base = T.altera_pdf_pages()
    head = [(40, 760, "Pin Information for the MAX II EPM240 / EPM240G Devices"), (40, 748, "Version 1.4")]
    top = ["Bank", "Pad Number", "Pin/Pad", "Optional"]
    bottom = ["Number", "Orientation", "Function", "Function(s)", "100-Pin TQFP", "100-Pin FBGA", "100-Pin MBGA"]
    rows = []
    for pg in base[1:-1]:
        for y in sorted({y for x, y, t in pg if y < 680}, reverse=True):
            cells = {x: t for x, yy, t in pg if yy == y}
            rows.append([cells.get(x, "") for x in T.XS])
    pages, runs, y = [], None, 676
    for k, r in enumerate(rows):
        if k % 45 == 0:
            if runs:
                pages.append(runs)
            runs, y = head + [(x, 696, t) for x, t in zip(T.XS, top)] + \
                [(x, 686, t) for x, t in zip(T.XS, bottom)], 676
        if k == 45:
            runs += [(T.XS[3], y, "DIFFIO_L1p,")]
            y -= 9
            runs += [(x, y, t) for x, t in zip(T.XS, r) if t and x != T.XS[3]] + [(T.XS[3], y, "DEV_CLRn")]
        else:
            runs += [(x, y, t) for x, t in zip(T.XS, r) if t]
        y -= 12
    pages.append(runs)
    return [base[0]] + pages + [base[-1]]


def test_a_name_wrapped_beside_a_ball_list_broken_after_a_comma_gives_no_pins():
    pages = T.altera_pdf_pages()
    first = []
    for x, y, t in pages[0]:
        if t == "GNDIO":
            first += [(x, y, "No Connect"), (x, y - 12, "(N.C.)")]
        else:
            first.append((x, y, "Reserved" if t == "No Connect (N.C.)" else t))
    refused(pdf_runs([first] + pages[1:]), "EPM240F100C5N", ["F100"], 100, T.FBGA, "the name of ball")


def test_footnote_marks_are_left_off_however_many_and_one_left_in_a_name_refuses():
    for marked, name in (("VCCINT (1), (2)", "VCCINT"), ("VCCIO1 (2)(3)", "VCCIO1"), ("VCCINT (1,2)", "VCCINT"),
                         ("VCCINT (Note 1)", "VCCINT"), ("VCCINT¹", "VCCINT"), ("VCCINT *, **", "VCCINT"),
                         ("DO (IO1)", "DO (IO1)"), ("RESET#/HOLD#", "RESET#/HOLD#")):
        assert P._name(marked) == name, (marked, P._name(marked))
    rows = T.altera_rows()
    for r in rows:
        r[2] = {"VCCINT": "VCCINT (1), (2)", "VCCIO1": "VCCIO1 (2)(3)"}.get(r[2], r[2])
    got = P.read(T.altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, grid=T.FBGA)
    assert {p["name"] for p in got["pins"] if p["name"].startswith("VCC")} == {"VCCINT", "VCCIO1", "VCCIO2"}
    rows = T.altera_rows()
    for r in rows:
        r[2] = "VCCINT (1) core" if r[2] == "VCCINT" else r[2]      # a mark inside the name: no telling the name
    refused(T.altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, T.FBGA, "no usable name")


def test_a_raised_mark_is_judged_by_its_font_size_after_any_letter():
    import pypdfium2 as pdfium

    def right_edge(word):
        doc = pdfium.PdfDocument(pdf_runs([[(0, 700, word, 8)]]))
        tp = doc[0].get_textpage()
        r = max(tp.get_charbox(k)[2] for k in range(tp.count_chars()))
        doc.close()
        return r
    for word in ("VCCINT", "GCLK0", "DEV_CLRn", "CLK0n", "DIFFIO_L1p"):
        for mark in ("3", "1,2"):
            runs = P._pdf_runs(pdf_runs([[(40, 700, word, 8), (40 + right_edge(word) + 0.3, 703, mark, 5)]]))[1]
            assert [t for _, _, t, *_ in runs] == [word], (word, mark, runs)
    runs = P._pdf_runs(pdf_runs([[(40, 700, "VCCIO", 8), (40 + right_edge("VCCIO") + 0.3, 700, "2", 8)]]))[1]
    assert [t for _, _, t, *_ in runs] == ["VCCIO2"]                 # a digit of the word's own size: the word's


def test_a_footnote_mark_set_as_a_superscript_in_a_workbook_gives_no_pins():
    import openpyxl
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "HX8K"
    for r in T.lattice_rows():
        ws.append(r)
    for row in ws.iter_rows(min_row=4):
        if row[0].value == "VCC":
            row[0].value = CellRichText(["VCC", TextBlock(InlineFont(vertAlign="superscript"), "1")])
    b = io.BytesIO()
    wb.save(b)
    refused(b.getvalue(), "ICE40HX8K-BG121", ["BG121"], 121, BG, "no usable name ('VCC1')")


def test_a_line_that_starts_with_a_note_mark_is_no_note():
    pages = wrapped_opt("top")
    ball = T.FBGA[30]
    out = []
    for pg in pages:
        y_row = next((y for x, y, t in pg if t == ball and x == T.XS[5]), None)
        out.append([(x, y, "DIFFIO_L1p" if y_row is not None and x == T.XS[3] and y == y_row and t == "DIFFIO_L1p," else
                     "(2), DEV_CLRn" if y_row is not None and x == T.XS[3] and y == y_row - 9 and t == "DEV_CLRn"
                     else t) for x, y, t in pg])
    refused(pdf_runs(out), "EPM240F100C5N", ["F100"], 100, T.FBGA, "one cell over two lines")
    assert P.LONE_NOTE.fullmatch("(2)") and P.LONE_NOTE.fullmatch("Notes:") and not P.LONE_NOTE.fullmatch("(2), DEV_CLRn")


def test_a_caption_under_the_table_above_is_not_the_next_tables_title():
    fb9 = [("A1", "GND"), ("A2", "VCC"), ("A3", "CLK"), ("B1", "/CS"), ("B2", "DO"), ("B3", "DI"), ("C1", "/WP"),
           ("C2", "/HOLD"), ("C3", "/RESET")]
    wb9 = [("A1", "VCC"), ("A2", "GND"), ("A3", "/CS"), ("B1", "CLK"), ("B2", "DI"), ("B3", "DO"), ("C1", "/HOLD"),
           ("C2", "/WP"), ("C3", "/RESET")]
    runs, y = [(80, 740, "XYZ123 Serial Flash Data Sheet"), (80, 700, "3.7 Ball Descriptions")], 670
    for rows, caption in ((fb9, "Table 4. XYZ123 FB9 ball assignment"), (wb9, "Table 5. XYZ123 WB9 ball assignment")):
        runs += [(88, y, "BALL NO."), (161, y, "PIN NAME"), (244, y, "TYPE")]
        y -= 16
        for ball, name in rows:
            runs += [(104, y, ball), (167, y, name), (249, y, "PWR" if name in ("GND", "VCC") else "I/O")]
            y -= 14
        runs.append((80, y - 4, caption))
        y -= 28
    tabs = P.tables(pdf_runs([runs]))
    assert all("FB9" not in t["title"] for t in tabs), [t["title"] for t in tabs]
    refused(pdf_runs([runs]), "XYZ123FB9", ["FB9"], 9, T.BALLS9, "no header")
    assert P._other_package(["Table 5. XYZ123 WB9 ball assignment"], ["FB9"], 9, T.BALLS9)
    assert not P._other_package(["Ball C9 is not bonded"], ["FB9"], 9, ["C9"])


def test_a_title_cell_above_the_header_is_never_read_as_its_heading():
    rows = [["iCE40 HX8K Pin Function List"], ["Bank", "Pin Label", "Pin Type", "BG121"]]
    rows += [[f"B{i % 4}", f"IOT_{200 + i}", "PIO", b] for i, b in enumerate(BG)]
    refused(T.lattice_xlsx([("HX8K", rows)]), "ICE40HX8K-BG121", ["BG121"], 121, BG, "no header")
    assert P._roles(["Pin Bank", "Name", "BG121"], 2, lower=["Bank", "Name", "BG121"]) == (1, None, None)


def test_one_ball_in_two_tables_keeps_its_bank_and_its_optional_function():
    io_rows = [["Pin Information for the MAX II EPM240 Device"], [], ["Bank Number", "Pin/Pad Function", "100-Pin FBGA"]]
    clk = [["Pin Information for the MAX II EPM240 Device: clock pins"], [],
           ["Pin/Pad Function", "Optional Function(s)", "100-Pin FBGA"]]
    io_rows += [[f"B{1 if i < 50 else 2}", "IO" if i < 90 else "GND", b] for i, b in enumerate(T.FBGA)]
    clk += [["IO", "GCLK0", "B3"], ["IO", "GCLK1", "B5"]]
    got = P.read(T.lattice_xlsx([("IO pins", io_rows), ("Clock pins", clk)]), "EPM240F100C5N", ["F100"], 100,
                 grid=T.FBGA)
    pins = {p["num"]: p["name"] for p in got["pins"]}
    assert (pins["B3"], pins["B5"], pins["B4"]) == ("IO1_B3/GCLK0", "IO1_B5/GCLK1", "IO1_B4"), pins


def test_a_page_with_no_running_header_and_a_one_digit_package_code_still_read():
    pages = T.altera_pdf_pages()
    p = []
    for k, pg in enumerate(pages):
        if k == 2:                                                   # no running header; a pad row with no ball first
            pg = [(x, y - 12 if y < 680 else y, t) for x, y, t in pg if y < 740]
            pg += [(40, 676, "B2"), (90, 676, "99"), (150, 676, "VCCIO2")]
        p.append(pg)
    assert len(P.read(pdf_runs(p), "EPM240F100C5N", ["F100"], 100, grid=T.FBGA)["pins"]) == 100
    runs = [(x, y, "CM9" if t == "BALL NO." else t.replace("BG9", "CM9")) for x, y, t in T.ball_table_page()[0]]
    assert len(P.read(pdf_runs([runs]), "XYZ123CM9", ["CM9"], 9, grid=T.BALLS9)["pins"]) == 9
