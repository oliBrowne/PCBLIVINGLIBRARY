"""A read that gives the two pads with their round cut-out itself (a pad table of polygons: Wuerth WE-TPC, 744042100) against
a second read, which can only give the rectangles round them. The cut is proved by the PDF's own lines (cut_land.table_drawn)."""
import copy
import re

from ecadlib import crosscheck as C, cut_land as CU, drawing_check as DC, footprint_gen as F
from tests.test_builders_1223 import RUN, _drawn


def pad(side, r=1.8, size=(2.0, 5.3), at=1.75, turned=True, about=0.0):
    pts = [(round(u + about, 3), round(v, 3)) for u, v in CU.outline(size, side * at, r)]
    return [{"x": v, "y": u} if turned else {"x": u, "y": v} for u, v in pts]


def spec(a=None, b=None, numbers="12", **more):
    row = lambda n, poly, y: {"number": n, "x": 0, "y": y, "w": 5.3, "h": 2, "polygon": poly}
    return {"name": "L_X", "package_type": "custom", "pin_count": 2, "body_length": 4.8, "body_width": 4.8, "height_max": 1.8,
            "pad_table": {"unit": "mm", "y_axis": "up", "view": "top", "origin": "center", "footprint_origin": "center",
                          "pads": [row(numbers[0], a or pad(1), 1.75), row(numbers[1], b or pad(-1), -1.75)],
                          "body": {"x1": -2.4, "y1": -2.4, "x2": 2.4, "y2": 2.4}}, **more}


def second(w=5.3, h=2.0, y=1.75, body=4.8, numbers=("", "")):
    pads = [{"number": n, "x": 0, "y": s * y, "w": w, "h": h, "type": "smd"} for n, s in zip(numbers, (1, -1))]
    return C.critical({"name": "L_Y", "package_type": "molded", "pin_count": 2, "body_length": body, "body_width": body,
                       "pad_table": {"unit": "mm", "y_axis": "up", "view": "top", "origin": "center", "pads": pads}})


def _page(paths, runs):
    """What the PDF draws and prints on its page 1, for the call in hand."""
    from ecadlib import land_drawing as LD, land_text as LT
    was = LD.page_paths, LT.placed_runs
    LD.page_paths, LT.placed_runs = lambda data, pages: {1: paths}, lambda data: {1: runs}
    return lambda: (setattr(LD, "page_paths", was[0]), setattr(LT, "placed_runs", was[1]))


def proved(s, paths=None, runs=(RUN,)):
    back = _page(_drawn() if paths is None else paths, list(runs))
    try:
        return CU.table_drawn(b"%PDF", s, [1])
    finally:
        back()


def test_the_cut_of_the_read_is_the_one_drawn_and_printed():
    assert proved(spec())
    side = spec(pad(1, turned=False), pad(-1, turned=False))
    assert CU.table_cut(side) == CU.table_cut(spec()) and proved(side)
    assert not CU.table_drawn(None, spec(), [1]) and not CU.table_drawn(b"%PDF", spec(), [])
    wrong = {"radius 0.1 larger": spec(pad(1, 1.9), pad(-1, 1.9)), "one radius": spec(pad(1, 1.9)),
             "0.1 longer": spec(pad(1, size=(2.0, 5.4)), pad(-1, size=(2.0, 5.4))),
             "0.1 deeper": spec(pad(1, size=(2.1, 5.3)), pad(-1, size=(2.1, 5.3))),
             "0.1 further out": spec(pad(1, at=1.85), pad(-1, at=1.85)), "circle off its middle": spec(pad(1, about=0.1)),
             "one plain pad": spec([{"x": x, "y": y} for x, y in ((-2.65, 2.75), (2.65, 2.75), (2.65, .75), (-2.65, .75))]),
             "a point elsewhere": spec([dict(p, x=p["x"] + (0.2 if i == 8 else 0)) for i, p in enumerate(pad(1))]),
             "no number": spec(numbers=("1", ""))}
    for why, s in wrong.items():
        assert not proved(s), why
    assert not proved(spec(), runs=()) and not proved(spec(), runs=[(405, 465, "R 1,3", 9, False, [])])
    assert not proved(spec(), _drawn(plain=True)) and not proved(spec(), _drawn(one=True))
    rects = copy.deepcopy(spec())
    for p in rects["pad_table"]["pads"]:
        del p["polygon"]
    assert CU.table_cut(rects) is None and not proved(rects)


def test_the_rectangles_round_the_cut_pads_agree():
    first = C.critical(spec(), round_cut=True)
    assert C.critical(spec())["pad_layout"] is None                # not proved: not compared, as before
    c = C.compare(first, second())
    assert c["status"] == "agreed" and "pads" in c["agreed"] and not c.get("tie_breaks"), c
    assert C.compare(C.critical(spec()), second())["status"] == "disagreed"
    for bad in (second(w=5.4), second(h=2.1), second(y=1.85), second(y=1.65), second(w=2.0, h=5.3), second(body=5.2)):
        assert C.compare(first, bad)["status"] == "disagreed"


def test_the_built_pads_are_known_with_their_cut():
    text = F.build(spec())[0]
    assert abs(CU.cut_of(text) - 1.8) <= 0.002 and all(p["cut"] for p in DC.pads_of(text))


def test_an_anchor_over_the_arc_is_no_cut():
    """A 1.6 x 1 mm anchor with its four corners in the copper and one side across the arc fills a part of the cut again."""
    text = F.build(spec())[0]
    old = re.search(r'\(pad "1" smd custom \(at ([-\d.]+) ([-\d.]+)\) \(size [\d. ]+\)', text)
    pts = re.search(r"\(gr_poly \(pts (.*?)\) \(width", text[old.start():])[1]
    x, y = float(old[1]), float(old[2])

    def at(v):                                                     # the same copper, with a square-cornered anchor at (0, v)
        moved = re.sub(r"\(xy (\S+) ([^\s)]+)\)", lambda m: f"(xy {float(m[1]) + x:.4f} {float(m[2]) + y - v:.4f})", pts)
        t = text.replace(old[0], f'(pad "1" smd custom (at 0 {v}) (size 1.6 0.8)', 1).replace(pts, moved, 1)
        return t.replace("(anchor circle)", "(anchor rect)", 1)
    assert abs(CU.cut_of(at(-2.3)) - 1.8) <= 0.002 and CU.cut_of(at(-2.12)) is None
