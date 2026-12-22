"""PR 474's second read of the maker's land: (1) a thermal pad only the second read drew is a difference, not left out;
(2) a part with a named standard package.
Plain functions: python3 -m tests.run_all test_land_second_read_1222"""
import json

from ecadlib import crosscheck as CC, librarian as L

DIMS = {"pitch": 1.27, "body_length": 4.9, "body_width": 3.9, "lead_span": 6.0}
PADS = [{"number": "", "x": s * 2.7, "y": 1.905 - 1.27 * i, "w": 1.55, "h": 0.6} for s in (-1, 1) for i in range(4)]


def run(pads, search=None):
    """crosscheck.run on an SOIC-8 read with the maker's land, the assistant's second read copying `pads`, then the release check."""
    dim = lambda n, v: {"name": n, "label": n, "min": "", "nom": str(v), "max": "", "unit": "mm"}
    second = {"package": {"name": "SOIC-8", "package_type": "gullwing", "pin_count": 8, "dims": [dim(n, v) for n, v in
                          [*DIMS.items(), ("terminal_length", 0.8), ("terminal_width", 0.41)]], "unresolved": [],
                          "pad_table_json": json.dumps({"unit": "mm", "view": "top", "y_axis": "up", "origin": "center", "pads": pads})},
              "pins": [{"num": str(i), "name": f"P{i}"} for i in range(1, 9)], "embedded_instructions": []}
    spec = {"name": "SOIC-8_3.9x4.9mm_P1.27mm", "package_type": "gullwing", "pin_count": 8, "terminal_length": {"nom": 0.8},
            "terminal_width": {"nom": 0.41}, "land": {"pad_length": 1.55, "pad_width": 0.6, "pad_center": 2.7},
            **{k: v if k == "pitch" else {"nom": v} for k, v in DIMS.items()}}

    class Reader:
        cfg, model, effort, assistant, results = {}, "m", "x", True, None

        def check_message(self, *a, **k):
            return {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps(second)}]}, "assistant"
    job = {"part": "XY1234", "package": None, "bom_package": None, "search_package": search, "data": None,
           "url": "http://example.com/x.pdf", "offset": None}
    res = {"spec": spec, "symbol": {"pins": [{"num": str(i), "name": f"P{i}"} for i in range(1, 9)]}, "sidecar": {}, "needs_review": []}
    cc = CC.run(Reader(), job, res, "m")
    return cc, L.read_confirmed(dict(res, cross_check=CC.built_from_read(cc)), job, ["footprint"])


def test_a_thermal_pad_only_the_second_read_drew_is_not_left_out():
    cc, out = run(PADS + [{"number": "9", "x": 0, "y": 0, "w": 2.4, "h": 3.1}])
    assert not out, (out, cc["status"])


def test_a_part_with_a_named_standard_package_stands_on_the_standard_land():
    """KiCad's own checked land can be built for it, so no second read is asked for the maker's; the record says the read's own
    pads were compared with nothing, and a footprint built from them would wait."""
    cc, out = run(PADS, "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")
    assert cc["status"] == "agreed" and cc["uncompared"] == ["pads"] and not out, cc


def test_control_two_equal_lands_release():
    assert run(PADS)[1]


def test_control_another_land_is_held():
    assert not run([dict(p, x=p["x"] * 1.1) for p in PADS])[1]


def _compared(spec, pads):
    first = CC.critical(dict(spec))
    second = CC.critical(dict(spec, pad_table={"unit": "mm", "view": "top", "y_axis": "up", "origin": "center", "pads": pads}))
    return CC.compare(first, second, "read")


def test_a_thermal_land_the_first_read_left_out_is_compared_as_built():
    """The first read missed the size of the maker's thermal land, so the package's own pad (2.4 x 3.1) is built. Seven of
    nine such lands agreed with a second read that drew another size (planted lands, 2026-12-22)."""
    spec = {"name": "HSOIC-8", "package_type": "gullwing", "pin_count": 8, "pitch": 1.27, "body_length": {"nom": 4.9},
            "body_width": {"nom": 3.9}, "lead_span": {"nom": 6.0}, "terminal_length": {"nom": 0.8}, "terminal_width": {"nom": 0.41},
            "exposed_pad": {"length": 3.1, "width": 2.4}, "land": {"pad_length": 1.55, "pad_width": 0.6, "pad_center": 2.7}}
    built = CC.land_pads(spec, whole=True)
    assert built and len(built) == 9 and len(CC.land_pads(spec)) == 8
    drawn = [{"number": n, "x": x, "y": -y, "w": w, "h": h} for n, x, y, w, h in built]
    big = max(drawn, key=lambda p: p["w"] * p["h"])
    assert "pads" in _compared(spec, drawn)["agreed"]
    other = [dict(p, w=p["w"] * 0.8, h=p["h"] * 0.8) if p is big else p for p in drawn]
    assert "pads" in [d["field"] for d in _compared(spec, other)["disagreed"]]
    assert "pads" in _compared(spec, [p for p in drawn if p is not big])["agreed"]      # (the package's sizes are compared)


def test_a_tab_is_no_thermal_pad_to_leave_out():
    """A tab's land is the maker's own, sized with the leads' (ZXT690BKTC): both reads' same three pads agree."""
    spec = {"name": "TO-252-3", "package_type": "gullwing", "pin_count": 3, "pitch": 2.286, "body_length": {"nom": 6.58},
            "body_width": {"nom": 6.1}, "lead_span": {"nom": 9.91}, "terminal_length": {"nom": 1.59},
            "terminal_width": {"nom": 0.783}, "tab": {"number": "2", "side": "R", "offset": 0, "width": {"nom": 5.33}},
            "pin_positions": [{"number": "1", "side": "L", "offset": -2.286}, {"number": "3", "side": "L", "offset": 2.286}],
            "land": {"pad_length": 2.6, "pad_width": 1.06, "pad_center": 3.275, "tab_length": 5.7, "tab_width": 5.632,
                     "tab_center": 3.275}}
    built = CC.land_pads(spec)
    assert built and len(built) == 3, built
