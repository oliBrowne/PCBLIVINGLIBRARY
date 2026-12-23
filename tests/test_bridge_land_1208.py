"""KiCad's land where the datasheet prints no copper, built and released like any read, with a note saying so (Oliver
2026-12-08, "Yes, and release them"; 110-part benchmark: KBU4A, GBU4A, DNA40U2200GU, S28B-PHDSS).
  A  an in-line bridge rectifier (KBU, KBL, GBU, GBL, GUFP) whose datasheet draws the case but prints no hole or pad
     size and no pin numbers gets KiCad's land for the case, its pins numbered as KiCad numbers it (+ 1, - last);
     the lands are never in the table identify searches (a standard land under a read's own "- ~ ~ +" numbering
     would put + on the - pad)
  B  a header whose datasheet prints the holes but no pad size gets KiCad's connector rule for the pads; a note with
     a second unknown, a hole in doubt or pins not at a header's pitch still holds unbuilt (review B, 2026-12-06)"""
import copy

from ecadlib import crosscheck as CC, ds_route as DR, footprint_bench as FB, messages as M, stdparts as SP
from ecadlib.eval import runner as R, score as S
from tests.fixtures_lite import lite, no_scan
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
def test_the_cross_check_reads_a_bridge_again_as_it_can_release_it(tmp_path):
    # Oliver 2026-12-08, "Yes, and release them": KiCad's land for the case is a rescue like a standard land, so the
    # read is not held anyway and the second read that can release it is paid for
    reader = type("Rd", (), {"cfg": {}, "out": tmp_path})()
    job = {"package": "KBU", "search_package": "", "search_description": "", "name": "KBU4A", "part": "KBU4A"}
    res = {"spec": copy.deepcopy(KBU), "symbol": {"pins": [{"num": n, "name": s} for n, s in AS_DRAWN]}}
    assert DR.hold_reasons(res, None)                                    # the read alone (no hole) would be held
    assert CC.bridge_possible(reader, job, res) and CC.held_anyway(reader, job, res) is None
    assert not CC.bridge_possible(reader, dict(job, fp_needed=False), res)
    off = type("Rd", (), {"cfg": {"standard_land": "off"}, "out": tmp_path})()
    assert not CC.bridge_possible(off, job, res) and CC.held_anyway(off, job, res)   # no rescue: held, not paid for
    other = dict(job, package="GBU")                                     # the BOM names another case: no rescue
    assert not CC.bridge_possible(reader, other, res) and CC.held_anyway(reader, other, res)


DK = {"src_description": "BRIDGE RECT 1PHASE 50V 4A KBU", "src_manufacturer": "Acme", "src_package": "4-SIP, KBU"}


def _notes(item):
    return [str(r) for r in (item.get("librarian") or {}).get("review") or item.get("review") or ()]


@lite
@no_scan
def test_a_bridge_is_built_on_kicads_land_and_released_with_a_note(tmp_path, monkeypatch):
    # Oliver 2026-12-08, "Yes, and release them": a second read that agrees releases it; KiCad's land is said in a note
    records, run = [], CC.run                         # the cross-check's own records (below)
    monkeypatch.setattr(CC, "run", lambda *a, **k: records.append(run(*a, **k)) or records[-1])
    status, fp, holds = _run(tmp_path, monkeypatch, KBU, AS_DRAWN, "", "KBU", "XKBU4A", DK)
    assert (status, fp) == ("ready", "standard:Diode_THT:Diode_Bridge_Vishay_KBU"), holds
    assert _run.item["cross_check"]["status"] == "agreed", _run.item["cross_check"]
    assert [r.get("pads_waived") for r in records] == [None], records    # no pad table read: nothing waived
    assert any("KiCad's" in n and "check the holes and pads" in n for n in _notes(_run.item)), _notes(_run.item)
    assert "datasheet.bridge_land" not in {M.explain(h)["code"] for h in holds}, holds
    # a read that guessed a pad table: the table goes, so its unchecked pads hold nothing
    status, fp, holds = _run(tmp_path, monkeypatch, GUFP, THREE_PHASE, "", "GUFP", "XDNA40U",
                             {"src_description": "BRIDGE RECT 3PHASE 2.2KV 40A GUFP", "src_manufacturer": "Acme",
                              "src_package": "5-SIP, GUFP"})
    assert (status, fp) == ("ready", "standard:Diode_THT:Diode_Bridge_IXYS_GUFP"), holds
    assert records[-1]["status"] == "agreed" and records[-1].get("pads_waived") == "bridge", records[-1]   # marked,
    #                                                                     so built_from_read can tell (review 2026-12-08)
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


