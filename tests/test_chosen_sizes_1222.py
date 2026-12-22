"""Right answers the checks refused (Sonnet 5.6 110-part run, 2026-12-21), and a hole KiCad's land must not replace.
  A  a read whose notes give a hole keeps out a KiCad land with another one (datasheet.note_hole)
  B  a bridge rectifier's pitch over 5 mm is real when it is KiCad's for its case (GBU4A 5.08, DNA40U2200GU 7.5 mm)
  C  an in-line bridge the read calls a pin header (KBU4A), and a ceramic DIP's body with length and width lettered
     the other way round (UCC1895J), are the package they were"""
import copy, time

from ecadlib import datasheet as D, stdparts as SP
from tests.test_bridge_land_1208 import AS_DRAWN, GUFP, KBU, THREE_PHASE
from tests.test_dip_body_on_rows_1207 import cdip
from tests.test_merged_pads_sides_1029 import tdson

GBU = {"name": "Diode_Bridge_Vishay_GBU", "package_type": "custom", "pin_count": 4, "pitch": 5.08,
       "body_length": {"min": 21.8, "max": 22.3}, "body_width": {"min": 3.3, "max": 3.56},
       "terminal_width": {"min": 1.02, "max": 1.27}, "source": {"drawing": "GBU", "page": 3},
       "pad_table": {"unit": "mm", "y_axis": "up", "view": "top", "origin": "pin1", "center_at": {"x": 7.62, "y": 0},
                     "default_pad": {"type": "tht", "shape": "oval", "w": 2.5, "h": 3.0, "drill": 1.6},
                     "pads": [{"number": str(i + 1), "x": 5.08 * i, "y": 0} for i in range(4)],
                     "body": {"x1": -3.405, "y1": -2.03, "x2": 18.645, "y2": 1.4}}}


def noted(spec, note):
    out = copy.deepcopy(spec)
    D.note_hole(out, [note])
    return out


def test_a_hole_in_the_notes_keeps_another_hole_of_kicads_out():
    """Stress test and review 2026-12-22: KiCad's 1.4 mm hole stood in for one the read's own notes give, whatever the
    wording. Whether a size was printed or chosen is not guessed: a needless hold, never a wrong hole."""
    kbu = dict(copy.deepcopy(KBU), unresolved=["drill"])
    assert SP.bridge_rescue(kbu, AS_DRAWN)[0]
    for note in ("Recommended drilling 2.2 mm.", "The drawing prints a 1.8 mm hole.", "Hole diameter 1.8 mm, pad 2.4 mm chosen.",
                 "The 1.8 mm drill was chosen based on the maker's PCB layout on page 7.", "The drawing prints a hole of dia. 1.8.",
                 "The 0.071 in holes are assumed to be plated.", "Drill: 2.2 mm (page 4).", "Openings of 2.0 mm are listed.",
                 "The maker recommends 1.8 mm round holes.", "Hole diameter shall be 1.8 mm.", "1.8 mm (0.071 in) holes.",
                 "Hole \u03c61.8 mm.", "hole \u2265 1.8 mm", "A 1.8 mm hole for the 1.3 mm lead.", "Holes of 1.8 mm, pads 2.6 mm.",
                 "The hole for each lead is 1.8 mm.", "Through-holes 1.8 mm.", "x " * 1500 + "hole 1.4 mm"):
        assert SP.bridge_rescue(noted(kbu, note), AS_DRAWN)[0] is None, note
    for note in ("The drawing prints a 1.4 mm hole.", "One 4.2 mm screw hole is in the tab.", "4 holes in a row.",
                 "The through-hole leads are 1.3 mm wide.", "NPTH guide holes of 3.25 mm.", "5.08 mm hole spacing.",
                 "The 1.4 mm holes are 5.08 mm apart.", "Pads of 2.6 mm around the 1.4 mm holes.", "The hole suits a 1.3 mm lead.",
                 "A through-hole part with 1.3 mm leads."):
        assert SP.bridge_rescue(noted(kbu, note), AS_DRAWN)[0], note
    assert SP.bridge_rescue(dict(kbu, terminal_width={"min": 1.8, "max": 2.0}), AS_DRAWN)[0] is None


