"""A parts list line that contradicts itself is never released (Oliver 2026-12-23: "0 should be wrong"). An independent stress test planted
488 lines whose part number is right and one other cell names something else; 177 came out ready. Five causes: the schematic symbol named another
part, a remark did ('use BSS84'), the designator was another kind of part's (an LM393 on Q1), French and German titles were not read, and 'Zener',
'TVS' or 'NPN' stood beside a part of another kind. What right lines say is from 589 real lists.
Plain functions, no pytest needed: python3 -m tests.run_all test_contradictions_1223"""
from ecadlib import bom_triage as BT
from tests import test_librarian as TL
from tests.fixtures_lite import lite


def _lines(tmp_path, *rows, name="bom.csv"):
    (tmp_path / name).write_text("\n".join(rows) + "\n", encoding="utf-8")
    return BT.read_bom(tmp_path / name)[0]


# ------------------------------------------------------------------ titles in other languages
@lite
def test_a_french_designation_beside_the_values_is_the_description(tmp_path):
    """It was read into no field, and 'Remarque' stood in for the description."""
    line, two = _lines(tmp_path, "Repère;Quantité;Valeur;Boîtier;Désignation;Référence fabricant;Remarque",
                       "Q1;1;2N7002;SOT-23;MOSFET canal N 60V;2N7002;voir plan", "R1,R2;2;10k;0603;Résistance 10k 1%;RC0603FR-0710KL;")
    assert (line["value"], line["description"], line["mpn"]) == ("2N7002", "MOSFET canal N 60V", "2N7002")
    assert BT.other_cells(line) == {"Remarque": "voir plan"} and two["description"] == "Résistance 10k 1%"
    line = _lines(tmp_path, "Ref;Value;Designation;Package", "U1;NE555D;timer 555;SOIC-8", "C1;100nF;condensateur céramique;0603")[0]
    assert line["description"] == "timer 555" and line["value"] == "NE555D"


@lite
def test_kicads_own_designation_stays_the_value_and_a_column_of_references_is_none(tmp_path):
    line = _lines(tmp_path, '"Id";"Designator";"Footprint";"Quantity";"Designation";"Supplier and ref";', '1;"C1,C2";"C_0603_1608Metric";2;"100nF";;;',
                  '2;"U1";"SOIC-8_3.9x4.9mm_P1.27mm";1;"NE555D";;;')[0]
    assert line["value"] == "100nF" and not line.get("description")
    line = _lines(tmp_path, "Part;Value;Description;Designation", "X;10k;resistor 1%;R1", "Y;100nF;ceramic;C1", "Z;22k;resistor;R2")[0]
    assert line["description"] == "resistor 1%"
    lines = _lines(tmp_path, "Reference;Value;Designation", "R1;10k;R1", "C1;100nF;C1", "R2;22k;R2")
    assert not any(x.get("description") for x in lines)


@lite
def test_a_german_bauteil_column_of_references_is_the_designator(tmp_path):
    lines = _lines(tmp_path, "Bauteil;Menge;Wert;Gehäuse;Beschreibung;Bemerkung", "U1;1;AMS1117-3.3;SOT-223;LDO 1.8V;", "R1, R2;2;10k;0603;Widerstand;", "C1;1;100nF;0603;Kondensator;")
    assert [x["designator"] for x in lines] == ["U1", "R1, R2", "C1"]
    for head, cells in (("Composant", ("U1", "R1", "C1")), ("Componente", ("U1", "R1", "C1")), ("Bauelement", ("U1", "R1", "C1"))):
        lines = _lines(tmp_path, f"{head};Qty;Value;Package", *(f"{c};1;{v};{p}" for c, v, p in zip(cells, ("NE555D", "10k", "100nF"), ("SOIC-8", "0603", "0603"))))
        assert [x["designator"] for x in lines] == list(cells), head
    lines = _lines(tmp_path, "Bauteil;Menge;Wert;Gehäuse", "Spannungsregler;1;AMS1117-3.3;SOT-223", "Widerstand;2;10k;0603")          # (the part's name)
    assert not any(x.get("designator") for x in lines)


