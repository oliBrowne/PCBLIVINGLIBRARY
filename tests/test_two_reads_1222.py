"""Two whole reads by different models (ecadlib.two_reads): when they count as proof, and when they only share a guess."""
from ecadlib import two_reads as T


def land(pads, box=(-3, -3, 3, 3)):
    out = ['(footprint "X" (layer "F.Cu")']
    for n, x, y, w, h, d in pads:
        kind = "thru_hole" if d else "smd"
        out.append(f'(pad "{n}" {kind} rect (at {x} {y}) (size {w} {h})' + (f" (drill {d})" if d else "")
                   + (' (layers "*.Cu" "*.Mask"))' if d else ' (layers "F.Cu" "F.Paste" "F.Mask"))'))
    x0, y0, x1, y1 = box
    out.append(f'(fp_rect (start {x0} {y0}) (end {x1} {y1}) (layer "F.CrtYd") (stroke (width 0.05) (type solid)))')
    return "\n".join(out) + ")"


SOT = [("1", -1.1, 0.95, 1.0, 0.6, 0), ("2", -1.1, -0.95, 1.0, 0.6, 0), ("3", 1.1, 0, 1.0, 0.6, 0)]
GSD = [("1", "G"), ("2", "S"), ("3", "D")]
ROW = [(str(i + 1), 2.0 * i, 0, 1.2, 1.7, 0.8) for i in range(4)]


def read(model="a", pads=SOT, pins=GSD, notes=(), box=(-3, -3, 3, 3)):
    return {"model": model, "land": land(pads, box), "pins": pins, "notes": list(notes), "sizes": None}


def status(a, b):
    return T.judge(a, b)["status"]


def test_two_models_that_built_the_same_agree():
    v = T.judge(read("a"), read("b"))
    assert v["status"] == "agreed" and "3 pins" in v["why"][0], v


def test_one_model_twice_is_no_proof():
    assert status(read("a"), read("a")) == "unchecked"
    assert status(read("a"), read("")) == "unchecked"


def test_a_read_with_no_land_or_no_pins_agrees_with_nothing():
    assert status(read("a", pins=[]), read("b", pins=[])) == "unchecked"
    assert status(dict(read("a"), land=None), read("b")) == "unchecked"


def test_a_pad_a_hole_a_name_or_a_mark_that_differs_disagrees():
    moved = [SOT[0], SOT[1], ("3", 1.4, 0, 1.0, 0.6, 0)]
    assert status(read("a"), read("b", pads=moved)) == "disagreed"
    swapped = [("1", "S"), ("2", "G"), ("3", "D")]
    assert status(read("a"), read("b", pins=swapped)) == "disagreed"
    low = [("1", "~{EN}"), ("2", "S"), ("3", "D")]
    plain = [("1", "EN"), ("2", "S"), ("3", "D")]
    assert status(read("a", pins=low), read("b", pins=plain)) == "disagreed"
    hole = [(n, x, y, w, h, 1.1) for n, x, y, w, h, _ in ROW]
    names = [(str(i), f"A{i}") for i in range(1, 5)]
    assert status(read("a", ROW, names), read("b", hole, names)) == "disagreed"


def test_a_body_on_the_other_side_of_the_pins_disagrees():          # S10B-PH-K: every pad right, the shell not
    names = [(str(i), f"A{i}") for i in range(1, 5)]
    a, b = read("a", ROW, names, box=(-2, -2, 8, 7)), read("b", ROW, names, box=(-2, -7, 8, 2))
    v = T.judge(a, b)
    assert v["status"] == "disagreed" and "outline" in v["why"][0], v
    assert status(a, read("b", ROW, names, box=(-2.1, -2, 8, 7.2))) == "agreed"


def test_a_land_drawn_turned_is_the_same_part():
    turned = [(n, -y, x, h, w, d) for n, x, y, w, h, d in SOT]
    assert status(read("a", box=(-2, -3, 2, 1)), read("b", pads=turned, box=(-1, -2, 3, 2))) == "agreed"
    assert status(read("a", box=(-2, -3, 2, 1)), read("b", pads=turned, box=(-3, -2, 1, 2))) == "disagreed"


