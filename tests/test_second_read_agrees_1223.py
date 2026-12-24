"""What a second read's agreement proves and what it does not (2026-12-23). Two reads that take the pad numbers from the
one numbered view, the underside, agree on a mirrored land (744232601); and a difference that builds nothing (an
outline over the terminals, a pad called "3,8", a thermal pad's letters) is no disagreement about the part.
Offline, synthetic reads: python3 -m tests.run_all test_second_read_agrees_1223"""
import copy

from ecadlib import crosscheck as CC, librarian as L
from tests.fixtures_lite import lite
from tests.test_cross_1222 import confirmed, message, run, table

r = lambda mn, nom, mx: {"min": mn, "nom": nom, "max": mx}
num = lambda t, **new: dict(t, pads=[dict(p, number=new.get("n" + p["number"], p["number"])) for p in t["pads"]])
fields = lambda c: sorted(d["field"] for d in c["disagreed"])


def judge(spec, pins, msg, **more):
    """against_read() of a first read with a second read's own message, as second_read judges it."""
    second, got, _ = CC.parse(msg)
    return CC.against_read(dict(CC.critical(spec), **more), second, list(pins), got)


# ---------------------------------------------------------------- which side the numbers were seen from
CHOKE = {"package_type": "custom", "name": "CMC", "pin_count": 4, "body_length": 3.2, "body_width": 1.6, "unresolved": [], "height_max": 1.9,
         "pad_table": table(("4", -1.35, .5, 1.1, .6), ("3", 1.35, .5, 1.1, .6), ("1", -1.35, -.5, 1.1, .6), ("2", 1.35, -.5, 1.1, .6))}
CHOKE_DIMS = {"body_length": 3.2, "body_width": 1.6}
PLAIN = [{"num": n, "name": ""} for n in "1234"]


def test_two_reads_with_the_same_numbers_do_not_say_from_which_side_they_saw_them():
    same = lambda asks: message("custom", 4, CHOKE_DIMS, PLAIN, CHOKE["pad_table"])
    for via in ("assistant", "sync"):
        cc, _ = run(CHOKE, PLAIN, same, via)
        assert cc["status"] == "self-checked" and cc["numbers_left"] and not cc.get("agreeing_reads") and not confirmed(cc), cc
        assert "pads" in cc["checks"][0]["agreed"]                          # the copper did agree
    assert "view from below" in CC.summary_line(cc) and "view from below" in L.pads_unproven(cc)[0][1]
    moved = dict(CHOKE["pad_table"], pads=[dict(p, x=p["x"] * 1.1) for p in CHOKE["pad_table"]["pads"]])
    cc, _ = run(CHOKE, PLAIN, lambda asks: message("custom", 4, CHOKE_DIMS, PLAIN, moved))
    assert cc["status"] == "disagreed" and not cc.get("numbers_left"), cc


def test_only_a_land_whose_mirror_image_is_another_land_is_asked_that():
    lay = lambda *p: CC.pad_layout({"pad_table": table(*p)})
    four = CC.pad_layout(CHOKE)
    assert CC.mirror_matters(four) and CC.mirror_matters(None)
    assert not CC.mirror_matters(lay(("1", -1, 0, 1, 1), ("2", 1, 0, 1, 1)))
    assert not CC.mirror_matters(lay(("1", -1, 0, 1, 1), ("2", 1, 0, 1, 2)))                    # unlike pads, the same part
    assert not CC.mirror_matters([({"4": "1", "3": "1", "1": "2"}.get(n, n), *p) for n, *p in four])      # a switch's 1 1 2 2
    assert CC.mirror_matters(lay(("1", -1, 1, 1, 1), ("2", 1, 1, 1, 1), ("MP", -2, -1, 1, 1), ("MP", 2, -1, 1, 1)))     # a connector
    assert CC.mirror_matters(lay(("1", -1, 1, 1, 1), ("2", 0, 1, 1, 1), ("3", 1, 1, 1, 1), ("4", 0, -1, 3, 1)))   # leads and a tab


