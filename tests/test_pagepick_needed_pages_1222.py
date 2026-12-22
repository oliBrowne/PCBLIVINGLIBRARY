"""Pages a read needs that the page picker left out, found by labelling 179 reads (pin table, outline, land) on
2026-12-22. The page texts are SYNTHETIC, laid out like the makers' pages, not copies.
    python3 -m tests.run_all test_pagepick_needed_pages_1222"""
from ecadlib import ds_route as R

PROSE = "The supply current rises with temperature and the timing is given in the table of characteristics."


def _doc(n, pages):
    return [pages.get(i + 1, PROSE + f" Part {i + 1}.") for i in range(n)]


def _pick(n, pages, part, package=None, budget=6):
    return R.pick_pages(_doc(n, pages), budget, part, package or part)[0]


def test_a_body_width_in_mils_is_no_pin_count():
    assert R.package_tokens("10.1 8-Pin SOIC 208-mil (Package Code SS)") == {"SO8"}
    assert R.package_tokens("SOIC 150-mil") == R.package_tokens("SOIC 208MIL") == {"SO"}
    assert R.package_tokens("SOIC-16, 300 mil") == {"SO16"} and R.package_tokens("SO208") == {"SO208"}


def test_a_temperature_is_no_pin_count():
    assert R.package_tokens("8-Lead Plastic MSOP -40\u00b0C to 125\u00b0C") == {"MSOP8"}
    assert R.package_tokens("MSOP \u201340\u00b0C to 85\u00b0C") == {"MSOP"}
    assert R.package_tokens("TQFP -40 to 85") == {"QFP"}
    assert R.package_tokens("supply 2.7 V to 5 V, to 106") == set()
    assert R.package_tokens("TO-220, SOT-23-5, TQFP-48, SOIC-8 to SOIC-14") == {"TO220", "SOT23", "QFP48", "SO8", "SO14"}


def test_the_flash_in_soic_208_mil_gets_its_own_drawing():
    pages = {4: "3. PACKAGE TYPES AND PIN CONFIGURATIONS 3.1 Pin Configuration SOIC 208-mil Figure 1a. 3.3 Pin Description",
             30: "10. PACKAGE SPECIFICATIONS\n10.1 8-Pin SOIC 208-mil (Package Code SS)\nSymbol Millimeters Inches Min Nom Max A 1.75 1.95 2.16",
             31: "10.2 8-Pad WSON 6x5-mm (Package Code ZP)\nSymbol Millimeters Inches Min Nom Max A 0.70 0.75 0.80",
             34: "11. ORDERING INFORMATION Notes: only the second letter is used for the part marking",
             35: "11.1 Valid Part Numbers PACKAGE TYPE PART NUMBER\nSS SOIC-8 208-mil 64M-bit XX25Q64JVSSIQ\nZP WSON-8 6x5-mm XX25Q64JVZPIQ"}
    assert 30 in _pick(40, pages, "XX25Q64JVSSIQ")


def test_an_image_page_captioned_with_the_package_only():
    head = "XX25LP128F Integrated Something, Inc. www.example.com {} Rev. A10\n"
    texts = [head.format(i + 1) + PROSE for i in range(40)]
    texts[2] = head.format(3) + "1. PIN CONFIGURATION 8-pin SOIC 208mil Top View"
    texts[33] = head.format(34) + "10.4 24-BALL THIN PROFILE FINE PITCH BGA 6X8MM"
    texts[35] = head.format(36) + "10.5 8-PIN JEDEC 208MIL BROAD SMALL OUTLINE INTEGRATED CIRCUIT (SOIC) PACKAGE (B)"
    texts[38] = head.format(39) + "ORDERING INFORMATION Order Part Number Package\nXX25LP128F-JBLE 8-pin SOIC 208mil"
    pages, why = R.pick_pages(texts, 6, "XX25LP128F-JBLE", "XX25LP128F-JBLE")
    assert 36 in pages and "drawing" in why[36], (pages, why)


def test_the_makers_other_headings():
    for need, head in (("land", "RECOMMENDED MINIMUM PADS FOR SOT-23"), ("land", "16.7 Standard Land Dimensions (Reflow)"),
                       ("drawing", "5. Appearance and Dimensions"), ("drawing", "5. Style and Dimensions"),
                       ("drawing", "\u25cfDimensions\nDFN0806-3"), ("drawing", "llDimensions\n"),
                       ("pinout", "Lead Assignments 1- Gnd 2- In"), ("pinout", "20-Pin Diagrams")):
        rows = R.page_scores(_doc(12, {9: head}), "ACME12345")[0]
        assert rows[8][need], (need, head, rows[8])


def test_words_that_only_look_like_a_heading():
    row = lambda t: R.page_scores(_doc(12, {9: t}), "ACME12345")[0][8]
    assert not row("Features: small footprint, 2.0 mm x 2.0 mm")["land"]
    assert row("Figure 8. Small outline package footprint")["land"]
    assert not row("Coil selection\nPart Inductance Rated Current\nDimensions\n" + PROSE * 20)["drawing"]
    assert not row("Reel\nDimensions\nCarrier tape")["drawing"]