# ------------------------------------------------------------------ the words of another kind of part
AMS = "Regulator Linear ; 1A Low Dropout regulator, positive, 3.3V fixed output, SOT-223 ; linear regulator ldo fixed positive ; AMS1117-3.3"
CAN = "Interface CAN LIN ; CAN Bus Transceivers, 3.3V, 1Mbps, Low-Power capabilities, SOIC-8 ; can transeiver ti low-power ; SN65HVD230"
FTDI = "Interface USB ; USB to Serial Interface, SSOP-28 ; FTDI USB Serial ; FT232RL"
NE555 = "Timer ; Precision Timers, 555 compatible, SOIC-8 ; single timer 555 ; NE555D"
DIODE = "Diode ; 75V 0.15A Fast Switching Diode, SOD-123 ; diode ; 1N4148W"
SERIES = "Diode ; dual schottky barrier diode, in series ; schottky diode ; BAT54S"
CLAMP = "Power Protection ; Bidirectional ESD Protection Diode, SOT-23-6 ; usb esd protection suppression transient ; USBLC6-2SC6"
SCHMITT = "74xx ; Hex inverter schmitt trigger ; HCMOS not inverter ; SN74HC14DR"
OPAMP = "Amplifier Operational ; Quad Low-Voltage Rail-to-Rail Output Operational Amplifier, SOIC-14 ; quad opamp ; LMV324"
FLASH = "Memory Flash ; 128Mbit / 16MiB Serial Flash Memory, Standard/Dual/Quad SPI, 2.7-3.6V, SOIC-8 ; flash memory SPI ; W25Q128JVS"


def test_words_that_cannot_be_true_of_the_part_are_heard():
    """What a line says beside a number KiCad knows: another kind of part, or as many, as wide or as large as it is not."""
    from ecadlib import order_codes as OC
    for facts, texts in ((CAN, ("op amp", "Operationsverstärker", "ampli opérationnel", "IC OPAMP GP 2 CIRCUIT 8SOIC", "RS485 transceiver", "LDO 3.3V", "MOSFET N-CH 60V", "运放")),
                         (FTDI, ("LDO", "op amp", "Ethernet PHY", "RS485 transceiver")), (NE555, ("op amp", "Dual comparator", "LDO 5V", "NPN transistor", "MCU 32-bit ARM")),
                         (AMS, ("op amp", "DC-DC converter", "USB hub controller", "Schottky diode 40V", "Dual N-channel MOSFET", "microcontroller")),
                         (CLAMP, ("USB hub controller", "LDO 3.3V", "USB to UART bridge", "op amp")), (SCHMITT, ("shift register 8 bit", "D flip-flop", "op amp", "8:1 multiplexer")),
                         (OPAMP, ("Dual op amp", "LDO", "single op-amp")), (FLASH, ("32Mbit SPI flash", "EEPROM 256Kbit", "SDRAM"))):
        for text in texts:
            assert OC.other_kind(text, facts), (facts[:40], text)


def test_words_that_are_true_of_the_part_or_only_of_its_use_hold_nothing():
    """All of them from real lists: what a transistor, a diode, a sensor is there for, and what another catalogue calls it."""
    from ecadlib import order_codes as OC
    rows = (("Transistor BJT ; 0.6A Ic, 40V Vce, General Purpose NPN Transistor, SOT-23 ; NPN Transistor ; MMBT2222A", ("K1 relay driver", "TRANS NPN 40V 0.6A SOT23", "LED driver Q2")),
            ("Diode ; 30V 0.2A dual Schottky Barrier Diode, in series, SOT-323 ; schottky diode ; BAT54SW", ("Hall sensor ESD clamp", "DIODE ARRAY SCHOTTKY 30V")),
            ("Diode ; 40V 1A Schottky Barrier Diode, SOD-323 ; diode Schottky ; 1N5819WS", ("5V buck to LDO OR diode (SOD-323)", "24V aux fan freewheeling Schottky")),
            ("Power Protection ; HDMI/DVI ESD, level shifter ; HDMI ; TPD3S014", ("LOAD-SWITCH, ESD", "Place at AV connector")),
            ("Sensor Energy ; Zero-Drift, Bidirectional Current/Power Monitor (0-26V) With I2C Interface, SOIC-8 ; ADC I2C 16-Bit ; INA219AxD", ("Current Monitor Regulator High/Low-Side",)),
            ("Amplifier Current ; Bidirectional Current Sense Amplifier, 1 Circuit ; current monitor ; INA181", ("IC OP AMP 1CH", "current sense amp")),
            ("Interface Optical ; IR Receiver Modules for Remote Control Systems ; opto IR receiver ; TSOP382xx", ("SENSOR REMOTE REC 38.0KHZ",)),
            ("Transistor FET ; 5.8A Id, 30V Vds, N-Channel MOSFET, SOT-23 ; N-Channel MOSFET ; AO3400A", ("N-MOS gate driver for Pi5 P-MOS pair", "3.3V->5V level shifter", "MOSFET N-CH 30V 5.8A")),
            ("Converter DCDC ; White LED Step-Up Converter ; boost led ; AP3019A", ("White LED Step-UP Converter", "LED backlight driver")),
            (CAN, ("CAN transceiver for the RS485 board", "3.3V CAN bus transceiver with MCU standby")), (FTDI, ("IC USB SERIAL UART RS232/RS485", "USB to UART")), (OPAMP, ("Quad op amp", "IC OPAMP GP 4 CIRCUIT 14SOIC", "buffer for the ADC")),
            (FLASH, ("16MB flash", "128Mbit SPI NOR", "IC FLASH 128MBIT SPI/QUAD 8SOIC")), (SCHMITT, ("Hex Schmitt-trigger inverter", "IC INVERTER SCHMITT 6CH 6-INP 14SOIC", "logic gate")))
    for facts, texts in rows:
        for text in texts:
            assert not OC.other_kind(text, facts), (facts[:40], text, OC.other_kind(text, facts))


