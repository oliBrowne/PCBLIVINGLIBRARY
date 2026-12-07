"""Cross-check holds of the 12-07 benchmark run (110 parts, Opus) where both reads said the same thing, checked against
the PDFs. Every rule has the wrong parts it must keep held next to it.
(1) A pin named in words by one read and by its short form in the other (BCV61, Nexperia p1: "collector TR2; base TR1
    and TR2" against "C2/B1/B2").
(2) One pin carrying the same letter twice ("a1, a2": BAT160A's common anode, NXP p3) against the bare letter "A".
(3) A pin named only by its own number ("PIN 1": C3D08060G, Cree p1 labels its terminals that way) against a real
    name: that read gave no name, as an empty one gives none, so the names are not compared (never agreed).
(4) A two-row no-lead package whose body and exposed pad the second read gives the other way round, when the builder
    cannot make the part the other way (AT24CS01-MAHM, UDFN-8 2 x 3: the 1.5 mm pad leaves 0.35 mm terminals no
    room across 2.0 mm): the second read only lettered D and E the other way."""
from ecadlib import crosscheck as CC


def r(mn, nom, mx):
    return {"min": mn, "nom": nom, "max": mx}


def fields(a, b):
    return [d["field"] for d in CC.compare_pins(a, b)]


# ---------------------------------------------------------------- (1) spelled out against the short form
BCV61_SHORT = [("1", "C2/B1/B2"), ("2", "C1"), ("3", "E1"), ("4", "E2")]
BCV61_WORDS = [("1", "collector TR2; base TR1 and TR2"), ("2", "collector TR1"), ("3", "emitter TR1"),
               ("4", "emitter TR2")]


def test_a_pin_named_in_words_agrees_with_its_short_form():
    assert CC.compare_pins(BCV61_SHORT, BCV61_WORDS) == []
    assert CC.compare_pins(BCV61_WORDS, BCV61_SHORT) == []
    rec = CC.against_read({}, {}, BCV61_SHORT, BCV61_WORDS)
    assert "pin_names" in rec["agreed"], rec


def test_words_that_fit_another_pin_or_a_swap_still_disagree():
    swapped = [("1", "collector TR2; base TR1 and TR2"), ("2", "emitter TR1"), ("3", "collector TR1"),
               ("4", "emitter TR2")]
    assert "pin_names" in fields(BCV61_SHORT, swapped)
    # emitters exchanged: E1 is no short form of "emitter TR2"
    assert "pin_names" in fields(BCV61_SHORT, [("1", "collector TR2; base TR1 and TR2"), ("2", "collector TR1"),
                                               ("3", "emitter TR2"), ("4", "emitter TR1")])
    # a short name that is the short form of two pins' words tells neither apart: "S1" for "Source 1" and "Sense 1"
    a = [("1", "S1"), ("2", "S1")]
    b = [("1", "Source 1"), ("2", "Sense 1")]
    assert "pin_names" in fields(a, b)
    # ground against supply is never a short form
    assert "pin_names" in fields([("1", "GND"), ("2", "VO")], [("1", "Supply voltage"), ("2", "Output voltage")])


# ---------------------------------------------------------------- (2) one letter twice on one pin
BAT_FIRST = [("1", "K1"), ("2", "NC"), ("3", "K2"), ("4", "A")]
BAT_SECOND = [("1", "k1"), ("2", "n.c."), ("3", "k2"), ("4", "a1, a2")]


def test_two_anodes_on_one_pin_agree_with_the_bare_anode():
    assert CC.compare_pins(BAT_FIRST, BAT_SECOND) == []
    assert CC.compare_pins(BAT_SECOND, BAT_FIRST) == []
    assert CC.compare_pins(BAT_SECOND, [("1", "K1"), ("2", "NC"), ("3", "K2"), ("4", "anode")]) == []


def test_another_column_the_series_version_or_a_second_anode_still_disagree():
    # the common-cathode column read for the common-anode part
    assert "pin_names" in fields(BAT_FIRST, [("1", "a1"), ("2", "n.c."), ("3", "a2"), ("4", "k1, k2")])
    # the series version: pin 4 is a cathode and an anode
    assert "pin_names" in fields(BAT_FIRST, [("1", "a1"), ("2", "n.c."), ("3", "k2"), ("4", "k1, a2")])
    # an anode on another pin too: "A" does not pick out pin 4
    assert "pin_names" in fields([("1", "A"), ("2", "NC"), ("3", "K2"), ("4", "A")],
                                 [("1", "k1"), ("2", "n.c."), ("3", "k2"), ("4", "a1, a2")])


# ---------------------------------------------------------------- (3) a pin's own number is no name
def test_a_name_that_is_only_the_pins_number_is_not_compared_and_never_agreed():
    first, second = [("1", "K"), ("2", "A")], [("1", "PIN 1"), ("2", "PIN 2")]
    assert CC.compare_pins(first, second) == [] and CC.compare_pins(second, first) == []
    assert not CC.names_compared(first, second)
    rec = CC.against_read({}, {}, first, second)
    assert "pin_names" in rec["not_compared"] and "pin_names" not in rec["agreed"], rec
    assert CC.pins_status([dict(rec, source="second read")]) == "unchecked"


