"""A note about the part's outline does not hold its copper (MCP test 2026-12-12).

1.0K-FX-10PWB-RL's read honestly said "housing outline position relative to the pads (not dimensioned)". Because the
note has the word "pads" in it, the part was held unbuilt as "the pads would be built as the read guessed them", though
every pad was printed. The outline only places silkscreen and courtyard. The note still keeps the part from being
released without a person, and a note that names a copper field is still that field's."""
from ecadlib import ds_route as R

PADS = {"unit": "mm", "pads": [{"number": "1", "x": 0, "y": 0, "w": 1, "h": 2},
                               {"number": "2", "x": 1, "y": 0, "w": 1, "h": 2}]}


def _spec(*notes):
    return {"package_type": "connector", "pin_count": 2, "pad_table": PADS, "unresolved": list(notes)}


def test_an_outline_note_does_not_hold_the_copper():
    for note in ("housing outline position relative to the pads (not dimensioned)",
                 "pad_table.body position relative to the pads (not dimensioned)",
                 "the body outline vs pad 1 is not dimensioned"):
        assert R.named_field(note) == "body_outline", note
        assert R.unread_copper(_spec(note)) == [], note


def test_it_still_waits_for_a_person():
    note = "housing outline position relative to the pads (not dimensioned)"
    assert R.open_unresolved(_spec(note)) == [note]


def test_a_note_about_a_pad_still_holds():
    for note in ("pad 4 X position", "pad numbering (pads not numbered on the drawing)"):
        assert R.named_field(note) == "pad_table", note
        assert R.unread_copper(_spec(note)), note


def test_a_copper_field_named_after_the_outline_word_wins():
    assert R.named_field("outline: pitch of the pads unclear") == "pitch"
    assert R.named_field("body_length (not printed)") == "body_length"


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
