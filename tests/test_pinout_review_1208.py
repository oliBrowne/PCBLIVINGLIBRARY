"""The pin-out file finder's review cases (2026-12-08): files that must give no pins, searches that must not be billed
again, and files or pages that must not stop a read. Two independent reviews built each case against the first
version; every one of these gave a wrong pin, a billed search or a crash there.
"""
import io
import json
import re
import tempfile
from pathlib import Path

from ecadlib import datasheet as D, footprint_adv as FA, pinout_files as P
from tests import test_pinout_files_1208 as T
from tests.fixtures_lite import lite


def refused(data, part, codes, count, grid, *words):
    try:
        got = P.read(data, part, codes, count, grid=grid)
    except P.NotThisFile as e:
        assert all(w in str(e) for w in words), e
        return str(e)
    raise AssertionError(f"read from {got['where']}")


# ---------------------------------------------------------------- whose table it is
def test_a_table_is_read_only_when_its_own_heading_names_the_device():
    # another density's file whose notes say this one migrates to it
    lines = ['"Pin Information for the MAX II EPM570 / EPM570G Devices', 'Version 1.4"', "", "\t".join(T.HEADER)]
    lines += ["\t".join(r) for r in T.altera_rows()]
    lines += ["", "Notes:", "(1) The EPM570 and EPM240 devices in the F100 package support vertical migration."]
    refused("\r\n".join(lines).encode("cp1252"), "EPM240F100C5N", ["F100"], 100, T.FBGA, "heading does not name EPM240")
    # the same in a PDF, the note on its first page
    pages = [[(x, y, t.replace("EPM240 / EPM240G", "EPM570 / EPM570G")) for x, y, t in pg] for pg in T.altera_pdf_pages()]
    pages[0].append((40, 60, "(2) For EPM240 devices, see the EPM240 pin-out."))
    refused(T.pdf_at(pages), "EPM240F100C5N", ["F100"], 100, T.FBGA, "heading does not name EPM240")
    # a letter after the device is another device (MAX IIZ EPM240Z is not MAX II EPM240), unless it starts the code
    refused(T.altera_txt("EPM240Z"), "EPM240M100C5N", ["M100"], 100, T.MBGA, "heading does not name EPM240")
    for text, device in (("Pin Information for the MAX IIZ EPM240Z Device", "EPM240"), ("M2GL090T FG484", "M2GL090"),
                         ("MPF100TS FCG484", "MPF100T"), ("10M08SA", "10M08S"), ("EPM2400", "EPM240")):
        assert not P.names_device([text], device), (text, device)
    assert P.names_device(["Device/Package xc7a35tcsg324"], "XC7A35T", ["CSG324"])
    assert P.names_device(["Pin Information for the MAX II EPM240 / EPM240G Devices"], "EPM240")
    # a heading that names two densities: which rows are whose is not said
    two = T.lattice_rows()
    two[0] = ["iCE40 HX4K / iCE40 HX8K Pinout"]
    refused(T.lattice_xlsx([("HX8K", two)]), "ICE40HX8K-BG121", ["BG121"], 121, T.BG, "another device of the family")


def test_a_workbook_never_reads_another_densitys_sheet_in_place_of_its_own():
    hx4 = T.lattice_rows("HX4K")
    for r in hx4[3:]:
        r[0] = r[0].replace("IOT_", "IOB_")
    hx8 = T.lattice_rows()
    hx8[10][4] = hx8[10][4] + " (see note 2)"                    # one cell of this density's sheet does not read
    refused(T.lattice_xlsx([("HX4K", hx4), ("HX8K", hx8)]), "ICE40HX8K-BG121", ["BG121"], 121, T.BG,
            "sheet HX8K", "is not a list of balls")
    hx8 = T.lattice_rows()
    hx8[2] = ["Pin Name", "Pin Type", "Bank", "CB132", "BGA-121", "CT256"]   # its column named another way
    refused(T.lattice_xlsx([("HX4K", hx4), ("HX8K", hx8)]), "ICE40HX8K-BG121", ["BG121"], 121, T.BG,
            "sheet HX4K: its heading does not name ICE40HX8K")