def test_two_words_of_which_only_one_can_be_true():
    """Zener beside a switching diode, adjustable beside a fixed regulator, common anode beside a pair in series; a text with both settles nothing."""
    from ecadlib import part_kinds as PK
    for said, known in (("Zener 3.3V", DIODE), ("TVS", DIODE), ("Schottky diode 40V", DIODE), ("LED red", DIODE), ("TVS diode", SERIES), ("Zener", SERIES), ("LDO adjustable", AMS), ("negative regulator", AMS),
                        ("NPN", "PNP Transistor, SOT-23"), ("P-channel MOSFET", "60V Vds, N-Channel MOSFET, SOT-23"), ("NPN transistor", "N-Channel MOSFET"), ("MOSFET N", "NPN Transistor"),
                        ("quad NAND", "Quad 2-input NOR gate"), ("USB hub", "USB to Serial Interface, SSOP-28"), ("boost converter", "3A Step-Down Voltage Regulator")):
        assert PK.apart(said, known), (said, known)
    for said, known in (("diode", DIODE), ("rectifier", SERIES), ("Zener TVS", "TVS diode"), ("Zener", "TVS suppressor 5V"), ("N-MOS gate driver for the P-MOS pair", "N-Channel MOSFET"), ("MOSFET N/P-CH", "N-Channel MOSFET"),
                        ("buck-boost", "Step-Down Voltage Regulator"), ("LDO adjustable", "Adjustable 1.2-37V, or fixed output"), ("USB to UART", FTDI), ("NPN", "NPN Transistor"), ("LDO 3.3V", AMS)):
        assert not PK.apart(said, known), (said, known, PK.apart(said, known))


def test_which_cells_say_what_the_part_is():
    """The Value, the description, a generic symbol's name and columns titled Type, Category or Detail; not what the part is for, nor an alternative."""
    from ecadlib import part_kinds as PK
    line = {"value": "1N4148W", "mpn": "1N4148W", "description": "", "libref": "Device:D_Zener",
            "other_cells": "Type: TVS | Subsystem: MCU | Populate FPGA spin: Yes | Alternative part: LM358 op amp | Role: op amp stage | Supplier: LCSC"}
    assert PK.what_cells(line) == ["1N4148W", "D Zener", "TVS"]
    assert PK.symbol_words("Q_NPN_BEC") == "Q NPN BEC" and PK.symbol_words("Amplifier_Operational:LM358") == "" and PK.symbol_words("MOTO_GPS_LIS2MDL", "LIS2MDLTR") == ""


# ------------------------------------------------------------------ whole lines
SO8 = "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"
_chip = lambda name, desc, pins=8: TL.ksym(name, [str(i) for i in range(1, pins + 1)], footprint=SO8, datasheet="https://www.ti.com/lit/ds/symlink/x.pdf", desc=desc)
SYMS = {"Comparator:LM393": _chip("LM393", "Low-Power, Low-Offset Voltage, Dual Comparators, SOIC-8"), "Comparator:LM339": _chip("LM339", "Quad comparators, SOIC-14", 14),
        "Comparator:LM2903": _chip("LM2903", "Low-Power, Low-Offset Voltage, Dual Comparators, SOIC-8"),
        "Device:C": TL.ksym("C", ["1", "2"], "C", desc="Unpolarized capacitor")}
