"""Right answers the checks refused, and guesses they let through (Sonnet 5.6 110-part run, 2026-12-21).
  A  a through-hole read that says only in its notes that it chose the hole or the pads: the guess is taken as not
     printed (datasheet.drop_chosen), so a DIP or an in-line bridge gets KiCad's land and a Neutrik socket is held
     unbuilt, as the same read is when it lists the size in unresolved
  B  a through-hole pitch over 5 mm is a real one (GBU4A 5.08 mm, DNA40U2200GU 7.5 mm)
  C  an in-line bridge the read calls a pin header (KBU4A), and a ceramic DIP's body with length and width lettered
     the other way round (UCC1895J), are the package they were
The notes are the read's own words."""
import copy

from ecadlib import datasheet as D, ds_route as DR, stdparts as SP
from tests.test_bridge_land_1208 import AS_DRAWN, GUFP, KBU, THREE_PHASE, header
from tests.test_dip_body_on_rows_1207 import cdip
from tests.test_merged_pads_sides_1029 import ext_for, tdson
from tests.test_tht_copper_unread_1209 import sized, xlr

GBU = {"name": "Diode_Bridge_Vishay_GBU", "package_type": "custom", "pin_count": 4, "pitch": 5.08,
       "body_length": {"min": 21.8, "max": 22.3}, "body_width": {"min": 3.3, "max": 3.56},
       "terminal_width": {"min": 1.02, "max": 1.27}, "source": {"drawing": "GBU", "page": 3},
       "pad_table": {"unit": "mm", "y_axis": "up", "view": "top", "origin": "pin1", "center_at": {"x": 7.62, "y": 0},
                     "default_pad": {"type": "tht", "shape": "oval", "w": 2.5, "h": 3.0, "drill": 1.6},
                     "pads": [{"number": str(i + 1), "x": 5.08 * i, "y": 0} for i in range(4)],
                     "body": {"x1": -3.405, "y1": -2.03, "x2": 18.645, "y2": 1.4}}}
GBU_NOTE = ("No recommended PCB layout is given. The 1.6 mm drill and 2.5 x 3.0 mm pads are design choices based on the "
            "maximum lead section of 1.27 x 0.66 mm (width x thickness). Review them before use.")
GBU_PINS = [("1", "+"), ("2", "~"), ("3", "~"), ("4", "-")]
XLR_NOTES = {
    "NC3FAAV1-0": "Pad copper diameters (2.6 mm for the 1.6 mm holes, 2.2 mm for the 1.2 mm hole) are chosen here; the "
                  "datasheet gives only hole sizes and positions. Check them against your fab's annular ring rules.",
    "NC3FBH2-DA": "The drawing gives hole sizes only (4x dia 1.6, 2x dia 1.2). The copper pad diameters of 2.6 and 2.2 "
                  "mm were chosen here and are not from the datasheet.",
    "NC3MBV-1": "The pad diameter of 2.6 mm is a design choice, not a datasheet value. The drawing gives only the 3x "
                "1.6 mm holes (layout tolerance \u00b10.05 mm), so check the annular ring against your fab rules.",
}


def told(spec, *notes):
    out, review = copy.deepcopy(spec), []
    return D.drop_chosen(out, list(notes), review), out, review


def test_a_hole_the_read_says_it_chose_is_not_the_datasheets():
    assert SP.bridge_rescue(GBU, GBU_PINS)[0] is None                    # as read: the guess stood for a printed hole
    what, spec, review = told(GBU, GBU_NOTE)
    assert what == "hole" and D.drill_unread(spec) and review
    assert SP.bridge_rescue(spec, GBU_PINS)[0] == "Diode_Bridge_Vishay_GBU"    # the maker's case, KiCad's hole and pad
    other = dict(GBU, name="SIP-4 module", source={"drawing": "Fig. 1"})
    assert D.tht_holes_unread(other) is None
    line = D.tht_holes_unread(told(other, GBU_NOTE)[1])
    assert line and "prints no hole size" in line, line                  # no KiCad case: held, not built on the guess


