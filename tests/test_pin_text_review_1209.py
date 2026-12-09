"""pin_text after the independent review of the 'read fails' pin-table rules (2026-12-09).
Run:  python3 -m tests.test_pin_text_review_1209

The review made up pages on which the new rules of 2026-12-07 confirmed a pin list that was not the part's. Each
finding has its pages here, and they must stay held:
  2  a numbered legend ('1.Gate 2.Source 3.Drain') confirmed another package's order, an applications list, a note.
     No part of the 998-part replay was released through a legend, so legends are not read any more.
  3  a table's ball column whose balls are not rows A, B, C ... from A on (a WCSP's corner balls, a continuation
     page's rows D and E) was read as the pins' names. A cell that looks like a ball is a name only when its own row
     spells out the terminal it stands for ('A1 anode', 'E1 emitter').
  7  any 'a-b' first on a line became a run of pins ('1-4 Gbps', '10-20 mA'). A run is read only in a no-connect row.
  8  a no-connect row that orders its pins tied ('N.C. Must be connected to ground') read like an agreement.
"""
from ecadlib import pin_text as PT
from tests.test_pin_text_reading_1207 import BAS16, BCM847, BCM847_PINS, PUMH11, PUMH11_PINS, RTC, RTC_PINS, _all_held


def _status(text, pins, **k):
    return PT.check({1: text} if isinstance(text, str) else text, pins, **k)["status"]


# ---- 2: a numbered legend is not read ---------------------------------------------------------------------------------

GSD = [(1, "Gate"), (2, "Source"), (3, "Drain")]
LEGENDS = [
    # (what, page text or {page: text}, the pin list the legend would confirm)
    ("a legend beside a drawing", "SSM3K15AMFV\nDrain current DC ID 100 mA\n1.Gate\n2.Source\n3.Drain\nVESM\n", GSD),
    ("a legend with a colon", "VEML7700\n1: SCL\n2: V DD\n3: GND\n4: SDA\nFEATURES\n",
     [(1, "SCL"), (2, "VDD"), (3, "GND"), (4, "SDA")]),
    ("one line", "TO-92\n1. EMITTER 2. BASE 3. COLLECTOR\n", [(1, "E"), (2, "B"), (3, "C")]),
    # another package's legend in a family sheet: the SOT-23 part read in the TO-92 order
    ("another package's legend", "2N3904 / MMBT3904 NPN General Purpose Amplifier\n2N3904\nTO-92\n"
     "1. Emitter 2. Base 3. Collector\nMMBT3904\nSOT-23\nC\nB\nE\n", [(1, "E"), (2, "B"), (3, "C")]),
    ("a legend under a sibling's name", "BSS84 (P-channel)\n1. Gate 2. Source 3. Drain\nBSS138 (N-channel): see page 4\n", GSD),
    # a table of the page, or of the next page, gives the gate another pin
    ("a table with footnote marks contradicts", "1.Gate\n2.Source\n3.Drain\nPin Description\nGate (1) 2\nSource (1) 1\nDrain (1) 3\n", GSD),
    ("a table with a type column contradicts", "1.Gate\n2.Source\n3.Drain\nPin Description\nGate input 2\nSource power 1\nDrain power 3\n", GSD),
    ("the next page's table contradicts", {1: "1.Gate\n2.Source\n3.Drain\n", 2: "Pin Symbol Description\n1 S source\n2 G gate\n3 D drain\n"}, GSD),
    # numbered lists that are no pinout
    ("an applications list", "Typical Application\n1. Input capacitor\n2. Output capacitor\n3. Feedback resistor\n",
     [(1, "Input capacitor"), (2, "Output capacitor"), (3, "Feedback resistor")]),
    ("ordering notes", "Ordering Information\n1. Tape and reel\n2. Tube\n", [(1, "Tape and reel"), (2, "Tube")]),
    ("a test circuit's terminals", "Figure 5. Test circuit\n1: VIN\n2: GND\n3: VOUT\n", [(1, "VIN"), (2, "GND"), (3, "VOUT")]),
    ("a timing note", "Timing diagram\n1: SCL 2: SDA\n", [(1, "SCL"), (2, "SDA")]),
    ("notes", "Notes:\n1. VCC\n2. GND\n", [(1, "VCC"), (2, "GND")]),
    ("a table of contents", "1. Features\n2. Applications\n3. Description\n", [(1, "Features"), (2, "Applications"), (3, "Description")]),
    ("a connector's legend", "1: VBUS 2: D- 3: D+ 4: ID 5: GND\n", [(1, "VBUS"), (2, "D-"), (3, "D+"), (4, "ID"), (5, "GND")]),
    # an outline's list of styles, wherever 'STYLE n' stands
    ("a style list", "STYLE 21:\nPIN\n1. GATE\n2. SOURCE\n3. DRAIN\n", [(1, "G"), (2, "S"), (3, "D")]),
    ("a style list under NOTES", "STYLE 6:\nNOTES:\n1. BASE\n2. EMITTER\n3. COLLECTOR\n", [(1, "B"), (2, "E"), (3, "C")]),
    ("a style list under a caption", "Style 1\nMarking diagram\n1. Base\n2. Emitter\n3. Collector\n", [(1, "B"), (2, "E"), (3, "C")]),
]


