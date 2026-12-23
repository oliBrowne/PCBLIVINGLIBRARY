"""A pin list titled for another package, or the column of a base device the part's own letter variant is not named beside, must not confirm a
symbol. Synthetic pages. Runs without pytest."""
from ecadlib import pin_sources as PS


def _pdf(cells):
    c = "".join("BT /F1 9 Tf 1 0 0 1 %g %g Tm (%s) Tj ET\n" % (x, y, t.replace("(", "\\(").replace(")", "\\)")) for x, y, t in cells)
    objs = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[5 0 R]/Count 1>>", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
            "<</Length %d>>stream\n%s\nendstream" % (len(c), c),
            "<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 3 0 R>>>>>>"]
    b, off = b"%PDF-1.4\n", []
    for i, x in enumerate(objs, 1):
        off.append(len(b))
        b += ("%d 0 obj%s endobj\n" % (i, x)).encode("latin1")
    s = len(b)
    return b + ("xref\n0 6\n0000000000 65535 f \n" + "".join("%010d 00000 n \n" % q for q in off)
                + "trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % s).encode()


SC70 = ["VDD", "VSS", "VIN+", "VOUT", "VIN-"]


def _check(cells, names, part):
    return PS.check_pdf(_pdf(cells), [(str(k), n) for k, n in enumerate(names, 1)], pin_count=5, part=part,
                        package=("SOT-23-5", "SC-74A, SOT-753", "SOT-23-5"), blank=True)


def test_pin_paragraphs_titled_for_another_package():
    cells = [(60, 740, "PIN FUNCTIONS (SC-70)")] + [(60, 700 - 26 * k, f"{n} (Pin {k + 1}): text about it.") for k, n in enumerate(SC70)]
    v = _check(cells, SC70, "MCP6001T-I/OT")
    assert v["status"] != "agreed", v


def test_numbered_list_titled_for_another_package():
    cells = [(60, 730, "SC-70-5 Pin assignment")] + [(60, 700 - 14 * k, f"{k + 1}. {n}") for k, n in enumerate(SC70)]
    v = _check(cells, SC70, "MCP6001T-I/OT")
    assert v["status"] != "agreed", v


def test_letter_variant_the_heading_does_not_name():
    rows = [("MCP6231", "MCP6232", "Symbol"), ("1", "1", "VOUT"), ("4", "2", "VIN-"), ("3", "3", "VIN+"), ("5", "8", "VDD"), ("-", "5", "VINB+"),
            ("-", "6", "VINB-"), ("-", "7", "VOUTB"), ("2", "4", "VSS")]
    cells = [(60 + 75 * c, 700 - 14 * k, r[c]) for c in range(3) for k, r in enumerate(rows)]
    v = _check(cells, ["VOUT", "VSS", "VIN+", "VIN-", "VDD"], "MCP6231UT-I/OT")
    assert v["status"] != "agreed", v


def test_a_list_titled_for_this_package_or_for_none_still_confirms():
    mine = ["VOUT", "VSS", "VIN+", "VIN-", "VDD"]
    for title in ("PIN FUNCTIONS (SOT-23-5)", "PIN FUNCTIONS (SOT-23 / SC-70)", "PIN FUNCTIONS"):
        cells = [(60, 740, title)] + [(60, 700 - 26 * k, f"{n} (Pin {k + 1}): text about it.") for k, n in enumerate(mine)]
        assert _check(cells, mine, "MCP6001T-I/OT")["status"] == "agreed", title


def test_headings_that_say_another_package_or_device_in_other_words():
    """Review 2026-12-22: a TI code, a sister device, a package no word is known for, reversed pins, a package title further up."""
    for title in (["PIN FUNCTIONS (DCK)"], ["PIN FUNCTIONS (MCP6001U)"], ["PIN FUNCTIONS (KS5 Package)"], ["PIN FUNCTIONS (SOT-23-5R)"],
                  ["5-Lead SC-70 Package", "Line one of text.", "Line two of text.", "Line three of text.", "PIN FUNCTIONS"],
                  ["PIN FUNCTIONS (SC-70)", "See also SOT-23-5"],
                  ["Pin functions of the MCP6001 device in the five lead small SC-70 package option"]):
        top = [(60, 780 - 14 * i, t) for i, t in enumerate(title)]
        cells = top + [(60, 690 - 26 * k, f"{n} (Pin {k + 1}): text about it.") for k, n in enumerate(SC70)]
        assert _check(cells, SC70, "MCP6001T-I/OT")["status"] != "agreed", title
