"""Second reads, 2026-12-22: what two agreeing reads compared, and what they only seemed to. A maker's land nobody
compared is not confirmed; a body turned a quarter against its pins by both reads is not confirmed; pads the land
drawing prints without numbers are compared by place, and count only when the numbers are settled too.
Offline, synthetic reads: python3 -m tests.run_all test_cross_1222"""
import copy, json, tempfile

from ecadlib import crosscheck as CC, datasheet as D, librarian as L

r = lambda mn, nom, mx: {"min": mn, "nom": nom, "max": mx}
LED = {"package_type": "chip", "name": "LED_2.0x1.3mm", "pin_count": 2, "polarized": True, "body_length": r(1.9, 2.0, 2.1),
       "body_width": r(1.2, 1.3, 1.4), "terminal_length": r(0.2, 0.3, 0.4), "unresolved": [], "height_max": 0.8,
       "land": {"pad_length": 1.2, "pad_width": 1.2, "pad_center": 1.05}}
LED_PINS = [{"num": "1", "name": "Cathode"}, {"num": "2", "name": "Anode"}]


def table(*pads, **kw):
    return dict({"unit": "mm", "view": "top", "y_axis": "up", "origin": "center",
                 "pads": [dict(zip(("number", "x", "y", "w", "h"), p)) for p in pads]}, **kw)


def two(c=1.05, l=1.2, w=1.2, n=("1", "2")):
    return table((n[0], -c, 0, l, w), (n[1], c, 0, l, w))


def message(pkg_type, count, dims, pins=(), pads=None, rows=None):
    pkg = {"name": "X", "package_type": pkg_type, "pin_count": count, "unresolved": [],
           "dims": [{"name": k, "label": k, "min": "", "nom": str(v), "max": "", "unit": "mm"} for k, v in dims.items()]}
    if pads is not None:
        pkg["pad_table_json"] = json.dumps(pads) if pads else ""
    if rows:
        pkg["pin_rows"] = [{"pins": list(x)} for x in rows]
    return {"content": [{"type": "text", "text": json.dumps({"package": pkg, "pins": [dict(p) for p in pins],
                                                             "embedded_instructions": []})}], "stop_reason": "end_turn"}


def run(spec, pins, answer, via="assistant", **job):
    """crosscheck.run for real; answer(asks_pads) -> the second read's message. -> (record, [asked for pads?])."""
    asked = []

    class Reader:
        cfg, effort, out = D.settings({}), "high", tempfile.mkdtemp()

        def check_message(self, j, cm, headers, body, key, n=None):
            asked.append("pad_table_json" in json.dumps(body["output_config"]))
            return answer(asked[-1]), via
    res = {"spec": copy.deepcopy(spec), "symbol": {"pins": list(pins)}, "sidecar": {}, "needs_review": []}
    j = dict({"data": None, "part": "TESTPART", "fp_needed": True, "url": "https://example.com/t.pdf"}, **job)
    return CC.run(Reader(), j, res, "model"), asked


def confirmed(cc, got=("footprint",)):
    return L.read_confirmed({"cross_check": cc, "needs_review": []}, {}, list(got))


def compare(a, b, pa=(), pb=()):
    return CC.against_read(CC.critical(a), CC.critical(b), list(pa), list(pb))


LED_DIMS = {"body_length": 2.0, "body_width": 1.3, "terminal_length": 0.3}


# ---------------------------------------------------------------- a maker's land nobody compared
def test_a_wrong_led_land_is_not_confirmed_by_a_second_read_that_gives_no_pads():
    bad = dict(copy.deepcopy(LED), land={"pad_length": 1.2, "pad_width": 1.2, "pad_center": 1.5})
    for via in ("assistant", "sync"):
        cc, asked = run(bad, LED_PINS, lambda pads: message("chip", 2, LED_DIMS, LED_PINS), via)
        assert asked == [True]                        # the second read is asked for the land drawing's pads
        assert cc["status"] == "self-checked" and not cc.get("agreeing_reads") and not confirmed(cc), cc
        if via == "sync":
            assert cc["uncompared"] == ["pads"] and "each pad's place and size" in CC.summary_line(cc)


