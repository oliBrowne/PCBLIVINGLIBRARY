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
        "74xx:74HC14": _chip("74HC14", "Hex inverter schmitt trigger"), "74xx:74LS08": _chip("74LS08", "Quad And2"), "74xx:74LS14": _chip("74LS14", "Hex inverter schmitt trigger"),
        "Regulator_Linear:TPS73633DBV": _chip("TPS73633DBV", "Cap free NMOS 400mA LDO, Low Drop 3.3V Regulator, SOT-23-5"),
        "Reference_Voltage:REF3033": _chip("REF3033", "3.3V 50-ppm/°C Max, 50-µA, CMOS Voltage Reference, SOT-23-3"),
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
def test_a_logic_symbol_of_another_family_is_compared_by_its_function(tmp_path):
    """KiCad has the 74LS08 and no 74HC08: 74HC08 as the symbol of an SN74HC14 said nothing."""
    row = "U1,1,SN74HC14DR,SOIC-8_3.9x4.9mm_P1.27mm,Texas Instruments,SN74HC14DR,Hex inverter,{},"
    (gate, why), *right = _built(tmp_path, *(row.format(name) for name in ("74HC08", "74HC14", "74AHC14", "SN74HC14")))
    assert gate == "held" and "was drawn with the symbol 74HC08, another part than its number SN74HC14DR:" in why, why
    assert [status for status, _ in right] == ["ready"] * 3, right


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
    for name, built in (("R_Potentiometer", "R_US"), ("Thermistor_NTC", "R"), ("Varistor", "C"), ("D", "Fuse"), ("R", "Polyfuse"), ("Fuse_Small", "R"), ("Relay_SPDT", "Q_NPN_BEC")):
        assert PK.drawn_apart(name, built), (name, built)
    for name in ("CP", "CP_Small", "CP1", "C_Polarized", "C_Polarized_US", "Cap Pol1", "CAP_POL", "CPOL-EUE2.5-6"):                         # (a tantalum's symbol, a ceramic's number)
        assert PK.drawn_apart(name, "kicad:Device:C") and not PK.drawn_apart(name, "kicad:Device:C_Polarized"), name
    assert PK.drawn_apart("FerriteBead", "kicad:Device:L") and PK.drawn_apart("Ferrite_Bead_Small", "standard:L")
    for name, built in (("R_Small", "Thermistor_NTC"), ("R", "Varistor"), ("Polyfuse", "Fuse"), ("PTC", "Polyfuse"), ("R_US", "R"), ("Cap Semi", "C"), ("C_NonPolarized", "C"), ("C_2P_NP", "C"), ("Unpolarized_Cap", "C"), ("C", "C_Polarized"), ("D", "LED"), ("LED_ARGB", "LED"), ("R", "FerriteBead"), ("L_Small", "FerriteBead"), ("CMP-1591-00004-1", "R"),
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
                               ("Nexperia", "STM32F103C8T6", "STMicroelectronics"), ("NXP", "PIC16F877A-I/P", "Microchip"), ("Molex", "B2B-PH-K-S(LF)(SN)", "JST"), ("Everlight", "LTST-C190KRKT", "Lite-On"),
                               ("TDK", "SRN4018-4R7M", "Bourns"), ("Bourns", "0466003.NR", "Littelfuse"), ("Lite-On", "19-217/GHC-YR1S2/3T", "Everlight"), ("Abracon", "ECS-160-20-5PX-TR", "ECS"), ("Würth Elektronik", "DF13-4P-1.25DSA", "Hirose"),
                               ("Samtec", "61300611121", "Würth Elektronik"), ("Amphenol", "61300611121", "Würth Elektronik"), ("Omron", "PTS645SM43SMTR92LFS", "C&K"), ("Coilcraft", "744043100", "Würth Elektronik")):
        held = L.maker_clash({"manufacturer": maker, "mpn": number}, {}) or ""
        assert f"the BOM names {maker} but" in held and f"those of {own} do" in held, (maker, number, held)
    right = """ST STM32F103C8T6|Atmel ATMEGA328P-AU|Linear Technology LTC3780EG|Micrel KSZ8081RNACA|Freescale MK20DX256VLH7|NXP PESD5V0S1BA,115|Fairchild FUSB302BMPX|International Rectifier IRLML6402TRPBF
        Cypress CY7C68013A-56LTXC|Xilinx XC7A35T-1CPG236C|Dialog SLG46826V|InvenSense MPU-6050|Texas Instruments LT1054CDR|Intersil AD7520JN|onsemi ADP3120AJRZ|Kingbright AP2012SGC|KOA Speer LPC4045ATTE100M
        Murata NCP15XH103F03RC|Yageo CC0603KRX7R9BB104|Yageo RT0603BRD0710KL|Infineon SGP30N60|UMW TPS54331DR|TECH PUBLIC PESD5V0S1BA|LCSC STM32F103C8T6|BCD AP2112K-1.8TRG1
        onsemi KSC3265YMTF|Silicon Labs SI8641BD-B-IS|Texas Instruments TL1431CDR|Vishay Lite-On LTST-C281KSKT|ITT C&K PTS645SM43SMTR92LFS|Wuerth 150060AS75000|LUTE 1206L050/33NR|MUR BLM18AG102SN1D|Vishay SI4435DDY-T1-GE3
        JXTCONN FC-0518P-100F3|BOOMELE B4B-PH-K-S|Microsemi APT5010JVR|Toko DFE252012F-4R7M|JST B2B-XH-A|Liteon LTST-C190KRKT|Taiwan Semiconductor ABS10|Panasonic EVQ-PUL02K|Seiko Epson FA-238V|Wurth Electronics Inc 744043100"""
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
    assert PK.asks_more("fuse 3A 250V", "FUSE BRD MNT 3A 32VAC/63VDC 1206") == ("250 V", "63 V") and PK.asks_more("Polyfuse 0.5A 60V", "PTC RESET FUSE 13.2V 500MA 1812")
    for line, text in (("MOSFET 30V 5.8A", fet), ("NMOS 30V 20A", fet), ("24V fan switch N-MOSFET", fet), ("MOSFET for the 48V bus", fet), ("60V 320mA N-channel", "MOSFET N-CH 50V 220MA SOT323"),    # (what it is for; a variant's)
                       ("Schottky 40V 1A", diode), ("Zener 12V", "DIODE ZENER 5.1V 500MW SOD123"), ("TVS 24V", "TVS DIODE 12VWM 19.9VC SMA"), ("Buck 5A", "3A and 5A versions, buck converter"),
                       ("driver 600V", "IC GATE DRVR HALF-BRIDGE 200V 8SOIC"), ("fuse 3A 63V", "FUSE BRD MNT 3A 32VAC/63VDC 1206"), ("fuse 250V", "FUSE GLASS 3A 250VAC 5X20MM"), ("relay 250V", "RELAY GEN PURPOSE SPDT 5A 120V"), ("op amp 36V", "IC OPAMP GP 2 CIRCUIT 5V")):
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


# ------------------------------------------------------------------ new parts and new words (stress test 2026-12-23 22:14Z: 51 of 250 wrong lines out, 13 of 358 right ones held)
def test_the_words_of_other_languages_are_read_in_english():
    """A 'P-Kanal MOSFET', a '四运放' and a 'стабилитрон 3,3В' said nothing to any rule. English words stay as they are."""
    from ecadlib.part_words import english
    for text, words in (("P-Kanal MOSFET", "P-channel MOSFET"), ("canal P MOSFET", "P-channel MOSFET"), ("MOSFET canal N 60V", "MOSFET N-channel 60V"), ("P沟道 MOS管", "P-channel MOSFET"), ("n-канальный", "n-channel"),
                        ("vierfach OPV", "quad op amp"), ("四运放", "quad op amp"), ("Doppel-OPV", "dual op amp"), ("comparateur double", "comparator double"), ("双路比较器", "dual comparator"), ("двойной компаратор", "dual comparator"),
                        ("ODER-Gatter", "OR gate"), ("UND-Gatter vierfach", "AND gate quad"), ("与非门", "NAND gate"), ("或非门", "NOR gate"), ("与门", "AND gate"), ("элемент И-НЕ", "элемент NAND gate"),
                        ("Z-Diode 12V", "Zener diode 12V"), ("стабилитрон 3,3В", "Zener diode 3,3V"), ("稳压二极管 5.1V", "Zener diode 5.1V"), ("diodo zener 5V1", "Zener diode 5V1"), ("5В стабилизатор", "5V voltage regulator"),
                        ("Spannungsregler 5V", "voltage regulator 5V"), ("Régulateur 1,8V", "voltage regulator 1,8V"), ("потенциометр 10k", "potentiometer 10k"), ("Widerstand 10k 1%", "resistor 10k 1%"), ("резистор 10 кОм", "resistor 10kohm"),
                        ("конденсатор 100 нФ 16 В", "capacitor 100nF 16V"), ("贴片电容 100nF", "SMD capacitor 100nF"), ("压敏电阻", "varistor"), ("热敏电阻 10k", "thermistor 10k"), ("可调电阻", "potentiometer"), ("bidirektionale TVS-Diode", "bidirectional TVS-Diode"),
                        ("Treiber für Relais", "relay driver"), ("драйвер двигателя", "motor driver"), ("LDO für den ESP32", "LDO for den ESP32"), ("Echtzeituhr", "real-time clock"), ("Schieberegister", "shift register"), ("Ruecksetzbare Sicherung", "resettable fuse"), ("Operationsverstaerker", "op amp"), ("晶体管 NPN", "transistor NPN"), ("晶体 16MHz", "crystal 16MHz")):
        assert " ".join(english(text).split()) == words, (text, english(text))
    for text in ("op amp for ADC", "LDO 3.3V 600mA", "PIN header 1x4", "low on-resistance MOSFET", "Sensor AOP605", "USB Type C connector", "OR-ing diode", "con 2x5", "10k 1%", "2N3904", "MIT license", "5 выводов", "AND gate", "Transistor-Array",
                 "fusible resistor 10R", "single supply, rail to rail", "Et al", "portable", "quartz crystal", "LED driver", "double row header"):
        assert english(text) == text, (text, english(text))


KICAD = {"BSS138": "Transistor FET ; 50V Vds, 0.22A Id, N-Channel MOSFET, SOT-23 ; N-Channel MOSFET ; BSS138", "LDO": "Regulator Linear ; 600mA low dropout linear regulator, with enable pin, 3.3V fixed positive output, SOT-23-5 ; linear regulator ldo fixed positive ; AP2112K-3.3",
         "AND": "74xGxx ; Single AND Gate, Low-Voltage CMOS ; Single Gate AND LVC CMOS ; 74LVC1G08", "BUFFER": "74xGxx ; Single Buffer Gate Tri-State, Low-Voltage CMOS ; Single Gate Buff Tri-State LVC CMOS ; 74LVC1G125",
         "TL072": "Amplifier Operational ; Dual Low-Noise JFET-Input Operational Amplifiers, DIP-8/SOIC-8 ; dual opamp ; TL072", "TVS": "Diode ; 400W unidirectional Transient Voltage Suppressor, 24.0Vr, SMA(DO-214AC) ; unidirectional diode TVS voltage suppressor ; SMAJ24A",
         "TXS": "Logic LevelTranslator ; Bidirectional  level-shifting voltage translator, TSSOP-20 ; 8-bit ; TXS0108EPW", "ULN": "Transistor Array ; High Voltage, High Current Darlington Transistor Arrays, SOIC16/SOIC16W/DIP16/TSSOP16 ; darlington transistor array ; ULN2003A",
         "INA": "Sensor Energy ; Zero-Drift, Bidirectional Current/Power Monitor (0-26V) With I2C Interface, SOIC-8 ; ADC I2C 16-Bit Oversampling Current Shunt ; INA219AxD", "RTC": "Timer RTC ; ±5ppm, I2C Real-Time Clock SOIC-8 ; RTC TCXO Realtime Time Clock MEMS I2C ; DS3231MZ",
         "BME": "Sensor ; 3-in-1 sensor, humidity, pressure, temperature, I2C and SPI interface, 1.71-3.6V, LGA-8 ; Bosch pressure humidity temperature environment ; BME280", "OR": "Power Management ; Low Loss PowerPath Controller, TSOT-23-6 ; ideal-diode or-ing ; LTC4412xS6",
         "JFET": "Transistor FET ; 20mA Id, 25V Vgs, N-Channel JFET Transistor, TO-92 ; N-Channel JFET Transistor ; 2N3819", "EFUSE": "Power Management ; 5V/12V eFuse Protection Switch (VSON-10) ; efuse protection switch ; TPS2592xx",
         "CODEC": "Audio ; Portable Internet Audio CODEC with Headphone Driver and Programmable Sample Rates, SSOP-28 ; wolfson stereo audio codec adc dac headphone ; WM8731SEDS",
         "PUMP": "Regulator SwitchedCapacitor ; Unregulated 60-mA Charge Pump Voltage Inverter with Variable Switching Frequency, SOT-23-5 ; unregulated charge pump inverter ; TPS60400DBV", "BUCK": "Regulator Switching ; 3A Step-Down Voltage Regulator, SOT-23-6 ; step-down buck dc-dc ; AP62300",
         "ZENER": "Diode ; 500mW Zener Diode, SOD-123F ; zener diode ; BZT52Bxx", "LM339": "Comparator ; Quad Differential Comparators, SOIC-14/TSSOP-14 ; cmp open collector ; LM339", "PNP": "Transistor BJT ; -0.2A Ic, -40V Vce, Small Signal PNP Transistor, SOT-23 ; PNP Transistor ; MMBT3906"}


