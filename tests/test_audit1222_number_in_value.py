"""Code audit 2026-12-22, finding 149: most lists of KiCad and JLCPCB have no part number column, the chip's name stands under
Value or Comment, and every chip, diode and transistor of them was held (402 of 585 real lists: 0 of 3,294 chips released)."""
import json
from pathlib import Path

from ecadlib import altium_export as AE, bom_triage as T, librarian as L, mpn_decode as MD, release_check as RC, rules as RU
from tests.fixtures_lite import lite


def _read(tmp_path, text, name="b.csv", **k):
    (tmp_path / name).write_text(text, encoding="utf-8")
    return T.read_bom(tmp_path / name, **k)


def _plan(tmp_path, text, said=None, **k):
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / "bom.csv").write_text(text, encoding="utf-8")
    plan = L.run(tmp_path / "bom.csv", out=tmp_path / "lib", sources=["standard"], offline=True, cache=tmp_path / "cache", gen_step=False,
                 log=lambda m="", *a, **kw: said.append(str(m)) if said is not None else None, **k)
    return {i["name"]: dict(i, par={p["name"]: p["value"] for p in i["parameters"]}) for i in plan}


def test_a_part_number_written_in_full_is_one():
    whole = ["STM32F103C8T6", "AMS1117-3.3", "LM358", "NE555", "2N7002", "1N4148W-7-F", "1n4148w", "BAT85", "BAT54S,215", "BSS138", "SS34",
             "74HC595", "74HCT245", "SN74LVC1G08DBVR", "MPU-6050", "ICM-42688-P", "HCPL-7840", "GALI-21", "LIS3DH", "NEO-M8N", "4N28",
             "SMBJ5.0A", "SMBJ5366B-TP", "BAT64-04W", "PESD1CAN", "USBLC6-2SC6", "TPD2EUSB30DRTR-TP", "ESP32-WROOM-32E-N8", "ESP32-PICO-D4",
             "RP2040", "ATmega328P-AU", "Atmega32u4", "LMC6772AIMM/NOPB", "LTC2954ITS8-1#TRMPBF", "AVA-183A+", "LFCN-160+", "ABL-16.000MHZ-B2",
             "ABM8-272-T3", "MAX14921ECS+T", "TPS63020DSJR", "XC6206P332MR", "WS2812B", "LTST-C190KGKT", "24LC256T-I/SN", "CP2102N-A02-GQFN24"]
    assert [v for v in whole if T.value_number(v) != (v, "")] == []


def test_what_else_stands_under_value_is_no_part_number():
    other = ["", "10k", "4k7", "100nF", "10uF25V", "10muF", "100P", "8MHz", "32.768kHz", "32kHz768", "ASDMB-16MHz", "3V3", "+5V", "VCC", "1.15Ah",
             "M3", "RED", "LED", "RED-0603", "LED_RED", "D_Schottky", "Conn_01x04", "HDR1X4", "SW_Push", "MOSFET-N", "NPN", "ZD18", "ZD5V1", "LDO3V3",
             "DIOSCH20V", "DISPLAY-128X64", "OLED-0.96", "TP301", "RJ45", "USB-C", "SOT-23", "SOIC-8", "LQFP-48", "0603", "BUZZER-5V", "Version1.1.1",
             "LM7805_TO220", "Pololu_Breakout_DRV8825", "op amp", "LM358 dual", "10k/1%", "C25804", "MMBT3904-C20526", "B100K", "SPST2P", "GL3224-Dual",
             "MOSFET-BSS138-SOT-23", "ComputeModule5-CM5", "N/A", "TBD", "DNP", "CMP-1035-02800-1", "1,2,3", "R1", "https://x.com/lm358"]
    assert [(v, T.value_number(v)) for v in other if T.value_number(v) != ("", "")] == []


def test_an_x_in_the_place_of_what_is_not_said_is_left_open():
    for v in ("STM32G474RBTx", "XC6206PxxxMR", "MCP2515-xST", "CP2102N-Axx-xQFN24", "ECS-2520MV-xxx-xx", "LT3045xDD", "nRF5340-QKxx", "AD40xx"):
        assert T.value_number(v) == ("", "open"), v
    for v in ("MAX3232", "TX0104", "NX3225GA-12.000M-STD-CRG-1", "X50328MSB2GI", "SN74AUP1G34DCKR", "TXS0108EPWR", "BLUEFRUITx"):
        assert T.value_number(v)[1] == "", v                          # an x that is a letter of the name


