"""Wrong reads against the rules merged on 2026-12-22 (#447, #453, #454, #455, #456): each test passes only when the
wrong read is still held for a person. The reads are the saved answers of the 110-part benchmark with one plausible
mistake put in: two pins swapped, the supply pins or a bridge's + and - exchanged, a pin too many or too few, the exposed
pad turned, the tab under another number, a DIP's rows at the other spacing, the maker's land 10 % off.
Plain functions: python3 -m tests.run_all test_attack_1222"""
import copy

from ecadlib import crosscheck as CC, datasheet as D, ds_route as DR, librarian as L, stdparts as SP
from tests.test_crosscheck_gullwing_land_turn_1222 import first as ucc, rng, second as ucc2
from tests.test_dip_no_land_printed_1222 import AM26, V, job as dip
from tests.test_stdparts_tab_package_1023 import C3D02065E as C3D

NOT_READ = lambda: {"status": "unchecked", "why": "no pinout drawing"}


def check(a, b, pa=None, pb=None):
    """The second read b against the first read a, with the review lines of what was set aside -> (record, lines)."""
    c = CC.against_read(CC.critical(a), CC.critical(b), pa, pb)
    c.update(source="second read", against="second read (m)")
    CC._settle_tab([c], a, pa)
    return c, [f"cross-check agreed once a difference was set aside: {t}; check it on the drawing" for t in c.get("tie_breaks") or []]


def released(a, b, pa=None, pb=None, drawn=NOT_READ):
    """Would the librarian release a's footprint (and symbol, when pins are given) with nobody's look?"""
    c, lines = check(a, b, pa, pb)
    if c["status"] != "agreed":
        return None
    pins = [{"num": n, "name": s} for n, s in pa or []]
    res = {"spec": a, "symbol": {"pins": pins}, "needs_review": lines,
           "cross_check": {"status": "agreed", "checks": [c], "pins": CC.pins_status([c])}}
    return L.read_confirmed(res, {"data": b"", "part": "X1"}, ["footprint"] + (["symbol"] if pins else []), drawn=drawn)


def test_the_right_read_does_reach_the_release():
    """The control: the same path releases the right read once the pinout drawing agrees, so a None above means a hold."""
    a, b = dict(C3D), dict(copy.deepcopy(C3D))
    seen = lambda: {"status": "agreed", "why": "the pinout drawing agrees", "pages": [1]}
    assert released(a, b) and released(a, b, DIODE, DIODE, seen)
    assert not released(a, b, DIODE, DIODE)


def known_open(why):
    """An expected failure for tests.run_all, which has no pytest: the test must fail today, and says so when it no
    longer does, so the mark comes off with the fix."""
    def deco(fn):
        def run():
            try:
                fn()
            except AssertionError:
                return
            raise AssertionError(f"{fn.__name__} passes now: take the known_open mark off ({why})")
        run.__name__, run.__doc__ = fn.__name__, fn.__doc__
        return run
    return deco


# ---------------------------------------------------------------- #447: a second read with marks only and no numbers
BRIDGE = [("1", "-"), ("2", "~"), ("3", "~"), ("4", "+")]                 # KBU4A, GBU4A as read
marks = lambda *s: [("", x) for x in s]
fields = lambda *a, **k: [d["field"] for d in CC.compare_pins(*a, **k)]


def test_a_bridges_marks_in_any_other_order_differ():
    assert fields(BRIDGE, marks("-", "~", "~", "+")) == []
    for wrong in (("+", "~", "~", "-"), ("~", "~", "+", "-"), ("~", "+", "~", "-"), ("-", "+", "~", "~"),
                  ("-", "~", "+"), ("-", "~", "~", "~", "+")):
        assert fields(BRIDGE, marks(*wrong)), wrong
        assert fields([(str(i), s) for i, s in enumerate(wrong, 1)], marks("-", "~", "~", "+")), wrong


def test_marks_that_agree_are_never_agreed_pin_names():
    c, _ = check(dict(C3D), dict(C3D), BRIDGE, marks("-", "~", "~", "+"))
    assert "pin_names" not in c["agreed"] and CC.pins_status([c]) == "unchecked"


def test_real_names_without_numbers_say_nothing_of_the_order():
    fet = [("1", "G"), ("2", "D"), ("3", "S")]
    assert fields(fet, marks("G", "D", "S")) and fields([("1", "+"), ("2", "-"), ("3", "OUT")], marks("+", "-", "OUT"))


