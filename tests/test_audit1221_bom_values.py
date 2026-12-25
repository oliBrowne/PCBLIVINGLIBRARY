"""Code audit 2026-12-21, how a Value cell is read (BOM-1, BOM-2, BOM-3, BOM-6, BOM-10, BOM-14 and the small items on
undecided values, a designator on two lines and mixed designators): a value the tool did not fully understand is held,
never built as something else, and the ordinary line next to it is still released.
Run:  python3 -m tests.run_all test_audit1221_bom_values"""
import csv
import io
import json
import tempfile
import time
from pathlib import Path

from ecadlib import bom_triage as T, kicad_index as K, librarian as L, stdparts as SP
from tests.fixtures_lite import lite

R, C = "R_0603_1608Metric", "C_0603_1608Metric"


def _run(tmp_path, header, *rows, name="bom.csv", sep=","):
    """The librarian offline, standard source only, on one BOM of these rows -> the plan's items."""
    d = Path(tempfile.mkdtemp(dir=tmp_path))
    buf = io.StringIO()
    csv.writer(buf, delimiter=sep).writerows([header, *rows])
    (d / name).write_text(buf.getvalue(), encoding="utf-8")
    L.run(d / name, out=d / "lib", sources=["standard"], offline=True, cache=d / "cache", log=lambda *a, **k: None)
    return json.loads((d / "lib" / "plan.json").read_text(encoding="utf-8"))


def _why(item):
    return " | ".join(str(x) for x in (item.get("release_check") or {}).get("failures") or [])


def _one(tmp_path, value, ref="R1", desc="", mpn="", header="Value"):
    """(status, description, why held) of the one part of a one-line BOM."""
    items = _run(tmp_path, ["Designator", header, "Footprint", "Description", "Manufacturer Part Number"],
                 [ref, value, C if ref.startswith("C") else R, desc, mpn])
    assert len(items) == 1, items
    return items[0]["status"], items[0]["description"], _why(items[0])


# ---------------------------------------------------------------- BOM-2: a multiplier written as a word
def test_unit_words_are_read_with_their_multiplier():
    for text, want in [("10 kOm", (1e4, "R")), ("100 kOm", (1e5, "R")), ("10kOm", (1e4, "R")), ("10 KOhm", (1e4, "R")),
                       ("5.1 kR", (5.1e3, "R")), ("5.21kR", (5.21e3, "R")), ("10KR", (1e4, "R")), ("4.7 kR 1%", (4.7e3, "R")),
                       ("1 Meg", (1e6, "")), ("1 MEG", (1e6, "")), ("1meg", (1e6, "")), ("1 meg 1%", (1e6, "")),
                       ("1 Mega", (1e6, "")), ("10mega", (1e7, "")), ("2.2 Megohm", (2.2e6, "R")), ("2.2 MegOhms", (2.2e6, "R")),
                       ("2.2 mega-ohm", (2.2e6, "R")), ("2.2 megaohms", (2.2e6, "R")), ("10 kilohm", (1e4, "R")),
                       ("10 kilo ohms", (1e4, "R")), ("10 kiloohm", (1e4, "R")), ("5 milliohm", (5e-3, "R")),
                       ("10 om", (10.0, "R")), ("10 Oms", (10.0, "R")), ("47 komh", (4.7e4, "R")), ("10 kohn", (1e4, "R")),
                       ("1 Mohmm", (1e6, "R")), ("100 nanofarad", (1e-7, "F")), ("4.7 microfarads", (4.7e-6, "F")),
                       ("22 picofarad", (2.2e-11, "F")), ("22 pico farad", (2.2e-11, "F")), ("10 uFarad", (1e-5, "F")),
                       ("10 microhenry", (1e-5, "H"))]:
        v, u = K.parse_value(text, True)
        assert v is not None and abs(v - want[0]) <= 1e-9 * want[0] and u == want[1], (text, v, u)
    for text in ("10k", "10 k", "10 kohm", "4k7", "4.7 k ohm", "1 M", "1M5", "1meg5", "100 nF", "4u7", "10 Ohm", "0R", "0.1 uF 16V",
                 "10 mOhm", "R47", "R005", "3V3", "12 MHz", "10megHz", "500 mA", "4,7k"):
        assert K.parse_value(text) is not None, text


def test_a_multiplier_the_reader_does_not_use_leaves_the_value_unread():
    for text in ("10 kFoo", "4.7 k5%", "1 k5", "0.1 uF50V", "20 mR", "10 kilo", "10 MFD", "100 pfoo", "10 kohmios",
                 "0448.400MR", "0402KR", "10mR"):                     # (fuse numbers, a size: no value)
        assert K.parse_value(text) is None, (text, K.parse_value(text))
    for text, want in [("10k1%", 1e4), ("100n5%", 1e-7), ("10k1% 0603", 1e4), ("10k1", 10100.0), ("10k 1%", 1e4)]:
        assert abs(K.parse_value(text) - want) < want * 1e-9, text       # '10k1%' was 10.1 kohm, then unread; a % needs its number
    for text, want in [("47 KOA", 47.0), ("100 metal film", 100.0), ("220 max", 220.0), ("10 pull-up", 10.0), ("8 pin", None)]:
        assert K.parse_value(text) == want, text
    assert L.passive_value("100 nominal", "Capacitors") is None          # (the 'n' is no nano: was 100 farad)
    assert L.passive_value("47 KOA", "Resistors") is None and L.passive_value("47k KOA", "Resistors") == 47e3


