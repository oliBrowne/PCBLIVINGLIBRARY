"""Pin-out files, fourth review (2026-12-08) and the makers' real files: wrong pins a layout could still give (a column
set close to the names or to the balls, a sibling variant of a device whose name ends in a letter, a name with a word
or a digit more than the datasheet's, two columns that fit the package told apart by the first row), the real Intel
PDFs' layouts (two package headings set close as one run, a long list of pin numbers run into the next column's
balls), what a search or a download could still cost (an answer of an odd shape after it was paid for, the downloads
spent before the search, a file a download way gets thrown away, a way or a product page read far past the file's
cap), workbooks that hide their cells or their raised marks, and the hold lines' messages."""
import io
import json
import sys
import tempfile
import types
import zipfile
from pathlib import Path

from ecadlib import datasheet as D, ds_search as WS, footprint_adv as FA, messages as M, pdf_fetch as PF, \
    pinout_files as P
from tests import test_pinout_files_1208 as T
from tests.fixtures_lite import lite
from tests.test_pinout_review2_1208 import pdf_runs
from tests.test_pinout_review3_1208 import altera_headed, shared_strings_xlsx
from tests.test_pinout_review_1208 import job, refused, search_reader

PROV = {"sha256": "ab" * 32}
KEY = "EPM240F100C5N pin-out file"

# Helvetica's widths (its AFM, per 1000 of the font size): where a run ends, so that columns can be set a given gap apart
HELV = dict(zip(" ,-./()#_:", [278, 278, 333, 278, 278, 333, 333, 556, 556, 278]))
HELV.update(dict.fromkeys("0123456789", 556))
HELV.update(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722,
                                               778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]))
HELV.update(zip("abcdefghijklmnopqrstuvwxyz", [556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556,
                                               556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500]))


def width(text, size=8):
    return sum(HELV.get(c, 556) for c in text) * size / 1000


def _ws(d):
    f = Path(d) / "out" / "datasheet" / "web_search.json"
    return json.loads(f.read_text()) if f.exists() else {}


# ---------------------------------------------------------------- wrong pins: a column set close
NINE = [("A1", "GND", ""), ("A2", "VCC", ""), ("A3", "CLK", "I"), ("B1", "CS#", "I"), ("B2", "DO", "O"),
        ("B3", "DI", "I"), ("C1", "WP#", "I"), ("C2", "HOLD#", "I"), ("C3", "RST#", "I")]
NAMES9 = {b: n for b, n, _ in NINE}


def close_after(second, gap=4.0):
    """A datasheet's 3 x 3 ball table (8 pt Helvetica) whose second heading (a type's, a supply's, ...) is set gap pt
    after the "PIN NAME" heading: the two headings read as one run, the rows' names and types stay apart under it."""
    tx = 150 + width("PIN NAME") + gap
    runs = [(80, 680, "Table 3. XYZ123 BG9 Ball Assignment"), (88, 660, "BALL NO."), (150, 660, "PIN NAME"),
            (tx, 660, second), (tx + 50, 660, "DESCRIPTION")]
    y = 646
    for b, n, t in NINE:
        runs += [(100, y, b), (150, y, n)] + ([(tx, y, t)] if t else []) + [(tx + 50, y, "see section 4")]
        y -= 12
    return pdf_runs([runs])


def close_before(gap=4.0):
    """The same table with a pad number column set flush right gap pt before the names (Altera's "Pad Number" beside
    "Pin/Pad Function", Intel's "VREFB Group" beside "Pin Name/Function"): each row's number and name read as one."""
    right = 150 - gap
    runs = [(80, 680, "Table 3. XYZ123 BG9 Ball Assignment"), (50, 660, "BALL NO."), (right - width("PAD"), 660, "PAD"),
            (150, 660, "PIN NAME"), (230, 660, "DESCRIPTION")]
    y = 646
    for k, (b, n, _) in enumerate(NINE):
        runs += [(50, y, b), (right - width(str(k + 1)), y, str(k + 1)), (150, y, n), (230, y, "see section 4")]
        y -= 12
    return pdf_runs([runs])


