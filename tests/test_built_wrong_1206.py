"""Planted-error hunt 2026-12-06: a part search that lists a part with another package of its family (an MSOP-8 or
TSSOP listing on a SOIC 'D' part, SC-70-5 on a SOT-23-5 'DDC' part) built that land with nothing to say otherwise.
Two second sources now stop it: the maker's own ordering code (mpn_decode.ic_package, Rohm's chip size code) and, for a
part whose datasheet was read, the read's pin count, pitch and lead span (librarian.read_land_clash).
Plain functions, no pytest needed: python3 -m tests.run_all test_built_wrong_1206"""
from ecadlib import librarian as L, mpn_decode as MD


def _st(fp_source):
    return {"footprint": {"source": fp_source}}


def _item(mpn="", maker=""):
    pars = [{"name": "Manufacturer Part Number", "value": mpn}]
    if maker:
        pars.append({"name": "Manufacturer", "value": maker})
    return {"parameters": pars, "folder": "", "description": ""}


def _pkg(fp_source, mpn, maker, src_package, description=""):
    return L.package_clash(_st(fp_source), _item(mpn), {"manufacturer": maker, "mpn": mpn},
                           {"src_package": src_package, "src_description": description}, None)


# ------------------------------------------------------------------ the maker's ordering code

def test_ti_package_designators():
    assert MD.ic_package("TPS54331DR", "Texas Instruments", 8)[1] == "D"
    assert "SOIC" in MD.ic_package("LMV358IDR", "TI", 8)[0]
    assert MD.ic_package("OPA333AIDBVR", "Texas Instruments", 5) == ("SC-74A, SOT-753", "DBV")
    assert MD.ic_package("TLV70033DDCR", "Texas Instruments", 5)[0] == "SOT-23-5 Thin, TSOT-23-5"
    assert "TSSOP" in MD.ic_package("TPS2113APWR", "Texas Instruments", 8)[0]
    assert "MSOP" in MD.ic_package("ADS1115IDGSR", "Texas Instruments", 10)[0]
    assert "SOIC" in MD.ic_package("SN74HC595DR", "Texas Instruments", 16)[0]


def test_unmapped_or_foreign_codes_read_as_nothing():
    assert MD.ic_package("INA219AIDCNR", "Texas Instruments", 8) is None      # DCN (SOT-23-8), never 'N' = PDIP
    assert MD.ic_package("TPS61023DRLR", "Texas Instruments", 6) is None      # DRL: not in the table
    assert MD.ic_package("LM358DR", "STMicroelectronics", 8) is None          # TI's table is TI's only
    assert MD.ic_package("TPS54331DR", "", 8) is None
    assert MD.ic_package("TPS54331DR", "Texas Instruments", None) is None
    assert MD.ic_package("DBVR", "Texas Instruments", 5) is None              # no part number before the code


def test_microchip_nexperia_onsemi_codes():
    assert "SOIC" in MD.ic_package("MCP3008-I/SL", "Microchip Technology", 16)[0]
    assert "SOIC" in MD.ic_package("MCP4131-103E/SN", "Microchip", 8)[0]
    assert MD.ic_package("MCP73831T-2ACI/OT", "Microchip", 5)[0] == "SC-74A, SOT-753"
    assert "SSOP" in MD.ic_package("PIC16F18446-I/SS", "Microchip", 20)[0]
    assert "SOIC" in MD.ic_package("74HC4051D,653", "Nexperia", 16)[0]
    assert "TSSOP" in MD.ic_package("74HC595PW,118", "NXP Semiconductors", 16)[0]
    assert "SOIC" in MD.ic_package("MC33063ADR2G", "onsemi", 8)[0]
    assert "TSSOP" in MD.ic_package("LM339DTBR2G", "ON Semiconductor", 14)[0]


def test_rohm_chip_resistor_size_code():
    d = MD.decode("MCR03EZPFX2201")
    assert (d["kind"], d["size"], d["value"]) == ("R", "0603", 2200)
    assert MD.decode("MCR10EZPJ103")["size"] == "0805"
    assert MD.decode("ESR18EZPF1001")["size"] == "1206"