@lite
def test_a_look_that_copies_the_printed_numbers_settles_it(monkeypatch):
    from ecadlib import drawing_check as DC
    from tests import test_drawing_check_1222 as T
    pads = T.soic()
    spec = {"package_type": "custom", "pin_count": 8, "pad_table": table(*[(str(i + 1), *p["c"], *p["s"]) for i, p in enumerate(pads)])}
    said = {}
    verdict = lambda numbers, status="maker": monkeypatch.setattr(DC, "verdict", lambda *a, **k: dict(
        {"status": status, "why": [], "page": 1, "land": "agrees" if status == "maker" else None, "leads": None, "own": True,
         "turned": False, "pads": 8, "pegs": 0}, numbers=numbers, **said))
    look = lambda **cc: T.land_drawn(monkeypatch, [T.SOIC_LAND], spec=spec, **cc)
    left = {"numbers_left": True, "uncompared": ["pad_numbers"]}
    verdict("match")
    assert look(**left) == ("agreed", 1) and "uncompared" not in T.land_drawn.record
    assert look() == ("self-checked", 0)                                     # no second read gave the numbers: as before
    verdict("match", "leads")
    assert look(**left) == ("agreed", 1)
    for numbers in ("open", "differs"):
        for status in ("maker", "leads"):
            verdict(numbers, status)
            assert look(**left) == ("self-checked", 1), (numbers, status)
    said["own"] = False                                                       # a drawing that may be another package's
    verdict("match", "leads")
    assert look(**left) == ("self-checked", 1)


def test_a_second_model_does_not_settle_the_side_either_when_no_look_follows():
    asked = []

    class Run(L.Run):
        def __init__(self, check):
            self.rules, self.reader = {"datasheet": {"pad_drawing_check": check}}, self
            self.cfg = {"second_model": "m", "second_release": "release"}

        def second_opinion(self, *a):
            asked.append(1)
    for check, spec, n in (("off", CHOKE, 0), ("auto", CHOKE, 1), ("off", XPE, 2)):
        Run(check).second_model_agrees({"tried": []}, {"needs_review": [], "spec": spec}, {"part": "P"}, ["footprint"])
        assert len(asked) == n, (check, spec["name"])


# ---------------------------------------------------------------- one pad for two pins
def test_a_pad_numbered_3_8_is_the_pad_of_both_pins():
    pads = [(str(i), x, y, .2, .675) for i, x, y in ((1, -1, -.44), (2, -.5, -.44), (4, .5, -.44), (5, 1, -.44),
                                                    (6, 1, .44), (7, .5, .44), (9, -.5, .44), (10, -1, .44))]
    tvs = {"package_type": "custom", "name": "SLP2510P8", "pin_count": 10, "pitch": .5, "body_length": 2.5, "body_width": 1.0, "unresolved": [],
           "pad_table": table(*pads, ("3", 0, 0, .4, 1.55), ("8", 0, 0, .4, 1.55))}
    pins = [(str(i), "GND" if i in (3, 8) else f"L{i}") for i in range(1, 11)]
    dims = {"pitch": .5, "body_length": 2.5, "body_width": 1.0}
    said = lambda n, names=pins: judge(tvs, pins, message("qfn", 10, dims, [{"num": a, "name": b} for a, b in names],
                                                          table(*pads, (n, 0, 0, .4, 1.55))))
    for n in ("3,8", "3/8", "8 & 3"):
        c = said(n)
        assert c["status"] == "agreed" and "pads" in c["agreed"], c
    for n in ("3-8", "3,9", "3,11", "3,3", "3"):                              # a range, a pin of its own, no pin, one pin
        assert said(n)["status"] == "disagreed", n
    assert said("3,8", [(a, "NC" if a == "8" else b) for a, b in pins])["status"] == "disagreed"        # two nets are not one pad


