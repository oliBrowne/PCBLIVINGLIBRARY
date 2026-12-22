"""A drawing that prints the hole and no pad size: the maker's hole is kept, 0.5 mm of copper goes round it, a note says so,
and the part is released like any read (Oliver 2026-12-22, "Size it and release"). The hole decides whether the part
fits, so the second read has to agree on the place and size of every hole, and on the side the housing stands on."""
import copy
import json

from ecadlib import crosscheck as CC, datasheet as D, ds_route as DR, footprint_adv as FA, librarian as L
from tests.test_tht_copper_unread_1209 import sized, terminal_block, xlr

PINS = [("1", "1"), ("2", "2")]


def block(**kw):
    """A side-entry block whose pins stand 0.5 mm off the middle of its housing."""
    s = terminal_block(unresolved=["pad (annular ring) diameter not printed"])
    s["pad_table"] = dict(s["pad_table"], body={"x1": -2.5, "y1": -4.0, "x2": 7.5, "y2": 3.0})
    s.update(body_length={"nom": 10}, body_width={"nom": 7})
    s.update(kw)
    return s


def second(numbers=("1", "2"), x=(0, 5), hole=1.3, body=(-2.5, -4.0, 7.5, 3.0), pins=PINS, **pad):
    """The check read's answer, as crosscheck.output_schema asks for it."""
    table = {"unit": "mm", "view": "top", "y_axis": "up", "origin": "center",
             "pads": [dict({"number": n, "x": a, "y": 0, "type": "tht", "drill": hole}, **pad) for n, a in zip(numbers, x)]}
    if body:
        table["body"] = dict(zip(("x1", "y1", "x2", "y2"), body))
    dims = [{"name": n, "label": n, "min": "", "nom": v, "max": "", "unit": "mm"}
            for n, v in (("pitch", "5"), ("body_length", "10"), ("body_width", "7"))]
    ans = {"package": {"name": "X", "package_type": "connector", "pin_count": 2, "dims": dims, "unresolved": [],
                       "pad_table_json": json.dumps(table)},
           "pins": [{"num": n, "name": s} for n, s in pins], "embedded_instructions": []}
    return CC.parse({"content": [{"type": "text", "text": json.dumps(ans)}], "stop_reason": "end_turn"})


def check(spec=None, unmarked=False, **kw):
    first = dict(CC.critical(spec or block()), unmarked=unmarked)
    got, pins, _ = second(**kw)
    return CC.against_read(first, got, PINS, pins)


def test_one_printed_hole_is_sized_with_half_a_millimetre_of_copper():
    for spec, ring in ((terminal_block(), 0.5), (terminal_block(pitch=3.5), 0.5), (block(), 0.5),
                       (terminal_block(package_type="custom"), 0.5), (terminal_block(pitch=2.54), 0.22)):
        pads = FA.table_layout(spec)[0]
        FA.tht_pad_size(pads, spec["pitch"])
        assert abs(min(p["w"] for p in pads) - 1.3 - 2 * ring) < 1e-6, pads
        assert DR.ring_sized_pads(spec) is (ring >= DR.RING_MIN)               # too little copper left: held
        assert (D.tht_copper_unread(spec) is None) is (ring >= DR.RING_MIN)
    assert DR.unread_copper(block()) == []


def test_what_is_not_one_printed_hole_still_holds():
    two = terminal_block()
    two["pad_table"]["pads"][1]["drill"] = 1.5
    slot = terminal_block()
    slot["pad_table"]["pads"][0]["drill_h"] = 2.0
    lug = terminal_block()
    lug["pad_table"]["pads"].append({"number": "MP", "x": 9, "y": 0, "type": "tht", "drill": 1.3, "role": "mount"})
    peg = terminal_block()
    peg["pad_table"]["pads"].append({"number": "", "x": 9, "y": 0, "type": "npth", "drill": 1.3})
    unsaid = terminal_block(drill=None)                                        # no hole the drawing prints
    other = terminal_block(drill={"nom": 1.0})
    doubt = terminal_block(unresolved=["drill: blurred"])
    for spec in (two, slot, lug, peg, unsaid, other, doubt, xlr(), sized(terminal_block())):
        assert not DR.ring_sized_pads(spec), spec
    for note in ("pad size and pin 1 position not printed", "pad diameter printed on page 3", "pad diameter (only hole 1,5 given)",
                 "pad diameter not printed, hole unclear"):
        assert DR.rule_sized_copper(block(unresolved=[note])) == [], note
        assert DR.rule_sized_copper(block(unresolved=["pad diameter not printed", note])) == [], note


def test_a_hole_no_wider_than_the_pin_is_the_pin():
    assert DR.ring_sized_pads(block(terminal_width={"nom": 1.0}))
    for w in ({"nom": 1.3}, {"min": 1.1, "nom": 1.2, "max": 1.3}, {"nom": 1.5}):
        assert not DR.ring_sized_pads(block(terminal_width=w)), w