def test_part_search_package_against_the_ordering_code_holds():
    # LM339DR is a 'D' (SOIC) part: a 14-TSSOP listing built TSSOP-14 with no hold
    msg = _pkg("standard:Package_SO:TSSOP-14_4.4x5mm_P0.65mm", "LM339DR", "Texas Instruments",
               '14-TSSOP (0.173", 4.40mm Width)', "IC COMPARATOR 4CH 14-TSSOP")
    assert msg and "package code 'D'" in msg
    assert _pkg("standard:Package_SO:TSSOP-16_4.4x5mm_P0.65mm", "MCP3008-I/SL", "Microchip Technology",
                '16-TSSOP (0.173", 4.40mm Width)')
    assert _pkg("standard:Package_SO:TSSOP-16_4.4x5mm_P0.65mm", "74HC4051D,653", "Nexperia",
                '16-TSSOP (0.173", 4.40mm Width)')
    assert _pkg("standard:Package_SO:MSOP-8_3x3mm_P0.65mm", "TPS54331DR", "Texas Instruments",
                '8-TSSOP, 8-MSOP (0.118", 3.00mm Width)')
    # TLV70033DDCR is SOT-23-5 thin: an SC-70-5 listing
    assert _pkg("standard:Package_TO_SOT_SMD:SOT-353_SC-70-5", "TLV70033DDCR", "Texas Instruments",
                "5-TSSOP, SC-70-5, SOT-353", "IC REG LINEAR 3.3V 200MA SOT23")


def test_ordering_code_agreeing_with_the_land_does_not_hold():
    for fp, mpn, maker, pkg in (
            ("standard:Package_SO:SOIC-14_3.9x8.7mm_P1.27mm", "LM339DR", "Texas Instruments", '14-SOIC (0.154", 3.90mm Width)'),
            ("kicad:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "NE555DR", "Texas Instruments", '8-SOIC (0.154", 3.90mm Width)'),
            ("standard:Package_TO_SOT_SMD:SOT-23-5", "OPA333AIDBVR", "Texas Instruments", "SC-74A, SOT-753"),
            ("standard:Package_TO_SOT_SMD:SOT-23-5", "TLV70033DDCR", "Texas Instruments", "SOT-23-5 Thin, TSOT-23-5"),
            ("standard:Package_TO_SOT_SMD:TSOT-23-6", "TPS562201DDCR", "Texas Instruments", "SOT-23-6 Thin, TSOT-23-6"),
            ("standard:Package_SO:TSSOP-8_4.4x3mm_P0.65mm", "TPS2113APWR", "Texas Instruments", '8-TSSOP (0.173", 4.40mm Width)'),
            ("kicad:Package_SO:MSOP-10_3x3mm_P0.5mm", "ADS1115IDGSR", "Texas Instruments", '10-TFSOP, 10-MSOP (0.118", 3.00mm Width)'),
            ("standard:Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", "MCP3008-I/SL", "Microchip Technology", '16-SOIC (0.154", 3.90mm Width)'),
            ("standard:Package_TO_SOT_SMD:SOT-23-5", "MCP73831T-2ACI/OT", "Microchip Technology", "SC-74A, SOT-753"),
            ("kicad:Package_SO:SSOP-20_5.3x7.2mm_P0.65mm", "PIC16F18446-I/SS", "Microchip Technology", '20-SSOP (0.209", 5.30mm Width)')):
        assert not _pkg(fp, mpn, maker, pkg), (mpn, _pkg(fp, mpn, maker, pkg))


def test_built_pins_from_land_names():
    assert L._built_pins("SOIC-8_3.9x4.9mm_P1.27mm") == 8
    assert L._built_pins("SOT-353_SC-70-5") == 5
    assert L._built_pins("SOT-23") == 3
    assert L._built_pins("TSOT-23-6") == 6
    assert L._built_pins("D_SOD-123") is None


# ------------------------------------------------------------------ the datasheet read against the land built

def _mod(pads):
    return "(footprint \"X\" " + " ".join(f'(pad "{n}" smd roundrect (at {x} {y}) (size {w} {h}) (layers "F.Cu"))'
                                       for n, x, y, w, h in pads) + ")"


