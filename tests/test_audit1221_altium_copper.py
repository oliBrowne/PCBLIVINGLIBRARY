"""Code audit 2026-12-21, group altium-copper: what reaches the Altium and KiCad library is the copper, the paste and the
pins that were checked, and one held part does not block a whole delivery.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_altium_copper"""
import contextlib
import copy
import io
import json
import math
import re

from ecadlib import altium_lib as AL, copper_map as CM, footprint_check as FC, footprint_gen as F, kicad_export as KE, kicad_import as K, parity as PY, sexpr
from tests.fixtures_lite import lite


# ---------------------------------------------------------------- X17: a pad with curves is the same copper in both tools
def _fp(*pads, name="X"):
    return (f'(footprint "{name}" (version 20240108) (layer "F.Cu") (attr smd) (fp_rect (start -4 -4) (end 4 4) (stroke (width 0.05) '
            '(type solid)) (fill none) (layer "F.CrtYd"))\n ' + "\n ".join(pads) + ")")


_PINS = ('(pad "1" smd rect (at -3 0) (size 0.8 0.8) (layers "F.Cu" "F.Paste" "F.Mask"))',
         '(pad "2" smd rect (at 3 0) (size 0.8 0.8) (layers "F.Cu" "F.Paste" "F.Mask"))')


def _custom(num, at, prims, layers='"F.Cu" "F.Paste" "F.Mask"', size="0.3 0.3", anchor="circle", kind="smd", more=""):
    return (f'(pad "{num}" {kind} custom (at {at}) (size {size}) {more} (layers {layers}) (options (clearance outline) (anchor {anchor})) '
            f'(primitives {prims}))')


# the sound port of the ICS-43434 / SPH0641 microphones: a ring of copper round an unplated hole
_PORT = (_custom("3", "0 -0.6625", '(gr_circle (center 0 0.6625) (end 0.6625 0.6625) (width 0.3) (fill no))', '"F.Cu" "F.Mask"'),
         '(pad "" np_thru_hole circle (at 0 0) (size 0.5 0.5) (drill 0.5) (layers "*.Mask"))')
# the land of a small electret microphone: pad 2 is a ring round pad 1
_RING = ('(pad "1" smd circle (at 0 0) (size 1.2 1.2) (layers "F.Cu" "F.Paste" "F.Mask"))',
         _custom("2", "1.5 0", '(gr_circle (center -1.5 0) (end 0 0) (width 0.6) (fill no))', size="0.4 0.4"))


def _read_back(tmp_path, text, edit=None):
    """The text through ecadlib's converter to a .PcbLib on disk, read back."""
    f, _ = K.convert_footprint(text, "X", notes=[])
    if edit:
        edit(f)
    return AL.read_pcblib(AL.write_pcblib(tmp_path / "X.PcbLib", [f]))[0]


def _errors(diffs):
    return [d["msg"] for d in diffs if d["level"] == "error" and "3D" not in d["msg"]]


def _as_square(num, x, y, side):
    """What ecadlib up to 0.4.2 wrote for a custom pad with curves: the bounding rectangle of its shape, solid."""
    def edit(f):
        keep = [p for p in f["pads"] if p["designator"] != num]
        old = next(p for p in f["pads"] if p["designator"] == num)
        f.update(pads=keep + [dict(old, x=x, y=y, w=side, h=side, shape="rect", corner=0, rot=0.0)],
                 regions=[r for r in f["regions"] if r[1] == AL.MECH15], tracks=[t for t in f["tracks"] if t[5] == AL.MECH15], arcs=[])
    return edit


@lite
def test_ring_round_a_sound_port_written_as_a_solid_square_holds(tmp_path):
    t = _fp(*_PINS, *_PORT)
    got = _errors(PY.footprint_pair(t, _read_back(tmp_path, t, _as_square("3", 0, 0, 1.625))))
    assert any("F.Cu copper" in m for m in got), got


@lite
def test_ring_round_another_pad_written_as_a_solid_square_holds(tmp_path):
    t = _fp(*_RING)
    got = _errors(PY.footprint_pair(t, _read_back(tmp_path, t, _as_square("2", 0, 0, 3.6))))
    assert any("F.Cu copper" in m for m in got), got


@lite
def test_plain_pads_beside_it_still_compare_equal(tmp_path):
    t = _fp(*_PINS)
    assert _errors(PY.footprint_pair(t, _read_back(tmp_path, t))) == []


def _copper(rec, layer="F"):
    """(area in mm2, set of 0.01 mm cells) of the copper a .PcbLib read back has on one side."""
    polys = PY._copper_a(rec["records"])[0][layer]
    cells = CM.raster(polys, (-20.0, -20.0), 0.01)
    return len(cells) / 1e4, cells


def _shape(tmp_path, *pads):
    """These pads through the converter and the file: no difference to the KiCad text -> (area of the top copper, its cells)."""
    t = _fp(*pads)
    rec = _read_back(tmp_path, t)
    assert _errors(PY.footprint_pair(t, rec)) == []
    return _copper(rec)


@lite
def test_ring_is_written_as_the_ring_it_is(tmp_path):
    """ICS-43434, pad 3: 1.025 mm inside, 1.625 mm outside, and nothing over the 0.5 mm hole."""
    t = _fp(*_PORT)
    rec = _read_back(tmp_path, t)
    diffs = PY.footprint_pair(t, rec)
    assert [d["msg"] for d in diffs if "3D" not in d["msg"]] == []
    ro, ri = 0.8125, 0.5125
    for layer in (AL.TOP, AL.TOP_SOLDER):
        regs = [[(AL.to_mm(x), AL.to_mm(y)) for x, y in r["pts"]] for r in rec["records"] if r["type"] == "region" and r["layer"] == layer]
        assert len(regs) == 2, len(regs)                                   # two halves: a polygon has no hole
        for q in regs:
            for (x1, y1), (x2, y2) in zip(q, q[1:] + q[:1]):               # corners on the true outline, chords within 0.01 mm
                assert ri - 1e-4 <= math.hypot(x1, y1) <= ro + 1e-4
                assert ri - 0.01 <= math.hypot((x1 + x2) / 2, (y1 + y2) / 2) <= ro + 1e-4
    area, _ = _copper(rec)
    assert abs(area - math.pi * (ro ** 2 - ri ** 2)) < 0.012, area
    pads, extra = PY._copper_a(rec["records"])
    assert not any(CM.inside(q, u, v) for q in pads["F"] for u, v in ((0, 0), (0.25, 0), (0, 0.5), (-0.36, -0.36)))
    # and back to KiCad: both halves belong to pad 3, no loose copper
    from ecadlib import kicad_export as X
    back = sexpr.parse(X.footprint_from_pcblib(tmp_path / "X.PcbLib", "X", []))
    assert not [g for g in sexpr.find(back, "fp_poly") if (sexpr.first(g, "layer") or ["", ""])[1] == "F.Cu"]


@lite
def test_ring_round_another_pad_leaves_that_pad_alone(tmp_path):
    t = _fp(*_RING)
    rec = _read_back(tmp_path, t)
    assert _errors(PY.footprint_pair(t, rec)) == []
    one = CM.raster(PY._pad_shape("circle", 0, 0, 1.2, 1.2, 0), (-20.0, -20.0), 0.01)
    ring = CM.raster([[PY._a2k(*c) for c in r["pts"]] for r in rec["records"] if r["type"] == "region" and r["layer"] == AL.TOP], (-20.0, -20.0), 0.01)
    assert ring and not one & ring
    assert abs(len(ring) / 1e4 - math.pi * (1.8 ** 2 - 1.2 ** 2)) < 0.06


@lite
def test_arcs_curves_and_open_outlines_are_what_their_pen_draws(tmp_path):
    cap = math.pi * 0.1 ** 2                                                # the round ends of a 0.2 mm pen
    near = lambda got, want: abs(got - want) <= 0.02 * want + 0.004
    c = lambda prims: _shape(tmp_path, _custom("3", "0 0", prims, '"F.Cu"', "0.1 0.1"))[0]                   # the anchor lies under the line
    assert near(c('(gr_arc (start 0 0) (mid 1 1) (end 2 0) (width 0.2))'), math.pi * 0.2 + cap)              # KiCad 6 on: half a turn
    assert near(c('(gr_arc (start 1 0) (end 0 0) (angle 180) (width 0.2))'), math.pi * 0.2 + cap)            # KiCad 5
    assert near(c('(gr_arc (start 1 0) (end 0 0) (angle -90) (width 0.2))'), math.pi / 2 * 0.2 + cap)
    assert near(c('(gr_arc (start 0 0) (mid 2 0) (end 0 0.4) (width 0.2))'),                                 # nearly closed
                2 * math.pi * 1.01 * 0.2 * (1 - math.asin(0.2 / 1.01) / math.pi) + cap)
    assert near(c('(gr_curve (pts (xy 0 0) (xy 1 0) (xy 1 1) (xy 2 1)) (width 0.2))'), 2.31 * 0.2 + cap)
    assert near(c('(gr_rect (start 0 0) (end 2 1) (width 0.2) (fill no))'), 6 * 0.2 + cap - 4 * 0.01)
    assert near(c('(gr_poly (pts (xy 0 0) (xy 2 0) (xy 2 1) (xy 0 1)) (width 0.2) (fill no))'), 6 * 0.2 + cap - 4 * 0.01)
    assert near(c('(gr_circle (center 0 0) (end 0.05 0) (width 0.4) (fill no))'), math.pi * 0.25 ** 2)       # its hole is closed
    # without a fill token KiCad fills a circle or a rectangle with no line width, and draws only the line of any other
    assert near(c('(gr_circle (center 1 0) (end 0 0) (width 0))'), math.pi)
    assert near(c('(gr_circle (center 1 0) (end 0 0) (width 0.2))'), 2 * math.pi * 0.2)
    # a number box is no copper
    assert near(c('(gr_circle (center 1 0) (end 0 0) (width 0.2) (fill no)) (gr_bbox (start 0 -1) (end 2 1))'), 2 * math.pi * 0.2)


