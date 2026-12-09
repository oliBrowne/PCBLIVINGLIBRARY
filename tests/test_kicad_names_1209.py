"""KiCad symbols and lands matched by name (topic D, 2026-12-09): two holes closed and more confirmations.
Every input here is made up in the shape the real sources give it (KiCad's symbol properties, a part search's row,
the text layer of a PDF page); no network, no PDF."""
from ecadlib import librarian as L


# ---------------------------------------------------------------- 1. another maker's same-numbered part
def _other(case="", ours="onsemi", theirs="Vishay", several="", src_maker="", makers=""):
    st = {"sym_maker": theirs, "tried": []}
    row = {"src_package": case, "src_package_from": "digikey", "src_several": several,
           "src_manufacturer": src_maker, "src_makers": makers}
    return L.Run.other_makers_land(st, {"manufacturer": ours}, row, None, "SS34", "Diode_SMD:D_SMA"), st


def test_no_maker_and_no_listing_is_taken_as_kicads_maker():
    """(a) A BOM line with no maker column and no part search listing (NE555DR, 2N7002 on a BOM with no Manufacturer):
    the part is taken as KiCad's maker's, as on main (its Manufacturer is filled from the symbol's datasheet link)."""
    assert _other("", ours="")[0] == ""
    assert _other("", ours="", theirs="")[0] == ""                       # KiCad's maker not known either: no claim
    assert _other("DO-214AC, SMA", ours="")[0] == ""                     # a listing that names no maker: no claim


def test_no_maker_and_kicads_maker_among_the_listed_makers():
    """(b) Several makers list the number and KiCad's maker (its datasheet link) is one of them: as on main, the part
    is taken as KiCad's maker's (the Manufacturer is filled from the link)."""
    why, _ = _other("", ours="", several="yes", makers="Vishay General Semiconductor; onsemi; Taiwan Semiconductor")
    assert why == ""
    why, _ = _other("DO-214AB, SMC", ours="", several="yes", makers="onsemi; Vishay")
    assert why == ""


def test_no_maker_and_kicads_maker_not_listed_is_held():
    """(c) KiCad's Diode:SS34 links Vishay's sheet and carries D_SMA; the part search lists SS34 under Slkor, onsemi
    and Taiwan Semiconductor (a clone's 'DO-214AC, SMA' first), not Vishay, and the BOM names no maker: whoever makes
    it, it is not KiCad's maker's part, and onsemi's and Taiwan Semiconductor's SS34 are SMC. Held for a look."""
    why, _ = _other("DO-214AC, SMA", ours="", several="yes", makers="Slkor; onsemi; Taiwan Semiconductor")
    assert why.startswith("footprint Diode_SMD:D_SMA: KiCad's symbol is Vishay's part; the part search lists SS34 "
                          "under Slkor / onsemi / Taiwan Semiconductor, not Vishay"), why
    assert why.endswith("compare with the datasheet")
    from ecadlib import messages as M                                    # the review line's message code still reads it
    assert M.explain("verify: " + why)["code"] == "librarian.other_makers_land"
    assert _other("", ours="", several="yes", makers="onsemi; Taiwan Semiconductor")[0]
    assert _other("", ours="", several="yes")[0]                         # several makers, not said which: held


def test_no_maker_one_listing_keeps_the_listed_makers_path():
    """One listing of this exact number (one maker, the part search fills the maker): its case confirms or holds it
    as for a named maker."""
    why, st = _other("DO-214AC, SMA", ours="", src_maker="Vishay")      # the listing's maker is KiCad's: as before
    assert why == ""
    why, st = _other("DO-214AC, SMA", ours="", src_maker="onsemi")      # another maker, its case names D_SMA
    assert why == "" and any("D_SMA" in t for t in st["tried"])
    why, _ = _other("DO-214AB, SMC", ours="", src_maker="onsemi")       # another maker, its case names SMC
    assert "DO-214AB, SMC" in why


def test_named_makers_unchanged():
    assert "DO-214AB, SMC" in _other("DO-214AB, SMC")[0]                 # onsemi's SS34 is an SMC
    assert "no case text" in _other("")[0]
    assert _other("DO-214AC, SMA")[0] == ""
    assert _other("", ours="Vishay")[0] == ""                            # the BOM names KiCad's maker
    assert _other("", ours="", theirs="")[0] == ""                       # KiCad's maker not known: no claim made
    assert "compare" in _other("DO-214AC, SMA", several="yes")[0]


# ---------------------------------------------------------------- 2. a part number found inside a longer one
FILL = " Features: high-speed CMOS, wide supply range, low power dissipation, balanced propagation delays." * 2


def test_part_number_inside_a_longer_one_is_not_named():
    """NXP's 74HC595D,118 was checked against TI's sn74hc595.pdf (the KiCad symbol's link): '74HC595D' is inside
    'SN74HC595D'. A part number is named only as a token of its own: no letter or digit right before it, and no digit
    right after the digits it keeps (LTC4060 is not inside LTC40601)."""
    from ecadlib import datasheet as D
    ti = "SN74HC595 8-Bit Shift Registers With 3-State Output Registers SN74HC595D SN74HC595DW SN74HC595N" + FILL
    nxp = "74HC595; 74HCT595 8-bit serial-in, serial or parallel-out shift register 74HC595D SO16 SOT109-1" + FILL
    assert D.mentions_part([ti], "74HC595D,118") is False
    assert D.mentions_part([ti], "74HC595D") is False
    assert D.mentions_part([nxp], "74HC595D,118") is True
    assert D.mentions_part([ti], "SN74HC595DR") is True                  # TI's own part: named
    assert D.mentions_part(["Type number 74HC595D" + FILL], "74HC595D") is True
    assert D.mentions_part(["(74HC595D)" + FILL], "74HC595D,118") is True    # brackets and punctuation are no letters
    assert D.mentions_part(["BAS160 switching diode" + FILL], "BAS16") is False              # the number goes on
    assert D.mentions_part(["BAS16 switching diode" + FILL], "BAS16") is True
    assert D.mentions_part(["PIC12F1571/2 microcontrollers" + FILL], "PIC12F1572-I/SN") is True   # a prefix may
    assert D.mentions_part(["LTC4060 battery charger" + FILL], "LTC4060EDHC") is True
    assert D.mentions_part(["LTC4060EDHC#PBF battery charger" + FILL], "LTC4060EDHC") is True
    assert D.mentions_part(["ESP32-S3-WROOM-1 module" + FILL], "ESP32-S3-WROOM-1-N8R8") is True   # separators inside
    # a number of digits only glued to a drawing's title-block label (Molex 1050281001's drawing): still named
    assert D.mentions_part(["SHEET NO. SIZE1050281001 24 1 OF 1 A4" + FILL], "1050281001") is True
    assert D.mentions_part(["SHEET NO. 21050281001 24 1 OF 1 A4" + FILL], "1050281001") is False


def test_whole_option_keeps_the_token_rule():
    from ecadlib import datasheet as D
    jst = "EH CONNECTOR S13B-EH side entry type 2.5 mm pitch" + FILL
    assert D.mentions_part([jst], "S13B-EH(LF)(SN)", whole=True) is True
    assert D.mentions_part(["XS13B-EH side entry type" + FILL], "S13B-EH(LF)(SN)", whole=True) is False
    assert D.mentions_part(["XS13B-EH(LF)(SN) side entry type" + FILL], "S13B-EH(LF)(SN)", whole=True) is False


# ---------------------------------------------------------------- 3. KiCad name = MPN + "_" + package
def _klib(names, footprints=()):
    from ecadlib.kicad_index import norm_mpn
    k = L.KiCadLibrary.__new__(L.KiCadLibrary)
    k.symbols = {n: [lib] for lib, n in (x.split(":") for x in names)}
    k._norm, k._wild, k._maker_named = {}, [], {}
    for n, libs in k.symbols.items():
        k._norm.setdefault(norm_mpn(n), []).extend(f"{l}:{n}" for l in libs)
    k.footprints = {f.split(":")[1]: [f.split(":")[0]] for f in footprints}
    return k


def test_mpn_plus_package_tag_is_found():
    k = _klib(["Regulator_Linear:LD1117S33TR_SOT223", "Regulator_Linear:LD1117S50TR_SOT223",
               "Connector:USB_C_Receptacle_Shielded", "Device:R_US"])
    ref, how = k.find_symbol("LD1117S33TR")
    assert ref == "Regulator_Linear:LD1117S33TR_SOT223" and "(check the package)" in how and "'_SOT223'" in how
    assert k.find_symbol("LD1117S33")[0] is None                       # a part number inside the name: no
    assert k.find_symbol("USB_C_Receptacle")[0] is None                # a tag that names no package: no such name


class _TagRun(L.Run):
    def __init__(self, lib):
        self._lib = lib

    def kicad(self):
        return self._lib


def _tag(case="TO-261-4, TO-261AA", hint="Package_TO_SOT_SMD:SOT-223-3_TabPin2", several="", src_mpn="LD1117S33TR",
         names=("Regulator_Linear:LD1117S33TR_SOT223",), bom_fp="", device="", desc="", value="", item_fp=""):
    run = _TagRun(_klib(list(names)))
    st = {"hint_fp": hint, "tried": []}
    item = {"footprint": {"kicad": item_fp}}
    row = {"src_package": case, "src_package_from": "digikey", "src_several": several, "src_mpn": src_mpn,
           "src_package_device": device}
    ln = {"footprint": bom_fp, "description": desc, "value": value}
    ok = run.package_tag_agrees(st, item, ln, row, None, "LD1117S33TR", names[0])
    return ok, st["tried"]


def test_package_tag_confirmed_by_its_land_and_the_case():
    ok, tried = _tag()
    assert ok and "the exact name" in tried[-1] and "SOT-223-3_TabPin2" in tried[-1]


