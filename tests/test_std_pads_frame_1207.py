"""A read that names a through-hole package of the standard table (KiCad draws those lands from pad 1: DIP, TO-220, an
axial diode) is compared with that land in the land's own frame: a land's origin and its quarter turn are no copper,
so a DIP drawn from its middle, or with its rows across the page, is the same land. Before, such a read's pad 1 was
'far from that package's pad' by the distance between the two origins (a true centred TO-220 table was held), and the
DIP lands added to the table 2026-12-07 would have held every true DIP table that names KiCad's land. A land that is
not the package's (other row spacing or pitch, pins numbered the other way round, a moved or doubled pad) is still
held.
    python3 -m tests.run_all test_std_pads_frame_1207"""
import copy

from ecadlib import stdparts as SP
from tests import test_fix1026_rd as T

FAR = "far from that package's pad"
HOLE = {"type": "tht", "drill": 0.8, "d": 1.6}


def dip(name, pads, default=None, **kw):
    xs, ys = [p["x"] for p in pads], [p["y"] for p in pads]
    body = {"x1": min(xs) + 0.5, "y1": min(ys) - 1.1, "x2": max(xs) - 0.5, "y2": max(ys) + 1.1}
    return T.table(name, pads, default or HOLE, body=body, pitch=2.54, terminal_width=(0.36, 0.46, 0.56), **kw)


def turned(t, k):
    """The same land drawn after k quarter turns."""
    m = copy.deepcopy(t)
    tb = m["pad_table"]
    for _ in range(k):
        tb["pads"] = [dict(p, x=-p["y"], y=p["x"]) for p in tb["pads"]]
        b = tb["body"]
        xs, ys = (-b["y1"], -b["y2"]), (b["x1"], b["x2"])
        tb["body"] = {"x1": min(xs), "y1": min(ys), "x2": max(xs), "y2": max(ys)}
    return m


def moved(t, dx, dy):
    m = copy.deepcopy(t)
    tb = m["pad_table"]
    tb["pads"] = [dict(p, x=p["x"] + dx, y=p["y"] + dy) for p in tb["pads"]]
    tb["body"] = {k: v + (dx if k[0] == "x" else dy) for k, v in tb["body"].items()}
    return m


def held_far(t):
    res, kind, why, hold = T.verdict(t)
    assert hold and any(FAR in h or "lead pads span" in h for h in hold), (t["name"], kind, hold)


def test_a_true_dip_table_passes_from_any_origin_and_quarter_turn():
    for n, w in ((8, 7.62), (16, 7.62), (24, 15.24), (40, 15.24)):
        t = dip(f"DIP-{n}_W{w}mm", T.dip_pads(n, w))
        assert t["name"] in SP.packages()
        for k in range(4):
            T.assert_ok(turned(t, k))
            T.assert_ok(moved(turned(t, k), 3.3, -1.7))
    pin1 = dip("DIP-8_W7.62mm", [{"number": str(i + 1), "x": 0.0, "y": 2.54 * i} for i in range(4)] +
               [{"number": str(8 - i), "x": 7.62, "y": 2.54 * i} for i in range(4)])
    T.assert_ok(pin1)                                            # as KiCad draws it: pad 1 at the origin


def test_a_dip_table_of_another_land_under_the_name_is_held():
    held_far(dip("DIP-8_W7.62mm", T.dip_pads(8, 10.16)))         # the 10.16 mm row under the 7.62 mm name
    held_far(dip("DIP-24_W15.24mm", T.dip_pads(24, 7.62)))
    shrink = [dict(p, y=p["y"] * 1.778 / 2.54) for p in T.dip_pads(8)]
    held_far(dip("DIP-8_W7.62mm", shrink))                       # the shrink DIP's 1.778 mm pitch
    mirrored = [dict(p, x=-p["x"]) for p in T.dip_pads(8)]       # pin 1 top right, counted clockwise: no turn of it
    held_far(dip("DIP-8_W7.62mm", mirrored))
    for k in range(4):
        held_far(turned(dip("DIP-8_W7.62mm", mirrored), k))
    one = T.dip_pads(8)
    one[5] = dict(one[5], x=one[5]["x"] + 1.0)                   # one hole 1 mm off its place
    held_far(dip("DIP-8_W7.62mm", one))
    swapped = [dict(p, number={"1": "2", "2": "1"}.get(p["number"], p["number"])) for p in T.dip_pads(8)]
    held_far(dip("DIP-8_W7.62mm", swapped))                      # pads 1 and 2 the other way round
    big = T.verdict(dip("DIP-8_W7.62mm", T.dip_pads(8), {"type": "tht", "drill": 0.8, "d": 2.45}))
    assert big[3] and any("2.45 x 2.45 mm, the package's is 1.60 x 1.60 mm" in h for h in big[3]), big[3]   # a pad half as big again