def _says(text, facts):
    from ecadlib import order_codes as OC, part_kinds as PK
    return OC.other_kind(text, facts) or " / ".join(PK.apart(text, facts) or ())


def test_what_kicad_says_of_the_part_goes_before_what_its_library_holds():
    """A 'D flip-flop' is in the same library as an AND gate, a 'temperature sensor' as a current monitor, an 'EEPROM' as a clock chip: each went out."""
    for part, texts in (("AND", ("D flip-flop", "buffer tri-state", "ODER-Gatter", "与非门", "UND-Gatter vierfach", "shift register", "8:1 multiplexer", "quad AND gate", "XOR")), ("BUFFER", ("AND gate", "D flip-flop")),
                        ("INA", ("temperature sensor", "accelerometer", "EEPROM", "RTC")), ("RTC", ("EEPROM 32kbit", "op amp", "crystal", "temperature sensor only")), ("LDO", ("buck 3.3V", "charge pump", "DC-DC converter 5V", "boost 5V", "Triac")),
                        ("BUCK", ("LDO 3.3V", "boost 5V", "charge pump")), ("TL072", ("audio codec", "vierfach OPV", "四运放", "comparator dual", "Komparator", "EEPROM", "fuse", "microphone")), ("CODEC", ("op amp", "LDO")),
                        ("BSS138", ("IGBT", "N-JFET", "Triac", "P-Kanal MOSFET", "P沟道 MOS管", "МОП-транзистор p-канальный", "canal P MOSFET", "load resistor", "shift register", "gate resistor", "thyristor", "PTC fuse")),
                        ("JFET", ("N-MOSFET", "IGBT", "P-channel JFET")), ("ULN", ("shift register", "op amp", "H-bridge driver IC, MOSFET", "RS-232 transceiver", "resistor array")), ("TVS", ("fuse", "MOV varistor", "bidirectional", "LED", "PTC resettable fuse")),
                        ("TXS", ("I/O expander I2C", "op amp", "shift register 8 bit", "RS485 transceiver", "ADC 8 channel")), ("ZENER", ("photodiode", "Schottky", "Triac")), ("PNP", ("NPN型三极管", "транзистор NPN", "N-Kanal", "IGBT")),
                        ("LM339", ("comparateur double", "2-fach Komparator", "quad op amp", "shift register")), ("BME", ("current monitor", "op amp", "RTC")), ("EFUSE", ("LDO", "op amp"))):
        for text in texts:
            assert _says(text, KICAD[part]), (part, text)


def test_right_words_in_any_language_hold_nothing():
    """What the same test's right lines say, and what a part of the kind is there for."""
    for part, texts in (("AND", ("logic", "AND2", "UND-Gatter", "Logikgatter", "与门", "power-good AND", "enable gating", "reset combine (OR of active-low signals)", "single 2-input AND", "IC GATE AND 1CH 2-INP SOT23-5")),
                        ("BUFFER", ("tri-state buffer", "logic gate", "line driver", "level shifter", "Puffer")), ("INA", ("current sensor", "battery current shunt amp", "Strommessung", "ADC for current", "измерение тока", "zero-drift I2C", "voltage monitor", "sensor")),
                        ("RTC", ("Echtzeituhr", "часы реального времени", "I2C clock with battery backup", "RTC with temperature sensor", "timekeeping", "oscillator")), ("LDO", ("LDO for 1.8V core supply rail input", "Spannungsregler 3,3V", "Festspannungsregler 3,3V", "power supply for ESP32", "regulator")),
                        ("TL072", ("audio preamp", "OPV 2-fach", "Doppel-OPV", "headphone buffer", "mic amp", "JFET opamp", "active crossover", "2x op amp", "current sense amplifier", "microphone amplifier")), ("CODEC", ("stereo codec", "audio DAC", "ADC")),
                        ("BSS138", ("N-Kanal MOSFET, Pegelwandler", "level shift FET", "relay driver", "LED switch", "NMOS", "Schalter für 5V", "gate pulldown for P-MOSFET Q3", "Transistor", "Treiber für Relais")),
                        ("ULN", ("LED driver", "relay driver", "Treiber für Relais", "stepper driver", "motor driver", "7x NPN darlington", "Transistor-Array", "solenoid driver 50V 500mA", "NPN array")),
                        ("TVS", ("Suppressordiode 24V", "TVS-Diode", "surge protection 24V input", "Transil", "ESD", "unidirectional TVS", "Zener")), ("TXS", ("8ch translator open drain", "Pegelwandler", "voltage translator 1.8V to 3.3V", "bus buffer", "I2C/SPI level shifting", "8-bit level translator")),
                        ("ZENER", ("Z-Diode 5,1V", "gate clamp", "diode", "стабилитрон", "稳压二极管", "overvoltage protection 5V rail")), ("LM339", ("4-fach Komparator", "компаратор", "window comparator", "Komparator für Lüfter", "quad comp", "overvoltage detect")),
                        ("BME", ("temperature sensor", "humidity sensor", "pressure sensor", "Drucksensor", "environmental sensor", "Sensor")), ("OR", ("ideal diode controller", "OR-ing controller", "power path")), ("PUMP", ("inverter", "charge pump", "DC-DC converter", "-5V regulator")),
                        ("EFUSE", ("eFuse", "e-fuse", "load switch", "hot swap", "electronic fuse", "fuse")), ("PNP", ("PNP-Transistor", "bipolar", "high side switch", "Transistor PNP, drives NPN Q6", "BJT")), ("JFET", ("FET", "N-channel FET", "transistor", "N-Kanal JFET"))):
        for text in texts:
            assert not _says(text, KICAD[part]), (part, text, _says(text, KICAD[part]))


def test_two_kinds_of_field_effect_transistor_and_of_gate():
    from ecadlib import part_kinds as PK
    for said, known in (("N-JFET", "N-Channel MOSFET"), ("IGBT", "N-Channel MOSFET"), ("N-MOSFET", "N-Channel JFET Transistor"), ("Triac", "N-Channel MOSFET"), ("thyristor", "Triac, TO-220"), ("NPN", "N-Channel IGBT Power Transistor"),
                        ("tri-state buffer", "Single AND Gate"), ("AND gate", "Single Buffer Gate Tri-State")):
        assert PK.apart(said, known), (said, known)
    for said, known in (("JFET op amp", "Dual Low-Noise JFET-Input Operational Amplifiers"), ("N-FET", "N-Channel JFET Transistor"), ("IGBT driver", "High side gate driver, MOSFET and IGBT"), ("MOSFET driver", "MOSFET and IGBT gate driver"),
                        ("HEXFET", "P-Channel HEXFET Power MOSFET"), ("tri-state buffer", "Single Buffer Gate Tri-State"), ("3-state output", "Octal D-type latch, 3-State")):
        assert not PK.apart(said, known), (said, known, PK.apart(said, known))


# ------------------------------------------------------------------ a line put right, a second line, KiCad not answering
def _again(d, *rows, http=None, head=HEAD):
    """(status, what held it) of a one-part list, run in one folder; a second call is the same list run again as it is then."""
    item, = TL.run(d, http or TL.FakeHTTP(syms=SYMS), "\n".join((head, *rows)) + "\n", sources=["kicad"])[0].values()
    return item["status"], " | ".join(map(str, item.get("hold_reasons") or []))


@lite
def test_a_line_put_right_is_released_and_one_left_as_it_is_says_the_same(tmp_path):
    """The hold was given when the part was built, by a cell the build does not depend on: put right, it stayed held for good (review 2026-12-23)."""
    right, typed = RIGHT.format("", ""), HEAD.replace("Remark", "Type")
    for i, (bad, good, head) in enumerate(((RIGHT.format("LM339", ""), RIGHT.format("LM393", ""), HEAD), (RIGHT.format("LM339", ""), right, HEAD), (RIGHT.format("", "use LM339"), right, HEAD),
                                           (RIGHT.format("", "TSSOP"), right, HEAD), (right.replace("U1,", "Q1,"), right, HEAD), (RIGHT.format("", "op amp"), RIGHT.format("", "comparator"), typed))):
        d = tmp_path / str(i)
        d.mkdir()
        first, second = _again(d, bad, head=head), _again(d, bad, head=head)
        assert first[0] == "held" and first == second, (bad, first, second)
        assert _again(d, good, head=head) == ("ready", "") == _again(d, good, head=head), (bad, _again(d, good, head=head))
        assert _again(d, bad, head=head)[0] == "held" and _again(d, good, head=head)[0] == "ready", bad


@lite
def test_a_remark_on_the_second_line_of_a_part_is_read(tmp_path):
    other = "U2,1,LM393,SOIC-8_3.9x4.9mm_P1.27mm,Texas Instruments,LM393,Dual comparator,,{}"
    for i, (remark, held) in enumerate((("use LM339", True), ("quad", True), ("TSSOP", True), ("near the connector", False), ("LM311 if out of stock", False))):
        (tmp_path / str(i)).mkdir()
        status, why = _again(tmp_path / str(i), RIGHT.format("", ""), other.format(remark))
        assert (status == "held") == held and (not held or "BOM line U2" in why), (remark, status, why)


@lite
def test_a_finished_part_waits_for_kicad_to_compare_its_symbol(tmp_path):
    """The library of an older ecadlib, updated while KiCad's does not answer: released parts were held, and ready again on the next run."""
    import json

    class Silent(TL.FakeHTTP):
        def get(self, url, headers=None, **kw):
            if any(name in url for name in ("LM2903", "LM339")):
                self.calls.append(url)
                return TL.Response(0, "", error="timed out")
            return super().get(url, headers, **kw)
    drawn, state = RIGHT.format("LM2903", ""), tmp_path / "out" / "librarian_state.json"
    assert _again(tmp_path, drawn)[0] == "ready"
    for forget in (("drawn",), ("drawn", "given")):                                    # (0.4.1 kept neither)
        kept = json.loads(state.read_text())
        for st in kept.values():
            for k in forget:
                st.pop(k, None)
        state.write_text(json.dumps(kept))
        assert _again(tmp_path, drawn, http=Silent(syms=SYMS)) == ("ready", ""), forget
        assert _again(tmp_path, drawn) == ("ready", "")
    for d in ("new", "changed"):
        (tmp_path / d).mkdir()
    assert _again(tmp_path / "changed", drawn) == ("ready", "")
    assert "could not be compared" in _again(tmp_path / "changed", RIGHT.format("LM339", ""), http=Silent(syms=SYMS))[1]          # (a name the line did not have)
    status, why = _again(tmp_path / "changed", RIGHT.format("LM339", ""))
    assert status == "held" and "symbol LM339" in why and "could not be compared" not in why, why
    assert _again(tmp_path / "changed", drawn) == ("ready", "")
    assert "could not be compared" in _again(tmp_path / "new", drawn, http=Silent(syms=SYMS))[1] and _again(tmp_path / "new", drawn) == ("ready", "")