def test_a_column_set_close_to_the_names_never_gives_a_wrong_pin():
    # a heading this reader knows (TYPE, DIR) is cut off the names' heading and the pins are right; one it does not
    # know (I/O, Supply, ...) leaves the two columns one, whose names are two words: no pins
    for second in ("TYPE", "DIR"):
        got = T.by_ball(P.read(close_after(second), "XYZ123BG9", ["BG9"], 9, grid=T.BALLS9))
        assert got == NAMES9, (second, got)
    for second in ("I/O", "Supply", "Voltage", "Pull"):
        refused(close_after(second), "XYZ123BG9", ["BG9"], 9, T.BALLS9, "name 'CLK I' is two words")
    refused(close_before(), "XYZ123BG9", ["BG9"], 9, T.BALLS9, "is two words")
    # set apart, the same tables read
    assert T.by_ball(P.read(close_after("I/O", gap=30), "XYZ123BG9", ["BG9"], 9, grid=T.BALLS9)) == NAMES9
    assert T.by_ball(P.read(close_before(gap=30), "XYZ123BG9", ["BG9"], 9, grid=T.BALLS9)) == NAMES9
    # a name with an NC's words, or another name in brackets after it, is still one name
    rows = T.altera_rows()
    rows[80][2], rows[81][2] = "No Connect", "VCCIO1 (VCCIO)"
    pins = T.by_ball(P.read(T.altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, grid=T.FBGA))
    assert pins[T.FBGA[80]] == "No Connect" and pins[T.FBGA[81]] == "VCCIO1 (VCCIO)", pins[T.FBGA[80]]


def test_an_optional_function_or_a_bank_of_two_words_or_balls_with_no_comma_give_no_pins():
    for r, c, cell in ((12, 3, "GCLK0 I"), (0, 0, "B1 3.3V")):    # a column set close runs into it
        rows = T.altera_rows()
        rows[r][c] = cell
        refused(T.altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, T.FBGA, "optional function or bank is two words")
    rows = T.altera_rows()                                        # two balls in one cell, no comma between them
    rows[80][5] = f"{T.FBGA[80]} {T.FBGA[81]}"
    del rows[81]
    refused(T.altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, T.FBGA, "no comma between them")
    rows = T.altera_rows()                                        # a bank written out ("Bank 1") is one bank
    for r in rows:
        r[0] = r[0] and f"Bank {r[0][1:]}"
    pins = T.by_ball(P.read(T.altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, grid=T.FBGA))
    assert pins["A1"] == "IO1_A1" and pins[T.FBGA[45]] == f"IO2_{T.FBGA[45]}", pins["A1"]


def test_the_makers_own_headers_are_never_taken_for_two_columns_run_together():
    for h, codes, count in (
            (["Bank Number", "VREF", "Pin Name/Function", "Optional Function(s)", "Configuration Function",
              "Dedicated Tx/Rx Channel", "Emulated LVDS Output Channel", "IO Performance", "U169", "F256"], ["U169"],
             169),
            (["Bank Number", "Pad Number Orientation", "Pin Name/Function", "Optional Function(s)", "64-Pin EQFP",
              "68-Pin MBGA", "100-Pin MBGA", "100-Pin TQFP", "256-Pin FBGA"], ["M100"], 100),
            (["PAD", "Pin/Ball Function", "Bank", "Dual Function", "Differential", "High Speed", "DQS", "CABGA256",
              "CABGA381"], ["CABGA256"], 256),
            (["Pin Name", "Pin Type", "Bank", "Differential Pair", "CB132", "BG121", "CT256"], ["BG121"], 121),
            (["Pin Number", "Pin Name", "I/O Type", "Bank Number", "Polarity"], ["FCG484"], 484),
            (["Ball", "Pin Name", "Alternate Function", "Bank"], ["BG9"], 9)):
        r, pkg, name, opt, bank, _ = P._header_at([h], codes, count, True)
        assert P._two_headings(h, pkg, name, opt, bank) is None, h


