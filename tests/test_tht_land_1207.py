"""A through-hole part's own KiCad land as the independent source for its datasheet read (2026-12-07, diagnoses E3 /
E4 / E5 of the 12-06 run). A datasheet prints a drilling plan, not pad copper, so a read of it was held on "pad
diameter not printed" with nothing to check it against. KiCad draws many such parts under their maker's name and
type. That land is found WITHOUT the read:
  A  from the MPN and the maker (KiCadLibrary.maker_lands: Omron G5V-1-DC5 -> Relay_SPDT_Omron_G5V-1), or
  B  from the type name the PDF's own text prints beside the order number (order_lines + KiCadLibrary.type_lands:
     Phoenix Contact 1984617 = 'PT 1,5/2-3,5-H' -> TerminalBlock_Phoenix_PT-1,5-2-3.5-H_1x02_P3.50mm_Horizontal),
and then compared with the read's pad table by what a datasheet does print:
  C  every pad's number and place, every hole's size, and where the housing sits (holes_agree).
  D  When they agree, KiCad's land is used as it is (Run.kicad_land_adopted): no copper comes from the read.
  E  A read-built land checked against such a land must carry its housing the same way round (series_land_check).
Each rule has the wrong inputs that must stay held: a sibling type with the same holes, another maker, a row of holes
numbered from the wrong end, a pitch-only match, a land named by the read itself. Offline: no network, no model.
    python3 -m tests.run_all test_tht_land_1207"""
import copy

from ecadlib import datasheet as D, footprint_gen as F, librarian as L, stdparts as SP
from tests import test_fix1026_rd as T
from tests.fixtures_lite import lite


def _lib(**libs):
    """A KiCad name index: library=[names]."""
    k = L.KiCadLibrary.__new__(L.KiCadLibrary)
    k.footprints, k.symbols = {}, {}
    for lib, names in libs.items():
        for n in names:
            k.footprints.setdefault(n, []).append(lib)
    k._build_norm()                                    # as a loaded index has it
    return k


PT35H = "TerminalBlock_Phoenix_PT-1,5-2-3.5-H_1x02_P3.50mm_Horizontal"
PT35V = "TerminalBlock_Phoenix_PT-1,5-2-3.5-V_1x02_P3.50mm_Vertical"
PT50H = "TerminalBlock_Phoenix_PT-1,5-2-5.0-H_1x02_P5.00mm_Horizontal"
MKDS2 = "TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal"
MKDS2_508 = "TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal"
MC2 = "PhoenixContact_MC_1,5_2-G-3.5_1x02_P3.50mm_Horizontal"
PHOENIX = dict(TerminalBlock_Phoenix=[PT35H, PT35V, PT50H, MKDS2, MKDS2_508,
                                      "TerminalBlock_Phoenix_PT-1,5-12-3.5-H_1x12_P3.50mm_Horizontal",
                                      "TerminalBlock_Phoenix_PTSM-0,5-2-2.5-H-THR_1x02_P2.50mm_Horizontal"],
               Connector_Phoenix_MC=[MC2, "PhoenixContact_MC_1,5_2-GF-3.5_1x02_P3.50mm_Horizontal_ThreadedFlange",
                                     "PhoenixContact_MC_1,5_2-GF-3.5_1x02_P3.50mm_Horizontal_ThreadedFlange_MountHole",
                                     "PhoenixContact_MCV_1,5_2-G-3.5_1x02_P3.50mm_Vertical"])
OTHERS = dict(Relay_THT=["Relay_SPDT_Omron_G5V-1", "Relay_DPDT_Omron_G5V-2", "Relay_DPDT_Omron_G6K-2P",
                         "Relay_DPDT_Omron_G6K-2P-Y", "Relay_SPDT_Omron-G5LE-1", "Relay_SPST_RAYEX-L90B"],
              Connector_JST=["JST_ZH_B2B-ZR_1x02_P1.50mm_Vertical", "JST_ZH_S2B-ZR-SM4A-TF_1x02-1MP_P1.50mm_Horizontal",
                             "JST_PH_S2B-PH-K_1x02_P2.00mm_Horizontal", "JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical"],
              Connector_Hirose=["Hirose_DF13-02P-1.25DSA_1x02_P1.25mm_Vertical"],
              Rotary_Encoder=["RotaryEncoder_Bourns_Vertical_PEC12R-3x17F-Sxxxx"],
              Potentiometer_THT=["Potentiometer_Bourns_3296W_Vertical", "Potentiometer_Bourns_3296W_Vertical_HandSolder",
                                 "Potentiometer_Alps_RK09L_Double_Vertical"],
              Crystal=["Crystal_SMD_SeikoEpson_FA128-4Pin_2.0x1.6mm", "Crystal_HC49-4H_Vertical"],
              Button_Switch_SMD=["SW_SPST_Omron_B3FS-100xP", "SW_SPST_TL3342"],
              Buzzer_Beeper=["MagneticBuzzer_PUI_AT-0927-TT-6-R"],
              Package_TO_SOT_THT=["TO-220-3_Vertical"], Package_SO=["Infineon_PG-DSO-8-27_3.9x4.9mm_EP2.65x3mm"],
              Inductor_SMD=["L_Bourns_SRR1260"])


