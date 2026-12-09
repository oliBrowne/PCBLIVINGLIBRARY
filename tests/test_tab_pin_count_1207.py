"""A tab with a number of its own (TO-252-5's fin as pin 6) is in the first read's pin_count, since the build lays a pad
for every number 1..pin_count, while the second read is asked for terminals "not counting an exposed pad" and may leave
it out. e2e run 2026-12-07: BD33KA5WFP-E2 was held for "pin count 6 vs 5" with every other field agreeing. The counts
compare alike only where the pin lists show both reads have the same pins, the tab's included."""
import json

from ecadlib import crosscheck as CC
from ecadlib import datasheet as D


def mm(nom, tol=None):
    return {"min": nom - tol if tol else None, "nom": nom, "max": nom + tol if tol else None, "unit": "mm"}


def to252_5(pin_count=6, tab_number="6"):
    """BD33KA5WFP-E2 as the first read gave it: five leads on the left, the GND fin on the right."""
    return {"name": "TO-252-5", "package_type": "gullwing", "pin_count": pin_count, "pitch": mm(1.27),
            "body_length": mm(6.5, 0.2), "body_width": mm(5.5, 0.2), "lead_span": mm(9.5, 0.5),
            "terminal_length": mm(1.0, 0.2), "terminal_width": mm(0.5),
            "pin_positions": [{"number": str(i), "side": "L", "offset": o}
                              for i, o in zip(range(1, 6), (-2.54, -1.27, 0, 1.27, 2.54))],
            "tab": {"number": tab_number, "side": "R", "offset": 0, "width": mm(5.1)}}


FIRST_PINS = [("1", "CTL"), ("2", "Vcc"), ("3", "N.C."), ("4", "OUT"), ("5", "N.C."), ("6", "GND")]


def check_answer(pin_count, pins):
    """The check read's answer (crosscheck.output_schema), as the user's assistant gave it for BD33KA5WFP-E2."""
    dims = [{"name": n, "label": n, "min": "", "nom": v, "max": "", "unit": "mm"}
            for n, v in (("pitch", "1.27"), ("body_length", "6.5±0.2"), ("body_width", "5.5±0.2"),
                         ("lead_span", "9.5±0.5"), ("terminal_length", "1.0±0.2"), ("terminal_width", "0.5"))]
    ans = {"package": {"name": "TO-252-5", "package_type": "gullwing", "pin_count": pin_count, "dims": dims,
                       "unresolved": [], "pin_rows": [{"pins": ["6"]}, {"pins": ["1", "2", "3", "4", "5"]}]},
           "pins": [{"num": n, "name": s} for n, s in pins], "embedded_instructions": []}
    second, got, _ = CC.parse({"content": [{"type": "text", "text": json.dumps(ans)}], "stop_reason": "end_turn"})
    return second, got


def test_the_build_needs_the_tab_counted():
    # why the first read says 6: with 5 the fin's pin 6 is "not on the footprint"
    spec, ext = to252_5(), {"pins": [{"num": n, "name": s} for n, s in FIRST_PINS], "pin_table": {"rows": 6}}
    review = []
    D.check_pins(spec, ext, review)
    assert review == []
    review = []
    D.check_pins(dict(spec, pin_count=5), dict(ext, pin_table={"rows": 5}), review)
    assert review == ["symbol: pins not on the footprint ['6']"]


def test_a_second_read_that_leaves_the_tab_out_of_its_count_agrees():
    first = CC.critical(to252_5())
    assert first["own_tab"] == "6" and not first["tab_repeats_lead"]
    second, pins = check_answer(5, [(n, "GND (FIN)" if n == "6" else s) for n, s in FIRST_PINS])
    rec = CC.against_read(first, second, FIRST_PINS, pins)
    assert rec["status"] == "agreed", rec["disagreed"]
    assert "pin_count" in rec["agreed"] and "pins" in rec["agreed"]
    assert any("left the tab (pin 6) out of its count" in t for t in rec.get("tie_breaks") or [])


def test_a_second_read_that_counts_the_tab_agrees_without_a_note():
    second, pins = check_answer(6, FIRST_PINS)
    rec = CC.against_read(CC.critical(to252_5()), second, FIRST_PINS, pins)
    assert rec["status"] == "agreed" and not rec.get("tie_breaks")


def test_a_second_read_without_the_tab_pin_still_holds():
    # 5 and no pin 6 at all: the second read has no tab, not a different way of counting it
    second, pins = check_answer(5, FIRST_PINS[:5])
    rec = CC.against_read(CC.critical(to252_5()), second, FIRST_PINS, pins)
    assert rec["status"] == "disagreed"
    assert {"pin_count", "pins"} <= {d["field"] for d in rec["disagreed"]}


def test_a_lead_the_second_read_misses_still_holds():
    # 4 leads + the tab: one less than the first read's count, but the pin lists differ (no pin 5)
    second, pins = check_answer(5, [p for p in FIRST_PINS if p[0] != "5"])
    rec = CC.against_read(CC.critical(to252_5()), second, FIRST_PINS, pins)
    assert rec["status"] == "disagreed" and "pin_count" in {d["field"] for d in rec["disagreed"]}
    # two less is never the tab
    second, pins = check_answer(4, FIRST_PINS)
    rec = CC.against_read(CC.critical(to252_5()), second, FIRST_PINS, pins)
    assert "pin_count" in {d["field"] for d in rec["disagreed"]}


def test_no_pin_list_no_set_aside():
    second, _ = check_answer(5, FIRST_PINS)
    rec = CC.against_read(CC.critical(to252_5()), second, FIRST_PINS, [])
    assert rec["status"] == "disagreed" and rec["disagreed"][0]["field"] == "pin_count"


def test_a_tab_that_repeats_a_lead_is_not_an_own_tab():
    # SOT-223's tab is pin 2 again: pin_count 3 counts it once already (tab_one_more covers a second read's 4)
    spec = dict(to252_5(pin_count=3, tab_number="2"), name="SOT-223", pitch=mm(2.3),
                pin_positions=[{"number": str(i), "side": "L", "offset": o} for i, o in zip((1, 2, 3), (-2.3, 0, 2.3))])
    first = CC.critical(spec)
    assert first["own_tab"] is None and first["tab_repeats_lead"]
    pins = [("1", "GND"), ("2", "OUT"), ("3", "IN")]
    second = dict(first, pin_count=2, tab_repeats_lead=False, own_tab=None)   # a second read has no tab of its own
    rec = CC.against_read(first, second, pins, pins)
    assert "pin_count" in {d["field"] for d in rec["disagreed"]}


def test_an_exposed_pad_is_not_a_tab():
    # a QFN's exposed pad is outside pin_count in both reads: a second read one short still disagrees
    first = {"pin_count": 16, "has_ep": True, "package_type": "qfn", "own_tab": None}
    pins = [(str(i), f"P{i}") for i in range(1, 17)] + [("17", "EP")]
    rec = CC.against_read(first, dict(first, pin_count=15), pins, pins)
    assert "pin_count" in {d["field"] for d in rec["disagreed"]}
    rec = CC.against_read(first, dict(first, pin_count=17), pins, pins)
    assert "pin_count" in {d["field"] for d in rec["disagreed"]}