@lite
def test_a_symbol_with_its_makers_pin_names_is_compared_by_kicads_own(tmp_path, monkeypatch):
    """A ULN2003A whose symbol took TI's names (1B for KiCad's I1) was held beside KiCad's ULN2003: 'its pin 1 is I1, not 1B'."""
    from ecadlib import librarian as L
    compare = L.Run.drawn_as
    http = TL.FakeHTTP(syms={k: v.replace('"P1"', '"I1"').replace('"P8"', '"O1"') for k, v in SYMS.items()})

    def named_first(run, st, ln, finished=False):
        if not st["symbol"].get("pin_names"):
            assert run.write_pin_names(st, {"1": "1B", "8": "1C"}) and run.symbol_pins(st)["1"] == "1B"
        compare(run, st, ln, finished)
    monkeypatch.setattr(L.Run, "drawn_as", named_first)
    for name, held in (("LM2903", False), ("LM339", True)):
        (tmp_path / name).mkdir()
        for _ in range(2):
            status, why = _again(tmp_path / name, RIGHT.format(name, ""), http=http)
            assert (f"drawn with the symbol {name}" in why) == held == (status == "held"), (name, status, why)


# ------------------------------------------------------------------ general symbols and a family's name
def test_kicads_general_symbols_are_compared_by_kind_only():
    from ecadlib import librarian as L, kicad_import as K
    tvs = "Diode ; 24V unidirectional TVS diode, SMB ; diode TVS ; SMBJ24A"
    seen = {"Device:D_TVS": TL.ksym("D_TVS", ["A1", "A2"], "D", desc="Bidirectional transient-voltage-suppression diode"),
            "Device:Q_NPN": TL.ksym("Q_NPN", ["B", "C", "E"], "Q", desc="NPN bipolar junction transistor"),
            "Device:Q_NPN_EBC": TL.ksym("Q_NPN_EBC", ["1", "2", "3"], "Q", desc="NPN transistor, emitter/base/collector").replace('"P1"', '"E"').replace('"P2"', '"B"').replace('"P3"', '"C"')}
    http = TL.FakeHTTP(syms=seen)
    differs = lambda ref, pins, facts: L.drawn_differs(K.load_symbol(ref, http)[0], ref, pins, facts)
    assert differs("Device:D_TVS", {"1": "K", "2": "A"}, tvs) == ""
    assert differs("Device:D_TVS", {"1": "K", "2": "A"}, "Diode ; Schottky diode, SMB ; diode Schottky ; SS34")
    npn = "Transistor BJT ; 200mA Ic, 40V Vce, Small Signal NPN Transistor, SOT-23 ; NPN ; MMBT3904"
    assert differs("Device:Q_NPN", {"1": "B", "2": "E", "3": "C"}, npn) == ""
    assert differs("Device:Q_NPN", {"1": "B", "2": "E", "3": "C"}, npn.replace("NPN", "PNP"))
    assert differs("Device:Q_NPN_EBC", {"1": "B", "2": "E", "3": "C"}, npn)                                # (its pins are numbered, and others)


def test_a_sockets_shell_is_no_contact_whatever_its_number():
    """KiCad's USB_B_Micro has the shell as SH, the symbol made for its older lands as 6 and SH: '6 pins, not 7' on two real lines."""
    from ecadlib import librarian as L, kicad_import as K, stdparts as SP
    names = {"1": "VBUS", "2": "D-", "3": "D+", "4": "ID", "5": "GND"}
    text = TL.ksym("USB_B_Micro", [*names, "SH"], "J", desc="USB Micro Type B connector").replace('"PSH"', '"Shield"')
    for n, name in names.items():
        text = text.replace(f'"P{n}"', f'"{name}"')
    http = TL.FakeHTTP(syms={"Connector:USB_B_Micro": text})
    differs = lambda pins: L.drawn_differs(K.load_symbol("Connector:USB_B_Micro", http)[0], "Connector:USB_B_Micro", pins, None)
    for key in ("USB_Micro-B_Receptacle", "USB_Micro-B_Receptacle_Shell6", "USB_Micro-B_Receptacle_Shell6_SH"):
        assert differs({p[0]: p[1] for p in SP.SYMBOLS_USB[key][4]}) == "", key
    assert differs({**names, "6": "VBUS", "7": "GND"}) and differs({**names, "4": "GND", "5": "ID"}) and differs({n: names[n] for n in "123"})


@lite
def test_a_familys_name_is_no_other_part_and_vi_is_the_input(tmp_path):
    reg = lambda name, desc, names: TL.ksym(name, ["1", "2", "3"], footprint=SO8, datasheet="https://www.ti.com/lit/ds/symlink/x.pdf", desc=desc).replace(
        '"P1"', f'"{names[0]}"').replace('"P2"', f'"{names[1]}"').replace('"P3"', f'"{names[2]}"')
    syms = {"Regulator_Linear:XY1117-3.3": reg("XY1117-3.3", "1A Low Dropout regulator, positive, 3.3V fixed output, SOIC-8", ("GND", "VO", "VI")),
            "Regulator_Linear:XY1117": reg("XY1117", "1A Low Dropout regulator, positive, adjustable output, SOIC-8", ("ADJ", "VO", "VI")),
            "Regulator_Linear:XY1117-5.0": reg("XY1117-5.0", "1A Low Dropout regulator, positive, 5.0V fixed output, SOIC-8", ("GND", "VO", "VI")),
            "Regulator_Linear:ZQ1117-3.3": reg("ZQ1117-3.3", "800mA Low Dropout regulator, positive, 3.3V fixed output, SOIC-8", ("GND", "VOUT", "IN")),
            "Regulator_Linear:ZR1117-3.3": reg("ZR1117-3.3", "800mA Low Dropout regulator, positive, 3.3V fixed output, SOIC-8", ("IN", "GND", "OUT"))}
    line = "U1,1,XY1117-3.3,SOIC-8_3.9x4.9mm_P1.27mm,Texas Instruments,XY1117-3.3,LDO 3.3V,{},"
    for i, (name, held) in enumerate((("XY1117", False), ("ZQ1117-3.3", False), ("XY1117-5.0", True), ("ZR1117-3.3", True))):
        (tmp_path / str(i)).mkdir()
        status, why = _again(tmp_path / str(i), line.format(name), http=TL.FakeHTTP(syms={**SYMS, **syms}))
        assert (f"drawn with the symbol {name}" in why) == held, (name, status, why)


def test_a_general_symbol_beside_a_part_of_another_library():
    """R drawn for a BSS138, an LED for an LM393; what stands on such letters in 589 real lists is in no list of its own."""
    from ecadlib import part_kinds as PK
    for name, built in (("R", "kicad:Transistor_FET:BSS138"), ("C_Small", "kicad:Comparator:LM393"), ("LED", "kicad:Comparator:LM393"), ("D_Schottky", "kicad:Transistor_FET:BSS138"), ("Q_NPN_BEC", "kicad:Diode:BAT54S"),
                        ("L", "kicad:Regulator_Linear:AMS1117-3.3"), ("Crystal", "kicad:MCU_ST_STM32F1:STM32F103C8Tx")):
        assert PK.drawn_apart(name, built), (name, built)
    for name, built in (("D_Schottky", "kicad:Diode:BAT54"), ("LED", "kicad:LED:WS2812B"), ("Q_NMOS_GSD", "kicad:Transistor_FET:AO3400A"), ("L", "kicad:Transformer:ADTT1-1"), ("D_Zener", "kicad:Reference_Voltage:TL431DBZ"),
                        ("LM393", "kicad:Comparator:LM393"), ("Basic", "kicad:Comparator:LM393"), ("LED", "kicad:Device:LED"), ("R", "local:Mine:R0603"), ("R", "")):
        assert not PK.drawn_apart(name, built), (name, built)


def test_a_diode_with_a_general_symbol_on_a_chips_designator():
    """281 diodes, 444 LEDs, 13 transistors and 60 crystals of real lists: none on another's letter."""
    from ecadlib import librarian as L
    for source, ref, held in (("standard:D_TVS", "R3", True), ("standard:D_TVS", "Q3", True), ("standard:D_Schottky", "U3", True), ("standard:D_Zener", "U1", True), ("kicad:Device:LED", "R5", True), ("standard:Q_NMOS_GSD", "D4", True), ("standard:D_TVS", "D3", False), ("standard:D_TVS", "TVS1", False),
                              ("kicad:Device:LED", "D5", False), ("kicad:Device:LED", "LED2", False), ("kicad:Device:Crystal", "Y1", False), ("kicad:Device:Crystal", "X1", False), ("standard:Q_NPN_BEC", "Q2", False)):
        why = L.designator_clash({"symbol": {"source": source}}, {"designator": ref, "mpn": "ZZTOP24A", "value": "x"})
        assert bool(why) == held, (source, ref, why)
    assert L.designator_clash({"symbol": None}, {"designator": "U3", "mpn": "1N4148W-7-F", "value": "x"})                      # (no symbol was found: KiCad knows its number)
    # real lists put a protection diode on U as often as on D (USBLC6, PESD5V0L2BT, ESD122), so it is no contradiction there (ESDALC6V1-1U2 on U136)
    facts = lambda name, says: {"symbol": {"source": f"kicad:Diode:{name}"}, "order_code": {"symbol": f"Diode:{name}", "mpn": name, "code": "", "facts": says}}
    for st, mpn, held in (({"symbol": {"source": "standard:D_TVS"}}, "ESDALC6V1-1U2", False), ({"symbol": {"source": "standard:D_TVS_Dual_AAC"}}, "PESD5V0L2BT", False),
                          (facts("ESD9B5.0ST5G", "ESD protection diode, 5.0Vrwm, SOD-923 diode TVS thyrector"), "ESD9B5.0ST5G", False),
                          (facts("BAT54S", "Dual schottky barrier diode, in series, SOT-23 schottky diode"), "BAT54S", True)):
        why = L.designator_clash(st, {"designator": "U136", "mpn": mpn, "value": "x"})
        assert bool(why) == held, (st, why)
        assert "TVS" not in L.designator_clash(st, {"designator": "R3", "mpn": mpn, "value": "x"}).replace(mpn, ""), st
    # 8,418 released resistors, capacitors and fuses of real lists: a 0 ohm link in place of a coil or a diode, a load resistor RL4, a capacitor C_D1
    r, c, f = ("kicad:Device:R_US", "RC0603FR-0710KL", "10k"), ("kicad:Device:C", "GRM188R71C104KA01D", "100nF"), ("standard:Polyfuse", "MF-MSMF050-2", "0.5A")
    zero = ("kicad:Device:R_US", "RC0603JR-070RL", "0R")
    for (source, mpn, value), ref, held in ((r, "U7", True), (r, "Q3", True), (r, "Y1", True), (c, "U6", True), (c, "FB8", True), (c, "J2", True), (f, "R22", True), (f, "U4", True), (r, "R1, R2", False), (r, "RL4", False), (r, "L3", False),
                                            (r, "RSENSE1", False), (c, "C_D1,C_D2", False), (c, "CIN1", False), (f, "F1", False), (zero, "J5", False), (zero, "U3", False), (zero, "L1", False)):
        why = L.designator_clash({"symbol": {"source": source}}, {"designator": ref, "mpn": mpn, "value": value})
        assert bool(why) == held, (source, ref, why)