# ---------------------------------------------------------------- wrong pins: whose file it is, what clashes
def test_a_variant_beside_a_device_whose_name_ends_in_a_letter_is_not_its_own_and_a_list_of_its_own_reads():
    for first, part in (("Pin Information for the MAX IIZ EPM240Z Device (pin migration from MAX II EPM240G)",
                         "EPM240GM100C5N"),
                        ("Pin Information for the MAX V 5M240Z Device (replaces MAX II EPM240G)", "EPM240GM100C5N"),
                        ("Pin Information for the MAX V 5M240ZM100 (replaces MAX II EPM240M100)", "EPM240M100C5N"),
                        ("Pin Information for the MAX V 5M240ZM100C5N (replaces EPM240)", "EPM240M100C5N")):
        refused(altera_headed(first), part, ["M100"], 100, T.MBGA, "beside")
    got = P.read(altera_headed("Pin Information for the MAX II EPM240 / EPM240G Devices"), "EPM240GM100C5N", ["M100"],
                 100, grid=T.MBGA)
    assert T.by_ball(got)[T.MBGA[0]] == f"IO1_{T.MBGA[0]}"
    for first in ("Pin Information for the MAX II EPM240, EPM240G Devices",
                  "Pin Information for the MAX II EPM240 and EPM240G Devices",
                  "Pin Information for the MAX II EPM240 / EPM240G / EPM240Z Devices",
                  "Pin Information for the MAX II EPM240 Device (EPM240T100, EPM240F100, EPM240M100)"):
        got = P.read(altera_headed(first), "EPM240F100C5N", ["F100"], 100, grid=T.FBGA)
        assert T.by_ball(got)["A1"] == "IO1_A1", first


def test_a_files_name_with_a_word_or_a_digit_more_than_the_datasheets_clashes():
    pins = lambda **kw: [{"num": b, "name": n} for b, n in kw.items()]
    for own, file in ((("J1", "TMS"), pins(J1="20 TMS")), (("A3", "CLK"), pins(A3="CLK I")),
                      (("C3", "CLK1"), pins(C3="CLK10")), (("C3", "DQ1"), pins(C3="DQ15")),
                      (("C3", "VCCIO1"), pins(C3="VCCIO12"))):
        assert P.clashes([own], file) == (own[0], own[1], file[0]["name"]), (own, file)
    for own, file in ((("B1", "~{CE}"), pins(B1="CE#")), (("B1", "~{DEV_CLR}"), pins(B1="DEV_CLRn")),
                      (("B1", "CS#"), pins(B1="nCS")), (("B1", "/CS"), pins(B1="CS*")),
                      (("B1", "VCCIO"), pins(B1="VCCIO1")), (("B1", "GND"), pins(B1="GNDIO")),
                      (("E1", "IO/GCLK1"), pins(E1="IO1_E1/GCLK1"))):
        assert P.clashes([own], file) is None, (own, file)


def test_two_columns_that_fit_the_package_are_never_told_apart_by_the_first_rows_cells():
    hdr = T.HEADER[:5] + ["100-Pin FBGA", "100-Pin FineLine BGA"]
    for first in (None, ["B1", "101", "VCCIO1", "", "", "", "A1"], ["B1", "101", "GNDIO", "", "", "", "A1"],
                  ["", "101", "IO", "", "", "", "A1"]):            # a pad bonded in the FineLine package only
        lines = ['"Pin Information for the MAX II EPM240 / EPM240G Devices', 'Version 1.4"', "", "\t".join(hdr)]
        data = "\r\n".join(lines + ["\t".join(r) for r in ([first] if first else []) + T.altera_rows()])
        refused(data.encode("cp1252"), "EPM240F100C5N", ["F100"], 100, T.FBGA, "all fit the package's count and kind")


GRID16 = [f"{FA.row_name(r)}{c}" for r in range(4) for c in range(1, 5)]


def test_the_package_code_alone_under_a_group_heading_heads_its_column():
    runs = [(40, 760, "ABC1234 F256 Ball Assignment"), (40, 700, "Pin Name"), (140, 700, "Bank"),
            (220, 700, "Package"), (222, 690, "F256")]
    y, want = 676, {}
    for i, b in enumerate(GRID16):
        want[b] = "GND" if i % 4 == 0 else f"IO_L{i}"
        runs += [(40, y, want[b]), (140, y, str(i % 2)), (222, y, b)]
        y -= 12
    got = P.read(pdf_runs([runs]), "ABC1234-F256", ["F256"], 16, grid=GRID16)
    assert T.by_ball(got) == want and "F256" in got["column"], (got["column"], T.by_ball(got))


# ---------------------------------------------------------------- the real Intel PDFs' layouts
def merged_package_headings():
    """T.altera_pdf_pages() with the I/O pages' "100-Pin FBGA" and "100-Pin MBGA" headings set as Intel's EPM240 and
    EPM1270 pin-out PDFs set them (read 12-08): one word gap apart, read as one run over both columns of balls."""
    pages = T.altera_pdf_pages()
    for page in pages[1:-1]:
        at = [k for k, (x, y, t) in enumerate(page) if y == 690 and t in ("100-Pin FBGA", "100-Pin MBGA")]
        assert len(at) == 2, at
        x = page[at[0]][0]
        for k in reversed(at):
            del page[k]
        page.append((x, 690, "100-Pin FBGA 100-Pin MBGA"))
    return T.pdf_at(pages)