@lite
def test_trapezoid_and_cut_corners_are_the_outline(tmp_path):
    lay = '(layers "F.Cu" "F.Paste" "F.Mask")'
    area = lambda pad: _shape(tmp_path, pad)
    a, cells = area(f'(pad "1" smd trapezoid (at 0 0) (size 3.6 1.7) (rect_delta 0.6 0) {lay})')              # its left side is the taller one
    has = lambda x, y: (int((x + 20) * 100), int((y + 20) * 100)) in cells
    assert abs(a - 3.6 * 1.7) < 0.03 and has(-1.75, 1.1) and not has(1.75, 0.6), a
    a, cells = area(f'(pad "1" smd trapezoid (at 0 0 90) (size 3.6 1.7) (rect_delta 0.6 0) {lay})')           # turned a quarter to the left
    assert abs(a - 3.6 * 1.7) < 0.03 and has(1.1, 1.75) and not has(0.6, -1.75), a
    a, cells = area(f'(pad "1" smd roundrect (at 0 0) (size 2 2) (roundrect_rratio 0) (chamfer_ratio 0.25) (chamfer top_left) {lay})')
    assert abs(a - (4 - 0.125)) < 0.03 and not has(-0.9, -0.9) and has(0.95, -0.95) and has(-0.95, 0.95), a
    a, cells = area(f'(pad "1" smd roundrect (at 0 0) (size 2 2) (roundrect_rratio 0.25) (chamfer_ratio 0.5) (chamfer bottom_left bottom_right) {lay})')
    assert abs(a - (4 - 1 - 2 * 0.25 * (1 - math.pi / 4))) < 0.03 and not has(0.9, 0.9) and has(0.8, -0.8), a
    text = f'(footprint "X" (layer "F.Cu") (pad "1" smd roundrect (at 0 0) (size 2 2) (roundrect_rratio 0) (chamfer_ratio 0.25) (chamfer top_left) {lay}))'
    both = [AL.read_pcblib(AL.write_pcblib(tmp_path / f"{n}.PcbLib", [f]))[0] for n, f in
            (("A", AL.footprint_from_kicad(text)), ("B", K.convert_footprint(text, "X", notes=[])[0]))]       # the app's other way in
    assert _copper(both[0]) == _copper(both[1])


@lite
def test_big_curves_stay_within_five_thousandths_of_a_millimetre(tmp_path):
    for r in (0.3, 1.3, 5.0, 40.0):
        q = K._circle_pts(0, 0, r)
        assert all(math.hypot((x1 + x2) / 2, (y1 + y2) / 2) >= r - 0.00501 for (x1, y1), (x2, y2) in zip(q, q[1:] + q[:1])), r
        q = K._arc_pts((r, 0), (0, r), (-r, 0))
        assert all(math.hypot((x1 + x2) / 2, (y1 + y2) / 2) >= r - 0.00501 for (x1, y1), (x2, y2) in zip(q, q[1:])), r
    assert len(K._circle_pts(0, 0, 1)) == 36 and len(K._arc_pts((1, 0), (0, 1), (-1, 0))) == 20      # small ones as before


@lite
def test_a_shape_ecadlib_cannot_draw_is_refused_not_guessed(tmp_path):
    new = _fp(*_PINS, _custom("3", "0 2", '(gr_ellipse (center 0 0) (major_radius 1) (minor_radius 0.5) (width 0.1) (fill yes))'))
    try:
        K.convert_footprint(new, "X", notes=[])
    except ValueError as e:
        assert "gr_ellipse" in str(e) and "pad 3" in str(e)
    else:
        raise AssertionError("converted")
    # a library an older version wrote for it holds too
    old = _read_back(tmp_path, _fp(*_PINS, '(pad "3" smd rect (at 0 2) (size 2 1) (layers "F.Cu" "F.Paste" "F.Mask"))'))
    got = _errors(PY.footprint_pair(new, old))
    assert any("gr_ellipse" in m for m in got), got


_poly = lambda x1, y1, x2, y2: f"(gr_poly (pts (xy {x1} {y1}) (xy {x2} {y1}) (xy {x2} {y2}) (xy {x1} {y2})) (width 0) (fill yes))"


def _pair_errors(tmp_path, prims, size, anchor):
    """[(layers, kind, errors of the pair)] of a custom pad with this anchor on copper alone, with mask, and with paste too."""
    for lay in ('"%s.Cu"', '"%s.Cu" "%s.Mask"', '"%s.Cu" "%s.Mask" "F.Paste"'):
        for kind, side, hole in (("smd", "F", ""), ("thru_hole", "*", f"(drill {float(size) / 2})")):
            t = _fp(*_PINS, _custom("3", "0 2", prims, lay.replace("%s", side), f"{size} {size}", anchor, kind, hole))
            yield lay, kind, _errors(PY.footprint_pair(t, _read_back(tmp_path, t)))


@lite
def test_a_shape_that_does_not_reach_its_anchor_holds(tmp_path):
    """KiCad calls both one pad; in Altium a region that meets no pad gets no net."""
    for prims, size, anchor in (
            (_poly(0.55, -0.4, 1.5, 0.4), "1", "rect"), ("(gr_line (start 0.6 0) (end 1.5 0) (width 0.02))", "1", "rect"),
            ("(gr_circle (center 1.5 0) (end 0.55 0) (width 0) (fill yes))", "1", "rect"),
            ("(gr_arc (start 0.4 -0.4) (mid 0.8 0) (end 0.4 0.4) (width 0.2))", "0.4", "circle"),
            ("(gr_circle (center 0 0) (end 1 0) (width 0.2) (fill no))", "0.4", "circle"),          # a ring round its own anchor
            (_poly(0.45, 0.45, 1.5, 1.5), "1", "circle"),                                            # beside the disc, inside its box
            (_poly(0, -0.2, 1, 0.2) + _poly(1.2, -0.2, 2, 0.2), "0.5", "rect")):                     # one of two shapes
        for lay, kind, got in _pair_errors(tmp_path, prims, size, anchor):
            assert any("pad 3 copper" in m and "meets no pad" in m for m in got), (prims, lay, kind, got)


@lite
def test_shapes_that_hang_together_with_their_anchor_are_one_pad(tmp_path):
    """Anchors of KiCad's own library: 0.05 mm inside the shape (X2SON-5), and a shape that meets only another shape (the ground
    pads of the Raspberry Pi Pico, held until 2026-12-22)."""
    from ecadlib import kicad_export as X
    pico = ("(gr_circle (center -0.8 0) (end 0 0) (width 0) (fill yes)) (gr_poly (pts (xy 1.6 -0.6) (xy 1.6 0.6) (xy 1.4 0.8) (xy -0.8 0.8) "
            "(xy -0.8 -0.8) (xy 1.4 -0.8)) (width 0) (fill yes)) (gr_circle (center 1.4 -0.6) (end 1.6 -0.6) (width 0) (fill yes)) "
            "(gr_circle (center 1.4 0.6) (end 1.6 0.6) (width 0) (fill yes))")
    for prims, size, anchor in ((_poly(-0.3, -0.2, 0.3, 0.2), "0.05", "circle"), (pico, "0.8", "rect"),
                                (_poly(0, -0.2, 1, 0.2) + _poly(1, -0.2, 2, 0.2) + _poly(2, -0.2, 2.5, 1), "0.5", "rect"),
                                (_poly(0.25, -0.2, 1, 0.2), "0.5", "rect"), (_poly(0.3, 0.3, 1.5, 1.5), "1", "circle")):
        for lay, kind, got in _pair_errors(tmp_path, prims, size, anchor):
            assert got == [], (prims, lay, kind, got)
    t = _fp(*_PINS, _custom("3", "0 2", pico, size="1.6 0.8", anchor="rect"))
    _read_back(tmp_path, t)
    back = sexpr.parse(X.footprint_from_pcblib(tmp_path / "X.PcbLib", "X", []))
    assert not list(sexpr.find(back, "fp_poly")), "a shape of pad 3 came back as loose copper or a loose opening"


