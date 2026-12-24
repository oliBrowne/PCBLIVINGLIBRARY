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
