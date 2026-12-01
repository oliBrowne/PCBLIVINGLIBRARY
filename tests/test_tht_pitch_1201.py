"""Real through-hole pitches the self-check called "not a standard pitch" (MCP test 2026-12-01).

LM317LCLPR's whole-PDF read gave TI's TO-92 formed leads (LP0003A, 2.6 +-0.2 mm) with the body outline; the 2.6 mm
pitch failed the self-check, so the route kept the first read, which had no body, and the part was not built. The
Omron B3F tact switch's 6.5 x 4.5 mm holes were questioned the same way."""
import json

from ecadlib import datasheet as D, ds_route as DR


def _lm317l_formed_leads():
    pad_table = {"unit": "mm", "y_axis": "up", "view": "top", "origin": "pin1", "footprint_origin": "pin1",
                 "default_pad": {"type": "tht", "drill": 0.9},
                 "pads": [{"number": "1", "x": 0, "y": 0, "w": 1.4, "h": 1.4, "shape": "rect"},
                          {"number": "2", "x": 2.6, "y": 0, "d": 1.4, "shape": "circle"},
                          {"number": "3", "x": 5.2, "y": 0, "d": 1.4, "shape": "circle"}],
                 "body": {"x1": -0.005, "y1": -2.16, "x2": 5.205, "y2": 2.67}}

    def dim(name, label, mn="", nom="", mx="", page=30):
        return {"name": name, "label": label, "min": mn, "nom": nom, "max": mx, "unit": "mm", "page": page,
                "figure": "LP0003A PACKAGE OUTLINE TO-92"}
    ans = {"package": {"name": "TO-92-3_LP0003A_FormedLeads_P2.6mm", "package_type": "custom",
                       "drawing": "LP0003A (4215214/B 04/2017)", "unresolved": [],
                       "dims": [dim("body_length", "5.21/4.44", "4.44", "", "5.21"),
                                dim("body_width", "4.19/3.17", "3.17", "", "4.19"),
                                dim("height_max", "5.34/4.32", "4.32", "", "5.34"),
                                dim("terminal_width", "3X 0.55/0.38", "0.38", "", "0.55"),
                                dim("pitch", "2X 2.6±0.2", "", "2.6±0.2", ""),
                                dim("drill", "3X (Ø0.9) HOLE", "", "0.9", "", page=31)],
                       "other_json": json.dumps({"pin_count": 3, "pad_table": pad_table})},
           "pin_table": {"page": 3, "figure": "Pin Functions", "rows": 3},
           "pins": [{"num": "1", "name": "ADJUSTMENT", "type": "input", "side": "left", "page": 3},
                    {"num": "2", "name": "OUTPUT", "type": "power_out", "side": "right", "page": 3},
                    {"num": "3", "name": "INPUT", "type": "power_in", "side": "left", "page": 3}],
           "symbol_description": "LM317L adjustable regulator, TO-92 (LP)", "notes": [], "embedded_instructions": []}
    msg = {"content": [{"type": "text", "text": json.dumps(ans)}], "stop_reason": "end_turn", "usage": {}}
    return D.process(D.parse_message(msg), "LM317LCLPR", "lm317l.pdf", n_sent=33)


def test_a_to92_formed_lead_read_with_its_body_is_kept_not_failed_on_its_pitch():
    res = _lm317l_formed_leads()
    assert not [r for r in res["needs_review"] if "not a standard pitch" in r], res["needs_review"]
    assert DR.assess(res)[0] == "ok", DR.assess(res)          # was "failed": ranked below a read with no body


def test_tact_switch_and_to92_pitches_are_standard_and_an_odd_pitch_is_still_questioned():
    for pitch in (2.6, 4.5, 6.5):
        review = []
        D.self_check({"pitch": pitch}, {"pins": []}, review)
        assert review == [], (pitch, review)
    for pitch in (2.2, 2.7, 6.0):
        review = []
        D.self_check({"pitch": pitch}, {"pins": []}, review)
        assert [r for r in review if "not a standard pitch" in r], (pitch, review)


def test_a_tact_switch_pitch_is_not_implausible_in_the_sanity_check():
    # the 31-part rebuild of 2026-12-01: B3F-1000 still failed "pitch: 6.5 mm is implausible", so nothing was built
    review = []
    D.sanity({"package_type": "custom", "pitch": 6.5}, review)
    assert not [r for r in review if "pitch" in r and "implausible" in r], review
    review = []
    D.sanity({"package_type": "custom", "pitch": 7.0}, review)
    assert [r for r in review if "pitch" in r and "implausible" in r], review
