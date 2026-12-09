"""pin_text: reading more of a pin table's rows (2026-12-07, the 'read fails' run).
Run:  python3 -m tests.test_pin_text_reading_1207

The check's rule is unchanged: every named pin on its own number, in one column of one table. These rules only read
rows the text layer prints in a way the check did not follow: a name that looks like a ball ('1 A1 anode'), a cell
that prints a run of pins ('5-12 N.C.'), a name cell wrapped onto a second line, a numbered legend ('1.Gate 2.Source
3.Drain'), and a page whose text the PDF wrote cell by cell (read again as it is laid out). Each rule has the wrong
reads that must stay held beside it."""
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
                 "see Figure 5-12 for the timing", "12-5 N.C.", "1-200 N.C.", "0-7 N.C.", "2012-2014 N.C.",
                 "- 1-32 MHz precision digitally controlled internal oscillator"):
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


def test_a_legend_gives_a_pin_order_only_to_its_own_package():
    # what a transistor's release rests on (librarian.pin_order): one order, and no doubt about whose order it is
    def order(texts, land):
        doubts = []
        return PT.pin_orders(texts, "BEC", package=(land,), doubts=doubts), doubts
    one = {1: "2N3904\nNPN General Purpose Amplifier\nTO-92\n1. EMITTER 2. BASE 3. COLLECTOR\n"}
    assert order(one, "TO-92_Inline") == (["EBC"], [])
    got, doubts = order(one, "SOT-23")                 # the family's SOT-23 part: the TO-92 legend is not its order
    assert got == [] and doubts, (got, doubts)
    family = {1: "2N3904 / MMBT3904\nNPN General Purpose Amplifier\nTO-92 SOT-23\n1. EMITTER 2. BASE 3. COLLECTOR\n"}
    for land in ("SOT-23", "TO-92_Inline"):            # both packages named over the one legend
        got, doubts = order(family, land)
        assert got == [] and doubts, (land, got, doubts)
    bare = {1: "NPN General Purpose Amplifier\n1. EMITTER 2. BASE 3. COLLECTOR\n"}
    got, doubts = order(bare, "SOT-23")                # no package named anywhere
    assert got == [] and doubts, (got, doubts)
    apart = {1: "2N3904\nNPN General Purpose Amplifier\n1. EMITTER 2. BASE 3. COLLECTOR\n",
             2: "Package outline TO-92\n", 3: "Package outline SOT-23\n"}
    got, doubts = order(apart, "SOT-23")               # two packages in the PDF, none named at the legend
    assert got == [] and doubts, (got, doubts)
    two = {1: "MMBT3904\nSOT-23\n1. BASE 2. EMITTER 3. COLLECTOR\n", 2: "2N3904\nTO-92\n1. EMITTER 2. BASE 3. COLLECTOR\n"}
    assert len(order(two, "SOT-23")[0]) != 1           # each page its own order: the caller takes neither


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


# ---- a page the PDF wrote cell by cell: read again as it is laid out ---------------------------------------------------

def _pdf(items):
    """A one-page PDF: items (x, y, size, text) in Helvetica, written in the order given."""
    import io
    content = b" ".join(b"BT /F1 %g Tf %g %g Td (%s) Tj ET" % (sz, x, y, t.encode()) for x, y, sz, t in items)
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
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


def _has_pdfium():
    try:
        import pypdfium2  # noqa: F401
        return True
    except ImportError:
        return False


DRIVER = [("VDD", "1", "I", "Bias supply input"), ("OUTH", "2", "O", "Sourcing current output of driver"),
          ("OUTL", "3", "O", "Sinking current output of driver"), ("GND", "4", "-", "Ground"),
          ("IN-", "5", "I", "Inverting input"), ("IN+", "6", "I", "Noninverting input")]
DRIVER_PINS = [(n, nm) for nm, n, _, _ in DRIVER]


def _by_column(rows=DRIVER, x0=100, top=700):
    """A pin table (name, number, I/O, description) the file writes column by column: every name, then every number,
    ... pypdf hands the names over first and the numbers after them, so no line has a pin's name and its number (and
    the I/O letter right beside each number keeps the table from being read as a drawing)."""
    xs = (x0, x0 + 80, x0 + 100, x0 + 140)
    items = [(x, top + 20, 10, t) for x, t in zip(xs, ("NAME", "NO.", "I/O", "DESCRIPTION"))]
    for col, x in enumerate(xs):
        items += [(x, top - 20 * k, 10, row[col]) for k, row in enumerate(rows)]
    return items


