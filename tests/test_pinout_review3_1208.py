"""Pin-out files, third review (2026-12-08): wrong pins a file's layout could still give (columns set close, a raised
mark in an old workbook, a bus index taken for a mark, another variant's heading, a two-line header in a space-aligned
table, a wrapped first row, a renamed strings part), what a search or a download could still cost (a run stopped half
way, a second read of the datasheet against the file's pins, messages served as files, a row of millions of cells, a
long PDF line, downloads with no end), and the eval's own runs, which download nothing."""
import io
import json
import struct
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from ecadlib import datasheet as D, footprint_adv as FA, land_text as LT, messages as M, pinout_files as P
from tests import test_pinout_files_1208 as T
from tests.fixtures_lite import lite
from tests.test_pinout_review_1208 import job, pinout_lines, refused, search_reader

PROV = {"sha256": "ab" * 32}
KEY = "EPM240F100C5N pin-out file"


def _ws(d):
    f = Path(d) / "out" / "datasheet" / "web_search.json"
    return json.loads(f.read_text()) if f.exists() else {}


# ---------------------------------------------------------------- wrong pins
def ball_table(type_x):
    """A 3 x 3 ball table (8 pt Helvetica), its TYPE column at type_x."""
    rows = [("A1", "GND", "PWR"), ("A2", "VCC", "PWR"), ("A3", "CLK", "I"), ("B1", "CS#", "I"), ("B2", "DO", "O"),
            ("B3", "DI", "I"), ("C1", "WP#", "I"), ("C2", "HOLD#", "I"), ("C3", "RST#", "I")]
    runs = [(80, 680, "Table 3. XYZ123 BG9 Ball Assignment"), (88, 660, "BALL NO."), (150, 660, "PIN NAME"),
            (type_x, 660, "TYPE"), (type_x + 50, 660, "DESCRIPTION")]
    y = 646
    for b, n, t in rows:
        runs += [(100, y, b), (150, y, n), (type_x, y, t), (type_x + 50, y, "see section 4")]
        y -= 12
    return T.pdf_at([runs])


def test_two_pdf_columns_set_closer_than_a_gap_never_give_a_wrong_pin():
    # "PIN NAME" is 38.672 pt wide in 8 pt Helvetica: TYPE 4 pt after it runs into it as one run, while the rows'
    # names and types stay apart: the heading is cut between them (round 4), and the pins are the set-apart table's
    close = T.by_ball(P.read(ball_table(150 + 38.672 + 4), "XYZ123BG9", ["BG9"], 9, grid=T.BALLS9))
    got = P.read(ball_table(230), "XYZ123BG9", ["BG9"], 9, grid=T.BALLS9)            # set apart: read
    assert T.by_ball(got)["A1"] == "GND" and T.by_ball(got)["C3"] == "RST#", T.by_ball(got)
    assert close == T.by_ball(got), close
    for header, pkg, name, opt, bank in ((["Ball", "PIN NAME TYPE"], 0, 1, None, None),
                                         (["Bank Number", "Pin/Pad Function", "Optional Function(s) 100-Pin TQFP",
                                           "100-Pin FBGA"], 3, 1, 2, 0),
                                         (["Pin Name", "Type 100-Pin FBGA"], 1, 0, None, None)):
        assert P._two_headings(header, pkg, name, opt, bank), header
    assert P._two_headings(T.HEADER, 5, 2, 3, 0) is None
    # a number left at a name's end (the next column's, run into it) gives no pins
    rows = T.altera_rows()
    rows[5][2] = "IO 13"
    refused(T.altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, T.FBGA, "no usable name ('IO 13')")


def _rec(rid, data=b""):
    return struct.pack("<HH", rid, len(data)) + data


