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


XS = [40, 90, 150, 230, 320, 380, 440]                         # the seven columns' left edges


def altera_pdf_pages():
    head = [(40, 740, "Pin Information for the MAX II EPM240 / EPM240G Devices"), (40, 728, "Version 1.4")]
    top = ["Bank", "Pad Number", "Pin/Pad", "Optional", "100-Pin", "100-Pin", "100-Pin"]
    bottom = ["Number", "Orientation", "Function", "Function(s)", "TQFP", "FBGA", "MBGA"]
    pages, y, runs = [], 0, []
    for k, r in enumerate(altera_rows()[:80]):
        if k % 40 == 0:                            # a page: title, the two header lines, then 40 rows
            if runs:
                pages.append(runs)
            runs = head + [(x, 700, t) for x, t in zip(XS, top)] + [(x, 690, t) for x, t in zip(XS, bottom)]
            y = 676
        runs += [(x, y, t) for x, t in zip(XS, r) if t]
        y -= 12
    pages.append(runs)
    # the dedicated pins: name, then the pins of each package; GNDIO's lists run on to a second line
    ded = head + [(40, 700, "Dedicated Pin"), (40, 690, "Name/Function"), (320, 700, "100-Pin"), (320, 690, "TQFP"),
                  (380, 700, "100-Pin"), (380, 690, "FBGA"), (440, 700, "100-Pin"), (440, 690, "MBGA")]
    groups = {}
    for i, n in enumerate(POWER):
        groups.setdefault(n, []).append(80 + i)
    y = 676
    for n, pads in groups.items():
        cells = [", ".join(str(p + 1) for p in pads), ", ".join(FBGA[p] for p in pads), ", ".join(MBGA[p] for p in pads)]
        if len(pads) > 3:                          # the list breaks after its third entry, a comma left at the end
            first = [", ".join(c.split(", ")[:3]) + "," for c in cells]
            rest = [", ".join(c.split(", ")[3:]) for c in cells]
            ded += [(40, y, n + " (2)")] + [(x, y, t) for x, t in zip(XS[4:], first)]
            y -= 12
            ded += [(x, y, t) for x, t in zip(XS[4:], rest)]
        else:
            ded += [(40, y, n)] + [(x, y, t) for x, t in zip(XS[4:], cells)]
        y -= 12
    pages.append(ded)
    return pages


def test_a_pdf_pinout_is_read_from_its_columns():
    got = P.read(pdf_at(altera_pdf_pages()), "EPM240F100C5N", ["F100"], 100, grid=FBGA)
    pins = by_ball(got)
    assert len(pins) == 100, (len(pins), got["where"])
    assert pins["A1"] == "IO1_A1" and pins[FBGA[14]] == f"IO1_{FBGA[14]}/GCLK1", pins["A1"]
    gnd = [b for b, n in pins.items() if n == "GNDIO"]
    assert sorted(gnd) == sorted(FBGA[86:92]) and pins[FBGA[99]] == "TDO", gnd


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
