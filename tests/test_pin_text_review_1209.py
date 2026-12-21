"""pin_text after the independent review of the 'read fails' pin-table rules (2026-12-09).
Run:  python3 -m tests.test_pin_text_review_1209

The review made up pages on which the new rules of 2026-12-07 confirmed a pin list that was not the part's. Each
finding has its pages here, and they must stay held:
  2  a numbered legend ('1.Gate 2.Source 3.Drain') confirmed another package's order, an applications list, a note.
     No part of the 998-part replay was released through a legend, so legends are not read any more.
  3  a table's ball column whose balls are not rows A, B, C ... from A on (a WCSP's corner balls, a continuation
     page's rows D and E) was read as the pins' names. A cell that looks like a ball is a name only when its own row
     spells out the terminal it stands for ('A1 anode', 'E1 emitter').
  A2 (on main too) a table titled for another device of the family confirmed this part: UCC27512's list for
     UCC27511DBVR agreed with 'Pin Functions - UCC27512' although the page titles another table for UCC27511.
  A1 (on main too) an active-low bar that could not be seen counted as no bar: on a table printed sideways (a landscape
     page), on a name whose row was not found (the number column stored as one word), on a pin the page prints both
     with a bar and without. A read that dropped the bar agreed.
  7  any 'a-b' first on a line became a run of pins ('1-4 Gbps', '10-20 mA'). A run is read only in a no-connect row.
  8  a no-connect row that orders its pins tied ('N.C. Must be connected to ground') read like an agreement.
"""
from ecadlib import pin_text as PT
from tests.test_pin_sources_two_tables_1221 import L511, R512, S511, S512, _beside
from tests.test_pin_text_reading_1207 import (BAS16, BCM847, BCM847_PINS, PUMH11, PUMH11_PINS, RTC, RTC_PINS, _all_held,
                                              _wrong_reads)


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


class _Emptied(dict):
    """A store that another thread empties right after this one has written to it."""

    def __setitem__(self, key, value):
        dict.__setitem__(self, key, value)
        dict.clear(self)


def test_a_kept_answer_is_handed_back_when_the_store_is_emptied_meanwhile():
    """_loose_of looked a name up, kept its class, and read it back from the store: a KeyError when another thread
    had emptied the store in between (the stores are emptied when they grow past their size). row_bars the same."""
    saved = PT._LOOSE, PT._ROW_BARS, PT._row_bars
    try:
        PT._LOOSE, PT._ROW_BARS = _Emptied(), _Emptied()
        PT._row_bars = lambda data, pins, pages: {"3": True}
        assert PT._loose_of("VIN") == "vin" and PT._loose_of("XQZ") is None and PT._loose_of("VIN") == "vin"
        assert PT.row_bars(b"%PDF-1.4 x", [(3, "RESET")]) == {"3": True}
    finally:
        PT._LOOSE, PT._ROW_BARS, PT._row_bars = saved


# ---- 6: a page is read once ------------------------------------------------------------------------------------------


def test_a_name_looked_up_in_the_pages_index_is_found_as_before():
    """_find with the page's index (made once for all pins) and without it (made for the one name) say the same, for
    names matched letter for letter, by a terminal's letter and by class."""
    pages = (BAS16, BCM847, PUMH11, RTC, S511 + S512, _beside(L511, R512),
             "PIN NAME\n1 IN+ Noninverting input\n2 V- Negative supply\n3 IN- Inverting input\n4 OUT Output\n5 V+ Positive supply\n",
             "Pin Symbol Description\n1 G gate\n2 S source\n3 D drain\nVDS drain-source voltage 20 V\n",
             "IN 1 3\nGND 2 2\nEN 3 1\nOUT 5 5\n15 IN2 -\n- 4 NC\n")
    names = ["A1", "K", "E1", "GND", "I1", "32kHz", "VCC", "N.C.", "VDD", "IN+", "IN-", "OUT", "+", "-", "V+", "V-", "VI", "VO",
             "Gate", "Source", "Drain", "G", "S", "D", "EN", "IN2", "NOSUCH"]
    seen = 0
    for text in pages:
        rows = PT._rows(text)
        index = PT._index(rows)
        for name in names:
            for loose in (False, True):
                for num in ("1", "3", "5"):
                    a, b = {}, {}
                    assert PT._find(rows, name, num, a, loose=loose) == PT._find(rows, name, num, b, loose=loose, index=index)
                    assert a == b, (text, name, num, loose)
                    seen += bool(a)
    assert seen > 40, seen


# ---- A2: a table titled for another device ---------------------------------------------------------------------------

