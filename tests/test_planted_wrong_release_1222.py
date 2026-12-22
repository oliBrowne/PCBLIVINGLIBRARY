"""Planted wrong reads must wait for a person (2026-12-22). A second read never reads the maker's land, so two reads
that agree on the package said nothing about the pads: a land scaled, pushed out or turned was released. The land is
now a number the footprint stands on: it is confirmed by the numbers the PDF's own land drawing prints, or it waits.
And a pin table headed for a sister part, or a second table on the page with other numbers, confirms no symbol."""
import copy

from ecadlib import crosscheck as CC, land_text as LT, librarian as L, pin_text as PT


def runs(*texts, page=6):
    return {page: [(x, y, t, 10.0, False, None) for t, x, y in texts]}


SO14 = {"name": "SOIC-14-16", "package_type": "gullwing", "pin_count": 14, "pitch": 1.27, "source": {"drawing": "DDB0014A"},
        "lead_span": {"min": 5.8, "max": 6.2}, "body_width": {"min": 3.8, "max": 4.0}, "body_length": {"min": 9.8, "max": 10},
        "terminal_length": {"min": 0.4, "max": 1.27}, "terminal_width": {"min": 0.31, "max": 0.51},
        "pin_positions": [{"number": n, "side": "L" if n < 9 else "R", "offset": round((n - 4.5 if n < 9 else 12.5 - n) * 1.27, 3)}
                          for n in range(1, 17) if n not in (2, 13)],
        "land": {"pad_length": 1.55, "pad_width": 0.6, "pad_center": 2.7}}
DRAWN = runs(("LAND PATTERN EXAMPLE", 230, 360), ("(5.4)", 306, 386), ("14X (1.55)", 184, 645), ("14X (0.6)", 178, 594),
             ("10X (1.27)", 185, 543), ("(R0.05)", 180, 427), ("(4.445)", 409, 565), ("0.07 MAX", 200, 245),
             ("DDB0014A", 60, 718), ("4222925/A 04/2016", 483, 168))


def land(**kw):
    s = copy.deepcopy(SO14)
    s["land"].update(kw)
    return s


def test_the_printed_land_confirms_a_row_part():
    v = LT.check_rows(DRAWN, SO14)
    assert v["status"] == "agreed" and v["page"] == 6, v


def test_a_wrong_land_is_not_confirmed():
    for name, s in {"scaled up": land(pad_length=1.705, pad_width=0.66, pad_center=2.97),
                    "scaled down": land(pad_length=1.395, pad_width=0.54, pad_center=2.43),
                    "longer": land(pad_length=1.95), "wider": land(pad_width=0.9), "pushed out": land(pad_center=2.9),
                    "turned": land(pad_length=0.6, pad_width=1.55),
                    "the gap for the centres": land(pad_center=3.475), "the span for the centres": land(pad_center=1.925),
                    "the end pin's place": land(pad_center=2.2225)}.items():
        assert LT.check_rows(DRAWN, s)["status"] == "unchecked", name


def test_another_packages_land_page_confirms_nothing():
    other = {6: [(x, y, t.replace("DDB0014A", "D0014A"), *r) for x, y, t, *r in DRAWN[6]]}
    assert LT.check_rows(other, SO14)["status"] == "unchecked"
    n = {6: [(x, y, t.replace("14X", "8X"), *r) for x, y, t, *r in DRAWN[6]]}
    assert LT.check_rows(n, SO14)["status"] == "unchecked"


def test_a_land_with_an_exposed_pad_or_a_tab_is_not_judged_here():
    assert LT.check_rows(DRAWN, dict(SO14, exposed_pad={"length": 2, "width": 2}))["status"] == "unchecked"
    assert LT.check_rows(DRAWN, dict(SO14, tab={"number": 15}))["status"] == "unchecked"


def _reader(cfg=None):
    class R:
        pass
    r = R()
    r.cfg = dict({"cross_check": "auto"}, **(cfg or {}))
    return r


def _run(spec, printed, via="assistant", same=True):
    """crosscheck.run with a second read that agrees on everything it is asked (never the land)."""
    keep = CC.second_read, CC.land_rows_printed, CC.standard_possible
    fields = ["package_type", "pin_count", "has_ep", "pitch", "body_length", "body_width", "lead_span", "terminal_length",
              "terminal_width", "pin_positions", "pins", "pin_names"]
    CC.second_read = lambda *a, **k: {"source": "second read", "via": via, "against": "second read", "status": "agreed",
                                      "compared": list(fields), "agreed": list(fields), "disagreed": [], "not_compared": []}
    CC.land_rows_printed = lambda job, res: printed
    CC.standard_possible = lambda *a, **k: False
    try:
        return CC.run(_reader(), {"data": None, "package": "SOIC-14-16"},
                      {"spec": spec, "symbol": {"pins": [{"num": "1", "name": "A"}, {"num": "3", "name": "B"}]}}, "m")
    finally:
        CC.second_read, CC.land_rows_printed, CC.standard_possible = keep


