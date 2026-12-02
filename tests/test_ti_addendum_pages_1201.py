"""TI's back matter (Package Option Addendum, tape-and-reel and package-materials pages) must not take the read's page
budget from the drawing and land pattern that follow it (30-part run, 2026-12-01: BQ24075RGTR was sent no drawing,
INA226AIDGSR no land pattern). The page texts are SYNTHETIC, laid out like TI's pages, not copies."""
from ecadlib import ds_route as R

FILL = "Electrical characteristics VDD supply current typical conditions"
NOTICE = "IMPORTANT NOTICE Texas Instruments Incorporated and its subsidiaries reserve the right to make corrections"


def _ti_pages(part, pkg, code, pins):
    """A 41-page TI datasheet in the old layout: ordering table p2, pin table p6, addendum p34-35, tape and reel
    p36-37, then image-only MECHANICAL DATA / thermal pad / LAND PATTERN DATA pages (no text layer) and the notice."""
    t = [FILL] * 41
    t[1] = f"ORDERING INFORMATION\nPART NUMBER PACKAGE MARKING\n{part} {pkg} {code} {pins} 3000"
    t[5] = ("PIN FUNCTIONS\nTERMINAL I/O DESCRIPTION\nNAME NO.\nIN 1 I Input supply\nGND 2 - Ground\n"
            "OUT 3 O Output\nEN 4 I Enable\n(TOP VIEW)")
    t[33] = ("PACKAGE OPTION ADDENDUM\nwww.ti.com 12-Aug-2010\nAddendum-Page 1\nPACKAGING INFORMATION\n"
             "Orderable Device Status (1) Package Type Package Drawing Pins Package Qty Eco Plan\n"
             f"{part} ACTIVE {pkg} {code} {pins} 3000 Green (RoHS & no Sb/Br) CU NIPDAU Level-2-260C-1 YEAR")
    t[34] = "PACKAGE OPTION ADDENDUM\nwww.ti.com 12-Aug-2010\nAddendum-Page 2\n(1) The marketing status values are defined"
    t[35] = ("TAPE AND REEL INFORMATION\n*All dimensions are nominal\nDevice Package Type Package Drawing Pins SPQ "
             f"Reel Diameter (mm) Reel Width W1 (mm) A0 (mm) B0 (mm) K0 (mm)\n{part} {pkg} {code} {pins} 3000 330.0 12.4 3.3 3.3 1.1")
    t[36] = ("PACKAGE MATERIALS INFORMATION\n*All dimensions are nominal\nDevice Package Type Package Drawing Pins SPQ "
             f"Length (mm) Width (mm) Height (mm)\n{part} {pkg} {code} {pins} 3000 346.0 346.0 29.0")
    t[37] = t[38] = t[39] = ""                         # MECHANICAL DATA, THERMAL PAD, LAND PATTERN DATA: images only
    t[40] = NOTICE
    return t


def test_ti_addendum_does_not_stand_in_for_the_image_only_drawing():
    texts = _ti_pages("BQ24075RGTR", "QFN", "RGT", 16)
    pages, why = R.pick_pages(texts, 6, "BQ24075RGTR", "BQ24075RGTR")
    assert {38, 39, 40} <= set(pages), (pages, why)    # the drawing, thermal pad and land pattern pages
    assert "drawing" not in why.get(34, []), why       # the addendum is the ordering page, not the drawing
    assert 36 not in pages and 37 not in pages, (pages, why)   # tape and reel / package materials
    assert 6 in pages, (pages, why)                    # the pin table still goes


def test_tape_and_reel_pages_do_not_score_for_naming_the_mpn():
    rows = R.page_scores(_ti_pages("INA226AIDGSR", "VSSOP", "DGS", 10), "INA226AIDGSR", "INA226AIDGSR")[0]
    assert rows[35]["noise"] and rows[36]["noise"]
    assert rows[35]["mpn"] == 0 and rows[36]["mpn"] == 0, (rows[35], rows[36])
    assert rows[33]["drawing"] == 0 and rows[33]["ordering"] > 0, rows[33]
    assert rows[37]["drawing"] > 0 and rows[38]["drawing"] > 0, (rows[37], rows[38])   # still the image drawing pages
