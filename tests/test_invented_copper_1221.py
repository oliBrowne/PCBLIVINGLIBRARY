"""A through-hole read that chose its own pad copper and says so is held (2026-12-21).

Neutrik NC3FAAV1-0 / NC3FBH2-DA / NC3MBV-1 (paid Sonnet 5.6 run): the layout drawings print holes and no copper. The read gave
every pad a diameter itself (2.6 mm on 1.6 mm holes; KiCad's are 3.4 mm) and wrote in its notes "Pad copper diameters ... are
chosen here; the datasheet gives only hole sizes". The pads carried a size, so the check for pads with none saw nothing, and
the part was built wrong. The read's own admission now holds it like an unresolved pad size."""
import json

from ecadlib import datasheet as D, ds_route as DR

TABLE = {"unit": "mm", "y_axis": "up", "view": "top", "origin": "datum", "center_at": {"x": 0, "y": 0},
         "footprint_origin": "pin1", "default_pad": {"type": "tht", "shape": "circle"},
         "pads": [{"number": "1", "x": 3.81, "y": 0, "d": 2.6, "drill": 1.6}, {"number": "2", "x": -3.81, "y": 0, "d": 2.6, "drill": 1.6},
                  {"number": "3", "x": 0, "y": -4.45, "d": 2.2, "drill": 1.2}],
         "body": {"x1": -12.5, "y1": -12.5, "x2": 12.5, "y2": 12.5}}


def read(note):
    a = {"package": {"name": "NC3FAAV1-0", "package_type": "connector", "drawing": "", "unresolved": [],
                     "dims": [{"name": "body_length", "label": "25", "min": "", "nom": "25", "max": "", "unit": "mm", "page": 2,
                               "figure": "layout"}],
                     "other_json": json.dumps({"pin_count": 3, "pad_table": TABLE})},
         "pin_table": {"page": 1, "figure": "pins", "rows": 3},
         "pins": [{"num": str(i), "name": str(i), "type": "passive", "side": "left", "page": 1} for i in (1, 2, 3)],
         "symbol_description": "XLR receptacle", "notes": [note], "embedded_instructions": []}
    msg = {"content": [{"type": "text", "text": json.dumps(a)}], "stop_reason": "end_turn"}
    return D.process(D.parse_message(msg), "NC3FAAV1-0", "http://example.com/x.pdf", "claude-sonnet-5-6", 0, msg)


def test_a_read_that_chose_the_copper_is_held():
    for note in ("Pad copper diameters (2.6 mm for the 1.6 mm holes) are chosen here; the datasheet gives only hole sizes.",
                 "The pad diameter of 2.8 mm is a design choice, not a datasheet value.",
                 "The drawing gives hole sizes only. The copper pad diameters of 2.8 and 2.4 mm were chosen here."):
        assert DR.hold_reasons(read(note)), note


def test_a_read_that_says_nothing_of_the_kind_is_not():
    assert not DR.hold_reasons(read("Pin 1 is bonded to the shell. The pad diameters are as printed on the layout."))


def test_other_notes_about_pads_do_not_hold():
    assert not DR.hold_reasons(read("The layout is a component-side view; pin 2 is left. Pad centres are printed."))


def test_clause_rule_ignores_notes_that_are_not_about_copper_size():
    from ecadlib import datasheet as D
    for n in ("Pad 1 is square, the body height is not given.",
              "Pad numbering is seen from the component side and the mating height is not shown",
              "Pad diameters are printed (1.8 mm), the peg hole position was estimated",
              "Pad diameter 2.6 mm from the drawing, hole tolerance not given.",
              "The pad table was selected from the recommended layout on page 3."):
        assert not D.COPPER_ADMITTED.search(n), n


def test_clause_rule_catches_plain_admissions():
    from ecadlib import datasheet as D
    for n in ("I sized the pads 2.6 mm myself since only the holes are dimensioned",
              "The datasheet does not print pad diameters; 2.6 mm was used and assumed.",
              "1.6 mm drill and 2.5 x 3.0 mm pads are design choices for the pad size",
              "Pad copper diameters (2.6 mm for the 1.6 mm holes) are chosen here; the datasheet gives only hole sizes",
              "2.6 mm pad diameter is a chosen value, not from Neutrik"):
        assert D.COPPER_ADMITTED.search(n), n


def test_a_comma_inside_brackets_does_not_hide_the_admission():
    from ecadlib import datasheet as D
    n = "Pad copper diameters (2.6 mm for the 1.6 mm holes, 2.2 mm for the 1.2 mm hole) are chosen here; the datasheet gives only hole sizes"
    assert D.COPPER_ADMITTED.search(n)