def test_a_shared_guess_is_no_proof():
    num = [(str(i), str(i)) for i in range(1, 5)]
    for note in ("No pin numbering is printed; odd/even numbering assigned by convention.",
                 "Pin numbers are not printed; 1 is the left pin in the drilling diagram.",
                 "The datasheet prints no pin numbers."):
        assert status(read("a", ROW, num, [note]), read("b", ROW, num)) == "unchecked", note
        assert status(read("a", ROW, num), read("b", ROW, num, [note])) == "unchecked", note
    for note in ("Pads are not numbered and polarity is not printed.", "Pad layout numbers no pins; pin 1 placed on the left."):
        assert status(read("a", notes=[note]), read("b")) == "unchecked", note


def test_numbers_the_page_leaves_out_do_no_harm_where_names_or_equal_ends_say_which_is_which():
    note = "Pin numbers are not printed; numbered 1=G, 2=S, 3=D by position in the top view."
    assert status(read("a", notes=[note]), read("b", notes=[note])) == "agreed"
    two, ends = ROW[:2], [("1", "1"), ("2", "2")]
    assert status(read("a", two, ends, ["No pin numbers printed (non-polarised)."]), read("b", two, ends)) == "agreed"
    assert status(read("a", two, ends, ["No pin numbers printed."]), read("b", two, ends)) == "unchecked"


def test_a_bar_the_notes_name_and_the_pins_lost():                  # MCP4131: both models noted it, neither listed it
    pins = [("1", "CS"), ("2", "SCK"), ("3", "SDI/SDO")]
    n = "Pin 1 is printed CS with an overbar (active-low chip select)."
    assert T.bars_in_notes(pins, [n]) == {"1": "~{CS}"}
    assert status(read("a", pins=pins, notes=[n]), read("b", pins=pins)) == "unchecked"
    assert T.bars_in_notes([("4", "MCLR/VPP/RA3")], ["MCLR is printed with an overbar."]) == {"4": "~{MCLR}/VPP/RA3"}
    assert T.bars_in_notes([("1", "~{CS}")], [n]) == {} and T.bars_in_notes([("1", "CS#")], [n]) == {}
    assert T.bars_in_notes(pins, ["CS is active low."]) == {}
    # G and its barred twin (AM26LS31CN); an enable the note says is active high after all (TPS2051B)
    assert T.bars_in_notes([("4", "G"), ("12", "~{G}")], ["Pin 12 is G with an overbar."]) == {}
    assert T.bars_in_notes([("4", "EN")], ["EN is drawn with an overbar; the note says all enables are active high."]) == {}


# ---------------------------------------------------------------- review 2026-12-22
def test_names_crosscheck_leaves_open_are_compared():
    two = ROW[:2]
    assert status(read("a", two, [("1", "+"), ("2", "-")]), read("b", two, [("1", "-"), ("2", "+")])) == "disagreed"
    a, b = [("1", "+"), ("2", "~"), ("3", "~"), ("4", "-")], [("1", "~"), ("2", "+"), ("3", "-"), ("4", "~")]
    assert status(read("a", ROW, a), read("b", ROW, b)) == "disagreed"
    assert status(read("a", ROW, a), read("b", ROW, a)) == "agreed"
    for other in ([("1", "1"), ("2", "2"), ("3", "3")], [("1", ""), ("2", ""), ("3", "")]):
        assert status(read("a"), read("b", pins=other)) == "disagreed"     # a name only one read gives
    assert T.same_names([("1", "EN")], [("1", "NEN")]) and not T.same_names([("1", "EN")], [("1", "EN")])


def test_one_model_under_two_names_is_one_model():
    for other in ("claude-opus-5-5-20261001", "openrouter:anthropic/claude-opus-5.5", "claude:claude-opus-5-5",
                  "us.anthropic.claude-opus-5-5-v1:0", "claude-opus-5-5@20261001", "Claude-Opus-5-5", "claude-opus-5-5-latest"):
        assert status(read("claude-opus-5-5"), read(other)) == "unchecked", other
    assert status(read("claude-opus-5-5"), read("claude-sonnet-5-6")) == "agreed"
    assert status(read("claude-opus-5-5"), read("claude-opus-5-6")) == "agreed"
    assert T.model_id("gpt-5-2026-01-01") == T.model_id("openai:gpt-5") != T.model_id("gpt-5-mini")