def test_a_headers_unprinted_pad_copper_is_sized_by_kicads_rule():
    for note in ("pad (annular ring) diameter not given on drawing", "pad (copper) diameters: only hole sizes are given",
                 "pad copper size (only hole diameter given)", "pad diameter not printed"):
        spec = header(note)
        assert DR.rule_sized_copper(spec) == [note], note
        assert DR.unread_copper(spec) == [], note
    assert DR.rule_sized_copper(header(pitch=2.5)) and DR.rule_sized_copper(header(pitch=1.25))
    # 2.54 mm too since 2026-12-22 (ring_sized_pads), though KiCad's own pin headers there have round 1.7 mm pads
    assert DR.rule_sized_copper(header(pitch=2.54)) and not DR.rule_sized_pads(header(pitch=2.54))


def test_a_second_unknown_a_doubted_hole_or_a_wide_pitch_still_holds_unbuilt():
    for note in ("pad diameter not printed; hole diameter ambiguous (0.9 or 1.1)",
                 "pad size not printed, and it is uncertain whether the holes are 1.0 or 1.3",
                 "pad diameters not printed; the drawing may be for the 4-pin version",
                 "pad (annular ring) diameter of the mounting pegs not printed", "neither pad nor hole size printed",
                 "pad diameter not printed (hole tolerance +0.1/-0)"):
        spec = header(note)
        assert DR.rule_sized_copper(spec) == [], note
        assert any(h.startswith(f"unresolved: {note}") for h in DR.unread_copper(spec)), note
    for pitch in (3.96, 5.0):                         # no header, but one printed hole: sized since 2026-12-22
        assert not DR.rule_sized_pads(header(pitch=pitch)) and DR.rule_sized_copper(header(pitch=pitch))
    doubted = header(unresolved=["pad diameter not printed", "drill (read from the side view)"])
    assert DR.rule_sized_copper(doubted) == []
    assert DR.rule_sized_copper(header(drill=None)) == []
    sized = header()
    sized["pad_table"]["default_pad"]["d"] = 1.2                                   # a size given: not this rule
    for a in sized["pad_table"]["arrays"]:
        a["d"] = 1.2
    assert DR.rule_sized_copper(sized) == []


@lite
def test_a_header_is_built_with_kicads_pad_rule_and_a_note_not_a_hold_of_its_own(tmp_path, monkeypatch):
    pins = [(str(i), str(i)) for i in range(1, 9)]
    row = {"src_description": "CONN HEADER R/A 8POS 2MM", "src_manufacturer": "Acme"}
    status, fp, holds = _run(tmp_path, monkeypatch, header(), pins, "", "", "XS8B-PHDSS", row)
    assert fp and fp.startswith("datasheet"), (status, fp, holds)
    assert "datasheet.rule_sized_pads" not in {M.explain(h)["code"] for h in holds}, holds
    assert any("KiCad's connector rule" in n for n in _notes(_run.item)), _notes(_run.item)
    # it waits only as every through-hole read's own pad table does: its second read has not been made
    assert status == "held" and holds and all(h.startswith("verify: datasheet reader output") for h in holds), holds
    # a note with a second unknown: held unbuilt, as before
    status, fp, holds = _run(tmp_path, monkeypatch, header("pad diameter not printed; hole diameter ambiguous "
                                                           "(0.9 or 1.1)"), pins, "", "", "XS8B-PHDSS", row)
    assert status == "held" and not fp, (status, fp, holds)