# ---------------------------------------------------------------- #447: the hole of a connector's pad table
def header(drill=0.7, label="\u03c60.7 +0.1/0", n=10, pitch=2.0, **kw):
    a = {"count": n, "x": 0, "y": 0, "dx": pitch, "dy": 0, "first_number": 1, "number_step": 1, "type": "tht", "drill": drill,
         "label": label}
    return dict({"package_type": "connector", "pin_count": n, "pitch": pitch, "name": "JST_PH_S10B-PH-K", "unresolved": [],
                 "pad_table": {"unit": "mm", "y_axis": "up", "view": "top", "origin": "pin1", "footprint_origin": "pin1", "arrays": [a]}}, **kw)


def test_a_hole_its_own_label_does_not_print_is_not_the_drawings():
    assert DR.rule_sized_pads(header())                                    # S10B-PH-K as read
    for drill, label in ((1.0, "\u03c60.7 +0.1/0"), (0.5, "\u03c60.7 +0.1/0"), (0.7, ""), (0.7, "10x e")):
        assert not DR.rule_sized_pads(header(drill, label)), (drill, label)
    assert not DR.rule_sized_pads(header(label="\u03c60.7 hole, \u03c61.4 land"))


def test_a_header_one_circuit_short_or_long_differs_from_the_second_read():
    pins = lambda n: [(str(i), str(i)) for i in range(1, n + 1)]
    for n in (9, 11):
        c, _ = check(header(n=n), header(), pins(n), pins(10))
        assert c["status"] == "disagreed" and {"pin_count", "pins"} <= {d["field"] for d in c["disagreed"]}, n


def test_through_hole_pads_no_source_compared_are_never_agreed():
    c, _ = check(header(), header(drill=1.0, label="\u03c61.0"))
    assert "pads" not in c["agreed"], c                                    # (crosscheck.run then holds: PADS_UNCHECKED)


def test_a_header_read_at_its_sister_series_pitch_keeps_the_pitch_line():
    """XTB500 / XTB508 (made-up, one datasheet, 5.00 and 5.08 mm): both reads take the 5.08 mm column. A pin_header's pads
    come from the pitch and the count alone; #447 let 5.08 pass for it, and pin 12 went out 0.88 mm off with nobody's look."""
    for t, want in (("pin_header", True), ("gullwing", True), ("custom", False)):
        review = []
        D.sanity({"name": "PinHeader_1x12_P5.08mm", "package_type": t, "pin_count": 12, "pitch": 5.08}, review)
        assert any(r.startswith("pitch: 5.08 mm is implausible") for r in review) == want, (t, review)


# ---------------------------------------------------------------- #453: an exposed pad's sides taken as swapped
def test_a_pad_read_the_wrong_way_or_the_wrong_size_differs():
    turned = ucc(ep=(rng(1.95, 2.15), rng(1.646, 1.846)))                  # the read's pad against its own land
    assert check(turned, ucc2(rng(1.646, 1.846), rng(1.95, 2.15)))[0]["status"] == "disagreed"
    small = lambda lo, hi: rng(round(lo * .8, 3), round(hi * .8, 3))       # a sister package's pad
    assert check(ucc(ep=(small(1.646, 1.846), small(1.95, 2.15))), ucc2())[0]["status"] == "disagreed"


def test_swapped_pad_sides_agree_for_a_person_only():
    c, lines = check(ucc(), ucc2())
    assert c["status"] == "agreed" and lines
    assert not released(ucc(), ucc2())
    # the land of the same single read 10 % off, or its copper turned with the pad: the same set-aside line, the same hold
    for land in ({"pad_length": 1.54, "pad_width": .495, "pad_center": 2.42, "ep_across": 2.2, "ep_along": 3.3}, {"pad_width": .6}):
        assert not released(ucc(**land), ucc2()), land


# ---------------------------------------------------------------- #454: a tab the second read calls CASE or TAB
DIODE = [("1", "K"), ("2", "A"), ("3", "K")]


def place(pins=(("1", "PIN 1"), ("2", "PIN 2"), ("3", "CASE"))):
    return dict(copy.deepcopy(C3D), pin_count=2, tab=None, exposed_pad={"length": {"nom": 5.21}, "width": {"nom": 4.32}}), list(pins)