# TI UCC27511 / UCC27512, PDF page 6 as pypdf hands it over: UCC27511's rows are garbled (a row's number in the middle
# of its description), UCC27512's are clean
UCC_PAGE = """UCC27511, UCC27512
SLUSAW9F – FEBRUARY 2012 – REVISED NOVEMBER 2014 www.ti.com
Pin Functions - UCC27511
PIN
I/O DESCRIPTION
NO. NAME
1 VDD I Bias supply input.
Sourcing current output of driver. Connect resistor between OUTH and Gate of2 OUTH O power-switching device to adjust turnon speed.
Sinking current output of driver. Connect resistor between OUTL and Gate of3 OUTL O power-switching device to adjust turnoff speed.
4 GND - Ground: All signals referenced to this pin.
Inverting input: When the driver is used in noninverting configuration, connect IN- to5 IN- I GND in order to enable output, OUT held LOW if IN- is unbiased or floating
Noninverting input: When the driver is used in inverting configuration, connect IN+6 IN+ I to VDD in order to enable output, OUT held LOW if IN+ is unbiased or floating
Pin Functions - UCC27512
PIN
I/O DESCRIPTION
NO. NAME
1 IN+ I Noninverting input: When the driver is used in inverting configuration, connect IN+
to VDD in order to enable output, OUT held LOW if IN+ is unbiased or floating.
2, 5 GND - Ground: All signals referenced to this pin. TI recommends to connect pin 2 and pin 5
on PCB as close to the device as possible.
3 VDD I Bias supply input.
4 OUT O Sourcing/sinking current output of driver.
6 IN- I Inverting input: When the driver is used in noninverting configuration, connect IN- to
GND in order to enable output, OUT held LOW if IN- is unbiased or floating.
6 Submit Documentation Feedback Copyright © 2012–2014, Texas Instruments Incorporated
Product Folder Links: UCC27511 UCC27512
"""
# TI LMV358 / LMV321, PDF page 3: each device's drawing stands over its table's title
LMV_PAGE = """5 Pin Configuration and Functions
1OUT 8  VCC+
21IN– 7  2OUT
31IN+ 6  2IN –
4GND 5  2IN+
Not to scale
Figure 5-1. D, DDU, DGK, and PW Packages, 8-Pin SOIC, VSSOP, and TSSOP (Top View)
Table 5-1. Pin Functions: LMV358
PIN
TYPE(1) DESCRIPTION
NAME NO.
1IN+ 3 I Noninverting input
1IN– 2 I Inverting input
2IN+ 5 I Noninverting input
2IN– 6 I Inverting input
2OUT 7 O Output
GND 4 — Negative supply
OUT 1 O Output
VCC+ 8 — Positive supply
(1) I = input, O = output
11IN+
2GND
31IN– 4 OUT
5 VCC+
Not to scale
Figure 5-2. DBV and DCK Packages, 5-Pin SOT-23 and SC-70 (Top View)
Table 5-2. Pin Functions: LMV321
PIN
TYPE(1) DESCRIPTION
NAME NO.
1IN+ 1 I Noninverting input
1IN– 3 I Inverting input
GND 2 — Negative supply
OUT 4 O Output
VCC+ 5 — Positive supply
(1) I = input, O = output
Product Folder Links: LMV358 LMV321 LMV324 LMV324S
"""
LMV321 = [("2", "V-"), ("5", "V+"), ("1", "+"), ("3", "-"), ("4", "")]              # KiCad's symbol: the output has no name
LMV321_READ = [(1, "IN+"), (2, "GND"), (3, "IN-"), (4, "OUT"), (5, "VCC+")]         # a datasheet read's
LMV358_READ = [(1, "OUT"), (2, "1IN-"), (3, "1IN+"), (4, "GND"), (5, "2IN+"), (6, "2IN-"), (7, "2OUT"), (8, "VCC+")]


