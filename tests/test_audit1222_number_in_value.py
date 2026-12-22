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
