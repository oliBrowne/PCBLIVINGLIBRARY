"""Built-wrong parts found by checking 521 ready parts of real open-source BOMs against their makers' packages
(2026-12-06): the BOM's own description contradicted the land its Footprint column named, or the land was another
maker's series. Each is now held. The BOMs here are written for the test. Plain functions, no pytest needed:
python3 -m tests.run_all test_land_clash_1206"""
from ecadlib import librarian as L


def _clash(built, description="", value="", mpn="", cat="Inductors"):
    st = {"footprint": {"source": built}}
    item = {"folder": f"Components/{cat}", "parameters": [{"name": "Manufacturer Part Number", "value": mpn}]}
    return L.land_text_clash(st, item, {"description": description, "value": value})


def test_pitch_in_the_description_against_the_lands_pitch():
    land = "kicad:TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal"
    got = _clash(land, "2-Pin 5.08mm Pitch Screw Terminal Block", mpn="1715721", cat="Connectors")
    assert got and "5.08" in got and "5.00" in got, got
    assert _clash(land, "2-Pin 5.0mm Pitch Screw Terminal Block", cat="Connectors") is None
    assert _clash(land, "Screw terminal, pitch: 5 mm", cat="Connectors") is None
    assert _clash(land, "Screw terminal 2 pin, 5.08 mm long wire", cat="Connectors") is None      # no pitch said
    hdr = "kicad:Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"
    assert _clash(hdr, "Header 4 pos 2.54mm pitch", cat="Connectors") is None
    assert _clash(hdr, "Header 4 pos 2.00mm pitch", cat="Connectors")
    assert _clash(hdr, "Header 4 pos, 0.1in pitch", cat="Connectors") is None                      # inches: not read
    assert _clash("easyeda:C12345", "Header 2.00mm pitch", cat="Connectors") is None               # names no land


def _cell(built, footprint, **line):
    st = {"footprint": {"source": built}}
    item = {"folder": "Components/Transistors", "parameters": [{"name": "Manufacturer Part Number", "value": "BC337"}]}
    return L.land_text_clash(st, item, dict(line, footprint=footprint))


