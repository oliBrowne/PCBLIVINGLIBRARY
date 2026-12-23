"""A land drawn with its outer span (Z, Y1) or inner gap (G) across the pad rows and no centre-to-centre C: the read
copies it as printed (land.pad_outer_span / pad_inner_gap) and ecadlib works out pad_center (datasheet.land_spans).
Free 30-part batch 2026-12-12: one read worked out M24512's TSSOP8 pad_center as (7.0 - 1.0) / 2, others left the
whole land out because the rules say never to compute (FUSB302 MLP-14 span 2.43 with 0.58 pads, AP63205 TSOT-26 Y1
3.199), so two reads of one part disagreed only on the sum.   python3 -m tests.run_all test_land_outer_span_1212"""
import copy

from ecadlib import datasheet as D
from tests import test_datasheet as TD


def spans(land):
    review = []
    return D.land_spans(land, review), review


def test_an_outer_span_gives_pad_center():
    land, review = spans({"pad_length": 0.58, "pad_width": 0.28, "pad_outer_span": 2.43})       # FUSB302 MLP-14
    assert land["pad_center"] == 0.925 and land["pad_outer_span"] == 2.43, land
    assert any(r.startswith("land: pad_center 0.925 mm worked out from pad_outer_span 2.43") for r in review), review
    assert not [r for r in review if r.startswith("land pattern:")], review
    land, _ = spans({"pad_length": 1.0, "pad_width": 0.45, "pad_outer_span": 7.0})              # M24512 TSSOP8
    assert land["pad_center"] == 3.0
    land, _ = spans({"pad_length": 1.1, "pad_width": 0.6, "pad_outer_span": 3.199})             # AP63205 TSOT-26 Y1
    assert land["pad_center"] == 1.0495


def test_an_inner_gap_gives_pad_center():
    land, review = spans({"pad_length": 1.5, "pad_width": 0.6, "pad_inner_gap": 3.9})           # SOIC-8: G 3.9
    assert land["pad_center"] == 2.7, land
    assert any("worked out from pad_inner_gap 3.9" in r and "+ pad_length" in r for r in review), review


def test_the_top_and_bottom_rows_get_their_own_span():
    land, _ = spans({"pad_length": 1.5, "pad_width": 0.3, "pad_outer_span": 10.4, "pad_outer_span_y": 10.4,
                     "pad_inner_gap_y": 7.4})                                                     # LQFP-64 10 x 10
    assert land["pad_center"] == 4.45 and land["pad_center_y"] == 4.45, land
    land, _ = spans({"pad_length": 1.5, "pad_width": 0.3, "pad_center": 4.45})
    assert "pad_center_y" not in land                 # no row span: footprint_gen uses pad_center for both


def test_pad_center_and_a_span_that_agree_are_fine():
    land, review = spans({"pad_length": 0.58, "pad_width": 0.28, "pad_center": 0.925, "pad_outer_span": 2.43})
    assert land["pad_center"] == 0.925 and review == [], review
    land, review = spans({"pad_length": 1.0, "pad_width": 0.45, "pad_center": 2.95, "pad_outer_span": 7.0})
    assert land["pad_center"] == 2.95 and review == [], review          # 0.05 mm apart: as printed to 0.05


def test_pad_center_and_a_span_that_disagree_keep_pad_center_with_a_review_line():
    land, review = spans({"pad_length": 0.58, "pad_width": 0.28, "pad_center": 1.215, "pad_outer_span": 2.43})
    assert land["pad_center"] == 1.215, land                             # never silently picked
    bad = [r for r in review if r.startswith("land pattern:")]
    assert len(bad) == 1 and "pad_center 1.215 mm" in bad[0] and "0.925" in bad[0] and "kept" in bad[0], review
    # a span and a gap that disagree, no pad_center: the span's is taken and the gap's named
    land, review = spans({"pad_length": 1.0, "pad_width": 0.45, "pad_outer_span": 7.0, "pad_inner_gap": 4.4})
    assert land["pad_center"] == 3.0 and any(r.startswith("land pattern:") and "pad_inner_gap 4.4" in r
                                             for r in review), review


