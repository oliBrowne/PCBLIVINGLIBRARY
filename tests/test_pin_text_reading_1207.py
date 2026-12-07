"""pin_text: reading more of a pin table's rows (2026-12-07, the 'read fails' run).
Run:  python3 -m tests.test_pin_text_reading_1207

The check's rule is unchanged: every named pin on its own number, in one column of one table. These rules only read
rows the text layer prints in a way the check did not follow: a name that looks like a ball ('1 A1 anode'), a cell
that prints a run of pins ('5-12 N.C.'), a name cell wrapped onto a second line, and a numbered legend ('1.Gate
2.Source 3.Drain'). Each rule has the wrong reads that must stay held beside it."""
from ecadlib import pin_text as PT


def _status(text, pins, **k):
    return PT.check({1: text}, pins, **k)["status"]


def _wrong_reads(pins):
    """A right pin list turned into wrong ones: two names swapped, the numbers shifted by one, one pin renamed, one
    pin left out and its number given to the next name."""
    pins = [(str(n), nm) for n, nm in pins]
    named = [i for i, (_, nm) in enumerate(pins) if nm and not PT.NC.match(nm)]
    out = []
    for a in named:
        for b in named:
            if a < b and PT.norm_name(pins[a][1]) != PT.norm_name(pins[b][1]):
                sw = list(pins)
                sw[a], sw[b] = (pins[a][0], pins[b][1]), (pins[b][0], pins[a][1])
                out.append(("swap", sw))
    nums = [n for n, _ in pins]
    out.append(("shift", [(nums[(i + 1) % len(nums)], nm) for i, (_, nm) in enumerate(pins)]))
    for a in named:
        out.append(("rename", [(n, "XQZ" if i == a else nm) for i, (n, nm) in enumerate(pins)]))
    return out


def _all_held(text, pins, **k):
    """No wrong read of `pins` agrees with the text (a swap of two pins that print one name is no wrong read)."""
    for what, wrong in _wrong_reads(pins):
        v = PT.check({1: text}, wrong, **k) if isinstance(text, str) else PT.check(text, wrong, **k)
        assert v["status"] != "agreed", (what, wrong, v)


# ---- a pin NAME that looks like a ball -------------------------------------------------------------------------------

# Nexperia BAS16 (SOT23): the anode is 'A1' in a table that prints the pin number first
BAS16 = """5. Pinning information
Table 2. Pinning information
Pin Symbol Description Simplified outline Graphic symbol
1 A1 anode (diode 1)
2 n.c. not connected
3 K cathode
"""
# Nexperia BCM847BS (SOT363): two transistors, E1 B1 C2 E2 B2 C1
BCM847 = """Table 2. Pinning
Pin Symbol Description Simplified outline Graphic symbol
1 E1 emitter TR1
2 B1 base TR1
3 C2 collector TR2
4 E2 emitter TR2
5 B2 base TR2
6 C1 collector TR1
"""
BCM847_PINS = [(1, "E1"), (2, "B1"), (3, "C2"), (4, "E2"), (5, "B2"), (6, "C1")]
# Nexperia PUMH11 (SOT363): two resistor-equipped transistors, inputs I1 / I2 and outputs O1 / O2
PUMH11 = """Table 2. Pinning
Pin Symbol Description Simplified outline Graphic symbol
1 GND ground (emitter) TR1
2 I1 input (base) TR1
3 O2 output (collector) TR2
4 GND ground (emitter) TR2
5 I2 input (base) TR2
6 O1 output (collector) TR1
"""
PUMH11_PINS = [(1, "GND"), (2, "I1"), (3, "O2"), (4, "GND"), (5, "I2"), (6, "O1")]


def test_a_name_that_looks_like_a_ball_is_read_as_the_rows_name():
    assert _status(BAS16, [(1, "A1"), (2, "n.c."), (3, "K")], pin_count=3, blank=True) == "agreed"
    assert _status(BCM847, BCM847_PINS, pin_count=6, blank=True) == "agreed"
    assert _status(PUMH11, PUMH11_PINS, pin_count=6, blank=True) == "agreed"


def test_a_ball_like_name_still_has_to_stand_on_its_own_number():
    _all_held(BCM847, BCM847_PINS, pin_count=6, blank=True)
    _all_held(PUMH11, PUMH11_PINS, pin_count=6, blank=True)
    _all_held(BAS16, [(1, "A1"), (2, "n.c."), (3, "K")], pin_count=3, blank=True)
    # the diode read the other way round, and the anode on the pin the table calls not connected
    assert _status(BAS16, [(1, "K"), (2, "n.c."), (3, "A1")], pin_count=3, blank=True) != "agreed"
    assert _status(BAS16, [(1, "n.c."), (2, "A1"), (3, "K")], pin_count=3, blank=True) != "agreed"