@lite
def test_a_line_with_no_part_number_takes_the_one_under_value(tmp_path):
    lines, mapping = _read(tmp_path, "Comment,Designator,Footprint\nSTM32F103C8T6,U1,LQFP-48\n2N7002,\"Q1,Q2\",SOT-23\n10k,R1,0603\nUSB4105-GF-A,J1,\n"
                                     "BMP280,J2,PinHeader_1x06_P2.54mm\nM3,H1,\nUSB4105-GF-A,J?,\nCR1220,BT1,\nSTM32G474RBTx,U3,LQFP-64\nLM358,,SOIC-8\n")
    assert [(ln.get("mpn", ""), ln.get("mpn_from", "")) for ln in lines] == [
        ("STM32F103C8T6", "Comment"), ("2N7002", "Comment")] + [("", "")] * 7 + [("LM358", "Comment")], lines
    assert [ln["value"] for ln in lines][:3] == ["STM32F103C8T6", "2N7002", "10k"] and not any(ln.get("bom_hold") for ln in lines), lines
    said = T.columns_note(lines, mapping)
    assert "value from Comment" in said and "part number from Comment on 3 lines" in said and "part number column" not in said, said


@lite
def test_a_part_number_cell_that_says_something_is_left_as_it_is(tmp_path):
    head = "Designator,Value,Footprint,MPN,Manufacturer\n"
    for cell in ("", "-", "~", "--", "#N/A"):                        # an empty cell, a mark, a lookup that broke
        lines, _ = _read(tmp_path, head + f"Q1,BSS138,SOT-23,{cell},\n")
        assert lines[0].get("mpn") == "BSS138", (cell, lines)
    for cell in ("TBD", "N/A", "any", "see note", "BSS84", "SOT-23", "Transistor", "BSS138CT-ND"):       # (DigiKey's order code)
        lines, _ = _read(tmp_path, head + f"Q1,BSS138,SOT-23,{cell},\n")
        assert lines[0].get("mpn") != "BSS138" and "mpn_from" not in lines[0], (cell, lines)
    lines, _ = _read(tmp_path, head + "Q1,BSS138,SOT-23,,\nR1,1,4,7k,0603,,,\n")                           # a shifted row is not read
    assert "mpn" not in lines[1] and lines[1]["bom_hold"], lines


@lite
def test_another_column_that_names_another_part_holds_the_line(tmp_path):
    for head, cell in [("Order no", "BSS84LT1G"), ("Part placed", "BSS138LT1G (onsemi)"), ("Alternative", "BSS123W")]:
        lines, _ = _read(tmp_path, f"Designator,Value,Footprint,{head}\nQ1,BSS138,SOT-23,{cell}\n")
        assert not lines[0].get("mpn") and f"the column '{head}' holds" in lines[0]["bom_hold"], (head, lines)
    same = [("Supplier Part", "863-BSS138", "BSS138"), ("Order no", "AP2204K-5.0", "AP2204K-5.0TRG1"), ("OC_NEWARK", "13T8920", "OPA140AID"),
            ("Farnell", "1773505RL", "BSS138"), ("Cmp name", "BSS84", "BSS138"), ("Symbol", "Q_NMOS_GSD", "BSS138"), ("Price", "0.03", "BSS138")]
    for head, cell, value in same:                                   # an order code, less of the name, the symbol it was drawn with
        lines, _ = _read(tmp_path, f"Designator,Value,Footprint,{head}\nU1,{value},SOT-23,{cell}\n")
        assert lines[0].get("mpn") == value and not lines[0].get("bom_hold"), (head, lines)


@lite
def test_one_column_can_be_the_value_and_the_part_number(tmp_path):
    text = "Comment,Designator,Footprint\n10k,R1,0603\nRC0603FR-0710KL,R2,0603\nT520B157M006ATE035,C1,\n100nF 50V,C2,0402\nUSB4105-GF-A,J1,\n" \
           "1734261-1,J2,\n5V,TP1,\nM3,H1,\nLM358,U1,SOIC-8\nSTM32G474RBTx,U2,\nRED,D1,\nop amp,U3,\n"
    lines, mapping = _read(tmp_path, text, columns={"mpn": "Comment"})
    assert mapping["mpn"] == mapping["value"] == "Comment", mapping
    assert {ln["designator"]: ln.get("mpn", "") for ln in lines} == {
        "R1": "", "R2": "RC0603FR-0710KL", "C1": "T520B157M006ATE035", "C2": "", "J1": "USB4105-GF-A", "J2": "1734261-1", "TP1": "", "H1": "",
        "U1": "LM358", "U2": "", "D1": "", "U3": ""}, lines
    assert [ln["value"] for ln in lines][:4] == ["10k", MD.value_text(MD.decode("RC0603FR-0710KL")), "T520B157M006ATE035", "100nF 50V"], lines
    # a column taken for the part numbers that the rules name for the Value is the Value alone, as before
    lines, mapping = _read(tmp_path, "Ref,Part,Package\nR1,10k,0603\nU1,LM358,SOIC-8\n", columns={"value": "Part"})
    assert mapping.get("mpn") is None and mapping["value"] == "Part" and lines[1]["mpn"] == "LM358", (mapping, lines)