def test_a_passive_described_as_nothing_but_another_kind():
    """5,934 different texts beside passives, diodes, LEDs and connectors of real lists: none of a released part is held."""
    from ecadlib import part_kinds as PK
    for symbol, texts in (("R_US", ("NTC thermistor", "thermistor NTC", "varistor 14V", "potentiometer", "trimmer 10k", "crystal", "diode", "relay", "buck converter", "voltage reference", "flash memory", "fuse 1A", "Schottky diode 40V 1A", "LED red 0603",
                                    "IR LED 940nm", "op amp", "MOSFET N-CH 60V 300MA SOT23", "USB load switch", "Кварц 16МГц")),
                          ("C", ("crystal", "diode", "varistor", "relay", "ferrite bead")), ("Fuse", ("TVS", "ferrite bead", "resistor", "diode")), ("Polyfuse", ("NTC thermistor", "varistor")),
                          ("Crystal", ("capacitor", "resistor", "MCU")), ("FerriteBead", ("fuse", "resistor 120R")), ("L", ("crystal", "transformer", "buck")), ("LED", ("LED driver", "photodiode")), ("Conn_01x04", ("resistor", "crystal"))):
        for text in texts:
            assert PK.not_a(symbol, text), (symbol, text)
    for symbol, texts in (("R_US", ("RES 10K OHM 1% 1/10W 0603", "LDO input", "P-FET gate pull-up", "Comparator IN+ hysteresis", "LCD VCC = 5 V", "Heater LED resistor", "crystal load", "op amp gain", "ADC filter", "FPGA config", "USB D+ series", "for the crystal")),
                          ("C", ("LDO output", "MCU decoupling", "op amp supply", "crystal load", "buck boot", "CAP CER 0.1UF 16V X7R 0603")), ("Fuse", ("FUSE BRD MNT 3A 32VAC 63VDC 1206", "USB fuse")), ("Polyfuse", ("PTC RESET FUSE 13.2V 500MA 1812", "PTC thermistor")),
                          ("Crystal", ("resonator 12MHz", "oscillator 12MHz", "MCU crystal")), ("FerriteBead", ("inductor 10uH", "USB filter")), ("L", ("buck converter inductor", "common mode choke")), ("LED", ("power LED", "IR LED 940nm", "status")),
                          ("Conn_01x04", ("Thermistor", "relay", "OLED", "GPS antenna", "LED strip")), ("LM393", ("resistor",))):
        for text in texts:
            assert not PK.not_a(symbol, text), (symbol, text, PK.not_a(symbol, text))


# ------------------------------------------------------------------ short remarks, and other languages beside a part number
def test_a_figure_is_a_remark_under_a_title_for_remarks_or_when_it_is_told():
    """Real lists have 'Stock: 5.2K' beside a 10k and 'Case Code (Metric): 0603' beside an 0201."""
    from ecadlib import part_kinds as PK
    for text, title in (("5 V", "Notes"), ("must be 50V", ""), ("use 1uF", "Assembly"), ("0805", "Remark"), ("change to 0805", ""), ("quad", ""), ("NAND", ""), ("AND gate", ""), ("wrong part, needs P channel version", ""),
                        ("falsch, N-Kanal", ""), ("50V", "Bemerkung"), ("应为 5V", "备注")):
        assert PK.statement(text, title) == (PK.plain(text).strip(), ""), (text, title, PK.statement(text, title))
    for text, title in (("5.2K", "Stock"), ("0603", "Case Code (Metric)"), ("2.7V", "Max Supply Voltage"), ("6V", "Voltage - Breakdown (Min)"), ("R0402_12k10", "Name"), ("dual sourced", "Notes"), ("not P-channel", "Notes"), ("and", "Notes"), ("50", "Notes")):
        assert not PK.statement(text, title), (text, title, PK.statement(text, title))


@lite
def test_a_remark_with_a_figure_or_a_count_holds_the_line_it_contradicts(tmp_path):
    r = "R1,1,10k,R_0603_1608Metric,Yageo,RC0603FR-0710KL,Resistor 10k 1% 0603,,{}"
    rows = [(r.format("0805"), True), (r.format("use 4.7k"), True), (r.format("0603"), False), (r.format("10k"), False), (r.format("use 10k"), False), (RIGHT.format("", "quad"), True), (RIGHT.format("", "must be dual"), False)]
    for (status, why), (row, held) in zip(_built(tmp_path, *(row for row, _ in rows)), rows):
        assert (status == "held") == held, (row, status, why)
    (tmp_path / "stock").mkdir()
    for (status, why), cell in zip(_built(tmp_path / "stock", r.format("5.2K"), r.format("1608"), head=HEAD.replace("Remark", "Stock")), ("5.2K", "1608")):
        assert status == "ready", (cell, why)


def test_the_part_number_is_compared_with_words_of_other_languages():
    from ecadlib import mpn_decode as MD
    zener, reg = {"designator": "D1", "mpn": "BZT52C5V1-7-F"}, {"designator": "U1", "mpn": "AMS1117-3.3"}
    for line, desc, wrong in ((zener, "стабилитрон 3,3В", True), (zener, "Z-Diode 12V", True), (zener, "Z-Diode 5,1V", False), (zener, "стабилитрон 5,1В", False), (reg, "стабилизатор 5В", True), (reg, "Festspannungsregler 3,3V", False),
                              (reg, "LDO for 1.8V core supply rail input", False), (reg, "LDO 1.8V", True), ({"designator": "D2", "mpn": "BAV99"}, "gemeinsame Kathode", True)):
        assert bool(MD.words_clash(dict(line, description=desc)) or MD.wiring_clash(dict(line, description=desc))) == wrong, (line["mpn"], desc)


def test_a_passive_and_an_led_described_in_another_language():
    from ecadlib import librarian as L
    from ecadlib.part_words import english
    item = {"folder": "Library/Resistors"}
    for desc, wrong in (("Kondensator 10k", True), ("конденсатор", True), ("电容", True), ("Widerstand 10k", False), ("резистор 10кОм", False)):
        assert bool(L.kind_clash(item, {"description": desc})) == wrong, desc
    for text, said in (("rote LED 0603", "red LED 0603"), ("LED grün", "LED green"), ("红色发光二极管", "red LED"), ("светодиод зелёный", "LED green"), ("红外发射管 LED", "infrared 发射管 LED"), ("CONN HEADER VERT 2POS", "CONN HEADER VERT 2POS"),
                       ("ROT ENCODER", "ROT ENCODER"), ("蓝牙模块", "蓝牙模块"), ("Кварц 16МГц", "crystal 16MHz")):
        assert english(text) == said, (text, english(text))


# ------------------------------------------------------------------ passives, whose number states their value
@lite
def test_a_value_cell_that_holds_the_number_leaves_the_description_to_compare(tmp_path):
    """A list with the part number under Value and under MPN: '22k' beside a 10k's number was compared with nothing."""
    r, c = "R{0},1,RC0603FR-0710KL,R_0603_1608Metric,Yageo,RC0603FR-0710KL,{1},,{2}", "C{0},1,GRM188R71C104KA01D,C_0603_1608Metric,Murata,GRM188R71C104KA01D,{1},,{2}"
    u = "R{0},1,0603WAF1002T5E,R_0603_1608Metric,UNI-ROYAL,0603WAF1002T5E,{1},,{2}"
    z = "R{0},1,RC0603JR-070RL,R_0603_1608Metric,Yageo,RC0603JR-070RL,{1},,{2}"
    rows = [(r, "RES 22K OHM 1% 1/10W 0603", "", True), (r, "22k", "", True), (r, "22 k", "", True), (r, "1 MOhm 1%", "", True), (r, "R 4k7 0603", "", True), (r, "", "use 22k", True), (r, "", "100R", True), (c, "1uF 16V", "", True),
            (c, "CAP 105 16V", "", True), (c, "", "use 1uF", True), (u, "100kΩ ±1%", "", True), (z, "10k", "", True), (z, "0R jumper", "use 10R", True),
            (r, "RES 10K OHM 1% 1/10W 0603", "", False), (r, "10 k 1%", "10k", False), (r, "pull-up", "", False), (c, "CAP CER 0.1UF 16V X7R 0603", "", False), (c, "CAP CER 104 16V", "use 100nF", False),
            (u, "10kΩ ±1%", "", False), (z, "RES 0 OHM JUMPER 1/10W 0603", "", False)]
    for i, (row, desc, note, held) in enumerate(rows):
        (tmp_path / str(i)).mkdir()
        [(status, why)] = _built(tmp_path / str(i), row.format(1, desc, note))
        assert ("names another value" in why) == held and (held or row is c or status == "ready"), (row[:24], desc, note, status, why)      # (no land for C here)


def test_what_an_leds_a_fuses_and_a_crystals_number_states():
    from ecadlib import mpn_decode as MD
    for kind, numbers in (("an LED", {"LTST-C190KRKT": "red", "LTST-C190TBKT": "blue", "859-LTST-C170TGKT": "green", "LTST-C191KFKT": "orange", "150060RS75000": "red", "150060YS75000": "yellow", "KT-0603R": "red", "19-217/GHC-YR1S2/3T": "green",
                                      "APT1608SURCK": "red", "KP-3216MGC": "green"}), ("a fuse", {"0466003.NR": 3, "0467005.NRHF": 5, "0451.500MRL": 0.5, "Littelfuse 0466002.NR": 2, "MF-MSMF050-2": 0.5, "1206L150THWR": 1.5, "0ZCG0260BF2B": 2.6}),
                          ("a crystal", {"ABLS-12.000MHZ-B4-T": 12e6, "7M-16.000MAAJ-T": 16e6, "7A-28.63636MAAJ-T": 28.63636e6, "FC-135 32.7680KA-AC0": 32768, "NX3225SA-16MHZ": 16e6, "NX2016SA-32M-EXS00A-CS06465": 32e6, "CSTNE8M00G55": 8e6, "XRCPB32M000F2P0R0": 32e6})):
        for number, what in numbers.items():
            assert MD.stated(number, kind) == {what}, (number, MD.stated(number, kind))
    for kind, number in (("an LED", "598-8150-107F"), ("an LED", "HSMH-C150"), ("a fuse", "PRG18BB330MS1RB"), ("a crystal", "X322516MLB4SI"), ("a crystal", "402C37.3728"), ("a crystal", "Q13FC13500004"), ("a resistor", "RC0603FR-0710KL")):
        assert not MD.stated(number, kind), (number, MD.stated(number, kind))


def test_two_cells_that_state_another_colour_current_or_frequency():
    from ecadlib import librarian as L
    led, fuse, ptc, xtal = "kicad:Device:LED", "standard:Fuse", "standard:Polyfuse", "standard:Crystal"
    for source, mpn, value, desc, held in (
            (led, "LTST-C190KRKT", "", "LED GREEN CLEAR 0603 SMD", True), (led, "150060GS75000", "150060GS75000", "blue", True), (led, "HSMH-C150", "RED", "LED GREEN 0603", True), (led, "", "LED_RED", "green LED", True),
            (led, "LTST-C190KRKT", "RED", "LED RED CLEAR 0603 SMD", False), (led, "LTST-C190KSKT", "", "amber LED", False), (led, "150060VS75000", "", "LED yellow-green", False), (led, "HSMH-C150", "", "power LED", False), (led, "", "RED/GREEN", "green LED", False),
            (fuse, "0466003.NR", "", "FUSE BRD MNT 5A 32VAC 1206", True), (fuse, "0466003.NR", "500mA", "", True), (fuse, "3413.0327.11", "3A", "fuse 1A", True), (fuse, "0466003.NR", "3A", "3 A fast", False), (fuse, "0466003.NR", "", "input fuse", False),
            (ptc, "MF-MSMF050-2", "", "PTC RESET FUSE 6V 2A 1812", True), (ptc, "MF-MSMF260-2", "", "Fuse PTC 2.6A (hold) 5.2A (trip) 6V 1812", False), (ptc, "MF-MSMF050-2", "500mA", "polyfuse 0.5A", False),
            (xtal, "ABLS-12.000MHZ-B4-T", "", "crystal 8MHz", True), (xtal, "ABLS-12.000MHZ-B4-T", "", "32.768kHz crystal", True), (xtal, "X322516MLB4SI", "16MHz", "CRYSTAL 25.0000MHZ 18PF SMD", True), (xtal, "X322516MLB4SI", "12M", "16 MHz", True),
            (xtal, "7M-16.000MEEQ-T", "7M-16.000MEEQ-T", "Crystal 16MHz 10ppm", False), (xtal, "TXC: 7A-28.63636MAAJ-T", "28.6363MHz / 18pF", "", False), (xtal, "NX2012SA-32.768K-STD-MUB-1", "32kHz", "", False), (xtal, "", "12MHz", "for the 868 MHz radio, 12 MHz", False),
            ("kicad:Device:R_US", "RC0603FR-0710KL", "10k", "LED red", False), ("kicad:Transistor_FET:AO3400A", "AO3400A", "3A", "5.7A", False)):
        why = L.figure_clash({"symbol": {"source": source}}, {"designator": "X1", "mpn": mpn, "value": value, "description": desc})
        assert bool(why) == held, (mpn, value, desc, why)


