"""The pinout drawing check (ecadlib.pin_drawing), fixes of 2026-12-22: each cause that held a right part, and the wrong
reads that must still be held beside it. Synthetic drawings; plain functions: python3 -m tests.run_all test_draw_1222"""
import itertools

from ecadlib import pin_drawing as PD


def t(number, label, side, position):
    return {"number": number, "label": label, "side": side, "position": position}


def reading(terms, view="top", title="", notes=""):
    return {"found": True, "title": title, "view": view, "printed": all(x["number"] for x in terms), "terminals": terms,
            "connections": {}, "notes": notes, "instructions": []}


def two_row_read(pins, view="top", title="SOIC-8", notes=""):
    h = len(pins) // 2
    return reading([t(n, s, "left", i + 1) for i, (n, s) in enumerate(pins[:h])]
                   + [t(n, s, "right", h - i) for i, (n, s) in enumerate(pins[h:])], view, title, notes)


def judge(rd, pins, kind="other", packages=("SOIC-8",)):
    return PD.judge(rd, pins, kind, list(packages), data=b"pdf", page_list=[1], texts={1: " ".join(s for _, s in pins)},
                    placed=lambda mapping: None)


SO8 = [("1", "~{CS}"), ("2", "SCK"), ("3", "SDI"), ("4", "GND"), ("5", "P0A"), ("6", "P0W"), ("7", "P0B"), ("8", "VDD")]


# ------------------------------------------------------------ no printed numbers: held; no view: only numbers matter
def test_a_drawing_with_no_numbers_confirms_nothing_whatever_its_view():
    assert judge(two_row_read(SO8), SO8)["status"] == "agreed"
    # each name stands by its own printed number: the pair is the same from above and from below
    assert judge(two_row_read(SO8, view="unstated"), SO8)["status"] == "agreed"
    assert judge(two_row_read(SO8, notes="No view label is printed (taken as the top view)."), SO8)["status"] == "agreed"
    swapped = [SO8[0], ("2", "SDI"), ("3", "SCK"), *SO8[3:]]
    assert judge(two_row_read(SO8, view="unstated"), swapped)["status"] == "disagreed"
    letters = reading([t("", "D", "top", 1), t("", "G", "bottom", 1), t("", "S", "bottom", 2)], title="SOT-23")
    v = judge(letters, [("1", "G"), ("2", "S"), ("3", "D")], "mosfet", ("SOT-23",))
    assert v["status"] == "unchecked" and "no pin numbers" in v["why"], v
    front = reading([t("1", "G", "bottom", 1), t("2", "D", "bottom", 2), t("3", "S", "top", 3)], "front", "TO-220")
    assert judge(front, [("1", "G"), ("2", "D"), ("3", "S")], "mosfet", ("TO-220-3",))["status"] == "unchecked"
    row = reading([t("1", "G", "bottom", 1), t("2", "D", "bottom", 2), t("3", "S", "bottom", 3)], "front", "TO-220",
                  "The outline prints no view label.")
    fet = [("1", "G"), ("2", "D"), ("3", "S")]
    assert judge(row, fet, "mosfet", ("TO-220-3",))["status"] == "agreed"


# ------------------------------------------------------------ what a note says of other packages' drawings
def test_a_note_that_other_packages_drawings_were_passed_over_is_no_doubt():
    for note in ("Figure 1a (8-pin SOIC) used; WSON/USON and WLCSP drawings are other packages.",
                 "Other drawings on pages 3 and 4 (DFN10, TSSOP8) are other packages. Bar over CS written as /CS.",
                 "Figure 2 (top view) used; the WLCSP ball drawing on page 16 is a different package and unlabelled in the picture.",
                 "D2PAK and I2PAK pictures on page 1 are other packages."):
        assert judge(two_row_read(SO8, notes=note), SO8)["status"] == "agreed", note


