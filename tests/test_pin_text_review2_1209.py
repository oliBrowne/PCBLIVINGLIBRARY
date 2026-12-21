"""pin_text after the second review of the page read as it is laid out (2026-12-09, round 2).
Run:  python3 -m tests.test_pin_text_review2_1209

The second review made up more pages on which the laid-out reading (tests/test_pin_text_reading_1207.py) confirmed a
pin list that may not be the part's. Each finding has its pages here, and they must stay held:
  F1  two devices whose tables differ only by a NAME on one number (the fixed regulator's '4 BYP' and the adjustable
      one's '4 ADJ', '4 PG' and '4 FB'): the guard looked only for a name printed with another number, so either
      list agreed, whatever the part. A row that gives one of the read's numbers another name is a rival's row now:
      under a version heading, under a device line, in a table titled 'X Pin Functions', beside the table, on another
      page, or in the same table's other number column when that column prints the same pin numbers. A name that is
      not written in capitals ('4 Adj', '4 Bypass') is seen too, where its row is one of the table's by its place.
  D2  the sibling's table on the page before the part's own: only the agreeing page was looked at. Every page that
      holds a pin table is read with the same rules now.
  C   a footnote's mark glued to every name of the sibling's table ('IN+(1)') hid its rows from the guard.
  -   a page set aside for a rival said 'no pin table found' and the drawing check went on as if no table had been
      read. It is a doubt now, and it says which row.
  -   a kept answer read back after another thread had emptied the store raised a KeyError.
  F2  a pin table titled for another device of the family ('Pin Functions: TL072x' for TL071CDR) is refused only when
      the check is told the part number; its laid-out reading now looks for the part's own title on every page, not
      only on the pages it read again.
  -   a title that names a package ('Pin Functions: SC70 package') was taken for another device's title and its page
      left out of the comparison, in both readings.
What must still agree stands beside each: one table alone, a drawing's labels, a second table that only shortens the
names, a page footer, a heading."""
from ecadlib import pin_text as PT
from tests.test_pin_text_reading_1207 import _by_column, _has_pdfium, _pdf, _two_readings, _wrong_reads
from tests.test_pin_text_review_1209 import CHARGER, CHARGER_FIRST, L511, R512, SOT

FIRST = {1: "x\n", 2: "Pin Functions\nIN\nGND\nEN\nOUT\nBYP\nADJ\nFB\nPG\n"}         # as pypdf hands the table over


def _laid(text, pins, first=FIRST, **k):
    """check_pdf's verdict when the first reading finds no table and the pages laid out read `text` (page 2, or
    {page: text})."""
    return _two_readings(first, {1: "x", 2: text} if isinstance(text, str) else text, pins, **k)


# ---- F1: a sibling's table that gives one of the numbers another name --------------------------------------------------

WHAT = {"IN": "Supply input", "GND": "Ground", "EN": "Enable input", "OUT": "Output"}
IO = {"VDD": "P", "OUTH": "O", "OUTL": "O", "GND": "G", "IN-": "I", "IN+": "I", "OUT": "O"}        # (UCC27511's and UCC27512's pins)


def _ldo(four):
    return [(1, "IN"), (2, "GND"), (3, "EN"), (4, four), (5, "OUT")]


def _rows(four, row="{n} {nm} {what}"):
    return "".join(row.format(n=n, nm=nm, what=WHAT.get(nm, "see text")) + "\n" for n, nm in _ldo(four))


def _siblings(a, b):
    """The pages a datasheet may print two versions' tables on, the first with `a` on pin 4 and the second with `b`."""
    head = "NO. NAME DESCRIPTION\n"
    both = lambda row: _rows(a, row) + "Adjustable version\n" + _rows(b, row)
    return [
        ("a heading for each version", "Pin Functions\nFixed version\n" + head + _rows(a) + "Adjustable version\n" + head + _rows(b)),
        ("a device line over each", "Pin Functions\n" + head + "LDOX5205-3.3\n" + _rows(a) + "LDOX5205-ADJ\n" + _rows(b)),
        ("nothing between them", "Pin Functions\n" + head + _rows(a) + _rows(b)),
        ("titled 'X Pin Functions'", "LDOX5205 Pin Functions\n" + head + _rows(a) + "LDOX5206 Pin Functions\n" + head + _rows(b)),
        ("titled 'Pin Functions - X'", "Pin Functions - LDOX5205\n" + head + _rows(a) + "Pin Functions - LDOX5206\n" + head + _rows(b)),
        ("a type column before the names", "Pin Functions\nNO. I/O NAME DESCRIPTION\n" + both("{n} I {nm} {what}")),
        ("name first", "Pin Functions\nNAME NO. DESCRIPTION\n" + both("{nm} {n} {what}")),
        ("name first, a footnote's mark", "Pin Functions\nNAME NO. DESCRIPTION\n" + both("{nm} (1) {n} {what}")),
        ("a footnote's mark after the names", "Pin Functions\n" + head + both("{n} {nm} (1) {what}")),
        ("a dash column before the names", "Pin Functions\n" + head + both("{n} - {nm} {what}")),
        ("the second table name first", "Pin Functions\n" + head + _rows(a) + "Adjustable version\nNAME NO.\n" + _rows(b, "{nm} {n} {what}")),
        ("side by side", "Pin Functions\nNO. NAME I/O NO. NAME I/O\n"
         + "".join(f"{n} {x} I {n} {y} I\n" for (n, x), (_, y) in zip(_ldo(a), _ldo(b)))),
    ]


