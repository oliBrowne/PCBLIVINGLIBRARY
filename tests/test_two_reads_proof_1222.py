"""PR 475 attack (2026-12-22): a second model's agreement must not cover a swapped + / - pair, half a pin name, or a
size both reads made up."""
from ecadlib import two_reads as T
from tests.test_two_reads_1222 import ROW, SOT, read, status

AC = [("1", "+"), ("2", "~"), ("3", "~"), ("4", "-")]


def both(x, y):
    a = [("1", x), ("2", "CLK"), ("3", "GND")]
    b = [("1", y), ("2", "CLK"), ("3", "GND")]
    return status(read("a", SOT, a), read("b", SOT, b))


def test_plus_and_minus_in_brackets_swapped_by_one_read_disagree():     # AD7124-4BRUZ pins 12 and 13
    for plus, minus in (("REFIN1(+)", "REFIN1(\u2212)"), ("IN1 (+)", "IN1 (-)"), ("OUT (P)", "OUT (N)")):
        right, wrong = [("1", plus), ("2", minus), ("3", "GND")], [("1", minus), ("2", plus), ("3", "GND")]
        assert status(read("a", SOT, wrong), read("b", SOT, right)) == "disagreed", plus
        assert status(read("a", SOT, right), read("b", SOT, wrong)) == "disagreed", plus


def test_a_function_only_the_first_read_gives_is_not_confirmed():       # ISL8117FVEZ pin 10: the sheet says LGATE/OCS
    assert both("LGATE/PGOOD", "LGATE") == "disagreed"
    assert both("DO (IO1)", "DO (IO2)") == "disagreed"
    assert both("VDD (IO)", "VDD (CORE)") == "disagreed"
    assert both("PA9", "PA11 [PA9]") == "disagreed"                     # STM32G071: the pin is PA11


def test_the_same_name_in_other_words_still_agrees():
    for x, y in (("LGATE", "LGATE/OCS"), ("LGATE/OCS", "LGATE/ OCS"), ("VCC_5V", "VCC5V"), ("REFIN1(\u2212)", "REFIN1(-)"),
                 ("K", "cathode (K)"), ("SGND/EPAD", "SGND")):
        assert both(x, y) == "agreed", (x, y)
    assert T.told_alike("GND/HEATSINK", "GND")                          # BQ24004's pad


KBU = {"terminal_width": {"min": 1.2, "max": 1.3},
       "pad_table": {"unit": "mm", "default_pad": {"type": "tht", "d": 3.0, "drill": 1.7}, "pads": [{"number": "1", "x": 0, "y": 0}]}}
SHEET = {1: "Units mounted on a 2.0 x 1.6 plate", 3: "0.760 (19.3) MAX.\n0.700 (17.8)\n0.052 (1.3) 0.048 (1.2) DIA.\n0.220 (5.6) 0.180 (4.6)"}


def test_a_size_the_sheet_does_not_print_is_a_guess_whatever_the_notes_say():       # KBU4A
    why = T.sizes_not_printed(KBU, SHEET)
    assert why and "1.7" in why and "3" in why, why
    a, b = (dict(read(m, ROW, AC, ["Four leads."]), sizes=why) for m in "ab")
    assert T.judge(a, b)["status"] == "unchecked"
    assert T.sizes_not_printed(KBU, {}) and T.sizes_not_printed(KBU, None)          # a picture proves nothing either
    assert status(read("a"), {k: v for k, v in read("b").items() if k != "sizes"}) == "unchecked"


def test_a_hole_its_lead_does_not_pass_is_refused_though_the_number_is_printed():
    pad = {"type": "tht", "d": 1.3, "drill": 1.2}
    assert "hole" in T.sizes_not_printed(dict(KBU, pad_table=dict(KBU["pad_table"], default_pad=pad)), SHEET)


def test_printed_sizes_pass():
    land = lambda **k: {"land": k}
    assert not T.sizes_not_printed(land(pad_length=1.55, pad_width=0.6, pad_center=2.7), {4: "14X (1.55)\n14X (0.6)\n(5.4)"})
    assert not T.sizes_not_printed(land(pad_length=1.3, pad_width=0.45), {9: "X1 0.40 0.50\nY1 1.25 1.35"})        # the middle
    assert not T.sizes_not_printed(land(pad_length=0.889, pad_width=0.254), {1: ".035 TYP\n.010"})                # inches
    assert not T.sizes_not_printed(land(pad_length=1.1, pad_width=0.3, pad_outer_span=5.0, pad_inner_gap=2.8), {6: "5,000 2,800 0,300"})
    assert not T.sizes_not_printed({"body_length": {"nom": 5}}, {})                 # ecadlib's own land: nothing stated


def test_sizes_on_different_pages_are_not_one_drawing():
    spec = {"land": {"pad_length": 1.55, "pad_width": 0.6}}
    assert T.sizes_not_printed(spec, {4: "(1.55)", 9: "0.6 V"})
    assert T.sizes_not_printed({"land": {"pad_length": 2.0, "pad_width": 1.0}}, {4: "pin 2, note 1"})
