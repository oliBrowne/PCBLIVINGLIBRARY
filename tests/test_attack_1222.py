"""Attack tests 2026-12-22: a header at 5.08 mm keeps its pitch line (a 5.00 mm series read as its 5.08 sister), and a tab
numbered as an end lead on another net than the middle lead is held (AP1117-18)."""
import copy

from ecadlib import datasheet as D, ds_route as DR
from tests.test_crosscheck_gullwing_land_turn_1222 import rng


def test_a_header_read_at_its_sister_series_pitch_keeps_the_pitch_line():
    """XTB500 / XTB508 (made-up, one datasheet, 5.00 and 5.08 mm): both reads take the 5.08 mm column. A pin_header's pads
    come from the pitch and the count alone; #447 let 5.08 pass for it, and pin 12 went out 0.88 mm off with nobody's look."""
    for t, want in (("pin_header", True), ("gullwing", True), ("custom", False)):
        review = []
        D.sanity({"name": "PinHeader_1x12_P5.08mm", "package_type": t, "pin_count": 12, "pitch": 5.08}, review)
        assert any(r.startswith("pitch: 5.08 mm is implausible") for r in review) == want, (t, review)




# ---------------------------------------------------------------- old, closed here: the tab under an end lead's number
SOT223 = {"name": "SOT-223-3_TabPin2", "package_type": "gullwing", "pin_count": 3, "pitch": 2.3, "body_length": rng(6.45, 6.55),
          "body_width": rng(3.45, 3.55), "lead_span": rng(6.9, 7.1), "terminal_length": rng(0.85, 1.05), "terminal_width": rng(0.6, 0.8),
          "pin_positions": [{"number": str(i), "side": "L", "offset": 2.3 * (i - 2)} for i in (1, 2, 3)],
          "tab": {"number": "2", "side": "R", "offset": 0, "width": {"nom": 3.0}},
          "land": {"pad_length": 1.6, "pad_width": 1.2, "pad_center": 3.2, "tab_length": 1.6, "tab_width": 3.3, "tab_center": 3.2}}
LDO = [("1", "GND"), ("2", "VOUT"), ("3", "VIN")]


def _tab_read(no, pins=LDO, **kw):
    from tests.test_merged_pads_sides_1029 import ext_for
    spec = dict(copy.deepcopy(SOT223), **kw)
    spec["tab"]["number"] = no
    ext = ext_for(dict(spec, exposed_pad={"length": {}, "width": {}}), [{"num": n, "name": s} for n, s in pins])
    ext["package"]["exposed_pad"] = None
    return D.process(ext, "AP1117-18", "http://example.com/ds.pdf")


def test_a_tab_on_an_end_leads_number_is_held():
    """AP1117-18 (Diodes, "Tab is VOUT"): the tab read as pin 1 put VOUT's tab on GND, released on one wrong read: the second
    read is not asked for the tab's number."""
    held = lambda r: [h for h in DR.hold_reasons(r) if h.startswith("tab: numbered")]
    assert not held(_tab_read("2")) and not held(_tab_read("4", LDO + [("4", "VOUT")], pin_count=4))
    for no in ("1", "3"):
        assert held(_tab_read(no)), no
    assert not held(_tab_read("1", [("1", "GND"), ("2", "GND"), ("3", "VIN")]))        # one net: nothing is joined wrong
    two = [{"number": "1", "side": "L", "offset": -2.3}, {"number": "2", "side": "L", "offset": 2.3}]
    assert not held(_tab_read("1", [("1", "K"), ("2", "A")], pin_count=2, pin_positions=two))       # TO-252-2_TabPin1