def test_a_wrong_led_land_disagrees_with_the_drawings_pads_and_the_right_one_is_released():
    answer = lambda pads: message("chip", 2, LED_DIMS, LED_PINS, two())
    for land in ({"pad_center": 1.5}, {"pad_length": 0.9}, {"pad_width": 0.8}):
        bad = dict(copy.deepcopy(LED), land=dict(LED["land"], **land))
        cc, _ = run(bad, LED_PINS, answer)
        assert cc["status"] == "disagreed" and cc["checks"][0]["disagreed"][0]["field"] == "pads", (land, cc)
    for via in ("assistant", "sync"):
        cc, _ = run(LED, LED_PINS, answer, via)
        assert confirmed(cc), cc


def test_a_gullwing_land_is_compared_with_its_foot_read_or_not():
    so4 = {"package_type": "gullwing", "name": "SOP-4_4.4x4.1mm_P2.54mm", "pin_count": 4, "pitch": 2.54, "body_length": 4.1,
           "body_width": 4.4, "lead_span": r(6.7, 7.0, 7.3), "terminal_width": r(0.3, 0.4, 0.5), "unresolved": [],
           "land": {"pad_length": 1.5, "pad_width": 0.6, "pad_center": 3.175}}
    assert "pads" in CC.build_fields(so4)
    assert "pads" in CC.build_fields(dict(so4, terminal_length=r(0.4, 0.6, 0.8)))     # (its foot bounds the land too loosely)


# ---------------------------------------------------------------- a body turned a quarter against its pins
LGA = {"package_type": "qfn", "name": "LGA-14", "pin_count": 14, "pitch": 0.5, "body_length": 2.5, "body_width": 3.0,
       "terminal_length": r(0.425, 0.475, 0.525), "terminal_width": r(0.2, 0.25, 0.3), "pins_left_right": 4,
       "pins_top_bottom": 3, "height_max": 0.86, "unresolved": []}
SIDES = [[str(i) for i in x] for x in (range(1, 5), range(5, 8), range(8, 12), range(12, 15))]
LGA_PINS = [{"num": str(i), "name": f"P{i}X"} for i in range(1, 15)]


def test_two_reads_that_turn_the_body_alike_do_not_confirm_it():
    dims = {"pitch": 0.5, "body_length": 2.5, "body_width": 3.0, "terminal_length": 0.475, "terminal_width": 0.25}
    cc, asked = run(LGA, LGA_PINS, lambda pads: message("qfn", 14, dims, LGA_PINS, rows=SIDES))
    assert not cc.get("agreeing_reads") and not confirmed(cc), cc
    cc, _ = run(LGA, LGA_PINS, lambda pads: message("qfn", 14, dims, LGA_PINS, rows=SIDES), "sync")
    assert cc["uncompared"] == ["body_axes"] and not confirmed(cc), cc
    assert "which way round" in CC.summary_line(cc)


def lga_land(lr, tb, turn=False):
    """The land drawing's pads: the left/right pads reach lr across, the bottom/top ones tb."""
    out = []
    for i in range(4):
        out += [(str(i + 1), -lr / 2 + .3, .75 - .5 * i, .6, .3), (str(8 + i), lr / 2 - .3, -.75 + .5 * i, .6, .3)]
    for i in range(3):
        out += [(str(5 + i), -.5 + .5 * i, -tb / 2 + .3, .3, .6), (str(12 + i), .5 - .5 * i, tb / 2 - .3, .3, .6)]
    return table(*[(n, -y, x, h, w) for n, x, y, w, h in out] if turn else out)


def test_the_land_drawings_numbered_pads_say_which_way_round_the_body_lies():
    dims = {"pitch": 0.5, "body_length": 2.5, "body_width": 3.0, "terminal_length": 0.475, "terminal_width": 0.25}
    right = dict(LGA, body_length=3.0, body_width=2.5)
    for turn in (False, True):                        # the drawing's own way up does not matter
        land = lga_land(3.2, 2.7, turn)
        cc, asked = run(LGA, LGA_PINS, lambda pads: message("qfn", 14, dims, LGA_PINS, land, SIDES))
        assert asked == [True] and cc["status"] == "disagreed", cc
        assert [d["field"] for d in cc["checks"][0]["disagreed"]] == ["body_axes"], cc
        cc, _ = run(right, LGA_PINS, lambda pads: message("qfn", 14, dict(dims, body_length=3.0, body_width=2.5), LGA_PINS,
                                                          land, SIDES))
        assert confirmed(cc), cc
    for land in (blank(lga_land(3.2, 2.7)), lga_land(3.0, 3.0), {}):         # no numbers, no difference, no land: open
        cc, _ = run(LGA, LGA_PINS, lambda pads: message("qfn", 14, dims, LGA_PINS, land, SIDES))
        assert cc["status"] != "disagreed" and not confirmed(cc), cc


