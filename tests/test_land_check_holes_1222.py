"""Holes two reviews found in the second read's check of a maker's land (2026-12-22): a DPAK's tab left out as if it were
a thermal pad, a thermal pad only the second read sized, printed pad numbers never compared, quarter turns the body does
not bear out, a failed second read never asked again, and two reads that agree on a package the BOM does not name.
Plain functions: python3 -m tests.run_all test_land_check_holes_1222"""
import copy
import json
import tempfile

from ecadlib import crosscheck as CC, footprint_gen as FG, librarian as L
from tests import test_crosscheck as TC, test_datasheet_batch as TB, test_release_more_1221 as T

R = lambda a, b: {"min": a, "max": b}
DPAK = {"name": "TO-252-2", "package_type": "gullwing", "pin_count": 3, "pitch": 4.78, "body_length": R(6.35, 6.73),
        "body_width": R(5.97, 6.22), "lead_span": R(9.4, 10.41), "terminal_length": R(1.4, 1.78), "terminal_width": R(0.64, 0.89),
        "pin_positions": [{"number": "1", "side": "L", "offset": -2.39}, {"number": "2", "side": "L", "offset": 2.39}],
        "tab": {"number": "3", "side": "R", "offset": 0, "width": R(5.004, 5.6), "length": R(5.21, 5.5)},
        "land": {"pad_length": 2.4, "pad_width": 1.3, "pad_center": 5.0, "tab_length": 6.5, "tab_width": 6.2, "tab_center": 2.95}}
QFN = {"name": "VQFN-16", "package_type": "qfn", "pin_count": 16, "pitch": .5, "body_length": R(2.9, 3.1), "body_width": R(2.9, 3.1),
       "terminal_length": R(.3, .5), "terminal_width": R(.18, .3), "height_max": 1.0, "exposed_pad": {"length": 1.68, "width": 1.68},
       "pins_left_right": 4, "pins_top_bottom": 4,
       "land": {"pad_length": .6, "pad_width": .25, "pad_center": 1.45, "pad_center_y": 1.45}}
SOIC = {"name": "SOIC-8", "package_type": "gullwing", "pin_count": 8, "pitch": 1.27, "body_length": R(4.8, 5.0), "body_width": R(3.8, 4.0),
        "lead_span": R(5.8, 6.2), "terminal_length": R(.4, 1.27), "terminal_width": R(.31, .51), "height_max": 1.75,
        "land": {"pad_length": 1.55, "pad_width": .6, "pad_center": 2.7}}


def _with(spec, **land):
    s = copy.deepcopy(spec)
    s["land"].update(land)
    return s


def _pads(spec, numbered=True, turn=0):
    """The land as a careful second read copies it (y up), drawn `turn` quarter turns round."""
    out = []
    for n, x, y, w, h in CC.built_layout(FG.build(spec)[0]):
        for _ in range(turn):
            x, y, w, h = -y, x, h, w
        out.append({"number": n if numbered else "", "x": x, "y": -y, "w": w, "h": h})
    return out


def _judge(first, second, pads):
    """agreed (the land may be released on it) | waits (left uncompared) | disagreed"""
    f = dict(CC.critical(first), land_pads=CC.land_pads(first))
    s = CC.critical(dict(second, pad_table={"unit": "mm", "view": "top", "y_axis": "up", "origin": "center", "pads": pads}))
    c = dict(CC.compare(f, s, "read"), source="second read")
    return "waits" if c["status"] == "agreed" and CC.uncompared(f, [c]) else c["status"]


def test_a_right_land_agrees_numbered_or_not_and_drawn_either_way():
    for spec in (DPAK, SOIC, QFN):
        for numbered in (True, False):
            assert _judge(spec, spec, _pads(spec, numbered)) == "agreed", (spec["name"], numbered)
    for spec in (DPAK, SOIC):                         # a leaded part's drawing often prints its rows top and bottom
        assert _judge(spec, spec, _pads(spec, False, 1)) == _judge(spec, spec, _pads(spec, True, 3)) == "agreed"


def test_a_tab_is_compared_with_its_place_beside_the_leads():
    for kw in ({"tab_length": 6.2, "tab_width": 6.5}, {"tab_center": 1.95}, {"tab_length": 6.9, "tab_width": 6.6},
               {"pad_center": 6.0}, {"tab_width": 4.7}):
        for turn in (0, 1):
            assert _judge(_with(DPAK, **kw), DPAK, _pads(DPAK, False, turn)) == "disagreed", kw


def test_a_tabs_own_printed_number_is_no_contradiction():
    for tab, want in (("4", "agreed"), ("TAB", "agreed"), ("", "agreed"), ("1", "disagreed")):
        pads = [dict(p, number=tab if p["number"] == "3" else p["number"]) for p in _pads(DPAK)]
        assert _judge(DPAK, DPAK, pads) == want, tab