# ---------------------------------------------------------------- A: the land from the MPN and the maker
def test_a_maker_named_land_is_found_from_the_mpn_and_the_maker():
    lib = _lib(**OTHERS)
    assert lib.maker_lands("G5V-1-DC5", "Omron Electronics") == ["Relay_THT:Relay_SPDT_Omron_G5V-1"]
    assert lib.maker_lands("G6K-2P-Y-DC5", "Omron") == ["Relay_THT:Relay_DPDT_Omron_G6K-2P-Y"]     # the longer type
    assert lib.maker_lands("G6K-2P DC5", "Omron") == ["Relay_THT:Relay_DPDT_Omron_G6K-2P"]
    assert lib.maker_lands("G5LE-1-DC12", "OMRON") == ["Relay_THT:Relay_SPDT_Omron-G5LE-1"]        # 'Omron-G5LE-1'
    assert lib.maker_lands("S2B-PH-K-S(LF)(SN)", "JST Sales America") == ["Connector_JST:JST_PH_S2B-PH-K_1x02_P2.00mm_Horizontal"]
    assert lib.maker_lands("DF13-2P-1.25DSA", "Hirose") == ["Connector_Hirose:Hirose_DF13-02P-1.25DSA_1x02_P1.25mm_Vertical"]
    assert lib.maker_lands("PEC12R-3217F-S0024", "Bourns Inc.") == ["Rotary_Encoder:RotaryEncoder_Bourns_Vertical_PEC12R-3x17F-Sxxxx"]
    assert lib.maker_lands("3296W-1-103LF", "Bourns") == ["Potentiometer_THT:Potentiometer_Bourns_3296W_Vertical"]
    assert lib.maker_lands("FA-128 32.0000MF10Z-AC3", "Epson") == ["Crystal:Crystal_SMD_SeikoEpson_FA128-4Pin_2.0x1.6mm"]
    assert lib.maker_lands("B3FS-1000P", "Omron") == ["Button_Switch_SMD:SW_SPST_Omron_B3FS-100xP"]
    # the lands a read is checked against (Run.series_land_agrees asks series_lands) now hold them too
    assert lib.series_lands("G5V-1-DC5", "Omron") == ["Relay_THT:Relay_SPDT_Omron_G5V-1"]
    assert lib.series_lands("SRR1260-100M", "Bourns") == ["Inductor_SMD:L_Bourns_SRR1260"]          # as before


def test_a_sibling_type_another_maker_or_a_generic_package_is_never_found():
    lib = _lib(**OTHERS)
    assert lib.maker_lands("G5V-1-DC5", "Panasonic") == []                  # KiCad's land is another maker's
    assert lib.maker_lands("G5V-1-DC5", "") == []                           # no maker: nothing to hold it to
    assert lib.maker_lands("G5V-12-DC5", "Omron") == []                     # a digit runs on: another number
    assert lib.maker_lands("G5V-1A-DC5", "Omron") == []                     # a letter runs on: another type
    assert lib.maker_lands("G5LE-14-DC5", "Omron") == []
    assert lib.maker_lands("G5V-3-DC5", "Omron") == []
    # JST S2B-ZR (through-hole, side entry): KiCad has the top-entry B2B-ZR and the SMD S2B-ZR-SM4A-TF, neither is it
    assert lib.maker_lands("S2B-ZR(LF)(SN)", "JST") == []
    assert lib.maker_lands("PEC11R-4215F-S0024", "Bourns") == []            # PEC12R is another encoder
    assert lib.maker_lands("PEC12R-4217F-S0024", "Bourns") == []            # ... and so is another shaft code
    assert lib.maker_lands("3296X-1-103LF", "Bourns") == []                 # side adjust: not the 3296W's land
    assert lib.maker_lands("RK09L1140A2U", "Alps Alpine") == []             # digits run on after the series
    assert lib.maker_lands("AT-1220-TT-2-R", "PUI Audio") == []             # AT-0927 is another buzzer
    assert lib.maker_lands("TL3342F160QG", "E-Switch") == []                # a land that names no maker
    assert lib.maker_lands("L90B-12W", "Rayex") == []                       # 'L90B': too short to name a part
    assert lib.maker_lands("HC49-4H", "IQD") == []
    assert lib.maker_lands("TO-220-3", "Vertical") == [] and lib.maker_lands("PG-DSO-8-27", "Infineon") == []
    assert lib.maker_lands("SRR1260-100M", "Bourns") == []                  # an inductor's land keeps its own rule
    assert all("HandSolder" not in r for r in lib.maker_lands("3296W-1-103LF", "Bourns"))
    assert lib.maker_lands("1984617", "Phoenix Contact") == []              # an order number names no type


# ---------------------------------------------------------------- B: the land from the PDF's order line
ROW = ["housing interlocking, 3.5 mm pitch, color: green", "2", "3.5", "PT 1,5/2-3,5-H", "19 84 61 7", "250"]
TITLE = ["PCB terminal block - PT 1,5/ 2-5,0-H - 1935161"]


def test_the_type_beside_the_order_number_names_kicads_land():
    lib = _lib(**PHOENIX)
    assert lib.type_lands([ROW], "Phoenix Contact") == [f"TerminalBlock_Phoenix:{PT35H}"]
    assert lib.type_lands([TITLE, ["https://www.phoenixcontact.com/us/products/1935161"]], "Phoenix Contact") == \
        [f"TerminalBlock_Phoenix:{PT50H}"]
    assert lib.type_lands([["MKDS 1,5/ 2-5,08 - 1715721"]], "PHOENIX CONTACT") == [f"TerminalBlock_Phoenix:{MKDS2_508}"]
    assert lib.type_lands([["MKDS 1,5/ 2 - 1715022"]], "Phoenix") == [f"TerminalBlock_Phoenix:{MKDS2}"]
    assert lib.type_lands([["Printed-circuit board connector - MC 1,5/ 2-G-3,5 - 1844210"]], "Phoenix Contact") == \
        [f"Connector_Phoenix_MC:{MC2}"]
    # a colour or packing word after a space is not part of the type; one that KiCad's name carries is
    assert lib.type_lands([["PT 1,5/2-3,5-H BK", "19 84 61 7"]], "Phoenix Contact") == [f"TerminalBlock_Phoenix:{PT35H}"]
    assert lib.type_lands([["PTSM 0,5/ 2-2,5-H THR R44 - 1770966"]], "Phoenix Contact") == \
        ["TerminalBlock_Phoenix:TerminalBlock_Phoenix_PTSM-0,5-2-2.5-H-THR_1x02_P2.50mm_Horizontal"]
    # both lands KiCad draws for one type (with and without its mounting holes): the read's holes choose
    assert len(lib.type_lands([["MC 1,5/ 2-GF-3,5 - 1827868"]], "Phoenix Contact")) == 2