def m2gl_sheet(pkg, salt, bad=False):
    grid = [f"{FA.row_name(i)}{c}" for i in range(22) for c in range(1, 23)]
    rows = [[f"M2GL090T {pkg} Package Pin Assignment Table"], [], ["Pin Number", "Function", "Bank Number"]]
    for i, ball in enumerate(grid):
        rows.append([ball + (" (1)x" if bad and i == 200 else ""), "VSS" if i % 9 == 0 else f"MSIO{(i * salt) % 997}PB{i % 8}",
                     str(i % 8)])
    return rows, grid


def test_a_generic_pin_column_is_the_packages_only_under_a_heading_that_names_the_package():
    fcv, grid = m2gl_sheet("FCV484", 7)
    fg, _ = m2gl_sheet("FG484", 3, bad=True)
    refused(T.lattice_xlsx([("FCV484", fcv), ("FG484", fg)]), "M2GL090T-FG484", ["FG484"], 484, grid,
            "sheet FG484", "is not a list of balls")
    fg, _ = m2gl_sheet("FG484", 3)
    got = P.read(T.lattice_xlsx([("FCV484", fcv), ("FG484", fg)]), "M2GL090T-FG484", ["FG484"], 484, grid=grid)
    assert got["where"] == "sheet FG484" and T.by_ball(got)[grid[1]] == "MSIO3PB1", got["where"]
    # a heading that names another package of as many balls beside this one: its generic column is neither's
    both, _ = m2gl_sheet("FG484 / FCV484", 3)
    refused(T.lattice_xlsx([("M2GL090T", both)]), "M2GL090T-FG484", ["FG484"], 484, grid, "no header")


# ---------------------------------------------------------------- what a PDF table may not hide
def wrapped_opt(align):
    """The Altera fixture's I/O pages, ball D1's Optional Function(s) over two lines ("DIFFIO_L1p," / "DEV_CLRn"),
    set at the top of its row (the second line under it) or at the bottom (Excel's way: the first line above it)."""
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
            runs, y = head + [(x, 700, t) for x, t in zip(T.XS, top)] + [(x, 690, t) for x, t in zip(T.XS, bottom)], 676
        if r[5] == T.FBGA[30]:
            if align == "bottom":
                runs += [(T.XS[3], y, "DIFFIO_L1p,")]
                y -= 9
                runs += [(x, y, t) for x, t in zip(T.XS, r) if t] + [(T.XS[3], y, "DEV_CLRn")]
            else:
                runs += [(x, y, t) for x, t in zip(T.XS, r) if t] + [(T.XS[3], y, "DIFFIO_L1p,"), (T.XS[3], y - 9, "DEV_CLRn")]
                y -= 9
        else:
            runs += [(x, y, t) for x, t in zip(T.XS, r) if t]
        y -= 12
    pages.append(runs)
    return [base[0]] + pages + [base[-1]]


def test_a_cell_a_pdf_wraps_over_two_lines_gives_no_pins():
    for align in ("top", "bottom"):
        e = refused(T.pdf_at(wrapped_opt(align)), "EPM240F100C5N", ["F100"], 100, T.FBGA, "page 2", T.FBGA[30])
        assert "two lines" in e, (align, e)
    # a name wrapped at the bottom of its row (its first half on a line above the ball's, nearer the row above)
    runs = T.ball_table_page()[0]
    at = next(y for x, y, t in runs if t == "C2")
    runs = [(x, y, t) for x, y, t in runs if t != "/HOLD (IO3)"] + [(167, at + 9, "/HOLD"), (167, at, "(IO3)")]
    refused(T.pdf_at([runs]), "XYZ123BG9", ["BG9"], 9, T.BALLS9, "two lines")


