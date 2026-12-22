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


# ------------------------------------------------------------ no view, no numbers: held
def test_a_drawing_with_no_view_or_no_numbers_confirms_nothing():
    assert judge(two_row_read(SO8), SO8)["status"] == "agreed"
    v = judge(two_row_read(SO8, view="unstated"), SO8)
    assert v["status"] == "unchecked" and "which view" in v["why"], v
    # a view the reader chose is none; what the note says of ANOTHER drawing's view does not matter
    assert judge(two_row_read(SO8, notes="No view label is printed (taken as the top view)."), SO8)["status"] == "unchecked"
    assert judge(two_row_read(SO8, notes="Page 3 draws the pads too, view not stated."), SO8)["status"] == "agreed"
    letters = reading([t("", "D", "top", 1), t("", "G", "bottom", 1), t("", "S", "bottom", 2)], title="SOT-23")
    v = judge(letters, [("1", "G"), ("2", "S"), ("3", "D")], "mosfet", ("SOT-23",))
    assert v["status"] == "unchecked" and "no pin numbers" in v["why"], v
    front = reading([t("1", "G", "bottom", 1), t("2", "D", "bottom", 2), t("3", "S", "top", 3)], "front", "TO-220")
    assert judge(front, [("1", "G"), ("2", "D"), ("3", "S")], "mosfet", ("TO-220-3",))["status"] == "unchecked"
    row = reading([t("1", "G", "bottom", 1), t("2", "D", "bottom", 2), t("3", "S", "bottom", 3)], "front", "TO-220",
                  "The outline prints no view label.")
    fet = [("1", "G"), ("2", "D"), ("3", "S")]
    assert judge(row, fet, "mosfet", ("TO-220-3",))["status"] == "unchecked"
    assert judge(dict(row, notes=""), fet, "mosfet", ("TO-220-3",))["status"] == "agreed"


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
