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