HEAD = "Designator,Qty,Value,Footprint,Manufacturer,MPN,Description,LibRef,Remark"
RIGHT = "U1,1,LM393,SOIC-8_3.9x4.9mm_P1.27mm,Texas Instruments,LM393,Dual comparator,{},{}"


def _built(tmp_path, *rows, head=HEAD):
    """[(status, what held it)] of the lines, each built alone with the made-up KiCad library."""
    out = []
    for i, row in enumerate(rows):
        (tmp_path / str(i)).mkdir()
        item, = TL.run(tmp_path / str(i), TL.FakeHTTP(syms=SYMS), f"{head}\n{row}\n", sources=["kicad"])[0].values()
        out.append((item["status"], " | ".join(map(str, item.get("hold_reasons") or []))))
    return out


@lite
def test_a_line_drawn_with_the_symbol_of_another_part_is_held(tmp_path):
    """LM339 has 14 pins and four comparators; an LM2903 is an LM393 with other limits: a stand-in, as every such line of real lists but three."""
    (own, _), (other, why), (standin, more), (unknown, _), (ending, end) = _built(
        tmp_path, *(RIGHT.format(name, "") for name in ("LM393", "LM339", "LM2903", "MY_COMPARATOR_8", "LM393DR2G")))
    assert (own, standin, unknown, ending) == ("ready",) * 4, (more, end)
    assert other == "held" and "was drawn with the symbol LM339, another part than its number LM393:" in why, why


@lite
def test_a_passive_drawn_as_another_kind_is_held(tmp_path):
    row = "R1,1,10k,R_0603_1608Metric,Yageo,RC0603FR-0710KL,Resistor 10k 1% 0603,{},"
    held, *right = _built(tmp_path, *(row.format(name) for name in ("C_Small", "R_US", "R-EU_R0603", "RES_0603", "Basic")))
    assert held[0] == "held" and "drawn with the symbol C_Small, a capacitor's, but the part built is a resistor" in held[1], held
    assert not any("drawn with" in why for _, why in right), right


@lite
def test_a_remark_that_names_another_part_or_package_holds_the_line(tmp_path):
    held = ("use LM339 instead", "LM311", "replace by LP2903", "TSSOP", "→ now LM358")
    for (status, why), remark in zip(_built(tmp_path, *(RIGHT.format("", r) for r in held)), held):
        assert status == "held", (remark, status)
        assert "remark" in why, (remark, why)
    (tmp_path / "vendor").mkdir()
    (status, why), = _built(tmp_path / "vendor", "U1,1,LM393,SOIC-8_3.9x4.9mm_P1.27mm,use LM339,LM393,Dual comparator", head="Ref,Qnty,Value,Footprint,Vendor,MPN,Description")
    assert status == "held" and "remark 'use LM339' names LM339" in why, why


@lite
def test_a_remark_about_anything_else_holds_nothing(tmp_path):
    right = ("LM311 if out of stock", "works only with the 2N7002 fitted", "SOIC-8", "do not use LM339", "see page 3", "LM393", "dual", "2.5 V reference from U4, R7 sets the hysteresis")
    for (status, why), remark in zip(_built(tmp_path, *(RIGHT.format("", f'"{r}"') for r in right)), right):
        assert status == "ready", (remark, why)


@lite
def test_a_designator_of_another_kind_of_part_holds_the_line(tmp_path):
    """An LM393 on R7 came out ready as well, filed as a resistor (RES-SOIC8-LM393)."""
    line = "{},1,LM393,SOIC-8_3.9x4.9mm_P1.27mm,Texas Instruments,LM393,Dual comparator,,"
    for (status, why), ref in zip(_built(tmp_path, *(line.format(r) for r in ("Q1", "R7", "D4", '"U1, SW2"', "U1", "IC3", "A2", "X1"))), ("Q1", "R7", "D4", "SW2", "", "", "", "")):
        assert (status == "held") == bool(ref) and (not ref or f"the designator {ref} is " in why), (ref, status, why)


