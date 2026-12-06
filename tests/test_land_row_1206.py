"""A family datasheet's land TABLE (one row per size code), checked against the read's two-pad land (ecadlib.land_text,
2026-12-06): the row is the one whose code the part's own ordering line prints, and which printed number is the gap,
the pad length and the pad width comes from the table's column letters and the land drawing's letters, never from the
read. Also: a lone land drawing printed enlarged (2:1), and two drawings told apart by an inductance caption.
Every wrong or unsure case below must stay "unchecked" (or "disagreed"): only "agreed" releases a part.
Plain functions: python3 -m tests.run_all test_land_row_1206"""
from ecadlib import crosscheck as CC, land_text as LT


def r(x, y, text, vertical=False, size=8.0):
    return (float(x), float(y), text, size, vertical)


STD_ROWS = [("B (ø4)", 1.0, 2.5, 1.6), ("C (ø5)", 1.5, 2.8, 1.6), ("D (ø6.3)", 1.8, 3.2, 1.6),
            ("D8 (ø6.3x7.7L)", 1.8, 3.2, 1.6), ("E (ø8x6.2L)", 2.2, 4.0, 1.6), ("F (ø8x10.2L)", 3.1, 4.0, 2.0),
            ("G (ø10x10.2L)", 4.6, 4.1, 2.0)]


def land_page(header=("a", "b", "c"), letters=True, vib=True, std_heading="● Standard products",
              rows=STD_ROWS):
    """Panasonic's mounting page as the PDF places it (y up): the standard table (Size code | a b c) beside a land
    drawing that prints b, a, b down one column (the pad length on both pads, the gap between) and c once, and under
    it the vibration-proof table (8 columns A-H, the same size codes)."""
    out = [r(33, 491, "Land / Pad pattern", size=12.0), r(41, 434, std_heading),
           r(337, 437, "Size code", size=7.0)]
    out += [r(x, 437, h, size=7.0) for x, h in zip((423, 473, 522), header)]
    for k, (lab, a, b, c) in enumerate(reversed(rows)):
        y = 369 + 10 * k
        out += [r(319, y - 2, lab), r(421, y, f"{a:.1f}"), r(470, y, f"{b:.1f}"), r(520, y, f"{c:.1f}")]
    if letters:
        out += [r(144, 359, "b", True), r(145, 383, "a", True), r(144, 406, "b", True), r(100, 431, "c")]
    if vib:
        out += [r(41, 311, "● Vibration-proof products"), r(332, 289, "Size code", size=7.0)]
        out += [r(398 + 19.6 * i, 289, h) for i, h in enumerate("ABCDEFGH")]
        out += [r(319, 258, "E (ø8x6.5L)")] + [r(396 + 19.6 * i, 259, v) for i, v in
                                                enumerate(("1.8", "4.2", "5.0", "1.3", "1.5", "1.4", "1.5", "2.0"))]
        out += [r(319, 248, "F (ø8x10.5L)")] + [r(396 + 19.6 * i, 250, v) for i, v in
                                                 enumerate(("2.7", "4.0", "4.7", "1.3", "1.0", "1.7", "1.1", "2.5"))]
    return out


def order_page(lines, headers=(("Standard", 341), ("Vibration-proof", 424))):
    """The characteristics list: column headers over the part numbers, then one line per part."""
    out = [r(37, 774, "Characteristics list"), r(390, 733, "Part No.", size=6.2)]
    out += [r(x, 702, h, size=7.0) for h, x in headers]
    for k, words in enumerate(lines):
        y = 607 - 20 * k
        out += [r(x, y, w) for x, w in words]
    return out


def line(code, p, v=None, size=("8.0", "6.2", "6.5")):
    out = [(111, size[0]), (143, size[1]), (174, size[2]), (203, code), (229, "300"), (255, "0.26"), (286, "0.14"),
           (322, p)]
    return out + ([(416, v)] if v else []) + [(504, "(2)"), (528, "1000")]


FK = [line("E", "EEEFK1E101P", "EEEFK1E101V"), line("F", "EEEFK1V101P", "EEEFK1V101V", ("8.0", "10.2", "10.5"))]