@lite
def test_a_multiplier_word_is_built_right_or_held(tmp_path):
    for ref, value, desc in [("R1", "10 kOm", "RES 10kΩ 0603"), ("R1", "1 Meg", "RES 1MΩ 0603"), ("R1", "1 MEG", "RES 1MΩ 0603"),
                             ("R1", "5.1 kR", "RES 5.1kΩ 0603"), ("R1", "2.2 Megohm", "RES 2.2MΩ 0603"),
                             ("R1", "10 kilohm", "RES 10kΩ 0603"), ("R1", "10 ohn", "RES 10Ω 0603"),
                             ("C1", "100 nanofarad", "CAP 100nF 0603"), ("C1", "10 MICROFARAD", "CAP 10uF 0603"),
                             ("R1", "10 k", "RES 10kΩ 0603"), ("R1", "4k7 1%", "RES 4.7kΩ 1% 0603")]:
        st, got, why = _one(tmp_path, value, ref)
        assert (st, got) == ("ready", desc), (value, st, got, why)
    for ref, value, desc, mpn, word in [("R1", "10 kFoo", "Resistor", "", "kFoo"), ("C1", "0.1 uF50V", "Ceramic capacitor", "", "uF50V"),
                                        ("R1", "4.7 k5%", "Resistor", "", "k5%"), ("C1", "10 MFD", "Ceramic capacitor", "", "MFD"),
                                        ("C1", "100 nfoo", "Ceramic capacitor", "GRM188R71H104KA93D", "nfoo")]:
        st, got, why = _one(tmp_path, value, ref, desc, mpn)
        assert st == "held" and word in why, (value, st, got, why)


@lite
def test_a_multiplier_word_is_compared_with_the_part_number(tmp_path):
    assert _one(tmp_path, "10 kOm", mpn="RC0603FR-0710KL")[0] == "ready"
    st, _, why = _one(tmp_path, "10 kOm", mpn="RC0603FR-0710RL")        # was 'agrees': the value read as 10 ohm
    assert st == "held" and "10 kOm" in why, (st, why)


# ---------------------------------------------------------------- BOM-3: several values in one cell
TWO_VALUES = [("R", v) for v in (
    "120, 10k, 80", "10k/12k 1%", "10k -> 22k", "10k => 22k", "10k was 22k", "10k change to 22k", "10k or 12k", "10k/20k",
    "22R, 22R, 10K", "0-10K", "5k-500k", "100, 220", "100 or 220", "10k, 22", "100/220", "R47, R10", "10 kOm / 1 Meg", "10k 0603 22k",
    "100 220", "100\n220", "4 7", "100-220", "10k–22k", "10k→22k", "10k..22k", "10k<22k", "10k,22,47", "120,10k,80", "10k?22k", "10k, 10", "10k,1", "100, 10", "100 or 10", "120,10k", "10,22", "4,7001k 1%", "100+220",
    "10k 47k", "10k/47k", "10k or 47k", "10k; 47k", "10k (47k)", "47k was 10k", "10k|47k")] + [
    ("C", v) for v in ("10nF, 1uF, 100nF", "5pF-100pF", "5pF-100pF;optional", "5-100pF", "100n (1u)", "100nF or 1uF", "2pF~6pF",
                       "1u or 4u7 for adjustable version", "90 pF (Rev 1.1: 12-18 pF)", "4 7uF", "100N, 1U", "10, 22",
                       "4.7pF, 0.5pF", "10nF 0.5nF", "100pF 0.5pF", "100n–1u", "100n→1u", "104/103", "104, 103", "0.1 0.01", "100n\n1u", "100,10n", "120,22nF/50V", "1uF/10uF", "1uF 100nF 16V")] + [
    ("L", v) for v in ("10uH/22uH", "10uH -> 4.7uH", "600R@100MHz, 120R@100MHz", "10uH→22uH", "10uH–22uH")]
ONE_VALUE = [("R", v) for v in (
    "4k7 1%", "0R (jumper)", "10k 0603", "0603 10k", "10K 5% .1W 0603", "4K7 1 0402", "33R 1 0402", "RES 10K OHM 1% 1/10W 0603",
    "1/4W 10k", "10k (10K)", "4.7k 4k7", "330, 330R", "10k 103", "R_220R_0603_1%", "10k - RC0805FR-0710KL", "10k 0.1% 25ppm",
    "1k_0603_100mW_1%_E24_Chip-Resistor", "10k 3950K", "10k (see R47)", "1Ω/0,1W/0603", "100/5", "47R 1/4W", "R47", "10k@25C", "0 Ohm",
    "10,2", "4,75k", "49,9 1%", "1,10k", "10,00", "4,70k", "0,047k", "100,0", "10k 1/4", "100 1/4", "100 0603", "220 0.25", "82 - 0805W8F820JT5E", "100, 1%", "200-1%", "10\n10", "2 x 10k")] + [
    ("C", v) for v in ("100n/50V", "10uF 6.3V", "10nF/600", "4.7pF ±0.25pF", "7.5pF, 50V, NP0, +/-0.5pF", "10 uF +/- 0.25 uF 50 V 0603",
                       "100nF (0.1uF)", "104 100nF", "0402 100n", "10uF/25V/1210", "100/16", "CAP 100nF 16V 0402(1005)", "6p2 0603 C0G",
                       "100uF 0.05R", "3 x 22uF", "1n 2kV", "0.1", "104",
                       "0.1 104", "0.1 100nF", "47/50", "104 50", "106/25", "10uF–25V", "2211_8853522130151", "HCH-1000-002", "4.7pF 0.25pF", "4,7 pF 0,25 pF", "8.2pF (0.1pF) 50V")] + [
    ("L", v) for v in ("4.7nH+/-0.3nH Q>8", "10uH 2.1A 20%", "50mΩ 220Ω@100MHz 0603", "600R@100MHz 0.2R", "100R @ 100M", "0.47uH DCR 7.6 mOhm", "33 uH (330)", "2.0nH, (0.1nH), 450mA", "2.7nH 0.3nH", "600R/100M", "600R 100M 0.2R",
                       "120R/100MHz")]
KIND = {"R": "Resistors", "C": "Capacitors", "L": "Inductors"}


def test_a_second_value_in_the_cell_is_found():
    for k, v in TWO_VALUES:
        assert SP.value_hold(KIND[k], v), (k, v)
    for k, v in ONE_VALUE:
        assert SP.value_hold(KIND[k], v) is None, (k, v, SP.value_hold(KIND[k], v))
    assert SP.value_hold("ICs", "LM358, 10k, 22k") is None               # (a part number's line, not a value's)


