"""An image-only drawing page whose only text is the running header and footer (MCP test 2026-12-18, TPS2120YFPR:
TI's YFP0020 DSBGA package outline, p35, is a picture under "TPS2120, TPS2121 ... Product Folder Links"; the read was
sent the land pattern (p36) but not the outline, so it had no body size or ball diameter). The header's lines are
joined differently on odd and even pages, so the page is told by its words. The page texts are SYNTHETIC, laid out
like the maker's pages, not copies.
    python3 -m tests.run_all test_header_only_drawing_page_1218"""
from ecadlib import ds_route as R


def _header(i):
    n = i + 1
    if n % 2:
        return ("www.ti.com\nACME2120, ACME2121\nSLVX00F - AUGUST 2018 - REVISED AUGUST 2020\n"
                f"Copyright 2020 Texas Instruments Incorporated Submit Document Feedback {n}\n"
                "Product Folder Links: ACME2120 ACME2121")
    return ("ACME2120, ACME2121\nSLVX00F - AUGUST 2018 - REVISED AUGUST 2020 www.ti.com\n"
            f"{n} Submit Document Feedback Copyright 2020 Texas Instruments Incorporated\n"
            "Product Folder Links: ACME2120 ACME2121")


BODY = {
    1: "ACME2120 power mux with 3 A switch. Features, applications and description.",
    3: "Device Comparison Table. Part Number Package ACME2120 WCSP (20) ACME2121 VQFN-HR (12)",
    4: "Pin Configuration and Functions. YFP Package 20-Pin DSBGA Top View. Table 6-1 Pin Functions A1 IN1 A2 IN1",
    5: "Table 6-1 Pin Functions (continued) B1 OUT C1 GND D1 SEL E1 PR1",
    34: "Mechanical, Packaging, and Orderable Information. The following pages include mechanical information.",
    36: "EXAMPLE BOARD LAYOUT YFP0020-C01 DSBGA - 0.5 mm max height DIE SIZE BALL GRID ARRAY (0.4) TYP "
        "20X ( 0.23) LAND PATTERN EXAMPLE SCALE:25X SOLDER MASK DETAILS NON-SOLDER MASK DEFINED",
    37: "EXAMPLE STENCIL DESIGN YFP0020-C01 DSBGA DIE SIZE BALL GRID ARRAY SOLDER PASTE EXAMPLE",
    38: "PACKAGE OUTLINE RUX0012A VQFN-HR - 1 mm max height PLASTIC QUAD FLATPACK - NO LEAD 3.1 2.9 0.5 TYP",
    39: "EXAMPLE BOARD LAYOUT RUX0012A VQFN-HR LAND PATTERN EXAMPLE SCALE:20X",
    40: "EXAMPLE STENCIL DESIGN RUX0012A VQFN-HR SOLDER PASTE EXAMPLE",
    41: "PACKAGE OPTION ADDENDUM PACKAGING INFORMATION Orderable part number ACME2120YFPR Active DSBGA (YFP) | 20 "
        "ACME2121RUXR Active VQFN-HR (RUX) | 12 Addendum-Page 1",
}


PROSE = " ".join(f"Section {k}: the switchover behaviour, current limit and thermal shutdown are described here, "
                 "with typical characteristics at 25 C and the limits over temperature." for k in range(12))


def _texts(n=45, extra=None):
    t = []
    for i in range(n):
        body = {**BODY, **(extra or {})}.get(i + 1, PROSE if i + 1 < 34 else "")
        t.append(body + "\n" + _header(i) if body else _header(i))
    return t


def test_a_page_with_only_the_running_header_and_footer_is_an_image_drawing():
    texts = _texts()
    rows = R.page_scores(texts, "ACME2120YFPR", "ACME2120YFPR")[0]
    assert rows[34]["blank"] and rows[34]["drawing"] > 0, rows[34]
    pages, why = R.pick_pages(texts, 6, "ACME2120YFPR", "ACME2120YFPR")
    assert 35 in pages and 36 in pages and "drawing" in why[35], (pages, why)
    # the other package's drawing pages are not taken for it
    assert 38 not in pages and 39 not in pages, (pages, why)


def test_a_short_page_with_its_own_text_is_not_blank():
    texts = _texts(extra={35: "Revision history: changes from revision E to F, updated thermal table"})
    rows = R.page_scores(texts, "ACME2120YFPR", "ACME2120YFPR")[0]
    assert not rows[34]["blank"], rows[34]


def test_a_header_only_page_early_in_the_document_is_not_a_drawing():
    texts = _texts(extra={9: ""})
    rows = R.page_scores(texts, "ACME2120YFPR", "ACME2120YFPR")[0]
    assert rows[8]["blank"] and not rows[8]["drawing"], rows[8]


if __name__ == "__main__":
    test_a_page_with_only_the_running_header_and_footer_is_an_image_drawing()
    test_a_short_page_with_its_own_text_is_not_blank()
    test_a_header_only_page_early_in_the_document_is_not_a_drawing()
    print("ok")
