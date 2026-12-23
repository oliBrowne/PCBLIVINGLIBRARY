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


def test_a_common_mode_choke_the_part_search_names_is_no_two_pin_inductor():
    item = {"folder": "Components/Inductors", "description": "", "footprint": {"kicad": "", "ref": ""},
            "parameters": [{"name": "Manufacturer Part Number", "value": "AB2012-900-2P"}]}
    ln = {"value": "", "designator": "L1", "mpn": "AB2012-900-2P"}
    assert L.passive_kind(dict(item), ln) == "L"
    assert L.passive_kind(dict(item), ln, "CMC 370MA 2LN 90 OHM SMD") is None
    assert L.passive_kind(dict(item), ln, "COMMON MODE CHOKE 90OHM") is None
    for plain in ("FIXED IND 10UH 1.2A 180MOHM SMD", "FERRITE BEAD 600 OHM 0603 1LN"):
        assert L.passive_kind(dict(item), ln, plain) == "L", plain


HDR = {"connector": "Header", "contact": "Male Pin", "pitch": '0.100" (2.54mm)', "positions": "2", "rows": "1",
       "loaded": "All", "shrouding": "Unshrouded", "mounting": "Through Hole", "termination": "Solder",
       "fastening": "Push-Pull"}


def test_a_header_with_a_wall_or_a_lock_is_no_plain_header():
    from ecadlib import search_land as SL
    N = lambda **k: L.not_plain_header(SL.dims_text({**HDR, **k}))
    assert N() == "" and L.not_plain_header("") == ""
    for k in ({"shrouding": "Shrouded - 1 Wall"}, {"fastening": "Friction Lock"}, {"contact": "Female Socket"},
              {"mounting": "Surface Mount"}, {"loaded": "9"}, {"features": "Keyed"}):
        assert N(**k) == list(k.values())[0], k
    from ecadlib.part_lookup import specs_from_pairs
    d = specs_from_pairs([("Connector Type", "Header"), ("Fastening Type", "Friction Lock"),
                          ("Row Spacing - Mating", '0.100" (2.54mm)')])["dims"]
    assert d["fastening"] == "Friction Lock" and d["row_spacing"] == '0.100" (2.54mm)'


TWO = {**HDR, "rows": "2", "positions": "6", "row_spacing": '0.100" (2.54mm)'}


def test_a_plain_two_row_header_is_named_by_its_measurements():
    from ecadlib import search_land as SL
    names = {"PinHeader_2x03_P2.54mm_Vertical", "PinHeader_1x06_P2.54mm_Vertical", "PinSocket_2x03_P2.54mm_Vertical"}
    land = lambda d: SL.land(SL.dims_text(d), None, "CONN HEADER VERT 6POS", names)[0]
    got = land(TWO)
    assert got["pick"] == "PinHeader_2x03_P2.54mm_Vertical" and got["rule"] == "header2"
    for change in ({"row_spacing": '0.200" (5.08mm)'}, {"row_spacing": "-"}, {"positions": "5"}, {"loaded": "5"},
                   {"shrouding": "Shrouded - 4 Wall"}, {"rows": "3"}, {"mounting": "Surface Mount"}, {"features": "Keyed"},
                   {"mounting": "Through Hole, Right Angle"}, {"connector": "Receptacle", "contact": "Female Socket"}):
        assert land({**TWO, **change}) is None, change


def test_two_rows_are_numbered_across_only_when_the_drawing_shows_it():
    from ecadlib import search_land as SL
    across = [(100, 100, "1", 8), (100, 120, "2", 8), (140, 120, "End", 8)]
    along = [(100, 100, "1", 8), (120, 100, "2", 8), (140, 120, "6", 8)]
    away = [(20, 500, "1", 8), (38, 500, "2", 8), (400, 100, "6", 8)]       # numbered headings of a text page
    O = SL.odd_even
    assert O([(1, across)], 6) and O([(1, across), (6, away)], 6)
    assert O([(1, [(100, 100, "1", 8), (100, 120, "2", 8), (120, 100, "3", 8), (140, 120, "6", 8)])], 6)
    assert O([(1, [(100, 100, "1", 8), (120, 100, "2", 8), (120, 140, "End", 8)])], 6)      # the header drawn upright
    for pages in ([(1, along)], [(1, across), (2, along)], [(1, away)], [], [(1, across[:2])], [(1, across[1:])]):
        assert not O(pages, 6), pages