@lite
def test_several_values_in_one_cell_are_held(tmp_path):
    for ref, value, desc, mpn, a, b in [
            ("C1, C2, C3", "10nF, 1uF, 100nF", "", "", "10nF", "1uF"), ("R1, R2, R3", "120, 10k, 80", "Resistor", "", "120", "10k"),
            ("R1", "10k/12k 1%", "Resistor", "", "10k", "12k"), ("C49", "5pF-100pF", "Capacitor", "", "5pF", "100pF"),
            ("R1", "10k -> 22k", "", "", "10k", "22k"), ("R1", "10k was 22k", "", "", "10k", "22k"),
            ("C1", "100n (1u)", "", "", "100n", "1u"), ("R1, R2", "100, 220", "Resistor", "", "100", "220"),
            ("R1, R2", "10k, 100R", "", "RC0603FR-0710KL", "10k", "100R"),                  # with a part number too
            ("C1, C2", "100nF, 470nF", "", "GRM188R71H104KA93D", "100nF", "470nF")]:
        st, _, why = _one(tmp_path, value, ref, desc, mpn)
        assert st == "held" and "more than one value" in why and repr(a) in why and repr(b) in why, (value, st, why)


@lite
def test_one_value_with_its_ratings_is_still_released(tmp_path):
    for ref, value, desc in [("R1", "4k7 1%", ""), ("C1", "100n/50V", ""), ("C1", "10uF 6.3V", ""), ("R1", "0R (jumper)", ""),
                             ("R1", "10K 5% .1W 0603", ""), ("C1", "100nF (0.1uF)", ""),
                             ("R1", "4K7 1 0603", ""), ("C1", "10nF/600", "Ceramic capacitor"), ("R1", "10k - RC0603FR-0710KL", "")]:
        st, _, why = _one(tmp_path, value, ref, desc)
        assert st == "ready", (value, st, why)
    st, _, why = _one(tmp_path, "4.7pF ±0.25pF", "C1", "", "GRM1885C1H4R7CA01D")
    assert st == "ready", (st, why)


@lite
def test_a_thousands_separator_makes_one_number(tmp_path):
    """'10 000 ohm' and "10'000" were held as two values, with a message that said so."""
    q = "\u2019"
    for value, desc in [("10 000 ohm", "RES 10kΩ 0603"), ("10\u00a0000 ohm 1%", "RES 10kΩ 1% 0603"), ("4'700 ohm", "RES 4.7kΩ 0603"), (f"1{q}000{q}000 ohm", "RES 1MΩ 0603")]:
        assert _one(tmp_path, value)[:2] == ("ready", desc), value
    assert _one(tmp_path, "10 000 pF", "C1")[:2] == ("ready", "CAP 10nF 0603")
    for value, either in [("4 700 ohm", True), ("100 220", True), ("10 000 220", False)]:      # two numbers as well as one: held, and the text says both
        st, _, why = _one(tmp_path, value, desc="Resistor 1%")
        assert st == "held" and "more than one value" in why and ("if it is one number" in why) == either, (value, st, why)
    assert SP.one_number("10 000", "U1") == "10 000" and SP.one_number("10 0005", "R1") == "10 0005" and SP.one_number("0 000", "R1") == "0 000"


@lite
def test_a_zero_is_a_link_on_a_resistor_and_no_value_of_another_part(tmp_path):
    """'0pF' was built as a capacitor of 0 pF (two public BOMs)."""
    for value in ("0pF", "0 pF 50V", "0uF", "0", "0.0", "0 F"):
        st, _, why = _one(tmp_path, value, "C1", "Ceramic capacitor C0G")
        assert st == "held" and "is zero, which no capacitor has" in why, (value, st, why)
    st, _, why = _one(tmp_path, "0uH", "L1", mpn="BLM21PG600SN1D")
    assert st == "held" and "is zero, which no inductor has" in why, (st, why)
    for value in ("0R", "0", "0 ohm", "0R0", "0R 1%", "0.0R"):
        assert _one(tmp_path, value, "R1", "Resistor")[0] == "ready", value
    for value in ("0R", "0R0", "0R00", "0R 1%", "0 ohm"):                # a link beside an inductor: one part, not two kinds
        assert _one(tmp_path, value, "R7, L1")[:2] == ("ready", "RES 0Ω 1% 0603" if "%" in value else "RES 0Ω 0603"), value
    for value in ("0", "10k", "0R 47uF"):
        assert _one(tmp_path, value, "R7, L1")[0] == "held", value


@lite
def test_a_thousands_comma_is_built_as_neither_value(tmp_path):
    """'4,700 pF' is 4.7 pF or 4.7 nF: held, and no text of the held part says one of them."""
    for value, header, desc in [("4,700 pF", "Value", "CAP 4,700 pF 0603"), ("4,700PF 50V", "Value", "CAP 4,700PF 50V 0603"), ("4,700", "Value (pF)", "CAP 4,700pF 0603")]:
        st, got, why = _one(tmp_path, value, "C1", header=header)
        assert (st, got) == ("held", desc) and "reads two ways" in why, (value, st, got, why)
    assert _one(tmp_path, "4,70 pF", "C1")[:2] == ("ready", "CAP 4.7pF 0603") and _one(tmp_path, "4700 pF", "C1")[:2] == ("ready", "CAP 4.7nF 0603")