def test_a_span_that_leaves_the_rows_touching_is_not_used():
    # C (2.2, TPD2E2U06's centre-to-centre) read as the outer span with 1.2 mm pads: pads 0.5 mm from centre would
    # overlap; nothing is worked out and the read is asked about it
    land, review = spans({"pad_length": 1.2, "pad_width": 0.6, "pad_outer_span": 2.2})
    assert "pad_center" not in land
    assert any(r.startswith("land pattern:") and "centre-to-centre" in r for r in review), review


def test_a_span_and_a_gap_give_the_pad_length_the_drawing_leaves_out():
    """Vishay IHLP-1616BZ (998 real-BOM replay 2026-12-22): outer span, gap and pad width printed, no length."""
    land, review = spans({"pad_width": 2.286, "pad_outer_span": 5.639, "pad_inner_gap": 1.930})
    assert land["pad_length"] == 1.8545 and abs(land["pad_center"] - 1.8923) < 0.001, land
    assert any("pad_length 1.8545 mm worked out from" in r for r in review) and not [r for r in review if r.startswith("land pattern:")], review
    for land in ({"pad_width": 2.3, "pad_outer_span": 1.93, "pad_inner_gap": 5.6}, {"pad_width": 2.3, "pad_outer_span": 2.0, "pad_inner_gap": 1.9},
                 {"pad_width": 2.3, "pad_center": 1.9, "pad_outer_span": 5.6, "pad_inner_gap": 1.9}):
        assert "pad_length" not in spans(land)[0], land


def test_a_span_without_pad_length_derives_nothing():
    land, review = spans({"pad_width": 0.28, "pad_outer_span": 2.43})
    assert land == {"pad_width": 0.28, "pad_outer_span": 2.43} and review == []
    # the read's own check names what is missing and why the span did not count
    spec = {"package_type": "qfn", "land": land, "body_length": {"nom": 2.5}, "body_width": {"nom": 2.5}}
    msg = land_message(spec)
    assert msg and "pad_outer_span gives pad_center only with pad_length" in msg, msg
    assert "not pad_length, pad_center" in msg, msg
    msg = land_message(dict(spec, land={"pad_outer_span": 2.43}))
    assert msg and "land gives pad_outer_span but not pad_length, pad_width, pad_center" in msg, msg


def land_message(spec):
    """The 'land gives X but not Y' line of the read's sanity checks for this spec."""
    review = []
    D.sanity(spec, review)
    return next((r for r in review if r.startswith("land pattern: land gives")), None)


def fusb302(land, unresolved=()):
    """FUSB302's MLP-14 read over MCP: the package drawing, and its land as the land drawing prints it."""
    ext = copy.deepcopy(TD.GOOD)
    f, dim = "MLP14 2.5x2.5 package outline", TD.dim
    ext["package"].update(
        name="MLP-14_2.5x2.5mm_P0.5mm", description="FUSB302 MLP-14", pin_count=14,
        pitch=dim("e", None, 0.5, None, figure=f),
        body_length=dim("D", 2.45, 2.5, 2.55, figure=f), body_width=dim("E", 2.45, 2.5, 2.55, figure=f),
        terminal_length=dim("L", 0.35, 0.4, 0.45, figure=f), terminal_width=dim("b", 0.2, 0.25, 0.3, figure=f),
        height_max=dim("A", None, None, 0.6, figure=f), pins_left_right=4, pins_top_bottom=3, exposed_pad=None,
        drawing="MLP14A", land=land, unresolved=list(unresolved))
    ext["pin_table"] = dict(ext["pin_table"], rows=14)
    ext["pins"] = [TD.pin(i, f"P{i}", "io") for i in range(1, 15)]
    return D.process(ext, "FUSB302BMPX", "https://x.example/ds.pdf")