def xls_workbook(sheets):
    """A minimal BIFF8 (.xls) workbook: string cells only, shared strings with rich-text runs. sheets: [(name, rows)];
    a cell is text, or (text, [(char index, font index)]): font 5 is set as a superscript (Excel's way of setting a
    footnote mark), 0 the normal font."""
    from ecadlib import cfb
    strings, index = [], {}

    def sid(cell):
        key = cell if isinstance(cell, tuple) else (cell, ())
        key = (key[0], tuple(tuple(x) for x in key[1]))
        if key not in index:
            index[key] = len(strings)
            strings.append(key)
        return index[key]
    cells = [[[(r, c, sid(v)) for c, v in enumerate(row) if v not in ("", None)] for r, row in enumerate(rows)]
             for _, rows in sheets]

    def font(sss=0):
        name = b"Arial"
        return _rec(0x0031, struct.pack("<HHHHHBBBB", 200, 0, 0x7FFF, 400, sss, 0, 0, 0, 0) + bytes([len(name), 0]) + name)

    def xf(style):
        return _rec(0x00E0, struct.pack("<HHHBBBBIIH", 0, 0, 0xFFF5 if style else 0x0001, 0x20, 0, 0, 0, 0, 0, 0x20C0))

    def entry(text, runs):
        b = text.encode("latin-1")
        if runs:
            return struct.pack("<HBH", len(text), 0x08, len(runs)) + b + b"".join(struct.pack("<HH", i, f) for i, f in runs)
        return struct.pack("<HB", len(text), 0x00) + b
    fonts = b"".join(font() for _ in range(4)) + font(sss=1)     # 0-3 normal (index 4 is never written), 5 raised
    xfs = b"".join(xf(True) for _ in range(15)) + xf(False)
    sst = struct.pack("<II", sum(len(c) for s in cells for c in s), len(strings)) + b"".join(entry(t, r) for t, r in strings)
    assert len(sst) <= 8224, "the fixture's strings fit one SST record"
    head = _rec(0x0809, struct.pack("<HHHHII", 0x0600, 0x0005, 0x0DBB, 0x07CC, 0, 6)) + \
        _rec(0x0042, struct.pack("<H", 1200)) + fonts + xfs
    tail = _rec(0x00FC, sst) + _rec(0x000A)
    names = [n.encode("latin-1") for n, _ in sheets]
    subs, pos = [], len(head) + sum(4 + 8 + len(n) for n in names) + len(tail)
    for (name, rows), cl in zip(sheets, cells):
        body = _rec(0x0809, struct.pack("<HHHHII", 0x0600, 0x0010, 0x0DBB, 0x07CC, 0, 6))
        body += _rec(0x0200, struct.pack("<IIHHH", 0, len(rows), 0, max((len(r) for r in rows), default=0), 0))
        for row in cl:
            for r, c, s in row:
                body += _rec(0x00FD, struct.pack("<HHHI", r, c, 15, s))
        body += _rec(0x000A)
        subs.append((pos, body))
        pos += len(body)
    bounds = b"".join(_rec(0x0085, struct.pack("<IBB", p, 0, 0) + bytes([len(n), 0]) + n)
                      for (p, _), n in zip(subs, names))
    return cfb.to_bytes({"Workbook": head + bounds + tail + b"".join(b for _, b in subs)})


def test_a_footnote_mark_set_raised_in_an_old_excel_workbook_gives_no_pins():
    top = [["Pin Information for the MAX II EPM240 / EPM240G Devices"], ["Version 1.4"], [], T.HEADER]
    got = P.read(xls_workbook([("EPM240", top + T.altera_rows())]), "EPM240F100C5N", ["F100"], 100, grid=T.FBGA)
    assert T.by_ball(got)["A1"] == "IO1_A1" and T.by_ball(got)[T.FBGA[92]] == "VCCINT", T.by_ball(got)[T.FBGA[92]]
    rows = T.altera_rows()
    for r in rows:
        if r[2] == "VCCINT":
            r[2] = ("VCCINT1", [(0, 0), (6, 5)])               # 'VCCINT' and a raised footnote '1'
    refused(xls_workbook([("EPM240", top + rows)]), "EPM240F100C5N", ["F100"], 100, T.FBGA,
            "no usable name ('VCCINT1')")


def test_a_bus_index_or_an_active_low_star_is_a_names_own_and_refuses_the_file():
    for name in ("DQ[0]", "BA(0)", "WE*", "CK*", "D(3)"):
        assert P._name(name) == name, name                       # never cut back to DQ, BA, WE: another signal
    for marked, name in (("VCCIO1 (2)", "VCCIO1"), ("VCCINT (1), (2)", "VCCINT"), ("VCCIO1 (2)(3)", "VCCIO1"),
                         ("VCC¹", "VCC"), ("GND *", "GND"), ("VDD [3]", "VDD"), ("VCCINT (Note 1)", "VCCINT")):
        assert P._name(marked) == name, (marked, P._name(marked))
    grid = [f"{FA.row_name(r)}{c}" for r in range(11) for c in range(1, 12)]
    names = [f"DQ[{i}]" for i in range(16)] + [f"A[{i}]" for i in range(13)] + [f"BA({i})" for i in range(3)] + \
        ["WE*", "CAS*", "RAS*", "CS*", "CKE", "CK", "CK*", "ODT", "RESET*", "ZQ"] + ["VDD"] * 20 + ["VSS"] * 20
    names += [f"NC{i}" for i in range(len(grid) - len(names))]
    lines = ["ABC5000 BG121 Ball Map, rev 1.0,,", ",,,", "Ball,Signal Name,Type,Bank"]
    lines += [f"{b},{n},{'PWR' if n.startswith('V') else 'IO'},{i % 4}" for i, (b, n) in enumerate(zip(grid, names))]
    refused("\r\n".join(lines).encode(), "ABC5000-BG121", ["BG121"], 121, grid, "no usable name ('DQ[0]')")


def altera_headed(first):
    lines = [first, "Version 1.0", "", "\t".join(T.HEADER)] + ["\t".join(r) for r in T.altera_rows()]
    return "\r\n".join(lines).encode("cp1252")


def test_a_heading_that_names_a_variant_or_another_familys_device_beside_the_device_is_not_its_own():
    for first, other in (("Pin Information for the MAX IIZ EPM240Z Device (pin migration from MAX II EPM240)",
                          "EPM240Z"),
                         ("Pin Information for the MAX V 5M240Z Device (replaces MAX II EPM240 / EPM240G)", "5M240Z")):
        refused(altera_headed(first), "EPM240M100C5N", ["M100"], 100, T.MBGA, f"its heading names {other} beside EPM240")
    assert P._names_variant(["MAX II EPM240 / EPM240G Devices"], "EPM240", ["F100"]) is None   # one file for both
    assert P._names_variant(["EPM240F100 ball map"], "EPM240", ["F100"]) is None              # its package code
    assert P._names_variant(["Device/Package xc7a35tcsg324"], "XC7A35T", ["CSG324"]) is None
    assert P._names_variant(["M2GL090TS-FG484 package"], "M2GL090T", ["FG484"]) == "M2GL090TS"


