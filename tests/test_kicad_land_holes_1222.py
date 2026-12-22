"""KiCad's copper where the maker prints only holes (Oliver 2026-12-08: "build AND release"), 2026-12-22.

A KiCad land found by the part's name waits for a person to compare it with the datasheet. A drawing that prints holes and
no pads (Neutrik's XLR jacks) has no copper to compare, so the read's holes are the comparison: every hole at the same
place, the same drill, the same number. They are never turned to fit. The reads are the saved answers of the paid Sonnet 5.6
run and the Opus 5.6 stand-in; the land is written out here, not fetched."""
import copy
import json
from pathlib import Path

from ecadlib import datasheet as D, ds_route as DR, librarian as L, messages as M
from tests.fixtures_lite import lite

HOLES = [("1", 3.81, 0, 1.6), ("2", -3.81, 0, 1.6), ("3", 0, -4.45, 1.2)]                 # NC3FAAV1-0, y up, no copper
KICAD = [("1", 0, 0, 3.4, 1.6), ("2", -7.62, 0, 3.4, 1.6), ("3", -3.81, 4.45, 2.9, 1.2)]  # KiCad's, y down, on pin 1
NOTE = "Pad copper diameters (2.6 mm for the 1.6 mm holes, 2.2 mm for the 1.2 mm hole) are chosen here; the datasheet " \
       "gives only hole sizes and positions. Check them against your fab's annular ring rules."


def read(holes=HOLES, copper=None, notes=(), unresolved=(), part="NC3FAAV1-0", extra=()):
    pads = [{"number": n, "x": x, "y": y, "type": "tht", "drill": d, "role": "pin", **({"d": d + copper} if copper else {})}
            for n, x, y, d in holes] + list(extra)
    table = {"unit": "mm", "y_axis": "up", "view": "top", "origin": "datum", "center_at": {"x": 0, "y": 0}, "pads": pads,
             "body": {"x1": -12.5, "y1": -12.5, "x2": 12.5, "y2": 12.5}}
    a = {"package": {"name": "XLR", "package_type": "connector", "drawing": "", "unresolved": list(unresolved), "dims": [],
                     "other_json": json.dumps({"pin_count": len(holes), "pad_table": table})},
         "pin_table": {"page": 1, "figure": "pins", "rows": len(holes)},
         "pins": [{"num": h[0], "name": h[0], "type": "passive", "side": "left", "page": 1} for h in holes],
         "symbol_description": "XLR receptacle", "notes": list(notes), "embedded_instructions": []}
    msg = {"content": [{"type": "text", "text": json.dumps(a)}], "stop_reason": "end_turn"}
    return D.process(D.parse_message(msg), part, "http://example.com/x.pdf", "claude-sonnet-5-6", 0, msg)


def land(pads=KICAD, kind="thru_hole", more=""):
    return "(footprint \"X\" (layer \"F.Cu\")\n" + "\n".join(
        f'(pad "{n}" {kind} circle (at {x} {y}) (size {w} {w}) ' + (f"(drill {d}) " if d else "") +
        '(layers "*.Cu" "*.Mask"))' for n, x, y, w, d in pads) + more + ")"


class Lib(L.Run):
    def __init__(self, out):
        self.out, self.rules = Path(out), L.RU.DEFAULTS


def confirm(tmp, res, text=None, how="footprint named after the MPN's series"):
    (Path(tmp) / "x.kicad_mod").write_text(text or land(), encoding="utf-8")
    st = {"verify": [f"footprint Connector_Audio:X chosen by {how}: compare with the datasheet land pattern"],
          "tried": [], "review": [], "footprint": {"source": "kicad:Connector_Audio:X", "kicad_mod": "x.kicad_mod"}}
    return Lib(tmp).kicad_land_confirmed(st, res), st


# ---- the read that chose its copper: the note as Sonnet really wrote it (a comma inside the brackets)
def test_an_admission_with_a_comma_in_brackets_is_seen():
    res = read(copper=1.0, notes=[NOTE])
    assert D.copper_invented(res["spec"], [NOTE]) and DR.hold_reasons(res)