# a table with a second number column of BGA balls: the balls are numbers of another package, never the pins' names
BALLS = """Pin Functions
PIN
NO. NO. NAME I/O DESCRIPTION
DCU YZP
1 A1 VCCA P Supply voltage, port A
2 B1 SCLA I/O Clock, port A
3 C1 SDAA I/O Data, port A
4 D1 GND G Ground
5 D2 EN I Enable
6 C2 SDAB I/O Data, port B
7 B2 SCLB I/O Clock, port B
8 A2 VCCB P Supply voltage, port B
"""


def test_a_column_of_balls_is_not_a_column_of_names():
    right = [(1, "VCCA"), (2, "SCLA"), (3, "SDAA"), (4, "GND"), (5, "EN"), (6, "SDAB"), (7, "SCLB"), (8, "VCCB")]
    assert _status(BALLS, right, pin_count=8, blank=True) == "agreed"
    # a read that took the ball column for the names: no row names a pin 'A1'
    balls = [(1, "A1"), (2, "B1"), (3, "C1"), (4, "D1"), (5, "D2"), (6, "C2"), (7, "B2"), (8, "A2")]
    assert _status(BALLS, balls, pin_count=8, blank=True) != "agreed"
    assert all(len(nums) == 2 for _, nums in PT._rows(BALLS))
    assert PT._ball_grid({"A1", "A2", "B1", "B2"}) and PT._ball_grid({"AA1", "K3"})
    assert not PT._ball_grid({"A1"}) and not PT._ball_grid({"A1", "K2"}) and not PT._ball_grid({"E1", "B1", "C2"})
    assert not PT._ball_grid({"I1", "O2"})


# ---- a cell that prints a run of pins --------------------------------------------------------------------------------

RTC = """PIN DESCRIPTION
PIN NAME FUNCTION
1 32kHz 32kHz Output
2 VCC DC Power Pin for Primary Power Supply
3 INT/SQW Active-Low Interrupt or Square-Wave Output
4 RST Active-Low Reset
5–12 N.C. {nc}
13 GND Ground
14 VBAT Backup Power-Supply Input
15 SDA Serial Data Input/Output
16 SCL Serial Clock Input
"""
RTC_PINS = [(1, "32kHz"), (2, "VCC"), (3, "INT/SQW"), (4, "RST")] + [(n, "N.C.") for n in range(5, 13)] + \
           [(13, "GND"), (14, "VBAT"), (15, "SDA"), (16, "SCL")]


def test_a_run_of_pins_in_one_cell_is_read():
    page = RTC.format(nc="No connection")
    assert [n for _, n in PT._rows(page) if n[0][1] == "5-12"], PT._rows(page)
    assert _status(page, RTC_PINS, pin_count=16, blank=True) == "agreed"
    # a table that prints the name first, then the run
    page = "NAME NO. FUNCTION\n32kHz 1 32kHz Output\nVCC 2 Supply\nINT/SQW 3 Interrupt\nRST 4 Reset\n" \
           "N.C. 5-12 No internal connection\nGND 13 Ground\nVBAT 14 Backup supply\nSDA 15 Data\nSCL 16 Clock\n"
    assert _status(page, RTC_PINS, pin_count=16, blank=True) == "agreed"


def test_a_run_of_pins_confirms_only_what_its_row_says():
    page = RTC.format(nc="No connection")
    # a pin of the run that the read names: the table calls it not connected
    named = [(n, "EN" if n == "8" else nm) for n, nm in [(str(a), b) for a, b in RTC_PINS]]
    assert _status(page, named, pin_count=16, blank=True) != "agreed"
    # a pin outside the run that the read calls not connected: the table names it
    quiet = [(n, "N.C." if n == "4" else nm) for n, nm in [(str(a), b) for a, b in RTC_PINS]]
    assert _status(page, quiet, pin_count=16, blank=True) != "agreed"
    _all_held(page, RTC_PINS, pin_count=16, blank=True)
    # Maxim's DS3231: the row orders the pins tied to ground, so they are not 'not connected' (as a single row is read)
    tied = RTC.format(nc="No connection. Must be connected to ground.")
    assert _status(tied, RTC_PINS, pin_count=16, blank=True) != "agreed"