def test_the_pitch_in_the_name_of_the_bom_s_footprint_against_the_land():
    """audit 2026-12-22: a BC337 whose footprint was called TO-92-3_L4.8-W3.7-P2.54-R (leads formed to 2.54 mm) was released
    with the holes of the straight TO-92, 1.27 mm apart, under the BOM's own footprint name."""
    straight = "kicad:Package_TO_SOT_THT:TO-92_Inline"
    got = _cell(straight, "easyeda2kicad:TO-92-3_L4.8-W3.7-P2.54-R")
    assert got and "TO-92_Inline (1.27 mm pitch)" in got and "says 2.54 mm pitch" in got, got
    assert _cell("standard:Package_TO_SOT_THT:TO-92_Inline", "TO-92-3_L4.8-W3.7-P2.54-R")
    assert _cell("kicad:Package_DIP:DIP-8_W7.62mm", "SDIP-8_L9.8-W6.6-P1.78-LS7.6-BL")
    assert _cell("kicad:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "SO-8_L4.9-W3.9-P0.65-LS6.0-BL")
    assert _cell("kicad:Package_QFP:LQFP-48_7x7mm_P0.5mm", "LQFP-48_L7.0-W7.0-P0.40-LS9.0-BL")
    assert _cell("kicad:Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical", "PinHeader_1x04_P2.00mm_Vertical")
    assert _cell(straight, "Q_TO92", other_cells="Package: TO-92-3_L4.8-W3.7-P2.54-R")         # another column's


def test_a_footprint_name_s_pitch_that_is_the_land_s_own_holds_nothing():
    """a package goes by the spacing of its leads or of the two on one side (SOT-23: 0.95 or 1.9), a DPAK by that of the
    leads beside the one cut off; names round it (5.46 for a TO-247's 5.45)."""
    for land, cells in (
            ("Package_TO_SOT_THT:TO-92_Inline", ("TO-92-3_L4.9-W3.7-P1.27-L", "TO-92", "TO-92_Inline")),
            ("Package_TO_SOT_SMD:SOT-23", ("SOT-23-3_L2.9-W1.3-P1.90-LS2.4-BR", "SOT-23-3_L2.9-W1.3-P0.95-LS2.4-BR", "SOT-23_P0_95")),
            ("Package_TO_SOT_SMD:SOT-23-5", ("SOT-23-5_L3.0-W1.7-P0.95-LS2.8-BL",)),
            ("Package_TO_SOT_SMD:SOT-89-3", ("SOT-89-3_L4.5-W2.5-P1.50-LS4.2-BR",)),
            ("Package_TO_SOT_SMD:SOT-223-3_TabPin2", ("SOT-223-3_L6.5-W3.4-P2.30-LS7.0-BR",)),
            ("Package_TO_SOT_SMD:SOT-883", ("SOT-883_L1.0-W0.6-P0.35-BR",)),
            ("Package_TO_SOT_SMD:TO-252-2", ("TO-252-2_L6.6-W6.1-P4.57-LS9.9-BR", "DPAK-3_L6.5-W6.1-P2.28-LS9.9-BR")),
            ("Package_TO_SOT_SMD:TO-252-3_TabPin2", ("TO-252-3_L6.5-W5.8-P4.57-LS9.9-BR", "TO-252-3_P2.29")),
            ("Package_TO_SOT_SMD:TO-263-5_TabPin3", ("TO-263-5_L10.2-W8.9-P1.70-TL",)),
            ("Package_TO_SOT_THT:TO-247-3_Vertical", ("TO-247AC-3_L15.9-W5.0-P5.46-L",)),
            ("Package_DIP:DIP-8_W7.62mm", ("DIP-8_L9.8-W6.6-P2.54-LS7.6-BL", "DIP-8")),
            ("Package_SO:QSOP-28_3.9x9.9mm_P0.635mm", ("QSOP-28_L9.9-W3.9-P0.64-LS6.0-BL",)),
            ("Package_SO:Toshiba_SOIC-4-6_4.4x3.6mm_P1.27mm", ("Toshiba_SOIC-4-6_4.4x3.6mm_P1.27mm",)),     # (no pads 2 and 5)
            ("LED_SMD:LED_0603_1608Metric", ("LED0603_P1.60",)),                # (two pads: not a row of leads)
            ("Button_Switch_SMD:SW_SPST_TL3342", ("SW-SMD_4P-L5.1-W5.1-P3.70-LS6.5-TL",))):       # (no standard package)
        for cell in cells:
            assert _cell(f"kicad:{land}", cell) is None, (land, cell, _cell(f"kicad:{land}", cell))
    assert _cell("local:Mine:TO-92_Inline", "TO-92-3_L4.8-W3.7-P2.54-R") is None          # (own pads: own_land_clash reads them)
    assert _cell("easyeda:C328602", "TO-92-3_L4.8-W3.7-P2.54-R") is None                  # (EasyEDA's own land has that name)


def test_body_size_in_the_description_against_a_chip_or_sized_land():
    got = _clash("kicad:Inductor_SMD:L_0402_1005Metric", "1.8A 110mΩ 4.7uH ±20% SMD,4.5x4.1mm Power Inductors ROHS",
                 mpn="IHLP1616BZER4R7M5A")
    assert got and "4.5x4.1" in got and "0402" in got, got
    assert _clash("kicad:Inductor_SMD:L_0402_1005Metric", "Inductor 4.7uH 1.0x0.5mm") is None
    assert _clash("kicad:Resistor_SMD:R_1206_3216Metric", "RES 10k 3.2 x 1.6 mm", cat="Resistors") is None
    assert _clash("kicad:Resistor_SMD:R_1206_3216Metric", "RES 10k 1.6x3.2mm", cat="Resistors") is None   # either order
    assert _clash("kicad:Inductor_SMD:L_10.4x10.4_H4.8", "Shielded inductor 10.4x10.4mm") is None
    assert _clash("kicad:Inductor_SMD:L_10.4x10.4_H4.8", "Shielded inductor 8.4x7.9x7.2mm")
    assert _clash("kicad:Inductor_SMD:L_10.4x10.4_H4.8", "Shielded inductor 10x10mm") is None       # rounded: fits
    assert _clash("kicad:Inductor_SMD:L_0603_1608Metric", "4.5x4.1mm or 1.6x0.8mm") is None        # one of them fits


def test_a_correct_part_is_not_held_by_a_size_or_pitch_that_means_something_else():
    for land, text, cat in (
            ("kicad:Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "JST PH 2.0mm pitch for 24AWG, cable 1.5x3.0mm", "Connectors"),
            ("kicad:Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical", "JST XH 4P 2.5mm pitch 12.4x5.75mm", "Connectors"),
            ("kicad:Battery:BatteryHolder_Keystone_1058_1x2032", "CR2032 holder 28x16mm", "Misc"),
            ("kicad:Resistor_SMD:R_Array_Convex_4x0603", "RES ARRAY 4x0603 3.2x1.6mm", "Resistors"),
            ("kicad:Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", "0.7x3.2x2.5mm", "Crystals"),
            ("kicad:Capacitor_SMD:CP_Elec_8x10", "8.3x8.3x10.5mm", "Capacitors"),
            ("kicad:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "6.0x4.9mm", "ICs"),
            ("kicad:Package_QFP:LQFP-48_7x7mm_P0.5mm", "9x9mm", "ICs"),
            ("kicad:Package_DFN_QFN:QFN-32-1EP_5x5mm_P0.5mm_EP3.45x3.45mm", "MCU, 3.45x3.45mm pad", "ICs"),
            ("kicad:Capacitor_SMD:C_3640_9110Metric", "CAP 9.1x10mm", "Capacitors"),
            ("kicad:Resistor_SMD:R_0603_1608Metric", "RES 10k, pad 0.9x0.8mm", "Resistors"),
            ("kicad:Resistor_SMD:R_1206_3216Metric", "RES 0.55x3.2x1.6mm", "Resistors"),
            ("kicad:TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal", "Terminal block 5,0mm pitch", "Connectors"),
            ("kicad:Capacitor_THT:CP_Radial_D10.0mm_P2.50mm_P5.00mm", "Electrolytic 5mm pitch", "Capacitors"),
            ("kicad:Connector_IDC:IDC-Header_2x05_P2.54mm_Vertical", "IDC 2x5 for 1.27mm pitch ribbon cable", "Connectors"),
            ("kicad:Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical", "Header 2.5mm pitch", "Connectors")):
        assert _clash(land, text, cat=cat) is None, (land, text, _clash(land, text, cat=cat))
    for land, mpn in (("kicad:Inductor_SMD:L_Panasonic_PCC-M0530M", "ETQP5M4R7YFM"), ("kicad:Inductor_SMD:L_Murata_DEM3512C", "1239AS-H-4R7M=P2"),
                      ("kicad:Inductor_SMD:L_Wuerth_PMCI-201610", "74479887210A"), ("kicad:Inductor_SMD:L_Coilcraft_XxL4020", "XAL4020-222MEC"),
                      ("kicad:Inductor_SMD:L_Murata_LQH2MCNxxxx02", "LQH2MCN4R7M02L"), ("kicad:Inductor_SMD:L_TDK_VLS6045EX_VLS6045AF", "VLS6045EX-4R7M")):
        assert _clash(land, mpn=mpn) is None, (land, mpn, _clash(land, mpn=mpn))
    assert _clash("kicad:Inductor_SMD:L_Taiyo-Yuden_NR-60xx", mpn="MSS7341-502NLD", cat="Inductors/Power")   # a sub-folder


def test_another_makers_series_land_for_an_inductor_part_number():
    got = _clash("kicad:Inductor_SMD:L_Taiyo-Yuden_NR-60xx_HandSoldering", mpn="MSS7341-502NLD")
    assert got and "MSS7341-502NLD" in got and "NR" in got, got
    assert _clash("kicad:Inductor_SMD:L_Taiyo-Yuden_NR-60xx", mpn="NR6045T100M") is None
    assert _clash("kicad:Inductor_SMD:L_Sunlord_SWPA4030S", mpn="SWPA4030S100MT") is None
    assert _clash("kicad:Inductor_SMD:L_Changjiang_FNR3015S", mpn="SWPA3015S2R2MT")
    assert _clash("kicad:Inductor_SMD:L_Vishay_IHLP-1616", mpn="IHLP1616BZER4R7M5A") is None
    assert _clash("kicad:Inductor_SMD:L_Wuerth_HCI-1030", mpn="7443251000") is None     # a numeric order code: not judged
    assert _clash("kicad:Inductor_SMD:L_Bourns-SRN4018", mpn="SRN4018-100M") is None
    assert _clash("kicad:Inductor_SMD:L_Bourns_SRP1038C_10.0x10.0mm", mpn="PA4342.472NLT")
    assert _clash("kicad:Inductor_SMD:L_0603_1608Metric", mpn="MSS7341-502NLD") is None  # no maker in the land's name
    assert _clash("kicad:Inductor_SMD:L_12x12mm_H8mm", mpn="HC9-6R8-R") is None          # nor here: not judged
    assert _clash("kicad:Inductor_SMD:L_Taiyo-Yuden_NR-60xx", mpn="") is None            # no part number: as the BOM says