def test_a_number_range_in_a_land_name_holds_the_numbers_between():
    lib = _library([], ["TestPoint:TestPoint_Keystone_5000-5004_Miniature", "TestPoint:TestPoint_Keystone_5005-5009_Compact",
                        "TerminalBlock_WAGO:TerminalBlock_WAGO_2330-2502_2x02_P2.54mm",
                        "Battery:BatteryHolder_Keystone_1042_1x18650"])
    F = lib.footprint_by_maker_number
    assert F("5001", ("Keystone Electronics",)) == "TestPoint:TestPoint_Keystone_5000-5004_Miniature"
    assert F("5005", ("Keystone Electronics",)) == "TestPoint:TestPoint_Keystone_5005-5009_Compact"
    assert F("1042", ("Keystone Electronics",)) == "Battery:BatteryHolder_Keystone_1042_1x18650"
    assert F("5010", ("Keystone Electronics",)) is None and F("4999", ("Keystone Electronics",)) is None
    assert F("5001", ("Molex",)) is None and F("5001", ()) is None and F("5001", ("Keystone Electronics", "Molex")) is None
    assert F("2400", ("WAGO",)) is None                              # a series and its pin code is no range
    R = L.in_number_range
    assert not R("53261", "53261-0471") and not R("50010", "5000-5004") and not R("5001", "5004-5000")


def _battery(texts, pads=((1, -10), (2, 10))):
    t = "".join(f'(fp_text user "+" (at {x} {y} 0) (layer "F.SilkS"))' for x, y in texts)
    p = "".join(f'(pad "{n}" smd rect (at {x} 0) (size 2 2) (layers "F.Cu"))' for n, x in pads)
    return f'(footprint "B" (layer "F.Cu") {t} {p})'


def test_the_pad_a_battery_land_prints_its_plus_at():
    P = L.plus_at_pad
    assert P(_battery([(-10, -4), (-8, 0)])) == "1"
    assert P(_battery([(10, -4)])) == "2"                            # never read as pad 1's
    assert P(_battery([])) == "" and P(_battery([(0, 0)])) == "" and P(_battery([(-10, 3), (10, 3)])) == ""
    lands = {"Battery:BatteryHolder_AB_1_1x18650": _battery([(-10, -4)]), "Battery:BatteryHolder_AB_2_2xAA": _battery([(-10, -4)]),
             "Battery:BatteryHolder_AB_3_1x20mm": _battery([(10, -4)])}
    keep, L.K.load_footprint = L.K.load_footprint, lambda ref, http: (lands[ref], None)
    try:
        run = _Run()
        run.http = None
        ok = [run.plus_on_pad_1(["kicad", *r.split(":")]) for r in lands]
    finally:
        L.K.load_footprint = keep
    assert ok == [True, False, False]                                # two cells, a plus at pad 2: no such symbol


def test_a_battery_holders_name_gives_its_cells_not_a_body():
    from ecadlib import datasheet as D
    assert D.name_facts("BatteryHolder_AB_1056_1x12mm")["body"] is None
    assert D.name_facts("SOIC-8_3.9x4.9mm_P1.27mm")["body"] == (3.9, 4.9)
    assert D.name_facts("QFN-8_1x1.2mm_P0.4mm")["body"] == (1.0, 1.2)
    assert D.name_facts("BatteryHolder_AB_9_21.5x16mm")["body"] == (21.5, 16.0)


JST = ["B2B-AB-K-S\nS2B-AB-K-S\nB2B-AB-SM4-TB", "Header type:\nB\u2026Top entry type\nS\u2026Side entry type\nColor: "
       "S\u2026Natural(White),\n No indication\u2026Ivory, E\u2026Blue, K\u2026Black"]


def test_a_code_the_datasheet_lists_as_a_colour_is_the_same_land():
    C = L.colour_code
    assert C(JST, "B2B-AB-K-S(LF)(SN)", "B2B-AB-K").startswith("S")
    assert not C(JST, "B2B-AB-K-K", "B2B-AB-K")                      # a colour, but the sheet does not list that number
    assert not C(JST, "B2B-AB-SM4-TB", "B2B-AB-SM4")                 # a reel, no colour
    assert not C(JST + ["B2B-AB-K"], "B2B-AB-K-S", "B2B-AB-K")       # the bare name is a model of its own
    assert not C([JST[0], "S\u2026Side entry type"], "B2B-AB-K-S", "B2B-AB-K")
    assert not C([JST[0], "Boss: S\u2026With boss\nColor: E\u2026Blue"], "B2B-AB-K-S", "B2B-AB-K")
    assert not C(JST, "B2B-AB-K-1", "B2B-AB-K") and not C([], "B2B-AB-K-S", "B2B-AB-K")


