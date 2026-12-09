"""A maker's pin-out file read into the part's pins (ecadlib.pinout_files), strictly: 110-part benchmark 2026-12-07,
EPM240F100 / EPM1270M256 / ICE40HX8K-BG121 / M2GL090T-FG484 held with no symbol pins because their datasheets point
to such files. The fixtures copy the makers' layouts as far as they are known here (Altera's .txt / PDF header:
"Bank Number | Pad Number Orientation | Pin/Pad Function | Optional Function(s) | 100-Pin TQFP | 100-Pin FBGA |
100-Pin MBGA"); the balls and names are made up."""
import io

from ecadlib import footprint_adv as FA, pinout_files as P

ROWS = [FA.row_name(i) for i in range(10)]                    # A..K without I
FBGA = [f"{r}{c}" for r in ROWS for c in range(1, 11)]        # the 10 x 10 grid, row by row
MBGA = list(reversed(FBGA))                                   # another package of the same 100 pads
OPT = {12: "GCLK0", 14: "GCLK1", 43: "DEV_CLRn", 44: "DEV_OE"}
POWER = ["VCCIO1", "VCCIO1", "VCCIO1", "VCCIO2", "VCCIO2", "VCCIO2", "GNDIO", "GNDIO", "GNDIO", "GNDIO", "GNDIO",
         "GNDIO", "VCCINT", "VCCINT", "GNDINT", "GNDINT", "TMS", "TDI", "TCK", "TDO"]


def altera_rows():
    """[bank, pad, function, optional, tqfp, fbga, mbga] for 100 pads: 80 I/O, then power and JTAG."""
    out = []
    for pad in range(100):
        if pad < 80:
            out.append([f"B{1 if pad < 40 else 2}", str(pad), "IO", OPT.get(pad, ""), str(pad + 1), FBGA[pad], MBGA[pad]])
        else:
            out.append(["", str(pad), POWER[pad - 80], "", str(pad + 1), FBGA[pad], MBGA[pad]])
    return out


HEADER = ["Bank Number", "Pad Number Orientation", "Pin/Pad Function", "Optional Function(s)", "100-Pin TQFP",
          "100-Pin FBGA", "100-Pin MBGA"]


def altera_txt(device="EPM240 / EPM240G", rows=None):
    lines = [f'"Pin Information for the MAX II {device} Devices', 'Version 1.4"', "", "\t".join(HEADER)]
    lines += ["\t".join(r) for r in (rows or altera_rows())]
    lines += ["", "Notes:", "(1) This pin table is a made-up fixture."]
    return "\r\n".join(lines).encode("cp1252")


def by_ball(got):
    return {p["num"]: p["name"] for p in got["pins"]}


def test_the_altera_text_table_gives_the_fbga_column_with_kicads_io_names():
    got = P.read(altera_txt(), "EPM240F100C5N", ["F100"], 100, grid=FBGA)
    pins = by_ball(got)
    assert len(pins) == 100 and set(pins) == set(FBGA), len(pins)
    assert pins["A1"] == "IO1_A1" and pins[FBGA[45]] == f"IO2_{FBGA[45]}", pins["A1"]
    assert pins[FBGA[14]] == f"IO1_{FBGA[14]}/GCLK1" and pins[FBGA[43]] == f"IO2_{FBGA[43]}/DEV_CLRn"
    assert pins[FBGA[80]] == "VCCIO1" and pins[FBGA[99]] == "TDO"
    assert "100-Pin FBGA" in got["column"] and got["device"] == "EPM240", got
    # the same file for the Micro FineLine BGA part: its own column, never the FineLine one
    m = by_ball(P.read(altera_txt(), "EPM240M100C5N", ["M100"], 100))
    assert m[MBGA[0]] == f"IO1_{MBGA[0]}" and m[MBGA[99]] == "TDO"