def _gull(n, pitch, c, w=1.5, h=0.6):
    half = n // 2
    ys = [(i - (half - 1) / 2) * pitch for i in range(half)]
    return _mod([(i + 1, -c / 2, y, w, h) for i, y in enumerate(ys)] +
                [(half + i + 1, c / 2, -y, w, h) for i, y in enumerate(ys)])


def _read(n, pitch, span, foot, body=(4.9, 3.9)):
    return {"package_type": "gullwing", "pin_count": n, "pitch": {"nom": pitch},
            "lead_span": {"min": span - 0.2, "max": span + 0.2}, "terminal_length": {"min": foot - 0.2, "max": foot + 0.2},
            "body_length": {"nom": body[0]}, "body_width": {"nom": body[1]}}


def test_read_soic_against_an_msop_land_holds():
    msg = L.read_land_clash(_read(8, 1.27, 6.0, 0.8), _gull(8, 0.65, 4.4), "MSOP-8_3x3mm_P0.65mm")
    assert msg and "1.27 mm pitch" in msg and msg.startswith("footprint: ")


def test_read_tssop_against_an_ssop_land_of_the_same_pitch_holds_by_span():
    msg = L.read_land_clash(_read(20, 0.65, 6.4, 0.6, (6.5, 4.4)), _gull(20, 0.65, 7.0), "SSOP-20_5.3x7.2mm_P0.65mm")
    assert msg and "lead span" in msg


def test_read_pin_count_against_the_land_holds():
    assert "5 pins" in L.read_land_clash(_read(5, 0.95, 2.8, 0.45, (2.9, 1.6)), _gull(6, 0.95, 2.4), "SOT-23-6")


def test_read_agreeing_with_the_land_says_nothing():
    assert L.read_land_clash(_read(8, 1.27, 6.0, 0.8), _gull(8, 1.27, 4.95), "SOIC-8_3.9x4.9mm_P1.27mm") is None
    assert L.read_land_clash(_read(8, 1.27, 6.0, 0.8), _gull(8, 1.27, 5.4), "SOIC-8") is None   # TI's own land
    assert L.read_land_clash(_read(20, 0.65, 6.4, 0.6), _gull(20, 0.65, 5.8), "TSSOP-20_4.4x6.5mm_P0.65mm") is None


def test_reads_with_nothing_to_compare_say_nothing():
    assert L.read_land_clash({"package_type": "chip", "pin_count": 2}, _gull(2, 1.0, 1.0), "R_0603") is None
    assert L.read_land_clash({"package_type": "gullwing"}, _gull(8, 1.27, 4.95), "SOIC-8") is None
    try:                                              # the caller holds the part when the check cannot run
        L.read_land_clash(_read(8, 1.27, 6.0, 0.8), "not a footprint (", "SOIC-8")
        assert False, "a land that does not parse must not pass"
    except ValueError:
        pass
    assert L.read_land_clash(None, _gull(8, 1.27, 4.95), "SOIC-8") is None


# ------------------------------------------------------------------ review 2026-12-06: no false holds

def test_a_t_after_a_one_letter_code_is_no_reel():
    """LM35DT is the TO-220 (LM35D: SO-8), LM317MDT a TO-252, PT a TSSOP or a QFP: read as SOIC + reel, the number itself
    "confirmed" the wrong land (audit 2026-12-23). DBT is a package of its own, no DB on a reel."""
    for mpn in ("LM35DT", "LM317MDT", "LM358PT", "PCA9555DBT"):
        assert MD.ic_package(mpn, "Texas Instruments", 8) is None, mpn
    assert MD.ic_package("LM358DR", "Texas Instruments", 8)[1] == "D"
    assert MD.ic_package("LM324PWT", "Texas Instruments", 14)[1] == "PW"
    assert MD.ic_package("INA180A1IDBVT", "Texas Instruments", 5)[1] == "DBV"


def test_ti_codes_the_table_lacks_read_as_nothing_not_their_last_letter():
    assert MD.ic_package("TPA3116D2DADR", "Texas Instruments", 32) is None     # DAD (HTSSOP), not D
    assert MD.ic_package("TAS5711PHPR", "Texas Instruments", 48) is None       # PHP (HTQFP), not P
    assert MD.ic_package("TAS5630BPHD", "Texas Instruments", 64) is None
    assert MD.ic_package("LM358DRG4", "Texas Instruments", 8)[1] == "D"        # green and automotive suffixes
    assert MD.ic_package("TPS7B6933QDBVRQ1", "Texas Instruments", 5)[1] == "DBV"
    assert MD.ic_package("TXS0108EPWR", "Texas Instruments", 20)[1] == "PW"


