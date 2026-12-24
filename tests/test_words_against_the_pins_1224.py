"""A sheet that numbers its pins in a table or a drawing, and whose words on any page say something else (stress test of 2026-12-24: 66
ways to write 'gate and source are swapped', all of them released): no route takes the pins then. What stands beside the numbers of a
right sheet is no such word: the rows of its own table, the letters of its drawing, the orders a maker prints for a case.
Plain functions: python3 -m tests.run_all test_words_against_the_pins_1224"""
import itertools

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


def test_a_whole_list_however_it_is_written():
    """Three numbers and three names in turn are a list of pins, whatever stands between them, and so are a row of three numbers and a
    row of three names (61 further ways to write one and the stress test's, 12 of them unheard by the patterns of the first version)."""
    wrong = ("1 S 2 G 3 D", "1S 2G 3D", "1.S 2.G 3.D", "S-1 G-2 D-3", "1 source, 2 gate, 3 drain", "pin configuration (1 S, 2 G, 3 D)", "P1 S P2 G P3 D",
             "No. 1 source No. 2 gate No. 3 drain", "Source 1; gate 2; drain 3", "Source 1.Gate 2.Drain 3.", "1 S source 2 G gate 3 D drain", "S1 G2 D3",
             "Pin No. 1 2 3 Symbol S G D", "Function Source Gate Drain Pin 1 2 3", "1 2 3 S G D", "1 2 3 Source Gate Drain", "S G D 1 2 3",
             "Source Gate Drain 1 2 3", "3 2 1 D G S", "1 S 2 G 3 D 1 G 2 S 3 D", "1 G 2 S 3 D 1 S 2 G 3 D")
    right = ("1 G 2 S 3 D", "1G 2S 3D", "1.G 2.S 3.D", "G-1 S-2 D-3", "1 gate, 2 source, 3 drain", "3 D 1 G 2 S", "D 3 G 1 S 2", "1 G gate 2 S source 3 D drain",
             "G1 S2 D3", "Pin No. 1 2 3 Symbol G S D", "1 2 3 G S D", "Gate Source Drain 1 2 3", "3 2 1 D S G", "1 G 2 S 3 D 1 G 2 S 3 D",
             "S1 G1 D1 S2 G2 D2")                      # the names of a pair's terminals
    for text in wrong:
        assert PD.tied_otherwise([text], "GSD") and PD.tied_otherwise([text], "GSD", bare=False), text
        assert not PD.tied_otherwise([text], "SGD", bare=False) or text.count("3") > 1, text
        for same in (False, True):
            order, library, why = asked(text, same_page=same)
            assert (order, library) == (None, False), (text, same, why)
    for text in right:
        order, library, why = asked(text)
        assert (order, library) == ("GSD", True), (text, why)
    for text in ("1 G gate\n2 S source\n3 D drain 1", "1. Gate 2. Source 3. Drain 1", "1. Gate\n2. Source\n3. Drain\n1"):      # (Nexperia's, and the
        assert not PD.tied_otherwise([text], "GSD", bare=False), text                                               # drawing's '1' behind it)
        for order in ("DGS", "GDS", "SGD", "SDG", "DSG"):
            assert PD.tied_otherwise([text], order, bare=False) and PD.tied_otherwise([text], order), (text, order)
    apart = lines(("1", "2", "3"), ("D",), ("G",), ("S",))          # the numbers under an outline and the letters down a circuit symbol
    assert asked(apart)[:2] == ("GSD", True) and asked(lines(("1", "2", "3"), ("S", "G", "D")))[:2] == (None, False)


def test_every_way_to_write_a_list():
    """A number and its name joined by whatever print joins them, parted from the next pair by whatever parts them, in all six orders, with
    the words of a datasheet before and behind: only the pin table's own order passes."""
    marks = {"number": ("", " ", ".", ". ", ": ", " = ", "-", " - ", ") ", " is ", "/"), "name": ("", " ", ": ", " = ", "-", " - ", " pin ", " is pin ", "/")}
    whole = {"G": "Gate", "S": "Source", "D": "Drain"}
    for order, first in itertools.product(map("".join, itertools.permutations("GSD")), marks):
        for mark, parted, words in itertools.product(marks[first], (" ", ", ", "; ", "\n", ". ", " / ", " | ", " and "), (False, True)):
            names = [whole[x] if words else x for x in order]
            body = parted.join(k + mark + x if first == "number" else x + mark + k for k, x in zip("123", names))
            for before, behind in (("", ""), ("Pins: ", ". Drain current 2 A"), ("SOT-23 ", " 1"), ("(", " 2.5 V)"), ("Pin configuration ", "\n1 2\n3")):
                text = before + body + behind
                assert bool(PD.denied([text], PART, GSD)) == (order != "GSD"), text


