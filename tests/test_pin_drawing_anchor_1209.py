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


# ---------------------------------------------------------------- finding the drawing in the text layer
from ecadlib import pin_drawing as PD


def W(text, x, y, size=8.0):
    """A word as pin_drawing.page_words gives it: (text, centre x, centre y, left, right, height)."""
    w = 0.55 * size * len(text)
    return (text, x, y, x - w / 2, x + w / 2, 0.75 * size)


def left_of(words, x, y, size=8.0, space=4.0):
    """The words of a label printed leftwards from x (its last word ends at x): [(word ...)], first word leftmost."""
    out, right = [], x
    for t in reversed(words):
        w = 0.55 * size * len(t)
        out.append((t, right - w / 2, y, right - w, right, 0.75 * size))
        right -= w + space
    return out[::-1]


def right_of(words, x, y, size=8.0, space=4.0):
    out, left = [], x
    for t in words:
        w = 0.55 * size * len(t)
        out.append((t, left + w / 2, y, left, left + w, 0.75 * size))
        left += w + space
    return out


def outline(labels, x=262.0, y=640.0, pitch=13.0, wide=41.0, gap=8.0):
    """A two-row outline as a text layer prints it: 1 .. n/2 down a column at x, n .. n/2+1 down a column at
    x + wide, each label outside its number (its words given from the left, as printed). labels: one per pin, 1 first."""
    n, out = len(labels), []
    for k in range(n // 2):
        out += [W(str(k + 1), x, y - k * pitch), W(str(n - k), x + wide, y - k * pitch)]
        out += left_of(labels[k].split(), x - gap, y - k * pitch)
        out += right_of(labels[n - 1 - k].split(), x + wide + gap, y - k * pitch)
    return out


def page(words):
    return lambda data, p: list(words)


# ATtiny85's PDIP/SOIC/TSSOP outline: 13 pt between pins, the two columns of numbers 41 pt apart
TINY = ["(PCINT5/RESET/ADC0/dW) PB5", "(PCINT3/XTAL1/CLKI/OC1B/ADC3) PB3", "(PCINT4/XTAL2/CLKO/OC1B/ADC2) PB4", "GND",
        "PB0 (MOSI/DI/SDA/AIN0/OC0A/OC1A/AREF/PCINT0)", "PB1 (MISO/DO/AIN1/OC0B/OC1A/PCINT1)",
        "PB2 (SCK/USCK/SCL/ADC1/T0/INT0/PCINT2)", "VCC"]
TINY_READ = {str(k + 1): s for k, s in enumerate(TINY)}


def test_a_two_row_outline_is_found_by_its_numbering_however_wide_its_body():
    words = outline(TINY)
    nums = [w[:3] for w in words if w[0].isdecimal()]
    assert PD.drawings(nums, 8) == []                  # single linkage: the columns are over three pitches apart
    assert [sorted(nums[i][0] for i in g) for g in PD.two_row(nums, 8)] == [list("12345678")]
    assert PD.placed_names(b"", [2], TINY_READ, page(words), dual=True) is None
    assert PD.placed_names(b"", [2], TINY_READ, page(words)) is None


def test_two_labels_swapped_are_not_placed():
    """The same page; the read (and the symbol it agreed with) has pins 6 and 7 the other way round."""
    swapped = dict(TINY_READ, **{"6": TINY[6], "7": TINY[5]})
    why = PD.placed_names(b"", [2], swapped, page(outline(TINY)), dual=True)
    assert why and " by " in why, why
    swapped = dict(TINY_READ, **{"4": "VCC", "8": "GND"})
    assert PD.placed_names(b"", [2], swapped, page(outline(TINY)), dual=True)


def test_a_two_row_pattern_is_exact():
    words = outline(TINY)
    nums = [w[:3] for w in words if w[0].isdecimal()]
    assert PD.two_row(nums, 6) == [] and PD.two_row(nums, 10) == [] and PD.two_row(nums, 7) == []
    # the second column numbered the same way round as the first (a two-column table: 1-4 beside 5-8): no outline
    table = [W(str(k + 1), 100.0, 600.0 - 13 * k)[:3] for k in range(4)] + \
            [W(str(k + 5), 141.0, 600.0 - 13 * k)[:3] for k in range(4)]
    assert PD.two_row(table, 8) == []
    # one number off its line by half a pitch, or a number missing: no outline
    bent = [(t, x, y - 6.5) if t == "6" else (t, x, y) for t, x, y in nums]
    assert PD.two_row(bent, 8) == []
    assert PD.two_row([w for w in nums if w[0] != "3"], 8) == []
    # a second 3 (or 6) a number's width beside the outline's own: which of the two is the row's is not told, and
    # nothing is taken (the same number set twice in one place is one; one far off its line is no candidate)
    three, six = (next(w for w in nums if w[0] == t) for t in ("3", "6"))
    assert len(PD.two_row(nums, 8)) == 1
    for t, x, y in (three, six):
        assert PD.two_row(nums + [(t, x + 2.0, y)], 8) == [], t
        assert len(PD.two_row(nums + [(t, x + 0.2, y)], 8)) == 1 and len(PD.two_row(nums + [(t, x + 30.0, y)], 8)) == 1
    why = PD.placed_names(b"", [2], TINY_READ, page(words + [W("3", three[1] + 2.0, three[2])]), dual=True)
    assert why and "whole pinout drawing" in why, why
    # four numbers make no pattern a table could not make by chance
    assert PD.two_row([W("1", 10, 50)[:3], W("2", 10, 37)[:3], W("4", 51, 50)[:3], W("3", 51, 37)[:3]], 4) == []


def test_the_first_row_of_a_bigger_outline_is_no_whole_drawing():
    """A 16-pin outline: its numbers 1 to 8 run down one column. An 8-pin symbol whose names stand by those eight
    numbers was placed (the numbers over 8 were dropped before the drawing was looked for)."""
    names = [f"S{k + 30}" for k in range(1, 17)]
    words = outline(names)
    read = {str(k): f"S{k + 30}" for k in range(1, 9)}
    for dual in (True, False):
        why = PD.placed_names(b"", [1], read, page(words), dual=dual)
        assert why and "whole pinout drawing" in why, why
    nums = [w[:3] for w in words if w[0].isdecimal()]
    assert PD.whole_drawings(nums, 8) == [] and len(PD.whole_drawings(nums, 16)) == 1


def ring(n, labels, pitch=10.0, x=100.0, y=500.0, corner=14.0):
    """A four-sided outline's numbers, counter-clockwise from the top of the left side, each label 12 pt outside."""
    side, out = n // 4, []
    span = (side - 1) * pitch
    for k in range(n):
        s, i = divmod(k, side)
        px, py, lx, ly = [(x, y - i * pitch, -12, 0), (x + corner + i * pitch, y - span - corner, 0, -12),
                          (x + 2 * corner + span, y - span + i * pitch, 12, 0),
                          (x + corner + span - i * pitch, y + corner, 0, 12)][s]
        out += [W(str(k + 1), px, py), W(labels[k], px + lx * 2, py + ly)]
    return out


def test_a_64_pin_outline_is_no_48_pin_drawing():
    """Its numbers 1 to 48 stand together like a whole drawing once 49 to 64 are left out; 49 stands right beside."""
    names = [f"S{k + 100}" for k in range(1, 65)]
    words = ring(64, names)
    read = {str(k): f"S{k + 100}" for k in range(1, 49)}
    nums = [w[:3] for w in words if w[0].isdecimal()]
    assert len(PD.drawings([w for w in nums if int(w[0]) <= 48], 48)) == 1      # what the old grouping saw
    assert PD.whole_drawings(nums, 48) == []
    why = PD.placed_names(b"", [1], read, page(words))
    assert why and "49 stands beside" in why, why       # (a ring is not found whole by its numbering: it may object)
    full = {str(k): f"S{k + 100}" for k in range(1, 65)}
    assert PD.placed_names(b"", [1], full, page(words), quad=True) is None       # the 64-pin part itself is placed


def test_a_spelled_out_word_or_a_legend_is_no_copy_of_a_label():
    """'Ground' in a pin table's function column, 'ground.' in a note, a legend's 'VDD power domain' far under the
    outline: none is a label. They gave false conflicts (ATmega328P-AU 'GND by 3/5/9/21', W25Q32JV 'GND by 4/5')."""
    words = outline(TINY)
    note = [W("NOTE:", 200, 560), W("pad", 240, 560), W("soldered", 270, 560), W("to", 300, 560), W("ground", 320, 560),
            W("Ground", 262, 577)]                       # right under pin 4, nearer to it than GND's own label is far
    assert PD.placed_names(b"", [2], TINY_READ, page(words + note), dual=True) is None
    legend = [W("GPIO", 200, 500), W("VCC", 222, 500), W("power", 247, 500), W("domain", 276, 500)]
    assert PD.placed_names(b"", [2], TINY_READ, page(words + legend), dual=True) is None


def test_a_label_printed_only_in_running_text_anchors_no_pin():
    """The outline's own GND label is not in the text layer (drawn as curves); the word stands in a note under the
    outline and in a legend. Pin 4 is then not placed, whatever else is."""
    words = [w for w in outline(TINY) if w[0] != "GND"]
    note = [W("Ground", 262, 577), W("GND", 262, 480), W("is", 280, 480), W("the", 295, 480), W("reference", 330, 480)]
    why = PD.placed_names(b"", [2], TINY_READ, page(words + note), dual=True)
    assert why and "7 of 8 names placed" in why, why
    # a label that IS the spelled-out word (a regulator's GROUND / INPUT / OUTPUT) is still found beside its number
    reg = ["INPUT", "GROUND", "OUTPUT", "NC", "NC", "ENABLE"]
    assert PD.placed_names(b"", [1], {str(k + 1): s for k, s in enumerate(reg)}, page(outline(reg)), dual=True) is None


def test_a_long_label_is_placed_from_its_near_end():
    """ATmega328P's 28-pin DIP: 7 pt between pins, the labels long. Centre to centre '(PCINT7/XTAL2/TOSC2)' stood
    nearer to 9 than to its own 10 (a two-digit number's centre is further out)."""
    names = [f"(PCINT{k}/XTAL{k}/TOSC{k}) PB{k}" for k in range(1, 15)] + [f"PC{k} (ADC{k}/PCINT{k + 20})" for k in range(15, 29)]
    words = []
    for k in range(14):                                # numbers set flush to the body: 10 .. 14 reach further out
        y = 600.0 - 7.0 * k
        for num, x, flush in ((str(k + 1), 200.0, "r"), (str(28 - k), 226.0, "l")):
            w = 4.4 * len(num)
            words.append((num, x - w / 2 if flush == "r" else x + w / 2, y, x - w if flush == "r" else x,
                          x if flush == "r" else x + w, 6.0))
        words += left_of(names[k].split(), 188.0, y, 7.0, 3.0) + right_of(names[27 - k].split(), 238.0, y, 7.0, 3.0)
    read = {str(k + 1): s for k, s in enumerate(names)}
    assert PD.placed_names(b"", [1], read, page(words), dual=True) is None
    swapped = dict(read, **{"9": names[9], "10": names[8]})
    assert PD.placed_names(b"", [1], swapped, page(words), dual=True)
    # each label one long word (no short 'PB7' next to the number): its centre is 60 pt from its own number and
    # nearer to the next line's two-digit one; by its near end it is under 8 pt from its own
    long = [f"(PCINT{k}/XTAL{k}/TOSC{k}/PB{k})" for k in range(1, 15)] + [f"(PC{k}/ADC{k}/PCINT{k + 20})" for k in range(15, 29)]
    words = [w for w in words if w[0].isdecimal()]
    for k in range(14):
        words += left_of([long[k]], 188.0, 600.0 - 7.0 * k, 7.0, 3.0) + right_of([long[27 - k]], 238.0, 600.0 - 7.0 * k, 7.0, 3.0)
    read = {str(k + 1): s for k, s in enumerate(long)}
    assert PD.placed_names(b"", [1], read, page(words), dual=True) is None
    assert PD.placed_names(b"", [1], dict(read, **{"9": long[9], "10": long[8]}), page(words), dual=True)
    nine = next(w for w in words if w[0] == long[8])
    by = lambda num: PD._beside(nine, next(w for w in words if w[0] == num))
    assert abs(by("9")[0] - 7.6) < 0.01 and by("9")[1] == 0.0 and by("10")[1] == 7.0


def test_two_outlines_side_by_side_pair_each_with_its_own_row():
    """IR2104's lead assignments: the PDIP and the SOIC drawn side by side on the same four lines, the same pinout."""
    names = ["VCC", "IN", "SD", "COM", "LO", "VS", "HO", "VB"]
    words = outline(names, x=153.0, y=224.0, pitch=15.0, wide=90.0) + outline(names, x=367.0, y=224.0, pitch=15.0, wide=90.0)
    read = {str(k + 1): s for k, s in enumerate(names)}
    nums = [w[:3] for w in words if w[0].isdecimal()]
    got = PD.two_row(nums, 8)
    assert len(got) == 2 and all(max(nums[i][1] for i in g) - min(nums[i][1] for i in g) == 90.0 for g in got), got
    assert PD.placed_names(b"", [4], read, page(words), dual=True) is None
    # the gap between the outlines narrower than their bodies: still each with its own row, never a row of each
    words = outline(names, x=100.0, y=224.0, pitch=15.0, wide=100.0, gap=3.0) + \
        outline(names, x=230.0, y=224.0, pitch=15.0, wide=100.0, gap=3.0)
    nums = [w[:3] for w in words if w[0].isdecimal()]
    got = PD.two_row(nums, 8)
    assert sorted(sorted({nums[i][1] for i in g}) for g in got) == [[100.0, 200.0], [230.0, 330.0]], got
    # a lone row beside a whole outline could go with either of its rows: nothing is taken from those lines
    three = outline(names, x=100.0, y=224.0, pitch=15.0, wide=100.0, gap=3.0) + \
        [W(str(k + 1), 300.0, 224.0 - 15.0 * k) for k in range(4)]
    assert PD.two_row([w[:3] for w in three if w[0].isdecimal()], 8) == []


def test_another_outline_with_another_pinout_on_the_page_still_holds_the_part():
    """MAX485's DIP/SO outline beside its uMAX outline (other pins on the same numbers): the text layer does not say
    which is this part's, so nothing is placed. Finding more outlines only makes this refusal reach further."""
    dip = ["RO", "RE", "DE", "DI", "GND", "A", "B", "VCC"]
    umax = ["B", "VCC", "RO", "RE", "DE", "DI", "GND", "A"]
    words = outline(dip, x=122.0, y=245.0, pitch=13.7, wide=69.0) + outline(umax, x=261.0, y=204.0, pitch=13.5, wide=69.0)
    read = {str(k + 1): s for k, s in enumerate(dip)}
    why = PD.placed_names(b"", [7], read, page(words), dual=True)
    assert why and " by " in why, why
    assert PD.placed_names(b"", [7], read, page(outline(dip, x=122.0, y=245.0, pitch=13.7, wide=69.0)), dual=True) is None


def test_a_two_row_part_takes_no_single_line_and_a_four_sided_part_no_two_row_outline():
    assert PD.quad_row(["TQFP-32_7x7mm_P0.8mm", "32-TQFP", "32-TQFP (7x7)"])
    assert PD.quad_row(["QFN-56-1EP_8x8mm", "56-VFQFN Exposed Pad"]) and not PD.quad_row(["SOIC-8", "8-SOIC"])
    assert not PD.quad_row(["QFN-16", "16-TSSOP"]) and not PD.quad_row(["8-DFN"]) and not PD.quad_row([])
    names = [f"S{k + 30}" for k in range(1, 9)]
    words = outline(names)
    read = {str(k + 1): s for k, s in enumerate(names)}
    assert PD.placed_names(b"", [1], read, page(words)) is None
    assert PD.placed_names(b"", [1], read, page(words), quad=True)        # an SOIC's outline is not the QFN part's
    row = [W(str(k + 1), 100.0 + 12.0 * k, 300.0) for k in range(8)] + [W(names[k], 100.0 + 12.0 * k, 312.0) for k in range(8)]
    assert PD.placed_names(b"", [1], read, page(row)) is None             # a single-row part's eight pins


def test_a_two_row_part_leaves_out_a_four_sided_drawing_and_nothing_else():
    """ATmega328P's page draws the 28-pin DIP beside the 28-pin MLF, whose pins are numbered four on: the DIP part
    takes no four-sided drawing, so the MLF's does not object. Every other drawing of 28 numbers still does."""
    dip = [f"S{k + 100}" for k in range(1, 29)]
    mlf = dip[4:] + dip[:4]
    own = outline(dip, x=100.0, y=700.0, pitch=9.0, wide=40.0)
    quad = ring(28, mlf, pitch=10.0, x=350.0, y=500.0)
    read = {str(k + 1): s for k, s in enumerate(dip)}
    nums = [w[:3] for w in own + quad if w[0].isdecimal()]
    assert len(PD.whole_drawings(nums, 28)) == 2 and len(PD.whole_drawings(nums, 28, dual=True)) == 1
    assert PD.placed_names(b"", [1], read, page(own + quad), dual=True) is None
    why = PD.placed_names(b"", [1], read, page(own + quad))               # a part not known to be two-row: it objects
    assert why and "S105 by 1" in why, why
    # the four-sided drawing alone confirms nothing for the two-row part, whatever it prints
    why = PD.placed_names(b"", [1], {str(k + 1): s for k, s in enumerate(mlf)}, page(quad), dual=True)
    assert why and "whole pinout drawing" in why, why
    # another pinout in a pin table's number column, or in a second two-row outline, still objects
    column = [W(str(k + 1), 400.0, 700.0 - 12.0 * k) for k in range(28)] + [W(mlf[k], 430.0, 700.0 - 12.0 * k) for k in range(28)]
    for other in (column, outline(mlf, x=350.0, y=700.0, pitch=9.0, wide=40.0)):
        why = PD.placed_names(b"", [1], read, page(own + other), dual=True)
        assert why and "S105 by 1" in why, why
    # four_sided itself: a ring is, a two-row outline (however ragged a row) and a single column are not
    idx = lambda ws: ({i for i, w in enumerate(ws) if w[0].isdecimal()}, [w[:3] for w in ws])
    assert PD.four_sided(*idx(quad)) and not PD.four_sided(*idx(own)) and not PD.four_sided(*idx(column))
    ragged = [(t, x + (2.5 if t in ("3", "12") else 0.0), y, *rest) for t, x, y, *rest in own]
    assert not PD.four_sided(*idx(ragged))


def test_a_copy_beyond_the_reach_of_its_nearest_number_is_placed_by_no_pin():
    """GND printed 50 pt along from pin 5's number and 10 pt under its line is not that pin's label, though another
    number of the page (a figure's, a footnote's) stands near the word: the pin is not placed by it, and the same
    word of another pin's name there objects to nothing."""
    words = outline(MAX_DIP)
    read = {str(k + 1): s for k, s in enumerate(MAX_DIP)}
    five, gnd = (next(w for w in words if w[0] == t) for t in ("5", "GND"))
    left = five[4] + 50.0
    away = lambda t: (t, left + 2.2 * len(t), five[2] - 10.0, left, left + 4.4 * len(t), 6.0)
    stray = W("12", left + 6.6, five[2] - 38.0)
    for more in ([away("GND")], [away("GND"), stray]):
        why = PD.placed_names(b"", [1], read, page([w for w in words if w is not gnd] + more), dual=True)
        assert why and "7 of 8 names placed" in why, why
    assert PD.placed_names(b"", [1], read, page(words + [away("RO"), stray]), dual=True) is None


def test_a_pin_tables_number_column_still_places_the_names_beside_it():
    """Diodes' AP3012: 'Pin Number | Pin Name | Function', the names 90 pt right of the numbers on the same lines, the
    function text mentioning other pins' names lines away. Placed, as before; a name on another row's line is not."""
    rows = [("1", "SW"), ("2", "GND"), ("3", "FB"), ("4", "SHDN"), ("5", "VIN")]
    words = []
    for k, (num, name) in enumerate(rows):
        y = 636.0 - 24.0 * k
        words += [W(num, 108.0, y), W(name, 205.0, y), W("Pin.", 290.0, y), W("Connect", 315.0, y)]
    words += [W("pulse", 282.0, 617.0), W("on", 298.0, 617.0), W("the", 311.0, 617.0), W("SHDN", 330.0, 617.0)]
    read = dict(rows)
    assert PD.placed_names(b"", [2], read, page(words)) is None
    assert PD.placed_names(b"", [2], dict(read, **{"3": "SHDN", "4": "FB"}), page(words))
    # the same names in a table with no numbers, above an outline ('Symbol | Description', IRS2186's lead
    # definitions): no copy is beside a number, and each stands in its row's running text
    names = ["HIN", "LIN", "COM", "LO", "VCC", "VS", "HO", "VB"]
    table = []
    for k, s in enumerate(["LIN", "HIN", "VB", "HO", "VS", "VCC", "LO", "COM"]):
        table += [W(s, 70.0, 655.0 - 14.0 * k)] + right_of(["High", "side", "floating", "supply"], 111.0, 655.0 - 14.0 * k)
    drawn = outline(names, x=225.0, y=448.0, pitch=27.2, wide=167.0, gap=26.0)
    assert PD.placed_names(b"", [7], {str(k + 1): s for k, s in enumerate(names)}, page(table + drawn), dual=True) is None


# ---------------------------------------------------------------- a minus sign that ends its line
def _pdf(lines, extra=b"", unread=""):
    """A one-page PDF with each (x, y, text) set on its own, in a standard font; extra: more of the page's drawing;
    unread: characters whose glyph the font maps to no character (the text layer cannot say what they are)."""
    import io
    content = b" ".join(b"BT /F1 9 Tf %d %d Td (%s) Tj ET" % (x, y, t.encode()) for x, y, t in lines) + b" " + extra
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    if unread:
        cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /X def /CMapType 2 def "
                b"1 begincodespacerange <00> <FF> endcodespacerange %d beginbfchar " % len(unread)
                + b" ".join(b"<%02X> <0000>" % ord(c) for c in unread) + b" endbfchar endcmap end end")
        objs[4] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 6 0 R >>"
        objs.append(b"<< /Length %d >>\nstream\n" % len(cmap) + cmap + b"\nendstream")
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    x = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs))
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x))
    return out.getvalue()


