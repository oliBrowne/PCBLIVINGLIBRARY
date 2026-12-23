"""Right parts that could never be released (110 benchmark, 2026-12-21).

1. A read whose own package name picked the standard table entry it fits ("self-checked", DS-13) got no second read in
   auto mode, so no source that could release it was ever asked: it waited for a person whatever anyone did. The
   second read is asked now, and it decides as for any other read.
2. A part that needs only its symbol from the datasheet has no cross-check, and its record did not say that two
   agreeing reads by your assistant may release it (Oliver 2026-12-12): the pinout drawing agreed and it was held.
Plain functions: python3 -m tests.run_all test_release_more_1221"""
import copy
import tempfile
from pathlib import Path

from ecadlib import crosscheck as CC, librarian as L
from tests import test_crosscheck as TC

HOLD = {"datasheet": {"agreeing_reads": "hold"}}


def _soic():
    return TC.TR.on_page(TC.TD.INCH)                  # the read names SOIC-8; the BOM names no package (package=None)


def _soic_check(body=None):
    """A second read of the same SOIC-8 drawing (its printed inches). body: another body width (min, nom, max)."""
    g = _soic()
    p = g["package"]
    dims = {k: dict(p[k]) for k in ("pitch", "body_length", "body_width", "lead_span", "terminal_length", "terminal_width")}
    if body:
        dims["body_width"].update(zip(("min", "nom", "max"), body))
    return TC.check_answer(pins=[{"num": q["num"], "name": q["name"]} for q in g["pins"]], name=p["name"],
                           package_type=p["package_type"], pin_count=p["pin_count"], exposed_pad=None, pin_rows=None, **dims)


def test_a_table_entry_the_read_picked_itself_gets_a_second_read():
    api = TC.API(lambda k, m, b: _soic() if k == "read" else _soic_check())
    with tempfile.TemporaryDirectory() as d:
        cc = TC.read(d, api, package=None)["sidecar"]["cross_check"]
    assert [k for k, _ in api.sent] == ["read", "check"], api.sent
    assert [c["source"] for c in cc["checks"]] == ["standard table", "second read"], cc
    assert cc["checks"][1]["status"] == "agreed" and cc["status"] == "agreed", cc


def test_the_second_read_can_still_hold_it():
    wide = _soic_check(body=(0.205, 0.209, 0.212))
    api = TC.API(lambda k, m, b: _soic() if k == "read" else wide)
    with tempfile.TemporaryDirectory() as d:
        try:
            TC.read(d, api, package=None)
        except CC.Held as e:
            assert e.record["status"] == "disagreed"
        else:
            raise AssertionError("a second read of another body was accepted")


def test_a_failed_second_read_leaves_it_waiting():
    api = TC.API(lambda k, m, b: _soic() if k == "read" else "refusal")
    with tempfile.TemporaryDirectory() as d:
        cc = TC.read(d, api, package=None)["sidecar"]["cross_check"]
    assert cc["status"] == "self-checked", cc
    assert not L.read_confirmed({"cross_check": cc, "needs_review": []}, {}, ["footprint"])


def test_a_second_read_the_api_never_answered_leaves_it_waiting():
    """The API gives no answer to the second read alone: the first read is kept and waits for a person, as before."""
    real = CC.second_read

    def down(*a, **k):
        raise TC.D.APIError("API HTTP 400: Unable to download the file")
    api = TC.API(lambda k, m, b: _soic())
    CC.second_read = down
    try:
        with tempfile.TemporaryDirectory() as d:
            cc = TC.read(d, api, package=None)["sidecar"]["cross_check"]
    finally:
        CC.second_read = real
    assert cc["status"] == "self-checked" and cc["checks"][-1]["status"] == "unchecked", cc
    assert not L.read_confirmed({"cross_check": cc, "needs_review": []}, {}, ["footprint"])


def test_no_second_read_when_the_bom_names_the_package_or_the_table_disagrees():
    for soic, package in ((_soic(), "SOIC-8_3.9x4.9mm_P1.27mm"), (_wide_named_narrow(), None)):
        api = TC.API(lambda k, m, b: copy.deepcopy(soic))
        with tempfile.TemporaryDirectory() as d:
            try:
                TC.read(d, api, package=package)
            except CC.Held:
                pass
        assert {k for k, _ in api.sent} == {"read"}, (package, api.sent)


def _wide_named_narrow():
    """A 5.3 mm body the read calls SOIC-8 (the table's 3.9 mm one): the table already holds it."""
    w = _soic()
    w["package"]["body_width"] = TC.TD.dim("E1", 0.205, 0.209, 0.212, "in", 1, "D0008A")
    w["package"]["lead_span"] = TC.TD.dim("E", 0.300, 0.307, 0.315, "in", 1, "D0008A")
    return w