def test_a_table_written_cell_by_cell_is_read_as_it_is_laid_out():
    if not _has_pdfium():
        return
    pdf = _pdf(_by_column())
    assert PT.check(PT.page_texts(pdf), DRIVER_PINS, pin_count=6, blank=True)["status"] == "unchecked"
    lines = PT.layout_texts(pdf)[1].splitlines()
    assert "VDD 1 I Bias supply input" in lines and "IN+ 6 I Noninverting input" in lines, lines
    v = PT.check_pdf(pdf, DRIVER_PINS, pin_count=6, blank=True)
    assert v["status"] == "agreed" and v["pins"] == 6 and "laid out" in v["where"], v


def test_the_laid_out_page_still_has_to_give_each_pin_its_own_number():
    if not _has_pdfium():
        return
    pdf = _pdf(_by_column())
    for what, wrong in _wrong_reads(DRIVER_PINS):
        v = PT.check_pdf(pdf, wrong, pin_count=6, blank=True)
        assert v["status"] != "agreed", (what, wrong, v)
    # a pin left out of the read and the rest moved up
    short = [(str(i + 1), nm) for i, (_, nm) in enumerate(DRIVER_PINS[1:])]
    assert PT.check_pdf(pdf, short, pin_count=6, blank=True)["status"] != "agreed"


def test_the_laid_out_page_puts_a_subscript_back_and_keeps_numbers_apart():
    if not _has_pdfium():
        return
    # 'V' with a lowered, smaller 'DD' right after it is VDD; a raised footnote '1' after pin number 5 is not 51
    items = [(100, 700, 10, "4"), (140, 700, 10, "V"), (146.7, 698, 6.5, "DD"), (230, 700, 10, "Supply"),
             (100, 680, 10, "5"), (105.8, 684, 6, "1"), (140, 680, 10, "OUT"), (230, 680, 10, "Output"),
             (230, 660, 10, "Enable"), (100, 660, 10, "6"), (140, 660, 10, "EN")]
    lines = PT.layout_texts(_pdf(items))[1].splitlines()
    assert "4 VDD Supply" in lines and "5 OUT Output" in lines and "6 EN Enable" in lines, lines
    assert not any("51" in ln.split() for ln in lines), lines
    # ST3232: 'T1' with a lowered 'IN'. The ink of a '1' ends well before the character does, and the subscript
    # starts where the character ends; a raised footnote mark a space away from its word is not joined to it
    items = [(100, 700, 10, "11"), (140, 700, 10, "T1"), (152.2, 698, 6.5, "IN"), (230, 700, 10, "First transmitter input"),
             (100, 680, 10, "16"), (140, 680, 10, "VCC"), (163.5, 683, 6.5, "(1)"), (230, 680, 10, "Supply voltage")]
    lines = PT.layout_texts(_pdf(items))[1].splitlines()
    assert "11 T1IN First transmitter input" in lines, lines
    assert any(ln.split()[:2] == ["16", "VCC"] for ln in lines), lines


def test_a_drawings_labels_laid_out_do_not_agree_with_a_mirrored_read():
    if not _has_pdfium():
        return
    # an SO-8 drawn with its names outside and its numbers inside: 'VIN 1 8 VOUT' on one line of the page
    left, right = ["VIN", "GND", "EN", "FB"], ["VOUT", "SW", "BST", "PG"]
    items = []
    for k in range(4):
        y = 700 - 20 * k
        items += [(100, y, 10, left[k]), (150, y, 10, str(k + 1)), (200, y, 10, str(8 - k)), (230, y, 10, right[k])]
    pdf = _pdf(items)
    mirrored = [(8 - k, left[k]) for k in range(4)] + [(k + 1, right[k]) for k in range(4)]
    assert PT.check_pdf(pdf, mirrored, pin_count=8, blank=True)["status"] != "agreed"


