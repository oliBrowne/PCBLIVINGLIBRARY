"""Pins from the maker's pin-out file are not released on two agreeing reads by your assistant (review 2026-12-15).

A symbol whose pins came from the maker's pin-out file (datasheet.Reader._pinout_pins) has its second read compare
only the balls the datasheet itself names (read_pins, own_only), so the file's names wait for a person (cross-check
pins = "file"). #397 let your assistant's agreeing second read stand for the pin names ("pins_reads"), and it did so
for a filed pinout too: the same part waited for a person with an independent second read, and was released with
your assistant's. The footprint may still be released on the two agreeing reads; the file's pin names are not.
python3 -m tests.run_all test_agreeing_reads_pinout_file_1215"""
from ecadlib import crosscheck as CC, librarian as L, pin_text as PT
from tests.fixtures_lite import lite

SOIC = {"name": "SOIC-8", "package_type": "gullwing", "pin_count": 8, "pitch": 1.27,
        "body_length": 4.9, "body_width": 3.9, "lead_span": 6.0}
AGREED = ["package_type", "pin_count", "pitch", "body_length", "body_width", "lead_span", "terminal_length",
          "terminal_width", "pin_names"]
PINS = [{"num": str(i), "name": f"IO{i}"} for i in range(1, 9)]
FILED = "the pins came from the maker's pin-out file X-pinout.csv"


class Reader:
    cfg = {"cross_check": "auto"}
    out = "/nonexistent"


def _run(monkeypatch, via, filed, drawn=lambda: {}):
    second = {"source": "second read", "against": "a second read", "status": "agreed", "compared": list(AGREED),
              "agreed": list(AGREED), "disagreed": [], "not_compared": []}
    if via:
        second["via"] = via
    monkeypatch.setattr(CC, "second_read", lambda *a, **k: dict(second))
    monkeypatch.setattr(CC, "standard_matches", lambda *a, **k: [])
    monkeypatch.setattr(CC, "held_anyway", lambda *a, **k: None)
    monkeypatch.setattr(CC, "land_printed", lambda job, res: None)
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "unchecked"})   # no pin table in the text layer
    side = {"pinout_file": "X-pinout.csv", "pins_own": [("1", "IO1"), ("2", "IO2")]} if filed else {}
    res = {"spec": dict(SOIC), "symbol": {"pins": PINS}, "sidecar": side}
    cc = CC.run(Reader(), {"part": "X", "data": None}, res, "m")
    res = dict(res, cross_check=cc, needs_review=[FILED] if filed else [])
    return cc, L.read_confirmed(res, {"data": None}, ["footprint", "symbol"], drawn=drawn)


@lite
def test_a_filed_pinout_waits_for_a_person_with_your_assistants_reads(monkeypatch):
    cc, why = _run(monkeypatch, "assistant", filed=True)
    assert cc["pins"] == "file" and not cc.get("pins_reads"), cc
    assert why is None, why


@lite
def test_as_it_does_with_an_independent_second_read(monkeypatch):
    cc, why = _run(monkeypatch, None, filed=True)
    assert cc["status"] == "agreed" and cc["pins"] == "file", cc
    assert why is None, why


DRAWING = {"status": "agreed", "why": "8 pin names agree with the pinout drawing", "pages": [3], "via": "assistant"}


@lite
def test_pins_the_datasheet_names_are_still_released_flagged(monkeypatch):
    cc, why = _run(monkeypatch, "assistant", filed=False, drawn=lambda: dict(DRAWING))
    assert cc.get("pins_reads") == "agreed", cc
    assert why and "pin names agree with " + L.AGREEING in why, why
    assert "8 pin names agree with the pinout drawing (PDF page 3)" in why, why


@lite
def test_but_only_once_the_pinout_drawing_agrees_too(monkeypatch):
    # Oliver 2026-12-15: two agreeing reads go back through the pinout drawing check, as any part with no pin table does
    for d in ({}, {"status": "disagreed", "why": "pin 3 is VCC in the drawing"}, {"status": "waiting", "why": "asked"},
              {"status": "unchecked", "why": "no pinout drawing found"}, None):
        cc, why = _run(monkeypatch, "assistant", filed=False, drawn=lambda: d)
        assert cc.get("pins_reads") == "agreed", cc
        assert why is None, (d, why)
    cc = _run(monkeypatch, "assistant", filed=False)[0]
    res = {"spec": dict(SOIC), "symbol": {"pins": PINS}, "cross_check": cc, "needs_review": []}
    assert L.read_confirmed(res, {"data": None}, ["footprint", "symbol"]) is None   # no drawing check at all: held


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