# ---------------------------------------------------------------- pads and a body printed as a maximum
def test_a_body_given_only_as_a_maximum_does_not_drop_the_pads():
    t = table(("1", 5.15, 0, 6.3, 2.5), ("2", -5.15, 0, 6.3, 2.5), ("MP", 0, 4.9, 5, 4.2), ("MP", 0, -4.9, 5, 4.2))
    can = {"package_type": "custom", "pin_count": 2, "body_length": {"max": 12.9}, "body_width": {"max": 12.9}, "pad_table": t}
    assert CC.critical(can)["pad_layout"]
    c = CC.against_read(CC.critical(can), CC.critical(num(can["pad_table"], n1="", n2="", nMP="") and dict(
        can, pin_count=4, pad_table=num(t, n1="", n2="", nMP=""))), [("1", "+"), ("2", "-")], [])
    assert c["pads_unnumbered"] and c["status"] == "disagreed", c             # which pair is the pins' and which the dummies'? not said


# ---------------------------------------------------------------- half a turn swaps the two pins
XPE = {"package_type": "custom", "name": "LED", "pin_count": 2, "polarized": True, "body_length": 3.45, "body_width": 3.45, "unresolved": [],
       "pad_table": table(("1", -1.4, 0, .5, 3.3), ("2", 1.4, 0, .5, 3.3), ("3", 0, 0, 1.3, 3.3))}
XPE_PINS = [("1", "K"), ("2", "A"), ("3", "EP")]


def test_unprinted_numbers_that_half_a_turn_swaps_change_nothing():
    dims = {"body_length": 3.45, "body_width": 3.45}
    named = [("", "Cathode"), ("", "Anode"), ("3", "Center pad (electrically isolated)")]

    def said(spec=XPE, names=named, t=None, first=XPE_PINS):
        bare = t or num(spec["pad_table"], n1="", n2="", n3="", nMP="")
        c = judge(spec, first, message("custom", 2, dims, [{"num": a, "name": b} for a, b in names], bare))
        return c["status"] == "agreed" and "pads" in c["agreed"]
    assert said() and said(names=named[:2][::-1] + named[2:])
    assert not said(names=[]) and not said(names=named[:1] + named[2:])      # no pins given, or one of them
    assert not said(names=[("", "A"), ("", "A2"), named[2]])
    assert not said(names=[("1", "Anode"), ("2", "Cathode"), named[2]])      # printed numbers, and other ones
    assert not said(names=named[:2] + [("3", "Cathode")]) and not said(first=XPE_PINS[:2] + [("3", "K")])     # a middle pad with a net
    for mine in ("EP", "Thermal pad", "Center pad", "CENTER PAD, NC", "Exposed pad (not connected)", "Heat sink"):
        assert said(first=XPE_PINS[:2] + [("3", mine)]), mine
        for other in ("CENTER PAD (CATHODE)", "Centre pad (anode)", "CENTER PAD, GND", "CENTER PAD connect to pin 1", "THERMAL PAD tied to K", "Center pad 2"):
            assert not said(first=XPE_PINS[:2] + [("3", mine)], names=named[:2] + [("3", other)]), (mine, other)
            assert not said(first=XPE_PINS[:2] + [("3", other)], names=named[:2] + [("3", mine)]), (mine, other)
    for a, b in (("CATHODE", "ANODE"), ("K", "A"), ("NC", "GND")):
        assert not said(first=XPE_PINS[:2] + [("3", f"CENTER PAD ({a})")], names=named[:2] + [("3", f"CENTER PAD ({b})")]), (a, b)
        assert not CC.names_agree(f"CENTER PAD ({a})", f"CENTER PAD ({b})") and not CC.names_agree(f"EP, {b}", f"EP, {a}")
    for a, b in (("EP", "EP (GND)"), ("EP (GND)", "EP (VSS)"), ("GND (EP)", "GND"), ("TAB (K)", "TAB (CATHODE)"), ("GND", "PowerPAD")):
        assert CC.names_agree(a, b) and CC.names_agree(b, a), (a, b)
    at = lambda *p: dict(XPE, pad_table=table(*p))
    assert not said(at(("1", -1.4, 0, .5, 3.3), ("2", 1.4, 0, .8, 3.3), ("3", 0, 0, 1.3, 3.3)))        # a larger cathode
    assert not said(at(("1", -1.4, 0, .5, 3.3), ("2", 1.4, 0, .5, 3.3), ("3", 0, 0, .5, 3.3)))         # three pads alike
    assert not said(at(("1", -1.4, 0, .5, 3.3), ("2", 1.4, 0, .5, 3.3), ("3", .15, 0, 1.3, 3.3)))      # off the middle
    assert not said(dict(XPE, pad_table=dict(XPE["pad_table"], body={"x1": -1.7, "y1": -1.7, "x2": 2.7, "y2": 1.7})))  # a housing with an end
    dummy = [("1", -5, 0, 6, 2), ("2", 5, 0, 6, 2), ("MP", 0, 5, 5, 4), ("MP", 0, -5, 5, 4)]
    assert not said(at(*dummy), names=named[:2], first=XPE_PINS[:2])


