"""A chip with an exposed pad in the middle of its pinout drawing (LT3652IDD, LTC4060EDHC, LT8610: held 2026-12-22 with
a correct symbol, as most Linear Technology sheets print it). The pad lies on no side of the outline, the reading has to
give it one, and its number then broke the order the leads run in. The leads are checked as before; the pad's net has to
be printed in the maker's sentence beside the drawing.
Plain functions: python3 -m tests.run_all test_pinout_pad_in_the_middle_1222"""
from ecadlib import pin_drawing as PD
from tests.test_pinout_page_choice_1222 import NAMES, drawn, pdf, plain

PAD = "EXPOSED PAD (PIN 9) IS GND, MUST BE SOLDERED TO PCB"
MSOP = ["MSOP-8-1EP_3x3mm_P0.65mm_EP1.68x1.88mm"]


def read(names, pad=("9", "GND"), notes="", swap=None):
    half = len(names) // 2
    terms = [{"number": str(i + 1), "label": n, "side": "left" if i < half else "right",
              "position": i + 1 if i < half else len(names) - i} for i, n in enumerate(names)]
    if swap:
        terms[swap[0]]["number"], terms[swap[1]]["number"] = terms[swap[1]]["number"], terms[swap[0]]["number"]
    if pad:
        terms.append({"number": pad[0], "label": pad[1], "side": "bottom", "position": 1})
    return {"found": True, "title": "MSE PACKAGE", "view": "top", "printed": True, "terminals": terms, "connections": {},
            "notes": notes, "instructions": []}


def judge(rd, names, pad="GND", said=PAD, more=(), page=NAMES):
    page = drawn(page, title="TOP VIEW") + [("9", 340, 580), ("GND", 340, 570), (said, 280, 520)] + list(more)
    return PD.judge(rd, [(str(i + 1), n) for i, n in enumerate(names)] + [("9", pad)], "other", MSOP,
                    pdf([page, plain("Notes")]), [1])


def test_a_numbered_pad_is_no_lead_of_the_ring():
    v = judge(read(NAMES), NAMES)
    assert v["status"] == "agreed", v
    assert judge(read(NAMES, ("9", "")), NAMES)["status"] == "agreed"          # only its number is printed (LTC4060)


def test_the_leads_must_still_run_round():
    assert judge(read(NAMES, swap=(1, 2)), NAMES)["status"] == "unchecked"
    mirrored = dict(read(NAMES), view="bottom")
    assert judge(mirrored, NAMES)["status"] == "unchecked"


def test_two_wrong_reads_of_a_lead_are_caught_by_the_page():
    wrong = [NAMES[0], NAMES[2], NAMES[1]] + NAMES[3:]
    assert judge(read(wrong), wrong)["status"] == "unchecked"


def test_the_pads_net_has_to_be_the_one_printed():
    assert judge(read(NAMES, ("9", "")), NAMES, pad="SGND")["status"] == "disagreed"
    assert judge(read(NAMES, ("9", "SW")), NAMES)["status"] == "disagreed"
    for said in ("EXPOSED PAD (PIN 9) IS VIN, MUST BE SOLDERED TO PCB", "EXPOSED PAD (PIN 9) IS SW"):
        assert judge(read(NAMES, ("9", "")), NAMES, said=said)["status"] == "disagreed", said
    for said in ("EXPOSED PAD (PIN 9) IS NOT CONNECTED", "EXPOSED PAD (PIN 9) IS GND OR V-", "EXPOSED PAD (PIN 13) IS GND",
                 "EXPOSED PAD (PIN 9) MUST BE SOLDERED TO PCB", "EXPOSED PAD (PIN 9) IS INTERNALLY CONNECTED TO SW"):
        assert PD.pad_stated({1: said}, [1], "9") is None, said
    for after in ("OR SW, SEE TEXT", "ON THE XY1235 AND SW ON THE XY1234", "LT1234-2: EXPOSED PAD IS SW (PIN 9)"):
        assert PD.pad_stated({1: "EXPOSED PAD (PIN 9) IS GND\n" + after}, [1], "9") is None, after
    both = {1: PAD + "\n" + "EXPOSED PAD (PIN 9) IS SW, MUST BE SOLDERED TO PCB"}
    assert PD.pad_stated(both, [1], "9") is None and PD.pad_stated({1: PAD}, [1], "9") == "GND"


def test_a_pad_with_a_name_and_no_number():
    said = "EPAD. Connect the EPAD to GND."
    page = [(said, 60, 500)]
    rd = dict(read(NAMES, ("", "GND/EPAD"), notes="The exposed pad has no number."), printed=False)
    plain_page = lambda pad: PD.judge(rd, [(str(i + 1), n) for i, n in enumerate(NAMES)] + [("9", pad)], "other", MSOP,
                                      pdf([drawn(NAMES, title="TOP VIEW") + page, plain("Notes")]), [1])
    assert plain_page("GND")["status"] == "agreed", plain_page("GND")
    assert "a pad in its middle named GND/EPAD" in plain_page("VSS")["why"]


