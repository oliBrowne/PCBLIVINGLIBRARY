"""A through-hole pad the read gives only a hole for is not built with a pad of KiCad's connector rule unless the part
is a pin header in rows (110-part stand-in 2026-12-09, with Neutrik's drawings: NC3FAAV1-0 and NC3FBH2-DA were built
with 2.6 mm pads on 1.6 mm holes, KiCad's are 3.4 mm; built wrong). Neutrik prints only the holes. Three of the five
Neutrik reads said the copper was missing (held unbuilt by ds_route.unread_copper); the other two said so only in a
note, so their pads were sized by footprint_adv.tht_pad_size and built. The rule (the hole plus 0.5 mm of copper,
narrower where pins are close) is KiCad's own land only for a wire-to-board header in straight rows at 2.5 mm or less
(ds_route.rule_sized_pads, Oliver 2026-12-08); a plain DIP whose holes are not printed takes KiCad's DIP pads
(datasheet.standard_dip_holes). Anything else is held unbuilt, as the reads that said so were."""
import copy

from ecadlib import datasheet as D, ds_route as DR, footprint_adv as FA
from tests.fixtures_lite import lite
from tests.test_bridge_land_1208 import header
from tests.test_tab_dip_release_1208 import _run


def xlr(**kw):
    """NC3FAAV1-0's read (Neutrik drawing ST-NC3FAAV1-0): holes 1.6, 1.6 and 1.2, no copper, only the height
    unresolved; its notes say "Only drill holes are given, no copper pad sizes"."""
    pads = [{"number": "1", "x": 3.81, "y": 0, "type": "tht", "drill": 1.6, "role": "pin"},
            {"number": "2", "x": -3.81, "y": 0, "type": "tht", "drill": 1.6, "role": "pin"},
            {"number": "3", "x": 0, "y": -4.45, "type": "tht", "drill": 1.2, "role": "pin"}]
    return dict(dict(name="Jack_XLR_Neutrik_NC3FAAV1-0_Vertical", package_type="connector", pin_count=3,
                     pitch=3.81, drill=None, unresolved=["height_max"],
                     pad_table={"unit": "mm", "y_axis": "up", "view": "top", "origin": "center", "pads": pads,
                                "body": {"x1": -12.5, "y1": -12.5, "x2": 12.5, "y2": 12.5}}), **kw)


def terminal_block(pitch=5.0, **kw):
    """A two-way PCB terminal block at 5.0 mm: holes 1.3, no copper printed."""
    pads = [{"number": str(i + 1), "x": pitch * i, "y": 0, "type": "tht", "drill": 1.3} for i in range(2)]
    return dict(dict(name="TerminalBlock_1x02_P5.00mm", package_type="connector", pin_count=2, pitch=pitch,
                     drill={"nom": 1.3}, unresolved=["height_max"],
                     pad_table={"unit": "mm", "y_axis": "up", "origin": "pin1", "pads": pads,
                                "body": {"x1": -2.5, "y1": -4.0, "x2": 7.5, "y2": 4.0}}), **kw)


def sized(spec, d=2.4):
    out = copy.deepcopy(spec)
    for p in out["pad_table"].get("pads") or []:
        if p.get("type") == "tht":
            p["d"] = d
    for a in out["pad_table"].get("arrays") or []:
        a["d"] = d
    if out["pad_table"].get("default_pad"):
        out["pad_table"]["default_pad"]["d"] = d
    return out


def test_the_neutrik_read_with_holes_only_is_held_unbuilt():
    spec = xlr()
    assert DR.unread_copper(spec) == []               # the read said nothing about the copper: not held there
    line = D.tht_copper_unread(spec)
    assert line and line.startswith("no footprint: "), line
    assert "pin pads 1, 2, 3;" in line and "hole" in line and "pad size" in line, line
    # the pads it would have built: the connector rule's 2.6 / 2.2 mm, not KiCad's 3.4 / 2.9 mm
    pads = FA.table_layout(spec)[0]
    FA.tht_pad_size(pads, 3.81)
    assert sorted({round(p["w"], 2) for p in pads}) == [2.2, 2.6], pads