def test_a_hole_or_a_pad_a_little_off_is_another_reading():
    names = [(str(i), f"A{i}") for i in range(1, 5)]
    for i, d in ((5, 0.2), (3, 0.14), (2, 0.2)):
        other = [tuple(v + d if k == i and (i != 2 or r[0] == "1") else v for k, v in enumerate(r)) for r in ROW]
        assert status(read("a", ROW, names), read("b", other, names)) == "disagreed", i


def test_guesses_in_other_words():
    num, two = [(str(i), str(i)) for i in range(1, 5)], ROW[:2]
    for note in ("Pin numbers aren't printed; numbered left to right.", "The drawing doesn't number the pins.",
                 "Pin numbering is not specified; standard left-to-right used.", "Pins are unnumbered in the drawing.",
                 "I assumed pin 1 is at the left.", "Pin 1 location is not indicated; assigned to the left end.",
                 "Pin 1 position assumed at the left; the header is not keyed or polarized.", "Pin 1 is arbitrary."):
        assert status(read("a", ROW, num, [note]), read("b", ROW, num)) == "unchecked", note
    for note in ("Cathode end is not marked in the drawing; cathode assumed at pin 1.", "Polarity isn't marked; + taken as pin 1.",
                 "Pin 1 assumed to be the positive terminal. The case itself is not polarized."):
        assert status(read("a", two, [("1", "K"), ("2", "A")], [note]), read("b", two, [("1", "K"), ("2", "A")])) == "unchecked", note
    for name in ("P{}", "Contact {}", "Circuit {}"):                   # a number under a word is no name
        pins = [(str(i), name.format(i)) for i in range(1, 5)]
        assert status(read("a", ROW, pins, ["No pin numbers are printed."]), read("b", ROW, pins)) == "unchecked", name


def test_another_thing_the_read_chose_is_a_guess_whatever_the_names():
    for note in ("Pin names are not printed; the usual pinout was assumed.", "Top or bottom view is not stated; top assumed.",
                 "Pitch is not dimensioned; 0.95 mm assumed.", "The pad size was chosen from the lead width.",
                 "Hole size inferred from the lead."):
        assert status(read("a", notes=[note]), read("b", notes=[note])) == "unchecked", note


def test_the_same_words_in_another_order_are_not_the_same_name():
    for x, y in (("A (B)", "B (A)"), ("EN", "EN*"), ("CLK", "C\u0304LK")):
        pins = lambda s: [("1", s), ("2", "S"), ("3", "D")]
        assert status(read("a", pins=pins(x)), read("b", pins=pins(y))) == "disagreed", x


def test_names_excuse_unprinted_numbers_only_when_the_whole_part_is_the_reads():
    note = "Pin numbers are not printed; numbered 1=G, 2=S, 3=D by position in the top view."
    a, b = read("a", notes=[note]), read("b", notes=[note])
    assert T.judge(a, b)["status"] == "agreed" and T.judge(a, b, strict=True)["status"] == "unchecked"


def test_bars_in_other_words():
    pins = [("1", "CS"), ("2", "SCK"), ("3", "EN"), ("4", "RESET")]
    for note, want in (("CS is printed with an overscore.", {"1"}), ("Pin 1 is printed with an overbar.", {"1"}),
                       ("CS has a line above it.", {"1"}), ("CS has an overbar; EN is active high.", {"1"}),
                       ("Names of pins 1 and 4 carry overbars in the figure.", {"1", "4"})):
        assert set(T.bars_in_notes(pins, [note])) == want, note


def test_a_read_that_doubts_itself_proves_nothing():
    for k, v in (("hold", "held: pads overlap"), ("unresolved", ["pitch"]), ("unsure", ["instruction-like text"])):
        assert T.judge(read("a"), dict(read("b"), **{k: v}))["status"] == "unchecked", k