def test_a_numbered_legend_confirms_nothing():
    for what, text, pins in LEGENDS:
        v = PT.check({1: text} if isinstance(text, str) else text, pins, pin_count=len(pins), blank=True)
        assert v["status"] != "agreed", (what, v)
    # a legend's lines are no rows at all
    for text in ("1.Gate\n2.Source\n3.Drain\n", "1: SCL\n2: V DD\n3: GND\n4: SDA\n", "1. EMITTER 2. BASE 3. COLLECTOR\n",
                 "1: VBUS 2: D- 3: D+ 4: ID 5: GND\n"):
        assert not PT._rows(text), (text, PT._rows(text))


def test_a_legend_gives_no_pin_order():
    # what a transistor's release rests on (librarian.pin_order): a legend settles no order, with or without a package
    one = {1: "2N3904\nNPN General Purpose Amplifier\nTO-92\n1. EMITTER 2. BASE 3. COLLECTOR\n"}
    assert PT.pin_orders(one, "BEC") == []
    for land in ("TO-92_Inline", "SOT-23"):
        doubts = []
        assert PT.pin_orders(one, "BEC", package=(land,), doubts=doubts) == []
    assert PT.pin_orders({1: "SSM3K15AMFV\n1.Gate\n2.Source\n3.Drain\nVESM\n"}, "GSD") == []


def test_a_table_beside_a_legend_is_still_read():
    # the legend's lines are no rows; the table's are
    page = "1.Gate\n2.Source\n3.Drain\nPin Symbol Description\n1 S source\n2 G gate\n3 D drain\n"
    assert all(c[1] in ("S", "G", "D") for c, _ in PT._rows(page)), PT._rows(page)
    assert _status(page, GSD, pin_count=3, blank=True) != "agreed"
    assert _status(page, [(1, "S"), (2, "G"), (3, "D")], pin_count=3, blank=True) == "agreed"
    assert not hasattr(PT, "_legends") and not hasattr(PT, "_legend_items")


# ---- 3: a ball column is never a column of names -----------------------------------------------------------------------

CORNERS = """Pin Functions
PIN
NO. BALL NAME I/O DESCRIPTION
1 A1 VIN I Input
2 A3 GND G Ground
3 C1 EN I Enable
4 C3 OUT O Output
"""
CONTINUED = "Pin Functions (continued)\nNO. BALL NAME\n13 D1 VDD\n14 D2 GND\n15 E1 SDA\n16 E2 SCL\n"


def _ball_named(text):
    """The read that took a 'NO. BALL ...' table's ball column for the pins' names."""
    return [(c[0], c[1]) for c, _ in PT._rows(text) if c[0].isdigit()]