# ---------------------------------------------------------------- one outline size, every pad alike
CAN = {"package_type": "molded", "name": "CP", "pin_count": 2, "polarized": True, "body_length": {"nom": 12.0, "max": 12.0}, "body_width": 10.3,
       "terminal_length": 3.5, "terminal_width": .9, "unresolved": [], "height_max": 10.5, "land": {"pad_length": 4.1, "pad_width": 2.0, "pad_center": 4.35}}
CAN_PINS = [("1", "+"), ("2", "-")]
UP = table(("-", 0, 4.35, 2, 4.1), ("+", 0, -4.35, 2, 4.1))


def can(t=UP, length=10.3, width=10.3, names=(("+", "+"), ("-", "-")), spec=CAN, first=CAN_PINS):
    return judge(spec, first, message("custom", 2, {"body_length": length, "body_width": width}, [{"num": a, "name": b} for a, b in names], t))


def test_a_can_measured_over_its_leads_or_over_its_base():
    """The outline drawn at 12 mm where the maker's base is 10.3 mm is a wrong one, though every pad agrees: held."""
    assert can(length=12.2)["status"] == "agreed"                             # (within the body's own tolerance)
    c = can()
    assert c["status"] == "disagreed" and fields(c) == ["body_length"] and {"pads", "pins", "pin_names"} <= set(c["agreed"]), c
    assert can(length=9.0)["status"] == "disagreed"                           # a fourth less: another size of can
    assert can(length=10.0)["status"] == "disagreed"                          # not the square base: _body_ends' own case
    assert can(length=13.0)["status"] == "disagreed"                          # the outline built is the shorter one
    assert can(width=8.0)["status"] == "disagreed"                            # both sizes differ
    assert can(dict(UP, pads=[dict(p, y=p["y"] * 1.05) for p in UP["pads"]]))["status"] == "disagreed"        # the pads differ
    assert can(spec=dict(CAN, body_length=16.0), length=14.0)["status"] == "disagreed"       # an outline far past the pads
    assert can(None)["status"] == "disagreed"                                 # no pads copied


def test_plus_and_minus_as_pin_numbers():
    assert fields(can(names=(("+", "-"), ("-", "+")))) and fields(can(first=[("1", "A"), ("2", "K")]))
    assert fields(can(names=(("+", "+"),)))
    marked = lambda t, names: CC._by_marks(CAN_PINS, CC.parse(message("custom", 2, {}, [], t))[0], names)[0]
    assert [p[0] for p in marked(UP, [("+", ""), ("-", "")])["pad_layout"]] == ["2", "1"]      # by the mark, not by the place
    assert [p[0] for p in marked(UP, [("1", "+"), ("2", "-")])["pad_layout"]] == ["-", "+"]


def test_a_connectors_depth_with_or_without_its_solder_tails():
    row = [(str(i + 1), -2.25 + .5 * i, 1.4, .3, .8) for i in range(10)]
    nails = [("MP", x, -1.3, .95, 1.0) for x in (-3.475, 3.475)]
    con = {"package_type": "connector", "name": "FPC", "pin_count": 10, "pitch": .5, "body_length": 7.5, "body_width": r(3.55, 3.75, 3.95),
           "unresolved": [], "pad_table": table(*row, *nails, body={"x1": -3.75, "y1": -1.8, "x2": 3.75, "y2": 1.95})}
    pins = [(str(i + 1), "") for i in range(10)]
    said = lambda dims, t=con["pad_table"]: judge(con, pins, message("connector", 10, dims, [{"num": n, "name": ""} for n, _ in pins],
                                                                    num(t, nMP="")))
    c = said({"pitch": .5, "body_length": 7.5, "body_width": 3.15})
    assert c["status"] == "disagreed" and fields(c) == ["body_width"] and "pads" in c["agreed"], c
    assert said({"pitch": .5, "body_length": 7.5, "body_width": 5.72})["status"] == "disagreed"
    assert said({"pitch": .5, "body_length": 7.0, "body_width": 3.15})["status"] == "disagreed"
    assert said({"pitch": .5, "body_length": 7.5, "body_width": 3.15}, table(*row, *[(n, x, y - .2, w, h) for n, x, y, w, h in nails]))["status"] == "disagreed"