PAIRS = (("BYP", "ADJ"), ("PG", "FB"), ("BYP", "FB"), ("NR/SS", "FB"), ("NC", "ADJ"))


def test_a_sibling_that_gives_a_number_another_name_is_seen():
    """The fixed version's table and the adjustable one's on one page, every row the same but pin 4's name. Either
    list agreed with its table and the other table was not seen (review 2, F1). Which table is this part's is not in
    the rows: neither list agrees, whatever the part number, whichever table comes first."""
    for a, b in PAIRS + tuple((y, x) for x, y in PAIRS):
        for what, text in _siblings(a, b):
            for four in (a, b):
                for part in (None, "LDOX5205-3.3DBVR", "LDOX5206DBVR"):
                    v = _laid(text, _ldo(four), pin_count=5, blank=True, part=part)
                    assert v["status"] != "agreed", (a, b, what, four, part, v)


def test_each_of_those_tables_alone_is_still_read():
    """The pages above are held for their second table, not for their form: one table alone agrees with its own list
    and with no wrong one."""
    forms = (("NO. NAME DESCRIPTION", "{n} {nm} {what}"), ("NO. I/O NAME DESCRIPTION", "{n} I {nm} {what}"),
             ("NAME NO. DESCRIPTION", "{nm} {n} {what}"), ("NAME NO. DESCRIPTION", "{nm} (1) {n} {what}"),
             ("NO. NAME DESCRIPTION", "{n} {nm} (1) {what}"), ("NO. NAME DESCRIPTION", "{n} - {nm} {what}"))
    for four in ("BYP", "ADJ", "PG", "FB", "NR/SS"):
        for head, row in forms:
            text = "Pin Functions\nFixed version\n" + head + "\n" + _rows(four, row)
            v = _laid(text, _ldo(four), pin_count=5, blank=True)
            assert v["status"] == "agreed" and "laid out" in v["where"], (four, row, v)
            for bad, wrong in _wrong_reads(_ldo(four)):
                assert _laid(text, wrong, pin_count=5, blank=True)["status"] != "agreed", (four, row, bad)


def test_the_rival_is_said_and_it_is_a_doubt():
    """A page set aside for a rival came back as 'no pin table found in the text layer', with no doubt: the person
    read that there was no table, and the pinout drawing was checked next as if none had been read. It is a doubt
    that says what the page prints."""
    text = "Pin Functions\nFixed version\nNO. NAME DESCRIPTION\n" + _rows("BYP") + "Adjustable version\nNO. NAME DESCRIPTION\n" + _rows("ADJ")
    v = _laid(text, _ldo("BYP"), pin_count=5, blank=True)
    assert v["status"] == "unchecked" and v.get("doubt") and v.get("page") == 2, v
    assert "laid out" in v["why"] and "gives pin 4 another name" in v["why"] and "4 ADJ" in v["why"], v
    assert "which table is this part's is not in the text" in v["why"], v
    # a name with another number, as before, and now said
    v = _two_readings({1: "x\n", 2: "Pin Functions\nVDD\nIN+\nIN-\nGND\nOUT\n"},
                      {1: "x", 2: "Pin Functions - A\nNO. NAME\n" + "".join(f"{n} {nm}\n" for n, nm in L511)
                       + "Pin Functions - B\nNO. NAME\n" + "".join(f"{n} {nm}\n" for n, nm in R512)}, L511, pin_count=6, blank=True)
    assert v["status"] == "unchecked" and v.get("doubt") and "other numbers" in v["why"] and v.get("page") == 2, v


# One table, a number column for each version of the device (Micrel's MIC5205 prints it so), a dash where a version
# has no such pin. The two columns print the same pin numbers: the same package.
VERSIONS = ("Pin Description\nPin No. Pin No. Pin Name Pin Function\nFixed Adjustable\n1 1 IN Supply Input\n2 2 GND Ground\n"
            "3 3 EN Enable/Shutdown\n4 — BYP Reference Bypass\n— 4 ADJ Adjust Input\n5 5 OUT Regulator Output\n")


def test_a_number_column_for_each_version_is_not_settled():
    """'4 - BYP' and '- 4 ADJ' in one table whose two number columns print the very same pin numbers: the fixed and
    the adjustable version of one package. The column with a dash was taken for a package without that pin, and
    either list agreed (review 2, B2). A column that prints OTHER pin numbers is another package's, as before."""
    for four in ("BYP", "ADJ"):
        assert PT.check({2: VERSIONS}, _ldo(four), pin_count=5, blank=True)["status"] == "agreed"      # (the plain reading: as on main)
        for part in (None, "MICX5205-3.3YM5", "MICX5205YM5"):
            v = _laid(VERSIONS, _ldo(four), pin_count=5, blank=True, part=part)
            assert v["status"] != "agreed" and v.get("doubt") and "another column" in v["why"], (four, part, v)
    # with one version's rows only, the table is one device's
    one = VERSIONS.replace("— 4 ADJ Adjust Input\n", "")
    assert _laid(one, _ldo("BYP"), pin_count=5, blank=True)["status"] == "agreed"
    # Microchip's MCP73831: a DFN column (8 pins and the pad) and a SOT-23-5 column: two packages, other numbers
    v = _two_readings(CHARGER_FIRST, {1: "x", 2: CHARGER}, SOT, pin_count=5, blank=True)
    assert v["status"] == "agreed" and v["column"] == 1, v
    # two packages with as many pins each, numbered otherwise, one of them without the pin: not the same numbers on
    # the same rows, but the same set of numbers. Which column is this part's is not in the rows either
    two = ("Pin Functions\nNAME SOT-23 SC70\nIN 1 5\nGND 2 2\nEN 3 4\nNC 4 —\nFB — 3\nOUT 5 1\n")
    v = _laid(two, [(1, "IN"), (2, "GND"), (3, "EN"), (4, "NC"), (5, "OUT")], pin_count=5, blank=True)
    assert v["status"] != "agreed", v