def test_package_tag_refused():
    assert not _tag(case="TO-252-3, DPak (2 Leads + Tab), SC-63")[0]         # the case names another package
    assert not _tag(case="")[0]                                             # no case
    assert not _tag(hint="Package_TO_SOT_SMD:TO-252-2")[0]                  # the tag is not its own land
    assert not _tag(hint="")[0]
    assert not _tag(several="yes")[0]                                       # several makers: no listing is this part's
    assert not _tag(src_mpn="LD1117S33")[0]                                 # the listing is another part number
    assert not _tag(names=("Regulator_Linear:LD1117S33TR_SOT223", "Regulator_Linear:LD1117S33TR_TO252"))[0]
    assert not _tag(bom_fp="Package_TO_SOT_SMD:TO-252-2")[0]                # the BOM names another package


# ---------------------------------------------------------------- 4. the land the part number's own code names
def _code(mpn="PCA9685PW", ours="Texas Instruments", land="Package_SO:TSSOP-28_4.4x9.7mm_P0.65mm", case="",
          theirs="NXP"):
    st = {"sym_maker": theirs, "tried": []}
    row = {"src_package": case, "src_package_from": "digikey"}
    return L.Run.other_makers_land(st, {"manufacturer": ours}, row, None, mpn, land), st["tried"]


def test_ordering_code_names_kicads_own_land():
    """PCA9685PW (KiCad: NXP's, on TSSOP-28 4.4 mm), the BOM says Texas Instruments, no listing: TI's (and NXP's)
    'PW' is the 4.4 mm TSSOP, the very land KiCad drew it on."""
    why, tried = _code()
    assert why == "" and "'PW'" in tried[-1] and "TSSOP" in tried[-1]
    assert _code(mpn="PCA9685PWR")[0] == ""


def test_ordering_code_refused():
    assert "no case text" in _code(mpn="PCA9685BS", land="Package_DFN_QFN:QFN-28-1EP_6x6mm_P0.65mm")[0]   # not in the table
    assert "no case text" in _code(mpn="DRV8833PWPR",                 # PWP: an HTSSOP with a pad, not in TI's table
                                   land="Package_SO:HTSSOP-16-1EP_4.4x5mm_P0.65mm_EP3.4x5mm")[0]
    assert "no case text" in _code(land="Package_SO:SSOP-28_5.3x10.2mm_P0.65mm")[0]   # the code names another body
    assert "no case text" in _code(ours="Diodes Incorporated")[0]     # a maker whose code table ecadlib lacks
    assert "28-SSOP" in _code(case="28-SSOP (0.209\", 5.30mm Width)")[0]   # a case naming another package wins


# ---------------------------------------------------------------- 5. the listed land instead of KiCad's
def _sym(name, pins, footprint):
    from ecadlib import sexpr
    txt = "\n".join(f'(pin passive line (at -7.62 {2.54 * i:g} 0) (length 2.54) (name "{nm}") (number "{n}"))'
                    for i, (n, nm) in enumerate(pins))
    text = f"""(kicad_symbol_lib (version 20241209)
  (symbol "{name}" (in_bom yes) (on_board yes)
    (property "Reference" "D" (at 0 0 0))
    (property "Value" "{name}" (at 0 0 0))
    (property "Footprint" "{footprint}" (at 0 0 0))
    (symbol "{name}_1_1" {txt})))"""
    return [s for s in sexpr.find(sexpr.parse(text), "symbol") if s[1] == name]


def _listed(case="DO-214AB, SMC", maker="onsemi", listed_by="", several="", src_mpn="SS34", pins=(("1", "K"), ("2", "A")),
            sym="Diode:SS34", hint="Diode_SMD:D_SMA", desc="DIODE SCHOTTKY 40V 3A DO214AB", bom_fp="", source=None):
    run = _TagRun(_klib([], ["Diode_SMD:D_SMA", "Diode_SMD:D_SMC", "Diode_SMD:D_SMB", "Package_TO_SOT_SMD:SOT-23"]))
    st = {"hint_fp": hint, "tried": [], "symbol": {"source": source or f"kicad:{sym}"}}
    row = {"src_package": case, "src_package_from": "digikey", "src_several": several, "src_mpn": src_mpn,
           "src_manufacturer": listed_by}
    ln = {"manufacturer": maker, "description": desc, "footprint": bom_fp, "value": ""}
    chain = _sym(sym.split(":")[1], list(pins), hint)
    return run.listed_diode_land(st, {"footprint": {"kicad": ""}}, ln, row, "SS34", sym, chain), st["tried"]


def test_listed_land_built_for_a_two_pin_diode():
    """onsemi's SS34 is listed 'DO-214AB, SMC'; KiCad's SS34 carries D_SMA: D_SMC is built, with KiCad's K/A symbol."""
    ref, tried = _listed()
    assert ref == "Diode_SMD:D_SMC" and "D_SMC" in tried[-1]
    assert _listed(listed_by="onsemi")[0] == "Diode_SMD:D_SMC"


def test_listed_land_refused():
    assert _listed(maker="")[0] is None                                    # no maker named: whose listing is it?
    assert _listed(listed_by="Taiwan Semiconductor")[0] is None            # the listing is another maker's
    assert _listed(several="yes")[0] is None                               # several makers list the number
    assert _listed(src_mpn="SS34-E3/57T")[0] is None                       # not this exact part number
    assert _listed(case="DO-214AC, SMA")[0] is None                        # the listing names KiCad's own land
    assert _listed(case="Axial")[0] is None                                # a case naming no standard land
    assert _listed(desc="DIODE SCHOTTKY 40V 3A SMA")[0] is None            # the BOM line names another land
    assert _listed(bom_fp="D_SMA")[0] is None
    assert _listed(pins=(("1", "A"), ("2", "K")))[0] is None               # pin 1 is not the cathode
    assert _listed(pins=(("1", "A"), ("2", "K"), ("3", "K")), sym="Diode:BAT54C")[0] is None   # not a two-pin diode
    assert _listed(sym="Device:D", hint="Diode_SMD:D_SMA")[0] is None      # not a Diode-library part symbol
    assert _listed(hint="Package_TO_SOT_SMD:SOT-23")[0] is None            # KiCad's own land is no diode land


# --- rule 6 (K1 LOGIC-TEXT): a logic symbol's unnamed gate pins from the text table VCC / GND agreed in ---

_G1 = [("1", ""), ("2", ""), ("3", "GND"), ("4", ""), ("5", "VCC")]
_G1_LOGIC = {"1": (1, "input", False), "2": (1, "input", False), "3": (1, "power_in", False),
             "4": (1, "output", False), "5": (1, "power_in", False)}
_G1_TABLE = """Pin Functions
PIN
NAME DBV, DCK DRY, DSF DPW I/O DESCRIPTION
A 1 1 2 Input
B 2 2 1 Input
GND 3 3 3 Ground
NC 5 Not connected
VCC 5 6 5 Power pin
Y 4 4 4 Output
Copyright 2026 Texas Instruments Incorporated"""

_HC14 = [(str(n), "") for n in (1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13)] + [("7", "GND"), ("14", "VCC")]
_HC14_LOGIC = {str(n): ((n + 1) // 2 if n < 7 else (n - 6) // 2 + 4 if n > 7 else 7,
                        "input" if n in (1, 3, 5, 9, 11, 13) else "output" if n not in (7, 14) else "power_in",
                        n not in (1, 3, 5, 9, 11, 13, 7, 14)) for n in range(1, 15)}
_HC14_TABLE = """Pin Functions
PIN
NAME D, DB, N, NS, PW, J or W FK I/O DESCRIPTION
1A 1 2 Input Channel 1, Input A
1Y 2 3 Output Channel 1, Output Y
2A 3 4 Input Channel 2, Input A
2Y 4 6 Output Channel 2, Output Y
3A 5 8 Input Channel 3, Input A
3Y 6 9 Output Channel 3, Output Y
GND 7 10 — Ground
4Y 8 12 Output Channel 4, Output Y
4A 9 13 Input Channel 4, Input A
5Y 10 14 Output Channel 5, Output Y
5A 11 16 Input Channel 5, Input A
6Y 12 18 Output Channel 6, Output Y
6A 13 19 Input Channel 6, Input A
VCC 14 20 — Positive Supply"""


def _gates(text, pins=_G1, logic=_G1_LOGIC, col=0):
    out, why = L.table_gate_pins(text, pins, logic, col)
    return (dict(out) if out else None), why


def test_logic_text_fills_the_gate_pins():
    """SN74LVC1G08: VCC / GND agree in the first column; A, B, Y come from the same rows of that column. The DPW
    column swaps the two inputs (an AND's inputs are the same either way); the DRY column is a bigger package."""
    out, why = _gates(_G1_TABLE)
    assert out == {"1": "A", "2": "B", "3": "GND", "4": "Y", "5": "VCC"}, why
    out, why = _gates(_HC14_TABLE, _HC14, _HC14_LOGIC)     # 74HC14: the FK column (20 pins) is another package
    assert out and out["2"] == "1Y" and out["13"] == "6A" and out["8"] == "4Y", why


