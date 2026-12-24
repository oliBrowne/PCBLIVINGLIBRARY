"""Right parts held because a second read "agrees on only part of the numbers" (2026-12-24): one row of pads whose land prints no
numbers, and a leads' drawing that gives a foot by its least length only. Each with the wrong land that must stay held.
Plain functions: python3 -m tests.run_all test_partial_second_read_1224"""
import copy

from ecadlib import crosscheck as CC, drawing_check as DC, librarian as L
from tests import test_drawing_check_1222 as T
from tests.fixtures_lite import lite
from tests.test_cross_1222 import confirmed, message, run, table
from tests.test_drawing_check_1222 import H, V, dim, pad, seen
from tests.test_looks_1223 import ROW_BODY, ROW_LAND

# --- a resonator: three pads in a row, their numbers printed at the terminals of the underside only (CSTNE8M00G55)
NAMES = [{"num": n, "name": x} for n, x in (("1", "Input"), ("2", "GND"), ("3", "Output"))]
DIMS = {"body_length": 3.2, "body_width": 1.3, "pitch": 1.2}


def row(order="123", pitch=1.2, w=.4, h=1.9):
    return table(*[(n, (i - 1) * pitch, 0, w, h) for i, n in enumerate(order)], body={"x1": -1.6, "y1": -.65, "x2": 1.6, "y2": .65})


def spec(t, **k):
    return dict({"package_type": "custom", "name": "X", "pin_count": len(t["pads"]), "body_length": 3.2, "body_width": 1.3, "pitch": 1.2,
                 "unresolved": [], "height_max": .7, "pad_table": t}, **k)


def unnumbered(t):
    return dict(t, pads=[dict(p, number="") for p in copy.deepcopy(t["pads"])])


def second(first, theirs, pins=NAMES, dims=DIMS, **k):
    return run(spec(first, **k), pins, lambda asks: message("custom", len(theirs["pads"]), dims, pins, theirs))[0]


def test_a_second_read_without_numbers_leaves_the_numbers_to_the_look():
    cc = second(row(), unnumbered(row()))
    assert cc["status"] == "self-checked" and cc["numbers_left"] and not confirmed(cc), cc          # (never enough by itself)
    assert "no pad numbers printed" in L.pads_unproven(cc)[0][1]


def test_what_else_is_open_is_not_left_to_the_look():
    for theirs in (row(pitch=1.3), row(w=.5), row(h=1.7), row(h=2.1)):                              # other copper
        cc = second(row(), unnumbered(theirs))
        assert not cc.get("numbers_left") and not confirmed(cc), cc
    assert not second(row(), unnumbered(row()), unresolved=["pitch: could be 1.2 or 1.25"]).get("numbers_left")
    cc = second(row(), unnumbered(row()), dims=dict(DIMS, body_length=4.5))
    assert not cc.get("numbers_left"), cc


def test_another_order_than_from_end_to_end_waits():
    """Read and look agree on 2, 1, 3 and the second read is silent: two copies of an odd order, not three."""
    assert second(row("321"), unnumbered(row()))["numbers_left"]
    for order in ("213", "132", "312", "231"):
        assert not second(row(order), unnumbered(row())).get("numbers_left"), order


def test_nor_a_land_that_is_another_one_from_below_nor_two_pads():
    four = table(("1", -1.35, -.5, 1.1, .6), ("2", 1.35, -.5, 1.1, .6), ("3", 1.35, .5, 1.1, .6), ("4", -1.35, .5, 1.1, .6))
    pins = [{"num": n, "name": x} for n, x in zip("1234", ("A", "B", "C", "D"))]
    assert not second(four, unnumbered(four), pins).get("numbers_left")
    two = table(("1", -1, 0, .8, 1.2), ("2", 1, 0, .8, 1.2))
    assert not second(two, unnumbered(two), [{"num": "1", "name": "K"}, {"num": "2", "name": "A"}]).get("numbers_left")
    assert CC.row_numbers_left(CC.critical(spec(row())), [{"pads_unnumbered": True, "source": "second read", "status": "agreed",
                                                           "agreed": ["pin_count"], "compared": ["pin_count"]}])


