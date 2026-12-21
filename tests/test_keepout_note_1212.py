"""A note about an area kept clear of traces does not send the read back for more pages (MCP test 2026-12-12).

U.FL-R-SMT-1's read honestly said "keep-out extent of 'No conductive traces in this area' (not dimensioned)". The
note named no package field, so the answer counted as incomplete and ecadlib asked a 34-page wider read, which can
only say the same: the drawing shows the area without its size. The keep-out places no pad, so it does not hold the
copper either. The part still waits for a person, who draws the area, and a note that names a copper field is still
that field's."""
from ecadlib import ds_route as R

PADS = {"unit": "mm", "pads": [{"number": "1", "x": 0, "y": 0, "w": 1, "h": 1},
                               {"number": "2", "x": 1.5, "y": 0, "w": 1, "h": 1}]}
UFL = "keep-out extent of 'No conductive traces in this area' (not dimensioned)"


def _spec(*notes):
    return {"package_type": "connector", "pin_count": 2, "pad_table": PADS, "unresolved": list(notes)}


def test_a_keepout_note_is_named_as_one():
    for note in (UFL, "pad_table.keepouts not dimensioned", "Keepout area under the antenna (size not given)",
                 "no copper area under the IC (not dimensioned)", "keep out zone: routing prohibited, no size"):
        assert R.named_field(note) == "keepout", note


def test_it_asks_no_wider_read():
    assert R.assess({"spec": _spec(UFL), "needs_review": []}) == ("ok", [])


def test_it_does_not_hold_the_copper():
    assert R.unread_copper(_spec(UFL)) == []


def test_it_still_waits_for_a_person():
    assert R.open_unresolved(_spec(UFL)) == [UFL]


def test_a_second_note_still_asks_more_pages():
    kind, why = R.assess({"spec": _spec(UFL, "pitch (not printed)"), "needs_review": []})
    assert kind == "incomplete" and "pitch (not printed)" in why[0] and UFL not in why[0]


def test_a_copper_field_named_with_the_keepout_wins():
    assert R.named_field("pad_table: pad 3 keep-out not dimensioned") == "pad_table"
    assert R.named_field("lead_span: keep-out drawn over it") == "lead_span"
    assert R.assess({"spec": _spec("pad_table: pad 3 keep-out not dimensioned"), "needs_review": []})[0] == "incomplete"


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