def test_a_minus_sign_that_ends_its_line_is_read_as_printed():
    """ATmega32U4's outline labels pin 3 'D-' and pin 4 'D+', each alone on its line. pdfium takes a '-' that ends a
    line for a word broken in two and gives U+FFFE for it: the name read 'D\\ufffe' and 43 of 44 names were placed."""
    try:
        import pypdfium2  # noqa: F401
    except ImportError:
        return
    names = ["PE6", "UVcc", "D-", "D+", "UGnd", "UCap"]
    data = _pdf([(100, 700 - 20 * k, s) for k, s in enumerate(names)] + [(150, 700 - 20 * k, str(k + 1)) for k in range(6)])
    words = [w[0] for w in PD.page_words(data, 1)]
    assert "D-" in words and "D+" in words and not any("￾" in w for w in words), words
    read = {str(k + 1): s for k, s in enumerate(names)}
    assert PD.placed_names(data, [1], read) is None
    assert PD.placed_names(data, [1], dict(read, **{"3": "D+", "4": "D-"}))        # the pair swapped is not placed
    # only the sign pdfium itself calls a line-end hyphen is read as '-'. A glyph the font gives no character for
    # comes out as the same U+FFFE and stays unread: 'D+' printed in such a font is no second 'D-' on the page
    data = _pdf([(100, 700 - 20 * k, s) for k, s in enumerate(names)] + [(150, 700 - 20 * k, str(k + 1)) for k in range(6)],
                unread="+")
    words = [w[0] for w in PD.page_words(data, 1)]
    assert words.count("D-") == 1 and "D\ufffe" in words and "D+" not in words, words
    both = dict(read, **{"4": "D-"})                    # a symbol that names pins 3 and 4 both D-
    why = PD.placed_names(data, [1], both)
    assert why and "D- by 3" in why, why                 # it stands by one of its two pins only


# ---------------------------------------------------------------- which pages are read
def test_a_lead_assignments_page_is_sent_to_the_drawing_read():
    """International Rectifier titles its pinout drawings 'Lead Assignments' (IR2104 page 4): no pinout word of the
    list matched, the page was never sent, and the read reported the package outline with no names."""
    from tests.test_ds_route import pdf_lines
    front = ["IR2104(S)", "HALF-BRIDGE DRIVER", "Features", "Typical Connection"]
    filler = ["Absolute Maximum Ratings", "Symbol Definition Min. Max. Units"]
    leads = ["Lead Definitions", "Symbol Description", "Lead Assignments", "8 Lead PDIP 8 Lead SOIC", "IR2104 IR2104S"]
    outline_page = ["Case outlines", "8 Lead SOIC", "package outline dimensions are shown in millimeters"]
    data = pdf_lines([front, filler, filler, leads, filler, outline_page])
    assert 4 in PD.pages(data, "IR2104STRPBF", packages=["SOIC-8_3.9x4.9mm_P1.27mm"])
    # it counts little: a page with a real pinout heading still comes before a page that only lists the words
    contents = ["Table of contents", "Lead Assignments 7", "Application information 9"]
    pinout = ["Pin configuration (top view)", "1 VCC 8 VB"]
    data = pdf_lines([front, contents, filler, pinout, pinout, pinout])
    assert PD.pages(data, "IRS2186SPBF", packages=["SOIC-8_3.9x4.9mm_P1.27mm"]) == [4, 5, 6]
    # ... nor does a contents list push out a front page that shows pin 1 under no pinout heading
    marked = ["HALF-BRIDGE DRIVER", "Features", "Pin 1 is marked by a dot"]
    data = pdf_lines([marked, contents, filler, filler, pinout, pinout])
    assert PD.pages(data, "IRS2186SPBF", packages=["SOIC-8_3.9x4.9mm_P1.27mm"]) == [1, 5, 6]