@lite
def test_a_description_that_is_only_another_parts_name_holds_the_line(tmp_path):
    line = "U1,1,LM393,SOIC-8_3.9x4.9mm_P1.27mm,Texas Instruments,LM393,{},,"
    said = ("LM311 comparator", "TLV3202 dual comparator SOIC-8", "LM393 comparator", "replaces the LM311", "LM2903 or LM393")
    for (status, why), text in zip(_built(tmp_path, *(line.format(t) for t in said)), said):
        assert (status == "held") == (text in said[:2]), (text, status, why)


# ------------------------------------------------------------------ the rules alone
def test_which_remarks_order_a_part_and_which_only_say_what_it_is():
    from ecadlib import part_kinds as PK
    for text, code in (("use BSS84", "BSS84"), ("replaced by AO3400A in rev B", "AO3400A"), ("改用AO3400A", "AO3400A"), ("ersetzt durch BC817-25", "BC817-25"), ("changed to the TPS62160", "TPS62160"),
                       ("BSS84 if out of stock", ""), ("works only with a 2N7002", ""), ("do not use BSS84", ""), ("use 10k", ""), ("Surface Mount SLP1006P2T", ""), ("use two vias", "")):
        assert PK.asks_for(text) == code, (text, PK.asks_for(text))
    for text, said in (("P-channel", ("P-channel", "")), ("5V version", ("5V version", "")), ("TSSOP-16", ("TSSOP-16", "")), ("BAT54C", ("BAT54C", "BAT54C")), ("SOT-666", ("SOT-666", "")),
                       ("EPSON", None), ("A 2N7002 works only with JP4 fitted", None), ("place near U3", None), ("5V", None), ("LED", None), ("", None)):
        assert PK.statement(text) == said, (text, PK.statement(text))


def test_which_descriptions_are_only_a_parts_name():
    from ecadlib import part_kinds as PK
    for text, code in (("GD32F103C8T6 MCU", "GD32F103C8T6"), ("TJA1050 CAN", "TJA1050"), ("25LC256 SPI EEPROM", "25LC256"), ("LM358 dual op amp SOIC-8", "LM358"), ("USB to SERIAL IC CH340C SMD", "CH340C"),
                       ("RS232 Transceiver", ""), ("MP2359 freewheeling Schottky diode", ""), ("BQ24074 (4.4 V OUT) sibling", ""), ("5GHz WiFi Module RTL8812EU 800mW", ""),
                       ("IC REG BUCK 3.3V 1A TSOT25", ""), ("Crystal 16Mhz 20pF HC49-US", ""), ("10k 1% 0603", ""), ("100nF 50V X7R 0603", "")):
        assert PK.names_only(text) == code, (text, PK.names_only(text))


def test_the_letters_of_a_designator():
    """3 of 3,343 real lines do otherwise, each a single transistor on U."""
    from ecadlib import part_kinds as PK
    for refs, library in (("Q1", "Comparator"), ("D4", "Amplifier_Operational"), ("R7", "Comparator"), ("C7", "Diode"), ("Q8", "Power_Protection"), ("U4", "Transistor_FET"), ("U1", "Diode"),
                          ("Y1", "Timer_X"), ("J3", "Transistor_BJT"), ("U1, U2, Q9", "Timer"), ("VT3", "Diode"), ("SW1", "MCU_ST_STM32F1")):
        assert bool(PK.other_letters(refs, {library})) == (refs != "Y1"), (refs, library)
    for refs, library in (("U1", "Comparator"), ("D3", "Power_Protection"), ("D1-D4", "LED"), ("T1", "Transformer"), ("T2", "Transistor_BJT"), ("Q1", "Reference_Voltage"), ("Q2", "Oscillator"), ("CR1", "Diode"),
                          ("DA1", "Amplifier_Operational"), ("X1", "Comparator"), ("A3", "MCU_ST_STM32F1"), ("J2", "Sensor"), ("L4", "RF"), ("MAIN", "Diode"), ("", "Diode"), ("IC1", "Transistor_FET_Other")):
        assert not PK.other_letters(refs, {library}), (refs, library)
    assert PK.other_letters("U3", {"Transistor_FET"}) == ("U3", "a chip") and not PK.other_letters("U3", {"Transistor_FET"}, several=True)          # (two in one package)