def test_every_other_doubt_in_a_note_still_holds():
    for note in ("The drawing used is another package.", "Only WSON and WLCSP drawings are shown; these are other packages.",
                 "The WSON drawing used is a different package.", "The SOIC and WSON drawings are other packages.",
                 "WSON drawings are other packages; pin 3 is unclear.", "Other drawings are other packages.",
                 "WSON drawings are probably other packages.", "Not sure which package. WLCSP drawings are other packages.",
                 "WSON drawings are other packages, but this one may differ.", "Page 26 shows a different variant (ExxL)."):
        v = judge(two_row_read(SO8, notes=note), SO8)
        assert v["status"] == "unchecked" and "doubts" in v["why"], (note, v)
    note = "WSON and WLCSP drawings are other packages."
    for title in ("", "8-pin", "WSON-8"):                      # the drawing itself must name the part's package
        assert judge(two_row_read(SO8, title=title, notes=note), SO8)["status"] == "unchecked", title


def test_a_body_width_in_mil_is_no_lead_count():
    for title in ("SOIC 150/208-mil", "SOIC 150 / 208-mil", "SOIC150-mil/208-mil", "SOIC 208-mil (Package Code S)"):
        assert PD.families([title]) == {("SOIC", "")}, title
        assert judge(two_row_read(SO8, title=title, notes="WSON and WLCSP drawings are other packages."), SO8)["status"] == "agreed", title
    assert PD.families(["SOIC-8 150mil"]) == {("SOIC", "8")}
    assert judge(two_row_read(SO8, title="SOIC-16 150-mil"), SO8)["status"] == "unchecked"
    assert judge(two_row_read(SO8, title="WSON 150/208-mil"), SO8)["status"] == "unchecked"


# ------------------------------------------------------------ 'D (TAB or 2)'
def test_a_bracket_that_repeats_the_pins_place_is_no_part_of_its_role():
    fet = [("1", "G"), ("2", "D"), ("3", "S")]
    read = lambda a, b, c: reading([t("1", a, "bottom", 1), t("2", b, "bottom", 2), t("3", c, "bottom", 3)], "front", "TO-220")
    assert judge(read("G(1)", "D (TAB or 2)", "S(3)"), fet, "mosfet", ("TO-220-3",))["status"] == "agreed"
    for wrong in (("G(1)", "D (TAB or 3)", "S(3)"), ("G(1)", "D (S)", "S(3)"), ("G(2)", "D", "S"), ("G(1)", "S(2)", "D (TAB or 3)"),
                  ("S(1)", "D (TAB or 2)", "G(3)")):
        assert judge(read(*wrong), fet, "mosfet", ("TO-220-3",))["status"] != "agreed", wrong


# ------------------------------------------------------------ a drawing with no labels
def test_a_drawing_with_no_labels_neither_contradicts_nor_confirms():
    pins = [("1", "A"), ("2", "K"), ("3", "OUT"), ("4", "OUT")]
    blank = two_row_read([(n, "") for n, _ in pins], title="DIP-4")
    assert judge(blank, pins, packages=("DIP-4",))["status"] == "unchecked"
    partly = two_row_read([("1", "K"), ("2", ""), ("3", ""), ("4", "")], title="DIP-4")
    assert judge(partly, pins, packages=("DIP-4",))["status"] == "disagreed"
    assert judge(blank, pins + [("5", "NC")], packages=("DIP-4",))["status"] == "disagreed"        # the count still counts


# ------------------------------------------------------------ V+ and VS+ beside a VCC
def test_a_signed_rail_is_one_name_however_it_is_spelt():
    drawn = [("1", "C1+"), ("2", "V+"), ("3", "C1-"), ("4", "V-"), ("5", "T1IN"), ("6", "R1IN"), ("7", "GND"), ("8", "VCC")]
    sym = [(n, {"V+": "VS+", "V-": "VS-"}.get(s, s)) for n, s in drawn]
    rd = two_row_read(drawn)
    assert not PD.compare("other", sym, dict(drawn))
    for i, j in itertools.combinations(range(8), 2):           # V+ on V-, VCC on V+ ... every swap still differs
        names = [s for _, s in sym]
        names[i], names[j] = names[j], names[i]
        assert judge(rd, list(zip([n for n, _ in sym], names)))["status"] == "disagreed", (i, j)
    for wrong in ("VS", "VDD", "VCC", "V-"):
        assert PD.compare("other", [(n, wrong if s == "VS+" else s) for n, s in sym], dict(drawn)), wrong
    two = dict(drawn, **{"5": "+V"})                           # two such rails drawn: which is which is not told
    assert PD.compare("other", [(n, "T1IN" if n == "5" else s) for n, s in sym], two)