def test_a_range_in_a_spec_line_names_no_pin():
    for line in ("VCC supply current 25-100 uA", "Operating temperature 0-70 C", "Output current IOUT 5-20 mA",
                 "see Figure 5-12 for the timing", "12-5 N.C.", "1-200 N.C.", "0-7 N.C.", "2012-2014 N.C."):
        assert not PT._rows(line), (line, PT._rows(line))
    page = RTC.format(nc="No connection") + "VCC supply current 25-100 uA\n"
    wrong = [(n, nm) if nm != "VCC" else ("30", nm) for n, nm in [(str(a), b) for a, b in RTC_PINS]]
    assert _status(page, wrong, pin_count=16, blank=True) != "agreed"
    assert PT._run_cell("5-12") and PT._run_cell("1,3-5") and not PT._run_cell("5") and not PT._run_cell("5-5")


# ---- a name cell wrapped onto a second line --------------------------------------------------------------------------

# Winbond W25Q16JV (SOIC-8): pin 7's name takes two lines of its cell
FLASH = """PIN NO. PIN NAME I/O FUNCTION
1 /CS I Chip Select Input
2 DO (IO1) I/O Data Output (Data Input Output 1)(1)
3 /WP (IO2) I/O Write Protect Input ( Data Input Output 2)(2)
4 GND  Ground
5 DI (IO0) I/O Data Input (Data Input Output 0)(1)
6 CLK I Serial Clock Input
7 /HOLD or /RESET
(IO3) I/O Hold or Reset Input (Data Input Output 3)(2)
8 VCC  Power Supply
"""
FLASH_PINS = [(1, "/CS"), (2, "DO (IO1)"), (3, "/WP (IO2)"), (4, "GND"), (5, "DI (IO0)"), (6, "CLK"),
              (7, "/HOLD or /RESET (IO3)"), (8, "VCC")]


def test_a_name_wrapped_onto_a_second_line_is_one_name():
    assert _status(FLASH, FLASH_PINS, pin_count=8, blank=True) == "agreed"
    # the row's last word hands over to the next line
    page = FLASH.replace("7 /HOLD or /RESET\n(IO3) I/O Hold", "7 /HOLD or\n/RESET I/O Hold")
    pins = [(n, "/HOLD or /RESET" if n == 7 else nm) for n, nm in FLASH_PINS]
    assert _status(page, pins, pin_count=8, blank=True) == "agreed"


def test_a_wrapped_name_still_has_to_stand_on_its_own_number():
    _all_held(FLASH, FLASH_PINS, pin_count=8, blank=True)
    # the second line's name alone, on another pin
    wrong = [(n, "(IO3)" if n == 6 else nm) for n, nm in FLASH_PINS]
    assert _status(FLASH, wrong, pin_count=8, blank=True) != "agreed"


def test_only_a_name_that_goes_on_takes_the_next_line():
    cells = lambda text: [c for c, _ in PT._rows(text)]
    # a footnote, a heading and a row of its own are not a name's second line
    assert cells("8 VCC\n(1) Stresses beyond those listed may damage the device\n") == [["8", "VCC"]]
    assert cells("8 VCC\n(a) Typical values\n") == [["8", "VCC"]]
    assert cells("7 /HOLD or\nTable 3. Pin description (continued)\n") == [["7", "/HOLD", "or"]]
    assert cells("7 /HOLD or\n8 VCC Supply\n") == [["7", "/HOLD", "or"], ["8", "VCC", "Supply"]]
    # a row with its type and description on the line is whole
    assert cells("6 CLK I Serial Clock Input\n(IO3) I/O Hold\n") == [["6", "CLK", "I", "Serial", "Clock", "Input"]]
    # a lone 'OR' is a name (an OR gate's output), not a word that hands over
    assert cells("2 OR\nVCC supply\n") == [["2", "OR"]]
    # a no-connect row is never added to: what follows it may be another pin's text
    page = "1 IN Input\n2 GND Ground\n3 NC\n(EN) must be tied to IN on the adjustable version\n4 OUT Output\n"
    assert ["3", "NC"] in cells(page)
    assert _status(page, [(1, "IN"), (2, "GND"), (3, "NC"), (4, "OUT")], pin_count=4, blank=True) == "agreed"


# ---- a numbered legend -----------------------------------------------------------------------------------------------

# Toshiba SSM3K15AMFV: the pins are named beside the package drawing; Vishay VEML7700: under it, with a colon
TOSHIBA = """SSM3K15AMFV
Absolute Maximum Ratings (Ta = 25 C)
Drain-Source voltage VDSS 30 V
Gate-Source voltage VGSS +- 20 V
Drain current DC ID 100 mA
1.Gate
2.Source
3.Drain
VESM
JEDEC -
"""
VISHAY = """VEML7700
High Accuracy Ambient Light Sensor With I2C Interface
1: SCL
2: V DD
3: GND
4: SDA
FEATURES
"""
ONE_LINE = "TO-92\n1. EMITTER 2. BASE 3. COLLECTOR\n"