def test_a_chip_and_a_custom_word_still_differ_when_no_pads_were_compared():
    """3404.0010.11: both reads took the sheet of another fuse, and agree on its body."""
    fuse = {"package_type": "chip", "name": "UMT", "body_length": 10.1, "body_width": 3.0, "terminal_width": 3.0, "unresolved": []}
    c = judge(fuse, [], message("custom", 0, {"body_length": 10.1, "body_width": 3.0}))
    assert c["status"] == "disagreed" and fields(c) == ["package_type"], c


# ---------------------------------------------------------------- a thermal land drawn at the pad's largest size
DFN = {"package_type": "qfn", "name": "DFN-6", "pin_count": 6, "pitch": .95, "pins_left_right": 3, "pins_top_bottom": 0, "body_length": 3.0,
       "body_width": 3.0, "terminal_length": .4, "terminal_width": .35, "unresolved": [], "height_max": 1.0,
       "exposed_pad": {"length": r(1.5, 1.625, 1.75), "width": r(2.23, 2.365, 2.5)},
       "land": {"pad_length": .5, "pad_width": .45, "pad_center": 1.3, "ep_across": 1.75, "ep_along": 2.5}}
DFN_PINS = [(str(i), f"P{i}") for i in range(1, 7)] + [("7", "GND")]


def dfn(ep=(1.75, 2.5), first=DFN, lettered=(2.365, 1.625), t=True):
    ys = (.95, 0, -.95)
    pads = [(str(i + 1), -1.3, y, .5, .45) for i, y in enumerate(ys)] + [(str(6 - i), 1.3, y, .5, .45) for i, y in enumerate(ys)]
    dims = {"pitch": .95, "body_length": 3.0, "body_width": 3.0, "exposed_pad.length": lettered[0], "exposed_pad.width": lettered[1],
            "terminal_length": .4, "terminal_width": .35}
    return judge(first, DFN_PINS, message("qfn", 6, dims, [{"num": a, "name": b} for a, b in DFN_PINS],
                                          table(*pads, ("7", 0, 0, *ep)) if t else None, [["1", "2", "3"], ["4", "5", "6"]]))


def test_a_thermal_land_at_the_pads_maximum_tells_its_way():
    c = dfn()
    assert c["status"] == "agreed" and "pads" in c["agreed"] and not c.get("tie_breaks"), c
    assert dfn(t=False)["status"] == "disagreed"                              # the land was not copied
    assert dfn(ep=(2.5, 1.75))["status"] == "disagreed"                       # ... or runs the other way
    land = lambda **k: dict(DFN, land=dict(DFN["land"], **k))
    assert dfn(first=land(ep_across=2.5, ep_along=1.75), ep=(2.5, 1.75))["status"] == "disagreed"      # the land against the pad
    wide = {"length": r(1.5, 1.75, 2.4), "width": r(1.7, 2.1, 2.5)}           # ranges that overlap: 1.75 fits either
    assert not CC.land_covers(dict(DFN, exposed_pad=wide)) and CC.land_covers(DFN)
    assert not CC.land_covers(dict(DFN, land={k: v for k, v in DFN["land"].items() if k[:2] != "ep"}))