# ------------------------------------------------------------------ 568 more planted lines: the commonest kinds of part
@lite
def test_a_plain_resistors_number_goes_before_the_words(tmp_path):
    """'thermistor NTC' beside a Yageo RC0603 drew a thermistor and released it, and 'NTC divider' got no symbol at all."""
    r = "R1,1,{1},R_0603_1608Metric,Yageo,{0},{2},,{3}"
    ten, zero = ("RC0603FR-0710KL", "10k"), ("RC0603JR-070RL", "0")
    rows = [(ten, "thermistor NTC", "", "names a thermistor"), (ten, "varistor", "", "names a varistor"), (ten, "10k 1%", "0.1%", "asks for 0.1% tolerance"), (ten, "1% thermistor pull-up 0603 Basic", "", ""), (ten, "NTC divider", "", ""),
            (ten, "feedback divider top", "1%", ""), (zero, "0R jumper", "", ""), (zero, "RES 0 OHM JUMPER 1/10W 0603", "", "")]
    for (status, why), (part, desc, note, held) in zip(_built(tmp_path, *(r.format(*part, desc, note) for part, desc, note, _ in rows)), rows):
        assert status == ("held" if held else "ready") and held in why, (desc, note, status, why)


def test_what_an_led_a_fuse_a_bead_and_a_tvs_are_not():
    from ecadlib import librarian as L, mpn_decode as MD, part_kinds as PK
    st = lambda source: {"symbol": {"source": source}}
    for source, mpn, desc, held in (("standard:Polyfuse", "0466003.NR", "resettable fuse 3A", "is one that blows"), ("standard:Polyfuse", "MF-MSMF050-2", "PTC RESET FUSE 13.2V 500MA 1812", ""), ("standard:Fuse", "0466003.NR", "FUSE BRD MNT 3A 32VAC 1206", "")):
        why = L.figure_clash(st(source), {"mpn": mpn, "description": desc}) or ""
        assert held in why and bool(held) == bool(why), (mpn, desc, why)
    for source, line, held in (("kicad:Device:FerriteBead", {"mpn": "BLM18PG121SN1D", "description": "inductor 10uH"}, "is an inductance"), ("kicad:Device:FerriteBead", {"mpn": "BLM18PG121SN1D", "value": "120R@100MHz", "description": "FERRITE BEAD 120 OHM 0603 1LN"}, ""),
                               ("kicad:Device:LED", {"mpn": "LTST-C190KRKT", "description": "Zener"}, "names a Zener diode"), ("kicad:Device:LED", {"mpn": "LTST-C190KRKT", "description": "status LED"}, ""), ("kicad:Device:LED", {"mpn": "XPE2", "description": "white LED with Zener protection"}, "")):
        why = L.called_clash(st(source), line) or ""
        assert held in why and bool(held) == bool(why), (line, why)
    for mpn, desc, held in (("SMAJ24A", "TVS DIODE 5V 9.2V SMA", True), ("SMBJ16A", "TVS DIODE 5VWM 9.2VC SMB", True), ("SMAJ24A", "TVS DIODE 24V 38.9V SMA", False), ("SMBJ14A", "TVS DIODE 14VWM 23.2VC SMB", False),
                            ("P6KE18A", "TVS DIODE 15.3VWM 25.2VC DO15", False), ("SMAJ24A", "TVS 12V rail clamp 24V", False)):                                          # (P6KE: the breakdown voltage)
        assert bool(MD.words_clash({"mpn": mpn, "designator": "D1", "description": desc})) == held, (mpn, desc)
    assert PK.not_a("LED", "Schottky") and not PK.not_a("LED", "diode")


def test_a_bridge_a_varicap_and_a_darlington_are_no_plain_diode_or_transistor():
    plain, bridge = "Diode ; 75V 0.15A Fast Switching Diode, SOD-123 ; diode ; 1N4148W", "Diode Bridge ; Miniature Glass Passivated Single-Phase Surface Mount Bridge Rectifier ; bridge ; ABS10"
    npn, pair = "Transistor BJT ; 0.2A Ic, 40V Vce, Small Signal NPN Transistor, SOT-23 ; NPN Transistor ; MMBT3904", "Transistor BJT ; 1A Ic, 30V Vce, Darlington NPN Transistor, SOT-23 ; NPN ; BCV27"
    for text, facts, held in (("bridge rectifier 1A", plain, True), ("diode bridge", plain, True), ("Brückengleichrichter", plain, True), ("varicap", plain, True), ("bridge rectifier diode", plain, False), ("rectifier", plain, False), ("bridge rectifier", bridge, False),
                              ("diode bridge 1A", bridge, False), ("NPN Darlington", npn, True), ("NPN", npn, False), ("Darlington NPN", pair, False), ("NPN", pair, False)):
        assert bool(_says(text, facts)) == held, (text, facts[:20], _says(text, facts))


def test_a_connector_of_another_kind_series_or_pitch():
    """17,644 texts beside parts of real lists: 15 are taken for another connector's, none beside a part that was released."""
    from ecadlib import part_kinds as PK
    ph, usb, term, pins = ("Connector_JST:JST_PH_B4B-PH-K_1x04_P2.00mm_Vertical", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
                           "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical")
    for land, texts in ((ph, ("USB connector", "JST XH 4 pin", "4 pin 2.54mm header", "XH2.54", "microSD socket")), (usb, ("USB Micro-B", "RJ45 jack", "JST connector")), (term, ("terminal block 3.5mm pitch", "USB-C connector")), (pins, ("USB-A socket", "2.0mm pitch header"))):
        for text in texts:
            assert PK.other_connector("kicad:" + land, text), (land, text)
    for land, texts in ((ph, ("JST PH 4 pin", "CONN HEADER VERT 4POS 2MM", "battery connector", "B4B-PH-K-S", "4 pin connector for the USB board", "2.0mm")), (usb, ("USB-C receptacle", "USB Type-C 16 pin", "USB connector")), (term, ("screw terminal 5.08mm", "power in", "2 pos terminal 5mm")),
                        (pins, ("header 1x4 2.54mm", "4 pin header", "UART", "0.1in header")), ("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", ("USB connector",))):
        for text in texts:
            assert not PK.other_connector("kicad:" + land, text), (land, text, PK.other_connector("kicad:" + land, text))


def test_two_types_of_one_maker_a_letter_apart():
    from ecadlib import librarian as L, mpn_decode as MD
    for a, b in (("TXB0108", "TXS0108EPWR"), ("LM358", "LMV358IDR"), ("LMV321", "LM321MF")):
        assert L._one_makers(a, b) and "another part than its number" in (L.other_part_clash({}, {"mpn": b, "description": f"{a} something"}) or ""), (a, b)
    for a, b in (("NE555", "LM555CM"), ("L7805", "LM7805CT"), ("LM1117", "AMS1117-3.3"), ("74HC14", "SN74HC14D"), ("TPS54331", "TPS54331DR"), ("LM358", "LMV324")):
        assert not L._one_makers(a, b), (a, b)
    assert not MD.two_parts("NCP1117", "NCV1117ST33T3G") and MD.two_parts("NCP1117", "NCV1086")                                  # (onsemi's NCV is its NCP for cars)


def test_a_suppliers_order_code_that_holds_another_parts_name():
    from ecadlib import mpn_decode as MD
    for mpn, head, code, held in (("1N4148W", "DigiKey Part Number", "BAT54W-FDICT-ND", True), ("LM393", "Mouser Part Number", "595-NE555DR", True), ("CH340G", "Digikey", "FT232RL-REELCT-ND", True), ("LM393DR", "Mouser", "595-LM339DR", True),
                                  ("1N4148W", "DigiKey Part Number", "1N4148W-FDICT-ND", False), ("LM555CM", "Mouser", "595-NE555DR", False), ("MMBT3904", "DigiKey", "2N3904-ND", True), ("LM358DR", "DigiKey", "296-1014-1-ND", False),
                                  ("CP2102N-A02-GQFN24R", "Mouser", "634-CP2102NA02QFN24R", False), ("SS14", "Digi-Key", "F4201-ND", False)):
        why = MD.order_code_clash({"mpn": mpn, "value": mpn, "other_cells": f"{head}: {code}"})
        assert ("name two different parts" in why) == held, (mpn, code, why)


@lite
def test_a_remark_that_is_a_colour_or_a_sisters_number(tmp_path):
    """'red' under Notes beside a green LED, 'SMBJ24CA' beside an SMBJ24A, 'use 22k' beside a 10k (titles in other languages too)."""
    from ecadlib import part_kinds as PK
    row, tvs = "R1,1,10k,R_0603_1608Metric,Yageo,RC0603FR-0710KL,RES 10K 1% 0603,,{}", "D1,1,SMBJ24A,D_SMB,Littelfuse,SMBJ24A,TVS DIODE 24VWM 38.9VC SMB,,{}"
    for title in ("Remarque", "Bemerkung", "备注", "Observaciones"):
        (tmp_path / title).mkdir()
        for (status, why), held in zip(_built(tmp_path / title, *(row.format(r) for r in ("use 22k", "voir plan")), head=HEAD.replace("Remark", title)), (True, False)):
            assert ("names another value" in why) == held == (status == "held"), (title, why)
    (_, why), (_, own) = _built(tmp_path, tvs.format("SMBJ24CA"), tvs.format("SMBJ24A"))
    assert "remark 'SMBJ24CA' names SMBJ24CA, another part than its number SMBJ24A" in why and "names SMBJ24A" not in own, (why, own)
    for text, title in (("red", "Notes"), ("use green", ""), ("Green", "Color"), ("0.1%", "Remark")):
        assert PK.statement(text, title), (text, title)
    for text, title in (("orange", "Call sign"), ("Red", "Name"), ("10%", "Discount"), ("red wire", "Notes"), ("green or red", "Notes")):
        assert not PK.statement(text, title), (text, title)


# ------------------------------------------------------------------ columns of one figure, pins, mounting and output voltages (own trials 2026-12-23)
def test_a_column_of_one_figure_in_the_words_of_a_description():
    from ecadlib import param_columns as PC
    for title, cell, said in (("Output Voltage", "5V", "5V output"), ("Voltage - Output (Min/Fixed)", "3.3 V", "3.3V output"), ("Vout [mV]", "1800", "1.8V output"), ("VDS", "-20 V", ""), ("Vdss", "60V", "60V"),
                              ("Rated Voltage", "50V DC", "50V"), ("Current Rating (Amps)", "2A", "2A"), ("Current (mA)", "500", "500mA"), ("Frequency (MHz)", "16", "16MHz"), ("Frequency", "12 MHz", "12MHz"),
                              ("Memory Size", "128Mb (16M x 8)", "128Mb"), ("Number of Channels", "4", "4 channel"), ("Resolution (Bits)", "12", "12-bit"), ("Pitch", "0.100\" (2.54mm)", "2.54mm pitch"), ("Pitch (mm)", "1.27", "1.27mm pitch"),
                              ("Positions", "6", "6 pos"), ("Pins", "14", "14 pin"), ("No. of Pins", "8.0", "8 pin"), ("PinCount", "8 pins", "8 pin"), ("Gender", "Female", "female"), ("Series", "XH", "XH series"),
                              ("Wavelength - Dominant", "470nm", "blue"), ("Wavelength", "625 nm", "red"), ("Wavelength", "495nm", "")):
        assert PC.says(title, cell) == said, (title, cell, PC.says(title, cell))
    for title, cell in (("Output Voltage", "1.2V ~ 5.5V"), ("Output Voltage", "Adjustable"), ("Output Voltage", "3.3V, 5V"), ("Input Voltage", "5V"), ("Supply Voltage", "5V"), ("Voltage - Input (Max)", "15V"), ("Pins", "8 / 14"),
                        ("Pins used", "4"), ("Pin", "PA3"), ("Quantity", "4"), ("Current - Quiescent", "5 mA"), ("Quiescent Current", "5 mA"), ("Dropout Voltage", "1.1V"), ("Unit Price", "5"), ("Stock", "128"), ("Frequency", ""), ("Layer", "2")):
        assert not PC.says(title, cell), (title, cell, PC.says(title, cell))
    assert PC.only_mounting("Surface Mount") and PC.only_mounting("SMD") and PC.only_mounting("插件") and not PC.only_mounting("SMD-8") and not PC.only_mounting("SMT line 2")