# ---- F1 again: names that are not written in capitals ------------------------------------------------------------------

def _mixed(names, four):
    return [(1, names[0]), (2, names[1]), (3, names[2]), (4, four), (5, names[3])]


def _mixed_rows(names, four, row="{n} {nm} see text"):
    return "".join(row.format(n=n, nm=nm) + "\n" for n, nm in _mixed(names, four))


def _mixed_pages(names, a, b):
    """The two versions' tables of _siblings, with names as some makers print them: 'Vin', 'Adj', 'Bypass'."""
    head = "NO. NAME DESCRIPTION\n"
    rows = lambda four, row="{n} {nm} see text": _mixed_rows(names, four, row)
    return [
        ("a heading for each version", "Pin Functions\nFixed version\n" + head + rows(a) + "Adjustable version\n" + head + rows(b)),
        ("a device line over each", "Pin Functions\n" + head + "LDOX5205-3.3\n" + rows(a) + "LDOX5205-ADJ\n" + rows(b)),
        ("nothing between them", "Pin Functions\n" + head + rows(a) + rows(b)),
        ("a type column before the names", "Pin Functions\nNO. I/O NAME DESCRIPTION\n" + rows(a, "{n} I {nm} see text")
         + "Adjustable version\n" + rows(b, "{n} I {nm} see text")),
        ("name first", "Pin Functions\nNAME NO. DESCRIPTION\n" + rows(a, "{nm} {n} see text") + "Adjustable version\n"
         + rows(b, "{nm} {n} see text")),
        ("name first, nothing between them", "Pin Functions\nNAME NO. DESCRIPTION\n" + rows(a, "{nm} {n} see text")
         + rows(b, "{nm} {n} see text")),
        ("side by side", "Pin Functions\nNO. NAME I/O NO. NAME I/O\n"
         + "".join(f"{n} {x} I {n} {y} I\n" for (n, x), (_, y) in zip(_mixed(names, a), _mixed(names, b)))),
        ("a number column for each version", "Pin Description\nPin No. Pin No. Pin Name Pin Function\nFixed Adjustable\n"
         + "".join(f"{n} {n} {nm} see text\n" if n != 4 else f"4 — {a} see text\n— 4 {b} see text\n" for n, nm in _mixed(names, a))),
    ]


STYLES = (("IN", "GND", "EN", "OUT"), ("Vin", "Gnd", "En", "Vout"), ("Input", "Ground", "Enable", "Output"))
SMALL = (("Byp", "Adj"), ("Bypass", "Adjust"), ("Cbyp", "Vadj"), ("Rext", "Cext"), ("BYP", "Adj"), ("Adj", "BYP"), ("NC", "Adj"), ("Adj", "NC"))


def test_a_siblings_name_that_is_not_in_capitals_is_seen():
    """'4 Byp' and '4 Adj', '4 Bypass' and '4 Adjust', '4 Cbyp' and '4 Vadj': a name that is not written in capitals
    looked like a word of a sentence, and either list agreed (own finding while closing F1). Such a word is a pin's
    name where its row is one of the table's by its place: the table prints that number with no name of the read's,
    or the row stands next in number to a row that agrees."""
    for names in STYLES:
        for a, b in SMALL:
            first = {1: "x\n", 2: "Pin Functions\n" + "\n".join(names + (a, b)) + "\n", 3: "Pin Functions\n" + "\n".join(names + (a, b)) + "\n"}
            for what, text in _mixed_pages(names, a, b):
                for four in (a, b):
                    v = _two_readings(first, {1: "x", 2: text}, _mixed(names, four), pin_count=5, blank=True)
                    assert v["status"] != "agreed", (names, a, b, what, four, v)
            head = "Pin Functions\nNO. NAME DESCRIPTION\n"
            for four in (a, b):                          # on the next page
                v = _two_readings(first, {1: "x", 2: head + _mixed_rows(names, a), 3: head + _mixed_rows(names, b)},
                                  _mixed(names, four), pin_count=5, blank=True)
                assert v["status"] != "agreed" and v.get("doubt"), (names, a, b, four, v)
    # the pin that differs is the first or the last of the table
    for at in (0, 4):
        for a, b in (("Byp", "Adj"), ("Bypass", "Adjust")):
            pins = lambda x: [(n, x if n == at + 1 else nm) for n, nm in enumerate(("Vin", "Gnd", "En", "Sense", "Vout"), 1)]
            rows = lambda x, row: "".join(row.format(n=n, nm=nm) + "\n" for n, nm in pins(x))
            first = {1: "x\n", 2: "Pin Functions\nVin\nGnd\nEn\nSense\nVout\n" + a + "\n" + b + "\n"}
            for row in ("{n} {nm} see text", "{nm} {n} see text"):
                for between in ("Adjustable version\n", "") if row.startswith("{n}") else ("Adjustable version\n",):
                    for one, two in ((a, b), (b, a)):
                        text = "Pin Functions\nFixed version\n" + rows(one, row) + between + rows(two, row)
                        for x in (a, b):
                            v = _two_readings(first, {1: "x", 2: text}, pins(x), pin_count=5, blank=True)
                            assert v["status"] != "agreed", (at, row, between, one, two, x, v)