def test_the_file_must_name_the_device():
    try:
        P.read(altera_txt("EPM570 / EPM570G"), "EPM240F100C5N", ["F100"], 100, grid=FBGA)
        raise AssertionError("read")
    except P.NotThisFile as e:
        assert "does not name EPM240" in str(e), e
    try:                                           # EPM2400 is another device, not a variant of EPM240
        P.read(altera_txt("EPM2400"), "EPM240F100C5N", ["F100"], 100, grid=FBGA)
        raise AssertionError("read")
    except P.NotThisFile as e:
        assert "does not name" in str(e), e
    # the link's words may name it ("iCE40 Pinout HX8K": the document's own word between family and density)
    assert P.names_device(["iCE40 Pinout HX8K"], "ICE40HX8K") and P.names_device(["M2GL090(T) FG484"], "M2GL090T")
    assert not P.names_device(["iCE40 Pinout HX4K"], "ICE40HX8K")


def test_every_ball_of_the_grid_once_or_no_pins():
    rows = altera_rows()
    rows[5][5] = rows[6][5]                        # one ball given twice
    try:
        P.read(altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, grid=FBGA)
        raise AssertionError("read")
    except P.NotThisFile as e:
        assert "given twice" in str(e), e
    rows = altera_rows()[:-1]                      # one ball missing from the table
    try:
        P.read(altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, grid=FBGA)
        raise AssertionError("read")
    except P.NotThisFile as e:
        assert "not the footprint's" in str(e) and "K10" in str(e), e
    try:                                           # no grid read: the package's ball count still holds
        P.read(altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100)
        raise AssertionError("read")
    except P.NotThisFile as e:
        assert "99 balls, the package has 100" in str(e), e
    rows = altera_rows()
    rows[90][2] = ""                               # a ball with no name
    try:
        P.read(altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, grid=FBGA)
        raise AssertionError("read")
    except P.NotThisFile as e:
        assert "no usable name" in str(e), e
    rows = altera_rows()
    rows[3][5] = "C2 (see note)"                   # a cell that is not a list of balls
    try:
        P.read(altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, grid=FBGA)
        raise AssertionError("read")
    except P.NotThisFile as e:
        assert "not a list of balls" in str(e), e


def test_two_columns_that_fit_the_package_give_no_pins():
    hdr = HEADER[:5] + ["100-Pin FBGA", "100-Pin FineLine BGA"]
    txt = altera_txt().replace("\t".join(HEADER).encode(), "\t".join(hdr).encode())
    try:
        P.read(txt, "EPM240F100C5N", ["F100"], 100, grid=FBGA)
        raise AssertionError("read")
    except P.NotThisFile as e:
        assert "all fit the package" in str(e), e


def lattice_xlsx(sheets):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in sheets:
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


BG = [f"{r}{c}" for r in [FA.row_name(i) for i in range(11)] for c in range(1, 12)]     # 11 x 11, A1..L11


def lattice_rows(density="HX8K"):
    rows = [[f"iCE40 {density} Pinout"], [], ["Pin Name", "Pin Type", "Bank", "CB132", "BG121", "CT256"]]
    for i, ball in enumerate(BG):
        name = "GND" if i % 10 == 9 else "VCC" if i % 10 == 8 else f"IOT_{200 + i}"
        rows.append([name, "PIO" if name.startswith("IO") else "PWR", i % 4, f"P{i}", ball, f"T{i % 16 + 1}"])
    return rows


def test_a_spreadsheet_pinout_gives_its_package_column():
    got = P.read(lattice_xlsx([("HX8K", lattice_rows())]), "ICE40HX8K-BG121", ["BG121"], 121, grid=BG)
    pins = by_ball(got)
    assert len(pins) == 121 and pins["A1"] == "IOT_200" and pins[BG[9]] == "GND", list(pins.items())[:3]
    assert "BG121" in got["column"] and "HX8K" in got["where"], got
    # a workbook of two densities: the sheet named for this one
    two = lattice_xlsx([("HX4K", lattice_rows("HX4K")), ("HX8K", lattice_rows())])
    assert by_ball(P.read(two, "ICE40HX8K-BG121", ["BG121"], 121, grid=BG)) == pins


def test_a_text_file_of_one_package_names_its_ball_column_pin():
    lines = ["Device/Package xc7a35tcsg324 9/18/2012 09:24:03", "",
             "Pin    Pin Name                Memory Byte Group  Bank  I/O Type  No-Connect"]
    grid = [f"{FA.row_name(i)}{c}" for i in range(18) for c in range(1, 19)]
    for i, ball in enumerate(grid):
        lines.append(f"{ball:<6} {('IO_L%dN_T0_35' % i) if i % 7 else 'GND':<23} {'NA':<18} {'35':<5} {'HR':<9} NA")
    data = "\n".join(lines + ["", "Total Number of Pins, 324"]).encode()
    got = P.read(data, "XC7A35T-1CSG324C", ["CSG324"], 324, grid=grid)
    assert len(got["pins"]) == 324 and by_ball(got)["A1"] == "GND" and by_ball(got)["A2"] == "IO_L1N_T0_35"


