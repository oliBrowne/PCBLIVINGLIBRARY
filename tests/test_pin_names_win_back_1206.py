"""Pinout drawings that held right parts (2026-12-06 win-back loop on the 998-part replay): a QFN drawn without a
number on its exposed pad, a KiCad logic symbol's unnamed gate pins, and a two-row part's page that also draws its
QFN. Every wrong pinout beside them must still come out anything but agreed (code review 2026-12-06: a pad that
names a net, a lead the drawing read missed, an enable with no bar, a package text that names no family).
Plain functions: python3 -m tests.run_all test_pin_names_win_back_1206"""
from ecadlib import pin_drawing as PD
from tests.test_pin_drawing_1119 import reading, t


def so8(names):
    """A reading of an 8-lead, two-row drawing with printed numbers (1-4 down the left, 5-8 up the right)."""
    return reading([t(str(i + 1), names[i], "left", i + 1) for i in range(4)] +
                   [t(str(i + 5), names[i + 4], "right", 4 - i) for i in range(4)], title="SOIC-8")


def test_a_drawing_without_the_exposed_pad_number_drops_only_a_plain_ground_or_pad_pin():
    mapping = {str(i): f"P{i}" for i in range(1, 25)}
    pins = [(str(i), f"P{i}") for i in range(1, 25)]
    for name in ("GND", "EP", "PAD", "VSS", "PGND", "Exposed Pad"):
        assert PD.unnumbered_pad(pins + [("25", name)], mapping) == ("25", name)
    for name in ("VDD", "EP (VIN)", "Thermal pad - SW", "PAD_VOUT", "VIN/EP", "GND_SENSE", "GNDREF", "PADJ", "0V9", ""):
        assert PD.unnumbered_pad(pins + [("25", name)], mapping) is None, name   # names a net, or a real lead
    assert PD.unnumbered_pad(pins + [("26", "GND")], mapping) is None           # not the next number
    assert PD.unnumbered_pad(pins[:-1] + [("25", "GND"), ("26", "GND")], mapping) is None
    four = {str(i): f"P{i}" for i in range(1, 5)}                               # a SOT-23-5 read with a lead missed
    assert PD.unnumbered_pad([(str(i), f"P{i}") for i in range(1, 5)] + [("5", "GND")], four) is None
    seven = {str(i): f"P{i}" for i in range(1, 8)}                              # an odd number of leads: no pad package
    assert PD.unnumbered_pad([(str(i), f"P{i}") for i in range(1, 8)] + [("8", "GND")], seven) is None


def test_the_pad_pin_is_dropped_only_when_the_page_text_numbers_no_such_terminal():
    names = [f"P{i}" for i in range(1, 9)]
    pins = [(str(i + 1), s) for i, s in enumerate(names)] + [("9", "GND")]
    ring = lambda n: [(str(i + 1), 100.0 + 12 * (i % 4), 500.0 - 40 * (i // 4)) for i in range(n)]
    eight, nine = (lambda d, p: ring(8)), (lambda d, p: ring(8) + [("9", 118.0, 480.0)])
    assert not PD.pad_printed(b"pdf", [1], 8, eight) and PD.pad_printed(b"pdf", [1], 8, nine)
    v = PD.judge(so8(names), pins, "other", ("SOIC-8",), data=None)
    assert v["status"] == "unchecked" and "numbers a terminal 9" in v["why"]     # no PDF text to rule it out: held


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
    for bad in ({"1": "1A", "2": "/1OE", "3": "1Y"}, {"1": "1OE", "2": "1A", "3": "1Y"},   # OE on the plain input; no bar
                {"1": "1/OE", "2": "1A", "3": "1Y"}, {"1": "/1A", "2": "1B", "3": "1Y"}):  # a mark not read as a bar
        assert PD.compare("other", PD.logic_names(pins, bad, OE_BUF), bad) != []
    high = {"1": (1, "input", False), "2": (1, "input", False), "3": (1, "tri_state", False)}   # a 126: OE with no bar
    for drawn in ({"1": "1OE", "2": "1A", "3": "1Y"}, {"1": "1A", "2": "1OE", "3": "1Y"}):       # not told from the A
        assert PD.compare("other", PD.logic_names(pins, drawn, high), drawn) != []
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
    assert PD.dual_row(["TSSOP-14_4.4x5mm_P0.65mm", "14-TSSOP", ""]) and PD.dual_row(['8-SOIC (0.154", 3.90mm Width)'])
    for other in (["SOT-23-5"], ["VQFN-24"], ["SOIC-8", "DFN-8"], ["SOIC-20", "20-LCC (J-Lead)"], ["SOIC-8", "MLF-8"], []):
        assert not PD.dual_row(other), other


def test_only_a_drawing_with_numbers_on_four_sides_is_left_out():
    col = lambda x, ys, first: [(str(first + i), x, y) for i, y in enumerate(ys)]
    ragged = col(100.0, [500 - 12 * i for i in range(7)], 1) + \
        [(str(14 - i), 131.0 + (2.5 if i < 5 else 0), 500.0 - 12 * i) for i in range(7)]      # 10-14 set ragged
    assert not PD.four_sided(range(14), ragged)
    close = [(str(i + 1), 100.0 + 9 * i, 500.0) for i in range(7)] + [(str(14 - i), 100.0 + 9 * i, 507.0) for i in range(7)]
    assert not PD.four_sided(range(14), close)                                               # rows 7 points apart
    quad = [("1", 418.0, 656.0)] + col(400.0, [643 - 12 * i for i in range(5)], 2) + [("7", 418.0, 582.0), ("8", 436.0, 582.0)] \
        + col(454.0, [594 + 12 * i for i in range(5)], 9) + [("14", 436.0, 656.0)]
    assert PD.four_sided(range(14), quad)
