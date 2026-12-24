"""What a last test on 1,552 real parts lists that no rule was written on let out wrong (2026-12-24; Oliver 12-23: "0 should be wrong").
A resistor without a part number and 'R22' as its Value went out as 0.22 ohm. R in front of a number is the decimal point of a marking, but lists
write 22 ohm so too: where other lists tell which part it is (LCSC C25092, C22775, C22808) every one of them means whole ohms. And an ATMEGA328P went
out on a line whose Value is ATMEGA8: a name with one digit was not taken for a part's.
Plain functions, no pytest needed: python3 -m tests.run_all test_two_readings_1224"""
import json

from ecadlib import kicad_index as KI, librarian as L, messages as M, mpn_decode as MD, release_check as RC, stdparts as SP
from tests import test_librarian as TL
from tests.fixtures_lite import lite

HEAD, LAND = "Designator,Qty,Value,Footprint,MPN,Description", "R_0603_1608Metric"


def _plan(folder, *rows, head=HEAD):
    """{part name: plan item} of a list built offline with the standard source only."""
    folder.mkdir(exist_ok=True)
    (folder / "bom.csv").write_text("\n".join((head, *rows)) + "\n", encoding="utf-8")
    L.run(folder / "bom.csv", out=folder / "lib", sources=["standard"], offline=True, cache=folder / "cache", log=lambda *a, **k: None)
    return {i["name"]: i for i in json.loads((folder / "lib" / "plan.json").read_text(encoding="utf-8"))}


def _why(item):
    return " | ".join(map(str, item.get("hold_reasons") or []))


# ------------------------------------------------------------------ R in front of the number
def test_the_two_readings_of_an_r_in_front():
    for text, both in (("R100", ("100", "0.1")), ("R22", ("22", "0.22")), ("R4700", ("4700", "0.47")), ("R5", ("5", "0.5")), ("R100 1%", ("100", "0.1")),
                       ("R100Ω", ("100", "0.1")), ("R100 ohm", ("100", "0.1")), ("R100OHM", ("100", "0.1")), (" R33 (0603)", ("33", "0.33"))):
        assert KI.r_in_front(text) == both, (text, KI.r_in_front(text))
    # a zero right behind the R is only ever the decimal point's: R010 is 10 milliohm, and nobody writes 010 ohm; the others are other values or none
    for text in ("R010", "R005", "R0", "R000", "R0100", "0R1", "22R", "100R", "R100R", "4R7", "1M", "10k", "R1,R2", "R100/1%", "R5F104", "RES", "", None, "100"):
        assert KI.r_in_front(text) is None, text


@lite
def test_r100_without_a_part_number_waits_and_names_both_values(tmp_path):
    for i, (value, ohm, ohms) in enumerate((("R100", "100", "0.1"), ("R100 1%", "100", "0.1"), ("R100 0603", "100", "0.1"), ("R100 5% 1/10W", "100", "0.1"),
                                            ("R100OHM", "100", "0.1"), ("R100Ω", "100", "0.1"), ("R22", "22", "0.22"), ("R5", "5", "0.5"), ("R4700", "4700", "0.47"))):
        item, = _plan(tmp_path / str(i), f"R1,1,{value},{LAND},,").values()
        why = _why(item)
        assert item["status"] == "held" and f"Value {value!r} reads two ways, {ohm} ohm or {ohms} ohm" in why, (value, item["status"], why)
        assert f"write {ohm}R or {ohms}R" in why and why.count("reads two ways") == 1, why
        assert item["description"].startswith(f"RES {value.split()[0]} "), (value, item["description"])      # no text of the held part says one of the two


@lite
def test_a_value_that_reads_one_way_is_released_as_before(tmp_path):
    for i, (value, said) in enumerate((("100R", "RES 100Ω 0603"), ("0.1R", "RES 0.1Ω 0603"), ("0R1", "RES 0.1Ω 0603"), ("R010", "RES 0.01Ω 0603"), ("R005", "RES 0.005Ω 0603"),
                                       ("R0", "RES 0Ω 0603"), ("4700R", "RES 4.7kΩ 0603"), ("0.47R", "RES 0.47Ω 0603"), ("4K7", "RES 4.7kΩ 0603"), ("1M", "RES 1MΩ 0603"))):
        item, = _plan(tmp_path / str(i), f"R1,1,{value},{LAND},,").values()
        assert (item["status"], item["description"]) == ("ready", said), (value, item["status"], item["description"], _why(item))