MOS = [("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D")]


def test_powerpak_so8_is_the_single_land_only_for_a_one_gate_symbol():
    P = L.powerpak_so8_fits
    one, case = "PowerPAK_SO-8_Single", "PowerPAK\u00ae SO-8"
    assert P(case, case, one, MOS)
    assert not P(case + " Dual", case, one, MOS) and not P(case, "PowerPAK\u00ae SO-8 Dual", one, MOS)
    assert not P("PowerPAK\u00ae 1212-8", case, one, MOS) and not P("PowerPAK\u00ae SO-8L", case, one, MOS)
    assert not P(case, "", one, MOS) and not P(case, case, "PowerPAK_SO-8_Dual", MOS)
    assert not P(case, case, one, MOS[:3] + [("4", "D"), ("5", "G")])
    assert not P(case, case, one, [("1", "S1"), ("2", "G1"), ("3", "S2"), ("4", "G2"), ("5", "D")])
    O = L.discrete_ordering_code
    assert O("-T1-E3", "Transistor_FET") and O("-T1-GE3", "Transistor_FET")
    for rest, lib in (("-T1", "Transistor_FET"), ("L-T1-E3", "Transistor_FET"), ("-T1-E3", "Diode"), ("DP-T1-GE3", "Transistor_FET")):
        assert not O(rest, lib), (rest, lib)
    land = "Package_SO:" + one
    ok, tried = _with_pdf_case("Si7000ADP-T1-E3", "Transistor_FET:Si7000ADP", MOS, land, case, case)
    assert ok, tried
    assert not _with_pdf_case("Si7000ADP-T1-E3", "Transistor_FET:Si7000ADP", MOS, land, "8-SOIC", case)[0]


def _with_pdf_case(mpn, ref, pins, land, case, device):
    st = {"hint_fp": land, "tried": []}
    row = {"src_package": case, "src_package_device": device, "src_package_from": "digikey", "src_several": "", "src_mpn": mpn}
    return _Run().variant_agrees(st, {"footprint": {"kicad": ""}, "description": ""}, {"footprint": "", "description": "",
                                 "value": ""}, row, None, mpn, ref, _chain(ref.split(":")[-1], pins, land)), st["tried"]


def test_a_crystals_frequency_is_not_its_part_number():
    from ecadlib import datasheet as D
    pad = "\nUltra miniature ceramic SMD crystal, frequency range 12.000 - 54.000 MHz, options and ordering codes"
    M = lambda text, mpn="ABM10-24.000MHZ-E20-T": D.mentions_part([text + pad], mpn)
    assert M("ABM10") is True and M("ABM10 series") is True
    # another crystal's sheet may name it too ("Low cost version of ABM10"): only a title that names no other series counts
    for other in ("ABM10W", "ABM11", "ABM1", "ABM100", "XABM10", "Series ABM10, ABM10W", "ABM11\nLow cost version of ABM10 crystal"):
        assert M(other) is False, other
    # a sister's sheet whose own title is only a picture (stress test of #479): the text begins with what it says of ABM10
    for other in ("Larger version of\nABM10\ncrystal", "Replaces\nABM10", "ABM10\nG", "Compared to:\nABM10", "See also\nABM10",
                  "ABM10\nis smaller"):
        assert M(other) is False, other
    body = "ABM10\nFEATURES:\n- low profile\n- wide range\n- reflow\n- lead free\n"
    assert M(body + "The ABM10W is wider. ABM10W is made in Texas") is False                # it names the sister as often
    assert M(body + "The ABM10W is wider than the ABM10") is True
    assert D.mentions_part(["ABM10" + pad], "ABM10-24.000MHZ-E20-T", whole=True) is not True


def test_do_27_is_the_do_201ad_body_with_a_hole_its_lead_enters():
    from ecadlib import stdparts as SP
    for case in ("DO-201AA, DO-27, Axial", "DO-27", "DO-201AD, Axial"):
        assert SP.footprint_for(["", case], "D", "")[0] == "D_DO-201AD_P15.24mm_Horizontal", case
    for case in ("DO-204AC, DO-15, Axial", "DO-27, SMC", "DO-27 Vertical"):
        assert SP.footprint_for(["", case], "D", "")[0] != "D_DO-201AD_P15.24mm_Horizontal", case


