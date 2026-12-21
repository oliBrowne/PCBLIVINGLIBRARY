"""A note that says a pad's own size or place was not read holds the pads, whatever else it names (review 2026-12-15).

#396 and #402 let an honest note about the part's outline ("housing outline position relative to the pads (not
dimensioned)") or a keep-out area ("keep-out extent of 'No conductive traces in this area'") stop holding the copper
and stop asking a wider read. Their patterns also caught notes about the pads themselves: "mounting pads: no copper
dimension given" (no copper ... a keep-out) and "body outline and pad 3 width not dimensioned" (begins with the
body). Those pads were then built as the read guessed them, with no hold before the build and no wider read. Before
#396 / #402 each of these held "the pads would be built as the read guessed them". The outline and keep-out notes
themselves are unchanged.
python3 -m tests.run_all test_pad_size_note_1215"""
from ecadlib import ds_route as R

PADS = {"unit": "mm", "pads": [{"number": "1", "x": 0, "y": 0, "w": 1, "h": 1},
                               {"number": "2", "x": 1.5, "y": 0, "w": 1, "h": 1}]}
PAD_NOTES = ("mounting pads: no copper dimension given", "shield pads: no copper size printed, only the slot",
             "pad 5: no copper extent given", "no vias under pad 3: pad 3 size not dimensioned",
             "body outline and pad 3 width not dimensioned", "body: pad 2 position not dimensioned",
             "pad_table.body: pad 2 position not dimensioned")


def _spec(*notes):
    return {"package_type": "connector", "pin_count": 2, "pad_table": PADS, "unresolved": list(notes)}


def test_a_note_about_a_pads_size_holds_the_copper_and_asks_more_pages():
    for note in PAD_NOTES:
        assert R.named_field(note) == "pad_table", note
        assert R.unread_copper(_spec(note)), note       # held before anything is built, as before #396 / #402
        assert R.assess({"spec": _spec(note), "needs_review": []})[0] == "incomplete", note


def test_outline_and_keepout_notes_are_as_before():
    for note in ("housing outline position relative to the pads (not dimensioned)",
                 "pad_table.body position relative to the pads (not dimensioned)",
                 "the body outline vs pad 1 is not dimensioned",
                 "body outline in the pad frame (housing position not dimensioned)"):
        assert R.named_field(note) == "body_outline", note
        assert R.unread_copper(_spec(note)) == [], note
    for note in ("keep-out extent of 'No conductive traces in this area' (not dimensioned)",
                 "pad_table.keepouts not dimensioned", "Keepout area under the antenna (size not given)",
                 "no copper area under the IC (not dimensioned)", "keep out zone: routing prohibited, no size"):
        assert R.named_field(note) == "keepout", note
        assert R.assess({"spec": _spec(note), "needs_review": []}) == ("ok", []), note


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