# ---------------------------------------------------------------- review 2026-12-08: every word must agree
def test_review_1208_a_bridge_land_needs_every_word_of_the_part_to_name_its_case():
    first = lambda read=KBU, said=(), cells=(): SP.bridge_rescue(read, AS_DRAWN, said, cells)[0]
    assert first(cells=("KBU", "4-SIP, KBU")) == "Diode_Bridge_Vishay_KBU"
    assert first(cells=("", "4-SIP, GBU")) is None                       # the part search's case names another
    assert first(cells=("TO-220-4",)) is None and first(cells=("D3K",)) is None
    assert first(cells=("4-SIP, KBU (with heatsink)",)) is None          # more than the case and its lead count
    assert first(cells=("Diode_Bridge_Vishay_KBU",)) is None
    assert first(said=("bridge rectifier, GBJ package",)) is None and first(said=("Bridge D3K",)) is None
    assert first(said=("BRIDGE RECT 1PHASE 400V 4A SURFACE MOUNT KBU",)) is None
    assert first(dict(KBU, name="KBU-SMD")) is None                      # the read's own words: a surface-mount form
    assert first(dict(KBU, unresolved=["land pattern not printed"])) is None   # the hole may be printed: KiCad's
    assert first(dict(KBU, unresolved=["drill tolerance not given"])) is None  # would replace it
    job = {"package": "KBU", "bom_text": "Single-Phase Bridge Rectifier, 35V Vrms, 4.0A If, KBU package",
           "search_case": "4-SIP, KBU", "search_package": "", "search_description": "BRIDGE RECT 1PHASE 50V 4A KBU"}
    assert SP.bridge_job(KBU, AS_DRAWN, job)[0] == "Diode_Bridge_Vishay_KBU"
    assert SP.bridge_job(KBU, AS_DRAWN, dict(job, search_case="4-SIP, GBU"))[0] is None
    assert SP.bridge_job(KBU, AS_DRAWN, dict(job, bom_text="Bridge rectifier, D3K"))[0] is None
    assert SP.bridge_job(KBU, AS_DRAWN, dict(job, package="TO-220-4"))[0] is None
    gufp = {"package": "GUFP", "bom_text": "690V Vrms, 40A If, GUFP(X025B)", "search_case": "", "search_package": "",
            "search_description": ""}
    assert SP.bridge_job(GUFP, THREE_PHASE, gufp)[0] == "Diode_Bridge_IXYS_GUFP"


def test_review_1208_the_header_rule_needs_the_copper_to_be_the_only_unknown():
    for second in ("the hole diameter is ambiguous (0.9 or 1.1)", "finished hole size uncertain: 0.9 or 1.1",
                   "the drawing may be for the 4-pin version", "PCB layout shown is for the right-angle variant",
                   "mounting peg holes not dimensioned", "row spacing not dimensioned", "pin 1 location uncertain"):
        spec = header(unresolved=["height_max", "pad diameter not printed", second])
        assert DR.rule_sized_copper(spec) == [], second
    for note in ("pad diameter not given; hole diameter not given; only the pc board layout is shown",
                 "pad size not given, only hole size given, hole not dimensioned",
                 "pads not shown, only holes; hole size not given", "only pad size given, hole not given",
                 "pad size not given; drawing is not the recommended footprint", "pad size is given"):
        assert not DR.pad_copper_only(note), note
        assert DR.rule_sized_copper(header(note)) == [], note
    assert DR.rule_sized_copper(header(package_type="custom")) == []    # a TO-92 or an LED drawn as a pad table
    staggered = header()
    staggered["pad_table"]["arrays"][1]["x"] = -1.0                      # the second row half a pitch off the first
    assert DR.rule_sized_copper(staggered) == []
    assert DR.rule_sized_copper(header())                                 # (the header itself still is)