@lite
def test_a_column_of_one_figure_that_contradicts_the_part_holds_its_line(tmp_path):
    """The exports of distributors, Altium and part databases have a column for each figure. Of 76 wrong cells of such columns 51 went out."""
    row = "U1,1,LM393,SOIC-8_3.9x4.9mm_P1.27mm,Texas Instruments,LM393,Dual comparator,{}"
    for i, (title, wrong, right) in enumerate((("Pins", "14", "8"), ("Mounting Type", "Through Hole", "Surface Mount"), ("Number of Channels", "4", "2"), ("Pitch (mm)", "0.65", "1.27"))):
        (tmp_path / f"c{i}").mkdir()
        (bad, why), (good, more) = _built(tmp_path / f"c{i}", row.format(wrong), row.format(right), head=HEAD.replace("LibRef,Remark", title))
        assert bad == "held" and f"'{title}: {wrong}'" in why and why.count("check") == 1, (title, why)
        assert good == "ready", (title, more)


def test_how_many_leads_a_land_may_be_said_to_have():
    """Its numbered pads, with or without a middle pad or a tab; a ball grid's row G is no peg."""
    from pathlib import Path
    from ecadlib import librarian as L
    lands = Path(__file__).parent / "fixtures" / "kicad_golden"
    for name, leads, holes in (("SOIC-8_3.9x4.9mm_P1.27mm", [8], "none"), ("SOT-223-3_TabPin2", [2, 3, 4], "none"), ("QFN-32-1EP_5x5mm_P0.5mm_EP3.45x3.45mm", [32, 33], "none"), ("DIP-8_W7.62mm", [8], "all"),
                               ("TO-220-3_Vertical", [3], "all"), ("BGA-256_17.0x17.0mm_Layout16x16_P1.0mm_Ball0.5mm_Pad0.4mm_NSMD", [256], "none"), ("JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal", [4], "none")):
        assert L.land_leads((lands / f"{name}.kicad_mod").read_text(encoding="utf-8")) == {"leads": leads, "holes": holes}, name
    pads = '(footprint "X" (layer "F.Cu") {})'.format
    smd, tht = '(pad "{}" smd rect (at {} 0) (size 1 1) (layers "F.Cu" "F.Mask"))'.format, '(pad "{}" thru_hole circle (at {} 5) (size 1 1) (drill 0.6) (layers "*.Cu" "*.Mask"))'.format
    assert L.land_leads(pads(smd(1, 0) + smd(2, 2) + tht("SH", 0) + tht("SH", 4))) == {"leads": [2], "holes": "some"}        # (a shield's plated legs)
    assert L.land_leads(pads(smd(1, 0) + smd(1, 2) + smd(2, 4) + smd(2, 6))) == {"leads": [2, 3, 4], "holes": "none"}         # (a push button's four legs)
    assert L.land_leads(pads("")) == {}


def test_pins_and_mounting_in_the_words_of_a_line():
    from ecadlib import librarian as L
    says = lambda land, leads, holes, text, **more: L.leads_clash({"footprint": {"source": f"kicad:{land}", "leads": leads, "holes": holes}}, {"designator": "U1", "mpn": "LM393", "description": text, **more}) or ""
    so8, dip8 = ("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", [8], "none"), ("Package_DIP:DIP-8_W7.62mm", [8], "all")
    assert "(8 pins) but the BOM line says 14 pins ('comparator, 14 pin')" in says(*so8, "comparator, 14 pin") and "says 16 pins" in says(*so8, "16-lead comparator")
    assert "(surface mount) but the BOM line says through hole" in says(*so8, "comparator THT") and "(through hole) but the BOM line says surface mount" in says(*dip8, "SMD comparator")
    assert "says 14 pins ('Pins: 14')" in says(*so8, "", other_cells="Pins: 14") and "says through hole ('Mounting: THT')" in says(*so8, "", other_cells="Mounting: THT")
    for land, text in ((so8, "8 pin comparator"), (so8, "comparator SMD"), (so8, "comparator, SMD and THT versions"), (so8, "16 pin header"), (so8, "0.5 pin"), (dip8, "through-hole"), (dip8, "DIP 8-pin"),
                       (("Package_SO:PowerPAK_SO-8_Single", [4, 5, 6, 9], "none"), "MOSFET 8 pin"), (("Package_TO_SOT_SMD:SOT-223-3_TabPin2", [2, 3, 4], "none"), "LDO 4 pin"), (("Crystal:Crystal_SMD_3225-4Pin", [4], "none"), "2 pin crystal"),
                       (("Connector_USB:USB_Micro-B", [5], "some"), "USB socket through hole legs"), (("Connector_JST:JST_PH", [4], "all"), "for a 6 pin cable"), (("Package_SO:X", None, None), "14 pin THT")):
        assert not says(*land, text), (land, text, says(*land, text))


def test_the_voltage_a_regulator_or_a_reference_puts_out():
    """Only voltages up to 5 V were compared, and the words 'output' and 'Vout' said nothing: 'AMS1117-3.3, 9V output' and '12V to 5V' came out ready."""
    from ecadlib import mpn_decode as MD
    drop = "Regulator Linear ; Cap free NMOS 400mA Low Drop 3.3V Regulator, SOT-23-5"
    for number, text, own in (("AMS1117-3.3", "", {3.3}), ("L7805CV", "Regulator Linear ; Positive 1.5A 35V Linear Regulator, Fixed Output 5V, TO-220", {5}), ("R-78HB24-0.3", "", set()), ("TPS73633DBVR", drop, {3.3}), ("TPS62162DSGR", "Regulator Switching ; 1A Step-Down Converter, fixed 3.3V output, 3-17V input voltage", {3.3}),
                              ("REF3033AIDBZR", "Reference Voltage ; 3.3V 50-ppm Max CMOS Voltage Reference", {3.3}), ("AP1117-ADJ", "Regulator Linear ; 1A Low Dropout regulator, positive, adjustable output", set()), ("LM393", "Comparator ; 36V Dual Comparators", set()),
                              ("LM2596S-ADJ", "Regulator Switching ; Adjustable 3A Step-Down Voltage Regulator", set()), ("AP3441SHE", "Regulator Switching ; 3A step-Down DC-DC 1Mhz buck converter, Input 2.7 to 5.5V, Output: 0.6 to V_{IN}", set())):
        assert MD.fixed_output(number, text) == own, (number, MD.fixed_output(number, text))
    for own, texts in ({3.3}, ("9V output", "Vout = 9V", "output 1,8V", "12V fixed", "12V to 5V", "5V to 1.8V", "9V regulator", "LDO 5V 1A", "LDO 1.8V", "12 V LDO")), ({5}, ("12V regulator", "regulator 9V", "24V to 12V", "Vout: 3.3V")), \
            ({2.5}, ("3.3V reference", "voltage reference 5V")):
        for text in texts:
            assert MD.other_output(text, own) is not None, (own, text)
    for own, texts in ({3.3}, ("3.3V output", "LDO 3V3", "12V to 3.3V", "from 12 V", "VIN 5V", "input 5V, output 3.3V", "1A 15V LDO", "3.3V 1A LDO 15V", "dropout 1.1V", "4.5V-18V input", "max 18V", "powered from 5 V", "LDO", "Vref 1.25V", "1.2V to 5.5V")), \
            ({5}, ("12V to 5V", "regulator 5V 1A", "35V 1.5A", "input 7-35V")), ({2.5}, ("2.5V reference", "reference 2.5V 0.1%", "supply up to 18V")):
        for text in texts:
            assert MD.other_output(text, own) is None, (own, text, MD.other_output(text, own))


@lite
def test_an_output_voltage_that_kicads_text_denies_holds_the_line_once(tmp_path):
    ldo, ref = "U1,1,{},SOIC-8_3.9x4.9mm_P1.27mm,Texas Instruments,TPS73633DBV,{},,", "U1,1,,SOIC-8_3.9x4.9mm_P1.27mm,Texas Instruments,REF3033AIDBZR,{},,"
    held = _built(tmp_path, ldo.format("", "LDO 1.8V"), ldo.format("5V", "LDO"), ldo.format("", "12V to 9V"), ref.format("2.5V reference"))
    for (status, why), said in zip(held, ("1.8 V out", "5V", "9 V out", "2.5 V out")):
        assert status == "held" and f"{said} but the text of KiCad symbol" in why and "says 3.3 V" in why and why.count("check the part number") == 1, (said, why)
    (tmp_path / "right").mkdir()
    texts = ("LDO 3.3V 400mA", "from 12 V to 3.3 V", "Питание только от 5 В", "LDO, 5V input")
    for (status, why), text in zip(_built(tmp_path / "right", *(ldo.format("", f'"{t}"') for t in texts)), texts):
        assert status == "ready", (text, why)


def test_words_for_fuses_and_line_drivers_that_are_right():
    from ecadlib import part_kinds as PK
    from ecadlib.part_words import english
    assert "resettable fuse" in english("rückstellbare Sicherung 0,5A") and "resettable fuse" in english("自恢复保险丝 500mA") and "resettable fuse" in english("polyfuse 0.5A")
    assert not PK.not_a("Polyfuse", "polyfuse 0.5A") and not PK.not_a("Fuse", "polyfuse 0.5A")
    assert not _says("RS-232 level shifter", "Interface UART ; Dual RS232 driver/receiver, SOIC-16 ; rs232 uart transceiver ; MAX232")


def test_a_bead_symbol_makes_a_bead_of_a_number_nobody_knows():
    """'FerriteBead' as the schematic symbol of a Sunlord GZ1608D601TF drew a coil. A coil's own number stays a coil, and then the two are held."""
    from ecadlib.librarian import Run
    part = lambda mpn: {"parameters": [{"name": "Manufacturer Part Number", "value": mpn}], "description": ""}
    for mpn, symbol, bead in (("GZ1608D601TF", "FerriteBead", True), ("GZ1608D601TF", "Device:Ferrite_Bead_Small", True), ("GZ1608D601TF", "L", False), ("SRN4018-4R7M", "FerriteBead", False), ("BLM18PG121SN1D", "L", True)):
        assert Run.ferrite(part(mpn), {"designator": "L1", "mpn": mpn, "value": "600R", "libref": symbol}) == bead, (mpn, symbol)


