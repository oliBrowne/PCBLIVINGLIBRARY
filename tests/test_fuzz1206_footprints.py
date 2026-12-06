"""2026-12-06 property-based hunt (footprint generation): counterexamples found by fuzzing, as plain regression tests.
Run:  python3 -m tests.run_all test_fuzz1206_footprints"""
import copy, json
from pathlib import Path

from tests.fixtures_lite import lite  # noqa: F401  (the suite's convention)

ROOT = Path(__file__).resolve().parent.parent


def _spec(name):
    return json.loads((ROOT / "ecadlib/package_specs" / f"{name}.json").read_text(encoding="utf-8"))


def _refused(spec, *words):
    """The spec passes the schema and build() refuses it with the project's ValueError naming every word."""
    from ecadlib import footprint_gen as FG
    FG.validate(spec)
    try:
        FG.build(copy.deepcopy(spec))
    except ValueError as e:
        assert all(w in str(e) for w in words), str(e)
        return
    raise AssertionError("built: " + json.dumps(spec)[:300])


def test_nominal_outside_its_min_max_is_refused():
    """{"min": 2.3, "nom": 100, "max": 2.9} passes the schema, and sanity() looked at min and max only while the
    builders draw the body (and the exposed pad, the tab) from nom: a D_SMA with body_width nom 100 was written with a
    100 mm body and courtyard and no error; nom 1e6 never came back (the checker walked a 1 km silk line)."""
    from ecadlib import footprint_gen as FG
    sma = _spec("D_SMA")
    for nom in (100, 30, 1e6, 0.01):
        _refused(dict(sma, body_width={"min": 2.3, "nom": nom, "max": 2.9}), "body_width", "nom")
    qfn = _spec("QFN-16-1EP_3x3mm_P0.5mm_EP1.75x1.75mm")
    _refused(dict(qfn, exposed_pad={"length": {"min": 1.65, "nom": 0.5, "max": 1.85}, "width": {"min": 1.65, "max": 1.85}}),
             "exposed_pad.length", "nom")
    sot = _spec("SOT-223-3_TabPin2")
    _refused(dict(sot, tab=dict(sot["tab"], width={"min": 2.9, "nom": 9.0, "max": 3.1})), "tab.width", "nom")
    for name in ("D_SMA", "QFN-16-1EP_3x3mm_P0.5mm_EP1.75x1.75mm", "SOT-223-3_TabPin2", "SOT-23", "LQFP-48_7x7mm_P0.5mm"):
        assert FG.sanity(_spec(name)) == [], name                       # the shipped specs still build
    ok = dict(sma, body_width={"min": 2.3, "nom": 2.3, "max": 2.9})        # nom on a bound is in range
    assert FG.sanity(ok) == []


def test_land_typed_in_mils_is_refused():
    """sanity() refuses a body, span or terminal over 60 mm ("looks like mils") but never looked at the maker's land,
    which becomes copper as given: a 0603 LED with land.pad_center 1000 (or 61, 39.37 mil for 1 mm typed as mm twice
    over) was written with its two pads a metre apart and no error from the generator or the checker."""
    from ecadlib import footprint_gen as FG
    led = _spec("LED_0603_1608Metric")
    for land in ({"pad_length": 1.5, "pad_width": 0.5, "pad_center": 1000.0},
                 {"pad_length": 0.8, "pad_width": 61, "pad_center": 0.8},
                 {"pad_length": 1e12, "pad_width": 0.8, "pad_center": 0.8}):
        _refused(dict(led, land=land), "land", "mils")
    qfn = _spec("QFN-16-1EP_3x3mm_P0.5mm_EP1.75x1.75mm")
    _refused(dict(qfn, land={"ep_across": 175, "ep_along": 175}), "land.ep_across", "mils")
    _refused(dict(qfn, land={"pad_length": 0.8, "pad_width": 0.25, "pad_center": 1.45, "pad_center_y": 145}), "land.pad_center_y")
    ok = dict(led, land={"pad_length": 0.8, "pad_width": 0.8, "pad_center": 0.8})
    FG.validate(ok)
    assert not FG.shorts(FG.build(ok)[1])


