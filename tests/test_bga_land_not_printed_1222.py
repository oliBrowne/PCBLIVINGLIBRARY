"""A ball grid whose only gap is the maker's land, which the datasheet does not print: the land comes from the ball size
(IPC-7351B) whatever more pages are read, so no wider read is asked for (STULPI01A, 2026-12-22: a whole first read
listed the optional land_diameter as unresolved, and the part waited for an 18-page second read)."""
from ecadlib import datasheet as D, ds_route as DR

SPEC = {"package_type": "bga", "ball_diameter": {"min": 0.25, "nom": 0.3, "max": 0.35}, "pitch": 0.5,
        "unresolved": ["land_diameter"]}
PAGE = "Electrical characteristics of the device over the recommended operating conditions, supply current and timing. "
DRAWING = PAGE + "Figure 13. TFBGA36 package outline  b 0.25 0.30 0.35  e 0.5  D 3.5 3.6 3.7"


def spec(**kw):
    return dict(SPEC, **kw)


def test_only_the_land_is_blank_and_no_page_prints_one():
    assert DR.ball_land_only(SPEC, [PAGE, DRAWING, PAGE])
    for u in ("land_diameter (not printed)", "land_diameter: no land pattern is printed on the pages sent",
              "land_diameter: no land pattern or recommended land size is printed on the pages sent"):
        assert DR.ball_land_only(spec(unresolved=[u]), [PAGE, DRAWING]), u


def test_a_land_the_datasheet_may_print_is_still_looked_for():
    for t in ("Recommended land pattern", "Table 60. TFBGA36 recommended PCB design rules (0.5 mm pitch)  Dpad 0.280 mm",
              "NSMD pads are recommended", "Solder mask defined pads", "PCB pad diameter 0.27", "Example footprint",
              "Solder pad opening 0.25 mm", "ball land size 0.3", "Suggested board layout", "Mounting pads", "Landing pads"):
        assert not DR.ball_land_only(SPEC, [PAGE, DRAWING, PAGE + t]), t
    assert not DR.ball_land_only(SPEC, [PAGE, DRAWING, "  12 "])          # a page with no text: a picture, maybe a land
    assert not DR.ball_land_only(SPEC, None) and not DR.ball_land_only(SPEC, [])     # nothing to look in


def test_any_other_gap_or_doubt_still_asks():
    assert not DR.ball_land_only(spec(unresolved=["land_diameter", "pitch"]), [PAGE, DRAWING])
    assert not DR.ball_land_only(spec(ball_diameter=None), [PAGE, DRAWING])
    assert not DR.ball_land_only(spec(package_type="qfn"), [PAGE, DRAWING])
    assert not DR.ball_land_only(spec(package_type="pin_header"), [PAGE, DRAWING])
    assert not DR.ball_land_only(spec(unresolved=[]), [PAGE, DRAWING])
    for u in ("land_diameter: blurred", "land_diameter 0.25 or 0.28, not clear", "land_diameter not readable",
              "land_diameter: no page is legible", "land_diameter and ball_diameter not printed"):
        assert not DR.ball_land_only(spec(unresolved=[u]), [PAGE, DRAWING]), u


class _Reader:
    """The two things Reader._judge asks of its reader."""
    _judge = D.Reader._judge

    def __init__(self, texts):
        self.texts = texts

    def _page_texts(self, data, digest):
        return self.texts


def _judged(texts, unresolved=("land_diameter",), data=b"%PDF", **over):
    import json
    dim = lambda n, lo, nom, hi: {"name": n, "label": "", "min": lo, "nom": nom, "max": hi, "unit": "mm", "page": 1,
                                  "figure": "Figure 13"}
    other = {"description": "ball grid", "pin_count": 4, "rows": 2, "cols": 2, "ball_type": "collapsing"}
    pins = [{"num": n, "name": f"IO{n}", "type": "bidir", "side": "left", "page": 1} for n in ("A1", "A2", "B1", "B2")]
    ans = {"package": {"name": "TFBGA-4_1.0x1.0mm_Layout2x2_P0.5mm", "package_type": "bga", "drawing": "",
                       "unresolved": list(unresolved), "other_json": json.dumps(other),
                       "dims": [dim("body_length", "0.9", "1.0", "1.1"), dim("body_width", "0.9", "1.0", "1.1"),
                                dim("ball_diameter", "0.25", "0.30", "0.35"), dim("pitch", "", "0.5", "")]},
           "pins": pins, "pin_table": {"page": 1, "figure": "Table 2", "rows": 4}, "symbol_description": "x", "notes": [],
           "embedded_instructions": []}
    msg = {"content": [{"type": "text", "text": json.dumps(ans)}], "stop_reason": "end_turn", "model": D.MODEL}
    job = {"part": "TESTBGA4", "url": "http://x/y.pdf", "model": D.MODEL, "offset": 0, "data": data, "src_hash": "h"}
    return _Reader(texts)._judge(job, {"message": msg, "model": D.MODEL})


def test_the_route_stops_on_such_a_read_and_the_note_stays():
    kind, why, res = _judged([DRAWING, PAGE])
    assert (kind, why) == ("ok", []), why
    assert res["spec"]["unresolved"] == ["land_diameter"]                 # still said: not released without a person
    assert DR.open_unresolved(res["spec"]) == ["land_diameter"]


def test_the_route_goes_on_when_the_land_may_be_printed():
    assert _judged([DRAWING, PAGE + "Recommended land pattern"])[0] == "incomplete"
    assert _judged([DRAWING, PAGE], ("land_diameter", "pitch"))[0] == "incomplete"
    assert _judged([DRAWING, PAGE], data=None)[0] == "incomplete"         # sent as a link: its text is not known here