@lite
def test_a_comma_in_a_description_is_a_decimal_comma(tmp_path):
    """With no Value column 'RES 4,7k' was built as 7 kohm, '0,1uF' as 1 uF, '4,700PF' as 700 pF and '10 000 ohm' as 0 ohm."""
    from ecadlib.altium_export import description_value
    for kind, text, want in [
            ("R", "RES 4,7k 1% 0603", "4,7k"), ("R", "Resistor 8,25 kΩ 1 % 0402", "8,25 kΩ"), ("C", "Capacitor 4,1 pF 50 V C0G", "4,1 pF"), ("L", "Inductor 2,2 µH 20 % 2,4 A", "2,2 µH"),
            ("R", "RES,10K,1%,0603", "10K"), ("R", "RES 0603,4,7k,1%", "4,7k"), ("C", "CAP 0603,100nF,50V", "100nF"), ("R", "RES 10 000 ohm", "10000 ohm"), ("R", "RES 1 000 000 ohm", "1000000 ohm"), ("R", "RES 5.1k_1% 0603", "5.1k_1%"), ("R", "R_0603_500", ""),
            # two readings, or a number no part has: nothing is taken from it
            ("C", "CAP CER 4,700PF 50V", ""), ("C", "CAP CER 4,700 PF 50V", ""), ("C", "CAP CER 4 700PF 50V", ""), ("R", "RES 1,000 OHM 1%", ""), ("R", "RES 10,22k", "")]:
        assert description_value(text, KIND[kind]) == want, (text, description_value(text, KIND[kind]))
    for ref, text, status, name in [("R1", "RES 4,7k 1% 0603", "ready", "RES-0603-4,7k"), ("C1", "CAP CER 0,1UF 16V X7R 0603", "ready", "CAP-0603-0,1UF"), ("C1", "CAP CER 4,700PF 50V X7R 0603", "held", "C1")]:
        [i] = _run(tmp_path, ["Designator", "Footprint", "Description"], [ref, C if ref == "C1" else R, text])
        assert (i["status"], i["name"]) == (status, name), (text, i["status"], i["name"], _why(i))
    # and a Value of 4.7k beside it is the same one
    assert _one(tmp_path, "4.7k", desc="RES 4,7k 1% 0603")[0] == "ready"


def test_a_long_cell_is_read_in_a_moment():
    """100,000 digits took minutes in the pattern for '1/10W'; the cells of a spreadsheet are cut at 1,000 characters, the pattern is not."""
    began = time.monotonic()
    for text in ("1" * 100000, "1/" * 50000, "4.7pF" + " " * 100000, " 1" * 50000):
        assert SP._WATTS.sub(" ", text) and SP._TOL_PLAIN.sub(r"\1", " ".join(text.split())) and SP.header_unit(text, "Value (uF)", "C1") and K.short_units(text)
    for kind in KIND.values():
        SP.value_hold(kind, "1" * 100000), SP.value_hold(kind, "10k" + " " * 100000 + "x")
    assert time.monotonic() - began < 20, time.monotonic() - began


def test_ten_nominal_is_no_nano_ohm():
    assert K.read_value("10 nom")[0] == 10.0 and L.passive_value("10 nom", "Resistors") is None and L.passive_value("10 mohm", "Resistors") == 0.01


# ---- BOM-1 / P6: a Value that only repeats the line's own designator ---------------------------------------------

@lite
def test_a_value_that_repeats_the_designator_is_no_value(tmp_path):
    fp, H = "Resistor_SMD:R_0603_1608Metric", ["Reference", "Value", "Footprint", "MPN", "Description"]
    items = _run(tmp_path, H, ["R2", "R2", fp, "", ""], ["R100", "r100", fp, "", ""], ["R10,R11", "R10", fp, "", ""],
                 ["R20, R21", "R20, R21", fp, "", ""], ["C1", "C1", C, "", "ceramic capacitor"],
                 ["R7", "R7", fp, "RC0603FR-0710KL", ""])                       # (held as a clash before: still held)
    assert len(items) == 6
    for i in items:
        assert i["status"] == "held" and "only repeats the line's designator" in _why(i), (i["name"], _why(i))
        assert "Ω" not in i["description"] or "10kΩ" in i["description"], i["description"]
    # the same texts on another designator are values (R47 waits for another reason: 47 or 0.47 ohm, test_two_readings_1224), and a designator
    # kept as the Value of another kind is not touched
    items = _run(tmp_path, H, ["R5", "R47", fp, "", ""], ["R6", "R005", fp, "", ""])
    assert [(i["status"], i["description"]) for i in items] == [("held", "RES R47 0603"), ("ready", "RES 0.005Ω 0603")]
    assert "reads two ways" in _why(items[0]) and "designator" not in _why(items[0]), _why(items[0])
    lines = [{"designator": "TP1", "value": "TP1"}, {"designator": "U1, U2", "value": "U1"}, {"designator": "R1", "value": ""},
             {"designator": "", "value": "R1"}, {"value": "R1"}, {"designator": "R1"}, {"designator": "R4", "value": "4R7"}]
    assert SP.drop_own_designators([dict(ln) for ln in lines]) == lines
    assert SP.drop_own_designators([{"designator": "R1-R4", "value": "R3"}])[0]["value"] == ""       # a range is its members
    [ln] = SP.drop_own_designators([{"designator": "R2", "value": "R2 1%"}])                          # either: held as typed
    assert ln["value"] == "R2 1%" and "begins with the line's designator" in ln["bom_hold"]


@lite
def test_a_value_that_is_another_lines_designator_is_held(tmp_path):
    """'R2' on R3 was built as 0.2 ohm (three public BOMs do this); kept as typed: it can be a value."""
    items = _run(tmp_path, ["Designator", "Value", "Footprint"], ["R1", "10k", R], ["R2", "22k", R], ["R3", "R2", R], ["C5", "C1", C], ["C1-C4", "100nF", C], ["R4", "R47", R])
    assert {i["name"]: i["status"] for i in items} == {"RES-0603-10k": "ready", "RES-0603-22k": "ready", "RES-0603-R2": "held", "CAP-0603-C1": "held", "CAP-0603-100nF": "ready",
                                                       "RES-0603-R47": "held"}, [(i["name"], i["status"], _why(i)) for i in items]
    assert {i["name"]: "only repeats another line's designator" in _why(i) for i in items if i["status"] == "held"} == {
        "RES-0603-R2": True, "CAP-0603-C1": True, "RES-0603-R47": False}, [_why(i) for i in items]                 # (R47: 47 or 0.47 ohm)
    # 0.47 ohm on a board with an R47, when the part number says so too; a terminal's name is not looked at
    lines = [{"designator": "R1-R60", "value": "10k"}, {"designator": "R70", "value": "R47", "mpn": "RL1206FR-070R47L"}, {"designator": "J1", "value": "R47"}, {"designator": "X1", "value": "R2"}]
    assert SP.drop_own_designators([dict(ln) for ln in lines]) == lines
    assert "begins with another line's" in SP.drop_own_designators([{"designator": "R1"}, {"designator": "R2", "value": "R1 1%"}])[1]["bom_hold"]


