"""A held datasheet read says what to check (110 benchmark 2026-12-22: 58 of 75 right but held parts said only "compare this
read with the PDF"): which half nothing separate confirmed (the package, the pads, the pin names) and why. Wording only:
what is released does not change, and no model is asked for more.
Plain functions: python3 -m tests.run_all test_hold_says_what_1222"""
from ecadlib import ai_review as AR, crosscheck as CC, librarian as L, messages as M, pin_sources as PS
from tests.test_agreeing_reads_blank_1222 import _cc

PINS = [{"num": "1", "name": "VIN"}, {"num": "2", "name": "GND"}, {"num": "3", "name": "VOUT"}]
SECOND = {"source": "second read", "against": "second read (your assistant)"}


def _ask(cc=None, v=None, d=None, got=("footprint", "symbol"), review=(), spec=None):
    """read_confirmed with the text check answering v and the drawing d -> (its answer, missing, was the drawing asked)."""
    asked, missing = [], []
    old, PS.check_pdf = PS.check_pdf, lambda *a, **k: dict(v or {"status": "unchecked", "why": "page 8 names 9 of 16 pins"})
    res = {"cross_check": cc, "needs_review": list(review), "symbol": {"pins": PINS}, "spec": spec or {}}
    drawn = lambda: asked.append(1) or d
    try:
        out = L.read_confirmed(res, {}, list(got), drawn=drawn, missing=missing)
        n = len(asked)
        assert L.read_confirmed(res, {}, list(got), drawn=drawn) == out          # the list changes no answer
        return out, missing, bool(n)
    finally:
        PS.check_pdf = old


OK = {"status": "agreed", "checks": [{"source": "standard table", "against": "standard:X", "status": "agreed", "compared": ["pitch"]}]}


def test_each_half_that_failed_is_named_with_its_reason():
    cases = [
        ({"status": "self-checked", "package_doubt": "the BOM package says 'DGK', the read took SOIC-8: check it"}, "package", "DGK"),
        ({"status": "self-checked", "checks": [dict(SECOND, status="agreed", same_pages="web search (x)")]}, "package", "found on the web"),
        ({"status": "self-checked", "checks": [{"source": "standard table", "status": "agreed", "via": "the read's package name"}]},
         "package", "the read itself named"),
        ({"status": "self-checked", "unresolved": ["lead_span"], "checks": []}, "pads", "lead span"),
        ({"status": "self-checked", "uncompared": ["terminal_length"], "checks": []}, "pads", "terminal length"),
        ({"status": "self-checked", "pads": CC.PADS_UNCHECKED, "checks": [dict(SECOND, status="agreed")]}, "pads", "one by one"),
        ({"status": "unchecked", "checks": [dict(SECOND, status="unchecked", no_answer=True, why="HTTP 500")]}, "pads", "no answer yet"),
        ({"status": "self-checked", "reads_release": False, "checks": [dict(SECOND, status="agreed", compared=["pitch"])]}, "pads", "your settings"),
        (None, "pads", "no second source")]
    for cc, half, word in cases:
        out, missing, asked = _ask(cc, {"status": "agreed", "pins": 3, "page": 2})
        assert out is None and not asked and [h for h, _ in missing] == [half] and word in missing[0][1], (cc, missing)
    out, missing, _ = _ask({"status": "self-checked", "checks": [dict(SECOND, status="agreed", compared=["pitch"])]},
                           {"status": "agreed", "pins": 3, "page": 2}, spec={"pin_positions": {"left": ["1"]}})
    assert "which side" in missing[0][1], missing


def test_the_pin_names_say_what_the_pdf_and_the_drawing_said():
    for v, d, word in ((None, {"status": "waiting", "why": "waiting: out/x/request"}, "has not been read yet"),
                       (None, {"status": "unchecked", "why": "two terminals in one place"}, "two terminals in one place"),
                       (None, {"status": "disagreed", "why": "pin 2: symbol GND, drawing VIN"}, "pin 2: symbol GND"),
                       (None, {"status": "agreed", "why": "x", "via": "assistant"}, "only your assistant"),
                       ({"status": "unchecked", "doubt": True, "why": "VIN is 4"}, None, "other numbers"),
                       ({"status": "disagreed", "why": "pin 1 is GND"}, None, "pin 1 is GND")):
        out, missing, _ = _ask(OK, v, d)
        assert out is None and [h for h, _ in missing] == ["pin names"] and word in missing[0][1], (v, d, missing)
        assert "request" not in missing[0][1], missing                            # no folder names


def test_both_halves_are_said_and_the_drawing_is_not_read_for_the_wording():
    out, missing, asked = _ask({"status": "unchecked", "checks": []}, None, {"status": "agreed", "why": "fine"})
    assert out is None and not asked and [h for h, _ in missing] == ["pads", "pin names"], missing
    out, missing, asked = _ask(OK, None, None, review=["datasheet: this PDF does not seem to name XYZ"])
    assert out is None and not asked and missing[0][0] == "datasheet", missing
    out, missing, asked = _ask(OK, {"status": "agreed", "pins": 3, "page": 2})
    assert out and not missing                                                    # confirmed: nothing to say


def test_the_hold_line_keeps_what_other_code_matches():
    old = "verify: datasheet reader output (footprint, symbol): compare with https://x.example/a.pdf; see datasheet/*.review.md (3 items flagged)"
    _, missing, _ = _ask({"status": "self-checked", "unresolved": ["terminal_length"], "checks": []}, None, None)
    line = old + L.to_check(missing)
    assert AR.LOOKS.search(line)
    was, now = M.explain(old), M.explain(line)
    assert was["code"] == now["code"] == "verify.datasheet_read" and was["fix"] == now["fix"], now
    assert was["text"] == ("The footprint and symbol came from a model reading the datasheet, so a person has to check before it is "
                           "released (3 items flagged)."), was
    assert now["text"].startswith(was["text"]) and "To check: the pads: the drawing could not be read in full (terminal length); the pin " \
        "names: no pin table in the PDF's text has them all (page 8 names 9 of 16 pins)." in now["text"], now
    assert M.explain(line + " (not covered by --allow)")["code"] == "verify.datasheet_read"
    assert L.to_check([]) == ""
    for why in ("the pinout drawing disagrees: pin 1: symbol A, drawing B", "not checked (x)", "cross-check disagrees: y", "footprint: z"):
        assert M.explain(old + L.to_check([("pin names", why)]))["code"] == "verify.datasheet_read", why


def test_a_real_cross_check_that_is_held_says_the_open_number():
    cc = CC.built_from_read(_cc(note=["terminal_length"]))
    _, missing, _ = _ask(cc, {"status": "agreed", "pins": 3, "page": 2})
    assert missing == [("pads", "the drawing could not be read in full (terminal length)")], missing
