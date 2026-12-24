"""Right symbols that the check of the pin names held (22 real parts read one by one, 2026-12-24): a mark on the second
function of a name, a pad that another package has, a name in several words, a drawing with a dot for pin 1. Every rule has its wrong twins beside it, and those stay unconfirmed. The parts are made up."""
from ecadlib import pin_drawing as PD, pin_grid as PG, pin_sources as PS, pin_text as PT
from ecadlib.eval.score import active_low
from tests.test_pin_drawing_anchor_1209 import W, left_of, right_of
from tests.test_pin_sources_1209 import _pdf
from tests.test_text_1222 import _grid, _rename, _swap

SOT = ("SOT-23-5", "SC-74A, SOT-753", "SOT-23-5")


def _ask(data, pins, part, package, n=None):
    return PS.check_pdf(data, pins, pin_count=n or len(pins), part=part, package=package, blank=True)["status"]


def _grid_says(data, pins, part, package, n=None):
    return (PG.check(data, pins, part, package, True, n or len(pins)) or {}).get("status")


# ---------------------------------------------------------------- an active-low mark
def test_a_second_slash_marks_the_function_behind_it():
    assert PS._name_parts("DOUT//RDY") == [("DOUT", False), ("RDY", True)]
    assert PS._name_parts("DOUT/RDY") == [("DOUT", False), ("RDY", False)]
    assert PS._name_parts("/ALERT/TACH") == [("ALERT", True), ("TACH", False)]
    assert PS._name_parts("/EN") == [("EN", True)] and PS._name_parts("A/B//C") == [("A", False), ("B", False), ("C", True)]


def test_a_signed_name_with_a_mark_is_marked():
    """'/-In' and '/REFIN1(+)' were compared as '-In' and 'REFIN1(+)', and a bar that no page prints was confirmed."""
    for nm in ("/-In", "/+IN", "-IN#", "/REFIN1(+)", "~{REFIN1(-)}", "/REFIN1(\u2212)"):
        assert active_low(nm), nm
    for nm in ("-In", "+IN", "REFIN1(+)", "V-", "D-", "IN+", "+IN_N", "A/-B", "n-channel"):
        assert not active_low(nm), nm
    assert PS._name_parts("AIN6/VBIAS//REFIN2(+)")[-1][1] and not PS._name_parts("AIN6/VBIAS/REFIN2(+)")[-1][1]


ADC = [("1", "DIN"), ("2", "/CS"), ("3", "REFIN1(+)"), ("4", "REFIN1(-)"), ("5", "GND"), ("6", "AIN6/VBIAS/REFIN2(+)"), ("7", "VDD"), ("8", "DOUT//RDY")]


def _adc():
    rows = [("DIN", "1", "Serial data input"), ("~CS", "2", "Chip select input"), ("REFIN1(+)", "3", "Positive reference input"),
            ("REFIN1(-)", "4", "Negative reference input"), ("GND", "5", "Ground"), ("AIN6/VBIAS/\nREFIN2(+)", "6", "Analog input"),
            ("VDD", "7", "Supply"), ("DOUT/\n~RDY", "8", "Serial data output")]
    return _pdf([(60, 714, 10, "Pin Function Descriptions")] + _grid(("Mnemonic", "Pin No.", "Description"), rows, (110, 60, 300)))


def test_a_bar_the_page_lacks_on_a_signed_name_is_not_confirmed():
    pk = ("TSSOP-8", "8-TSSOP")
    assert _ask(_adc(), ADC, "XY7124BRUZ", pk) == "agreed"
    for n, nm in (("3", "/REFIN1(+)"), ("4", "/REFIN1(-)"), ("6", "AIN6/VBIAS//REFIN2(+)"), ("8", "DOUT/RDY"), ("8", "/DOUT/RDY"), ("2", "CS")):
        assert _ask(_adc(), _rename(ADC, n, nm), "XY7124BRUZ", pk) != "agreed", nm
    assert _ask(_adc(), _swap(ADC, "3", "4"), "XY7124BRUZ", pk) != "agreed"


# ---------------------------------------------------------------- the pad of another package
CHG = [("1", "STAT"), ("2", "VSS"), ("3", "VBAT"), ("4", "VDD"), ("5", "PROG")]


def _chg(dash="-", heads=("Symbol", "Pin No. DFN", "Pin No. SOT-23-5", "Function")):
    rows = [("VDD", "1", "4", "Supply"), ("VDD", "2", "-", "Supply"), ("VBAT", "3", "3", "Output"), ("VBAT", "4", "-", "Output"),
            ("STAT", "5", "1", "Status"), ("VSS", "6", "2", "0V reference"), ("NC", "7", "-", "No Connection"), ("PROG", "8", "5", "Set"),
            ("EP", "9", dash, "Exposed Thermal Pad; must be connected to VSS")]
    return _pdf([(60, 714, 10, "PIN FUNCTION TABLES")] + _grid(heads, rows, (60, 80, 90, 260)))


