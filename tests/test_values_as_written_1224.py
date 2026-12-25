"""Values of plain resistors and capacitors as lists really write them (2026-12-24). In 2,141 real parts lists about 260 such parts waited for nothing but
the spelling of their Value: the size, voltage or tolerance right behind it ('100p0603', '10uF16V', '10k1%0603'), an r or capitals ('10r', '4U7'), a
number a program wrote ('1e-06F'), or a whole description in the Value column ('CAP CER 0.1UF 50V X7R 0805'). '100p0603' was read as 100.0603 pF.
A Value is read so only when every word of it is understood and it can be taken apart in ONE way; anything else waits as before.
Plain functions, no pytest needed: python3 -m tests.run_all test_values_as_written_1224"""
import json
from unittest import mock

from ecadlib import fingerprint as FP, kicad_index as K, librarian as L, messages as M, mpn_decode as MD, rules as RU, stdparts as SP
from tests.fixtures_lite import lite

HEAD = "Designator,Qty,Value,Footprint,MPN,Description"
LAND = {"R": "R_{}_{}Metric", "C": "C_{}_{}Metric"}
METRIC = {"0201": "0603", "0402": "1005", "0603": "1608", "0805": "2012", "1206": "3216", "1210": "3225", "2512": "6332"}


def _plan(folder, *rows, head=HEAD, **more):
    """{part name: plan item} of a list built offline."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "bom.csv").write_text("\n".join((head, *rows)) + "\n", encoding="utf-8")
    L.run(folder / "bom.csv", out=folder / "lib", sources=["standard"], cache=folder / "cache", log=lambda *a, **k: None, offline=True, **more)
    return {i["name"]: i for i in json.loads((folder / "lib" / "plan.json").read_text(encoding="utf-8"))}


def _why(item):
    return " | ".join(map(str, item.get("hold_reasons") or []))


def _each(folder, kind, cases, size="0603"):
    """[(value, plan item)]: every value on a chip land of its own list, so no two of them are one part."""
    out = []
    for n, value in enumerate(cases):
        plan = _plan(folder / f"{kind}{n}", f'{kind}1,1,"{value}",{LAND[kind].format(size, METRIC[size])},,')
        assert len(plan) == 1, (value, list(plan))
        out.append((value, next(iter(plan.values()))))
    return out


# ------------------------------------------------------------------ what stands right behind a value
APART = {"100p0603": "100p 0603", "1n0603": "1n 0603", "10uF1206": "10uF 1206", "100nF50V": "100nF 50V", "22uF6.3V": "22uF 6.3V", "10u6V3": "10u 6V3",
         "10uF16VX5R0603": "10uF 16V X5R 0603", "10nF100V10%X7R": "10nF 100V 10% X7R", "2.2uF100V X7R10%": "2.2uF 100V X7R 10%", "4,7uF16V": "4,7uF 16V",
         "4u716V": "4u7 16V", "2u225V": "2u2 25V", "1u16V": "1u 16V", "1u25V": "1u 25V", "1nF2000V": "1nF 2000V", "1uF1kV": "1uF 1kV", "4u76V3": "4u7 6V3",
         "10k1%": "10k 1%", "10k1%0603": "10k 1% 0603", "4k71%": "4k7 1%", "4k71%0603": "4k7 1% 0603", "12k06031%": "12k 0603 1%", "1k21%": "1k2 1%",
         "4.7k06031%": "4.7k 0603 1%", "100k0.1%0603": "100k 0.1% 0603", "4k990.1%": "4k99 0.1%", "49R91%": "49R9 1%", "1M0805": "1M 0805",
         "4k70603": "4k7 0603", "4k990402": "4k99 0402", "1k01206": "1k0 1206", "2R2010": "2R 2010", "0R0603": "0R 0603", "10k5%": "10k 5%",
         "39k1W": "39k 1W", "10R5W": "10R 5W", "10k1/4W": "10k 1/4W", "4k71/10W1%": "4k7 1/10W 1%", "33R0.5W": "33R 0.5W", "100Ω1%": "100Ω 1%",
         "10UF16V": "10UF 16V", "100NF50VX7R0603": "100NF 50V X7R 0603", "3.3UH20%": "3.3UH 20%",
         "10k 1%0603": "10k 1% 0603", "100nF50V/0603": "100nF 50V/0603", "0R11%": "0R1 1%", "0R1%": "0R 1%"}
# two ways to cut it, a word that is none of these, a chip's number, and what was never glued
WHOLE = ("2u250V", "1n1500V", "1u350V", "2R25W", "0R0402", "0R1210", "4k7", "4k99", "0R0005", "10k", "4R7", "1R0", "10M", "4.7k", "100nF 50V", "10k 1% 0603",
         "4k7_1%_0603", "1N4148W", "1n4148w", "1N4148", "2N7002W", "2n2222", "10M08SAE144C8G", "74HC595", "24LC256", "1G04", "3V3", "5V1W", "8M", "16MHz20pF",
         "100p0604", "10k3950K", "100nF50", "10k1", "1k5V", "10k06030805", "100nF50V25V", "10k1%5%", "100nFX7RX5R", "10uFX7RA", "100n0603A", "4k7X7R", "10uF1W",
         "0603", "01005", "R0603", "", " ", "0", "10 k1%", "1n4007", "2k2n2", "100R0603J", "10uF16VDCX", "FPC-05F-12PH20", "24PH20", "7PF20-R", "10P16V", "8P8C")


def test_what_stands_right_behind_a_value_is_set_apart():
    for text, want in APART.items():
        assert K.unglue(text) == want, (text, K.unglue(text))
        assert K.unglue(want) == want, want                                     # (and a second look changes nothing)
    for text in WHOLE:
        assert K.unglue(text) == text, (text, K.unglue(text))


def test_a_glued_value_is_read_as_a_person_reads_it():
    for text, want in {"100p0603": 100e-12, "1n0603": 1e-9, "10uF1206": 10e-6, "4u716V": 4.7e-6, "10k1%0603": 10e3, "4k71%": 4700, "0R0603": 0, "2R2010": 2,
                       "10R5W": 10, "10k1/4W": 10e3, "4k7": 4700, "4k99": 4990, "0R0005": 0.0005, "1k0402": 1000}.items():
        got = K.parse_value(text)
        assert got is not None and abs(got - want) <= 1e-9 * max(want, 1e-12), (text, got)
    for text, volts, tol in (("4u716V", 16, None), ("10uF16VX5R0603", 16, None), ("10nF100V10%X7R", 100, 10), ("4u76V3", 6.3, None)):
        said = MD.ratings_in(text)
        assert (said["volts"], said["tol"]) == (volts, tol), (text, said)
    assert MD.ratings_in("4k71%", kind="R")["tol"] == 1                         # (it was 71 %)
    f = RU.line_fields({"value": "10uF16VX5R0603", "description": ""}, "Capacitors", "0603")
    assert (f["voltage"], f["dielectric"]) == ("16V", "X5R"), f


@lite
def test_a_glued_value_goes_out_with_the_right_description(tmp_path):
    want = {"R": {"10k1%": "RES 10kΩ 1% 0603", "4k71%": "RES 4.7kΩ 1% 0603", "0R0603": "RES 0Ω 0603", "100k0.1%0603": "RES 100kΩ 0.1% 0603",
                  "10k1/10W": "RES 10kΩ 1/10W 0603"},
            "C": {"100p0603": "CAP 100pF 0603", "1n0603": "CAP 1nF 0603", "100nF50V": "CAP 100nF 50V 0603", "4u716V": "CAP 4.7uF 16V 0603",
                  "10uF16VX5R0603": "CAP 10uF 16V X5R 0603", "10UF16VX5R": "CAP 10uF 16V X5R 0603"}}
    for kind, cases in want.items():
        for value, item in _each(tmp_path / kind, kind, cases):
            assert item["status"] == "ready", (value, _why(item))
            assert item["description"] == cases[value], (value, item["description"])


@lite
def test_a_glued_size_is_compared_with_the_land(tmp_path):
    """'100p0603' on an 0805 land went out as '100.06pF 0805': the size was taken for decimals, so nothing saw the line contradict itself."""
    for kind, cases in {"C": ("100p0603", "10uF0603", "1n0402"), "R": ("12k0603", "10k1%0603", "4k70603", "0R0603")}.items():
        for value, item in _each(tmp_path / kind, kind, cases, size="0805"):
            assert item["status"] == "held" and "0805" in _why(item) and ("0603" in _why(item) or "0402" in _why(item)), (value, _why(item))


@lite
def test_a_glued_value_that_reads_two_ways_waits(tmp_path):
    for value, item in _each(tmp_path / "c", "C", ("2u250V", "1u350V")):
        assert item["status"] == "held", (value, item["description"])
    item = _each(tmp_path / "r", "R", ("0R0402",), size="0402")[0][1]           # a jumper of size 0402, or 40.2 milliohm (an E96 value)
    assert item["status"] == "held" and "reads two ways, 0 ohm or 0.0402 ohm" in _why(item), _why(item)


# ------------------------------------------------------------------ other spellings of the value itself
@lite
def test_small_r_and_capitals(tmp_path):
    want = {"R": {"10r": "RES 10Ω 0603", "4r7": "RES 4.7Ω 0603", "0r1": "RES 0.1Ω 0603", "0r": "RES 0Ω 0603", "22r 5%": "RES 22Ω 5% 0603"},
            "C": {"4U7": "CAP 4.7uF 0603", "100N": "CAP 100nF 0603", "10P": "CAP 10pF 0603", "1Nf": "CAP 1nF 0603", "0.1U": "CAP 0.1uF 0603",
                  "0.1U 16V": "CAP 0.1uF 16V 0603"}}
    for kind, cases in want.items():
        for value, item in _each(tmp_path / kind, kind, cases):
            assert item["status"] == "ready", (value, _why(item))
            assert item["description"] == cases[value].replace("0.1uF", "100nF"), (value, item["description"])
    for value, item in _each(tmp_path / "x", "R", ("100N", "4U7", "10mR", "680O", "1Nf")):     # no resistor's: a slip, or a letter O for a zero
        assert item["status"] == "held", (value, item["description"])


@lite
def test_numbers_a_program_wrote(tmp_path):
    want = {"1e-06F": "CAP 1uF 0603", "100e-9F": "CAP 100nF 0603", "4.7e-6F": "CAP 4.7uF 0603", "22e-12F": "CAP 22pF 0603", "1.8e-08F": "CAP 18nF 0603", "2.2e-11F": "CAP 22pF 0603", "1.0E-7 F": "CAP 100nF 0603", "10muF": "CAP 10uF 0603"}
    for value, item in _each(tmp_path, "C", want):
        assert item["status"] == "ready", (value, _why(item))
        assert item["description"] == want[value], (value, item["description"])
    for text in ("1e6F", "4E7", "1E3", "1e-06", "1e-06X", "1100e-9F", "X1e-06F", "3.1.1e-06F"):                      # (4E7 is 4.7 ohm to some and 40 megohm to others)
        assert K.short_units(text) == text, text


# ------------------------------------------------------------------ what is no value, or could be two
# a chip size where the number of a value would be, or a number that lost its point ('.47uF')
NO_NUMBER = {"R": ("0603R", "0603 R", "0603r", "0603 ohm", "0603Ω", "R0603", "R1206", "0402K", "0402 k", "0805M", "1206R", "1206 ohm", "2512 R", "2010R", "SMD 0603 R", "0603 K47", "047k", "0100R"),
             "C": ("0603nF", "0603 pF", "0603n", "0603N", "0603P", "1206n", "0805 uF", "0805uF", "0402 pF", "047uF", "01uF", "0022 uF")}


@lite
def test_a_chip_size_is_no_number_of_a_value(tmp_path):
    """'0603R' went out as 603 ohm, 'R0603' as 0.0603 ohm and '0603nF' as 603 nF (in 0.4.2 too)."""
    for kind, values in NO_NUMBER.items():
        for value, item in _each(tmp_path / kind, kind, values):
            assert item["status"] == "held", (value, item["description"])
            assert not any(c in item["description"].replace(value, "") for c in ("Ω", "pF", "nF", "uF")), (value, item["description"])
            assert K.parse_value(value) in (None, 603, 2512) and not SP.stated_value(value, kind), (value, K.parse_value(value), SP.stated_value(value, kind))
    for n, (value, size, status) in enumerate((("1210R", "1210", "held"), ("1210 ohm", "1210", "held"), ("SMD 1210 R", "1210", "held"), ("1210 K", "1210", "held"), ("1210M", "1210", "held"), ("1210 kohm", "1210", "held"), ("1k21", "1210", "ready"), ("1.21k 1210", "1210", "ready"),
                                               ("1210R", "0603", "ready"), ("1210 ohm", "0603", "ready"), ("1210 pF", "1210", "held"))):
        kind = "C" if "F" in value else "R"
        item = _each(tmp_path / f"n{n}", kind, (value,), size=size)[0][1]              # (1210 is the one size that is a resistor's value too: 1.21 kohm)
        assert item["status"] == status, (value, size, item["description"], _why(item))
    for value, want in (("1210 ohm", 1210), ("1210R", 1210), ("1k21", 1210), ("0R", 0), ("00R", 0), ("0.603R", 0.603), ("R010", 0.01), ("0k47", 470), ("0R0005", 0.0005), ("10603R", 10603)):
        assert K.parse_value(value) == want, (value, K.parse_value(value))


def test_a_size_is_never_joined_with_the_word_beside_it():
    """'SMD 0603 R100' was read as 603.1 ohm, '1206 R010' as 1206.01 and '100 R0603' as 100.06: a space is taken out only between a number and its own unit."""
    for size in ("0201", "0402", "0603", "0805", "1206", "1210", "1812", "2010", "2512", "1608", "2012", "3216"):
        for kind, words in (("R", ("R100", "R010", "K47", "R", "K", "M", "ohm")), ("C", ("nF", "uF", "pF"))):
            for word in words:
                for text in (f"{size} {word}", f"SMD {size} {word}", f"{word} {size}", f"RES {size} {word} 1%"):
                    if size == "1210" and word in ("R", "K", "M", "ohm"):
                        continue                                                # (1210 ohm is a value of the E96 series)
                    assert not SP.stated_value(text, kind), (text, SP.stated_value(text, kind))
        for value, ohms in (("10k", 1e4), ("4k7", 4700), ("100R", 100), ("0R1", 0.1), ("22 ohm", 22), ("4.7 kOhm", 4700), ("1 M", 1e6)):
            for text in (f"{size} {value}", f"{value} {size}", f"SMD {size} {value} 1%", f"{size}/{value}", f"RES {value} {size}", f"{value} R{size}", f"R{size} {value}"):
                got = SP.stated_value(text, "R")
                assert got and abs(K.parse_value(got) - ohms) < 1e-9 * ohms or "R" + size in text and size in SP.METRIC and not got, (text, got)
        for value, farads in (("100nF", 1e-7), ("4u7", 4.7e-6), ("10 pF", 1e-11), ("2.2 uF", 2.2e-6)):
            for text in (f"{size} {value}", f"{value} {size}", f"SMD {size} {value} 50V", f"{value} C{size}", f"C{size} {value}"):
                got = SP.stated_value(text, "C")
                assert got and abs(K.parse_value(got) - farads) < 1e-9 * farads, (text, got)


@lite
def test_a_size_in_front_of_an_r_and_ohms(tmp_path):
    for n, (value, want) in enumerate((("0603 R010", "RES 0.01Ω 0603"), ("0603 R100", None), ("SMD 0603 R100", None), ("0603 R47 1%", None), ("100 R0603", None))):
        item = next(iter(_plan(tmp_path / str(n), f"R1,1,{value},R_0603_1608Metric,,").values()))
        assert (item["status"], item["description"]) == ("ready", want) if item["status"] == "ready" else want is None or "R010" in value, (value, item["description"], _why(item))
        assert "603" not in item["description"].replace(value, "").replace("0603", ""), (value, item["description"])


@lite
def test_watts_behind_a_bar_that_can_be_cut_in_two_ways(tmp_path):
    """'0R1/2W' is 0.1 ohm and 2 W, or 0 ohm and 1/2 W; '10k1/2W' can only be 10k (no resistor of 10.1 kohm is sold)."""
    for value, one, two in (("0R1/2W", "0", "0.1"), ("1R1/2W", "1", "1.1"), ("1k1/2W", "1000", "1100"), ("2k2/3W", "2000", "2200"), ("2R25W", "2", "2.2")):
        item, = (i for _, i in _each(tmp_path / value.replace("/", "_"), "R", (value,)))
        assert item["status"] == "held" and f"reads two ways, {one} ohm or {two} ohm" in _why(item), (value, item["description"], _why(item))
    want = {"10k1/2W": "RES 10kΩ 1/2W 2512", "4k7/2W": "RES 4.7kΩ 2W 2512", "10R/2W": "RES 10Ω 2W 2512", "0R1 2W": "RES 0.1Ω 2W 2512", "1k1/4W": "RES 1kΩ 1/4W 2512"}
    for value, item in _each(tmp_path / "one", "R", want, size="2512"):
        assert (item["status"], item["description"]) == ("ready", want[value]), (value, item["description"], _why(item))


@lite
def test_other_values_that_read_two_ways_wait(tmp_path):
    """No real list of 2,141 has one of these on a plain part that is ready; each went out as one of its two readings."""
    held = {"R": ("10.000", "4.700", "100.000", "1.500", "10k@25C", "10k @ 25°C", "10K at 25C", "10K+10K", "4k7 + 4k7"), "C": ("0.1mF", "1mF", "10 mF", "100nF+100nF", "1.500 pF", "4.700nF")}
    for kind, values in held.items():
        for value, item in _each(tmp_path / kind, kind, values):
            assert item["status"] == "held", (value, item["description"])
    ready = {"R": ("10.0", "4.70", "0.010 ohm", "10k 1/10W @ 70C", "10k +/-1%", "10k +1%", "100.0"), "C": ("0.100uF", "0.010 uF", "1.50 pF", "10uF +/-10%")}
    for kind, values in ready.items():
        for value, item in _each(tmp_path / f"{kind}x", kind, values):
            assert item["status"] == "ready", (value, _why(item))


@lite
def test_a_whole_description_in_the_value_column(tmp_path):
    want = {"R": {"RES 330 OHM 1% 1/10W 0603": "RES 330Ω 1% 1/10W 0603", "Resistor 4.7k +/-1% 0603 100 mW": "RES 4.7kΩ 1% 0603", "Res 10k 1%": "RES 10kΩ 1% 0603",
                  "R_10K_0603": "RES 10kΩ 0603", "Resistor, small symbol - 5.1k": "RES 5.1kΩ 0603", "0603 10k": "RES 10kΩ 0603",
                  "NA(22R)": "RES 22Ω 0603", "DNP(100k)": "RES 100kΩ 0603", "RES .47 OHM": "RES 0.47Ω 0603",
                  "R0603_100K_1%_0.0625W_100PPM": "RES 100kΩ 1% 0.0625W 0603", "R0603/4K7": "RES 4.7kΩ 0603", "R0603_0R_JUMPER": "RES 0Ω 0603"},
            "C": {"CAP CER 0.1UF 50V X7R 0603": "CAP 100nF 50V X7R 0603", "Cap 22p 5%": "CAP 22pF 5% 0603", "capacitor 2.2uF": "CAP 2.2uF 0603",
                  "Unpolarized capacitor, small symbol - 47nF": "CAP 47nF 0603", "C_0603_100nF": "CAP 100nF 0603", "CAP_4U7_6V3_X5R_20%_0603": "CAP 4.7uF 20% 6V3 X5R 0603",
                  "Capacitor  0.1 uF 50 V 0603": "CAP 100nF 50V 0603", ".01u 50V": "CAP 10nF 50V 0603", "CAP .1UF": "CAP 100nF 0603",
                  ".1uF 100nF": "CAP 100nF 0603"}}
    for kind, cases in want.items():
        for value, item in _each(tmp_path / kind, kind, cases):
            assert item["status"] == "ready", (value, _why(item))
            assert item["description"] == cases[value], (value, item["description"])


@lite
def test_a_description_in_the_value_column_says_no_more_than_a_plain_part(tmp_path):
    held = {"R": ("Potentiometer 10k", "Trimmer 10k", "FUSE 10R", "Ferrite 600R", "NTC 10k", "RES ARRAY 2K OHM", "RA_27R", "LED 330R",
                  "RES 10K or 12K", "RES 4,700 OHM", "RES 100N", "CAP 10k", "RES 10", "Resistor 4", "0-10K", "R_0603", "RES R100", "RES 10 MOHM", "2x10k", "R12 10k 8P4R"),
            "C": ("Polarized capacitor 47uF", "CAP TANT 10uF", "CAP ALUM 100UF 20V", "CAP CER 104 50V", "CAP 4,700pF", "RES 10nF", "CAP 10nF 100nF", "CAP 0.1",
                  "CAP ARRAY 100nF", "C_0603_1608Metric", "CAP 0pF", "CAP 10 NFOO", "X2 CAP 100nF", "CAP 100nF 3-TERMINAL")}
    for kind, cases in held.items():
        for value, item in _each(tmp_path / kind, kind, cases):
            assert item["status"] == "held", (value, item["description"])
    assert {t: SP.stated_value(t, "R") for t in ("0-10K", "10K or 12K", "120, 10k", "R47 100R")} == dict.fromkeys(("0-10K", "10K or 12K", "120, 10k", "R47 100R"), "")


@lite
def test_a_size_with_an_r_in_front_is_no_second_value(tmp_path):
    """'R0402_100K_1%' is how a CAD library names its symbol: size, value, tolerance. R47 is no size."""
    for n, (value, size, word) in enumerate((("R0402_100K_1%", "0603", "0402"), ("R0603 4K7", "0805", "0603"), ("R1210 4K7", "0805", "1210"),
                                             ("R47_100R", "0603", "more than one value"), ("R1000_10k", "0603", "more than one value"))):
        item = _each(tmp_path / str(n), "R", (value,), size=size)[0][1]
        assert item["status"] == "held" and word in _why(item), (value, item["description"], _why(item))
    for n, value in enumerate(("R0603 4K7", "4K7 R0603", "R0603_4K7", "0603 4K7")):
        item = _each(tmp_path / f"x{n}", "R", (value,))[0][1]
        assert (item["status"], item["description"]) == ("ready", "RES 4.7kΩ 0603"), (value, item["description"], _why(item))
    assert SP.several_values("Resistors", "R1210_10k") is None and SP.several_values("Resistors", "R1210_10k_12k") == ("10k", "12k")


@lite
def test_a_size_in_the_value_column_and_no_footprint_column(tmp_path):
    """The land is then named after the part ('CAP-Non-PolarizedCapacitor...'): the word polar in that name says nothing of the land."""
    head = "Designator,Qty,Value,MPN,Description"
    for n, (kind, value, want) in enumerate((("C", "Non-Polarized Capacitor 0.1uF SMD_0603_1608Metric", "CAP 100nF 0603"),
                                             ("C", "Unpolarized capacitor 1uF 0805", "CAP 1uF 0805"), ("R", "Resistor 100 Ohm SMD_0603_1608Metric", "RES 100Ω 0603"))):
        item = next(iter(_plan(tmp_path / str(n), f"{kind}1,1,{value},,", head=head).values()))
        assert item["status"] == "ready" and item["description"] == want, (value, item["description"], _why(item))
    for n, value in enumerate(("Polarized Capacitor 10uF SMD_0603_1608Metric", "CP 10uF 0805", "Tantalum 10uF 0805")):
        item = next(iter(_plan(tmp_path / f"h{n}", f"C1,1,{value},,", head=head).values()))
        assert item["status"] == "held", (value, item["description"])


@lite
def test_the_rest_of_the_line_is_compared_with_it(tmp_path):
    """The value found in the words is the part's value for every check, not only for the description."""
    for n, (value, land, desc, word) in enumerate((
            ("CAP CER 10nF 50V", "C_0603_1608Metric", "CAP CER 100nF 0603", "names another value"),
            ("RES 10k 1%", "R_0603_1608Metric", "RES SMD 4.7K OHM 1% 0603", "names another value"),
            ("CAP CER 0.1UF 50V X7R 0805", "C_0603_1608Metric", "", "0805"),
            ("RES 330 OHM 1% 0805", "R_0402_1005Metric", "", "0805"),
            ("CAP 100uF 6.3V", "C_0402_1005Metric", "", "which no 0402 capacitor has"),
            ("10uF16V", "C_0603_1608Metric", "CAP CER 1uF 16V 0603", "names another value"))):
        kind = land[0]
        plan = _plan(tmp_path / str(n), f'{kind}1,1,"{value}",{land},,"{desc}"')
        item = next(iter(plan.values()))
        assert item["status"] == "held" and word in _why(item), (value, desc, _why(item))
    # and with a part number: its code says the value and the rating
    for n, (value, mpn, word) in enumerate((("CAP CER 10nF 50V 0603", "GRM188R71H104KA93D", "100nF"), ("RES 10k 1% 0603", "RC0603FR-074K7L", "4.7k"),
                                            ("4u725V", "GRM188R61A475KE15D", "25"))):
        kind = "R" if mpn.startswith("RC") else "C"
        plan = _plan(tmp_path / f"m{n}", f'{kind}1,1,"{value}",{LAND[kind].format("0603", "1608")},{mpn},')
        item = next(iter(plan.values()))
        assert item["status"] == "held" and word in _why(item), (value, mpn, _why(item))


