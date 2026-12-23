"""A BOM line that says two things (second reader, 2026-12-22): its words against its part number's own text, a chip part on
another package's name, a metric size in an inch column, a question mark in the part number, a rating with a decimal comma."""
from ecadlib import librarian as L, rules as RU
from tests import test_librarian as TL
from tests.fixtures_lite import lite

HDR = "Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,Description\n"


def _says(value, desc="", listed="", kicad="", lcsc=""):
    st = {"found": {"description": (kicad, "KiCad symbol X:Y")} if kicad else {}}
    return L.words_clash(st, {}, {"value": value, "description": desc, "lcsc": "C1"}, {"src_description": listed, "src_lcsc": lcsc})


def _run(tmp_path, lines, hdr=HDR, http=None):
    tmp_path.mkdir(exist_ok=True)
    items, _ = TL.run(tmp_path, http=http or TL.FakeHTTP({}, {}), sources=["kicad", "standard"], bom=hdr + "\n".join(lines) + "\n")
    return items


def _holds(it):
    return " | ".join(str(h) for h in it.get("hold_reasons") or [])


def test_a_line_that_says_the_opposite_of_its_part_is_held():
    for value, desc, listed in (
            ("PMOS", "", "MOSFET N-CH 30V 5.8A SOT23"), ("AO3400A", "P-channel MOSFET", "MOSFET N-CH 30V 5.8A SOT23"),
            ("PNP", "", "TRANS NPN 40V 0.2A SOT23-3"), ("N-FET", "", "MOSFET P-CH 20V 4.2A SOT23"),
            ("GREEN", "", "LED RED CLEAR 0603 SMD"), ("LED", "white 0603", "LED BLUE CLEAR 0603 SMD"),
            ("3V3", "", "IC REG LINEAR 1.8V 500MA SOT23-5"), ("3.3V LDO", "", "IC REG LINEAR 5V 500MA SOT23-5"),
            ("3V3", "", "DIODE ZENER 5.1V 500MW SOD123"), ("12V", "", "TVS DIODE 5VWM 9.2VC SMA"),
            ("5V relay", "", "RELAY GEN PURPOSE SPDT 10A 12V"), ("+2.5V", "", "IC VREF SERIES 3V 0.2% SOT23-3"),
            # as real lists write them: the kind before the voltage, stuck to it, its power beside it, the channel after MOSFET
            ("Zener5.1V", "", "DIODE ZENER 3.3V 500MW SOD123"), ("ZENER_3V3", "", "DIODE ZENER 5.1V 500MW SOD123"),
            ("3.3V 500mW", "", "DIODE ZENER 5.1V 500MW SOD123"), ("TVS 24V", "", "TVS DIODE 5VWM 9.2VC SMA"),
            ("MOSFET-P", "", "MOSFET N-CH 30V 5.8A SOT23"), ("", "MOSFET P 30V 4A", "MOSFET N-CH 30V 5.8A SOT23"),
            ("NPN", "", "MOSFET N-CH 60V 115MA SOT23"), ("NMOS", "", "TRANS NPN 40V 0.2A SOT23-3"),
            ("SS14", "Zener diode", "DIODE SCHOTTKY 40V 1A SMA"),
            # another kind of part altogether
            ("LM393", "Dual operational amplifier", "IC COMPARATOR 2 GEN PUR 8SOIC"), ("LM358", "comparator", "IC OPAMP GP 2 CIRCUIT 8SOIC"),
            ("LDO", "", "MOSFET N-CH 60V 115MA SOT23"), ("", "DC-DC converter, step-down", "IC MCU 8BIT 32KB FLASH 28DIP"),
            ("PC817", "optocoupler", "DIODE SCHOTTKY 40V 1A SMA")):
        assert _says(value, desc, listed), (value, desc, listed)
        assert _says(value, desc, lcsc=listed), (value, desc, listed)      # (the listing of the line's own LCSC number)
    for ref, desc, kicad in (("Comparator:LM393", "dual op amp", "Low-Power, Low-Offset Voltage, Dual, DIP-8/SOIC-8"),
                             ("MCU_Microchip_ATmega:ATmega328P-P", "LDO 5V", "20MHz, 32kB Flash, 2kB SRAM, 1kB EEPROM, DIP-28")):
        assert L.words_clash({"found": {"description": (kicad, f"KiCad symbol {ref}")}}, {}, {"description": desc}, {}), ref   # (its library says it)
    for value, desc, kicad in (
            ("BAT54", "dual, common cathode", "Vr 30V, If 200mA, Dual schottky barrier diode, common anode, SOT-23"),
            ("", "TVS diode, bidirectional", "400W unidirectional Transil Transient Voltage Suppressor, 12Vrwm, SMA(DO-214AC)"),
            ("3V3", "", "500mA Low-dropout linear regulator, 1.8V fixed output, SOT-23-5")):
        said = _says(value, desc, kicad=kicad)
        assert said and "KiCad symbol X:Y" in said, (value, desc, kicad)