def can(l, w, gap, body=(8.3, 8.3)):
    return {"pin_count": 2, "body_length": body[0], "body_width": body[1], "polarized": True,
            "description": "SMD aluminium electrolytic capacitor",
            "land": {"pad_length": l, "pad_width": w, "pad_center": (gap + l) / 2}}


def pages(lp=None, op=None):
    return {2: lp if lp is not None else land_page(), 4: op if op is not None else order_page(FK)}


# ------------------------------------------------------------------ what must stay held (written first)
def test_another_sizes_row_is_never_agreed():
    # EEE-FK1V101P is size F (3.1 / 4.0 / 2.0): a read that copied the E row is wrong for it, and says so
    v = LT.check(pages(), can(4.0, 1.6, 2.2), "EEE-FK1V101P")
    assert v["status"] == "disagreed", v
    # and the F land for the E part
    v = LT.check(pages(), can(4.0, 2.0, 3.1, body=(8.3, 8.3)), "EEE-FK1E101P")
    assert v["status"] != "agreed", v


def test_the_vibration_proof_sibling_is_not_confirmed_by_the_standard_row():
    # the V part prints on the same line, with the same size code: its land is the vibration-proof one (4 pads), so
    # the standard row never confirms it
    v = LT.check(pages(), can(4.0, 1.6, 2.2), "EEE-FK1E101V")
    assert v["status"] == "unchecked", v
    # no header word over the part numbers: the P part's line names its V sibling, so the row cannot be bound
    v = LT.check(pages(op=order_page(FK, headers=())), can(4.0, 1.6, 2.2), "EEE-FK1E101P")
    assert v["status"] == "unchecked", v
    # header words that name no section of the land page
    v = LT.check(pages(op=order_page(FK, headers=(("Bulk", 341), ("Taped", 424)))), can(4.0, 1.6, 2.2), "EEE-FK1E101P")
    assert v["status"] == "unchecked", v
    # the land page has no section headings: the code labels a standard and a vibration-proof row
    lp = [x for x in land_page() if "products" not in x[2]]
    assert LT.check(pages(lp=lp), can(4.0, 1.6, 2.2), "EEE-FK1E101P")["status"] == "unchecked"


def test_a_part_with_no_sibling_but_a_code_on_two_tables_needs_the_header_word():
    # EEE-FC1V101P's list prints only "Part No." over its column: the land page has a standard and a vibration-proof
    # table that both label G, and nothing ties the part to one of them
    op = order_page([line("G", "EEEFC1V101P", None, ("10.0", "10.2", "10.5"))], headers=())
    lp = [x for x in land_page() if x[2] != "F (ø8x10.5L)"]
    lp.append(r(319, 238, "G (ø10)"))
    lp += [r(396 + 19.6 * i, 240, v) for i, v in enumerate(("3.9", "4.4", "4.7", "1.3", "1.2", "1.9", "1.1", "2.5"))]
    v = LT.check(pages(lp=lp, op=op), can(4.1, 2.0, 4.6, body=(10.3, 10.3)), "EEE-FC1V101P")
    assert v["status"] == "unchecked", v


def test_a_size_code_is_compared_whole_never_as_a_substring():
    # the part's code D8 must not pick the D row (or the reverse), and a code E1 labels no row at all
    op = order_page([line("D8", "EEEFK1E470P", None)], headers=())
    lp = land_page(vib=False, rows=[("D (ø6.3)", 1.8, 3.2, 1.6), ("D8 (ø6.3x7.7L)", 1.9, 3.3, 1.7)])
    v = LT.check(pages(lp=lp, op=op), can(3.2, 1.6, 1.8, body=(6.6, 6.6)), "EEE-FK1E470P")
    assert v["status"] != "agreed", v
    op = order_page([line("E1", "EEEFK1E470P", None)], headers=())
    v = LT.check(pages(lp=land_page(vib=False), op=op), can(4.0, 1.6, 2.2), "EEE-FK1E470P")
    assert v["status"] == "unchecked", v
    # nor is the part number: EEEFK1E101 inside EEEFK1E101P is not the part EEE-FK1E101
    op = order_page([line("E", "EEEFK1E101P", None)], headers=())
    v = LT.check(pages(lp=land_page(vib=False), op=op), can(4.0, 1.6, 2.2), "EEE-FK1E101")
    assert v["status"] == "unchecked", v


