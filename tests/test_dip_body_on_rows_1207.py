"""A ceramic DIP's body is as wide as its row spacing (TI's J package: C max 0.300 in = the 7.62 mm rows), so both long
edges of the body a read gives lie on the pin rows. body_on_holes took that for a side-entry connector's housing read
only up to its hole row (S13B-EH, the case it was written for) and held UCC1895J (12-07 benchmark run), whose pads are
KiCad's DIP-20_W7.62mm exactly. A plain DIP (dip_table) sits between or on its columns, centred on them: nothing of
it is behind a column; its ends are still tested."""
from ecadlib import datasheet as D

from tests.test_built_wrong_1023 import dip, eh


def cdip(n=20, row=7.62, **kw):
    s = dip(n=n, row=row, **kw)
    s["pad_table"]["body"] = {"x1": 0.0, "y1": -0.95, "x2": row, "y2": (n // 2 - 1) * 2.54 + 0.95}    # UCC1895J
    s.setdefault("body_width", {"min": 6.22, "nom": 6.92, "max": 7.62})   # TI's C, the 20-pin column
    return s


def test_a_ceramic_dip_body_on_its_rows_is_not_held():
    s = cdip()
    assert D.dip_table(s)
    assert D.body_on_holes(s) is None
    # the 18-pin column's 7.87 mm body, 0.125 mm outside each row
    s = cdip(n=18, body_width={"min": 6.22, "nom": 7.05, "max": 7.87})
    s["pad_table"]["body"].update(x1=-0.125, x2=7.745)
    assert D.body_on_holes(s) is None


def test_a_dip_body_off_its_columns_or_short_of_its_ends_still_holds():
    # review 12-07: only the column test is left out, and only for a body centred on the columns, within a hole of them
    s = cdip()
    s["pad_table"]["body"].update(x1=0.0, x2=6.6)                       # on one column, short of the other: off centre
    assert D.body_on_holes(s)
    s = cdip()
    s["pad_table"]["body"].update(x1=0.0, x2=8.3)                       # on one column, a hole past the other
    assert D.body_on_holes(s)
    s = cdip()
    s["pad_table"]["body"].update(y1=0.1)                               # an end through the first pair of holes
    assert D.body_on_holes(s)
    # review 12-07, second round: an outline on the columns narrower than the body the read gives (a relay's housing
    # read only between its pins), the row spacing taken for a plastic DIP's body, or no body width read at all
    assert D.body_on_holes(cdip(body_width={"min": 9.8, "nom": 10.0, "max": 10.2}))
    assert D.body_on_holes(cdip(body_width={"min": 6.1, "nom": 6.35, "max": 6.6}))
    s = cdip()
    del s["body_width"]
    assert D.body_on_holes(s)


def test_a_connector_or_a_dip_shaped_part_that_is_no_plain_dip_still_holds():
    assert D.body_on_holes(eh())                                        # S13B-EH: the case the check is for
    s = cdip()
    s["pad_table"]["pads"] = [{"number": "MH", "x": 3.81, "y": 30.0, "type": "npth", "drill": 3.2, "d": 3.2}]
    assert not D.dip_table(s) and D.body_on_holes(s)                    # a mounting hole: no plain DIP
    s = cdip()
    s["pad_table"]["arrays"][1].update(first_number=11, y=0, dy=2.54)  # numbered down both columns
    assert not D.dip_table(s) and D.body_on_holes(s)