def test_brackets_do_not_join_two_remarks():
    for n in ("Pad diameters are printed (1.8 mm, page 2), the peg hole position was estimated",
              "Pad size 2.6 mm (from the drawing, table 1), body height not given"):
        assert not D.COPPER_ADMITTED.search(n), n


# ---- KiCad's land confirmed by the holes
@lite
def test_a_read_with_no_copper_confirms_the_land_by_its_holes(tmp_path):
    ok, st = confirm(tmp_path, read(unresolved=["body_width", "height_max"]))
    assert ok and not st["verify"], st
    assert [M.explain(r)["code"] for r in st["review"]] == ["datasheet.kicad_copper"], st["review"]


@lite
def test_a_read_that_chose_its_copper_confirms_it_too(tmp_path):
    ok, st = confirm(tmp_path, read(copper=1.0, notes=[NOTE]))
    assert ok and not st["verify"] and st["review"], st


@lite
def test_holes_that_differ_keep_the_hold(tmp_path):
    moved = [KICAD[0], KICAD[1], ("3", -3.81, 4.55, 2.9, 1.2)]
    drill = [KICAD[0], KICAD[1], ("3", -3.81, 4.45, 2.9, 1.3)]
    swapped = [("2", *KICAD[0][1:]), ("1", *KICAD[1][1:]), KICAD[2]]
    mirrored = [(n, x, -y, w, d) for n, x, y, w, d in KICAD]
    for pads in (moved, drill, swapped, mirrored, KICAD[:2], KICAD + [("", 0, 9, 1.6, 1.6)]):
        ok, st = confirm(tmp_path, read(), land(pads))
        assert not ok and st["verify"] and not st["review"], pads


@lite
def test_the_same_holes_turned_keep_the_hold_and_say_so(tmp_path):
    ok, st = confirm(tmp_path, read(), land([(n, -y, x, w, d) for n, x, y, w, d in KICAD]))
    assert not ok and st["verify"] and any("turned" in t for t in st["tried"]), st


@lite
def test_smd_pads_oval_holes_and_bare_holes_are_not_the_reads(tmp_path):
    slot = land().replace("(drill 1.2)", "(drill oval 1.2 0.8)")
    for text in (land(kind="np_thru_hole"), land([(n, x, y, w, 0) for n, x, y, w, _ in KICAD], "smd"), slot,
                 land([(n, x, y, d, d) for n, x, y, _, d in KICAD])):
        ok, st = confirm(tmp_path, read(), text)
        assert not ok and st["verify"], text


@lite
def test_only_a_read_whose_one_unknown_is_the_copper(tmp_path):
    for bad in ("drill", "hole positions blurred", "pad_table: which variant is drawn", "pin 3 position", "pitch"):
        ok, st = confirm(tmp_path, read(unresolved=[bad]))
        assert not ok and st["verify"], bad
    printed = read(copper=1.0)                                 # a pad size the read calls the maker's: the maker's differs
    ok, st = confirm(tmp_path, printed)
    assert not ok and st["verify"]
    res = read()
    res["sidecar"]["land_pages"] = [3]                         # the pages print a land: its copper was missed
    ok, st = confirm(tmp_path, res)
    assert not ok and st["verify"]
    blank = copy.deepcopy(read())
    blank["spec"]["pad_table"]["pads"][2].pop("drill")
    ok, st = confirm(tmp_path, blank)
    assert not ok and st["verify"]


@lite
def test_a_land_picked_by_a_name_that_only_starts_alike_waits(tmp_path):
    ok, st = confirm(tmp_path, read(), how="shortest KiCad name starting with 'X'")
    assert not ok and st["verify"]


@lite
def test_a_bare_peg_hole_is_compared_too(tmp_path):
    peg = {"number": "", "x": 0, "y": 6, "type": "npth", "drill": 1.6, "d": 1.6, "role": "npth"}
    more = '(pad "" np_thru_hole circle (at -3.81 -6) (size 1.6 1.6) (drill 1.6) (layers "*.Cu" "*.Mask"))'
    assert confirm(tmp_path, read(extra=[peg]), land(more=more))[0]
    assert not confirm(tmp_path, read(extra=[peg]), land())[0]