def test_any_drill_only_pad_off_a_header_holds():
    assert D.tht_copper_unread(terminal_block())                       # rows, but at 5.0 mm: not a header's pitch
    assert D.tht_copper_unread(terminal_block(pitch=3.5))
    assert D.tht_copper_unread(header(unresolved=["height_max"], package_type="custom"))   # a relay / TO-92 table
    mixed = sized(xlr())
    mixed["pad_table"]["pads"][2].pop("d")                             # one pad left with its hole alone
    line = D.tht_copper_unread(mixed)
    assert line and "pin pad 3;" in line and "1, 2" not in line, line
    g = xlr()                                                          # a numbered ground lug among the pins
    g["pad_table"]["pads"].append({"number": "G", "x": -8.25, "y": 6.98, "type": "tht", "drill": 1.2, "role": "pin"})
    assert "G" in D.tht_copper_unread(g)


def test_a_header_a_sized_table_or_a_dip_with_kicads_pads_is_not_held_here():
    assert D.tht_copper_unread(header()) is None                       # the 12-08 note: rule_sized_copper builds it
    assert D.tht_copper_unread(header(unresolved=["height_max"])) is None   # silent about the copper: still a header
    assert D.tht_copper_unread(header(unresolved=["height_max"], pitch=2.5)) is None   # JST XH / EH
    assert D.tht_copper_unread(sized(xlr())) is None                   # the copper is printed
    assert D.tht_copper_unread(sized(terminal_block())) is None
    assert D.tht_copper_unread({"name": "SOIC-8", "package_type": "gullwing"}) is None
    assert D.tht_copper_unread({"name": "X", "package_type": "connector", "pad_table": {"pads": "?"}}) is None


def test_a_silent_header_is_held_wherever_one_that_says_so_is():
    # review 2026-12-09: a read that says nothing of the copper is never let through where one that says the copper is
    # missing is held (rule_sized_pads: the read's own drill, its holes, nothing else in the table)
    note = "pad (annular ring) diameter not printed"
    silent = header(unresolved=["height_max"], drill=None)            # no drill of its own on the read, holes on the pads
    silent["pad_table"]["default_pad"]["drill"] = 0.7
    for a in silent["pad_table"]["arrays"]:
        a["drill"] = 0.7
    pegs = header(unresolved=["height_max"])                           # unplated locating pegs beside the pins
    pegs["pad_table"]["pads"] = [{"number": "", "x": 1.5, "y": 4.0, "type": "npth", "drill": 1.1},
                                 {"number": "", "x": -7.5, "y": 4.0, "type": "npth", "drill": 1.1}]
    other = header(unresolved=["height_max"])                          # the table's holes are not the read's drill
    other["drill"] = {"min": 1.0, "nom": 1.0, "max": 1.1}
    for spec in (silent, pegs, other):
        said = copy.deepcopy(spec)
        said["unresolved"] = ["height_max", note]
        assert DR.rule_sized_copper(said) == [] and DR.unread_copper(said), said      # held, said
        assert D.tht_copper_unread(spec), spec                                         # held, unsaid
    # a plated peg with a hole alone: KiCad sizes a retention peg by hand, not by the connector rule
    plated = header(unresolved=["height_max"])
    plated["pad_table"]["pads"] = [{"number": "MP", "x": 1.5, "y": 4.0, "type": "tht", "drill": 1.1, "role": "mount"}]
    line = D.tht_copper_unread(plated)
    assert line and "mounting pad MP;" in line and "pin pads 1, 2, 3, 4, 5, 6, 7, 8 and" in line, line


def test_a_254_mm_header_is_no_longer_sized_by_the_rule():
    # review 2026-12-09: KiCad's 2.54 mm pin headers have round 1.7 mm pads on 1.0 mm holes; the rule gives a
    # 1.74 x 2.0 oval, 0.3 mm off KiCad's (built wrong, said or not), where the JST 2.0 / 2.5 mm families match it
    from ecadlib import footprint_bench as FB
    from pathlib import Path
    golden = Path(__file__).parent / "fixtures" / "kicad_golden" / "PinHeader_1x04_P2.54mm_Vertical.kicad_mod"
    kicad = {p[0]: (p[3], p[4], p[5]) for p in FB.numbers(golden.read_text(encoding="utf-8"))["pads"]}
    assert set(kicad.values()) == {(1.7, 1.7, 1.0)}, kicad
    one_row = header(unresolved=["height_max"], pitch=2.54, drill=1.0)
    one_row["pad_table"]["arrays"] = one_row["pad_table"]["arrays"][:1]
    one_row["pin_count"] = 4
    pads = FA.table_layout(one_row)[0]
    FA.tht_pad_size(pads, 2.54)
    assert {(p["w"], p["h"]) for p in pads} == {(1.74, 2.0)}, pads     # what main built and released
    assert D.tht_copper_unread(one_row)                                # held now, silent
    said = dict(one_row, unresolved=["height_max", "pad (annular ring) diameter not printed"])
    assert DR.rule_sized_copper(said) == [] and DR.unread_copper(said)  # held now, said
    assert DR.rule_sized_copper(header(pitch=2.5)) and DR.rule_sized_copper(header(pitch=2.0))