def test_a_thermal_pad_is_compared_with_the_one_built():
    assert len(CC.land_pads(QFN)) == 17
    pads = _pads(QFN)
    for size in ((2.2, 1.0), (1.58, 1.58), (1.78, 1.78)):          # PCA9557BS: 2.1 x 2.1 built, 2.0 x 2.0 printed
        assert _judge(QFN, QFN, pads[:-1] + [dict(pads[-1], w=size[0], h=size[1])]) == "waits", size
    assert _judge(QFN, QFN, pads[:-1]) == "agreed"                 # a copy with none: its size is the package's, compared
    own = _with(QFN, ep_across=1.68, ep_along=1.68)                # the read's land sizes it: the copy must have it
    assert _judge(own, own, pads) == "agreed"
    assert _judge(own, own, pads[:-1]) == "disagreed"
    # another size alone: metal against a solder mask opening, or one read wrong. Built as read, and a person looks
    assert _judge(own, own, pads[:-1] + [dict(pads[-1], w=1.8, h=1.8)]) == "waits"
    plain = {k: v for k, v in QFN.items() if k != "exposed_pad"}   # a thermal pad the read has nowhere
    assert _judge(plain, plain, pads) == "disagreed"


def test_an_open_thermal_pad_is_said_in_the_summary():
    f = dict(CC.critical(QFN), land_pads=CC.land_pads(QFN))
    pads = _pads(QFN)
    s = CC.critical(dict(QFN, pad_table={"unit": "mm", "view": "top", "y_axis": "up", "origin": "center",
                                         "pads": pads[:-1] + [dict(pads[-1], w=2.0, h=2.0)]}))
    c = dict(CC.compare(f, s, "read"), source="second read", against="second read (m)")
    line = CC.summary_line({"status": "self-checked", "checks": [c], "uncompared": CC.uncompared(f, [c])})
    assert "1.68x1.68" in line and "2x2" in line, line


def test_printed_numbers_that_contradict_the_build_disagree():
    odd = sorted(_pads(SOIC), key=lambda p: (-p["y"], p["x"]))     # odd pins left, even right
    assert _judge(SOIC, SOIC, [dict(p, number=str(i + 1)) for i, p in enumerate(odd)]) == "disagreed"
    mirrored = [dict(p, x=-p["x"]) for p in _pads(SOIC)]
    assert _judge(SOIC, SOIC, mirrored) == "disagreed"
    one = [dict(p, number="1" if p["number"] == "2" else "") for p in _pads(SOIC)]
    assert _judge(SOIC, SOIC, one) == "disagreed"                  # a single printed number says it too
    assert _judge(SOIC, SOIC, [dict(p, number=f"Pin 0{p['number']}") for p in _pads(SOIC)]) == "agreed"
    assert _judge(SOIC, SOIC, [dict(p, number="9" if p["number"] == "8" else p["number"]) for p in _pads(SOIC)]) == "disagreed"


def test_a_quarter_turn_needs_the_body_to_bear_it_out():
    good = dict(_with(QFN, pad_length=.8, pad_center=1.4, pad_center_y=1.55), body_width=R(3.2, 3.4), terminal_length=R(.4, .6))
    good.pop("exposed_pad")
    bad = _with(good, pad_center=1.55, pad_center_y=1.4)
    for numbered in (True, False):
        assert _judge(good, good, _pads(good, numbered)) == "agreed"
        for turn in range(4):
            assert _judge(bad, good, _pads(good, numbered, turn)) != "agreed", (numbered, turn)
    square = _with(good, pad_length=.8)                            # a square body takes a turn only when the numbers say so
    square["body_width"] = square["body_length"]
    assert _judge(square, square, _pads(square, True, 1)) == "agreed"
    assert _judge(square, square, _pads(square, False, 1)) == "waits"


def test_a_land_that_sizes_only_a_tab_or_another_thermal_pad_waits():
    """From claude/unvl2: a land with no lead pads still sizes copper no second read is asked for."""
    q = {"package_type": "qfn", "pin_count": 8, "pitch": 0.65, "exposed_pad": {"length": {"nom": 1.5}, "width": {"nom": 1.8}}}
    same, other = dict(q, land={"ep_across": 1.5, "ep_along": 1.8}), dict(q, land={"ep_across": 1.8, "ep_along": 2.16})
    assert "land" not in CC.build_fields(q) and "land" not in CC.build_fields(same)
    assert "land" in CC.build_fields(other) and "land" in CC.build_fields(dict(q, land={"tab_length": 2.0}))
    assert "land" not in CC.build_fields(dict(other, land=dict(other["land"], pad_length=0.6, pad_width=0.3, pad_center=1.4)))


# ---------------------------------------------------------------- the package both reads took
def _soic(package, first=None, second=None):
    api = TC.API(lambda k, m, b: (first or T._soic()) if k == "read" else (second or T._soic_check()))
    with tempfile.TemporaryDirectory() as d:
        cc = TC.read(d, api, package=package)["sidecar"]["cross_check"]
    return L.read_confirmed({"cross_check": CC.built_from_read(cc), "needs_review": []}, {}, ["footprint"]), cc, \
        [k for k, _ in api.sent]