def test_logic_text_refused():
    # the output printed on a pin KiCad draws as an input
    out_on_b = _G1_TABLE.replace("B 2 2 1", "B 4 2 4").replace("Y 4 4 4", "Y 2 4 2")
    assert _gates(out_on_b)[0] is None and "do not fit" in _gates(out_on_b)[1]
    hc = _HC14_TABLE.replace("2A 3 4", "2A 4 4").replace("2Y 4 6", "2Y 3 6")
    assert _gates(hc, _HC14, _HC14_LOGIC)[0] is None
    # a same-size column that moves the output (which column is this part's is not in the text)
    assert _gates(_G1_TABLE.replace("A 1 1 2", "A 1 1 4").replace("Y 4 4 4", "Y 4 4 1"))[0] is None
    # a same-size column that moves an input to another gate's pin (two gates: 74LVC2G04's 1A and 2A)
    g2 = [("1", ""), ("2", "GND"), ("3", ""), ("4", ""), ("5", "VCC"), ("6", "")]
    g2l = {"1": (1, "input", False), "6": (1, "output", True), "3": (2, "input", False), "4": (2, "output", True),
           "2": (3, "power_in", False), "5": (3, "power_in", False)}
    t2 = "Pin Functions\nNAME DBV DCK I/O\n1A 1 3 Input\n1Y 6 6 Output\n2A 3 1 Input\n2Y 4 4 Output\n" \
         "GND 2 2 Ground\nVCC 5 5 Power"
    assert _gates(t2.replace("1A 1 3", "1A 1 1").replace("2A 3 1", "2A 3 3"), g2, g2l)[0]   # (the same table, agreeing)
    assert _gates(t2, g2, g2l)[0] is None
    # a number printed twice in the column, a gate's row missing, the wrong column
    assert _gates(_G1_TABLE.replace("B 2 2 1", "B 1 2 1"))[0] is None
    assert _gates(_G1_TABLE.replace("B 2 2 1 Input\n", ""))[0] is None
    assert _gates(_G1_TABLE, col=1)[0] is None
    # a row the table's columns cannot place (not a no-connect row) inside the table
    assert _gates(_G1_TABLE.replace("NC 5 Not", "EN 2 Not"))[0] is None
    # labels that do not fit the gate (an enable with no bar, three inputs)
    oe = _G1_TABLE.replace("B 2 2 1", "OE 2 2 2").replace("A 1 1 2", "A 1 1 1")
    assert _gates(oe)[0] is None and "do not fit" in _gates(oe)[1]
    # a symbol that names its gate pins already, or no logic symbol
    assert _gates(_G1_TABLE, pins=[("1", "A"), ("2", "B"), ("3", "GND"), ("4", "Y"), ("5", "VCC")])[0] is None
    assert _gates(_G1_TABLE, logic={})[0] is None


def test_few_named_keeps_the_agreeing_table():
    v = L.few_named({"status": "agreed", "page": 3, "column": 0, "pins": 2, "where": "pin table"}, _G1)
    assert v["status"] == "unchecked" and v["named_only"] == {"page": 3, "column": 0, "pins": 2, "where": "pin table"}
    assert "named_only" not in L.few_named({"status": "agreed", "page": 3, "column": 0, "pins": 4}, _G1)


# --- rule 7 (K1 ELIMINATION): one supply pin left, printed with a dash where its number goes ---

_595 = [("15", "QA"), ("1", "QB"), ("2", "QC"), ("3", "QD"), ("4", "QE"), ("5", "QF"), ("6", "QG"), ("7", "QH"),
        ("8", "GND"), ("9", "QH'"), ("10", "~{SRCLR}"), ("11", "SRCLK"), ("12", "RCLK"), ("13", "~{OE}"),
        ("14", "SER"), ("16", "VCC")]
_595_TYPES = {n: ("power_in" if nm in ("GND", "VCC") else "output" if nm.startswith("Q") else "input") for n, nm in _595}
_595_TABLE = """Pin Functions
PIN
I/O(1) DESCRIPTION
NAME
SOIC, PDIP,
LCCC
GND 8 10 — Ground Pin
OE 13 17 I Output Enable
QA 15 19 O QA Output
QB 1 2 O QB Output
QC 2 3 O QC Output
QD 3 4 O QD Output
QE 4 5 O QE Output
QF 5 7 O QF Output
QG 6 8 O QG Output
QH 7 9 O QH Output
QH' 9 12 O QH' Output
RCLK 12 14 I RCLK Input
SER 14 18 I SER Input
SRCLK 11 14 I SRCLK Input
SRCLR 10 13 I SRCLR Input
NC —
1
— No Connection
16
VCC — 20 — Power Pin
(1) Signal Types: I = Input, O = Output, I/O = Input or Output."""


def _left(text=_595_TABLE, pins=_595, left=("16", "VCC"), col=0, types=_595_TYPES):
    return L.one_left_by_elimination(text, pins, left, col, types)


def test_one_supply_pin_left_by_elimination():
    n, how = _left()
    assert n == "16" and "VCC=16 by elimination" in how, how


def test_elimination_refused():
    two = _595_TABLE.replace("GND 8 10 — Ground Pin", "GND — 10 — Ground Pin")
    assert _left(two)[0] is None                                       # two pins left (VCC and GND both dashes)
    assert _left(two, left=("8", "GND"))[0] is None
    assert _left(left=("14", "SER"))[0] is None                        # not a supply: a package may leave it out
    assert _left(types={**_595_TYPES, "16": "input"})[0] is None
    assert _left(_595_TABLE.replace("VCC — 20 —", "VCC 20 —"))[0] is None   # no dash in its column
    assert _left(_595_TABLE.replace("VCC — 20 — Power Pin\n", ""))[0] is None  # no row for it
    assert _left(_595_TABLE + "\nVCC 5 V supply")[0] is None          # the page gives it another number
    other16 = _595_TABLE.replace("SRCLR 10 13 I", "TEST 16 15 I Test\nSRCLR 10 13 I")
    assert _left(other16)[0] is None and "leave 16 out" in _left(other16)[1]   # its number on another row
    assert _left(pins=[p if p[0] != "14" else ("14", "") for p in _595])[0] is None   # another pin has no name


# ---------------------------------------------------------------- the checks of rules 6 and 7 inside variant_agrees
# (review 2026-12-09: KiCad's NAND / NOR / AND / OR symbols have a De Morgan body style, so convert_symbol gives every
# pin twice; rule 6 then raised StopIteration out of variant_agrees, and the drawing route and the footprint half that
# follow on main never ran)
from tests.fixtures_lite import lite

_GATES = {1: (("1", "input"), ("2", "input"), ("3", "output")), 2: (("4", "input"), ("5", "input"), ("6", "output")),
          3: (("8", "output"), ("9", "input"), ("10", "input")), 4: (("11", "output"), ("12", "input"), ("13", "input"))}


def _gate_sym(name="74HC00", fp="Package_SO:SOIC-14_3.9x8.7mm_P1.27mm", styles=(1, 2)):
    """KiCad's 74HC00 as its library draws it: four 2-input gates with unnamed pins, each in a plain body style (1)
    and a De Morgan one (2), and a power unit (style 0, VCC / GND)."""
    from ecadlib import sexpr
    pin = lambda t, shape, n, nm, y: f'(pin {t} {shape} (at -7.62 {y:g} 0) (length 2.54) (name "{nm}") (number "{n}"))'
    subs = []
    for u, ps in _GATES.items():
        for s in styles:
            body = " ".join(pin(t, "inverted" if (t == "output") == (s == 1) else "line", n, "~", 2.54 * i)
                            for i, (n, t) in enumerate(ps))
            subs.append(f'(symbol "{name}_{u}_{s}" {body})')
    subs.append(f'(symbol "{name}_5_0" {pin("power_in", "line", "7", "GND", 0)} {pin("power_in", "line", "14", "VCC", 2.54)})')
    text = f"""(kicad_symbol_lib (version 20241209)
  (symbol "{name}" (in_bom yes) (on_board yes)
    (property "Reference" "U" (at 0 0 0))
    (property "Value" "{name}" (at 0 0 0))
    (property "Footprint" "{fp}" (at 0 0 0))
    {" ".join(subs)}))"""
    return [s for s in sexpr.find(sexpr.parse(text), "symbol") if s[1] == name]


# TI's SN74HC00 pin table as its text layer gives it (the layout of sn74hc14.pdf page 3)
_HC00_TABLE = """4 Pin Configuration and Functions
Pin Functions
PIN
I/O DESCRIPTION
NAME
D, DB, N,
NS, PW, J,
or W
FK
1A 1 2 Input Channel 1, Input A
1B 2 3 Input Channel 1, Input B
1Y 3 4 Output Channel 1, Output Y
2A 4 6 Input Channel 2, Input A
2B 5 8 Input Channel 2, Input B
2Y 6 9 Output Channel 2, Output Y
GND 7 10 — Ground
3Y 8 12 Output Channel 3, Output Y
3A 9 13 Input Channel 3, Input A
3B 10 14 Input Channel 3, Input B
4Y 11 16 Output Channel 4, Output Y
4A 12 18 Input Channel 4, Input A
4B 13 19 Input Channel 4, Input B
VCC 14 20 — Positive Supply
www.ti.com
SN54HC00, SN74HC00"""


class _VarRun(L.Run):
    """variant_agrees with a made-up PDF (its text layer: pages) and no pinout drawing reader; drawn records the
    calls of the drawing route that follows the text checks."""

    def __init__(self, pages=None, lib=None):
        self._lib, self._pages, self.drawn = lib or _klib([]), pages, []
        self.sources, self.reader, self.http = (), None, None

    def kicad(self):
        return self._lib

    def datasheet_pdf(self, item, ln, row, st, mpn):
        return (b"%PDF made-up", "(the datasheet)") if self._pages else (None, None)

    def drawn_kicad_pins(self, st, item, row, mpn, pins, data, packages, logic=None):
        self.drawn.append(len(pins))
        return None


def _fake_pdf(monkeypatch, pages, barred=()):
    from ecadlib import pin_text as PT
    monkeypatch.setattr(PT, "page_texts", lambda data, *a, **k: dict(pages))
    monkeypatch.setattr(PT, "page_figures", lambda data, *a, **k: [])
    monkeypatch.setattr(PT, "bar_rows", lambda data, wanted=(), *a, **k: {
        p: [[(10.0 * i, w, w in barred) for i, w in enumerate(line.split())] for line in str(pages[p]).splitlines()]
        for p in wanted if p in pages})