@lite
def test_review_1208_a_to92_with_unprinted_pads_stays_held_unbuilt(tmp_path, monkeypatch):
    to92 = dict(name="TO-92", package_type="custom", pin_count=3, pitch=1.27,
                drill={"min": 0.75, "nom": 0.75, "max": 0.8}, body_length={"min": 4.4, "nom": 4.6, "max": 4.8},
                body_width={"min": 3.4, "nom": 3.6, "max": 3.8}, unresolved=["pad diameter not printed"],
                pad_table={"unit": "mm", "y_axis": "up", "origin": "pin1", "footprint_origin": "pin1",
                           "default_pad": {"type": "tht", "drill": 0.75},
                           "pads": [{"number": i + 1, "x": 1.27 * i, "y": 0, "type": "tht"} for i in range(3)],
                           "body": {"x1": -1.03, "y1": -1.8, "x2": 3.57, "y2": 1.8}})
    status, fp, holds = _run(tmp_path, monkeypatch, to92, [("1", "E"), ("2", "B"), ("3", "C")], "", "", "XBC547",
                             {"src_description": "TRANS NPN 45V 0.1A TO-92", "src_manufacturer": "Acme"})
    assert status == "held" and not fp, (status, fp, holds)


# ---------------------------------------------------------------- release: the BOM's case is not the BOM's word alone
def test_a_kicad_bridge_land_the_read_did_not_choose_still_needs_more_than_the_bom():
    # review 2026-12-08: a part search listing that names the case says nothing of the symbol's + and - against
    # KiCad's numbering, so KiCad's bridge land named by the BOM alone stays held, as before
    from ecadlib import librarian as L
    st = {"footprint": {"source": "kicad:Diode_THT:Diode_Bridge_Vishay_KBU"}, "symbol": {"source": "datasheet:x"},
          "verify": [], "tried": []}
    item = {"parameters": [{"name": "Manufacturer Part Number", "value": "KBU810"}], "folder": "", "description": ""}
    ln = {"manufacturer": "Vishay", "mpn": "KBU810", "footprint": "Diode_THT:Diode_Bridge_Vishay_KBU"}
    assert L.package_unconfirmed(st, item, ln, {"src_package": "4-SIP, KBU"}, "D")
    assert not L._search_confirms({"src_package": "4-SIP, KBU"}, "Diode_Bridge_Vishay_KBU", True, "D")


def test_a_bridge_case_the_datasheet_names_is_not_the_boms_word_alone():
    from ecadlib import librarian as L
    st = lambda **kw: dict({"footprint": {"source": "standard:Diode_THT:Diode_Bridge_Vishay_KBU"},
                            "symbol": {"source": "datasheet:x"}, "verify": [], "tried": []}, **kw)
    item = {"parameters": [{"name": "Manufacturer Part Number", "value": "KBU4A"}], "folder": "", "description": ""}
    ln = {"manufacturer": "Vishay", "mpn": "KBU4A", "footprint": "KBU"}
    assert L.package_unconfirmed(st(bridge_case_read="KBU"), item, ln, {}, "D") is None
    assert L.package_unconfirmed(st(), item, ln, {}, "D")                     # not built from the read: asked
    assert L.package_unconfirmed(st(bridge_case_read="GBU"), item, ln, {}, "D")   # another case than the land's


@lite
@no_scan
def test_a_bridge_with_no_part_search_is_released_on_the_datasheets_own_case(tmp_path, monkeypatch):
    status, fp, holds = _run(tmp_path, monkeypatch, KBU, AS_DRAWN, "", "KBU", "XKBU4A", {"src_manufacturer": "Acme"})
    assert (status, fp) == ("ready", "standard:Diode_THT:Diode_Bridge_Vishay_KBU"), holds