def test_a_space_aligned_table_never_joins_a_two_line_header_by_its_cells():
    grid = [f"{FA.row_name(i)}{c}" for i in range(18) for c in range(1, 19)]
    lines = ["Device/Package xc7a35tcsg324 9/18/2012 09:24:03", "",
             "        Pin                     Alt",
             "CSG324  Name                    Name          Bank"]
    for i, ball in enumerate(grid):
        name = "GND" if i % 7 == 0 else f"IO_L{i % 24}N_T{i % 4}_35"
        lines.append(f"{ball:<8}{name:<24}{'NA' if i % 7 == 0 else f'AD{i % 16}N':<14}{'35' if i % 7 else 'NA'}")
    # the upper line's words are its own cells: 'Pin' never joins the ball column, nor 'Alt' the pin names
    refused("\n".join(lines).encode(), "XC7A35T-1CSG324C", ["CSG324"], 324, grid, "no header with a pin-name column")


def one_table_rows():
    """The MAX II EPM240 pins as one table (the I/O pads, the JTAG and supply pins with their balls), as the fixture's
    PDF gives them over two tables: [bank, pad, function, optional, tqfp, fbga, mbga]."""
    opt = {i: n.split("/")[1] for n, i in T.DEDICATED}
    rows, io_ = [], 0
    for pad in range(100):
        if pad in (7, 44):
            rows.append(["B1", str(pad), "VCCIO1", "", "", "", ""])
        elif pad == 23:
            rows.append(["B1", str(pad), "N.C. (1)", "", "", "", ""])
        elif pad in (20, 21, 22, 24):
            k = (20, 21, 22, 24).index(pad)
            rows.append(["B1", str(pad), T.JTAG[k], "-", str(81 + k), T.FBGA[80 + k], T.MBGA[80 + k]])
        elif io_ < 80:
            rows.append([f"B{1 if io_ < 40 else 2}", str(pad), "IO", opt.get(io_, ""), str(io_ + 1), T.FBGA[io_],
                         T.MBGA[io_]])
            io_ += 1
    while io_ < 80:
        rows.append([f"B{1 if io_ < 40 else 2}", str(100 + io_), "IO", opt.get(io_, ""), str(io_ + 1), T.FBGA[io_],
                     T.MBGA[io_]])
        io_ += 1
    k = 0
    for name, many in T.SUPPLY.items():
        for _ in range(many):
            rows.append(["B1", str(200 + k), name.split(" ")[0], "", "", T.FBGA[84 + k], T.MBGA[84 + k]])
            k += 1
    return rows


def one_table_pdf(wrap_first_row_of_page_2=False):
    xs = [40, 105, 175, 255, 340, 410, 480]
    head = ["Bank Number", "Pad Number", "Pin/Pad Function", "Optional Function(s)", "100-Pin TQFP", "100-Pin FBGA",
            "100-Pin MBGA"]
    rows = one_table_rows()
    if wrap_first_row_of_page_2:                   # its optional functions over two lines, set at the row's bottom
        k = next(i for i in range(45, len(rows), 45) if rows[i][2] == "IO")
        rows[k][3] = ("GCLK2", "DEV_OE")
    pages, runs, y = [], None, 0
    for i, r in enumerate(rows):
        if i % 45 == 0:
            if runs:
                pages.append(runs)
            runs = [(40, 760, "Pin Information for the MAX II EPM240 / EPM240G Devices"), (40, 748, "Version 1.4")]
            runs += [(x, 700, h) for x, h in zip(xs, head)]
            y = 684
        for c, t in enumerate(r):
            if isinstance(t, tuple):
                runs += [(xs[c], y + 9, t[0]), (xs[c], y, t[1])]   # the upper line between the header and the row
            elif t:
                runs.append((xs[c], y, t))
        y -= 14
    pages.append(runs)
    return T.pdf_at(pages)


def test_a_wrapped_cell_of_the_first_row_is_never_read_into_the_header():
    got = P.read(one_table_pdf(), "EPM240F100C5N", ["F100"], 100, grid=T.FBGA)
    assert T.by_ball(got) == T.altera_pdf_names()
    refused(one_table_pdf(True), "EPM240F100C5N", ["F100"], 100, T.FBGA, "runs over two lines ('GCLK2 DEV_OE')")
    line = lambda *ts: {"runs": [(40 + 60 * i, 0, t) for i, t in enumerate(ts)]}
    assert not P._head_words(line("GCLK2"))                      # a lone code-shaped word: a cell's line
    assert P._head_words(line("F100", "M100")) and P._head_words(line("Ball", "F100"))


