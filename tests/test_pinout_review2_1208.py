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