def test_a_part_number_in_running_text_is_no_ordering_line():
    op = [r(37, 600, "The EEEFK1E101P uses size code E and the land of the table on page 2."),
          r(37, 560, "EEEFK1E101P is size code E")]
    v = LT.check(pages(lp=land_page(vib=False), op=op), can(4.0, 1.6, 2.2), "EEE-FK1E101P")
    assert v["status"] == "unchecked", v


def test_the_column_letters_set_which_number_is_which():
    # the same row printed under the header b a c: 2.2 is now the pad length and 4.0 the gap. A read that takes the
    # numbers in the usual a b c order is not this table's land
    v = LT.check(pages(lp=land_page(header=("b", "a", "c"), vib=False)), can(4.0, 1.6, 2.2), "EEE-FK1E101P")
    assert v["status"] != "agreed", v
    # no letters in the drawing to tie the columns to the gap and the pads: unchecked
    v = LT.check(pages(lp=land_page(letters=False)), can(4.0, 1.6, 2.2), "EEE-FK1E101P")
    assert v["status"] == "unchecked", v
    # a header of capitals while the drawing prints small letters: no tie
    v = LT.check(pages(lp=land_page(header=("A", "B", "C"))), can(4.0, 1.6, 2.2), "EEE-FK1E101P")
    assert v["status"] == "unchecked", v
    # the drawing prints a letter more than it should (two drawings' letters on one page): unchecked
    v = LT.check(pages(lp=land_page() + [r(60, 120, "a")]), can(4.0, 1.6, 2.2), "EEE-FK1E101P")
    assert v["status"] == "unchecked", v


def test_a_read_off_the_row_by_more_than_the_tolerance_disagrees():
    for l, w, gap in [(4.1, 1.6, 2.2), (4.0, 1.7, 2.2), (4.0, 1.6, 2.4), (4.0, 2.0, 2.2)]:
        v = LT.check(pages(), can(l, w, gap), "EEE-FK1E101P")
        assert v["status"] == "disagreed", ((l, w, gap), v)
    # within the printed digit's half: still the row
    assert LT.check(pages(), can(4.03, 1.62, 2.21), "EEE-FK1E101P")["status"] == "agreed"
    # the pads turned: never agreed (here the body rules it out before the table is looked at)
    assert LT.check(pages(), can(1.6, 4.0, 2.2), "EEE-FK1E101P")["status"] != "agreed"
    # the cross-check's record of it holds the part
    was = LT.check_pdf
    LT.check_pdf = lambda data, spec, part=None, values=(): LT.check(pages(), spec, part, values=values)
    try:
        rec = CC.land_printed({"data": b"x", "part": "EEE-FK1E101P"}, {"spec": can(4.1, 1.6, 2.2)})
    finally:
        LT.check_pdf = was
    assert rec["status"] == "disagreed" and rec["disagreed"] and rec["disagreed"][0]["field"] == "land", rec


# ------------------------------------------------------------------ what agrees
def test_the_parts_own_row_agrees():
    v = LT.check(pages(), can(4.0, 1.6, 2.2), "EEE-FK1E101P")
    assert v["status"] == "agreed" and v["printed"] == {"gap": "2.2", "pad length": "4.0", "pad width": "1.6"}, v
    assert v["page"] == 2, v
    # F: the turned land (2.0 along, 4.0 across) fits the body too; the letters b | a | b settle it
    v = LT.check(pages(), can(4.0, 2.0, 3.1), "EEE-FK1V101P")
    assert v["status"] == "agreed", v
    # the BOM's hyphen and the PDF's spacing: 'EEE FK1E101P' printed in two words
    op = order_page([line("E", "EEE FK1E101P", "EEE FK1E101V")])
    assert LT.check(pages(op=op), can(4.0, 1.6, 2.2), "EEE-FK1E101P")["status"] == "agreed"