@lite
def test_a_name_in_the_part_number_column_is_compared_with_the_value(tmp_path):
    """'R_0603_10k' typed as the part number is no number, but it says which resistor is meant: beside the Value 22k the line names two."""
    for n, (value, typed, status) in enumerate((("22k", "R_0603_10k", "held"), ("4k7", "R_0603_47k", "held"), ("1uF", "C_0402_100nF", "held"), ("100nF", "C_0402_100pF", "held"),
                                                ("10k", "R_0603_10k", "ready"), ("4.7k", "R_0603_4k7", "ready"), ("0.1uF", "C_0402_100nF", "ready"), ("0.1uF", "C_0402_100n", "ready"),
                                                ("22k", "R0603", "ready"), ("1uF", "C0402", "ready"), ("1uF", "C_0402", "ready"), ("22k", "R", "ready"))):
        kind, size = typed[0], "0402" if typed[0] == "C" else "0603"
        item = next(iter(_plan(tmp_path / str(n), f"{kind}1,1,{value},{LAND[kind].format(size, METRIC[size])},{typed},").values()))
        assert item["status"] == status, (value, typed, item["status"], _why(item))
        assert status == "ready" or f"the part number cell says '{typed}', but the Value is '{value}': the line names two values" in _why(item), (value, typed, _why(item))
        assert status == "ready" or any(M.explain(h)["code"] == "bom.part_number_cell" for h in item["hold_reasons"]), item["hold_reasons"]