def test_another_type_maker_or_a_piece_of_a_name_is_never_the_land():
    lib = _lib(**PHOENIX)
    assert lib.type_lands([ROW], "Wurth Elektronik") == [] and lib.type_lands([ROW], "") == []
    assert lib.type_lands([], "Phoenix Contact") == []
    # the vertical sibling, another count of ways, another pitch: other types
    assert lib.type_lands([["PT 1,5/2-3,5-V", "19 84 76 9"]], "Phoenix Contact") == [f"TerminalBlock_Phoenix:{PT35V}"]
    assert lib.type_lands([["PT 1,5/3-3,5-H", "19 84 62 0"]], "Phoenix Contact") == []         # no 3-way land here
    assert lib.type_lands([["PT 1,5/22-3,5-H", "19 84 99 9"]], "Phoenix Contact") == []
    assert lib.type_lands([["PT 2,5/2-3,5-H", "19 00 00 0"]], "Phoenix Contact") == []
    assert lib.type_lands([["MKDS 1,5/ 2-5,08 - 1715721"]], "Phoenix Contact") != [f"TerminalBlock_Phoenix:{MKDS2}"]
    assert lib.type_lands([["MKDS 1,5/ 2-7,62 - 1714971"]], "Phoenix Contact") == []           # not 'MKDS 1,5/ 2'
    assert lib.type_lands([["FK-MKDS 1,5/ 2 - 1700000"]], "Phoenix Contact") == []             # a longer name's tail
    assert lib.type_lands([["MKDS 1,5/ 2.5 - 1700001"]], "Phoenix Contact") == []
    # the name's parts in separate table cells are no name
    assert lib.type_lands([["MKDS", "1,5", "2", "1715022"]], "Phoenix Contact") == []
    assert lib.type_lands([["MKDS 1,5  2  1715022"]], "Phoenix Contact") == []
    # two types on the order number's line(s): not chosen between
    assert lib.type_lands([["PT 1,5/2-3,5-H", "PT 1,5/2-3,5-V", "19 84 61 7"]], "Phoenix Contact") == []
    assert lib.type_lands([ROW, ["replaces MKDS 1,5/ 2", "1984617"]], "Phoenix Contact") == []
    assert lib.type_lands([["MKDS 1,5/ 2", "MKDS 1,5/ 2-5,08", "1715721"]], "Phoenix Contact") == []
    # a series name alone is no type
    assert _lib(TerminalBlock_Altech=["Altech_AK300_1x02_P5.00mm_45-Degree"]).type_lands([["AK300 1234567"]], "Altech") == []


def test_type_in_text_takes_whole_names_only():
    runs = ("PT", "1", "5", "2", "3", "5", "H")
    for good in ("PT 1,5/2-3,5-H", "PT 1,5/ 2-3,5-H", "x PT 1,5/2-3,5-H (green)", "PT 1,5/2-3,5-H - 1984617"):
        assert L.type_in_text(runs, good), good
    for bad in ("PT 1,5/2-3,5-HV", "SPT 1,5/2-3,5-H", "PT 1,5/2-3,5-H-EX", "FK-PT 1,5/2-3,5-H", "PT 1,5/2 3,5-H",
                "PT 1,5 / 2 - 3,5 - H", "PT 15/2-3,5-H", "PT 1,5/23,5-H", "PT 1,5/2-3,5", "PT1,5/2-3,5-H/2", ""):
        assert not L.type_in_text(runs, bad), bad


def test_order_lines_reads_the_lines_that_hold_the_order_number():
    try:
        import pypdfium2  # noqa: F401
    except ImportError:
        return
    from tests.test_pin_text_rows_1206 import _pdf
    data = _pdf([(40, 600, 8, "Pitch 3.5 mm"), (300, 600, 8, "2"), (330, 600, 8, "3.5"), (360, 600, 8, "PT 1,5/2-3,5-H"),
                 (460, 600, 8, "19 84 61 7"), (530, 600, 8, "250"),
                 (300, 580, 8, "2"), (330, 580, 8, "3.5"), (360, 580, 8, "PT 1,5/2-3,5-V"), (460, 580, 8, "19 84 76 9"),
                 (40, 500, 8, "Phone 0119846170"), (40, 480, 8, "PT 1,5/2-3,5-V"), (40, 460, 8, "Order No. 1984617")])
    lines = L.order_lines(data, "1984617")
    assert sorted(map(tuple, lines)) == sorted([("Pitch 3.5 mm", "2", "3.5", "PT 1,5/2-3,5-H", "19 84 61 7", "250"),
                                                ("Order No. 1984617",)]), lines
    lib = _lib(**PHOENIX)
    assert lib.type_lands(lines, "Phoenix Contact") == [f"TerminalBlock_Phoenix:{PT35H}"]     # never the V row's land
    assert lib.type_lands(L.order_lines(data, "1984769"), "Phoenix Contact") == [f"TerminalBlock_Phoenix:{PT35V}"]
    # only a bare order number is looked up: a part number with letters names its type itself (maker_lands)
    assert L.order_lines(data, "PT 1,5/2-3,5-H") == [] and L.order_lines(data, "19846") == [] and L.order_lines(b"", "1984617") == []
    assert L.order_lines(data, "9846170") == []                                               # inside a longer number


