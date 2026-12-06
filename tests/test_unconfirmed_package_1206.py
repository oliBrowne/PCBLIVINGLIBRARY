"""New real BOMs 2026-12-06: a part with a maker part number was built on the package its BOM named with nothing else
to say the BOM was right (B130LAW-7-F, a SOD-123 part, on the BOM's SOD-323; SS34FA on SMC). Oliver 12-06: hold every
such part until a part search, the part number's own code or KiCad's own pair confirms the package, and say that this
is the reason. Plain functions, no pytest needed: python3 -m tests.run_all test_unconfirmed_package_1206"""
from ecadlib import librarian as L


def _item(mpn="", maker=""):
    pars = [{"name": "Manufacturer Part Number", "value": mpn}]
    if maker:
        pars.append({"name": "Manufacturer", "value": maker})
    return {"parameters": pars, "folder": "", "description": ""}


def _ask(fp_source, mpn, maker="", row=None, ln=None, kind=None, **st):
    state = dict({"footprint": {"source": fp_source}, "symbol": {"source": "standard:X"}, "verify": [], "tried": []}, **st)
    line = dict({"manufacturer": maker, "mpn": mpn}, **(ln or {}))
    return L.package_unconfirmed(state, _item(mpn, maker), line, row or {}, kind)


def test_bom_only_package_is_held_and_says_why():
    msg = _ask("standard:Diode_SMD:D_SOD-323", "B130LAW-7-F", "Diodes Inc.", ln={"footprint": "SOD-323"}, kind="D")
    assert msg and msg.startswith("package: ")
    assert "B130LAW-7-F" in msg and "only this BOM" in msg and "no part search" in msg
    assert "DigiKey" in msg and "key" in msg                       # what the user can do about it
    assert _ask("kicad:Fuse:Fuse_0603_1608Metric", "0468003.NR", "Littelfuse", ln={"footprint": "0603"})
    assert _ask("standard:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "LM358", "", ln={"description": "Dual op amp SOIC-8"})
    # the BOM line names no package: the land came from somewhere else (the part search, KiCad), not the BOM
    assert _ask("kicad:Capacitor_SMD:CP_Elec_6.3x5.9", "EEE-FK1H100P", "Panasonic", row={"src_description": "CAP ALUM 10UF 20% 50V SMD"}) is None


def test_a_part_search_that_names_the_package_confirms_it():
    assert _ask("standard:Diode_SMD:D_SOD-123", "B130LAW-7-F", "Diodes Inc.", row={"src_package": "SOD-123"}) is None
    assert _ask("standard:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "LM358DR", "TI",
                row={"src_package": '8-SOIC (0.154", 3.90mm Width)'}) is None
    assert _ask("standard:Capacitor_SMD:C_0603_1608Metric", "XYZ123", "",
                row={"src_description": "CAP CER 0.1UF 50V X7R 0603"}) is None
    # an MPN several makers list (clones): the listing is not this part's
    assert _ask("standard:Diode_SMD:D_SOD-123", "B130LAW-7-F", "Diodes Inc.", ln={"footprint": "SOD-123"},
                row={"src_package": "SOD-123", "src_several": "yes"})
    # a listing that says nothing about the package confirms nothing
    msg = _ask("standard:Diode_SMD:D_SOD-323", "B130LAW-7-F", "Diodes Inc.", ln={"footprint": "SOD-323"},
               row={"src_description": "DIODE SCHOTTKY 30V 1A"})
    assert msg and "names no package" in msg
    # a pin header's listing names its rows and pitch
    assert _ask("kicad:Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical", "M20-9990246", "Harwin",
                ln={"footprint": "PinHeader_1x02_P2.54mm_Vertical"}, row={"src_description": "CONN HEADER VERT 2POS 2.54MM"}) is None


def test_no_part_number_is_not_held():
    assert _ask("standard:Resistor_SMD:R_0603_1608Metric", "", kind="R") is None
    assert _ask("kicad:Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical", "") is None


def test_the_part_numbers_own_code_confirms_it():
    assert _ask("standard:Resistor_SMD:R_0603_1608Metric", "RC0603FR-0710KL", "Yageo", kind="R") is None
    assert _ask("standard:Capacitor_SMD:C_0402_1005Metric", "GRM155R71C104KA88D", "Murata", kind="C") is None
    assert _ask("standard:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "TPS54331DR", "Texas Instruments") is None
    # the code names another size: not confirmed (the size clash holds it too)
    assert _ask("standard:Resistor_SMD:R_0402_1005Metric", "RC0603FR-0710KL", "Yageo", kind="R", ln={"footprint": "0402"})


def test_kicads_own_pair_or_land_confirms_it():
    assert _ask("kicad:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "NE555D", "TI",
                kicad_pair="Package_SO:SOIC-8_3.9x4.9mm_P1.27mm") is None
    assert _ask("kicad:Connector_JST:JST_PH_S2B-PH-SM4-TB_1x02-1MP_P2.00mm_Horizontal", "S2B-PH-SM4-TB", "JST",
                ln={"footprint": "JST_PH_S2B-PH-SM4-TB_1x02-1MP_P2.00mm_Horizontal"}) is None
    assert _ask("kicad:Connector_JST:JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical", "B4B-PH-K-S", "JST",
                ln={"footprint": "JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical"})          # another part's land
    # the BOM names the land KiCad's symbol for the part carries in its Footprint property
    assert _ask("kicad:Package_QFP:LQFP-48_7x7mm_P0.5mm", "STM32F103C8T6", "ST", ln={"footprint": "LQFP-48_7x7mm_P0.5mm"},
                hint_fp="Package_QFP:LQFP-48_7x7mm_P0.5mm", symbol={"source": "kicad:MCU_ST_STM32F1:STM32F103C8Tx"}) is None
    assert _ask("kicad:Package_QFP:LQFP-48_7x7mm_P0.5mm", "STM32F103C8T6", "ST", ln={"footprint": "LQFP-48_7x7mm_P0.5mm"},
                hint_fp="Package_DFN_QFN:QFN-48-1EP_7x7mm_P0.5mm_EP5.6x5.6mm", symbol={"source": "kicad:MCU_ST_STM32F1:STM32F103C8Tx"})
    assert _ask("standard:Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", "CH340C", "WCH", ln={"footprint": "SOIC-16_3.9x9.9mm_P1.27mm"},
                hint_fp="Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", symbol={"source": "local:mylib:CH340C"}) is None   # the user's library
    st = {"tried": ["kicad: Inductor_SMD:L_Bourns_SRR1260 is named after SRR1260-100M itself (or its series and a "
                    "value code): its maker's own land, no look needed"]}
    assert _ask("kicad:Inductor_SMD:L_Bourns_SRR1260", "SRR1260-100M", "Bourns", **st) is None


def test_other_sources_and_no_part_lines_are_left_alone():
    assert _ask("easyeda:C2040", "RP2040", "Raspberry Pi") is None
    assert _ask("datasheet:lm358.pdf", "LM358", "") is None
    assert _ask("standard:MountingHole:MountingHole_3.2mm_M3", "M3", no_bom_part="mounting hole: no part") is None
    assert L.package_unconfirmed({"footprint": None, "symbol": None}, _item("LM358"), {}, {}, None) is None