def test_a_bank_given_once_for_its_rows_gives_no_pins():
    rows = T.altera_rows()
    for i, r in enumerate(rows):
        if i not in (0, 40):                                     # the bank cell merged over its rows: only the first
            r[0] = "" if r[2] == "IO" else r[0]
    refused(T.altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, T.FBGA, "bank the file does not give")


def pdf_sized(pages):
    """pdf_at with each run's own size: (x, y, text, size)."""
    import pypdf
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = pypdf.PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    fref = w._add_object(font)
    for runs in pages:
        page = w.add_blank_page(612, 792)
        cs = DecodedStreamObject()
        cs.set_data("".join(f"BT /F1 {s} Tf 1 0 0 1 {x} {y} Tm ({t}) Tj ET\n" for x, y, t, s in runs).encode("latin-1"))
        page[NameObject("/Contents")] = w._add_object(cs)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): fref})})
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def test_a_raised_footnote_digit_is_no_part_of_a_name():
    pages = T.altera_pdf_pages()
    first = []
    for x, y, t in pages[0]:
        first += [(x, y, "VCCINT", 8), (x + 30.2, y + 2.5, "1", 5)] if t == "VCCINT (1)" else [(x, y, t, 8)]
    got = P.read(pdf_sized([first] + [[(x, y, t, 8) for x, y, t in pg] for pg in pages[1:]]), "EPM240F100C5N",
                 ["F100"], 100, grid=T.FBGA)
    assert {n for n in T.by_ball(got).values() if n.startswith("VCCINT")} == {"VCCINT"}
    # a digit of the name's own size, or a small raised one with more of the word after it, stays
    def chars(spec):                                             # (char, left, bottom, right, top, angle)
        return [(c, 10 + 5 * i, b, 14 + 5 * i, b + h, 0) for i, (c, b, h) in enumerate(spec)]
    assert "".join(c[0] for c in P._drop_raised(chars([("V", 0, 8), ("C", 0, 8), ("C", 0, 8), ("1", 0, 8)]))) == "VCC1"
    assert "".join(c[0] for c in P._drop_raised(chars([("X", 0, 8), ("2", 3, 5), ("Y", 0, 8)]))) == "X2Y"
    assert "".join(c[0] for c in P._drop_raised(chars([("X", 0, 8), ("2", 3, 5), (" ", 0, 8)]))) == "X "


def test_a_symbol_column_is_the_name_and_a_description_is_not():
    rows = [["XYZ123 BG9 ball assignment"], ["Ball", "Symbol", "Type", "Pin Description"]]
    for b, s, d in [("A1", "VSS", "Ground"), ("A2", "VDD", "Supply"), ("A3", "SCK", "Serial clock"),
                    ("B1", "CS#", "Chip select"), ("B2", "SO", "Data out"), ("B3", "SI", "Data in"),
                    ("C1", "WP#", "Write protect"), ("C2", "HOLD#", "Hold"), ("C3", "RESET#", "Reset")]:
        rows.append([b, s, "I", d])
    got = P.read(T.lattice_xlsx([("XYZ123", rows)]), "XYZ123BG9", ["BG9"], 9, grid=T.BALLS9)
    assert T.by_ball(got)["A1"] == "VSS" and T.by_ball(got)["C3"] == "RESET#", T.by_ball(got)


def test_a_space_aligned_name_as_wide_as_its_column_is_cut_at_the_column():
    lines = ["Device/Package xc7a35tcsg324 9/18/2012 09:24:03", "",
             "Pin    Pin Name                Memory Byte Group  Bank  I/O Type  No-Connect"]
    grid = [f"{FA.row_name(i)}{c}" for i in range(18) for c in range(1, 19)]
    for i, ball in enumerate(grid):
        name = "IO_L24N_T3_RS0_FCS_B_14" if ball == "B2" else ("IO_L%dN_T0_35" % i) if i % 7 else "GND"
        lines.append(f"{ball:<6} {name:<23} {'0':<18} {'35':<5} {'HR':<9} NA")
    data = "\n".join(lines + ["", "Total Number of Pins, 324"]).encode()
    assert T.by_ball(P.read(data, "XC7A35T-1CSG324C", ["CSG324"], 324, grid=grid))["B2"] == "IO_L24N_T3_RS0_FCS_B_14"
    # a cell across a column's start with no space there: no pins
    lines[3 + grid.index("B3")] = f"{'B3':<6} {'IO_L1N_T0_35_LONGER_NAME_OF_IT':<23}{'0':<18} {'35':<5} {'HR':<9} NA"
    refused("\n".join(lines).encode(), "XC7A35T-1CSG324C", ["CSG324"], 324, grid, "across two of the header's columns")