def test_the_second_reading_never_sets_a_doubt_or_a_disagreement_aside():
    """Only a first reading that found no table at all is read again: its doubt (another column, another table), its
    disagreement and its unconfirmed no-connect pin stand whatever the laid-out page says."""
    pins = [(1, "IN"), (2, "GND"), (3, "EN"), (4, "NC"), (5, "OUT")]
    good = "PIN NAME FUNCTION\n1 IN Input\n2 GND Ground\n3 EN Enable\n4 NC No connection\n5 OUT Output\n"
    firsts = {
        "disagreed": "1 IN Input\n2 GND Ground\n5 EN Enable\n4 NC No connection\n3 OUT Output\n9 X\n8 Y\n",
        "doubt": "IN 1 3\nGND 2 2\nEN 3 1\nOUT 5 5\n",                       # another column gives other numbers
        "quiet": "1 IN Input\n2 GND Ground\n3 EN Enable\n5 OUT Output\n",    # no row for the pin called NC
    }
    saved = PT.page_texts, PT.layout_texts, PT.page_figures, PT.bar_rows
    try:
        PT.layout_texts = lambda data, limit=80: {1: good}
        PT.page_figures = lambda data, limit=80: []
        PT.bar_rows = lambda data, pages: {}
        for what, text in firsts.items():
            PT.page_texts = lambda data, limit=80, _t=text: {1: _t}
            first = PT.check({1: text}, pins, pin_count=5, blank=True)
            assert first["status"] != "agreed", (what, first)
            assert PT.check_pdf(b"%PDF", pins, pin_count=5, blank=True) == first, what
        PT.page_texts = lambda data, limit=80: {1: "IN\nGND\nEN\nNC\nOUT\n"}            # no table at all: read again
        v = PT.check_pdf(b"%PDF", pins, pin_count=5, blank=True)
        assert v["status"] == "agreed" and "laid out" in v["where"], v
        PT.layout_texts = lambda data, limit=80: {1: "PIN NAME\n" + firsts["disagreed"]}   # only an agreement is taken
        v = PT.check_pdf(b"%PDF", pins, pin_count=5, blank=True)
        assert v["status"] == "unchecked" and "laid out" not in str(v), v
    finally:
        PT.page_texts, PT.layout_texts, PT.page_figures, PT.bar_rows = saved


def _two_readings(first, laid, pins, **k):
    """check_pdf with the PDF's two readings given as texts: {page: text} as pypdf hands the pages over, and as they
    are laid out."""
    saved = PT.page_texts, PT.layout_texts, PT.page_figures, PT.bar_rows
    try:
        PT.page_texts = lambda data, limit=80: dict(first)
        PT.layout_texts = lambda data, limit=80: dict(laid)
        PT.page_figures = lambda data, limit=80: []
        PT.bar_rows = lambda data, pages: {}
        return PT.check_pdf(b"%PDF", pins, **k)
    finally:
        PT.page_texts, PT.layout_texts, PT.page_figures, PT.bar_rows = saved


# TI UCC27511 / UCC27512: page 1 draws both drivers in their circuits, page 2 is the pin table. Laid out, the drawings'
# labels run together into lines that are no table rows
DRAWN = ("IN+ 6 IN+ VDD 1 VOUT IN+ 1 IN+ IN- 6 VOUT\n5 IN- OUTH 2 2 GND GND 5\n4 GND OUTL 3 V+ 3 VDD OUT 4\n"
         "1 IN+ IN- 6 IN-\n6 IN+ VDD 1 VOUT\n2 GND GND 5\nIN- 5 IN- OUTH 2 4.5 V to 18 V\nV+ 3 VDD OUT 4\n4 GND OUTL 3\n")
TABLE = ("Pin Functions - UCC27511\nPIN\nI/O DESCRIPTION\nNO. NAME\n1 VDD I Bias supply input.\n2 OUTH O\n3 OUTL O\n"
         "4 GND - Ground: All signals referenced to this pin.\n5 IN- I\n6 IN+ I\n")
AS_WRITTEN = {1: "IN+\n6\nVDD\n1\nVOUT\nIN-\nOUTH\nOUTL\nGND\n", 2: "Pin Functions - UCC27511\n1VDD I\nof2 OUTH O\n3 OUTL O\n"}
UCC = [(1, "VDD"), (2, "OUTH"), (3, "OUTL"), (4, "GND"), (5, "IN-"), (6, "IN+")]


def test_only_a_pin_tables_page_is_read_as_it_is_laid_out():
    # the drawings' page has no table heading: it stays as the PDF handed it over, and the table's page agrees
    v = _two_readings(AS_WRITTEN, {1: DRAWN, 2: TABLE}, UCC, pin_count=6, blank=True)
    assert v["status"] == "agreed" and v["page"] == 2 and "laid out" in v["where"], v
    assert PT._table_pages({1: DRAWN, 2: TABLE}, UCC) == {2}
    # (laid out as well, the drawings' lines would name every pin, some with other numbers: a doubt about nothing)
    assert PT.check({1: DRAWN, 2: TABLE}, UCC, pin_count=6, blank=True)["status"] != "agreed"
    # a page that names the pins under no table heading is not laid out at all
    v = _two_readings(AS_WRITTEN, {1: DRAWN, 2: TABLE.replace("Pin Functions - UCC27511\nPIN\nI/O DESCRIPTION\nNO. NAME\n", "")},
                      UCC, pin_count=6, blank=True)
    assert v["status"] == "unchecked", v
    for what, wrong in _wrong_reads(UCC):
        v = _two_readings(AS_WRITTEN, {1: DRAWN, 2: TABLE}, wrong, pin_count=6, blank=True)
        assert v["status"] != "agreed", (what, wrong, v)


