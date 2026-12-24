"""A body drawn a quarter turned on its own pads: two reads that take its sizes by letter (D, E) agree on it all the same
(crosscheck.drawn_across)."""
import json

from ecadlib import crosscheck as C


def table(pads, body, kind="custom", drawn=None, **kw):
    x, y = (v / 2 for v in drawn or body)
    return C.critical({"name": "X", "package_type": kind, "pin_count": len({p[0] for p in pads}), "body_length": body[0], "body_width": body[1],
                       "pad_table": {"unit": "mm", "view": "top", "y_axis": "up", "origin": "center",
                                     "pads": [dict(zip(("number", "x", "y", "w", "h"), p)) for p in pads],
                                     "body": {"x1": -x, "y1": -y, "x2": x, "y2": y}}, **kw})


def second(kind, pads, **dims):
    pkg = {"name": "X", "package_type": kind, "pin_count": len({p[0] for p in pads}), "unresolved": [],
           "dims": [{"name": k, "label": "", "min": "", "nom": str(v), "max": "", "unit": "mm"} for k, v in dims.items()],
           "pad_table_json": json.dumps({"unit": "mm", "view": "top", "y_axis": "up", "origin": "center",
                                         "pads": [dict(zip(("number", "x", "y", "w", "h"), p)) for p in pads]})}
    return C.parse({"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps(
        {"package": pkg, "pins": [], "embedded_instructions": []})}]})[0]


def bad(a, b):
    return [d["field"] for d in C.compare(a, b)["disagreed"]]


def test_a_switchs_body_across_its_leads_holds():
    """Two leads a side along x, 4.6 mm over their tips; the body is 4.2 mm along them and 3.2 across (SKRPABE010)."""
    pads = [(n, x, y, 1.05, .65) for n, x, y in (("1", -2.075, 1.075), ("1", 2.075, 1.075), ("2", -2.075, -1.075), ("2", 2.075, -1.075))]
    letters = second("gullwing", pads, pitch=2.15, body_length=3.2, body_width=4.2, lead_span=4.6)
    assert bad(table(pads, (3.2, 4.2)), letters) == ["body_axes"]                          # the outline built is turned
    assert bad(table(pads, (3.2, 4.2), drawn=(4.2, 3.2)), letters) == []
    same = second("gullwing", pads, pitch=2.15, body_length=3.2, body_width=4.2)           # no span: nothing shows it
    assert bad(table(pads, (3.2, 4.2)), same) == []


def test_pads_on_four_sides_show_a_turned_body():
    """ADXL345's land, 3.34 x 5.34 mm over its pads, round a body of 3 x 5 mm."""
    pads = [(str(i + 1), -1.0975, 2 - .8 * i, 1.145, .55) for i in range(6)] + [("7", 0, -2.0975, .55, 1.145)] + \
        [(str(i + 8), 1.0975, -2 + .8 * i, 1.145, .55) for i in range(6)] + [("14", 0, 2.0975, .55, 1.145)]
    assert bad(table(pads, (5, 3), pitch=.8), second("custom", pads, pitch=.8, body_length=5, body_width=3)) == ["body_axes"]
    assert bad(table(pads, (3, 5), pitch=.8), second("custom", pads, pitch=.8, body_length=3, body_width=5)) == []
