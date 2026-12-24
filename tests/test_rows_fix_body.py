"""A two-row no-lead part whose row of terminals is longer than the body's short side: the pins can stand only along the
long side, so a second read that gives D and E by their letters (STM6601, ST's TDFN-12 of 2 x 3 mm: D 3.00 along the pins,
E 2.00 across them) does not disagree. Everything else that swaps length and width still does."""
from ecadlib import crosscheck as CC


def r(mn, nom, mx):
    return {"min": mn, "nom": nom, "max": mx}


ROWS = {"left": ["1", "2", "3", "4", "5", "6"], "bottom": [], "right": ["7", "8", "9", "10", "11", "12"], "top": []}
TDFN = {"package_type": "qfn", "name": "TDFN-12_2x3mm_P0.5mm", "pin_count": 12, "pitch": 0.5,
        "body_length": 2.0, "body_width": 3.0, "terminal_length": r(0.45, 0.55, 0.65),
        "terminal_width": r(0.15, 0.2, 0.25), "pins_left_right": 6, "pins_top_bottom": 0, "pin_sides": ROWS}
PINS = [(str(i + 1), n) for i, n in enumerate("VCC SR VREF PSHOLD CSRD PB VCCLO PBOUT EN RST INT GND".split())]


def lettered(spec, rows=None, **more):
    """The second read: D x E as printed, the pins of each side as the figure shows them."""
    out = {k: v for k, v in spec.items() if k not in ("pin_sides", "pins_left_right", "pins_top_bottom")}
    out.update(body_length=spec["body_width"], body_width=spec["body_length"],
               pin_rows=[{"pins": x} for x in rows or (ROWS["left"], ROWS["right"][::-1])], **more)
    return CC.critical(out)


def check(first, second, pins=PINS):
    return CC.against_read(CC.critical(first), second, PINS, pins)


def test_a_row_longer_than_the_short_side_settles_which_way_the_body_lies():
    rec = check(TDFN, lettered(TDFN))
    assert rec["status"] == "agreed" and rec["turned"] == ["body"], rec
    assert any("can only stand along the long one" in n for n in rec["notes"]) and not rec.get("tie_breaks"), rec
    assert not CC.critical(TDFN)["turn_unbuildable"]


def test_a_row_that_fits_both_ways_or_only_at_the_smallest_body_still_holds():
    four = dict(TDFN, pin_count=8, pins_left_right=4, pin_sides=dict(ROWS, left=list("1234"), right=list("5678")))
    rec = CC.against_read(CC.critical(four), lettered(four, (list("1234"), list("8765"))), PINS[:8], PINS[:8])
    assert rec["status"] == "disagreed" and not CC.critical(four)["rows_fix_body"], rec
    # the largest body counts, not its nominal, and the smallest row, not its nominal
    for more in ({"body_length": r(1.8, 2.0, 2.6)}, {"pitch": r(0.35, 0.5, 0.65)}):
        assert not CC.critical(dict(TDFN, **more))["rows_fix_body"], more


def test_what_the_row_does_not_settle_still_holds():
    first = CC.critical(TDFN)
    held = {
        "another body": lettered(dict(TDFN, body_length=2.2)),
        "another pitch": lettered(TDFN, pitch=0.45),
        "an exposed pad only there": lettered(TDFN, exposed_pad={"length": 1.0, "width": 2.0}),
        "another numbering": lettered(TDFN, (ROWS["left"][:5] + ["7"], ["6"] + ROWS["right"][1:])),
        "another builder": lettered(dict(TDFN, package_type="gullwing")),
    }
    for what, second in held.items():
        rec = CC.against_read(first, second, PINS, PINS)
        assert rec["status"] == "disagreed", (what, rec)
    swapped = [(n, {"7": "PBOUT", "8": "VCCLO"}.get(n, s)) for n, s in PINS]
    assert check(TDFN, lettered(TDFN), swapped)["status"] == "disagreed"
    # the second read gives no rows: not disagreed, but which pins share a side was not compared, so it is not confirmed
    bare = CC.against_read(first, dict(lettered(TDFN), sides=None), PINS, PINS)
    assert "pin_positions" in CC.uncompared(first, [dict(bare, source="second read")]), bare


def test_a_read_with_a_pad_gaps_or_its_own_land_is_not_decided_by_its_row():
    for more in ({"exposed_pad": {"length": 0.6, "width": 2.0}},
                 {"land": {"pad_length": 0.7, "pad_width": 0.25, "pad_center": 0.8}},
                 {"pin_count": 10, "pin_sides": dict(ROWS, left=["", "1", "2", "3", "4", "5"], right=["6", "7", "8", "9", "10", ""])},
                 {"body_length": 3.0, "body_width": 2.0}):     # (read the impossible way: never builds)
        assert not CC.critical(dict(TDFN, **more))["rows_fix_body"], more