# ---- BOM-14: a description that names another kind of part -------------------------------------------------------

@lite
def test_a_description_that_names_another_kind_of_part_is_held(tmp_path):
    other = [("R", t) for t in (
        "Temperature dependent resistor, negative temperature coefficient", "Temperature dependent resistor",   # (KiCad's
        "Temperature dependent resistor, positive temperature coefficient", "Voltage dependent resistor",       # own texts)
        "Voltage-dependant resistor 10k", "Light dependent resistor", "Heating resistor", "Resistor, negative temperature coefficient",
        "Positive temp. coefficient resistor", "Termistor 10k", "Heißleiter 10k", "temperaturabhängiger Widerstand",
        "Widerstand, negativer Temperaturkoeffizient")] + [
        ("C", "Varactor"), ("C", "Varicap"), ("C", "voltage dependent capacitor")]
    plain = [("R", t) for t in (
        "Resistor 100 ppm temperature coefficient", "10k 1% 0603 temperature coefficient 100ppm", "independent POWER pull-up 1% 0603",
        "Resistor, low temperature coefficient", "thick film resistor for the load-independent path")] + [
        ("C", "ceramic capacitor, temperature coefficient X7R"), ("C", "Unpolarized capacitor")]
    for kind, text in other:
        assert SP.unread_words(text, kind), text
    for kind, text in plain:
        assert not SP.unread_words(text, kind), (text, SP.unread_words(text, kind))
    status = lambda k, t: _one(tmp_path, "10k" if k == "R" else "10nF", ref=k + "1", desc=t)[0]
    assert {status(*x) for x in other[:5] + other[-3:-2]} == {"held"}
    assert {status(*x) for x in plain[:3] + plain[-2:]} == {"ready"}


# ---- a line that says itself that its value or part is still open -------------------------------------------------

@lite
def test_an_undecided_value_or_part_is_held(tmp_path):
    for value, desc, mpn in [("10k TBD", "", ""), ("10k (TBD)", "Resistor", ""), ("10k", "Resistor TBC", ""), ("10k T.B.D.", "", ""),
                             ("1230", "RESISTOR 0603 VALUE TO BE DETERMINED", ""), ("10k", "Resistor, to be confirmed", ""),
                             ("10k select on test", "", ""), ("10k", "10k 1% selected in test", ""), ("10k", "value not yet decided", ""),
                             ("10k??", "", ""), ("10k?", "", ""), ("10k", "provisional value", ""), ("10k (provisional)", "", ""), ("10k", "Resistor, value still open", ""), ("10k", "value is open", ""),
                             ("10k TBD", "", "RC0603FR-0710KL"), ("TBD", "", "RC0603FR-0710KL"), ("10k", "to be determined", "RC0603FR-0710KL")]:
        status, _, why = _one(tmp_path, value, desc=desc, mpn=mpn)
        assert status == "held" and "not decided" in why, (value, desc, mpn, status, why)
        assert why.count("not decided") == 1, why                         # said once, by one of the two routes
    # a part still to be bought and ordinary words are no undecided value (an ohm sign lost on every line: test_audit1222_cols)
    for value, desc, mpn in [("10k?", "", "RC0603FR-0710KL"), ("10k", "Resistor ???? 1%", ""), ("10k", "Resistor; to be selected", ""), ("10k", "", "RC0603FR-0710KL"),
                             ("10k", "tested, confirmed on the test bench", ""), ("10k", "Resistor for the test input", "")]:
        assert _one(tmp_path, value, desc=desc, mpn=mpn)[0] == "ready", (value, desc, mpn, _one(tmp_path, value, desc=desc, mpn=mpn))


# ---- BOM-6: the unit stands in the header of the Value column ----------------------------------------------------

def test_the_unit_of_a_header_goes_to_a_bare_number():
    for header, ref, cell, want in [
            ("Value (kOhm)", "R1", "10", "10k"), ("Value (kΩ)", "R1, R2", "4.7", "4.7k"), ("Value [k]", "R1", "4,7", "4,7k"),
            ("Value (Megohm)", "R1", "1", "1M"), ("Value, kilo ohm", "R1", "10 1%", "10k 1%"), ("Value (mOhm)", "R1", "5", "5mΩ"),
            ("Value [uF]", "C1", "10", "10uF"), ("Value (µF)", "C1", "0.1/50V", "0.1µF/50V"), ("Value (nF)", "C1", "100", "100nF"),
            ("Value (pF)", "C1", "22", "22pF"), ("Value (uH)", "L1", "4.7", "4.7uH"), ("Value (kOhm / uF)", "C1", "10", "10uF"),
            ("Value (kOhm / uF)", "R1", "10", "10k"), ("Value (Ohm)", "R1", "100", "100"), ("Value (u)", "C1", "10", "10u"),
            ("Valeur (kΩ)", "R1", "10", "10k"), ("Wert in kOhm", "R1", "10", "10k"), ("Value (kOhm)", "R_AUX1", "10", "10k"),
            ("Value (kOhm)", "R?", "10", "10k"), ("Value (kOhm)", "R1-R4", "4.7", "4.7k"), ("Value (kOhm)", "", "10", "10k"),
            # a tolerance, volts, watts, amps, a dielectric or a chip size behind the number
            ("Value (kOhm)", "R1", "10 1/10W", "10k 1/10W"), ("Value (kOhm)", "R1", "10±5%", "10k±5%"), ("Value (kOhm)", "R1", "10 (1%)", "10k (1%)"),
            ("Value (kOhm)", "R1", "10 1% 0603", "10k 1% 0603"), ("Value (uF)", "C1", "4,7/50V", "4,7uF/50V"), ("Value (uF)", "C1", "0.1 50V X7R", "0.1uF 50V X7R"),
            ("Value (pF)", "C1", "4.7 ±0.25pF", "4.7pF ±0.25pF"), ("Value (uH)", "L1", "4.7 2A 20%", "4.7uH 2A 20%"),
            ("Value (kOhm)", "R1", "249", "249k"), ("Value (kOhm)", "R1", "1000", "1000k"), ("Value (pF)", "C1", "4700", "4700pF"), ("Value (uF)", "C1", "220", "220uF"),
            # the cell says it itself, says nothing, or the header names no unit
            ("Value (kOhm)", "R1", "4k7", "4k7"), ("Value (kOhm)", "R1", "100R", "100R"), ("Value (kOhm)", "R1", "10 r", "10 r"), ("Value (kOhm)", "R1", "10 Ohm", "10 Ohm"),
            ("Value (kOhm)", "R1", "4R7", "4R7"), ("Value (kOhm)", "R1", "R47", "R47"), ("Value (uF)", "C1", "22u/25V", "22u/25V"), ("Value (nF)", "C1", "0.1u", "0.1u"),
            ("Value (uF)", "C1", "100 pF", "100 pF"), ("Value (uF)", "C1", "100N", "100N"), ("Value (uH)", "L1", "600R@100MHz", "600R@100MHz"),
            ("Value (kOhm)", "R1", "0", "0"), ("Value (kOhm)", "R1", "DNP", "DNP"), ("Value (kOhm)", "R1", "", ""), ("Value (kOhm)", "R1", "RC0603FR-0710KL", "RC0603FR-0710KL"),
            ("Value (kOhm)", "U1", "74", "74"), ("Value", "R1", "10", "10"), ("Value (mm)", "R1", "10", "10"), ("Value / Part", "R1", "104", "104"),
            ("Value / Rating", "R1", "10", "10"), ("Value (USD)", "C1", "10", "10"), ("Val", "C1", "100", "100"), ("Trị số / Tên (Comment)", "R1", "10", "10"),
            ("参数(Value)", "R1", "10", "10"), ("Attribute 1 Value", "R1", "10", "10"), ("Value No.", "R1", "10", "10"), ("Custom Value", "R1", "10", "10")]:
        assert SP.header_unit(cell, header, ref)[::2] == (want, ""), (header, ref, cell, SP.header_unit(cell, header, ref))


