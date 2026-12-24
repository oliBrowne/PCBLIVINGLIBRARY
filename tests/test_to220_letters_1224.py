"""A TO-220 transistor whose sheet prints G D S along the leads of its picture and no numbers (FQP30N06L, 2026-12-24).
Plain functions: python3 -m tests.run_all test_to220_letters_1224"""
from ecadlib import librarian as L, pin_drawing as PD
from tests.test_letters_on_the_outline_1224 import pdf

LAND = "TO-220-3_Vertical"


def row(a="G", b="D", c="S", title="TO-220", at=400, dx=14, dy=-4):
    return [(s, 185 + i * dx, at + i * dy) for i, s in enumerate((a, b, c))] + ([(title, 240, at - 8)] if title else [])


def order(words, what="NMOS", land=LAND, more=(), part="XYZ30N06"):
    got = L.Run.letters_drawn(pdf([("XYZ30N06", 60, 750)] + words, *more), what, part, land, [])
    return got and got[0]


def test_the_letters_along_the_leads_give_the_usual_order():
    assert order(row()) == "GDS" and order(row("B", "C", "E"), "NPN") == "BCE"
    assert PD.row_letters(pdf([("GDS", 185, 400), ("TO-220", 240, 396)]), "GSD")[0] == "GDS"       # one word in the text


def test_any_other_row_gives_nothing():
    assert order(row("S", "D", "G")) is None                                 # seen from the back
    assert order(row("G", "S", "D")) is None and order(row("D", "G", "S")) is None
    assert order(row() + row("S", "D", "G", at=200)) is None                 # two pictures that differ
    assert order(row(title="")) is None and order(row(title="TO-92")) is None
    assert order(row(dx=4, dy=-14)) is None                                  # down the page: no left and right
    assert order([("D", 200, 446), ("G", 170, 420), ("S", 200, 394), ("TO-220", 240, 396)]) is None      # a circuit symbol


def test_the_page_must_be_this_package_and_part_alone():
    assert order(row(), land="SOT-23") is None and order(row(), land="TO-247-3_Vertical") is None
    assert order(row() + [("TO-92", 60, 600)]) is None
    assert order(row() + [("In the XYZ30N06 pin 1 is SOURCE.", 60, 200)]) is None


def test_a_legend_or_hidden_letters_are_no_row_of_leads():
    legend = [("Gate", 178, 388), ("Drain", 200, 388), ("Source", 222, 388)]
    assert order(row("G", "D", "S", dx=22, dy=0) + legend) is None and order(row("G", "D", "S", dx=22, dy=0)) == "GDS"
    data = pdf([("XYZ30N06", 60, 750)] + row())
    assert PD.row_letters(data, "GSD")[0] == "GDS" and PD.row_letters(data.replace(b"BT /F1 8 Tf 1 0 0", b"BT 3 Tr 1 0 0"), "GSD") is None


def test_words_or_a_view_from_behind_win_over_the_letters():
    for text in ("1. SOURCE 2. DRAIN 3. GATE", "1=S 2=D 3=G", "PIN 1 S", "Rear View", "Viewed from the back", "Pinout Bottom"):
        assert order(row() + [(text, 60, 200)]) is None, text
    assert order(row() + [("1. GATE 2. DRAIN 3. SOURCE", 60, 200), ("Front View", 60, 180)])