@lite
def test_a_value_only_the_description_says_waits_too(tmp_path):
    item, = _plan(tmp_path / "a", f"R1,1,,{LAND},,RES R22 1% 0603").values()
    assert item["status"] == "held" and "reads two ways, 22 ohm or 0.22 ohm" in _why(item), (item["status"], _why(item))
    item, = _plan(tmp_path / "b", f"R1,1,,{LAND},,RES 22R 1% 0603").values()
    assert item["status"] == "ready", _why(item)


@lite
def test_with_a_part_number_the_number_decides_as_before(tmp_path):
    for i, (value, mpn, status) in enumerate((("R100", "RL0603FR-070R1L", "ready"), ("0R1", "RL0603FR-070R1L", "ready"), ("R100", "RC0603FR-07100RL", "held"),
                                              ("100R", "RC0603FR-07100RL", "ready"))):
        item, = _plan(tmp_path / str(i), f"R1,1,{value},{LAND},{mpn},").values()
        assert item["status"] == status and "reads two ways" not in _why(item), (value, mpn, item["status"], _why(item))


@lite
def test_a_line_that_says_0r1_is_not_held_up_by_one_that_says_r100(tmp_path):
    """Both are 0.1 as a number, so they were one part."""
    plan = _plan(tmp_path, f"R1,1,0R1,{LAND},,", f"R2,1,R100,{LAND},,", f"R3,1,0.1R,{LAND},,")
    assert {n: i["status"] for n, i in plan.items()} == {"RES-0603-0R1": "ready", "RES-0603-R100": "held"}, {n: _why(i) for n, i in plan.items()}


@lite
def test_a_line_put_right_is_released(tmp_path):
    first, = _plan(tmp_path, f"R1,1,R22,{LAND},,").values()
    again, = _plan(tmp_path, f"R1,1,R22,{LAND},,").values()
    assert first["status"] == again["status"] == "held" and _why(first) == _why(again), (_why(first), _why(again))
    right = [i for i in _plan(tmp_path, f"R1,1,22R,{LAND},,").values() if i["status"] == "ready"]
    assert [i["description"] for i in right] == ["RES 22Ω 0603"], right


def test_a_part_of_the_own_library_is_not_picked_by_such_a_value():
    own = lambda name, value, ref="R": KI.Symbol("lib", name, {"Value": value, "Reference": ref, "Footprint": f"Resistor_SMD:{ref}_0603_1608Metric"})
    shunt, spelt, coil = own("R_0R1_0603", "0R1"), own("SHUNT", "R100"), own("L_R47", "0R47", "L")

    def pick(parts, value, ref="R"):
        lib = KI.KiCadIndex([])
        lib.symbols.extend(parts)
        return lib.match("", "", value, "0603", ref_class=ref)[0]
    assert pick([shunt], "R100") is None and pick([shunt], "0.1R") is shunt and pick([shunt], "0R1") is shunt
    assert pick([spelt], "0R1") is None and pick([spelt, shunt], "0R1") is shunt
    assert pick([shunt, spelt], "R100") is spelt                        # the very same words: the same part, whichever value it is
    assert pick([coil], "R47", "L") is coil                             # a coil's R47 is 0.47 uH everywhere


def test_a_library_built_before_is_judged_the_same():
    item = lambda value, text: {"name": f"RES-0603-{value}", "folder": "Components/Resistors", "description": text, "parameters": [{"name": "Value", "value": value}],
                                "symbol": {"ref": "Resistor"}, "footprint": {"ref": LAND, "file": "x.PcbLib"}, "librarian": {"passive": True}}
    assert RC.generic_passive(item("0R1", "RES 0.1Ω 0603")) and RC.generic_passive(item("100R", "RES 100Ω 0603"))
    assert not RC.generic_passive(item("R100", "RES 0.1Ω 0603"))
    fails = RC._check_item(item("R100", "RES 0.1Ω 0603"))[0]
    assert ("fields", "Manufacturer Part Number is empty: " + SP.generic_passive_hold("Resistors", "R100")) in fails, fails


def test_coils_and_capacitors_are_read_as_before():
    assert SP.generic_passive_hold("Resistors", "R47") and not SP.generic_passive_hold("Resistors", "R047")
    assert KI.parse_value("R47") == 0.47 and SP.generic_passive_hold("Inductors", "R47") is None
    assert "reads two ways" not in str(SP.generic_passive_hold("Capacitors", "R47"))