def shared_strings_xlsx(part):
    """T.lattice_rows as a workbook whose shared strings are in the part named part, 'VCC' with a raised '1'."""
    m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pr = "http://schemas.openxmlformats.org/package/2006/relationships"
    ct = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    strings, index, cells = [], {}, []

    def sid(key, xml):
        if key not in index:
            index[key] = len(strings)
            strings.append(xml)
        return index[key]
    for i, row in enumerate(T.lattice_rows(), 1):
        cs = []
        for c, v in enumerate(row):
            ref = f"{'ABCDEFGHIJ'[c]}{i}"
            if isinstance(v, int):
                cs.append(f'<c r="{ref}"><v>{v}</v></c>')
            elif v == "VCC":
                k = sid("VCC^1", '<si><r><t>VCC</t></r><r><rPr><vertAlign val="superscript"/></rPr><t>1</t></r></si>')
                cs.append(f'<c r="{ref}" t="s"><v>{k}</v></c>')
            else:
                cs.append(f'<c r="{ref}" t="s"><v>{sid(v, f"<si><t>{escape(v)}</t></si>")}</v></c>')
        cells.append(f'<row r="{i}">{"".join(cs)}</row>')
    parts = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/'
        'package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
        'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{ct}.sheet.main+xml"/>'
        f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{ct}.worksheet+xml"/>'
        f'<Override PartName="/{part}" ContentType="{ct}.sharedStrings+xml"/></Types>',
        "_rels/.rels": f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{pr}"><Relationship Id="rId1" '
        f'Type="{r}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{m}" xmlns:r="{r}"><sheets>'
        '<sheet name="HX8K" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{pr}">'
        f'<Relationship Id="rId1" Type="{r}/worksheet" Target="worksheets/sheet1.xml"/>'
        f'<Relationship Id="rId2" Type="{r}/sharedStrings" Target="{part[3:]}"/></Relationships>',
        "xl/worksheets/sheet1.xml": f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{m}"><sheetData>'
        f'{"".join(cells)}</sheetData></worksheet>',
        part: f'<?xml version="1.0" encoding="UTF-8"?><sst xmlns="{m}" count="{len(strings)}" '
        f'uniqueCount="{len(strings)}">{"".join(strings)}</sst>'}
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for n, text in parts.items():
            z.writestr(n, text)
    return b.getvalue()


def test_a_raised_mark_in_shared_strings_gives_no_pins_whatever_their_part_is_named():
    for part in ("xl/sharedStrings.xml", "xl/SharedStrings.xml", "xl/strings.xml"):
        refused(shared_strings_xlsx(part), "ICE40HX8K-BG121", ["BG121"], 121, T.BG, "no usable name ('VCC1')")


def test_a_bank_loses_only_a_b_before_its_number():
    pins = [("A1", "IO", "", "Bottom"), ("A2", "IO", "", "Bottom"), ("A3", "IO", "", "B1"), ("A4", "IO", "GCLK0", "Bank 2"),
            ("A5", "IO", "", "BL")]
    assert [n for _, n in P.named(pins)] == ["IOBottom_A1", "IOBottom_A2", "IO1_A3", "IO2_A4/GCLK0", "IOBL_A5"]


def test_balls_written_with_a_leading_zero_and_a_count_after_the_device_still_read():
    lines = ["iCE40 HX8K BG121 Pinout", "", "Pin Name,Bank,BG121"]
    lines += [f"IOT_{200 + i},{i % 4},{b[0]}{int(b[1:]):02d}" for i, b in enumerate(T.BG)]
    got = P.read("\n".join(lines).encode(), "ICE40HX8K-BG121", ["BG121"], 121, grid=T.BG)
    assert sorted(T.by_ball(got)) == sorted(T.BG) and T.by_ball(got)["A1"] == "IOT_200"
    rows = T.lattice_rows()
    rows[0] = ["iCE40 HX8K 121-ball caBGA Pinout"]
    assert len(P.read(T.lattice_xlsx([("Pinout", rows)]), "ICE40HX8K-BG121", ["BG121"], 121, grid=T.BG)["pins"]) == 121
    data = T.altera_txt().replace(b"MAX II EPM240 / EPM240G Devices", b"MAX II EPM240 Device, 100-Pin FBGA")
    assert T.by_ball(P.read(data, "EPM240F100C5N", ["F100"], 100, grid=T.FBGA))["A1"] == "IO1_A1"


def test_a_file_that_names_one_of_the_datasheets_own_balls_otherwise_is_not_this_parts():
    k7 = T.FBGA[96]                                           # TMS in the file
    file_pins = [{"num": b, "name": n} for b, n in T.by_ball(P.read(T.altera_txt(), "EPM240F100C5N", ["F100"], 100,
                                                                     grid=T.FBGA)).items()]
    assert P.clashes([(k7, "TMS"), (T.FBGA[12], "IO/GCLK0"), (T.FBGA[80], "VCCIO"), (T.FBGA[86], "GND"),
                      ("A01", "I/O"), ("7", "whatever")], file_pins) is None
    assert P.clashes([(k7, "TCK")], file_pins) == (k7, "TCK", "TMS")
    assert P.clashes([(k7, "TMS")], [p for p in file_pins if p["num"] != k7]) == (k7, "TMS", "not in it")
    res, _ = T._read({T.TXT: T.altera_txt()}, ext=T.bga_ext([{"num": k7, "name": "TCK"}]))
    assert res["symbol"]["pins"] == [] or len(res["symbol"]["pins"]) < 100
    assert any(f"ball {k7} is 'TCK' in the datasheet, 'TMS' in the file" in r for r in res["needs_review"]), \
        res["needs_review"]
    res, _ = T._read({T.TXT: T.altera_txt()}, ext=T.bga_ext([{"num": k7, "name": "TMS"}]))
    assert len(res["symbol"]["pins"]) == 100