def test_a_number_that_does_not_go_with_the_header_unit_is_held():
    """Each was built with the header's unit, or as a bare number (review of 2026-12-22, findings 1 to 5)."""
    for header, ref, cells in [
            # the header names no unit of the line's kind, two, or one that can mean two things
            ("Value (kOhm)", "C1", ["100"]), ("Value (Ohm/kOhm)", "R1", ["10"]), ("Value (uF)", "R1", ["10"]), ("Value (F)", "C1", ["0.1"]), ("Value (nF, uF)", "C1", ["10"]),
            ("VALUE (MOHM)", "R1", ["10", "10 1%"]), ("Value (MF)", "C1", ["10"]), ("Value (mF)", "C1", ["10"]), ("Value (MH)", "L1", ["10"]), ("Value (M)", "R1", ["10"]),
            # ... or one the tool does not know
            *((h, "R1", ["10", "4.7 1%"]) for h in (
                "Value (kohmios)", "Value (in k)", "Value (k/u)", "Value k", "Value in K", "Value_k", "Value (KO)", "Value (kilo)", "Value (x1000)", "Value (10^3 ohm)", "Value (1e3)",
                "Value (thousand ohms)", "Value (кОм)", "Value (千欧)", "Value (R in k, C in u)", "Value (kΩ±1%)", "Value (MFD)", "ValuekOhm", "Value (kOhm | u)")),
            ("Value (kOhm)", "RN1", ["10"]), ("Value (kOhm)", "R1, C1", ["10"]),
            # EIA codes and chip sizes
            ("Value (uF)", "C1", ["104", "105", "226", "475", "104 50V", "0805", "0805 10%"]), ("Value (nF)", "C1", ["103", "104"]), ("Value (pF)", "C1", ["102", "104", "221", "472", "1210", "0402"]),
            ("Value (uH)", "L1", ["101", "472"]), ("Value (kOhm)", "R1", ["103", "472", "1002", "4702", "0402", "1206", "1210", "103 1%"]), ("Value (Ohm)", "R1", ["103"]),
            # the cell has a unit of its own beside the number, or a letter for the decimal point
            ("Value (uF)", "C1", ["100 (nF)", "100, nF", "100 [pF]", "100 / nF", "4R7", "4k7", "10 k", "10 (0.01mF)", "10 = 10nF", "10 MFD"]), ("Value (uH)", "L1", ["4R7", "4r7", "R47", "10 (nH)"]),
            ("Value (nH)", "L1", ["4R7", "R47"]),
            ("Value (kOhm)", "R1", ["10 (ohm)", "10, ohm", "10 / ohm", "10 (R)", "10 E", "10 (Ohms)", "100 (100R)", "10 F"]),
            # a second number, a range, a fraction, a count, an exponent, a number that is not the first word
            ("Value (kOhm)", "R1", ["10 - 20", "10-20", "10/20", "1/10", "1/2", "10 or 20", "10 to 20", "10..20", "2 x 10", "10 x 2", "1e1", "1e3", "10 5", "10?", "~10", "(10)", "RES 10", "0603 10",
                                     "10 000", "10 R47", "10 (see R2)"]), ("Value (uF)", "C1", ["10/22", "10 16", "1e3", "1E-05"])]:
        for cell in cells:
            value, _, hold = SP.header_unit(cell, header, ref)
            assert value == cell and "the unit of its column" in hold, (header, ref, cell, value, hold)