def _variant(run, chain, sym_ref="74xx:74HC00", mpn="SN74HC00DR", case='14-SOIC (0.154", 3.90mm Width)',
             fp="Package_SO:SOIC-14_3.9x8.7mm_P1.27mm"):
    st = {"hint_fp": fp, "tried": [], "found": {}, "verify": []}
    row = {"src_mpn": mpn, "src_package": case, "src_package_from": "digikey", "src_package_device": "",
           "src_manufacturer": "Texas Instruments", "src_makers": "", "src_several": "", "src_description": ""}
    ok = run.variant_agrees(st, {"footprint": {"kicad": ""}, "name": mpn}, {"footprint": "", "manufacturer":
                            "Texas Instruments"}, row, None, mpn, sym_ref, chain)
    return ok, st["tried"]


@lite
def test_gate_pins_of_a_symbol_whose_pins_come_twice(monkeypatch):
    """A NAND symbol with a De Morgan body style: its gate pins are read from the table once each, and it is
    confirmed when the table is the symbol's."""
    _fake_pdf(monkeypatch, {3: _HC00_TABLE})
    run = _VarRun({3: _HC00_TABLE})
    ok, tried = _variant(run, _gate_sym())
    assert ok, tried
    assert "1A=1, 1B=2, 1Y=3" in tried[-1] and "4Y=11" in tried[-1] and "its 2 named pins" in tried[-1], tried[-1]
    assert run.drawn == []


@lite
def test_gate_pins_twice_held_when_a_gate_swaps_an_input_and_its_output(monkeypatch):
    """The same symbol against a table that prints gate 1's output on pin 2 and its input B on pin 3: held, with no
    exception, and the drawing route that follows on main still runs."""
    table = _HC00_TABLE.replace("1B 2 3 Input", "1B 3 3 Input").replace("1Y 3 4 Output", "1Y 2 4 Output")
    _fake_pdf(monkeypatch, {3: table})
    run = _VarRun({3: table})
    ok, tried = _variant(run, _gate_sym())
    assert ok is False and run.drawn, tried
    assert any("gate pins are not read" in t and "do not fit" in t for t in tried), tried


@lite
def test_a_check_that_breaks_is_unchecked_and_the_drawing_route_still_runs(monkeypatch):
    """An exception inside rule 6 or rule 7 (a broken input) ends that check 'unchecked': the part is not confirmed
    by it, and the drawing route that follows on main is still asked."""
    _fake_pdf(monkeypatch, {3: _HC00_TABLE})

    def broken(*a, **k):
        raise ValueError("a broken input")
    monkeypatch.setattr(L, "table_gate_pins", broken)
    run = _VarRun({3: _HC00_TABLE})
    ok, tried = _variant(run, _gate_sym())
    assert ok is False and run.drawn, tried
    assert any("ValueError" in t for t in tried), tried
    monkeypatch.setattr(L.Run, "text_gate_pins", broken)          # the Run step itself breaking: the same
    run = _VarRun({3: _HC00_TABLE})
    ok, tried = _variant(run, _gate_sym())
    assert ok is False and run.drawn, tried
    _fake_pdf(monkeypatch, {3: 12345})                             # a page text that is no text
    run = _VarRun({3: 12345})
    ok, tried = _variant(run, _gate_sym())
    assert ok is False, tried


def test_table_gate_pins_refuses_a_pin_list_with_copies():
    """table_gate_pins itself, given a body style's copies (each pin twice), refuses rather than fail."""
    hc00 = [(n, "") for n in ("1", "2", "3", "4", "5", "6", "8", "9", "10", "11", "12", "13")] + [("7", "GND"), ("14", "VCC")]
    logic = L.logic_pins(_gate_sym())
    out, why = L.table_gate_pins(_HC00_TABLE, hc00, logic, 0)
    assert out and dict(out)["3"] == "1Y", why
    out, why = L.table_gate_pins(_HC00_TABLE, hc00 + hc00, logic, 0)
    assert out is None and "twice" in why


def test_a_digits_only_number_is_named_with_leading_zeros():
    """Molex writes one part both ways: 0532610471 = 53261-0471 (land_named_after treats them as one). A BOM number
    without the leading zero is named by a page that prints only the 10-digit form; a longer number is not."""
    from ecadlib import datasheet as D
    for mpn, text in (("53261-0471", "0532610471 PicoBlade Header"), ("532610471", "0532610471 PicoBlade Header"),
                      ("87438-0443", "Part Number: 0874380443 Status: Active"), ("502578-0500", "05025780500")):
        assert D.mentions_part([text + FILL], mpn) is True, (mpn, text)
        assert D.mentions_part([text + FILL], mpn, whole=True) is True, (mpn, text)
    for mpn, text in (("53261-0471", "1532610471 PicoBlade Header"), ("532610471", "10532610471"),
                      ("1050281001", "SHEET NO. 21050281001"), ("61300621121", "613006211210")):
        assert D.mentions_part([text + FILL], mpn) is False, (mpn, text)


# ---------------------------------------------------------------- LOW findings of the review (2026-12-09)
def test_ordering_code_longest_code_first():
    """A code followed by a packing letter is not a shorter code when the two letters are a code of the maker's
    table: TI's NT is the narrow DIP (not N on a reel), PT the 48-pin LQFP (not P on a reel)."""
    assert "no case text" in _code(mpn="LM358PT", land="Package_DIP:DIP-8_W7.62mm")[0]
    assert "no case text" in _code(mpn="SN74HC154NT", land="Package_DIP:DIP-24_W7.62mm")[0]
    assert _code(mpn="LM358P", land="Package_DIP:DIP-8_W7.62mm")[0] == ""            # P alone: the 0.300" PDIP
    assert _code(mpn="SN65HVD230DR", land="Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")[0] == ""   # D + the reel R


def test_ordering_code_dip_needs_its_row_spacing():
    """A DIP code confirms a DIP land only when its text gives the row spacing and the land's _W is that one; a
    count-only '24-DIP' (made 0.300" and 0.600") confirms nothing."""
    assert _code(mpn="LM358P", land="Package_DIP:DIP-8_W7.62mm_LongPads")[0] == ""
    assert "no case text" in _code(mpn="LM358P", land="Package_DIP:DIP-8_W10.16mm")[0]
    assert "no case text" in _code(mpn="LM358P", land="Package_DIP:SMDIP-8_W9.53mm")[0]
    assert "no case text" in _code(mpn="SN74HC154N", land="Package_DIP:DIP-24_W15.24mm")[0]
    assert "no case text" in _code(mpn="SN74HC154N", land="Package_DIP:DIP-24_W7.62mm")[0]
    assert "no case text" in _code(mpn="PIC16F877A-I/P", ours="Microchip", land="Package_DIP:DIP-40_W7.62mm")[0]
    assert _code(mpn="PIC16F877A-I/P", ours="Microchip", land="Package_DIP:DIP-40_W15.24mm")[0] == ""
    assert "no case text" in _code(mpn="PIC16F876A-I/P", ours="Microchip", land="Package_DIP:DIP-28_W7.62mm")[0]


def test_elimination_refused_when_a_row_after_the_table_prints_the_left_number():
    """Any row of the table's region, of any width, before or after the rows that agree, that prints the left pin's
    number (an NC row 'NC 16', a row for a pin the symbol lacks) contradicts 'the one number the column leaves out'."""
    assert _left()[0] == "16"
    after = _595_TABLE.replace("VCC — 20 — Power Pin", "VCC — 20 — Power Pin\nNC 16 No Connection")
    assert _left(after)[0] is None and "16" in _left(after)[1]
    after = _595_TABLE.replace("VCC — 20 — Power Pin", "VCC — 20 — Power Pin\nEN2 16 Second enable")
    assert _left(after)[0] is None
    before = _595_TABLE.replace("GND 8 10 — Ground Pin", "EN2 16 Second enable\nGND 8 10 — Ground Pin")
    assert _left(before)[0] is None
    assert _left(_595_TABLE + "\nVCC 16 V supply pin")[0] == "16"           # a row naming VCC itself with 16


def test_package_tag_refused_when_the_description_or_value_names_another_package():
    """The same four cells as the listed diode land: footprint, KiCad footprint, description and value."""
    assert _tag(desc="IC REG LINEAR 3.3V 800MA TO-252")[0] is False
    assert _tag(value="TO-252")[0] is False
    assert _tag(value="LD1117 DPAK")[0] is False
    assert _tag(item_fp="Package_TO_SOT_SMD:TO-252-2")[0] is False
    assert _tag(desc="IC REG LINEAR 3.3V 800MA SOT-223")[0] is True        # its own package: still the exact name
    assert _tag(desc="IC REG LINEAR 3.3V 800MA", value="LD1117S33TR")[0] is True


# ---------------------------------------------------------------- guards the review found no test for (MEDIUM 3)
def test_tagged_names_only_a_package_tag_on_a_part_number():
    """'<MPN>_<tag>' is a tagged name only when the tag names a package and the part number has 5+ characters and a
    digit; an exact name always wins over a tagged one."""
    k = _klib(["Regulator_Linear:LD1117S33TR_SOT223", "Interface:ABC12345_Shielded", "Device:ABCDE_SOT223",
               "Device:AB1_SOT223"])
    assert k.find_symbol("ABC12345")[0] is None                      # '_Shielded' names no package
    assert k.find_symbol("ABCDE")[0] is None                         # no digit in the part number
    assert k.find_symbol("AB1")[0] is None                           # fewer than 5 characters
    k = _klib(["Regulator_Linear:LD1117S33TR", "Regulator_Linear:LD1117S33TR_SOT223"])
    ref, how = k.find_symbol("LD1117S33TR")
    assert ref == "Regulator_Linear:LD1117S33TR" and how.startswith("exact name") and "package tag" not in how


def test_package_tag_must_name_the_symbols_own_land():
    """KiCad's '_SOT223' symbol whose Footprint is a TO-252 land, with a case that names that TO-252 land: the tag
    does not name the symbol's own land, so it is no exact name (the case alone does not make it one)."""
    ok, tried = _tag(hint="Package_TO_SOT_SMD:TO-252-2", case="TO-252-3, DPak (2 Leads + Tab), SC-63")
    assert ok is False and "does not name its own land" in tried[-1], tried