@lite
def test_the_look_has_to_print_the_reads_own_numbers(monkeypatch):
    """The look's pads and numbers against the finished footprint's; the numbers stand at the outline seen from below."""
    pads = [pad((i - 1) * 1.2, 0, .4, 1.9) for i in range(3)]                                       # (land_drawn numbers them 1, 2, 3)
    left = {"numbers_left": True, "spec": spec(row()), "pads": pads}

    def look(top, land=ROW_LAND, **k):
        monkeypatch.setattr(T, "seen", lambda lands: seen(lands=lands, outlines=[dict(ROW_BODY, pins=dict(ROW_BODY["pins"], top=top), **k)]))
        return T.land_drawn(monkeypatch, [land], **left)[0]
    assert look(["3", "2", "1"]) == look(["1", "2", "3"]) == "agreed"                               # (half a turn: the same part)
    for top in (["1", "3", "2"], ["2", "1", "3"], ["3", "1", "2"], [], ["", "2", ""]):
        assert look(top) == "self-checked", top
    assert look(["3", "2", "1"], view="unclear") == look(["3", "2", "1"], for_part="unclear") == "self-checked"
    for i, x in ((0, dim("pad_size", H, .5)), (2, dim("pad_size", V, 1.7)), (3, dim("pitch", H, 1.27))):
        land = dict(ROW_LAND, dims=[x if k == i else y for k, y in enumerate(ROW_LAND["dims"])])
        assert look(["3", "2", "1"], land) == "self-checked", x


# --- a foot printed as "0.75 MIN" (TI's SOT-223)
def sot223(foot, body=3.5, inner=1.825, outer=3.975, w=.95, pitch=2.3, **land):
    at, long_ = (inner + outer) / 2, outer - inner
    pads = [pad(-at, y * pitch, long_, w, str(i + 1)) for i, y in enumerate((-1, 0, 1))] + [dict(pad(at, 0, long_, 3.25, "4"), ep=True)]
    dims = [dim("lead_span", H, None, 6.7, 7.3), dim("lead_width", V, None, .66, .84), dim("lead_pitch", V, 2.3),
            dim("exposed_size", V, None, 2.9, 3.1)] + foot + ([dim("body", H, None, body - .2, body + .2)] if body else [])
    return DC.check_leads(pads, {"pads_drawn": 4, "unit": "mm", "for_part": "yes", "dims": dims})


def foot(value, lo, hi=None, text=""):
    return [dict(dim("lead_length", H, value, lo, hi), text=text)]


LEAST = foot(.75, .75, text="0.75 MIN")


def test_the_least_length_of_a_foot_is_not_its_length():
    assert sot223(LEAST)["status"] == sot223(foot(None, .75))["status"] == "agrees", sot223(LEAST)
    for real in (foot(.75, None, text="0.75"), foot(None, .65, .85, "0.65-0.85")):                  # a length, and this pad runs under the body
        assert any("inside the lead's foot" in w for w in sot223(real)["why"]), real


def test_a_pad_the_least_foot_does_not_fit_differs():
    assert sot223(LEAST, body=None, inner=1.3)["status"] == "unproven"                              # (no body to stop at: a length nobody printed)
    for k in ({"inner": 1.3}, {"body": 5.2, "inner": 1.6}, {"inner": 3.2}, {"outer": 4.6}, {"outer": 3.2}, {"w": .5}, {"pitch": 1.5}, {"pitch": 2.54}):
        assert sot223(LEAST, **k)["status"] == "differs", (k, sot223(LEAST, **k))
    assert sot223(foot(2.2, 2.2, text="2.2 MIN"))["status"] == "differs"                             # its pad starts too far out