@lite
def test_the_part_keeps_its_name_and_says_where_its_number_is_from(tmp_path):
    said = []
    got = _plan(tmp_path, "Comment,Designator,Footprint\n1N4148W,D1,SOD-123\nUSB4105-GF-A,J1,\n10k,R1,0603\nSTM32G474RBTx,U2,LQFP-64\n", said)
    d = got["1N4148W"]
    assert d["par"]["Manufacturer Part Number"] == d["par"]["Value"] == "1N4148W", d
    assert d["field_sources"]["Manufacturer Part Number"] == "the BOM line gives none: its Comment", d["field_sources"]
    assert "Manufacturer Part Number" not in got["USB4105-GF-A"]["field_sources"] and not got["USB4105-GF-A"]["par"].get("Manufacturer Part Number"), got
    why = " ".join(got["STM32G474RBTx"]["hold_reasons"])
    assert "the Value says 'STM32G474RBTx': the x stands for what is left open" in why, why
    assert any("part number from Comment on 1 line" in m for m in said), said
    review = (tmp_path / "lib" / "review.md").read_text(encoding="utf-8")
    assert "The BOM gives no part number for 1 part: ecadlib took the name under Value or Comment as the number (1N4148W)" in review, review


@lite
def test_a_library_made_before_keeps_its_names_and_what_a_person_released(tmp_path, monkeypatch):
    """The first run is one of before this rule: both diodes were held for the missing number, SS34 was released by hand."""
    bom, rule = "Comment,Designator,Footprint\n1N4148W,D1,SOD-123\nSS34,D2,SMA\n10k,R1,0603\n", T._name_in_value
    fresh = _plan(tmp_path / "fresh", bom)
    monkeypatch.setattr(T, "_name_in_value", lambda *a: "")
    old = _plan(tmp_path / "old", bom, allow=["SS34"])
    assert {n: i["status"] for n, i in old.items()} == {"1N4148W": "held", "SS34": "ready", "RES-0603-10k": "ready"}, old
    monkeypatch.setattr(T, "_name_in_value", rule)
    for _ in range(2):
        new = _plan(tmp_path / "old", bom)
        assert set(new) == set(old) and new["1N4148W"]["par"]["Manufacturer Part Number"] == "1N4148W", new
        # what a part number lets ecadlib ask is asked of the held part: it never goes ready on the checks made without one
        assert new["1N4148W"]["hold_reasons"] == fresh["1N4148W"]["hold_reasons"] and \
            any("only this BOM says which package" in h for h in new["1N4148W"]["hold_reasons"]), new["1N4148W"]
        assert new["SS34"]["status"] == "ready" and not new["SS34"]["par"].get("Manufacturer Part Number"), new["SS34"]
        assert new["SS34"]["change"]["state"] == "held" and "MPN changed" in str(new["SS34"]["change"]), new["SS34"]["change"]


@lite
def test_a_kicad_schematic_is_read_the_same_way(tmp_path):
    from tests.test_bughunt_boma import _sch, _sym
    f = tmp_path / "b.kicad_sch"
    f.write_text(_sch(_sym("U1", "LM358", "Amplifier_Operational:LM358", fp="Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")
                      + _sym("U2", "ATmega328P-A", "MCU:ATmega328P-A", fp="Package_QFP:TQFP-32_7x7mm_P0.8mm") + _sym("R1", "10k")
                      + _sym("D1", "D_Schottky", "Device:D_Schottky", fp="Diode_SMD:D_SMA") + _sym("J1", "BMP280", "Conn:Conn_01x06", fp="")))
    assert {ln["designator"]: ln.get("mpn", "") for ln in T.read_bom(f)[0]} == {
        "U1": "LM358", "U2": "ATmega328P-A", "R1": "", "D1": "", "J1": ""}, T.read_bom(f)[0]