# a PDF of the table as Altera lays it out: the header over two lines, the pads in rows, a dedicated pin table whose
# ball lists run over two lines
def pdf_at(pages):
    import pypdf
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = pypdf.PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    fref = w._add_object(font)
    for runs in pages:
        page = w.add_blank_page(612, 792)
        cs = DecodedStreamObject()
        body = "".join(f"BT /F1 8 Tf 1 0 0 1 {x} {y} Tm ({t}) Tj ET\n" for x, y, t in runs)
        cs.set_data(body.encode("latin-1"))
        page[NameObject("/Contents")] = w._add_object(cs)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): fref})})
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


XS = [40, 90, 150, 220, 300, 370, 440]                         # the seven columns' left edges
DEDICATED = [("IO/GCLK0", 12), ("IO/GCLK1", 14), ("IO/GCLK2", 61), ("IO/GCLK3", 63), ("IO/DEV_OE", 42),
             ("IO/DEV_CLRn", 43)]                               # (name, index into the I/O balls)
JTAG = ["TMS", "TDI", "TCK", "TDO"]                             # balls 80..83
SUPPLY = {"GNDINT": 2, "GNDIO": 6, "VCCINT (1)": 2, "VCCIO1 (2)": 3, "VCCIO2 (2)": 3}   # balls 84..99, in this order


def altera_pdf_pages():
    """Altera's EPM240 pin-out PDF as it is laid out (read 12-08 from the real file; the balls here are made up):
    page 1 the dedicated pins, header on one line ("Dedicated Pin | 100-Pin TQFP | 100-Pin FBGA | 100-Pin MBGA"),
    the clock and JTAG pins named again ("IO/GCLK0", "TMS"), a supply's ball list broken after a comma, a "No Connect"
    row of dashes and a total row; then the I/O pins, header over two lines with the package names on the lower one,
    a VCCIO and an N.C. pad with no balls, the JTAG pins with theirs; then a pin definitions table."""
    head = [(40, 760, "Pin Information for the MAX II EPM240 / EPM240G Devices"), (40, 748, "Version 1.4")]
    opt = {i: n.split("/")[1] for n, i in DEDICATED}
    ded = head + [(x, 700, t) for x, t in zip([40] + XS[4:], ["Dedicated Pin", "100-Pin TQFP", "100-Pin FBGA",
                                                                "100-Pin MBGA"])]
    y = 686
    for n, i in DEDICATED:
        ded += [(40, y, n), (300, y, str(i + 1)), (370, y, FBGA[i]), (440, y, MBGA[i])]
        y -= 12
    for k, n in enumerate(JTAG):
        ded += [(40, y, n), (300, y, str(81 + k)), (370, y, FBGA[80 + k]), (440, y, MBGA[80 + k])]
        y -= 12
    b = 84
    for n, many in SUPPLY.items():
        idx = list(range(b, b + many))
        b += many
        cells = [", ".join(str(p + 1) for p in idx), ", ".join(FBGA[p] for p in idx), ", ".join(MBGA[p] for p in idx)]
        if many > 3:                               # the list breaks after its third entry, a comma left at the end
            ded += [(40, y, n)] + [(x, y, ", ".join(c.split(", ")[:3]) + ",") for x, c in zip(XS[4:], cells)]
            y -= 12
            ded += [(x, y, ", ".join(c.split(", ")[3:])) for x, c in zip(XS[4:], cells)]
        else:
            ded += [(40, y, n)] + [(x, y, c) for x, c in zip(XS[4:], cells)]
        y -= 12
    ded += [(40, y, "No Connect (N.C.)"), (300, y, "-"), (370, y, "-"), (440, y, "-"),
            (40, y - 12, "Total User I/O Pins"), (300, y - 12, "80"), (370, y - 12, "80"), (440, y - 12, "80"),
            (40, y - 40, "Notes:"), (40, y - 52, "(1) VCCINT is 3.3 V or 2.5 V for EPM240, 1.8 V for EPM240G.")]
    # the I/O pins, by pad: 80 I/O pads, the JTAG pins, and supply pads whose balls page 1 gives
    rows, io = [], 0
    for pad in range(100):
        if pad in (7, 44):
            rows.append(["B1", str(pad), "VCCIO1", "", "", "", ""])
        elif pad == 23:
            rows.append(["B1", str(pad), "N.C. (1)", "", "", "", ""])
        elif pad in (20, 21, 22, 24):
            k = (20, 21, 22, 24).index(pad)
            rows.append(["B1", str(pad), JTAG[k], "\u2014", str(81 + k), FBGA[80 + k], MBGA[80 + k]])
        elif io < 80:
            rows.append([f"B{1 if io < 40 else 2}", str(pad), "IO", opt.get(io, ""), str(io + 1), FBGA[io], MBGA[io]])
            io += 1
    while io < 80:
        rows.append([f"B{1 if io < 40 else 2}", str(100 + io), "IO", opt.get(io, ""), str(io + 1), FBGA[io], MBGA[io]])
        io += 1
    top = ["Bank", "Pad Number", "Pin/Pad", "Optional"]
    bottom = ["Number", "Orientation", "Function", "Function(s)", "100-Pin TQFP", "100-Pin FBGA", "100-Pin MBGA"]
    pages, runs = [ded], []
    for k, r in enumerate(rows):
        if k % 45 == 0:
            if runs:
                pages.append(runs)
            runs = head + [(x, 700, t) for x, t in zip(XS, top)] + [(x, 690, t) for x, t in zip(XS, bottom)]
            y = 676
        runs += [(x, y, t.replace("\u2014", "-")) for x, t in zip(XS, r) if t]
        y -= 12
    pages.append(runs)
    pages.append(head + [(40, 700, "Pin Name"), (150, 700, "Pin Type"), (300, 700, "Pin Description"),
                         (40, 686, "VCCIO[1..2]"), (150, 686, "Power"), (300, 686, "I/O supply voltage pins"),
                         (40, 674, "GNDIO"), (150, 674, "Ground"), (300, 674, "I/O ground pins")])
    return pages