def test_a_body_that_fits_one_way_only_needs_no_more():
    assert "body_axes" in CC.build_fields(LGA)
    assert "body_axes" not in CC.build_fields(dict(LGA, body_length=3.0))                    # square
    long_ = dict(LGA, pin_count=20, pins_left_right=7, body_width=4.0)      # 7 at 0.5 do not fit a 2.5 mm side
    assert "body_axes" not in CC.build_fields(long_)
    dfn = {"package_type": "qfn", "name": "DFN-6", "pin_count": 6, "pitch": 0.5, "body_length": 2.0, "body_width": 3.0,
           "terminal_length": 0.4, "terminal_width": 0.25, "pins_left_right": 3, "pins_top_bottom": 0}
    assert "body_axes" in CC.build_fields(dfn)                              # both ways are a part (LTC2942-1)


def test_an_oblong_pad_on_a_square_body_that_fits_both_ways_is_open_too():
    dfn = {"package_type": "qfn", "name": "DFN-8", "pin_count": 8, "pitch": 0.5, "body_length": 4.0, "body_width": 4.0,
           "terminal_length": 0.4, "terminal_width": 0.25, "pins_left_right": 4, "pins_top_bottom": 0,
           "exposed_pad": {"length": 1.5, "width": 2.4}}
    assert "body_axes" in CC.build_fields(dfn)
    assert "body_axes" not in CC.build_fields(dict(dfn, body_length=3.0, body_width=3.0))    # 2.4 across does not clear


# ---------------------------------------------------------------- pads the drawing prints without numbers
IND = {"package_type": "custom", "name": "L_3.0x3.0mm", "pin_count": 2, "body_length": 3.0, "body_width": 3.0, "unresolved": [],
       "height_max": 1.2, "pad_table": two(1.075, 1.15, 3.3)}
IND_DIMS = {"body_length": 3.0, "body_width": 3.0}


def test_two_unnumbered_pads_of_a_part_with_no_polarity_agree_by_place():
    ok = lambda pads: message("chip", 2, IND_DIMS, (), two(1.075, 1.15, 3.3, ("", "")))
    cc, _ = run(IND, (), ok, search_description="FIXED IND 10UH 560MA")
    assert confirmed(cc) and not cc["checks"][0].get("tie_breaks"), cc
    for bad in (two(1.275, 1.15, 3.3, ("", "")), two(1.075, 1.35, 3.3, ("", "")), two(1.075, 1.15, 2.9, ("", ""))):
        cc, _ = run(IND, (), lambda pads: message("chip", 2, IND_DIMS, (), bad))
        assert cc["status"] == "disagreed", cc


def test_two_unnumbered_pads_of_a_part_that_may_be_polarized_stay_uncompared():
    ok = lambda pads: message("custom", 2, IND_DIMS, (), two(1.075, 1.15, 3.3, ("", "")))
    named = [{"num": "1", "name": "K"}, {"num": "2", "name": "A"}]
    for kw in ({"search_description": "LED GREEN 0805"}, {"search_description": "CAP TANT 10UF"},
               {"search_description": "BUZZER MAGNETIC 5V"}, {"search_description": "DIODE SCHOTTKY 40V"}):
        cc, _ = run(IND, (), ok, **kw)
        assert "pads" in cc["checks"][0]["not_compared"] and not confirmed(cc), (kw, cc)
    assert not confirmed(run(dict(IND, polarized=True), (), ok)[0])
    assert not confirmed(run(IND, named, ok)[0])                                              # its pins have names
    assert confirmed(run(IND, (), ok, search_description="BUZZER PIEZO 30V SMD")[0])


FOUR = table(("1", -.85, .4, .9, .4), ("2", .85, .4, .9, .4), ("3", -.85, -.4, .9, .4), ("4", .85, -.4, .9, .4))


