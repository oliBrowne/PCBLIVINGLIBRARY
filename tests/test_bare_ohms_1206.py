"""A resistor Value written as a plain number ('22', '4.7', '100'), found on 136 of 575 real open-source BOMs
(2026-12-06): the part was held with only 'Description is empty'. Plain functions, no pytest needed:
python3 -m tests.run_all test_bare_ohms_1206"""
import json

from ecadlib import librarian as L
from tests.fixtures_lite import lite


def _run(tmp_path, bom_text, name="bom.csv"):
    bom = tmp_path / name
    bom.write_text(bom_text, encoding="utf-8")
    L.run(bom, out=tmp_path / "lib", sources=["standard"], offline=True, cache=tmp_path / "cache",
          log=lambda *a, **k: None)
    return {i["name"]: i for i in json.loads((tmp_path / "lib" / "plan.json").read_text(encoding="utf-8"))}


def _by_value(plan):
    return {next(p["value"] for p in i["parameters"] if p["name"] == "Value"): i for i in plan.values()}


HEAD = "Designator,Value,Footprint\n"
FP = "R_0402_1005Metric"


def test_bare_ohms_reads_only_what_cannot_be_a_chip_code():
    f = L.bare_ohms
    for raw, want in (("22", 22.0), ("4.7", 4.7), ("0", 0.0), ("000", 0.0), ("75", 75.0), ("0.68", 0.68), ("49.9", 49.9),
                      ("49.9 1%", 49.9), ("22 ±5%", 22.0), ("33 1/16W", 33.0)):
        assert f(raw) == want, (raw, f(raw))
    for raw in ("100", "220", "499", "2150", "103", "1002", "10k", "", "22?", "4m", "22 X7R", "1e3", "-22", "22 33",
                "0.25", "0.125", "0.5", "4,7"):                   # 0.25: a power rating in the Value column
        assert f(raw) is None, (raw, f(raw))
    for raw, want in (("100", 100.0), ("220", 220.0), ("499", 499.0), ("2150", 2150.0), ("120 1%", 120.0), ("1000", 1000.0)):
        assert f(raw, True) == want, (raw, f(raw, True))         # on a BOM that writes its other resistors '10k'
    for raw in ("103", "472", "1002", "4701", "12345", "1210", "0603", "1206"):   # a chip code, a chip size, a slip
        assert f(raw, True) is None, (raw, f(raw, True))


@lite
def test_plain_number_resistors_are_described_and_released(tmp_path):
    plan = _by_value(_run(tmp_path, HEAD + f"R1,10k,{FP}\nR8,4k7,{FP}\nR2,22,{FP}\nR3,4.7,{FP}\nR4,0,{FP}\nR5,100,{FP}\n"
                          f"R6,2150,{FP}\nR7,49.9 1%,{FP}\n"))
    for value, desc in (("22", "RES 22Ω 0402"), ("4.7", "RES 4.7Ω 0402"), ("0", "RES 0Ω 0402"), ("100", "RES 100Ω 0402"),
                        ("2150", "RES 2.15kΩ 0402"), ("49.9 1%", "RES 49.9Ω 1% 0402")):
        it = plan[value]
        assert it["status"] == "ready" and it["description"] == desc, (value, it["status"], it["description"], it["hold_reasons"])


@lite
def test_three_digit_number_is_held_without_unit_style_or_with_a_chip_code_in_the_bom(tmp_path):
    plan = _by_value(_run(tmp_path, HEAD + f"R1,100,{FP}\nR2,470,{FP}\nR3,22,{FP}\n"))      # no '10k' anywhere
    assert plan["100"]["status"] == "held" and plan["470"]["status"] == "held", plan
    assert plan["22"]["status"] == "ready"
    plan = _by_value(_run(tmp_path, HEAD + f"R1,10k,{FP}\nR4,1M,{FP}\nR2,103,{FP}\nR3,100,{FP}\n"))   # 103: this BOM uses codes
    assert plan["100"]["status"] == "held" and plan["103"]["status"] == "held", plan
    assert plan["10k"]["status"] == "ready"


@lite
def test_plain_number_that_the_description_contradicts_is_still_held(tmp_path):
    plan = _by_value(_run(tmp_path, "Designator,Value,Footprint,Description\n"
                          f"R1,10k,{FP},RES 10k 1%\nR4,4k7,{FP},RES 4k7 1%\nR2,22,{FP},RES 220R 1%\nR3,100,{FP},RES 100R 1%\n"))
    assert plan["22"]["status"] == "held" and any("names another value" in r for r in plan["22"]["hold_reasons"]), plan["22"]
    assert plan["100"]["status"] == "ready", plan["100"]["hold_reasons"]