@lite
def test_a_circle_is_drawn_by_its_width(tmp_path):
    """KiCad takes a circle's first size, whatever the second says: for a pad, a plated one, and a custom pad's round anchor."""
    lay, bar = '(layers "F.Cu" "F.Paste" "F.Mask")', _poly(0, -0.2, 2, 0.2)
    for pad, want in ((f'(pad "1" smd circle (at 0 0) (size 1 1.6) {lay})', math.pi * 0.25),
                      (f'(pad "1" smd circle (at 0 0 30) (size 1.6 1) {lay})', math.pi * 0.64),
                      ('(pad "1" thru_hole circle (at 0 0) (size 1.4 2) (drill 0.8) (layers "*.Cu" "*.Mask"))', math.pi * 0.49),
                      (_custom("1", "0 0", bar, size="1.6 0.6"), math.pi * 0.64 + 0.4 * 1.2),
                      (_custom("1", "0 0", bar, size="0.6 1.6"), math.pi * 0.09 + 0.4 * 1.7)):
        assert abs(_shape(tmp_path, pad)[0] - want) < 0.02, (pad, _shape(tmp_path, pad)[0], want)
        app = AL.read_pcblib(AL.write_pcblib(tmp_path / "A.PcbLib", [AL.footprint_from_kicad(_fp(pad))]))[0]           # the app's way in
        assert abs(_copper(app)[0] - want) < 0.02, pad


@lite
def test_shape_offset_moves_the_whole_shape(tmp_path):
    lay = '(layers "F.Cu" "F.Paste" "F.Mask")'
    a, cells = _shape(tmp_path, f'(pad "1" smd trapezoid (at 0 0 90) (size 1 1) (rect_delta 0.2 0) (drill (offset 2 0)) {lay})')
    assert (2000, 1800) in cells and (2000, 2000) not in cells and abs(a - 1) < 0.02      # 2 mm along the turned pad's own x: up


# ---------------------------------------------------------------- X1: a held part without a name does not block a delivery
_BOM = "Designator,Qty,Value,Footprint,Manufacturer,MPN,Description\nR1,1,10k,0603,Yageo,RC0603FR-0710KL,RES 10k 1% 0603\n"
# what the librarian writes for a BOM row that names nothing (a cost line, the bare board): 15 of 586 real plans hold one
_NAMELESS = {"name": "", "folder": "Components/ICs", "description": "", "comment": "", "parameters": [], "status": "held",
             "symbol": {"ref": "", "file": None}, "footprint": {"ref": "Manufacturing cost  (PCB)", "file": None},
             "source": {"symbol": None, "footprint": None}, "field_sources": {}, "verify": [], "librarian": {},
             "hold_reasons": ["files: no symbol model (.SchLib)", "files: no footprint model (.PcbLib)"]}
_GOOD, _WS = "RES-0603-10k", "https://t.365.altium.com"


