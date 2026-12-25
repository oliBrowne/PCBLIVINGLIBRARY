"""The drawing a datasheet only names by its number, or links to, is fetched and read with it (MAX17048G+T10, SE050C2HQ1,
DA14531MOD-00F01002; push of 2026-12-23). A person still checks that it is this part's package: the number can be a
sister package's (review of #514). The PDFs are SYNTHETIC, laid out like those sheets."""
import io, tempfile

from ecadlib import ds_route as DR, librarian as L, messages as M, outline_docs as OD
from tests.test_ds_route import pdf_lines, reader

MAXIM = [["MAX17048/MAX17049 1-Cell/2-Cell Fuel Gauge", "8-bump wafer-level package (WLP), or a 2mm x 2mm, 8-pin TDFN package"],
         ["PACKAGE TYPE PACKAGE CODE OUTLINE NO. LAND PATTERN NO.", "8 WLP W80B1+1 21-0555 Refer to",
          "8 TDFN-EP T822+3 21-0168 90-0065", "PART TEMP RANGE PIN-PACKAGE DESCRIPTION",
          "MAX17048G+T10 -40C to +85C 8 TDFN-EP* 1-Cell ModelGauge IC",
          "MAX17048X+T10 -40C to +85C 8 WLP 1-Cell ModelGauge IC"]]
OUTLINE = "https://www.analog.com/media/en/package-pcb-resources/package/pkg_pdf/tdfn/21-0168.pdf"
LAND = "https://www.analog.com/media/en/package-pcb-resources/land-pattern/tdfn/90-0065.pdf"
text = lambda pages: ["\n".join(p) for p in pages]


def outlines(pdfs, part, url, package=None):
    with tempfile.TemporaryDirectory() as d:
        return reader(d, pdfs).job(part, [(url, "BOM")], package)["prov"]


def test_the_exact_numbers_ordering_row_names_the_package():
    t = text(MAXIM)
    assert OD.ordered_package(t, "MAX17048G+T10") == "8-TDFN" and OD.ordered_package(t, "MAX17048X+T10") == "8-WLP"
    assert OD.ordered_package(t, "MAX17048G+") is None and OD.ordered_package(t, "MAX17048") is None      # another number
    for package in (None, "MAX17048G+T10"):                              # (the reader passes the number when none is known)
        assert [c for c, _, _ in OD.refs(t, "MAX17048G+T10", package)] == ["21-0168", "90-0065"]
    two = text([MAXIM[0], MAXIM[1] + ["MAX17048G+T10 -40C to +125C 8 SO 1-Cell"]])
    assert OD.ordered_package(two, "MAX17048G+T10") is None and OD.refs(two, "MAX17048G+T10") == []


def test_the_named_drawing_is_fetched_and_a_person_checks_it():
    from tests import test_datasheet_batch as TB
    from tests.test_ds_route import GOOD, ModelAPI
    pdfs = {"https://m/ds.pdf": pdf_lines(MAXIM), OUTLINE: pdf_lines([["PACKAGE OUTLINE 8L TDFN EP 2x2x0.75 mm", "21-0168"]]),
            LAND: pdf_lines([["LAND PATTERN 90-0065"]])}
    with tempfile.TemporaryDirectory() as d, TB.patched(ModelAPI(lambda m, n: GOOD)):
        rd = reader(d, pdfs)
        job = rd.job("MAX17048G+T10", [("https://m/ds.pdf", "BOM")], None)
        assert [o["code"] for o in job["prov"]["outline"]] == ["21-0168", "90-0065"], job["prov"]
        lines = [r for r in rd.read_now(job)["needs_review"] if "the package drawing came from" in r]
        assert len(lines) == 2 and all(L.UNSURE_READ.search(r) or M.explain(r)["code"] == "datasheet.outline_doc" for r in lines), lines


