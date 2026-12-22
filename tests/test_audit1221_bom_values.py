"""Code audit 2026-12-21, how a Value cell is read (BOM-1, BOM-2, BOM-3, BOM-6, BOM-10, BOM-14 and the small items on
undecided values, a designator on two lines and mixed designators): a value the tool did not fully understand is held,
never built as something else, and the ordinary line next to it is still released.
Run:  python3 -m tests.run_all test_audit1221_bom_values"""
import csv
import io
import json
import tempfile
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
                       ("5.1 kR", (5.1e3, "R")), ("5.21kR", (5.21e3, "R")), ("10KR", (1e4, "R")), ("1MR", (1e6, "R")),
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
    for text in ("10 kFoo", "4.7 k5%", "1 k5", "0.1 uF50V", "20 mR", "10 kilo", "10 MFD", "100 pfoo", "10 kohmios"):
        assert K.parse_value(text) is None, (text, K.parse_value(text))
    for text, want in [("10k1%", None), ("100n5%", None), ("10k1% 0603", None), ("10k1", 10100.0), ("10k 1%", 1e4)]:
        assert K.parse_value(text) == want, text                         # '10k1%' was 10.1 kohm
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