def test_nexperia_so20_and_so24_are_the_wide_body():
    assert "7.50mm" in MD.ic_package("74HC245D,653", "Nexperia", 20)[0]
    assert not _pkg("kicad:Package_SO:SOIC-20W_7.5x12.8mm_P1.27mm", "74HC245D,653", "Nexperia",
                    '20-SOIC (0.295", 7.50mm Width)')


def test_exposed_pad_vias_and_tabs_are_not_counted_as_pins():
    # SOIC-8 with an exposed pad built with thermal vias: the vias share the pad's number
    vias = [(9, x, y, 0.5, 0.5) for x in (-0.6, 0.6) for y in (-1.0, 0.0, 1.0)] + [(9, 0, 0, 2.4, 3.1)]
    land = _mod([(i + 1, -2.475, (i - 1.5) * 1.27, 1.95, 0.6) for i in range(4)] +
                [(5 + i, 2.475, (1.5 - i) * 1.27, 1.95, 0.6) for i in range(4)] + vias)
    spec = dict(_read(8, 1.27, 6.0, 0.8), exposed_pad={"length": {"nom": 3.1}, "width": {"nom": 2.4}})
    assert L.read_land_clash(spec, land, "SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.1mm_ThermalVias") is None
    # SOT-223: 3 leads and a tab pad numbered 4; the read lists 3 pins and the tab
    tab = _mod([(1, -2.3, -3.15, 0.95, 2.0), (2, 0, -3.15, 0.95, 2.0), (3, 2.3, -3.15, 0.95, 2.0), (4, 0, 3.15, 3.25, 2.0)])
    read = {"package_type": "gullwing", "pin_count": 3, "pitch": {"nom": 2.3}, "tab": {"number": "4"}}
    assert L.read_land_clash(read, tab, "SOT-223-3_TabPin4") is None


# ------------------------------------------------------------------ round 3 (fresh parts)

def test_more_chip_series_size_codes():
    from ecadlib import stdparts as SP
    for mpn, maker, want in (("ERA-3AEB102V", "Panasonic", ("R", "0603")), ("CRA2512-FZ-R020ELF", "Bourns", ("R", "2512")),
                             ("MPZ1608S221ATA00", "TDK", ("L", "0603")), ("MPZ2012S601AT000", "TDK", ("L", "0805")),
                             ("APT1608SGC", "Kingbright", ("LED", "0603")), ("LTST-C193TBKT-5A", "Lite-On Inc.", ("LED", "0603")),
                             ("LTST-C150GKT", "Lite-On", ("LED", "1206")), ("150060VS75000", "Wurth Elektronik", ("LED", "0603")),
                             ("0467.500NR", "Littelfuse Inc.", ("F", "0603"))):
        assert SP.mpn_size(mpn, maker) == want, (mpn, SP.mpn_size(mpn, maker))
    assert SP.mpn_size("APT1608SGC", "Yageo") == (None, None)          # another maker's number of that form


def test_a_chip_led_listed_with_another_size_holds():
    from ecadlib import release_check as RC
    item = {"parameters": [{"name": "Manufacturer Part Number", "value": "LTST-C193TBKT-5A"},
                           {"name": "Manufacturer", "value": "Lite-On Inc."}],
            "footprint": {"source": "standard:LED_SMD:LED_0805_2012Metric"}, "source": {"footprint": "standard:LED_SMD:LED_0805_2012Metric"}}
    assert RC.chip_size_problem(item)


def test_milliohm_value_against_the_description_holds():
    it = {"parameters": [{"name": "Manufacturer Part Number", "value": "CRA2512-FZ-R020ELF"}, {"name": "Value", "value": "200mR"}],
          "folder": "Components/Resistors"}
    assert L.value_clash(it, {"value": "200mR"}, {"src_description": "RES 0.02 OHM 1% 3W 2512"})
    it["parameters"][1]["value"] = "20mR"
    assert not L.value_clash(it, {"value": "20mR"}, {"src_description": "RES 0.02 OHM 1% 3W 2512"})


