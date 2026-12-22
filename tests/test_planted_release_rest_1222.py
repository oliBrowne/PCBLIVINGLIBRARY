"""Planted wrong reads that two agreeing reads or the PDF's text still released once the maker's land needed a second
copy (2026-12-22): a DPAK's tab, left out of the comparison as if it were a thermal pad; a thermal land bigger or
smaller than the exposed pad on a read that gives no land for its leads; a pin table headed for a sister part."""
import copy

from ecadlib import crosscheck as CC, footprint_gen as FG, librarian as L, pin_sources as PS, pin_text as PT
from tests.test_pin_sources_1209 import _pdf

R = lambda a, b: {"min": a, "max": b}
DPAK = {"name": "TO-252-2", "package_type": "gullwing", "pin_count": 3, "pitch": 4.78, "body_length": R(6.35, 6.73),
        "body_width": R(5.97, 6.22), "lead_span": R(9.4, 10.41), "terminal_length": R(1.4, 1.78), "terminal_width": R(0.64, 0.89),
        "pin_positions": [{"number": "1", "side": "L", "offset": -2.39}, {"number": "2", "side": "L", "offset": 2.39}],
        "tab": {"number": "3", "side": "R", "offset": 0, "width": R(5.004, 5.6), "length": R(5.21, 5.5)},
        "land": {"pad_length": 2.4, "pad_width": 1.3, "pad_center": 5.0, "tab_length": 6.5, "tab_width": 6.2, "tab_center": 2.95}}


def _land(spec, **kw):
    s = copy.deepcopy(spec)
    s["land"].update(kw)
    return s


def _copied(spec):
    """The land as a second read copies it: every pad's place and size, no numbers."""
    return [("",) + tuple(p[1:]) for p in CC.built_layout(FG.build(spec)[0])]


def test_a_tab_is_compared_with_the_second_reads_copy_of_the_land():
    seen = _copied(DPAK)
    assert CC.land_alike(CC.land_pads(DPAK), seen)[0]
    for name, kw in {"turned": {"tab_length": 6.2, "tab_width": 6.5}, "1 mm off": {"tab_center": 1.95},
                     "0.4 mm bigger": {"tab_length": 6.9, "tab_width": 6.6}}.items():
        assert not CC.land_alike(CC.land_pads(_land(DPAK, **kw)), seen)[0], name


def test_a_thermal_pad_the_land_does_not_size_is_still_left_out():
    ep = {k: v for k, v in DPAK.items() if k != "tab"}
    ep.update(pin_count=8, pitch=1.27, pin_positions=None, exposed_pad={"length": R(3.0, 3.2), "width": R(2.2, 2.4)},
              body_length=R(4.8, 5.0), body_width=R(3.8, 4.0), lead_span=R(5.8, 6.2), terminal_length=R(0.4, 1.27),
              terminal_width=R(0.31, 0.51), land={"pad_length": 1.55, "pad_width": 0.6, "pad_center": 2.7})
    assert len(CC.land_pads(ep)) == 8 and len(_copied(ep)) == 9
    assert CC.land_alike(CC.land_pads(ep), _copied(ep))[0]


def test_a_thermal_land_of_its_own_size_on_a_read_with_no_lead_land_waits():
    q = {"package_type": "qfn", "pin_count": 8, "pitch": 0.65, "exposed_pad": {"length": {"nom": 1.5}, "width": {"nom": 1.8}}}
    same, other = dict(q, land={"ep_across": 1.5, "ep_along": 1.8}), dict(q, land={"ep_across": 1.8, "ep_along": 2.16})
    assert "land" not in CC.build_fields(q) and "land" not in CC.build_fields(same)       # the exposed pad is compared
    fields = CC.build_fields(other)
    assert "land" in fields
    second = {"source": "second read", "status": "agreed", "compared": [f for f in fields if f != "land"], "agreed": []}
    assert CC.uncompared({"build": fields}, [second]) == ["land"]
    # with the leads' land too it is one land, compared whole
    whole = dict(other, land=dict(other["land"], pad_length=0.6, pad_width=0.3, pad_center=1.4))
    assert "land" not in CC.build_fields(whole)


MINE = [("1", "VOUT"), ("2", "VSS"), ("3", "VIN+"), ("4", "VIN-"), ("5", "VDD")]
SISTER = [("1", "VOUT"), ("2", "VDD"), ("3", "VIN+"), ("4", "VIN-"), ("5", "VSS")]        # the supplies the other way round
SAYS = {"VOUT": "Output", "VSS": "Negative supply", "VIN+": "Input", "VIN-": "Input", "VDD": "Positive supply"}


def _sheet(title, pins):
    rows = [(50, 700, 10, title)]
    for k, (n, name) in enumerate(pins):
        rows += [(50, 668 - 16 * k, 10, n), (100, 668 - 16 * k, 10, name), (180, 668 - 16 * k, 10, SAYS[name])]
    return _pdf([(50, 700, 10, "Operational amplifiers of the MCP600x family")], rows)


def _released(pdf, part, pins):
    res = {"needs_review": [], "symbol": {"pins": [{"num": n, "name": m} for n, m in pins]}, "spec": {"pin_count": 5}}
    return bool(L.read_confirmed(res, {"data": pdf, "part": part}, ["symbol"]))


def test_a_table_headed_for_a_sister_part_alone_releases_no_symbol():
    for title in ("Pin Functions MCP6001R", "TABLE 3-1: MCP6001R SOT-23-5", "MCP6001R"):
        assert not _released(_sheet(title, SISTER), "MCP6001T-I/OT", SISTER), title
        assert _released(_sheet(title, SISTER), "MCP6001RT-I/OT", SISTER), title


def test_a_heading_that_names_the_part_or_no_part_of_the_series_is_no_doubt():
    for title in ("Pin Functions MCP6001", "Pin Functions MCP6001, MCP6001R", "Pin Functions MCP600x", "Pin Functions"):
        assert _released(_sheet(title, MINE), "MCP6001T-I/OT", MINE), title


def test_a_sister_parts_drawing_is_a_doubt():
    texts = {1: "MCP6001R\nSOT-23-5"}
    v = {"status": "agreed", "page": 1, "above": "", "pins": 5}
    assert PT.sister_doubt(texts, v, "MCP6001T-I/OT") and not PT.sister_doubt(texts, v, "MCP6001RT-I/OT")
    assert not PT.sister_doubt(texts, v, None) and not PT.sister_doubt(texts, dict(v, status="unchecked"), "MCP6001T-I/OT")


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
