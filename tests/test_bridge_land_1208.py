"""KiCad's land where the datasheet prints no copper, built and held for a person's look (card to Oliver 2026-12-08,
110-part benchmark: KBU4A, GBU4A, DNA40U2200GU, S28B-PHDSS).
  A  an in-line bridge rectifier (KBU, KBL, GBU, GBL, GUFP) whose datasheet draws the case but prints no hole or pad
     size and no pin numbers gets KiCad's land for the case, its pins numbered as KiCad numbers it (+ 1, - last);
     the lands are never in the table identify searches (a standard land under a read's own "- ~ ~ +" numbering
     would put + on the - pad)
  B  a header whose datasheet prints the holes but no pad size gets KiCad's connector rule for the pads; a note with
     a second unknown, a hole in doubt or pins not at a header's pitch still holds unbuilt (review B, 2026-12-06)"""
import copy

from ecadlib import crosscheck as CC, ds_route as DR, footprint_bench as FB, messages as M, stdparts as SP
from ecadlib.eval import runner as R, score as S
from tests.fixtures_lite import lite
from tests.test_tab_dip_release_1208 import _run

# KiCad's KBL and GBL lands as numbers (kicad-footprints master 2026-12-08, Diode_THT): pads and courtyard
KICAD_NUMBERS = {
    "Diode_Bridge_Vishay_KBL": {"pads": [[str(i + 1), 5.08 * i, 0.0, 2.8, 2.8, 1.4] for i in range(4)],
                                "courtyard": [-2.35, -4.4, 17.65, 2.6]},
    "Diode_Bridge_Vishay_GBL": {"pads": [[str(i + 1), 5.08 * i, 0.0, 3.2, 3.2, 1.6] for i in range(4)],
                                "courtyard": [-3.1, -2.8, 18.35, 1.85]},
}
KBU = {"name": "KBU", "package_type": "custom", "pin_count": 4, "pitch": {"min": 4.6, "max": 5.6},
       "body_length": {"min": 22.7, "max": 23.7}, "body_width": {"min": 6.6, "max": 7.1}, "height_max": 19.3,
       "unresolved": ["drill (finished hole not given; only lead diameter 1.2-1.3 mm)", "pad_table"],
       "source": {"drawing": "Case Style KBU", "page": 3}}
AS_DRAWN = [("1", "-"), ("2", "~"), ("3", "~"), ("4", "+")]     # Vishay marks "- ~ ~ +" left to right, no numbers
GUFP = {"name": "GUFP", "package_type": "custom", "pin_count": 5, "pitch": 7.5,
        "body_length": {"min": 34.7, "nom": 35.0, "max": 35.3}, "body_width": {"min": 5.4, "nom": 5.5, "max": 5.6},
        "unresolved": ["drill"], "source": {"drawing": "Outlines GUFP", "page": 4},
        "pad_table": {"unit": "mm", "y_axis": "up", "origin": "pin1", "pads": [
            {"number": i + 1, "x": 7.5 * i, "y": 0, "d": 2.4, "type": "tht", "drill": 1.4} for i in range(5)]}}
THREE_PHASE = [("1", "-"), ("2", "~"), ("3", "~"), ("4", "~"), ("5", "+")]


def test_kicads_bridge_lands_are_built_as_kicad_draws_them():
    refs = R.load_set("kicad-v1")["references"]
    for case, v in SP.BRIDGE_CASES.items():
        mine = FB.numbers(SP.build(v[0])[0])
        ref = refs.get(f"Diode_THT:{v[0]}")
        if ref is not None:
            res = S.score(mine, ref)
            assert res["pass"], (case, res["errors"])
        else:
            res = FB.compare(mine, KICAD_NUMBERS[v[0]])
            assert res["all_pads_ok"] and res["courtyard_ok"], (case, res)
        assert SP.kicad_ref(v[0]) == f"Diode_THT:{v[0]}"
        assert SP.spec(v[0])["pad_table"]["pads"][0]["shape"] == "rect"          # pin 1, the + lead, square


def test_the_bridge_lands_are_never_in_the_table_identify_searches():
    assert not any(n.startswith("Diode_Bridge") for n in SP.packages())
    for words in ("KBU", "Diode_Bridge_Vishay_KBU", "GBU", "GUFP"):
        assert SP.identify(dict(KBU, name=words))[0] is None, words
    assert SP.bridge_entry("Diode_Bridge_Round_D9.0mm") is None and SP.bridge_entry("KBU") is None