def test_a_table_with_names_in_small_letters_is_still_read():
    """What stands round such a table is no rival's row: a numbered heading, a list that says what each pin is for, a
    description that wraps onto a line starting with a number, a footer."""
    for names in STYLES[1:]:
        for four in ("Byp", "Bypass", "Adj"):
            pins = _mixed(names, four)
            first = {1: "x\n", 2: "Pin Functions\n" + "\n".join(names + (four,)) + "\n"}
            for head, row in (("NO. NAME DESCRIPTION", "{n} {nm} see text"), ("NAME NO. DESCRIPTION", "{nm} {n} see text"),
                              ("NO. I/O NAME DESCRIPTION", "{n} I {nm} see text")):
                table = "Pin Functions\n" + head + "\n" + _mixed_rows(names, four, row)
                for more in ("", "4 Detailed Description\nThe device regulates its output.\n", "2 Typical Application\n",
                             "Copyright 2016 Submit Documentation Feedback 3\n", "Rev 4 Page 3\n", "Note 1 Tie to ground.\n",
                             "1 Supply\n2 Return\n3 Control\n4 Reference\n5 Regulated\n", "8 Lead SOIC\n", "2 Wire bus\n",
                             "Pin 1 Index Area\n"):
                    v = _two_readings(first, {1: "x", 2: table + more}, pins, pin_count=5, blank=True)
                    assert v["status"] == "agreed" and "laid out" in v["where"], (names, four, row, more, v)
                # a description that wraps onto a line of its own, between two rows
                wrapped = table.replace(row.format(n=3, nm=names[2]) + "\n", row.format(n=3, nm=names[2]) + "\n2 Wire interface when high\n")
                v = _two_readings(first, {1: "x", 2: wrapped}, pins, pin_count=5, blank=True)
                assert v["status"] == "agreed", (names, four, row, v)
                for bad, wrong in _wrong_reads(pins):
                    assert _two_readings(first, {1: "x", 2: table}, wrong, pin_count=5, blank=True)["status"] != "agreed", (names, four, row, bad)


def test_what_may_be_a_name_in_small_letters():
    for word in ("Adj", "Byp", "Vout", "Vin", "Gnd", "Rext", "Cbyp", "Bypass", "Adjust", "Feedback", "Enable", "Vcc", "Sense+", "Out1"):
        assert PT._name_word(word), word
    for word in ("Pin", "Pins", "Table", "Figure", "Note", "Page", "Rev", "MHz", "Hz", "Ohms", "Volts", "Wire", "Lead", "Bit", "the", "see",
                 "output", "V", "A", "5", "3.3", "", "-", "Specifications12345", "(1)"):
        assert not PT._name_word(word), word


# ---- what is no rival ----------------------------------------------------------------------------------------------------

AMP_FIRST = {1: "x\n", 2: "Pin Functions\nGND\nIN-\nIN+\nOUT\nREF\nVS\n"}
AMP = ("Pin Configuration and Functions\nOUT 1 6 VS\nGND 2 5 REF\nIN+ 3 4 IN-\nNot to scale\nFigure 1. DBV Package 6-Pin SOT-23 Top View\n"
       "Table 1. Pin Functions\nPIN\nTYPE DESCRIPTION\nNAME SOT-23 SC70\nGND 2 2 Analog Ground\nIN- 4 5 Analog input Inverting input\n"
       "IN+ 3 4 Analog input Noninverting input\nOUT 1 6 Analog output Output voltage\nREF 5 1 Analog input Reference input\n"
       "VS 6 3 Analog Power supply\n4 Submit Document Feedback Copyright 2023\n")


def test_a_drawings_labels_name_the_number_they_stand_next_to():
    """A drawing's line 'OUT 1 6 VS' names pin 1 OUT and pin 6 VS (TI's INA181 page, laid out). Read by a symbol that
    leaves the output without a name (KiCad's), the line names no pin of the read: it is not a row that calls pin 6
    'OUT'. A line that calls pin 1 by the name the read gives pin 5 is one."""
    kicad = [(1, ""), (2, "GND"), (3, "+"), (4, "-"), (5, "REF"), (6, "V+")]
    v = _two_readings(AMP_FIRST, {1: "x", 2: AMP}, kicad, part="AMPX181A1IDBVR", package=("SOT-23-6",))
    assert v["status"] == "agreed" and "laid out" in v["where"], v
    v = _two_readings(AMP_FIRST, {1: "x", 2: AMP.replace("OUT 1 6 VS\n", "REF 1 6 VS\n")}, kicad, part="AMPX181A1IDBVR",
                      package=("SOT-23-6",))
    assert v["status"] != "agreed" and v.get("doubt"), v


PORTS = [(1, "VDD"), (2, "RA5"), (3, "RA4"), (4, "RA3/~{MCLR}/VPP"), (5, "RA2"), (6, "RA1/ICSPCLK"), (7, "RA0/ICSPDAT"), (8, "VSS")]
PORT_TABLE = ("Pin Description\nNO. NAME FUNCTION\n1 VDD Positive supply\n2 RA5 Port A bit 5\n3 RA4 Port A bit 4\n"
              "4 RA3/MCLR/VPP Master clear\n5 RA2 Port A bit 2\n6 RA1/ICSPCLK Programming clock\n7 RA0/ICSPDAT Programming data\n"
              "8 VSS Ground\n")
