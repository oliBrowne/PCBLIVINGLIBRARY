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


def test_no_maker_named_is_not_kicads_maker():
    """KiCad's Diode:SS34 links Vishay's sheet and carries D_SMA; onsemi's and Taiwan Semiconductor's SS34 are SMC.
    A line that names no maker is not 'KiCad's maker's part': with several makers listing the number, or no listing
    at all, KiCad's land is held for a look (a clone's SMA listing first must not release it on D_SMA)."""
    why, _ = _other("DO-214AC, SMA", ours="", several="yes", makers="Slkor; onsemi; Taiwan Semiconductor")
    assert why.startswith("footprint Diode_SMD:D_SMA: KiCad's symbol is Vishay's part; ") and "no maker" in why
    assert "several makers" in why and why.endswith("compare with the datasheet")
    why, _ = _other("", ours="")                                  # no listing, no maker: nothing says whose part it is
    assert "no maker" in why and why.endswith("compare with the datasheet")
    why, _ = _other("DO-214AB, SMC", ours="", several="yes")      # (the first listing another land: held too)
    assert why


def test_no_maker_named_one_listing_confirms():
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
         names=("Regulator_Linear:LD1117S33TR_SOT223",), bom_fp="", device=""):
    run = _TagRun(_klib(list(names)))
    st = {"hint_fp": hint, "tried": []}
    item = {"footprint": {"kicad": ""}}
    row = {"src_package": case, "src_package_from": "digikey", "src_several": several, "src_mpn": src_mpn,
           "src_package_device": device}
    ok = run.package_tag_agrees(st, item, {"footprint": bom_fp}, row, None, "LD1117S33TR", names[0])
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
            sym="Diode:SS34", hint="Diode_SMD:D_SMA", desc="DIODE SCHOTTKY 40V 3A DO214AB", bom_fp=""):
    run = _TagRun(_klib([], ["Diode_SMD:D_SMA", "Diode_SMD:D_SMC", "Diode_SMD:D_SMB"]))
    st = {"hint_fp": hint, "tried": [], "symbol": {"source": f"kicad:{sym}"}}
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