def test_two_package_headings_set_close_are_cut_apart_over_their_own_balls():
    data = merged_package_headings()
    assert any(r[2] == "100-Pin FBGA 100-Pin MBGA" for r in P._pdf_runs(data)[2]), "one run over both columns"
    got = P.read(data, "EPM240F100C5N", ["F100"], 100, grid=T.FBGA)
    want = T.altera_pdf_names()
    assert T.by_ball(got) == want, sorted(set(T.by_ball(got).items()) ^ set(want.items()))[:6]
    m = T.by_ball(P.read(data, "EPM240M100C5N", ["M100"], 100, grid=T.MBGA))
    assert m[T.MBGA[0]] == f"IO1_{T.MBGA[0]}" and m[T.MBGA[80]] == "TMS", (m[T.MBGA[0]], m[T.MBGA[80]])
    # a run over two columns cut only where its parts are each a column's heading, in one way alone
    words = [(370.0, 397.6, "100-Pin"), (399.8, 421.6, "FBGA"), (423.8, 451.4, "100-Pin"), (453.6, 477.2, "MBGA")]
    rows = [{"runs": [(370.0, 384.2, "K10"), (440.0, 454.2, "A1")]}] * 2
    assert P._cut_head((370.0, 477.2, "100-Pin FBGA 100-Pin MBGA"), words, rows) == \
        [(370.0, 421.6, "100-Pin FBGA"), (423.8, 477.2, "100-Pin MBGA")]
    assert P._cut_head((370.0, 477.2, "100-Pin FBGA 100-Pin MBGA"), words, rows[:1]) == \
        [(370.0, 477.2, "100-Pin FBGA 100-Pin MBGA")]             # (one line of two groups: not enough to cut)
    words = [(370.0, 400.0, "Optional"), (402.0, 440.0, "Function(s)")]   # a heading over both: no part of it is one
    rows = [{"runs": [(370.0, 380.0, "GCLK0"), (420.0, 430.0, "B1")]}] * 2
    assert P._cut_head((370.0, 440.0, "Optional Function(s)"), words, rows) == [(370.0, 440.0, "Optional Function(s)")]


def list_into_next_column(gap=3.5):
    """T.altera_pdf_pages() with the dedicated page's GNDIO pin numbers on one line, set up to gap pt before the FBGA
    column, as Intel's EPM1270 PDF sets them ("10, 26, 47, 65, 83, 99, 115, 135 A1, A16, B2, B15, G7, G8, G9," read
    as one run): the numbers and the first balls read as one run."""
    pages = T.altera_pdf_pages()
    ded, nums = pages[0], ", ".join(str(p + 1) for p in range(86, 92))
    at = next(k for k, (x, y, t) in enumerate(ded) if t == "GNDIO")
    y = ded[at][1]
    first = [k for k, (x, yy, t) in enumerate(ded) if yy == y and x == T.XS[4]]
    second = [k for k, (x, yy, t) in enumerate(ded) if yy == y - 12 and x == T.XS[4]]
    assert len(first) == len(second) == 1
    ded[first[0]] = (round(T.XS[5] - gap - width(nums), 2), y, nums)
    del ded[second[0]]
    return T.pdf_at(pages), nums


