"""Pin-name checks that held right parts (2026-12-06 win-back loop on the 998-part replay): a drawing that leaves the
exposed pad unnumbered, KiCad's VS+ / VS- for the maker's V+ / V-, 'DIG 0' for DIG_0, a label that adds what the pin
is ('K cathode'), a unicode minus, a KiCad logic symbol's unnamed gate pins, and a two-row part's page that also draws
its QFN. Every wrong pinout beside them must still come out anything but agreed.
Plain functions: python3 -m tests.run_all test_pin_names_win_back_1206"""
from ecadlib import pin_drawing as PD
from ecadlib.eval.score import norm_name


def test_a_drawing_without_the_exposed_pad_number_drops_only_a_ground_pad_pin():
    mapping = {str(i): f"P{i}" for i in range(1, 25)}
    pins = [(str(i), f"P{i}") for i in range(1, 25)]
    assert PD.unnumbered_pad(pins + [("25", "GND")], mapping) == ("25", "GND")
    assert PD.unnumbered_pad(pins + [("25", "EP")], mapping) == ("25", "EP")
    assert PD.unnumbered_pad(pins + [("25", "VDD")], mapping) is None           # a pad on a supply: compared, not dropped
    assert PD.unnumbered_pad(pins + [("26", "GND")], mapping) is None           # not the next number
    assert PD.unnumbered_pad(pins[:-1] + [("25", "GND"), ("26", "GND")], mapping) is None


def test_kicad_vs_rails_are_the_makers_v_plus_and_minus_and_never_the_other_one():
    assert PD.same_pin("other", "2", "VS+", "V+") and PD.same_pin("other", "6", "VS-", "V-")
    assert not PD.same_pin("other", "2", "VS+", "V-") and not PD.same_pin("other", "6", "VS-", "V+")
    assert not PD.same_pin("other", "2", "VS", "V")


def test_a_name_printed_with_a_space_is_one_name():
    assert PD.same_pin("other", "2", "DIG_0", "DIG 0") and PD.same_pin("other", "14", "SEG_A", "SEG A")
    assert not PD.same_pin("other", "2", "DIG_1", "DIG 0") and not PD.same_pin("other", "14", "SEG_B", "SEG A")
    assert PD._alternates("(PCINT3/XTAL1) PB3") == ["PCINT3", "XTAL1", "PB3"]      # a multi-function label still splits


def test_a_label_that_says_what_the_pin_is():
    assert PD.same_pin("diode", "1", "A1", "A1 anode (diode 1)") and PD.same_pin("diode", "3", "K", "K cathode")
    assert PD.same_pin("diode", "2", "n.c.", "n.c. not connected")
    assert not PD.same_pin("diode", "1", "A2", "A1 anode (diode 1)") and not PD.same_pin("diode", "3", "A", "K cathode")
    assert PD.role("A1 anode (diode 1)") == "A" and PD.role("K cathode") == "K" and PD.role("n.c. not connected") == "NC"
    assert PD.role("A K") is None and PD.role("A2 cathode") is None                # two roles: none


def test_a_unicode_minus_is_a_minus():
    assert norm_name("V–") == norm_name("V-") == norm_name("V−")
    assert norm_name("–IN") == norm_name("-IN") != norm_name("+IN")


# KiCad's 74LVC2G34: unit 1 pins 1 (in) and 6 (out), unit 2 pins 3 (in) and 4 (out), the power unit 2 and 5
DUAL_BUF = {"1": (1, "input", False), "6": (1, "output", False), "3": (2, "input", False), "4": (2, "output", False),
            "2": (3, "power_in", False), "5": (3, "power_in", False)}
DUAL_PINS = [("1", ""), ("6", ""), ("3", ""), ("4", ""), ("2", "GND"), ("5", "VCC")]
# KiCad's 74AHCT125 unit 1: ~OE on 1 (inverted input), A on 2, Y on 3 (tri-state)
OE_BUF = {"1": (1, "input", True), "2": (1, "input", False), "3": (1, "tri_state", False)}