def test_the_outline_lead_count_comes_from_the_ordering_heading():
    pages = {2: "Pin Descriptions Pin Number SOT-23-3 SOT-23-5 VIN GND",
             10: "Ordering Information\nSOT-23-3 -40 to +85C\nAB2125N-3.3TRG1 GJ7\nSOT-23-5 -40 to +85C\nAB2125K-3.3TRG1 GCG",
             11: "Package Outline Dimensions Package Type: SOT-23-3 2.820 3.100 2.650",
             12: "Package Outline Dimensions Package Type: SOT-23-5 2.820 3.020 2.650",
             14: "Suggested Pad Layout Package Type: SOT-23-3 Z 3.600 G 1.600",
             15: "Suggested Pad Layout Package Type: SOT-23-5 Z 3.600 G 1.600"}
    assert R.ordering_counts(_doc(18, pages), "AB2125K-3.3TRG1") == {"SOT23": {5}}
    got = _pick(18, pages, "AB2125K-3.3TRG1")
    assert {2, 12, 15} <= set(got) and 14 not in got, got
    both = _doc(3, {1: "SOT-23-3 AB1", 2: "SOT-23-3 AB2125K-3.3TRG1", 3: "SOT-23-5 AB2125K-3.3TRG1"})
    assert R.ordering_counts(both, "AB2125K-3.3TRG1") == {}


def test_microchips_package_code_after_the_slash():
    pages = {30: "20-Lead Plastic Small Outline (SO) - Wide, 7.50 mm Body [SOIC] Dimension Limits MIN NOM MAX",
             31: "RECOMMENDED LAND PATTERN 20-Lead Plastic Small Outline (SO) Contact Pitch E 1.27 9.40 0.60",
             36: "20-Lead Plastic Shrink Small Outline (SS) - 5.30 mm Body [SSOP] Dimension Limits MIN NOM MAX",
             37: "RECOMMENDED LAND PATTERN 20-Lead Plastic Shrink Small Outline (SS) Contact Pitch E 0.65 7.20 0.45"}
    pages.update({6: "14/16-Pin Diagrams Figure 1. 14-Pin PDIP, SOIC, TSSOP VDD RA5", 7: "20-Pin Diagrams Figure 3. 20-Pin PDIP, SOIC, SSOP",
                  20: "15.2. Individual Pin Configuration: pin assignments are chosen in the peripheral pin select registers"})
    assert R.slash_code(_doc(40, pages), "XX16F18446-I/SS") == ({"SS"}, {"SSOP"})
    assert R.slash_code(_doc(40, {}), "XX16F18446-I/SS") == R.slash_code(_doc(40, pages), "XX16F18446") == (set(), set())
    got = _pick(40, pages, "XX16F18446-I/SS")
    assert {7, 36, 37} <= set(got) and 30 not in got, got


def test_a_drawing_that_names_the_package_another_way_beats_none():
    pages = {1: "AB1584 step-down converter in an SOIC8 package", 3: "PIN FUNCTIONS SOIC8 1 SW 2 EN",
             2: "ORDERING INFORMATION Part Number AB1584EN-LF-Z Package TSSOP",
             16: "PACKAGE INFORMATION SOIC8E (EXPOSED PAD) 0.189 0.197 0.150 0.157 0.228 0.244 RECOMMENDED LAND PATTERN 0.063"}
    assert 16 in _pick(17, pages, "AB1584EN-LF-Z")
    pages[15] = "PACKAGE OUTLINE TSSOP 0.10 0.20 0.30 0.40 0.50 0.60"     # this one is drawn: no other package's page
    assert 16 not in _pick(17, pages, "AB1584EN-LF-Z")


def test_the_first_page_when_no_page_describes_the_pins():
    pages = {1: "Dual ESD array. Figure 1: Functional diagram", 7: "Package information SOT-23 0.89 1.40"}
    fill = {i: f"ACME6V1L electrical characteristics {i}" for i in (2, 3, 4, 5, 6, 8, 9)}
    assert 1 in _pick(11, {**fill, **pages}, "ACME6V1L")


def test_the_lands_figure_on_the_page_after_its_text():
    pages = {6: "9.3 Minimum Recommended Footprint for Surface Mounted Applications. " + PROSE * 4,
             7: "7.62 0.300 16.76 0.660 2.54 0.100 TYP 8X\nFigure 8. Small outline package footprint",
             3: "Pin description. " + PROSE, 8: "10 Package outline 7.62 0.300. " + PROSE}
    assert {6, 7} <= set(_pick(14, pages, "ACME7002DP"))