def test_three_lead_read_against_an_sc70_land_holds():
    sot23 = _mod([(1, -1.1, -0.95, 1.0, 0.6), (2, -1.1, 0.95, 1.0, 0.6), (3, 1.1, 0, 1.0, 0.6)])
    sc70 = _mod([(1, -0.95, -0.65, 0.9, 0.4), (2, -0.95, 0.65, 0.9, 0.4), (3, 0.95, 0, 0.9, 0.4)])
    for pitch in (0.95, 1.9):                         # a read may give e (0.95) or e1 (1.9)
        read = {"package_type": "gullwing", "pin_count": 3, "pitch": {"nom": pitch}}
        assert L.read_land_clash(read, sot23, "SOT-23") is None
        assert "pitch" in L.read_land_clash(read, sc70, "SOT-323_SC-70")


def test_round3_review_no_false_holds():
    from ecadlib import stdparts as SP
    assert SP.mpn_size("LTST-C195KGJRKT", "Lite-On") == (None, None)      # bicolor, four pads: no chip size
    name, why = SP.footprint_for(["0603"], "D", "LTST-C191KRKT", maker="Lite-On")
    assert name, why                                                     # a chip LED filed under diodes
    dpak = _mod([(1, -2.28, 4.0, 1.2, 1.6), (3, 2.28, 4.0, 1.2, 1.6), (4, 0, -2.0, 6.4, 5.8)])
    read = {"package_type": "gullwing", "pin_count": 3, "pitch": {"nom": 4.56}}
    assert L.read_land_clash(dict(read, pin_count=4), dpak + "", "TO-252-3_TabPin4") is None


# ------------------------------------------------------------------ real BOM sweep finds (2026-12-06)

def _fuse_item(mpn, maker, land):
    return {"parameters": [{"name": "Manufacturer Part Number", "value": mpn}, {"name": "Manufacturer", "value": maker}],
            "footprint": {"source": land}, "source": {"footprint": land}}


def test_littelfuse_thin_film_fuse_series_sizes():
    from ecadlib import stdparts as SP
    for mpn, want in (("0466.500NR", "1206"), ("0466001.NR", "1206"), ("0467.500NR", "0603"),
                      ("0468003.NR", "1206"), ("0469005.NRHF", "1206")):
        assert SP.mpn_size(mpn, "Littelfuse") == ("F", want), (mpn, SP.mpn_size(mpn, "Littelfuse"))


def test_a_1206_fuse_on_a_bom_0603_land_holds():
    from ecadlib import release_check as RC
    assert "1206" in RC.chip_size_problem(_fuse_item("0468003.NR", "Littelfuse", "standard:Fuse:Fuse_0603_1608Metric"))
    assert RC.chip_size_problem(_fuse_item("0468003.NR", "Littelfuse", "standard:Fuse:Fuse_1206_3216Metric")) is None


def test_radial_ptc_series_on_an_smd_land_holds():
    from ecadlib import release_check as RC, stdparts as SP
    for mpn in ("MF-R300", "MF-RX110", "MF-RG300", "MF-RHT200", "MF-R050-0-99"):
        assert SP.mpn_mount(mpn, "Bourns") == "THT", mpn
    for mpn in ("MF-MSMF050-2", "MF-NSMF050-2", "MF-SM100", "MF-LSMF300X-2"):
        assert SP.mpn_mount(mpn, "Bourns") is None, mpn
    assert SP.mpn_mount("MF-R300", "Yageo") is None                   # another maker's number of that form
    msg = RC.chip_size_problem(_fuse_item("MF-R300", "Bourns", "standard:Fuse:Fuse_1812_4532Metric"))
    assert msg and "through-hole" in msg
    assert RC.chip_size_problem(_fuse_item("MF-R300", "Bourns", "kicad:Fuse:Fuse_Bourns_MF-RHT300")) is None
    assert RC.chip_size_problem(_fuse_item("MF-R300", "", "local:PTC_Radial_P5.08mm")) is None