ALLOCATION = ("TABLE 1: 8-PIN ALLOCATION TABLE\nI/O 8-Pin Timers PWM\nRA0 7 — PWM2\nRA1 6 — PWM1\nRA2 5 T0CKI PWM3\nRA3 4 T1G —\n"
              "RA4 3 T1G PWM2\nRA5 2 T1CKI PWM1\nVDD 1 — —\nVSS 8 — —\n")
PORT_FIRST = {1: "x\n", 2: "Pin Description\nVDD\nRA5\nRA4\nRA2\nVSS\n"}


def test_a_second_table_that_shortens_the_names_is_no_rival():
    """Microchip's PIC12F1572 prints an allocation table under the pinout: 'RA0 7', where the read calls pin 7
    'RA0/ICSPDAT'. A name that is one of the names the read gives that number is the same pin. Another name is not."""
    v = _two_readings(PORT_FIRST, {1: "x", 2: PORT_TABLE + ALLOCATION}, PORTS, pin_count=8, blank=True)
    assert v["status"] == "agreed" and "laid out" in v["where"], v
    for other in ("RB0 7 — PWM2", "ICSPCLK 7 — PWM2", "RA 7 — PWM2"):
        v = _two_readings(PORT_FIRST, {1: "x", 2: PORT_TABLE + ALLOCATION.replace("RA0 7 — PWM2", other)}, PORTS, pin_count=8, blank=True)
        assert v["status"] != "agreed", (other, v)
    assert PT._name_parts("RA0/ICSPDAT") == {"RA0ICSPDAT", "RA0", "ICSPDAT"}
    assert PT._name_parts("SDA (MOSI)") == {"SDA(MOSI)", "SDA", "MOSI"} and PT._name_parts("OUT A") == {"OUTA"}


LINES = [(1, "C1+"), (2, "V+"), (3, "C1-"), (4, "GND"), (5, "T1OUT"), (6, "R1IN"), (7, "VCC"), (8, "V-")]
LINE_FIRST = {1: "x\n", 2: "Pin description\nC1+\nV+\nC1-\nGND\nT1OUT\nR1IN\nVCC\nV-\n"}


def _line_table(row="{n} {nm} see text"):
    return "".join(row.format(n=n, nm=nm) + "\n" for n, nm in LINES)


def test_a_heading_a_footer_and_a_wrapped_row_are_no_rows_of_a_rival():
    """What stands round a real pin table laid out: the section's numbered heading ('1 Pin configuration', ST's
    ST3232), the page's footer ('DocID8784 Rev 7 3/14'; Diodes' 'AP2125 2 of 25 May 2016'), a caption, a description
    that starts with a number and a unit, a row whose name the layout put on another line. None gives a pin
    another name."""
    for head, row, around in (
            ("Pin n° Symbol Name and function", "{n} {nm} see text",
             ("1 Pin configuration\nFigure 1. Pin connection\n", "DocID1234 Rev 7 3/14\n")),
            ("Pin n° Symbol Name and function", "{n} {nm} see text", ("LINEX232 Pin configuration\n", "LINEX232 2 of 25 May 2016\n")),
            ("Symbol Pin Name and function", "{nm} {n} see text", ("TABLE 2 PIN ASSIGNMENT\n", "LINEX232 2 of 25 May 2016\n")),
            ("Symbol Pin Name and function", "{nm} {n} see text", ("FIGURE 2 TOP VIEW\n", "Document Number: 12345 Rev. 4\n")),
            ("Symbol Pin Name and function", "{nm} {n} see text", ("", "3 I/O Channel 4 in/out\nCH A4\n")),
            ("Pin n° Symbol Name and function", "{n} {nm} see text", ("", "5 V CMOS logic levels\n2 MHz PWM operation\n")),
    ):
        text = around[0] + "Table 2. Pin description\n" + head + "\n" + _line_table(row) + around[1]
        v = _two_readings(LINE_FIRST, {1: "x", 2: text}, LINES, pin_count=8, blank=True)
        assert v["status"] == "agreed" and "laid out" in v["where"], (text, v)
    # a row of the same form that calls a pin otherwise is one
    for head, row, extra in (("Pin n° Symbol Name and function", "{n} {nm} see text", "4 SHDN see text\n"),
                             ("Symbol Pin Name and function", "{nm} {n} see text", "SHDN 4 see text\n"),
                             ("Pin n° Type Symbol Name and function", "{n} I {nm} see text", "4 I SHDN see text\n")):
        text = "Table 2. Pin description\n" + head + "\n" + _line_table(row) + extra
        v = _two_readings(LINE_FIRST, {1: "x", 2: text}, LINES, pin_count=8, blank=True)
        assert v["status"] != "agreed", (text, v)


def test_what_looks_like_a_pins_name():
    for word in ("ADJ", "BYP", "FB", "PG", "NC", "1OUT", "IN+", "IN-", "/CS", "CS#", "nRESET", "xSHDN", "VCC", "A0", "NR/SS",
                 "~{MCLR}", "V+", "RA0", "OUT(1)", "P1.0", "1A", "2Y"):
        assert PT._pin_like(word), word
    for word in ("Pin", "pin", "October", "page", "DocID8784", "2022", "3/14", "V", "A", "5", "to", "of", "Output", "kV", "MHz",
                 "mA", "", "-", "—", "(1)", "see", "Rev", "3.3V", "2.5"):
        assert not PT._pin_like(word), word