# ---------------------------------------------------------------- a thermal pad with a cut corner
def module(poly, second_cut=None, on="49", second_numbers=True):
    pads = [("1", -3, 1, .8, .4), ("2", -3, -1, .8, .4), ("3", 3, -1, .8, .4), ("4", 3, 1, .8, .4)] + \
        [("49", x, y, 1, 1) for x in (-.6, .6) for y in (-.6, .6)]
    t = table(*pads)
    a = copy.deepcopy(t)
    i = next(k for k, p in enumerate(a["pads"]) if p["number"] == on)
    a["pads"][i]["polygon"] = [{"x": x, "y": y} for x, y in poly]
    b = copy.deepcopy(t)
    if second_cut:
        b["pads"][i]["polygon"] = [{"x": x, "y": y} for x, y in second_cut]
    spec = {"package_type": "custom", "name": "M", "pin_count": 5, "body_length": 7, "body_width": 4, "pad_table": a, "unresolved": []}
    return CC.against_read(CC.critical(spec), CC.critical(dict(spec, pad_table=b)), [], [])


def test_one_cut_corner_does_not_stop_the_pads_being_compared():
    box = [(-1.1, -.1), (-.1, -.1), (-.1, -1.1), (-1.1, -1.1)]                 # the pad at (-.6, -.6)
    cut = [(-1.1, -.1), (-.1, -.1), (-.1, -1.1), (-.7, -1.1), (-1.1, -.7)]    # ... its outer corner cut
    other = [(-.5, -.1), (-.1, -.5), (-.1, -1.1), (-1.1, -1.1), (-1.1, -.1)]
    agreed = lambda c: "pads" in c["agreed"] and c["status"] == "agreed"
    assert agreed(module(cut)) and agreed(module(cut, cut)) and agreed(module(box))
    assert "pads" in module(cut, other)["not_compared"]                       # the second read has another corner cut
    ell = [(-1.1, -.1), (-.1, -.1), (-.1, -.7), (-.7, -.7), (-.7, -1.1), (-1.1, -1.1)]
    deep = [(-1.1, -.1), (-.1, -.1), (-.1, -1.1), (-.5, -1.1), (-1.1, -.5)]
    for odd in (ell, deep, [(-1.1, -.1), (-.1, -.1), (-.6, -1.1)]):           # an L, more than half a side, a triangle
        assert "pads" not in module(odd)["agreed"], odd
    lead = [(-3.4, .8), (-2.6, .8), (-2.6, 1.2), (-3.3, 1.2), (-3.4, 1.1)]
    assert "pads" in module(lead, on="1")["not_compared"]                     # a lead's own pad: only one read says it is cut
    assert agreed(module(lead, lead, on="1"))


# ---------------------------------------------------------------- the dimension table says which way the body lies
LGA = {"package_type": "qfn", "name": "LGA-14", "pin_count": 14, "pitch": .5, "pins_left_right": 4, "pins_top_bottom": 3, "body_length": 3.0,
       "body_width": 2.5, "terminal_length": .475, "terminal_width": .25, "unresolved": [], "height_max": .97}
ROWS = "Body Size D 2.5 BSC\nE 3 BSC\nLead Pitch e 0.5 BSC\nEdge Pin Center to Center D1 1.5 BSC\nE1 1 BSC"


def test_first_to_last_pin_distances_tell_a_no_lead_bodys_way():
    turned = dict(LGA, body_length=2.5, body_width=3.0)
    assert CC.body_way({1: "x", 2: ROWS}, LGA) is True and CC.body_way({2: ROWS}, turned) is False
    for t in (ROWS.replace("E1 1 BSC", ""), ROWS.replace("D1 1.5", "D1 1.6"), ROWS.replace("e 0.5", "e 0.4"), ROWS + "\nD 2.5 BSC",
              ROWS.replace("E 3 BSC", "E 2.9 3 3.1"), ROWS.replace("E 3 BSC", "E 3.2 BSC"), ROWS.replace("D1 1.5 BSC", "D1 1.5 1.6"), ""):
        assert CC.body_way({2: t}, LGA) is None, t
    swap = ROWS.replace("D1 1.5", "D1 1").replace("E1 1 ", "E1 1.5 ")
    assert CC.body_way({1: ROWS, 2: swap}, LGA) is None                       # two packages, two answers
    assert CC.body_way({2: ROWS}, dict(LGA, exposed_pad={"length": 1.0, "width": .5})) is None
    assert CC.body_way({2: ROWS}, dict(LGA, pin_count=16, pins_top_bottom=4)) is None         # as many pins on every side
    sides = [["1", "2", "3", "4"], ["5", "6", "7"], ["8", "9", "10", "11"], ["12", "13", "14"]]
    msg = message("qfn", 14, {"pitch": .5, "body_length": 2.5, "body_width": 3.0, "terminal_length": .475, "terminal_width": .25}, (), None, sides)
    said = lambda spec, way: judge(spec, [], msg, body_way=way)
    c = said(LGA, True)                                                       # the second read gives D x E as lettered
    assert c["status"] == "agreed" and "body_axes" in c["agreed"] and not c.get("tie_breaks"), c
    assert said(LGA, None)["status"] == "disagreed" and said(LGA, False)["status"] == "disagreed"
    assert "body_axes" in fields(said(turned, False)) and "body_axes" in said(turned, None)["not_compared"]     # LSM6DSOXTR