def test_a_description_gives_a_list_without_values_the_value_alone():
    from ecadlib.altium_export import description_value
    for text, cat, want in (("RES 10k1%0603", "Resistors", "10k"), ("Resistor 10k1/4W", "Resistors", "10k"), ("CAP 100nF50V X7R", "Capacitors", "100nF"),
                            ("MLCC (100nF50V)", "Capacitors", "100nF"), ("CAP CER 1uF/50V", "Capacitors", "1uF"), ("RES 22r 5%", "Resistors", "22r"),
                            ("IND,2X1.6X1MM,3.3UH20%,1.4A,SHD", "Inductors", "3.3UH"), ("CAP,0603,100nF50V,X7R", "Capacitors", "100nF"),
                            ("RES,0603,4k71%", "Resistors", "4k7"), ("RES,4,7k1%,0603", "Resistors", "4,7k"), ("RES 0603,10k1/10W,1%", "Resistors", "10k"),
                            ("RES 10k1%/22k", "Resistors", ""), ("RES 10k 1% 0603", "Resistors", "10k")):
        assert description_value(text, cat) == want, (text, description_value(text, cat))


@lite
def test_names_stay_as_they_were(tmp_path):
    """A part's name is made of the list's own words, as before: a library made by an older version keeps its parts."""
    plan = _plan(tmp_path, "C1,1,10uF16V,C_0805_2012Metric,,", "R1,1,10k1%0603,R_0603_1608Metric,,", "R2,1,10r,R_0603_1608Metric,,",
                 "C2,1,CAP CER 0.1UF 50V X7R 0603,C_0603_1608Metric,,", "C3,1,1e-06F,C_0402_1005Metric,,")
    assert set(plan) == {"CAP-0805-10uF16V", "RES-0603-10k1%0603", "RES-0603-10r", "CAP-0603-CAPCER0.1UF50VX7R0603", "CAP-0402-1e-06F"}, list(plan)
    values = {p["value"] for i in plan.values() for p in i["parameters"] if p["name"] == "Value"}
    assert values == {"10uF16V", "10k1%0603", "10r", "CAP CER 0.1UF 50V X7R 0603", "1e-06F"}, values
    for style in ("si", "si_unit", "rkm"):                                      # a name style of the person's own: a spelling it could not read stays too
        for raw in ("10uF16V", "CAP CER 0.1UF 50V X7R 0603", "1e-06F"):
            assert RU.fmt_value(raw, "Capacitors", style) == raw, (style, raw, RU.fmt_value(raw, "Capacitors", style))