def test_one_table_and_no_sibling_needs_no_header_word():
    op = order_page([line("G", "EEEFC1V101P", None, ("10.0", "10.2", "10.5"))], headers=())
    v = LT.check(pages(lp=land_page(vib=False), op=op), can(4.1, 2.0, 4.6, body=(10.3, 10.3)), "EEE-FC1V101P")
    assert v["status"] == "agreed", v


# ------------------------------------------------------------------ a lone enlarged drawing
def we_page(extra=()):
    """WE-LHMI 7030's Recommended Land Pattern at 2:1: span 8,4 above, gap 2,5 and pad 2,95 below, pad height 3,5 to
    the side, 105 pt from the gap."""
    return {1: [r(330, 548, "Recommended Land Pattern [mm]"), r(392, 520, "8,4"), r(392, 430, "2,5"),
                r(340, 430, "2,95"), r(496, 470, "3,5", True)] + list(extra)}


def ind(l, w, c, body=(7.3, 6.6)):
    return {"pin_count": 2, "body_length": body[0], "body_width": body[1],
            "land": {"pad_length": l, "pad_width": w, "pad_center": c / 2}}


def test_a_lone_drawing_printed_large_agrees():
    assert LT.check(we_page(), ind(2.95, 3.5, 5.45), "74437346100")["status"] == "agreed"


def test_the_wider_spread_is_only_for_a_lone_small_drawing():
    # a second land drawing on the page, or more numbers than one land prints: the old spread
    more = [r(330 + 20 * i, 400, f"{1.1 + i / 10:.1f}") for i in range(3)]
    assert LT.check(we_page(more), ind(2.95, 3.5, 5.45), "74437346100")["status"] == "unchecked"
    two = [r(100, 700, "Suggested Pad Layout"), r(100, 680, "9.9")]
    assert LT.check(we_page(two), ind(2.95, 3.5, 5.45), "74437346100")["status"] == "unchecked"
    # wrong reads of the lone drawing stay unchecked
    for l, w, c in [(3.5, 2.95, 6.0), (2.95, 3.0, 5.45), (2.95, 3.5, 5.9)]:
        assert LT.check(we_page(), ind(l, w, c), "74437346100")["status"] == "unchecked", (l, w, c)


# ------------------------------------------------------------------ two drawings told apart by inductance
def ihlp():
    """IHLP-4040DZ: two Typical Pad Layouts side by side, each captioned with the values it applies to."""
    return {1: [r(368, 208, "Typical Pad Layout", size=5.7), r(479, 208, "Typical Pad Layout", size=5.7),
                r(384, 197, "[12.065]", size=5.9), r(496, 197, "[12.192]", size=5.9),
                r(352, 185, "[3.251]", size=5.8), r(465, 185, "[4.953]", size=5.9),
                r(418, 168, "[5.817]", size=5.8), r(530, 167, "[5.842]", size=5.8),
                r(340, 162, "The diagram above applies to values", size=4.4),
                r(453, 162, "The diagram above applies to values", size=4.4),
                r(366, 156, "1.0 μH and above.", size=4.4), r(478, 156, "0.56 μH and below.", size=5.7)]}


IHLP_LAND = ind(3.124, 3.251, 8.941, body=(10.795, 10.16))


def test_a_drawing_is_chosen_by_the_parts_inductance():
    assert LT.check(ihlp(), IHLP_LAND, "IHLP4040DZER100M01", values=("10UH",))["status"] == "agreed"
    assert LT.check(ihlp(), IHLP_LAND, "IHLP4040DZER100M01",
                    values=("10UH", "FIXED IND 10UH 6.8A 36.5 MOHM"))["status"] == "agreed"


