"""pin_text: a row that names a range of pins, a row glued to the line above, and a table that runs onto the next page
(analysis of real parts, 2026-12-15).

1. Nexperia's 74HC157 prints "1I0 to 4I0  2, 5, 11, 14": four names, four numbers on one row. The text check read the
   two ends only (and either end with any of the four numbers), so the part scored "9 of 15" and was held.
2. TI's TPD2E2U06 prints the IO2 row on the end of the IO1 row's description ("...as possible.IO2 5 2 I/O"): 2 of 3.
3. NXP's PCA9685 table runs from one page onto the next, with a TSSOP28 and an HVQFN28 column: not read.

Every page text below is a short stand-in written for the test, not the maker's text."""
from ecadlib import pin_text as PT

HC157 = [("1", "S"), ("2", "1I0"), ("3", "1I1"), ("4", "1Y"), ("5", "2I0"), ("6", "2I1"), ("7", "2Y"), ("8", "GND"),
         ("9", "3Y"), ("10", "3I1"), ("11", "3I0"), ("12", "4Y"), ("13", "4I1"), ("14", "4I0"), ("15", "E"),
         ("16", "VCC")]
HC157_TABLE = ("Table 2. Pin description\nSymbol Pin Description\nS 1 data select input\n"
               "1I0 to 4I0 2, 5, 11, 14 inputs from source 0\n1I1 to 4I1 3, 6, 10, 13 inputs from source 1\n"
               "1Y to 4Y 4, 7, 9, 12 outputs\nGND 8 ground (0 V)\nE 15 enable input (active LOW)\nVCC 16 supply voltage\n")


def _hc157(text, pins=HC157):
    return PT.check({3: text}, pins, pin_count=16)


def test_a_range_of_names_with_one_number_each_agrees():
    v = _hc157(HC157_TABLE)
    assert v["status"] == "agreed" and v["pins"] == 16 and v["column"] == 0, v
    # the bar over E, when the symbol has it, is still settled as before: by a bar drawn over that row's name
    barred = [(n, "~{E}" if nm == "E" else nm) for n, nm in HC157]
    assert PT.check({3: HC157_TABLE}, barred, pin_count=16)["status"] == "unchecked"
    drawn = {3: [[(0.0, "E", True), (20.0, "15", False)]]}
    v = PT.check({3: HC157_TABLE}, barred, pin_count=16, bars=lambda pages: drawn)
    assert v["status"] == "agreed", v
    # other spellings of a range: a dash between the names, or in one word; a two-column table with a dash column
    assert _hc157(HC157_TABLE.replace("1Y to 4Y", "1Y - 4Y"))["status"] == "agreed"
    assert _hc157(HC157_TABLE.replace("1Y to 4Y", "1Y–4Y"))["status"] == "agreed"
    rows = PT._rows("D0 to D3 2, 3, 4, 5 — 12, 13, 14, 15 data\nD4 6 — 16 data\n")
    assert [(c[0], [x for _, x in n]) for c, n in rows] == [
        ("D0", ["2", "", "12"]), ("D1", ["3", "", "13"]), ("D2", ["4", "", "14"]), ("D3", ["5", "", "15"]),
        ("D4", ["6", "", "16"])]


def test_each_name_of_a_range_takes_its_own_number():
    # the read swaps the ends of a range: before, 1I0 and 4I0 each 'agreed' (both numbers are on the row)
    swapped = [(n, {"1I0": "4I0", "4I0": "1I0"}.get(nm, nm)) for n, nm in HC157]
    v = _hc157(HC157_TABLE, swapped)
    assert v["status"] == "disagreed", v
    inner = [(n, {"2I0": "3I0", "3I0": "2I0"}.get(nm, nm)) for n, nm in HC157]
    assert _hc157(HC157_TABLE, inner)["status"] == "disagreed"


def test_a_range_is_not_written_out_unless_it_reads_one_way():
    assert _hc157(HC157_TABLE)["status"] == "agreed"            # (the table as printed: written out)
    bad = {
        "fewer numbers than names": ("1Y to 4Y 4, 7, 9, 12", "1Y to 4Y 4, 7, 9"),
        "more numbers than names": ("1Y to 4Y 4, 7, 9, 12", "1Y to 4Y 4, 7, 9, 12, 13"),
        "numbers out of order": ("1Y to 4Y 4, 7, 9, 12", "1Y to 4Y 4, 9, 7, 12"),
        "names running down": ("1Y to 4Y 4, 7, 9, 12", "4Y to 1Y 4, 7, 9, 12"),
        "two parts of the names differ": ("1I1 to 4I1 3, 6, 10, 13", "1I0 to 4I1 3, 6, 10, 13"),
        "a ball name, not a number": ("1Y to 4Y 4, 7, 9, 12", "1Y to 4Y 4, 7, 9, A2"),
    }
    for why, (old, new) in bad.items():
        text = HC157_TABLE.replace(old, new)
        assert text != HC157_TABLE, why
        assert _hc157(text)["status"] != "agreed", why
        row = [ln for ln in text.splitlines() if ln.startswith(new)][0]
        assert len(PT._rows(row)) == 1, why                     # the row is left as one row, as before
    assert PT._name_series("D00", "D07") is None and PT._name_series("A", "B") is None
    assert PT._name_series("1", "3") is None and len(PT._rows("1 - 3 4, 5, 6 data")) == 1
    assert PT._name_series("VIN", "VIN") is None and PT._name_series("LED0", "LED15")[-1] == "LED15"


