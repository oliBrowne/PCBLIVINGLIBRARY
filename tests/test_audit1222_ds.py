"""What a datasheet read may release (the audit's last check, 22 December 2026): the reader's own doubts, a thermal pad
both reads missed, a sheet that only mentions the part, another package's pin table, pads the drawing does not print, and
the polarity mark of a land copied from a pad table. Plain functions, no pytest needed: python3 -m tests.run_all test_audit1222_ds"""
from ecadlib import crosscheck as CC, ds_route as DR
from tests.fixtures_lite import lite

# ------------------------------------------------------------------ the reader's own doubt (REL-6, DS4)
DOUBTS = {
    "part": ("The attached document is the XYZ501 datasheet; the requested part XYZ500 does not appear in it, so the XYZ501 pinout "
             "and package were used.", "This datasheet is for a different part (another series); no page names this part number.",
             "datasheet does not apply to this part", "the datasheet is for a different part number", "XYZ500 is not in the ordering table.",
             "Wrong document: this is an application note.", "The sheet covers another manufacturer's product.",
             "Datasheet is for XYZ501 instead of XYZ500.", "No datasheet for this part was attached; a similar one was used.",
             "this drawing is for another package of the family; the numbers are my best guess"),
    "package": ("Two packages are offered; the ordering code cannot be matched to either, the VQFN drawing was used.",
                "It is unclear which package this part has."),
    "pads": ("The pad sizes are not readable in the drawing and were estimated from the terminal sizes.",
             "The land dimensions could not be read and were estimated from the body size.", "lead_span not readable, value from memory",
             "Lead width assumed 0.4 mm.", "The exposed pad size was scaled from the drawing."),
    "pins": ("Pin 1 position is assumed.", "The pinout was inferred from a similar one."),
    "any": ("my best guess", "value from memory", "not readable")}
FINE = ("3D height not given", "pin 5 is not connected", "the tolerance is estimated by the maker at 5 %", "land pattern taken from page 12",
        "converted from inches", "dimensions for the 8-pin variant on page 14 were not used",
        "The SOIC outline on page 4 is a different package and was not used.", "Pin numbers are left out rather than guessed.",
        "Nothing was filled in from memory.", "The body height was estimated from the side view.", "Body outline assumed centred on the pads.",
        "Pin types inferred from the names.", "This part is not recommended for new designs.", "The part's weight is not listed.",
        "The arc cutout is approximated by rectangular pads.", "The datasheet covers this device and another device of the series.",
        "The part number is not printed on the package drawing.", "not applicable to this device")


def test_a_sentence_that_doubts_the_part_its_package_pins_or_pads_is_told_from_a_harmless_note():
    for about, said in DOUBTS.items():
        for s in said:
            assert (DR.read_doubt(s, "XYZ500") or [None])[0] == about, (s, DR.read_doubt(s, "XYZ500"))
    assert [s for s in FINE if DR.read_doubt(s, "XYZ500")] == []
    # the sentence is quoted as it was written, and a long one is cut round the doubt
    assert DR.read_doubt("Page 3. The requested part XYZ500 does not appear in it.", "XYZ500")[1] == \
        "The requested part XYZ500 does not appear in it."
    long = "the numbers " + "of the table on page 3 " * 20 + "are my best guess"
    assert "best guess" in DR.read_doubt(long)[1] and len(DR.read_doubt(long)[1]) < 260


@lite
def test_a_doubt_of_the_first_or_the_second_read_holds_and_is_quoted(tmp_path):
    from tests import test_hold_matrix as HM
    for change, quote in (({"read": {"notes": ["The numbers are my best guess."]}}, 'first datasheet read says of itself: "The numbers are my'),
                          ({"second": {"package": {"unresolved": ["value from memory"]}}}, 'second datasheet read says of itself: "value from'),
                          ({"second": {"notes": ["This datasheet is for another part."]}}, 'second datasheet read says of itself: "This'),
                          ({"read": {"notes": ["Pin 5 is not connected."]}, "second": {"package": {"unresolved": ["3D height not given"]}}}, "")):
        item, said = HM.run(HM.merge(HM.QFN, change))
        holds = " | ".join(item.get("hold_reasons") or [])
        assert item["status"] == ("held" if quote else "ready") and quote in holds, (change, holds)


@lite
def test_doubted_pads_hold_only_the_pads_that_are_built(tmp_path):
    # the land is KiCad's, not the read's: what the read says of its own pads changes nothing on the board
    from tests import test_hold_matrix as HM
    guessed = {"read": {"notes": ["The pad sizes were estimated."]}}
    item, _ = HM.run(HM.merge(HM.SOIC, guessed))
    assert item["status"] == "ready" and item["source"]["footprint"].startswith("standard:"), item.get("hold_reasons")
    item, _ = HM.run(HM.merge(HM.SOIC, {"read": {"notes": ["This datasheet is for a different part."]}}))
    assert item["status"] == "held"


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1222_ds"]))