def test_the_page_says_it_in_a_sentence():
    e = M.explain("fields: Manufacturer Part Number is empty: " + SP.generic_passive_hold("Resistors", "R100"))
    assert e["code"] == "bom.value_unclear" and "100 ohm or 0.1 ohm" in e["text"] and "100R or 0.1R" in e["text"], e


# ------------------------------------------------------------------ a chip's name with one digit
def _clash(value="", mpn="", desc="", ref="U1"):
    return MD.words_clash({"designator": ref, "value": value, "mpn": mpn, "description": desc})


def test_a_name_with_one_digit_is_compared_with_the_part_number():
    for value, mpn in (("ATMEGA328P", "ATMEGA8-16AU"), ("atmega328p", "ATMEGA8A-AU"), ("ATMEGA8", "ATMEGA328P-AU"), ("ATMEGA8", "ATMEGA88PA-AU"), ("ATMEGA8", "ATMEGA32U4-AU"),
                       ("ATTINY9", "ATTINY10-TSHR"), ("ATMEGA328P 16MHz", "ATMEGA8-16AU")):
        assert "name two different parts" in _clash(value, mpn), (value, mpn, _clash(value, mpn))
    for mpn, desc in (("ATMEGA32U4-AU", "ATMEGA8 microcontroller"), ("ATMEGA8A-AU", "ATMEGA328P MCU"), ("ATMEGA8-16AU", "MCU ATMEGA16A")):
        assert "name two different parts" in _clash("", mpn, desc), (mpn, desc)
    assert "name two different parts" in _clash("ATMEGA8", "", "ATMEGA328P-AU, MCU")               # (no number: the Value is the part's name)


def test_a_name_that_is_the_same_part_or_none_is_left_alone():
    for value, mpn in (("ATMEGA8", "ATMEGA8A-AU"), ("ATMEGA8", "ATMEGA8L-8AU"), ("ATMEGA8", "ATMEGA8-16PU"), ("ATMEGA48/88/168", "ATMEGA88PA-AU"), ("ATMEGA8 16MHz", "ATMEGA8-16AU"),
                       ("ATMEGA256016AU", "ATMEGA2560-16AU"), ("ATTINY85", "ATTINY85-20SU"), ("USB 2.0", "USB4105-GF-A"), ("SARA-R4XX", "SARA-R410M-02B"), ("Teensy4.1", "TEENSY41"),
                       ("200 ohm 1% CRCW2512-HP", "CRCW2512200RFKEGHP"), ("MCU", "ATMEGA8-16AU"), ("", "ATMEGA8-16AU"), ("ATMEGA8", ""), ("UART0 43/44", "UART1 TX17 and BOOT0")):
        assert not _clash(value, mpn), (value, mpn, _clash(value, mpn))
    for mpn, desc in (("ATMEGA8A-AU", "8-bit MCU, replaces ATMEGA8515"), ("ATMEGA16U2-MU", "USB interface for the ATMEGA2560"), ("EMMC04G-MK27-A01C", "SMD IC Memory 4GB eMMC 5.1; VFBGA-153"),
                      ("ATMEGA8A-AU", "ATMEGA8A AVR 8K Flash")):
        assert not _clash("", mpn, desc), (mpn, desc, _clash("", mpn, desc))


@lite
def test_the_whole_line_waits(tmp_path):
    land = "SOIC-8_3.9x4.9mm_P1.27mm"                                    # (the made-up library has no TQFP-32)
    chip = lambda name: TL.ksym(name, [str(i) for i in range(1, 9)], footprint=f"Package_SO:{land}", datasheet="http://ww1.microchip.com/x.pdf", desc="20MHz, 32kB Flash, 2kB SRAM, SOIC-8")
    syms = {f"MCU_Microchip_ATmega:{n}": chip(n) for n in ("ATmega8-16AU", "ATmega328P-AU")}
    for i, (value, mpn, status) in enumerate((("ATMEGA328P", "ATMEGA8-16AU", "held"), ("ATMEGA8", "ATMEGA328P-AU", "held"), ("ATMEGA8", "ATMEGA8-16AU", "ready"),
                                              ("ATMEGA328P", "ATMEGA328P-AU", "ready"))):
        (tmp_path / str(i)).mkdir()
        item, = TL.run(tmp_path / str(i), TL.FakeHTTP(syms=syms), f"{HEAD}\nU1,1,{value},{land},{mpn},\n", sources=["kicad"])[0].values()
        assert item["status"] == status, (value, mpn, item["status"], _why(item))
        assert status == "ready" or "name two different parts" in _why(item), _why(item)