def test_a_list_of_pin_numbers_run_into_the_next_columns_balls_is_cut_where_that_column_starts():
    data, nums = list_into_next_column()
    fb = ", ".join(T.FBGA[86:89]) + ","
    assert any(r[2] == f"{nums} {fb}" for r in P._pdf_runs(data)[1]), "the numbers and the balls are one run"
    tab = next(t for t in P.tables(data) if t["where"] == "page 1")
    row = next(r for r in tab["rows"] if r[0] == "GNDIO")
    assert row[1:] == [nums, ", ".join(T.FBGA[86:92]), ", ".join(T.MBGA[86:92])], row
    got = P.read(data, "EPM240F100C5N", ["F100"], 100, grid=T.FBGA)
    assert T.by_ball(got) == T.altera_pdf_names()
    # never cut: a name under two columns, a word across the next column's start, one list run over the column gap
    spans = [[300.0, 351.1], [370.0, 421.6]]
    assert P._cut_run([(290.0, 312.0, "GNDIO"), (370.0, 380.0, "E5")], spans, [0, 1]) is None
    assert P._cut_run([(290.0, 300.0, "87,"), (365.0, 375.0, "88,"), (380.0, 390.0, "J7,")], spans, [0, 1]) is None
    assert P._cut_run([(290.0, 300.0, "87,"), (372.0, 380.0, "J7,")], spans, [0, 1]) == [(0, "87,"), (1, "J7,")]
    # set apart, the numbers are their own column's as before
    data, _ = list_into_next_column(gap=30)
    assert T.by_ball(P.read(data, "EPM240F100C5N", ["F100"], 100, grid=T.FBGA)) == T.altera_pdf_names()


# ---------------------------------------------------------------- workbooks that hide their cells or their marks
SNS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PNS = "http://schemas.openxmlformats.org/package/2006/relationships"


def bare_book(n, target="worksheets/sheet1.xml", prefix="", enc="utf-8", doctype=""):
    """A workbook whose one row holds n empty cells, its sheet part named target, written with a namespace prefix and
    in enc (openpyxl reads all of these)."""
    p = f"{prefix}:" if prefix else ""
    sheet = (f'<?xml version="1.0" encoding="{"UTF-16" if enc != "utf-8" else "UTF-8"}"?>{doctype}'
             f'<{p}worksheet xmlns{":" + prefix if prefix else ""}="{SNS}"><{p}sheetData><{p}row r="1">' +
             f"<{p}c/>" * n + f"</{p}row></{p}sheetData></{p}worksheet>").encode(enc)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.'
                   'openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/'
                   'vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/'
                   'xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-'
                   'officedocument.spreadsheetml.sheet.main+xml"/></Types>')
        z.writestr("_rels/.rels", f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{PNS}"><Relationship '
                   f'Id="rId1" Type="{RNS}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{SNS}" xmlns:r="{RNS}">'
                   '<sheets><sheet name="EPM240" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{PNS}">'
                   f'<Relationship Id="rId1" Type="{RNS}/worksheet" Target="{target}"/></Relationships>')
        z.writestr("xl/" + target, sheet)
    return b.getvalue()


@lite
def test_a_workbook_whose_sheet_hides_its_cells_is_counted_all_the_same(monkeypatch):
    monkeypatch.setattr(P, "MAX_CELLS", 100)
    cells = lambda data: P._xml_cells(zipfile.ZipFile(io.BytesIO(data)))
    for kw in ({}, {"target": "worksheets/sheet1.bin"}, {"prefix": "é"}, {"enc": "utf-16"},
               {"enc": "utf-16-le"}, {"prefix": "x", "enc": "utf-16", "target": "worksheets/data"}):
        data = bare_book(500, **kw)
        assert cells(data) > 100 and P.tables(data) == [], kw
        assert cells(bare_book(50, **kw)) == 50, kw
    assert cells(bare_book(5, doctype='<!DOCTYPE worksheet [<!ENTITY a "aaaa">]>')) > 100   # (an entity: refused)


def test_a_raised_mark_in_a_utf16_strings_part_gives_no_pins():
    src = zipfile.ZipFile(io.BytesIO(shared_strings_xlsx("xl/sharedStrings.xml")))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n in src.namelist():
            data = src.read(n)
            if n == "xl/sharedStrings.xml":
                data = data.decode().replace('encoding="UTF-8"', 'encoding="UTF-16"').encode("utf-16")
            z.writestr(n, data)
    refused(out.getvalue(), "ICE40HX8K-BG121", ["BG121"], 121, T.BG, "no usable name ('VCC1')")


@lite
def test_a_glyph_with_no_place_leaves_its_page_out(monkeypatch):
    import pypdfium2 as pdfium
    data = T.pdf_at(T.altera_pdf_pages())
    assert 1 in P._pdf_runs(data)
    box = pdfium.PdfTextPage.get_charbox
    monkeypatch.setattr(pdfium.PdfTextPage, "get_charbox", lambda self, k, *a, **kw:
                        (float("nan"),) * 4 if k == 5 else box(self, k, *a, **kw))
    runs = P._pdf_runs(data)
    assert runs is not None and 1 not in runs, sorted(runs or ())