@lite
def test_a_project_s_parts_are_found_in_the_library_by_that_number(tmp_path):
    from ecadlib import project_check as PJ
    _plan(tmp_path, "Designator,Value,Footprint,MPN\nD7,1N4148W,SOD-123,1N4148W\n")
    (tmp_path / "used.csv").write_text("Comment,Designator,Footprint\n1N4148W,D1,SOD-123\nBAT54S,D2,SOT-23\n", encoding="utf-8")
    res = PJ.scan(tmp_path / "used.csv", tmp_path / "lib")
    assert res["parts"]["1N4148W"]["designators"] == ["D1"] and res["not_in_library"] == ["BAT54S"], res


# --- what two fresh reviewers found in the rule (2026-12-22): the older checks compare the number with the Value, and here the two are
# one cell, so the line's other cells are asked -------------------------------------------------------------------------------------

def _lines(tmp_path, head, *rows, **k):
    lines, _ = _read(tmp_path, "\n".join((head, *rows)) + "\n", **k)
    MD.fill_lines(lines)                                             # (as librarian.run does)
    return lines


@lite
def test_an_order_code_that_names_another_part_holds_the_line(tmp_path):
    """OBike.csv of the 589 real lists: an SS8050 (NPN) ordered as MMSS8550-H-TP (PNP) went ready. Typed numbers did too."""
    for head, number, code in [("Digikey PN", "SS8050", "MMSS8550-H-TPMSCT-ND"), ("Digikey PN", "BSS138", "BSS84LT1GOSCT-ND"),
                               ("Digi-Key Part Number", "BAT54C", "BAT54S-FDICT-ND"), ("Mouser", "BSS138", "863-BSS84LT1G"),
                               ("Digikey", "AP22816BKEWT-7", "31-AP22816AKEWT-7CT-ND"), ("Mouser", "STM32F103C8T6", "511-STM32F030C8T6")]:
        for mpn in ("", number):
            ln, = _lines(tmp_path, f"Reference,Value,Footprint,MPN,{head}", f"Q1,{number},SOT-23,{mpn},{code}")
            assert f"the part number {number} and the order code {code} name two different parts" in ln.get("bom_hold", ""), (code, mpn, ln)
    ln, = _lines(tmp_path, "Reference,Value,Footprint,Mouser", "U1,NE555D,SOIC-8,595-LM393DR")     # (another maker's letters: only a read number)
    assert "the order code 595-LM393DR name two" in ln.get("bom_hold", ""), ln
    for head, number, code in [("Digikey PN", "SS8050", "MMSS8050-H-TPMSCT-ND"), ("Digikey PN", "1N5819WS", "5399-1N5819WSCT-ND"),
                               ("Digikey PN", "STM32L072CBT6", "497-17503-ND"), ("Mouser", "MCP6001-OT", "579-MCP6001T-E/OT"),
                               ("Mouser", "TMC2130-LA", "700-TMC2130LA"), ("Digikey PN", "BC847C", "BC847B-FDICT-ND"), ("Digikey PN", "ABM8-272-T3", "X1018-ND"),
                               ("Newark", "SN74LVC2G14DCKR", "76C4204"), ("Digikey PN", "BAT760-7", "BAT760DICT-ND"), ("Digikey PN", "0287020.PXCN", "F4201-ND"),
                               ("Digikey PN", "BAT85", "BAT85S-TAPCT-ND")]:
        for mpn in ("", number):                                     # the same part, another grade of it, or DigiKey's own code for it
            ln, = _lines(tmp_path, f"Reference,Value,Footprint,MPN,{head}", f"Q1,{number},SOT-23,{mpn},{code}")
            assert not ln.get("bom_hold") or not T.value_number(number)[0], (code, mpn, ln)


@lite
def test_the_description_s_output_voltage_is_compared_with_the_number(tmp_path):
    head = "Comment,Description,Designator,Footprint,MPN"
    for number, desc in [("AMS1117-5.0", "LDO regulator 3.3V 1A"), ("LP2985-3.3", "150mA LDO regulator 5.0V"), ("LM2596S-5.0", "Buck regulator 3V3 3A"),
                         ("AMS1117-3.3", "LDO 1,8 V 1A"), ("BZX84C5V1", "Zener 3.3V")]:
        for mpn in ("", number):
            ln, = _lines(tmp_path, head, f'{number},"{desc}",U1,SOT-223,{mpn}')
            assert "one of the two is wrong" in ln.get("bom_hold", ""), (number, desc, ln)
    for number, desc in [("AMS1117-3.3", "LDO regulator 3.3V 1A"), ("AMS1117-3.3", "LDO 5V to 3.3V"), ("AMS1117-3.3", "LDO regulator 1A"), ("AMS1117-1.8", "LDO 1,8 V 1A"),
                         ("LP2985-3.3", "150mA 16V regulator"), ("AMS1117-3.3", "1A LDO, dropout 1.3V, 15V max"), ("AMS1117-5.0", "LDO, 1.1V dropout"),
                         ("LM2596S-12", "Buck 4.5V - 40V input 3A"), ("AMS1117-3.3", "LDO, input 4.75V to 12V"), ("LP2985-3.3", "LDO Vin 5V")]:
        ln, = _lines(tmp_path, head, f'{number},"{desc}",U1,SOT-223,{number}')
        assert not ln.get("bom_hold"), (number, desc, ln)