def test_balls_that_are_not_rows_from_a_on_are_still_balls():
    # a WCSP's corner balls (rows A and C), a continuation page (rows D and E), one row of balls (a 1 x 4 strip)
    for text in (CORNERS, CONTINUED, "Pin Functions\nNO. BALL NAME\n1 A1 VIN\n2 A2 GND\n3 A3 EN\n4 A4 OUT\n",
                 "Pin Functions\nNO. BALL NAME\n1 K1 VIN\n2 K2 GND\n3 L1 EN\n4 L2 OUT\n"):
        balls = _ball_named(text)
        assert len(balls) == 4 and all(PT._CELL_NUM.match(b) for _, b in balls), balls
        assert _status(text, balls, pin_count=4, blank=True) != "agreed", text
        assert _status(text, balls, blank=True) != "agreed", text
        assert all(len(nums) == 2 for _, nums in PT._rows(text)), PT._rows(text)       # two number cells a row, as read
    right = [(1, "VIN"), (2, "GND"), (3, "EN"), (4, "OUT")]
    assert _status(CORNERS, right, pin_count=4, blank=True) == "agreed"
    assert _status(CONTINUED, [(13, "VDD"), (14, "GND"), (15, "SDA"), (16, "SCL")], blank=True) == "agreed"


def test_a_ball_table_with_no_name_column_or_lower_case_names_gives_no_names():
    # the ball and then the function in words: no word there is the terminal the 'symbol' would stand for
    words = "Pin Functions\nNO. BALL DESCRIPTION\n1 A1 input voltage\n2 A3 ground\n3 C1 enable input\n4 C3 output\n"
    assert _status(words, _ball_named(words), pin_count=4, blank=True) != "agreed"
    # names that begin with their ball's row letter, in capitals as names are printed
    caps = "Pin Functions\nNO. BALL NAME\n1 A1 AIN Analog input\n2 C1 CLK Clock\n3 D1 DGND Ground\n4 E1 EN Enable\n"
    assert _status(caps, _ball_named(caps), pin_count=4, blank=True) != "agreed"
    # words that do begin with the row letter, but the balls are a grid's rows from A on: balls
    grid = "Pin Functions\nNO. BALL DESCRIPTION\n1 A1 analog supply\n2 A2 analog ground\n3 B1 bias input\n4 B2 bypass\n"
    assert _status(grid, _ball_named(grid), pin_count=4, blank=True) != "agreed"
    # one ball row on a page of terminal symbols: every such cell of the page is left a ball
    mixed = "Pinning\n1 A1 anode\n2 K1 cathode\nPin Functions (WCSP)\nNO. BALL NAME\n3 A1 VCC\n4 B1 GND\n"
    assert _status(mixed, [(1, "A1"), (2, "K1")], pin_count=2) != "agreed"
    # two ball-like cells after the number are two columns, whatever follows
    two = "Pin Functions\n1 A1 B1 anode\n2 K1 C1 cathode\n"
    assert _status(two, [(1, "A1"), (2, "K1")], pin_count=2) != "agreed"


def test_a_terminal_symbol_with_its_word_is_still_the_rows_name():
    # the three parts the rule was written for (Nexperia's 'Pin | Symbol | Description'), and a diode array's K1 / A2
    assert _status(BAS16, [(1, "A1"), (2, "n.c."), (3, "K")], pin_count=3, blank=True) == "agreed"
    assert _status(BCM847, BCM847_PINS, pin_count=6, blank=True) == "agreed"
    assert _status(PUMH11, PUMH11_PINS, pin_count=6, blank=True) == "agreed"
    array = "Pinning information\nPin Symbol Description\n1 K1 cathode 1\n2 A2 anode 2\n3 K2 cathode 2\n4 A1 anode 1\n"
    pins = [(1, "K1"), (2, "A2"), (3, "K2"), (4, "A1")]
    assert _status(array, pins, pin_count=4) == "agreed"
    _all_held(array, pins, pin_count=4)
    assert PT._terminal_symbol(["1", "A1", "anode", "(diode", "1)"], 1) and PT._terminal_symbol(["2", "I1", "input"], 1)
    assert PT._terminal_symbol(["2", "K2", "cathode"], 1) and PT._terminal_symbol(["6", "C1", "collector", "TR1"], 1)
    for cells in (["1", "A1", "VIN"], ["1", "A1"], ["1", "A1", "Anode"], ["1", "A1", "input"], ["1", "A1", "an"],
                  ["1", "AA1", "anode"], ["1", "A123", "anode"], ["1", "A1", "AIN"], ["1", "A1", "a1"]):
        assert not PT._terminal_symbol(cells, 1), cells


# ---- 7: a run of pins is read only in a no-connect row -----------------------------------------------------------------