# ---- D2: the other pages that hold a pin table ---------------------------------------------------------------------------

GARBLED = {1: "title", 4: "Pin Functions\nIN+ GND\n", 5: "Pin Functions\nVDD OUTH\n", 6: "Pin Functions (continued)\nGND IN-\n"}


def _pages(t4, t5):
    """UCC27512's table on page 4, UCC27511's own over pages 5 and 6."""
    sibling = f"{t4}\nNO. NAME I/O DESCRIPTION\n" + "".join(f"{n} {nm} {IO[nm]} x\n" for n, nm in R512)
    one = f"{t5}\nNO. NAME I/O DESCRIPTION\n1 VDD P supply\n2 OUTH O source\n3 OUTL O sink\n"
    two = "Pin Functions (continued)\nNO. NAME I/O DESCRIPTION\n4 GND G ground\n5 IN- I inverting\n6 IN+ I noninverting\n"
    return {1: "title", 4: sibling, 5: one, 6: two}


def test_a_siblings_table_on_another_page_is_seen():
    """The sibling's table on the page BEFORE the part's own, which runs over two pages: the sibling's page names
    only some of the part's pins, so it was no conflict, and the guard read the agreeing pages only (review 2, D2).
    Either list agreed, whatever the part. Every page that holds a pin table is read now."""
    for t4, t5 in (("Pin Functions - DRS package", "Pin Functions"), ("Pin Functions", "Pin Functions"),
                   ("UCC27512 Pin Functions", "UCC27511 Pin Functions")):
        for pins in (L511, R512):
            for part in (None, "UCC27511DBVR", "UCC27512DRSR"):
                v = _two_readings(GARBLED, _pages(t4, t5), pins, pin_count=6, blank=True, part=part)
                assert v["status"] != "agreed" and v.get("doubt"), (t4, pins, part, v)
    v = _two_readings(GARBLED, _pages("Pin Functions", "Pin Functions"), L511, pin_count=6, blank=True)
    assert "page 4 holds a pin table too" in v["why"] and v["page"] == 5, v
    # the part's own two pages alone agree
    alone = {pg: t for pg, t in _pages("Pin Functions", "Pin Functions").items() if pg != 4}
    v = _two_readings({pg: t for pg, t in GARBLED.items() if pg != 4}, alone, L511, pin_count=6, blank=True)
    assert v["status"] == "agreed" and "pages 5 and 6" in v["where"], v
    # Titles that name the devices ('Pin Functions: UCC27512'): another page titled for other devices only is left
    # out when the part number is given and the agreeing table is titled for this part, as check() leaves such a
    # page out of its conflicts (TI's TL07x: a page for each device). With no part number, or the other device's,
    # nothing is settled.
    titled = _pages("Pin Functions: UCC27512", "Pin Functions: UCC27511")
    v = _two_readings(GARBLED, titled, L511, pin_count=6, blank=True, part="UCC27511DBVR")
    assert v["status"] == "agreed" and "pages 5 and 6" in v["where"], v
    for pins, part in ((L511, None), (L511, "UCC27512DRSR"), (R512, None), (R512, "UCC27511DBVR")):
        v = _two_readings(GARBLED, titled, pins, pin_count=6, blank=True, part=part)
        assert v["status"] != "agreed" and v.get("doubt"), (pins, part, v)


def test_a_title_that_names_a_package_is_not_another_devices_title():
    """'Pin Functions: SC70 package' on the next page may head this part's own other package: what the title names
    looks like a device's name ('SC70', 'SOT23', 'SOIC14'), so with the part number given the page was left out as
    another device's table, in both readings (on main too: the plain reading's conflicts). A package's name is no
    device's; a sibling device's title still settles it."""
    other = [(n, nm) for (n, _), (_, nm) in zip(L511, reversed(L511))]            # the same names, the other way round
    table = lambda title, pins: f"Pin Functions: {title}\nNO. NAME I/O DESCRIPTION\n" + "".join(f"{n} {nm} {IO[nm]} x\n" for n, nm in pins)
    first = {1: "title", 2: "Pin Functions\nVDD OUTH\n", 3: "Pin Functions\nGND IN-\n"}
    for title in ("SC70 package", "SC70", "SOT23-6", "TO220", "SOIC14", "TSSOP14 package", "SOT25", "QFN16", "DCK package"):
        pages = {1: "title", 2: table("UCC27511", L511), 3: table(title, other)}
        for v in (PT.check(pages, L511, pin_count=6, part="UCC27511DCKR", blank=True),
                  _two_readings(first, pages, L511, pin_count=6, part="UCC27511DCKR", blank=True)):
            assert v["status"] == "unchecked" and v.get("doubt"), (title, v)
    pages = {1: "title", 2: table("UCC27511", L511), 3: table("UCC27512", other)}
    for v in (PT.check(pages, L511, pin_count=6, part="UCC27511DCKR", blank=True),
              _two_readings(first, pages, L511, pin_count=6, part="UCC27511DCKR", blank=True)):
        assert v["status"] == "agreed", v
    for word in ("SC70", "SOT23", "SOT25", "TO220", "TO220AB", "SOIC14", "TSSOP14", "QFN16", "DFN10", "SOT223"):
        assert PT._package_name(word), word
    for word in ("UCC27511", "TL071", "TLV9002", "LMV321", "SC16IS750", "SN74AHCT125", "MCP3008", "AP2125K"):
        assert not PT._package_name(word), word