# ---------------------------------------------------------------- C: the read's holes against the land
def _mod(pads, body, copper=2.4, smd=()):
    """A .kicad_mod: pads (number, x, y, hole or (slot w, slot h)); number '' is a mounting hole; body: the
    courtyard box (x0, y0, x1, y1), or None; smd: (number, x, y, w, h) surface pads."""
    out = ['(footprint "X" (layer "F.Cu")']
    for n, x, y, d in pads:
        drill = f"(drill oval {d[0]} {d[1]})" if isinstance(d, tuple) else f"(drill {d})"
        if n == "":
            out.append(f'  (pad "" np_thru_hole circle (at {x} {y}) (size {d} {d}) {drill} (layers "*.Cu" "*.Mask"))')
        else:
            out.append(f'  (pad "{n}" thru_hole circle (at {x} {y}) (size {copper} {copper}) {drill} (layers "*.Cu" "*.Mask"))')
    for n, x, y, w, h in smd:
        out.append(f'  (pad "{n}" smd rect (at {x} {y}) (size {w} {h}) (layers "F.Cu" "F.Paste" "F.Mask"))')
    if body:
        out.append(f'  (fp_rect (start {body[0]} {body[1]}) (end {body[2]} {body[3]}) (layer "F.CrtYd") (stroke (width 0.05) (type solid)))')
    return "\n".join(out) + "\n)\n"


# KiCad's own lands, pads and courtyards as its library draws them (2026-12)
K_PT35H = _mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2)], (-2.25, -3.6, 5.75, 5.0))
K_PT50H = _mod([("1", 0, 0, 1.3), ("2", 5, 0, 1.3)], (-3.0, -4.5, 8.0, 5.5), copper=2.6)
K_MKDS2 = _mod([("1", 0, 0, 1.3), ("2", 5, 0, 1.3)], (-3.0, -5.71, 8.0, 5.09), copper=2.6)   # the same holes, another housing
K_G5V1 = _mod([("1", 0, 0, 1.0), ("2", 0, 2.54, 1.0), ("5", 0, 10.16, 1.0), ("6", 5.08, 10.16, 1.0), ("9", 5.08, 2.54, 1.0),
               ("10", 5.08, 0, 1.0)], (-1.45, -1.35, 6.45, 11.45), copper=2.0)
K_KK2 = _mod([("1", 0, 0, 1.19), ("2", 2.54, 0, 1.19)], (-1.77, -3.42, 4.32, 3.38), copper=2.19)   # housing centred


def test_a_reads_holes_under_the_same_housing_are_kicads_land():
    read = _mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2)], (-2.25, -3.6, 5.75, 5.0), copper=2.2)
    assert not L.lands_agree(read, K_PT35H)[0]                     # the rings differ by rule: never the same copper
    ok, how = L.holes_agree(read, K_PT35H)
    assert ok and "2 pads" in how and "holes" in how, how
    # a drawing turned as a whole, pads and housing, is the same land; the read's origin is free
    turned = _mod([("1", 10, 10, 1.2), ("2", 6.5, 10, 1.2)], (4.25, 5.0, 12.25, 13.6), copper=2.2)
    assert L.holes_agree(turned, K_PT35H)[0]
    quarter = _mod([("1", 0, 0, 1.2), ("2", 0, 3.5, 1.2)], (-5.0, -2.25, 3.6, 5.75), copper=2.2)
    assert L.holes_agree(quarter, K_PT35H)[0]
    # hole and housing a little off, as two drawings of one part are
    near = _mod([("1", 0, 0, 1.3), ("2", 3.5, 0, 1.3)], (-2.0, -3.4, 5.5, 5.0), copper=2.2)
    assert L.holes_agree(near, K_PT35H)[0]
    # a relay's six holes, drawn a quarter turn round: no row to mistake, the numbers fix the turn
    relay = _mod([("1", 0, 0, 1.0), ("2", -2.54, 0, 1.0), ("5", -10.16, 0, 1.0), ("10", 0, 5.08, 1.0), ("9", -2.54, 5.08, 1.0),
                  ("6", -10.16, 5.08, 1.0)], (-11.48, -1.36, 1.32, 6.44), copper=1.8)
    assert L.holes_agree(relay, K_G5V1)[0], L.holes_agree(relay, K_G5V1)