def test_a_description_of_another_part_beside_a_passive_or_a_plug():
    """'IC REG LDO 5V SOT-89-3' on a capacitor's or a connector's line came out ready: only a text that was nothing but the other part's name was
    compared. A passive's own text may name another part, for it says what the passive is there for."""
    from ecadlib.other_part import of_another as of
    r, c, coil, bead, led, ntc, fuse, diode, xtal = (f"kicad:Device:{s}" for s in ("R_US", "C", "L", "FerriteBead", "LED", "Thermistor_NTC", "Fuse", "D_Schottky", "Crystal_GND24"))
    plug, usb, button = "standard:Conn_01x04", "kicad:Connector:USB_C_Receptacle_USB2.0_16P", "kicad:Switch:SW_Push"
    chips = ("IC REG LDO 5V SOT-89-3", "Linear Voltage Regulator IC Positive Fixed 1 Output 3.3V 500mA 8-SOIC", "IC GATE OR 1CH 3-INP SC70-6", "N-channel MOSFET 30V 5A SOT-23", "Quad op amp, rail to rail, TSSOP-14",
             "TVS DIODE 5V 10V SOD523", "Dual 2-input XOR gate", "CAN transceiver", "2-channel level shifter SOT-23-8")
    for source, texts in ((r, chips), (c, (*chips, "FERRITE BEAD 600 OHM 0603 1LN", "Ultra low capacitance ESD protection diode, SOT-143", "Buck converter, 3 A, current limit, soft-start")), (coil, chips), (bead, chips),
                          (led, ("ESD Protection Diode", "N-channel MOSFET 30V 5A SOT-23", "RES 10K OHM 1% 1/10W 0603")), (ntc, chips[:4]), (fuse, chips[:4]), (diode, ("CAN transceiver", "RES 10K OHM 1% 1/10W 0603")), (xtal, chips[:4]),
                          (plug, (*chips, "RES 10K OHM 1% 1/10W 0603", "Thick Film Resistors 1/16watt 20Kohms 1%", "MLCC X7R 4.7uF 25V 10%, ceramic capacitor")), (usb, chips), (button, (*chips, "CAP CER 0.1UF 50V X7R 0603"))):
        for text in texts:
            assert of(source, text), (source, text)
    # as real lists say it (1,250 of them), and as others may
    for source, texts in (
            (r, ("MOSFET gate pull-down", "P-FET gate pull-up to +5V", "LED1 current limit (6.4mA)", "Comparator IN+ hysteresis leg", "Comparator ~33mV positive-feedback hysteresis (Basic)", "FPGA oscillator source termination", "status LED", "op amp gain",
                 "Relay driver base pull-down (relay stays off during boot/reset)", "LT6202 output series isolator", "ADC VREF buffer isolation (prevents oscillation with cap load)", "GP18 -> regulator ON/OFF pins; metal film 0.25W 1%", "MOSFET gate",
                 "Current-sense resistor 0.56 ohm 2512", "LCD VCC = 5 V (default)", "Relay normally-open feedback pull-up", "Level probe oscillator feedback", "LDO enable", "RES 10K OHM 1% 1/10W 0603", "NTC divider bottom")),
            (c, ("LDO output cap", "Crystal load", "GPS Filter", "Charge pump 22nF 50V X7R", "Mains EMI filter", "Puffer für Sendespitzen", "BNO055 IMU bulk decoupling (per datasheet)", "U7 buffer-supply decoupling", "1 нФ C0G ±5%, таймеры LM3429",
                 "Thermistor filter cap", "Relay FB2 RC filter", "buck input", "op amp supply bypass", "220 мкФ / 50 В: по 2 у LED, 1 у buck, конденсатор")),
            (coil, ("Buck inductor", "DC-DC converter choke", "CAN EMI filter", "LDO input filter")), (bead, ("MCU VREF+/VDDA filter", "Thermistor pull-up filter", "ferrite for the PLL supply", "ADC reference section isolation")),
            (led, ("MCU status LED", "charger status", "IR LED 940nm for the photodiode", "relay on indicator")), (fuse, ("0.2 A hold: a shorted cable cannot pull down the MCU", "buck input, slow")), (xtal, ("RTC crystal 32.768 kHz", "MCU clock")),
            (diode, ("Schottky, buck catch diode", "relay flyback", "Fan PWM/тахо, в дополнение к последовательным резисторам", "MOSFET gate clamp")),
            (plug, ("Nextruder Hall sensor (1=3V3,2=OUT,3=GND)", "LED power injection (see §5)", "FPGA JTAG and configuration debug", "optional 10k NTC (103AT) from battery pack", "SH1106/SSD1306 I2C OLED", "1x16 female header - FPGA module socket",
                    "Ethernet 10/100 (RJ45 with magnetics)", "Wi-Fi / Bluetooth module (USB), 4-pin 1.25 mm", "MAX98357A I2S Class-D amplifier module (3 W speaker)", "CONN IC DIP SOCKET 8POS TIN", "Temp Sensors", "IR / LED / key board, 6-pin 1.25 mm")),
            (usb, ("USB-C with 5.1k resistors", "Power plus native USB Serial/JTAG", "charging input")),
            (button, ("DPDT Slide Switch", "MCU nRST and BOOT0 Tactile Switch, SPST, SMD-4P", "SWITCH TACTILE SPST-NO 0.05A 16V", "Reset button for the MCU"))):
        for text in texts:
            assert not of(source, text), (source, text, of(source, text))
    assert of(r, "safety: 10k comparator") and not of(r, "comparator, 10k", {10000.0}) and of(r, "potentiometer 10k", {10000.0})       # its own value, which a potentiometer may have as well
    assert not of("kicad:Regulator_Linear:AMS1117-3.3", "op amp") and not of("", "op amp") and not of(c, "")


def test_a_passives_job_and_another_parts_description_in_other_languages():
    """'sortie régulateur' and 'LDO输出' say what a capacitor is there for, 'Régulateur de tension 3.3V' and 'CAN收发器' are other parts. The job stands in
    front of the part's name in French or Russian, and Chinese writes both without a space: 22 of 190 right texts were held for that."""
    from ecadlib.other_part import of_another as of
    r, c, coil, led, plug = "kicad:Device:R_US", "kicad:Device:C", "kicad:Device:L", "kicad:Device:LED", "standard:Conn_01x04"
    for source, texts in (
            (c, ("condo sortie régulateur 3.3V", "filtro de entrada del LDO", "фильтр питания микроконтроллера", "конденсатор на выходе стабилизатора", "MCU去耦", "LDO输出", "稳压器输出电容", "Entkopplung LDO Eingang", "motor driver VCP",
                 "AC coupling USB3 transceiver", "RF amplifier matching")),
            (r, ("затвор MOSFET", "подтяжка датчика", "运放反馈", "MOSFET栅极电阻", "Gatewiderstand MOSFET", "résistance de tirage du bus CAN", "feedback buck", "boot select MCU", "RS-485 termination",
                 "safety timer: fast charge ~9 h (4000 mAh)")),
            (coil, ("self de lissage régulateur", "дроссель преобразователя")), (led, ("relay on", "GPS fix", "电源指示灯", "motor fault"))):
        for text in texts:
            assert not of(source, text), (source, text, of(source, text))
    others = ("Régulateur de tension 3.3V", "Стабилизатор напряжения 3.3 В, 500 мА", "LDO稳压器 3.3V 输出电压3.3V", "N沟道MOS管", "CAN收发器", "Transistor NPN usage général", "Diode de redressement", "双运放", "Festspannungsregler 3,3V",
              "3A Sinking/Sourcing DDR Termination Regulator", "N-channel MOSFET 60 V, turns the GPS off", "Voltage feedback op amp", "Snubber diode 600V")
    for source in (r, c, coil):
        for text in (*others, "decoupling capacitor 100nF" if source == r else "pull-up resistor 10k"):
            assert of(source, text), (source, text)
    assert all(of(plug, text) for text in ("CAN收发器", "Transistor NPN usage général", "Diode de redressement", "双运放", "LDO稳压器 3.3V"))


def test_right_descriptions_of_chips_in_other_languages():
    """Of 285 right descriptions of 35 common chips in seven languages six held the line: 'питание микроконтроллера' on a regulator, '降压 5V转3.3V' on an LDO."""
    from ecadlib import part_kinds as PK
    diode = "Diode ; 100V 0.15A standard switching diode, SOD-123 ; diode ; 1N4148W"
    for facts, right, wrong in (
            ("Regulator Linear ; 1A Low Dropout regulator, positive, 3.3V fixed output, SOT-223 ; linear regulator ldo fixed positive ; AMS1117-3.3",
             ("Spannungsregler 3,3V", "Versorgung Mikrocontroller", "Spannungsversorgung MCU", "питание микроконтроллера", "降压 5V转3.3V", "降压芯片", "LDO稳压器", "MCU供电"), ("降压转换器", "Abwärtswandler", "микроконтроллер", "运放")),
            (diode, ("защитный диод", "Schutzdiode", "Klemmdiode ADC", "钳位二极管", "续流二极管", "Freilaufdiode Relais"), ("TVS管", "супрессор", "ADC", "N沟道MOS管")),
            ("74xx ; 8-bit serial in/out Shift Register 3-State Outputs ; HCMOS SR 3State ; 74HC595", ("驱动数码管", "驱动LED", "移位寄存器", "Schieberegister 8-Bit"), ("Stromsensor", "CAN收发器")),
            ("Interface CAN LIN ; CAN Bus Transceivers, 3.3V, 1Mbps, SOIC-8 ; can transeiver ti low-power ; SN65HVD230", ("CAN收发器", "драйвер CAN", "CAN-Bus Treiber"), ("RTC时钟芯片", "Motortreiber"))):
        for text in right:
            assert not PK.other_kind(text, facts) and not PK.apart(text, facts), (text, PK.plain(text), PK.other_kind(text, facts), PK.apart(text, facts))
        for text in wrong:
            assert PK.other_kind(text, facts) or PK.apart(text, facts), (text, PK.plain(text))


@lite
def test_a_description_of_another_part_holds_a_resistor(tmp_path):
    row = 'R1,1,,R_0603_1608Metric,Yageo,RC0603FR-0710KL,"{}",,'
    wrong = (("IC REG LDO 5V SOT-89-3", "names a linear regulator"), ("Buck converter 3A, soft-start", "names a DC-DC converter"), ("SMD IC Interface;QFN-24", "(2 pins) but the BOM line says 24 pins"),
             ("CAN transceiver", "names a CAN transceiver"))
    for (status, why), (text, said) in zip(_built(tmp_path, *(row.format(text) for text, _ in wrong)), wrong):
        assert status == "held" and said in why and why.count("check which part") == 1, (text, why)
    (tmp_path / "right").mkdir()
    right = ("MOSFET gate pull-down", "LED current limit", "LDO enable", "comparator hysteresis, 10k")
    for (status, why), text in zip(_built(tmp_path / "right", *(row.format(text) for text in right)), right):
        assert status == "ready", (text, why)


CLOCK = "Timer RTC ; Accurate I2C-Integrated RTC/TCXO/MEMS Resonator, SOIC-8 ; RTC TCXO Realtime Time Clock MEMS I2C ; DS3231MZ"
FET = "Transistor FET ; 0.22A Id, 50V Vds, N-Channel MOSFET, SOT-23 ; N-Channel MOSFET ; BSS138"


def test_a_category_is_the_block_of_the_board_as_often_as_the_part():
    """'Category: Sensors' on the pull-up of a sensor held it (review of 2026-12-24), as did 'EEPROM' on the one of eleven real lists that sorts so. Only a
    passive's name tells there, and the type of a transistor or diode (NPN, Zener), which no block is called by."""
    from ecadlib import librarian as L, part_kinds as PK
    line = lambda title, cell, **k: {"value": "4.7k", "mpn": "ERJ-6ENF4701V", "description": "RES 4.7K 1% 0805", "other_cells": f"{title}: {cell}", **k}
    drawn = {"symbol": {"source": "kicad:Device:R"}}
    for title in ("Category", "Component Category", "Kategorie", "Class"):
        for cell in ("Sensors", "Sensor", "Regulators", "Display", "Relays", "Connectors", "LEDs", "Microcontroller", "Amplifiers", "Ethernet", "EEPROM", "Battery charger", "Crystal", "Motor driver", "MOSFETs"):
            assert not L.called_clash(drawn, line(title, cell)), (title, cell)
    for title, cell in (("Category", "Capacitors"), ("Category", "Ceramic Capacitors"), ("Class", "Inductor"), ("Type", "LDO regulator"), ("Component", "Sensor"), ("Part type", "MOSFET")):
        assert "check which part" in str(L.called_clash(drawn, line(title, cell))), (title, cell)
    chip = lambda title, cell: L.order_code_clash({"symbol": {"source": "kicad:Comparator:LM393"}, "order_code": {"symbol": "Comparator:LM393", "mpn": "LM393", "code": "", "facts": "Comparator ; Dual Comparators ; cmp ; LM393"}},
                                                  line(title, cell, value="LM393", mpn="LM393", description="Dual comparator"), {})
    assert not any(chip("Category", cell) for cell in ("Sensors", "Power supply", "Microcontroller", "Relays", "Motor control", "Battery charger", "LDO"))
    assert all("part kind" in str(chip(*c)) for c in (("Category", "Resistors"), ("Type", "CAN transceiver"), ("Type", "Sensor")))
    both = ["4.7k", "RES 4.7K 1% 0805"]
    assert PK.what_cells(line("Category", "PNP transistors")) == [*both, "PNP transistors"] and PK.what_cells(line("Category", "PNP transistors"), kinds=True) == both
    assert all(PK.what_cells(line("Category", cell)) == both for cell in ("ESD protection", "RGB LEDs", "Negative supply", "10A motor driver", "Inverter", "100V side", "Sensors"))


