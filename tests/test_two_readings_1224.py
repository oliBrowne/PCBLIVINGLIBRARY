"""What a last test on 1,552 real parts lists that no rule was written on let out wrong (2026-12-24; Oliver 12-23: "0 should be wrong").
A resistor without a part number and 'R22' as its Value went out as 0.22 ohm. R in front of a number is the decimal point of a marking, but lists
write 22 ohm so too: where other lists tell which part it is (LCSC C25092, C22775, C22808) every one of them means whole ohms. And an ATMEGA328P went
out on a line whose Value is ATMEGA8: a name with one digit was not taken for a part's.
Plain functions, no pytest needed: python3 -m tests.run_all test_two_readings_1224"""
import json
import re
from unittest import mock

from ecadlib import kicad_index as KI, librarian as L, messages as M, mpn_decode as MD, release_check as RC, resolve as R, stdparts as SP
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
    # any other word: held then as now, and in the same words, or a release-anyway of that part would no longer count
    cap = {"name": "CAP-47uF63Vsolid", "folder": "Components/Capacitors", "description": "Capacitor", "parameters": [{"name": "Value", "value": "47uF 63V solid"}],
           "symbol": {"ref": "Capacitor"}, "footprint": {"ref": "C_1210_3225Metric", "file": "x.PcbLib"}, "librarian": {"passive": True}}
    assert not RC.generic_passive(cap) and ("fields", "Manufacturer Part Number is empty") in RC._check_item(cap)[0], RC._check_item(cap)[0]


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


# ------------------------------------------------------------------ KiCad's own words against its own footprint
# (the Si8663BD-B-IS of one of those lists, a wide isolator, went out on the narrow SOIC-16 that KiCad's symbol names; its description says SOIC-16W)
TSSOP14, SOIC16, SOT23, QFN24 = ("Package_SO:TSSOP-14_4.4x5mm_P0.65mm", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", "Package_TO_SOT_SMD:SOT-23",
                                 "Package_DFN_QFN:Texas_RTW_WQFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm_ThermalVias")
MSP, ISO = ("MSP430G2231IN14", TSSOP14, "16MHz, 2kB Flash, 128B RAM, DIP-14", 14), ("Si8663BD-B-IS", SOIC16, "Digital Isolator, 5kV isolation, Fail-Safe Low, SOIC-16W", 16)


LT, PIC, PW = (("LT1307CMS8", "Package_SO:MSOP-10_3x3mm_P0.5mm", "Boost Converter, MSOP-8", 10), ("PIC18F97J60", "Package_QFP:TQFP-100_12x12mm_P0.4mm", "8K Buffer, TQFP100 (14x14mm)", 100),
               ("MSP430F1122IPW", "Package_SO:TSSOP-28_4.4x9.7mm_P0.65mm", "256B RAM, TSSOP-20", 28))


def _draw(name, pins):
    """A footprint of this name: ecadlib's own drawing of it, or else two plain rows of pads."""
    try:
        return SP.build(name)[0]
    except KeyError:
        side, pitch = pins // 2, float(re.search(r"_P([\d.]+)mm", name)[1])
        pads = "".join(f'(pad "{i + 1}" smd rect (at {-3 if i < side else 3} {round((i if i < side else pins - 1 - i) * pitch, 3)}) (size 1.4 {pitch * 0.6:.3f}) (layers "F.Cu" "F.Paste" "F.Mask"))\n' for i in range(pins))
        box = [(-2, -1), (2, -1), (2, side * pitch), (-2, side * pitch)]
        edge = "".join(f'(fp_line (start {a[0]} {a[1]}) (end {b[0]} {b[1]}) (stroke (width 0.1) (type solid)) (layer "{on}"))\n' for on in ("F.Fab", "F.SilkS") for a, b in zip(box, box[1:] + box[:1]))
        return (f'(footprint "{name}" (version 20240108) (generator "test") (layer "F.Cu") (attr smd)\n(property "Reference" "REF**" (at 0 -2) (layer "F.SilkS"))\n'
                f'(property "Value" "{name}" (at 0 -3) (layer "F.Fab"))\n{edge}(fp_rect (start -4 -1.5) (end 4 {side * pitch + 0.5}) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))\n{pads})\n')


