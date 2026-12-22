"""Right answers the checks refused, and guesses they let through (Sonnet 5.6 110-part run, 2026-12-21).
  A  a through-hole read that says only in its notes that it chose the hole or the pads: the guess is taken as not
     printed (datasheet.drop_chosen), so a DIP or an in-line bridge gets KiCad's land and a Neutrik socket is held
     unbuilt, as the same read is when it lists the size in unresolved
  B  a bridge rectifier's pitch over 5 mm is real when it is KiCad's for its case (GBU4A 5.08, DNA40U2200GU 7.5 mm)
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
    assert what and D.drill_unread(spec) and review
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


def test_chosen_copper_round_printed_holes_is_no_chosen_hole():
    read = xlr(unresolved=None)
    for p, d in zip(read["pad_table"]["pads"], (2.6, 2.6, 2.2)):
        p["d"] = d
    for part, note in XLR_NOTES.items():
        what, spec, _ = told(read, note)
        assert not what and not D.drill_unread(spec), part               # the holes are the drawing's
        assert D.copper_invented(read, [note]), part                     # and the pads are held


def test_a_note_that_chooses_nothing_in_the_table_changes_nothing():
    for note in ("The 1.6 mm drill is printed in the PCB layout on page 3.",
                 "The top view was chosen for the pad table.",
                 "A 0.9 mm drill was chosen for the locating peg.",          # no such hole in the table
                 "The body outline of 3.0 mm is a design choice.",
                 "Pin 1 = + was assigned (KiCad order)."):
        what, spec, review = told(GBU, note)
        assert not what and spec == GBU and not review, note
    printed = dict(GBU, drill={"nom": 1.6})                              # a hole the read cites as printed stays
    assert not told(printed, GBU_NOTE)[0]
    smd = copy.deepcopy(GBU)
    smd["pad_table"]["default_pad"] = {"type": "smd", "w": 2.5, "h": 3.0}
    assert not told(smd, GBU_NOTE)[0]


def test_the_whole_answer_is_read_with_its_notes():
    pins = [{"num": n, "name": v} for n, v in GBU_PINS]
    res = D.process(dict(ext_for(copy.deepcopy(GBU), pins), notes=[GBU_NOTE]), "GBU4A", "http://example.com/ds.pdf")
    assert any(str(u).startswith("drill") for u in res["spec"]["unresolved"]), res["spec"].get("unresolved")
    assert not DR.hard_failures(res["needs_review"], res["spec"]), res["needs_review"]


# ---------------------------------------------------------------- review 2026-12-22: each clause speaks for itself
def dip8(drill=1.0, pad=1.6):
    return {"name": "PDIP-8", "package_type": "custom", "pin_count": 8, "pitch": 2.54,
            "pad_table": {"unit": "mm", "y_axis": "down", "origin": "pin1",
                          "default_pad": {"type": "tht", "w": pad, "h": pad, "drill": drill, "shape": "circle"},
                          "arrays": [{"count": 4, "x": 0, "y": 0, "dy": 2.54, "first_number": 1},
                                     {"count": 4, "x": 7.62, "y": 7.62, "dy": -2.54, "first_number": 5}]}}


def gufp(hole=1.8, pad=2.4, **kw):
    s = dict(copy.deepcopy(GUFP), **kw)
    if "unresolved" not in kw:
        s.pop("unresolved")
    for p in s["pad_table"]["pads"]:
        p.update(d=pad, drill=hole)
    return s


def test_a_printed_hole_stays_the_makers_when_only_the_pad_was_chosen():
    for note in ("Hole {h} mm per the drawing, pad copper {p} mm chosen here.",
                 "The {h} mm hole is from the recommended layout, but the {p} mm pad is a design choice, not a "
                 "datasheet value.",
                 "The {h} mm hole is printed on page 3; the {p} mm pad is a design choice.",
                 "Hole diameter {h} mm is from the PCB layout drawing. Pad diameter {p} mm was chosen.",
                 "The drawing prints a {h} mm hole and the {p} mm pad was chosen.",
                 "The {p} mm pad copper was chosen to suit the {h} mm hole.",
                 "The {p} mm pad copper was chosen so the {h} mm hole keeps its ring.",
                 "Drill {h} mm (page 4) and pad {p} mm (design choice).",
                 "Hole {h} mm (drawing) and pad {p} mm (chosen).",
                 "Hole {h} mm and pad {p} mm chosen here; the drawing dimensions the holes as {h} mm.",
                 "Hole {h} mm and pad {p} mm chosen here; the hole is the datasheet's.",
                 "{h} mm holes and chosen {p} mm pads."):
        what, spec, _ = told(gufp(), note.format(h=1.8, p=2.4))          # KiCad's GUFP hole is 1.39: released with it
        assert not what and SP.bridge_rescue(spec, THREE_PHASE)[0] is None, note
        what, spec, _ = told(dip8(), note.format(h="1.0", p=1.6))
        assert not what and D.standard_dip_holes(spec) is None, note


def test_a_choice_of_something_else_changes_no_size():
    for note in ("The through-hole DIP package (page 1) was chosen; the SMD option on page 2 was not.",
                 "The through-hole variant 1 was chosen.",
                 "Pin 1's hole was chosen as the origin of the pad table.",
                 "The recommended hole is 1.0 mm (0.040 in typical value).",
                 "The 1.0 mm hole is not a design choice.",
                 "The PCB layout shows 1.0 mm holes with 2.0 mm pads; nominal of 0.9-1.1 was chosen.",
                 "Two hole sizes are printed (1.0 mm and 1.2 mm); 1.0 mm was chosen for the standard lead."):
        read = dip8(pad=2.0)
        what, spec, review = told(read, note)
        assert not what and spec == read and not review, note
    head = sized(header(note="height_max"), 1.9)
    for note in ("Pads 1.9 mm are from the recommended layout, the rectangular pad 1 was chosen by KiCad convention.",
                 "The 1.9 mm pad is printed in the land pattern; pad 1's square shape is a design choice."):
        what, spec, _ = told(head, note)
        assert not what and spec == head, note


def test_a_doubtful_note_leaves_the_hole_to_the_read():
    """Review 2026-12-22: KiCad's 1.39 mm hole stood in for a 1.8 mm one the drawing gives."""
    for note in ("The {h} mm drill was chosen. The drawing gives 1.7-1.9 mm.",
                 "The {h} mm drill was chosen from the maker's option B land on page 12.",
                 "The {h} mm drill is assumed. See the recommended hole on page 4.",
                 "Pads are 2.4 mm, the typical value printed in the maker's PCB layout."):
        for read, h in ((gufp(1.8), 1.8), (dip8(), "1.0")):
            what, spec, _ = told(read, note.format(h=h))
            assert not what and spec == read, note
        assert SP.bridge_rescue(gufp(1.8), THREE_PHASE)[0] is None