def _own_land(center):
    """The SOIC-8 read with the maker's land: pads 1.55 x 0.6, centres 2.7 mm from the middle as printed."""
    g = _soic()
    g["package"]["land"] = {"pad_length": 1.55, "pad_width": 0.6, "pad_center": center}
    return TC.TD.D.to_wire(g) if hasattr(TC.TD.D, "to_wire") else g


def _land_copy(center=2.7, number=""):
    """The second read's copy of that land drawing, pad by pad (y up)."""
    import json
    y = [1.905, 0.635, -0.635, -1.905]
    pads = [{"number": number, "x": -center, "y": v, "w": 1.55, "h": 0.6} for v in y] + \
        [{"number": number, "x": center, "y": v, "w": 1.55, "h": 0.6} for v in reversed(y)]
    c = _soic_check()
    c["package"]["pad_table_json"] = json.dumps({"unit": "mm", "view": "top", "y_axis": "up", "origin": "center", "pads": pads})
    return c


def _land_read(center, second, package="SOIC-8_3.9x4.9mm_P1.27mm", standard=True):
    """standard=False: as for a package no checked standard land can be built for."""
    keep, CC.standard_possible = CC.standard_possible, CC.standard_possible if standard else lambda *a, **k: False
    try:
        return _land_read_as(center, second, package)
    finally:
        CC.standard_possible = keep


def _land_read_as(center, second, package):
    api = TC.API(lambda k, m, b: _own_land(center) if k == "read" else second)
    with tempfile.TemporaryDirectory() as d:
        try:
            cc = TC.read(d, api, package=package)["sidecar"]["cross_check"]
        except CC.Held as e:
            cc = e.record
    return CC.built_from_read(cc), [k for k, _ in api.sent]


def test_a_maker_land_is_released_only_when_a_second_read_copies_the_same_land():
    """Audit 2026-12-21 (DS1): the land sizes the pads and nothing compared it, so a pad centre read at twice its
    value (the printed centre-to-centre distance) was released on an agreement about the body."""
    cc, sent = _land_read(2.7, _land_copy(), standard=False)
    assert sent == ["read", "check"] and cc["status"] == "agreed", cc
    cc, sent = _land_read(2.95, _land_copy(), standard=False)
    assert sent == ["read", "check"] and cc["status"] == "disagreed", cc
    # a package KiCad's own checked land can be built for: that land replaces the read's, so no second read is paid for,
    # and the record says that the read's own pads were compared with nothing (built_from_read releases none of them)
    cc, sent = _land_read(2.95, _land_copy(), "SOIC-8_3.9x4.9mm_P1.27mm")
    assert sent == ["read"] and "pads" in cc["uncompared"] and CC.built_from_read(cc)["status"] == "self-checked", cc


def test_a_maker_land_the_second_read_does_not_give_waits():
    for second in (_soic_check(), "refusal"):
        cc, sent = _land_read(2.7, second, standard=False)
        assert sent == ["read", "check"] and cc["status"] == "self-checked" and "pads" in cc.get("uncompared", ["pads"]), cc


class _Reader:
    def __init__(self, cfg=None, assistant=Path("a")):
        self.cfg, self.assistant = dict(cfg or {}), assistant


def _symbol_only(cfg=None, assistant=Path("a")):
    job = {"part": "P", "fp_needed": False}
    res = {"spec": {}, "sidecar": {}, "symbol": {"pins": [{"num": "1", "name": "A"}, {"num": "2", "name": "K"}]}}
    return CC.run(_Reader(cfg, assistant), job, res, "m")


def test_a_symbol_only_read_says_whether_two_agreeing_reads_release():
    import ecadlib.pin_text as PT
    old, PT.check_pdf = PT.check_pdf, lambda *a, **k: {"status": "unchecked"}
    ok = {"status": "agreed", "why": "pins agree with the drawing", "pages": [1], "via": "assistant"}
    res = {"needs_review": [], "symbol": {"pins": [{"num": "1", "name": "A"}]}, "spec": {}}
    try:
        cc = _symbol_only()
        assert cc["status"] == "skipped" and cc["reads_release"] is True, cc
        why = L.read_confirmed(dict(res, cross_check=cc), {}, ["symbol"], drawn=lambda: dict(ok))
        assert why and L.AGREEING in why, why                                       # released, flagged
        for bad in ("disagreed", "unchecked", "waiting"):                           # a drawing that does not agree holds
            assert not L.read_confirmed(dict(res, cross_check=cc), {}, ["symbol"], drawn=lambda: dict(ok, status=bad))
        held = _symbol_only(HOLD["datasheet"])                                      # and so does your "hold"
        assert held["reads_release"] is False, held
        assert not L.read_confirmed(dict(res, cross_check=held), {}, ["symbol"], drawn=lambda: dict(ok))
    finally:
        PT.check_pdf = old


def test_a_read_through_the_api_is_not_called_your_assistants():
    assert "reads_release" not in _symbol_only(assistant=None)


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