def test_words_that_fit_or_say_nothing_hold_nothing():
    for value, desc, listed in (
            ("NMOS", "", "MOSFET N-CH 30V 5.8A SOT23"), ("N-FET", "", "MOSFET N/P-CH 20V 8SOIC"), ("", "N+P channel", "MOSFET N-CH 30V"),
            ("2N-CH", "", "MOSFET 2N-CH 60V 0.3A SOT363"), ("NPN/PNP", "", "TRANS NPN 40V"),
            ("GREEN", "", "LED YELLOW-GREEN CLEAR 0603 SMD"), ("AMBER", "", "LED ORANGE CLEAR 0603 SMD"), ("RED/GREEN", "", "LED RED CLEAR"),
            ("LED", "RoHS green", "LED RED CLEAR 0603 SMD"), ("GREEN", "", "CONN TERM BLOCK 2POS RED"),
            ("3V3", "", "IC REG LINEAR 3.3V 500MA SOT23-5"), ("5V", "", "IC REG BUCK ADJ 3A TO263-5"),
            ("5V", "", "IC REG LIN POS ADJ 1.2V-37V 1.5A"), ("3V3", "", "LDO Voltage Regulators 1A Low Dropout 6V input"),
            ("5V1", "", "DIODE ZENER 5.1V 500MW SOD123"), ("6.4V", "", "TVS DIODE 5VWM 9.2VC SMA"), ("15V", "", "TVS DIODE 13VWM 21.5VC SMA"),
            ("12V", "", "MOSFET N-CH 30V"), ("AMS1117-3.3", "", "IC REG LINEAR 3.3V 1A SOT223"), ("3V3", "", ""), ("", "", "LED RED"),
            # a TVS stands a little more than the rail it is on; 'MOSFET-N', 'Zener5.1V' and a decimal comma on the right part
            ("5V TVS", "", "TVS DIODE 5.25VWM 17VC SOT23-6"), ("TVS 5V", "", "TVS DIODE 5.5VWM 14VC 10USON"),
            ("3.3V TVS", "", "TVS DIODE 3.3VWM 10.4VC SOD923"), ("Zener5.1V", "", "DIODE ZENER 5.1V 500MW SOD123"),
            ("5,1V 0.5W", "", "DIODE ZENER 5.1V 500MW SOD123"), ("MOSFET-N", "", "MOSFET N-CH 30V 5.8A SOT23"),
            ("", "MOSFET N/P 20V", "MOSFET N/P-CH 20V 8SOIC"), ("NPN", "", "TRANS PREBIAS NPN 50V SOT23-3"),
            ("Schottky", "", "DIODE SCHOTTKY 40V 1A SMA"), ("CMOS", "", "TRANS NPN 40V 0.2A SOT23-3"),
            # what a part is for, a maker's name, two names of one kind
            ("", "LDO enable, N-MOSFET", "MOSFET N-CH 60V 115MA SOT23"), ("", "buck low side", "MOSFET N-CH 30V 5.8A SOT23"),
            ("", "op amp wired as a comparator", "IC OPAMP GP 2 CIRCUIT 8SOIC"), ("", "Diodes Inc. 2N7002-7-F", "MOSFET N-CH 60V 115MA SOT23"),
            ("", "Optocoupler", "OPTOISOLATOR 5KV TRANSISTOR 4DIP"), ("LDO", "", "IC REG LINEAR 3.3V 500MA SOT23-5 voltage regulator"),
            ("", "WiFi transceiver module", "RF module, 32-bit MCU")):
        assert not _says(value, desc, listed), (value, desc, listed)
    assert not _says("3V3", kicad="600mA low dropout linear regulator, with enable pin, 3.8V-6V input voltage range, 3.3V fixed positive output, SOT-23-5")
    for value, mpn, listed in (("12V", "MMBZ12VALT1G", "TVS DIODE 8.5VWM 17VC SOT23-3"), ("5V6", "MMBZ5V6ALT1G", "TVS DIODE 3VWM 8VC SOT23-3")):
        assert not L.words_clash({"found": {}}, {}, {"value": value, "mpn": mpn}, {"src_description": listed}), mpn   # (its number says it)
        assert L.words_clash({"found": {}}, {}, {"value": "24V", "mpn": mpn}, {"src_description": listed}), mpn
    st = {"found": {"description": ("MOSFET P-CH", "DigiKey part data")}}          # (only the symbol of this very number)
    assert not L.words_clash(st, {}, {"value": "NMOS"}, {})


@lite
def test_a_p_channel_line_on_an_n_channel_symbol_is_held(tmp_path):
    sym = TL.ksym("BSS138", ["1", "2", "3"], "Q", "Package_TO_SOT_SMD:SOT-23", "https://maker.example/bss138.pdf",
                  "50V Vds, 0.22A Id, N-Channel MOSFET, SOT-23")
    http = TL.FakeHTTP({}, {"Transistor_FET:BSS138": sym})
    for i, (value, wrong) in enumerate((("PMOS", True), ("NMOS", False), ("BSS138", False))):
        it = next(iter(_run(tmp_path / str(i), [f"Q1,1,{value},SOT-23,onsemi,BSS138,"], http=http).values()))
        assert ("says P-channel but the text of KiCad symbol Transistor_FET:BSS138" in _holds(it)) is wrong, (value, _holds(it))


