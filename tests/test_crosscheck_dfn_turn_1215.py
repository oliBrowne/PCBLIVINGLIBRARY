"""A two-row DFN whose second read gives D and E as lettered, the other way round from the build's frame.

MCP test 2026-12-15, MCP1725 (Microchip DFN-8 2 x 3, MC): the first read gave body_length 3.00 (E, across the pad rows,
footprint_gen's X) and the second read body_length 2.00 (D, as lettered), with the exposed pad turned the same way.
Turned, the pad (1.3-1.75 across) and the two shortest terminals (0.3) are longer than the 2.00 body, so that way round
is no part. The builder refuses it with its size check ("the exposed pad would overlap the terminals") before it gets
to its clearance ("no room on the terminals"), and only the second counted, so the part was held as "disagree on body
length (3 mm vs 2 mm)"."""
from ecadlib import crosscheck as CC


def r(mn, nom, mx):
    return {"min": mn, "nom": nom, "max": mx}


DFN = {"package_type": "qfn", "name": "DFN-8-1EP_2x3mm_P0.5mm", "pin_count": 8, "pitch": 0.5,
       "body_length": r(3.0, 3.0, 3.0), "body_width": r(2.0, 2.0, 2.0), "terminal_length": r(0.3, 0.4, 0.5),
       "terminal_width": r(0.18, 0.25, 0.3), "exposed_pad": {"length": {"min": 1.5, "max": 1.9},
                                                             "width": {"min": 1.3, "max": 1.75}},
       "pins_left_right": 4, "pins_top_bottom": 0,
       "pin_sides": {"left": ["1", "2", "3", "4"], "bottom": [], "right": ["5", "6", "7", "8"], "top": []}}


def lettered(spec):
    """The same numbers as the second read gives them: D x E as lettered, no row split."""
    c = CC.critical({k: v for k, v in dict(spec, body_length=spec["body_width"], body_width=spec["body_length"],
                                           exposed_pad={"length": spec["exposed_pad"]["width"],
                                                        "width": spec["exposed_pad"]["length"]},
                                           pin_sides=None, pins_left_right=None, pins_top_bottom=None).items()
                     if v is not None})
    c["rows_given"] = False
    return c


def test_a_dfn_whose_turned_pad_overlaps_its_terminals_agrees_turned_and_real_disagreements_hold():
    first = CC.critical(DFN)
    assert first["turn_unbuildable"] is True
    rec = CC.against_read(first, lettered(DFN), [], [])
    assert rec["status"] == "agreed" and rec["turned"] == ["body", "exposed pad"], rec
    # a smaller pad that fits across the 2 mm side too: the letters decide nothing
    small = dict(DFN, exposed_pad={"length": r(1.0, 1.1, 1.2), "width": r(0.8, 0.9, 1.0)})
    assert CC.critical(small)["turn_unbuildable"] is False
    assert CC.against_read(CC.critical(small), lettered(small), [], [])["status"] == "disagreed"
    # the second read's body really another size: no turn makes them agree
    other = CC.against_read(CC.critical(DFN), lettered(dict(DFN, body_length=r(3.5, 3.5, 3.5))), [], [])
    assert other["status"] == "disagreed", other