def test_unnamed_logic_pins_take_the_drawings_labels_gate_by_gate():
    good = {"1": "1A", "2": "GND", "3": "2A", "4": "2Y", "5": "VCC", "6": "1Y"}
    pins = PD.logic_names(DUAL_PINS, good, DUAL_BUF)
    assert dict(pins) == good and PD.compare("other", pins, good) == []
    for bad in ({"1": "2A", "3": "1A", "4": "2Y", "6": "1Y"},          # gate 1's input on gate 2's output
                {"1": "1Y", "3": "2A", "4": "2Y", "6": "1A"},          # input and output swapped
                {"1": "1A", "3": "1B", "4": "2Y", "6": "1Y"},          # two gate numbers in one unit
                {"1": "A", "3": "A", "4": "Y", "6": "Y"}):             # two gates, no gate numbers
        drawn = dict(good, **bad)
        assert PD.compare("other", PD.logic_names(DUAL_PINS, drawn, DUAL_BUF), drawn) != []
    pins = [("1", ""), ("2", ""), ("3", "")]
    assert dict(PD.logic_names(pins, {"1": "/1OE", "2": "1A", "3": "1Y"}, OE_BUF))["1"] == "/1OE"
    for bad in ({"1": "1A", "2": "/1OE", "3": "1Y"}, {"1": "1OE", "2": "1A", "3": "1Y"}):   # OE on the plain input; no bar
        assert PD.compare("other", PD.logic_names(pins, bad, OE_BUF), bad) != []
    three = {"1": (1, "input", False), "2": (1, "input", False), "3": (1, "input", False), "4": (1, "output", False)}
    drawn = {"1": "A", "2": "B", "3": "C", "4": "Y"}                  # AND-OR: its inputs are not interchangeable
    assert PD.compare("other", PD.logic_names([(n, "") for n in "1234"], drawn, three), drawn) != []


def test_a_two_row_parts_page_ignores_a_qfn_drawn_beside_it():
    names = ["1OE", "1A", "1Y", "2OE", "2A", "2Y", "GND", "3Y", "3A", "3OE", "4Y", "4A", "4OE", "VCC"]
    words = []
    for i in range(7):                                   # TSSOP: 1-7 down the left, 14-8 down the right, names outside
        y = 670.0 - 12 * i
        words += [(str(i + 1), 164.0, y), (names[i], 146.0, y), (str(14 - i), 195.0, y), (names[13 - i], 217.0, y)]
    for k, (x, y) in enumerate([(418, 656)] + [(400, 643 - 12 * i) for i in range(5)] + [(418, 582)]):
        words += [(str(k + 1), float(x), float(y)), (names[k], float(x) - 18, float(y) + 13)]   # QFN: names a pin off
    for k, (x, y) in enumerate([(436, 582)] + [(454, 594 + 12 * i) for i in range(5)] + [(436, 656)]):
        words += [(str(k + 8), float(x), float(y)), (names[k + 7], float(x) + 20, float(y) - 13)]
    mapping = {str(i + 1): n for i, n in enumerate(names)}
    page = lambda data, p: words
    assert PD.placed_names(b"pdf", [1], mapping, page) is not None             # either drawing could be this part's
    assert PD.placed_names(b"pdf", [1], mapping, page, dual=True) is None       # a two-row part: the TSSOP's
    swapped = dict(mapping, **{"2": mapping["3"], "3": mapping["2"]})
    assert PD.placed_names(b"pdf", [1], swapped, page, dual=True) is not None
    assert PD.dual_row(["TSSOP-14_4.4x5mm_P0.65mm", "14-TSSOP"]) and not PD.dual_row(["SOT-23-5"])
    assert not PD.dual_row(["VQFN-24"]) and not PD.dual_row(["SOIC-8", "DFN-8"])