def test_a_run_before_any_other_word_is_no_row():
    for line in ("1-4 Gbps data rate", "2-3 days lead time", "10-20 mA typical", "1-2 Tbsp", "10-30 sec", "4-48 MHz",
                 "7-8 Bluetooth LE specification", "5-12 - spare", "7-8 OUT", "3-4 GND Ground", "1-3 VCC Supply"):
        assert not PT._rows(line), (line, PT._rows(line))
    # a footer '1-2 Chapter 1': the run is no number cell (the 1 after it is read as it always was)
    assert all(c != "1-2" for _, nums in PT._rows("1-2 Chapter 1") for _, c in nums)
    for line in ("5-12 N.C. No connection", "5-12 NC", "5-12 No connect", "5-12 Do not connect", "5-12 Reserved for future use",
                 "N.C. 5-12", "No connect 5-12", "5\u201012 N.C.", "5\u221212 N.C.", "5\u201312 N.C."):
        assert [nums for _, nums in PT._rows(line) if any(c == "5-12" for _, c in nums)], (line, PT._rows(line))


def test_a_run_in_a_revision_note_or_a_named_run_changes_no_verdict():
    table = "Pin Functions\nNO. NAME DESCRIPTION\n1 SW Switch node\n2 GND Ground\n3 VIN Input\n"
    right, wrong = [(1, "SW"), (2, "GND"), (3, "VIN")], [(1, "VIN"), (2, "GND"), (3, "SW")]
    for more in ("", "Revision history\n1-3 VIN Changed the pin name\n", "1-3 SW see the layout example\n"):
        assert _status(table + more, right, pin_count=3) == "agreed", more
        assert PT.check({1: table + more}, wrong, pin_count=3) == PT.check({1: table}, wrong, pin_count=3), more
    # a row that names a run of pins ('1-4 GND') is not read: its pins are not confirmed by it (held, as before the run rule)
    named = "Pin Functions\nPIN NAME DESCRIPTION\n1-4 GND Ground\n5 VIN Input\n6 EN Enable\n7 FB Feedback\n8 SW Switch\n"
    pins = [(1, "GND"), (2, "GND"), (3, "GND"), (4, "GND"), (5, "VIN"), (6, "EN"), (7, "FB"), (8, "SW")]
    assert _status(named, pins, pin_count=8) != "agreed"


# ---- 8: a no-connect row that orders its pins tied ---------------------------------------------------------------------

def test_a_no_connect_pin_that_must_be_tied_is_said_as_an_order():
    # Maxim's DS3231: pins 5-12 'N.C. No connection. Must be connected to ground.'
    v = PT.check({1: RTC.format(nc="No Connection. Must be connected to ground.")}, RTC_PINS, pin_count=16, blank=True)
    assert v["status"] == "disagreed", v
    assert "says pin 5, pin 6, pin 7, pin 8 ... must be connected" in v["why"] and "table names" not in v["why"], v
    assert "Must be connected to ground" in v["why"] and "calls them not connected" in v["why"], v
    v = PT.check({1: "IN 1 Input\nGND 2 Ground\nRESERVED 3 Must be tied to VIN\nOUT 4 Output\n"},
                 [(1, "IN"), (2, "GND"), (3, "NC"), (4, "OUT")], pin_count=4)
    assert v["status"] == "disagreed" and "says pin 3 must be connected ('RESERVED Must be tied to VIN')" in v["why"], v
    # a row that names the pin otherwise is still said as a name
    v = PT.check({1: "IN 1 Input\nGND 2 Ground\nEN 3 Enable\nOUT 4 Output\n"}, [(1, "IN"), (2, "GND"), (3, "NC"), (4, "OUT")],
                 pin_count=4)
    assert v["status"] == "disagreed" and "table names pin 3 EN" in v["why"], v
    # 'may be tied', 'leave open': still a no-connect row
    assert _status(RTC.format(nc="No connection. May be tied to ground or left open."), RTC_PINS, pin_count=16,
                   blank=True) == "agreed"


if __name__ == "__main__":
    import sys
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok   ", name)
            except Exception as e:                      # noqa: BLE001
                failed += 1
                print("FAIL ", name, repr(e)[:300])
    sys.exit(1 if failed else 0)
