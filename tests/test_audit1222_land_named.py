"""A parts list that names the footprint a part is built on never makes that part worse than a list that names none.
Audit 2026-12-22: with KiCad's own footprint names in the BOM's footprint column 78 of 749 released parts of the
1,000-part list were held, because the checks that confirm a part could not read 'Package_DIP:DIP-28_W7.62mm' in it.
Run:  python3 -m tests.test_audit1222_land_named"""
from unittest import mock

from ecadlib import librarian as L, stdparts as SP
from tests import test_librarian as TL
from tests.fixtures_lite import lite
from tests.test_audit1221_package_checks import _diode_run
from tests.test_name_match_autocheck import SOT23, SOT23_LAND, _variant
from tests.test_set2_fixes import _agrees

QFN24 = "Texas_RTW_WQFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm"
CELLS = {   # a KiCad land: (footprint cells that name it, however little they say, cells that do not)
    "SOT-23": (("Package_TO_SOT_SMD:SOT-23", "SOT-23", "SOT23", "SOT23-3", "SOT-23-3", "SOT-23_Handsoldering"),
               ("SOT-23-5", "SOT-23-6", "SOT-323", "Package_TO_SOT_SMD:SOT-323_SC-70", "SC-59", "TSOT-23", "NPN", "MYLIB_U1", "")),
    "SSOP-20_3.9x8.7mm_P0.635mm": (("Package_SO:SSOP-20_3.9x8.7mm_P0.635mm", "SSOP-20", "20-SSOP", "QSOP-20"),
                                   ("TSSOP-20", "SSOP-20_5.3x7.2mm_P0.65mm", "SSOP-24", "U1_FT231")),
    "DIP-28_W7.62mm": (("Package_DIP:DIP-28_W7.62mm", "DIP-28", "PDIP-28", "28-DIP"),
                       ("DIP-28_W15.24mm", "Package_DIP:DIP-28_W15.24mm", "DIP-20", "SOIC-28")),
    QFN24: (("Package_DFN_QFN:" + QFN24, QFN24 + "_ThermalVias", "QFN-24", "WQFN-24"),
            ("QFN-32", "QFN-24_5x5mm", "QFN-24-1EP_4x4mm_P0.4mm_EP2.7x2.7mm")),
    "SOIC-8_3.9x4.9mm_P1.27mm": (("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "SOIC-8", "8-SOIC", "SOIC127P600X175-8N"),
                                 ("SOIC-8_5.3x5.3mm_P1.27mm", '8-SOIC (0.209", 5.30mm Width)', "SOIC-14", "TSSOP-8", "SOIC-16W",
                                  "SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm")),
    # a cell that names another body of the same family and count: the KiCad symbol's land was built and released (review 5)
    "SOIC-16_3.9x9.9mm_P1.27mm": (("SOIC-16", "SOP-16", "SOIC-16 Narrow", "SOIC-16N"),
                                  ("SOIC-16W", "SOP-16W", "SO16W", "SOICW-16", "16-SOICW", "SOIC-16 (Wide)", "SOIC-16_WB")),
    "SOIC-16W_7.5x10.3mm_P1.27mm": (("SOIC-16W", "SOICW-16", "SOIC-16 (Wide)", "SOIC-16"), ("SOIC-16 Narrow", "SOIC-16_NB")),
    "SO-20_5.3x12.6mm_P1.27mm": (("SOIC-20", "SO-20"), ("SOIC-20W",)),
    "SOIC-8_5.3x5.3mm_P1.27mm": (("SOIC-8W", "SOIC-8", "SOP-8_208mil"), ("SOIC-8N", "SOP-8_150mil")),
    "SSOP-20_5.3x7.2mm_P0.65mm": (("SSOP-20", "20-SSOP"), ("QSOP-20", "TSSOP-20")),
    "TSSOP-8_4.4x3mm_P0.65mm": (("TSSOP-8", "8-TSSOP"), ("MSOP-8", "VSSOP-8", "SSOP-8")),
    "TSSOP-10_3x3mm_P0.5mm": (("TSSOP-10", "MSOP-10", "VSSOP-10"), ("SSOP-10",)),
    "VQFN-28-1EP_4x4mm_P0.45mm_EP2.4x2.4mm": (("QFN-28", "QFN-28_4x4mm_P0.45mm"), ("QFN-28_4x4mm_P0.4mm", "QFN-28_4x4mm_P0.5mm")),
    "D_SMA": (("Diode_SMD:D_SMA", "SMA", "DO-214AC"), ("D_SMB", "SMB", "D_SMC", "SMC", "DO-214AB")),
}


def test_a_footprint_cell_is_read_against_the_land_built():
    for land, (same, other) in CELLS.items():
        for ref in (land, "Lib:" + land):
            assert [c for c in same if not L.cell_names_land(c, ref)] == [], ref
            assert [c for c in other if L.cell_names_land(c, ref)] == [], ref


def test_an_exposed_pad_the_cell_names_is_the_lands_own():
    land = "SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm"
    assert L.cell_names_land(land, land) and not L.cell_names_land("SOIC-8", land)       # a plain SOIC-8 has no pad
    assert not L.cell_names_land("SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.1mm", land)
    assert L.cell_names_land("QFN-24", QFN24) and not L.cell_names_land(QFN24.replace("EP2.7x2.7", "EP2.1x2.1"), QFN24)


def test_kicads_name_in_the_footprint_column_keeps_the_ordering_code_rule():
    fet = [("1", "G"), ("2", "S"), ("3", "D")]
    for cell in ("", "SOT-23", SOT23_LAND, "SOT-23-3", "SOT23"):
        ok, tried, _ = _variant("BSS138-7-F", "Transistor_FET:BSS138", fet, SOT23_LAND, SOT23, bom_fp=cell)
        assert ok, (cell, tried)
        assert _agrees(SOT23, bom_fp=cell), cell
    for cell in ("Package_TO_SOT_SMD:SOT-323_SC-70", "SOT-23-5", "SC-70", "SOT-223"):
        ok, tried, _ = _variant("BSS138-7-F", "Transistor_FET:BSS138", fet, SOT23_LAND, SOT23, bom_fp=cell)
        assert not ok and "is not known to be its land SOT-23" in tried[-1], (cell, tried)
        assert not _agrees(SOT23, bom_fp=cell), cell


@lite
def test_a_diode_whose_bom_and_listing_name_the_same_case_is_built_on_it(tmp_path):
    smc = {"src_mpn": "SS34", "src_package": "DO-214AB, SMC", "src_package_from": "digikey", "src_manufacturer": "onsemi"}
    for i, (cell, listed, ready) in enumerate((("", smc, True), ("Diode_SMD:D_SMC", smc, True), ("D_SMC", smc, True), ("SMC", smc, True),
                                               ("Diode_SMD:D_SMC", {}, False), ("Diode_SMD:D_SMA", smc, False))):
        it = _diode_run(tmp_path / str(i), "onsemi", cell, listed)
        assert (it["status"] == "ready") is ready, (cell, listed, it["source"], it["hold_reasons"])
        assert not ready or it["source"]["footprint"] == "kicad:Diode_SMD:D_SMC", (cell, it["source"])


@lite
def test_an_led_on_a_land_of_four_pads_gets_no_two_pin_symbol(tmp_path):
    land = "LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm"
    sym = TL.ksym("WS2812B", ["1", "2", "3", "4"], "D", f"LED_SMD:{land}", "https://maker.example/ws2812b.pdf", "RGB LED with driver")
    with mock.patch.dict(TL.FOOTS, {f"LED_SMD:{land}": SP.build("SO-4_4.4x3.9mm_P2.54mm")[0].replace("SO-4_4.4x3.9mm_P2.54mm", land)}):
        http = TL.FakeHTTP({}, {"LED:WS2812B": sym})
    for i, cell in enumerate(("", land, f"LED_SMD:{land}")):
        (tmp_path / str(i)).mkdir()
        items, _ = TL.run(tmp_path / str(i), http=http, sources=["kicad", "standard"], bom="Designator,Qty,Value,Footprint,Manufacturer,"
                          f"Mfr. Part #,Description\nLED29,1,,{cell},Worldsemi,WS2812B,\n")
        it = next(iter(items.values()))
        assert it["source"]["symbol"] == "kicad:LED:WS2812B" and it["source"]["footprint"] == f"kicad:LED_SMD:{land}", (cell, it["source"])
    items, _ = TL.run(tmp_path, http=http, sources=["kicad", "standard"],
                      bom="Designator,Qty,Value,Footprint,Description\nD1,1,RED,LED_SMD:LED_0603_1608Metric,LED red 0603\n")
    assert next(iter(items.values()))["source"]["symbol"] == "kicad:Device:LED"          # two pads: the LED symbol


def test_a_cell_that_names_another_mounting_or_body_does_not_name_the_land():
    """A real list's LM1117T-3.3 on EasyEDA's standing 'TO-220-3_L10.0-W4.5-P2.54-L' was released on KiCad's
    TO-220-3_Horizontal_TabDown, a lying part with its own screw hole (second reader, 2026-12-22)."""
    lying, standing = "TO-220-3_Horizontal_TabDown", "TO-220-3_Vertical"
    for cell, land in (
            ("TO-220-3_L10.0-W4.5-P2.54-L", lying), ("TO-220-3 Vertical", lying), ("TO-220 standing", lying), ("TO-220", lying),
            ("TO-220-3 TabUp", lying), ("TO-220-3_Horizontal_TabUp", lying),
            ("TO-220 horizontal", standing), ("TO220_HORIZ", standing), ("TO-220-3 lying, screwed to PCB", standing),
            ("TO-126 horizontal", "TO-126-3_Vertical"), ("TO-92 horizontal", "TO-92_Inline"),
            ("DO-35 vertical", "D_DO-35_SOD27_P7.62mm_Horizontal"), ("DO-41 vertical", "D_DO-41_SOD81_P10.16mm_Horizontal"),
            ("DIP-4 SMD", "DIP-4_W7.62mm"), ("DIP-4 gull wing", "DIP-4_W7.62mm"),
            ("LGA-8 3x3mm", "Bosch_LGA-8_2.5x2.5mm_P0.65mm_ClockwisePinNumbering"), ("TSSOP-8 (173 mil)", "MSOP-8_3x3mm_P0.65mm")):
        assert not L.cell_names_land(cell, land), (cell, land)
    for cell, land in (
            ("TO-220-3_L10.0-W4.5-P2.54-L", standing), ("TO-220-3", standing), ("TO-220 (vertical)", standing),
            ("TO-220-3 horizontal, tab down", lying), ("TO-92", "TO-92_Inline"), ("TO-92-3_L4.8-W3.7-P2.54-L", "TO-92_Inline"),
            ("DO-41", "D_DO-41_SOD81_P10.16mm_Horizontal"), ("DIP-4", "DIP-4_W7.62mm"),
            ("LGA-16_L4.5-W3.0-P0.50-BL", "Bosch_LGA-16_4.5x3mm_P0.5mm_LayoutBorder7x1y_ClockwisePinNumbering"),
            ("SOT-23-3_L2.9-W1.6-P1.90-LS2.8-BR", "SOT-23"), ("SOIC-18", "SOIC-18W_7.5x11.6mm_P1.27mm"),
            ("Package_SO:MSOP-12_3x4mm_P0.65mm", "MSOP-12_3x4.039mm_P0.65mm"), ("28 SSOP", "SSOP-28_5.3x10.2mm_P0.65mm")):
        assert L.cell_names_land(cell, land), (cell, land)


def test_a_power_package_of_the_so8_outline_is_no_soic8():
    """'PowerPAK SO-8' is a drain pad under the body with four flat leads: the SOIC-8 land has neither."""
    from ecadlib.altium_export import lands_differ
    soic = "SOIC-8_3.9x4.9mm_P1.27mm"
    for cell in ("PowerPAK SO-8", "PowerPAK_SO-8_Single", "SO-8 PowerPAK", "PowerPAK SO8", "Power SO8", "Power-SO8", "SO-8 Power",
                 "SO8-FL", "SO-8FL", "Flat lead SO-8", "TSON SO8", "LFPAK SO-8", "SuperSO8", "8-PowerSOIC"):
        assert not L.cell_names_land(cell, soic) and lands_differ(cell, soic) and lands_differ(soic, cell), cell
    for cell, land in (("PowerPAK SO-8 Dual", "PowerPAK_SO-8_Single"), ("PowerPAK SO-8", "PowerPAK_SO-8_Dual")):
        assert not L.cell_names_land(cell, land), (cell, land)
    for cell, land in (("SO-8", soic), ("SOIC8", soic), ("PowerPAK SO-8", "PowerPAK_SO-8_Single"), ("PowerDI-123", "D_PowerDI-123"),
                       ("HTSSOP-20 PowerPAD", "HTSSOP-20-1EP_4.4x6.5mm_P0.65mm_EP3.4x6.5mm"),
                       ("8-VSON (3.3x3.3)", "VSON-8_3.3x3.3mm_P0.65mm_NexFET")):
        assert L.cell_names_land(cell, land), (cell, land)