def test_a_row_numbered_from_the_wrong_end_or_under_another_housing_is_not_the_land():
    # pin 1 at the other end of the row under the same housing: KiCad's land turned half round puts the housing on
    # the other side (lands_agree's turn alone would call a two-pin row the same land)
    swapped = _mod([("2", 0, 0, 1.2), ("1", 3.5, 0, 1.2)], (-2.25, -3.6, 5.75, 5.0))
    assert L.lands_agree(swapped, K_PT35H)[0] and not L.holes_agree(swapped, K_PT35H)[0]
    # the same numbering with the housing on the other side of the row (a sibling that leaves the board the other way)
    flipped = _mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2)], (-2.25, -5.0, 5.75, 3.6))
    assert not L.holes_agree(flipped, K_PT35H)[0]
    # a read that places no housing (centred on its pads), or draws none
    assert not L.holes_agree(_mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2)], (-2.25, -4.3, 5.75, 4.3)), K_PT35H)[0]
    assert not L.holes_agree(_mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2)], None), K_PT35H)[0]
    assert not L.holes_agree(_mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2)], (-2.25, -3.6, 5.75, 5.0)),
                             _mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2)], None))[0]
    # a sibling type with the same holes under another housing: PT 1,5/2-5,0-H's read against KiCad's MKDS 1,5/2
    read50 = _mod([("1", 0, 0, 1.3), ("2", 5, 0, 1.3)], (-3.0, -4.5, 8.0, 5.5), copper=2.3)
    assert L.holes_agree(read50, K_PT50H)[0] and not L.holes_agree(read50, K_MKDS2)[0]
    # ... or a deeper one centred the same way
    deep = _mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2)], (-2.25, -5.1, 5.75, 6.5))
    assert not L.holes_agree(deep, K_PT35H)[0]
    # a housing that sits barely off the row tells nothing by itself: the read's must be clearly the same way
    barely = _mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2)], (-2.25, -4.25, 5.75, 4.35))
    assert not L.holes_agree(barely, _mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2)], (-2.25, -3.99, 5.75, 4.61)))[0]
    # KiCad's housing centred on a row of holes (a top-entry header): the holes cannot tell the ends apart
    header = _mod([("1", 0, 0, 1.19), ("2", 2.54, 0, 1.19)], (-1.77, -3.42, 4.32, 3.38))
    ok, why = L.holes_agree(header, K_KK2)
    assert not ok and "which way round" in why, why
    # a mirrored read of the relay (its bottom view taken for the top view) is never a turn
    mirrored = _mod([("1", 0, 0, 1.0), ("2", 2.54, 0, 1.0), ("5", 10.16, 0, 1.0), ("10", 0, 5.08, 1.0), ("9", 2.54, 5.08, 1.0),
                     ("6", 10.16, 5.08, 1.0)], (-1.32, -1.36, 11.48, 6.44))
    assert not L.holes_agree(mirrored, K_G5V1)[0]


def test_other_holes_pitch_or_pads_are_not_the_land():
    body = (-2.25, -3.6, 5.75, 5.0)
    assert not L.holes_agree(_mod([("1", 0, 0, 1.5), ("2", 3.5, 0, 1.5)], body), K_PT35H)[0]        # other holes
    assert not L.holes_agree(_mod([("1", 0, 0, 1.2), ("2", 3.81, 0, 1.2)], body), K_PT35H)[0]       # other pitch
    # a pitch-only match: the same row, other holes and another housing
    assert not L.holes_agree(_mod([("1", 0, 0, 0.9), ("2", 3.5, 0, 0.9)], (-1.75, -1.5, 5.25, 1.5)), K_PT35H)[0]
    assert not L.holes_agree(_mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2), ("3", 7.0, 0, 1.2)], body), K_PT35H)[0]
    assert not L.holes_agree(_mod([("A", 0, 0, 1.2), ("B", 3.5, 0, 1.2)], body), K_PT35H)[0]        # other numbers
    # a mounting hole KiCad drills and the read does not give (or the other way round)
    pegs = _mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2), ("", 1.75, 3.0, 1.5)], body)
    assert not L.holes_agree(_mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2)], body), pegs)[0]
    assert not L.holes_agree(pegs, K_PT35H)[0] and L.holes_agree(pegs, pegs)[0]
    # a slot against a round hole of its length, and a slot lying the other way
    slot = _mod([("1", 0, 0, (0.8, 1.6)), ("2", 3.5, 0, (0.8, 1.6))], body)
    assert not L.holes_agree(_mod([("1", 0, 0, 1.6), ("2", 3.5, 0, 1.6)], body), slot)[0]
    assert not L.holes_agree(_mod([("1", 0, 0, (1.6, 0.8)), ("2", 3.5, 0, (1.6, 0.8))], body), slot)[0]
    assert L.holes_agree(slot, slot)[0]
    # a surface pad where KiCad drills, and a land with no hole at all (its copper is lands_agree's to compare)
    smd = _mod([], body, smd=[("1", 0, 0, 2.4, 2.4), ("2", 3.5, 0, 2.4, 2.4)])
    assert not L.holes_agree(smd, K_PT35H)[0] and not L.holes_agree(smd, smd)[0]
    assert not L.holes_agree("junk", K_PT35H)[0] and not L.holes_agree(K_PT35H, "")[0]
    # a surface pad beside the holes is compared by its size
    mp = lambda w: _mod([("1", 0, 0, 1.2), ("2", 3.5, 0, 1.2)], body, smd=[("MP", 1.75, 3.0, w, 1.0)])
    assert L.holes_agree(mp(2.0), mp(2.1))[0] and not L.holes_agree(mp(2.0), mp(2.6))[0]


# ---------------------------------------------------------------- D: KiCad's land used in place of the read's pads
def block(unresolved=(), drill=1.2, dx=3.5, body=None, first=1, step=1, **kw):
    """A 2-way terminal block read as its datasheet gives it: two holes, the housing about them, no pad copper."""
    t = {"unit": "mm", "y_axis": "up", "view": "top", "origin": "pin1", "footprint_origin": "pin1",
         "default_pad": {"type": "tht", "drill": drill},
         "arrays": [{"count": 2, "x": 0, "y": 0, "dx": dx, "dy": 0, "first_number": first, "number_step": step,
                     "type": "tht", "drill": drill}],
         "body": body or {"x1": -1.75, "y1": -4.5, "x2": 5.25, "y2": 3.1}}
    return dict(dict(name=PT35H, package_type="connector", pin_count=2, pitch=dx, pad_table=t,
                     unresolved=list(unresolved)), **kw)


RING = "pad (annular ring) diameter not printed, only hole diameter 1.2"
PIN1 = "pin 1 position/numbering not marked on drawing (assumed leftmost in top view)"


class _Run(L.Run):
    def __init__(self, tmp, lib, lands):
        self.out, self.rules, self.http, self._lib, self.lands = tmp, {}, None, lib, lands
        self.fp, self.sym = [], []

    def kicad(self):
        return self._lib

    def put_fp(self, st, text, name, source, http=None, height=None, height_src="", spec=None, model=None, meta=None):
        self.fp.append((source, text))
        st["footprint"] = {"source": source, "name": name}

    def put_kicad_sym(self, st, chain, name, fp_name, source, extra=(), layout=False, meta=None):
        self.sym.append((source, chain))
        st["symbol"] = {"source": source}