SIBLING = ("Pin Functions - UCC27512\nPIN\nI/O DESCRIPTION\nNO. NAME\n1 IN+ I Noninverting input\n"
           "2, 5 GND - Ground: All signals referenced to this pin.\n3 VDD I Bias supply input.\n"
           "4 OUT O Sourcing/sinking current output of driver.\n6 IN- I Inverting input\n")
UCC2 = [(1, "IN+"), (2, "GND"), (3, "VDD"), (4, "OUT"), (5, "GND"), (6, "IN-")]


def test_a_siblings_table_on_the_laid_out_page_needs_the_tables_title_to_name_this_part():
    # UCC27511's table and UCC27512's on one page: both lists are printed there, so the page alone does not say which
    # is this part's. The second reading is taken only when the part number is known and the table's title names it
    laid = {1: DRAWN, 2: TABLE + SIBLING}
    assert _two_readings(AS_WRITTEN, laid, UCC, pin_count=6, blank=True)["status"] == "unchecked"
    assert _two_readings(AS_WRITTEN, laid, UCC2, pin_count=6, blank=True)["status"] == "unchecked"
    v = _two_readings(AS_WRITTEN, laid, UCC, pin_count=6, part="UCC27511DBVR")
    assert v["status"] == "agreed" and v["page"] == 2, v
    assert _two_readings(AS_WRITTEN, laid, UCC2, pin_count=6, part="UCC27512DRSR")["status"] == "agreed"
    # the sibling's pin list for this part, and this part's for the sibling: the agreeing table is titled for the other
    assert _two_readings(AS_WRITTEN, laid, UCC2, pin_count=6, part="UCC27511DBVR")["status"] == "unchecked"
    assert _two_readings(AS_WRITTEN, laid, UCC, pin_count=6, part="UCC27512DRSR")["status"] == "unchecked"
    # two tables with no title that names a device: never settled, whatever the part
    bare = {1: DRAWN, 2: (TABLE + SIBLING).replace(" - UCC27511", "").replace(" - UCC27512", "")}
    assert _two_readings(AS_WRITTEN, bare, UCC, pin_count=6, part="UCC27511DBVR")["status"] == "unchecked"
    assert PT._rival_table(TABLE, UCC) is None and PT._rival_table(TABLE + SIBLING, UCC)


def test_a_laid_out_table_over_two_pages_is_checked_for_a_sibling_on_both():
    pins = [(1, "VIN"), (2, "GND"), (3, "EN"), (4, "FB"), (5, "PG"), (6, "BST"), (7, "SW"), (8, "VOUT")]
    one = "Pin Functions\nNO. NAME DESCRIPTION\n1 VIN Input supply\n2 GND Ground\n3 EN Enable input\n4 FB Feedback input\n"
    two = "Pin Functions (continued)\nNO. NAME DESCRIPTION\n5 PG Power good output\n6 BST Bootstrap\n7 SW Switch node\n8 VOUT Output\n"
    sibling = "Pin Functions - other device\nNO. NAME DESCRIPTION\n1 SW Switch node\n2 BST Bootstrap\n3 PG Power good\n4 VOUT Output\n"
    first = {1: "x\n", 2: "VIN\nGND\nEN\nFB\n", 3: "PG\nBST\nSW\nVOUT\n"}
    v = _two_readings(first, {1: "x", 2: one, 3: two}, pins, pin_count=8, blank=True)
    assert v["status"] == "agreed" and "pages 2 and 3" in v["where"] and "laid out" in v["where"], v
    for laid in ({1: "x", 2: one, 3: two + sibling}, {1: "x", 2: one + sibling, 3: two}):
        v = _two_readings(first, laid, pins, pin_count=8, blank=True)
        assert v["status"] == "unchecked", (laid, v)
    for what, wrong in _wrong_reads(pins):
        v = _two_readings(first, {1: "x", 2: one, 3: two}, wrong, pin_count=8, blank=True)
        assert v["status"] != "agreed", (what, wrong, v)


def test_another_packages_table_laid_out_is_still_a_doubt():
    # a second pin table (another package of the family) prints the same names with other numbers: read as laid out
    # too, and which table is this part's is not in the text
    other = ("Pin Functions - UCC27511 (DRS package)\nNO. NAME\n1 IN+ I\n2 IN- I\n3 GND -\n4 OUTL O\n5 OUTH O\n6 VDD I\n")
    first = {**AS_WRITTEN, 3: "Pin Functions\n1IN+ I\n"}
    v = _two_readings(first, {1: DRAWN, 2: TABLE, 3: other}, UCC, pin_count=6, blank=True)
    assert v["status"] == "unchecked", v
    assert PT._table_pages({1: DRAWN, 2: TABLE, 3: other}, UCC) == {2, 3}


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