def test_a_table_titled_for_a_sibling_does_not_confirm_this_part():
    """UCC27512's pin list for UCC27511DBVR: the table it agrees with is titled 'Pin Functions - UCC27512', and the
    page titles another table for UCC27511."""
    v = PT.check({6: UCC_PAGE}, R512, pin_count=6, part="UCC27511DBVR")
    assert v["status"] == "unchecked" and v.get("doubt") and "UCC27512" in v["why"] and "UCC27511" in v["why"], v
    # the table titled for this part on ANOTHER page of the document counts the same
    two = {6: UCC_PAGE[UCC_PAGE.index("Pin Functions - UCC27512"):], 5: "Pin Functions - UCC27511\nsee the drawing\n"}
    v = PT.check(two, R512, pin_count=6, part="UCC27511DBVR")
    assert v["status"] == "unchecked" and v.get("doubt"), v
    # a title elsewhere that names this part more exactly than the agreeing table's own: the S version has its table
    family = {3: "Pin Functions: TLV9001\nNAME NO.\nIN+ 1 I\nV- 2 -\nIN- 3 I\nOUT 4 O\nV+ 5 -\n",
              4: "Pin Functions: TLV9001S\nNAME NO.\nIN+ 1 I\nV- 2 -\nIN- 3 I\nOUT 4 O\nSHDN 5 I\nV+ 6 -\n"}
    five = [(1, "IN+"), (2, "V-"), (3, "IN-"), (4, "OUT"), (5, "V+")]
    assert PT.check(family, five, part="TLV9001IDBVR")["status"] == "agreed"
    v = PT.check(family, five, part="TLV9001SIDBVR")
    assert v["status"] == "unchecked" and v.get("doubt"), v


def test_two_devices_tables_on_one_page_need_the_part_number():
    """read_confirmed's call gives no part number: the list agrees with the table titled for UCC27512, the page has
    another one titled for UCC27511, and which device the part is was not said."""
    v = PT.check({6: UCC_PAGE}, R512, pin_count=6, blank=True)
    assert v["status"] == "unchecked" and v.get("doubt") and "UCC27512" in v["why"], v
    for pins in (LMV321_READ, LMV358_READ):
        v = PT.check({3: LMV_PAGE}, pins, blank=True)
        assert v["status"] == "unchecked" and v.get("doubt"), (pins, v)


def test_a_table_titled_for_this_part_still_confirms_it():
    # the table's own title names the part, whatever else the page titles
    v = PT.check({6: UCC_PAGE}, R512, pin_count=6, part="UCC27512DRSR")
    assert v["status"] == "agreed" and v["page"] == 6, v
    # the own table is the titled one in which EVERY pin agrees: LMV321's drawing stands over its table's title, under
    # LMV358's table, and its labels agree there too
    v = PT.check({3: LMV_PAGE}, LMV321, part="LMV321IDBVR", package=("SOT-23-5",))
    assert v["status"] == "agreed", v
    assert PT.check({3: LMV_PAGE}, LMV321_READ, part="LMV321IDBVR")["status"] == "agreed"
    assert PT.check({3: LMV_PAGE}, LMV358_READ, part="LMV358IDR")["status"] == "agreed"
    # ... and each device's list for the other is held
    assert PT.check({3: LMV_PAGE}, LMV321_READ, part="LMV358IDR")["status"] != "agreed"
    assert PT.check({3: LMV_PAGE}, LMV358_READ, part="LMV321IDBVR")["status"] != "agreed"
    # one table on the page, titled or not, with or without the part number: as before
    one = UCC_PAGE[UCC_PAGE.index("Pin Functions - UCC27512"):]
    for text in (one, one.replace(" - UCC27512", "")):
        for part in (None, "UCC27512DRSR"):
            assert PT.check({6: text}, R512, pin_count=6, part=part, blank=True)["status"] == "agreed", (text[:30], part)
    # a title that does not name the part, and no other title that does: the part's name is not what the titles go by
    assert PT.check({6: one}, R512, pin_count=6, part="XYZ512DRSR")["status"] == "agreed"
    assert PT.check({6: UCC_PAGE}, R512, pin_count=6, part="XYZ512DRSR")["status"] == "agreed"
    for bad, wrong in _wrong_reads(R512):
        assert PT.check({6: UCC_PAGE}, wrong, pin_count=6, part="UCC27512DRSR")["status"] != "agreed", bad


# ---- A1: a bar that could not be seen ----------------------------------------------------------------------------------

SWITCH = "PIN NAME FUNCTION\n1 OUT Output\n2 GND Ground\n3 RESET Reset input\n4 EN Enable input\n5 IN Input\n"
SWITCH_PINS = [(1, "OUT"), (2, "GND"), (3, "RESET"), (4, "EN"), (5, "IN")]


def _seen(*rows, **more):
    """bar_rows' answer for page 1: each row the words the reader sees on one line, a word with '!' before it barred."""
    lines = [[(10.0 * i, w.lstrip("!"), w.startswith("!")) for i, w in enumerate(row.split())] for row in rows]
    return lambda pages: {1: lines, **more}