@lite
def test_a_resistor_s_value_on_a_capacitor_does_not_stop_the_run(tmp_path):
    """'10k, 22' on C1 ended the whole run with a TypeError: no part of the list was built."""
    plan = _plan(tmp_path, 'C1,1,"10k, 22",C_0603_1608Metric,,', "C2,1,100R or 22,C_0402_1005Metric,,", "R1,1,10k,R_0603_1608Metric,,")
    assert plan["RES-0603-10k"]["status"] == "ready", list(plan)
    assert all("names more than one value" in _why(i) for n, i in plan.items() if n.startswith("CAP")), {n: _why(i) for n, i in plan.items()}


# ------------------------------------------------------------------ a library that an older version made
@lite
def test_a_value_an_older_version_read_otherwise_does_not_stop_the_update(tmp_path):
    """The library's record of a release keeps the number read in the Value then. '100p0603' was 100.0603 pF to 0.4.2: read as 100 pF, the line counted as
    edited by hand and the run ended there, so nothing of that library could be built any more."""
    rows = ("C1,1,100p0603,C_0603_1608Metric,,", "R1,1,10k1/4W,R_1206_3216Metric,,", "R2,1,22k,R_0603_1608Metric,,")
    was, number, parts = {"100p0603": (100.0603e-12, "F", ""), "10k1/4W": (10100.0, "", "/4W")}, FP.value_number, FP.value_parts
    for schema in (FP.SCHEMA, FP.SCHEMA - 1):                                    # (a version that did not say so, and one that did)
        d = tmp_path / str(schema)
        with mock.patch.object(FP, "SCHEMA", schema), mock.patch.object(FP, "value_number", lambda v: was[v][0] if v in was else number(v)), \
                mock.patch.object(FP, "value_parts", lambda v: was[v][1:] if v in was else parts(v)):
            first = _plan(d, *rows)
        assert {i["status"] for i in first.values()} == {"ready"} and len(first) == 3, {n: _why(i) for n, i in first.items()}
        for more in ({}, {"refresh": []}):
            now = _plan(d, *rows, **more)
            assert {n: (i["status"], i.get("change")) for n, i in now.items()} == {n: ("ready", None) for n in first}, \
                {n: (i["status"], _why(i), i.get("change")) for n, i in now.items()}


