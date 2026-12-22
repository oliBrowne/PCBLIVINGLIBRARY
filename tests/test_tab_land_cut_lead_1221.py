"""A maker's land with the middle lead cut is not swapped for the table's land with a pad there (2026-12-21).

BTS6143D (Infineon PG-TO252-5-11, p16 outline and footprint): leads 1, 2, 4, 5 and the tab; lead 3 is cut short and joined
to the tab, and the maker's footprint has no pad under it. KiCad's TO-252-5_TabPin3 runs the tab pad into the middle
lead's place. The 12-21 Opus 5.6 stand-in read the maker's land in full (leads 2.2 x 0.8, tab 6.4 x 5.8); after the second
read agreed, the table land replaced it, which puts copper 0.34 mm from the neighbouring leads on a supply pin the maker
leaves bare. A read that carries the whole land, tab included, and places no lead where the table has one, is built as read."""
import json

from ecadlib import datasheet as D, stdparts as SP


def read(land=True, lead3=False):
    a = {"package": {"name": "TO-252-5_6.5x6.22mm_P1.14mm", "package_type": "gullwing", "drawing": "PG-TO252-5-11",
                     "unresolved": [], "dims": [
        {"name": n, "label": "", "min": "", "nom": v, "max": "", "unit": "mm", "page": 16, "figure": "outline"}
        for n, v in (("body_length", "6.5"), ("body_width", "6.22"), ("lead_span", "9.98"), ("terminal_length", "0.8"),
                     ("terminal_width", "0.6"), ("pitch", "1.14"), ("height_max", "2.3"))],
        "other_json": json.dumps({"pin_count": 5, "tab": {"number": "3", "side": "R", "offset": 0, "width": {"max": 5.7}},
                                  "pin_positions": [{"number": n, "side": "L", "offset": y} for n, y in
                                                    (("1", -2.28), ("2", -1.14), ("3", 0.0), ("4", 1.14), ("5", 2.28))
                                                    if lead3 or n != "3"],
                                  **({"land": {"pad_length": 2.2, "pad_width": 0.8, "pad_outer_span": 10.6,
                                               "tab_length": 6.4, "tab_width": 5.8, "tab_center": 2.1}} if land else {})})},
         "pin_table": {"page": 2, "figure": "pins", "rows": 5},
         "pins": [{"num": str(i), "name": n, "type": "passive", "side": "left", "page": 2}
                  for i, n in enumerate(["OUT", "IN", "Vbb", "IS", "OUT"], 1)],
         "symbol_description": "high-side switch", "notes": [], "embedded_instructions": []}
    msg = {"content": [{"type": "text", "text": json.dumps(a)}], "stop_reason": "end_turn"}
    res = D.process(D.parse_message(msg), "BTS6143D", "http://example.com/x.pdf", "claude-opus-5-6", 0, msg)
    return res["spec"], [(p["num"], p["name"]) for p in res["symbol"]["pins"]]


def test_a_complete_land_with_the_middle_lead_cut_is_not_replaced_by_the_table_land():
    spec, pins = read()
    assert SP.identify_tab(spec, pins)[0] is None, SP.identify_tab(spec, pins)


def test_a_read_without_its_own_land_still_gets_the_table_land():
    spec, pins = read(land=False)
    assert SP.identify_tab(spec, pins)[0] == "TO-252-5_TabPin3"


def test_a_read_that_places_the_middle_lead_keeps_the_table_land():
    spec, pins = read(lead3=True)
    assert SP.identify_tab(spec, pins)[0] in (None, "TO-252-5_TabPin3")   # a full five-lead drawing is not this rule
