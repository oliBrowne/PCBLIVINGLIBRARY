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
from tests.test_two_pad_numbering_1207 import URL, _numbers, _table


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