# what the record of a release keeps of a Value: number, unit, the rest
KEPT = {10: {"100nF": (1e-07, "F", ""), "0.1uF 16V X7R": (1e-07, "F", "16V X7R"), "4,7uF": (4.7e-06, "F", ""), "4u7": (4.7e-06, "", ""), "10uF16V": (1e-05, "F", "16V"),
             "100p0603": (1e-10, "", "603"), "4u716V": (4.7e-06, "", "16V"), "0603nF": (None, None, None), "1e-06F": (1e-06, "F", ""), "10muF": (1e-05, "F", ""), "0.1mF": (0.0001, "F", ""),
             "1000": (1000.0, "", ""), "10k": (10000.0, "", ""), "10K 1%": (10000.0, "", "1%"), "10k1%0603": (10000.0, "", "1% 603"), "4k7": (4700.0, "", ""), "4k71%": (4700.0, "", "1%"),
             "10k1/4W": (10000.0, "", "1 4W"), "0R": (0.0, "R", ""), "R47": (0.47, "R", ""), "R100": (0.1, "R", ""), "R0603": (None, None, None), "0603R": (None, None, None),
             "0402K": (None, None, None), "10r": (10.0, "R", ""), "4r7": (4.7, "R", ""), "10.000": (10.0, "", ""), "4.7 kOhm": (4700.0, "R", ""), "1 Meg": (1000000.0, "", ""), "4E7": (None, None, None),
             "10uH": (1e-05, "H", ""), "2.2uH 20%": (2.2e-06, "H", "20%"), "LM358": (None, None, None), "": (None, None, None)}}