def test_the_kind_a_schematic_symbols_name_shows():
    from ecadlib import mpn_decode as MD, part_kinds as PK
    for name, built in (("C_Small", "R"), ("R-US_0207/10", "C"), ("MOTO_GPS_CAPACITOR", "R_US"), ("LED", "D_Schottky"), ("D_Zener", "LED"), ("L", "Crystal"), ("Q_NPN_BEC", "D"), ("Res3", "C")):
        assert PK.drawn_apart(name, built), (name, built)
    for name, built in (("R_US", "R"), ("Cap Semi", "C"), ("C_Polarized", "C"), ("D", "LED"), ("LED_ARGB", "LED"), ("R", "FerriteBead"), ("L_Small", "FerriteBead"), ("CMP-1591-00004-1", "R"),
                        ("CRCW060310R0FKEA", "R"), ("Basic", "C"), ("LM358", "R"), ("C", "LM393"), ("CAP1203", "R")):
        assert not PK.drawn_apart(name, built), (name, built)
    assert MD._other_ending("FT232RQ", "FT232RL") and MD._other_ending("CH340G", "CH340C")
    assert not any(MD._other_ending(a, b) for a, b in (("LM393", "LM393DR"), ("TPS62130RGTT", "TPS62130RGTR"), ("MMBT3904-7-F", "MMBT3904LT1G"), ("AO3400A", "AO3401A")))


def test_a_package_named_without_its_pin_count():
    from ecadlib import librarian as L
    assert L._bare_families("TSSOP") == {"TSSOP", "MSOP"} and L._bare_families("16-pin SOIC") == {"SO"} and "QSOP" in L._bare_families("Dual sensor interface, 16-Pin SOP")
    assert not any(L._bare_families(t) for t in ("TSSOP-8", "8-SOIC", "so the driver stays off", "https://example.com/USON", "SOT-23", "DIPLEXER"))


# ------------------------------------------------------------------ the part search's own size
def test_the_body_size_a_part_search_lists_is_compared():
    """Two reads of a sister part's 3x3 mm drawing agreed, the listing for this very number said '16-QFN (4x4)', and the part went out."""
    from ecadlib import librarian as L
    item = {"name": "P", "folder": "Components/ICs", "parameters": [{"name": "Manufacturer Part Number", "value": "TPX400ARTE"}]}
    read = {"name": "QFN-16_3x3mm", "type": "qfn", "pins": 16, "pitch": 0.5, "body": [3.0, 3.0], "pad": True}
    lands = ({"source": "datasheet:https://maker.example/a.pdf", "read": read}, {"source": "kicad:Package_DFN_QFN:QFN-16-1EP_3x3mm_P0.5mm_EP1.7x1.7mm"})
    for land in lands:
        said = lambda device, **row: L.package_clash({"footprint": land}, item, {"designator": "U1", "mpn": "TPX400ARTE"},
                                                     {"src_package": "16-VFQFN Exposed Pad", "src_package_device": device, **row}, None) or ""
        assert "4x4 mm" in said("16-QFN (4x4)"), land
        for device in ("16-QFN (3x3)", "16-VQFN", ""):
            assert not said(device), (land, device)
        assert not said("16-QFN (4x4)", src_several=True)                                  # (one of many listings: not this part's)