def test_a_bridge_read_gets_kicads_land_and_kicads_numbering():
    name, ren, how = SP.bridge_rescue(KBU, AS_DRAWN)
    assert name == "Diode_Bridge_Vishay_KBU", how
    assert ren == {"4": "1", "2": "2", "3": "3", "1": "4"}               # + first, - last, as KiCad numbers it
    assert SP.bridge_rescue(KBU, [("1", "+"), ("2", "AC1"), ("3", "AC2"), ("4", "-")])[1] == \
        {"1": "1", "2": "2", "3": "3", "4": "4"}
    name, ren, how = SP.bridge_rescue(GUFP, THREE_PHASE)                  # a guessed pad table goes
    assert name == "Diode_Bridge_IXYS_GUFP" and ren == {"5": "1", "2": "2", "3": "3", "4": "4", "1": "5"}, how
    gbu = dict(KBU, name="GBU", body_length={"min": 21.8, "max": 22.3}, body_width={"min": 3.3, "max": 3.56},
               unresolved=["drill"], source={"drawing": "Case Type GBU"})
    assert SP.bridge_rescue(gbu, AS_DRAWN)[0] == "Diode_Bridge_Vishay_GBU"


def test_no_bridge_land_when_anything_is_off():
    first = lambda read=KBU, pins=AS_DRAWN, said=(): SP.bridge_rescue(read, pins, said)[0]
    assert first() == "Diode_Bridge_Vishay_KBU"
    assert first(dict(KBU, package_type="gullwing")) is None and first(dict(KBU, mount="smd")) is None
    assert first(dict(KBU, name="Bridge", source={"drawing": "Case Style D-37"})) is None      # no case named
    assert first(dict(KBU, description="KBU / KBL family")) is None                          # two cases
    assert first(said=("GBU",)) is None and first(said=("SOIC-4",)) is None and first(said=("DIP-4",)) is None
    assert first(said=("KBU", "BRIDGE RECT 1PHASE 50V 4A KBU")) == "Diode_Bridge_Vishay_KBU"
    assert first(dict(KBU, land={"pad_length": 2})) is None and first(dict(KBU, drill=1.3)) is None   # its own copper
    assert first(dict(KBU, unresolved=["pad_table"])) is None             # no word that the hole is not printed
    assert first(dict(KBU, pin_count=5)) is None
    assert first(pins=AS_DRAWN[:3]) is None and first(pins=AS_DRAWN[:3] + [("5", "+")]) is None
    assert first(pins=[("1", "-"), ("2", "~"), ("3", "VCC"), ("4", "+")]) is None
    assert first(pins=[("1", "~"), ("2", "+"), ("3", "-"), ("4", "~")]) is None   # + and - not at the row's ends
    assert first(pins=[("1", "+"), ("2", "~"), ("3", "~"), ("4", "+")]) is None
    assert first(dict(KBU, body_length={"min": 19.0, "max": 19.8})) is None        # a KBL's body named KBU
    assert first(dict(KBU, body_width={"min": 3.3, "max": 3.56})) is None
    assert first(dict(KBU, body_width=None)) is None                               # both sizes must be read
    assert first(dict(KBU, pitch=7.5)) is None
    assert first(dict(KBU, pitch=None)) == "Diode_Bridge_Vishay_KBU"                # a pitch left out is no clash
    assert first(GUFP, AS_DRAWN) is None                                           # 4 pins on a 5-lead case


@lite
def test_the_cross_check_pays_for_no_second_read_of_a_bridge(tmp_path):
    reader = type("Rd", (), {"cfg": {}, "out": tmp_path})()
    job = {"package": "KBU", "search_package": "", "search_description": "", "name": "KBU4A", "part": "KBU4A"}
    res = {"spec": copy.deepcopy(KBU), "symbol": {"pins": [{"num": n, "name": s} for n, s in AS_DRAWN]}}
    assert CC.bridge_possible(reader, job, res) and CC.held_anyway(reader, job, res) == CC.BRIDGE_HELD
    assert not CC.bridge_possible(reader, dict(job, fp_needed=False), res)
    off = type("Rd", (), {"cfg": {"standard_land": "off"}, "out": tmp_path})()
    assert not CC.bridge_possible(off, job, res)


DK = {"src_description": "BRIDGE RECT 1PHASE 50V 4A KBU", "src_manufacturer": "Acme"}