def test_a_version_with_another_name_on_another_page_is_seen():
    """F1 over two pages: the fixed version's table on one page, the adjustable one's on the next."""
    head = "Pin Functions\nNO. NAME DESCRIPTION\n"
    first = {1: "x\n", 2: FIRST[2], 3: FIRST[2]}
    for a, b in (("BYP", "ADJ"), ("ADJ", "BYP"), ("PG", "FB")):
        for four in (a, b):
            v = _two_readings(first, {1: "x", 2: head + _rows(a), 3: head + _rows(b)}, _ldo(four), pin_count=5, blank=True)
            assert v["status"] != "agreed" and v.get("doubt"), (a, b, four, v)
    # the same table printed again on the next page is the same table, and a page that only has the heading is none
    for other in (head + _rows("BYP"), "Pin Functions\nsee the table on the page before\n", "x\n"):
        v = _two_readings(first, {1: "x", 2: head + _rows("BYP"), 3: other}, _ldo("BYP"), pin_count=5, blank=True)
        assert v["status"] == "agreed", (other, v)
    # another package's table on the next page, these names on other numbers: a bigger one's too
    for other in ("".join(f"{6 - n} {nm} x\n" for n, nm in _ldo("BYP")), "".join(f"{n + 3} {nm} x\n" for n, nm in _ldo("BYP"))):
        for count in (5, None):
            v = _two_readings(first, {1: "x", 2: head + _rows("BYP"), 3: head + other}, _ldo("BYP"), pin_count=count, blank=True)
            assert v["status"] != "agreed", (other, count, v)


# ---- C: a footnote's mark glued to the sibling's names ---------------------------------------------------------------------

def test_a_footnotes_mark_glued_to_the_siblings_names_does_not_hide_them():
    """The page laid out glues a raised '(1)' to the name before it: 'IN+(1)'. With the mark on every name of the
    sibling's table, none of its rows named a pin of the read, and the part's list agreed (review 2, C1 and C2)."""
    head = "Pin Configuration and Functions\nPin Functions\n"
    first = {1: "x\n", 2: "Pin Functions\nVDD\nIN+\nIN-\nGND\nOUTH\nOUTL\n"}
    stacked = (head + "UCCX7511\nNO. NAME I/O\n" + "".join(f"{n} {nm} {IO[nm]}\n" for n, nm in L511)
               + "UCCX7512\nNO. NAME I/O\n" + "".join(f"{n} {nm}(1) {IO[nm]}\n" for n, nm in R512))
    beside = head + "NO. NAME I/O NAME NO. I/O\n" + "".join(f"{a[0]} {a[1]} {IO[a[1]]} {b[1]}(1) {b[0]} {IO[b[1]]}\n"
                                                           for a, b in zip(L511, R512))
    for what, text in (("one under the other", stacked), ("side by side", beside)):
        for part in (None, "UCCX7511DBVR", "UCCX7512DRSR"):
            v = _two_readings(first, {1: "x", 2: text}, L511, pin_count=6, blank=True, part=part)
            assert v["status"] != "agreed", (what, part, v)
    assert PT._unmarked("IN+(1)") == "IN+" and PT._unmarked("GND(12)") == "GND" and PT._unmarked("(1)") == "(1)"
    assert PT._unmarked("IO(3") == "IO(3" and PT._unmarked("VDD") == "VDD"
    # a read whose own names end in a bracketed number is compared as it is written, too
    io = [(1, "IO(1)"), (2, "IO(2)"), (3, "GND"), (4, "VCC")]
    table = "Pin Functions\nNO. NAME\n1 IO(1)\n2 IO(2)\n3 GND\n4 VCC\n"
    first = {1: "x\n", 2: "Pin Functions\nGND\nVCC\n"}
    assert _two_readings(first, {1: "x", 2: table}, io, pin_count=4, blank=True)["status"] == "agreed"
    swapped = table + "Pin Functions - other\nNO. NAME\n1 IO(2)\n2 IO(1)\n3 GND\n4 VCC\n"
    assert _two_readings(first, {1: "x", 2: swapped}, io, pin_count=4, blank=True)["status"] != "agreed"


# ---- a kept answer and a store that is emptied meanwhile -----------------------------------------------------------------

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


# ---- F2: the part number, and a table titled for another device of the family ----------------------------------------------

# TI's TL07x: one page for each device's table, titled 'Table 4-1. Pin Functions: TL071x', '... TL072x'
SINGLE = ("Table 4-1. Pin Functions: TL071x\nPIN\nNAME NO. I/O DESCRIPTION\nIN- 2 I Inverting input\nIN+ 3 I Noninverting input\n"
          "NC 8 - Do not connect\nNULL1 1 - Input offset adjustment\nNULL2 5 - Input offset adjustment\nOUT 6 O Output\n"
          "VCC- 4 - Power supply\nVCC+ 7 - Power supply\n")
DUAL = ("Table 4-3. Pin Functions: TL072x\nPIN\nNAME NO. I/O DESCRIPTION\n1IN- 2 I Inverting input\n1IN+ 3 I Noninverting input\n"
        "1OUT 1 O Output\n2IN- 6 I Inverting input\n2IN+ 5 I Noninverting input\n2OUT 7 O Output\nVCC- 4 - Power supply\n"
        "VCC+ 8 - Power supply\n")