# ------------------------------------------------------------ the page's own text: words with their extent
def word(text, x, y, h=6.0):
    w = 3.4 * len(text)
    return (text, x, y, x - w / 2, x + w / 2, h, None)


def five_lead(x, y, names, caption="", pitch=15.0, across=53.0):
    """A 3 + 2 outline: 1 2 3 down the left, 5 and 4 up the right, each name outside its number, a caption below."""
    out = []
    for n, dx, dy in (("1", 0, 0), ("2", 0, 1), ("3", 0, 2), ("5", 1, 0), ("4", 1, 2)):
        nx, ny = x + dx * across, y - dy * pitch
        out += [word(n, nx, ny), word(names[n], nx + (24 if dx else -24), ny)]
    return out + ([word(caption, x + across / 2, y - 2 * pitch - 22)] if caption else [])


AMP = {"1": "OUT", "2": "V-", "3": "+IN", "4": "-IN", "5": "V+"}
place = lambda words, mapping, packages=("SOT-23-5",), **k: PD.placed_names(b"pdf", [1], mapping, lambda d, p: words,
                                                                           packages=packages, **k)


def test_a_five_lead_drawing_is_found_by_its_numbering():
    page = five_lead(100, 500, AMP, "SOT23-5")
    assert place(page, AMP) is None
    for i, j in itertools.combinations("12345", 2):
        wrong = dict(AMP, **{i: AMP[j], j: AMP[i]})
        assert place(page, wrong) is not None, (i, j)
    minus = [(w[0].replace("-", "\u2013") if not w[0].startswith("SOT") else w[0], *w[1:]) for w in page]
    assert place(minus, AMP) is None                           # an en dash is the page's minus sign
    lost = [word(w[0].strip("-"), w[1], w[2]) if w[0] in ("V-", "-IN") else w for w in page]
    assert place(lost, AMP) is not None                        # a sign the text layer lost is not taken as read


def test_a_five_lead_drawing_of_another_package_confirms_nothing_and_objects():
    other = {"1": "V+", "2": "V-", "3": "OUT", "4": "-IN", "5": "+IN"}
    page = five_lead(100, 500, other, "SOT89-5")
    assert place(page, other) is not None                      # the only drawing is a SOT89-5's
    assert place(five_lead(100, 500, other), other) is not None                       # or says nothing of its package
    both = five_lead(100, 700, AMP, "SOT23-5") + page
    assert place(both, other) is not None
    assert place(both, AMP) is not None                        # the pages disagree: held
    assert place(five_lead(100, 700, AMP, "SOT23-5") + five_lead(100, 500, AMP, "SOT89-5"), AMP) is None
    # drawn small enough to stand together: found by single linkage, the caption counts all the same
    tight = five_lead(100, 500, other, "SOT89-5", across=30.0)
    assert place(tight, other) is not None and place(five_lead(100, 500, AMP, "SOT23-5", across=30.0), AMP) is None


def test_a_five_lead_drawing_that_confirms_says_where_it_stands():
    """another_name() asks whose the drawing is by its place on the page: placed_names must hand that place over."""
    at = []
    assert place(five_lead(100, 500, AMP, "SOT23-5"), AMP, found=at) is None
    assert len(at) == 1 and at[0][0] == 1 and len(at[0][1]) == 4 and at[0][1] in at[0][2], at


def test_no_five_lead_drawing_is_cut_out_of_a_bigger_one():
    for n in (6, 8, 14):
        h = n // 2
        nums = [(str(k + 1), 100.0, 500.0 - 15 * k) for k in range(h)] + [(str(n - k), 153.0, 500.0 - 15 * k) for k in range(h)]
        assert PD.five_row(nums) == [], n
    ring = [("1", 100.0, 500.0), ("2", 100.0, 485.0), ("3", 100.0, 470.0), ("4", 153.0, 470.0), ("5", 153.0, 500.0)]
    assert len(PD.five_row(ring)) == 1
    assert PD.five_row([(n, -x, y) for n, x, y in ring]) and not PD.five_row(ring + [("6", 153.0, 485.0)])
    assert PD.five_codes(["SOT25", "SOT-23-5", "TSOT-23-5", "SOT-753"]) == {"SOT23"}
    assert not PD.five_codes(["SOT89-5"]) & PD.five_codes(["SOT23-5"])