def test_package_tag_case_wording_in_the_footprint_cell():
    """A BOM footprint cell in a part search's case wording ('8-SOIC (0.154\", 3.90mm Width)') names another package
    too (read by case_land; the land-name reader does not read that wording)."""
    assert _tag(bom_fp='8-SOIC (0.154", 3.90mm Width)')[0] is False
    assert _tag(desc='8-SOIC (0.154", 3.90mm Width)')[0] is False


def test_listed_land_only_for_kicads_symbol_and_a_diode_land():
    assert _listed(source="easyeda:C123")[0] is None                       # the symbol built is not KiCad's
    assert _listed(case="TO-236AB")[0] is None                             # the case names a land that is no D_ land


def test_logic_text_refused_more():
    """Each of table_gate_pins' table guards on its own: the column prints a number twice, a number the symbol has no
    pin for, two pins in a gate's cell; the named pins agree in two tables of the page (a blank line between), or in
    rows of two widths; a gate row of another table further down the page (after a blank line) is not this table's."""
    g = _G1_TABLE
    assert _gates(g.replace("Y 4 4 4 Output", "EN 4 4 4 Enable\nY 4 4 4 Output"))[0] is None
    assert _gates(g.replace("Y 4 4 4 Output", "EN 6 6 6 Enable\nY 4 4 4 Output"))[0] is None
    assert _gates(g.replace("A 1 1 2 Input\nB 2 2 1 Input", "A 1,2 1,2 1,2 Input"))[0] is None
    two = g.replace("Y 4 4 4 Output\n", "").replace("GND 3 3 3 Ground", "GND 3 3 3 Ground\nY 4 4 4 Output") \
        .replace("NC 5 Not connected\n", "\n")
    assert _gates(two)[0] is None and "two tables" in _gates(two)[1]
    widths = g + "\nGND 3\nVCC 5\nA 2\nB 1\nY 4"
    assert _gates(widths)[0] is None and "two widths" in _gates(widths)[1]
    later = g.replace("Y 4 4 4 Output\n", "") + "\n\nY 4 4 4 Output"
    assert _gates(later)[0] is None and "leaves pin 4 out" in _gates(later)[1]


def test_elimination_refused_more():
    """one_left_by_elimination's guards on their own: another pin of the symbol called NC; two rows for the left
    pin next to the table; the left pin's row away from the table (another row between)."""
    nc = [p if p[0] != "14" else ("14", "NC") for p in _595]
    assert _left(_595_TABLE.replace("SER 14 18 I SER Input", "NC 14 18 — Not connected"), pins=nc)[0] is None
    twice = _595_TABLE.replace("GND 8 10 — Ground Pin", "VCC — 18 — Second supply\nGND 8 10 — Ground Pin")
    assert _left(twice)[0] is None and "no one row" in _left(twice)[1]
    away = _595_TABLE.replace("VCC — 20 — Power Pin", "TEMP 25 85 125 Temperature\nVCC — 20 — Power Pin")
    assert _left(away)[0] is None and "no one row" in _left(away)[1]
    wide = _595_TABLE.replace("VCC — 20 — Power Pin", "VCC — 20 — Power Pin\nEN2 21 22 16 Second enable")
    assert _left(wide)[0] is None and "prints 16 too" in _left(wide)[1]


def _typed_sym(name, pins, fp=""):
    """A one-unit KiCad symbol with these (number, name, electrical type) pins."""
    from ecadlib import sexpr
    body = " ".join(f'(pin {t} line (at -7.62 {2.54 * i:g} 0) (length 2.54) (name "{nm or "~"}") (number "{n}"))'
                    for i, (n, nm, t) in enumerate(pins))
    text = f"""(kicad_symbol_lib (version 20241209)
  (symbol "{name}" (in_bom yes) (on_board yes)
    (property "Reference" "U" (at 0 0 0))
    (property "Value" "{name}" (at 0 0 0))
    (property "Footprint" "{fp}" (at 0 0 0))
    (symbol "{name}_1_1" {body})))"""
    return [s for s in sexpr.find(sexpr.parse(text), "symbol") if s[1] == name]


_595_CHAIN = lambda: _typed_sym("74HC595", [(n, nm, _595_TYPES[n]) for n, nm in _595],
                                fp="Package_SO:SOIC-16_3.9x9.9mm_P1.27mm")
_595_ARGS = dict(sym_ref="74xx:74HC595", mpn="SN74HC595DR", case='16-SOIC (0.154", 3.90mm Width)',
                 fp="Package_SO:SOIC-16_3.9x9.9mm_P1.27mm")


@lite
def test_variant_agrees_confirms_one_supply_pin_by_elimination(monkeypatch):
    """Through variant_agrees and Run.eliminated_pin: TI's SN74HC595 table with VCC's SOIC cell a dash."""
    _fake_pdf(monkeypatch, {3: _595_TABLE}, barred={"OE", "SRCLR"})
    run = _VarRun({3: _595_TABLE})
    ok, tried = _variant(run, _595_CHAIN(), **_595_ARGS)
    assert ok, tried
    assert "VCC=16 by elimination" in tried[-1] and "its other 15 pins agree" in tried[-1], tried[-1]


@lite
def test_variant_agrees_no_elimination_after_a_doubt(monkeypatch):
    """A pin check that doubts the table (another column gives these pins other numbers) is never followed by the
    elimination, even when it says the table names all but one pin."""
    from ecadlib import pin_text as PT
    _fake_pdf(monkeypatch, {3: _595_TABLE}, barred={"OE", "SRCLR"})
    real = PT.check_pdf

    def doubting(data, pins, *a, **k):
        if len(pins) == 16:
            return {"status": "unchecked", "doubt": True, "page": 3,
                    "why": "page 3's table names 15 of 16 pins, and another column gives them other numbers"}
        return real(data, pins, *a, **k)
    monkeypatch.setattr(PT, "check_pdf", doubting)
    run = _VarRun({3: _595_TABLE})
    ok, tried = _variant(run, _595_CHAIN(), **_595_ARGS)
    assert ok is False and not any("by elimination" in t for t in tried), tried


def _eliminate(monkeypatch, why="page 3's table names 15 of 16 pins", pins=_595, verdict=None, left=None):
    from ecadlib import pin_text as PT
    _fake_pdf(monkeypatch, {3: _595_TABLE}, barred={"OE", "SRCLR"})
    if verdict is not None:
        monkeypatch.setattr(PT, "check_pdf", lambda data, ps, *a, **k: dict(verdict))
    if left is not None:
        monkeypatch.setattr(L, "one_left_by_elimination", left)
    st = {"tried": []}
    got = _VarRun({3: _595_TABLE}).eliminated_pin(st, "74xx:74HC595", "SN74HC595DR", list(pins), _595_CHAIN(),
                                                  b"%PDF made-up", ("SOIC-16_3.9x9.9mm_P1.27mm", "", ""),
                                                  {"status": "unchecked", "why": why})
    return got, st["tried"]


@lite
def test_eliminated_pin_only_after_all_but_one_named(monkeypatch):
    assert "VCC=16 by elimination" in _eliminate(monkeypatch)[0]
    assert _eliminate(monkeypatch, why="page 3's table names 14 of 16 pins")[0] == ""      # two pins left
    assert _eliminate(monkeypatch, why="page 3's table names 16 of 17 pins")[0] == ""      # not the symbol's count
    assert _eliminate(monkeypatch, why="no pin table found in the text layer")[0] == ""


@lite
def test_eliminated_pin_needs_a_plain_one_page_table_agreeing_on_every_other_pin(monkeypatch):
    base = {"status": "agreed", "page": 3, "column": 0, "pins": 15, "where": "pin table"}
    assert "by elimination" in _eliminate(monkeypatch, verdict=base)[0]
    assert _eliminate(monkeypatch, verdict={**base, "where": "pin drawing"})[0] == ""
    assert _eliminate(monkeypatch, verdict={**base, "pins": 14})[0] == ""
    assert _eliminate(monkeypatch, verdict={**base, "page": [3, 4]})[0] == ""
    assert _eliminate(monkeypatch, verdict={**base, "status": "unchecked"})[0] == ""


@lite
def test_eliminated_pin_refuses_two_supply_pins_and_broken_checks(monkeypatch):
    """Exactly one supply pin may come out by elimination; an error inside the elimination check is no confirmation
    and raises nothing."""
    base = {"status": "agreed", "page": 3, "column": 0, "pins": 15, "where": "pin table"}
    got, tried = _eliminate(monkeypatch, verdict=base, left=lambda text, pins, left, col, types: (left[0], "made up"))
    assert got == "" and any("2 supply pins would be" in t for t in tried), tried

    def broken(*a, **k):
        raise TypeError("a broken input")
    got, tried = _eliminate(monkeypatch, verdict=base, left=broken)
    assert got == "" and any("TypeError" in t for t in tried), tried


@lite
def test_text_gate_pins_only_from_a_plain_one_page_pin_table(monkeypatch):
    """Run.text_gate_pins reads the gate pins only after check's 'pin table' verdict on one page (not a drawing, not a
    table over two pages), and an error inside table_gate_pins is no confirmation and raises nothing."""
    _fake_pdf(monkeypatch, {3: _HC00_TABLE})
    chain = _gate_sym()
    once = [(n, "") for n in ("1", "2", "3", "4", "5", "6", "8", "9", "10", "11", "12", "13")] + [("7", "GND"),
                                                                                                    ("14", "VCC")]
    v = {"status": "unchecked", "named_only": {"page": 3, "column": 0, "pins": 2, "where": "pin table"}}
    run, st = _VarRun({3: _HC00_TABLE}), {"tried": []}
    assert "1Y=3" in run.text_gate_pins(st, "74xx:74HC00", "SN74HC00DR", once, chain, b"%PDF made-up", v)
    for where in ("pin drawing", "pin table (pages 3 and 4)", None):
        w = {**v, "named_only": {**v["named_only"], "where": where}}
        assert run.text_gate_pins(st, "74xx:74HC00", "SN74HC00DR", once, chain, b"%PDF made-up", w) == ""
    w = {**v, "named_only": {**v["named_only"], "page": [3, 4]}}
    assert run.text_gate_pins(st, "74xx:74HC00", "SN74HC00DR", once, chain, b"%PDF made-up", w) == ""

    def broken(*a, **k):
        raise KeyError("a broken input")
    monkeypatch.setattr(L, "table_gate_pins", broken)
    st = {"tried": []}
    assert run.text_gate_pins(st, "74xx:74HC00", "SN74HC00DR", once, chain, b"%PDF made-up", v) == ""
    assert any("KeyError" in t for t in st["tried"]), st


