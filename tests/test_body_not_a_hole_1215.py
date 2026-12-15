"""An unread housing outline is not an unread hole (MCP test 2026-12-15). A read of the RM51-3021-85-1012 relay listed
"pad_table.body (housing position relative to the pins is not clearly dimensioned)" as unresolved, and HOLES_UNREAD took
"pad_table" to mean the holes were unread, so the part was held as "prints no hole size" although the drawing prints
4 x 1.3 mm holes. Only the pad table itself, or a part of it other than its body, counts as the holes left unread; the
part is still held, for the right reason (the hole is printed, the pad copper is not)."""
import copy

from ecadlib import datasheet as D

BODY = "pad_table.body (housing position relative to the pins is not clearly dimensioned)"
COPPER = "land_diameter (copper pad size not printed)"


def rm51(unresolved):
    """The RM51-3021-85-1012 relay's read: four 1.3 mm through-hole pins, bottom view, no copper size."""
    pads = [{"number": "11", "x": 0, "y": 0}, {"number": "A1", "x": 2, "y": 6},
            {"number": "A2", "x": 2, "y": -6}, {"number": "14", "x": 14.2, "y": 6}]
    return {"name": "RM51-3021-85-1012", "package_type": "custom", "unit": "mm", "body_length": 19.5,
            "body_width": 16, "height_max": 17.1, "pin_count": 4,
            "pad_table": {"unit": "mm", "y_axis": "up", "view": "bottom", "origin": "datum",
                          "footprint_origin": "pin1",
                          "default_pad": {"type": "tht", "drill": 1.3, "role": "pin"}, "pads": pads},
            "unresolved": unresolved}


def test_an_unread_body_is_not_an_unread_hole():
    for u in (BODY, "pad_table body", "pad_table.outline", "pad table housing"):
        assert not D.HOLES_UNREAD.match(u), u
    spec = rm51([BODY, COPPER])
    assert not D.holes_unread(spec)
    assert not D.drill_unread(spec)
    assert D.tht_holes_unread(spec) is None


def test_an_unread_pad_table_or_hole_still_counts():
    for u in ("pad_table (not given)", "pad_table.pads", "drill", "holes", "land pattern (not given in datasheet)"):
        assert D.HOLES_UNREAD.match(u), u
    spec = rm51(["pad_table (not given)", COPPER])
    assert D.holes_unread(spec)
    line = D.tht_holes_unread(spec)
    assert line and "prints no hole size" in line, line


def test_the_relay_is_held_for_its_copper_instead():
    spec = copy.deepcopy(rm51([BODY, COPPER]))
    assert D.tht_copper_unread(spec)
    first = D.tht_holes_unread(spec) or D.tht_copper_unread(spec)     # librarian's order: the first line is shown
    assert "prints the hole but no pad size" in first, first


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