def test_two_reads_that_never_compared_the_land_do_not_release_it():
    cc = _run(SO14, None)
    assert cc["status"] == "self-checked" and not cc.get("agreeing_reads"), cc
    assert cc["uncompared"] == ["land"] and "land pattern" in CC.summary_line(cc), cc
    assert not L.read_confirmed({"cross_check": cc, "needs_review": []}, {}, ["footprint"])


def test_the_printed_land_keeps_the_release():
    cc = _run(SO14, {"status": "agreed", "page": 70})
    assert cc.get("agreeing_reads") == CC.AGREEING_READS and not cc.get("uncompared"), cc


def test_an_independent_second_read_does_not_vouch_for_the_land_either():
    cc = _run(SO14, None, via="api")
    assert cc["status"] == "self-checked" and cc["uncompared"] == ["land"], cc
    assert _run(SO14, {"status": "agreed", "page": 70}, via="api")["status"] == "agreed"


def test_a_read_with_no_land_of_its_own_is_released_as_before():
    s = {k: v for k, v in SO14.items() if k != "land"}
    assert _run(s, None).get("agreeing_reads") == CC.AGREEING_READS


def test_a_thermal_land_that_is_the_exposed_pad_needs_no_more():
    ep = {"length": {"nom": 1.5}, "width": {"nom": 1.8}}
    q = {"package_type": "qfn", "pin_count": 8, "pitch": 0.65, "exposed_pad": ep}
    assert "land" not in CC.build_fields(dict(q, land={"ep_across": 1.5, "ep_along": 1.8}))
    assert "land" in CC.build_fields(dict(q, land={"ep_across": 1.8, "ep_along": 2.16}))


ROWS = "1 VOUT Output\n{a} VSS Negative supply\n3 VIN+ Input\n4 VIN- Input\n{b} VDD Positive supply\n"
MINE, SISTER = ROWS.format(a=2, b=5), ROWS.format(a=5, b=2)
READ = [("1", "VOUT"), ("2", "VDD"), ("3", "VIN+"), ("4", "VIN-"), ("5", "VSS")]       # the sister's supplies


def test_a_second_table_on_the_page_with_other_numbers_is_a_doubt():
    page = f"Pin Functions MCP6001\n{MINE}\nPin Functions MCP6001R\n{SISTER}"
    for pins in (READ, [("1", "VOUT"), ("2", "VSS"), ("3", "VIN+"), ("4", "VIN-"), ("5", "VDD")]):
        v = PT.check({6: page}, pins, pin_count=5, blank=True)
        assert v["status"] == "unchecked" and v.get("doubt"), v


def test_the_same_table_printed_twice_is_none():
    page = f"Pin Functions MCP6001\n{MINE}\nPin Functions MCP6001\n{MINE}"
    assert PT.check({6: page}, [("1", "VOUT"), ("2", "VSS"), ("3", "VIN+"), ("4", "VIN-"), ("5", "VDD")])["status"] == "agreed"


def test_a_table_headed_for_a_sister_part_confirms_nothing():
    v = PT.check({6: f"Pin Functions MCP6001R\n{SISTER}"}, READ)
    assert v["status"] == "agreed"
    texts = {6: f"Pin Functions MCP6001R\n{SISTER}"}
    assert PT.sister_doubt(texts, v, "MCP6001T-I/OT")
    assert not PT.sister_doubt(texts, v, "MCP6001RT-I/OT")
    fam = {6: f"Pin Functions MCP6001, MCP6001R\n{SISTER}"}
    assert not PT.sister_doubt(fam, PT.check(fam, READ), "MCP6001T-I/OT")
    x = {6: f"Pin Functions MCP600x\n{SISTER}"}
    assert not PT.sister_doubt(x, PT.check(x, READ), "MCP6001T-I/OT")
    d = PT.check({1: "MCP6001R\nSOT-23-5"}, READ, figures=[(1, "VOUT 1\nVDD 2\nVIN+ 3\nVIN- 4\nVSS 5")])
    assert d["status"] == "agreed" and PT.sister_doubt({1: "MCP6001R\nSOT-23-5"}, d, "MCP6001T-I/OT")


def test_read_confirmed_asks_whose_table_it_is():
    keep = PT.check_pdf, PT.page_texts
    texts = {6: f"Pin Functions MCP6001R\n{SISTER}"}
    PT.check_pdf, PT.page_texts = (lambda *a, **k: PT.check(texts, READ)), (lambda *a, **k: texts)
    res = {"needs_review": [], "symbol": {"pins": [{"num": n, "name": m} for n, m in READ]}, "spec": {"pin_count": 5}}
    try:
        assert not L.read_confirmed(res, {"data": b"x", "part": "MCP6001T-I/OT"}, ["symbol"])
        assert L.read_confirmed(res, {"data": b"x", "part": "MCP6001RT-I/OT"}, ["symbol"])
    finally:
        PT.check_pdf, PT.page_texts = keep


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