def test_package_tag_cell_naming_two_other_packages():
    """A BOM value that names two other packages ('TO-252 / SOT-89'): no one case land, but the land names read
    from it are not the symbol's land."""
    assert _tag(value="TO-252 / SOT-89")[0] is False


# guards that another guard shadows today, each tested alone with the other one stubbed (the other is in another
# function or module that can change on its own: search_case, diode_land_numbering, pin_drawing.logic_names)
@lite
def test_package_tag_several_makers_refused_on_its_own(monkeypatch):
    """search_case blanks the case when several makers list the number; package_tag_agrees refuses such a line
    itself too."""
    monkeypatch.setattr(L, "search_case", lambda row: "TO-261-4, TO-261AA")
    assert _tag()[0] is True
    assert _tag(several="yes")[0] is False


@lite
def test_listed_land_no_diode_land_refused_on_its_own(monkeypatch):
    """diode_land_numbering refuses a land that is no D_ land; listed_diode_land refuses it itself first."""
    monkeypatch.setattr(L, "diode_land_numbering", lambda sym_lib, pins, land: True)
    assert _listed()[0] == "Diode_SMD:D_SMC"
    assert _listed(case="TO-236AB", desc="DIODE SCHOTTKY 40V 3A")[0] is None   # SOT-23: no diode land


@lite
def test_gate_row_with_two_pins_refused_on_its_own(monkeypatch):
    """pin_drawing.logic_names gives no name to two pins of one label; table_gate_pins refuses a gate's row that
    prints two pins itself, whatever the fit does."""
    from ecadlib import pin_drawing as PD
    monkeypatch.setattr(PD, "logic_names", lambda pins, mapping, logic: [(n, mapping.get(n, nm)) for n, nm in pins])
    assert _gates(_G1_TABLE)[0] is not None
    out, why = _gates(_G1_TABLE.replace("A 1 1 2 Input\nB 2 2 1 Input", "A 1,2 1,2 1,2 Input"))
    assert out is None and "more than one pin" in why


# ================================================================ second review (2026-12-09, round 2)
# ---------------------------------------------------------------- a Diode library series' one DO-214 land
def _series(case="", src_mpn="SS35", mpn="SS35", several="", sym="Diode:SS35", land="Diode_SMD:D_SMA", easyeda=False):
    st = {"tried": []}
    row = {"src_package": case, "src_package_from": "easyeda" if easyeda else "digikey", "src_several": several,
           "src_mpn": src_mpn, "src_description": ""}
    return L.Run.diode_series_land(st, row, mpn, sym, land), st["tried"]


def test_diode_series_land_needs_the_case_for_this_part():
    """KiCad's Diode library draws the whole SS22 .. SS36 series on D_SMA (with Vishay's sheets), but Vishay's SS3x are
    SMC and its SS2x SMB; makers put such numbers in SMA, SMB or SMC. The symbol's own land of that family is taken only
    when the part search's case for this exact number (one maker) names it; else it is held for a look."""
    from ecadlib import messages as M
    why, _ = _series()                                                    # 'SS35, Vishay': no listing, no case
    assert why.startswith("footprint Diode_SMD:D_SMA: KiCad draws Diode:SS35 and its whole series on this one land")
    assert "no part search case for SS35 confirms it" in why and why.endswith("compare with the datasheet"), why
    e = M.explain("verify: " + why)
    assert e["code"] == "librarian.diode_series_land" and "SMA, SMB or SMC" in e["text"], e
    why, tried = _series("DO-214AC, SMA")                                 # the case names D_SMA: taken, said
    assert why == "" and "D_SMA" in tried[-1] and "DO-214AC, SMA" in tried[-1], tried
    assert _series("DO-214AB, SMC", land="Diode_SMD:D_SMC", sym="Diode:MBRS340", mpn="MBRS340T3G",
                   src_mpn="MBRS340T3G")[0] == ""
    held = _series("DO-214AB, SMC")[0]                                    # the case names another land
    assert "the part search's case for SS35 ('DO-214AB, SMC') does not name it" in held, held
    assert _series("DO-214AC, SMA", several="yes")[0]                     # several makers: no case is this part's
    assert _series("DO-214AC, SMA", src_mpn="SS35-E3/57T")[0]             # another part number's listing
    assert _series("DO-214AC, SMA", easyeda=True)[0]                      # EasyEDA's CAD label is no listing
    assert _series("SMA")[0]                                              # a case text with no case in it
    for land in ("Diode_SMD:D_SMB", "Diode_SMD:D_SMC", "Diode_SMD:D_SMA_Handsoldering",
                 "Diode_SMD:D_SMB-SMC_Universal_Handsoldering", "Diode_SMD:D_SMB_Modified"):
        assert _series(land=land)[0], land                                # every DO-214 land of the family
    assert _series("DO-214AC, SMA", land="Diode_SMD:D_SMA_Handsoldering")[0]   # a variant the case does not name
    # the part number's own series letters are not read as a case (stdparts.series_package only ever holds a land)
    assert _series(sym="Diode:SMAJ5.0A", mpn="SMAJ5.0A", src_mpn="")[0]
    assert _series("DO-214AC, SMA", sym="Diode:SMAJ5.0A", mpn="SMAJ5.0A", src_mpn="SMAJ5.0A")[0] == ""
    # not this guard's: another land, a symbol of another library
    assert _series(land="Diode_SMD:D_SOD-123")[0] == ""
    assert _series(land="Diode_SMD:D_SMF")[0] == ""
    assert _series(sym="Device:D_Schottky")[0] == ""
    assert _series(sym=None)[0] == ""


@lite
def test_diode_series_land_broken_case_reader_holds(monkeypatch):
    """A case the standard table cannot read (an error inside it) confirms nothing: held, no exception."""
    from ecadlib import stdparts as SP

    def broken(*a, **k):
        raise ValueError("a broken case")
    monkeypatch.setattr(SP, "footprint_for", broken)
    assert _series("DO-214AC, SMA")[0]


def _diode_run(d, bom, syms):
    from unittest import mock
    from ecadlib import kicad_import as K, stdparts as SP
    from tests import test_librarian as TL
    with mock.patch.dict(TL.FOOTS, {"Diode_SMD:D_SMA": SP.build("D_SMA")[0], "Diode_SMD:D_SMC": SP.build("D_SMC")[0]}):
        http = TL.FakeHTTP({}, syms=syms)
    return TL.run(d, http=http, bom=bom)[0]


def _diode_sym(name, footprint="Diode_SMD:D_SMA", sheet="https://www.vishay.com/docs/88751/ss32.pdf"):
    from tests import test_librarian as TL
    return TL.ksym(name, ["1", "2"], "D", footprint=footprint, datasheet=sheet, desc="Schottky diode") \
        .replace('(name "P1"', '(name "K"').replace('(name "P2"', '(name "A"')


def test_a_diode_series_land_is_held_with_no_case_at_the_gate():
    """The hole reproduced at the release gate (review 2026-12-09, mini/bom4.csv): 'SS35, Vishay' and 'SS34' with no
    maker, and no part search listing (a user with no distributor keys), were released on KiCad's D_SMA; Vishay's own
    SS35 is SMC. Held now, with the plain reason."""
    import tempfile
    bom = ("Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,LCSC Part Number,Description,Datasheet\n"
           "D1,1,,,Vishay,SS35,,,\nD2,1,,,,SS34,,,\n")
    syms = {"Diode:SS35": _diode_sym("SS35"), "Diode:SS34": _diode_sym("SS34")}
    with tempfile.TemporaryDirectory() as d:
        items = _diode_run(d, bom, syms)
    for name in ("SS35", "SS34"):
        it = items[name]
        assert it["source"]["footprint"] == "kicad:Diode_SMD:D_SMA", it["source"]
        assert it["status"] == "held", (name, it["hold_reasons"])
        assert any("KiCad draws Diode:" + name + " and its whole series on this one land" in h
                   for h in it["hold_reasons"]), it["hold_reasons"]


# ---------------------------------------------------------------- rule 6 looks at the PDF's other pages too
# TI's sheets give each package group a table of its own; a 14-lead TSSOP bonded in another order than the SOIC / PDIP
# (same supply pins) prints the same gate labels with other numbers on the next page (review 2026-12-09, g6_pages.py)
_HC00_OTHER = """Pin Functions (PW package)
PIN
I/O DESCRIPTION
NAME NO.
1Y 1 O Output
1A 2 I Input
1B 3 I Input
2Y 4 O Output
2A 5 I Input
2B 6 I Input
GND 7 — Ground
3A 8 I Input
3B 9 I Input
3Y 10 O Output
4A 11 I Input
4B 12 I Input
4Y 13 O Output
VCC 14 — Supply"""
_HC00_ONCE = [(n, "") for n in ("1", "2", "3", "4", "5", "6", "8", "9", "10", "11", "12", "13")] + [("7", "GND"),
                                                                                                    ("14", "VCC")]
_NAMED_ONLY = {"status": "unchecked", "named_only": {"page": 3, "column": 0, "pins": 2, "where": "pin table"}}