@lite
def test_a_unit_in_the_header_is_built_right_or_held(tmp_path):
    for header, ref, cell, desc, name in [("Value (kOhm)", "R1", "10", "Resistor 1%", "RES-0603-10k"), ("Value [k]", "R1", "4.7", "", "RES-0603-4.7k"),
                                          ("Value (uF)", "C1", "0.1", "Ceramic capacitor X7R", "CAP-0603-0.1uF"), ("Value (pF)", "C1", "22", "", "CAP-0603-22pF")]:
        items = _run(tmp_path, ["Designator", header, "Footprint", "Description"], [ref, cell, C if ref[0] == "C" else R, desc])
        assert [(i["status"], i["name"]) for i in items] == [("ready", name)], (header, cell, items[0]["name"], _why(items[0]))
    assert _one(tmp_path, "4.7", desc="", header="Value (kOhm)")[:2] == ("ready", "RES 4.7kΩ 0603")
    for header, ref, cell, mpn in [
            ("Value (kOhm)", "C1", "100", ""), ("Value (Ohm/kOhm)", "R1", "10", ""), ("Value (uF)", "C1", "104", ""), ("Value (uF)", "C1", "104", "0603B104K500NT"),
            ("Value (pF)", "C1", "472", ""), ("Value (kOhm)", "R1", "1002", ""), ("Value (uF)", "C1", "100 (nF)", ""), ("Value (kOhm)", "R1", "10 (ohm)", ""),
            ("Value (kOhm)", "R1", "10/20", ""), ("VALUE (MOHM)", "R1", "10", ""), ("Value (MF)", "C1", "10", ""), ("Value (kohmios)", "R1", "10", ""),
            ("Value (in k)", "R1", "10", ""), ("Value (k/u)", "R1", "10", "")]:
        for desc in ("", "Ceramic capacitor X7R" if ref == "C1" else "Resistor 1%"):
            status, _, why = _one(tmp_path, cell, ref=ref, desc=desc, mpn=mpn, header=header)
            assert status == "held" and "the unit of its column" in why, (header, ref, cell, desc, status, why)


@lite
def test_a_column_of_codes_has_no_numbers_in_it(tmp_path):
    """'100' beside '104' under 'Value (pF)' is the code for 10 pF, '102' beside '472' under 'Value (kOhm)' 1 kohm."""
    H = lambda h: ["Designator", h, "Footprint", "Description"]
    for header, land, codes, numbers in [("Value (pF)", C, ["104", "100", "220"], ["47", "100", "220"]), ("Value (kOhm)", R, ["472", "102", "100"], ["4.7", "102", "100"])]:
        for cells, want in ((codes, {"held"}), (numbers, {"ready"})):
            items = _run(tmp_path, H(header), *([f"{land[0]}{i}", v, land, ""] for i, v in enumerate(cells, 1)))
            assert len(items) == 3 and {i["status"] for i in items} == want, (header, cells, [(i["name"], i["status"], _why(i)) for i in items])
    # one number alone that is a code too ('102': 102 or 1 kohm): held
    assert _one(tmp_path, "102", header="Value (kOhm)")[0] == "held" and _one(tmp_path, "100", header="Value (kOhm)")[0] == "ready"


@lite
def test_the_unit_in_a_column_of_its_own_holds_the_number(tmp_path):
    """'10' | 'k' was never read: held, unless it says the ohms a bare number is. The column by its name or its cells."""
    def one(head, unit, value="10", ref="R1"):
        [i] = _run(tmp_path, ["Designator", "Value", head, "Footprint", "Description"], [ref, value, unit, C if ref == "C1" else R, "Ceramic capacitor X7R" if ref == "C1" else "Resistor 10%"])
        return i["status"], "column of its own" in _why(i)               # (10 %: what a K under 'Tol' says too)
    for head in ("Unit", "Units", "Value Unit", "Multiplier"):
        for unit in ("kOhm", "k", "uF", "kohmios", "MOHM"):
            assert one(head, unit) == ("held", True), (head, unit)
    for head, unit in [("Einheit", "kOhm"), ("UOM", "kOhm"), ("Einheit", "k"), ("Unité", "k"), ("单位", "k"), ("U/M", "K"), ("Prefix", "k"), ("Whatever", "KOHM"), ("Notes 2", "k Ohm"), ("x", "kilo-ohm")]:
        assert one(head, unit) == ("held", True), (head, unit)
    for head, unit in [("Einheit", "nF"), ("UOM", "PF"), ("Multiplier", "u"), ("Unit", "nF"), ("Units", "nF"), ("Multiplier", "nF")]:
        assert one(head, unit, "100", "C1") == ("held", True), (head, unit)
    assert one("Multiplier", "k", "4.7") == one("Units", "k", "4.7") == ("held", True)
    # ohms, a unit of another thing, a value that says its own unit, and one-letter or two-letter codes of other columns
    for head, unit, value in [("Unit", "Ohm", "10"), ("Unit", "pcs", "10"), ("Unit", "", "10"), ("UOM", "EA", "10"), ("Einheit", "Ohm", "10"), ("UOM", "kOhm", "10k"), ("Unit", "pcs", "10k"),
                              ("Tol", "K", "10"), ("RoHS", "n", "10"), ("Side", "F", "10"), ("Voltage Unit", "V", "10")]:
        assert one(head, unit, value) == ("ready", False), (head, unit, value)
    assert one("Technology", "MF") == ("held", False)                     # (metal film: held for the word itself, not as a unit)


@lite
def test_a_workbook_number_below_a_thousandth_is_farads_only_beside_farads(tmp_path):
    """0.00001 in a workbook is read as 10u (farads): under 'Value (uF)', or beside 0.1 and 22, it is 10 pF."""
    import openpyxl

    def held(header, *values, name="bom.xlsx"):
        book, text = openpyxl.Workbook(), f"Designator,{header},Footprint\n"
        book.active.append(["Designator", header, "Footprint"])
        for i, v in enumerate(values, 1):
            book.active.append([f"C{i}", v, C])
            text += f"C{i},{v},{C}\n"
        if name.endswith("csv"):
            (tmp_path / name).write_text(text, encoding="utf-8")
        else:
            book.save(tmp_path / name)
        return [bool(ln.get("bom_hold")) for ln in T.read_bom(tmp_path / name)[0]]
    assert held("Value (uF)", 0.1, 0.00047, 0.00001, 22) == [False, True, True, False]
    assert held("Value", 0.1, 0.00047, 0.00001, 0.0000001, 22) == [False, True, True, False, False]       # 1e-07 F is 100 nF, 0.1 pF is no part
    assert held("Value", 1e-7, 2.2e-6, 0.00001, 0.00047) == [False] * 4 and held("Value", 0.1, "10uF", "100n") == [False] * 3
    assert held("Value", "0.1", "1E-05", "1E-07", name="bom.csv") == [False, True, False] and held("Value", "10u", "0.1", name="bom.csv") == [False, False]


