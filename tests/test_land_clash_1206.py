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
    assert _clash("kicad:Package_DFN_QFN:QFN-32-1EP_5x5mm_P0.5mm_EP3.45x3.45mm", "MCU QFN 5x5mm", cat="ICs") is None
    assert _clash("kicad:Package_DFN_QFN:QFN-32-1EP_5x5mm_P0.5mm_EP3.45x3.45mm", "MCU QFN 4x4mm", cat="ICs")
    assert _clash("kicad:Package_DFN_QFN:QFN-32-1EP_5x5mm_P0.5mm_EP3.45x3.45mm", "MCU, 3.45x3.45mm pad", cat="ICs") is None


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