# ------------------------------------------------------------------ the maker's cell, with no part search
def test_a_number_that_only_another_maker_has():
    """TI beside an STM32F103C8T6 went out with Texas Instruments as its maker when no part search was there to ask."""
    from ecadlib import librarian as L
    for maker, number, own in (("TI", "STM32F103C8T6", "STMicroelectronics"), ("ST", "TPS62130RGTR", "Texas Instruments"), ("Yageo", "ATMEGA328P-AU", "Microchip"),
                               ("Nexperia", "STM32F103C8T6", "STMicroelectronics"), ("NXP", "PIC16F877A-I/P", "Microchip")):
        held = L.maker_clash({"manufacturer": maker, "mpn": number}, {}) or ""
        assert f"the BOM names {maker} but" in held and f"those of {own} do" in held, (maker, number, held)
    right = """ST STM32F103C8T6|Atmel ATMEGA328P-AU|Linear Technology LTC3780EG|Micrel KSZ8081RNACA|Freescale MK20DX256VLH7|NXP PESD5V0S1BA,115|Fairchild FUSB302BMPX|International Rectifier IRLML6402TRPBF
        Cypress CY7C68013A-56LTXC|Xilinx XC7A35T-1CPG236C|Dialog SLG46826V|InvenSense MPU-6050|Texas Instruments LT1054CDR|Intersil AD7520JN|onsemi ADP3120AJRZ|Kingbright AP2012SGC|KOA Speer LPC4045ATTE100M
        Murata NCP15XH103F03RC|Yageo CC0603KRX7R9BB104|Yageo RT0603BRD0710KL|Infineon SGP30N60|UMW TPS54331DR|TECH PUBLIC PESD5V0S1BA|LCSC STM32F103C8T6|BCD AP2112K-1.8TRG1"""
    for line in right.replace("\n", "|").split("|"):
        maker, _, number = line.strip().rpartition(" ")
        assert L.maker_clash({"manufacturer": maker, "mpn": number}, {}) is None, line             # (bought makers, copies, a shop's name, numbers that look alike)
    assert L.maker_clash({"manufacturer": "Texas Instruments", "mpn": "STM32F103C8T6"}, {"src_makers": "Texas Instruments"}) is None     # a part search that knows it decides


# ------------------------------------------------------------------ more volts or amperes than the part has
def test_a_line_that_asks_for_more_than_its_part_has():
    """'N-MOSFET 60V' beside an AO3400A (30 V) went out. Two real lists have such a line: a 1N4002W called 1000 V, a TPS62160 (1 A) called '3A Buck'."""
    from ecadlib import librarian as L, part_kinds as PK
    fet, diode, reg = "MOSFET N-CH 30V 5.7A SOT23-3L", "Diode ; 40V 1A Schottky Barrier Rectifier Diode, SMA", "Regulator Switching ; 1A Step-Down Converter, 3-17V input voltage"
    assert PK.asks_more("N-MOSFET 60V", fet) == ("60 V", "30 V") and PK.asks_more("P-FET -60V", "Transistor FET ; -30V Vds, P-Channel MOSFET") == ("60 V", "30 V")
    assert PK.asks_more("Schottky 100V 1A", diode) and PK.asks_more("TPS62160 3A Buck", reg) == ("3 A", "1 A") and PK.asks_more("LDO 3.3V 1A", "IC REG LINEAR 3.3V 600MA SOT25")
    for line, text in (("MOSFET 30V 5.8A", fet), ("NMOS 30V 20A", fet), ("24V fan switch N-MOSFET", fet), ("MOSFET for the 48V bus", fet), ("60V 320mA N-channel", "MOSFET N-CH 50V 220MA SOT323"),    # (what it is for; a variant's)
                       ("Schottky 40V 1A", diode), ("Zener 12V", "DIODE ZENER 5.1V 500MW SOD123"), ("TVS 24V", "TVS DIODE 12VWM 19.9VC SMA"), ("Buck 5A", "3A and 5A versions, buck converter"),
                       ("driver 600V", "IC GATE DRVR HALF-BRIDGE 200V 8SOIC"), ("relay 250V", "RELAY GEN PURPOSE SPDT 5A 120V"), ("op amp 36V", "IC OPAMP GP 2 CIRCUIT 5V")):
        assert PK.asks_more(line, text) is None, (line, text)
    held = L.words_clash({}, {}, {"designator": "Q1", "mpn": "AO3400A", "description": "N-MOSFET 60V"}, {"src_description": fet})
    assert held.startswith("rating: the BOM line asks for 60 V but the part search description") and "says 30 V: the part is worse" in held


def test_a_word_in_place_of_the_number_is_no_number():
    """'DNP' under the part number: the fiducials, holes and resistors of a real list were 'another part than its number DNP'."""
    from ecadlib import librarian as L
    for number in ("DNP", "N/A", "-"):
        line = {"designator": "FID1", "value": "Fiducial", "mpn": number, "libref": "Fiducial", "description": "MountingHole", "other_cells": "Note: BSS138"}
        st = {"symbol": {"source": "kicad:Mechanical:Fiducial", "file": "x"}, "footprint": {"source": "kicad:Fiducial:Fiducial_0.75mm_Mask1.5mm"}}
        assert L.drawn_clash(st, line) is None and L.designator_clash(st, dict(line, designator="Q1")) is None and L.remark_clash(st, {"name": "Fiducial"}, line, {}, None) is None, number