def test_a_true_to_220_or_axial_table_passes_from_its_middle():
    row = [{"number": str(i + 1), "x": 2.54 * (i - 1), "y": 0.0} for i in range(3)]
    hole = {"type": "tht", "drill": 1.1, "w": 1.905, "h": 2.0}
    box = {"x1": -5.0, "y1": -3.15, "x2": 5.0, "y2": 1.25}
    to220 = T.table("TO-220-3_Vertical", row, hole, body=box, pitch=2.54)
    T.assert_ok(to220)
    T.assert_ok(turned(to220, 2))                                # a row numbered from the other end is the row turned
    wide = T.table("TO-220-3_Vertical", [dict(p, x=p["x"] * 2) for p in row], hole, body=box, pitch=5.08)
    held_far(wide)                                               # 5.08 mm apart under the TO-220 name
    bent = T.table("TO-220-3_Vertical", [dict(p, y=2.54 if p["number"] == "2" else 0.0) for p in row], hole, body=box,
                   pitch=2.54)
    held_far(bent)                                               # the middle lead bent out of the row
    name = "D_DO-41_SOD81_P10.16mm_Horizontal"
    ax = {"type": "tht", "drill": 1.1, "d": 2.2}
    body = {"x1": -2.6, "y1": -1.35, "x2": 2.6, "y2": 1.35}
    T.assert_ok(T.table(name, [{"number": "1", "x": -5.08, "y": 0.0}, {"number": "2", "x": 5.08, "y": 0.0}], ax, body=body))
    held_far(T.table(name, [{"number": "1", "x": -6.35, "y": 0.0}, {"number": "2", "x": 6.35, "y": 0.0}], ax, body=body))


def test_a_land_drawn_from_its_middle_is_compared_where_it_is():
    """Only a land KiCad draws from pad 1 is moved and turned: a surface-mount land of the table keeps its place."""
    pads = {"1": {"x": 1.0, "y": 0.0, "w": 1.0, "h": 1.0}, "2": {"x": 3.0, "y": 0.0, "w": 1.0, "h": 1.0}}
    assert SP.as_drawn("D_SMA", pads) is pads and SP.as_drawn("SOT-23", pads) is pads
    assert SP.as_drawn("no such land", pads) is pads
    assert SP.as_drawn("DIP-8_W7.62mm", pads) is pads            # other pad numbers than the land's: as given
    two = SP.as_drawn("D_DO-41_SOD81_P10.16mm_Horizontal", {"1": {"x": 5.08, "y": 1.0, "w": 2.2, "h": 2.0},
                                                             "2": {"x": -5.08, "y": 1.0, "w": 2.2, "h": 2.0}})
    assert (two["1"]["x"], two["1"]["y"]) == (0, 0) and abs(two["2"]["x"] - 10.16) < 1e-9 and abs(two["2"]["y"]) < 1e-9
    quarter = SP.as_drawn("D_DO-41_SOD81_P10.16mm_Horizontal", {"1": {"x": 0.0, "y": 5.08, "w": 2.2, "h": 2.0},
                                                                 "2": {"x": 0.0, "y": -5.08, "w": 2.2, "h": 2.0}})
    assert abs(quarter["2"]["x"] - 10.16) < 1e-9 and (quarter["2"]["w"], quarter["2"]["h"]) == (2.0, 2.2)


# review 2026-12-09 (F3): a maker's DIP land with oblong pads, long across the rows (2.4-2.6 x 1.6 mm, the shape of
# KiCad's own _LongPads DIP lands), was held as far from the package's 1.6 mm round pad. A through-hole land drawn from
# pad 1 may have pads longer away from their neighbours; toward them (across the pitch), and in its centres, it is
# compared as before. A surface-mount land is compared as before in both sides.
def oval(w, h):
    return {"type": "tht", "drill": 0.8, "shape": "oval", "w": w, "h": h}


def turned_pads(t, k):
    """turned(), with each pad's sides turned too (the same land, drawn after k quarter turns)."""
    m = turned(t, k)
    dp = m["pad_table"]["default_pad"]
    if k % 2 and "w" in dp:
        m["pad_table"]["default_pad"] = dict(dp, w=dp["h"], h=dp["w"])
    return m


