"""A read's own "unresolved" notes and the pitch check, run 2026-12-05 (diagnoses E3 / E4 / E5): each loosened rule has
the right part it frees and the wrong or unsure read that must stay held. Offline: no key, no network, no model.
  A  an unresolved terminal_width of a chip / molded part whose maker's land sizes the pads places no copper
     (SRP4020-2R2M): not held; held as before when the pads are built from it (no land) or the land itself is unsure
  B  "pad" in a note is not the exposed pad (crosscheck.EP_TEXT): "pad numbering", "pad 4 X position" hold as the pads,
     not as "built without" an exposed pad; only the copper size round a printed hole (KiCad's connector rule sizes
     it) holds nothing by itself, and still waits for a person (open_unresolved)
  C  a pad-table part's pitch over 5 mm is a lead spacing (AT-1220-TT-2-R 6.5 mm, LFXTAL003000 5.5 mm) when two of its
     pads are that far apart; an IC family keeps the 0.2-5 mm cap
    python3 -m tests.test_unresolved_notes_1206"""
import copy

from ecadlib import crosscheck as CC, datasheet as D, ds_route as DR
from tests import test_datasheet as TD, test_fix1026_rd as T


def _held(res):
    return DR.hold_reasons(res, True)


# ---------------------------------------------------------------- A: terminal_width under the maker's land
SRP = dict(name="L_Bourns_SRP4020", package_type="molded", pin_count=2, body_length=(None, None, 4.8),
           body_width=(3.8, 4.0, 4.2), land={"pad_length": 1.9, "pad_width": 1.5, "pad_center": 2.05},
           unresolved=["terminal_length (0.8 +/- 0.3 bottom-view callout; not clear which terminal extent it measures)",
                       "terminal_width (0.6 +/- 0.3 bottom-view callout; not clear which terminal extent it measures)"])


def test_an_unsure_terminal_width_under_the_makers_land_holds_nothing():
    res = T.read(SRP)
    assert not _held(res) and not DR.open_unresolved(res["spec"]), (_held(res), res["spec"].get("unresolved"))
    assert any(r.startswith("terminal_width: not read, and not needed: the maker's land") for r in res["needs_review"])
    rec = CC.built_from_read({"status": "agreed", "unresolved": DR.open_unresolved(res["spec"])})
    assert rec["status"] == "agreed", rec
    # a chip the same way
    res = T.read(dict(SRP, package_type="chip", name="L_chip"))
    assert not DR.open_unresolved(res["spec"]), res["spec"].get("unresolved")


def test_an_unsure_terminal_width_the_pads_are_built_from_stays_held():
    for land in (None, {"pad_length": 1.9, "pad_width": 1.5}):          # no land, or one that does not size the pads
        res = T.read(dict(SRP, land=land, terminal_length=(0.5, 0.8, 1.1)))
        assert any(str(u).startswith("terminal_width") for u in res["spec"].get("unresolved") or []), res["spec"]
        assert any("terminal_width" in u for u in DR.open_unresolved(res["spec"]))
        assert _held(res), res["needs_review"]
        rec = CC.built_from_read({"status": "agreed", "unresolved": DR.open_unresolved(res["spec"])})
        assert rec["status"] == "self-checked", rec


def test_an_unsure_land_stays_held_under_the_makers_land():
    for u in ("land (pad_center computed from the gap and span, not printed)", "pad_center derived, not printed",
              "land pad width not legible"):
        res = T.read(dict(SRP, unresolved=SRP["unresolved"] + [u]))
        assert DR.open_unresolved(res["spec"]) == [u], (u, DR.open_unresolved(res["spec"]))
        rec = CC.built_from_read({"status": "agreed", "unresolved": DR.open_unresolved(res["spec"])})
        assert rec["status"] == "self-checked", rec


# ---------------------------------------------------------------- B: "pad" is not the exposed pad
PAD_NOTES = ("pad (annular ring) diameter not printed", "pad numbering (pads not numbered on the drawing)",
             "pad 4 X position not dimensioned", "body outline in the pad frame (housing position not dimensioned)",
             "pad 1 slot width not dimensioned", "Pad Y position relative to the holes",
             "pin 1 not marked; pad numbering taken from the top view")