@lite
def test_a_symbol_of_the_other_polarity_or_pair_holds_the_line(tmp_path):
    """A schematic drawn with a P-channel symbol and an N-channel's number is wired for one of the two."""
    for number, symbol in [("2N7002", "BSS84"), ("BSS138", "Transistor_FET:Q_PMOS_GSD"), ("MMBT3904", "Transistor_BJT:MMBT3906"), ("BC857", "Q_NPN_BEC"),
                           ("BAT54C", "Diode:BAT54S"), ("BAV99", "Diode:BAV70")]:
        for mpn in ("", number):
            ln, = _lines(tmp_path, "Reference,Value,Footprint,MPN,Cmp name", f"Q1,{number},SOT-23,{mpn},{symbol}")
            assert f"the symbol {symbol} and the part number {number} name two different parts" in ln.get("bom_hold", ""), (number, symbol, ln)
    for number, symbol in [("2N7002", "BSS138"), ("BSS138", "Q_NMOS_GSD"), ("AO3400A", "2N7002"), ("BAT54C", "BAT54C"), ("BAT60JFILM", "Diode:BAT60A"),
                           ("BAT54S", "BAT54S-7-F"), ("MMBT3906", "Q_PNP_BEC"), ("MAX3232CDR", "MAX232"), ("BC847BPN", "Q_NPN_PNP_BCE"), ("2N3904", "Q_NPN_EBC")]:
        ln, = _lines(tmp_path, "Reference,Value,Footprint,Cmp name", f"Q1,{number},SOT-23,{symbol}")     # a stand-in with the same pins
        assert not ln.get("bom_hold"), (number, symbol, ln)


def _kicad_plan(tmp_path, text, names, land="SOT-223-3_TabPin2", lib="Regulator_Linear"):
    """A run in which KiCad has these symbols, all on one land."""
    from unittest import mock
    from ecadlib import stdparts as SP
    from tests import test_librarian as TL
    symbols = {f"{lib}:{n}": TL.ksym(n, ["1", "2", "3"], "U", f"Package_TO_SOT_SMD:{land}", "~", "1A Low Dropout regulator") for n in names}
    with mock.patch.dict(TL.FOOTS, {f"Package_TO_SOT_SMD:{land}": SP.build(land)[0]}):
        http = TL.FakeHTTP({}, symbols)
    return TL.run(tmp_path, http=http, sources=["kicad", "standard"], bom=text)[0]


@lite
def test_a_name_that_is_several_parts_is_asked_for_the_whole_number(tmp_path):
    """'AMS1117' under Value is every voltage of it; KiCad's symbol of that name is the adjustable one's, with another pin 1."""
    three = ("AMS1117", "AMS1117-3.3", "AMS1117-5.0")
    one, = _kicad_plan(tmp_path, "Designator,Value,Footprint\nU1,AMS1117,SOT-223-3_TabPin2\n", three).values()
    assert one["status"] == "held" and "is the name of more than one part (KiCad has AMS1117-3.3, AMS1117-5.0" in " ".join(one["hold_reasons"]), one
    for line in ("U1,AMS1117-3.3,SOT-223-3_TabPin2,", "U1,AMS1117,SOT-223-3_TabPin2,AMS1117"):          # the whole number; a typed one
        one, = _kicad_plan(tmp_path, f"Designator,Value,Footprint,MPN\n{line}\n", three).values()
        assert "more than one part" not in " ".join(one["hold_reasons"]), (line, one["hold_reasons"])