def _table(pads=None, **spec):
    t = {"unit": "mm", "y_axis": "down",
         "pads": pads if pads is not None else [{"number": 1, "x": 0, "y": 0, "w": 1.0, "h": 0.8},
                                                {"number": 2, "x": 2, "y": 0, "w": 1.0, "h": 0.8}]}
    return {"name": "CONN_X", "package_type": "custom", "pad_table": t, **spec}


def test_header_and_table_sizes_are_bounded():
    """The header, connector and custom builders had none of the 60 mm limits the other families have: a pin header
    typed in mils (pitch 100, drill 40) was written 100 mm a pin, clean; courtyard_excess 1e9 gave a two-million-km
    courtyard, clean; and a body of 100 m or a pitch of 1e300 never came back (the silk clipper walks the outline in
    0.05 mm steps)."""
    from ecadlib import footprint_gen as FG
    hdr = {"name": "PinHeader_1x04", "package_type": "pin_header", "rows": 4, "pitch": 2.54}
    FG.validate(hdr)
    assert len(FG.build(hdr)[1]["pads"]) == 4
    _refused(dict(hdr, pitch=100, drill={"nom": 40}), "pitch", "mils")
    _refused(dict(hdr, pitch=1e300, drill={"nom": 1.0}), "pitch", "mils")
    _refused(dict(hdr, body_length={"nom": 1e5}, body_width={"nom": 5}), "mm across")
    _refused(dict(hdr, mount="smd", lead_span={"nom": 1e5}), "mm across")
    _refused(dict(hdr, mount="smd", land={"pad_length": 3, "pad_width": 1, "pad_center": 1e6}), "mm across")
    _refused(_table(courtyard_excess=1e9), "courtyard_excess")
    _refused(_table(body_length={"nom": 1e6}, body_width={"nom": 5}), "mm across")
    big = _table()
    big["pad_table"]["body"] = {"x1": -1e7, "y1": -1, "x2": 1e7, "y2": 1}
    _refused(big, "mm across")
    _refused({"name": "BGA-4", "package_type": "bga", "rows": 2, "cols": 2, "pitch": 0.5, "body_length": {"nom": 1.5},
              "body_width": {"nom": 1.5}, "ball_diameter": {"nom": 0.3}, "courtyard_excess": 1e9}, "courtyard_excess")
    long = dict(hdr, name="PinHeader_1x40", rows=40)                    # 101.6 mm of real header still builds
    FG.validate(long)
    assert len(FG.build(long)[1]["pads"]) == 40
    assert FG.build(_table(courtyard_excess=2.0))[1]["courtyard"] == (7.0, 4.8)


def test_pads_a_few_microns_apart_do_not_crash_the_pitch_check():
    """check_pad_table's row-pitch check took the commonest step between pads, rounded to 0.01 mm, as the pitch and
    divided by it: three pads 0.004 mm apart (a coordinate typed in the wrong unit) raised ZeroDivisionError out of
    build() instead of the overlap error."""
    spec = _table([{"number": i + 1, "x": 0.004 * i, "y": 0, "w": 0.5, "h": 0.5} for i in range(3)])
    _refused(spec, "overlap")


def test_runaway_counts_are_refused_not_hung():
    """rows, arrays[].count and thermal_vias nx / ny had no upper limit: "rows": 10000 or "count": 10000 (a slipped
    digit) kept the generator busy for minutes (the checks compare pads in pairs), a million never came back."""
    from ecadlib import footprint_gen as FG
    _refused({"name": "PinHeader_1xN", "package_type": "pin_header", "rows": 100000, "pitch": 2.54}, "rows")
    arr = {"name": "C", "package_type": "connector", "pad_table": {"unit": "mm", "y_axis": "down", "arrays": [
        {"count": 10 ** 6, "x": 0, "y": 0, "dx": 2.54, "w": 1, "h": 1.5}]}}
    _refused(arr, "pads", "10")
    via = _table([{"number": 1, "x": 0, "y": 0, "w": 1, "h": 1.5}, {"number": 2, "x": 2.54, "y": 0, "w": 1, "h": 1.5},
                  {"number": 3, "x": 1.27, "y": 5, "w": 4, "h": 4,
                   "thermal_vias": {"drill": 0.3, "diameter": 0.6, "nx": 10 ** 6, "ny": 10 ** 6, "pitch": 1.0}}])
    _refused(via, "thermal_vias")
    arr["pad_table"]["arrays"][0]["count"] = 40
    FG.validate(arr)
    assert len(FG.build(arr)[1]["pads"]) == 40