def test_a_bar_seen_on_the_pins_row_or_not_at_all_is_as_before():
    plain = _seen("1 OUT Output", "2 GND Ground", "3 RESET Reset input", "4 EN Enable input", "5 IN Input")
    assert PT.check({1: SWITCH}, SWITCH_PINS, bars=plain, pin_count=5)["status"] == "agreed"
    barred = _seen("1 OUT Output", "2 GND Ground", "3 !RESET Reset input", "4 EN Enable input", "5 IN Input")
    assert PT.check({1: SWITCH}, SWITCH_PINS, bars=barred, pin_count=5)["status"] == "disagreed"
    low = [(n, "~{RESET}" if nm == "RESET" else nm) for n, nm in SWITCH_PINS]
    assert PT.check({1: SWITCH}, low, bars=barred, pin_count=5)["status"] == "agreed"
    # a row that is not found, and no bar on that name anywhere on the page: nothing to doubt (a name of two words,
    # a number printed '03')
    loose = _seen("1 OUT Output", "2 GND Ground", "03 RESET Reset input", "4 EN Enable input", "5 IN Input")
    assert PT.check({1: SWITCH}, SWITCH_PINS, bars=loose, pin_count=5)["status"] == "agreed"
    # no PDF at all (the text alone): as before
    assert PT.check({1: SWITCH}, SWITCH_PINS, pin_count=5)["status"] == "agreed"


def test_a_name_printed_with_a_bar_whose_row_is_not_found_is_not_settled():
    """The PDF stores the number column as one word ('12345'), so no line has RESET beside its number: the bar over
    RESET is seen, and it is this pin's as far as anyone can tell."""
    column = _seen("12345", "OUT Output", "GND Ground", "!RESET Reset input", "EN Enable input", "IN Input")
    v = PT.check({1: SWITCH}, SWITCH_PINS, bars=column, pin_count=5)
    assert v["status"] == "unchecked" and "pin 3 RESET" in v["why"] and "bar" in v["why"], v
    # ... and a symbol that has the bar is not confirmed by it either (as before: its row was not found)
    low = [(n, "~{RESET}" if nm == "RESET" else nm) for n, nm in SWITCH_PINS]
    assert PT.check({1: SWITCH}, low, bars=column, pin_count=5)["status"] == "unchecked"


def test_a_pin_printed_with_a_bar_and_without_is_not_settled():
    """TI TPS2041B / TPS2051B: one table, 'EN 4' twice, barred for the device that switches on at low and plain for the
    other. A read 'EN' with no bar is right for one of them only, and the rows do not say which this part is."""
    both = SWITCH.replace("4 EN Enable input\n", "4 EN Enable input, logic low turns on power switch\n"
                                                  "4 EN Enable input, logic high turns on power switch\n")
    seen = _seen("1 OUT Output", "2 GND Ground", "3 RESET Reset input", "4 !EN Enable input, logic low turns on",
                 "4 EN Enable input, logic high turns on", "5 IN Input")
    v = PT.check({1: both}, SWITCH_PINS, bars=seen, pin_count=5)
    assert v["status"] == "unchecked" and "pin 4 EN" in v["why"], v
    low = [(n, "~{EN}" if nm == "EN" else nm) for n, nm in SWITCH_PINS]
    assert PT.check({1: both}, low, bars=seen, pin_count=5)["status"] == "unchecked"
    # the package's pin count not known: the highest pin could be an exposed pad, but the table prints it with its
    # number, so the reason given is the bar and not 'the exposed pad is not printed'
    v = PT.check({1: both}, SWITCH_PINS, bars=seen, blank=True)
    assert v["status"] == "unchecked" and "pin 4 EN" in v["why"] and "exposed pad" not in v["why"], v


def test_a_table_printed_sideways_shows_no_bars():
    """A landscape page: the PDF stores it on its side, a bar over a name is an upright stroke there and is not seen.
    bar_rows says which pages (and which names) are printed sideways, and nothing printed there agrees."""
    sideways = lambda pages: {1: [], "sideways": {1}, "turned": {1: {"OUT", "GND", "RESET", "EN", "IN"}}}
    v = PT.check({1: SWITCH}, SWITCH_PINS, bars=sideways, pin_count=5)
    assert v["status"] == "unchecked" and "sideways" in v["why"], v
    # a sideways table on a page whose other text is upright: the names printed sideways
    some = lambda pages: {1: [[(0.0, "Features", False)], [(0.0, "1", False), (9.0, "A", False)]], "turned": {1: {"RESET", "EN"}}}
    v = PT.check({1: SWITCH}, SWITCH_PINS, bars=some, pin_count=5)
    assert v["status"] == "unchecked" and "sideways" in v["why"], v
    # (words printed sideways that are none of the pins' names: a margin note)
    note = lambda pages: {1: _seen("1 OUT Output", "2 GND Ground", "3 RESET Reset input", "4 EN Enable input",
                                   "5 IN Input")(pages)[1], "turned": {1: {"DRAFT", "CONFIDENTIAL"}}}
    assert PT.check({1: SWITCH}, SWITCH_PINS, bars=note, pin_count=5)["status"] == "agreed"


