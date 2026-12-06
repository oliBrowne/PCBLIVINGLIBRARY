"""pin_text: what a row of the PDF's own text may confirm (diagnosis 2026-12-06, D2 / E1 / E2).
Run:  python3 -m tests.test_pin_text_rows_1206

Every named pin must still agree, on its own number, in one table: these rules only read more tables correctly."""
from ecadlib import pin_text as PT

# BUK9Y4R4-40E (Nexperia LFPAK56): page 1 is the quick reference data, page 2 the pinning table, which gives the
# mounting base as 'mb D mounting base; connected to drain' (no pin number)
BUK_P1 = """Quick reference data
Symbol Parameter Conditions Min Typ Max Unit
VDS drain-source voltage Tj >= 25 C; Tj <= 175 C - - 40 V
ID drain current VGS = 5 V; Tmb = 25 C; Fig. 1 [1] - - 100 A
Ptot total power dissipation Tmb = 25 C; Fig. 2 - - 147 W"""
BUK_P2 = """5. Pinning information
Table 2. Pinning information
Pin Symbol Description Simplified outline Graphic symbol
1 S source
2 S source
3 S source
4 G gate
mb D mounting base; connected to
drain"""


def test_a_terminal_word_in_a_spec_line_names_no_pin():
    # D2 F7: 'ID drain current VGS = 5 V' matched the read's 'D' on pin 5 through the word 'drain': a false 'agreed'
    v = PT.check({1: BUK_P1, 2: BUK_P2}, [("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D")])
    assert v["status"] != "agreed", v


def test_a_terminal_word_that_is_the_rows_name_still_counts():
    # '1 Gate ...': the row's own name, written out, is the read's G (onsemi's tables, Infineon's drawings)
    page = "Pin Name Description\n1 Gate gate input\n2 Source source\n3 Drain drain"
    assert PT.check({1: page}, [("1", "G"), ("2", "S"), ("3", "D")])["status"] == "agreed"
    page = "Name Pin Description\nGate 1 gate input\nSource 2 source\nDrain 3 drain"
    assert PT.check({1: page}, [("1", "G"), ("2", "S"), ("3", "D")])["status"] == "agreed"
    # and still on its own number only
    assert PT.check({1: page}, [("1", "G"), ("2", "D"), ("3", "S")])["status"] != "agreed"
