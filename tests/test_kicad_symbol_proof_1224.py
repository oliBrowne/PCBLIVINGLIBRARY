"""KiCad's symbol proved by the maker's own page (2026-12-24): a table's column for this part's package beside others that
give the same numbers, a pad labelled in the middle of the drawing, drawings captioned for other packages or devices.
Each with planted wrong ones that stay held. Plain functions, no pytest."""
from ecadlib import pin_drawing as PD, pin_sources as PS, pin_text as PT

# ---------------------------------------------------------------- a column per package, its numbers alike (LM1117)
LAND = ("Package_TO_SOT_SMD:SOT-223-3_TabPin2", "TO-261-4, TO-261AA")
REG = [("1", "GND"), ("2", "VO"), ("3", "VI")]


def table(tab="2, 4", head="NAME TO-252 WSON SOT-223 TO-263 TO-220", first="1"):
    return {3: f"Table 6-1. Pin Functions\nPIN\nI/O DESCRIPTION\n{head}\nADJ/GND 1 1 {first} 1 1 - Ground pin\n"
               f"VIN 3 2, 3, 4 3 3 3 I Input voltage pin for the regulator\n"
               f"VOUT 2 , TAB 5, 6, 7, TAB {tab} 2, TAB 2, TAB O Output voltage pin for the regulator\n"}


def test_the_column_headed_for_this_package_is_the_one_that_agrees():
    v = PT.check(table(), REG, package=LAND)
    assert v["status"] == "agreed" and v["column"] == 2 and "SOT-223 column" in v["where"], v


def test_a_package_column_does_not_agree_when_its_tab_is_not_the_lands():
    named = lambda v: v["status"] == "agreed" and "the header names one package" in v["where"]
    assert named(PT.check(table(), REG, package=LAND))
    assert not named(PT.check(table(), REG, package=("Package_TO_SOT_SMD:SOT-223-3_TabPin3",)))   # the tab on another pin
    assert not named(PT.check(table(), REG, package=("Package_TO_SOT_SMD:SOT-223-4",)))           # ... or not said
    assert not named(PT.check(table(tab="2, 5"), REG, package=LAND))
    assert not named(PT.check(table(head="NAME TO-252 WSON SOT-89 TO-263 TO-220"), REG, package=LAND))
    v = PT.check(table(first="4"), REG, package=LAND)                            # another number in its own column: the other
    assert not named(v) and PS._another_package(v, REG, LAND, table()[3])        # columns agree, and are another package's
    for wrong in ([("1", "VO"), ("2", "GND"), ("3", "VI")], [("1", "GND"), ("2", "VI"), ("3", "VO")]):
        assert PT.check(table(), wrong, package=LAND)["status"] != "agreed"