@lite
def test_plain_number_on_a_capacitor_or_inductor_is_still_held(tmp_path):
    plan = _by_value(_run(tmp_path, HEAD + f"R1,10k,{FP}\nC1,100,C_0402_1005Metric\nC2,22,C_0402_1005Metric\n"
                          "L1,22,L_0603_1608Metric\n"))
    assert plan["100"]["status"] == "held" and plan["22"]["status"] == "held", plan


@lite
def test_plain_number_beside_a_part_number_of_another_value_is_not_described_as_typed(tmp_path):
    head = "Designator,Value,Footprint,MPN,Manufacturer\n"
    fp = "R_0603_1608Metric"
    plan = _run(tmp_path, head + f"R1,10k,{fp},RC0603FR-0710KL,Yageo\nR9,1k,{fp},RC0603FR-071KL,Yageo\nR3,22,{fp},RC0603FR-0722RL,Yageo\n"
                f"R4,100,{fp},RC0603FR-0710RL,Yageo\nR5,100,{fp},RC0603FR-07100RL,Yageo\nR6,33,{fp},RC0603FR-072KL,Yageo\n"
                f"R7,22,R_0402_1005Metric,0402WGF2202TCE,UniRoyal\nR8,2,R_0402_1005Metric,BLM15AG601SN1D,Murata\n")
    by = {next(p["value"] for p in i["parameters"] if p["name"] == "Manufacturer Part Number"): i for i in plan.values()}
    assert by["RC0603FR-0722RL"]["status"] == "ready" and by["RC0603FR-0722RL"]["description"] == "RES 22Ω 0603"
    assert by["RC0603FR-07100RL"]["status"] == "ready" and by["RC0603FR-07100RL"]["description"] == "RES 100Ω 0603"
    for mpn in ("RC0603FR-072KL", "0402WGF2202TCE", "BLM15AG601SN1D"):   # another value; a code not read; a bead
        assert by[mpn]["status"] == "held" and "Ω" not in by[mpn]["description"], by[mpn]
    ten = by["RC0603FR-0710RL"]                                    # '100' may be the code for its 10 ohm: as before, held
    assert ten["status"] == "held" and "100Ω" not in ten["description"], ten


def _statuses(tmp_path, text):
    plan = _run(tmp_path, text)
    return {(i["name"], i["status"], i["description"]) for i in plan.values()}


@lite
def test_a_unit_in_the_header_or_in_another_column_keeps_the_number_unread(tmp_path):
    for k, text in enumerate((f"Designator,Value,Unit,Footprint\nR1,10,k,{FP}\nR3,4.7,M,{FP}\n",
                              f"Designator,Comment,Footprint,Tolerance,Power,Resistance\nR3,22,{FP},5%,0.1W,22k\n")):
        sub = tmp_path / str(k)
        sub.mkdir()
        got = _statuses(sub, text)
        assert got and all(st == "held" and "Ω" not in d for _, st, d in got), got
    # audit 2026-12-21, BOM-6: the unit in the Value header itself is read now, as the k it says (never as ohms)
    got = _statuses(tmp_path, f"Designator,Value (kOhm),Footprint\nR1,10,{FP}\nR2,22,{FP}\n")
    assert {(st, d) for _, st, d in got} == {("ready", "RES 10kΩ 0402"), ("ready", "RES 22kΩ 0402")}, got


@lite
def test_only_plain_resistor_designators_are_read(tmp_path):
    rows = "".join(f"{ref},{v},R_0603_1608Metric\n" for ref, v in (
        ("F1", "1"), ("VR1", "5"), ("U3", "33"), ("X1", "8"), ("RN3", "24"), ("RP1", "36"), ("R1A", "12"), ('"R20, C21"', "56")))
    got = _statuses(tmp_path, HEAD + rows)
    assert got and not any(st == "ready" for _, st, _ in got), got


@lite
def test_one_clashing_line_holds_the_lines_built_with_it_in_either_order(tmp_path):
    head = "Designator,Value,Footprint,Description\n"
    for k, rows in enumerate((f"R1,22,{FP},\nR2,22,{FP},RES 22k 1%\n", f"R2,22,{FP},RES 22k 1%\nR1,22,{FP},\n")):
        sub = tmp_path / str(k)
        sub.mkdir()
        got = _statuses(sub, head + rows)
        assert got and not any(st == "ready" for _, st, _ in got), got