# ---------------------------------------------------------------- two named pins under a housing on one side
def angled(names=("BAT+", "BAT-"), y=(-6, 1.6), n=2, body=True, **kw):
    pads = table(*[(str(i + 1), ((n - 1) / 2 - i) * 2, 0, 1.2, 1.7) for i in range(n)])
    if body:
        pads["body"] = {"x1": -n - 1, "x2": n + 1, "y1": y[0], "y2": y[1]}
    spec = dict({"package_type": "custom", "name": "X", "pin_count": n, "body_length": 2 * n + 2, "body_width": y[1] - y[0], "unresolved": [], "pad_table": pads}, **kw)
    return {"spec": spec, "symbol": {"pins": [{"num": str(i + 1), "name": x} for i, x in enumerate(names)]}}


def test_the_housing_says_whether_the_end_matters():
    for res, open_ in ((angled(), True), (angled(("", ""), polarized=True), True), (angled(("A", "B", "C", "D"), n=4), True),
                       (angled(y=(-3, 3)), False), (angled(("1", "2")), False), (angled(("CIRCUIT1", "CIRCUIT2")), False), (angled(("1", "End")), False),
                       (angled(body=False), False), (angled(body=False, body_length=None, body_width=None), True)):
        assert CC.ends_open(res) is open_, res
    tht = angled()
    for p in tht["spec"]["pad_table"]["pads"]:
        p.update(type="tht", drill=.8)
    assert CC.ends_open(tht)


def test_two_reads_that_count_from_the_same_wrong_end_do_not_settle_it():
    res = angled()
    pins, dims = res["symbol"]["pins"], {"body_length": 6, "body_width": 7.6}
    cc, _ = run(res["spec"], pins, lambda asks: message("custom", 2, dims, pins, res["spec"]["pad_table"]))
    assert cc["status"] == "self-checked" and cc["numbers_left"] and not confirmed(cc), cc
    mid = angled(y=(-3.8, 3.8))
    cc, _ = run(mid["spec"], pins, lambda asks: message("custom", 2, dims, pins, mid["spec"]["pad_table"]))
    assert not cc.get("numbers_left"), cc


@lite
def test_the_look_has_to_print_the_numbers_of_both_ends(monkeypatch):
    from tests import test_drawing_check_1222 as T
    res = angled(("", ""), polarized=True)
    pads = [T.pad(1, 0, 1.2, 1.7), T.pad(-1, 0, 1.2, 1.7)]
    draw = {"page": 30, "unit": "mm", "for_part": "yes", "pads_drawn": 2, "dims": [T.dim("pad_size", T.H, 1.2), T.dim("pad_size", T.V, 1.7), T.dim("centres", T.H, 2.0)]}
    look = lambda **k: T.land_drawn(monkeypatch, [dict(draw, **k)], pads=pads, spec=res["spec"], numbers_left=True, uncompared=["pad_numbers"])[0]
    assert look() == "self-checked" and T.land_drawn.st["pads_ends"]
    assert look(pins={"left": ["1"], "right": ["2"]}) == "self-checked"
    assert look(pins={"left": ["2"], "right": ["1"]}) == "agreed"