def test_a_list_that_runs_on():
    """The word behind a list (or before it) may complete another reading of it (the review of 2026-12-24: 'Drain 1, Gate 2, Source 3. Drain
    current' was let go as '1 G, 2 S, 3 D')."""
    for text in ("Pin connections: Drain 1, Gate 2, Source 3. Drain current 2 A", "Drain 1, Gate 2, Source 3, Drain current", "Drain 1. Gate 2. Source 3. Drain current",
                 "Pins D 1 G 2 S 3 Drain-source voltage", "Drain 1 Gate 2 Source 3. Drain is on the tab", "Drain: 1 Gate: 2 Source: 3 Drain", "Logic level gate 1-source 2-drain 3-gate",
                 "Logic level gate 1 source 2 drain 3 gate", "Fig. 3 D1 G2 S3 D",
                 "1 S 2 D 3 G 1 S 2 D 3 G", "1 G 2 S 3 D 1 S 2 G 3 D", "1 S 2 G 3 D 1 G 2 S 3 D", "G S D 1 2 3 S G D",
                 "1 2 3 S G D\nD\nG\nS",
                 "D1 G2 S3 D", "D 1 G 2 S 3 D", "G 1 S 2 D 3 G"):           # both ways of reading are as good: a doubt
        assert PD.denied([text], PART, GSD) and PD.tied_otherwise([text], "GSD"), text
    for text in ("Gate 1, Source 2, Drain 3. Gate threshold voltage", "Gate 1 Source 2 Drain 3 Gate threshold voltage", "Gate: 1 Source: 2 Drain: 3 Gate", "1 G 2 S 3 D 1",
                 "Drain\n1 G 2 S 3 D", "Drain\n1. Gate 2. Source 3. Drain", "3 D 1 G 2 S", "1-G 2-S 3-D 1",
                 "1 G 2 S 3 D 1 G 2 S 3 D", "G 1 S 2 D 3 G 1 S 2 D 3", "1 2 3 G S D 1 2 3"):
        assert not PD.denied([text], PART, GSD) and not PD.tied_otherwise([text], "GSD", bare=False), text


def test_numbers_and_names_as_makers_in_asia_print_them():
    """Circled and full-width numbers, and the terminals' Chinese and Japanese names (no font of a made-up page has them)."""
    for text in ("\u2460Source \u2461Gate \u2462Drain", "\u2776 S \u2777 G \u2778 D", "\uff11\uff1a\uff33 \uff12\uff1a\uff27 \uff13\uff1a\uff24",
                 "1.\u6e90\u6781 2.\u6805\u6781 3.\u6f0f\u6781", "\u7ba1\u811a1\uff1a\u6e90\u6781", "1\u3001\u6e90\u6975 2\u3001\u9598\u6975 3\u3001\u6c72\u6975",
                 "\u5f15\u811a 1 \u4e3a\u6e90\u6781", "\u6805\u6781\u548c\u6e90\u6781\u4e92\u6362", "1:\u30bd\u30fc\u30b9 2:\u30b2\u30fc\u30c8 3:\u30c9\u30ec\u30a4\u30f3"):
        assert PD.denied([text], PART, GSD) and PD.tied_otherwise([text], "GSD"), text
    for text in ("\u2460Gate \u2461Source \u2462Drain", "1.\u6805\u6781 2.\u6e90\u6781 3.\u6f0f\u6781", "\u7ba1\u811a1\uff1a\u6805\u6781", "\u6805\u6781\u7535\u538b 2 V",
                 "\u6f0f\u6e90\u7535\u538b\u3000\uff13\uff10 V"):
        assert not PD.denied([text], PART, GSD) and not PD.tied_otherwise([text], "GSD"), text
    bec = {"1": "B", "2": "E", "3": "C"}
    assert PD.denied(["1.\u53d1\u5c04\u6781 2.\u57fa\u6781 3.\u96c6\u7535\u6781"], "XYT3904", bec) and not PD.denied(["1.\u57fa\u6781 2.\u53d1\u5c04\u6781 3.\u96c6\u7535\u6781"], "XYT3904", bec)


def test_more_words_about_the_order():
    """From the review and the stress test of the first version."""
    for text in ("Pin 1 in this package is the source", "Pin 1 in SOT-23: Source", "Lead 1 in Fig. 2 is the source", "SOT-23: S G D", "SOT-23: SGD",
                 "Pinout differs from the table above", "The pin order is different", "Gate = middle lead", "Gate: centre lead"):
        assert PD.tied_otherwise([text], "GSD"), text
        for same in (False, True):
            order, library, why = asked(text, same_page=same)
            assert (order, library) == (None, False), (text, same, why)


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
                 "mounted on a pad for the drain of 1 cm2", "device mounted on a drain pad 1 in2", "SOT-23: G S D",
                 # rare, from the stress test: a duty cycle, a circuit's name, words about leads that are not their order
                 "Duty cycle D = 1", "for use in a current mirror", "alternate lead finish available", "parts with different lead lengths",
                 "The gate is driven with inverted signal", "Connect the gate to pin 2 of U1", "different hFE groups per pin code",
                 "tape rotated 180, pin 1 at the sprocket holes"):
        order, library, why = asked(text)
        assert (order, library) == ("GSD", True), (text, why)
    order, library, why = asked("D = 1, G = 2, S = 3")
    assert (order, library) == (None, False), why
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