@lite
def test_unit_style_needs_two_plain_resistors_written_with_k_or_m(tmp_path):
    for k, first in enumerate(("R1,10k NTC", "R1,0R\nR5,0R1", "R1,10k", "FB1,10k\nL1,4k7")):
        sub = tmp_path / str(k)
        sub.mkdir()
        plan = _by_value(_run(sub, HEAD + "".join(f"{ln},{FP}\n" for ln in first.split("\n")) + f"R2,220,{FP}\nR3,100,{FP}\n"))
        assert plan["220"]["status"] == "held" and plan["100"]["status"] == "held", (first, plan["220"]["hold_reasons"])


# ---- 2026-12-22, on 589 real lists: 118 parts were held only for an empty description, 60 of them resistors written as
# a plain number. Of the 47 three- and four-digit ones with a part number that says the value, 46 were ohms, none a code.
@lite
def test_a_price_or_stock_column_says_nothing_about_the_number(tmp_path):
    head = "Designator,Value,Footprint,MOQ,Unit Price (USD),Total Cost (USD),Stock (units)\n"
    rows = "".join(f"{ref},{v},{FP},100,0.0040,0.40,5000\n" for ref, v in (("R1", "10k"), ("R2", "5.1k"), ("R3", "22"), ("R4", "100")))
    plan = _by_value(_run(tmp_path, head + rows))
    assert {v: (plan[v]["status"], plan[v]["description"]) for v in ("22", "100")} == {
        "22": ("ready", "RES 22Ω 0402"), "100": ("ready", "RES 100Ω 0402")}, plan


@lite
def test_the_part_number_that_says_the_same_settles_the_number(tmp_path):
    head = "Designator,Value,Footprint,MPN,Manufacturer\n"
    fp = "R_0603_1608Metric"
    plan = _by_value(_run(tmp_path, head + f"R1,100,{fp},0603WAF1000T5E,UNI-ROYAL\nR2,220,{fp},RC0603FR-0722RL,Yageo\n"))
    assert (plan["100"]["status"], plan["100"]["description"]) == ("ready", "RES 100Ω 0603"), plan["100"]["hold_reasons"]
    assert plan["220"]["status"] == "held" and "220Ω" not in plan["220"]["description"], plan["220"]    # 22 ohm by its number


@lite
def test_a_list_that_writes_ohms_in_any_plain_way_is_read_so(tmp_path):
    for k, (first, want) in enumerate((("R1,49.9\nR2,27.4", "ready"), ("R1,5k1\nR2,220R", "ready"), ("R1,82\nR2,4.7 \u2126", "ready"),
                                       ("R1,22", "held"), ("R1,0\nR2,0R", "held"), ("R1,0.25\nR2,0.5", "held"),   # nothing, or powers
                                       ("R1,4R7\nR2,49R9", "held"),        # the R of a chip code: 1000 is 100 ohm beside them
                                       ("R1,49.9\nR2,27.4\nR5,472", "held"))):                                # 472: codes
        sub = tmp_path / str(k)
        sub.mkdir()
        plan = _by_value(_run(sub, HEAD + "".join(f"{ln},{FP}\n" for ln in first.split("\n")) + f"R3,100,{FP}\n"))
        assert plan["100"]["status"] == want, (first, plan["100"]["description"], plan["100"]["hold_reasons"])


@lite
def test_a_number_that_is_no_resistance_and_no_code_either_does_not_make_the_list_one_of_codes(tmp_path):
    plan = _by_value(_run(tmp_path, HEAD + f"R1,10k,{FP}\nR2,4k7,{FP}\nR3,400,{FP}\nR4,390,{FP}\nR5,226,{FP}\n"))
    assert {v: plan[v]["status"] for v in ("390", "226", "400")} == {"390": "ready", "226": "ready", "400": "held"}, plan


@lite
def test_the_hold_on_an_open_number_says_how_to_write_it(tmp_path):
    from ecadlib import messages as MSG
    plan = _by_value(_run(tmp_path, HEAD + f"R1,220,{FP}\nR2,4700,{FP}\nR3,103,{FP}\n"))
    for value, two in (("220", ("220 ohm", "22 ohm", "220R or 22R")), ("4700", ("4700 ohm", "470 ohm", "4700R or 470R")),
                       ("103", ("103 ohm", "10k ohm", "103R or 10k,"))):
        it = plan[value]
        said = MSG.explain_all(it["hold_reasons"], it)
        assert it["status"] == "held" and len(said) == 1 and all(w in said[0]["text"] + said[0]["fix"] for w in two), said