# ---------------------------------------------------------------- what a search or a download costs
class SearchClient:
    """The model's web search answer (nothing sent): links in its JSON, a lone surrogate in one of them."""
    def __init__(self, urls):
        self.sent, self.urls = [], urls

    def messages(self, body, headers=None):
        self.sent.append(body)
        text = 'Found it.\n{"urls": [' + ", ".join(f'"{u}"' for u in self.urls) + "]}"
        return {"model": "claude-haiku-5-5", "stop_reason": "end_turn", "content": [{"type": "text", "text": text}],
                "usage": {"input_tokens": 60000, "output_tokens": 400, "server_tool_use": {"web_search_requests": 3}}}


def test_a_link_that_cant_be_asked_for_never_makes_a_search_paid_for_again():
    from tests.test_datasheet_batch import KEY as K, PdfHTTP
    with tempfile.TemporaryDirectory() as d:
        sent = []
        for serves in (b"not a pin table", T.altera_txt(), T.altera_txt()):
            cl = SearchClient(["https://www.maker.example/docs/epm240\\ud800.txt", T.TXT])
            rd = D.Reader(Path(d) / "out", Path(d) / "cache", key=K, log=None, client=cl, http=PdfHTTP({T.TXT: serves}),
                          rules={"datasheet": {"cross_check": "off", "web_search": True, "web_search_pinout": True}})
            ext, lines = rd._pinout_pins(job(PROV), T.bga_ext())
            sent += cl.sent
        assert len(sent) == 1 and len(ext["pins"]) == 100 and _ws(d) == {KEY: T.TXT}, (len(sent), lines, _ws(d))


def test_a_run_stopped_while_it_reads_what_a_search_found_never_pays_for_it_again():
    import ecadlib.pinout_files as PFM
    was = PFM.read

    def stop(*a, **k):
        raise KeyboardInterrupt
    with tempfile.TemporaryDirectory() as d:
        s = []
        PFM.read = stop
        try:
            pinout_lines(search_reader(d, {T.TXT: T.altera_txt()}, s), PROV)
            raise AssertionError("not stopped")
        except KeyboardInterrupt:                             # Ctrl-C, a CI timeout, a kill
            pass
        finally:
            PFM.read = was
        assert s == ["pinout"] and _ws(d)[KEY]["links"] == [T.TXT] and _ws(d)[KEY]["none"] == PROV["sha256"], _ws(d)
        ext, lines = pinout_lines(search_reader(d, {T.TXT: T.altera_txt()}, s), PROV)
        assert len(ext["pins"]) == 100 and s == ["pinout"] and _ws(d) == {KEY: T.TXT}, (lines, s)


def test_a_search_the_cost_cap_cuts_short_says_so_and_keeps_nothing():
    with tempfile.TemporaryDirectory() as d:
        s = []
        rd = search_reader(d, {}, s, found=())

        def cut(part, package, attempts, maker=None, kind="datasheet", refs=()):
            s.append(kind)
            rd._search_cut = True
            return []
        rd._search_links = cut
        ext, lines = pinout_lines(rd, PROV)
        assert ext["pins"] == [] and "web search: cut short by [datasheet] max_cost_usd before it found a link" in \
            lines[0] and _ws(d) == {}, (lines, _ws(d))


def few_balls():
    """What the datasheet itself names: the JTAG balls and the dedicated clock and control balls (8 of the 100)."""
    return [{"num": T.FBGA[96 + k], "name": n} for k, n in enumerate(T.JTAG)] + \
        [{"num": T.FBGA[i], "name": f"IO/{n}"} for i, n in T.OPT.items()]


SHEET_TEXT = [["MAX II Device Handbook: EPM240, EPM570, EPM1270 and EPM2210 devices",
               "Printed device pin-outs for MAX II devices are available on the website"]]


