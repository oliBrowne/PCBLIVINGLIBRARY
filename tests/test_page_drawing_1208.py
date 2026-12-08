"""A connector maker's datasheet can be a product sheet with photos only, its drawing a PDF of its own that the
product page the BOM links lists beside it (Neutrik, 110-part benchmark 2026-12-08: NC3FBH2-DA's page links
"st-nc3fbh2-da.PDF" or "NC3FBH2-DA-3.pdf" next to its product sheet, 3D model, certificates, manuals and a catalogue
section). The page is read again (no search, nothing billed) and the drawing named for the part is appended like an
outline document. The page and the PDFs are SYNTHETIC, laid out like Neutrik's, not copies."""
import tempfile, time

from ecadlib import outline_docs as OD
from tests import test_datasheet_batch as TB
from tests.fixtures_lite import lite
from tests.test_ds_route import pdf_lines, reader

PAGE = "https://www.maker.example/en/product/nc3fbh2-da"
SHEET = "https://www.maker.example/en/product/nc3fbh2-da.pdf"
DRAWING = "https://www.maker.example/media/1236/download/st-nc3fbh2-da.PDF?attachment"
HTML = f"""<html><body><h1>NC3FBH2-DA</h1>
<a href="/en/product/nc3fbh2-da.pdf" title="Datasheet">Datasheet</a>
<a href="/media/1234/download/3D_NC3FBH2-DA.pdf">3D model</a>
<a href="/media/1235/download/Certificate_RoHS_NC3FBH2-DA.pdf">RoHS certificate</a>
<a href="/media/1240/download/NC3FBH2-B.pdf">NC3FBH2-B drawing</a>
<a class="dl" href="/media/1236/download/st-nc3fbh2-da.PDF?attachment"><span>Drawing</span></a>
<a href="/media/1237/download/NC3FBH2-DA-3.pdf">Document</a>
<a href="/media/1238/download/01 NEUTRIK Section XLR PG.pdf">Catalogue NC3FBH2-DA</a>
<a href="/media/1241/download/Product Manual NC3FBH2-DA.pdf">Manual</a>
<a href="https://mirror.other.example/NC3FBH2-DA-drawing.pdf">elsewhere</a>
</body></html>""".encode()
SHEET_PDF = pdf_lines([["NC3FBH2-DA", "B Series, 3 pole female XLR receptacle, horizontal PCB mount",
                        "Features: asymmetric push, separate ground contact", "Applications: mixing consoles"]])
DRAWING_PDF = pdf_lines([[]])                                      # an image-only drawing: no text to read


def test_the_page_lists_the_parts_own_drawing_first():
    got = OD.page_drawings(HTML, PAGE, "NC3FBH2-DA", have=[SHEET])
    assert got == [DRAWING, "https://www.maker.example/media/1237/download/NC3FBH2-DA-3.pdf"], got
    # never a sibling's drawing, a 3D model, a certificate, a catalogue, a manual, another site or the sheet itself
    assert OD.page_drawings(HTML, PAGE, "NC3FBH2-B", have=[SHEET]) == \
        ["https://www.maker.example/media/1240/download/NC3FBH2-B.pdf"]
    assert OD.page_drawings(HTML, PAGE, "NC3", have=[SHEET]) == []          # too short to tie a file to the part
    assert OD.page_drawings(b"<html></html>", PAGE, "NC3FBH2-DA") == []


def test_the_reader_appends_the_drawing_the_product_page_lists():
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, {PAGE: HTML, SHEET: SHEET_PDF, DRAWING: DRAWING_PDF})
        j = rd.job("NC3FBH2-DA", [(PAGE, "BOM")], None)
        assert j["prov"]["page_url"] == PAGE and j["prov"]["url"] == SHEET, j["prov"]
        assert j["prov"]["outline"] == [{"code": "st-nc3fbh2-da.PDF", "from": DRAWING, "first_page": 2}], j["prov"]
        from ecadlib import messages as M                  # the review line names the drawing's file and its link
        line = f"the package drawing came from st-nc3fbh2-da.PDF ({DRAWING}), appended from page 2: check it is"
        assert M.explain(line)["code"] == "datasheet.outline_doc", M.explain(line)
        # the page is the copy kept when the BOM's link was followed, with where it was served from
        assert rd.store.page_html(PAGE) == (HTML.decode(), PAGE)
        assert rd.store.http.fetched.count(PAGE) == 1, rd.store.http.fetched


def test_a_drawing_that_is_not_one_is_named_for_the_review():
    long_doc = pdf_lines([["NC3FBH2-DA catalogue page"]] * 12)
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, {PAGE: HTML, SHEET: SHEET_PDF, DRAWING: long_doc})
        j = rd.job("NC3FBH2-DA", [(PAGE, "BOM")], None)
        assert "outline" not in j["prov"], j["prov"]
        miss = j["prov"]["outline_missing"]
        assert len(miss) == 1 and "the product page's drawing was not used" in miss[0] and "12 pages" in miss[0], miss


def test_no_page_no_drawing_search():
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, {SHEET: SHEET_PDF, DRAWING: DRAWING_PDF})          # the BOM links the sheet itself
        j = rd.job("NC3FBH2-DA", [(SHEET, "BOM")], None)
        assert "outline" not in j["prov"] and "outline_missing" not in j["prov"], j["prov"]
        assert DRAWING not in rd.store.http.fetched, rd.store.http.fetched