def blank(t, *nums):
    return dict(t, pads=[dict(p, number="") if not nums or p["number"] in nums else p for p in t["pads"]])


def test_four_unnumbered_pads_confirm_nothing():
    """A land read from the bottom view has the same four rectangles (744231091): only its numbers are mirrored."""
    choke = dict(IND, pin_count=4, pad_table=FOUR, body_length=2.0, body_width=1.2)
    dims = {"body_length": 2.0, "body_width": 1.2}
    for t in ("custom", "chip"):
        cc, _ = run(choke, (), lambda pads: message(t, 4, dims, (), blank(FOUR)))
        assert not confirmed(cc) and "pads" in cc["checks"][0]["not_compared"], cc
    a, b = CC.pad_layout({"pad_table": FOUR}), CC.pad_layout({"pad_table": blank(FOUR, "1", "2")}, blank=True)
    assert CC.pads_by_place(a, b)[0] is None


def test_the_one_unnumbered_pad_left_over_is_that_pad():
    pads = [(str(i), x, y, .2, .675) for i, x, y in ((1, -1, -.44), (2, -.5, -.44), (4, .5, -.44), (5, 1, -.44),
                                                    (6, 1, .44), (7, .5, .44), (9, -.5, .44), (10, -1, .44))]
    tvs = dict(IND, pin_count=10, pitch=0.5, body_length=2.5, body_width=1.0, same_net=[["3", "8"]],
               pad_table=table(*pads, ("3", 0, 0, .4, 1.55), ("8", 0, 0, .4, 1.55)))
    second = dict(tvs, package_type="qfn", pad_table=table(*pads, ("", 0, 0, .4, 1.55)))
    a = CC.critical(tvs)
    ok = compare(tvs, second)
    assert ok["status"] == "agreed" and "pads" in ok["agreed"] and "3+8" in ok["pads_by_place"], ok
    for t in (table(*pads, ("", 0, 0.1, .4, 1.55)), table(*pads, ("", 0, 0, .4, 1.3)), table(*pads)):   # moved, short, gone
        c = compare(tvs, dict(second, pad_table=t))
        assert c["status"] == "disagreed", c
    swapped = [(("2" if n == "1" else "1" if n == "2" else n), *p) for n, *p in pads]
    assert compare(tvs, dict(second, pad_table=table(*swapped, ("", 0, 0, .4, 1.55))))["status"] == "disagreed"
    mirrored = [(n, -x, y, w, h) for n, x, y, w, h in pads]
    assert compare(tvs, dict(second, pad_table=table(*mirrored, ("", 0, 0, .4, 1.55))))["status"] == "disagreed"
    assert a["pad_layout"]


def test_mounting_pads_counted_as_pins():
    sig, mp = [("1", -.5, 1, .3, 1), ("2", .5, 1, .3, 1)], [(-2, -1), (2, -1)]
    con = dict(IND, package_type="connector", pin_count=2, pitch=1.0, body_length=4.0, body_width=3.0,
               pad_table=table(*sig, *[("MP", x, y, 1, 1.5) for x, y in mp]))
    second = dict(con, pin_count=4, pad_table=table(*sig, *[("", x, y, 1, 1.5) for x, y in mp]))
    c = compare(con, second)
    assert c["status"] == "agreed" and any("mounting pads" in n for n in c["notes"]), c
    assert compare(con, dict(second, pin_count=3))["status"] == "disagreed"                  # a pin more, not the pads
    allblank = dict(second, pad_table=blank(second["pad_table"]))
    assert compare(con, allblank)["status"] == "disagreed"                                   # which are the pins? not said


# ---------------------------------------------------------------- words and lengths that build nothing
OSC = {"package_type": "qfn", "name": "OSC-4_3.2x2.5mm", "pin_count": 4, "pitch": 1.65, "body_length": 2.5, "body_width": 3.2,
       "terminal_length": 0.7, "terminal_width": 0.9, "pins_left_right": 2, "pins_top_bottom": 0, "unresolved": [],
       "land": {"pad_length": 1.1, "pad_width": 1.3, "pad_center": 0.825}, "height_max": 1.2}
OSC_PINS = [{"num": str(i + 1), "name": n} for i, n in enumerate(("OE", "GND", "OUT", "VDD"))]