EP_NOTES = ("EP size not printed", "thermal pad dimensions (D2, E2) not legible", "exposed pad", "EPAD size",
            "E-PAD not dimensioned", "die attach pad size", "DAP size", "slug width", "paddle size not given",
            "PowerPAD size not printed", "heat sink pad")


def test_a_bare_pad_names_the_pads_and_only_exposed_pad_words_name_the_exposed_pad():
    for u in PAD_NOTES:
        assert DR.named_field(u) == "pad_table", (u, DR.named_field(u))
    for u in EP_NOTES:
        assert DR.named_field(u) == "exposed_pad", (u, DR.named_field(u))
    assert DR.named_field("no table found") == "" and DR.named_field("lead span blurred") == "lead_span"
    # a pin NAME still says the exposed pad by "PAD" (crosscheck.names_differ excuses the EP pin's name)
    assert CC.ep_named("PAD") and CC.ep_named("GND PAD") and CC.ep_named("Exposed Pad") and not CC.ep_named("GND")


def test_a_qfn_whose_exposed_pad_the_read_left_unresolved_is_still_held():
    for u in EP_NOTES[:8]:
        e = copy.deepcopy(TD.GOOD)
        e["package"]["exposed_pad"], e["package"]["unresolved"], e["pins"] = None, [u], e["pins"][:16]
        res = D.process(e, "TESTPART", "https://example.com/t.pdf")
        assert any("would be built without it" in h for h in _held(res)), (u, _held(res))


def tht(unresolved, drill=1.3, pads=None, **kw):
    """A 2-way terminal block read: printed 1.3 mm holes 5 mm apart, no pad copper size."""
    t = {"unit": "mm", "y_axis": "up", "view": "top", "origin": "pin1",
         "default_pad": {"type": "tht", "drill": drill, "shape": "circle"},
         "arrays": [{"count": 2, "x": 0, "y": 0, "dx": 5, "dy": 0, "first_number": 1, "type": "tht", "drill": drill}],
         "body": {"x1": -2.5, "y1": -3.5, "x2": 7.5, "y2": 4.0}}
    if pads is not None:
        t.pop("arrays")
        t["pads"] = pads
    return dict(dict(name="TB_2", package_type="connector", pin_count=2, pitch=5.0, pad_table=t,
                     unresolved=list(unresolved)), **kw)


RING_NOTES = ("pad (annular ring) diameter not printed", "pad (copper) diameters: only hole sizes are given",
              "copper pad diameter (PC board pattern gives only the 0.8 dia. hole)",
              "pad diameter (only hole 1,3 and pin 1,0 given)", "pad copper size (only hole diameter given)",
              "pad (annular ring) diameter: the PC board layout prints only the hole diameter")


def test_the_copper_round_a_printed_hole_is_sized_by_the_rule_and_waits_for_a_person():
    for u in RING_NOTES:
        res = T.read(tht([u]))
        assert not _held(res), (u, _held(res))
        assert DR.open_unresolved(res["spec"]) == [u]           # never released with no person on it
        rec = CC.built_from_read({"status": "agreed", "unresolved": DR.open_unresolved(res["spec"])})
        assert rec["status"] == "self-checked", rec


def test_pad_places_numbers_slots_and_guessed_copper_stay_held_as_the_pads():
    for u in ("pad numbering not shown", "pad 2 X position not dimensioned", "pad 1 slot width not dimensioned",
              "pad and hole sizes not printed", "neither pad nor hole size printed", "pad spacing assumed",
              "pad (annular ring) diameter of the mounting pegs not printed"):
        hold = _held(T.read(tht([u])))
        assert any(h.startswith(f"unresolved: {u}") and "the pads would be built as the read guessed them" in h
                   for h in hold), (u, hold)
        assert not any("built without it" in h for h in hold), (u, hold)
    ring = RING_NOTES[0]
    # holes the read itself says it did not find: the copper round them is no datasheet's either
    hold = _held(T.read(tht([ring, "drill (not printed; chosen from the 1.0 mm lead)"])))
    assert any(h.startswith(f"unresolved: {ring}") for h in hold), hold
    # a pad copper size the read gave itself: the pads are its guess, not the rule's
    sized = tht([ring])
    sized["pad_table"]["default_pad"]["d"] = 2.4
    sized["pad_table"]["arrays"][0]["d"] = 2.4
    assert any(h.startswith(f"unresolved: {ring}") for h in _held(T.read(sized)))
    # a slot (drill x drill_h): its ring cannot come from a round hole's rule
    slot = tht([ring], pads=[{"number": "1", "x": 0, "y": 0, "type": "tht", "drill": 1.0, "drill_h": 1.8},
                             {"number": "2", "x": 5, "y": 0, "type": "tht", "drill": 1.0, "drill_h": 1.8}])
    assert any(h.startswith(f"unresolved: {ring}") for h in _held(T.read(slot)))
    # an SMD pad table: no hole to size a ring round
    smd = tht([ring], pads=[{"number": "1", "x": 0, "y": 0, "type": "smd", "w": 1.5, "h": 2},
                            {"number": "2", "x": 5, "y": 0, "type": "smd", "w": 1.5, "h": 2}])
    assert any(h.startswith(f"unresolved: {ring}") for h in _held(T.read(smd)))