def test_a_plain_dip_whose_holes_are_unread_takes_kicads_dip_pads_not_this_hold():
    pads = [{"number": str(i + 1), "x": 0, "y": -2.54 * i, "type": "tht"} for i in range(4)] + \
           [{"number": str(8 - i), "x": 7.62, "y": -2.54 * i, "type": "tht"} for i in range(4)]
    dip = {"name": "PDIP-8", "package_type": "custom", "pin_count": 8, "pitch": 2.54, "drill": None,
           "unresolved": ["drill (not printed)"],
           "pad_table": {"unit": "mm", "y_axis": "up", "origin": "pin1", "default_pad": {"type": "tht", "drill": 0.9},
                         "pads": pads}}
    assert D.standard_dip_holes(dip)
    assert D.tht_copper_unread(dip) is None


ROW = {"src_description": "CONN XLR FEMALE 3POS PCB", "src_manufacturer": "Acme"}
XLR_PINS = [("1", "1+G"), ("2", "2"), ("3", "3")]


@lite
def test_the_librarian_holds_the_neutrik_read_unbuilt(tmp_path, monkeypatch):
    status, fp, holds = _run(tmp_path, monkeypatch, xlr(), XLR_PINS, "", "", "XNC3FAAV1", ROW)
    assert status == "held" and not fp, (status, fp, holds)
    tried = [str(t) for t in _run.item["librarian"]["tried"]]
    assert any("no pad size for pin pads 1, 2, 3" in t for t in tried), tried
    # the same drawing with the copper printed: built from the read, as before
    status, fp, holds = _run(tmp_path, monkeypatch, sized(xlr(), 3.4), XLR_PINS, "", "", "XNC3FAAV1", ROW)
    assert fp and fp.startswith("datasheet"), (status, fp, holds)


@lite
def test_a_header_is_still_built_by_the_rule(tmp_path, monkeypatch):
    pins = [(str(i), str(i)) for i in range(1, 9)]
    row = {"src_description": "CONN HEADER R/A 8POS 2MM", "src_manufacturer": "Acme"}
    status, fp, holds = _run(tmp_path, monkeypatch, header(unresolved=["height_max"]), pins, "", "", "XS8B-PHDSS", row)
    assert fp and fp.startswith("datasheet"), (status, fp, holds)


@lite
def test_only_a_confirmed_hole_lifts_the_hold(tmp_path, monkeypatch):
    # review 2026-12-09: a rename or same-net edit says nothing about the copper; a hole a person confirms with
    # fp-edit is KiCad's ring round it, said in the edit's own note ("the pads sized round it by KiCad's rule")
    from ecadlib import fp_edit as FE
    edits = {}
    monkeypatch.setattr(FE, "load", lambda base: copy.deepcopy(edits))
    for edit, built in (({"rename": {"3": "3"}}, False), ({"same_net": [["1", "2"]]}, False), ({"hole": 1.6}, True)):
        edits.clear()
        edits["XNC3FAAV1"] = dict(edit, read=FE.made_on({"spec": xlr()}))    # (as fp-edit saves it, on this read)
        status, fp, holds = _run(tmp_path, monkeypatch, xlr(), XLR_PINS, "", "", "XNC3FAAV1", ROW)
        assert bool(fp) == built, (edit, status, fp, holds)
        tried = [str(t) for t in _run.item["librarian"]["tried"]]
        assert built or any("no pad size for pin pads 1, 2, 3" in t for t in tried), (edit, tried)
    assert status == "held", holds                                     # built from a hand edit: still a person's look