def test_no_value_or_a_value_that_picks_the_other_drawing_stays_unchecked():
    assert LT.check(ihlp(), IHLP_LAND, "IHLP4040DZER100M01")["status"] == "unchecked"
    assert LT.check(ihlp(), IHLP_LAND, "IHLP4040DZER100M01", values=("",))["status"] == "unchecked"
    # 0.47 uH picks the other drawing, which this land is not
    assert LT.check(ihlp(), IHLP_LAND, "IHLP4040DZER100M01", values=("0.47uH",))["status"] == "unchecked"
    # 0.8 uH: neither caption covers it
    assert LT.check(ihlp(), IHLP_LAND, "IHLP4040DZER100M01", values=("0.8uH",))["status"] == "unchecked"
    # the BOM and the distributor disagree on the value: no choice
    assert LT.check(ihlp(), IHLP_LAND, "IHLP4040DZER100M01",
                    values=("10UH", "FIXED IND 470NH"))["status"] == "unchecked"
    # one drawing without a caption
    pages = {1: [x for x in ihlp()[1] if x[2] != "0.56 μH and below."]}
    assert LT.check(pages, IHLP_LAND, "IHLP4040DZER100M01", values=("10UH",))["status"] == "unchecked"


# ------------------------------------------------------------------ another part's second read
def test_a_second_read_that_names_another_part_of_the_series_is_refused():
    other = '{"package": {"unresolved": ["EEEFK1C221P is size code E"], "dims": []}}'
    assert CC.other_part(other, "EEE-FK1V101P") == "EEEFK1C221P"
    # naming the part itself (and its sibling) is fine; so is naming no part at all
    assert CC.other_part('{"x": "EEEFK1V101P and EEEFK1V101V share size F"}', "EEE-FK1V101P") is None
    assert CC.other_part('{"x": "EEE-FK1V101P"}', "EEE-FK1V101P") is None
    assert CC.other_part('{"x": "size code F, 8 x 10.2"}', "EEE-FK1V101P") is None
    # a part number of another series is not this part's sibling
    assert CC.other_part('{"x": "see also GRM188R71H104KA93"}', "EEE-FK1V101P") is None
    # the series' or the part's own shorter name, and a family name with x for any letter, are no other part
    assert CC.other_part('{"x": "SJ-3523-SMT series"}', "SJ-3523-SMT-TR") is None
    assert CC.other_part('{"x": "XFL4020-102ME"}', "XFL4020-102MEB") is None
    assert CC.other_part('{"x": "STM32G071RxT"}', "STM32G071RBT6") is None
    assert CC.other_part('{"x": "STM32G071CBT6"}', "STM32G071RBT6") == "STM32G071CBT6"


def test_second_read_refuses_another_parts_answer():
    class Reader:
        cfg, effort = {}, "low"

        def check_message(self, job, cm, headers, body, key, n):
            text = '{"package": {"package_type": "custom", "unresolved": ["EEEFK1C221P is size code E"], "dims": []}}'
            return {"content": [{"type": "text", "text": text}]}, "assistant"
    job = {"part": "EEE-FK1V101P", "data": None, "url": "https://example.com/fk.pdf"}
    rec = CC.second_read(Reader(), job, CC.critical(can(4.0, 2.0, 3.1)), [], "m")
    assert rec["status"] == "unchecked" and "EEEFK1C221P" in rec["why"], rec


# ------------------------------------------------------------------ the polarity of a can released on its land
def test_a_polarized_part_whose_read_draws_no_polarity_mark_is_not_released():
    from ecadlib import librarian as L
    sym = {"source": "kicad:Device:C_Polarized"}
    res = {"spec": dict(can(4.0, 1.6, 2.2), polarized=False)}
    assert "polarized" in L.polarity_unmarked(sym, res, ["footprint"])
    res["spec"].pop("polarized")
    assert L.polarity_unmarked(sym, res, ["footprint"])
    assert L.polarity_unmarked({"source": "kicad:Device:LED"}, res, ["footprint"])
    # marked: + is pad 1, as the symbol's pin 1; an inductor needs no mark; a read's own symbol is checked elsewhere
    assert L.polarity_unmarked(sym, {"spec": can(4.0, 1.6, 2.2)}, ["footprint"]) is None
    assert L.polarity_unmarked({"source": "kicad:Device:L"}, res, ["footprint"]) is None
    assert L.polarity_unmarked(sym, res, ["footprint", "symbol"]) is None
