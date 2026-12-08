"""A connector maker's datasheet can be a product sheet with photos only, its drawing a PDF of its own that the
product page the BOM links lists beside it (Neutrik, 110-part benchmark 2026-12-08: NC3FBH2-DA's page links
"st-nc3fbh2-da.PDF" or "NC3FBH2-DA-3.pdf" next to its product sheet, 3D model, certificates, manuals and a catalogue
section). The page is read again (no search, nothing billed) and the drawing named for the part is appended like an
outline document. The page and the PDFs are SYNTHETIC, laid out like Neutrik's, not copies."""
import tempfile

from ecadlib import outline_docs as OD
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
        # the page is kept for a later run (the cache folder), so it is not downloaded again
        assert rd.store.page_html(PAGE) == HTML.decode()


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