def _adopt(tmp_path, monkeypatch, spec, lines=(ROW,), part="1984617", maker="Phoenix Contact", designator="J57",
           lib=None, lands=None, review=(), **st_extra):
    lands = {f"TerminalBlock_Phoenix:{PT35H}": K_PT35H, f"TerminalBlock_Phoenix:{PT50H}": K_PT50H,
             f"TerminalBlock_Phoenix:{MKDS2}": K_MKDS2, "Relay_THT:Relay_SPDT_Omron_G5V-1": K_G5V1} if lands is None else lands
    monkeypatch.setattr(L.K, "load_footprint", lambda ref, http: (lands[ref], ref))
    monkeypatch.setattr(L, "order_lines", lambda data, number: [list(x) for x in lines] if number == part else [])
    run = _Run(tmp_path, lib or _lib(**PHOENIX, **OTHERS), lands)
    res = T.read(spec)
    res["needs_review"] = list(res["needs_review"]) + list(review)
    st = {"name": "J57", "footprint": None, "symbol": None, "review": [], "verify": [], "tried": [], "found": {},
          "maker": maker, **st_extra}
    job = {"part": part, "mpn": part, "designator": designator, "data": b"%PDF-1.4", "url": "u", "where": "BOM"}
    return run.kicad_land_adopted(st, res, job, "FP", "SYM"), st, run, res


@lite
def test_a_terminal_block_gets_kicads_land_and_its_connector_symbol(tmp_path, monkeypatch):
    res = T.read(block([RING, PIN1]))
    assert D.read_hold(res) and "the pads would be built as the read guessed them" in D.read_hold(res)   # held on main
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING, PIN1]))
    assert ok and st["footprint"]["source"] == f"kicad:TerminalBlock_Phoenix:{PT35H}", st["tried"]
    assert run.fp == [(f"kicad:TerminalBlock_Phoenix:{PT35H}", K_PT35H)]      # KiCad's own text, not the read's pads
    assert [s for s, _ in run.sym] == ["standard:Conn_01x02"] and not st["verify"]
    assert "beside the order number 1984617" in st["tried"][0] and "no pad is built from the read" in st["tried"][0]


@lite
def test_a_relay_gets_kicads_land_and_keeps_its_own_symbol_check(tmp_path, monkeypatch):
    relay = dict(name="G5V-1", package_type="custom", pin_count=6, _pins=["1", "2", "5", "6", "9", "10"],
                 body_length=12.5, body_width=7.5,
                 pad_table={"unit": "mm", "y_axis": "down", "view": "top", "origin": "pin1", "default_pad": {"type": "tht", "drill": 1.0},
                            "pads": [{"number": n, "x": x, "y": y} for n, x, y in
                                     (("1", 0, 0), ("2", -2.54, 0), ("5", -10.16, 0), ("10", 0, 5.08), ("9", -2.54, 5.08), ("6", -10.16, 5.08))],
                            "body": {"x1": -11.33, "y1": -1.21, "x2": 1.17, "y2": 6.29}})
    # as the reader gives it, the read says pins 3 and 4 are missing from 1..6 (Omron numbers the G5V-1 1, 2, 5, 6, 9,
    # 10): a note of the read's symbol, which says nothing of its holes (review 2 of 2026-12-09, N2: the first review's
    # F2 had taken it for a value with no source and lost the relay's land)
    ok, st, run, res = _adopt(tmp_path, monkeypatch, relay, part="G5V-1-DC5", maker="Omron", designator="K1", lines=())
    assert any(r.startswith("symbol: pins missing") for r in res["needs_review"]), res["needs_review"]
    assert ok and st["footprint"]["source"] == "kicad:Relay_THT:Relay_SPDT_Omron_G5V-1", st["tried"]
    assert not any("no source" in t or "not sure" in t for t in st["tried"]), st["tried"]
    assert not run.sym and st["symbol"] is None            # no generic symbol for a relay: the read's pins, checked as ever
    # the notes the relay's real read carries in the replay: its cross-check's summary names the pitch among what the
    # second read agreed with, which is no doubt of the read's own pitch (review 2 N2, replay fx2_thtland_1)
    real = ["body_length: printed only as 12.5 mm MAX; used as the nominal, check the land against the drawing",
            "same_net from the pin table (pads whose pins share a name may overlap): 2,9; 5,6",
            "symbol: pins not on the footprint ['9', '10']", "pad_table (warning): pin numbers skip 3, 4, 7, 8",
            "cross-check: self-checked only: second read (your assistant) agrees (package type, pin count, pitch, body "
            "length, body width, pin numbers), but it is the same assistant reading the same PDF again; no independent "
            "second source; pin names not compared with any second source (only the package was checked)"]
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, relay, part="G5V-1-DC5", maker="Omron", designator="K1", lines=(),
                            review=real)
    assert ok and st["footprint"]["source"] == "kicad:Relay_THT:Relay_SPDT_Omron_G5V-1", st["tried"]
    # ... but a difference a cross-check set aside still stops it (UNSURE_READ), as does a summary line's word read
    # anywhere else: a pitch note of the read's own
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, relay, part="G5V-1-DC5", maker="Omron", designator="K1", lines=(),
                            review=["cross-check agreed once a difference was set aside: pitch read 2.54, second read "
                                    "2.5; check it on the drawing"])
    assert not ok and not run.fp, st["tried"]
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, relay, part="G5V-1-DC5", maker="Omron", designator="K1", lines=(),
                            review=["pitch: the drawing gives 2.54 mm, cross-check: the second read 2.5 mm"])
    assert not ok and not run.fp and "so its holes do not confirm the land" in st["tried"][-1], st["tried"]
    # a note that the drawing's own count of pins is not the pin table's: its holes confirm no land
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, relay, part="G5V-1-DC5", maker="Omron", designator="K1", lines=(),
                            review=["pin count: drawing says 8, pin table has 6"])
    assert not ok and not run.fp and "so its holes do not confirm the land" in st["tried"][-1], st["tried"]