def test_a_long_pad_number_does_not_exhaust_memory():
    """check_pad_table listed the skipped pin numbers by building every number from 1 to the largest: one pad numbered
    like a date or part code (the schema takes 16 characters) asked for a set of 10^16 numbers, MemoryError or a hang."""
    from ecadlib import footprint_gen as FG
    spec = _table([{"number": 1, "x": 0, "y": 0, "w": 1.0, "h": 0.8}, {"number": 2, "x": 2, "y": 0, "w": 1.0, "h": 0.8},
                   {"number": "9999999999999999", "x": 4, "y": 0, "w": 1.0, "h": 0.8}])
    FG.validate(spec)
    _, rep = FG.build(spec)
    skip = [c["message"] for c in rep["table_checks"] if c["rule"] == "numbers"]
    assert skip and skip[0].startswith("pin numbers skip 3, 4, 5, 6, 7, 8, 9, 10, 11, 12 ..."), skip


def test_a_table_pad_too_small_to_exist_is_refused():
    """A pad_table size is only above 0 by the schema: a width under 0.00005 mm rounded to 0 and build() raised
    ZeroDivisionError writing the pad's corner ratio; a little larger and a pad a micron wide was written, clean."""
    for w in (5e-324, 0.00004, 0.001):
        _refused(_table([{"number": 1, "x": 0, "y": 0, "w": w, "h": 0.8}, {"number": 2, "x": 2, "y": 0, "w": 1.0, "h": 0.8}]),
                 "pad 1", "size")
    _refused(_table([{"number": 1, "x": 0, "y": 0, "d": 0.001}, {"number": 2, "x": 2, "y": 0, "w": 1.0, "h": 0.8}]), "size")
    mil = _table([{"number": 1, "x": 0, "y": 0, "w": 8, "h": 8}, {"number": 2, "x": 20, "y": 0, "w": 8, "h": 8}])
    mil["pad_table"]["unit"] = "mil"                                    # 0.2 mm lands 0.5 mm apart: a real WLCSP size
    from ecadlib import footprint_gen as FG
    assert [p["w"] for p in FG.build(mil)[1]["pads"]] == [0.2032, 0.2032]


def test_pads_far_from_the_footprint_origin_are_refused():
    """The 300 mm limit measured the pads across, not where they are: center_at 1000 put a 2-pad part a metre from
    its own origin, clean, and center_at 1e300 (every pad at the same rounded place) raised IndexError out of the
    courtyard outline."""
    from ecadlib import footprint_gen as FG
    for c in (1000, 1e300):
        far = _table()
        far["pad_table"]["center_at"] = {"x": c, "y": 0}
        _refused(far, "from the origin")
    near = _table()
    near["pad_table"]["center_at"] = {"x": 1, "y": 0}
    assert [p["x"] for p in FG.build(near)[1]["pads"]] == [-1.0, 1.0]


def test_tab_and_second_span_get_the_same_limits_as_the_body():
    """sanity()'s min > max and 60 mm checks ran over the body, the span and the terminals only: a SOT-223 tab of
    width min 2, max 1000 was written with a metre-long tab pad, clean; so were a tab 500 mm along the body and a
    QFP lead_span_y in mils."""
    sot = _spec("SOT-223-3_TabPin2")
    _refused(dict(sot, tab=dict(sot["tab"], width={"min": 2.0, "max": 1000.0})), "tab.width", "mils")
    _refused(dict(sot, tab=dict(sot["tab"], width={"min": 3.1, "max": 2.9})), "tab.width", "bigger than max")
    _refused(dict(sot, tab=dict(sot["tab"], length={"min": 0.9, "max": 400})), "tab.length", "mils")
    _refused(dict(sot, tab=dict(sot["tab"], offset=500)), "tab.offset")
    qfp = _spec("LQFP-48_7x7mm_P0.5mm")
    _refused(dict(qfp, lead_span_y={"nom": 354}), "lead_span_y", "mils")