@lite
def test_review_1208_a_saved_fp_edit_takes_the_bridge_rescue_and_its_waiver_away(tmp_path, monkeypatch):
    # the librarian builds the edited read's own pads then, never KiCad's land: their unchecked pads still hold it
    from ecadlib import fp_edit as FE
    spec = dict(copy.deepcopy(GUFP), unresolved=["holes: not given (see source drawing)"])
    row = {"src_description": "BRIDGE RECT 3PHASE 2.2KV 40A GUFP", "src_manufacturer": "Acme", "src_package": "5-SIP, GUFP"}
    monkeypatch.setattr(FE, "load", lambda base: {"XDNA40U": {"hole": 1.4, "by": "someone", "at": "now",
                                                              "read": FE.made_on({"spec": spec})}})
    status, fp, holds = _run(tmp_path, monkeypatch, spec, THREE_PHASE, "", "GUFP", "XDNA40U", row)
    assert status != "ready", (status, fp, holds)
    assert _run.item["cross_check"]["status"] != "agreed", _run.item["cross_check"]
    reader = type("Rd", (), {"cfg": {}, "out": tmp_path})()
    job = {"package": "GUFP", "name": "XDNA40U", "part": "XDNA40U", "search_package": "", "search_description": ""}
    res = {"spec": spec, "symbol": {"pins": [{"num": n, "name": x} for n, x in THREE_PHASE]}}
    assert not CC.bridge_possible(reader, job, res)
    monkeypatch.setattr(FE, "load", lambda base: {})
    assert CC.bridge_possible(reader, job, res)
    # an edit that changes nothing is none, as for the librarian (put_datasheet): the rescue stands
    monkeypatch.setattr(FE, "load", lambda base: {"XDNA40U": {"same_net": [], "by": "someone", "at": "now"}})
    assert CC.bridge_possible(reader, job, res)


def test_review_1208_a_waived_pad_check_is_no_agreement_for_the_reads_own_pads():
    rec = {"status": "agreed", "checks": [], "pads_waived": "bridge"}
    assert CC.built_from_read(rec)["status"] == "self-checked"
    assert CC.built_from_read({"status": "agreed", "checks": []})["status"] == "agreed"


def test_review_1208_a_bom_line_with_no_footprint_cell_does_not_stop_the_bridge_land():
    # the line's footprint is then named after the part (KBU4A): no package cell of the BOM's
    job = {"package": "KBU4A", "name": "KBU4A", "part": "KBU4A", "bom_text": "Bridge rectifier 4A",
           "search_case": "", "search_package": "", "search_description": ""}
    assert SP.bridge_job(KBU, AS_DRAWN, job)[0] == "Diode_Bridge_Vishay_KBU"
    assert SP.bridge_job(KBU, AS_DRAWN, dict(job, package="KBU4A-SMD"))[0] is None   # a cell that says more
    # the part's number is words of the line too: one naming another bridge case or family stops the rescue, with a
    # footprint cell or without one (review 2026-12-08: GBU4A, MB6S with a read naming KBU)
    for mpn in ("KBPC5010", "GBU4A", "KBL406", "GBL04", "MB6S", "DB107", "DF06M", "RBV1506", "D25XB60", "GSIB2560",
                "TB6S", "W04M", "GBJ2510"):
        other = dict(job, package=mpn, name=mpn, part=mpn, bom_text="Bridge rectifier")
        assert SP.bridge_job(KBU, AS_DRAWN, other)[0] is None, mpn
        assert SP.bridge_job(KBU, AS_DRAWN, dict(other, package="KBU"))[0] is None, mpn
    full = dict(job, package="KBU4A-E4/51", name="KBU4A-E4/51", part="KBU4A-E4/51")    # the maker's full number
    assert SP.bridge_job(KBU, AS_DRAWN, full)[0] == "Diode_Bridge_Vishay_KBU"
    # a read whose own words name another case as a part number does not get the land either
    assert SP.bridge_rescue(dict(KBU, description="GBU4A bridge"), AS_DRAWN)[0] is None