def _nameless_plan(tmp_path, monkeypatch, *more):
    """A plan the librarian made (one good resistor), with `more` entries in front of its own."""
    from ecadlib import librarian as L
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("KICAD_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("NEXAR_TOKEN", "t")
    (tmp_path / "bom.csv").write_text(_BOM)
    items = L.run(tmp_path / "bom.csv", out=tmp_path / "lib", sources=["standard"], offline=True, cache=tmp_path / "cache", log=lambda *a, **k: None)
    assert [(i["name"], i["status"]) for i in items] == [(_GOOD, "ready")], items
    plan = tmp_path / "lib" / "plan.json"
    plan.write_text(json.dumps([dict(m) for m in more] + json.loads(plan.read_text())))
    return plan


def _run(*argv):
    from ecadlib import cli
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = cli.main([str(a) for a in argv]) or 0
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1 if e.code else 0
            out.write(str(e.code or ""))
    return code, out.getvalue()


def _publishers(plan, out, monkeypatch):
    """{publisher: (its command, the file that shows what was delivered)}, every one that checks the plan the same way."""
    from ecadlib import altium365 as A
    from tests.test_change_control import FakeA365
    monkeypatch.setattr(A, "Nexar", type("Nx", (FakeA365,), {"__init__": lambda self, token=None: FakeA365.__init__(self)}))
    c = ("--offline", "--cache", out / "c")
    return {"kicad-export": (("kicad-export", plan, "-o", out / "k", "--name", "L", *c), out / "k" / "L.kicad_sym"),
            "kicad-pcm": (("kicad-pcm", plan, "-o", out / "m", *c), out / "m"),
            "kicad-dblib": (("kicad-dblib", plan, "-o", out / "kd", *c), out / "kd"),
            "dblib-sync": (("dblib-sync", plan, "--to", out / "d"), out / "d" / "ecadlib.csv"),
            "altium-pkg": (("altium-pkg", plan, "-o", out / "p"), out / "p" / "ecadlib.csv"),
            "altium365": (("altium365", "push", plan, "--workspace", _WS, "-o", out / "r.json"), out / "r.json"),
            "export-parts": (("export-parts", plan, "-o", out / "parts.csv"), out / "parts.csv")}


def _delivered(f):
    files = [f] if f.is_file() else [p for p in f.rglob("*") if p.is_file()] if f.is_dir() else []
    return any(_GOOD.encode() in p.read_bytes() or p.suffix == ".zip" for p in files)


@lite
def test_a_held_part_without_a_name_is_set_aside_and_the_rest_is_delivered(tmp_path, monkeypatch):
    plan = _nameless_plan(tmp_path, monkeypatch, _NAMELESS, dict(_NAMELESS, name="  ", description="PCBA; BeagleBadge"))
    for name, (argv, f) in _publishers(plan, tmp_path / "out", monkeypatch).items():
        code, text = _run(*argv)
        assert code == 0 and _delivered(f), (name, code, text)
        assert "plan entry #1 has no name" in text and "Manufacturing cost" in text and "plan entry #2 has no name" in text, (name, text)
        assert [i["name"] for i in json.loads(plan.read_text())] == ["", "  ", _GOOD], name      # the plan keeps them
    _run("altium365", "push", plan, "--workspace", _WS, "-o", tmp_path / "dry.json", "--dry-run")
    dry, real = (json.loads(f.read_text()) for f in (tmp_path / "dry.json", tmp_path / "out" / "r.json"))
    assert [r["name"] for r in dry] == [r["name"] for r in real] == [_GOOD]                      # a dry run lists what a push does


@lite
def test_a_ready_part_without_a_name_still_stops_every_publisher(tmp_path, monkeypatch):
    plan = _nameless_plan(tmp_path, monkeypatch, dict(_NAMELESS, status="ready", hold_reasons=[]))
    for name, (argv, f) in _publishers(plan, tmp_path / "out", monkeypatch).items():
        code, text = _run(*argv)
        assert code == 2 and "entry #1 is not a part" in text and "internal error" not in text and not _delivered(f), (name, code, text)
    for extra in ((), ("--dry-run",)):
        assert _run("dblib-sync", plan, "--to", tmp_path / "d2", *extra)[0] == 2 and not (tmp_path / "d2").exists()
        assert _run("altium365", "push", plan, "--workspace", _WS, "-o", tmp_path / "r2.json", *extra)[0] == 2
    assert _run("release-check", plan)[0] == 2


@lite
def test_what_follows_a_delivery_works_with_a_nameless_part_in_the_plan(tmp_path, monkeypatch):
    """The install into KiCad, the package of a library folder, Altium's own rebuild, the dry runs and the release check."""
    from tests.test_kicad_install import FP9, SYM10, _cfg, _names
    plan = _nameless_plan(tmp_path, monkeypatch, _NAMELESS)
    cfg = _cfg(tmp_path / "cfg", "9.0", SYM10, FP9, {})
    code, text = _run("kicad-export", plan, "-o", tmp_path / "k", "--name", "L", "--offline", "--cache", tmp_path / "c", "--install")
    assert code == 0 and "L" in dict(_names(cfg / "sym-lib-table")) and _GOOD in (tmp_path / "k" / "L.kicad_sym").read_text(), text
    assert _run("kicad-install", tmp_path / "k", "--name", "L")[0] == 0
    code, text = _run("dblib-sync", plan, "--to", tmp_path / "d", "--dry-run")
    assert code == 0 and "has no name" in text and _GOOD in text and not (tmp_path / "d").exists(), text
    assert _run("dblib-sync", plan, "--to", tmp_path / "d")[0] == 0
    assert _run("altium-native", "write", tmp_path / "d")[0] == 0
    code, text = _run("altium-pkg", tmp_path / "d", "-o", tmp_path / "p", "--plan", plan)
    assert code == 0 and _delivered(tmp_path / "p"), text
    code, text = _run("altium365", "push", plan, "--workspace", _WS, "-o", tmp_path / "r.json", "--dry-run")
    assert code == 0 and [r["name"] for r in json.loads((tmp_path / "r.json").read_text()) if r["action"] == "release"] == [_GOOD], text
    code, text = _run("release-check", plan)
    after = json.loads(plan.read_text())
    assert "is not a part" not in text and [(i["name"], i["status"]) for i in after] == [("", "held"), (_GOOD, "ready")], (code, text)


@lite
def test_a_settled_hand_edit_keeps_the_nameless_part_in_the_plan(tmp_path, monkeypatch):
    plan = _nameless_plan(tmp_path, monkeypatch, _NAMELESS)
    argv = ("kicad-export", plan, "-o", tmp_path / "k", "--name", "L", "--offline", "--cache", tmp_path / "c")
    assert _run(*argv)[0] == 0
    items = json.loads(plan.read_text())
    next(p for p in items[1]["parameters"] if p["name"] == "Manufacturer Part Number")["value"] = "RC0603FR-0722KL"      # another part
    plan.write_text(json.dumps(items))
    code, text = _run(*argv)                                         # held for approval: the released revision is put back
    after = json.loads(plan.read_text())
    assert code == 1 and "change hold" in text and [i["name"] for i in after] == ["", _GOOD], (code, text)
    assert "RC0603FR-0710KL" in json.dumps(after[1]["parameters"]), after


@lite
def test_a_plan_of_nameless_parts_only_empties_no_library(tmp_path, monkeypatch):
    plan = _nameless_plan(tmp_path, monkeypatch, _NAMELESS)
    k, d = ("kicad-export", plan, "-o", tmp_path / "k", "--name", "L", "--offline", "--cache", tmp_path / "c"), ("dblib-sync", plan, "--to", tmp_path / "d", "--prune")
    assert _run(*k)[0] == 0 and _run(*d)[0] == 0
    before = [f.read_bytes() for f in (tmp_path / "k" / "L.kicad_sym", tmp_path / "d" / "ecadlib.csv")]
    plan.write_text(json.dumps([_NAMELESS]))
    for argv in (k, d):
        code, text = _run(*argv)
        assert code == 2 and "no parts" in text, (code, text)
    assert before == [f.read_bytes() for f in (tmp_path / "k" / "L.kicad_sym", tmp_path / "d" / "ecadlib.csv")]


# ---------------------------------------------------------------- X6: the two pins of a polarised symbol change places
def _symbol_pair(tmp_path, sym, swap, more=0):
    """Changes from a symbol ecadlib wrote to the same drawing with the pins `swap` in each other's place (one of them
    `more` units longer), read back from the .SchLib files as change control reads them."""
    from ecadlib import change_diff as CD, fingerprint as FP
    got = []
    for n, s in enumerate((sym, copy.deepcopy(sym))):
        if n:                                            # a pin: ("pin", {num, name, ...}, side, x, y, length)
            at = {p[1]["num"]: i for i, p in enumerate(s["prims"]) if p[0] == "pin"}
            a, b = (s["prims"][at[x]] for x in swap)
            s["prims"][at[swap[0]]], s["prims"][at[swap[1]]] = (*a[:2], *b[2:5], a[5] + more), (*b[:2], *a[2:5], b[5])
        f = AL.write_schlib(tmp_path / f"{n}.SchLib", [s])
        got.append(FP.of_item({"name": "P", "symbol": {"ref": s["name"], "file": str(f)}, "parameters": []}, tmp_path))
    return CD.diff(*got)


def _decided(changes):
    from ecadlib import change_gate as CG
    return CG.decide(changes, CG.POLICY)["action"]


@lite
def test_a_polarised_symbol_with_its_pins_in_each_others_place_is_held(tmp_path):
    from ecadlib import stdparts as SP
    std = lambda key: K.convert_symbol([sexpr.first(sexpr.parse(SP.symbol_text(key)[0]), "symbol")], notes=[])
    for key in ("LED", "D", "D_Schottky", "D_Zener", "D_TVS", "CP"):              # CP: no pin names, a plus sign in the drawing
        for more in (0, 10):
            ch = _symbol_pair(tmp_path, std(key), ("1", "2"), more)
            assert _decided(ch) == "hold" and any("pins 1" in c["text"] and "changed places" in c["text"] for c in ch), (key, more, ch)
    # what nobody can tell apart is the same part either way round: a warning about the wires, as before
    for key in ("R", "R_US", "C", "L", "Crystal", "Fuse", "FerriteBead"):
        ch = _symbol_pair(tmp_path, std(key), ("1", "2"))
        assert _decided(ch) == "warn" and "pin end moved: pins 1, 2" in ch[0]["text"], (key, ch)
    ch = _symbol_pair(tmp_path, std("NPN:BEC"), ("2", "3"))                       # the arrow now stands at the collector
    assert _decided(ch) == "hold" and "pins 2 (E) and 3 (C) changed places" in ch[0]["text"], ch


_LINE = '(polyline (pts %s) (stroke (width 0.3) (type default)) (fill (type none)))'
_drawn = lambda *lines: " ".join(_LINE % " ".join(f"(xy {x} {y})" for x, y in line) for line in lines)
_TRIANGLE = _drawn([(-5.08, 5.08), (5.08, 0), (-5.08, -5.08), (-5.08, 5.08)])


def _drawn_change(tmp_path, *units):
    """Changes between two symbols given as units [(drawing, {pin number: (name, x, y, angle)})], through their .SchLib files."""
    from ecadlib import change_diff as CD, fingerprint as FP
    got = []
    for n, sym in enumerate(units):
        text = '(symbol "S" (in_bom yes) (on_board yes) (property "Reference" "U" (at 0 0 0)) (property "Value" "S" (at 0 0 0))'
        for u, (art, pins) in enumerate(sym, 1):
            text += f'(symbol "S_{u}_1" {art} ' + " ".join(f'(pin passive line (at {x} {y} {r}) (length 2.54) (name "{name}") (number "{num}"))'
                                                            for num, (name, x, y, r) in pins.items()) + ")"
        f = AL.write_schlib(tmp_path / f"{n}.SchLib", [K.convert_symbol([sexpr.parse(text + ")")], notes=[])])
        got.append(FP.of_item({"name": "P", "symbol": {"ref": "S", "file": str(f)}, "parameters": []}, tmp_path))
    return CD.diff(*got)


@lite
def test_pins_that_go_round_among_themselves_are_held(tmp_path):
    left, top, low = (-7.62, 0, 0), (2.54, 7.62, 270), (2.54, -7.62, 90)
    bjt = _drawn([(0, 2.54), (0, -2.54)], [(0, 1), (2.54, 2.54)], [(0, -1), (2.54, -2.54)])
    tr = lambda b, e, c: [(bjt, {"1": ("B", *b), "2": ("E", *e), "3": ("C", *c)})]
    for now in ((top, left, low), (low, top, left)):                           # base, emitter and collector moved round, either way
        ch = _drawn_change(tmp_path, tr(left, low, top), tr(*now))
        assert _decided(ch) == "hold" and [c["text"] for c in ch if "pins 1 (B), 2 (E) and 3 (C) changed places" in c["text"]], ch
    ch = _drawn_change(tmp_path, tr(left, low, top), tr(left, top, (7.62, 0, 180)))      # no ring: one end has no wire now
    assert _decided(ch) == "warn" and "pin end moved: pins 2, 3" in ch[0]["text"], ch


@lite
def test_drawn_pins_without_names_are_told_apart_by_the_drawing(tmp_path):
    """A crystal with its case on pins 2 and 4 is another part than one with it on 2 and 3; turned round as a whole it is the same."""
    west, north, east, south = (-7.62, 0, 0), (0, 7.62, 270), (7.62, 0, 180), (0, -7.62, 90)
    xtal = _drawn([(-1, 2), (-1, -2)], [(1, 2), (1, -2)], [(-2, 3), (2, 3)], [(-2, -3), (2, -3)])
    four = lambda *at, names=("1", "2", "3", "4"): [(xtal, {str(k): (names[k - 1], *a) for k, a in enumerate(at, 1)})]
    old = four(west, north, east, south)
    ch = _drawn_change(tmp_path, old, four(west, north, south, east))
    assert _decided(ch) == "hold" and "pins 3 and 4 changed places" in ch[0]["text"], ch
    ch = _drawn_change(tmp_path, old, four(east, north, west, south))
    assert _decided(ch) == "warn" and "pin end moved: pins 1, 3" in ch[0]["text"], ch
    ch = _drawn_change(tmp_path, four(west, north, east, south, names="AGBG"), four(west, south, east, north, names="AGBG"))      # two pins of one signal
    assert _decided(ch) == "warn" and "pin end moved: pins 2, 4" in ch[0]["text"], ch


@lite
def test_a_drawn_symbol_whose_units_or_power_pins_move_is_held_not_a_crash(tmp_path):
    out, plus, minus = (7.62, 0, 180), (-7.62, 2.54, 0), (-7.62, -2.54, 0)
    amp = lambda *rows: [(_TRIANGLE, {o: ("", *out), p: ("+", *plus), m: ("-", *minus)}) for o, p, m in rows] \
        + [("", {"4": ("V+", 0, 7.62, 270), "11": ("V-", 0, -7.62, 90)})]
    a, b, c, d = ("1", "3", "2"), ("7", "5", "6"), ("8", "10", "9"), ("14", "12", "13")
    ch = _drawn_change(tmp_path, amp(a, b, c, d), amp(b, c, a, d))
    assert _decided(ch) == "hold" and any("moved from unit 1 to unit 3" in c["text"] for c in ch), ch
    apart = [(_TRIANGLE, {"1": ("A", *plus), "2": ("B", *minus), "3": ("Y", *out)}), ("", {"5": ("VCC", 0, 7.62, 270), "4": ("GND", 0, -7.62, 90)})]
    one = [(_TRIANGLE, {"1": ("A", -7.62, 5.08, 0), "2": ("B", -7.62, 0, 0), "3": ("Y", 7.62, 2.54, 180), "5": ("VCC", *plus), "4": ("GND", *minus)})]
    for x, y in ((apart, one), (one, apart)):
        ch = _drawn_change(tmp_path, x, y)
        assert _decided(ch) == "hold" and any("pin 5 (VCC) moved from unit" in c["text"] for c in ch), ch


@lite
def test_a_named_pair_in_a_box_is_held_and_a_box_laid_out_again_only_warns(tmp_path):
    box = lambda *names: AL.ic_symbol("U", [{"num": str(k), "name": n, "type": "passive", "side": "left" if k % 2 else "right"}
                                            for k, n in enumerate(names, 1)], layout=False)
    ch = _symbol_pair(tmp_path, box("+", "-"), ("1", "2"))                         # a battery: the wires now meet the other pole
    assert _decided(ch) == "hold" and "pins 1 (+) and 2 (-) changed places" in ch[0]["text"], ch
    ch = _symbol_pair(tmp_path, box("VIN", "GND", "EN", "VOUT"), ("1", "2"))       # each name is printed beside its pin
    assert _decided(ch) == "warn", ch


@lite
def test_a_diode_reversed_at_its_source_is_not_exported_to_kicad(tmp_path):
    """The KiCad export takes the part's symbol from its source again: the same drawing with the pins in each other's place is
    not the released revision, another drawing of the same pins is no difference."""
    from ecadlib import kicad_export as X, stdparts as SP
    text = SP.symbol_text("LED")[0]
    sym = lambda t: sexpr.first(sexpr.parse(t), "symbol")
    AL.write_schlib(tmp_path / "LED.SchLib", [K.convert_symbol([sym(text)], notes=[])])
    item = {"name": "P", "symbol": {"ref": "LED", "file": "LED.SchLib"}, "parameters": []}
    a, b = "(at -5.08 0 0)", "(at 5.08 0 180)"
    assert text.count(a) == text.count(b) == 1, text
    turned = text.replace(a, "(at)").replace(b, a).replace("(at)", b)
    assert X.released_differs(item, tmp_path, sym(text)) == []
    got = X.released_differs(item, tmp_path, sym(turned))
    assert [c["text"] for c in got if "pins 1 (K) and 2 (A) changed places" in c["text"]], got


# ---------------------------------------------------------------- X16: the solder paste KiCad has is in the Altium library
_TABS = ('(pad "SH" thru_hole oval (at -3 1.5) (size 1 2.1) (drill oval 0.6 1.7) (layers "*.Cu" "*.Mask" "F.Paste"))',
         '(pad "SH" thru_hole oval (at 3 1.5 90) (size 1 2.1) (drill oval 0.6 1.7) (layers "*.Cu" "*.Mask" "F.Paste"))',
         '(pad "SH" thru_hole circle (at -3 -2) (size 1.4 1.4) (drill 0.8) (layers "*.Cu" "*.Mask" "*.Paste"))',
         '(pad "SH" thru_hole roundrect (at 3 -2 90) (size 1.2 1.6) (drill 0.6 (offset 0.2 0)) (layers "*.Cu" "*.Mask" "F.Paste") (roundrect_rratio 0.25))')
_oval = lambda w, h: min(w, h) * (max(w, h) - min(w, h)) + math.pi * min(w, h) ** 2 / 4


def _paste(rec, layer=AL.TOP_PASTE):
    """(area in mm2, 0.01 mm cells) of the paste windows a .PcbLib read back has on one side; its pads' own openings not counted."""
    mm = lambda v: v * 2.54e-6
    polys = []
    for r in rec["records"]:
        if r.get("layer") == layer and r["type"] == "region":
            polys.append([(mm(x), mm(y)) for x, y in r["pts"]])
        elif r.get("layer") == layer and r["type"] == "fill":
            polys.append([(mm(r[a]), mm(r[b])) for a, b in (("x1", "y1"), ("x2", "y1"), ("x2", "y2"), ("x1", "y2"))])
    cells = CM.raster([[(x, -y) for x, y in q] for q in polys], (-20.0, -20.0), 0.01)
    return len(cells) / 1e4, cells


@lite
def test_paste_on_plated_holes_is_in_the_altium_library(tmp_path):
    t = _fp(*_PINS, *_TABS)
    rec = _read_back(tmp_path, t)
    top, cells = _paste(rec)
    want = 2 * _oval(1, 2.1) + _oval(1.4, 1.4) + 1.2 * 1.6 - (4 - math.pi) * 0.3 ** 2
    assert abs(top - want) < 0.05, (top, want)
    has = lambda x, y: (int((x + 20) * 100), int((y + 20) * 100)) in cells
    assert has(-3, 2.5) and not has(-2.4, 1.5) and has(4, 1.5) and not has(3, 2.1), "each window lies as its pad does"
    assert has(3.75, -2.2) and not has(3.75, -1.55), "and where the copper is, beside the hole"
    assert abs(_paste(rec, AL.BOTTOM_PASTE)[0] - _oval(1.4, 1.4)) < 0.02
    assert [d["msg"] for d in PY.footprint_pair(t, rec) if "3D" not in d["msg"]] == []


@lite
def test_a_paste_ratio_opens_the_same_paste(tmp_path):
    ep = '(pad "9" smd rect (at {} 0) (size 1.35 1.8) (layers "F.Cu" "F.Paste" "F.Mask") (solder_paste_margin_ratio -0.2))'
    t = _fp(*_PINS, ep.format(-0.7), ep.format(0.7))                    # the exposed pad of Diodes_PSOP-8: 60 % of each side
    for rec in (_read_back(tmp_path, t), AL.read_pcblib(AL.write_pcblib(tmp_path / "B.PcbLib", [AL.footprint_from_kicad(t)]))[0]):
        assert abs(_paste(rec)[0] - 2 * 1.35 * 0.6 * 1.8 * 0.6) < 0.03, _paste(rec)[0]
        assert [d["msg"] for d in PY.footprint_pair(t, rec) if "3D" not in d["msg"]] == []
    # one expansion says it on a round or square pad; also when the ratio is the footprint's, beside a margin
    ball = '(pad "A1" smd circle (at 0 0) (size 0.4 0.4) (layers "F.Cu" "F.Paste" "F.Mask"))'
    for head, margin in (("(solder_paste_ratio 0.05)", 0.02), ("(solder_paste_margin_ratio -0.1) (solder_paste_margin 0.01)", -0.03),
                         ("(solder_paste_margin_ratio -0.00000001)", None)):          # KiCad's own way to say none
        t = _fp(*_PINS, ball).replace('(attr smd)', f'(attr smd) {head}')
        f, _ = K.convert_footprint(t, "X", notes=[])
        got = next(p for p in f["pads"] if p["designator"] == "A1")["paste"]
        assert (got is None) if margin is None else abs(got - margin) < 1e-9, (head, got)
        assert [d["msg"] for d in PY.footprint_pair(t, _read_back(tmp_path, t)) if "3D" not in d["msg"]] == [], head


@lite
def test_an_opening_without_copper_keeps_its_shape_offset(tmp_path):
    """The paste of a Raspberry Pi Pico stands 0.8 mm beside its pads' centres."""
    lay = {AL.TOP_PASTE: '"F.Paste"', AL.TOP_SOLDER: '"F.Mask"'}
    for turn, x, y in (("", 0.8, 0.3), (" 90", 0.3, -0.8), (" 30", 0.8428, -0.1402)):       # KiCad: y down, turned to the left
        for layer, name in lay.items():
            for shape in ("rect", "circle", "custom"):
                more = f"(options (clearance outline) (anchor rect)) (primitives {_poly(-0.5, -0.3, 0.5, 0.3)})" if shape == "custom" else ""
                size = "1 1" if shape == "circle" else "1 0.6"
                t = _fp(*_PINS, f'(pad "" smd {shape} (at 0 0{turn}) (size {size}) (drill (offset 0.8 0.3)) (layers {name}) {more})')
                rec = _read_back(tmp_path, t)
                assert _errors(PY.footprint_pair(t, rec)) == [], (turn, layer, shape)
                area, cells = _paste(rec, layer)
                i, j = (sum(c[k] for c in cells) / len(cells) / 100 - 20 for k in (0, 1))
                assert abs(i - x) < 0.01 and abs(abs(j) - abs(y)) < 0.01, (turn, layer, shape, i, j)


@lite
def test_an_older_library_without_that_paste_is_said_not_held(tmp_path):
    """Libraries released before have no such windows: a warning on the part, and any other lost paste is an error as before."""
    lost = lambda f: f.update(regions=[r for r in f["regions"] if r[1] not in (AL.TOP_PASTE, AL.BOTTOM_PASTE)])
    t = _fp(*_PINS, *_TABS)
    ds = PY.footprint_pair(t, _read_back(tmp_path, t, lost))
    assert _errors(ds) == [] and any(d["level"] == "warn" and "paste" in d["msg"] for d in ds), ds
    one = _fp(*_PINS, '(pad "9" smd rect (at 0 0) (size 1.35 1.8) (layers "F.Cu" "F.Paste" "F.Mask") (solder_paste_margin_ratio -0.2))')

    def full(f):                                                        # ecadlib up to 0.4.2: the ratio ignored
        f["fills"] = [r for r in f["fills"] if r[4] != AL.TOP_PASTE]
        next(p for p in f["pads"] if p["designator"] == "9")["paste"] = None
    ds = PY.footprint_pair(one, _read_back(tmp_path, one, full))
    assert _errors(ds) == [] and any(d["level"] == "warn" and "paste" in d["msg"] for d in ds), ds
    windows = _fp(*_PINS, *_TABS, *(f'(pad "" smd roundrect (at {x} 0) (size 0.8 0.8) (layers "F.Paste") (roundrect_rratio 0.25))' for x in (-0.6, 0.6)))
    assert _errors(PY.footprint_pair(windows, _read_back(tmp_path, windows, lost))), "the exposed pad's own windows are gone too"

    def one_less(f):
        f["regions"].remove(next(r for r in f["regions"] if r[1] == AL.TOP_PASTE))
    assert _errors(PY.footprint_pair(t, _read_back(tmp_path, t, one_less))), "one window of four gone: no older library"


@lite
def test_an_exposed_pad_in_four_quarters_with_a_paste_ratio_is_released(tmp_path):
    """Four pads 9 that meet at the origin (Diodes_PSOP-8): Altium's grid ends them nanometres beside it, which is no missing pad."""
    quarters = "".join(f'(pad "9" smd rect (at {x} {y}) (size 1.35 1.8) (layers "F.Cu" "F.Mask" "F.Paste") (solder_paste_margin_ratio -0.2))'
                       for x in (-0.675, 0.675) for y in (-0.9, 0.9))
    leads = "".join(f'(pad "{n}" smd rect (at {-2.7 if n < 5 else 2.7} {(n - 2.5) * 1.27 if n < 5 else (6.5 - n) * 1.27}) (size 1.5 0.6) '
                    '(layers "F.Cu" "F.Mask" "F.Paste"))' for n in range(1, 9))
    text = _fp(leads, quarters)
    rec = _read_back(tmp_path, text)
    got = _errors(PY.release_diffs(text, rec))
    assert got == [], got
    small = text.replace("(size 1.35 1.8)", "(size 1.35 1.7)", 1)          # one quarter of other copper is still held
    assert _errors(PY.release_diffs(small, rec)), "a smaller quarter must be held"


@lite
def test_paste_on_a_plated_hole_with_cut_corners_or_a_drawn_shape_is_the_same(tmp_path):
    for pad in ('(pad "1" thru_hole trapezoid (at 0 0) (size 2 1.4) (rect_delta 0 0.3) (drill 0.7) (layers "*.Cu" "*.Mask" "F.Paste"))',
                '(pad "1" thru_hole roundrect (at 0 0) (size 2 1.4) (drill 0.7) (layers "*.Cu" "*.Mask" "F.Paste") (roundrect_rratio 0) (chamfer_ratio 0.25) (chamfer top_left))',
                '(pad "1" thru_hole custom (at 0 0) (size 1.4 1.4) (drill 0.7) (layers "*.Cu" "*.Mask" "F.Paste") (options (clearance outline) (anchor circle)) '
                '(primitives (gr_poly (pts (xy 0 -0.4) (xy 1.6 -0.4) (xy 1.6 0.4) (xy 0 0.4)) (width 0) (fill yes))))'):
        text = _fp(pad)
        rec = _read_back(tmp_path, text)
        got = _errors(PY.release_diffs(text, rec))
        assert got == [], (pad, got)
        assert len(_paste(rec)[1] ^ _copper(rec)[1]) < 250, pad                # the paste is the pad's own shape (0.01 mm cells)


# ---------------------------------------------------------------- unplated holes: with copper round them, and in the middle of a pad
def _np(shape, size, drill, at="0 0", layers='"*.Cu" "*.Mask"', kind="np_thru_hole", more=""):
    return f'(pad "" {kind} {shape} (at {at}) (size {size}) (drill {drill}) (layers {layers}) {more})'


def _finger(text=None, file=None):
    from ecadlib import fingerprint as FP
    return FP.of_files(str(file)) if file else FP.build("T", None, *FP.kicad_footprint(text), tool="kicad")


@lite
def test_copper_round_an_unplated_hole_is_in_the_altium_library(tmp_path):
    """KiCad draws the ring of a pad that is larger than its hole (Connector_SFP_and_Cage: 2 mm on 1.55 mm). It was dropped."""
    drawn = f"(options (clearance outline) (anchor circle)) (primitives {_poly(0, -0.4, 2, 0.4)})"
    for pad, want in ((_np("circle", "2 2", "1.55"), math.pi), (_np("rect", "3 2", "1.55", "0 0 30"), 6), (_np("rect", "1.5 1.5", "1.5"), 2.25),
                      (_np("oval", "3 2", "oval 2 1", "0 0 90"), math.pi + 2), (_np("circle", "2 2", "2 (offset 0.4 0)"), math.pi),
                      (_np("custom", "1.6 1.6", "1", more=drawn), 2.998)):
        assert abs(_shape(tmp_path, pad)[0] - want) < 0.03, pad
        rec = AL.read_pcblib(tmp_path / "X.PcbLib")[0]
        assert abs(_copper(rec, "B")[0] - want) < 0.03 and not [r for r in rec["records"] if r["type"] == "pad" and r["plated"] and r["hole"]], pad
        back = KE.footprint_from_pcblib(tmp_path / "X.PcbLib", "X", [])
        assert _errors(PY.footprint_pair(back, rec, export=True)) == [], pad
        assert _finger(_fp(pad))["hashes"]["gid"] == _finger(file=tmp_path / "X.PcbLib")["hashes"]["gid"] or "custom" in pad, pad
    for hole in (_np("circle", "1.55 1.55", "1.55"), _np("circle", "1.4 1.4", "1.55"), _np("oval", "2 1", "oval 2 1", "0 0 90"),
                 _np("circle", "2 2", "1.55", layers='"*.Mask"')):                       # only a hole: no copper in either tool
        assert _shape(tmp_path, hole)[0] == 0, hole


@lite
def test_copper_at_a_hole_that_is_not_the_same_in_altium_holds(tmp_path):
    ring = _fp(*_PINS, _np("circle", "2 2", "1.55"))
    older = _read_back(tmp_path, ring, lambda f: f["pads"][-1].update(w=1.55, h=1.55))          # a library from before 2026-12-22
    assert _errors(PY.footprint_pair(ring, older)), "the ring is missing"
    for kind in ("np_thru_hole", "thru_hole"):                         # an Altium pad with a hole has its copper on both sides
        t = _fp(*_PINS, _np("circle", "2 2", "1.55", layers='"F.Cu" "F.Mask"', kind=kind))
        got = _errors(PY.footprint_pair(t, _read_back(tmp_path, t)))
        assert any("B.Cu copper" in m for m in got), (kind, got)


@lite
def test_a_hole_that_gets_or_loses_its_copper_is_a_change(tmp_path):
    from ecadlib import change_diff as CD
    bare, ring = _fp(*_PINS, _np("circle", "1.55 1.55", "1.55")), _fp(*_PINS, _np("circle", "2 2", "1.55"))
    _read_back(tmp_path, bare).clear(), (tmp_path / "X.PcbLib").rename(tmp_path / "bare.PcbLib"), _read_back(tmp_path, ring)
    for a, b in ((_finger(bare), _finger(ring)), (_finger(file=tmp_path / "bare.PcbLib"), _finger(file=tmp_path / "X.PcbLib"))):
        assert [(c["class"], c["text"]) for c in CD.diff(a, b) if "pad" in c["what"]] == [("geometry-major", "pad (unnumbered) has copper round its hole")]
        assert [c["class"] for c in CD.diff(b, a) if "pad" in c["what"]] == ["geometry-major"]
        assert CD.diff(b, copy.deepcopy(b)) == []


@lite
def test_a_pad_with_an_unplated_hole_at_its_centre_can_be_compared(tmp_path):
    """MEMS microphones (ICS-43434, IM69D130). A hole has no pad size, and sorting None beside numbers stopped every publisher."""
    from ecadlib import change_diff as CD
    hole, square = _np("circle", "0.5 0.5", "0.5", layers='"*.Mask"'), '(pad "3" smd rect (at 0 0) (size 1.625 1.625) (layers "F.Cu" "F.Mask"))'
    turned = _custom("3", "0.6625 0 90", '(gr_circle (center 0 -0.6625) (end 0.6625 -0.6625) (width 0.3) (fill no))', '"F.Cu" "F.Mask"')
    for pad, middle in ((square, True), (turned, False), (_PORT[0], False)):
        text = _fp(*_PINS, pad, hole)
        rec = _read_back(tmp_path, text)
        assert _errors(PY.footprint_pair(text, rec)) == [] and ((2000, 2000) in _copper(rec)[1]) == middle, pad
        for a in (_finger(text), _finger(file=tmp_path / "X.PcbLib")):
            b = copy.deepcopy(a)
            b["hashes"] = {}                                         # another field changed: the pads are compared
            assert not [c for c in CD.diff(a, b) if c["area"] == "footprint"], pad


@lite
def test_the_paste_a_pad_gets_is_compared_not_how_it_is_written(tmp_path):
    """A paste ratio is a window over the pad in Altium and one number in KiCad: 81 % left on every size of pad is a warning, as the
    same paste margin is; a pad that loses a third of its paste is held."""
    from ecadlib import change_diff as CD
    lay = '(layers "F.Cu" "F.Paste" "F.Mask")'
    pad = lambda size, ratio=None: f'(pad "9" smd rect (at 0 0) (size {size}) {lay}' + (f" (solder_paste_margin_ratio {ratio}))" if ratio else ")")
    split = lambda n, size: '(pad "9" smd rect (at 0 0) (size 2 1) (layers "F.Cu" "F.Mask"))' + "".join(
        f'(pad "" smd rect (at {x} 0) (size {size} 0.8) (layers "F.Paste"))' for x in (-0.5, 0.5)[:n])

    def worst(old, new, altium=True):
        """The class of the change in both tools, and what is said of pad 9."""
        got = []
        for t in (old, new):
            _read_back(tmp_path, _fp(*_PINS, t))
            got.append((_finger(_fp(*_PINS, t)), _finger(file=tmp_path / "X.PcbLib")))
        changes = [CD.diff(a, b) for a, b in zip(*got)]
        return [CD.worst(c) for c in changes], [c["text"] for cs in changes for c in cs if "of the solder paste" in c["text"] or "solder paste now" in c["text"]]
    for size in ("0.3 1.5", "0.8 0.95", "5 3"):
        for ratio in ("-0.05", "-0.1"):
            for old, new in ((pad(size), pad(size, ratio)), (pad(size, ratio), pad(size))):
                assert worst(old, new) == (["geometry-minor"] * 2, []), (size, ratio, worst(old, new))
        classes, said = worst(pad(size), pad(size, "-0.2"))
        assert classes == ["geometry-major"] * 2 and "pad 9 gets 36 % of the solder paste it had" in said, (size, classes, said)
    assert worst(pad("2 1"), split(2, 0.9)) == (["geometry-minor"] * 2, [])            # one opening -> two windows, 72 %
    classes, said = worst(pad("2 1"), split(1, 0.9))
    assert classes == ["geometry-major"] * 2 and said == ["pad 9 gets 36 % of the solder paste it had"] * 2, (classes, said)
    assert worst(split(2, 0.9), split(0, 0))[0] == ["geometry-major"] * 2


@lite
def test_the_paste_of_lines_strokes_and_turned_outlines_takes_the_margin(tmp_path):
    """Second review 2026-12-22: a pad drawn with a line, and a trapezoid or cut corners turned by 30 degrees with a margin, were held
    though they were right; the paste of a stroke did not shrink with the pad's margin."""
    square = '(gr_poly (pts (xy -1 -1) (xy 1 -1) (xy 1 1) (xy -1 1)) (width 0.3) (fill yes))'
    line = '(gr_line (start 0 0) (end 2 0) (width 0.6))'
    margin = "(solder_paste_margin {}) (solder_mask_margin 0.05)"
    for prims, size, m, want in ((square, "0.4 0.4", -0.1, 2.1 ** 2), (square, "0.4 0.4", -0.25, 1.8 ** 2), (line, "0.4 0.4", 0, _oval(2.6, 0.6)),
                                 (line, "0.4 0.4", -0.1, _oval(2.4, 0.4)), (line, "0.4 0.4", -0.25, _oval(2.1, 0.1)), (line, "0.4 0.4", -0.3, 0.0)):
        t = _fp(_custom("1", "0 0", prims, size=size, anchor="rect", more=margin.format(m)))
        rec = _read_back(tmp_path, t)
        assert abs(_paste(rec)[0] - want) < 0.03 and _errors(PY.footprint_pair(t, rec)) == [], (prims[:8], m, _paste(rec)[0], want)
    for shape in ("trapezoid", "roundrect"):
        more = "(rect_delta 0 0.3)" if shape == "trapezoid" else "(roundrect_rratio 0) (chamfer_ratio 0.2) (chamfer top_left)"
        for paste, mask in ((-0.05, 0.05), (0.05, -0.05), (0, 0.1)):
            t = _fp(f'(pad "1" smd {shape} (at 0 0 30) (size 2 1) (layers "F.Cu" "F.Paste" "F.Mask") {more} '
                    f'(solder_paste_margin {paste}) (solder_mask_margin {mask}))')
            assert _errors(PY.footprint_pair(t, _read_back(tmp_path, t))) == [], (shape, paste, mask)
    curved = _custom("", "0 2", '(gr_arc (start 0 0) (mid 1 0.9) (end 2 0) (width 0.35))', layers='"F.Paste"')      # a paste window with a curve
    assert _errors(PY.footprint_pair(_fp(*_PINS, curved), _read_back(tmp_path, _fp(*_PINS, curved)))) == []


@lite
def test_a_margin_that_leaves_no_paste_leaves_none(tmp_path):
    for shape, more in (("rect", ""), ("circle", ""), ("trapezoid", "(rect_delta 0 0.2)"), ("roundrect", "(roundrect_rratio 0) (chamfer_ratio 0.2) (chamfer top_left)")):
        for kind in ("smd", "thru_hole"):
            t = _fp(*_PINS, f'(pad "3" {kind} {shape} (at 0 0) (size 1 1) {"(drill 0.5)" if kind == "thru_hole" else ""} (layers "F.Cu" "F.Paste" "F.Mask" '
                            f'{chr(34)}B.Cu{chr(34)}) {more} (solder_paste_margin -1))'.replace(' "B.Cu"', "" if kind == "smd" else ' "B.Cu"'))
            rec = _read_back(tmp_path, t)
            assert _paste(rec)[0] == 0 and _errors(PY.footprint_pair(t, rec)) == [], (shape, kind)


@lite
def test_an_smd_pad_on_both_sides_is_held(tmp_path):
    """Altium's SMD pad is on one side: the copper on the other one was lost without a word."""
    for layers in ('"F.Cu" "B.Cu"', '"F&B.Cu" "*.Mask"', '"*.Cu" "*.Mask"'):
        for pad in (f'(pad "3" smd rect (at 0 0) (size 2 1) (layers {layers}))',
                    _custom("3", "0 0", "(gr_poly (pts (xy -1 -1) (xy 1 -1) (xy 1 1)) (width 0) (fill yes))", layers, anchor="rect")):
            t = _fp(*_PINS, pad)
            f, _ = K.convert_footprint(t, "X", notes=(notes := []))
            assert next(p for p in f["pads"] if p["designator"] == "3")["layer"] == AL.TOP and K.lost_copper(notes) == ["pad 3 on B.Cu x1"], (layers, notes)
            assert any("B.Cu copper extent" in m and "Altium nothing more" in m for m in _errors(PY.footprint_pair(t, _read_back(tmp_path, t)))), layers


@lite
def test_copper_that_is_not_written_to_altium_holds_the_part(tmp_path):
    font, line = "(effects (font (size 1 1) (thickness 0.2)))", "(stroke (width 0.2) (type solid))"
    square = "(pts (xy -1 1) (xy 1 1) (xy 1 3) (xy -1 3))"
    drawn = {"text": f'(fp_text user "ANT" (at 0 2) (layer "%s") {font})', "curve": f'(fp_curve {square} {line} (layer "%s"))',
             "property": f'(property "Reference" "REF**" (at 0 2) (layer "%s") {font})',
             "zone": f'(zone (net 0) (net_name "") (layer "%s") (hatch edge 0.5) (fill yes) (polygon {square}))'}
    free = [f'(property "Datasheet" "x" (at 0 2) (layer "F.Cu") (hide yes) {font})', f'(property "Sim" "" (at 0 2) (layer "F.Cu") {font})',
            f'(zone (net 0) (net_name "") (layer "F.Cu") (hatch edge 0.5) (keepout (tracks not_allowed) (vias not_allowed)) (polygon {square}))']

    def built(item):
        (tmp_path / "T.kicad_mod").write_text(_fp(*_PINS, item), encoding="utf-8")
        rep = K.import_part({"footprint": str(tmp_path / "T.kicad_mod"), "height_mm": 1.0}, tmp_path / "out", None, write=False)
        return rep["ok"], rep.get("error") or ""
    for what, item in drawn.items():
        for layer in ("F.Cu", "B.Cu", "In1.Cu"):
            ok, said = built(item % layer)
            assert not ok and f"copper not written to the .PcbLib ({what} on {layer} x1)" in said, (what, layer, said)
        assert built(item % "F.Fab") == (True, ""), what
    both = f'(fp_poly {square} (stroke (width 0) (type solid)) (fill solid) (layers "F.Cu" "F.Mask"))'               # as KiCad 9 writes it
    assert not built(both)[0] and built(both.replace('layers "F.Cu" "F.Mask"', 'layer "F.Cu"'))[0]
    stack = '(pad "3" thru_hole circle (at 0 2) (size 1 1) (drill 0.5) (layers "*.Cu" "*.Mask") %s)'                    # a pad with another shape on the back
    assert built(stack % "")[0] and "padstack on B.Cu" in built(
        stack % '(padstack (mode front_inner_back) (layer "Inner" (shape circle) (size 1 1)) (layer "B.Cu" (shape rect) (size 2 2)))')[1]
    for item in free:                                                   # hidden, empty, or no copper at all
        assert built(item) == (True, ""), item


# ---------------------------------------------------------------- T15: a ball map that is not the package's is held where the grid can show it
def _grid(n, names=None, half=False):
    """An n x n ball grid as ecadlib builds it, its balls renamed; half: every second row shifted by half a pitch."""
    text = F.build({"name": f"BGA-{n * n}_{n}x{n}", "package_type": "bga", "rows": n, "cols": n, "pitch": 0.8, "height_max": 1.2, "body_length": n * 0.8 + 1,
                    "body_width": n * 0.8 + 1, "ball_diameter": 0.45, "pin_count": n * n})[0]
    if half:
        text = re.sub(r'(\(pad "[BDFHKM]\d+" smd \w+\s*\(at )(-?[\d.]+)', lambda m: m[1] + f"{float(m[2]) + 0.4:g}", text)
    return re.sub(r'\(pad "([^"]*)"', lambda m: f'(pad "{(names or {}).get(m[1], m[1])}"', text)


_bga = lambda text: [m for level, rule, m in FC.check(text) if level == "error" and rule == "bga"]
_ROWS = "ABCDEFGHJKLM"


@lite
def test_two_exchanged_balls_are_held_on_a_full_grid_from_three_rows_up():
    for n in (3, 4, 5, 8, 12):
        assert _bga(_grid(n)) == [], n
        for a, b in (("B2", f"{_ROWS[n - 1]}{n}"), ("B2", f"B{n}"), ("B2", f"{_ROWS[n - 1]}2")):     # another row and column, one row, one column
            got = _bga(_grid(n, {a: b, b: a}))
            assert got and a in got[0] and b in got[0], (n, a, b, got)
    assert not [m for m in _bga(_grid(5, half=True)) if "disagree" in m]      # staggered rows: a number has two columns by right


@lite
def test_a_ball_map_mirrored_and_turned_is_held_and_one_only_turned_is_not():
    for n in (4, 6, 12):
        cells = [(i, j) for i in range(n) for j in range(n)]
        name = lambda i, j: f"{_ROWS[i]}{j + 1}"
        assert _bga(_grid(n, {name(i, j): name(j, n - 1 - i) for i, j in cells})) == [], n      # turned by 90 degrees: the part fits, turned
        got = _bga(_grid(n, {name(i, j): name(j, i) for i, j in cells}))                        # A1 stays, A2 is below it: no turn fits
        assert got and "mirrored" in got[0], (n, got)


@lite
def test_pads_with_letters_that_are_no_ball_grid_are_not_judged():
    """A connector's A and B side in one row, and a dual transistor's G1 / S1 / D1 pads."""
    row = "".join(f'(pad "{s}{n}" smd rect (at {(n - 6.5) * 1.0 + (0.5 if s == "B" else 0):g} 0) (size 0.3 1.2) (layers "F.Cu" "F.Mask" "F.Paste"))' for n in range(1, 13) for s in "AB")
    dual = "".join(f'(pad "{n}" smd rect (at {x} {y}) (size 0.5 0.4) (layers "F.Cu" "F.Mask" "F.Paste"))'
                   for n, x, y in (("S1", -1, -0.65), ("G1", -1, 0), ("D2", -1, 0.65), ("S2", 1, 0.65), ("G2", 1, 0), ("D1", 1, -0.65)))
    for pads in (row, dual):
        assert _bga(_fp(pads)) == [], _bga(_fp(pads))


# ---------------------------------------------------------------- X14: the datasheet link of a KiCad symbol is the part's own
@lite
def test_a_part_without_a_datasheet_does_not_get_the_generic_symbols_link():
    generic = {"Reference": "J", "Datasheet": "https://www.usb.org/sites/default/files/USB%20Type-C%20Spec.zip"}
    part = lambda **par: {"name": "P", "parameters": [{"name": k.replace("_", " "), "value": v} for k, v in par.items()]}
    link = lambda **par: dict(KE.plan_fields(part(**par), "lib", "fp", generic))["Datasheet"]
    assert link(Manufacturer_Part_Number="USB4105-GF-A") == ""
    assert link(Manufacturer_Part_Number="USB4105-GF-A", ComponentLink2URL="https://gct.co/usb4105.pdf") == "https://gct.co/usb4105.pdf"
    assert link(Value="USB-C") == generic["Datasheet"]               # no part number: the symbol's own link is all there is


# ---------------------------------------------------------------- after the upgrade: a library the version before delivered
_MIC, _USB = "ICS-43434", "USB4105-GF-A"


def _old_library(tmp_path):
    """What the code of commit 0524b3ec made from the bom.csv and the cache (KiCad's own files) in the archive, with `librarian bom.csv
    -o lib --sources kicad,standard --offline --cache cache` and `dblib-sync lib/plan.json --to db`: the microphone's ring is a solid
    square; the USB socket is right, and only read in another way now (paste on its plated holes)."""
    import tarfile
    from pathlib import Path
    with tarfile.open(Path(__file__).parent / "fixtures" / "upgrade" / "r1221-microphone.tar.xz") as t:
        t.extractall(tmp_path, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    return tmp_path / "lib" / "plan.json"


def _ledger(plan, part):
    from ecadlib import ledger as LG
    return [(e["event"], e.get("revision")) for e in LG.Ledger(plan.parent).history(part)]


def _rows(text, part):
    return [" ".join(x.split()) for x in text.splitlines() if part in x and "skip" not in x.split()[:1]]


@lite
def test_an_older_library_syncs_and_only_its_wrong_copper_is_held(tmp_path):
    from ecadlib import fingerprint as FP, ledger as LG
    plan = _old_library(tmp_path)
    lg = LG.Ledger(plan.parent)
    assert lg.get_json(lg.head(_MIC)["fingerprint"])["schema"] < FP.SCHEMA == lg.fingerprint(lg.head(_MIC))["schema"]
    was = {p: _ledger(plan, p) for p in (_MIC, _USB)}
    square = (tmp_path / "db" / "PcbLib" / "InvenSense_ICS-43434-6_3.5x2.65mm.PcbLib").read_bytes()
    code, text = _run("dblib-sync", plan, "--to", tmp_path / "db")
    assert code == 0 and "error" not in text, text
    mic = _rows(text, _MIC)[0]
    assert mic.startswith("held") and "copper on F.Cu differs" in mic and "--refresh PART" in mic and "part approve" in mic and "sync" in mic, mic
    assert _rows(text, _USB)[0].startswith("up_to_date"), text
    assert (tmp_path / "db" / "PcbLib" / "InvenSense_ICS-43434-6_3.5x2.65mm.PcbLib").read_bytes() == square      # nothing half done
    code, text = _run("kicad-export", plan, "-o", tmp_path / "k", "--name", "L", "--offline", "--cache", tmp_path / "cache")
    assert code == 0 and "skipped" in _rows(text, _MIC)[0] and "--refresh PART" in text and "written" in _rows(text, _USB)[0], text
    code, text = _run("altium-pkg", plan, "-o", tmp_path / "p")
    assert code == 0 and "error" not in text, text
    code, text = _run("librarian", tmp_path / "bom.csv", "-o", plan.parent, "--sources", "kicad,standard", "--offline", "--cache", tmp_path / "cache")
    assert code == 2 and "change" not in text and f"held: {_MIC})" in text, text
    assert "no held changes" in _run("part", "status", plan.parent)[1]
    assert all([e for e in _ledger(plan, p) if e[0] != "publish"] == [e for e in was[p] if e[0] != "publish"] for p in was)      # no change is recorded


@lite
def test_refresh_approve_and_sync_put_the_right_copper_into_an_older_library(tmp_path):
    from ecadlib import ledger as LG
    plan = _old_library(tmp_path)
    lib = ("librarian", tmp_path / "bom.csv", "-o", plan.parent, "--sources", "kicad,standard", "--offline", "--cache", tmp_path / "cache")
    code, text = _run(*lib, "--refresh", _MIC)
    assert "change hold" in " ".join(text.split()) and "pad 3 shape rect -> custom" in text, text
    held = LG.Ledger(plan.parent).proposal(_MIC)
    assert _run("part", "approve", plan, "--part", _MIC, "--digest", held["digest"], "-m", "the ring is a ring", "--user", "Ann Lee")[0] == 0
    code, text = _run("dblib-sync", plan, "--to", tmp_path / "db")
    assert code == 0 and _rows(text, _MIC)[0].startswith("updated"), text
    rec, = AL.read_pcblib(tmp_path / "db" / "PcbLib" / "InvenSense_ICS-43434-6_3.5x2.65mm.PcbLib")
    ring = [r for r in rec["records"] if r["type"] == "region" and r["layer"] == AL.TOP]
    assert len(ring) == 2 and _errors(PY.footprint_pair((plan.parent / "models/KiCad/InvenSense_ICS-43434-6_3.5x2.65mm.kicad_mod").read_text(), rec)) == []
    code, text = _run(*lib)                                                 # and the next plain run has nothing to say
    assert code == 0 and "2 parts: 2 ready" in text, text


@lite
def test_the_librarians_rebuild_of_an_older_release_is_its_own_work(tmp_path):
    """A release line of an older reading never has today's digest: rebuilt as the same part, it is noted once and not blamed on an
    edit outside ecadlib (tests/test_rebuild_keeps_release_1201.py, for a library that was upgraded)."""
    import shutil
    from ecadlib import fingerprint as FP, ledger as LG
    from tests import test_rebuild_keeps_release_1201 as T
    lib = T._released(tmp_path)
    lg = LG.Ledger(lib)
    lines = [json.loads(x) for x in lg.path.read_text(encoding="utf-8").splitlines()]
    for e in lines:
        if e.get("fingerprint"):
            fp = lg.get_json(e["fingerprint"])
            fp.update(schema=FP.SCHEMA - 1, hashes={k: "0" * 64 for k in fp["hashes"]})
            e.update(fp["hashes"], fingerprint=lg.put_json(fp))
    lg.path.write_text("".join(json.dumps(e) + "\n" for e in lines), encoding="utf-8")
    shutil.rmtree(lg.store / "marks", ignore_errors=True)
    T._run(lib, lambda folder, items: T._sym(folder, "desc B"))              # the same part in other bytes
    for _ in range(2):
        T._run(lib)                                                          # later runs that skip it
    assert T._events(lib).count("rebuilt") == 1 and "overwritten" not in T._events(lib), T._events(lib)