@lite
def test_text_gate_pins_refused_when_another_page_prints_the_gates_otherwise(monkeypatch):
    """Rule 6 reads the gate pins from page 3's table; page 4 prints the same gate labels with other numbers (another
    package's table): main's own check of the filled names on the other pages doubts it, so it is refused."""
    pages = {1: "SN74HC00 Quadruple 2-Input Positive-NAND Gates\nFeatures: wide operating voltage range",
             3: _HC00_TABLE, 4: _HC00_OTHER}
    _fake_pdf(monkeypatch, pages)
    run, st = _VarRun(pages), {"tried": []}
    got = run.text_gate_pins(st, "74xx:74HC00", "SN74HC00DR", _HC00_ONCE, _gate_sym(), b"%PDF made-up", _NAMED_ONLY)
    assert got == "" and any("another page" in t for t in st["tried"]), st["tried"]
    ok, tried = _variant(_VarRun(pages), _gate_sym())                    # at the release gate: held
    assert ok is False, tried
    for same in ({1: pages[1], 3: _HC00_TABLE}, {3: _HC00_TABLE, 5: _HC00_TABLE}):   # no other table / the same one again
        _fake_pdf(monkeypatch, same)
        st = {"tried": []}
        got = _VarRun(same).text_gate_pins(st, "74xx:74HC00", "SN74HC00DR", _HC00_ONCE, _gate_sym(), b"%PDF made-up",
                                           _NAMED_ONLY)
        assert "1Y=3" in got, (same.keys(), st["tried"])


@lite
def test_text_gate_pins_refused_when_the_other_pages_check_breaks(monkeypatch):
    """An error in the other pages' check is a doubt: no confirmation, nothing raised."""
    from ecadlib import pin_text as PT
    pages = {3: _HC00_TABLE, 4: "Pin Functions\nsomething"}
    _fake_pdf(monkeypatch, pages)

    def broken(*a, **k):
        raise ValueError("a broken page")
    monkeypatch.setattr(PT, "check", broken)
    st = {"tried": []}
    got = _VarRun(pages).text_gate_pins(st, "74xx:74HC00", "SN74HC00DR", _HC00_ONCE, _gate_sym(), b"%PDF made-up",
                                        _NAMED_ONLY)
    assert got == "" and any("ValueError" in t for t in st["tried"]), st["tried"]


@lite
def test_text_gate_pins_never_after_a_doubt(monkeypatch):
    """A verdict of main's check that carries a doubt (names printed with other numbers somewhere) is never followed by
    rule 6, whatever it says about the named pins (review 2026-12-09, va_order.py)."""
    _fake_pdf(monkeypatch, {3: _HC00_TABLE})
    st = {"tried": []}
    got = _VarRun({3: _HC00_TABLE}).text_gate_pins(st, "74xx:74HC00", "SN74HC00DR", _HC00_ONCE, _gate_sym(),
                                                   b"%PDF made-up", {**_NAMED_ONLY, "doubt": True})
    assert got == "", got


@lite
def test_text_gate_pins_refused_when_another_pages_drawing_prints_the_gates_otherwise(monkeypatch):
    """The same with no table on page 4, only a pinout drawing of the other package (its labels by their numbers, as
    pin_text.figure_lines reads them); a drawing on the agreeing page itself is that page's, not looked at here."""
    from ecadlib import pin_text as PT
    fig = "\n".join(" ".join(r.split()[:2]) for r in _HC00_OTHER.splitlines()[4:])     # '1Y 1', '1A 2', ...
    pages = {3: _HC00_TABLE, 4: "PW Package 14-Pin TSSOP Top View"}
    _fake_pdf(monkeypatch, pages)
    monkeypatch.setattr(PT, "page_figures", lambda data, *a, **k: [(4, fig)])
    st = {"tried": []}
    got = _VarRun(pages).text_gate_pins(st, "74xx:74HC00", "SN74HC00DR", _HC00_ONCE, _gate_sym(), b"%PDF made-up",
                                        _NAMED_ONLY)
    assert got == "" and any("another page" in t for t in st["tried"]), st["tried"]
    monkeypatch.setattr(PT, "page_figures", lambda data, *a, **k: [(3, fig)])
    st = {"tried": []}
    got = _VarRun(pages).text_gate_pins(st, "74xx:74HC00", "SN74HC00DR", _HC00_ONCE, _gate_sym(), b"%PDF made-up",
                                        _NAMED_ONLY)
    assert "1Y=3" in got, st["tried"]


# ---------------------------------------------------------------- the same-size column's excuse (rule 6)
# KiCad's 74LVC1G125: pin 1 the enable, an inverted input; pin 2 the data input; pin 4 a tri-state output
_125 = [("1", ""), ("2", ""), ("3", "GND"), ("4", ""), ("5", "VCC")]
_125_LOGIC = {"1": (1, "input", True), "2": (1, "input", False), "3": (1, "power_in", False),
              "4": (1, "tri_state", False), "5": (1, "power_in", False)}
_126_LOGIC = {**_125_LOGIC, "1": (1, "input", False)}                 # the 126: the enable is active high


def _125_table(mark="/OE", second=True, a2=1, oe2=2):
    if not second:
        return (f"Pin Functions\nPIN\nNAME DBV, DCK I/O DESCRIPTION\nA 2 I Input\nGND 3 — Ground\n{mark} 1 I Output "
                f"enable\nVCC 5 — Supply\nY 4 O Output\n")
    return (f"Pin Functions\nPIN\nNAME DBV, DCK DRL I/O DESCRIPTION\nA 2 {a2} I Input\nGND 3 3 — Ground\n{mark} 1 {oe2} I "
            f"Output enable\nVCC 5 5 — Supply\nY 4 4 O Output\n")


def test_gate_column_excuse_refuses_an_enable_exchanged_with_its_input():
    """A 125-type buffer whose table writes the enable with a text mark ('/OE', 'OE#', '~OE'); a second column of the
    same size exchanges the enable and A (review 2026-12-09, M12 / m12_case.py). The excuse (an input moved to the
    other input of its own gate: an AND's A and B are the same either way) is for an A or a B on two plain inputs only,
    so which column is this part's is not in the text: refused. One column alone: the enable and A are read."""
    for mark in ("/OE", "OE#", "~OE"):
        out, why = _gates(_125_table(mark, second=False), _125, _125_LOGIC)
        assert out == {"1": mark, "2": "A", "3": "GND", "4": "Y", "5": "VCC"}, (mark, why)
        out, why = _gates(_125_table(mark), _125, _125_LOGIC)
        assert out is None and "which column is this part's package" in why, (mark, why)


def test_gate_column_excuse_refuses_an_input_moved_onto_an_inverted_pin():
    """The excuse also needs both pins plain (not inverted): column 2 prints A on the enable's own pin (the enable's
    row alike in both columns) -> refused."""
    out, why = _gates(_125_table("/OE", a2=1, oe2=1), _125, _125_LOGIC)
    assert out is None and "column 2 prints A on pin 1" in why, why


@lite
def test_gate_column_excuse_needs_an_a_or_b_label_on_its_own(monkeypatch):
    """The label guard of the excuse alone (the inverted-pin guard and pin_drawing.logic_names would refuse the same
    table today): an enable whose KiCad pin is drawn plain, logic_names stubbed to take any label; the enable's row
    moves to A's pin -> refused, because '/OE' is no A or B."""
    from ecadlib import pin_drawing as PD
    monkeypatch.setattr(PD, "logic_names", lambda pins, mapping, logic: [(n, mapping.get(n, nm)) for n, nm in pins])
    plain = {**_125_LOGIC, "4": (1, "output", False), "1": (1, "input", False)}
    assert _gates(_125_table("/OE", second=False), _125, plain)[0] is not None
    out, why = _gates(_125_table("/OE"), _125, plain)
    assert out is None and "column 2 prints /OE on pin 2" in why, why


@lite
def test_gate_column_excuse_at_the_release_gate(monkeypatch):
    """The 125-type of the first test through Run.variant_agrees: held; one column: released."""
    sym = _typed_sym("74LVC1G125", [("1", "", "input"), ("2", "", "input"), ("3", "GND", "power_in"),
                                     ("4", "", "tri_state"), ("5", "VCC", "power_in")], fp="Package_TO_SOT_SMD:SOT-23-5")
    sym[0][-1] = [x if not (isinstance(x, list) and x[:1] == ["pin"] and ["number", "1"] in x) else
                  ["pin", "input", "inverted"] + x[3:] for x in sym[0][-1]]
    assert L.logic_pins(sym)["1"] == (1, "input", True)
    args = dict(sym_ref="74xGxx:74LVC1G125", mpn="SN74LVC1G125DBVR", case="SC-74A, SOT-753",
                fp="Package_TO_SOT_SMD:SOT-23-5")
    for table, want in ((_125_table("/OE", second=False), True), (_125_table("/OE"), False)):
        _fake_pdf(monkeypatch, {3: table})
        ok, tried = _variant(_VarRun({3: table}), sym, **args)
        assert ok is want, tried


# ---------------------------------------------------------------- an A / B pair on a tri-state unit (rule 6)
def test_gate_pins_refuse_an_a_b_pair_on_a_tri_state_unit():
    """A tri-state output's unit has an enable and one data input: a table that labels them A and B (an enable called
    B, or A and B exchanged) does not say which pin enables the output (the 126-type, review 2026-12-09, g6_asym.py)."""
    t = "Pin Functions\nPIN\nNAME DBV I/O DESCRIPTION\nB 1 I Input\nA 2 I Input\nGND 3 — Ground\nY 4 O Output\nVCC 5 — Supply"
    out, why = _gates(t, _125, _126_LOGIC)
    assert out is None and "tri-state" in why, why
    t2 = t.replace("B 1 I", "A 1 I").replace("A 2 I", "B 2 I")
    assert _gates(t2, _125, _126_LOGIC)[0] is None
    g2 = [("1", ""), ("2", ""), ("3", ""), ("4", "GND"), ("5", ""), ("6", ""), ("7", ""), ("8", "VCC")]
    g2l = {"1": (1, "input", False), "2": (1, "input", False), "6": (1, "tri_state", False), "3": (2, "tri_state", False),
           "5": (2, "input", False), "7": (2, "input", False), "4": (3, "power_in", False), "8": (3, "power_in", False)}
    t3 = ("Pin Functions\nPIN\nNAME DCU I/O DESCRIPTION\n1B 1 I Enable\n1A 2 I Input\n2Y 3 O Output\nGND 4 — Ground\n"
          "2A 5 I Input\n1Y 6 O Output\n2B 7 I Enable\nVCC 8 — Supply")
    assert _gates(t3, g2, g2l)[0] is None
    # a plain AND (its output not tri-state) keeps its A / B pair
    assert _gates(t, _125, {**_126_LOGIC, "4": (1, "output", False)})[0] is not None


