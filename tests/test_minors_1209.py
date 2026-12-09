"""Leftovers of the second reviews of 2026-12-09 (streams stdtable, pagepick, smalls), each small: a check that was
looser or slower than it meant to be. The texts and lands are SYNTHETIC unless a test says otherwise.
Plain functions, no pytest needed: python3 -m tests.run_all test_minors_1209"""
from ecadlib import datasheet as D, stdparts as SP


def _read_of(name, w=None, h=None, sx=1.0, sy=1.0):
    """A read of the table land `name` as built (its own frame), every pad w x h where given, the pads spread by sx/sy."""
    pads = []
    for p in SP.build(name)[1]["pads"]:
        pads.append({"num": str(p["num"]), "x": p["x"] * sx, "y": p["y"] * sy,
                     "w": p["w"] if w is None else w, "h": p["h"] if h is None else h})
    return {"pads": pads}


# stdtable review 2 item 1: a pad of a through-hole land drawn from pad 1 could grow without limit away from its
# nearest neighbour. Only a DIP's two rows have room for a longer pad (a maker's oblong pad across the rows), and
# only up to twice the land's pad; a TO-220, TO-92, TO-247 or axial diode is compared in both sides as on main
def test_a_through_hole_pad_grown_away_from_its_neighbour_is_held_unless_a_dip_pad_up_to_twice_as_long():
    for name, kw in (("TO-220-3_Vertical", dict(h=6.0)), ("TO-220-3_Vertical", dict(h=3.0)),
                     ("TO-92_Inline", dict(h=3.0)), ("TO-92_Inline", dict(h=2.4)),
                     ("TO-247-3_Vertical", dict(h=9.0)), ("D_DO-41_SOD81_P10.16mm_Horizontal", dict(h=5.0)),
                     ("D_DO-35_SOD27_P7.62mm_Horizontal", dict(h=3.0)),
                     ("DIP-8_W7.62mm", dict(w=7.0)), ("DIP-8_W7.62mm", dict(w=4.0)), ("DIP-8_W7.62mm", dict(w=3.3)),
                     ("DIP-40_W15.24mm", dict(w=5.0)), ("DIP-4_W7.62mm", dict(w=3.5))):
        got = D.std_pads({"name": name}, _read_of(name, **kw))
        assert got and "the package's is" in got[1], (name, kw, got)
    # what the rule was made for: a maker's oblong DIP pads across the rows, up to twice the 1.6 mm pad
    for name in ("DIP-4_W7.62mm", "DIP-8_W7.62mm", "DIP-24_W10.16mm", "DIP-40_W15.24mm"):
        for w in (2.4, 2.6, 3.0, 3.2):
            assert D.std_pads({"name": name}, _read_of(name, w=w)) is None, (name, w)
        assert D.std_pads({"name": name}, _read_of(name, w=1.74, h=1.8)) is None, name    # AQY212EH's read
    # within the usual tolerance any land passes either way, as before
    for name, kw in (("TO-220-3_Vertical", dict(h=2.6)), ("TO-92_Inline", dict(h=2.0)),
                     ("D_DO-41_SOD81_P10.16mm_Horizontal", dict(h=2.8))):
        assert D.std_pads({"name": name}, _read_of(name, **kw)) is None, (name, kw)
    # toward the neighbour, or shrunk, a DIP pad is held as before
    for kw in (dict(h=2.4), dict(w=0.8), dict(w=2.5, h=2.4)):
        assert D.std_pads({"name": "DIP-8_W7.62mm"}, _read_of("DIP-8_W7.62mm", **kw)), kw