def test_a_pad_numbered_under_another_package_only():
    assert _ask(_chg(), CHG, "XYC73831T-2ACI/OT", SOT) == "agreed"
    for a, b in (("1", "2"), ("3", "4"), ("4", "5")):
        assert _ask(_chg(), _swap(CHG, a, b), "XYC73831T-2ACI/OT", SOT) != "agreed"
    assert _grid_says(_chg("6"), CHG, "XYC73831T-2ACI/OT", SOT) != "agreed"      # this column gives the pad a number
    assert _ask(_chg(), CHG + [("6", "VSS")], "XYC73831T-2ACI/OT", SOT, 5) != "agreed"      # a pad SOT-23 has not
    # a dash may also stand for a pad with no number: a package that can have one keeps the hold
    power = _chg(heads=("Symbol", "Pin No. DFN", "Pin No. HTSSOP", "Function"))
    assert _grid_says(power, CHG, "XYC73831T", ("HTSSOP-5",)) != "agreed"


MUX = [("1", "STAT"), ("2", "EN"), ("3", "VSNS"), ("4", "ILIM"), ("5", "GND"), ("6", "IN2"), ("7", "OUT"), ("8", "IN1")]


def _mux(say):
    rows = [(nm, n, "Text about\nthe pin") for n, nm in sorted(MUX, key=lambda p: p[1])] + [("Pad", "-", say)]
    return _pdf([(60, 740, 10, "PW PACKAGE \\(TOP VIEW\\)"), (60, 714, 10, "TERMINAL FUNCTIONS")] + _grid(("NAME", "NO.", "DESCRIPTION"), rows, (80, 60, 300)))


def test_a_pad_the_table_gives_to_another_package_by_its_code():
    pw = ('8-TSSOP (0.173", 4.40mm Width)', "8-TSSOP")
    assert _ask(_mux("DRB package only. Connect to GND."), MUX, "TPS2113APWR", pw) == "agreed"
    assert _grid_says(_mux("DRB package only. Connect to GND."), MUX, "TPS2113APWR", pw) == "agreed"
    for say in ("PW package only. Connect to GND.", "DRB and PW packages only.", "Connect to GND.", "XYZ package only.",
                "Not in the DRB package. Connect to GND."):
        assert _grid_says(_mux(say), MUX, "TPS2113APWR", pw) != "agreed", say
    assert _ask(_mux("DRB package only."), MUX, "TPS2113ADRBR", ("8-SON (3x3)", "8-VDFN Exposed Pad")) != "agreed"
    assert _ask(_mux("DRB package only. Connect to GND."), MUX + [("9", "GND")], "TPS2113APWR", pw, 8) != "agreed"


def test_a_pad_left_out_of_the_read_is_missed():
    """The drawing's top view shows eight leads, and they agree: the pin table's row for the pad says one is missing."""
    pins = [("1", "SW"), ("2", "EN"), ("3", "COMP"), ("4", "FB"), ("5", "GND"), ("6", "FREQ"), ("7", "VIN"), ("8", "BST")]
    rows = lambda pad: [(nm + ("\nExposed\nPad" if pad and nm == "GND" else ""), n, "Text about the pin") for n, nm in pins]      # noqa: E731
    page = lambda pad: _pdf([(60, 714, 10, "PIN FUNCTIONS")] + _grid(("Name", "SOIC Pin #", "Description"), rows(pad), (80, 70, 300)))      # noqa: E731
    v = {"status": "agreed", "page": 1, "where": "pin drawing"}
    ask = lambda data, ps=pins, v=v: PS._pad_left_out(data, v, ps, 8, "XP1584EN-LF-Z", ("8-SOIC Exposed Pad", "8-SOICE"))      # noqa: E731
    assert ask(page(True)) and not ask(page(False))
    assert not ask(page(True), pins + [("9", "GND")])


# ---------------------------------------------------------------- the drawing: a label of several words
def _two(second="HOLD#"):
    """Two outlines side by side, 1 to 4 and 8 to 5: the last word of the left one's pin 7 stands nearer to the right one's 2."""
    left = ["CE#", "SO", "WP#", "GND"]
    words = []
    for x0, lab in ((150, ["HOLD#", "(IO3)"]), (330, [second, "(IO3)"])):
        for k in range(4):
            y = 600 - 25 * k
            words += [W(str(k + 1), x0, y), W(str(8 - k), x0 + 50, y)] + left_of([left[k]], x0 - 8, y)
            words += right_of([["VCC"], lab, ["SCK"], ["SI"]][k], x0 + 58, y)
    # the left outline's '(IO3)' ends just before the right outline's label of pin 2
    return words


def test_a_label_is_measured_as_a_whole():
    m = {"1": "CE#", "2": "SO", "3": "WP#", "4": "GND", "5": "SI", "6": "SCK", "7": "HOLD# (IO3)", "8": "VCC"}
    words = [w if w[0] != "(IO3)" or w[1] > 300 else (w[0], w[1] + 45, w[2], w[3] + 45, w[4] + 45, w[5]) for w in _two()]
    words = [w if w[0] != "HOLD#" or w[1] > 300 else (w[0], w[1] + 45 - 22, w[2], w[3] - 0, w[4] + 45, w[5]) for w in words]
    ask = lambda mm, ws=words: PD.placed_names(b"", [1], mm, lambda d, p: ws, dual=True)      # noqa: E731
    assert ask(m) is None, ask(m)
    for a, b in (("7", "6"), ("7", "2"), ("7", "8"), ("1", "2")):
        assert ask({**m, a: m[b], b: m[a]}), (a, b)
    # ... and the other outline naming its pin 7 otherwise is still seen
    other = [w if w[0] != "HOLD#" or w[1] < 300 else W("SCK", w[1], w[2]) for w in _two()]
    assert ask(m, other)