def test_the_hole_under_another_word_or_a_lead_too_wide_keeps_kicads_land_out():
    """Stress test 2026-12-22: KBU4A's 1.4 mm hole under the note "Recommended drilling 2.2 mm"."""
    kbu = dict(copy.deepcopy(KBU), unresolved=["drill"])
    assert SP.bridge_rescue(kbu, AS_DRAWN)[0]
    for word in ("drilling", "drillings", "opening", "bore"):
        spec = told(kbu, f"Recommended {word} 2.2 mm. The 1.6 mm hole and 2.6 mm pads are design choices.")[1]
        assert SP.bridge_rescue(spec, AS_DRAWN)[0] is None, word
    assert SP.bridge_rescue(dict(kbu, terminal_width={"min": 1.8, "max": 2.0}), AS_DRAWN)[0] is None


def test_a_guess_said_in_other_words_is_heard():
    for note in ("Drill 1.0 mm and pad 1.6 mm assumed from the lead width.",
                 "Hole and pad sizes are design choices.",
                 "The hole and pad sizes are design choices, not datasheet values.",
                 "Drill (1.0 mm) and pad (1.6 mm) are assumptions.",
                 "The drawing prints no hole. The drill 1.0 mm was chosen.",
                 "The drawing shows the mounting hole; the 1.0 mm drill and 1.6 mm pad are design choices.",
                 "The pad table uses 7.62 mm row spacing with KiCad-default 1.6mm pads and 1.0mm drill."):
        assert told(dip8(), note)[0], note


def test_kicads_hole_never_stands_in_for_another_hole_the_notes_print():
    say = "The drawing prints a 1.8 mm hole. "
    for read, note in ((gufp(1.4), say + "The 1.4 mm drill in the table was chosen."),      # the table's own is a guess
                       (gufp(1.8, unresolved=["drill"]), say),                             # the read contradicts itself
                       (dict(gufp(), pad_table=None, unresolved=["drill"]), say)):          # no table at all
        spec = told(read, note)[1]
        assert SP.bridge_rescue(spec, THREE_PHASE)[0] is None, (note, spec["unresolved"])
        assert D.tht_holes_unread(spec) or not spec["pad_table"], spec   # held (with no table nothing can be built)
    spec = told(dip8(0.8), "The drawing prints a 1.0 mm hole. The 0.8 mm drill was chosen.")[1]
    assert D.standard_dip_holes(spec) is None and D.tht_holes_unread(spec)
    same = told(gufp(1.4), "The drawing prints a 1.4 mm hole. The 1.4 mm drill was chosen; drill not in the table.")
    assert not same[0]                                               # printed after all
    spec = told(dict(GUFP), "One 4.2 mm screw hole in the tab is shown on the drawing.")[1]
    assert SP.bridge_rescue(spec, THREE_PHASE)[0]                        # the heatsink's hole is no lead's
    ok = told(dict(GUFP), "The drawing prints a 1.4 mm hole.")[1]
    assert SP.bridge_rescue(ok, THREE_PHASE)[0]                          # KiCad's 1.39 is that hole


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