def test_a_numbered_legend_is_read_as_rows():
    fet = [(1, "Gate"), (2, "Source"), (3, "Drain")]
    assert _status(TOSHIBA, fet, pin_count=3, blank=True) == "agreed"
    assert PT.pin_orders({1: TOSHIBA}, "GSD") == ["GSD"]
    assert _status(VISHAY, [(1, "SCL"), (2, "VDD"), (3, "GND"), (4, "SDA")], pin_count=4, blank=True) == "agreed"
    assert _status(ONE_LINE, [(1, "E"), (2, "B"), (3, "C")], pin_count=3, blank=True) == "agreed"
    assert PT.pin_orders({1: ONE_LINE}, "BEC") == ["EBC"]


def test_a_legend_still_has_to_give_each_name_its_own_number():
    _all_held(TOSHIBA, [(1, "Gate"), (2, "Source"), (3, "Drain")], pin_count=3, blank=True)
    _all_held(VISHAY, [(1, "SCL"), (2, "VDD"), (3, "GND"), (4, "SDA")], pin_count=4, blank=True)
    _all_held(ONE_LINE, [(1, "E"), (2, "B"), (3, "C")], pin_count=3, blank=True)


def test_two_legends_that_differ_settle_nothing():
    # two packages on one page, each with its own order: which is this part's is not in the text
    page = "SOT-23\n1.Gate\n2.Source\n3.Drain\nSOT-323\n1.Source\n2.Gate\n3.Drain\n"
    for order in ([(1, "Gate"), (2, "Source"), (3, "Drain")], [(1, "Source"), (2, "Gate"), (3, "Drain")]):
        assert _status(page, order, pin_count=3, blank=True) != "agreed"
    assert PT.pin_orders({1: page}, "GSD") == [] and not PT._rows(page)
    # the same legend printed twice is one legend
    twice = "1.Gate\n2.Source\n3.Drain\nMarking\n1.Gate\n2.Source\n3.Drain\n"
    assert _status(twice, [(1, "Gate"), (2, "Source"), (3, "Drain")], pin_count=3, blank=True) == "agreed"


def test_a_package_outlines_style_list_is_no_legend():
    # onsemi's outline page lists a pinout for every style of the case: none of them is this part's by itself
    styles = "STYLE 1:\n1. BASE\n2. EMITTER\n3. COLLECTOR\nSTYLE 2:\n1. ANODE\n2. NO CONNECTION\n3. CATHODE\n"
    assert not PT._rows(styles)
    one = "STYLE 6:\n1. BASE 2. EMITTER 3. COLLECTOR\n"
    assert not PT._rows(one)
    with_pin = "STYLE 6:\nPIN 1. BASE\n2. EMITTER\n3. COLLECTOR\n"
    assert not PT._rows(with_pin)
    assert _status(one, [(1, "B"), (2, "E"), (3, "C")], pin_count=3, blank=True) != "agreed"


def test_notes_headings_and_values_are_no_legend():
    for text in ("1. Pulse test: pulse width 300 us, duty cycle 2 %\n2. Guaranteed by design, not tested\n",
                 "Note 1: Gate\nNote 2: Source\n",
                 "1.5 V\n2.5 V\n3.3 V\n",
                 "2.Source\n3.Drain\n",                        # no item 1: the list's start is not on the page
                 "1.Gate\n3.Drain\n",                          # a number left out
                 "1. Gate = G\n2. Source = S\n",
                 "Figure 1. Gate charge\nFigure 2. Source current\n"):
        assert not PT._legends(text.splitlines()), (text, PT._legends(text.splitlines()))
        assert not any(c[0] in ("1", "2", "3") for c, _ in PT._rows(text)), (text, PT._rows(text))


def test_a_legend_a_table_of_the_page_contradicts_is_not_used():
    # the page's table gives the gate pin 2: the legend (another package's, a drawing's of another view) is not read
    page = "1.Gate\n2.Source\n3.Drain\nPin Symbol Description\n1 S source\n2 G gate\n3 D drain\n"
    assert all(c[1] in ("S", "G", "D") for c, _ in PT._rows(page)), PT._rows(page)
    assert _status(page, [(1, "Gate"), (2, "Source"), (3, "Drain")], pin_count=3, blank=True) != "agreed"
    assert _status(page, [(1, "S"), (2, "G"), (3, "D")], pin_count=3, blank=True) == "agreed"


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