# ---------------------------------------------------------------- the whole verdict (judge)
def reading(labels, title="", notes=""):
    """A drawing read of a two-row outline as pin_drawing.parse gives it: labels[0] is pin 1."""
    n = len(labels)
    terms = [{"number": str(k + 1), "label": labels[k], "side": "left", "position": k + 1} for k in range(n // 2)] + \
            [{"number": str(n - k), "label": labels[n - 1 - k], "side": "right", "position": k + 1} for k in range(n // 2)]
    return {"found": True, "title": title, "view": "top", "printed": True, "terminals": terms, "connections": {},
            "notes": notes, "instructions": []}


def verdict(read_labels, symbol, printed, packages=("SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC"), words=None, barred=(), **kw):
    """judge() of a symbol [(num, name)] against a read, on a page whose text layer prints the outline `printed`,
    with a bar drawn over each word of `barred`."""
    words = outline(printed) if words is None else words
    text = "\n".join(w[0] for w in words)
    bars = [(w[3], w[2] + w[5] / 2 + 1.0, w[4], w[2] + w[5] / 2 + 1.0) for w in words if w[0] in barred]
    return PD.judge(reading(read_labels, **kw), symbol, "other", list(packages), data=b"%PDF", page_list=[1],
                    texts={1: text}, placed=lambda m: PD.placed_names(
                        b"", [1], m, words_of=page(words), dual=True, pins=symbol,
                        bars_of=lambda data, p: {"h": bars, "v": [], "font": []}))


TINY16 = ["VDD", "PA4", "PA5", "PA6", "PA1", "PA2", "PA3", "GND"]


def test_a_rail_matched_by_its_class_is_looked_for_as_the_drawing_spells_it():
    """ATtiny1616: KiCad's symbol names the supply VCC, the outline prints VDD. The comparison already takes the two
    for one pin (the symbol's only supply rail, the drawing's only one); the text check then asked the page for the
    word 'VCC'. It now asks for the drawing's VDD, and that must stand by the pin."""
    symbol = [(str(k + 1), s) for k, s in enumerate(["VCC"] + TINY16[1:])]
    v = verdict(TINY16, symbol, TINY16)
    assert v["status"] == "agreed", v
    # the read and the symbol both have the rails the other way round: the page's own text refuses
    turned = ["GND"] + TINY16[1:7] + ["VDD"]
    v = verdict(turned, [(str(k + 1), s) for k, s in enumerate(["GND"] + TINY16[1:7] + ["VCC"])], TINY16)
    assert v["status"] == "unchecked" and " by " in v["why"], v
    # a page that prints neither spelling by the pin (the label is a curve): held
    v = verdict(TINY16, symbol, ["SUPPLY"] + TINY16[1:])
    assert v["status"] == "unchecked" and "VDD" in v["why"], v
    # a symbol with two supply rails keeps them apart by their exact names: nothing is matched by class
    two = [("1", "VCC"), ("2", "VDD")] + [(str(k + 1), s) for k, s in enumerate(TINY16) if k > 1]
    v = verdict(["VDD", "VCC"] + TINY16[2:], two, ["VDD", "VCC"] + TINY16[2:])
    assert v["status"] == "disagreed", v
    # a rail the drawing marks active low is not the symbol's plain rail by class (judge never gets that far: the
    # comparison of read and symbol refuses the pin first, so inside judge this clause repeats it)
    rails = [("1", "OUT"), ("4", "GND"), ("8", "VCC")]
    assert PD._by_class("other", "VCC", "VDD", rails, {"1": "OUT", "4": "GND", "8": "VDD"})
    for marked in ("/VDD", "VDD#"):
        assert not PD._by_class("other", "VCC", marked, rails, {"1": "OUT", "4": "GND", "8": marked}), marked
    v = verdict(["/VDD"] + TINY16[1:], symbol, ["/VDD"] + TINY16[1:])
    assert v["status"] == "disagreed", v


def test_a_symbol_without_the_bar_the_drawing_shows_disagrees():
    drawn = ["RO", "/RE", "DE", "DI", "GND", "A", "B", "VCC"]            # the read writes a drawn bar as '/'
    printed = ["RO", "RE", "DE", "DI", "GND", "A", "B", "VCC"]           # the text layer has the letters only
    with_bar = [(str(k + 1), s) for k, s in enumerate(["RO", "~{RE}", "DE", "DI", "GND", "A", "B", "VCC"])]
    assert verdict(drawn, with_bar, printed, barred=["RE"])["status"] == "agreed"      # the page draws the bar over RE
    without = [(n, s.replace("~{RE}", "RE")) for n, s in with_bar]
    v = verdict(drawn, without, printed, barred=["RE"])
    assert v["status"] == "disagreed" and "pin 2" in v["why"], v
    v = verdict(printed, with_bar, printed, barred=["RE"])               # the bar the symbol has is not read
    assert v["status"] == "disagreed" and "pin 2" in v["why"], v
    # review 2026-12-09 (HIGH 4): read and symbol agree with each other, the PAGE's own bar is what decides
    v = verdict(printed, without, printed, barred=["RE"])                # both lack the bar the page draws
    assert v["status"] == "unchecked" and "RE by pin 2 is printed active low" in v["why"], v
    v = verdict(drawn, with_bar, printed)                                # both have a bar the page does not draw
    assert v["status"] == "unchecked" and "RE by pin 2 is printed with no active-low mark" in v["why"], v
    assert verdict(printed, without, printed)["status"] == "agreed"


# ---------------------------------------------------------------- review 2026-12-09: what a page may still object to
def row3(labels, x, y, pitch=20.0):
    """A three-lead outline seen from the front (TO-220, SOT-89): 1, 2, 3 along a row, a label under each number."""
    out = []
    for k, s in enumerate(labels):
        out += [W(str(k + 1), x + k * pitch, y), W(s, x + k * pitch, y - 12)]
    return out


def front(labels, title=""):
    """A drawing read of a single row seen from the front, as pin_drawing.parse gives it."""
    return {"found": True, "title": title, "view": "front", "printed": True, "connections": {}, "notes": "",
            "instructions": [], "terminals": [{"number": str(k + 1), "label": s, "side": "bottom", "position": k + 1}
                                              for k, s in enumerate(labels)]}


def gate(rd, symbol, words, packages, **kw):
    """judge() on a page whose text layer holds `words`: the release gate of the drawing route."""
    return PD.judge(rd, symbol, "other", list(packages), data=b"%PDF", page_list=[1],
                    texts={1: "\n".join(w[0] for w in words)},
                    placed=lambda m: PD.placed_names(b"", [1], m, words_of=page(words), **kw))


def test_a_spelled_out_label_by_another_pins_number_is_a_conflict():
    """Review 2026-12-09, HIGH 1. Two three-lead outlines on one page: the part's own prints INPUT / GROUND / OUTPUT,
    another package's prints GND / OUT / IN in another order. Spelled-out words were skipped as evidence entirely, so
    the part's own outline could not object and the other package's outline confirmed a symbol built in its order."""
    theirs, mine = row3(["GND", "OUT", "IN"], 100.0, 500.0), row3(["INPUT", "GROUND", "OUTPUT"], 300.0, 500.0)
    wrong = {"1": "GND", "2": "OUT", "3": "IN"}
    why = PD.placed_names(b"", [1], wrong, page(theirs + mine))
    assert why and "IN by 1" in why and "GND by 2" in why and "OUT by 3" in why, why
    v = gate(front(["GND", "OUT", "IN"]), [("1", "GND"), ("2", "OUT"), ("3", "IN")], theirs + mine,
             ["SOT-89-3", "TO-243AA"])
    assert v["status"] == "unchecked" and " by " in v["why"], v
    # the part's own order is not confirmed either: the page does not say which outline is this part's
    assert PD.placed_names(b"", [1], {"1": "IN", "2": "GND", "3": "OUT"}, page(theirs + mine))
    # without the spelled-out outline the other one confirms its own order, as before
    assert PD.placed_names(b"", [1], wrong, page(theirs)) is None
    # a spelled-out word by its OWN pin's number objects to nothing, and still confirms nothing
    words = row3(["GND", "OUT", "IN"], 100.0, 500.0) + row3(["GROUND", "OUTPUT", "INPUT"], 300.0, 500.0)
    assert PD.placed_names(b"", [1], wrong, page(words)) is None
    why = PD.placed_names(b"", [1], wrong, page(row3(["GROUND", "OUTPUT", "INPUT"], 300.0, 500.0)))
    assert why and "0 of 3 names placed" in why, why


def test_a_spelled_out_word_in_a_sentence_objects_to_nothing():
    """ATmega328P's 'NOTE: Bottom pad should be soldered to ground.' stands under the outline, within reach of a pin
    that is not GND. A word of a sentence is no label: the page is still placed. The same word standing alone there,
    as a label would, objects."""
    words = outline(TINY)                              # pin 5 (PB0) at x 303, y 601; GND is pin 4
    note = right_of(["NOTE:", "pad", "soldered", "to", "ground"], 200.0, 583.0)
    assert any(w[0] == "ground" and abs(w[1] - 303.0) < 30 for w in note), note
    assert PD.placed_names(b"", [2], TINY_READ, page(words + note), dual=True) is None
    alone = [W("GROUND", 303.0, 583.0)]
    why = PD.placed_names(b"", [2], TINY_READ, page(words + alone), dual=True)
    assert why and "GND by 5" in why, why
    # a table's description beside its name is running text too: 'Enable input' in the row of another pin
    assert PD._running_text(right_of(["EN", "Enable", "input"], 100.0, 300.0)) == {0, 1, 2}
    assert PD._running_text([W("INPUT", 100, 300), W("GROUND", 140, 300), W("OUTPUT", 180, 300)]) == set()
    # a table's name cell, then its description a column gap away: the row is running text; too far away it is not
    row = [W("VB", 68.0, 300.0)] + right_of(["High", "side", "floating", "supply"], 111.0, 300.0)
    assert 0 in PD._running_text(row)
    assert 0 not in PD._running_text([W("VB", 68.0, 300.0)] + right_of(["High", "side"], 68.0 + PD.REACH_LEVEL + 10, 300.0))
    assert 0 not in PD._running_text([W("VB", 68.0, 300.0)] + right_of(["High", "side"], 111.0, 310.0))    # another line
    # a word spelled as one of the labels is no ordinary word: 'Vcc Gnd' side by side is no sentence
    assert PD._running_text(right_of(["Vcc", "Gnd"], 100.0, 300.0), {"VCC", "GND"}) == set()
    assert PD._running_text(right_of(["Vcc", "Gnd"], 100.0, 300.0)) == {0, 1}


def sot(labels, x, y, pitch=12.0, tall=22.0):
    """A SOT-23-n top view: 1 .. ceil(n/2) along the bottom, the rest along the top right to left, each label 10 pt
    outside its number."""
    n, out = len(labels), []
    b = (n + 1) // 2
    for k in range(n):
        px, py, ly = (x + k * pitch, y, y - 10) if k < b else (x + (n - 1 - k) * pitch, y + tall, y + tall + 10)
        out += [W(str(k + 1), px, py), W(labels[k], px, ly)]
    return out


def top_read(labels, title=""):
    """A drawing read of a SOT-23-n top view (numbers printed, counter-clockwise), as pin_drawing.parse gives it."""
    n = len(labels)
    b = (n + 1) // 2
    terms = [{"number": str(k + 1), "label": labels[k], "side": "bottom" if k < b else "top",
              "position": k + 1 if k < b else n - k} for k in range(n)]
    return {"found": True, "title": title, "view": "top", "printed": True, "connections": {}, "notes": "",
            "instructions": [], "terminals": terms}


OPAMP, OPAMP_R = ["VOUT", "VSS", "VIN+", "VIN-", "VDD"], ["VOUT", "VDD", "VIN+", "VIN-", "VSS"]


def test_a_stray_number_beside_the_parts_own_outline_does_not_silence_it():
    """Review 2026-12-09, HIGH 3. Two SOT-23-5 variants on one page (a family's two pin orders), and 'Figure 6' under
    the part's own outline: the 6 made that outline 'a bigger package's drawing', it was dropped whole, and the other
    variant's outline alone confirmed a symbol built in ITS order. A group with only a number n + 1 beside it may not
    confirm, but what it prints still objects."""
    stray = [W("Figure", 190.0, 465.0), W("6", 212.0, 465.0)]
    words = sot(OPAMP, 100.0, 500.0) + sot(OPAMP_R, 200.0, 500.0) + stray
    wrong = {str(k + 1): s for k, s in enumerate(OPAMP)}
    nums = [w[:3] for w in words if w[0].isdecimal()]
    assert sorted(round(min(nums[i][1] for i in g)) for g in PD.whole_drawings(nums, 5)) == [100]
    assert sorted(round(min(nums[i][1] for i in g)) for g in PD.cut_drawings(nums, 5)) == [200]
    why = PD.placed_names(b"", [1], wrong, page(words))
    assert why and "VSS by 5" in why and "VDD by 2" in why, why
    v = gate(top_read(OPAMP, "SOT-23-5"), [(str(k + 1), s) for k, s in enumerate(OPAMP)], words, ["SOT-23-5", "SOT-23-5"])
    assert v["status"] == "unchecked" and " by " in v["why"], v
    # the objection reaches a confirmation on ANOTHER page too (as two whole drawings on two pages always did)
    two = lambda data, p: sot(OPAMP, 100.0, 500.0) if p == 1 else sot(OPAMP_R, 200.0, 500.0) + stray
    why = PD.placed_names(b"", [1, 2], wrong, two)
    assert why and "page 2" in why and "VSS by 5" in why, why
    # the outline with the stray number beside it confirms nothing by itself, even in its own order ...
    own = {str(k + 1): s for k, s in enumerate(OPAMP_R)}
    why = PD.placed_names(b"", [1], own, page(sot(OPAMP_R, 200.0, 500.0) + stray))
    assert why and "6" in why and "bigger" in why, why
    # ... and without the stray number it does, as before
    assert PD.placed_names(b"", [1], own, page(sot(OPAMP_R, 200.0, 500.0))) is None


def test_a_lone_number_across_from_a_single_row_does_not_silence_it():
    """Review 2026-12-09, HIGH 3 (_row_goes_on). Two three-lead rows with other pin orders; a lone '4' under the '3'
    of the part's own row made it 'the first row of a two-row outline'."""
    theirs, mine = row3(["GND", "OUT", "IN"], 100.0, 500.0), row3(["IN", "GND", "OUT"], 300.0, 500.0)
    wrong = {"1": "GND", "2": "OUT", "3": "IN"}
    for dy in (40.0, 70.0):
        words = theirs + mine + [W("4", 340.0, 500.0 - dy)]
        why = PD.placed_names(b"", [1], wrong, page(words))
        assert why and "IN by 1" in why and "GND by 2" in why, (dy, why)
        v = gate(front(["GND", "OUT", "IN"]), [("1", "GND"), ("2", "OUT"), ("3", "IN")], words, ["SOT-89-3", "TO-243AA"])
        assert v["status"] == "unchecked" and " by " in v["why"], (dy, v)


def test_a_bigger_packages_drawing_found_whole_still_objects_to_nothing():
    """What the n + 1 rule was written for stays: a 16-pin outline whose first row carries the 8-pin part's names in
    another order, and a 16-row pin table, are positively another package's (the outline is found whole by its
    numbering; the column keeps counting past n at its pitch). They neither confirm nor object."""
    small = ["CS", "DO", "WP", "GND", "DI", "CLK", "HOLD", "VCC"]
    big = ["HOLD", "VCC", "RESET", "NC", "NC", "NC", "CS", "DO", "WP", "GND", "NC", "NC", "NC", "NC", "DI", "CLK"]
    read = {str(k + 1): s for k, s in enumerate(small)}
    own = outline(small, x=262.0, y=640.0)
    wide = outline(big, x=262.0, y=500.0, pitch=18.0, wide=58.0)
    assert PD.placed_names(b"", [1], read, page(own + wide), dual=True) is None
    nums = [w[:3] for w in own + wide if w[0].isdecimal()]
    assert PD.cut_drawings(nums, 8) == [] and len(PD.whole_drawings(nums, 8)) == 1
    table = []
    for k, s in enumerate(big):                        # 'PIN NO. | PIN NAME', rows of uneven height
        y = 430.0 - 16.0 * k - (5.0 if k > 6 else 0.0)
        table += [W(str(k + 1), 103.0, y), W(s, 175.0, y)]
    assert PD.placed_names(b"", [1], read, page(own + table), dual=True) is None
    nums = [w[:3] for w in own + table if w[0].isdecimal()]
    assert PD.cut_drawings(nums, 8) == [] and len(PD.whole_drawings(nums, 8)) == 1
    # a column that stops at n + 1 is not told from the part's own table with one stray number under it: it objects
    nine = [w for w in table if not (w[0].isdecimal() and int(w[0]) > 9)]
    nums = [w[:3] for w in own + nine if w[0].isdecimal()]
    assert len(PD.cut_drawings(nums, 8)) == 1
    why = PD.placed_names(b"", [1], read, page(own + nine), dual=True)
    assert why and "VCC by 2" in why, why
    # 'keeps counting' is on the line itself and at its pitch: 9 and 10 in the next column, or far below, are no rows
    col = [(str(k + 1), 103.0, 430.0 - 16.0 * k) for k in range(8)]
    g = set(range(8))
    assert PD._line_goes_on(g, col + [("9", 103.0, 302.0), ("10", 104.5, 286.0)], 8)
    assert not PD._line_goes_on(g, col + [("9", 123.0, 302.0), ("10", 123.0, 286.0)], 8)        # beside the line
    assert not PD._line_goes_on(g, col + [("9", 103.0, 240.0), ("10", 103.0, 224.0)], 8)        # five pitches on
    assert not PD._line_goes_on(g, col + [("9", 103.0, 446.0), ("10", 103.0, 462.0)], 8)        # before the 1
    assert not PD._line_goes_on(g, col + [("9", 103.0, 302.0), ("9", 103.0, 286.0), ("10", 103.0, 270.0)], 8)
    # the two rows of the bigger outline printed one pin off level (no exact pattern): not found whole, so it objects
    bent = [(w[0], w[1], w[2] - 9.0, *w[3:]) if w[0].isdecimal() and int(w[0]) > 8 else w for w in wide]
    why = PD.placed_names(b"", [1], read, page(own + bent), dual=True)
    assert why and " by " in why, why


MAX_DIP = ["RO", "RE", "DE", "DI", "GND", "A", "B", "VCC"]
MAX_UMAX = ["B", "VCC", "RO", "RE", "DE", "DI", "GND", "A"]


def test_labels_with_no_printed_number_near_them_void_the_page():
    """Review 2026-12-09, HIGH 2. One page: a DIP/SO outline all in the text layer, and 250 pt along the part's own
    uMAX outline with its labels in the text but its pin numbers drawn as curves. Copies beyond reach of every
    number counted for nothing, so the DIP/SO outline confirmed a symbol built in its order. Label copies that stand
    by no printed number and in no running text are a drawing the text layer cannot number: with such copies of half
    the names or more, the page confirms nothing."""
    read = {str(k + 1): s for k, s in enumerate(MAX_DIP)}
    left = outline(MAX_DIP, x=122.0, y=245.0, pitch=13.7, wide=69.0)
    for x, y in ((372.0, 245.0), (372.0, 145.0), (122.0, 500.0)):
        far = [w for w in outline(MAX_UMAX, x=x, y=y, pitch=13.5, wide=69.0) if not w[0].isdecimal()]
        why = PD.placed_names(b"", [7], read, page(left + far), dual=True)
        assert why and "no pin number is printed" in why, (x, y, why)
    v = gate(reading(MAX_DIP, title="8-pin"), [(str(k + 1), s) for k, s in enumerate(MAX_DIP)], left + far,
             ["uMAX-8", "8-MSOP"], dual=True)
    assert v["status"] == "unchecked" and "no pin number is printed" in v["why"], v
    # the same labels in the same order far away object just the same: which order they stand in is not readable
    same = [w for w in outline(MAX_DIP, x=372.0, y=245.0, pitch=13.5, wide=69.0) if not w[0].isdecimal()]
    assert PD.placed_names(b"", [7], read, page(left + same), dual=True)
    # exactly half the names is enough; fewer (a legend, a block diagram's three rails) is not
    half = [w for w in far if w[0] in ("B", "VCC", "RO", "RE")]
    assert len(half) == 4 and PD.placed_names(b"", [7], read, page(left + half), dual=True)
    assert PD.placed_names(b"", [7], read, page(left + half[:3]), dual=True) is None
    # another page with the outline alone still confirms: the page with the unnumbered labels just confirms nothing
    two = lambda data, p: left + far if p == 7 else left
    assert PD.placed_names(b"", [7, 8], read, two, dual=True) is None
    assert PD.placed_names(b"", [7], read, page(left), dual=True) is None


def test_names_in_sentences_and_described_table_rows_void_nothing():
    """What 'in no running text' keeps: the names in a table of descriptions with no numbers, in headings and in
    notes are no drawing. The same column of bare names, with nothing said beside them, is not told from one."""
    read = {str(k + 1): s for k, s in enumerate(MAX_DIP)}
    left = outline(MAX_DIP, x=122.0, y=245.0, pitch=13.7, wide=69.0)
    rows, bare, heads = [], [], []
    for k, s in enumerate(MAX_UMAX):
        y = 600.0 - 14.0 * k
        rows += [W(s, 70.0, y)] + right_of(["Receiver", "output", "enable"], 111.0, y)
        bare += [W(s, 70.0, y)]
        heads += right_of(["Driver", "input", s], 300.0, y)
    assert PD.placed_names(b"", [7], read, page(left + rows), dual=True) is None
    assert PD.placed_names(b"", [7], read, page(left + heads), dual=True) is None
    why = PD.placed_names(b"", [7], read, page(left + bare), dual=True)
    assert why and "no pin number is printed" in why, why
    # a wide table's far column (Microchip's allocation tables: 'RA3 | 4 | ... | MCLR', 380 pt along the row): the name
    # on the line of its OWN pin's number in the table's number column is that row's cell; on another row it is not
    wide, crossed = [], []
    for k, s in enumerate(MAX_DIP):
        y = 600.0 - 14.0 * k
        wide += [W(str(k + 1), 70.0, y), W(s, 450.0, y)]
        crossed += [W(str(k + 1), 70.0, y), W(MAX_DIP[(k + 1) % 8], 450.0, y)]
    assert PD.placed_names(b"", [7], read, page(left + wide), dual=True) is None
    why = PD.placed_names(b"", [7], read, page(left + crossed), dual=True)
    assert why and "no pin number is printed" in why, why
    # a name with a printed number on its own line (a table's row, any number) is within that number's reach
    numbered = []
    for k, s in enumerate(MAX_UMAX):
        numbered += [W(s, 70.0, 600.0 - 14.0 * k), W(str(20 + k), 170.0, 600.0 - 14.0 * k)]
    assert PD.placed_names(b"", [7], read, page(left + numbered), dual=True) is None


# ---------------------------------------------------------------- review 2026-12-09, HIGH 4: the page's own bars
def G(text, left, y, size=8.0):
    """A word with the box of each of its letters, as page_words gives a real page's: (text, centre x, centre y,
    left, right, height, letter boxes)."""
    cw, h = 0.55 * size, 0.75 * size
    boxes = tuple((left + k * cw, y - h / 2, left + (k + 1) * cw, y + h / 2) for k in range(len(text)))
    return (text, left + cw * len(text) / 2, y, left, left + cw * len(text), h, boxes)


def bar_over(word, part=None):
    """The line a drawing draws over a word, or over one function of it: (left, bottom, right, top)."""
    if part is None:
        return (word[3], word[2] + word[5] / 2 + 1.0, word[4], word[2] + word[5] / 2 + 1.0)
    k = word[0].index(part)
    return (word[6][k][0], word[6][k][3] + 1.0, word[6][k + len(part) - 1][2], word[6][k][3] + 1.0)


def drawn(*bars, v=()):
    """What pdf_overline.page_bars gives for a page with these bars drawn over its words."""
    return lambda data, p: {"h": list(bars), "v": list(v), "font": []}


def pins_of(labels):
    return [(str(k + 1), s) for k, s in enumerate(labels)]


def test_a_bar_the_page_draws_is_compared_with_the_symbol():
    """Review 2026-12-09, HIGH 4. The drawing route never compared the page's own active-low marks with the symbol:
    a symbol and a read that both lack the bar the page draws over RE were confirmed by that very page."""
    words = outline(MAX_DIP, x=122.0, y=245.0, pitch=13.7, wide=69.0)
    re_word = next(w for w in words if w[0] == "RE")
    bars = drawn(bar_over(re_word))
    with_bar, without = ["RO", "/RE", "DE", "DI", "GND", "A", "B", "VCC"], MAX_DIP
    read = lambda labels: {str(k + 1): s for k, s in enumerate(labels)}
    kicad_bar = pins_of(["RO", "~{RE}", "DE", "DI", "GND", "A", "B", "VCC"])
    place = lambda labels, pins, b: PD.placed_names(b"", [7], read(labels), page(words), dual=True, pins=pins, bars_of=b)
    # KiCad's symbol (pins given) and a datasheet read's own symbol (pins not given: the read's labels are the symbol)
    for pins_bar, pins_plain in ((kicad_bar, pins_of(without)), (None, None)):
        assert place(with_bar, pins_bar, bars) is None                       # bar on the page, bar on the symbol
        assert place(without, pins_plain, drawn()) is None                   # none on either
        why = place(without, pins_plain, bars)                               # bar on the page, none on the symbol
        assert why and "RE" in why and "active low" in why and "pin 2" in why, why
        why = place(with_bar, pins_bar, drawn())                             # none on the page, bar on the symbol
        assert why and "RE" in why and "no active-low mark" in why, why
    # a bar over another word, a table's rule running far past the word, a line under it: no bar over RE
    de = next(w for w in words if w[0] == "DE")
    long_rule = (re_word[3] - 40.0, bar_over(re_word)[1], re_word[4] + 60.0, bar_over(re_word)[1])
    under = (re_word[3], re_word[2] - re_word[5] / 2 - 1.0, re_word[4], re_word[2] - re_word[5] / 2 - 1.0)
    for b in (bar_over(de), long_rule, under):
        assert place(with_bar, kicad_bar, drawn(b)), b
    assert place(without, pins_of(without), drawn(long_rule, under)) is None


def test_a_mark_printed_in_the_text_is_compared_with_the_symbol():
    """Winbond prints '/CS', '/WP', '/HOLD' as text. A symbol and a read without those marks were confirmed by the
    page that prints them (the reviewer's W25Q32JV attack)."""
    printed = ["/CS", "DO", "/WP", "GND", "DI", "CLK", "/HOLD", "VCC"]
    words = outline(printed)
    plain = ["CS", "DO", "WP", "GND", "DI", "CLK", "HOLD", "VCC"]
    read = lambda labels: {str(k + 1): s for k, s in enumerate(labels)}
    kicad = pins_of(["C\\S\\", "DO", "~{WP}", "GND", "DI", "CLK", "H\\O\\L\\D\\", "VCC"])     # KiCad writes C\\S\\ too
    assert PD.placed_names(b"", [6], read(printed), page(words), dual=True, pins=kicad) is None
    assert PD.placed_names(b"", [6], read(printed), page(words), dual=True) is None
    for pins in (pins_of(plain), None):
        why = PD.placed_names(b"", [6], read(plain), page(words), dual=True, pins=pins)
        assert why and "active low" in why and "CS" in why, why
    # '#' after the name and a small n before it are the same mark; a page that prints none objects to a marked symbol
    for style in (["CS#", "DO", "WP#", "GND", "DI", "CLK", "HOLD#", "VCC"], ["nCS", "DO", "nWP", "GND", "DI", "CLK", "nHOLD", "VCC"]):
        assert PD.placed_names(b"", [6], read(printed), page(outline(style)), dual=True, pins=kicad) is None
        assert PD.placed_names(b"", [6], read(plain), page(outline(style)), dual=True, pins=pins_of(plain))
    why = PD.placed_names(b"", [6], read(printed), page(outline(plain)), dual=True, pins=kicad)
    assert why and "no active-low mark" in why, why
    # a mark this code does not know ('CS*') is not read as 'no mark': the page confirms nothing
    star = ["CS*", "DO", "WP*", "GND", "DI", "CLK", "HOLD*", "VCC"]
    for labels, pins in ((plain, pins_of(plain)), (printed, kicad)):
        why = PD.placed_names(b"", [6], read(labels), page(outline(star)), dual=True, pins=pins)
        assert why and "cannot be told" in why, why


def test_a_bar_over_one_function_of_a_printed_word_is_compared_function_by_function():
    """Atmel prints '(PCINT5/RESET/ADC0/dW) PB5' with the bar over RESET only. KiCad names the pin ~{RESET}/PB5: the
    RESET part is compared with RESET's bar, the PB5 part with the plain PB5."""
    words = [w for w in outline(TINY) if w[0] != "(PCINT5/RESET/ADC0/dW)"]
    old = next(w for w in outline(TINY) if w[0] == "(PCINT5/RESET/ADC0/dW)")
    multi = G(old[0], old[3], old[2])
    pb5 = next(w for w in words if w[0] == "PB5")
    words.append(multi)
    kicad = pins_of(["~{RESET}/PB5", "XTAL1/PB3", "XTAL2/PB4", "GND", "AREF/PB0", "PB1", "PB2", "VCC"])
    no_bar = pins_of(["RESET/PB5"] + [s for _, s in kicad[1:]])
    place = lambda pins, b, labels=TINY: PD.placed_names(b"", [2], {str(k + 1): s for k, s in enumerate(labels)},
                                                         page(words), dual=True, pins=pins, bars_of=b)
    reset = drawn(bar_over(multi, "RESET"))
    assert place(kicad, reset) is None
    why = place(no_bar, reset)
    assert why and "RESET" in why and "active low" in why and "pin 1" in why, why
    why = place(kicad, drawn())
    assert why and "RESET" in why and "no active-low mark" in why, why
    # a bar over PB5 as well is one the symbol's PB5 does not have
    why = place(kicad, drawn(bar_over(multi, "RESET"), bar_over(pb5)))
    assert why and "PB5" in why and "active low" in why, why
    # one bar over the whole word bars every function in it: RESET's agrees with the symbol's, and with a symbol
    # that has no bar it does not; a read that lists the other functions plain disagrees with it too
    assert place(kicad, drawn(bar_over(multi))) is None
    why = place(no_bar, drawn(bar_over(multi)))
    assert why and "RESET" in why and "active low" in why, why
    # a bar over a function the symbol does not name (ADC0) says nothing of the symbol ...
    assert place(kicad, drawn(bar_over(multi, "RESET"), bar_over(multi, "ADC0"))) is None
    # ... but a read-built symbol names every function it read: its ADC0 has no bar, the page's has one
    marked = ["(PCINT5//RESET/ADC0/dW) PB5"] + TINY[1:]
    assert place(None, reset, marked) is None
    why = place(None, drawn(bar_over(multi, "RESET"), bar_over(multi, "ADC0")), marked)
    assert why and "ADC0" in why and "active low" in why, why
    why = place(None, drawn(bar_over(multi)), marked)
    assert why and "PCINT5" in why and "active low" in why, why
    # the same word with no boxes for its letters: a bar over part of it cannot be placed, so nothing is confirmed
    words[-1] = old
    why = place(kicad, drawn(bar_over(multi, "RESET")))
    assert why and "cannot be told" in why, why
    assert place(no_bar, drawn()) is None               # with no bar near it there is nothing to place


def test_the_bar_of_a_name_set_vertically_stands_at_its_left():
    """ATmega328P's TQFP: '(RESET/PCINT14)' runs up the page over pin 29, its bar a vertical line at the letters' left."""
    names = [f"S{k + 30}" for k in range(1, 9)]
    words = [w for w in outline(names) if w[0] != "S31"]
    one = next(w for w in outline(names) if w[0] == "1")
    cw, h = 5.0, 6.4                                   # a letter is cw long up the page and h wide across it
    text, left, bottom = "(RESET/S31)", one[1] - 20.0, one[2] - 4.0
    boxes = tuple((left, bottom + k * cw, left + h, bottom + (k + 1) * cw) for k in range(len(text)))
    words.append((text, left + h / 2, bottom + cw * len(text) / 2, left, left + h, cw * len(text), boxes))
    read = {str(k + 1): s for k, s in enumerate(["(/RESET/S31)"] + names[1:])}
    kicad = pins_of(["~{RESET}/S31"] + names[1:])
    k = text.index("RESET")
    bar = (left - 1.5, boxes[k][1], left - 1.5, boxes[k + 4][3])
    place = lambda pins, v, rd=read: PD.placed_names(b"", [3], rd, page(words), pins=pins, bars_of=drawn(v=v))
    assert place(kicad, [bar]) is None
    why = place(kicad, [])
    assert why and "RESET" in why and "no active-low mark" in why, why
    plain = pins_of(["RESET/S31"] + names[1:])
    why = place(plain, [bar], {**read, "1": "(RESET/S31)"})
    assert why and "RESET" in why and "active low" in why, why
    right = (left + h + 1.5, boxes[k][1], left + h + 1.5, boxes[k + 4][3])       # at the letters' feet: no bar
    assert place(kicad, [right])
    why = place(kicad, [(left - 1.5, boxes[0][1], left - 1.5, boxes[-1][3])])    # over the whole word: S31's too
    assert why and "S31" in why and "active low" in why, why


def test_a_slash_that_begins_a_printed_word_is_its_mark_only_after_a_space():
    """Winbond prints pin 7 as '/HOLD or /RESET (IO3)': each '/' begins a word after a space and is that word's
    mark. ATtiny1616's text layer cuts 'TOSC2/PB2' into 'TOSC2' and '/PB2' with no space between: that '/' is the
    name's separator, and PB2 carries no mark."""
    read = lambda labels: {str(k + 1): s for k, s in enumerate(labels)}
    printed = ["/CS", "DO (IO1)", "/WP (IO2)", "GND", "DI (IO0)", "CLK", "/HOLD or /RESET (IO3)", "VCC"]
    kicad = ["~{CS}", "DO/IO1", "~{WP}/IO2", "GND", "DI/IO0", "CLK", "~{HOLD}/~{RESET}/IO3", "VCC"]
    place = lambda pins, labels=printed: PD.placed_names(b"", [6], read(labels), page(outline(printed)), dual=True,
                                                         pins=pins and pins_of(pins))
    assert place(kicad) is None and place(None) is None
    for seven, low in (("~{HOLD}/RESET/IO3", "RESET"), ("HOLD/~{RESET}/IO3", "HOLD")):
        why = place(kicad[:6] + [seven, "VCC"])
        assert why and f"{low} by pin 7 is printed active low" in why, why
    why = place(None, printed[:6] + ["/HOLD or RESET (IO3)", "VCC"])           # a read that dropped RESET's mark
    assert why and "RESET by pin 7 is printed active low" in why, why
    # 'TOSC2' and '/PB2' set tight: one name, cut in two by the text layer
    names = ["VDD", "PA4", "PA5", "PB3", "TOSC2/PB2", "PB1", "PB0", "GND"]
    words = [w for w in outline(names) if w[0] != "TOSC2/PB2"]
    whole = next(w for w in outline(names) if w[0] == "TOSC2/PB2")
    cut = whole[3] + 5 * (whole[4] - whole[3]) / 9
    first = ("TOSC2", (whole[3] + cut) / 2, whole[2], whole[3], cut, whole[5])
    second = lambda gap: ("/PB2", (cut + whole[4]) / 2 + gap, whole[2], cut + gap, whole[4] + gap, whole[5])
    symbol = pins_of(["VDD", "PA4", "PA5", "PB3", "PB2", "PB1", "PB0", "GND"])
    tight = lambda ws, pins=symbol: PD.placed_names(b"", [6], read(names), page(words + ws), dual=True, pins=pins)
    assert tight([first, second(0.0)]) is None and tight([first, second(0.0)], None) is None
    # after a word space, or with no word before it, the '/' is PB2's own mark: the symbol's PB2 has none
    for ws in ([first, second(4.0)], [second(0.0)]):
        why = tight(ws)
        assert why and "PB2 by pin 5 is printed active low" in why, why
    # a number is no word a name was cut from: '5' then '/PB2' tight is pin 5's /PB2
    five = ("5", cut - 2.2, whole[2], cut - 4.4, cut, whole[5])
    assert 0 in PD._tight([second(0.0), first]) and not PD._tight([second(0.0), five])


def test_a_bar_drawn_off_its_name_is_that_names_bar_or_cannot_be_told():
    """ATmega32U4's drawing sets the bar of '(HWB)' a third of the name to its left. A bar of the name's length
    lying over most of it is that name's bar (a symbol without it disagrees); a bar over less of it is nobody's for
    certain, and then the page confirms nothing: it is never read as 'no bar'."""
    names = ["PE6", "UVCC", "D-", "D+", "UGND", "UCAP", "VBUS", "PE2 (HWB)"]
    words = [w for w in outline(names) if w[0] != "(HWB)"]
    old = next(w for w in outline(names) if w[0] == "(HWB)")
    hwb = G(old[0], old[3], old[2])
    read = {str(k + 1): s for k, s in enumerate(names[:7] + ["PE2 (/HWB)"])}
    with_bar, plain = pins_of(names[:7] + ["PE2/~{HWB}"]), pins_of(names[:7] + ["PE2/HWB"])
    left, right, top = hwb[6][1][0], hwb[6][3][2], hwb[2] + hwb[5] / 2 + 1.0
    off = lambda part: (left - part * (right - left), top, right - (part + 0.06) * (right - left), top)
    place = lambda pins, bar: PD.placed_names(b"", [3], read, page(words + [hwb]), dual=True, pins=pins,
                                              bars_of=drawn(bar))
    for part in (0.0, 0.3):
        assert place(with_bar, off(part)) is None, part
        why = place(plain, off(part))
        assert why and "HWB by pin 8 is printed active low" in why, why
    for part in (0.45, 0.7):
        for pins in (with_bar, plain):
            why = place(pins, off(part))
            assert why and "whether HWB by pin 8 is printed with a bar" in why and "cannot be told" in why, why
    # the reader itself, for a word of two functions: a bar over the end of one and the start of the next
    a, b = [(0.0, 0.0, 5.0, 7.0), (5.0, 0.0, 10.0, 7.0)], [(13.0, 0.0, 18.0, 7.0), (18.0, 0.0, 23.0, 7.0)]
    bars = lambda *h: {"h": list(h), "v": [], "font": []}
    assert PO.marks(bars((0.0, 8.0, 10.0, 8.0)), [a, b]) == [True, False]
    assert PO.marks(bars((0.0, 8.0, 23.0, 8.0)), [a, b]) == [True, True]
    assert PO.marks(bars((6.0, 8.0, 17.0, 8.0)), [a, b]) == [None, None]
    assert PO.marks(bars((4.0, 8.0, 17.0, 8.0)), [a, b]) == [None, None]          # most of one, much of the other
    assert PO.marks(bars((0.0, 8.0, 17.0, 8.0)), [a, b]) == [None, None]          # all of one and on over the next
    assert PO.marks(bars((4.0, 8.0, 14.0, 8.0)), [a, b]) == [True, False]         # set off its name, clear of the next
    assert PO.marks(bars((-40.0, 8.0, 80.0, 8.0)), [a, b]) == [False, False]      # a table's rule
    assert PO.marks(bars((0.0, -1.0, 10.0, -1.0)), [a, b]) == [False, False]      # a line under the letters
    # letters set in a font that draws the bar itself
    assert PO.marks({"h": [], "v": [], "font": [tuple(b)[0], tuple(b)[1]]}, [a, b]) == [False, True]


def test_a_mark_that_cannot_be_read_is_not_agreement():
    """The page's drawing cannot be read (no bars known), or the reader breaks: no label without a printed mark is
    taken for 'no bar'. The page confirms nothing; a mark printed in the text itself is still read."""
    words = outline(MAX_DIP, x=122.0, y=245.0, pitch=13.7, wide=69.0)
    read = {str(k + 1): s for k, s in enumerate(MAX_DIP)}

    def broken(data, p):
        raise RuntimeError("no such page")
    for b in ((lambda data, p: None), broken, (lambda data, p: {"h": "?"}), (lambda data, p: 7)):
        why = PD.placed_names(b"", [7], read, page(words), dual=True, bars_of=b)
        assert why and "cannot be told" in why, why
    # the real reader on bytes that are no PDF: the same answer, never an exception and never 'placed'
    assert PO.page_bars(b"not a pdf", 1) is None
    why = PD.placed_names(b"not a pdf", [7], read, page(words), dual=True, bars_of=PO.page_bars)
    assert why and "cannot be told" in why, why
    # a word whose letter boxes are not boxes (two numbers each): the mark reader breaks on it, and that is 'cannot
    # be told' too. Boxes for fewer letters than the word has are left aside: the word's own extent is used
    re_word = next(w for w in words if w[0] == "RE")
    rest = [w for w in words if w is not re_word]
    why = PD.placed_names(b"", [7], read, page(rest + [re_word + (((0.0, 0.0), (1.0, 1.0)),)]), dual=True, bars_of=drawn())
    assert why and "whether RE by pin 2" in why and "cannot be told" in why, why
    short = re_word + (((0.0, 0.0, 1.0, 1.0),),)
    assert PD.placed_names(b"", [7], read, page(rest + [short]), dual=True, bars_of=drawn()) is None
    why = PD.placed_names(b"", [7], read, page(rest + [short]), dual=True, bars_of=drawn(bar_over(re_word)))
    assert why and "RE by pin 2 is printed active low" in why, why
    # words from a test's own page with no bars given: there are none (every older test of this file relies on it)
    assert PD.placed_names(b"", [7], read, page(words), dual=True) is None


def test_a_real_pages_bars_are_read_and_compared_with_the_symbol():
    """The PDF readers themselves (page_words, pdf_overline.page_bars) on a page that draws a line over RE: the
    bar is found over its word and compared; a name set bottom to top has its bar at the letters' left."""
    try:
        import pypdfium2  # noqa: F401
    except ImportError:
        return
    lines = []
    for k in range(4):
        y = 700 - 20 * k
        lines += [(100, y, MAX_DIP[k]), (130, y, str(k + 1)), (170, y, str(8 - k)), (185, y, MAX_DIP[7 - k])]
    plain = _pdf(lines)
    re_word = next(w for w in PD.page_words(plain, 1) if w[0] == "RE")
    assert len(re_word[6]) == 2                                    # a box for each letter
    top = re_word[2] + re_word[5] / 2 + 1.2
    barred = _pdf(lines, b"0.5 w %.1f %.1f m %.1f %.1f l S" % (re_word[3], top, re_word[4], top))
    assert PO.page_bars(plain, 1) == {"h": [], "v": [], "font": []}
    assert len(PO.page_bars(barred, 1)["h"]) == 1 and not PO.page_bars(barred, 1)["v"]
    read = {str(k + 1): s for k, s in enumerate(MAX_DIP)}
    with_bar = pins_of(["RO", "~{RE}", "DE", "DI", "GND", "A", "B", "VCC"])
    place = lambda data, pins: PD.placed_names(data, [1], read, dual=True, pins=pins)
    assert place(plain, pins_of(MAX_DIP)) is None and place(barred, with_bar) is None
    why = place(barred, pins_of(MAX_DIP))
    assert why and "RE by pin 2 is printed active low" in why, why
    why = place(barred, None)                                      # the read's own labels as the symbol
    assert why and "RE by pin 2 is printed active low" in why, why
    why = place(plain, with_bar)
    assert why and "RE by pin 2 is printed with no active-low mark" in why, why
    # '(RESET/S31)' set bottom to top, a line at the left of RESET's letters
    upright = b"BT /F1 9 Tf 0 1 -1 0 300 500 Tm (\\(RESET/S31\\)) Tj ET"
    word = next(w for w in PD.page_words(_pdf(lines, upright), 1) if w[0] == "(RESET/S31)")
    low, high = word[6][1][1], word[6][5][3]
    data = _pdf(lines, upright + b" 0.5 w %.1f %.1f m %.1f %.1f l S" % (word[3] - 1.2, low, word[3] - 1.2, high))
    bars = PO.page_bars(data, 1)
    assert len(bars["v"]) == 1 and not bars["h"], bars
    span = next(w for w in PD._spans(PD.page_words(data, 1)) if w[0] == "(RESET/S31)")
    assert PD._printed_marks(span, bars) == [("RESET", True), ("S31", False)]
    assert PD._printed_marks(span, PO.page_bars(_pdf(lines, upright), 1)) == [("RESET", False), ("S31", False)]


from tests.fixtures_lite import lite


@lite
def test_the_release_gate_compares_the_pages_bars_with_the_symbol(monkeypatch):
    """judge() itself, with the page's words and bars as the PDF readers give them: KiCad's symbol and the picture
    read both without the bar the page draws (and both with a bar the page does not draw) stay unchecked."""
    words = outline(MAX_DIP, x=122.0, y=245.0, pitch=13.7, wide=69.0)
    re_word = next(w for w in words if w[0] == "RE")
    monkeypatch.setattr(PD, "page_words", lambda data, p: list(words))
    text = {7: "\n".join(w[0] for w in words)}
    with_bar = ["RO", "/RE", "DE", "DI", "GND", "A", "B", "VCC"]
    kicad_bar = pins_of(["RO", "~{RE}", "DE", "DI", "GND", "A", "B", "VCC"])
    packages = ["SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC"]
    judge = lambda labels, pins: PD.judge(reading(labels), pins, "other", packages, data=b"%PDF", page_list=[7], texts=text)
    monkeypatch.setattr(PO, "page_bars", drawn(bar_over(re_word)))
    assert judge(with_bar, kicad_bar)["status"] == "agreed"
    for pins in (pins_of(MAX_DIP), pins_of(MAX_DIP)[::-1]):                   # KiCad's symbol; a read-built one
        v = judge(MAX_DIP, pins)
        assert v["status"] == "unchecked" and "active low" in v["why"] and "RE" in v["why"], v
    monkeypatch.setattr(PO, "page_bars", drawn())
    assert judge(MAX_DIP, pins_of(MAX_DIP))["status"] == "agreed"
    v = judge(with_bar, kicad_bar)
    assert v["status"] == "unchecked" and "no active-low mark" in v["why"], v
    monkeypatch.setattr(PO, "page_bars", lambda data, p: None)                # the page's drawing cannot be read
    v = judge(MAX_DIP, pins_of(MAX_DIP))
    assert v["status"] == "unchecked" and "cannot be told" in v["why"], v


@lite
def test_the_release_gate_holds_the_symbol_to_the_marks_of_its_own_functions(monkeypatch):
    """KiCad names ATtiny85's pin 2 XTAL1/PB3; the page prints '(PCINT3/XTAL1/CLKI/OC1B/ADC3) PB3' with a bar over
    OC1B. A read that missed that bar says nothing wrong of KiCad's symbol, which has no OC1B; a symbol built from
    that read has an OC1B without the bar and is held. A function of the symbol that the read does not list never
    reaches the page: the read itself disagrees first."""
    words = [G(w[0], w[3], w[2]) for w in outline(TINY)]                       # every word with its letters' boxes
    one, two = (next(w for w in words if w[0] == t) for t in ("(PCINT5/RESET/ADC0/dW)", "(PCINT3/XTAL1/CLKI/OC1B/ADC3)"))
    monkeypatch.setattr(PD, "page_words", lambda data, p: list(words))
    monkeypatch.setattr(PO, "page_bars", drawn(bar_over(one, "RESET"), bar_over(two, "OC1B")))
    text = {2: "\n".join(w[0] for w in words)}
    packages = ["SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC"]
    judge = lambda labels, pins: PD.judge(reading(labels), pins, "other", packages, data=b"%PDF", page_list=[2], texts=text)
    read = ["(PCINT5//RESET/ADC0/dW) PB5"] + TINY[1:]                          # RESET's bar read, OC1B's missed
    kicad = ["~{RESET}/PB5", "XTAL1/PB3", "XTAL2/PB4", "GND", "AREF/PB0", "PB1", "PB2", "VCC"]
    assert judge(read, pins_of(kicad))["status"] == "agreed"
    v = judge(read, pins_of(read))
    assert v["status"] == "unchecked" and "OC1B by pin 2 is printed active low" in v["why"], v
    v = judge(read, pins_of(["RESET/PB5"] + kicad[1:]))                        # the read's bar against the symbol's none
    assert v["status"] == "disagreed", v
    v = judge(["(PCINT5/ADC0/dW) PB5"] + TINY[1:], pins_of(["RESET/PB5"] + kicad[1:]))
    assert v["status"] == "disagreed" and "pin 1" in v["why"], v


@lite
def test_a_page_check_that_breaks_leaves_the_part_unchecked(monkeypatch):
    """A page whose words are not what the reader should give (a coordinate that is no number): the page check
    breaks on it. The release gate answers 'unchecked' itself; it neither agrees nor passes the error on."""
    words = outline(MAX_DIP)
    text = {7: "\n".join(w[0] for w in words)}
    packages = ["SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC"]
    judge = lambda: PD.judge(reading(MAX_DIP), pins_of(MAX_DIP), "other", packages, data=b"%PDF", page_list=[7], texts=text)
    monkeypatch.setattr(PD, "page_words", lambda data, p: list(words))
    monkeypatch.setattr(PO, "page_bars", drawn())
    assert judge()["status"] == "agreed"
    for broken in (words[:3] + [("RE", "x", None, 0.0, 1.0, 6.0)] + words[3:], [("1", 1.0)] + words, None):
        monkeypatch.setattr(PD, "page_words", lambda data, p, b=broken: b if b is None else list(b))
        v = judge()
        assert v["status"] == "unchecked" and "could not be checked" in v["why"], v


# ---------------------------------------------------------------- second review 2026-12-09: guards only
def name_table(labels, x=70.0, y=480.0, step=14.0, name_x=100.0):
    """'PIN | NAME' rows as a text layer prints them: each number, then its name on the same line, printed plain."""
    out = []
    for k, s in enumerate(labels):
        out += [W(str(k + 1), x, y - step * k), W(s, name_x, y - step * k)]
    return out


def bar_off(word, part=0.5):
    """A line drawn at a word's top, set `part` of the word's length off to its left: whose bar it is is not told."""
    shift, top = part * (word[4] - word[3]), word[2] + word[5] / 2 + 1.0
    return (word[3] - shift, top, word[4] - shift, top)


def test_a_mark_that_cannot_be_told_is_never_outvoted():
    """Second review, HIGH A. The part's own outline draws RE's bar set half off the name (whose bar it is cannot be
    told), and a pin table on the pages read prints the names plain, as many tables do. The doubt was kept only for
    a whole drawing with every name placed, and looked at only after 'confirmed': the plain table confirmed a symbol
    WITHOUT the bar. A mark that cannot be told on any copy placed by its own pin now ends unchecked, whatever
    else on the pages confirms."""
    draw = outline(MAX_DIP, x=262.0, y=640.0, pitch=13.7, wide=69.0)
    table = name_table(MAX_DIP)
    re_word = next(w for w in draw if w[0] == "RE")
    read = {str(k + 1): s for k, s in enumerate(MAX_DIP)}
    none = {"h": [], "v": [], "font": []}
    place = lambda pages, words, bars: PD.placed_names(b"", pages, read, words, dual=True, pins=pins_of(MAX_DIP),
                                                       bars_of=bars)
    told = lambda why: bool(why) and "whether RE by pin 2 is printed with a bar" in why and "cannot be told" in why
    two = lambda data, p: draw if p == 7 else table
    off = drawn(bar_off(re_word))
    assert told(place([7], page(draw), off))                                   # the drawing alone: as before
    assert told(place([7], page(draw + table), off)), place([7], page(draw + table), off)    # + the table on its page
    for order in ([7, 8], [8, 7]):                                             # ... or on another page, read before or after
        assert told(place(order, two, off)), (order, place(order, two, off))
    # a mark this code does not know on the drawing's label ('RE*'), the table printing RE plain
    star = [("RE*", w[1] - 2.2, w[2], w[3] - 4.4, w[4], w[5]) if w is re_word else w for w in draw]
    assert told(place([7], page(star + table), drawn())), place([7], page(star + table), drawn())
    # the drawing's page cannot be read for bars at all; the table's page reads fine
    why = place([7, 8], two, lambda data, p: None if p == 7 else none)
    assert why and "cannot be told" in why, why
    # the drawing lacks one label (DI drawn as curves): its doubt about RE's bar counts all the same
    partial = [w for w in draw if w[0] != "DI"]
    assert told(place([7], page(partial + table), off)), place([7], page(partial + table), off)
    assert told(place([7], page(partial), off)), place([7], page(partial), off)
    # ... and so does the doubt of a drawing with a stray number beside it (it confirms nothing, but it is heard)
    stray = draw + [W("9", 262.0, 640.0 - 4 * 13.7)]
    assert told(place([7], page(stray + table), off)), place([7], page(stray + table), off)
    # a conflict is still a conflict first: the table gives RE and DE the other way round
    crossed = name_table(["RO", "DE", "RE"] + MAX_DIP[3:])
    why = place([7], page(draw + crossed), off)
    assert why and " by " in why and "cannot be told" not in why, why
    # with no bar drawn anywhere the outline and the table confirm, on one page or two, as before
    assert place([7], page(draw + table), drawn()) is None and place([7, 8], two, drawn()) is None
    assert place([7], page(partial + table), drawn()) is None


@lite
def test_the_release_gate_holds_a_part_whose_bar_cannot_be_told(monkeypatch):
    """HIGH A at judge(): symbol and picture read both WITHOUT RE's bar; the outline's bar stands half off the name
    and a plain pin table is on the page. 'agreed, 8 pins' before; unchecked now."""
    draw = outline(MAX_DIP, x=262.0, y=640.0, pitch=13.7, wide=69.0)
    table = name_table(MAX_DIP)
    re_word = next(w for w in draw if w[0] == "RE")
    packages = ["SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC"]
    monkeypatch.setattr(PD, "page_words", lambda data, p: list(draw + table))
    text = {7: "\n".join(w[0] for w in draw + table)}
    judge = lambda: PD.judge(reading(MAX_DIP), pins_of(MAX_DIP), "other", packages, data=b"%PDF", page_list=[7], texts=text)
    monkeypatch.setattr(PO, "page_bars", drawn(bar_off(re_word)))
    v = judge()
    assert v["status"] == "unchecked" and "whether RE by pin 2" in v["why"] and "cannot be told" in v["why"], v
    monkeypatch.setattr(PO, "page_bars", drawn())                              # no bar on the page: confirmed
    assert judge()["status"] == "agreed"


def upright(text, x, y, size=8.0):
    """A word set bottom to top, centred at (x, y): one letter above the other."""
    long = 0.55 * size * len(text)
    return (text, x, y, x - 0.375 * size, x + 0.375 * size, long)


def test_only_a_columns_row_excuses_a_far_name():
    """Second review, HIGH B. The excuse for a wide pin table ('RA3 | 4 | ... | MCLR': a name on the line of its own
    pin's number, however far along) held for ANY whole group of numbers on one line, also the single row of a
    TO-220 / TO-92 / SOT-89 seen from the front, where every number stands on the line of every label. Two front
    views on one baseline: another package's with its numbers in the text; the part's own 300 pt along with its
    labels in the text and its numbers drawn as curves. The far labels were excused and the other package's outline
    confirmed a symbol built in ITS order. A row is excused only in a column: one number to a line."""
    theirs = row3(["GND", "IN", "OUT"], 100.0, 500.0, pitch=40.0)
    wrong = {"1": "GND", "2": "IN", "3": "OUT"}
    for drop in (12.0, 6.0, 0.0):                      # the labels under the number row's line, or on it
        mine = [W(s, 400.0 + 40.0 * k, 500.0 - drop) for k, s in enumerate(["IN", "GND", "OUT"])]
        why = PD.placed_names(b"", [1], wrong, page(theirs + mine))
        assert why and "no pin number is printed" in why, (drop, why)
    assert PD.placed_names(b"", [1], wrong, page(theirs)) is None                # the outline alone: placed, as before
    # in the same order far along the row they are no more readable (which number each stands by is not printed)
    same = [W(s, 400.0 + 40.0 * k, 488.0) for k, s in enumerate(["GND", "IN", "OUT"])]
    assert PD.placed_names(b"", [1], wrong, page(theirs + same))
    # the same page turned a quarter: the numbers one above the other, every label set bottom to top on their line
    turned = []
    for k, s in enumerate(["GND", "IN", "OUT"]):
        turned += [W(str(k + 1), 300.0, 100.0 + 40.0 * k), upright(s, 312.0, 100.0 + 40.0 * k)]
    far = [upright(s, 312.0, 400.0 + 40.0 * k) for k, s in enumerate(["IN", "GND", "OUT"])]
    assert PD.placed_names(b"", [1], wrong, page(turned)) is None
    why = PD.placed_names(b"", [1], wrong, page(turned + far))
    assert why and "no pin number is printed" in why, why
    # what the excuse was written for stays: a table's number column, the names 380 pt along each row ...
    read = {str(k + 1): s for k, s in enumerate(MAX_DIP)}
    left = outline(MAX_DIP, x=122.0, y=245.0, pitch=13.7, wide=69.0)
    wide = [w for k, s in enumerate(MAX_DIP) for w in (W(str(k + 1), 70.0, 600.0 - 14.0 * k), W(s, 450.0, 600.0 - 14.0 * k))]
    assert PD.placed_names(b"", [7], read, page(left + wide), dual=True) is None
    # ... also on a turned page (the column lies along the page, each name set bottom to top far up its row)
    lying = [w for k, s in enumerate(MAX_DIP) for w in (W(str(k + 1), 100.0 + 14.0 * k, 70.0), upright(s, 100.0 + 14.0 * k, 450.0))]
    assert PD.placed_names(b"", [7], read, page(left + lying), dual=True) is None
    # two number columns side by side (two packages' pin numbers, the second in another order), the far name on
    # the line of a number of each: which of the two is its pin's is not told
    second = [W(str(8 - k), 200.0, 600.0 - 14.0 * k) for k in range(8)]
    why = PD.placed_names(b"", [7], read, page(left + wide + second), dual=True)
    assert why and "no pin number is printed" in why, why


@lite
def test_the_release_gate_holds_a_single_row_part_with_far_labels(monkeypatch):
    """HIGH B at judge(): a front-view read of the other package's outline, symbol and read in its order; the part's
    own labels stand 300 pt along the number row with no numbers in the text. 'agreed, 3 pins' before."""
    theirs = row3(["GND", "IN", "OUT"], 100.0, 500.0, pitch=40.0)
    mine = [W(s, 400.0 + 40.0 * k, 488.0) for k, s in enumerate(["IN", "GND", "OUT"])]
    symbol, packages = [("1", "GND"), ("2", "IN"), ("3", "OUT")], ["TO-220-3_Vertical", "TO-220-3"]
    monkeypatch.setattr(PO, "page_bars", drawn())
    judge = lambda words: PD.judge(front(["GND", "IN", "OUT"]), symbol, "other", packages, data=b"%PDF", page_list=[1],
                                   texts={1: "\n".join(w[0] for w in words)})
    monkeypatch.setattr(PD, "page_words", lambda data, p: list(theirs + mine))
    v = judge(theirs + mine)
    assert v["status"] == "unchecked" and "no pin number is printed" in v["why"], v
    monkeypatch.setattr(PD, "page_words", lambda data, p: list(theirs))        # the outline alone: confirmed
    assert judge(theirs)["status"] == "agreed"


def test_a_capitalised_pin_word_is_a_label_and_no_running_text():
    """Second review, HIGH C. The part's own pin assignment spelled out with capitals: 'Input  Ground  Output' under
    its own numbered outline, or ON Semi's note 'Pin 1. Input 2. Ground 3. Output' under a package drawing. Words in
    Title case read as running text and objected to nothing, so another package's outline on the page confirmed a
    symbol built in ITS order. A capitalised word that spells a pin out is a label wherever it stands: beside
    another pin's number it objects; where no number is printed it is a copy of a drawing the text does not number."""
    theirs = row3(["GND", "IN", "OUT"], 100.0, 500.0, pitch=40.0)
    wrong = {"1": "GND", "2": "IN", "3": "OUT"}
    place = lambda words: PD.placed_names(b"", [1], wrong, page(theirs + words))
    assert place([]) is None
    # its own outline, the labels in Title case (and in capitals, which objected before too)
    for labels in (["Input", "Ground", "Output"], ["INPUT", "GROUND", "OUTPUT"]):
        why = place(row3(labels, 400.0, 500.0, pitch=40.0))
        assert why and "IN by 1" in why and "GND by 2" in why, (labels, why)
    # the note under the other package's outline: 'Ground' stands by its 3, not by GND's own 1
    note = right_of(["Pin", "1.", "Input", "2.", "Ground", "3.", "Output"], 80.0, 458.0)
    why = place(note)
    assert why and "GND by 3" in why, why
    # the note, or the same as a list, far from every printed number: three names where no number is printed
    for far in (right_of(["Pin", "1.", "Input", "2.", "Ground", "3.", "Output"], 400.0, 500.0),
                right_of(["Pin", "1.", "Input"], 400.0, 500.0) + right_of(["2.", "Ground"], 420.0, 488.0)
                + right_of(["3.", "Output"], 420.0, 476.0),
                right_of(["Input", "voltage"], 300.0, 300.0) + right_of(["Ground", "pin"], 300.0, 280.0)
                + right_of(["Output", "voltage"], 300.0, 260.0)):
        why = place(far)
        assert why and "no pin number is printed" in why, why
    # the same words in lower case are a sentence's, near a number or far from all: they object to nothing, as before
    for words in (right_of(["the", "input", "and", "the", "ground", "of", "the", "output"], 80.0, 458.0),
                  right_of(["an", "input", "to", "ground", "or", "output"], 300.0, 300.0)):
        assert place(words) is None, words
    # a capitalised pin word beside its OWN pin's number objects to nothing (a table's 'GND | Ground' row) ...
    described = [w for k, s in enumerate(["Ground", "Input", "Output"])
                 for w in right_of([s, "pin"], 100.0 + 40.0 * k - 2.2 * len(s), 476.0 - 9.0 * k)]
    assert [w[0] for w in described[::2]] == ["Ground", "Input", "Output"] and place(described) is None
    crossed = [w for k, s in enumerate(["Input", "Ground", "Output"])
               for w in right_of([s, "pin"], 100.0 + 40.0 * k - 2.2 * len(s), 476.0 - 9.0 * k)]
    why = place(crossed)
    assert why and "IN by 1" in why and "GND by 2" in why, why
    # ... and one such word far from every number is no drawing: fewer than half of the names
    assert place(right_of(["Ground", "plane"], 300.0, 300.0)) is None
    assert place(right_of(["Ground", "plane"], 300.0, 300.0) + right_of(["Output", "stage"], 300.0, 280.0))


@lite
def test_the_release_gate_holds_a_part_whose_own_pins_are_spelled_out_in_title_case(monkeypatch):
    """HIGH C at judge(): symbol and read in the other package's order; the part's own outline (or the note under
    the other one) spells the pins out in Title case. 'agreed, 3 pins' before."""
    theirs = row3(["GND", "IN", "OUT"], 100.0, 500.0, pitch=40.0)
    symbol, packages = [("1", "GND"), ("2", "IN"), ("3", "OUT")], ["TO-220-3_Vertical", "TO-220-3"]
    monkeypatch.setattr(PO, "page_bars", drawn())
    for mine in (row3(["Input", "Ground", "Output"], 400.0, 500.0, pitch=40.0),
                 right_of(["Pin", "1.", "Input", "2.", "Ground", "3.", "Output"], 80.0, 458.0),
                 right_of(["Pin", "1.", "Input", "2.", "Ground", "3.", "Output"], 400.0, 500.0)):
        words = theirs + mine
        monkeypatch.setattr(PD, "page_words", lambda data, p, words=words: list(words))
        v = PD.judge(front(["GND", "IN", "OUT"]), symbol, "other", packages, data=b"%PDF", page_list=[1],
                     texts={1: "\n".join(w[0] for w in words)})
        assert v["status"] == "unchecked" and (" by " in v["why"] or "no pin number is printed" in v["why"]), v
    monkeypatch.setattr(PD, "page_words", lambda data, p: list(theirs))
    v = PD.judge(front(["GND", "IN", "OUT"]), symbol, "other", packages, data=b"%PDF", page_list=[1],
                 texts={1: "\n".join(w[0] for w in theirs)})
    assert v["status"] == "agreed", v


STM = ["VDD", "RST", "PA1", "GND", "PB1", "PB2", "PB3", "VSS2"]


def test_a_prefix_the_name_reader_drops_is_a_mark_that_cannot_be_told():
    """Second review, LOW 1. STM32's NRST, ST's NOE / NWE, a '#RST': eval.score.norm_name takes a capital N before
    two letters, or a '#', off the front of a name as its active-low mark (NRST is the pin RST), and active_low
    reads no mark in either. The page's NRST beside a symbol's plain RST was 'no mark on either side': agreed.
    A prefix the page prints and the symbol's own name does not keep is a mark that cannot be told."""
    read = lambda two: {str(k + 1): s for k, s in enumerate([STM[0], two] + STM[2:])}
    for printed, base in (("NRST", "RST"), ("#RST", "RST"), ("NOE", "OE"), ("Nrst", "RST")):
        words = outline([STM[0], printed] + STM[2:])
        plain, marked = pins_of([STM[0], base] + STM[2:]), pins_of([STM[0], "~{" + base + "}"] + STM[2:])
        for pins in (plain, marked):                   # a symbol with no mark, and one with the bar: neither is told
            for two in (printed, base):                # the picture read as printed, or as the symbol has it
                why = PD.placed_names(b"", [1], read(two if pins is plain else "/" + base), page(words), dual=True, pins=pins)
                assert why and f"whether {base} by pin 2" in why and "cannot be told" in why, (printed, two, why)
        why = PD.placed_names(b"", [1], read(base), page(words), dual=True)        # the read's own labels as the symbol
        assert why and "cannot be told" in why, (printed, why)
        # the symbol's own name keeps the prefix: it is spelled as the page spells it, and placed as before
        same = pins_of([STM[0], printed] + STM[2:])
        assert PD.placed_names(b"", [1], read(printed), page(words), dual=True, pins=same) is None, printed
        assert PD.placed_names(b"", [1], read(printed), page(words), dual=True) is None, printed
        # ... and the other way round: the symbol's NRST by a page that prints a plain RST
        bare = outline([STM[0], base] + STM[2:])
        why = PD.placed_names(b"", [1], read(printed), page(bare), dual=True, pins=same)
        assert why and "cannot be told" in why, (printed, why)
    # a symbol that spells the prefix another way than the page ('#RST' for the page's NRST) is not told either
    why = PD.placed_names(b"", [1], read("#RST"), page(outline([STM[0], "NRST"] + STM[2:])), dual=True,
                          pins=pins_of([STM[0], "#RST"] + STM[2:]))
    assert why and "cannot be told" in why, why
    # the marks active_low does read are compared as before: a symbol without one disagrees with the page
    for printed in ("nRST", "RST#", "/RST", "~RST"):
        why = PD.placed_names(b"", [1], read("RST"), page(outline([STM[0], printed] + STM[2:])), dual=True, pins=pins_of(STM))
        assert why and "RST by pin 2 is printed active low" in why, (printed, why)
    # an overline given as a character after some letters only, a '~' or '#' inside the name: marks nobody reads
    for printed in ("RST̅", "R̅ST", "RS~T", "RS#T", "R\\ST"):
        why = PD.placed_names(b"", [1], read("RST"), page(outline([STM[0], printed] + STM[2:])), dual=True, pins=pins_of(STM))
        assert why and "whether RST by pin 2" in why and "cannot be told" in why, (printed, why)
    # names that only begin with N are untouched: NC (one letter follows), a pin both sides call NTC
    ntc = ["VDD", "NTC", "NC", "GND", "PB1", "PB2", "PB3", "VSS2"]
    assert PD.placed_names(b"", [1], {str(k + 1): s for k, s in enumerate(ntc)}, page(outline(ntc)), dual=True,
                           pins=pins_of(ntc)) is None
    # the reader itself: what it gives with no symbol name to keep a prefix, and with one
    span = lambda t: next(w for w in PD._spans([W(t, 100.0, 300.0)]) if w[0] == t)
    none = {"h": [], "v": [], "font": []}
    assert PD._printed_marks(span("NRST"), none) == [("RST", None)]
    assert PD._printed_marks(span("NRST"), none, (), {"RST": "N"}) == [("RST", False)]
    assert PD._printed_marks(span("NRST"), none, (), {"RST": "#"}) == [("RST", None)]
    assert PD._printed_marks(span("RST"), none, (), {"RST": "N"}) == [("RST", None)]
    assert PD._printed_marks(span("RST"), none, (), {"RST": ""}) == [("RST", False)]
    assert PD._printed_marks(span("RST"), none) == [("RST", False)]
    assert PD._printed_marks(span("nRST"), none, (), {"RST": ""}) == [("RST", True)]


@lite
def test_the_release_gate_holds_a_symbol_without_the_prefix_the_page_prints(monkeypatch):
    """LOW 1 at judge(): the page prints NRST, KiCad's symbol (or the read's) names the pin RST with no mark."""
    packages = ["SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC"]
    words = outline([STM[0], "NRST"] + STM[2:])
    monkeypatch.setattr(PD, "page_words", lambda data, p: list(words))
    monkeypatch.setattr(PO, "page_bars", drawn())
    text = {1: "\n".join(w[0] for w in words)}
    judge = lambda labels, pins: PD.judge(reading(labels), pins, "other", packages, data=b"%PDF", page_list=[1], texts=text)
    for labels in ([STM[0], "NRST"] + STM[2:], STM):
        v = judge(labels, pins_of(STM))
        assert v["status"] == "unchecked" and "whether RST by pin 2" in v["why"] and "cannot be told" in v["why"], v
    assert judge([STM[0], "NRST"] + STM[2:], pins_of([STM[0], "NRST"] + STM[2:]))["status"] == "agreed"


def test_a_function_the_symbol_gives_with_and_without_a_bar_is_never_confirmed():
    """_wanted(): a symbol whose pin name lists one function twice, once with the bar and once without ('INT/~{INT}',
    a pin of settable sense written both ways), says nothing of that function's mark. Whatever the page prints, the
    mark cannot be told (the spelling written last used to be taken as the symbol's)."""
    names = ["VDD", "INT", "PA1", "GND", "PB1", "PB2", "PB3", "VSS2"]
    words = outline(names)
    int_word = next(w for w in words if w[0] == "INT")
    for two in ("INT/~{INT}", "~{INT}/INT", "/INT INT"):
        pins = pins_of([names[0], two] + names[2:])
        read = {str(k + 1): s for k, s in enumerate(names)}
        want, _, kept = PD._wanted(read, pins, read)
        assert want["2"] == {"INT": None} and want["1"] == {"VDD": False} and kept["2"] == {"INT": ""}, (two, want)
        for bars in (drawn(bar_over(int_word)), drawn()):          # the page prints INT with a bar, or without
            why = PD.placed_names(b"", [1], read, page(words), dual=True, pins=pins, bars_of=bars)
            assert why and "whether INT by pin 2 is printed with a bar" in why and "cannot be told" in why, (two, why)
    # a symbol that gives it one way only is compared as ever
    assert PD._wanted({"2": "INT"}, [("2", "~{INT}/IRQ")], ["2"])[0] == {"2": {"INT": True, "IRQ": False}}
    assert PD.placed_names(b"", [1], dict(read, **{"2": "/INT"}), page(words), dual=True,
                           pins=pins_of([names[0], "~{INT}"] + names[2:]), bars_of=drawn(bar_over(int_word))) is None
    # the same for a prefix the symbol writes both ways ('NRST/RST'): which spelling is its own is not told
    assert PD._wanted({"2": "RST"}, [("2", "NRST/RST")], ["2"])[2] == {"2": {"RST": None}}


@lite
def test_the_release_gate_holds_a_symbol_that_gives_a_function_both_ways(monkeypatch):
    """G13 at judge(): the read writes '/INT' (it saw the bar), the symbol names the pin 'INT/~{INT}': read and
    symbol agree with each other (the last spelling decides there), and the page draws the bar. 'agreed' if the
    last spelling were taken as the symbol's mark; unchecked, since the symbol says both."""
    names = ["VDD", "INT", "PA1", "GND", "PB1", "PB2", "PB3", "VSS2"]
    words = outline(names)
    int_word = next(w for w in words if w[0] == "INT")
    packages = ["SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC"]
    monkeypatch.setattr(PD, "page_words", lambda data, p: list(words))
    monkeypatch.setattr(PO, "page_bars", drawn(bar_over(int_word)))
    text = {1: "\n".join(w[0] for w in words)}
    judge = lambda two: PD.judge(reading([names[0], "/INT"] + names[2:]), pins_of([names[0], two] + names[2:]), "other",
                                 packages, data=b"%PDF", page_list=[1], texts=text)
    v = judge("INT/~{INT}")
    assert v["status"] == "unchecked" and "whether INT by pin 2" in v["why"] and "cannot be told" in v["why"], v
    assert judge("~{INT}")["status"] == "agreed"


def test_the_pieces_of_a_bar_beside_a_name_set_vertically_are_one_bar():
    """pdf_overline.page_bars: a name set bottom to top has its bar at the letters' left, and a PDF may draw that
    bar in pieces that continue each other up the page (as TI draws AD-EN's bar in three). They are joined as a
    horizontal bar's pieces are, on the page turned a quarter; left apart, no piece covers the name and its bar
    could not be told. Pieces with a gap between them stay apart."""
    try:
        import pypdfium2  # noqa: F401
    except ImportError:
        return
    lines = []
    for k in range(4):
        y = 700 - 20 * k
        lines += [(100, y, MAX_DIP[k]), (130, y, str(k + 1)), (170, y, str(8 - k)), (185, y, MAX_DIP[7 - k])]
    text = b"BT /F1 9 Tf 0 1 -1 0 300 500 Tm (\\(RESET/S31\\)) Tj ET"
    word = next(w for w in PD.page_words(_pdf(lines, text), 1) if w[0] == "(RESET/S31)")
    low, high, x = word[6][1][1], word[6][5][3], word[3] - 1.2
    stroke = lambda a, b, at=x: b" 0.5 w %.2f %.2f m %.2f %.2f l S" % (at, a, at, b)
    one, two = low + 0.4 * (high - low), low + 0.7 * (high - low)
    span = lambda data: next(w for w in PD._spans(PD.page_words(data, 1)) if w[0] == "(RESET/S31)")
    for pieces in (stroke(low, one) + stroke(one, two) + stroke(two, high),
                   stroke(two, high) + stroke(low, one) + stroke(one, two)):          # in whatever order they are drawn
        data = _pdf(lines, text + pieces)
        bars = PO.page_bars(data, 1)
        assert len(bars["v"]) == 1 and not bars["h"], bars
        assert abs(bars["v"][0][1] - low) < 0.05 and abs(bars["v"][0][3] - high) < 0.05 and abs(bars["v"][0][0] - x) < 0.05, bars
        assert PD._printed_marks(span(data), bars) == [("RESET", True), ("S31", False)]
    # a gap of two points between the pieces, or a piece on another line (a point to the left): not one bar
    half = (low + high) / 2
    for pieces in (stroke(low, one) + stroke(one + 2.0, high), stroke(low, half) + stroke(half, high, x - 1.0)):
        data = _pdf(lines, text + pieces)
        bars = PO.page_bars(data, 1)
        assert len(bars["v"]) == 2, bars
        assert PD._printed_marks(span(data), bars) == [("RESET", None), ("S31", False)]


def test_one_bar_over_a_label_of_two_words_is_not_read_as_no_bar():
    """Second review (atk2_twonames). Pin 2's label printed as two words, 'RE DE', under ONE drawn line. Each word
    was looked at alone: a line that runs on past the word is a table's rule, so both read 'no bar' and a symbol
    without any bar agreed. One line over a whole run of words that the copy is one of is the bar of every name
    under it or of none: from this word alone it cannot be told."""
    labels = ["RO", "RE DE", "A1", "DI", "GND", "A", "B", "VCC"]
    words = outline(labels, x=262.0, y=640.0, pitch=13.7, wide=69.0)
    re_w, de_w = (next(w for w in words if w[0] == t) for t in ("RE", "DE"))
    top = re_w[2] + re_w[5] / 2 + 1.0
    both, first = (re_w[3], top, de_w[4], top), (re_w[3], top, re_w[4], top)
    rule = (re_w[3] - 60.0, top, de_w[4] + 200.0, top)
    for two in ("RE DE", "RE/DE"):
        sym = pins_of([labels[0], two] + labels[2:])
        read = {n: s for n, s in sym}
        place = lambda *bars: PD.placed_names(b"", [7], read, page(words), dual=True, pins=sym, bars_of=drawn(*bars))
        why = place(both)
        assert why and "by pin 2 is printed with a bar" in why and "cannot be told" in why, (two, why)
        why = place(first)                                 # a bar over RE alone is RE's: compared as before
        assert why and "RE by pin 2 is printed active low" in why, (two, why)
        assert place() is None and place(rule) is None     # no bar; a table's rule far past both words
        barred = pins_of([labels[0], "~{RE}/~{DE}"] + labels[2:])      # nor is a symbol with both bars confirmed by it
        why = PD.placed_names(b"", [7], {n: s for n, s in barred}, page(words), dual=True, pins=barred, bars_of=drawn(both))
        assert why and "cannot be told" in why, why
    # a bar over one function inside a run of words says nothing of the run's other words (ATtiny85's
    # '(PCINT5/RESET/ADC0/dW) PB5': the bar over RESET, PB5 plain), as before
    tiny = [w for w in outline(TINY) if w[0] != "(PCINT5/RESET/ADC0/dW)"]
    old = next(w for w in outline(TINY) if w[0] == "(PCINT5/RESET/ADC0/dW)")
    multi = G(old[0], old[3], old[2])
    kicad = pins_of(["~{RESET}/PB5", "XTAL1/PB3", "XTAL2/PB4", "GND", "AREF/PB0", "PB1", "PB2", "VCC"])
    assert PD.placed_names(b"", [2], TINY_READ, page(tiny + [multi]), dual=True, pins=kicad,
                           bars_of=drawn(bar_over(multi, "RESET"))) is None
    # the reader itself: the runs a copy is one word of are handed to it
    spans = PD._spans(words)
    one = next(w for w in spans if w[0] == "RE")
    run = [w for w in spans if w[0] == "REDE"]
    bars = lambda *h: {"h": list(h), "v": [], "font": []}
    assert len(run) == 1 and PD._wider(spans)[one[-1]] == run
    assert PD._printed_marks(one, bars(both), (), None, run) == [("RE", None)]
    assert PD._printed_marks(one, bars(both)) == [("RE", False)]                 # (with no run given: the word alone)
    assert PD._printed_marks(one, bars(first), (), None, run) == [("RE", True)]
    assert PD._printed_marks(one, bars(rule), (), None, run) == [("RE", False)]
    assert PD._printed_marks(one, bars(), (), None, run) == [("RE", False)]


@lite
def test_the_release_gate_holds_a_part_with_one_bar_over_two_names(monkeypatch):
    """The same at judge(): symbol and read both with a plain 'RE/DE' on pin 2, the page draws one line over both
    words. 'agreed, 8 pins' before."""
    labels = ["RO", "RE DE", "A1", "DI", "GND", "A", "B", "VCC"]
    words = outline(labels, x=262.0, y=640.0, pitch=13.7, wide=69.0)
    re_w, de_w = (next(w for w in words if w[0] == t) for t in ("RE", "DE"))
    top = re_w[2] + re_w[5] / 2 + 1.0
    sym = pins_of([labels[0], "RE/DE"] + labels[2:])
    packages = ["SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC"]
    monkeypatch.setattr(PD, "page_words", lambda data, p: list(words))
    text = {7: "\n".join(w[0] for w in words)}
    judge = lambda: PD.judge(reading([s for _, s in sym]), sym, "other", packages, data=b"%PDF", page_list=[7], texts=text)
    monkeypatch.setattr(PO, "page_bars", drawn((re_w[3], top, de_w[4], top)))
    v = judge()
    assert v["status"] == "unchecked" and "cannot be told" in v["why"], v
    monkeypatch.setattr(PO, "page_bars", drawn())
    assert judge()["status"] == "agreed"


def test_a_capitalised_pin_word_is_seen_through_its_punctuation():
    """Found while closing HIGH C: the same note printed 'Pin 1. Input, 2. Ground, 3. Output.', a list '(Input)',
    labels 'Input:' under the part's own outline. The comma, colon or bracket stays in the word's name, so it was
    no pin word at all: it neither objected nor counted as a label with no number. A capitalised word that spells
    a pin out is that pin's word through the punctuation glued to it; it still confirms nothing."""
    theirs = row3(["GND", "IN", "OUT"], 100.0, 500.0, pitch=40.0)
    wrong = {"1": "GND", "2": "IN", "3": "OUT"}
    place = lambda words, read=wrong: PD.placed_names(b"", [1], read, page(theirs + words))
    for labels in (["Input:", "Ground:", "Output:"], ["INPUT,", "GROUND,", "OUTPUT"], ["(Input)", "(Ground)", "(Output)"]):
        why = place(row3(labels, 400.0, 500.0, pitch=40.0))
        assert why and "IN by 1" in why and "GND by 2" in why, (labels, why)
    why = place(right_of(["Pin", "1.", "Input,", "2.", "Ground,", "3.", "Output."], 80.0, 458.0))
    assert why and "GND by 3" in why, why
    for far in (right_of(["Pin", "1.", "Input,", "2.", "Ground,", "3.", "Output."], 400.0, 500.0),
                right_of(["(Input)"], 400.0, 440.0) + right_of(["(Ground)"], 400.0, 428.0) + right_of(["(Output)"], 400.0, 416.0)):
        why = place(far)
        assert why and "no pin number is printed" in why, why
    # in lower case the words are a sentence's, with their commas or without: nothing objects, as before
    assert place(right_of(["connect", "the", "input,", "the", "ground,", "and", "the", "output."], 80.0, 458.0)) is None
    assert place([W("ground.", 180.0, 470.0)]) is None
    # by its OWN pin's number the word objects to nothing ('1 GND Ground.' in a table) ...
    assert place([W("Ground.", 100.0, 476.0)]) is None
    # ... and it confirms nothing: an outline that prints 'INPUT,' is not a copy of the label INPUT (it was none
    # before, and a word read through its punctuation may only object)
    reg = {"1": "INPUT", "2": "GROUND", "3": "OUTPUT"}
    assert PD.placed_names(b"", [1], reg, page(row3(["INPUT", "GROUND", "OUTPUT"], 100.0, 500.0, pitch=40.0))) is None
    why = PD.placed_names(b"", [1], reg, page(row3(["INPUT,", "GROUND,", "OUTPUT."], 100.0, 500.0, pitch=40.0)))
    assert why and "0 of 3 names placed" in why, why


@lite
def test_the_release_gate_sees_a_pin_word_through_its_punctuation(monkeypatch):
    """The same at judge(): the note 'Pin 1. Input, 2. Ground, 3. Output.' under the other package's outline."""
    theirs = row3(["GND", "IN", "OUT"], 100.0, 500.0, pitch=40.0)
    words = theirs + right_of(["Pin", "1.", "Input,", "2.", "Ground,", "3.", "Output."], 80.0, 458.0)
    symbol, packages = [("1", "GND"), ("2", "IN"), ("3", "OUT")], ["TO-220-3_Vertical", "TO-220-3"]
    monkeypatch.setattr(PO, "page_bars", drawn())
    monkeypatch.setattr(PD, "page_words", lambda data, p: list(words))
    v = PD.judge(front(["GND", "IN", "OUT"]), symbol, "other", packages, data=b"%PDF", page_list=[1],
                 texts={1: "\n".join(w[0] for w in words)})
    assert v["status"] == "unchecked" and "GND by 3" in v["why"], v