def test_a_type_word_alone_asks_for_the_lands_pads_and_they_decide():
    osc = dict(OSC, pitch=2.1)
    pads = [(n, x, y, 1.1, 1.3) for n, x, y in (("1", -.825, 1.05), ("2", -.825, -1.05), ("3", .825, -1.05), ("4", .825, 1.05))]
    dims = {"body_length": 2.5, "body_width": 3.2}
    rows = [["1", "2"], ["3", "4"]]
    seen = []

    def answer(t):
        def one(asks):
            seen.append(asks)
            return message("custom", 4, dims, OSC_PINS, t if asks else None, rows)
        return one
    cc, asked = run(osc, OSC_PINS, answer(table(*pads)))
    assert asked == [True] and confirmed(cc), cc                             # a maker's land: its pads are asked for at once
    assert any("a word only" in n for n in cc["checks"][0]["notes"]) and not cc["checks"][0].get("tie_breaks")
    swap = [({"1": "2", "2": "1"}.get(n, n), *p) for n, *p in pads]
    mirror = [(n, -x, y, w, h) for n, x, y, w, h in pads]
    for bad in (swap, mirror, [(n, x * 1.1, y, w, h) for n, x, y, w, h in pads]):
        cc, _ = run(osc, OSC_PINS, answer(table(*bad)))
        assert cc["status"] == "disagreed", cc
    for t in (blank(table(*pads)), {}):                                     # no numbers, or no land at all: held as it was
        cc, _ = run(osc, OSC_PINS, answer(t))
        assert cc["status"] in ("disagreed", "self-checked") and not confirmed(cc), cc


def test_a_coils_two_unnumbered_pads_settle_a_type_word():
    """744042100: molded against custom, the same two pads with no numbers printed. A polarized part's stay held."""
    coil = {"package_type": "molded", "name": "L_4.8x4.8mm", "pin_count": 2, "body_length": 4.8, "body_width": 4.8,
            "unresolved": [], "land": {"pad_length": 1.5, "pad_width": 4.0, "pad_center": 1.9}, "height_max": 1.8}
    first = CC.critical(coil)
    second = CC.critical({"package_type": "custom", "name": "L", "pin_count": 2, "body_length": 4.8, "body_width": 4.8,
                       "pad_table": blank(table(("1", -1.9, 0, 1.5, 4.0), ("2", 1.9, 0, 1.5, 4.0)))})
    assert first["land_pads"] and second["land_seen"] and not second["pad_layout"]
    assert CC._same_copper(first, second, ["pads", "pin_count"])
    assert not CC._same_copper(dict(first, polarized=True), second, ["pads", "pin_count"])


def test_a_body_length_without_the_terminals_builds_nothing_once_the_pads_agree():
    ihlp = {"package_type": "molded", "name": "L_6.9x6.5mm", "pin_count": 2, "body_length": 6.86, "body_width": 6.47,
            "land": {"pad_length": 2.4, "pad_width": 3.43, "pad_center": 2.92}, "height_max": 3.0, "unresolved": []}
    second = {"package_type": "molded", "pin_count": 2, "body_length": 6.47, "body_width": 6.47,
              "pad_table": two(2.92, 2.4, 3.43)}
    assert compare(ihlp, second)["status"] == "agreed"
    assert compare(ihlp, dict(second, pad_table=None))["status"] == "disagreed"              # the pads were not given
    assert compare(ihlp, dict(second, body_length=5.5))["status"] == "disagreed"             # another size
    assert compare(ihlp, dict(second, body_length=7.4))["status"] == "disagreed"             # longer than the read's


