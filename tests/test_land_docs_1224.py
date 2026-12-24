"""A maker's land drawing kept in a document of its own, one for a whole series (Samtec's "RECOMMENDED PCB LAYOUT FOR
FTSH-1XX-XX-XXX-DV-XXX"), listed on the part's product page beside its print; and a sheet that sends the reader to
another document for the land (Nichicon's "Recommended land size ... are given in page 18, 19"). The part is the
series when every fixed character of the masked number is its own; a sibling series, another tail or a mask that fixes
only the series name is not. Pages and PDFs here are SYNTHETIC, laid out like the makers', not copies."""
import tempfile

from ecadlib import outline_docs as OD
from tests.fixtures_lite import lite
from tests.test_ds_route import pdf_lines, reader

PART = "FTSH-105-01-F-DV-K"
PAGE = "https://www.maker.example/products/ftsh-105-01-f-dv-k"
SHEET = "https://www.maker.example/catalog/ftsh_smt.pdf"
LAND = "https://www.maker.example/prints/ftsh-1xx-xx-xxx-dv-xxx-footprint.pdf"
PRINT = "https://www.maker.example/prints/ftsh-1xx-xx-xxx-dv-xxx-xxx-x-xx-mkt.pdf"
HTML = f"""<html><body>
<a href="/catalog/ftsh_smt.pdf">Catalog</a>
<a href="/prints/ftsh-1xx-xx-xxx-dv-xxx-xxx-x-xx-mkt.pdf">Print</a>
<a href="/prints/ftsh-1xx-xx-xxx-dv-xxx-footprint.pdf">Footprint</a>
<a href="/prints/ftsh-1xx-xx-xxx-sv-xxx-footprint.pdf">Footprint (SV)</a>
<a href="/prints/ftmh-1xx-xx-xxx-dv-xxx-footprint.pdf">Footprint (FTMH)</a>
<a href="/prints/ftsh-2xx-xx-xxx-dv-xxx-footprint.pdf">Footprint (2xx)</a>
</body></html>""".encode()
SHEET_PDF = pdf_lines([["FTSH Series 0.050 inch micro header, surface mount", "Dimensions in inches [mm]"]])
LAND_PDF = pdf_lines([["REVISION H   RECOMMENDED PCB LAYOUT FOR FTSH-1XX-XX-XXX-DV-XXX", "NO OF POS x .050[1.27]"]])


def test_a_masked_number_covers_the_part_only_when_every_fixed_character_is_its_own():
    p = "FTSH-105-01-F-DV-K"
    assert OD.names_mask("ftsh-1xx-xx-xxx-dv-xxx-footprint.pdf", p)
    assert OD.names_mask("ftsh-1xx-xx-xxx-dv-xxx-xxx-x-xx-mkt", p)            # trailing options the part has no field for
    assert not OD.names_mask("ftsh-1xx-xx-xxx-sv-xxx-footprint", p)           # another tail
    assert not OD.names_mask("ftmh-1xx-xx-xxx-dv-xxx-footprint", p)           # another series
    assert not OD.names_mask("ftsh-2xx-xx-xxx-dv-xxx-footprint", p)           # another fixed digit
    assert not OD.names_mask("ftsh-xxx-xxx-xxx-xxx", p)                       # only the series fixed
    assert not OD.names_mask("ftsh_smt", p)
    assert not OD.names_mask("ftsh-105-01-f-dv-k", p)                         # no mask: names_part's case
    assert not OD.names_mask("ftsh-1xx-xx-xxx-dv-xxx", "FTSH-105")            # too few fields to tie


def test_a_document_that_prints_the_series_mask_is_about_the_part():
    assert OD.names_it(LAND_TEXT(), PART)
    assert not OD.names_it([LAND_TEXT()[0].replace("-DV-", "-SV-")], PART)


def LAND_TEXT():
    return ["REVISION H   RECOMMENDED PCB LAYOUT FOR FTSH-1XX-XX-XXX-DV-XXX\nNO OF POS x .050[1.27]"]


def test_the_page_lists_the_series_land_and_print_not_a_sibling_series():
    got = OD.page_drawings(HTML, PAGE, PART, have=[SHEET])
    assert sorted(got) == sorted([LAND, PRINT]), got


def test_the_reader_appends_the_series_land_the_product_page_lists():
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, {PAGE: HTML, SHEET: SHEET_PDF, LAND: LAND_PDF, PRINT: LAND_PDF})
        j = rd.job(PART, [(PAGE, "BOM")], None)
        names = [o["code"] for o in j["prov"].get("outline") or []]
        assert "ftsh-1xx-xx-xxx-dv-xxx-footprint.pdf" in names, j["prov"]


def test_a_sheet_that_sends_the_reader_elsewhere_for_the_land_is_named():
    texts = ["Taping specifications are given in page 23.\nRecommended land size, soldering by reflow are given\n"
             "in page 18, 19.\nPlease refer to page 3 for the minimum order quantity."]
    got = OD.land_pointers(texts)
    assert got == [(1, "Recommended land size, soldering by reflow are given in page 18, 19.")], got
    # a sentence that prints the land's sizes itself is no pointer
    assert OD.land_pointers(["Recommended land pattern, see below: 1.2 x 3.4 mm"]) == []
    assert OD.land_pointers(["Features: low ESR"]) == []


def test_the_pointer_with_no_document_on_the_page_is_said_to_the_reviewer():
    sheet = pdf_lines([["CAP-100UF series", "Recommended land size, soldering by reflow are given in page 18, 19."]])
    page, url = "https://www.maker.example/p/cap-100uf", "https://www.maker.example/p/cap-100uf.pdf"
    html = b'<html><a href="/p/cap-100uf.pdf">Datasheet</a><a href="/p/other.pdf">Other</a></html>'
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, {page: html, url: sheet})
        j = rd.job("CAP-100UF", [(page, "BOM")], None)
        miss = j["prov"].get("outline_missing") or []
        assert any("sends you elsewhere for the land" in m and "page 18, 19" in m for m in miss), j["prov"]


def test_a_mask_that_hides_the_deciding_option_is_not_a_match():
    assert not OD.names_mask("ftsh-1xx-xx-xxx-xxx-xxx-footprint", "FTSH-105-01-F-DH-K")
    assert not OD.names_mask("ftsh-1xx-xx-xxx-xxx-xxx", "FTSH-105-01-F-DV-K")
    assert not OD.names_mask("ftsh-1xx-xx-x-dv-xxx", "FTSH-105-01-LM-DV-K")      # one X is one character
    assert OD.names_mask("ftsh-1xx-xx-x-dv-xxx", "FTSH-105-01-F-DV-K")


def test_a_mask_only_mentioned_in_a_document_is_not_its_subject():
    t = ["CLP-1XX-02-X-D RECOMMENDED PCB LAYOUT.\nMATES WITH FTSH-1XX-XX-XXX-DV-XXX"]
    assert not OD.names_mask_in(t, PART)
    assert OD.names_mask_in(LAND_TEXT(), PART)


def test_odd_text_is_not_quadratic():
    import time
    t0 = time.time()
    OD.names_mask_in(["RECOMMENDED LAYOUT FOR " + "FTSH-X-" * 4000, "A" * 32000], PART)
    OD.land_pointers(["see land pattern " * 3000])
    assert time.time() - t0 < 2


def test_land_pointers_misfires_and_misses():
    assert OD.land_pointers(["This product was built on land available in Japan."]) == []
    assert OD.land_pointers(["Land pattern: see page 18."])
    assert OD.land_pointers(["Recommended land pattern is given in Fig. 5."]) == []
