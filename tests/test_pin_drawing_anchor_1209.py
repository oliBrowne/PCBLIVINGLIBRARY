"""KiCad library symbols confirmed by the pinout DRAWING (replay 2026-12-07, 147 held parts read one by one): the
picture reads agreed with the library pin for pin, and the release failed later, where code looks for the drawing's
numbers and labels in the PDF's text layer. Each rule here is about FINDING the drawing; none changes what counts as
agreement, and every one has its refusals tested beside it. Word positions are laid out like the datasheets named
(ATtiny85, ATmega328P, MAX485, W25Q32JV, AP2112, IR2104 ...), not copied from them."""
from ecadlib import pdf_overline as PO


# ---------------------------------------------------------------- the bar over a name (pdf_overline._joined)
def test_a_bar_is_never_joined_to_a_stroke_far_to_its_left_or_right():
    """IR2104's lead assignments draw the part twice side by side, a bar over each SD: one at x 166..177, one at
    380..391, a quarter point apart in height. Sorted by height the right one came first and the left one was 'joined'
    to it (no left-hand bound): one line 224 pt long, over neither name. A symbol with NO bar on that pin then agreed."""
    left, right = (166.32, 198.96, 177.0, 198.96), (380.0, 198.72, 390.7, 198.72)
    for strokes in ([left, right], [right, left]):
        out = PO._joined(strokes)
        assert sorted(out) == [left, right], out


def test_pieces_of_one_bar_join_in_whatever_order_their_heights_sort_them():
    """Two pieces of one bar a hair apart in height: the right-hand piece sorts first. They still continue each other."""
    out = PO._joined([(210.0, 262.04, 220.0, 262.04), (200.0, 262.06, 210.0, 262.06)])
    assert out == [(200.0, 262.04, 220.0, 262.06)], out
    # TI's three pieces (bq51051b's AD-EN), as before
    out = PO._joined([(199.2, 262.0, 209.2, 262.0), (209.2, 262.0, 211.6, 262.0), (211.6, 262.0, 221.6, 262.0)])
    assert out == [(199.2, 262.0, 221.6, 262.0)], out


def test_two_bars_on_one_line_drawn_in_pieces_stay_two_bars():
    """Two names barred on one line, each bar in two pieces whose heights differ by a hair: sorted by height the
    pieces of the two bars alternate. Each bar is joined from its own pieces; the gap between the names is no bar."""
    a1, a2 = (200.0, 262.04, 210.0, 262.04), (210.0, 262.06, 220.0, 262.06)
    b1, b2 = (300.0, 262.04, 310.0, 262.04), (310.0, 262.06, 320.0, 262.06)
    out = sorted(PO._joined([a1, b1, a2, b2]))
    assert out == [(200.0, 262.04, 220.0, 262.06), (300.0, 262.04, 320.0, 262.06)], out


def test_strokes_on_other_lines_or_past_a_gap_are_left_apart():
    out = PO._joined([(100.0, 500.0, 110.0, 500.0), (111.5, 500.0, 120.0, 500.0),      # a 1.5 pt gap: two strokes
                      (100.0, 500.5, 110.0, 500.5)])                                   # half a point lower: another line
    assert len(out) == 3, out