def test_odd_notes_take_no_time():
    t = time.monotonic()
    for note in ("hole" + " " * 5000, "hole " + "1" * 20000, "1" * 20000 + " hole", "hole " * 5000, "." * 9000 + "drill", None, {"a": 1}):
        noted(dict(copy.deepcopy(KBU), unresolved=["drill"]), note)
    assert time.monotonic() - t < 2


def test_a_read_that_gives_its_hole_is_left_alone():
    assert noted(GBU, "The 1.8 mm hole is printed.") == GBU              # nothing unread: the read's own numbers decide


def test_a_bridge_whose_table_has_another_pitch_does_not_get_kicads_land():
    assert SP.bridge_rescue(dict(GUFP, pitch=None), THREE_PHASE)[0]
    off = dict(copy.deepcopy(GUFP), pitch=None)
    for i, p in enumerate(off["pad_table"]["pads"]):
        p["x"] = 7.0 * i
    assert SP.bridge_rescue(off, THREE_PHASE)[0] is None


# ---------------------------------------------------------------- B: pitch
def test_a_bridges_own_pitch_over_5_mm_is_not_a_unit_slip():
    def slips(spec):
        review = []
        D.sanity(copy.deepcopy(spec), review)
        return [r for r in review if r.startswith("pitch:")]
    assert not slips(GBU) and not slips(dict(GUFP, pitch=7.5))
    assert slips(dict(GBU, pitch=7.5)) and slips(dict(GBU, pitch=50))    # not the GBU's pitch; mils labelled mm
    assert slips(dict(GUFP, name="SIP-5", source={"drawing": "Fig. 1"}))  # no case KiCad has: a person checks the unit
    assert slips(dict(GUFP, pin_count=4))
    to247 = dict(copy.deepcopy(GUFP), name="TO-247-3", source={"drawing": "TO-247"}, pitch=10.9, pin_count=3)
    assert slips(to247)                                                  # 5.44 read twice
    smd = copy.deepcopy(GUFP)
    smd["pad_table"]["default_pad"] = {"type": "smd", "w": 2.5, "h": 3.0}
    for p in smd["pad_table"]["pads"]:
        p.pop("type"), p.pop("drill"), p.pop("d")
    assert slips(smd) and slips(tdson(pitch=5.08))                       # surface mount: as before
    assert slips({"package_type": "pin_header", "mount": "tht", "pin_count": 4, "pitch": 7.5})


# ---------------------------------------------------------------- C: the package under another word
def test_a_bridge_called_a_pin_header_gets_kicads_land():
    s = dict(KBU, package_type="pin_header", mount="tht", rows=4, cols=1)             # KBU4A, Opus 5.5
    assert SP.bridge_rescue(s, AS_DRAWN)[0] == "Diode_Bridge_Vishay_KBU"
    assert SP.bridge_rescue(dict(s, mount="smd"), AS_DRAWN)[0] is None
    assert SP.bridge_rescue(dict(s, name="4-pin header", source={"drawing": "Fig. 1"}), AS_DRAWN)[0] is None


def test_a_dip_body_with_length_and_width_the_other_way_is_not_held():
    long = {"min": 24.0, "nom": 24.76, "max": 26.92}
    s = cdip(body_width=long, body_length={"min": 6.22, "nom": 6.92, "max": 7.62})    # UCC1895J, Sonnet 5.6
    assert D.body_on_holes(s) is None
    s = cdip(body_width=long, body_length={"min": 6.1, "nom": 6.35, "max": 6.6})      # the outline is not that wide
    assert D.body_on_holes(s)
    s = cdip(body_width={"min": 9.8, "nom": 10.0, "max": 10.2}, body_length={"min": 7.4, "nom": 7.6, "max": 7.8})
    assert D.body_on_holes(s)                                                         # nor is the other size the body's