@lite
def test_a_capital_m_before_the_unit_is_milli_or_mega(tmp_path):
    """'5 MOHM' in capitals is DigiKey's 5 milliohm and another list's 5 megohm, '10MF' was built as 1e+07 F."""
    from ecadlib.altium_export import description_value
    for ref, value in [("R1", "5 MOHM"), ("R1", "10MOHM"), ("R1", "180 MOHMS 1%"), ("C1", "10MF"), ("C1", "0.1 MF 50V")]:
        for desc in ("", "Resistor 1%" if ref == "R1" else "Ceramic capacitor X7R"):
            st, _, why = _one(tmp_path, value, ref, desc)
            assert st == "held" and "milli or mega" in why, (value, desc, st, why)
    for value, desc in [("1 MOhm", "RES 1MΩ 0603"), ("5 mOhm", "RES 0.005Ω 0603"), ("1M", "RES 1MΩ 0603"), ("1 Megohm", "RES 1MΩ 0603")]:
        assert _one(tmp_path, value)[:2] == ("ready", desc), value
    for text, cat, want in [("RES SMD 180MOHM 1% 1/3W 0805", "Resistors", ""), ("RES 5 MOHM 1% 2512", "Resistors", ""), ("CAP 47MF 5.5V", "Capacitors", ""),
                            ("RES 1M OHM 5% 0603", "Resistors", "1M"), ("FIXED IND 1MH 320MA", "Inductors", "1MH")]:
        assert description_value(text, cat) == want, text


# ---- one designator on two lines with two values; one line with designators of two kinds --------------------------

@lite
def test_one_designator_with_two_values_holds_both_lines(tmp_path):
    H = ["Designator", "Value", "Footprint", "Manufacturer Part Number", "DNP"]
    items = _run(tmp_path, H, ["R1", "10k", R, "", ""], ["R1", "22k", R, "", ""], ["R2", "33k", R, "", ""])
    assert {i["name"]: i["status"] for i in items} == {"RES-0603-10k": "held", "RES-0603-22k": "held", "RES-0603-33k": "ready"}
    assert all("designator R1" in _why(i) for i in items[:2]), [_why(i) for i in items]
    items = _run(tmp_path, H, ["C1-C4", "100nF", C, "", ""], ["C3", "10uF", C, "", ""], ["R1", "10k", R, "", ""])
    assert {i["name"]: i["status"] for i in items} == {"CAP-0603-100nF": "held", "CAP-0603-10uF": "held", "RES-0603-10k": "ready"}
    # the same value written two ways, a second line that is not fitted, an alternate part number, a resistor named R1A
    # beside R1 and the boards of a panel (C1-6: a public pick-and-place file) are no conflict
    for rows in ([["R1", "10k", R, "", ""], ["R1A", "22k", R, "", ""]], [["C1", "22uF", C, "", ""], ["C1-6", "10uF", C, "", ""], ["C1-6S", "470nF", C, "", ""]],
                 [["C1", "100nF", C, "", ""], ["C1", "0.1uF", C, "", ""]], [["R1", "10k", R, "", ""], ["R1", "22k", R, "", "DNP"]],
                 [["R1", "10k", R, "RC0603FR-0710KL", ""], ["R1", "10k", R, "ERJ-3EKF1002V", ""]]):
        items = _run(tmp_path, H, *rows)
        assert items and all(i["status"] == "ready" for i in items), [(i["name"], _why(i)) for i in items]


@lite
def test_designators_of_two_kinds_on_one_line_are_held(tmp_path):
    H = ["Designator", "Value", "Footprint", "Manufacturer Part Number"]
    for ref, value, land in [("C1, C2, U3", "100n", C), ("R1, D1", "10k", R), ("C18, L1", "47n", C), ("R1, C1", "100", R), ("R2,U1", "100K", R)]:
        items = _run(tmp_path, H, [ref, value, land, ""])
        assert len(items) == 1 and items[0]["status"] == "held" and "kinds" in _why(items[0]), (ref, value, _why(items[0]))
    # one kind under two letters, a 0 ohm link in place of another part, and a line that names its part
    for ref, value, land, mpn in [("R1, R2", "10k", R, ""), ("R7, L1", "0R", R, ""), ("R1, JP1", "0 ohm", R, ""), ("R1, R_AUX1", "10k", R, ""),
                                  ("R1, L1", "0R", R, "RC0603JR-070RL")]:
        items = _run(tmp_path, H, [ref, value, land, mpn])
        assert len(items) == 1 and items[0]["status"] == "ready", (ref, value, mpn, _why(items[0]))


# ---- BOM-10: a thousands point in a file separated by ';' --------------------------------------------------------

@lite
def test_a_point_before_three_digits_reads_two_ways_in_a_semicolon_file(tmp_path):
    H = ["Designator", "Value", "Footprint", "Manufacturer Part Number"]
    for value, ref in [("4.700", "R1"), ("10.000", "R1"), ("4.700 Ohm", "R1"), ("1.500 pF", "C1"), ("1.500pF 50V", "C1")]:
        row = [ref, value, C if ref == "C1" else R, ""]
        for sep in ";,":                                     # (',' too since 12-24: KiCad writes commas in every country)
            held = _run(tmp_path, H, row, sep=sep)
            assert held[0]["status"] == "held" and "reads two ways" in _why(held[0]), (value, sep, _why(held[0]))
    for value, ref in [("4.70", "R1"), ("4.7k", "R1"), ("0.100 Ohm", "R1"), ("4700 Ohm", "R1"), ("4,7k", "R1"), ("0.100uF", "C1"), ("2.2uF 10V", "C1")]:
        item = _run(tmp_path, H, [ref, value, C if ref == "C1" else R, ""], sep=";")[0]
        assert item["status"] == "ready", (value, _why(item))
    assert SP.thousands_point("32.768", "Y1") == "" == SP.thousands_point("12.000MHz", "") and SP.thousands_point("4.700k", "R1, R2")