@lite
def test_a_line_sorted_by_blocks_is_released(tmp_path):
    head = HEAD.replace("Remark", "Category")
    rows = [(row, cell) for row in ("U1,1,LM393,SOIC-8_3.9x4.9mm_P1.27mm,Texas Instruments,LM393,Dual comparator,,{}", "R1,1,,R_0603_1608Metric,Yageo,RC0603FR-0710KL,RES 10K,,{}")
            for cell in ("Sensors", "Regulators", "Relays", "Resistors", "Capacitors")]
    for (status, why), (row, cell) in zip(_built(tmp_path, *(row.format(cell) for row, cell in rows), head=head), rows):
        assert (status == "held") == (cell == "Capacitors" or cell == "Resistors" and row[0] == "U"), (row[:2], cell, why)


def test_a_part_named_behind_a_verb_is_the_one_it_works_on():
    """'turns off the backlight LDO' beside a BSS138, 'wakes the MCU each hour' beside a clock chip (stress test of 2026-12-24)."""
    from ecadlib import order_codes as OC, part_kinds as PK
    ams = AMS.replace("AMS1117-3.3", "AP2112K-3.3")
    for facts, right, wrong in (
            (FET, ("turns off the backlight LDO", "switches the PNP Q7", "enables the buck converter", "turns on relay K2", "protects the op amp", "sits before the LDO"),
             ("LDO, turns off at 3 V", "PNP, switches the relay", "op amp after the DAC", "PNP switch", "Zener protects the MCU")),
            (CLOCK, ("wakes the MCU each hour", "wakes up the microcontroller", "resets the MCU"), ("microcontroller, wakes each hour", "EEPROM behind the MCU")),
            (ams, ("3.3 V, follows 5V buck", "post regulator after boost", "LDO behind the buck converter", "LDO following a DC-DC converter"), ("buck converter after the fuse", "op amp following the DAC", "boost, controls the LED"))):
        for text in right:
            assert not OC.other_kind(text, facts) and not PK.apart(text, facts), (text, OC.other_kind(text, facts), PK.apart(text, facts))
        for text in wrong:
            assert OC.other_kind(text, facts) or PK.apart(text, facts), text


def test_a_converter_a_coil_is_in_and_what_an_led_shows():
    """'boost 5V' on a coil names the circuit, 'boost converter 5V' a chip; 'GPS lock' and 'heartbeat MCU' are what an LED tells (stress test of 2026-12-24)."""
    from ecadlib import librarian as L
    asked = lambda symbol, text: L.called_clash({"symbol": {"source": f"kicad:Device:{symbol}"}}, {"value": "", "mpn": "SRN6045TA-100M", "description": text})
    for symbol, right, wrong in (
            ("L", ("boost 5V", "buck 3.3V 2A", "buck", "step-up 12V", "SMPS"), ("boost converter 5V", "buck regulator", "synchronous buck 3A", "step-down converter 3A", "LDO 3.3V", "buck-boost controller")),
            ("D_Schottky", ("buck", "boost 12V"), ("boost converter IC", "buck regulator 3A", "synchronous step-down converter")),
            ("LED", ("GPS lock", "heartbeat MCU", "MCU heartbeat", "MCU alive", "sensor active", "relay on", "GPS fix"), ("GPS module", "MCU", "GPS receiver, fast lock", "microcontroller 48 MHz", "relay 5V")),
            ("R", ("EEPROM address A0 high", "EEPROM address A0", "MCU boot0", "MCU BOOT0 low"), ("EEPROM 256Kbit", "EEPROM with address pins", "MCU"))):
        for text in right:
            assert not asked(symbol, text), (symbol, text, asked(symbol, text))
        for text in wrong:
            assert "check which part" in str(asked(symbol, text)), (symbol, text)


def test_a_text_that_is_nothing_but_a_value_is_of_the_part_with_that_unit():
    """'100nF 50V' as the description of a resistor's number, '10nF' beside a coil's (stress test of 2026-12-24)."""
    from ecadlib import librarian as L
    asked = lambda symbol, text, value="": L.called_clash({"symbol": {"source": f"kicad:{symbol}"}}, {"value": value, "mpn": "SRN6045TA-100M", "description": text})
    for symbol, right, wrong in (
            ("Device:R_US", ("10k 1%", "1k 100nF", "50V", "0603 1%", "100 ppm", "5 pins"), ("100nF", "10uF 16V", "10pF", "4.7 µH", "100nF 50V 0603", "10uF, ceramic 10%", "10nF 50V X7R", "22pF C0G 50V")),
            ("Device:C", ("100nF 50V", "16V 10%", "20 mOhm", "105C", "10k/100nF"), ("10k 1%", "4k7", "10uH", "2.2 kΩ", "1M 5%")),
            # a capacitor's code with its tolerance is its own ('104K': 100 nF, K = 10 %, M = 20 %; review of 2026-12-24) ..
            ("Device:C", ("104K", "104K 50V", "475K 10V 0805", "226M 6.3V", "102K 2KV", "104k 10% 50V", "470K 1KV"),
             ("100K", "100K 0402", "475K 1%", "102K 0.063W 1%", "104K ohm", "100K ohm 50V")),                 # .. and ohms stay ohms
            ("Device:C_Polarized", ("107M 6.3V", "476M 16V 20%", "227M"), ("100k 5%",)),
            ("Device:L", ("10uH 2A", "60 mOhm", "1k"), ("10nF", "100nF 50V", "22pF")), ("Device:FerriteBead", ("600R 2A", "1k 100MHz"), ("100nF",)),
            ("Device:LED", ("330R", "2V 20mA", "10k", "20pF"), ("100nF", "10uH")), ("Device:D_Schottky", ("40V 3A", "200pF"), ("100nF 50V", "10uH 3A")),
            ("Device:Crystal", ("8MHz 20pF", "18pF"), ("100nF", "10uH")), ("Device:Fuse", ("1A 0.2 Ohm",), ("100nF",)), ("Device:Varistor", ("1.2nF 14V",), ()),
            ("Connector_Generic:Conn_01x04", ("2A 100V", "2.54mm"), ("100nF 50V", "10uH")), ("Switch:SW_Push", ("50mA 12V",), ("100nF",)),
            # a chip or a transistor has none either; what may be bought by one is not asked
            ("Regulator_Linear:AP2112K-3.3", ("3.3V 600mA", "SOT-23-5", "1uF for the output"), ("100nF 50V", "10uH", "10uF 16V X5R 0805")), ("Transistor_FET:BSS138", ("50V 200mA", "3.5 Ohm", "50V 27pF"), ("100nF 50V", "10uH", "22pF C0G 50V")),
            ("74xGxx:74LVC1G08", ("5pF", "5.5V 32mA"), ("100nF", "10uH", "22pF NP0")), ("RF_Module:ESP32-WROOM-32", ("3.3V 500mA",), ("10uF 10V",)), ("RF_Filter:SF2186E", ("100nH",), ()),
            ("Transformer:LL1587", ("10uH", "1mH 2A"), ()), ("Filter:Choke_CommonMode", ("51uH",), ()), ("Potentiometer_Digital:MCP4017-xxxxLT", ("10k", "10k 20%"), ())):
        for text in right:
            assert not asked(symbol, text), (symbol, text, asked(symbol, text))
        for text in wrong:
            assert "check which part" in str(asked(symbol, text)), (symbol, text)
    assert "names a capacitor" in asked("Device:LED", "LED red", "100nF")                                   # in the Value, too ..
    assert "KiCad's BSS138 but the BOM description '100nF 50V' names a capacitor" in asked("Transistor_FET:BSS138", "100nF 50V")
    assert "names a capacitor" in L.called_clash({"symbol": {"source": "standard:Q_NMOS_GSD"}}, {"value": "x", "mpn": "ZZTOP24A", "description": "100nF 50V"})
    assert not asked("Device:R_US", "RES 10K", "100nF") and not asked("Device:R_US", "100nF", "100nF")      # (a resistor's is told by the check of its Value)


def test_a_capacitors_code_with_its_tolerance_is_a_value():
    """'104K 50V' is 100 nF: the text of a 100 nF part, and no other's (review of 2026-12-24). Compared only, never taken for a Value."""
    from ecadlib import librarian as L
    from ecadlib.altium_export import description_value
    clash = lambda value, text: L.value_clash({"folder": "Components/Capacitors", "parameters": [{"name": "Value", "value": value}]}, {"description": text}, {}) or ""
    for text in ("104K 50V", "CAP CER 104K 50V", "CAP X7R 104K", "0603 104J 50V", "104M"):
        assert not clash("100nF", text), text
        assert "another value" in clash("10uF", text), text
        assert not description_value(text, "Capacitors"), text
    for text in ("100K 50V", "104Kohm", "104KA93D", "105 C 1000h", "part 104K", "50V 10%"):
        assert not clash("10uF", text), text


def test_p_type_is_p_channel():
    from ecadlib import part_kinds as PK
    for text in ("P-type FET, high side", "P type MOSFET", "MOSFET type P", "MOSFET, P-type transistor"):
        assert PK.apart(text, FET) == ("P-channel", "N-channel"), text
    for text in ("N-type FET", "MOSFET type N", "N-type connector side", "P-type thermocouple input", "type P plug"):
        assert not PK.apart(text, FET), text


def test_the_chip_a_part_serves_is_named_beside_the_parts_own_kind():
    """'LED ESP32', 'ESP32 regulator', 'capacitor AMS1117' held a right line: the number is of no part of the kind named, so it is what the part works with."""
    from ecadlib import librarian as L
    asked = lambda mpn, text: L.other_part_clash({}, {"mpn": mpn, "description": text})
    for mpn, right, wrong in (
            ("LTST-C191KRKT", ("LED ESP32", "power LED ESP32", "status LED STM32F103"), ("LED WS2812B",)), ("RC0603FR-0710KL", ("resistor INA219", "ESP32 resistor"), ()),
            ("GRM188R71C104KA01D", ("ceramic capacitor AMS1117-3.3", "capacitor AMS1117"), ("capacitor CL10B104KB8NNNC",)),
            ("AMS1117-3.3", ("ESP32 power", "power ESP32", "ESP32 regulator", "LDO ESP32-WROOM-32", "ESP32 memory"), ("LDO TPS7A20", "low noise LDO TPS7A20", "ESP32", "LM358", "LDO LM2596")),
            ("LM393DR", ("comparator ESP32",), ("comparator LM358", "op amp LM358", "comparator LM339")), ("TL072CDR", (), ("op amp LM393",)),
            ("AO3400A", ("MOSFET ESP32", "power MOSFET ESP32"), ("power MOSFET IRF540N", "MOSFET Si2302")), ("W25Q128JVSIQ", ("ESP32 memory", "flash STM32F103", "ESP32 flash memory"), ("flash GD25Q128",)),
            ("SN65HVD230DR", ("transceiver STM32F103",), ("CAN transceiver TJA1050", "high speed CAN transceiver TJA1050")), ("STM32F103C8T6", (), ("GD32F103C8T6 MCU", "microcontroller ATmega328P"))):
        for text in right:
            assert not asked(mpn, text), (mpn, text)
        for text in wrong:
            assert "another part than its number" in str(asked(mpn, text)), (mpn, text)


def test_another_amplifier_with_its_number_is_another_part():
    """'instrumentation amplifier INA128' beside a TL072; 'op amp LM358' was heard."""
    from ecadlib import part_kinds as PK
    for text in ("instrumentation amplifier INA128", "audio amplifier INA128", "low power op amp INA128", "precision op-amp INA128 SOIC-8", "INA128 instrumentation amplifier"):
        assert PK.names_only(text) == "INA128", text
    for text in ("op amp for INA128", "input filter INA128", "INA128 gain", "replaces INA128 op amp of rev A", "INA128 power", "power INA128", "audio INA128", "Thick Film Resistors 0.2W 1ohms 1% High Power AEC-Q200"):
        assert not PK.names_only(text), text