def altera_pdf_names():
    want = {}
    opt = {i: n.split("/")[1] for n, i in DEDICATED}
    for i in range(80):
        want[FBGA[i]] = f"IO{1 if i < 40 else 2}_{FBGA[i]}" + (f"/{opt[i]}" if i in opt else "")
    for k, n in enumerate(JTAG):
        want[FBGA[80 + k]] = n
    b = 84
    for n, many in SUPPLY.items():
        for p in range(b, b + many):
            want[FBGA[p]] = n.split(" ")[0]
        b += many
    return want


def test_a_pdf_pinout_is_read_from_its_columns():
    got = P.read(pdf_at(altera_pdf_pages()), "EPM240F100C5N", ["F100"], 100, grid=FBGA)
    assert by_ball(got) == altera_pdf_names(), sorted(set(by_ball(got).items()) ^ set(altera_pdf_names().items()))[:8]
    # a ball the dedicated pins give another name than the I/O pins: no pins
    pages = altera_pdf_pages()
    pages[0] = [(x, y, "GCLK7" if t == "IO/GCLK0" else t) for x, y, t in pages[0]]
    try:
        P.read(pdf_at(pages), "EPM240F100C5N", ["F100"], 100, grid=FBGA)
        raise AssertionError("read")
    except P.NotThisFile as e:
        assert "under different names" in str(e), e


# a ball table as a datasheet sets it out: a centred FUNCTION heading over a wide column whose text starts flush left,
# well left of the heading; a description wrapped onto a second, tighter line; a "Multiple / NC" row at the row pitch
BALLS9 = ["A1", "A2", "A3", "B1", "B2", "B3", "C1", "C2", "C3"]