def test_what_a_name_leaves_open():
    lib = L.KiCadLibrary.__new__(L.KiCadLibrary)
    lib.symbols = {"AMS1117": ["Regulator_Linear"], "AMS1117-3.3": ["Regulator_Linear"], "TJA1042T": ["Interface_CAN_LIN"],
                   "TJA1042T-3": ["Interface_CAN_LIN"], "BZX84Cxx": ["Diode"]}
    for name, ref, said, left in [
            ("AMS1117", "Regulator_Linear:AMS1117", "", True), ("AMS1117-3.3", "Regulator_Linear:AMS1117-3.3", "", False),
            ("TJA1042T", "Interface_CAN_LIN:TJA1042T", "", False), ("BZX84C", "Diode:BZX84Cxx", "", True),
            ("BZX84C5V1", "Diode:BZX84Cxx", "", False), ("SG-210STF", "Oscillator:SG-210STF", "", True),
            ("SG-210STF", "Oscillator:SG-210STF", "SPXO 25MHz", False), ("G5LE-1", "Relay:G5LE-1", "Relay SPDT 10A", True),
            ("G5LE-1", "Relay:G5LE-1", "Coil: 5VDC", False), ("G2RL-1", "Relay:G2RL-1", "Omron relay, SPDT, 250VAC 12A", True),
            ("ECS-2520MV-160-CN-TR", "Oscillator:ECS-2520MV-xxx-xx", "", False), ("SG-8002CA", "Oscillator:SG-8002CA", "Clock Oscillator 1 to 125 MHz", True)]:
        assert bool(lib.left_open(name, ref, said)) == left, (name, said, lib.left_open(name, ref, said))
    assert not lib.left_open("Si5351C-B-GM", "Oscillator:Si5351C-B-GM", "", "I2C Programmable Any-Frequency CMOS Clock Generator")
    assert not lib.left_open("MAX7375AXR805", "Oscillator:MAX7375AXR805", "", "Silicon Clock Oscillator 8MHz, SC-70-3")


@lite
def test_two_lines_of_one_name_that_say_two_things_are_not_one_part(tmp_path):
    """U1 AMS1117 3.3 V and U2 AMS1117 5 V were one released part: with a number typed on neither, their other cells say it."""
    for head, a, b in [("Voltage", "3.3V", "5V"), ("Description", "diode 3V3", "diode 5V1"), ("Freq", "12MHz", "25 MHz")]:
        for other, held in ((b, True), (a, False), ("", False)):
            one, = _plan(tmp_path, f"Designator,Value,Footprint,{head}\nD1,1N4148W,D_SOD-123,{a}\nD2,1N4148W,D_SOD-123,{other}\n").values()
            assert any("described differently" in h for h in one["hold_reasons"]) == held, (head, other, one["hold_reasons"])


@lite
def test_two_released_parts_of_one_value_stay_two(tmp_path, monkeypatch):
    bom, rule = "Designator,Value,Footprint\nD1,1N4148W,D_SOD-123\nD2,1N4148W,D_SOD-323\n", T._name_in_value
    monkeypatch.setattr(T, "_name_in_value", lambda *a: "")                 # as before the rule: released by hand
    before = {n: i["status"] for n, i in _plan(tmp_path, bom, allow=["1N4148W", "1N4148W-D_SOD-323"]).items()}
    assert before == {"1N4148W": "ready", "1N4148W-D_SOD-323": "ready"}
    monkeypatch.setattr(T, "_name_in_value", rule)
    for _ in range(2):
        assert {n: i["status"] for n, i in _plan(tmp_path, bom).items()} == before


@lite
def test_the_review_names_no_part_that_kept_its_empty_number(tmp_path, monkeypatch):
    bom, rule = "Designator,Value,Footprint\nD1,1N4148W,D_SOD-123\nD2,SS34,D_SMA\n", T._name_in_value
    monkeypatch.setattr(T, "_name_in_value", lambda *a: "")
    _plan(tmp_path, bom, allow=["SS34"])
    monkeypatch.setattr(T, "_name_in_value", rule)
    _plan(tmp_path, bom)
    review = (tmp_path / "lib" / "review.md").read_text(encoding="utf-8")
    assert "ecadlib took the name under Value or Comment as the number (1N4148W)" in review, review


@lite
def test_one_column_named_for_both_is_read_as_both(tmp_path):
    text = "Ref,Value,New Value,Package\nR1,47k,10k,0603\nJ1,USB4105,USB4105-GF-A,\n"
    for columns in ({"value": "New Value", "mpn": "New Value"}, {"mpn": "New Value", "value": "New Value"}):
        lines, _ = _read(tmp_path, text, columns=columns)
        assert [(ln.get("value"), ln.get("mpn", "")) for ln in lines] == [("10k", ""), ("USB4105-GF-A", "USB4105-GF-A")], (columns, lines)