def test_a_value_read_otherwise_needs_another_schema_number():
    """Two people can share a library, one on each version. 0.4.2 stops at a release of its own schema whose number is not the one it reads in the Value itself,
    so a change of what is read raises fingerprint.SCHEMA. Then write the new readings here under the new number."""
    assert FP.SCHEMA in KEPT, f"fingerprint.SCHEMA is {FP.SCHEMA}: write what it keeps of these values here"
    for text, want in KEPT[FP.SCHEMA].items():
        got = FP.identity({"Value": text})
        assert (got["value_num"], got["value_unit"], got["value_rest"]) == want, (text, want, got, "read otherwise: raise fingerprint.SCHEMA")


def test_a_part_number_is_no_value():
    for text in ("1N4148W", "2N7002", "10M08SAE144C8G", "74HC595", "2N2222A", "1N5819HW-7-F", "24LC256", "RES", "C0G", "6N137"):
        assert K.parse_value(text) is None, (text, K.parse_value(text))
        assert not SP.stated_value(text, "R") and not SP.stated_value(text, "C"), text


def test_a_part_named_by_its_number_keeps_the_name_when_its_value_is_read():
    """A list with no Value column: the part has its number for a name. Its name must stay when this version reads the value in its description, or when a
    person does what the hold says and types the value: another name is another part, and the picks and the release of the old one stay behind."""
    from tests.test_fix1026_flout import _bom, _plan_names
    number = "RC0603FR-0710KL"
    line = lambda value, land="R_0603_1608Metric", maker="Yageo", text="Chip resistor": _bom(("R1", value, land, maker, number, text))
    first, items = _plan_names(line(""))
    assert first == {number: number}, first
    then, items2 = _plan_names(line("10k"), items)
    assert then == {number: number} and [p["value"] for p in items2[0]["parameters"] if p["name"] == "Value"] == ["10k"], then
    assert _plan_names(line("10k"), items2)[0] == {number: number}                               # and on the run after that
    assert _plan_names(line("", text="RES 10k1% 0603"), items)[0] == {number: number}            # (no Value: the description's)
    assert _plan_names(line("22k"), items2)[0] == {"RES-0603-22k": number}                       # the value itself changed, the land, the maker: another part
    assert _plan_names(line("10k", land="R_0402_1005Metric"), items)[0] == {"RES-0402-10k": number}
    assert _plan_names(line("10k", maker="Vishay"), items)[0] == {"RES-0603-10k": number}
    assert _plan_names(line("10k"))[0] == {"RES-0603-10k": number}                               # a new library: the name of its value