def test_no_pad_is_made_up():
    rd = read(NAMES)
    assert PD.centre_pad(rd, MSOP) is rd["terminals"][-1]
    assert PD.centre_pad(rd, ["SOIC-8"]) is None                               # nothing says there is a pad
    odd = read(NAMES[:7], ("8", "GND"))                                       # an odd number of leads
    assert PD.centre_pad(odd, MSOP) is None
    two = read(NAMES, ("", "GND"))
    two["terminals"][3]["number"] = ""
    assert PD.centre_pad(two, MSOP) is None and PD.numbers(dict(two, printed=False), MSOP)[0] is None


def test_the_ratings_beside_the_drawing_are_no_second_drawing():
    """'VIN, EN/UV, PG ........ 42V' beside the pinout: names on a dotted leader's row label no pin."""
    dots = lambda names, y: [(names + " " + "." * 40 + " 42V", 40, y)]
    rows = dots("VIN, EN", 700) + dots("SYNC, FB", 688) + dots("COMP", 676) + [("BOOT,", 40, 664)] + dots("SWOUT", 652)
    v = judge(read(NAMES), NAMES, more=rows)
    assert v["status"] == "agreed", v
    bare = [(n, 60 + 60 * i, 700) for i, n in enumerate(NAMES)]                # the same names on no leader's row still object
    assert "no pin number is printed" in judge(read(NAMES), NAMES, more=bare)["why"]


def test_another_word_on_that_pin_holds_the_pad():
    """PR review of #480, 2026-12-22: the sentence was believed whatever else the page said of the pad."""
    for more in ("SW (Pin 9): Switch node", "EXPOSED PAD, PIN 9: SW", "PAD (PIN 9) OF XY1234 IS SW", "Exposed Pad (Pin 9): SW node."):
        assert judge(read(NAMES, ("9", "GND")), NAMES, more=[(more, 60, 500)])["status"] != "agreed", more
    for said in ("DD8 PACKAGE: EXPOSED PAD (PIN 9) IS GND", "XY1235 EXPOSED PAD (PIN 9) IS GND"):
        assert judge(read(NAMES, ("9", "GND")), NAMES, said=said)["status"] != "agreed", said


def test_only_ratings_ride_on_a_leader():
    """A list that gives the pins themselves over a dotted leader contradicts the drawing (own attacks, 2026-12-22)."""
    wrong = ["EN", "VIN"] + NAMES[2:]
    for row in ("{n} " + "." * 90 + " {i}", "{n} (Pin {i}) " + "." * 40 + " 42V", "{n} ({i}) " + "." * 40 + " 42V",
                "{i} {n} " + "." * 40 + " 42V"):
        rows = [(row.format(n=n, i=i + 1), 40, 700 - 13 * i) for i, n in enumerate(NAMES)]
        v = judge(read(wrong), wrong, page=wrong, more=rows)
        assert v["status"] != "agreed", (row, v)


def test_a_pad_with_no_sentence_or_no_pin_is_not_confirmed():
    bare = judge(read(NAMES), NAMES, said="")
    assert bare["status"] == "unchecked" and "no sentence beside it" in bare["why"], bare


def test_a_name_that_begins_another_pins_name():
    """VIN and VIN_REG: a copy of VIN is pin 1's alone, and '_REG' set after a subscript's space is no word of its own."""
    names = ["VIN", "VIN_REG", "SYNC", "GND", "FB", "COMP", "BOOT", "SWOUT"]
    v = judge(read(names), names, page=names)
    assert v["status"] == "agreed", v
    cut = [(t, x, y) for t, x, y in drawn(names, title="TOP VIEW") if t != "VIN_REG"]
    y = next(y for t, x, y in cut if t == "2")
    data = pdf([cut + [("VIN", 255, y), ("_REG", 268.0, y)], plain("Notes")])
    assert "VIN_REG" in [w[0] for w in PD.page_words(data, 1)]
    swapped = ["VIN_REG", "VIN"] + names[2:]
    assert judge(read(swapped), swapped, page=names)["status"] == "unchecked"


def test_a_dotted_list_that_numbers_the_pins_is_no_ratings_table():
    """Review of #480, second round: any row but 'names .... value' may be a list of pins, however it is written."""
    wrong = ["EN", "VIN"] + NAMES[2:]
    dots = "." * 40
    for row in ("{n} {i} " + dots + " 42V", "{n}({i}) " + dots + " 42V", "{n} (P{i}) " + dots + " 42V",
                "{n}, Terminal {i} " + dots + " 42V", "{n} " + dots + " {i} 42V", "{n} " + dots + " Pin {i}, 42V"):
        rows = [(row.format(n=x, i=i + 1), 40, 700 - 13 * i) for i, x in enumerate(NAMES)]
        assert judge(read(wrong), wrong, page=wrong, more=rows)["status"] != "agreed", row
    for value in ("42V", "-0.3V to 42V", "4.5V", "VIN + 0.5V, 40V"):        # ratings, as Linear Technology prints them
        assert judge(read(NAMES), NAMES, more=[("VIN, EN " + dots + " " + value, 40, 700)])["status"] == "agreed", value