@lite
def test_the_land_is_never_looked_up_by_the_reads_own_package_name(tmp_path, monkeypatch):
    # the read names its package after KiCad's land (as real reads do); nothing else points at it
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), lines=())
    assert not ok and not run.fp and st["footprint"] is None
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), lines=(["Order No. 1984617"],))
    assert not ok and not run.fp
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), part="TB-2P-3.5", lines=())   # an MPN with no land
    assert not ok and not run.fp and not st["tried"]


@lite
def test_a_land_of_another_maker_or_an_unsure_read_is_not_used(tmp_path, monkeypatch):
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), maker="Wurth Elektronik")
    assert not ok and not run.fp
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), maker="")
    assert not ok and not run.fp
    for line in ("The datasheet PDF does not seem to name this part", "datasheet from your folder: x.pdf",
                 "package drawing came from another document", "datasheet found by a web search: check it is this part"):
        ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), review=[line])
        assert not ok and not run.fp, line
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), footprint={"source": "kicad:X:Y"})
    assert not ok and not run.fp                                                 # a footprint is already there


@lite
def test_a_read_that_is_not_the_land_keeps_its_hold(tmp_path, monkeypatch):
    # (each read names its package after its own pitch: one whose name gives another pitch doubts itself, review 2 N3)
    cases = dict(
        wrong_end=block([RING], first=2, step=-1),                               # pin 1 at the other end of the row
        other_side=block([RING], body={"x1": -1.75, "y1": -3.1, "x2": 5.25, "y2": 4.5}),
        no_housing=block([RING], body={"x1": -1.75, "y1": -3.8, "x2": 5.25, "y2": 3.8}),
        other_pitch=block([RING], dx=3.81, name="TerminalBlock_1x02_P3.81mm_Horizontal"), other_hole=block([RING], drill=1.5),
        mil_as_mm=block([RING], dx=137.8, drill=47.2, name="TB"))
    for name, spec in cases.items():
        ok, st, run, res = _adopt(tmp_path, monkeypatch, spec)
        assert not ok and not run.fp and st["footprint"] is None and st["symbol"] is None, name
        assert any("is not that land" in t or "could not be compared" in t for t in st["tried"]), (name, st["tried"])
        assert D.read_hold(res), name                                            # ... and the read's own hold stands
    # the 5 mm sibling's read on the 3.5 mm type's order line, and the MKDS sibling's land for a PT read
    pt50 = block([RING], dx=5.0, drill=1.3, body={"x1": -2.5, "y1": -5, "x2": 7.5, "y2": 4}, name=PT50H)
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, pt50)
    assert not ok and not run.fp
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, pt50, lines=(["MKDS 1,5/ 2 - 1984617"],))
    assert not ok and not run.fp and "housing" in st["tried"][-1], st["tried"]
    # a read with no hole size builds nothing to compare
    bare = block([RING])
    bare["pad_table"]["default_pad"].pop("drill"), bare["pad_table"]["arrays"][0].pop("drill")
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, bare)
    assert not ok and not run.fp


@lite
def test_two_lands_that_both_fit_or_a_land_with_no_symbol_are_not_used(tmp_path, monkeypatch):
    twin = "TerminalBlock_Phoenix_PT-1,5-2-3.5-H_1x02_P3.50mm_Horizontal_Twin"
    lib = _lib(TerminalBlock_Phoenix=[PT35H, twin])
    lands = {f"TerminalBlock_Phoenix:{PT35H}": K_PT35H, f"TerminalBlock_Phoenix:{twin}": K_PT35H}
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), lib=lib, lands=lands)
    assert not ok and not run.fp and "more than one" in st["tried"][-1]
    # a designator that is no connector's and a read with no pins: nothing would stand on the land
    spec = block([RING])
    monkeypatch.setattr(T, "read", lambda s, pins=None, _r=T.read: dict(_r(s), symbol={"pins": []}))
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, spec, designator="U3")
    assert not ok and not run.fp and "no pin list" in st["tried"][-1], st["tried"]
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, spec, designator="J1")       # a connector: the land's own symbol
    assert ok and [s for s, _ in run.sym] == ["standard:Conn_01x02"]


@lite
def test_a_surface_land_is_left_to_the_series_land_check(tmp_path, monkeypatch):
    # KiCad's land for the part has no hole: its copper is the read's to give, so nothing is used and nothing is said
    # here (the land the read builds is compared with it afterwards: section E)
    smd = _mod([], (-2.25, -3.6, 5.75, 5.0), smd=[("1", 0, 0, 2.4, 2.4), ("2", 3.5, 0, 2.4, 2.4)])
    for read in (block([RING]), block([RING], first=5)):                        # (also where the pad numbers differ)
        ok, st, run, _ = _adopt(tmp_path, monkeypatch, read, lands={f"TerminalBlock_Phoenix:{PT35H}": smd},
                                lib=_lib(TerminalBlock_Phoenix=[PT35H]))
        assert not ok and not run.fp and not st["tried"] and st["footprint"] is None


# ---- the whole way: BOM line -> datasheet read -> release check
QUIET = lambda *a, **k: None


class _Reader:
    cfg, estimate_only, model, offline, key, assistant = {}, False, "m", False, "k", None