def quad(n, turn=0, gap=54.0, pitch=14.0):
    """The numbers of a four-sided outline, counter-clockwise from 1 at the left side's top, with wide corners."""
    m, a = n // 4, gap / 2 ** 0.5
    side, out = (m - 1) * pitch + 2 * a, []
    for k in range(m):
        s = a + k * pitch
        out += [(str(k + 1), 0.0, side - s), (str(m + k + 1), s, 0.0), (str(2 * m + k + 1), side, s), (str(3 * m + k + 1), side - s, side)]
    return [(t_, x + 200, y + 200) for t_, x, y in out]


def test_a_four_sided_drawing_split_at_its_corners_is_found_by_its_numbering():
    for n in (32, 48, 64):
        nums = quad(n)
        assert PD.drawings(nums, n) == [], n                   # single linkage splits it
        assert PD.whole_drawings(nums, n, quad=True) == [set(range(n))], n
        assert PD.whole_drawings(nums, n) == [], n             # only for a part whose package has four sides
    assert PD.four_row(quad(64), 48) == [] and PD.four_row(quad(64), 32) == []       # never a bigger package's
    assert PD.four_row([(t_, -x, y) for t_, x, y in quad(48)], 48) == []             # nor a mirrored one
    nums = quad(48)
    for a, b in ((0, 4), (0, 1), (5, 30)):                     # two numbers exchanged
        bad = list(nums)
        bad[a], bad[b] = (nums[b][0], *nums[a][1:]), (nums[a][0], *nums[b][1:])
        assert PD.four_row(bad, 48) == [], (a, b)


def test_a_sibling_variants_four_sided_drawing_objects():
    n = 32
    mine = {str(k): f"PA{k:02d}" for k in range(1, n + 1)}
    sibling = {str(k): f"PA{k % n + 1:02d}" for k in range(1, n + 1)}

    def page(names, dx=0.0):                                   # each name in its number's place
        return [z for num, x, y in quad(n) for z in (word(num, x + dx, y), (names[num], x + dx, y, x + dx, x + dx, 6.0, None))]
    assert place(page(mine), mine, ("TQFP-32",), quad=True) is None
    assert place(page(sibling), mine, ("TQFP-32",), quad=True) is not None
    assert place(page(mine) + page(sibling, 900.0), mine, ("TQFP-32",), quad=True) is not None


# ------------------------------------------------------------ a footnote's legend is no label
def test_a_no_connect_footnote_under_a_drawing_is_not_a_label():
    esd = {"1": "VCC", "2": "N.C.", "3": "IO1", "4": "GND", "5": "IO2"}
    page = five_lead(100, 500, esd, "SOT23-5", across=30.0)
    note = [word("N.C.", 76, 452), word("\u2013", 90, 452), word("Not", 100, 452), word("internally", 124, 452),
            word("connected", 160, 452)]
    assert place(page, esd) is None
    assert place(page + note, esd) is None
    # a real label by another pin still objects, dash or none; so does a row that starts with a pin's number
    assert place(page + note[:1], esd) is not None
    assert place(page + note[:3], esd) is not None
    assert not PD._legend(word("N.C.", 76, 452), [word("3", 64, 452)] + note)
    signal = [word("GND", 76, 452)] + note[1:]
    assert place(page + signal, esd) is not None               # only a no-connect's: a signal's is a pin's own row


def test_a_lost_bar_is_still_seen_on_the_page():
    amp = {"1": "OUT", "2": "GND", "3": "/EN", "4": "FB", "5": "VIN"}
    page = five_lead(100, 500, amp, "SOT23-5")
    assert place(page, amp, pins=list(amp.items())) is None
    assert place(page, amp, pins=list(dict(amp, **{"3": "EN"}).items())) is not None