def ball_table_page(name_wraps=False):
    rows = [("A1", "GND", "", "Ground"), ("A2", "VCC", "", "Power Supply"), ("A3", "CLK", "I", "Serial Clock Input"),
            ("B1", "/CS", "I", "Chip Select Input"), ("B2", "DO (IO1)", "I/O", "Data Output"),
            ("B3", "DI (IO0)", "I/O", "Data Input (Data Input Output 0)"),
            ("C1", "/WP (IO2)", "I/O", "Write Protect Input (Data Input Output 2)"),
            ("C2", "/HOLD (IO3)", "I/O", "Hold or Reset Input"), ("C3", "/RESET", "I", "Reset Input")]
    runs = [(80, 660, "3.7 Ball Description XYZ123 BG9"), (88, 640, "BALL NO."), (161, 640, "PIN NAME"),
            (244, 640, "I/O"), (376, 640, "FUNCTION")]
    y = 622
    for ball, name, io, fn in rows:
        if name_wraps and ball == "C2":
            name, more = "/HOLD", "(IO3)"
        else:
            more = None
        runs += [(104, y, ball), (167, y, name), (278, y, fn)] + ([(249, y, io)] if io else [])
        if ball == "B2":                           # the description runs on, 9 pt below: the rows are 16 pt apart
            runs.append((278, y - 9, "(Data Input Output 1)"))
        if more:
            runs.append((167, y - 9, more))
        y -= 16
    runs += [(95, y, "Multiple"), (178, y, "NC"), (278, y, "No Connect"), (83, y - 30, "Notes:"),
             (87, y - 42, "1. IO0 and IO1 are used for Standard and Dual SPI instructions")]
    return [runs]


def test_a_pdf_ball_table_with_a_centred_heading_and_wrapped_lines():
    tabs = [t for t in P.tables(pdf_at(ball_table_page()), "x.pdf") if t["rows"][0][0] == "BALL NO."]
    assert len(tabs) == 1 and tabs[0]["title"].startswith("3.7 Ball Description"), tabs
    rows = tabs[0]["rows"]
    assert rows[1] == ["A1", "GND", "", "Ground"] and rows[3] == ["A3", "CLK", "I", "Serial Clock Input"], rows[:4]
    assert rows[5] == ["B2", "DO (IO1)", "I/O", "Data Output (Data Input Output 1)"], rows[5]
    assert rows[10] == ["Multiple", "NC", "", "No Connect"], rows[10:]
    got = P.read(pdf_at(ball_table_page()), "XYZ123BG9", ["BG9"], 9, grid=BALLS9)
    assert by_ball(got) == {"A1": "GND", "A2": "VCC", "A3": "CLK", "B1": "/CS", "B2": "DO (IO1)", "B3": "DI (IO0)",
                            "C1": "/WP (IO2)", "C2": "/HOLD (IO3)", "C3": "/RESET"}, by_ball(got)
    # a name broken over two lines is never joined into a name: no pins
    try:
        P.read(pdf_at(ball_table_page(name_wraps=True)), "XYZ123BG9", ["BG9"], 9, grid=BALLS9)
        raise AssertionError("read")
    except P.NotThisFile as e:
        assert "runs over two lines" in str(e), e


def test_a_file_that_is_not_a_table_gives_no_pins():
    for data in (b"<!DOCTYPE html><html><body>Pin-outs</body></html>", b"", b"\x89PNG\r\n\x1a\n...."):
        try:
            P.read(data, "EPM240F100C5N", ["F100"], 100)
            raise AssertionError("read")
        except P.NotThisFile as e:
            assert "could be read" in str(e), (data[:10], e)
    try:
        P.read(altera_txt(), "EPM240F100C5N", [], 100)
        raise AssertionError("read")
    except P.NotThisFile as e:
        assert "no package code" in str(e), e


# ---------------------------------------------------------------- the reader: a ball grid read with no ball map
PAGE = "https://www.maker.example/products/max-ii/epm240"
SHEET = "https://www.maker.example/docs/max2_handbook.pdf"
TXT = "https://www.maker.example/docs/epm240.txt"
HTML = (f'<html><body><h1>MAX II EPM240</h1><a href="/docs/max2_handbook.pdf" title="Datasheet">Datasheet</a>'
        f'<a href="/docs/epm570.txt">EPM570 Pin-Out (TXT)</a> <a href="/docs/epm240.txt">EPM240 Pin-Out (TXT)</a>'
        f'<a href="/products/epm240-kit">EPM240 Development Kit</a></body></html>').encode()


