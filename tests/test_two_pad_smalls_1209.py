"""Review 2026-12-07 of the fuse / two-pad stream (review1_twopad.md), its small follow-ups:
- an unresolved entry that joins a second unknown to "pads not numbered" is kept (numbering_note);
- a read that marks a polarity in other words ("pin-1", "first pin", "Pad K", "+ve", "IN / OUT", pad labels A1 / K1 /
  IN / OUT / VIN / GND) is not given the unnumbered two-pad treatment (POLARITY_SAID / POLARITY_LABEL);
- a numbering key names the part only by a code printed where the sample's code stands on a line of the same shape
  (numbering_key);
- a fuse land built from its datasheet is still compared with the size or the leaded mount its part number encodes
  (release_check.chip_size_problem, librarian.chip_size_clash);
- a thermal, glass, cartridge, blade or leaded fuse is not called a plain two-terminal fuse (stdparts.fuse_part);
- the no-API-key read of a saved answer gets the same fuse word as the keyed one (librarian.src_datasheet).
Plain functions, no pytest needed: python3 -m tests.run_all test_two_pad_smalls_1209"""
from ecadlib import datasheet as D, ds_route as DR
from tests.test_two_pad_numbering_1207 import URL, _numbers, _pad, _table


# ================================================================= numbering_note: one entry, two unknowns

JOINED = ("land pattern not drawn, pads not numbered", "pad layout not given; pads not numbered",
          "terminal not drawn; pad numbering not shown", "pad pattern not defined, pads not numbered",
          "no land pattern in the datasheet; pads not numbered", "land not printed; numbering not printed",
          "pads not numbered nor land drawn", "land pattern not drawn & pads not numbered",
          "land pattern not drawn / pads not numbered", "land pattern not drawn - pads not numbered",
          "land pattern not drawn – pads not numbered", "land pattern not drawn: pads not numbered",
          "pad numbering: terminal not drawn", "pad numbering (land pattern not drawn)", "pads not numbered. land not drawn",
          "pads not numbered + layout not given", "pads not numbered, not drawn", "pad numbering (not printed",
          "pad numbering (drawing not given)", "pads neither numbered nor drawn")


def test_an_entry_that_joins_a_second_unknown_to_the_numbering_is_kept_and_holds():
    for u in JOINED:
        assert not D.numbering_note(u), u
        res = D.process(_table(unresolved=[u]), "0154002.DRT", URL, two_pad="Fuse")
        assert u in (res["spec"].get("unresolved") or []), (u, res["spec"].get("unresolved"))
        assert DR.hold_reasons(res), u


def test_an_entry_only_about_the_numbering_is_still_settled():
    # every such entry in the 944 saved reads (review t2e_realnotes), and the same said other ways
    for u in ("pad numbering (pads not numbered on the drawing)", "pin numbering (not printed)", "pad numbers",
              "pad numbers (not printed)", "pin numbers not shown", "pad numbering (not drawn)", "numbering",
              "pad numbering (not shown on the drawing)", "pad numbering not shown; pads not numbered",
              "neither pad is numbered", "pads are unnumbered", "Pad numbering (none given)"):
        assert D.numbering_note(u), u
    res = D.process(_table(unresolved=["pin numbering (not printed)", "pad numbers not shown; pads not numbered"]),
                    "0154002.DRT", URL, two_pad="Fuse")
    assert _numbers(res["spec"]) == ["1", "2"] and not res["spec"].get("unresolved"), res["spec"].get("unresolved")
    for u in ("", None, "   ", "()", ";", "pad 1 numbering", "pads"):
        assert not D.numbering_note(u), u


# ================================================================= POLARITY_SAID / POLARITY_LABEL: other words for a polarity

POLAR_NOTES = ("pin-1 is the left pad", "the first pin is on the left", "Pad K on the left", "Pad A on the right",
               "terminal A to the left", "pads A and K", "+ve side on the left", "-ve side on the right", "IN / OUT",
               "line side and load side", "1 = input, 2 = output", "input side on the left", "the marked end is the input",
               "marking side up, on the left", "the white line marks the input", "current direction arrow on the top",
               "Side 1 is the left pad", "pin_1 at the left", "pad #1 at the left", "K / A terminals", "terminal (K)",
               "pad K1 on the left", "direction of the current is shown by the arrow")
POLAR_LABELS = ("A1", "K1", "IN", "OUT", "VIN", "V_OUT", "GND", "LINE", "LOAD", "+V", "V+", "P1", "pad A1", "(K)", "pin-K")


def test_a_read_that_names_its_terminals_or_marks_a_polarity_in_other_words_is_not_numbered():
    for note in POLAR_NOTES:
        res = D.process(_table(notes=[note]), "X", URL, two_pad="Fuse")
        assert _numbers(res["spec"]) == [None, None], note
        assert D.polarity_marks(res["spec"], res["sidecar"]["extraction"]), note
    for lab in POLAR_LABELS:
        res = D.process(_table(pads=[_pad(-3.19, label=lab), _pad(3.19, label="right pad")]), "X", URL, two_pad="Fuse")
        assert _numbers(res["spec"]) == [None, None], lab
        assert D.polarity_marks(res["spec"], res["sidecar"]["extraction"]), lab
    ext = _table()
    ext["symbol_description"] = "SMD fuse, terminals K / A"
    res = D.process(ext, "X", URL, two_pad="Fuse")
    assert _numbers(res["spec"]) == [None, None]


def test_words_that_name_no_terminal_still_mark_no_polarity():
    for note in ("Recommended pad layout (page 4): pad 1.96 (along the length) x 3.15, gap 2.95, overall 6.86.",
                 "height_max taken from the end-view 2.69 +/- .25 dimension (square end cap).", "non-polarized fuse",
                 "no polarity", "Terminals are not numbered in the datasheet, so the pin list is empty.", "Side view",
                 "lead-free terminations", "input protection fuse for the 5 V rail", "Marking: ampere rating code",
                 "pad pitch 4.9 mm", "end caps of tin-plated brass", "A pad 4.24 x 3.81 at each end", "pads 1.96 x 3.15",
                 "the end Cap is 1.2 mm long", "N/A", "Rated 2 A, 125 V", "pad 1.5 x 2 mm", "fuse in its holder"):
        res = D.process(_table(notes=[note]), "X", URL, two_pad="Fuse")
        assert D.polarity_marks(res["spec"], res["sidecar"]["extraction"]) == [], \
            (note, D.polarity_marks(res["spec"], res["sidecar"]["extraction"]))
        assert _numbers(res["spec"]) == ["1", "2"], note
    for lab in ("4.24 x 3.81 pad (left)", "left pad", "right", "terminal", "pad", "", None, "B2", "2A"):
        res = D.process(_table(pads=[_pad(-3.19, label=lab), _pad(3.19)]), "X", URL, two_pad="Fuse")
        assert _numbers(res["spec"]) == ["1", "2"], lab