def from_pin1(name, w, h, rows=7.62, n=8):
    """A DIP read as makers number it from pin 1 (the land's own origin), pads w across the rows and h along them."""
    half = n // 2
    return {"name": name, "package_type": "custom", "pin_count": n, "pitch": 2.54,
            "pad_table": {"unit": "mm", "y_axis": "down", "origin": "pin1", "footprint_origin": "pin1",
                          "default_pad": oval(w, h),
                          "arrays": [{"count": half, "x": 0, "y": 0, "dx": 0, "dy": 2.54, "first_number": 1},
                                     {"count": half, "x": rows, "y": 2.54 * (half - 1), "dx": 0, "dy": -2.54,
                                      "first_number": half + 1}]}}


def test_review_1209_a_makers_oblong_dip_pads_long_across_the_rows_pass():
    from ecadlib import datasheet as D, footprint_gen as F
    for w in (2.4, 2.5, 2.6, 3.0):
        t = dip("DIP-8_W7.62mm", T.dip_pads(8), oval(w, 1.6))
        for k in range(4):
            T.assert_ok(turned_pads(t, k))
            T.assert_ok(moved(turned_pads(t, k), 2.1, -0.4))
        s = from_pin1("DIP-8_W7.62mm", w, 1.6)
        assert D.std_pads(s, F.build(s)[1]) is None, w
    big = dip("DIP-24_W15.24mm", T.dip_pads(24, 15.24), oval(2.6, 1.7))
    T.assert_ok(big)
    T.assert_ok(turned_pads(big, 1))


def test_review_1209_a_dip_pad_grown_toward_its_neighbours_or_shrunk_is_still_held():
    from ecadlib import datasheet as D, footprint_gen as F
    along = dip("DIP-8_W7.62mm", T.dip_pads(8), oval(1.6, 2.4))          # long along the row: 0.14 mm between pads
    for k in range(4):
        held = T.verdict(turned_pads(along, k))[3]
        assert held and any("1.60 x 2.40 mm, the package's is 1.60 x 1.60 mm" in h or
                            "2.40 x 1.60 mm, the package's is 1.60 x 1.60 mm" in h for h in held), (k, held)
    s = from_pin1("DIP-8_W7.62mm", 1.6, 2.4)
    assert D.std_pads(s, F.build(s)[1])[1] == "it is 1.60 x 2.40 mm, the package's is 1.60 x 1.60 mm"
    for w, h in ((2.45, 2.45), (2.5, 2.4), (3.0, 2.4)):                   # bigger toward the neighbours too
        s = from_pin1("DIP-8_W7.62mm", w, h)
        assert D.std_pads(s, F.build(s)[1]), (w, h)
    to247 = T.table("TO-247-3_Vertical", [{"number": str(i + 1), "x": 5.45 * (i - 1), "y": 0.0} for i in range(3)],
                    {"type": "tht", "drill": 1.4, "d": 2.5}, body={"x1": -8.0, "y1": -3.0, "x2": 8.0, "y2": 2.0},
                    pitch=5.45)
    # KiCad's 2.5 x 4.5 mm pads: a maker's 2.5 mm rings on the same three holes are the same package's (2026-12-22),
    # on holes elsewhere, or with next to no copper round them, they are not
    assert D.std_pads(to247, F.build(to247)[1]) is None
    for change in ({"d": 1.5}, {"drill": 0.8}):
        t = copy.deepcopy(to247)
        t["pad_table"]["default_pad"].update(change)
        assert D.std_pads(t, F.build(t)[1]), change
    moved_hole = copy.deepcopy(to247)
    moved_hole["pad_table"]["pads"][2]["x"] += 0.7
    assert D.std_pads(moved_hole, F.build(moved_hole)[1])


def test_review_1209_a_surface_mount_land_is_compared_in_both_sides_as_before():
    from ecadlib import datasheet as D, footprint_gen as F
    so8 = {"name": "SOIC-8_3.9x4.9mm_P1.27mm", "package_type": "custom", "pin_count": 8, "pitch": 1.27,
           "pad_table": {"unit": "mm", "y_axis": "down", "origin": "center", "footprint_origin": "center",
                         "default_pad": {"type": "smd", "w": 3.2, "h": 0.6},
                         "pads": [{"number": str(i + 1), "x": -2.7, "y": (i - 1.5) * 1.27} for i in range(4)] +
                                 [{"number": str(8 - i), "x": 2.7, "y": (i - 1.5) * 1.27} for i in range(4)]}}
    got = D.std_pads(so8, F.build(so8)[1])                  # a terminal read twice too long, away from the neighbours
    assert got and "3.20 x 0.60 mm" in got[1], got