def test_a_whole_read_with_the_outer_span_builds_the_same_land_as_one_with_pad_center():
    span = fusb302({"pad_length": 0.58, "pad_width": 0.28, "pad_center": None, "pad_outer_span": 2.43})
    assert span["spec"]["land"]["pad_center"] == 0.925, span["spec"]["land"]
    worked = [r for r in span["needs_review"] if r.startswith("land: pad_center 0.925 mm worked out")]
    assert len(worked) == 1, span["needs_review"]
    given = fusb302({"pad_length": 0.58, "pad_width": 0.28, "pad_center": 0.925})
    # two reads of one drawing, one that did the sum and one that copied the span, now agree on every pad
    assert {k: v for k, v in span["spec"]["land"].items() if k != "pad_outer_span"} == given["spec"]["land"]
    assert [r for r in span["needs_review"] if r not in worked] == given["needs_review"]
    assert not any("land gives" in r for r in span["needs_review"]), span["needs_review"]


def test_a_whole_read_with_a_span_and_a_gap_needs_no_pad_length():
    got = fusb302({"pad_length": None, "pad_width": 0.28, "pad_center": None, "pad_outer_span": 2.43, "pad_inner_gap": 1.27},
                  ["land.pad_length"])
    assert got["spec"]["land"]["pad_length"] == 0.58 and not got["spec"].get("unresolved"), got["spec"]
    for doubt in ("pad_length: the two pads differ, 0.75 and 0.41 mm", "land.pad_length: 0.7 in one view, 0.58 in another"):
        got = fusb302({"pad_length": None, "pad_width": 0.28, "pad_center": None, "pad_outer_span": 2.43, "pad_inner_gap": 1.27}, [doubt])
        assert got["spec"].get("unresolved") == [doubt], got["spec"].get("unresolved")


def test_a_read_that_gave_only_a_span_is_not_called_landless():
    # the hold for a land page the read ignored: a span is the land read, so the sanity line above says what is missing
    spec = {"package_type": "qfn", "land": {"pad_outer_span": 2.43, "pad_width": 0.28}}
    assert D.land_unread(spec, [12]) is None
    assert D.land_unread({"package_type": "qfn", "land": {}}, [12])


def test_the_footprint_command_builds_the_printed_span_too():
    # audit 2026-12-21, DS7: `ecadlib footprint gen` and the web preview drew IPC pads for such a land, without a word
    import contextlib, io, json, tempfile
    from pathlib import Path
    from ecadlib import footprint_gen as F, sexpr
    dim = lambda v, t: {"min": round(v - t, 3), "nom": v, "max": round(v + t, 3)}
    spec = {"name": "SOIC-8-T", "package_type": "gullwing", "pin_count": 8, "pitch": 1.27, "lead_span": dim(6.0, .2),
            "body_width": dim(3.9, .1), "body_length": dim(4.9, .1), "terminal_width": dim(.41, .08), "terminal_length": dim(.8, .3)}
    pad1 = lambda land: next((p["x"], p["y"], p["w"], p["h"]) for p in sexpr.pads(sexpr.parse(F.build(dict(spec, land=land))[0]))
                             if p["number"] == "1")
    sizes = {"pad_length": 1.5, "pad_width": 0.6}
    want = pad1(dict(sizes, pad_center=2.7))
    assert pad1(dict(sizes, pad_outer_span=6.9)) == want == pad1(dict(sizes, pad_inner_gap=3.9)) and want[0] == -2.7, want
    assert F.land_lacks({"land": sizes}) == "land: no pad_center, so the pads are IPC-7351B's and not this land's"
    for land in (dict(sizes, pad_center=2.7), dict(sizes, pad_outer_span=6.9), {"ep_across": 2.0, "ep_along": 3.0}, None):
        assert F.land_lacks({"land": land}) == "", land
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "s.json"
        f.write_text(json.dumps(dict(spec, land=sizes)), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            F.main(["gen", str(f), "-o", d])
        assert "WARN land: no pad_center" in out.getvalue(), out.getvalue()
