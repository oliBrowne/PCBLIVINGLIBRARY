"""Code audit 2026-12-21, group altium-copper: what reaches the Altium and KiCad library is the copper, the paste and the
pins that were checked, and one held part does not block a whole delivery.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_altium_copper"""
import math

from ecadlib import altium_lib as AL, kicad_import as K, parity as PY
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