# ---------------------------------------------------------------- C: the pitch of a pad-table part
def _pitch_lines(res):
    return [r for r in res["needs_review"] if r.startswith("pitch:") and "implausib" in r]


def test_a_pad_table_parts_lead_spacing_over_5_mm_is_plausible_when_its_pads_are_that_far_apart():
    buzzer = dict(name="BUZZER", package_type="custom", pin_count=2, pitch=6.5, body_length=12, body_width=12,
                  pad_table={"unit": "mm", "y_axis": "up", "view": "bottom", "origin": "center",
                             "pads": [{"number": 1, "x": 0, "y": -3.25, "type": "tht", "drill": 0.8},
                                      {"number": 2, "x": 0, "y": 3.25, "type": "tht", "drill": 0.8}]})
    assert not _pitch_lines(T.read(buzzer)), T.read(buzzer)["needs_review"]
    xtal = dict(name="XTAL_4", package_type="custom", pin_count=4, pitch=5.5, body_length=8.7, body_width=3.8,
                pad_table={"unit": "mm", "origin": "center", "default_pad": {"type": "smd", "w": 1.3, "h": 1.9},
                           "pads": [{"number": n, "x": x, "y": y} for n, x, y in
                                    ((1, -2.75, -1.6), (2, 2.75, -1.6), (3, 2.75, 1.6), (4, -2.75, 1.6))]})
    assert not _pitch_lines(T.read(xtal)), T.read(xtal)["needs_review"]
    # a buzzer whose holes are not printed: the leads' places still give the spacing (the hole is held on its own)
    bare = copy.deepcopy(buzzer)
    for p in bare["pad_table"]["pads"]:
        p.pop("drill")
    assert not _pitch_lines(T.read(bare))
    block = tht([], pitch=7.5, pin_count=3)                          # a 3-way 7.5 mm terminal block
    block["pad_table"]["arrays"][0].update(count=3, dx=7.5)
    assert not _pitch_lines(T.read(block)), T.read(block)["needs_review"]


def test_an_implausible_pitch_stays_held():
    # a QFN whose pitch is a mil value read as mm (0.5 in = 12.7)
    e = copy.deepcopy(TD.GOOD)
    e["package"]["pitch"].update(nom=12.7)
    res = D.process(e, "TESTPART", "https://example.com/t.pdf")
    assert any(r.startswith("pitch: 12.7 mm is implausible") for r in res["needs_review"]) and _held(res)
    # a gull-wing at 6 mm: no IC family has it, pad table or none
    gw = dict(T.SOIC8, pitch=6.0)
    assert _pitch_lines(T.read(gw))
    # a pad-table read whose pitch matches no spacing between its pads (pads 5 mm apart, "pitch" 7.5)
    res = T.read(tht([], pitch=7.5))
    assert any("no two pads of the pad table are 7.5 mm apart" in r for r in _pitch_lines(res)) and _held(res), \
        res["needs_review"]
    # over the cap even when the pads agree (the whole table in another unit), and under 0.2 mm always
    big = tht([], pitch=80.0)
    big["pad_table"]["arrays"][0]["dx"] = 80
    assert _pitch_lines(T.read(big))
    assert _pitch_lines(T.read(tht([], pitch=0.1)))
    # a pin header (no pad table) keeps the cap
    assert _pitch_lines(T.read(dict(name="HDR", package_type="pin_header", pin_count=2, pitch=6.0)))


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
    print("ok")