def test_our_own_turn_of_the_exposed_pad_is_not_applied_to_a_second_read_that_gives_no_terminal():
    # the turn rests on the first read's terminal length alone (tests/test_pin_text_rows_1206, review B)
    dfn = {"package_type": "qfn", "name": "DFN-6", "pin_count": 6, "pitch": 0.95, "body_length": 3.0, "body_width": 3.0,
           "terminal_length": 0.4, "terminal_width": 0.34, "pins_left_right": 3, "pins_top_bottom": 0,
           "exposed_pad": {"length": 2.365, "width": 1.625}}
    second = {k: v for k, v in dfn.items() if not k.startswith("terminal")}
    c = compare(dfn, second)
    assert c["status"] == "disagreed", c
    assert compare(dfn, dfn)["status"] == "agreed"                                                             # it gave one
    assert compare(dfn, dict(second, exposed_pad={"length": 1.625, "width": 2.365}))["status"] == "agreed"   # as built
    assert compare(dfn, dict(second, exposed_pad={"length": 2.365, "width": 1.2}))["status"] == "disagreed"
    # body and pad both the other way round (LTC2942-1): still a difference
    ob = dict(dfn, body_length=3.0, body_width=3.6)
    assert compare(ob, dict(second, body_length=3.6, body_width=3.0,
                            exposed_pad={"length": 1.625, "width": 2.365}))["status"] == "disagreed"


# ---------------------------------------------------------------- a tab with a number of its own
SOT = {"package_type": "gullwing", "name": "SOT-223-3_TabPin2", "pin_count": 4, "pitch": 2.3, "body_length": 6.5, "body_width": 3.5,
       "lead_span": 7.0, "terminal_length": 0.75, "terminal_width": 0.75, "unresolved": [], "height_max": 1.8,
       "pin_positions": [{"number": str(i + 1), "side": "L", "offset": o} for i, o in enumerate((-2.3, 0, 2.3))],
       "tab": {"number": "4", "side": "R", "offset": 0, "width": 3.0},
       "land": {"pad_length": 2.15, "pad_width": 0.95, "pad_center": 2.9, "tab_length": 2.15, "tab_width": 3.25, "tab_center": 2.9}}
REG = [("1", "ADJUST"), ("2", "OUTPUT"), ("3", "INPUT"), ("4", "OUTPUT")]


def test_a_tab_called_tab_names_no_net_and_a_lead_called_tab_still_differs():
    c = compare(SOT, {k: v for k, v in SOT.items() if k != "land"}, REG, REG[:3] + [("4", "TAB")])
    assert not c["disagreed"] and "pin_names" in c["not_compared"], c                         # never "names agree"
    wrong = compare(SOT, SOT, REG, [("1", "ADJUST"), ("2", "TAB"), ("3", "INPUT"), ("4", "OUTPUT")])
    assert any(d["field"] == "pin_names" for d in wrong["disagreed"]), wrong
    other = compare(SOT, SOT, REG, REG[:3] + [("4", "GND")])
    assert any(d["field"] == "pin_names" for d in other["disagreed"]), other


def test_a_name_that_contradicts_the_reads_own_tab_picks_no_table():
    assert CC.other_tab_number(CC.critical(SOT), "SOT-223-3_TabPin2")
    assert not CC.other_tab_number(CC.critical(SOT), "SOT-223")
    two_ = dict(SOT, pin_count=3, tab=dict(SOT["tab"], number="2"))
    assert not CC.other_tab_number(CC.critical(two_), "SOT-223-3_TabPin2")
    pins = [{"num": n, "name": s} for n, s in REG]
    dims = {"pitch": 2.3, "body_length": 6.5, "body_width": 3.5, "lead_span": 7.0}
    ans = lambda pads: message("gullwing", 4, dims, pins, rows=[["1", "2", "3"], ["4"]])
    # the BOM's own package names an independent entry: that one is compared as before
    cc, _ = run(SOT, pins, ans, bom_package="SOT-223-3_TabPin2")
    assert any(c["source"] == "standard table" for c in cc["checks"]), cc
    cc, _ = run(SOT, pins, ans)
    assert not any(c["source"] == "standard table" for c in cc["checks"]), cc


def test_the_review_says_what_was_compared_by_place_and_what_was_not():
    choke = dict(IND, pin_count=4, pad_table=FOUR, body_length=2.0, body_width=1.2)
    dims = {"body_length": 2.0, "body_width": 1.2}
    cc, _ = run(choke, (), lambda pads: message("custom", 4, dims, (), blank(FOUR)))
    assert "which pad is which pin was not compared" in "\n".join(CC.report_md(cc))
    cc, _ = run(IND, (), lambda pads: message("chip", 2, IND_DIMS, (), two(1.075, 1.15, 3.3, ("", ""))))
    text = "\n".join(CC.report_md(cc))
    assert "compared by place" in text and "a word only, every pad agrees" in text, text
