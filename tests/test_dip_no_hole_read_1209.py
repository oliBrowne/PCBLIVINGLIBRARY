"""A plain DIP read that gives the pins' places and no hole or pad size anywhere is built with KiCad's DIP pads, as a
read that lists the holes as unread already is (datasheet.standard_dip_holes). 110-part stand-in 2026-12-09 on main
714b184: AM26LS31CN and UCC1895J, whose TI drawings (N 4040049/E, J 4040083/F) print the body and the leads but no
hole, were read with every size left blank and nothing listed as unresolved, since nothing printed was unreadable.
standard_dip_holes wanted the read to say the holes were missing, so the read's own check build failed ("no size"),
the read was judged failed and the part held. A table with no hole or pad size at all holds none of the datasheet's,
whatever the read lists; a table with any size of its own is still the read's, as before."""
import copy

from ecadlib import datasheet as D, ds_route as DR, footprint_adv as FA
from tests import test_datasheet as TD
from tests.fixtures_lite import lite
from tests.test_heldout_fixes1113 import blank_dip
from tests.test_tab_dip_release_1208 import _run


def quiet(n=16, unit="mm", **kw):
    """AM26LS31CN's read: two columns of n/2 through-hole pins 7.62 mm apart at 2.54 mm, no size anywhere, nothing
    unresolved."""
    return blank_dip(n, unit, **dict(dict(unresolved=[]), **kw))


def built_holes(spec):
    return {(p["w"], p["h"], tuple(p["drill"])) for p in FA.table_layout(spec)[0]}


def test_a_dip_read_with_no_size_and_nothing_unresolved_takes_kicads_dip_pads():
    for s in (quiet(16), quiet(20), quiet(8, unit="in"), quiet(16, unresolved=["height_max"])):
        out = D.standard_dip_holes(s)
        assert out, (s["name"], s["unresolved"])
        assert built_holes(out) == {(1.6, 1.6, (0.8, 0.8))}, built_holes(out)
        assert "d" not in s["pad_table"]["default_pad"] and "drill" not in s["pad_table"]["default_pad"]  # read unchanged
        assert D.tht_holes_unread(s) is None and D.tht_copper_unread(s) is None and DR.unread_copper(s) == []


def test_a_hole_the_read_gives_or_a_size_of_its_own_is_still_the_reads():
    assert D.standard_dip_holes(quiet(16, drill={"nom": 0.9})) is None       # a hole the read gives: the datasheet's
    s = quiet(16)
    s["pad_table"]["default_pad"]["d"] = 1.5                                  # a pad size of its own, no hole: not blank
    assert D.standard_dip_holes(s) is None
    s = quiet(16)
    s["pad_table"]["arrays"][0]["drill"] = 0.9                                # one column's holes printed
    assert D.standard_dip_holes(s) is None


def test_blank_tables_that_are_no_plain_dip_are_not_given_dip_pads():
    s = quiet(16)
    s["pad_table"]["arrays"][1]["x"] = 12.0                                   # rows 12 mm apart: no DIP
    assert D.standard_dip_holes(s) is None
    s = quiet(16)
    s["pad_table"]["default_pad"] = {"type": "smd"}                           # an SMD gull-wing DIP
    assert D.standard_dip_holes(s) is None
    s = quiet(16)
    s["pad_table"]["default_pad"] = {}                                        # no type: never guessed through-hole
    assert D.standard_dip_holes(s) is None
    assert D.standard_dip_holes(quiet(16, package_type="gullwing")) is None   # not a table the builder draws
    one = quiet(8)
    one["pad_table"]["arrays"] = [{"count": 8, "x": 0, "y": 0, "dx": 0, "dy": 2.54, "first_number": 1}]
    assert D.standard_dip_holes(one) is None                                  # one row: a header, not a DIP
    assert D.standard_dip_holes(quiet(16, terminal_width={"min": 0.9, "max": 1.0})) is None   # too wide for 0.8 mm


def dip_ext(n=16):
    """AM26LS31CN's answer as the reader gets it: the custom pad table above, the body and leads from the drawing,
    nothing unresolved."""
    ext = copy.deepcopy(TD.INCH)
    ext["package"].update(
        name=f"DIP-{n}_W7.62mm", description=f"{n}-pin plastic DIP, 300 mil", package_type="custom", pin_count=n,
        pitch=TD.dim("e", None, 2.54, None), body_length=TD.dim("A", 18.92, None, 19.69),
        body_width=TD.dim("E1", 6.10, None, 6.60), lead_span=TD.dim("E", 7.62, None, 8.26), terminal_length=None,
        terminal_width=TD.dim("b", 0.38, None, 0.53), height_max=TD.dim("A1", None, None, 5.08),
        pad_table=quiet(n)["pad_table"], drill=None, unresolved=[], drawing="N (R-PDIP-T**)")
    ext["pin_table"] = dict(ext["pin_table"], rows=n)
    ext["pins"] = [TD.pin(i, f"P{i}", "io", "left" if i <= n // 2 else "right") for i in range(1, n + 1)]
    return ext


def test_the_reads_own_check_builds_it_as_the_librarian_will():
    res = D.process(dip_ext(16), "XAM26LS31CN", "https://x.example/ds.pdf")
    bad = [r for r in res["needs_review"] if "build failed" in r or "check_pad_table failed" in r]
    assert not bad, bad
    assert DR.assess(res)[0] != "failed", (DR.assess(res), res["needs_review"])
    assert "d" not in res["spec"]["pad_table"]["default_pad"]                 # the read's spec is left as read
    # a blank table that is no plain DIP still fails its build, as before
    ext = dip_ext(16)
    ext["package"]["pad_table"]["arrays"][1]["x"] = 12.0
    res = D.process(ext, "XAM26LS31CN", "https://x.example/ds.pdf")
    assert any("build failed" in r for r in res["needs_review"]), res["needs_review"]


@lite
def test_the_librarian_builds_it_with_kicads_dip_pads(tmp_path, monkeypatch):
    pins = [(str(i), f"P{i}") for i in range(1, 17)]
    row = {"src_description": "IC LINE DRIVER 16DIP", "src_manufacturer": "Acme"}
    status, fp, holds = _run(tmp_path, monkeypatch, quiet(16), pins, "", "", "XAM26LS31CN", row)
    assert fp and fp.startswith("datasheet"), (status, fp, holds)
    review = [str(r) for r in (_run.item.get("librarian") or {}).get("review") or []]
    assert any("KiCad's DIP hole and pad (0.8 mm / 1.6 mm)" in r for r in review), review
    assert status == "held", holds                                            # a person checks the maker's hole
    # the same table with no plain DIP's rows: not built, as before
    s = quiet(16)
    s["pad_table"]["arrays"][1]["x"] = 12.0
    status, fp, holds = _run(tmp_path, monkeypatch, s, pins, "", "", "XAM26LS31CN", row)
    assert not fp, (status, fp, holds)
