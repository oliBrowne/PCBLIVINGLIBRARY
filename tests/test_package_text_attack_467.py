"""PR 467 attacks: a sibling's row, or a width or number the reader does not know, must not confirm the BOM's package."""
from ecadlib import package_text as P

PAD = "x" * 250 + "\n"


def _ok(text, mpn, land):
    return P.confirms([PAD + text], mpn, land)[0]


def test_a_taped_to92_is_not_confirmed_by_its_bulk_siblings_row():
    # onsemi PN2222A-D, page 2 (rows as printed) and page 6: "TO-92 (Ammo, Tape and Reel)", 0.200 in lead form
    rows = "PN2222ABU PN2222A TO-92 3L Bulk\nPN2222ATA PN2222A TO-92 3L Ammo\nPN2222ATF PN2222A TO-92 3L Tape and Reel\n"
    assert _ok(rows, "PN2222ABU", "TO-92_Inline")
    assert not _ok(rows, "PN2222ATA", "TO-92_Inline")
    assert not _ok(rows, "PN2222ATF", "TO-92_Inline")


def test_a_wide_soic_is_not_confirmed_as_the_narrow_one():
    land = "SOIC-16_3.9x9.9mm_P1.27mm"
    adi = ("16-Lead Standard Small Outline Package [SOIC_N] Narrow Body (R-16)\n16-Lead Standard Small Outline Package [SOIC_W]\n"
           "Wide Body (RW-16)\nADM3202ARNZ 16-Lead SOIC_N R-16\nADM3202ARWZ 16-Lead SOIC_W RW-16\n")
    assert _ok(adi, "ADM3202ARNZ", land)
    assert not _ok(adi, "ADM3202ARWZ", land)
    for row in ("AB1234DW SOIC-16 WB", "AB1234DW WB SOIC-16", "AB1234DW SO-16 Large", "AB1234DW 16-Lead Wide Body SOIC",
                "AB1234DW ACTIVE SOIC DW 16 40"):
        assert not _ok("AB1234D SOIC-16 (3.9 mm x 9.9 mm)\n" + row, "AB1234DW", land), row


def test_a_rows_own_lead_count_is_not_overruled_by_a_siblings():
    # TI SLOS263W: only the 14-lead SOIC has its count in brackets; LMV358IDR's row says 8
    text = "LMV324 SOIC (14) 8.65 mm x 3.91 mm\nLMV358IDR ACTIVE SOIC D 8 2500 Green\n"
    assert not _ok(text, "LMV358IDR", "SO-14_3.9x8.65mm_P1.27mm")


S16, S14 = "SOIC-16_3.9x9.9mm_P1.27mm", "SO-14_3.9x8.65mm_P1.27mm"


def test_only_the_numbers_own_rows_count_when_the_sheet_prints_it():
    two = "Q1234B-7-F SOT-23\nQ1234B-13-F SOT-323"
    ok = lambda text, mpn: P.confirms([PAD + text], mpn, "SOT-23", three=True)[0]
    assert ok(two, "Q1234B-7-F") and not ok(two, "Q1234B-13-F") and not ok(two, "Q1234B")
    assert not ok("Q1234B-7-F SOT-23\nQ1234B-13-F", "Q1234B-13-F")         # printed, its package not
    assert not ok("Q1234B-7-F SOT-23", "Q1234B-13-F")                       # printed nowhere: a sibling's row


def test_a_to92_is_confirmed_on_straight_leads_only():
    ok = lambda text, mpn: P.confirms([PAD + text], mpn, "TO-92_Inline", three=True)[0]
    # onsemi 2N3906-D and 2N3904-D: how it is sold stands two lines below the package
    rows = "2N3906G TO-92\n(Pb-Free)\n5000 Units / Bulk\n2N3906RLRPG TO-92\n(Pb-Free)\n2000 / Tape & Ammo Box\n"
    assert ok(rows, "2N3906G") and not ok(rows, "2N3906RLRPG")
    assert not ok("2N3904TA TO-92-3 LF\n(Pb-Free)\n2000 Units / Fan-Fold\n", "2N3904TA")
    assert not ok("Q1234BU TO-92 Bulk", "Q1234TA") and not ok("Q1234TA TO-92", "Q1234TA")
    for x in ("bent leads", "lead form 3", "LF", "staggered", "SMD", "(T7)", "5 leads", "horizontal"):
        assert not P.confirms([PAD + f"Q1234A TO-220 50/tube\nQ1234T TO-220 {x}"], "Q1234T", "TO-220-3_Vertical", three=True)[0], x
    assert P.confirms([PAD + "Q1234T TO-220AB 50/tube"], "Q1234T", "TO-220-3_Vertical", three=True)[0]


def test_a_width_not_understood_takes_no_size_from_a_sibling():
    same = "D (SOIC, 16) 9.9 mm x 3.9 mm\nQ1234D SOIC (D) | 16 2500\n"
    assert _ok(same, "Q1234D", S16)
    for x in ("SOIC (D) | 16 wide", "WB SOIC (D) | 16", "SOIC (D) | 16 1000 7.5 mm", "Large SOIC (D) | 16", "SOIC (D) | 16 300 mil",
              "SOIC_W (D) | 16", "SOIC (D) | 16 MS-013", "SO16W", "SOICW-16", "SOIC-16_WB", "SOIC_N 16 7.5 mm"):
        assert not _ok(same + "Q1234DW " + x, "Q1234DW", S16), x
    assert not _ok("Q1234DW wide body\nSOIC-16 (3.9 mm x 9.9 mm)", "Q1234DW", S16)
    for x in ("16-Lead SOIC_N", "SO16N", "NB SOIC-16", "Narrow SO-16", "SOIC-16, narrow body"):
        assert _ok("Q1234DW " + x, "Q1234DW", S16), x


def test_a_number_not_understood_takes_no_lead_count_from_a_sibling():
    head = "D (SOIC, 14) 8.65 mm x 3.91 mm\nPW (TSSOP, 14) 5 mm x 4.4 mm\nDBV (SOT-23, 5) 2.9 mm x 1.6 mm\n"
    assert _ok(head + "Q1234D SOIC (D) | 14", "Q1234D", S14) and _ok(head + "Q1234D SOT-23 (DBV) | 5", "Q1234D", "SOT-23-5")
    assert not _ok(head + "Q1234D SOIC (D)", "Q1234D", S14) and not _ok(head + "Q1234D SOT-23 (DBV)", "Q1234D", "SOT-23-5")     # its own row says it, or nobody
    for x in ("SOIC (D) 8 2500", "SOIC (D) - 8", "SOIC (D)/8", "SOIC (D) 2500 8", "8 | SOIC (D)", "8 leads | SOIC (D)", "SOIC (D) Pins=8"):
        assert not _ok(head + "Q1234D " + x, "Q1234D", S14), x
        assert not _ok(head + "Q1234D " + x.replace("SOIC (D)", "TSSOP (PW)"), "Q1234D", "TSSOP-14_4.4x5mm_P0.65mm"), x
    for x in ("SOT-23 (DBV) 6 3000", "6 | SOT-23 (DBV)"):
        assert not _ok(head + "Q1234D " + x, "Q1234D", "SOT-23-5"), x
    # a reel's size and tape width say nothing of a transistor's leads
    assert P.confirms([PAD + "MMBT3904-7-F SOT23 K1N 7 8 3,000 Reel"], "MMBT3904-7-F", "SOT-23", three=True)[0]