def test_a_bad_link_on_the_page_is_skipped_not_a_crash():
    # review 2026-12-08: urljoin / urlparse raise ValueError on a malformed host ("http://[::1/..."): one such link
    # on the page took every other link with it
    html = HTML.replace(b'<a class="dl"', b'<a href="http://[::1/NC3FBH2-DA.pdf">bad</a>\n<a href="https://[zz/NC3FBH2-DA-'
                                          b'drawing.pdf">bad</a>\n<a class="dl"')
    assert OD.page_drawings(html, PAGE, "NC3FBH2-DA", have=[SHEET])[0] == DRAWING


def test_only_the_pages_own_host_and_the_whole_part_number():
    # review 2026-12-08: NC3FBH2's page can list NC3FBH2-DA's drawing ("NC3FBH2" is in its name, but the "-DA" after it
    # makes it another part), and a host that only shares the last two labels (files.maker.example; any .co.uk site
    # for a maker on .co.uk) is another site
    page = "https://www.maker.example/en/product/nc3fbh2"
    html = b"""<a href="/media/1/st-nc3fbh2-da.PDF">Drawing</a> <a href="/media/2/NC3FBH2-DA-3.pdf">Document</a>
    <a href="/media/3/NC3FBH2-B.pdf">NC3FBH2-B drawing</a> <a href="https://files.maker.example/st-nc3fbh2.pdf">Drawing</a>
    <a href="/media/6/download.pdf">NC3FBH2-DA drawing</a> <a href="/media/5/NC3FBH2.pdf">Document</a>
    <a href="/media/4/NC3FBH2_dimensions_rev2.pdf">Dimensions</a>"""
    assert OD.page_drawings(html, page, "NC3FBH2") == ["https://www.maker.example/media/4/NC3FBH2_dimensions_rev2.pdf",
                                                        "https://www.maker.example/media/5/NC3FBH2.pdf"]
    assert OD.page_drawings(html, page, "NC3FBH2-DA") == ["https://www.maker.example/media/1/st-nc3fbh2-da.PDF",
                                                           "https://www.maker.example/media/6/download.pdf"]
    uk = "https://www.maker.co.uk/p/abc1234"
    html = b"""<a href="https://evil.co.uk/ABC1234.pdf">ABC1234</a>
    <a href="https://maker.co.uk/files/ABC1234-drawing.pdf">Drawing</a>"""
    assert OD.page_drawings(html, uk, "ABC1234") == ["https://maker.co.uk/files/ABC1234-drawing.pdf"]


def test_a_page_full_of_unclosed_links_is_read_in_linear_time():
    # review 2026-12-08: "<a ...>(.*?)</a>" over a page whose links are never closed scanned to its end from each one
    html = b"<html>" + b'<a href="/x/NC3FBH2-DA.pdf">' * 8000 + b"</html>"
    t = time.monotonic()
    assert OD.page_drawings(html, PAGE, "NC3FBH2-DA") == ["https://www.maker.example/x/NC3FBH2-DA.pdf"]
    assert time.monotonic() - t < 2


class Moved(TB.PdfHTTP):
    """The fake downloads, with a page served from another address (a redirect)."""

    def __init__(self, pdfs, moved):
        super().__init__(pdfs)
        self.moved = moved

    def get_bytes(self, url):
        got = super().get_bytes(url)
        return got[:3] + (self.moved.get(url, got[3]),) + got[4:]


def test_the_pages_links_are_read_where_it_was_served_from():
    # review 2026-12-08: a page that redirected was read against the BOM's address, so its relative links pointed
    # nowhere
    final = "https://www.maker.example/de/produkt/xlr/nc3fbh2-da"
    moved_drawing = "https://www.maker.example/de/produkt/xlr/files/st-nc3fbh2-da.PDF"
    html = HTML.replace(b'href="/media/1236/download/st-nc3fbh2-da.PDF?attachment"', b'href="files/st-nc3fbh2-da.PDF"')
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, {}, http=Moved({PAGE: html, SHEET: SHEET_PDF, moved_drawing: DRAWING_PDF}, {PAGE: final}))
        j = rd.job("NC3FBH2-DA", [(PAGE, "BOM")], None)
        assert j["prov"].get("outline") == [{"code": "st-nc3fbh2-da.PDF", "from": moved_drawing, "first_page": 2}], \
            j["prov"]


@lite
def test_a_drawing_whose_text_cannot_be_read_is_not_a_crash(monkeypatch):
    # review 2026-12-08: ds_route.page_texts gives None for a PDF pypdf can't read, and names_it took None for a list
    from ecadlib import ds_route as DR
    real = DR.page_texts
    monkeypatch.setattr(DR, "page_texts", lambda b, *a, **k: None if b == DRAWING_PDF else real(b, *a, **k))
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, {PAGE: HTML, SHEET: SHEET_PDF, DRAWING: DRAWING_PDF})
        j = rd.job("NC3FBH2-DA", [(PAGE, "BOM")], None)
        assert [o["code"] for o in j["prov"].get("outline") or []] == ["st-nc3fbh2-da.PDF"], j["prov"]


@lite
def test_a_long_document_is_counted_before_its_text_is_read(monkeypatch):
    from ecadlib import ds_route as DR
    long_doc = pdf_lines([["NC3FBH2-DA catalogue page"]] * 12)
    real, seen = DR.page_texts, []
    monkeypatch.setattr(DR, "page_texts", lambda b, *a, **k: (seen.append(b), real(b, *a, **k))[1])
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, {PAGE: HTML, SHEET: SHEET_PDF, DRAWING: long_doc})
        j = rd.job("NC3FBH2-DA", [(PAGE, "BOM")], None)
        assert "12 pages" in " ".join(j["prov"]["outline_missing"]), j["prov"]
        assert long_doc not in seen
