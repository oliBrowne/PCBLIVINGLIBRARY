"""PR 467, stress tests of 2026-12-22: a word on the part's own row, or a statement about it in any words, may name a package no list knows, so
nothing but the row itself is evidence; a package drawing's number whose body is another or unknown, a cell that runs on below a name and
a longer number that is not listed confirm nothing (ecadlib.package_text). No pytest needed: python3 -m tests.run_all test_package_text_strict_1222"""
from ecadlib import package_text as P

FILL = "Absolute maximum ratings and electrical characteristics at 25 C ambient unless noted otherwise.\n" * 4
TOP = "AB1234 Series\nLow noise device\nFEATURES\nSOT-23 package\n" + FILL
HEADS = ("Ordering information", "Ordering information\nPart Number Marking Package Quantity", "Device Package Qty")
ROWS = ("AB1234ZE-7 %s 3000/Reel", "AB1234ZE-7 %s", "%s AB1234ZE-7 Tape and reel", "AB1234ZE-7 K2 %s -40 to 125 3000",
        "AB1234ZE-7-R | %s | 3,000 | Active", "AB1234ZE-7\n%s\n3000", "AB1234ZE-7 3000\n%s")


def _ok(text, mpn="AB1234ZE-7", land="SOT-23", **k):
    return P.confirms([text], mpn, land, **dict({"three": True}, **k))[0]


def _held(word):
    for row in ROWS:
        for head in HEADS:
            for sibling in ("AB1234AK-7 SOT-23 3000/Reel\n", ""):
                assert not _ok(f"{TOP}{head}\n{sibling}{row % word}\n"), (word, row, head, sibling)


def test_a_package_word_like_a_part_number_is_not_the_siblings_package():
    for word in ("VML0806", "PLP1010-4", "PLP1616-5", "PLP1820-6", "EFCP1313", "ML1220", "HEMT0604", "SPB08", "FFP1616-6D"):
        _held(word)


def test_any_word_not_explained_holds():
    for word in ("Flatpack", "MicroLead", "Zorg", "ZORGPACK", "1010", "0806", "1616-5", "2 x 2 mm", "1.0x0.6", "3-land", "Thin", "ball", "6",
                 "2020", "Leadless", "Wafer"):
        _held(word)


def test_a_row_with_only_a_package_code_letter_holds():
    for word in ("D", "K", "ZA", "LL"):
        _held(word)


def test_a_named_row_with_a_strange_word_takes_no_size_from_elsewhere():
    head, land = "PW (TSSOP, 14) 5 mm x 4.4 mm\n", "TSSOP-14_4.4x5mm_P0.65mm"
    assert _ok(FILL + head + "AB1234PWR Active Production TSSOP (PW) | 14 2000 | LARGE T&R Yes NIPDAU -40 to 125 AB1234", "AB1234PWR", land)
    assert not _ok(FILL + head + "AB1234PWR Active Production TSSOP (PW) | 14 2000 ZORG0806X", "AB1234PWR", land)


def test_a_drawings_number_of_another_or_an_unknown_body_holds():
    land = "TSSOP-8_4.4x3mm_P0.65mm"
    ok = lambda t: _ok(FILL + t, "AB1234DP1", land)
    assert ok("AB1234DP1 TSSOP8") and ok("AB1234DP1 TSSOP8 SOT530-1")
    for x in ("plastic thin shrink small outline package; 8 leads; body width 3 mm SOT505-2", "SOT505-2", "SOT505-1", "SOT765-1", "CASE 846A", "MO-187",
              "\nSOT505-2", "3000\nPackage outline TSSOP8 SOT505-2"):
        assert not ok(f"AB1234DP1 TSSOP8 {x}"), x
    assert _ok(FILL + "AB1234D SO16 plastic small outline package; 16 leads; body width 3.9 mm SOT109-1", "AB1234D", "SOIC-16_3.9x9.9mm_P1.27mm")


def test_a_name_that_runs_on_below_it_holds():
    for x in ("-5", "Thin", "(Thin)", "5L", "Flat lead", "Thin 3000"):
        assert not _ok(f"{FILL}AB1234ZE-7 SOT-23\n{x}"), x
        assert not _ok(f"{FILL}AB1234ZE-7 SOT-23 3000\n{x}"), x
    for x in ("(Pb-Free)", "3000", "Tape & Reel"):
        assert _ok(f"{FILL}AB1234ZE-7 SOT-23\n{x}"), x


def test_tis_x_is_the_lead_count_of_the_row():
    shape = P.read_shape({"name": "SOT-563", "pin_count": 6, "body_width": {"nom": 1.2}, "body_length": {"nom": 1.6}})
    text = FILL + "AB1234DRLR ACTIVE SOT-5X3 DRL 6 4000 Green (RoHS"
    assert P.confirms_read([text], "AB1234DRLR", shape)[0]
    assert not P.confirms_read([text.replace("DRL 6", "DRL 8")], "AB1234DRLR", shape)[0]


def test_a_statement_about_this_number_in_any_words_is_not_the_sheets_one_package():
    names = ("VML0806", "F5", "PLP", "LLP", "TSM", "SSM", "UMT3", "Zorg", "PLP1616-5")
    for says in ("The AB1234ZE-7 is supplied in the %s package.", "AB1234ZE-7 is housed in a %s package.", "AB1234ZE-7 comes in %s.",
                 "AB1234ZE-7 ships as %s", "The AB1234AK-7 is in SOT-23 and the AB1234ZE-7 in %s."):
        for name in names:
            assert not _ok(f"{TOP}{says % name}\nOrdering information\nAB1234AK-7 2F SOT-23 3000\n"), (says, name)
    assert not _ok(f"{TOP}Product Marking Reel\nAB1234ZE-7 CPH3 3000") and _ok(f"{TOP}Product Marking Package Reel\nAB1234ZE-7 2F SOT-23 3000")


def test_every_longer_number_the_sheet_prints_must_be_listed():
    ok = lambda t: _ok(FILL + t, "AB1234")
    assert ok("AB1234-7 SOT-23 3000\nAB1234-13 SOT-23 10000") and ok("AB1234 SOT-23\nOrder this document by AB1234/D")
    assert not ok("AB1234-7 SOT-23 3000\nAB1234-VM VML0806 3000") and not ok("AB1234 SOT-23\nAB1234-VM VML0806 3000")


def test_a_footnote_and_the_rest_of_a_sentence_speak_against_the_row():
    row, land = "AB1234S SOIC-8 3.9 mm x 4.9 mm (3)\n", "SOIC-8_3.9x4.9mm_P1.27mm"
    assert _ok(FILL + row + "(3) Moisture level 1", "AB1234S", land) and not _ok(FILL + row + "(3) Obsolete; new lots ship in MSOP-8", "AB1234S", land)
    assert not _ok(FILL + "AB1234 SOT-23-5\nAB1234 is offered in SOT-23-5 and\nSOIC-8 packages", "AB1234", "SOT-23-5")
    assert not _ok(FILL + "744043100 744043101 SOIC-8 3.9 mm x 4.9 mm", "744043100", land)       # another number beside it