# ---------------------------------------------------------------- what a search or a download costs
class SearchAnswer:
    """The model's web search answer (nothing sent): a JSON line of an odd shape after a paid search."""
    def __init__(self, said):
        self.sent, self.said = [], said

    def messages(self, body, headers=None):
        self.sent.append(body)
        return {"model": "claude-haiku-5-5", "stop_reason": "end_turn",
                "content": [{"type": "text", "text": f"I could not find a direct link.\n{self.said}"}],
                "usage": {"input_tokens": 60000, "output_tokens": 400, "server_tool_use": {"web_search_requests": 3}}}


def test_a_search_answer_of_any_shape_is_billed_once_and_counted():
    from tests.test_datasheet_batch import KEY as API_KEY, PdfHTTP
    assert WS.links_in([{"type": "text", "text": '{"urls": "https://maker.example/a.txt"}'}]) == \
        ["https://maker.example/a.txt"]
    for content in ([{"type": "text", "text": '{"urls": true}'}], [{"type": "text", "text": '{"urls": {"a": 1}}'}],
                    [{"type": "text", "text": "[1]"}], [None, 3, "x", {"type": "text", "text": None}], "junk", None,
                    [{"type": "web_search_tool_result", "content": [{"url": 5}, None, {"url": ["x"]}]}]):
        assert WS.links_in(content) == [], content
    for said in ('{"urls": true}', '{"urls": 1}'):
        with tempfile.TemporaryDirectory() as d:
            sent = []
            for run in range(3):
                cl = SearchAnswer(said)
                rd = D.Reader(Path(d) / "out", Path(d) / "cache", key=API_KEY, log=None, client=cl, http=PdfHTTP({}),
                              rules={"datasheet": {"cross_check": "off", "web_search": True, "web_search_pinout": True,
                                                   "max_cost_usd": 5}})
                ext, lines = rd._pinout_pins(job(PROV), T.bga_ext())
                sent += cl.sent
                assert ext["pins"] == [] and lines and lines[0].startswith("no pin-out file:"), lines
                if run == 0:
                    assert rd.committed_usd > 0, said            # (counted against max_cost_usd)
            cost = Path(d) / "out" / "datasheet" / "cost.jsonl"
            assert len(sent) == 1 and len(cost.read_text().splitlines()) == 1, (said, len(sent))
            assert isinstance(_ws(d)[KEY], dict) and _ws(d)[KEY].get("none"), _ws(d)


def test_a_parts_downloads_leave_some_for_the_links_kept_and_the_search():
    bot = b"<!DOCTYPE html><html><body>Checking your browser...</body></html>"
    pages = [f"https://www.maker.example/p{k}/epm240" for k in range(2)]
    files = {}
    for p in pages:                     # two BOM product pages, three "EPM240 Pin-Out" document pages each, two bot
        docs = [f"{p}/doc{i}" for i in range(3)]                   # checks at each document page's links
        files[p] = ("<html><body>" + "".join(f'<a href="{u}">EPM240 Pin-Out</a>' for u in docs) + "</body></html>").encode()
        for u in docs:
            fs = [f"{u}/EPM240_pinout_{j}.txt" for j in range(2)]
            files[u] = ("<html><body>" + "".join(f'<a href="{f}">EPM240 pin-out {j}</a>' for j, f in enumerate(fs))
                        + "</body></html>").encode()
            files.update({f: bot for f in fs})
    files[T.TXT] = T.altera_txt()                                  # what the search finds: the file, served fine
    with tempfile.TemporaryDirectory() as d:
        s = []
        rd = search_reader(d, files, s, found=(T.TXT,))
        ext, _ = rd._pinout_pins(dict(job(dict(PROV, url=T.SHEET)), url=T.SHEET, links=pages), T.bga_ext())
        got = rd.store.http.fetched
        assert s == ["pinout"] and T.TXT in got and len(ext["pins"]) == 100, (s, got)
        assert len(got) <= D.PINOUT_DOWNLOADS and _ws(d)[KEY] == T.TXT, (len(got), _ws(d))
    with tempfile.TemporaryDirectory() as d:          # a link a search found before, kept to be tried again: tried
        f = Path(d) / "out" / "datasheet" / "web_search.json"
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({KEY: dict(WS.Found.none("ab" * 32), links=[T.TXT])}))
        s = []
        rd = search_reader(d, files, s, found=())
        ext, _ = rd._pinout_pins(dict(job(dict(PROV, url=T.SHEET)), url=T.SHEET, links=pages), T.bga_ext())
        assert s == [] and T.TXT in rd.store.http.fetched and len(ext["pins"]) == 100, (s, rd.store.http.fetched)