def _own(folder, part, cell="", desc="", **kw):
    """The plan item of a one-line list for a part that KiCad has: (its name, the footprint its symbol names, the symbol's description, its pins)."""
    name, land, words, pins = part
    folder.mkdir(exist_ok=True)
    with mock.patch.dict(TL.FOOTS, {land: _draw(land.split(":")[1], pins)}):
        http = TL.FakeHTTP(syms={f"Test_Chips:{name}": TL.ksym(name, [str(i) for i in range(1, pins + 1)], footprint=land, desc=words)})
    items, _ = TL.run(folder, http, f"{HEAD}\nU1,1,{name},{cell},{name},{desc}\n", sources=["kicad"], **kw)
    return next(iter(items.values()))


def test_what_kicads_words_name_beside_its_own_footprint():
    for land, words, said in ((TSSOP14, MSP[2], "a 14-pin DIP outline"), (SOIC16, ISO[2], "SOIC-16W"), (SOT23, "Dual schottky barrier diode, in series, SOT-323", "SOT-323"),
                              ("Package_SO:TSSOP-28_4.4x9.7mm_P0.65mm", "256B RAM, TSSOP-20", "a 20-pin TSSOP outline"), ("Package_SO:MSOP-10_3x3mm_P0.5mm", "Converter, MSOP-8", "an 8-pin MSOP outline"),
                              ("Package_QFP:TQFP-100_12x12mm_P0.4mm", "8K Buffer, TQFP100 (14x14mm)", "a 100-pin QFP outline 14 mm wide"),
                              ("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "Flash Memory, SOIC-8 (208 mil)", "an 8-pin SO outline 5.3 mm wide")):
        lib = "Diode" if land == SOT23 else "Test_Chips"
        assert L.says_other_package(f"{lib}:X", {"Footprint": land, "Description": words}) == said, (land, words, L.says_other_package(f"{lib}:X", {"Footprint": land, "Description": words}))


def test_words_that_name_the_footprint_another_way_are_no_doubt():
    for land, words in ((TSSOP14, "2kB Flash, 128B RAM, TSSOP-14"), (SOIC16, "Isolator, SOIC-16"), ("Package_SO:SOIC-16W_7.5x10.3mm_P1.27mm", ISO[2]), (TSSOP14, "Microcontroller"), (TSSOP14, ""),
                        (SOIC16, "Isolator, SOIC-16N"), ("", MSP[2]), ("Package_SO:SOIC-16W_5.3x10.2mm_P1.27mm", "Level shifter, SOIC-16W"),
                        # leads left out, counted either way; a name with both counts; one family of several
                        ("Package_DIP:DIP-8-N7_W7.62mm", "Switcher, 250mA Ipk, DIP-7"), ("Package_DIP:DIP-8-N6_W7.62mm", "SMPS Controller, DIP-7"), ("Package_SO:SOIC-8-N7_3.9x4.9mm_P1.27mm", "4.5us, SOIC-7"),
                        ("Package_SO:Analog_MSOP-12-16-1EP_3x4.039mm_P0.5mm_EP1.651x2.845mm", "converter, MSOP-16(12)"), ("Package_SO:SOIC-14-16_3.9x9.9mm_P1.27mm", "LLC Controller, SOIC-16"),
                        ("Package_SO:Linear_HTSSOP-31-38-1EP_4.4x9.7mm_P0.5mm_EP2.74x4.75mm", "400kHz, HTSSOP-38(31)"), ("Package_TO_SOT_THT:TO-220-3_Vertical", "Regulator, 3.3V, TO-220/TO-263"),
                        ("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "Dual Operational Amplifiers, DIP-8/SOIC-8/TO-99-8"), ("Package_TO_SOT_SMD:SOT-23-5", "250mA LDO, SOT-23-5")):
        assert L.says_other_package("Test_Chips:X", {"Footprint": land, "Description": words}) == "", (land, words, L.says_other_package("Test_Chips:X", {"Footprint": land, "Description": words}))


@lite
def test_a_part_whose_symbol_contradicts_itself_waits(tmp_path):
    for i, part in enumerate((MSP, ISO)):
        item = _own(tmp_path / str(i), part)
        name, land, said = part[0], part[1], ("a 14-pin DIP outline", "SOIC-16W")[i]
        assert item["status"] == "held" and item["hold_reasons"] == [
            f"verify: package: KiCad's symbol Test_Chips:{name} names the footprint {land.split(':')[1]}, but its own description names {said}, and nothing else says which of the "
            f"two {name} comes in (land built: kicad:{land}): check which package the part has"], item["hold_reasons"]
    for i, part in enumerate(((*MSP[:2], "2kB Flash, 128B RAM, TSSOP-14", 14), (*ISO[:2], "Digital Isolator, SOIC-16", 16), (*MSP[:2], "Microcontroller", 14))):
        assert _own(tmp_path / f"same{i}", part)["status"] == "ready"


@lite
def test_the_lists_own_word_for_the_package_settles_it(tmp_path):
    n = 0
    for part, cell, desc, now in ((MSP, "TSSOP-14", "", "ready"), (MSP, "TSSOP14", "", "ready"), (MSP, "MyParts:TSSOP-14_4.4x5mm_P0.65mm", "", "ready"), (MSP, "", "16MHz 2kB 14-TSSOP", "ready"),
                                  # KiCad writes the symbol's footprint into the list by itself: its own name says nothing new
                                  (MSP, TSSOP14, "", "asked"), (MSP, TSSOP14.split(":")[1], "", "asked"), (ISO, SOIC16, "", "asked"),
                                  # the list names the other one: held for that, as before, and not asked twice
                                  (MSP, "DIP-14", "", "held"), (MSP, "", "16MHz 2kB 14-DIP", "held"), (ISO, "SOIC-16W", "", "held"),
                                  # the width is the question here, and "SOIC-16" is what lists write for both
                                  (ISO, "SOIC-16", "", "asked"), (ISO, "", "Isolator SOIC-16", "asked"), (ISO, "SOIC-16N", "", "ready"), (ISO, "SOIC127P600X175-16N", "", "ready"),
                                  (ISO, "SOIC-16_L9.9-W3.9-P1.27-LS6.0-BL", "", "ready")):
        n += 1
        item = _own(tmp_path / str(n), part, cell, desc)
        asked = sum("but its own description names" in h for h in item["hold_reasons"])
        assert (item["status"], asked) == ("ready" if now == "ready" else "held", now == "asked"), (part[0], cell, desc, item["status"], item["hold_reasons"])
        assert now != "asked" or len(item["hold_reasons"]) == 1, item["hold_reasons"]


def test_a_word_that_fits_both_packages_settles_nothing():
    """KiCad's own two words differ in the outline, the count of leads or the body's width: only a text that says that one is a second word."""
    TSSOP28, MSOP10, DPAK, TQFP = "TSSOP-28_4.4x9.7mm_P0.65mm", "MSOP-10_3x3mm_P0.5mm", "TO-252-3_TabPin2", "TQFP-100_12x12mm_P0.4mm"
    for land, other, yes, no in (
            (TSSOP28, "a 20-pin TSSOP outline", ("TSSOP-28", "28TSSOP", '28-TSSOP (0.173", 4.40mm Width)', TSSOP28), ("TSSOP", "TSSOP-20", "TSSOP-20 / TSSOP-28", "PW", "")),
            (MSOP10, "an 8-pin MSOP outline", ("MSOP-10", '10-TFSOP, 10-MSOP (0.118", 3.00mm Width)', "10-MSOP"), ("MSOP", "MSOP-8", '8-TSSOP, 8-MSOP (0.118", 3.00mm Width)', "MS")),
            (TQFP, "a 100-pin QFP outline 14 mm wide", ("100-TQFP (12x12)", TQFP, "TQFP-100 12x12"), ("TQFP-100", "100-TQFP", "LQFP100", "100-TQFP (14x14)", "TQFP")),
            (DPAK, "TO-252-5", ("TO-252-3", "TO-252-3, DPAK (2 Leads + Tab), SC-63"), ("DPAK", "TO-252", "D-PAK 5 lead", "TO-252AA", "TO-252-5, DPAK (4 Leads + Tab), TO-252AD")),
            ("TSOT-23-6", "TSOT-23-5", ("TSOT-23-6", "TSOT23-6", "SOT-23-6 Thin, TSOT-23-6"), ("TSOT-23", "TSOT-23-5", "SOT-23-5 Thin, TSOT-23-5")),
            ("SOT-23", "SOT-323", ("SOT-23", "SOT23", "TO-236-3, SC-59, SOT-23-3"), ("SOT-323", "SOT-23 / SOT-323", "SC-70, SOT-323", "")),
            ("LFCSP-WD-10-1EP_3x3mm_P0.5mm_EP1.64x2.38mm", "SOT-23-6/SOT-363", ("LFCSP-WD-10-1EP_3x3mm_P0.5mm_EP1.64x2.38mm",), ("LFCSP-WD-10 / SOT-23-6", "SOT-23-6", "IC OPAMP")),
            ("TSSOP-24_4.4x7.8mm_P0.65mm", "a 24-pin SO outline", ("TSSOP-24", "TSSOP"), ("SOP", "SOIC-24", "24-SOIC")),
            ("SOIC-16_3.9x9.9mm_P1.27mm", "SOIC-16W", ("SOIC-16N", '16-SOIC (0.154", 3.90mm Width)'), ("SOIC-16", "16-SOIC", "SOIC", '16-SOIC (0.295", 7.50mm Width)'))):
        for text in (*yes, *no):
            assert L._says_which(text, land, other) == (text in yes), (land, other, text)


@lite
def test_a_cell_that_fits_both_packages_does_not_let_the_part_out(tmp_path):
    n = 0
    for part, cell, now in ((LT, "MSOP", "asked"), (LT, "MSOP-10", "ready"), (PIC, "TQFP-100", "asked"), (PIC, "LQFP100", "asked"), (PIC, "TQFP-100 12x12", "ready"), (PW, "TSSOP", "asked"), (PW, "TSSOP-28", "ready")):
        n += 1
        item = _own(tmp_path / str(n), part, cell)
        assert item["status"] == ("ready" if now == "ready" else "held") and sum("but its own description names" in h for h in item["hold_reasons"]) == (now == "asked"), (part[0], cell, item["hold_reasons"])


def test_a_part_search_the_number_or_the_sheet_settles_it():
    def asked(part, says, row=None, pdf=None, **more):
        name, land = part[:2]
        st = {"footprint": {"source": "kicad:" + land}, "symbol": {"source": f"kicad:Test_Chips:{name}"}, "hint_fp": land, "hint_by": {"symbol": f"kicad:Test_Chips:{name}", "says": says},
              "kicad_pair": land, "verify": [], "tried": [], **more}
        item = {"name": name, "folder": "Components/ICs", "parameters": [{"name": "Manufacturer Part Number", "value": name}], "footprint": {}}
        return L.package_unconfirmed(st, item, {"designator": "U1", "value": name, "mpn": name}, row or {}, None, pdf=pdf)
    dip, wide = "a 14-pin DIP outline", "SOIC-16W"
    assert "names the footprint TSSOP-14" in asked(MSP, dip) and asked(MSP, "") is None
    listing = lambda case, device="", text="": {"src_package": case, "src_package_device": device, "src_description": text, "status": "found"}
    assert asked(MSP, dip, listing('14-TSSOP (0.173", 4.40mm Width)', "14-TSSOP")) is None
    assert asked(MSP, dip, listing("", "", "IC MCU 16BIT 2KB FLASH 14TSSOP")) is None
    assert "nothing else says" in asked(MSP, dip, listing("", "", "IC MCU 16BIT 2KB FLASH"))
    assert "nothing else says" in asked(MSP, dip, dict(listing('14-TSSOP (0.173", 4.40mm Width)'), src_several="A; B"))        # (several makers' number: not this part's)
    assert asked(ISO, wide, listing('16-SOIC (0.154", 3.90mm Width)', "16-SOIC")) is None
    assert "nothing else says" in asked(ISO, wide, listing("SOIC-16")) and "nothing else says" in asked(ISO, wide, listing("", "", "Digital Isolators 16-SOIC"))
    # a listing that names the outline and the count is enough, also where it gives no size (24 pins on one side, 28 on the other)
    assert asked(("AD7794", "Package_SO:TSSOP-24_4.4x7.8mm_P0.65mm"), "a 28-pin TSSOP outline", listing('24-TSSOP (0.173", 4.40mm Width)', "24-TSSOP")) is None
    assert asked(("FT201XQ", "Package_DFN_QFN:QFN-16-1EP_4x4mm_P0.65mm_EP2.1x2.1mm"), "a 10-pin QFN outline", listing("16-VFQFN Exposed Pad", "16-QFN (4x4)")) is None
    assert asked(("PIC12F1840-I/MC", "Package_DFN_QFN:DFN-8-1EP_3x2mm_P0.5mm_EP1.7x1.4mm"), "an 8-pin DIP outline", listing("8-VDFN Exposed Pad", "8-DFN (2x3)")) is None
    assert asked(PIC, "a 100-pin QFP outline 14 mm wide", listing("100-TQFP", "100-TQFP (12x12)", "IC MCU 100TQFP")) is None
    for row in (listing("100-TQFP", "100-TQFP (14x14)", "IC MCU 100TQFP"), listing("100-TQFP", "", "IC MCU 100TQFP"), listing("", "", "IC MCU 100TQFP")):
        assert "nothing else says" in asked(PIC, "a 100-pin QFP outline 14 mm wide", row), row
    # a maker's letters name the outline, not how many leads it has (PW is TSSOP-20 and TSSOP-28)
    assert "nothing else says" in asked(PW, "a 20-pin TSSOP outline", dict(src_manufacturer="Texas Instruments", status="found"))
    assert asked(PW, "a 24-pin SO outline", dict(src_manufacturer="Texas Instruments", status="found")) is None
    # KiCad says 32 leads, the listing says which package it is: the pad's size is KiCad's word as for any other part
    assert asked(("BQ25601RTWR", QFN24), "a 32-pin QFN outline", listing("24-WFQFN Exposed Pad", "24-WQFN (4x4)")) is None
    # the footprint was found another way, or somebody replaced a symbol that was only a near match: nothing of KiCad's own pair is asked about
    assert asked(MSP, dip, hint_fp=SOIC16) is None
    # the sheet's own table of ordering numbers
    with mock.patch.object(L, "_datasheet_confirms", lambda *a, **k: True):
        assert asked(MSP, dip, pdf=lambda: (b"%PDF", "https://example.com/x.pdf")) is None


@lite
def test_your_answer_settles_it_and_a_released_part_stays_released(tmp_path):
    """The footprint you pick, or a yes to the part as it is, ends the question on every later run; a part an older version released is not taken back."""
    sot = "Package_TO_SOT_SMD:SOT-23"
    for i, answer in enumerate(("same", "other", "yes")):
        d = tmp_path / answer
        item = _own(d, MSP)
        with mock.patch.dict(TL.FOOTS, {l: SP.build(l.split(":")[1])[0] for l in (TSSOP14, SOIC16, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm")}):
            http = TL.FakeHTTP(syms={f"Test_Chips:{MSP[0]}": TL.ksym(MSP[0], [str(i) for i in range(1, 15)], footprint=TSSOP14, desc=MSP[2])})
        plan = d / "out" / "plan.json"
        if answer == "yes":
            assert RC.main([str(plan), "--allow", item["name"], "--reason", "checked with the datasheet"]) == 0
        else:
            land = TSSOP14 if answer == "same" else "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm"
            R.choose(plan, item["name"], "footprint", "kicad:" + land, src=R.Sources(d / "cache", http=http), user="A Person <a@example.com>")
        now, = json.loads(plan.read_text(encoding="utf-8"))
        assert (now["status"], now["hold_reasons"]) == ("ready", []), (answer, now["hold_reasons"])
        for kw in ({}, {"refresh": [item["name"]]}):
            now = _own(d, MSP, **kw)
            assert now["status"] == "ready" and not now.get("change"), (answer, kw, now["hold_reasons"], now.get("change"))
    with mock.patch.object(L, "says_other_package", lambda *a: ""):                    # (as 0.4.1 released it)
        was = _own(tmp_path / "old", MSP)
    assert was["status"] == "ready"
    now = _own(tmp_path / "old", MSP)
    assert (now["status"], now["hold_reasons"], now.get("change")) == ("ready", [], None), (now["hold_reasons"], now.get("change"))


def test_the_page_says_that_kicad_contradicts_itself():
    e = M.explain(f"verify: package: KiCad's symbol Test_Chips:{MSP[0]} names the footprint TSSOP-14_4.4x5mm_P0.65mm, but its own description names a 14-pin DIP outline, and nothing else "
                  f"says which of the two {MSP[0]} comes in (land built: kicad:{TSSOP14}): check which package the part has")
    assert e["code"] == "librarian.symbol_contradicts_itself" and "TSSOP-14" in e["text"] and "14-pin DIP" in e["text"] and "datasheet" in e["fix"], e