def test_a_diode_turned_round_or_a_tab_on_the_wrong_net_is_not_released_by_a_place():
    for wrong in ([("1", "A"), ("2", "K"), ("3", "A")], [("1", "K"), ("2", "A"), ("3", "A")], [("1", "A"), ("2", "K"), ("3", "K")]):
        for said in (("PIN 1", "PIN 2", "CASE"), ("K", "A", "CASE"), ("K", "A", "TAB")):
            b, pins = place(zip("123", said))
            c, _ = check(C3D, b, wrong, pins)
            assert "pin_names" not in c["agreed"] and CC.pins_status([c]) != "agreed", (wrong, said)
            assert not released(C3D, b, wrong, pins), (wrong, said)


def test_a_tab_moved_to_a_leads_number_is_compared_by_name():
    moved = dict(copy.deepcopy(C3D), tab=dict(C3D["tab"], number="2"))     # the tab under the anode's number
    assert CC.critical(moved)["own_tab"] is None
    assert fields([("1", "K"), ("2", "A")], [("1", "K"), ("2", "CASE")], tab=None) == ["pin_names"]
    assert not released(moved, C3D, [("1", "K"), ("2", "A")], DIODE)


# ---------------------------------------------------------------- #455: a DIP with no land, a land only in the notes
def test_a_dips_rows_at_the_other_spacing_build_nothing():
    wide, narrow = {"lead_span": V(15.24, 15.875)}, {"lead_span": V(7.62, 8.26)}
    text = ["N (R-PDIP-T**) outline"]
    assert dip(AM26, 16, text) == "DIP-16_W7.62mm"
    assert dip(dict(AM26, **wide), 16, text) is None                       # 600 mil leads on a 300 mil body
    big = dict(AM26, name="DIP-28", pin_count=28, body_length=V(13.46, 13.97), body_width=V(35.0, 35.9), **wide)
    assert dip(big, 28, text) == "DIP-28_W15.24mm"
    assert dip(dict(big, **narrow), 28, text) is None                      # 300 mil leads on a 600 mil body
    for name in ("DIP-28_W7.62mm", "PDIP-28_6.35x35.5mm"):
        assert dip(dict(big, name=name), 28, text) is None, name           # the read's own name says the other row
    assert dip(dict(AM26, pin_count=14), 16, text) is None and dip(AM26, 14, text) is None


def test_a_dips_other_spacing_in_one_read_differs_from_the_other():
    six = dict(AM26, lead_span=V(15.24, 15.875), body_length=V(13.46, 13.97))
    assert check(six, AM26)[0]["status"] == "disagreed" and check(AM26, six)[0]["status"] == "disagreed"


def test_where_a_dips_pins_stand_is_never_only_the_pad_size():
    for said in ("pad_table pad size", "pad table: pad diameter not printed"):
        assert DR.DIP_PAD_SIZE.fullmatch(said), said
    for said in ("pad_table", "pad_table row spacing", "pad_table pad size and position", "pad_table pads", "pad_table pad size, pitch"):
        assert not DR.DIP_PAD_SIZE.fullmatch(said) or DR.DIP_PLACE.search(said), said


def test_a_land_in_the_notes_is_held_whatever_its_numbers():
    spec = {"package_type": "gullwing", "pin_count": 4, "pitch": 2.54}
    for note in ("Recommended land (page 11): pads 0.8 x 1.0 mm, row centre-to-centre 6.5 mm.",
                 "Recommended land pattern (page 11): pads 0.88 x 1.1, rows 7.15 centre to centre.",
                 "Suggested pad layout: 1.0 x 0.8, 6.5 between the rows."):
        assert D.land_noted_unread(spec, [note]), note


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


# ---------------------------------------------------------------- open: not from these rules, found by the same mutations
@known_open("the maker's land of a read is compared with nothing: crosscheck.build_fields")
def test_a_land_only_one_read_gave_is_not_released_40_hundredths_off():
    """TLP2361 and seven more benchmark parts, 2026-12-22: the first read's land with pad_center 0.4 mm further out, or
    10 % larger or smaller, is released on a second read that was never asked for a land."""
    a = {"package_type": "gullwing", "name": "SO-6-5", "pin_count": 6, "pitch": 1.27, "body_length": rng(3.55, 3.95), "body_width": rng(4.4, 4.8),
         "lead_span": rng(6.6, 7.4), "terminal_length": rng(0.5, 0.9), "terminal_width": rng(0.3, 0.5),
         "land": {"pad_length": 1.2, "pad_width": 0.8, "pad_center": 3.55}}                      # printed: 3.15
    b = {k: v for k, v in a.items() if k != "land"}
    first = CC.critical(a)
    c, _ = check(a, b)
    assert c["status"] != "agreed" or CC.uncompared(first, [c]), "pads 0.4 mm off agreed with a read that gave no land"
