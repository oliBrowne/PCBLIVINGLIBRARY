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


# ---------------------------------------------------------------- independent review 2026-12-09
def tried():
    """What the librarian tried for the last _run's part (a datasheet hold says why there)."""
    return " ".join(str(t) for t in (_run.item.get("librarian") or {}).get("tried") or ())


def strict(v, sch):
    """v with every key the strict output schema requires and v leaves out set to null, as a model's answer is."""
    for alt in sch.get("anyOf") or ():
        t = alt.get("type")
        t = t if isinstance(t, list) else [t]
        if isinstance(v, dict) and "object" in t or isinstance(v, list) and "array" in t:
            sch = alt
    if isinstance(v, dict):
        props = sch.get("properties") or {}
        for k in sch.get("required") or ():
            v.setdefault(k, None)
        for k, x in v.items():
            if k in props:
                strict(x, props[k])
    elif isinstance(v, list) and isinstance(sch.get("items"), dict):
        for x in v:
            strict(x, sch["items"])
    return v


def _bad_layouts(make):
    """A DIP's pins misread in ways that put pads where the part has none: dip_axis took each as a plain DIP (the
    columns 7.62 mm apart, 2.54 mm pitch, numbered down one and back up the other), so a blank read of it was built
    with KiCad's pads at the read's places."""
    n = 16
    top = (n // 2 - 1) * 2.54
    out = {}
    for why, upd in (("the second column a pitch low", {"y": top + 2.54}), ("half a pitch apart", {"y": top + 1.27}),
                     ("the second column runs up from the top", {"y": 0})):
        s = make(n)
        s["pad_table"]["arrays"][1].update(upd)
        out[why] = s
    s = make(n)                                       # pin 1 top right, down that column, back up the left one: the
    s["pad_table"]["arrays"][0]["x"], s["pad_table"]["arrays"][1]["x"] = 7.62, 0     # bottom view, copied unmirrored
    out["mirror image"] = s
    s = make(n)                                       # y down coordinates said to run up: the mirror image again
    s["pad_table"]["y_axis"] = "up"
    out["y axis the wrong way"] = s
    return out


def rotated(n=16, make=quiet):
    """A right DIP turned a quarter: pin 1 bottom left, along the bottom row to the right, back along the top row."""
    s = make(n)
    w = (n // 2 - 1) * 2.54
    s["pad_table"]["arrays"] = [{"count": n // 2, "x": 0, "y": 7.62, "dx": 2.54, "dy": 0, "first_number": 1},
                                {"count": n // 2, "x": w, "y": 0, "dx": -2.54, "dy": 0, "first_number": n // 2 + 1}]
    s["pad_table"]["body"] = {"x1": -0.9, "y1": 0.635, "x2": w + 0.9, "y2": 6.985}
    return s


def sized(n=16):
    """The holes-unread read (the path main already had): sizes of the model's own, the drill listed as not printed."""
    s = blank_dip(n)
    s["pad_table"]["default_pad"].update(d=1.5, drill=0.9)
    return s


def test_misread_dip_layouts_are_no_plain_dip():
    for make in (quiet, blank_dip, sized):
        for why, s in _bad_layouts(make).items():
            assert D.standard_dip_holes(s) is None, (make.__name__, why)
        assert D.standard_dip_holes(make(16)), make.__name__
        assert D.standard_dip_holes(rotated(16, make)), make.__name__    # a quarter turn is still the same DIP
    for why, s in _bad_layouts(sized).items():
        assert not D.dip_table(s), why
        assert D.tht_holes_unread(s), why                                 # held: the read's holes are a guess


def test_misread_dip_layouts_fail_the_reads_own_check():
    for why, s in _bad_layouts(quiet).items():
        ext = dip_ext(16)
        ext["package"]["pad_table"] = s["pad_table"]
        res = D.process(ext, "XAM26LS31CN", "https://x.example/ds.pdf")
        assert DR.assess(res)[0] != "ok", (why, res["needs_review"])


@lite
def test_a_body_through_a_blank_dips_holes_is_held(tmp_path, monkeypatch):
    """review 2026-12-09: the librarian asked body_on_holes of the blank read, which it cannot lay out (no size), so a
    body edge through a row of holes was never seen; it is asked of the pads that will be built"""
    pins = [(str(i), f"P{i}") for i in range(1, 17)]
    row = {"src_description": "IC LINE DRIVER 16DIP", "src_manufacturer": "Acme"}
    s = quiet(16)
    s["pad_table"]["body"] = {"x1": 0.635, "y1": 0, "x2": 6.985, "y2": 17.78}    # the body's ends on the end rows
    assert D.body_on_holes(D.standard_dip_holes(s))
    status, fp, holds = _run(tmp_path, monkeypatch, s, pins, "", "", "XAM26LS31CN", row)
    assert not fp and "body outline read runs through a row of pin holes" in tried(), (status, fp, tried())


def test_a_blank_dip_whose_pages_print_a_land_is_held():
    """review 2026-12-09: KiCad's DIP pads stand in only for a land the datasheet does not print; a blank table from
    a read whose pages print one (ds_route.land_pages) missed it"""
    s = quiet(16)
    line = D.dip_land_unread(s, [9])
    assert line and line.startswith("no footprint: ") and "page 9" in line, line
    assert D.dip_land_unread(s, []) is None and D.dip_land_unread(s, None) is None
    assert D.dip_land_unread(blank_dip(16), [9]) is None                       # the read says the holes are not printed
    assert D.dip_land_unread(sized(16), [9]) is None
    assert D.dip_land_unread(quiet(16, drill={"nom": 0.9}), [9]) is None       # no DIP pads stand in


@lite
def test_the_librarian_holds_a_blank_dip_whose_pages_print_a_land(tmp_path, monkeypatch):
    from ecadlib import librarian as L
    put = L.Run.put_datasheet

    def with_land(self, st, res, *a, **k):
        res["sidecar"]["land_pages"] = [9]
        return put(self, st, res, *a, **k)
    monkeypatch.setattr(L.Run, "put_datasheet", with_land)
    pins = [(str(i), f"P{i}") for i in range(1, 17)]
    row = {"src_description": "IC LINE DRIVER 16DIP", "src_manufacturer": "Acme"}
    status, fp, holds = _run(tmp_path, monkeypatch, quiet(16), pins, "", "", "XAM26LS31CN", row)
    assert not fp and "recommended land (page 9)" in tried(), (status, fp, tried())


def test_only_a_custom_table_is_taken_as_blank():
    """review 2026-12-09: a connector's datasheet prints its holes; a connector read with none is a misread"""
    assert D.standard_dip_holes(quiet(16, package_type="connector")) is None
    assert D.standard_dip_holes(blank_dip(16, package_type="connector"))     # holes said unread: as before


def test_copper_or_a_slot_of_the_reads_own_is_a_size():
    """review 2026-12-09: polygon copper or a slot's height is the read's own; the table is not blank"""
    s = quiet(16)
    s["pad_table"]["arrays"][0]["polygon"] = [{"x": -0.8, "y": -0.3}, {"x": -0.3, "y": -0.8}, {"x": 0.3, "y": -0.8},
                                              {"x": 0.8, "y": -0.3}, {"x": 0.8, "y": 0.3}, {"x": 0.3, "y": 0.8},
                                              {"x": -0.3, "y": 0.8}, {"x": -0.8, "y": 0.3}]
    assert D.standard_dip_holes(s) is None
    s = quiet(16)
    s["pad_table"]["default_pad"]["drill_h"] = 1.2
    assert D.standard_dip_holes(s) is None


def test_a_row_with_no_type_is_never_taken_as_through_hole():
    """review 2026-12-09: one row typed through-hole made the other, typeless one through-hole too"""
    s = quiet(16)
    s["pad_table"]["default_pad"] = {}
    s["pad_table"]["arrays"][0]["type"] = "tht"
    assert D.standard_dip_holes(s) is None
    s["pad_table"]["arrays"][1]["type"] = "tht"
    assert D.standard_dip_holes(s)                                            # both rows say so
    assert D.standard_dip_holes(quiet(16))                                    # rows inherit the default's type


def test_wide_leads_in_any_form_refuse_the_08_mm_hole():
    """review 2026-12-09: a one-sided, list or toleranced lead width slipped past the wide-lead guard"""
    for tw in ({"max": 0.9}, [0.9, 1.0], {"nom": 0.5, "tol": 0.3}, 0.9, {"min": 0.9, "max": 1.0}):
        assert D.standard_dip_holes(quiet(16, terminal_width=tw)) is None, tw
    for tw in ({"min": 0.38, "max": 0.53}, [0.38, 0.53], 0.46, None, {"label": "b"}):
        assert D.standard_dip_holes(quiet(16, terminal_width=tw)), tw


def test_the_one_part_cli_says_the_dip_pads_are_kicads():
    """review 2026-12-09: `ecadlib datasheet` writes the read as read, with no hole or pad size, and its review said
    nothing, so `footprint gen` on that file failed with no warning; it now says where the pads come from"""
    import contextlib
    import io
    import os
    import tempfile
    from pathlib import Path
    from unittest import mock
    with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-test"}), \
            mock.patch.object(D.requests, "post", TD.fake_post(TD.message(strict(dip_ext(16), D.output_schema())))):
        f = Path(d) / "ds.pdf"
        f.write_bytes(TD.PDF)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            D.main([str(f), "--part", "XAM26LS31CN", "-o", d])
        said = out.getvalue()
        assert "DIP holes: the datasheet prints no hole size" in said and "footprint gen" in said, said