# ---- found by the independent review of the same day
def test_a_package_typed_in_lower_case_is_a_package():
    for hint, want in (("to-220", "TO220"), ("to-252-3", "TO252"), ("to-263", "TO263"), ("to220", "TO220"), ("to-92", "TO92")):
        assert R.package_tokens(hint) == R.package_tokens(hint.upper()) == {want}, hint
    assert R.package_tokens("sot-23 to-236") == {"SOT23", "TO236"}
    for prose in ("2.7 to 5 V", "from -5 to -3 V", "3-to-8 line decoder", "connect resistor to5 IN-", "1 to\n8"):
        assert R.package_tokens(prose) == set(), prose
    pages = {3: "Pin configuration (top view) TO-220 TO-263 1 IN 2 GND 3 OUT",
             10: "TO-220 package outline Dim. mm Min. Max. A 4.40 4.60 A1 0.61 0.88",
             12: "TO-263 package outline Dim. mm Min. Max. A 4.40 4.60 A1 0.03 0.23", 13: "TO-263 recommended footprint 9.75 12.2"}
    assert _pick(20, pages, "AB7805", "to-263") == _pick(20, pages, "AB7805", "TO-263")
    assert {3, 12, 13} <= set(_pick(20, pages, "AB7805", "to-263", budget=4))


def test_a_pin_table_shared_by_packages_is_kept_for_a_slash_code():
    table = "TABLE 1-2: PINOUT I/O DESCRIPTIONS Pin Number Pin Name Pin Type Buffer Type Description PDIP, SOIC QFN, UQFN 2 27 RA0"
    pages = {p: table for p in range(15, 20)}
    pages.update({6: "TABLE 2: PIN SUMMARY\n28-SSOP, SOIC\n28-SPDIP\n28-QFN, UQFN\n2 27 RA0 AN0",
                  30: "Table 10-4 Port Pin Function Priority. The pin functions and pin descriptions are listed in order. Pin Name",
                  52: "28-Lead Skinny Plastic Dual In-Line (SP) - 300 mil Body [SPDIP] Dimension Limits MIN NOM MAX A1 0.38 mm",
                  53: "28-Lead Plastic Small Outline (SO) - Wide, 7.50 mm Body [SOIC] Dimension Limits MIN NOM MAX A1 0.10 mm",
                  56: "28-Lead Plastic Shrink Small Outline (SS) - 5.30 mm Body [SSOP] Dimension Limits MIN NOM MAX A1 0.05 mm"})
    texts = _doc(60, pages)
    for mpn, outline in (("XX18F26K22-I/SS", 56), ("XX18F26K22-I/SP", 52)):
        first, second = R.levels(texts, 6, mpn, mpn, 60)[0][:2]
        assert outline in first and {6, 15} & set(first), (mpn, first)
        assert set(range(15, 20)) <= set(second), (mpn, second)
        assert not any(r["other"] for r in R.page_scores(texts, mpn, mpn)[0][:50])
    assert R.page_scores(texts, "XX18F26K22-I/SS")[0][52]["other"]         # another package's drawing still is
    assert not R.page_scores(_doc(12, {4: "Pins are listed in the pin summary tables"}), "ACME12345")[0][3]["pinout"]


def test_a_jedec_number_is_no_microchip_package_code():
    pages = {14: "8-Lead Plastic Dual In-line (P) - 300 mil (PDIP) Units MIN NOM MAX JEDEC Equivalent: MS-001 A1 0.38 mm",
             19: "8-Lead Plastic Micro Small Outline Package (MS) (MSOP) Units MIN NOM MAX A1 0.05 mm"}
    rows = R.page_scores(_doc(26, pages), "24XX256-I/MS")[0]
    assert rows[18]["own"] and rows[13]["other"] and not rows[13]["own"]


def test_drawings_of_other_packages_come_all_or_not_at_all():
    pages = {1: "AB1117 regulator. Devices are available in SOT-223 and DPAK packages. Pin 1 GND",
             17: "SOT-223 CASE 318H MECHANICAL CASE OUTLINE PACKAGE DIMENSIONS DESCRIPTION: SOT-223",          # an image
             18: "DPAK-3 6.10x6.54x2.28, 2.29P MECHANICAL CASE OUTLINE PACKAGE DIMENSIONS DPAK-3 6.10x6.54x2.28, 2.29P"}
    texts = _doc(20, pages)
    got = R.pick_pages(texts, 6, "AB1117ST33T3G", "TO-261-4")[0]
    assert {17, 18} <= set(got), got
    texts[18] = texts[19] = texts[17]                 # too many to send: none
    assert not {17, 18, 19, 20} & set(R.pick_pages(texts, 6, "AB1117ST33T3G", "TO-261-4")[0])


def test_the_ordering_heading_counts_the_leads_a_hint_leaves_out():
    pages = {10: "Ordering Information\nSOT-23-3 -40 to +85C\nAB2125N-3.3TRG1 GJ7\nSOT-23-5 -40 to +85C\nAB2125K-3.3TRG1 GCG",
             11: "Package Outline Dimensions Package Type: SOT-23-3 2.820 3.100 2.650",
             12: "Package Outline Dimensions Package Type: SOT-23-5 2.820 3.020 2.650",
             14: "Suggested Pad Layout Package Type: SOT-23-3 Z 3.600 G 1.600",
             15: "Suggested Pad Layout Package Type: SOT-23-5 Z 3.600 G 1.600"}
    got = _pick(18, pages, "AB2125K-3.3TRG1", "SC-74A, SOT-753", budget=4)       # DigiKey's words for the SOT-23-5
    assert {12, 15} <= set(got) and not {11, 14} & set(got), got