# ---------------------------------------------------------------- rule 7: every row of the page, and a continued table
def test_elimination_refused_when_any_row_of_the_page_prints_the_left_number():
    """Rows the table's region did not reach (review 2026-12-09, e7_blind.py): after a blank line, after a wrapped
    package line or a package heading, or before the table's own heading lines. Every row of the page is looked at."""
    vcc = "VCC — 20 — Power Pin"
    for after in ("\n\nNC 16 1 — No Connection", "\n(DB package only)\nNC 16 1 — No Connection",
                  "\nPW package\nNC 16 No Connection"):
        t = _595_TABLE.replace(vcc, vcc + after)
        assert _left(t)[0] is None and "prints 16 too" in _left(t)[1], after
    # a row as wide as the table but outside its region: which of its cells is that column is not known, so any cell
    t = _595_TABLE.replace(vcc, vcc + "\n\nTable 5-2. Pin Functions, DGV\nNC 6 16 — No Connection")
    assert _left(t)[0] is None and "prints 16 too" in _left(t)[1]
    before = "5 Pin Configuration and Functions\nNC 16 1 — No Connection\nDGV package\n" + _595_TABLE
    assert _left(before)[0] is None and "prints 16 too" in _left(before)[1]
    assert _left(_595_TABLE + "\n\n6 Specifications\nTA Operating free-air temperature -40 85 C")[0] == "16"   # no 16


_595_NEXT = ("Table 5-1. Pin Functions (continued)\nPIN\nI/O(1) DESCRIPTION\nNAME\nSOIC, PDIP,\nLCCC\n"
             "NC 16 1 — No Connection\n")


@lite
def test_elimination_refused_when_the_next_page_continues_the_table(monkeypatch):
    """The table goes on over the page ('Pin Functions (continued)'): its rows there are not read, and one of them may
    print the number left (an NC row). Refused; a next page that does not continue it changes nothing."""
    for nxt, want in ((_595_NEXT, False), (_595_NEXT.replace("(continued)", "(cont'd)"), False),
                      ("6 Specifications\n6.1 Absolute Maximum Ratings\nVCC Supply voltage -0.5 7 V", True)):
        pages = {3: _595_TABLE, 4: nxt}
        _fake_pdf(monkeypatch, pages, barred={"OE", "SRCLR"})
        ok, tried = _variant(_VarRun(pages), _595_CHAIN(), **_595_ARGS)
        assert ok is want, (nxt[:40], tried)
        if not want:
            assert any("continues" in t for t in tried), tried


# ---------------------------------------------------------------- another package in a BOM cell, in any spelling
def test_package_tag_refused_when_a_cell_names_another_package_in_any_spelling():
    """The land readers know the standard spellings only (review 2026-12-09, r3_cells.py): a family or a lead count
    pin_text.package_words reads in a BOM cell that is not the land's own holds the tagged name too; D-PAK and I-PAK
    are read as DPAK and TO-251 first."""
    for cell in ("D-PAK", "d-pak", "DPAK-3", "TO-252-3", "SO-8", "SOIC-8", "8-SOIC", "DFN-8", "SC-63", "SOT-428", "IPAK",
                 "I-PAK", "PPAK", "LDO 3.3V SOT-223 (also DPAK)", "SOT-223-4", "TO-261-4, TO-261AA"):
        for where in ("bom_fp", "desc", "value", "item_fp"):
            assert _tag(**{where: cell})[0] is False, (where, cell)
    for cell in ("SOT-223", "SOT223", "SOT-223-3", "TO-261AA", "LDO 3.3V 800mA SOT-223", "LD1117S33TR", "1A LDO 3.3V"):
        assert _tag(desc=cell)[0] is True, cell
        assert _tag(value=cell)[0] is True, cell


def test_listed_land_refused_when_a_cell_names_another_package_in_any_spelling():
    """The same for the listed diode land (review 2026-12-09, r5_cells.py, mini/bom4.csv: onsemi's SS36 with the
    description 'Schottky 60V 3A SOD-123FL' was built on D_SMC): a family word not the listed land's own holds it."""
    for cell in ("Schottky 60V 3A SOD-123FL", "SOD-123FL", "DO-221AC", "DO-214", "DO-214-AC", "DO-41", "SOD-128", "SMAF",
                 "SMA-FL", "SMA-2"):
        assert _listed(desc=cell)[0] is None, cell
        assert _listed(bom_fp=cell, desc="")[0] is None, cell
    for cell in ("DIODE SCHOTTKY 40V 3A DO214AB", "DO-214AB", "SMC", "SMC (DO-214AB)", "Diode_SMD:D_SMC", "Schottky 40V 3A",
                 ""):
        assert _listed(desc=cell)[0] == "Diode_SMD:D_SMC", cell


def test_cell_reader_takes_a_lands_own_names_in_any_spelling():
    """cell_names_other_package: D-PAK and I-PAK are the TO-252 and TO-251 lands' own names (normalised before
    pin_text.package_words reads them), SMC the D_SMC land's; another family or lead count is named back."""
    for cell, land in (("D-PAK", "TO-252-2"), ("d-pak", "TO-252-2"), ("DPAK", "TO-252-2"), ("I-PAK", "TO-251-3_Vertical"),
                       ("IPAK", "TO-251-3_Vertical"), ("D2-PAK", "TO-263-2"), ("SMC", "D_SMC"), ("SMC (DO-214AB)", "D_SMC"),
                       ("SMAJ", "D_SMA"), ("8-SOIC", "SOIC-8_3.9x4.9mm_P1.27mm"), ("100nF 0603 X7R", "C_0603_1608Metric"),
                       ("IC REG LINEAR 3.3V 800MA SOT-223", "SOT-223-3_TabPin2"), ("", "D_SMC")):
        assert L.cell_names_other_package(cell, land) == "", (cell, land)
    for cell, land, word in (("D-PAK", "SOT-223-3_TabPin2", "DPAK"), ("SMB", "D_SMC", "DO214AA"),
                             ("SMAF", "D_SMA", "DO221AC"), ("SOIC-14", "SOIC-8_3.9x4.9mm_P1.27mm", "SOIC-14"),
                             ("PowerPAK SO-8", "SOIC-8_3.9x4.9mm_P1.27mm", "POWERPAK"),
                             ("SOT-223-4", "Package_TO_SOT_SMD:SOT-223-3_TabPin2", "SOT223-4")):
        assert L.cell_names_other_package(cell, land) == word, (cell, land)


# ---------------------------------------------------------------- a listed entry that names two makers
def test_a_listed_entry_naming_another_maker_beside_kicads_is_not_kicads():
    """Review 2026-12-09 (nomaker.py): one entry of the listed makers that names KiCad's maker beside another
    ('onsemi / Vishay', 'onsemi (Vishay second source)') is not KiCad's maker's listing: held, as for a list without
    KiCad's maker. One company's own spellings, divisions and brands still count (providers.other_makers)."""
    for cell in ("onsemi / Vishay; Taiwan Semiconductor", "onsemi (Vishay second source); Taiwan Semiconductor",
                 "Vishay & onsemi"):
        why, _ = _other("", ours="", several="yes", makers=cell)
        assert why.startswith("footprint Diode_SMD:D_SMA: KiCad's symbol is Vishay's part; the part search lists"), cell
    for cell in ("onsemi; Vishay General Semiconductor - Diodes Division", "onsemi;VISHAY", "onsemi; Vishay Semiconductors",
                 "Vishay Siliconix; onsemi", "onsemi / Vishay; Vishay"):
        assert _other("", ours="", several="yes", makers=cell)[0] == "", cell


# ---------------------------------------------------------------- another maker's datasheet link
def test_kicad_symbols_datasheet_link_is_not_another_makers_parts_datasheet():
    """Review 2026-12-09: KiCad's Diode:SS34 links Vishay's sheet; onsemi's SS34 (the BOM's maker) was given Vishay's
    link as its datasheet. The symbol's link is the part's datasheet only when the symbol's maker is the part's (the
    BOM's maker, else the one listing's) or the part's maker is not known (a line with no maker: as before, NE555DR)."""
    import tempfile
    bom = ("Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,LCSC Part Number,Description,Datasheet\n"
           "D1,1,,,onsemi,SS34,,,\nD2,1,,,Vishay General Semiconductor,SS35,,,\nD3,1,,,,SS36,,,\nD4,1,,,N/A,SS33,,,\n")
    syms = {f"Diode:{n}": _diode_sym(n) for n in ("SS33", "SS34", "SS35", "SS36")}
    with tempfile.TemporaryDirectory() as d:
        items = _diode_run(d, bom, syms)
    link = lambda n: {p["name"]: p["value"] for p in items[n]["parameters"]}.get("ComponentLink2URL")
    assert not link("SS34"), items["SS34"]["parameters"]
    assert any("Diode:SS34's datasheet link is Vishay's and this part is onsemi's: not taken as its datasheet" in t
               for t in items["SS34"]["librarian"]["tried"]), items["SS34"]["librarian"]["tried"]
    for n in ("SS35", "SS36", "SS33"):                    # Vishay's own part; no maker; a stand-in for no maker
        assert link(n) == "https://www.vishay.com/docs/88751/ss32.pdf", (n, items[n]["parameters"])