@lite
def test_a_second_read_of_the_datasheet_is_compared_only_with_the_balls_the_datasheet_names(monkeypatch):
    from ecadlib import crosscheck as CC
    from tests import test_datasheet as TD, test_datasheet_batch as TB
    from tests.test_ds_route import pdf_lines
    for second, held in ((few_balls(), False), ([dict(p, name="TCK") if p["name"] == "TMS" else p for p in few_balls()],
                                                True)):
        monkeypatch.setattr(D.Reader, "check_message", lambda self, job, model, headers, body, key, pages_sent=None,
                            s=second: (TD.message(T.bga_ext(s)), "sync"))
        api = TB.FakeAPI(answer=lambda p: TD.message(T.bga_ext(few_balls())))
        with tempfile.TemporaryDirectory() as d, TB.patched(api):
            rd = D.Reader(Path(d) / "out", Path(d) / "cache", key=TB.KEY, log=None, sleep=lambda s: None, poll=0,
                          http=TB.PdfHTTP({T.PAGE: T.HTML, T.SHEET: pdf_lines(SHEET_TEXT), T.TXT: T.altera_txt()}),
                          rules={"datasheet": {"cross_check": "auto", "web_search": False}})
            try:
                res = rd.read_now(rd.job("EPM240F100C5N", [(T.PAGE, "BOM")], "BGA-100"))
            except D.DatasheetError as e:                     # the datasheet's own balls read two ways: held
                assert held and "pin names read" in str(e) and "cross-check disagrees" in str(e), e
                continue
        assert not held, "a disagreement on the datasheet's own balls went through"
        cc = res["cross_check"]
        assert cc["status"] == "agreed" and cc["pins"] == "file" and cc["pins_file"] == T.TXT, cc
        assert len(res["symbol"]["pins"]) == 100 and CC.PINS_FILE in CC.summary_line(cc)
        assert "Check them against the file" in "\n".join(CC.report_md(cc))


@lite
def test_the_librarian_holds_file_pins_for_a_look_at_the_file(monkeypatch):
    from tests import test_datasheet as TD, test_datasheet_batch as TB, test_librarian as TL
    from tests.test_ds_route import pdf_lines
    bom = ("Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,LCSC Part Number,Description,Datasheet\n"
           f"U1,1,EPM240F100C5N,,Altera,EPM240F100C5N,,MAX II CPLD 100-ball FBGA,{T.PAGE}\n")
    monkeypatch.setattr(D.Reader, "check_message", lambda self, job, model, headers, body, key, pages_sent=None:
                        (TD.message(T.bga_ext(few_balls())), "sync"))
    api = TB.FakeAPI(answer=lambda p: TD.message(T.bga_ext(few_balls())))
    with tempfile.TemporaryDirectory() as d, TB.patched(api):
        http = TB.PdfHTTP({T.PAGE: T.HTML, T.SHEET: pdf_lines(SHEET_TEXT), T.TXT: T.altera_txt()})
        rd = D.Reader(Path(d) / "out", Path(d) / "cache", key=TB.KEY, http=http, log=None, sleep=lambda s: None, poll=0,
                      rules={"datasheet": {"cross_check": "auto"}})
        items, _ = TL.run(d, http=http, bom=bom, reader=rd, api_key=TB.KEY)
    it = items["EPM240F100C5N"]
    codes = [M.explain(r)["code"] for r in it.get("hold_reasons") or []]
    assert it["status"] == "held" and "datasheet.pinout_file" in codes and "crosscheck.disagree" not in codes, \
        (it["status"], it.get("hold_reasons"))
    line = ("verify: datasheet: the pins came from the maker's pin-out file https://www.maker.example/docs/epm240.txt "
            "(the file, column '100-Pin FBGA'): check it is this part's pin-out")
    e = M.explain(line)
    assert e["code"] == "datasheet.pinout_file" and "https://www.maker.example/docs/epm240.txt" in e["fix"], e
    assert "http" not in e["text"], e                            # (the link in the fix, never in the text)


def test_a_message_a_site_serves_at_a_files_link_is_never_taken_for_the_file():
    for body in (b"Too many requests - please try again later.", b'{"status": 404, "error": "document not found"}',
                 b'<?xml version="1.0"?><Error><Code>SlowDown</Code></Error>',
                 b"<script>document.cookie='bm=1';location.reload()</script><noscript>Enable JavaScript</noscript>",
                 b'\xef\xbb\xbf  {"pins": [\n\n\n\n]}'):
        assert P.kind(body) is None, body
    for u16 in (T.altera_txt().decode("cp1252").encode("utf-16"), b"\xfe\xff" + T.altera_txt().decode("cp1252").encode(
            "utf-16-be")):                                    # Excel's "Unicode Text": a BOM, a NUL in every other byte
        assert P.kind(u16) == "text"
        assert T.by_ball(P.read(u16, "EPM240F100C5N", ["F100"], 100, grid=T.FBGA))["A1"] == "IO1_A1"
    with tempfile.TemporaryDirectory() as d:                  # a rate-limit notice at the link: nothing kept as the
        s = []                                                # file, the link tried again for free
        ext, lines = pinout_lines(search_reader(d, {T.TXT: b"Too many requests - please try again later."}, s), PROV)
        assert ext["pins"] == [] and "not a file this reader can read" in lines[0], lines
        assert not list((Path(d) / "cache").rglob("*.file")) and _ws(d)[KEY]["links"] == [T.TXT], _ws(d)
        ext, lines = pinout_lines(search_reader(d, {T.TXT: T.altera_txt()}, s), PROV)
        assert len(ext["pins"]) == 100 and s == ["pinout"] and _ws(d) == {KEY: T.TXT}, (lines, s)