def test_nxps_outline_number():
    page = lambda s: [["NXP Semiconductors SE050 plug and trust, HX2QFN20 package"], ["Figure 4. Pin configuration for " + s]]
    refs = lambda pages, pk="20-XFQFN Exposed Pad": OD.refs(text(pages), "SE050C2HQ1/Z01SDZ", pk)
    assert refs(page("HX2QFN20 (SOT1969-1)")) == refs(page("HX2QFN20 (SOT1969-1)"), "QFN-20") == [("SOT1969-1", "sot", 2)]
    assert OD.links("SOT1969-1", "sot") == ["https://www.nxp.com/docs/en/package-information/SOT1969-1.pdf"]
    assert refs(page("HX2QFN20 (SOT1969-1)") + [["Nexperia B.V."]]) == []                # (that maker's drawings are elsewhere)
    # no package known, another package's, two outlines of this package, or the outline drawn in the sheet as a picture
    assert refs(page("HX2QFN20 (SOT1969-1)"), None) == refs(page("HVQFN32 (SOT617-1)")) == []
    assert refs(page("HX2QFN20 (SOT1969-1)") + [["HVQFN20 (SOT662-1)"]]) == []
    assert refs(page("HX2QFN20 (SOT1969-1)") + [["Fig. 9. Package outline SOT1969-1"]]) == []


def test_the_parts_own_row_gives_its_outline():
    pages = text([["NXP MPXV7002", "MPXV7002DP Trays SOT1693-1", "MPXV7002GP Trays SOT1693-3"],
                  ["SOT1693-1, 8 Lead sensor, dual port, 98ASA99255D"], ["SOT1693-3, 8 Lead SOP, side port, 98ASA99303D"]])
    assert OD.refs(pages, "MPXV7002GP", "SOP-8") == [("98ASA99303D", "nxp", 3), ("SOT1693-3", "sot", 3)]
    assert OD.refs(pages, "MPXV7002DP", "SOP-8") == []                                    # (the SOP is its sister's)


def test_another_makers_case_name_is_no_nxp_document():
    for part, pk, line in (("BCP56", "SOT-223-3", "BCP56 SOT223-3 package"), ("MIC5205", "SOT-323-5", "MIC5205 in SOT323-5"),
                           ("BSP752", "SOT-223-4", "PG-SOT223-4 package")):
        assert OD.refs([part + " of another maker", line], part, pk) == []


def test_an_nxp_outline_that_cannot_be_got_is_not_held_against_the_part():
    pages = [["NXP Semiconductors SE050"], ["Figure 4. Pin configuration for HX2QFN20 (SOT1969-1)"]]
    prov = outlines({"https://m/ds.pdf": pdf_lines(pages)}, "SE050C2HQ1/Z01SDZ", "https://m/ds.pdf", "QFN-20")
    assert "outline" not in prov and "outline_missing" not in prov and "SOT1969-1" in prov["drawing_tried"][0]["url"], prov


# (a page of text: a bare caption could stand over a picture of the drawing)
PROSE = ["The module is accessible from the Renesas website and this line is running text number %d of the page" % k for k in range(12)]


def linked(urls, words="6.1 Mechanical Dimensions and Land Pattern"):
    import pypdf
    from pypdf.annotations import Link
    w = pypdf.PdfWriter()
    w.append(pypdf.PdfReader(io.BytesIO(pdf_lines([["DA14531MOD-00F01002 module 12.5 x 14.5 mm"], [words, *PROSE]]))))
    for k, u in enumerate(urls):
        w.add_annotation(1, Link(rect=(10, 10 + 20 * k, 60, 25 + 20 * k), url=u))
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


SHEET, PSC = "https://www.maker.com/document/dst/module-datasheet", "https://www.maker.com/document/psc/mn0016aa-16-mod"


def test_the_drawing_the_datasheet_links_to():
    got = lambda pdf, doc: outlines({SHEET: pdf, PSC: pdf_lines([doc])}, "DA14531MOD-00F01002", SHEET).get("outline")
    assert got(linked([PSC]), ["16-MOD 12.5 x 14.5 mm BODY, 1.5 mm PITCH"]) == \
        [{"code": "mn0016aa-16-mod", "from": PSC, "first_page": 3}]
    assert got(linked([PSC], "Ordering"), ["16-MOD 12.5 x 14.5 mm"]) is None             # not in the mechanical section
    assert got(linked([PSC, PSC + "-b"]), ["16-MOD 12.5 x 14.5 mm"]) is None             # two drawings: it does not say which
    other = "https://files.other.com/document/psc/mn0016aa-16-mod"
    assert OD.linked_drawings(linked([other]), DR.page_texts(linked([other])), SHEET) == []


def test_a_link_that_gives_nothing_is_not_held_against_the_part():
    prov = outlines({SHEET: linked([PSC])}, "DA14531MOD-00F01002", SHEET)
    assert "outline" not in prov and "outline_missing" not in prov and prov["drawing_tried"][0]["url"] == PSC, prov
