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
    assert msg and "does not name this package" in msg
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


# ---------------------------------------------------------------- independent review 2026-12-06: each case reproduced

def test_review_a_listing_naming_another_or_no_exact_package_does_not_confirm():
    # SS34FA is SOD-123FA: the listing names that, the BOM said SMC; no older check compares them
    msg = _ask("standard:Diode_SMD:D_SMC", "SS34FA", "onsemi", ln={"footprint": "SMC"}, kind="D",
               row={"src_package": "DO-221AC, SMA Flat Leads", "src_package_device": "SOD-123FA",
                    "src_description": "DIODE SCHOTTKY 40V 3A SOD123FA"})
    assert msg and "does not name this package" in msg and "DigiKey" not in msg, msg
    for src, fp, row in (
            ("standard:LED_SMD:LED_0603_1608Metric", "0603", {"src_package": "2-PLCC"}),
            ("standard:Inductor_SMD:L_1210_3225Metric", "1210", {"src_package": "2-SMD"}),
            ("standard:Fuse:Fuse_1812_4532Metric", "1812", {"src_package": "2-SMD, J-Lead"}),
            ("standard:Resistor_SMD:R_0603_1608Metric", "0603", {"src_package": "SOT-23-3"}),
            ("standard:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "SOIC-8", {"src_package": "24-TBGA"}),
            ("standard:Diode_SMD:D_SOD-323", "SOD-323", {"src_description": "RES 10K 0603"})):
        assert _ask(src, "XY1234Z", "Acme", ln={"footprint": fp}, row=row), (src, row)
    # the listing that does name the land built confirms it, in DigiKey's spellings too
    assert _ask("standard:Diode_SMD:D_SMA", "SS14", "onsemi", ln={"footprint": "SMA"}, kind="D",
                row={"src_package": "DO-214AC, SMA"}) is None
    assert _ask("standard:LED_SMD:LED_0603_1608Metric", "XY1234Z", "Acme", ln={"footprint": "0603"}, kind="LED",
                row={"src_package": "0603 (1608 Metric)"}) is None
    assert _ask("standard:Package_TO_SOT_SMD:SOT-23", "XY1234Z", "Acme", ln={"footprint": "SOT-23"},
                row={"src_package": "TO-236-3, SC-59, SOT-23-3"}) is None
    tant = "standard:Capacitor_Tantalum_SMD:CP_EIA-7343-31_Kemet-D"
    assert _ask(tant, "293D107X9010D2TE3", "Vishay", ln={"footprint": "7343"}, kind="CP",
                row={"src_package": "2917 (7343 Metric)"}) is None
    assert _ask(tant, "293D107X9010D2TE3", "Vishay", ln={"footprint": "7343"}, kind="CP",
                row={"src_package": "2312 (6032 Metric)"})


def test_review_an_ordering_code_confirms_only_the_land_it_names():
    # LM358DR: 'D' is SOIC; a SOT-23-8 land is not what the code names
    assert _ask("kicad:Package_TO_SOT_SMD:SOT-23-8", "LM358DR", "Texas Instruments", ln={"footprint": "SOT-23-8"})
    assert _ask("standard:Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm", "LM358DR", "Texas Instruments",
                ln={"footprint": "SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm"})
    assert _ask("standard:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "LM358DR", "Texas Instruments",
                ln={"footprint": "SOIC-8"}) is None


def test_review_size_rules_keep_their_maker_and_kind():
    # another maker's number that fits a size rule only when no maker is asked
    assert _ask("standard:Capacitor_SMD:C_0603_1608Metric", "0603B104K500CT", "Acme Corp", ln={"footprint": "0603"}, kind="C")
    # ... and a line that names no maker at all reads the number by mpn_size's own no-maker rule, as before
    assert _ask("standard:Resistor_SMD:R_0603_1608Metric", "RC0603FR-0710KL", "", ln={"footprint": "0603"}, kind="R") is None
    # NCP1851 is a charger IC, not Murata's NCP18 thermistor series
    assert _ask("standard:Resistor_SMD:R_0603_1608Metric", "NCP1851", "onsemi", ln={"footprint": "0603"}, kind="R")
    assert _ask("standard:Resistor_SMD:R_0603_1608Metric", "NCP18XH103F03RB", "Murata", ln={"footprint": "0603"},
                kind="NTC") is None


def test_review_cells_that_are_no_part_number_are_not_held():
    for mpn, ln in (("Conn_01x04", {"value": "Conn_01x04", "footprint": "PinHeader_1x04_P2.54mm_Vertical"}),
                    ("TestPoint", {"footprint": "TestPoint_Pad_D1.5mm"}), ("RED", {"footprint": "0603"}),
                    ("0603", {"footprint": "0603"}), ("R_0603", {"footprint": "0603"})):
        assert _ask("standard:Resistor_SMD:R_0603_1608Metric", mpn, "", ln=ln) is None, mpn
    assert _ask("standard:Resistor_SMD:R_0603_1608Metric", "RES-0603-3K", "", ln={"footprint": "0603"})   # a house number
    # an IC's number written in Value too is still a part number
    assert _ask("standard:Package_TO_SOT_SMD:SOT-23", "AO3401A", "AOS", ln={"footprint": "SOT-23", "value": "AO3401A"})


def test_review_the_message_says_what_happened():
    dnp = _ask("standard:Diode_SMD:D_SOD-123", "B130LAW-7-F", "Diodes Inc.", ln={"footprint": "SOD-123"},
               row={"status": "dnp", "notes": "marked do-not-populate; not triaged"})
    assert dnp and "do-not-populate" in dnp and "DigiKey" not in dnp, dnp
    several = _ask("standard:Diode_SMD:D_SOD-123", "1N4148W", "", ln={"footprint": "SOD-123"},
                   row={"src_package": "SOD-123", "src_several": "yes"})
    assert several and "several makers" in several and "DigiKey" not in several, several
    missing = _ask("standard:Diode_SMD:D_SOD-123", "B130LAW-7-X", "Diodes Inc.", ln={"footprint": "SOD-123"},
                   row={"notes": "digikey: not found"})
    assert missing and "found no listing" in missing and "add a free" not in missing, missing
    from ecadlib import messages as M
    for note, word in ((dnp, "do-not-populate"), (several, "several makers"), (missing, "no listing")):
        e = M.explain("verify: " + note)
        assert e["code"] == "librarian.package_unconfirmed_searched" and word in e["text"] and "key" not in e["fix"], e
    e = M.explain("verify: " + _ask("standard:Diode_SMD:D_SOD-323", "B130LAW-7-F", "Diodes Inc.", ln={"footprint": "SOD-323"}))
    assert e["code"] == "librarian.package_unconfirmed" and "DigiKey" in e["fix"], e


# ---------------------------------------------------------------- audit 2026-12-21

def test_a_part_number_of_digits_is_a_part_number():
    """BOM-17, P11: 4, 5, 8 or 9 digits were taken for a chip size, so Wuerth's and Molex's numbers were never asked."""
    usb = "kicad:Connector_USB:USB_Micro-B_Molex-105017-0001"
    for mpn in ("473460001", "47346-0001"):
        assert _ask(usb, mpn, "Molex", ln={"footprint": "USB_Micro-B_Molex-105017-0001"}), mpn
    assert _ask("standard:Inductor_SMD:L_0805_2012Metric", "744043100", "Wuerth", ln={"footprint": "0805"}, kind="L")
    assert _ask("standard:Inductor_SMD:L_0805_2012Metric", "744043100", "Wuerth", kind="L",
                ln={"footprint": "0805", "value": "744043100"})                       # written in Value too
    assert _ask("kicad:TestPoint:TestPoint_Pad_D1.5mm", "5019", "Keystone", ln={"footprint": "TestPoint_Pad_D1.5mm"})
    for size in ("0603", "2512", "01005", "1608", "0402_1005Metric", "R_0603", "C0402_1005Metric", "04021005"):
        assert _ask("standard:Resistor_SMD:R_0603_1608Metric", size, "", ln={"footprint": "0603"}, kind="R") is None, size
    assert _ask("standard:Resistor_SMD:R_0603_1608Metric", "4700", "", ln={"footprint": "0603", "value": "4700"}, kind="R") is None
    assert _ask("standard:Resistor_SMD:R_0603_1608Metric", "04021608", "", ln={"footprint": "0603"}, kind="R")
    # the land drawn for that very number, in KiCad's name
    assert _ask("kicad:Battery:BatteryHolder_Keystone_1042_1x18650", "1042", "Keystone",
                ln={"footprint": "BatteryHolder_Keystone_1042_1x18650"}) is None
    assert _ask("kicad:Battery:BatteryHolder_Keystone_1042_1x18650", "1043", "Keystone",
                ln={"footprint": "BatteryHolder_Keystone_1042_1x18650"})
    assert _ask("kicad:Connector_Audio:Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal", "SJ-3523-SMT-TR", "CUI",
                ln={"footprint": "Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal"}) is None


def test_a_listing_confirms_by_its_measurements_and_outline():
    """Right lands a distributor describes in numbers, not in a name the tables know, were held when the BOM named them."""
    x = {"src_package": "4-SMD, No Lead", "src_package_device": "4-SMD (3.2x2.5)"}
    c = "kicad:Crystal:Crystal_SMD_{}mm"
    assert _ask(c.format("3225-4Pin_3.2x2.5"), "ABM8-16.000MHZ-B2-T", "Abracon", ln={"footprint": "3225"}, row=x) is None
    assert _ask(c.format("2520-4Pin_2.5x2.0"), "ABM8-16.000MHZ-B2-T", "Abracon", ln={"footprint": "2520"}, row=x)
    assert _ask(c.format("3215-2Pin_3.2x1.5"), "ABM8-16.000MHZ-B2-T", "Abracon", ln={"footprint": "3215"}, row=x)
    can = {"src_description": "CAP ALUM 10UF 20% 50V SMD",
           "src_dims": 'mounting=Surface Mount | case=Radial, Can - SMD | size=0.248" Dia (6.30mm) | height=0.240" (6.10mm) | '
                       'land=0.260" L x 0.260" W (6.60mm x 6.60mm)'}
    e = "kicad:Capacitor_SMD:CP_Elec_{}"
    assert _ask(e.format("6.3x5.9"), "EEE-FK1H100P", "Panasonic", ln={"footprint": "CP_Elec_6.3x5.9"}, row=can, kind="CP") is None
    assert _ask(e.format("6.3x5.4"), "EEE-FK1H100P", "Panasonic", ln={"footprint": "CP_Elec_6.3x5.4"}, row=can, kind="CP") is None
    assert _ask(e.format("6.3x7.7"), "EEE-FK1H100P", "Panasonic", ln={"footprint": "CP_Elec_6.3x7.7"}, row=can, kind="CP")
    assert _ask(e.format("5x5.9"), "EEE-FK1H100P", "Panasonic", ln={"footprint": "CP_Elec_5x5.9"}, row=can, kind="CP")
    # REL-17: DigiKey's words for SOT-223 name the outline of either KiCad land of it
    for land in ("SOT-223", "SOT-223-3_TabPin2"):
        for row in ({"src_package": "TO-261-4, TO-261AA", "src_package_device": "SOT-223"}, {"src_package": "TO-261-4, TO-261AA"}):
            assert _ask("standard:Package_TO_SOT_SMD:" + land, "LD1117S33TR", "ST", ln={"footprint": "SOT-223"}, row=row) is None
        assert _ask("standard:Package_TO_SOT_SMD:" + land, "LD1117S33TR", "ST", ln={"footprint": "SOT-223"},
                    row={"src_package": "TO-261-5, TO-261AB", "src_package_device": "SOT-223-5"})
        assert _ask("standard:Package_TO_SOT_SMD:" + land, "LD1117S33TR", "ST", ln={"footprint": "SOT-223"},
                    row={"src_package": "TO-236-3, SC-59, SOT-23-3"})


def test_a_package_code_does_not_say_how_many_leads():
    """TI's D is every narrow SOIC: on a SOIC-16 land it confirmed an 8-lead part against its own listing."""
    eight = {"src_package": '8-SOIC (0.154", 3.90mm Width)', "src_package_device": "8-SOIC"}
    ti = "Texas Instruments"
    assert _ask("standard:Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", "TPS54331DR", ti, ln={"footprint": "SOIC-16"}, row=eight)
    assert _ask("standard:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "TPS54331DR", ti, ln={"footprint": "SOIC-8"}, row=eight) is None
    assert _ask("standard:Package_SO:SOIC-8_5.3x5.3mm_P1.27mm", "TPS54331DR", ti, ln={"footprint": "SOIC-8"}, row=eight)
    # a description's '8SOIC' says no width: it does not confirm the 5.3 mm body (its measurements may)
    said = {"src_description": "IC REG BUCK BOOST ADJ 1.5A 8SOIC"}
    wide = dict(said, src_dims='mounting=Surface Mount | case=8-SOIC (0.209", 5.30mm Width)')
    thin = dict(said, src_dims='mounting=Surface Mount | case=8-SOIC (0.154", 3.90mm Width)')
    ask = lambda land, row: _ask("standard:Package_SO:" + land, "MC33063ADR2G", "onsemi", ln={"footprint": "SOIC-8"}, row=row)
    assert ask("SOIC-8_5.3x5.3mm_P1.27mm", said) and ask("SOIC-8_5.3x5.3mm_P1.27mm", thin)
    assert ask("SOIC-8_5.3x5.3mm_P1.27mm", wide) is None and ask("SOIC-8_3.9x4.9mm_P1.27mm", said) is None