def _page(items, bars=(), turned=0):
    """A one-page PDF: items (x, y, size, text) and bars (x0, x1, y: thin lines) as the reader sees them. turned: the
    page is stored on its side (90: /Rotate 90) or upside down (180), every run of text and every bar turned with it."""
    import io
    if turned == 90:
        content = b" ".join(b"BT /F1 %g Tf 0 1 -1 0 %g %g Tm (%s) Tj ET" % (sz, 612 - y, x, t.encode()) for x, y, sz, t in items)
        lines = [b"%g %g m %g %g l" % (612 - y, a, 612 - y, b) for a, b, y in bars]
    elif turned == 180:
        content = b" ".join(b"BT /F1 %g Tf -1 0 0 -1 %g %g Tm (%s) Tj ET" % (sz, 612 - x, 792 - y, t.encode()) for x, y, sz, t in items)
        lines = [b"%g %g m %g %g l" % (612 - a, 792 - y, 612 - b, 792 - y) for a, b, y in bars]
    else:
        content = b" ".join(b"BT /F1 %g Tf %g %g Td (%s) Tj ET" % (sz, x, y, t.encode()) for x, y, sz, t in items)
        lines = [b"%g %g m %g %g l" % (a, y, b, y) for a, b, y in bars]
    if lines:
        content += b" 0.5 w " + b" ".join(lines) + b" S"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]" + (b" /Rotate %d" % turned if turned else b"")
            + b" /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    x = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs))
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x))
    return out.getvalue()


def _pin_page(bar_on=None, turned=0, upright=()):
    rows = [("1", "VDD", "Supply"), ("2", "RESET", "Reset input"), ("3", "GND", "Ground"), ("4", "OUT", "Output")]
    items, bars, y = [(100, 520, 10, "Pin Name Function")], [], 500
    for num, name, what in rows:
        items += [(100, y, 10, num), (140, y, 10, name), (230, y, 10, what)]
        if name == bar_on:
            bars.append((140, 140 + 6.9 * len(name), y + 8.5))
        y -= 20
    return _page(items + list(upright), bars, turned)


def test_a_landscape_pin_table_does_not_agree_with_a_read_that_may_have_dropped_a_bar():
    try:
        import pypdfium2  # noqa: F401
    except ImportError:
        return
    pins = [("1", "VDD"), ("2", "RESET"), ("3", "GND"), ("4", "OUT")]
    # upright: no bar agrees, a bar over RESET that the read dropped disagrees
    assert PT.check_pdf(_pin_page(), pins, pin_count=4, blank=True)["status"] == "agreed"
    assert PT.check_pdf(_pin_page("RESET"), pins, pin_count=4, blank=True)["status"] == "disagreed"
    # the same two pages stored on their side or upside down: the bar cannot be seen, with it or without it nothing
    # agrees
    for bar, turn in (("RESET", 90), (None, 90), ("RESET", 180), (None, 180)):
        data = _pin_page(bar, turned=turn)
        seen = PT.bar_rows(data, [1])
        assert seen.get("sideways") == {1} and {"VDD", "RESET", "GND", "OUT"} <= seen["turned"][1], seen
        assert not any(w in ("VDD", "RESET", "GND", "OUT") for line in seen[1] for _, w, _ in line), seen[1]
        text = "Pin Name Function\n1 VDD Supply\n2 RESET Reset input\n3 GND Ground\n4 OUT Output\n"
        v = PT.check({1: text}, pins, pin_count=4, blank=True, bars=lambda pages: PT.bar_rows(data, pages))
        assert v["status"] == "unchecked" and "sideways" in v["why"], (bar, turn, v)
        v = PT.check_pdf(data, pins, pin_count=4, blank=True)      # (pypdf glues the cells of the upside-down page)
        assert v["status"] == "unchecked" and ("sideways" in v["why"] or turn == 180), (bar, turn, v)
        assert PT.row_bars(data, pins) == {}
    # an upright page keeps its answer: no page is called sideways for a few words printed up its margin
    seen = PT.bar_rows(_pin_page("RESET"), [1])
    assert "sideways" not in seen and "turned" not in seen and any(w == "RESET" and b for line in seen[1] for _, w, b in line)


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