def test_checker_refuses_a_coordinate_a_kilometre_away():
    """footprint_check measures silk to pad clearance by walking each silk line in 0.005 mm steps: one silk point at
    x = 1e5 (a finite number, so the nan / inf rule passed it) kept `ecadlib footprint check` and the release check
    busy for minutes, 1e300 for ever; where the line missed the pads' rows the footprint passed with no error."""
    from ecadlib import footprint_check as FC, footprint_gen as FG
    good = FG.build(_spec("SOT-23"))[0]
    assert not [m for lvl, _, m in FC.check(good) if lvl == "error"]
    silk = next(l for l in good.splitlines() if "fp_line" in l and "F.SilkS" in l)
    x = silk.split("(start ")[1].split(" ")[0]
    for far in ("1e5", "1e300", "-20000"):
        bad = good.replace(silk, silk.replace(f"(start {x} ", f"(start {far} ", 1), 1)
        assert bad != good
        errs = [(r, m) for lvl, r, m in FC.check(bad) if lvl == "error"]
        assert errs and errs[0][0] == "geometry" and "F.SilkS" in errs[0][1], errs
    pad = next(l for l in good.splitlines() if '(pad "1"' in l)
    bad = good.replace(pad, pad.replace("(at ", "(at 1e9 0) (was ", 1), 1)
    errs = [(r, m) for lvl, r, m in FC.check(bad) if lvl == "error"]
    assert errs and errs[0][0] == "geometry" and "pad 1" in errs[0][1], errs


def test_a_land_far_past_the_leads_is_refused_on_every_path():
    """A maker's land under the 60 mm limit can still sit far from the part: pad_center 20 on a small package put
    the pads 40 mm apart with nothing under them, and only the datasheet read was held for it. build() refuses it
    now, so a hand-written spec and the UI / MCP previews are held too."""
    from ecadlib import footprint_gen as FG
    sma = _spec("D_SMA")
    land = {"pad_length": 2.0, "pad_width": 1.6, "pad_center": 2.0}
    FG.build(dict(sma, land=land))                                  # a real land builds
    _refused(dict(sma, land=dict(land, pad_center=20.0)), "pad_center", "past the leads")


def test_footprint_gen_leaves_no_file_when_the_checker_reports_an_error():
    """`ecadlib footprint gen` wrote the .kicad_mod, then counted the checker's errors and exited non-zero: the bad
    footprint was on disk to be used by mistake. Nothing is written now."""
    import tempfile
    from ecadlib import footprint_gen as FG
    real = FG.build

    def build(spec, density=None):
        txt, rep = real(spec, density)
        return txt, dict(rep, checks=list(rep.get("checks", [])) + [{"level": "error", "rule": "web", "message": "pads 1 and 2 touch"}])
    with tempfile.TemporaryDirectory() as d:
        sp, out = Path(d, "s.json"), Path(d, "o.pretty")
        sp.write_text(json.dumps(_spec("D_SMA")), encoding="utf-8")
        FG.build = build
        try:
            FG.main(["gen", str(sp), "-o", str(out)])
        except SystemExit as e:
            assert e.code not in (0, None), e.code
        else:
            raise AssertionError("gen did not fail")
        finally:
            FG.build = real
        assert not list(out.glob("*.kicad_mod")), list(out.glob("*"))
        FG.main(["gen", str(sp), "-o", str(out)])                    # the good footprint is written as before
        assert [p.name for p in out.glob("*.kicad_mod")] == ["D_SMA.kicad_mod"]
