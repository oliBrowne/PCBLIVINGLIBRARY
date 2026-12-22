"""PR 467, stress test on d9ce9a92 (2026-12-22): one word on the part's own row that nothing explains may be the name of its package, so
that nothing is taken for it from elsewhere in the sheet; a package drawing's number whose body is another or unknown, and a cell that
runs on below a name, confirm nothing (ecadlib.package_text). No pytest needed: python3 -m tests.run_all test_package_text_strict_1222"""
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


def test_a_row_every_word_of_which_is_explained_still_lets_the_sheet_speak():
    for head, row in (("Ordering information", "AB1234ZE-7 3,000 / Tape & Reel"), ("Ordering information", "AB1234ZE-7 Active -40 to 125\u00b0C 3000 Reel"),
                      ("Device Marking Shipping", "AB1234ZE-7 K2 3000 / Tape & Reel"), ("Part number Qualified Quantity", "AB1234ZE-7 no 10 000"),
                      ("Device Reel size (inches) Tape width (mm) Quantity per reel", "AB1234ZE-7 7 8 3,000")):
        assert _ok(f"{TOP}{head}\n{row}\n"), row
    # Vishay prints yes/no and the marking below the number; onsemi one 'SOT-23' for the whole table and markings that change with the part
    assert _ok(f"{TOP}PART ORDERING CODE QUALIFIED\nMARKING\nMINIMUM\nORDER QUANTITY\nAB1234ZE-7 no\nAH Single\n3 000\n")
    table = "ORDERING INFORMATION\nDevice Marking Package Shipping\nAB1234AK-7 %s 3000\nAB1234BK-7 %s 3000\nAB1234CK-7 %s 3000\nAB1234ZE-7 %s 3000\n"
    assert _ok(TOP + table % ("1A", "1B", "1E", "1G")) and not _ok(TOP + table % ("3L", "5L", "6L", "8L"))


def test_a_named_row_with_a_strange_word_takes_no_size_from_elsewhere():
    head, land = "PW (TSSOP, 14) 5 mm x 4.4 mm\n", "TSSOP-14_4.4x5mm_P0.65mm"
    assert _ok(FILL + head + "AB1234PWR Active Production TSSOP (PW) | 14 2000 | LARGE T&R Yes NIPDAU -40 to 125 AB1234", "AB1234PWR", land)
    assert not _ok(FILL + head + "AB1234PWR Active Production TSSOP (PW) | 14 2000 ZORG0806X", "AB1234PWR", land)


def test_axial_leads_are_an_axial_land_only():
    text = "AB1234 rectifier\nCase: %s\n" + FILL + "Ordering information\nAB1234RLG Axial Lead 1500 / Tape & Reel\n"
    assert _ok(text % "DO-201AD", "AB1234RLG", "D_DO-201AD_P15.24mm_Horizontal", diode=True)
    assert not _ok(text % "SMA", "AB1234RLG", "D_SMA", diode=True)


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