TL072 = [(1, "1OUT"), (2, "1IN-"), (3, "1IN+"), (4, "VCC-"), (5, "2IN+"), (6, "2IN-"), (7, "2OUT"), (8, "VCC+")]
TL071 = [(1, "NULL1"), (2, "IN-"), (3, "IN+"), (4, "VCC-"), (5, "NULL2"), (6, "OUT"), (7, "VCC+"), (8, "NC")]
FAMILY = {1: "TL07xx Low-Noise FET-Input Operational Amplifiers\n", 3: SINGLE, 5: DUAL}
LOST = {1: FAMILY[1], 3: "Pin Functions\nIN-\nIN+\nNC\nOUT\nVCC-\nVCC+\n", 5: "Pin Functions\n1IN-\n1IN+\n1OUT\n2IN-\n2IN+\n2OUT\nVCC-\nVCC+\n"}


def _read_pdf(texts, pins, laid=None, **k):
    return _two_readings(texts, laid or texts, pins, **k)


def test_the_duals_table_does_not_confirm_the_single_when_the_part_is_given():
    """A read of the single op-amp TL071CDR that took the dual's table ('Pin Functions: TL072x'): the list agrees with
    that table. Told the part number, the check refuses it, for the family titles another table for TL071 (review
    2, F2: read_confirmed did not pass the part number). The dual's own list for the dual agrees."""
    for texts, laid in ((FAMILY, None), (LOST, FAMILY)):               # read plainly, and as the pages are laid out
        v = _read_pdf(texts, TL072, laid, pin_count=8, blank=True, part="TL071CDR")
        assert v["status"] == "unchecked" and v.get("doubt") and "TL071" in v["why"] and v.get("page") == 5, (laid is None, v)
        v = _read_pdf(texts, TL072, laid, pin_count=8, blank=True, part="TL072CDR")
        assert v["status"] == "agreed" and v["page"] == 5 and v["pins"] == 8, (laid is None, v)
        v = _read_pdf(texts, TL071, laid, pin_count=8, blank=True, part="TL071CDR")
        assert v["status"] == "agreed" and v["page"] == 3, (laid is None, v)
        v = _read_pdf(texts, TL071, laid, pin_count=8, blank=True, part="TL072CDR")
        assert v["status"] != "agreed" and v.get("doubt"), (laid is None, v)
    # with no part number the check cannot tell (each page titles one device): what read_confirmed's call got
    assert _read_pdf(FAMILY, TL072, pin_count=8, blank=True)["status"] == "agreed"


def test_the_parts_own_title_is_looked_for_on_every_page_laid_out():
    """The laid-out reading read again only the pages that name half of the read's pins. The sibling's list names few
    of the part's own page, so that page stayed as pypdf gave it, its title lost, and 'Pin Functions: UCC27512'
    confirmed UCC27511DBVR. The titles of every page laid out count now."""
    titled = _pages("Pin Functions: UCC27512", "Pin Functions: UCC27511")
    for part, pins in (("UCC27511DBVR", R512), ("UCC27512DRSR", L511)):
        v = _two_readings(GARBLED, titled, pins, pin_count=6, blank=True, part=part)
        assert v["status"] != "agreed" and v.get("doubt"), (part, v)
    # the rule by itself: check() is given the other pages' texts to look for titles in
    one = {4: titled[4]}
    assert PT.check(one, R512, pin_count=6, blank=True, part="UCC27511DBVR")["status"] == "agreed"
    v = PT.check(one, R512, pin_count=6, blank=True, part="UCC27511DBVR", titles=titled)
    assert v["status"] == "unchecked" and v.get("doubt") and "UCC27511" in v["why"], v
    assert PT.check(one, R512, pin_count=6, blank=True, part="UCC27512DRSR", titles=titled)["status"] == "agreed"
    assert PT.check(one, R512, pin_count=6, blank=True, titles=titled)["status"] == "agreed"      # (no part: titles of other pages say nothing)


# ---- the same on PDF bytes -------------------------------------------------------------------------------------------------

def _cell_by_cell(tables, top=700):
    """A page of pin tables (heading, [(name, number, I/O, description)]), each written column by column (_by_column),
    so that pypdf hands over every name, then every number: no line has a pin's name and its number."""
    items = [(72, top + 60, 12, "Pin Functions")]
    for heading, rows in tables:
        items += [(72, top + 40, 10, heading)] + _by_column(rows, top=top)
        top -= 20 * len(rows) + 70
    return _pdf(items)


def test_two_versions_tables_in_a_pdf_written_cell_by_cell_are_not_settled():
    """The same on PDF bytes: pypdf gives the cells column by column, the page laid out gives the rows."""
    if not _has_pdfium():
        return
    rows = lambda four: [(nm, str(n), "I", WHAT.get(nm, "see text")) for n, nm in _ldo(four)]
    one = _cell_by_cell([("Fixed version", rows("BYP"))])
    v = PT.check_pdf(one, _ldo("BYP"), pin_count=5, blank=True)
    assert v["status"] == "agreed" and "laid out" in v["where"], v
    two = _cell_by_cell([("Fixed version", rows("BYP")), ("Adjustable version", rows("ADJ"))])
    for four in ("BYP", "ADJ"):
        for part in (None, "LDOX5205-3.3DBVR", "LDOX5206DBVR"):
            v = PT.check_pdf(two, _ldo(four), pin_count=5, blank=True, part=part)
            assert v["status"] == "unchecked" and v.get("doubt") and "another name" in v["why"], (four, part, v)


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