@lite
def test_the_kicad_window_s_list_does_not_say_a_read_number_was_typed(tmp_path, monkeypatch):
    from ecadlib import altium_menu as AM, kicad_menu as KM
    from tests.test_bughunt_boma import _sch, _sym
    fp = "Package_TO_SOT_SMD:SOT-223-3_TabPin2"
    (tmp_path / "b.kicad_sch").write_text(_sch(_sym("U1", "AMS1117", "Regulator_Linear:AMS1117", fp=fp) + _sym("U2", "AMS1117-3.3", "Regulator_Linear:AMS1117-3.3", fp=fp)))
    monkeypatch.setattr(AM, "fill", lambda *a, **k: {"message": "filled."})
    for _ in range(2):                                               # (a second time: the same two rows)
        KM.fill({"workspace": str(tmp_path), "library": str(tmp_path / "lib")}, tmp_path / "b.kicad_sch")
        lines, _ = T.read_bom(tmp_path / AM.MENU_BOM)
        assert [(ln["designator"], ln.get("mpn"), ln.get("mpn_from")) for ln in lines] == [("U1", "AMS1117", "Value"), ("U2", "AMS1117-3.3", "Value")], lines


@lite
def test_a_place_whose_value_says_something_else_is_read_for_no_letter(tmp_path):
    for ref in "R C J P JP CN CON CONN XP XS XU XIC TP H MH MP FID BT BAT".split():                       # (XU1: the socket of U1)
        lines, _ = _read(tmp_path, f"Designator,Value,Footprint\n{ref}1,BMP280,\n")
        assert "mpn" not in lines[0], (ref, lines)


@lite
def test_a_coil_s_description_is_compared_when_its_value_is_the_number(tmp_path):
    for value, mpn in (("SRN4018-100M", ""), ("SRN4018-100M", "SRN4018-100M"), ("", "SRN4018-100M")):
        for said, held in (("Inductor 4.7uH 2A", True), ("Inductor 10uH 2A", False), ("Inductor", False)):
            one, = _plan(tmp_path, f"Designator,Value,Footprint,MPN,Description\nL1,{value},L_Bourns-SRN4018,{mpn},{said}\n").values()
            assert any("one of the two is wrong" in h for h in one["hold_reasons"]) == held, (value, mpn, said, one["hold_reasons"])


@lite
def test_a_number_written_into_a_chinese_remark_is_seen(tmp_path):
    for remark, held in (("改用BSS138", True), ("替换为 BSS138W-7-F", True), ("与C1525相同", False), ("贴片", False), ("замена на BSS138LT1G", True)):
        ln, = _lines(tmp_path, "Designator,Value,Footprint,描述,备注", f"Q1,2N7002,SOT-23,N-MOSFET,{remark}")
        assert ("reads like a part number" in ln.get("bom_hold", "")) == held and bool(ln.get("mpn")) != held, (remark, ln)


def test_a_listing_is_compared_with_the_description_when_the_value_is_the_number():
    """The part search answered, so the number's own code was not asked, and the Value names no value to compare with the listing."""
    par = [{"name": n, "value": "SRN4018-100M"} for n in ("Manufacturer Part Number", "Value")]
    for said, listed, held in (("Inductor 4.7uH 2A", "FIXED IND 10UH 1.5A", True), ("Inductor 10uH", "FIXED IND 10UH 1.5A", False), ("Inductor", "FIXED IND 10UH 1.5A", False),
                               ("Inductor 4.7uH", "", True)):
        item, ln = {"folder": "Lib/Inductors", "parameters": par}, {"designator": "L1", "value": "SRN4018-100M", "mpn": "SRN4018-100M", "description": said}
        why = L.value_clash(item, ln, {"src_description": listed}) or L.value_unchecked(item, {"found": {"description": (listed, "part search")}}, ln)
        assert bool(why) == held, (said, listed, why)
        by_name = dict(ln, mpn="744043100", value="744043100")                                             # (a number no code reads)
        assert bool(L.value_clash(dict(item, parameters=[dict(p, value="744043100") for p in par]), by_name, {"src_description": listed})) == (held and bool(listed))


