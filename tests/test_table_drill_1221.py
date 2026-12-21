"""A header's hole printed only in its pad table (2026-12-21).

S10B-PH-K, S13B-EH, S28B-PHDSS (JST layout drawings print the hole, e.g. "φ0.7 +0.1/0", and no pad copper): the Opus 5.6
reads put the hole in the pad table's array (drill 0.7, label as printed) and gave no drill of their own, so the rule that
sizes a 2 mm / 2.5 mm header's pads by KiCad's connector rule (Oliver 2026-12-08) did not apply and the part was held."""
from ecadlib import ds_route as DR


def spec(drill=0.7, label="\u03c60.7 +0.1/0", pitch=2.0, extra=None):
    arr = {"count": 10, "x": 0, "y": 0, "dx": pitch, "dy": 0, "first_number": 1, "number_step": 1, "type": "tht",
           "drill": drill, "label": label}
    return dict({"name": "JST_PH_S10B-PH-K_1x10_P2.00mm_Horizontal", "package_type": "connector", "pin_count": 10,
                 "pad_table": {"unit": "mm", "y_axis": "up", "view": "top", "origin": "pin1", "footprint_origin": "pin1",
                               "arrays": [arr], "body": {"x1": -1.95, "y1": -6.25, "x2": 19.95, "y2": 1.35}}}, **(extra or {}))


def test_the_label_printed_hole_stands_in_for_a_drill_the_read_did_not_give():
    assert DR.table_drill(spec()) == {"nom": 0.7}
    assert DR.rule_sized_pads(spec())


def test_a_hole_the_label_does_not_print_is_no_drill():
    assert DR.table_drill(spec(label="")) is None
    assert DR.table_drill(spec(label="\u03c61.2")) is None            # label prints another number
    assert not DR.rule_sized_pads(spec(label=""))


def test_two_different_holes_are_no_one_drill():
    s = spec()
    s["pad_table"]["arrays"].append(dict(s["pad_table"]["arrays"][0], drill=1.2, label="1.2", x=30))
    assert DR.table_drill(s) is None


def test_a_wide_pitch_is_still_no_header():
    assert not DR.rule_sized_pads(spec(pitch=5.08))


def test_the_hole_may_be_the_tables_default_pad():
    s = spec()
    arr = s["pad_table"]["arrays"][0]
    del arr["drill"]
    s["pad_table"]["default_pad"] = {"type": "tht", "drill": 0.7}
    assert DR.table_drill(s) == {"nom": 0.7}


def test_a_label_that_prints_a_pad_diameter_too_is_no_rule_sized_hole():
    assert DR.table_drill(spec(label="\u03c60.7 hole, \u03c61.4 land")) is None      # the maker printed a pad size (review of #447)
    assert DR.table_drill(spec(label="No. 2 ... No. N circuit, \u03c60.7 +0.1/0")) == {"nom": 0.7}