# ---------------------------------------------------------------- a file that must not take the reader down
def test_a_hostile_file_is_refused_with_its_size_kept_small():
    wide = ("EPM240 pin-out\n" + "A  " * 20_000 + "\n" + "x  y\n" * 2000).encode()
    assert max(len(r) for t in P.tables(wide) for r in t["rows"]) <= P.MAX_COLS
    refused(wide, "EPM240F100C5N", ["F100"], 100, None)
    big = ('1,"' + "x" * 140_000 + '",,A1\n').encode()
    refused(b"EPM240 pin-out\nBank,Pin Name,Optional Function,100-Pin FBGA\n" + big, "EPM240F100C5N", ["F100"], 100, None)
    refused(b"x" * (P.MAX_BYTES + 1), "EPM240F100C5N", ["F100"], 100, None, "could be read")
    import contextlib
    out = io.StringIO()
    with contextlib.redirect_stdout(out):                       # a broken .xls: xlrd says nothing on stdout (the MCP
        bad = bytearray(512)                                    # server's protocol stream)
        bad[:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        refused(bytes(bad) + b"\x00" * 700, "EPM240F100C5N", ["F100"], 100, None)
    assert out.getvalue() == "", out.getvalue()


def test_a_product_pages_links_are_one_per_file_on_its_own_server():
    base = "https://www.maker.example/products/epm240"
    hrefs = ["https://www.maker.example:8443/EPM240-pinout.txt", "//evil.example/EPM240-pinout.txt",
             "/docs/EPM240 Pinout.txt", "/docs/EPM240%20Pinout.txt#top", "https://www.maker.example/docs/EPM240-pinout.txt#a",
             "https://www.maker.example/docs/EPM240-pinout.txt#b"]
    got = [u for u, _ in P.page_links("".join(f'<a href="{h}">EPM240 Pin-Out</a>' for h in hrefs), base, "EPM240", ["F100"])]
    assert got == ["https://www.maker.example/docs/EPM240%20Pinout.txt",
                   "https://www.maker.example/docs/EPM240-pinout.txt"], got


# ---------------------------------------------------------------- the reader: which files, how often a search
def test_the_reader_takes_the_devices_file_when_another_devices_is_listed_first():
    z = "https://www.maker.example/docs/epm240z.txt"
    html = (b'<html><body><h1>MAX II EPM240</h1><a href="/docs/max2_handbook.pdf">Datasheet</a>'
            b'<a href="/docs/epm240z.txt">EPM240Z Pin-Out (TXT)</a> <a href="/docs/epm240.txt">EPM240 Pin-Out (TXT)</a>'
            b'</body></html>')
    zrows = T.altera_rows()
    zrows[5][2] = "VCCINT"
    res, _ = T._read({T.PAGE: html, z: T.altera_txt("EPM240Z", rows=zrows), T.TXT: T.altera_txt()})
    pins = {p["num"]: p["name"] for p in res["symbol"]["pins"]}
    assert pins[T.FBGA[5]] == f"IO1_{T.FBGA[5]}", pins.get(T.FBGA[5])
    assert any(T.TXT in r for r in res["needs_review"] if r.startswith("the pins came from"))


def test_two_files_of_the_device_that_give_different_pins_give_none():
    other = "https://www.maker.example/docs/epm240_rev2.txt"
    html = (b'<html><body><h1>MAX II EPM240</h1><a href="/docs/max2_handbook.pdf">Datasheet</a>'
            b'<a href="/docs/epm240.txt">EPM240 Pin-Out (TXT)</a>'
            b'<a href="/docs/epm240_rev2.txt">EPM240 Pin-Out rev 2 (TXT)</a></body></html>')
    rows = T.altera_rows()
    rows[3][2] = "VCCIO1"
    res, _ = T._read({T.PAGE: html, other: T.altera_txt(rows=rows), T.TXT: T.altera_txt()})
    assert res["symbol"]["pins"] == [], res["symbol"]["pins"][:2]
    assert any("give it different pins" in r for r in res["needs_review"]), res["needs_review"]


def search_reader(d, files, searches, found=(T.TXT,), offline=False, **ds):
    from tests import test_datasheet_batch as TB
    from tests.test_ds_route import no_cross_check
    http = TB.PdfHTTP(files)
    http.offline = offline
    rd = D.Reader(Path(d) / "out", Path(d) / "cache", key=TB.KEY, http=http, log=None, sleep=lambda s: None, poll=0,
                  rules=no_cross_check({"datasheet": {"web_search": True, "web_search_pinout": True, **ds}}))

    def search(part, package, attempts, maker=None, kind="datasheet", refs=()):
        searches.append(kind)
        rd._search_cut = False
        return list(found)
    rd._search_links = search
    return rd


def job(prov):
    return {"part": "EPM240F100C5N", "url": "https://x.example/ds.pdf", "links": [], "base_prov": prov,
            "package": "BGA-100", "src_hash": prov.get("sha256") or "url0123"}


def pinout_lines(rd, prov):
    return rd._pinout_pins(job(prov), T.bga_ext())


def test_a_pinout_search_is_billed_once_whatever_it_found():
    for prov in ({"url": "https://x.example/ds.pdf", "sent_as": "url"}, {"sha256": "ab" * 32}):
        with tempfile.TemporaryDirectory() as d:
            s = []
            for _ in range(3):                                    # a file that does not read: searched once
                ext, lines = pinout_lines(search_reader(d, {T.TXT: b"no table here"}, s), prov)
                assert ext["pins"] == [] and lines and lines[0].startswith("no pin-out file:"), lines
            assert s == ["pinout"], s
            ws = json.loads((Path(d) / "out" / "datasheet" / "web_search.json").read_text())
            assert ws["EPM240F100C5N pin-out file"]["none"] == (prov.get("sha256") or "url0123"), ws


def test_a_file_a_search_found_is_kept_through_an_offline_run_and_a_site_that_is_down():
    prov = {"sha256": "ab" * 32}
    with tempfile.TemporaryDirectory() as d:
        s = []
        ext, lines = pinout_lines(search_reader(d, {T.TXT: T.altera_txt()}, s), prov)
        assert len(ext["pins"]) == 100 and lines[0].startswith("the pins came from"), lines
        ws = Path(d) / "out" / "datasheet" / "web_search.json"
        assert json.loads(ws.read_text()) == {"EPM240F100C5N pin-out file": T.TXT}
        ext, lines = pinout_lines(search_reader(d, {}, s, offline=True), prov)   # kept on disk: read offline too
        assert len(ext["pins"]) == 100, lines
        import shutil
        shutil.rmtree(Path(d) / "cache")                          # no copy on disk; the site answers 503
        ext, lines = pinout_lines(search_reader(d, {T.TXT: 503}, s), prov)
        assert ext["pins"] == [] and "could not be downloaded (failed)" in lines[0], lines
        assert s == ["pinout"] and json.loads(ws.read_text()) == {"EPM240F100C5N pin-out file": T.TXT}
        ext, lines = pinout_lines(search_reader(d, {T.TXT: 404}, s, found=()), prov)   # gone: searched for again
        assert s == ["pinout", "pinout"], s


def test_no_pinout_search_for_an_assistants_read_or_with_its_switch_off():
    for ds in ({"reader": "assistant"}, {"web_search_pinout": False}, {"web_search": False}):
        with tempfile.TemporaryDirectory() as d:
            s = []
            rd = search_reader(d, {T.TXT: T.altera_txt()}, s, **ds)
            if ds.get("reader") == "assistant":
                from ecadlib import ds_assistant as DA
                rd.assistant = DA.root(Path(d) / "out")
            ext, lines = pinout_lines(rd, {"sha256": "ab" * 32})
            assert s == [] and ext["pins"] == [], (ds, s)
    assert D.SETTINGS["web_search_pinout"] is True
    from ecadlib import rules as RU
    assert RU.DEFAULTS["datasheet"]["web_search_pinout"] is True


@lite
def test_one_run_with_no_billed_search_turns_the_pinout_search_off(monkeypatch):
    monkeypatch.setenv("ECADLIB_NO_WEB_SEARCH", "1")
    assert D.settings({"datasheet": {"web_search": True, "web_search_pinout": True}})["web_search_pinout"] is False


def test_the_datasheet_link_is_never_downloaded_again_as_a_product_page():
    with tempfile.TemporaryDirectory() as d:
        s = []
        rd = search_reader(d, {T.TXT: T.altera_txt()}, s, web_search=False)
        j = dict(job({"sha256": "ab" * 32, "url": T.SHEET}), links=[T.SHEET, "https://cdn.example/other.PDF?x=1"])
        rd._pinout_pins(j, T.bga_ext())
        assert rd.store.http.fetched == [], rd.store.http.fetched


def test_a_reader_that_breaks_never_stops_the_read():
    import ecadlib.pinout_files as PFM
    was = PFM.read

    def boom(*a, **k):
        raise MemoryError("a file too big to read")
    PFM.read = boom
    try:
        with tempfile.TemporaryDirectory() as d:
            ext, lines = pinout_lines(search_reader(d, {T.TXT: T.altera_txt()}, []), {"sha256": "ab" * 32})
    finally:
        PFM.read = was
    assert ext["pins"] == [] and "not read (MemoryError)" in lines[0], lines
    from ecadlib import messages as M
    assert M.explain(lines[0])["code"] == "datasheet.pinout_missing"


def test_a_link_with_a_space_is_written_so_its_review_line_explains():
    url = "https://www.maker.example/docs/EPM240 Pinout.txt"
    with tempfile.TemporaryDirectory() as d:
        ext, lines = pinout_lines(search_reader(d, {url: T.altera_txt()}, [], found=(url,)), {"sha256": "ab" * 32})
    from ecadlib import librarian as L, messages as M
    assert "EPM240%20Pinout.txt" in lines[0] and M.explain(lines[0])["code"] == "datasheet.pinout_file", lines
    assert L.UNSURE_READ.search(lines[0])


def test_a_downloaded_file_is_kept_on_disk_and_a_dead_link_said_so():
    from tests.test_datasheet_downloads import Scripted
    with tempfile.TemporaryDirectory() as d:
        http = Scripted({T.TXT: [T.altera_txt()], "https://www.maker.example/gone.txt": [404]})
        st = D.PdfStore(d, http, sleep=lambda s: None)
        assert st.file_bytes(T.TXT)[0] == T.altera_txt()
        st.keep_file(T.TXT, T.altera_txt())                    # (the file that gave a part's pins)
        assert st.file_bytes(T.TXT)[0] == T.altera_txt()
        assert http.fetched.count(T.TXT) == 1, http.fetched
        misses = []
        assert st.file_bytes("https://www.maker.example/gone.txt", misses) is None and misses == ["gone"]
        big = D.PdfStore(d, Scripted({"https://www.maker.example/big.txt": [b"x" * (D.FILE_MAX + 1)]}), sleep=lambda s: None)
        misses = []
        assert big.file_bytes("https://www.maker.example/big.txt", misses) is None and misses == ["too big"]
        assert re.fullmatch(r"[0-9a-f]{24}\.file(?:\.json)?", sorted(p.name for p in (Path(d) / "datasheets").iterdir())[0])
