"""A pin table's row that prints one name twice, with an active-low bar and without ('9  EN or EN', the second one barred:
STM6601, whose ordering table says which part has which), proves neither level for this part."""
from ecadlib import pin_text as PT

TEXT = "Table 2. Pin descriptions\nPin Name Description\n" + "\n".join(
    ("1 VCC Supply voltage", "2 SR Smart reset input", "3 VREF Reference output", "4 EN or EN Enable output",
     "5 CSRD Delay capacitor", "6 GND Ground"))
PINS = [("1", "VCC"), ("2", "SR"), ("3", "VREF"), ("4", "EN"), ("5", "CSRD"), ("6", "GND")]


def bars(row4):
    """bar_rows' lines: [(x, word, barred)] of each row."""
    rows = [[(50, "1", 0), (90, "VCC", 0)], [(50, "2", 0), (90, "SR", 0)], [(50, "3", 0), (90, "VREF", 0)], row4,
            [(50, "5", 0), (90, "CSRD", 0)], [(50, "6", 0), (90, "GND", 0)]]
    return lambda pages: {1: [[(x, w, bool(b)) for x, w, b in r] for r in rows]}


def verdict(row4, pins=PINS):
    return PT.check({1: TEXT}, pins, bars=bars(row4))


def test_a_row_with_the_name_both_barred_and_plain_settles_neither():
    for other in ("EN", "(EN)"):
        row = [(50, "4", 0), (90, "EN", 0), (105, "or", 0), (120, other, 1)]
        for name in ("EN", "~{EN}"):
            v = verdict(row, [(n, name if n == "4" else s) for n, s in PINS])
            assert v["status"] == "unchecked" and v["doubt"] and "one row both with" in v["why"], (other, name, v)
    assert verdict([(50, "4", 0), (90, "EN", 0), (105, "or", 0), (120, "/EN", 0)])["status"] == "unchecked"
    assert verdict([(50, "4", 0), (90, "EN", 0), (105, "or", 0), (120, "EN", 0)])["status"] == "unchecked"        # the bar may be a picture


def test_a_plain_row_or_the_word_further_on_is_as_before():
    assert verdict([(50, "4", 0), (90, "EN", 0), (150, "Enable", 0)])["status"] == "agreed"
    # another signal's bar in the description, or the name again far into it, says nothing of this pin's name
    assert verdict([(50, "4", 0), (90, "EN", 0), (150, "gates", 0), (170, "RST", 1)])["status"] == "agreed"
    # Q and its complement are two pins of the part, not two versions of one
    pins = [("1", "Q"), ("2", "~{Q}"), ("3", "GND")]
    text = {1: "Pin Name Function\n1 Q Output\n2 Q Output\n3 GND Ground"}
    rows = {1: [[(50, "1", False), (90, "Q", False), (100, "Q", True), (120, "2", False)], [(50, "3", False), (90, "GND", False)]]}
    assert "one row both" not in str(PT.check(text, pins, bars=lambda pages: rows).get("why"))