BOT = b"<!DOCTYPE html><html><head><title>Access Denied</title></head><body>Reference #18.abc</body></html>"


class Refusing:
    """ecadlib's own request: a bot check (403) for every link."""
    offline, min_interval = False, 0

    def __init__(self):
        self.fetched = []

    def get_bytes(self, url):
        self.fetched.append(url)
        return (403, BOT, "text/html", url, None)


class _Endless:
    status_code, headers, url = 200, {"content-type": "text/plain"}, T.TXT

    def __init__(self):
        self.n = 0

    def iter_content(self):
        while True:
            self.n += 65536
            yield b"x" * 65536

    def close(self):
        pass


class _Session:
    def __init__(self):
        self.last = None

    def get(self, url, **kw):
        self.last = _Endless()
        return self.last


@lite
def test_a_file_a_download_way_gets_is_the_file_and_no_way_reads_past_the_files_cap(monkeypatch):
    got_by = []

    def headers_way(url, part):
        got_by.append(url)
        return (200, T.altera_txt(), "text/plain", url, None, {})
    with tempfile.TemporaryDirectory() as d:          # the plain request refused, the headers way gets the file
        st = D.PdfStore(Path(d), Refusing(), sleep=lambda s: None, download="headers")
        st.fns["headers"] = headers_way
        misses = []
        got = st.file_bytes(T.TXT, misses)
        assert got and got[0] == T.altera_txt() and got_by == [T.TXT] and misses == [], (got and got[0][:40], misses)
    imp = PF.shared("impersonate")                    # the way that gave the host's datasheet is tried first: it
    monkeypatch.setattr(imp, "_s", _Session())        # reads no more than a pin-out file may be
    fake = None
    try:
        import curl_cffi  # noqa: F401
    except ImportError:                               # (its session is the test's: the module is never used)
        fake = sys.modules["curl_cffi"] = types.ModuleType("curl_cffi")
        fake.requests = types.SimpleNamespace(Session=None)
    try:
        with tempfile.TemporaryDirectory() as d:
            st = D.PdfStore(Path(d), Refusing(), sleep=lambda s: None, download="impersonate")
            st.missing["impersonate"] = None
            st.prefer["www.maker.example"] = "impersonate"
            misses = []
            assert st.file_bytes(T.TXT, misses) is None, misses
            assert imp._s.last.n <= D.FILE_MAX + 2 * 65536, imp._s.last.n          # never MAX_DOWNLOAD (64 MB)
            assert st.prefer.get("www.maker.example") == "impersonate"          # (the datasheets' order kept)
            assert getattr(D._PUBLIC, "limit", None) is None
    finally:
        if fake is not None:
            sys.modules.pop("curl_cffi", None)
    with tempfile.TemporaryDirectory() as d:          # the search's link through the finder: the pins, the link kept
        got_by.clear()
        s = []
        rd = search_reader(d, {T.TXT: 403}, s)
        rd.store.ways = ["headers"]
        rd.store.fns["headers"] = headers_way
        ext, _ = rd._pinout_pins(job(PROV), T.bga_ext())
        assert got_by == [T.TXT] and len(ext["pins"]) == 100 and _ws(d)[KEY] == T.TXT, (got_by, _ws(d))


def test_the_browser_reads_no_more_of_a_pinout_file_than_its_cap():
    from tests.test_fix1026_cachefetch import _Page, _Resp
    url = "https://www.example-maker.com/lit/epm240_pinout.pdf"
    big = _Resp(url, "application/pdf", b"%PDF-1.4 ...", True, None, size=D.FILE_MAX + 1)

    def responses(page):
        big.frame = page.main_frame
        return [big]

    class Ctx:
        def new_page(self):
            return _Page(responses)
    caps = []
    b = PF.Browser.__new__(PF.Browser)
    b.timeout, b.settle, b.challenge_s = 1, 0, 0
    b._start = lambda s: None
    b._fetch_in_page = lambda page, u, cap=None: (caps.append(cap), (0, None, "", u, "capped"))[1]
    s = PF._State()
    s.ctx, s.warm, s.limit = Ctx(), {"www.example-maker.com"}, D.FILE_MAX       # (get() sets it from file_bytes')
    got = b._get(url, s)
    assert not big.read and caps == [D.FILE_MAX] and got[1] is None, (big.read, caps, got[4])