def test_two_reads_of_another_package_than_the_boms_release_nothing():
    why, cc, sent = _soic("DGK")                                   # TI's MSOP-8 code; both reads took the SOIC-8
    assert not why and cc["status"] == "self-checked" and sent == ["read"], (cc, sent)     # no second read is paid for
    why, cc, _ = _soic("XQ7", T._own_land(2.7), T._land_copy())    # words that name nothing known: held, as on main
    assert not why and "XQ7" in CC.summary_line(cc), cc
    for package in (None, "TESTPART"):                             # no word, or the part's own name in its place
        why, cc, sent = _soic(package)
        assert why and sent == ["read", "check"], (package, cc)


def test_which_words_name_another_package():
    soic, sot = {"name": "SOIC-8_3.9x4.9mm_P1.27mm", "pin_count": 8}, {"name": "SOT-223-3_TabPin2", "pin_count": 3}
    ti = {"maker": "Texas Instruments"}
    for spec, job, other in ((soic, {"package": "DGK"}, True), (soic, {"package": "D"}, False), (soic, {"package": "MSOP-8"}, True),
                             (soic, {"search_case": '8-SOIC (0.154", 3.90mm Width)'}, False), (soic, {"package": "SO-8"}, False),
                             (soic, {"search_case": '8-TSSOP, 8-MSOP (0.118", 3.00mm Width)'}, True),
                             (soic, {"search_case": '8-TSSOP, 8-MSOP (0.118", 3.00mm Width)', "search_several": True}, False),
                             (soic, dict(ti, part="LM358DGKR"), True), (soic, dict(ti, part="LM358DR"), False),
                             (sot, {"package": "SOT-223-3"}, False), (sot, {"package": "TO-252-2"}, True),
                             ({"name": "SOT-23", "pin_count": 3}, {"search_case": "TO-236-3, SC-59, SOT-23-3"}, False),
                             ({"name": "SOT-23-6", "pin_count": 6}, dict(ti, part="TPS562201DDCR"), False)):
        for own in (False, True):
            assert bool(CC.package_doubt(job, spec, own)) == other, (spec["name"], job, own)
    assert CC.package_doubt({"package": "8x8"}, soic, True) and not CC.package_doubt({"package": "8x8"}, soic)


# ---------------------------------------------------------------- a second read the API never answered
class _Down(TC.API):
    down = True

    def post(self, url, headers=None, json=None, timeout=None):
        if self.down and url.endswith("/v1/messages") and json["system"][0]["text"].startswith("You check the package"):
            self.sent.append(("down", ""))
            return TB.R(400, {"type": "error", "error": {"type": "invalid_request_error", "message": "Unable to download the file"}})
        return super().post(url, headers, json, timeout)


def _run(d, api, **kw):
    n = len(api.sent)
    items = TB.run2(d, api, reader_kw={"batch": False}, **kw)[0]
    return items["DSPART1"], [k for k, _ in api.sent[n:]]


def test_a_second_read_that_never_came_back_is_asked_again():
    api = _Down(lambda k, m, b: T._soic() if k == "read" else T._soic_check())
    with tempfile.TemporaryDirectory() as d:
        it, _ = _run(d, api)
        assert it["cross_check"]["status"] == "self-checked" and it["footprint"].get("ref"), it["cross_check"]
        api.down = False
        it, sent = _run(d, api)
        assert set(sent) == {"check"} and it["cross_check"]["status"] == "agreed", (sent, it["cross_check"])
        assert _run(d, api)[1] == [], "an answer that was given is kept"


def test_it_is_asked_in_so_many_runs_only():
    api = _Down(lambda k, m, b: T._soic() if k == "read" else T._soic_check())
    with tempfile.TemporaryDirectory() as d:
        asked = [bool(_run(d, api)[1]) for _ in range(L.SECOND_READ_RUNS + 2)]
        assert asked == [True] * L.SECOND_READ_RUNS + [False] * 2, asked
        assert _run(d, api, refresh=[])[1], "--refresh still asks"


def test_a_refusal_is_an_answer_and_is_not_asked_again():
    api = TC.API(lambda k, m, b: T._soic() if k == "read" else "refusal")
    with tempfile.TemporaryDirectory() as d:
        _run(d, api)
        assert _run(d, api)[1] == []


def test_no_run_without_a_key_or_offline_asks():
    st, old = {"P": {"second_read": {"no_answer": 1}}}, {"P": {"status": "held"}}

    class Rd:
        key, offline, estimate_only = "k", False, False
    assert L.second_read_owed(st, old, Rd()) == {"P"}
    for k, v in (("key", None), ("offline", True), ("estimate_only", True)):
        rd = Rd()
        setattr(rd, k, v)
        assert not L.second_read_owed(st, old, rd), k
    assert not L.second_read_owed(st, {"P": {"status": "ready"}}, Rd()) and not L.second_read_owed(st, old, None)


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