SKIPPED = {"mode": "auto", "status": "skipped", "why": "the read is held (unresolved: pad diameter); nothing can "
           "stand in for it, so no second read was made", "checks": []}


def _bom_run(tmp_path, monkeypatch, spec, lines=(ROW,), line="J57,1,TERM BLK 2POS,,1984617,Phoenix Contact,TERM BLK 2POS SIDE ENT 3.5MM PCB"):
    def src_datasheet(self, st, item, ln, row, kind, mpn, fp_name, sym_name):
        self.reader = _Reader()
        res = T.read(spec)
        res["cross_check"] = dict(SKIPPED)
        res["sidecar"] = dict(res.get("sidecar") or {}, pdf={"url": "https://maker.example/ds.pdf", "where": "BOM"})
        job = {"url": "https://maker.example/ds.pdf", "where": "BOM", "part": mpn, "name": item["name"], "data": b"%PDF-1.4",
               "mpn": mpn, "designator": str(ln.get("designator") or "")}
        self.put_datasheet(st, res, job, fp_name, sym_name)
    lands = {f"TerminalBlock_Phoenix:{PT35H}": K_PT35H}
    monkeypatch.setattr(L.Run, "src_datasheet", src_datasheet)
    monkeypatch.setattr(L.Run, "kicad", lambda self: _lib(**PHOENIX))
    monkeypatch.setattr(L.K, "load_footprint", lambda ref, http: (lands[ref], ref))
    monkeypatch.setattr(L, "order_lines", lambda data, number: [list(x) for x in lines])
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "bom.csv").write_text("Designator,Qty,Value,Footprint,MPN,Manufacturer,Description\n" + line + "\n", encoding="utf-8")
    items = L.run(tmp_path / "bom.csv", out=tmp_path / "out", sources=["datasheet"], offline=True,
                  cache=tmp_path / "cache", rules={}, log=QUIET)
    assert len(items) == 1
    return items[0]


@lite
def test_a_bom_line_is_released_on_kicads_land_and_stays_held_without_it(tmp_path, monkeypatch):
    it = _bom_run(tmp_path / "a", monkeypatch, block([RING, PIN1]))
    assert it["status"] == "ready", it.get("hold_reasons")
    assert it["source"]["footprint"] == f"kicad:TerminalBlock_Phoenix:{PT35H}" and it["source"]["symbol"] == "standard:Conn_01x02"
    # nothing of the read was written: its own cross-check is not the part's; its notes stay as review lines, which
    # hold nothing (review 2026-12-09 F2: a person sees what the read said)
    assert "cross_check" not in it and not any(t.startswith("cross-check") for t in it["librarian"]["tried"])
    assert not it.get("verify") and it["librarian"]["review"], (it["librarian"]["review"], it.get("verify"))
    assert all(r.startswith("datasheet read: ") for r in it["librarian"]["review"]), it["librarian"]["review"]
    # the pads the released footprint has are KiCad's: holes 3.5 mm apart, 1.2 mm, numbered 1 and 2
    for bad, lines in ((block([RING, PIN1], first=2, step=-1), (ROW,)),          # numbered from the wrong end
                       (block([RING, PIN1]), ()),                                # no order line: only the read's own name
                       (block([RING, PIN1], dx=5.0), (ROW,))):                   # another pitch
        it = _bom_run(tmp_path / f"b{len(lines)}{bad['pitch']}{bad['pad_table']['arrays'][0]['first_number']}", monkeypatch, bad, lines)
        assert it["status"] == "held" and not it["source"]["footprint"], (it["status"], it["source"])


# ---------------------------------------------------------------- E: a read-built land checked against such a land
SELF = {"mode": "auto", "status": "self-checked", "uncompared": ["terminal_width"],
        "checks": [{"source": "second read", "via": "assistant", "status": "agreed", "against": "second read",
                    "agreed": ["body_length"], "same_pages": "your assistant"}]}


def _smd(first, body):
    """A two-pad side-entry connector's land: pads 2 mm apart, the housing off to one side."""
    a, b = ("1", "2") if first == "left" else ("2", "1")
    return _mod([], body, smd=[(a, -1.0, 0, 1.0, 3.0), (b, 1.0, 0, 1.0, 3.0)])


def test_a_read_built_land_must_carry_its_housing_as_the_makers_land_does():
    kicad = _smd("left", (-3.0, -2.0, 3.0, 6.0))
    ref = "Connector_JST:JST_PH_S2B-PH-SM4-TB_1x02-1MP_P2.00mm_Horizontal"
    got = L.series_land_check(SELF, _smd("left", (-2.9, -2.0, 2.9, 5.8)), [(ref, kicad, "named after the MPN's series")])
    assert got and got[0]["status"] == "agreed"
    # numbered from the other end: lands_agree takes it for the land turned half round, the housing says it is not
    wrong = _smd("right", (-3.0, -2.0, 3.0, 6.0))
    assert L.lands_agree(wrong, kicad)[0]
    assert L.series_land_check(SELF, wrong, [(ref, kicad, "named after the MPN's series")]) is None
    assert L.series_land_check(SELF, _smd("left", (-3.0, -4.0, 3.0, 4.0)), [(ref, kicad, "named after the MPN's series")]) is None
    assert L.series_land_check(SELF, _smd("left", None), [(ref, kicad, "named after the MPN's series")]) is None
    # a two-pad inductor's land and the part search's device package keep their rule (no end, no housing asked)
    for r, why in (("Inductor_SMD:L_Bourns_SRR1260", "named after the MPN's series"),
                   ("Package_TO_SOT_SMD:SOT-563", "the part search's device package")):
        assert L.series_land_check(SELF, wrong, [(r, kicad, why)]), r
    assert L.series_land_check(SELF, _smd("left", None), [("Inductor_SMD:L_X", _smd("left", None))])
