"""A read's own "unresolved" notes and the pitch check, run 2026-12-05 (diagnoses E3 / E4 / E5): each loosened rule has
the right part it frees and the wrong or unsure read that must stay held. Offline: no key, no network, no model.
  A  an unresolved terminal_width of a chip / molded part whose maker's land sizes the pads places no copper
     (SRP4020-2R2M): not held; held as before when the pads are built from it (no land) or the land itself is unsure
  B  "pad" in a note is not the exposed pad (crosscheck.EP_TEXT): "pad numbering", "pad 4 X position", "pad (annular
     ring) diameter not printed" hold as the pads ("the pads would be built as the read guessed them"), not as "built
     without" an exposed pad. A note that the pad copper is not printed holds like any other (a rule that let KiCad's
     connector rule settle it was removed after review B, 2026-12-06: it also swallowed notes with a second unknown)
  C  the pitch check is main's 0.2-5 mm for every kind of part (a pad-table relaxation was removed after review B: a
     mil table labelled mm passed it); a buzzer's 6.5 mm or a crystal's 5.5 mm lead spacing stays flagged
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
             "pad 4 X position not dimensioned",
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
    # the outline placed in the pad frame is the outline's, not the pads' (MCP test 2026-12-12, test_outline_note_1212)
    assert DR.named_field("body outline in the pad frame (housing position not dimensioned)") == "body_outline"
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
              "pad (annular ring) diameter: the PC board layout prints only the hole diameter",
              # review B (ring.py): notes with a second real unknown in them
              "pad diameter not printed; hole diameter ambiguous (0.9 or 1.1)",
              "pad size not printed, and it is uncertain whether the holes are 1.0 or 1.3",
              "pad diameters not printed; the drawing may be for the 4-pin version",
              "pad sizes: the PCB layout is for the right-angle variant; hole 1.0 read from it",
              "pad diameter not printed (hole tolerance +0.1/-0)",
              "pad size not printed; hole dia. 1.0 is from the vertical version's drawing")


def test_a_note_that_the_pad_copper_is_not_printed_holds_as_the_pads():
    for u in RING_NOTES:
        assert DR.named_field(u) == "pad_table", u
        hold = _held(T.read(tht([u])))
        assert any(h.startswith(f"unresolved: {u}") and "the pads would be built as the read guessed them" in h
                   for h in hold), (u, hold)
        assert not any("built without it" in h for h in hold), (u, hold)
    assert not hasattr(DR, "ring_sized")
    # two of them on one read: both hold (unread_copper lists every one)
    spec = tht(RING_NOTES[6:8])
    assert len(DR.unread_copper(spec)) == 2, DR.unread_copper(spec)
    # "land size not printed ..." holds as the land, as on main
    u = "land size not printed; pins 1-2 hole 1.0, pin 3 hole 1.5 (read as 1.0)"
    assert any(h.startswith(f"unresolved: {u}") for h in _held(T.read(tht([u])))), _held(T.read(tht([u])))


def test_pad_places_numbers_slots_and_guessed_copper_stay_held_as_the_pads():
    for u in ("pad numbering not shown", "pad 2 X position not dimensioned", "pad 1 slot width not dimensioned",
              "pad and hole sizes not printed", "neither pad nor hole size printed", "pad spacing assumed",
              "pad (annular ring) diameter of the mounting pegs not printed"):
        hold = _held(T.read(tht([u])))
        assert any(h.startswith(f"unresolved: {u}") and "the pads would be built as the read guessed them" in h
                   for h in hold), (u, hold)
        assert not any("built without it" in h for h in hold), (u, hold)


# ---------------------------------------------------------------- C: the pitch of a pad-table part
def _pitch_lines(res):
    return [r for r in res["needs_review"] if r.startswith("pitch:") and "implausib" in r]


def test_a_pitch_over_5_mm_is_flagged_for_every_kind_of_part():
    # a 4-pad crystal's 5.5 mm (LFXTAL003000) is flagged even when two of its pads are that far apart (a person looks at
    # the unit); a buzzer's 6.5 mm between its own two drilled leads (AT-1220-TT-2-R) is not, and is when the pads differ
    buzzer = dict(name="BUZZER", package_type="custom", pin_count=2, pitch=6.5, body_length=12, body_width=12,
                  pad_table={"unit": "mm", "y_axis": "up", "view": "bottom", "origin": "center",
                             "pads": [{"number": 1, "x": 0, "y": -3.25, "type": "tht", "drill": 0.8},
                                      {"number": 2, "x": 0, "y": 3.25, "type": "tht", "drill": 0.8}]})
    assert _pitch_lines(T.read(buzzer)) == []
    assert _pitch_lines(T.read(dict(buzzer, pitch=7.5))) == ["pitch: 7.5 mm is implausible (unit mislabelled?)"]
    xtal = dict(name="XTAL_4", package_type="custom", pin_count=4, pitch=5.5, body_length=8.7, body_width=3.8,
                pad_table={"unit": "mm", "origin": "center", "default_pad": {"type": "smd", "w": 1.3, "h": 1.9},
                           "pads": [{"number": n, "x": x, "y": y} for n, x, y in
                                    ((1, -2.75, -1.6), (2, 2.75, -1.6), (3, 2.75, 1.6), (4, -2.75, 1.6))]})
    assert _pitch_lines(T.read(xtal))
    block = tht([], pitch=7.5, pin_count=3)                          # a 3-way 7.5 mm terminal block
    block["pad_table"]["arrays"][0].update(count=3, dx=7.5)
    assert _pitch_lines(T.read(block)) == []
    assert _pitch_lines(T.read(dict(block, pitch=10.5)))


def test_an_implausible_pitch_stays_held():
    # a QFN whose pitch is a mil value read as mm (0.5 in = 12.7)
    e = copy.deepcopy(TD.GOOD)
    e["package"]["pitch"].update(nom=12.7)
    res = D.process(e, "TESTPART", "https://example.com/t.pdf")
    assert any(r.startswith("pitch: 12.7 mm is implausible") for r in res["needs_review"]) and _held(res)
    assert _pitch_lines(T.read(dict(T.SOIC8, pitch=6.0)))
    # review B (pitch.py): a mil pad table labelled mm (50 mil pitch, 60 mil pads): its pads agree with its pitch,
    # and it is still flagged
    spec = {"name": "X", "package_type": "connector", "pin_count": 4, "pitch": 50,
            "pad_table": {"unit": "mm", "default_pad": {"type": "thru_hole", "shape": "circle", "width": 60,
                                                        "height": 60, "drill": 40},
                          "pads": [{"number": str(i + 1), "x": i * 50, "y": 0} for i in range(4)]}}
    review = []
    D.sanity(spec, review)
    assert "pitch: 50 mm is implausible (unit mislabelled?)" in review, review
    assert _pitch_lines(T.read(tht([], pitch=0.1)))
    assert _pitch_lines(T.read(dict(name="HDR", package_type="pin_header", pin_count=2, pitch=6.0)))


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
    print("ok")