class _PageRaw:
    def __init__(self):
        self.n = 0

    def read1(self, amt, decode_content=True):
        chunk = (b"<html><body>" + b"a" * (amt - 12)) if self.n == 0 else b"a" * amt
        self.n += amt
        return chunk


class _PageResp:
    def __init__(self, url):
        self.raw, self.status_code, self.headers, self.url = _PageRaw(), 200, {"content-type": "text/html"}, url

    def close(self):
        pass


class _EndlessPages:
    offline, min_interval = False, 0

    def __init__(self):
        self.log, self.reads, self.s = [], [], self

    def get(self, url, **kw):
        r = _PageResp(url)
        self.reads.append(r.raw)
        return r


def test_a_product_page_is_read_no_further_than_a_page_may_be():
    from ecadlib.outline_docs import MAX_PAGE_HTML
    http = _EndlessPages()
    with tempfile.TemporaryDirectory() as d:
        rd = D.Reader(Path(d) / "out", Path(d) / "cache", key=None, http=http, log=None, sleep=lambda s: None, poll=0,
                      rules={"datasheet": {"cross_check": "off", "web_search": False}})
        links = [f"https://www.maker.example/p{k}/epm240" for k in range(3)]
        rd._pinout_pins(dict(job(PROV), links=links), T.bga_ext())
        assert http.reads and all(r.n <= D.PAGE_MAX + (1 << 20) for r in http.reads), [r.n for r in http.reads]
        assert all(len(t) <= MAX_PAGE_HTML for t, _ in rd.store.pages.values())
        assert getattr(D._PUBLIC, "limit", None) is None


# ---------------------------------------------------------------- the hold lines
LONG = "https://www.maker.example/content/dam/www/programmable/us/en/pdfs/literature/dp/max2/" + "x" * 300 + "/epm240.txt"


@lite
def test_the_librarian_files_a_pinout_line_whole_whatever_its_links_length(monkeypatch):
    from tests import test_datasheet as TD, test_datasheet_batch as TB, test_librarian as TL
    from tests.test_ds_route import pdf_lines
    from tests.test_pinout_review3_1208 import SHEET_TEXT, few_balls
    bom = ("Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,LCSC Part Number,Description,Datasheet\n"
           f"U1,1,EPM240F100C5N,,Altera,EPM240F100C5N,,MAX II CPLD 100-ball FBGA,{T.PAGE}\n")
    monkeypatch.setattr(D.Reader, "check_message", lambda self, job, model, headers, body, key, pages_sent=None:
                        (TD.message(T.bga_ext(few_balls())), "sync"))
    api = TB.FakeAPI(answer=lambda p: TD.message(T.bga_ext(few_balls())))
    html = T.HTML.replace(b'href="/docs/epm240.txt"', f'href="{LONG}"'.encode())
    with tempfile.TemporaryDirectory() as d, TB.patched(api):
        http = TB.PdfHTTP({T.PAGE: html, T.SHEET: pdf_lines(SHEET_TEXT), LONG: T.altera_txt()})
        rd = D.Reader(Path(d) / "out", Path(d) / "cache", key=TB.KEY, http=http, log=None, sleep=lambda s: None, poll=0,
                      rules={"datasheet": {"cross_check": "auto"}})
        items, _ = TL.run(d, http=http, bom=bom, reader=rd, api_key=TB.KEY)
    it = items["EPM240F100C5N"]
    found = [M.explain(r) for r in it.get("hold_reasons") or [] if "pin-out file" in r]
    assert it["status"] == "held" and found and found[0]["code"] == "datasheet.pinout_file", it.get("hold_reasons")
    assert LONG in found[0]["fix"] and "http" not in found[0]["text"], found[0]


def test_a_pinout_hold_line_is_explained_whatever_list_it_is_in():
    why = "a web search on 2026-12-08 found no pin-out file that reads"
    line = f"no pin-out file: the datasheet names few of the package's balls, and {why}"
    for pre in ("", "datasheet read: ", "datasheet: ", "verify: datasheet: ", "verify: "):
        e = M.explain(pre + line)
        assert e["code"] == "datasheet.pinout_missing" and why in e["text"], (pre, e)