def test_a_housing_one_read_centres_on_the_pins_is_compared_too():
    """Centring the housing is the likeliest misread, and the first read's was then never compared (stress test of #484)."""
    middle = block()
    middle["pad_table"]["body"] = {"x1": -2.5, "y1": -3.5, "x2": 7.5, "y2": 3.5}
    assert "pads" in check(middle, body=(-2.5, -3.5, 7.5, 3.5))["agreed"]
    for body in ((-2.5, -5.0, 7.5, 2.0), (-2.5, -2.0, 7.5, 5.0), None):
        assert "pads" not in check(middle, body=body)["agreed"], body
    assert "pads" not in check(body=(-2.5, -3.5, 7.5, 3.5))["agreed"]


def test_the_notes_reads_give():
    for note in ("pad (annular ring) diameter not printed, only hole diameter 1.3", "pad diameter (only hole 1,3 and pin 1,0 given)",
                 "pad 1 copper (annular ring) diameter: not printed; the page gives only the Mtg. Hole .051 (1.3) Diameter",
                 "copper pad diameter (PC board pattern gives only the 1.3 dia. hole)",
                 "pad (copper land) diameter: Bohrplan/L\u00f6tpadgeometrie (page 7) gives only the 1,3 mm hole, no pad size"):
        assert DR.rule_sized_copper(block(unresolved=[note])) == [note], note


def test_a_land_page_still_holds_a_read_with_no_copper_size():
    res = {"spec": block(), "needs_review": [], "sidecar": {"land_pages": [3]}, "symbol": {"pins": []}}
    assert any("recommended land" in w for w in DR.hold_reasons(res)), DR.hold_reasons(res)
    silent = dict(res, spec=block(unresolved=[]))
    assert any("recommended land" in w for w in DR.hold_reasons(silent) or []) or DR.assess(silent)[0] == "ok"


def test_a_read_that_chose_no_size_invented_none():
    notes = ["Pad copper size is not printed (only the 1.3 hole), so pad w/h are left out."]
    assert D.copper_invented(terminal_block(), notes) is None
    assert D.copper_invented(sized(terminal_block()), notes)


def test_the_second_read_compares_every_hole():
    c = check()
    assert "pads" in c["agreed"] and c["status"] == "agreed", c
    assert "pads" in check(x=(-2.5, 2.5), body=(-5, -4.0, 5, 3.0))["agreed"]   # another origin
    assert "pads" in check(x=(5, 0), body=(-2.5, -3.0, 7.5, 4.0))["agreed"]    # the drawing half a turn round
    for kw in ({"hole": 1.5}, {"x": (0, 5.08)}, {"numbers": ("2", "1")}, {"body": (-2.5, -3.0, 7.5, 4.0)}):
        assert check(**kw)["status"] == "disagreed", kw
    for kw in ({"d": 2.5}, {"body": None}, {"numbers": ("", "")}):              # a pad size after all; no housing; no numbers
        c = check(**kw)
        assert "pads" in c["not_compared"] and "pads" not in c["agreed"], (kw, c)


def test_a_terminal_block_with_no_numbers_printed():
    c = check(unmarked=True, numbers=("", ""), pins=[])
    assert "pads" in c["agreed"] and c["names_none"], c
    assert check(unmarked=True, numbers=("", ""), hole=1.5, pins=[])["status"] == "disagreed"
    assert check(unmarked=True, numbers=("2", "1"))["status"] == "disagreed"    # numbers are printed: they count


def test_a_numbers_only_symbol_needs_a_second_read_that_found_no_name():
    assert check()["names_none"] and check(pins=[("1", ""), ("2", "Pin_2")])["names_none"]
    assert not check(pins=[("1", "V+"), ("2", "GND")]).get("names_none")
    assert not check(pins=[("1", "")]).get("names_none")
    for kw in ({}, {"unmarked": True}, {"numbers": ("", "")}):                  # no pin list is no answer (review of #484)
        assert not check(pins=[], **kw).get("names_none"), kw
    none, found = check(), check(pins=[("1", "V+"), ("2", "GND")])
    assert CC.none_named([none]) and not CC.none_named([none, found]) and not CC.none_named([found]) and not CC.none_named(None)
    assert not CC.none_named([dict(none, status="disagreed")])
    named = lambda pins, desc, folder="Components/Connectors", pads=("1", "2"), text="Pitch 5 mm": L.numbered_only(
        pins, set(pads), desc, folder, "datasheet:x", {1: text})
    assert named([("1", "Pin_1"), ("2", "2")], "TERM BLK 2POS SIDE ENTRY 5MM PCB")
    assert not named([("1", "1"), ("2", "2")], "CONN USB TYPE A") and not named([("1", "1"), ("2", "2")], "RELAY SPDT", "Components/Misc")
    assert named([("1", "1")], "PC TEST POINT MINIATURE BLACK", "Components/Misc", ("1",))
    assert not named([("1", "1")], "PC TEST POINT", pads=("1", "2"))


def test_only_these_checks_ask_for_holes():
    assert CC.version(False, True) != CC.version(False, True, True)
    assert "drill" in CC.system(False, True, True) and CC.system(False, True) == CC.system(False, True, False)
    assert CC.critical(block())["holes_built"] and not CC.critical(sized(block()))["holes_built"]
    assert copy.deepcopy(block()) == block()