def test_another_pins_number_or_a_real_swap_still_disagrees():
    assert "pin_names" in fields([("1", "K"), ("2", "A")], [("1", "2"), ("2", "1")])
    assert "pin_names" in fields([("1", "K"), ("2", "A"), ("3", "G")], [("1", "PIN 1"), ("2", "K"), ("3", "G")])
    # most pins named by both: a placeholder pin is left out, the named ones still compare
    a = [("1", "VCC"), ("2", "GND"), ("3", "OUT"), ("4", "IN")]
    assert "pin_names" in fields(a, [("1", "GND"), ("2", "VCC"), ("3", "OUT"), ("4", "PIN 4")])
    assert CC.compare_pins(a, [("1", "VCC"), ("2", "GND"), ("3", "OUT"), ("4", "PIN 4")]) == []


# ---------------------------------------------------------------- (4) a turn the builder rules out
AT24 = {"package_type": "qfn", "name": "DFN-8-1EP_2x3mm_P0.5mm_EP1.3x1.5mm", "pin_count": 8, "pitch": 0.5,
        "body_length": r(2.9, 3.0, 3.1), "body_width": r(1.9, 2.0, 2.1), "terminal_length": r(0.3, 0.35, 0.4),
        "terminal_width": r(0.18, 0.25, 0.3), "exposed_pad": {"length": r(1.2, 1.3, 1.4), "width": r(1.4, 1.5, 1.6)},
        "pins_left_right": 4, "pins_top_bottom": 0,
        "pin_sides": {"left": ["1", "2", "3", "4"], "bottom": [], "right": ["5", "6", "7", "8"], "top": []}}


def printed(spec):
    """The same numbers as a second read gives them: D x E as lettered, the other way round."""
    return dict(spec, body_length=spec["body_width"], body_width=spec["body_length"], pin_sides=None,
                pins_left_right=None, pins_top_bottom=None,
                exposed_pad={"length": spec["exposed_pad"]["width"], "width": spec["exposed_pad"]["length"]})


def second(spec):
    c = CC.critical({k: v for k, v in printed(spec).items() if v is not None})
    c["rows_given"] = False
    return c


def test_a_turn_the_builder_rules_out_agrees_turned():
    first = CC.critical(AT24)
    assert first["turn_unbuildable"] is True
    rec = CC.against_read(first, second(AT24), [], [])
    assert rec["status"] == "agreed" and rec["turned"] == ["body", "exposed pad"], rec
    assert any("cannot be built" in t for t in rec.get("tie_breaks") or []), rec


def test_a_turn_both_ways_buildable_or_a_read_that_cannot_be_built_still_holds():
    # LTC2942-1 (DFN-6 2 x 3, pad 1.35 x 1.65): fits either way, so the second read's letters say nothing
    ltc = dict(AT24, name="DFN-6", pin_count=6, pins_left_right=3,
               pin_sides={"left": ["1", "2", "3"], "bottom": [], "right": ["4", "5", "6"], "top": []},
               body_length=r(1.9, 2.0, 2.1), body_width=r(2.9, 3.0, 3.1),
               exposed_pad={"length": r(1.25, 1.35, 1.45), "width": r(1.55, 1.65, 1.75)})
    assert CC.critical(ltc)["turn_unbuildable"] is False
    assert CC.against_read(CC.critical(ltc), second(ltc), [], [])["status"] == "disagreed"
    # the first read itself the impossible way round: it never builds, so nothing is decided for it
    wrong = dict(AT24, body_length=AT24["body_width"], body_width=AT24["body_length"],
                 exposed_pad={"length": AT24["exposed_pad"]["width"], "width": AT24["exposed_pad"]["length"]})
    assert CC.critical(wrong)["turn_unbuildable"] is False
    # an exposed pad turned on its own (the body as read) still holds
    alone = dict(AT24, exposed_pad={"length": AT24["exposed_pad"]["width"], "width": AT24["exposed_pad"]["length"]})
    rec = CC.against_read(CC.critical(AT24), CC.critical(dict(alone, pin_sides=None)), [], [])
    assert rec["status"] == "disagreed", rec


def test_only_a_two_row_no_lead_package_with_an_exposed_pad_is_decided_by_the_builder():
    quad = dict(AT24, pin_count=8, pins_left_right=2, pins_top_bottom=2, pin_sides=None, body_width=r(2.9, 3.0, 3.1))
    assert CC.critical(quad)["turn_unbuildable"] is False
    nopad = {k: v for k, v in AT24.items() if k != "exposed_pad"}
    assert CC.critical(nopad)["turn_unbuildable"] is False
    table = dict(AT24, pad_table={"pads": [{"number": "1", "x": 0, "y": 0, "width": 0.3, "height": 0.8}]})
    assert CC.critical(table)["turn_unbuildable"] is False