def test_a_dip_with_chosen_holes_takes_kicads_dip_pads():
    dip = {"name": "CDIP-20_W7.62mm", "package_type": "custom", "pin_count": 20, "pitch": 2.54,
           "pad_table": {"unit": "mm", "y_axis": "down", "origin": "pin1",
                         "default_pad": {"type": "tht", "w": 1.6, "h": 1.6, "drill": 1.0, "shape": "oval"},
                         "arrays": [{"count": 10, "x": 0, "y": 0, "dy": 2.54, "first_number": 1},
                                    {"count": 10, "x": 7.62, "y": 22.86, "dy": -2.54, "first_number": 11}]}}
    spec = told(dip, "The 1.0 mm drill and 1.6 mm pad are design choices, not datasheet values; the lead is 0.36-0.66 "
                     "mm wide and 0.20-0.36 mm thick.")[1]
    assert D.standard_dip_holes(dip) is None
    assert D.standard_dip_holes(spec)["pad_table"]["default_pad"]["drill"] == 0.8


def test_copper_the_read_says_it_chose_is_held_as_not_printed():
    read = xlr(unresolved=None)
    for p, d in zip(read["pad_table"]["pads"], (2.6, 2.6, 2.2)):
        p["d"] = d
    assert D.tht_copper_unread(read) is None and DR.unread_copper(read) == []       # built on the guess, 2026-12-21
    for part, note in XLR_NOTES.items():
        what, spec, _ = told(read, note)
        assert what == "copper", part
        assert D.tht_copper_unread(spec), part
        assert not D.drill_unread(spec), part                            # the holes are the drawing's
    assert read["pad_table"]["pads"][0]["d"] == 2.6                      # the answer as given is not changed


def test_a_headers_chosen_copper_is_sized_by_kicads_rule():
    read = sized(header(note="height_max"), 1.9)
    assert not DR.rule_sized_pads(read)
    what, spec, _ = told(read, "Pad copper size (1.9 mm) is not given in the datasheet and is a typical value.")
    assert what == "copper" and DR.rule_sized_pads(spec)


def test_a_note_that_chooses_nothing_in_the_table_changes_nothing():
    for note in ("The 1.6 mm drill is printed in the PCB layout on page 3.",
                 "The top view was chosen for the pad table.",
                 "A 0.9 mm drill was chosen for the locating peg.",          # no such hole in the table
                 "The body outline of 3.0 mm is a design choice.",
                 "Pin 1 = + was assigned (KiCad order)."):
        what, spec, review = told(GBU, note)
        assert what is None and spec == GBU and not review, note
    printed = dict(GBU, drill={"nom": 1.6})                              # a hole the read cites as printed stays
    assert told(printed, GBU_NOTE)[0] != "hole"
    smd = copy.deepcopy(GBU)
    smd["pad_table"]["default_pad"] = {"type": "smd", "w": 2.5, "h": 3.0}
    assert told(smd, GBU_NOTE)[0] is None


def test_the_whole_answer_is_read_with_its_notes():
    pins = [{"num": n, "name": v} for n, v in GBU_PINS]
    res = D.process(dict(ext_for(copy.deepcopy(GBU), pins), notes=[GBU_NOTE]), "GBU4A", "http://example.com/ds.pdf")
    assert any(str(u).startswith("drill") for u in res["spec"]["unresolved"]), res["spec"].get("unresolved")
    assert not DR.hard_failures(res["needs_review"], res["spec"]), res["needs_review"]


# ---------------------------------------------------------------- B: pitch
def test_a_through_hole_pitch_over_5_mm_is_not_a_unit_slip():
    def slips(spec):
        review = []
        D.sanity(copy.deepcopy(spec), review)
        return [r for r in review if r.startswith("pitch:")]
    assert not slips(GBU) and not slips(dict(GUFP, pitch=7.5))
    assert slips(dict(GBU, pitch=100)) and slips(dict(GBU, pitch=50))    # mils labelled mm
    smd = copy.deepcopy(GBU)
    smd["pad_table"]["default_pad"] = {"type": "smd", "w": 2.5, "h": 3.0}
    assert slips(smd) and slips(tdson(pitch=5.08))                       # surface mount: as before
    assert slips({"package_type": "pin_header", "mount": "smd", "pin_count": 4, "pitch": 7.5})
    assert not slips({"package_type": "pin_header", "mount": "tht", "pin_count": 4, "pitch": 7.5})
    assert len(THREE_PHASE) == 5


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