def bga_ext(pins=()):
    import copy
    from tests import test_datasheet as TD
    ext = copy.deepcopy(TD.GOOD)
    ext["package"].update(name="BGA-100_11.0x11.0mm_Layout10x10_P1.0mm", description="100-pin FineLine BGA",
                          package_type="bga", pin_count=100, pitch=TD.dim("e", None, 1.0, None), rows=10, cols=10,
                          body_length=TD.dim("D", 10.9, 11.0, 11.1), body_width=TD.dim("E", 10.9, 11.0, 11.1),
                          ball_diameter=TD.dim("b", 0.45, 0.5, 0.55), height_max=TD.dim("A", None, None, 1.55),
                          terminal_length=None, terminal_width=None, pins_left_right=None, pins_top_bottom=None,
                          exposed_pad=None, drawing="MO-192")
    ext["pins"] = [dict(p, page=1, type="io", side="left") for p in pins]
    ext["pin_table"] = {"page": 1, "figure": "none", "rows": len(ext["pins"])}
    ext["symbol_description"] = "MAX II CPLD, 240 logic elements, 100-pin FineLine BGA"
    return ext


def _read(files, ext=None, part="EPM240F100C5N"):
    import tempfile
    from tests import test_datasheet as TD, test_datasheet_batch as TB
    from tests.test_ds_route import pdf_lines, reader
    sheet = pdf_lines([["MAX II Device Handbook: EPM240, EPM570, EPM1270 and EPM2210 devices",
                        "Printed device pin-outs for MAX II devices are available on the website"]])
    api = TB.FakeAPI(answer=lambda p: TD.message(ext or bga_ext()))
    with tempfile.TemporaryDirectory() as d, TB.patched(api):
        rd = reader(d, dict({PAGE: HTML, SHEET: sheet}, **files))
        res = rd.read_now(rd.job(part, [(PAGE, "BOM")], "BGA-100"))
        return res, rd.store.http.fetched


def test_the_reader_takes_the_pins_from_the_pinout_file_the_product_page_lists():
    res, fetched = _read({TXT: altera_txt(), "https://www.maker.example/docs/epm570.txt": altera_txt("EPM570")})
    pins = {p["num"]: p["name"] for p in res["symbol"]["pins"]}
    assert len(pins) == 100 and pins["A1"] == "IO1_A1" and pins[FBGA[14]] == f"IO1_{FBGA[14]}/GCLK1", len(pins)
    assert pins[FBGA[80]] == "VCCIO1" and {p["side"] for p in res["symbol"]["pins"] if p["name"] == "GNDIO"} == {"bottom"}
    lines = [r for r in res["needs_review"] if "pin-out file" in r]
    assert lines and lines[0].startswith(f"the pins came from the maker's pin-out file {TXT} (the file, column "
                                         "'100-Pin FBGA'") and lines[0].endswith("check it is this part's pin-out"), lines
    assert not any(r.startswith("symbol: pins missing") for r in res["needs_review"]), res["needs_review"]
    assert "https://www.maker.example/docs/epm570.txt" not in fetched     # another density's file: never downloaded
    from ecadlib import librarian as L, messages as M
    assert L.UNSURE_READ.search(lines[0]) and M.explain(lines[0])["code"] == "datasheet.pinout_file"


def test_a_file_that_does_not_fit_leaves_the_pins_missing_and_says_why():
    rows = altera_rows()[:-1]                                  # a ball short of the read's 10 x 10 grid
    res, _ = _read({TXT: altera_txt(rows=rows)})
    assert res["symbol"]["pins"] == [], res["symbol"]["pins"][:3]
    miss = [r for r in res["needs_review"] if r.startswith("no pin-out file:")]
    assert miss and "not the footprint's" in miss[0] and "K10" in miss[0], res["needs_review"]
    assert any(r.startswith("symbol: pins missing") for r in res["needs_review"]), res["needs_review"]


def test_a_read_that_names_the_balls_itself_keeps_its_own_pins():
    own = [{"num": b, "name": f"P{b}"} for b in FBGA]
    res, fetched = _read({TXT: altera_txt()}, ext=bga_ext(own))
    assert {p["name"] for p in res["symbol"]["pins"]} == {f"P{b}" for b in FBGA}
    assert TXT not in fetched and not any("pin-out file" in r for r in res["needs_review"]), fetched
