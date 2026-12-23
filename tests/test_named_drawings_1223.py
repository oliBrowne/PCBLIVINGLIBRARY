"""The drawing a datasheet names by its number, or links to, is the maker's word on which drawing is this part's: it is
fetched, and when nothing leaves that open it is as good as the datasheet's own page (MAX17048G+T10, SE050C2HQ1,
DA14531MOD-00F01002; push of 2026-12-23). The PDFs are SYNTHETIC, laid out like those sheets."""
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
    assert [c for c, _, _ in OD.refs(t, "MAX17048G+T10")] == ["21-0168", "90-0065"]
    two = text([MAXIM[0], MAXIM[1] + ["MAX17048G+T10 -40C to +125C 8 SO 1-Cell"]])
    assert OD.ordered_package(two, "MAX17048G+T10") is None and OD.refs(two, "MAX17048G+T10") == []


def test_the_named_drawing_counts_as_the_datasheets_own():
    pdfs = {"https://m/ds.pdf": pdf_lines(MAXIM), OUTLINE: pdf_lines([["PACKAGE OUTLINE 8L TDFN EP 2x2x0.75 mm", "21-0168"]]),
            LAND: pdf_lines([["LAND PATTERN 90-0065"]])}
    prov = outlines(pdfs, "MAX17048G+T10", "https://m/ds.pdf")
    assert [(o["code"], o.get("own")) for o in prov["outline"]] == [("21-0168", "names"), ("90-0065", "names")], prov
    line = "the datasheet names the maker's drawing 21-0168 (https://x/21-0168.pdf) for this part's package; it was added from page 3"
    assert M.explain(line)["code"] == "datasheet.own_drawing" and not L.UNSURE_READ.search(line)


def test_a_drawing_that_may_be_anothers_still_waits_for_a_person():
    got = lambda pages, doc, package=None: [o.get("own") for o in outlines(
        {"https://m/ds.pdf": pdf_lines(pages), OUTLINE: pdf_lines([doc])}, "MAX17048G+T10", "https://m/ds.pdf", package)["outline"]]
    assert got(MAXIM, ["PACKAGE OUTLINE 8L TDFN EP 2x2x0.75 mm"]) == [None]              # the file does not print its number
    assert got(MAXIM, ["21-01680 PACKAGE OUTLINE 8L TDFN EP"]) == [None]
    assert got(MAXIM, ["21-0168 PACKAGE OUTLINE 8L TDFN EP 3x3x0.75 mm"]) == [None]      # another body
    pages = [MAXIM[0], MAXIM[1][:3] + ["8 TDFN-EP T833+2 21-0137 90-0059"] + MAXIM[1][3:]]
    t = text(pages)                                                        # two outlines of eight leads, none chosen
    assert not OD.designated("21-0168", "maxim", t, "MAX17048G+T10", None)
    assert not OD.designated("21-0168", "maxim", text(MAXIM), "MAX17048", "TDFN")        # no lead count from anywhere


def test_nxps_outline_number():
    page = lambda s: [["SE050 plug and trust, HX2QFN20 package"], ["Figure 4. Pin configuration for " + s]]
    refs = lambda pages, pk="20-XFQFN Exposed Pad": OD.refs(text(pages), "SE050C2HQ1/Z01SDZ", pk)
    assert refs(page("HX2QFN20 (SOT1969-1)")) == refs(page("HX2QFN20 (SOT1969-1)"), "QFN-20") == [("SOT1969-1", "sot", 2)]
    assert OD.links("SOT1969-1", "sot", ["NXP Semiconductors"]) == ["https://www.nxp.com/docs/en/package-information/SOT1969-1.pdf"]
    assert OD.links("SOT109-1", "sot", ["Nexperia B.V."]) == ["https://assets.nexperia.com/documents/package-information/SOT109-1.pdf"]
    # no package known, another package's, two outlines of this package, or the outline drawn in the sheet as a picture
    assert refs(page("HX2QFN20 (SOT1969-1)"), None) == refs(page("HVQFN32 (SOT617-1)")) == []
    assert refs(page("HX2QFN20 (SOT1969-1)") + [["HVQFN20 (SOT662-1)"]]) == []
    assert refs(page("HX2QFN20 (SOT1969-1)") + [["Fig. 9. Package outline SOT1969-1"]]) == []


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
        [{"code": "mn0016aa-16-mod", "from": PSC, "first_page": 3, "own": "links"}]
    assert "own" not in got(linked([PSC]), ["16-MOD 10.5 x 14.5 mm BODY"])[0]            # another body: a person looks
    assert "own" not in got(linked([PSC]), ["16-MOD"])[0]
    assert got(linked([PSC], "Ordering"), ["16-MOD 12.5 x 14.5 mm"]) is None             # not in the mechanical section
    assert got(linked([PSC, PSC + "-b"]), ["16-MOD 12.5 x 14.5 mm"]) is None             # two drawings: it does not say which
    other = "https://files.other.com/document/psc/mn0016aa-16-mod"
    assert OD.linked_drawings(linked([other]), DR.page_texts(linked([other])), SHEET) == []


def test_a_link_that_gives_nothing_is_not_held_against_the_part():
    prov = outlines({SHEET: linked([PSC])}, "DA14531MOD-00F01002", SHEET)
    assert "outline" not in prov and "outline_missing" not in prov and prov["drawing_tried"][0]["url"] == PSC, prov