def test_a_disagreement_is_still_one():
    # a range row whose counts differ stays as it was (4Y on it with any of its numbers, as before), and the read's
    # GND=7 is still a disagreement, before and after
    pins = [("1", "S"), ("7", "GND"), ("16", "VCC"), ("15", "E"), ("4", "1Y"), ("9", "4Y")]
    text = HC157_TABLE.replace("1Y to 4Y 4, 7, 9, 12", "1Y to 4Y 4, 7, 9")
    v = PT.check({3: text}, pins)
    assert v["status"] == "disagreed" and v["why"] == "page 3 prints GND=7 with other numbers", v
    # and on the table as printed, the same read is a disagreement too (4Y=9 is now one too)
    v = PT.check({3: HC157_TABLE}, pins)
    assert v["status"] == "disagreed" and "GND=7" in v["why"] and "4Y=9" in v["why"], v


TPD = [("1", "IO1"), ("2", "IO2"), ("3", "GND")]
TPD_TABLE = ("Pin Functions\nPIN\nI/O DESCRIPTION\nNAME DRL DCK\n"
             "IO1 3 1 I/O IO1 and IO2 are the protected lines. Route them to the\n"
             "signal lines close to the connector.IO2 5 2 I/O\n"
             "NC 1, 2 — - Not connected inside.\nGND 4 3 G Ground.\n")


def test_a_row_glued_to_the_line_above_agrees():
    v = PT.check({3: TPD_TABLE}, TPD, pin_count=3)
    assert v["status"] == "agreed" and v["column"] == 1 and v["pins"] == 3, v
    # the IO2 row read from the glued line, and nothing else read differently
    assert any(c[-4:] == ["IO2", "5", "2", "I/O"] for c, _ in PT._rows(TPD_TABLE))


def test_a_glued_row_with_other_numbers_does_not_agree():
    assert PT.check({3: TPD_TABLE}, TPD, pin_count=3)["status"] == "agreed"
    swapped = [("1", "IO2"), ("2", "IO1"), ("3", "GND")]
    assert PT.check({3: TPD_TABLE}, swapped, pin_count=3)["status"] != "agreed"
    # a name that starts its own word after a full stop is the only one split off: 'e.g.VCC' is not
    assert PT._GLUED.match("connector.IO2") and not PT._GLUED.match("g.VCC")


PCA = [("1", "A0"), ("2", "A1"), ("3", "A2"), ("4", "VSS"), ("5", "LED0"), ("6", "LED1"), ("7", "OE"), ("8", "VDD")]
PAGE_A = ("6.2 Pin description\nTable 3. Pin description\nSymbol Pin Type Description\nTSSOP8 HVQFN8\n"
          "A0 1 7 I address input 0\nA1 2 8 I address input 1\nA2 3 1 I address input 2\nVSS 4 2 power ground\n")
PAGE_B = ("7. Functional description\nThe device has three address pins.\n"
          "LED0 5 3 O LED driver 0\nLED1 6 4 O LED driver 1\nOE 7 5 I output enable\nVDD 8 6 power supply\n"
          "Table 3. Pin description ...continued\nSymbol Pin Type Description\nTSSOP8 HVQFN8\n")


def test_a_table_onto_the_next_page_takes_the_column_its_header_names():
    v = PT.check({6: PAGE_A, 7: PAGE_B}, PCA, package=["Package_SO:TSSOP-8_4.4x3mm_P0.65mm"])
    assert v["status"] == "agreed" and v["column"] == 0 and v["page"] == 6, v
    assert "TSSOP8 column" in v["where"] and "pages 6 and 7" in v["where"], v
    # no package known, or a package the header does not name: which column is this part's is not in the text
    assert PT.check({6: PAGE_A, 7: PAGE_B}, PCA)["status"] != "agreed"
    assert PT.check({6: PAGE_A, 7: PAGE_B}, PCA, package=["SOIC-8_3.9x4.9mm"])["status"] != "agreed"
    # the HVQFN column's own numbers, read for a TSSOP part: not agreed
    qfn = [(str(q), nm) for q, (_, nm) in zip([7, 8, 1, 2, 3, 4, 5, 6], PCA)]
    assert PT.check({6: PAGE_A, 7: PAGE_B}, qfn, package=["TSSOP-8"])["status"] != "agreed"
    # pages that do not follow one another are not one table
    assert PT.check({6: PAGE_A, 8: PAGE_B}, PCA, package=["TSSOP-8"])["status"] != "agreed"
    assert PT._family("TSSOP28") == "TSSOP" and PT._family("HVQFN28") == "HVQFN" and PT._family("AB12") == ""