@lite
def test_a_bridge_is_built_on_kicads_land_and_held_for_a_look(tmp_path, monkeypatch):
    status, fp, holds = _run(tmp_path, monkeypatch, KBU, AS_DRAWN, "", "KBU", "XKBU4A", DK)
    assert (status, fp) == ("held", "standard:Diode_THT:Diode_Bridge_Vishay_KBU"), holds
    assert "datasheet.bridge_land" in {M.explain(h)["code"] for h in holds}, holds
    status, fp, holds = _run(tmp_path, monkeypatch, GUFP, THREE_PHASE, "", "GUFP", "XDNA40U",
                             {"src_description": "BRIDGE RECT 3PHASE 2.2KV 40A GUFP", "src_manufacturer": "Acme"})
    assert (status, fp) == ("held", "standard:Diode_THT:Diode_Bridge_IXYS_GUFP"), holds
    # the BOM names another case: no KiCad land stands in, held unbuilt as before
    status, fp, holds = _run(tmp_path, monkeypatch, KBU, AS_DRAWN, "", "GBU", "XKBU4A", DK)
    assert status == "held" and not fp, (status, fp, holds)


# ---------------------------------------------------------------- B: a header's pad copper
def header(note="pad (annular ring) diameter not given on drawing", pitch=2.0, drill=0.7, **kw):
    arrays = [{"count": 4, "x": 0, "y": 0, "dx": -pitch, "dy": 0, "first_number": 1, "number_step": 2, "type": "tht",
               "drill": drill},
              {"count": 4, "x": 0, "y": pitch, "dx": -pitch, "dy": 0, "first_number": 2, "number_step": 2,
               "type": "tht", "drill": drill}]
    return dict(dict(name="JST_PHD_S8B", package_type="connector", pitch=pitch, pin_count=8,
                     drill={"min": drill, "nom": drill, "max": drill + 0.1} if drill else None,
                     unresolved=["height_max", note],
                     pad_table={"unit": "mm", "y_axis": "up", "origin": "pin1", "footprint_origin": "pin1",
                                "default_pad": {"type": "tht", "drill": drill}, "arrays": arrays,
                                "body": {"x1": -7.95, "y1": -0.5, "x2": 1.95, "y2": 9.0}}), **kw)


def test_a_headers_unprinted_pad_copper_is_sized_by_kicads_rule_and_held_for_a_look():
    for note in ("pad (annular ring) diameter not given on drawing", "pad (copper) diameters: only hole sizes are given",
                 "pad copper size (only hole diameter given)", "pad diameter not printed"):
        spec = header(note)
        assert DR.rule_sized_copper(spec) == [note], note
        assert DR.unread_copper(spec) == [], note
    assert DR.rule_sized_copper(header(pitch=2.54)) and DR.rule_sized_copper(header(pitch=1.25))


def test_a_second_unknown_a_doubted_hole_or_a_wide_pitch_still_holds_unbuilt():
    for note in ("pad diameter not printed; hole diameter ambiguous (0.9 or 1.1)",
                 "pad size not printed, and it is uncertain whether the holes are 1.0 or 1.3",
                 "pad diameters not printed; the drawing may be for the 4-pin version",
                 "pad (annular ring) diameter of the mounting pegs not printed", "neither pad nor hole size printed",
                 "pad diameter not printed (hole tolerance +0.1/-0)"):
        spec = header(note)
        assert DR.rule_sized_copper(spec) == [], note
        assert any(h.startswith(f"unresolved: {note}") for h in DR.unread_copper(spec)), note
    assert DR.rule_sized_copper(header(pitch=3.96)) == [] and DR.rule_sized_copper(header(pitch=5.0)) == []
    doubted = header(unresolved=["pad diameter not printed", "drill (read from the side view)"])
    assert DR.rule_sized_copper(doubted) == []
    assert DR.rule_sized_copper(header(drill=None)) == []
    sized = header()
    sized["pad_table"]["default_pad"]["d"] = 1.2                                   # a size given: not this rule
    for a in sized["pad_table"]["arrays"]:
        a["d"] = 1.2
    assert DR.rule_sized_copper(sized) == []


@lite
def test_a_header_is_built_with_kicads_pad_rule_and_held_for_a_look(tmp_path, monkeypatch):
    pins = [(str(i), str(i)) for i in range(1, 9)]
    row = {"src_description": "CONN HEADER R/A 8POS 2MM", "src_manufacturer": "Acme"}
    status, fp, holds = _run(tmp_path, monkeypatch, header(), pins, "", "", "XS8B-PHDSS", row)
    assert status == "held" and fp and fp.startswith("datasheet"), (status, fp, holds)
    assert "datasheet.rule_sized_pads" in {M.explain(h)["code"] for h in holds}, holds
    # a note with a second unknown: held unbuilt, as before
    status, fp, holds = _run(tmp_path, monkeypatch, header("pad diameter not printed; hole diameter ambiguous "
                                                           "(0.9 or 1.1)"), pins, "", "", "XS8B-PHDSS", row)
    assert status == "held" and not fp, (status, fp, holds)