def test_the_standard_source_gives_a_choke_no_two_pin_symbol_either():
    from ecadlib import stdparts as SP
    got = SP.resolve([], "L", "744000001", "", search="CMC 260MA 2LN 600OHM SMD")
    assert got["symbol"] is None and "CMC" in got["sym_how"], got
    assert SP.resolve([], "L", "744000001", "", search="FIXED IND 10UH 1.2A SMD")["symbol"] == "L"


def test_a_test_point_is_one_pin_whatever_its_designator():
    from ecadlib import stdparts as SP
    M = SP.mechanical_symbol
    land = "kicad:TestPoint:TestPoint_AB_5000-5004_Miniature"
    assert M(land, "J69", {"1"})[0] == "TestPoint" and M(land, "TP3", {"1"})[0] == "TestPoint"
    assert M(land, "J69", {"1", "2"})[0] is None and M(land, "R1", {"1"})[0] is None and M(land, "", {"1"})[0] is None
    assert M("kicad:Fuse:Fuse_1206_3216Metric", "J1", {"1", "2"})[0] is None


def test_package_grade_and_packing_after_a_dash_are_not_the_part_number():
    from ecadlib import datasheet as D
    pad = " serial I2C bus EEPROM, 2-Kbit, supply voltage 1.7 V to 5.5 V, ordering information"
    M = lambda text, mpn: D.mentions_part([text + pad], mpn)
    assert M("M24C02-W M24C02-R", "M24C02-WMN6TP") is True
    for other in ("M24C04-W", "M24C64", "M93C02-W"):
        assert M(other, "M24C02-WMN6TP") is False, other
    assert M("ESP32", "ESP32-S3") is False and M("ESP32", "ESP32-WROOM32D") is False      # these name another part


def test_a_choke_never_shares_the_two_pin_inductors_symbol_file():
    def item(name):
        return {"name": name, "folder": "Components/Inductors", "description": "", "footprint": {"kicad": "", "ref": ""},
                "symbol": {"ref": "Inductor"}, "parameters": [{"name": "Manufacturer Part Number", "value": name}]}
    ln = {"value": "", "designator": "L1"}
    assert L.own_symbol_ref(item("744000001"), ln, "CMC 260MA 2LN 600OHM SMD") == "744000001"
    assert L.own_symbol_ref(item("744000002"), ln, "FIXED IND 10UH 1.2A SMD") == "Inductor"


def test_a_two_row_land_and_its_symbol_need_the_datasheets_numbering():
    from ecadlib import search_land as SL
    land, name = "Connector_PinHeader_2.54mm:PinHeader_2x03_P2.54mm_Vertical", "Conn_02x03_Odd_Even"
    across = [(1, [(100, 100, "1", 8), (100, 120, "2", 8), (140, 120, "End", 8)])]
    along = [(1, [(100, 100, "1", 8), (120, 100, "2", 8), (140, 120, "6", 8)])]
    chain = _chain(name, [(str(i), f"Pin_{i}") for i in range(1, 7)], "", "Connector*:*_2x??_*")

    def run(data, pages):
        class Run(_Run):
            http = None

            def datasheet_pdf(self, *a):
                return data, "x.pdf"

            def kicad(self):
                return _library([f"Connector_Generic:{name}"], [land])
        keep = PT.glyph_runs, L.K.load_footprint, L.K.load_symbol
        PT.glyph_runs, L.K.load_footprint, L.K.load_symbol = lambda d: pages, lambda *a: ("", None), lambda *a: (chain, None)
        try:
            r, st = Run(), {"tried": [], "hint_fp": ""}
            item = {"parameters": [{"name": "Manufacturer Part Number", "value": "613000"}]}
            got = r.measured_land(st, r.kicad(), {}, {"src_dims": SL.dims_text(TWO)}, None, item)
            sym = r.land_symbol(st, f"kicad:{land}", {str(i) for i in range(1, 7)}, "J1", "")
        finally:
            PT.glyph_runs, L.K.load_footprint, L.K.load_symbol = keep
        return got, sym and sym[0]
    assert run(b"%PDF", across) == (land, f"Connector_Generic:{name}")
    for data, pages in ((b"%PDF", along), (b"%PDF", []), (None, across)):
        assert run(data, pages) == (None, None), (data, pages)       # no numbering seen: no land, and no symbol