def test_a_transistor_s_symbol_of_the_other_polarity_is_compared_with_the_part_s_text():
    """A line with no Value or Description that says it: its symbol does (Q_PNP_BEC beside an MMBT3904)."""
    row = {"src_description": "TRANS NPN 40V 0.2A SOT23-3"}
    for cells, held in (({"LibRef": "Q_PNP_BEC"}, True), ({"LibRef": "Q_NPN_BEC"}, False), ({"LibRef": "Q_NPN_PNP_Dual"}, False), ({"Symbol": "Device:Q_PNP_BEC"}, True),
                        ({"Remark": "PNP"}, False)):
        ln = {"designator": "Q1", "value": "X1", "mpn": "X1", "libref": cells.get("LibRef", ""), "other_cells": {k: v for k, v in cells.items() if k != "LibRef"}}
        assert bool(L.words_clash({}, {}, ln, row)) == held, (cells, L.words_clash({}, {}, ln, row))
    zener = {"designator": "D1", "value": "X1", "mpn": "X1", "libref": "D_Schottky"}                       # (another kind of diode: a contradiction too)
    assert L.words_clash({}, {}, zener, {"src_description": "DIODE ZENER 5.1V 300MW SOT23"})
    assert not L.words_clash({}, {}, dict(zener, libref="D"), {"src_description": "DIODE ZENER 5.1V 300MW SOT23"})


@lite
def test_the_project_s_part_list_reads_the_columns_the_library_s_rules_name(tmp_path):
    from ecadlib import project_check as PJ
    _plan(tmp_path, "Designator,Value,Footprint\nD1,1N4148W,D_SOD-123\n")
    (tmp_path / "lib" / "ecadlib.toml").write_text('[bom.columns]\nmpn = "Our name"\n', encoding="utf-8")
    (tmp_path / "used.csv").write_text("Designator,Value,Our name\nD7,x,1N4148W\n", encoding="utf-8")
    assert PJ.scan(tmp_path / "used.csv", tmp_path / "lib")["parts"]["1N4148W"]["designators"] == ["D7"]


_NAMED = (                                                             # (number, description) that names another part
    ("2N7002", "BSS138LT1G onsemi N-channel"), ("2N7002", "BSS138"), ("CH340G", "FT232RL USB UART"), ("CH340G", "USB to UART bridge, FT232RL"),
    ("CH340G", "CH340C USB UART"), ("STM32F103C8T6", "STM32F103CBT6 128 KB flash"), ("AO3400A", "SI2302 N-MOSFET SOT-23"), ("BC847B", "BC846B NPN"),
    ("LM358", "LM393 dual comparator"), ("SS34", "1N5819 Schottky"), ("TL072CDR", "TL074 quad op amp"), ("SN74HC595DR", "74HC165 shift register"))
_SAME_PART = (                                                         # what a right line says
    ("AMS1117-3.3", "3.3 V LDO for ESP32-S3 and peripherals"), ("AMS1117-3.3", "LM1117 3.3V LDO"), ("MMBT3904", "2N3904 NPN in SOT-23"),
    ("SS34", "MP2359 freewheeling Schottky diode"), ("TLV75533PDBVR", "Replaces AMS1117-3.3 (SOT-223)"), ("NE555P", "LM555 timer"),
    ("INA237AIDGSR", "INA237 fitted; INA228AIDGSR is pin-identical and firmware handles both"), ("MAX3232CSE+", "RS232 transceiver"),
    ("MAX31865AAP+", "Dual ratiometric PT100 AFE with SPI"), ("CH340G", "CH340 USB UART"), ("LM358DR", "LM358 dual op amp, SOIC-8"), ("AO3400A", "SI2302 replacement"),
    ("SN74HC595DR", "74HC595 shift register"), ("L7805CV", "LM7805 5V regulator"), ("2N7002", "N-MOSFET, compatible with BSS138"), ("ESP32-WROOM-32E", "ESP32-D0WD-V3 module"),
    ("STM32F103C8T6", "STM32F103 Cortex-M3 64 KB"), ("USB4105-GF-A", "USB2.0 Type-C receptacle, 16P SMD"), ("GRM155R71C104KA88D", "TMC2209 VCC_IO bypass"))


@lite
def test_a_description_that_names_another_part_of_the_same_kind_holds_the_line(tmp_path):
    """Review of the joined pull requests, 2026-12-23: Value 2N7002, no part number, Description 'BSS138' was released."""
    for cells in ("{0},,{1}", ",{0},{1}"):                             # read from the Value, and typed
        for number, desc in _NAMED + _SAME_PART:
            ln = {"designator": "U1", "description": desc, **({"value": number, "mpn": number, "mpn_from": "Value"} if cells[0] == "{" else {"value": "", "mpn": number})}
            got = L.other_part_clash({}, ln)
            assert bool(got) == ((number, desc) in _NAMED), (ln, got)
    assert L.other_part_clash({}, {"designator": "U1", "mpn": "2N7002", "description": "BSS138"}) == (
        "part number: the BOM line's description 'BSS138' names BSS138, another part than its number 2N7002: check which of the two the line is, "
        "then fix the BOM line")