def one_row_xlsx(n):
    """A small workbook whose one row holds n cells, most of them past column 256."""
    ct = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
          'content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships'
          '+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" '
          'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override '
          'PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.'
          'spreadsheetml.worksheet+xml"/></Types>')
    pr = "http://schemas.openxmlformats.org/package/2006/relationships"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{pr}"><Relationship '
                   f'Id="rId1" Type="{r}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.'
                   f'openxmlformats.org/spreadsheetml/2006/main" xmlns:r="{r}"><sheets><sheet name="EPM240" sheetId="1" '
                   'r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{pr}">'
                   f'<Relationship Id="rId1" Type="{r}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://'
                   'schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1">'
                   + "<c><v>1</v></c>" * n + "</row></sheetData></worksheet>")
    return b.getvalue()


@lite
def test_a_workbook_row_of_more_cells_than_a_file_may_hold_is_never_parsed(monkeypatch):
    monkeypatch.setattr(P, "MAX_CELLS", 1000)
    assert P.tables(one_row_xlsx(5000)) == []                    # (openpyxl would build the whole row first)
    assert len(P.tables(one_row_xlsx(500))) == 1
    for n in range(65530, 65546, 3):                             # a cell's tag cut at a 1 MB chunk's end: counted once
        z = zipfile.ZipFile(io.BytesIO(one_row_xlsx(n)))
        assert P._xml_cells(z) == n, n


