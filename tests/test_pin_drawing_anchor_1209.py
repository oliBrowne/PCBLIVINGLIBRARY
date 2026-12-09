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
def _pdf(lines):
    """A one-page PDF with each (x, y, text) set on its own, in a standard font."""
    import io
    content = b" ".join(b"BT /F1 9 Tf %d %d Td (%s) Tj ET" % (x, y, t.encode()) for x, y, t in lines)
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


# ---------------------------------------------------------------- the whole verdict (judge)
def reading(labels, title="", notes=""):
    """A drawing read of a two-row outline as pin_drawing.parse gives it: labels[0] is pin 1."""
    n = len(labels)
    terms = [{"number": str(k + 1), "label": labels[k], "side": "left", "position": k + 1} for k in range(n // 2)] + \
            [{"number": str(n - k), "label": labels[n - 1 - k], "side": "right", "position": k + 1} for k in range(n // 2)]
    return {"found": True, "title": title, "view": "top", "printed": True, "terminals": terms, "connections": {},
            "notes": notes, "instructions": []}


def verdict(read_labels, symbol, printed, packages=("SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC"), words=None, **kw):
    """judge() of a symbol [(num, name)] against a read, on a page whose text layer prints the outline `printed`."""
    words = outline(printed) if words is None else words
    text = "\n".join(w[0] for w in words)
    return PD.judge(reading(read_labels, **kw), symbol, "other", list(packages), data=b"%PDF", page_list=[1],
                    texts={1: text}, placed=lambda m: PD.placed_names(b"", [1], m, words_of=page(words), dual=True))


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


def test_a_symbol_without_the_bar_the_drawing_shows_disagrees():
    drawn = ["RO", "/RE", "DE", "DI", "GND", "A", "B", "VCC"]            # the read writes a drawn bar as '/'
    printed = ["RO", "RE", "DE", "DI", "GND", "A", "B", "VCC"]           # the text layer has the letters only
    with_bar = [(str(k + 1), s) for k, s in enumerate(["RO", "~{RE}", "DE", "DI", "GND", "A", "B", "VCC"])]
    assert verdict(drawn, with_bar, printed)["status"] == "agreed"
    without = [(n, s.replace("~{RE}", "RE")) for n, s in with_bar]
    v = verdict(drawn, without, printed)
    assert v["status"] == "disagreed" and "pin 2" in v["why"], v
    v = verdict(printed, with_bar, printed)                              # the bar the symbol has is not drawn
    assert v["status"] == "disagreed" and "pin 2" in v["why"], v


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
    # a name with a printed number on its own line (a table's row, any number) is within that number's reach
    numbered = []
    for k, s in enumerate(MAX_UMAX):
        numbered += [W(s, 70.0, 600.0 - 14.0 * k), W(str(20 + k), 170.0, 600.0 - 14.0 * k)]
    assert PD.placed_names(b"", [7], read, page(left + numbered), dual=True) is None
