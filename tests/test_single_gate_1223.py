"""A one-gate logic symbol whose gate pins KiCad draws without names (74LVC1G04), confirmed by the maker's own pin table
(librarian.single_gate_pins), and the column of a table that a distributor's group of cases may not pick
(pin_text.column_families), 2026-12-23. The sheets are made up."""
from ecadlib import librarian as L
from ecadlib import pin_sources as PS
from ecadlib import pin_text as PT
from tests.test_pin_sources_1209 import _pdf
from tests.test_text_1222 import _grid

GATE = [("1", "NC"), ("2", ""), ("3", "GND"), ("4", ""), ("5", "VCC")]
LOGIC = {"1": (1, "no_connect", False), "2": (1, "input", False), "3": (1, "power_in", False), "4": (1, "output", True),
         "5": (1, "power_in", False)}
SC70 = ("SOT-353_SC-70-5", "5-TSSOP, SC-70-5, SOT-353", "5-TSSOP")
HEADS = ("Symbol", "Pin TSSOP5, SC-74A", "Pin XSON6", "Pin X2SON4", "Description")
ROWS = [("n.c.", "1", "1, 5", "-", "not connected"), ("A", "2", "2", "1", "data input"), ("GND", "3", "3", "2", "ground"),
        ("Y", "4", "4", "3", "data output"), ("VCC", "5", "6", "4", "supply voltage")]


def _sheet(rows=ROWS, heads=HEADS):
    return _pdf(_grid(heads, rows, (60, 140, 80, 80, 120)))


def _confirmed(monkey_logic, pins, data, packages=SC70):
    old = L.logic_pins
    L.logic_pins = lambda chain: monkey_logic
    try:
        return L.Run.single_gate_pins(None, "74LVC1G04GW,125", pins, None, data, packages)
    finally:
        L.logic_pins = old


def test_a_single_gate_is_confirmed_by_its_own_packages_column():
    assert "A=2, Y=4" in _confirmed(LOGIC, GATE, _sheet())


def test_a_table_that_puts_the_gate_or_a_supply_elsewhere_confirms_nothing():
    for a, b in (("A", "Y"), ("A", "GND"), ("Y", "VCC"), ("GND", "VCC")):
        at = {r[0]: r for r in ROWS}
        rows = [(r[0], *(at[{a: b, b: a}.get(r[0], r[0])][1:4]), r[4]) for r in ROWS]
        assert not _confirmed(LOGIC, GATE, _sheet(rows)), (a, b)


def test_another_packages_column_confirms_nothing():
    assert not _confirmed(LOGIC, GATE, _sheet(), ("SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC"))
    assert not _confirmed(LOGIC, GATE, _sheet(heads=("Symbol", "Pin SC-74A", "Pin XSON6", "Pin X2SON4", "Description")),
                          ("VSSOP-8_3x3mm", "8-VSSOP"))


def test_two_inputs_may_be_either_way_round_and_the_output_may_not():
    pins = [("1", ""), ("2", ""), ("3", "GND"), ("4", ""), ("5", "VCC")]
    logic = {**LOGIC, "1": (1, "input", False), "4": (1, "output", False)}
    got = L.single_gate_names(pins, logic)
    assert [dict(w)["1"] + dict(w)["2"] + dict(w)["4"] for w in got] == ["ABY", "BAY"]


def test_only_one_plain_gate_is_named():
    bad = [({**LOGIC, "4": (1, "tri_state", False)}, GATE),                              # an enable among its inputs
           ({**LOGIC, "2": (1, "input", True)}, GATE),                                   # an input with a circle
           ({**LOGIC, "4": (2, "output", True)}, GATE),                                  # two units
           ({**LOGIC, "2": (1, "passive", False)}, GATE),                                # a switch
           ({k: v for k, v in LOGIC.items() if k != "2"}, GATE),                         # not read
           ({**LOGIC, "1": (1, "input", False)}, [("1", "CLK"), *GATE[1:]]),             # a flip-flop's named input
           (LOGIC, [(n, nm or "Q") for n, nm in GATE])]                                  # every pin has a name
    for logic, pins in bad:
        assert L.single_gate_names(pins, logic) == [], (logic, pins)
    three = [("1", ""), ("2", "GND"), ("3", ""), ("4", ""), ("5", "VCC"), ("6", "")]
    assert L.single_gate_names(three, {"1": (1, "input", False), "2": (1, "power_in", False), "3": (1, "input", False),
                                       "4": (1, "output", False), "5": (1, "power_in", False), "6": (1, "input", False)}) == []


def test_a_group_of_cases_does_not_pick_a_column():
    """DigiKey's case '8-TSSOP, 8-MSOP' of a VSSOP part took the TSSOP column of a table with no VSSOP column."""
    rows = [("VIN", "1", "4", "Supply"), ("GND", "2", "3", "Ground"), ("EN", "3", "2", "Enable"), ("OUT", "4", "1", "Output")]
    pins = [("1", "VIN"), ("2", "GND"), ("3", "EN"), ("4", "OUT")]
    data = _pdf(_grid(("NAME", "TSSOP", "WQFN", "DESCRIPTION"), rows, (80, 60, 60, 200)))
    ask = lambda *package: PS.check_library(data, pins, part="ABC123", package=package)["status"]   # noqa: E731
    assert ask("TSSOP-8_3x3mm_P0.65mm", "8-TSSOP, 8-MSOP", "8-TSSOP") == "agreed"
    assert ask("VSSOP-8_3x3mm_P0.65mm", "8-TSSOP, 8-MSOP", "8-VSSOP") == "unchecked"
    assert PT.column_families(["SOT-353_SC-70-5", "5-TSSOP, SC-70-5, SOT-353", "5-TSSOP"]) == {"SOT353", "SC70", "TSSOP"}
    assert PT.column_families(["8-TSSOP, 8-MSOP"]) == {"TSSOP", "MSOP"}
    assert PT.column_families(["Maker_ABC", "8-TSSOP, 8-MSOP", "8-XYZ"]) == set()      # no other text names a family: still nothing
    assert ask(*L.package_texts("", "8-TSSOP, 8-MSOP", "8-VSSOP")) == "unchecked"       # no footprint known (a datasheet read)
    assert ask(*L.package_texts("", "8-TSSOP", "8-TSSOP")) == "agreed"