def test_a_long_run_of_pdf_text_refuses_its_page_at_a_cost_that_grows_with_its_length():
    def chars(text, x=10.0, w=1.0, h=8.0):
        return [(c, x + i * w, 0.0, x + (i + 1) * w, h, 0.0) for i, c in enumerate(text)]
    line = chars("Bank Number") + chars("Pad", x=80) + chars("IO1_A1/GCLK0", x=120) + \
        [(c, 10 + i * 2.0, 20.0, 11.5 + i * 2.0, 28.0, 0.0) for i, c in enumerate("100-Pin FBGA")]
    vertical = [(c, 300.0, 10 + i * 6.0, 306.0, 16 + i * 6.0, 1.5708) for i, c in enumerate("BANK")]
    for cs in (line, vertical, chars("A") + chars("B", x=12.5), chars(" lead space ")):
        assert [r[:6] for r in P._runs(cs)] == LT._runs_of(cs), cs[:3]   # (and each run's words' extents)
    assert P._runs(chars("Bank Number"))[0][6] == [(10.0, 14.0, "Bank"), (15.0, 21.0, "Number")]
    assert len(P._runs(chars("A1" * (P.MAX_RUN_CHARS // 2)))) == 1
    try:
        P._runs(chars("A1" * (P.MAX_RUN_CHARS // 2) + "A"))
        raise AssertionError("a run longer than a table cell was read")
    except ValueError:
        pass


class _Raw:
    def __init__(self):
        self.n = 0

    def read1(self, amt, decode_content=True):
        self.n += amt
        return b"x" * amt


class _Resp:
    def __init__(self, url):
        self.raw, self.status_code, self.headers, self.url = _Raw(), 200, {"content-type": "text/plain"}, url

    def close(self):
        pass


class _Endless:
    """A site whose 200 answer never ends, through requests' streaming path."""
    offline, min_interval = False, 0

    def __init__(self):
        self.log, self.last = [], None
        self.s = self

    def get(self, url, **kw):
        self.last = _Resp(url)
        return self.last


def test_a_files_download_stops_at_the_files_cap_and_a_part_makes_a_dozen_at_most():
    http = _Endless()
    with tempfile.TemporaryDirectory() as d:
        st = D.PdfStore(Path(d), http, sleep=lambda s: None)
        misses = []
        assert st.file_bytes("https://files.maker.example/epm240.txt", misses) is None and misses == ["too big"]
        assert http.last.raw.n < D.FILE_MAX + (1 << 20), http.last.raw.n      # never MAX_DOWNLOAD (64 MB)
        assert getattr(D._PUBLIC, "limit", None) is None                       # (a datasheet's own cap after it)
    # three product pages of three document pages of two bot checks each, and a search of four more
    pages = [f"https://www.maker.example/p{k}/epm240" for k in range(3)]
    bot = b"<!DOCTYPE html><html><body>Checking your browser...</body></html>"
    files = {}
    for k, p in enumerate(pages + ["https://www.maker.example/s"]):
        docs = [f"{p}/doc{i}" for i in range(4 if p.endswith("/s") else 3)]
        files[p] = ("<html><body>" + "".join(f'<a href="{u}">EPM240 Pin-Out</a>' for u in docs) + "</body></html>").encode()
        for u in docs:
            fs = [f"{u}/EPM240_pinout_{j}.txt" for j in range(2)]
            files[u] = ("<html><body>" + "".join(f'<a href="{f}">EPM240 pin-out {j}</a>' for j, f in enumerate(fs))
                        + "</body></html>").encode()
            files.update({f: bot for f in fs})
    search = [f"https://www.maker.example/s/doc{i}" for i in range(4)]
    with tempfile.TemporaryDirectory() as d:
        for _ in range(2):
            s = []
            rd = search_reader(d, files, s, found=search)
            rd._pinout_pins(dict(job(dict(PROV, url=T.SHEET)), url=T.SHEET, links=pages), T.bga_ext())
            assert len(rd.store.http.fetched) <= D.PINOUT_DOWNLOADS, len(rd.store.http.fetched)


def test_the_datasheets_own_link_is_never_downloaded_as_a_pinout_file():
    from tests import test_datasheet_batch as TB
    with tempfile.TemporaryDirectory() as d:
        s = []
        pdf = TB.pdf_with(["MAX II Device Handbook EPM240 EPM570 pin-out information"] * 3)
        rd = search_reader(d, {T.SHEET: pdf}, s, found=(T.SHEET,))       # the search gives the datasheet itself
        j = dict(job(dict(PROV, url=T.SHEET)), url=T.SHEET)
        ext, lines = rd._pinout_pins(j, T.bga_ext())
        assert rd.store.http.fetched == [] and ext["pins"] == [] and s == ["pinout"], rd.store.http.fetched
        assert KEY in _ws(d) and "links" not in _ws(d)[KEY], _ws(d)        # (searched: not paid for again)


def test_an_evals_replay_or_re_score_downloads_nothing_and_reads_the_saved_file():
    from ecadlib.eval import runner as ER
    from tests import test_datasheet_batch as TB
    rules = {"datasheet": {"web_search": True, "web_search_pinout": True, "cross_check": "off"}}
    j = dict(job(dict(PROV, url=T.SHEET, page_url=T.PAGE)), url=T.SHEET, links=[T.PAGE])
    with tempfile.TemporaryDirectory() as d:
        for kw in ({"replay": Path(d) / "rec"}, {"cached_only": True}):
            http = TB.PdfHTTP({T.PAGE: T.HTML, T.TXT: T.altera_txt()})
            rd = ER.EvalReader(Path(d) / "lib", Path(d) / "cache", TB.KEY, rules, http, log=lambda *a: None, **kw)
            rd._search_links = lambda *a, **k: (_ for _ in ()).throw(AssertionError("searched"))
            ext, lines = rd._pinout_pins(j, T.bga_ext())
            assert http.fetched == [] and ext["pins"] == [] and not (Path(d) / "lib" / "datasheet" /
                                                                     "web_search.json").exists(), http.fetched
            assert "no download for it: " in lines[0], lines
        http = TB.PdfHTTP({T.PAGE: T.HTML, T.TXT: T.altera_txt()})          # a live run: the product page's file
        live = ER.EvalReader(Path(d) / "lib", Path(d) / "cache", TB.KEY, rules, http, log=lambda *a: None)
        live._search_links = lambda *a, **k: []
        assert len(live._pinout_pins(j, T.bga_ext())[0]["pins"]) == 100
        before = (Path(d) / "lib" / "datasheet" / "web_search.json").read_text()
        http = TB.PdfHTTP({})                                               # a re-score of it: the file kept
        rs = ER.EvalReader(Path(d) / "lib", Path(d) / "cache", TB.KEY, rules, http, log=lambda *a: None, cached_only=True)
        ext, lines = rs._pinout_pins(j, T.bga_ext())
        assert len(ext["pins"]) == 100 and http.fetched == [], (lines, http.fetched)
        assert (Path(d) / "lib" / "datasheet" / "web_search.json").read_text() == before


def test_only_the_file_that_gave_the_pins_is_kept_on_disk():
    other = "https://www.maker.example/docs/epm570.txt"
    with tempfile.TemporaryDirectory() as d:
        s = []
        ext, _ = pinout_lines(search_reader(d, {other: T.altera_txt("EPM570"), T.TXT: T.altera_txt()}, s,
                                            found=(other, T.TXT)), PROV)
        assert len(ext["pins"]) == 100
        kept = [json.loads(p.read_text())["url"] for p in (Path(d) / "cache").rglob("*.file.json")]
        assert kept == [T.TXT], kept


# ---------------------------------------------------------------- a family datasheet's range of part numbers
FILL = " Features: low quiescent current, wide input range, thermal shutdown, small package, RoHS compliant."


def test_a_range_of_part_numbers_names_the_parts_between_its_ends_only():
    for text, part, want in (
            ("AD5272/74 1024-/256-Position Digital Rheostats", "AD5274BRMZ-100", True),
            ("AD5274/72 256-/1024-Position Digital Rheostats", "AD5272BRMZ-100", True),     # the pair, high first
            ("MAX22207-MAX22201 Brushed DC motor drivers", "MAX22203ATC+T", True),          # high to low
            ("ADM2587E/82E isolated RS-485 transceivers", "ADM2582EBRWZ", True),
            ("MAX22201-MAX22207Motor driver family", "MAX22203ATC+T", True),                 # no space after it
            ("MAX3221E-MAX3223 RS-232 transceivers", "MAX3222ECPN", True),                   # a suffix at one end
            ("LM2596-12 12 V fixed output", "LM2576T-ADJ", False),
            ("iCE40-1K device", "ICE40HX8K-BG121", False),
            ("LM2596-5.0 fixed output", "LM2595S-5.0", False),
            ("ADA4096-2 dual op amp", "ADA4094-2ARZ", False),
            ("MAX1617A/MAX1619 remote temperature sensors", "MAX1618MUB", False),           # two parts, not a range
            ("LM1117-33 3.3 V LDO", "LM1129", False),                                         # a voltage
            ("LT1084-5 5 V regulator", "LT1085CT", False)):
        assert D.mentions_part([text + FILL], part) is want, (text, part, want)
