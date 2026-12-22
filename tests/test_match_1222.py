"""Matching a BOM line to KiCad's symbols and lands, 2026-12-22: names that go on with a digit, reel codes, common-mode
chokes, headers' measurements, number ranges, battery lands. Plain functions: python3 -m tests.run_all test_match_1222"""
from ecadlib import librarian as L, pin_text as PT
from tests.test_name_match_autocheck import DIODE, _Run, _chain, _variant

BUS = [("1", "GND"), ("2", "VREF1"), ("3", "SCL1"), ("4", "SDA1"), ("5", "SDA2"), ("6", "SCL2"), ("7", "VREF2"), ("8", "EN")]


def _with_pdf(mpn, name, land, case, device, pages, agreed=True):
    """variant_agrees for an 8-pin bus part whose datasheet pages are `pages` and whose pin table agrees."""
    class Run(_Run):
        def datasheet_pdf(self, item, ln, row, st, mpn):
            return b"%PDF", "x.pdf"

        def drawn_kicad_pins(self, *a, **k):
            return None

        def kicad(self):
            k = super().kicad()
            k.footprints = {land.split(":")[-1]: [land.split(":")[0]]}
            return k
    keep = PT.page_texts, PT.check_pdf
    PT.page_texts = lambda data: pages
    PT.check_pdf = lambda *a, **k: {"status": "agreed" if agreed else "unchecked", "pins": 8, "page": 5}
    try:
        st = {"hint_fp": land, "tried": []}
        row = {"src_package": case, "src_package_device": device, "src_package_from": "digikey", "src_several": "",
               "src_mpn": mpn}
        ok = Run().variant_agrees(st, {"footprint": {"kicad": ""}, "description": "", "name": mpn},
                                  {"footprint": "", "description": "", "value": ""}, row, None, mpn, f"Interface:{name}",
                                  _chain(name, BUS, land))
    finally:
        PT.page_texts, PT.check_pdf = keep
    return ok, st["tried"]


def test_a_digit_right_after_the_kicad_name_is_another_type_number():
    R = L.runs_on
    assert R("AB9306DP1,125", "AB9306DP") == "1"                 # the package code goes on: DP1 is not DP
    assert R("AB1234", "AB123") == "4"                           # a number going on
    assert R("SN74LVC1G079", "74LVC1G07") == "9"
    for mpn, name in (("AB9306DP,118", "AB9306DP"), ("AB9306DPR", "AB9306DP"), ("AB9306DP-1", "AB9306DP"),
                      ("LM358DR", "LM358"), ("BAT54S-7-F", "BAT54S"), ("MBR0520LT1G", "MBR0520LT"),
                      ("BZX84-C3V3,215", "BZX84Cxx"), ("LM358", "LM358"), ("XY1", "LM358")):
        assert R(mpn, name) == "", (mpn, name)


TSSOP = ("Package_SO:TSSOP-8_3x3mm_P0.65mm", '8-TSSOP, 8-MSOP (0.118", 3.00mm Width)', "8-TSSOP")


def test_two_types_of_one_ordering_table_are_never_one_part():
    pages = {3: "AB9306DP 306P TSSOP8 SOT505-1\nAB9306DP1 306T TSSOP8 SOT505-2"}
    ok, tried = _with_pdf("AB9306DP1,125", "AB9306DP", *TSSOP, pages)
    assert not ok and "another type number" in " ".join(tried), tried
    ok, tried = _with_pdf("AB9306DP1Z", "AB9306DP", *TSSOP, pages)     # DP1 + Z, the reel: the table says so
    assert not ok and "page 3" in " ".join(tried), tried
    ok, tried = _with_pdf("AB9306DPR", "AB9306DP", *TSSOP, pages)      # a letter after it: the pin table's to confirm
    assert ok, tried


def test_a_temperature_grade_after_a_package_code_is_still_a_suffix():
    pages = {1: "AB24C02-W AB24C02-R", 34: "Ordering: AB24C02 - W MN 6 T P"}
    assert _with_pdf("AB24C02-WMN6TP", "AB24C02-WMN", *TSSOP, pages)[0]
    assert not _with_pdf("AB24C02-WMN6TP", "AB24C02-WMN", *TSSOP, {**pages, 2: "AB24C02-WMN SO8"})[0]
    assert not _with_pdf("AB24C02-WMN6TP", "AB24C02-WMN", *TSSOP, pages, agreed=False)[0]   # the pins still decide


def test_a_two_pin_diode_keeps_its_case_check():
    ok, tried, _ = _variant("MBR0520LT1G", "Diode:MBR0520LT", DIODE, "Diode_SMD:D_SOD-123", "SOD-123")
    assert ok, tried


def _library(symbols, footprints=()):
    lib = L.KiCadLibrary.__new__(L.KiCadLibrary)
    lib.symbols = {n: [l] for l, n in (x.split(":") for x in symbols)}
    lib.footprints = {n: [l] for l, n in (x.split(":") for x in footprints)}
    lib.error = None
    lib._build_norm()
    return lib


def test_a_whole_reel_code_comes_before_the_longest_name():
    lib = _library(["Diode:1N4148W", "Diode:1N4148WT", "Diode:1N4148WS", "Diode:MBR0520LT"])
    assert lib.find_symbol("1N4148WT1G")[0] == "Diode:1N4148W"
    assert "check" in lib.find_symbol("1N4148WT1G")[1]               # its case still has to confirm it
    assert lib.find_symbol("1N4148WT3G")[0] == "Diode:1N4148W"
    assert lib.find_symbol("1N4148WT")[0] == "Diode:1N4148WT"
    assert lib.find_symbol("1N4148WT-7")[0] == "Diode:1N4148WT"
    assert lib.find_symbol("1N4148WS-7-F")[0] == "Diode:1N4148WS"
    assert lib.find_symbol("MBR0520LT1G")[0] == "Diode:MBR0520LT"    # no shorter name of that part: as before
    for case, ok in (("SOD-123", True), ("SC-79, SOD-523", False), ("", False)):
        assert _variant("1N4148WT1G", "Diode:1N4148W", DIODE, "Diode_SMD:D_SOD-123", case)[0] == ok, case