@lite
def test_a_chip_part_whose_footprint_cell_names_another_package_is_held(tmp_path):
    for i, (line, held) in enumerate((("R1,1,10k,SOT-89,Yageo,RC0603FR-0710KL,", True), ("C5,1,100nF,TO-220,Samsung,CL10B104KB8NNNC,", True),
                                      ("R1,1,10k,0603,,,", False), ("R1,1,10k,RES-0603,,,", False))):
        it = next(iter(_run(tmp_path / str(i), [line]).values()))
        assert ("but the BOM footprint says" in _holds(it)) is held and (it["status"] == "held") is held, (line, it["status"], _holds(it))


@lite
def test_an_0603_among_metric_sizes_is_not_read_as_inch(tmp_path):
    metric = ["R1,1,10k,0603,,,", "R2,1,22k,1608,,,", "R3,1,1k,1005,,,"]
    items = _run(tmp_path / "a", metric)
    assert items["RES-10k"]["status"] == "held" and not items["RES-10k"]["source"]["footprint"], items["RES-10k"]["source"]
    for i, more in enumerate((["C1,1,100nF,0805,,,"], ["C1,1,100nF,C_1206,,,"])):           # an inch size in the column: inch
        items = _run(tmp_path / f"b{i}", metric + more)
        assert items["RES-0603-10k"]["status"] == "ready", (more, sorted(items))
    for i, more in enumerate((["L1,1,10uH,2012,,,", "LED1,1,RED,1608,,,"],                              # a coil's or an LED's size,
                              ["C5,1,10uF 16V,3216,,,", "C6,1,47uF 16V,3528,,,"])):                   # a tantalum's case
        items = _run(tmp_path / f"c{i}", ["R1,1,10k,0603,,,", *more])
        assert items["RES-0603-10k"]["status"] == "ready", (more, sorted(items))


@lite
def test_a_question_mark_is_no_part_number(tmp_path):
    it = next(iter(_run(tmp_path, ["R9,1,10k,0603,Yageo,RC0603FR-0710KL?,"]).values()))
    assert it["status"] == "held" and "no part number has a question mark" in _holds(it), _holds(it)
    it = next(iter(_run(tmp_path / "b", [f"R{n},1,{v}k?,0603,,," for n, v in ((10, 10), (11, 22), (12, 33))]).values()))
    assert it["status"] == "ready", _holds(it)                                             # an ohm sign lost on every line


def test_a_rating_with_a_decimal_comma_keeps_its_digits():
    for value, desc, want in (("10uF/6,3V", "", ("", "6.3V", "")), ("10k", "0,25W 0,5%", ("0.5%", "", "0.25W")), ("10k", "0,125 W 1%", ("1%", "", "0.125W")),
                              ("100nF", "0402,16V", ("", "16V", "")), ("22u", "10,16V", ("", "16V", "")), ("0,1uF", "50V 10%", ("10%", "50V", ""))):
        f = RU.line_fields({"value": value, "description": desc}, "Capacitors", "0402")
        assert (f["tolerance"], f["voltage"], f["power"]) == want, (value, desc, f)


def test_one_package_written_two_ways_is_one():
    from ecadlib.providers import in_one_case, one_package
    for a, b in (("SOT-23", "SOT-23-3"), ("DIP-8", "PDIP-8"), ("SMD", "0603"), ("Tube", "SOIC-8"), ("TO-252", "DPAK"), ("QFN-32", "VQFN-32"),
                 ("QFN-32-EP(5x5)", "QFN-32"), ("SOP-20", "SOIC-20_7.5x12.8mm"), ("SMA", "DO-214AC")):
        assert one_package(a, b) and one_package(b, a), (a, b)
    for a, b in (("TSSOP-20", "HTSSOP-20"), ("DIP-8", "SOP-8"), ("SOP-8", "SOIC-8-208mil"), ("SOP-8-EP", "SOP-8"), ("SOT-23", "SOT-23-5"),
                 ("0603", "0805"), ("TO-220-3", "TO-263-2"), ("QFN-32(4x4)", "QFN-32(5x5)"), ("SOIC-16", "SOIC-16_7.5x10.3mm"), ("SMA", "SMB")):
        assert not one_package(a, b) and not one_package(b, a), (a, b)
    one = [{"p": "SOT-23"}, {"p": "SOT-23-3"}]
    assert in_one_case(one, one[0], "", lambda i: i["p"]) == (one[0], [])               # no footprint in the BOM: still one part
    two = [{"p": "PDIP-8"}, {"p": "SOP-8"}]
    assert in_one_case(two, two[0], "DIP-8", lambda i: i["p"]) == (two[0], ["PDIP-8", "SOP-8"])
    assert in_one_case(two, two[0], "", lambda i: i["p"])[0] is None
