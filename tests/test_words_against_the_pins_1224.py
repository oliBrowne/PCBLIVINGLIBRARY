"""A sheet that numbers its pins in a table or a drawing, and whose words on any page say something else (stress test of 2026-12-24: 66
ways to write 'gate and source are swapped', all of them released): no route takes the pins then. What stands beside the numbers of a
right sheet is no such word: the rows of its own table, the letters of its drawing, the orders a maker prints for a case.
Plain functions: python3 -m tests.run_all test_words_against_the_pins_1224"""
from ecadlib import pin_drawing as PD, pin_sources as PS
from tests.test_letters_on_the_outline_1224 import FITS, HEAD, SAYS, pdf
from tests.test_review1123_pin_checks import Run, state

GSD, PART = {"1": "G", "2": "S", "3": "D"}, "XYZ3415U-7"


def lines(*rows, at=660):
    return [(cell, 60 + 120 * k, at - 14 * i) for i, row in enumerate(rows) for k, cell in enumerate(row)]


TABLE = lines(("Pin", "Name"), ("1", "Gate"), ("2", "Source"), ("3", "Drain"))
# what onsemi prints with the SOT-23 case: every order anybody ordered it with
CASE = lines(("SOT-23 (TO-236)",), ("CASE 318",), ("STYLE 6:", "STYLE 7:", "STYLE 21:"), ("PIN 1. BASE", "PIN 1. EMITTER", "PIN 1. GATE"),
             ("2. EMITTER", "2. BASE", "2. SOURCE"), ("3. COLLECTOR", "3. COLLECTOR", "3. DRAIN"))


def asked(text, part=PART, table=TABLE, same_page=False, more=()):
    """What the pin table beside `text` gives by both routes: (a plain transistor's order, the check of a library symbol)."""
    said = [(text, 60, 200)] if isinstance(text, str) else text
    data = pdf(HEAD + table + (said if same_page else []), *([] if same_page else [said]), *more)
    st = state("Package_TO_SOT_SMD:SOT-23")
    order = Run(data).pin_order(st, {}, {}, {"src_mpn": part}, part, "PMOS")
    v = PS.check_library(data, list(GSD.items()), part=part, package=("SOT-23",))
    return order, v["status"] == "agreed", f"{st['tried']} {v.get('why')}"


def test_words_on_any_page_win_over_a_pin_table():
    for text in SAYS:
        if text == "1 Source":                         # a number and a name side by side are in every table: not heard
            continue
        for same in (False, True):
            order, library, why = asked(text, same_page=same)
            assert (order, library) == (None, False), (text, same, why)
    for text in FITS:
        for same in (False, True):                     # (under the table: '3 Drain', and the next line begins 'Pin 1 = G')
            order, library, why = asked(text, same_page=same)
            assert (order, library) == ("GSD", True), (text, same, why)


def test_the_reason_quotes_the_words():
    _, _, why = asked("In this version gate and source are swapped.")
    assert why.count("the sheet's text says 'gate and source are swapped'") == 2, why


def test_the_variant_the_words_name():
    for text in ("XYZ3415UR-7: reverse pinout", "XYZ3415UR (reverse pinning)", "For XYZ3415UR-7 pins 1 and 2 are interchanged"):
        order, library, why = asked(text, part="XYZ3415UR-7")
        assert (order, library) == (None, False), (text, why)


def test_what_right_sheets_print_beside_their_numbers():
    """Read on 36 transistors' real sheets (onsemi, Nexperia, Toshiba, Diodes): none may be held for these."""
    for text in ("1 G gate 2 S source 3 D drain", "Drain Gate 3 1 2Source", "1.Gate 2.Source 3.Drain", "Drain mounting pad 1 cm2",
                 "mounted on a pad for the drain of 1 cm2", "device mounted on a drain pad 1 in2"):
        order, library, why = asked(text)
        assert (order, library) == ("GSD", True), (text, why)
    for page in (CASE, lines(("Pin Configuration",), ("S",), ("G",), ("D",)), lines(("Drain",), ("3",), ("1",), ("2",), ("Gate",), ("Source",))):
        order, library, why = asked(page)
        assert (order, library) == ("GSD", True), (page, why)


def test_one_style_alone_is_this_parts():
    order, library, why = asked("CASE 318 STYLE 10: PIN 1. DRAIN 2. SOURCE 3. GATE")
    assert (order, library) == (None, False), why


def test_a_chips_pins_are_asked_too():
    rows = lines(("Pin", "Name"), ("1", "VIN"), ("2", "GND"), ("3", "EN"), ("4", "SYNC"), ("5", "VOUT"))
    head = [("XY4131", 60, 750), ("Case: SOT23-5", 60, 700)]
    pins = [("1", "VIN"), ("2", "GND"), ("3", "EN"), ("4", "SYNC"), ("5", "VOUT")]
    for text, agrees in (("Typical characteristics", True), ("In the XY4131 pin 3 is EN.", True), ("In the XY4131 pin 3 is SYNC.", False),
                         ("XY4131-R: reversed pinout", True)):
        data = pdf(head + rows, [(text, 60, 200)])
        for check in (PS.check_library, PS.check_pdf):
            v = check(data, pins, part="XY4131", package=("SOT-23-5",))
            assert (v["status"] == "agreed") == agrees, (text, check.__name__, v)
    v = PS.check_library(pdf(head + rows, [("XY4131-R: reversed pinout", 60, 200)]), pins, part="XY4131-R", package=("SOT-23-5",))
    assert v["status"] != "agreed" and "reversed" in v["why"], v


def test_an_so8_transistor_and_a_diode_are_asked_too():
    from tests.test_review1123_pin_checks import SO8, SO8_ROW, pdf as page_of
    for part, more, want in (("XYF7400", "Electrical characteristics", "SSSGDDDD"), ("XYF7400", "In the XYF7400 pin 4 is SOURCE.", None),
                             ("XYF7400-R", "Electrical characteristics", "SSSGDDDD"), ("XYF7400-R", "XYF7400-R: reversed pinout", None)):
        st = state("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")
        data = page_of([[f"{part} N-channel MOSFET", "SO-8 package"] + SO8, [more]])
        assert Run(data).so8_order(st, {}, {}, dict(SO8_ROW, src_mpn=part), part, "NMOS") == want, (part, more, st["tried"])
    front = ["ZXD99-R switching diode", "SOT-23", "CASE 318", "STYLE 8"]
    table = ["SOT-23", "CASE 318", "STYLE 8:", "PIN 1. ANODE", "2. NO CONNECTION", "3. CATHODE"]
    for more, want in (("Typical curves", "ANK"), ("ZXD99-R: reversed pinout", None)):
        st = state("Package_TO_SOT_SMD:SOT-23")
        assert Run(page_of([front, table, [more]])).diode_order(st, {}, {}, {"src_mpn": "ZXD99-R"}, "ZXD99-R", "D") == want, (more, st["tried"])


def test_the_terminals_of_a_transistor():
    of = lambda *names: PD._terminals({str(k): n for k, n in enumerate(names, 1)})
    assert of("G", "S", "D") == of("Gate", "SOURCE", "drain") == of("G", "S", "D", "D") == "GSD" and of("Base", "C", "Emitter") == "BCE"
    assert not of("S", "S", "S", "G") and not of("A", "K", "NC") and not of("GND", "S", "D") and not of("G", "S") and not of("G", "G", "D")
