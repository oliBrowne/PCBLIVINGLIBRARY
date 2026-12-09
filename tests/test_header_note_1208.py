"""A header's pad-copper note read however the reader words it (110-part stand-in 2026-12-08: S13B-EH was held only
for "through-hole pad copper size and shape (pad_table w/h/d): not printed - page 2 gives only the hole phi0.9
+0.1/0; left null", a note that says no more than "pad copper size not printed, only the hole is given"; with it read,
the part is built RIGHT). After three reviews of a word-by-word reading, the note is read as a whole against a few
shapes (ds_route.PAD_COPPER_NOTE): the copper said missing, only the hole given, the field left null, joined by ; , :
or a dash. A hole value it gives must be the read's drill. Any other wording holds as before (review B 2026-12-06,
reviews 2026-12-08)."""
import time

from ecadlib import ds_route as DR
from tests.fixtures_lite import lite
from tests.test_bridge_land_1208 import header
from tests.test_tab_dip_release_1208 import _run

S13B = "through-hole pad copper size and shape (pad_table w/h/d): not printed - page 2 gives only the hole phi0.9 +0.1/0; left null"


def jst_eh(note=S13B, drill=0.9):
    """The S13B-EH read's shape: one row at 2.5 mm, holes 0.9 +0.1/0."""
    spec = header(note, pitch=2.5, drill=drill)
    spec["drill"] = {"min": drill, "nom": drill, "max": round(drill + 0.1, 3)}
    return spec


def test_the_s13b_eh_note_is_only_the_pad_copper():
    assert DR.pad_copper_only(S13B, {"min": 0.9, "nom": 0.9, "max": 1.0})
    assert DR.rule_sized_copper(jst_eh()) == [S13B]
    assert DR.unread_copper(jst_eh()) == []
    for note in ("through-hole pad copper size (pad_table w/h/d) not printed; left null",
                 "pad copper size and shape (pad_table.w/h/d): not printed - only the hole φ0.9 is given",
                 "pad diameter not printed - page 2 gives only the hole Ø0.9 mm",
                 "pad (annular ring) diameter not printed (pad_table); only the holes 0.9 +0.1/-0 are given",
                 "pad size not printed on page 2, only the hole diameter 0.9"):
        assert DR.rule_sized_copper(jst_eh(note)) == [note], note
        assert DR.unread_copper(jst_eh(note)) == [], note


def test_a_hole_in_the_note_must_be_the_reads_drill():
    other = "pad copper size not printed - page 2 gives only the hole phi1.1 +0.1/0; left null"
    assert not DR.pad_copper_only(other, {"min": 0.9, "nom": 0.9, "max": 1.0})
    assert DR.rule_sized_copper(jst_eh(other)) == []
    assert any(h.startswith(f"unresolved: {other}") for h in DR.unread_copper(jst_eh(other)))
    # the value is the printed hole (the drill's nominal or min), never its max alone (a hole read 0.9 +0.1/0 and
    # quoted 1.0: the pads would be sized on 0.9; review 2026-12-08)
    assert DR.rule_sized_copper(jst_eh("pad diameter not printed; only the hole 1.0 given")) == []
    mid = jst_eh("pad diameter not printed; only the hole 0.9 given")
    mid["drill"] = {"min": 0.9, "nom": 0.95, "max": 1.0}
    for a in mid["pad_table"]["arrays"]:
        a["drill"] = 0.95
    mid["pad_table"]["default_pad"]["drill"] = 0.95
    assert DR.rule_sized_copper(mid) == ["pad diameter not printed; only the hole 0.9 given"]   # (its printed min)
    # a hole value with no drill to check it against: not the copper alone
    assert not DR.pad_copper_only("pad size not printed, only the hole 0.9 given")
    # two holes, or a hole and another number: a second unknown
    for note in ("pad size not printed; only the holes 0.9 and 1.1 are given",
                 "pad size not printed; only the hole 0.9 or 1.1 given", "pad size not printed - hole 0.9 on 2 pins"):
        assert DR.rule_sized_copper(jst_eh(note)) == [], note


def test_what_is_taken_out_hides_no_second_unknown():
    for note in ("pad copper size (pad_table: hole ambiguous) not printed",       # a bracket that says more
                 "pad copper size (pad_table w/h/d): not printed - hole not given",
                 "pad copper size not printed - page 2 shows the 4-pin version",
                 "pad size not printed; hole left null", "pad diameter not printed; through-hole not dimensioned",
                 "pad size and pitch not printed", "pad copper size and hole not printed - page 2",
                 "pad copper size not printed (page 2 drawing is for the right-angle variant)",
                 "pad diameter not printed (hole tolerance +0.1/-0)",              # (review B: still holds)
                 "pad size not printed - only pad size given, hole not given", "neither pad nor hole size printed",
                 "pad diameter not printed; hole diameter ambiguous (0.9 or 1.1)"):
        assert DR.rule_sized_copper(jst_eh(note)) == [], note
    # what held before still holds, on the old header too
    for note in ("pad diameter not given; hole diameter not given; only the pc board layout is shown",
                 "pad size not given, only hole size given, hole not dimensioned",
                 "pads not shown, only holes; hole size not given", "only pad size given, hole not given",
                 "pad size not given; drawing is not the recommended footprint", "pad size is given"):
        assert not DR.pad_copper_only(note, {"min": 0.7, "nom": 0.7, "max": 0.8}), note
        assert DR.rule_sized_copper(header(note)) == [], note


# ---------------------------------------------------------------- review 2026-12-08 of the change above
def test_review_through_hole_is_taken_out_only_before_the_pads_own_word():
    for note in ("pad copper size / through-hole diameter: not printed", "through-hole diameter, pad copper size: not printed",
                 "pad copper size not printed; through-hole diameter not printed",
                 "pad copper diameter not printed (through-hole size not given)",
                 "pad copper size not printed; through hole dia not dimensioned"):
        assert DR.rule_sized_copper(jst_eh(note)) == [], note         # the hole is unknown: held unbuilt
    assert DR.rule_sized_copper(jst_eh("through-hole pad copper size not printed")) == [
        "through-hole pad copper size not printed"]


def test_review_a_size_said_missing_after_the_hole_must_name_the_copper():
    for note in ("pad copper size not printed; only the hole is shown - diameter not printed",
                 "pad copper size not printed; only the hole is shown, diameter not printed",   # (main built this)
                 "pad copper size not printed - only the hole is given - size not stated"):
        assert DR.rule_sized_copper(jst_eh(note)) == [], note
    note = "only the hole is given; pad diameter not printed"
    assert DR.rule_sized_copper(jst_eh(note)) == [note]


def test_review_left_null_only_as_a_clause_of_its_own():
    for note in ("pad copper size not printed; only the hole diameter left blank on the drawing",
                 "pad copper size not printed; only the hole left null",
                 "pad copper size not printed, only hole diameter left blank"):
        assert DR.rule_sized_copper(jst_eh(note)) == [], note
    note = "pad copper size not printed, left blank; only the hole is given"
    assert DR.rule_sized_copper(jst_eh(note)) == [note]


def test_review_a_holes_tolerance_must_be_the_reads_drill_too():
    for note in ("pad copper size not printed; only the holes 0.9 + 1.3 are given",
                 "pad copper size not printed; only the holes 0.9 +1.3/1.6 are given",
                 "pad copper size not printed; only the hole 0.9 +0.5/-0.4 given",
                 "pad copper size not printed; only the hole 0.9 \u00b1 0.6 given"):
        assert DR.rule_sized_copper(jst_eh(note)) == [], note
    for note in ("pad copper size not printed; only the hole 0.9 +0.1/0 given",
                 "pad copper size not printed; only the hole 0.9 +0.1/-0 mm given"):
        assert DR.rule_sized_copper(jst_eh(note)) == [note], note
    pm = jst_eh("pad copper size not printed; only the hole 0.9 \u00b10.05 given")
    pm["drill"] = {"min": 0.85, "nom": 0.9, "max": 0.95}
    assert DR.rule_sized_copper(pm) == ["pad copper size not printed; only the hole 0.9 \u00b10.05 given"]


def test_review_only_must_say_that_only_the_hole_is_given():
    for note in ("pad copper size only on page 4", "pad copper size given only on page 5 drawing",
                 "pad copper size given only on the drawing"):
        assert DR.rule_sized_copper(jst_eh(note)) == [], note


def test_review_no_bare_shape_and_no_integer_as_a_holes_size():
    assert DR.rule_sized_copper(jst_eh("pad copper size not printed; only the hole shape is shown")) == []
    whole = lambda note: dict(jst_eh(note, drill=1.0))
    for note in ("pad copper size not printed; only hole 1 is shown", "pad copper size not printed; only hole 1 dimensioned"):
        assert DR.rule_sized_copper(whole(note)) == [], note          # ("hole 1": pin 1's hole)
    assert DR.rule_sized_copper(whole("pad size not printed; only the hole \u00d81 given")) == [
        "pad size not printed; only the hole \u00d81 given"]             # (a diameter sign: a size)


def test_review_a_number_is_never_brought_next_to_hole_by_what_is_taken_out():
    for note in ("pad copper size not printed; only the hole (pad_table d) 0.9 given",
                 "pad copper size not printed; only the hole page 2 0.9"):
        assert DR.rule_sized_copper(jst_eh(note)) == [], note


def test_review_every_pins_hole_is_the_reads_drill():
    for note in ("pad diameter not printed; only the hole 0.7 given", "pad diameter not printed"):
        odd = header(note, pitch=2.54, drill=1.3)                     # the table's holes 1.3, the read's drill 0.7
        odd["drill"] = {"min": 0.7, "nom": 0.7, "max": 0.8}
        assert DR.rule_sized_copper(odd) == [], note
    assert DR.rule_sized_copper(header("pad diameter not printed", pitch=2.54)) == ["pad diameter not printed"]


def test_review_a_long_note_is_judged_at_once():
    note = "pad copper size not printed" + " " * 40000 + "x"
    t = time.perf_counter()
    assert not DR.pad_copper_only(note, {"min": 0.9, "nom": 0.9, "max": 1.0})
    assert not DR.pad_copper_only("pad size not printed -" + " -" * 20000 + " and" + " " * 20000 + "shape; hole not given",
                                  0.9)
    assert time.perf_counter() - t < 2.0


@lite
def test_review_a_header_whose_note_doubts_the_hole_is_held_unbuilt(tmp_path, monkeypatch):
    pins = [(str(i), str(i)) for i in range(1, 9)]
    row = {"src_description": "CONN HEADER R/A 8POS 2MM", "src_manufacturer": "Acme"}
    for note in ("pad copper size not printed; only the hole diameter left blank on the drawing",
                 "pad copper size / through-hole diameter: not printed"):
        status, fp, holds = _run(tmp_path, monkeypatch, header(note), pins, "", "", "XS8B-PHDSS", row)
        assert status == "held" and not fp, (note, status, fp, holds)
    status, fp, holds = _run(tmp_path, monkeypatch, header(S13B.replace("phi0.9 +0.1/0", "phi0.7 +0.1/0")), pins, "",
                             "", "XS8B-PHDSS", row)
    assert fp and fp.startswith("datasheet"), (status, fp, holds)     # (the S13B-EH wording, on a 0.7 mm hole)


# ---------------------------------------------------------------- second review 2026-12-08
def drilled(note, drill, table):
    """jst_eh with the read's drill {min, nom, max} and the pad table drilled at table."""
    spec = jst_eh(note)
    spec["drill"] = dict(zip(("min", "nom", "max"), drill))
    for a in spec["pad_table"]["arrays"]:
        a["drill"] = table
    spec["pad_table"]["default_pad"]["drill"] = table
    return spec


def test_review2_copper_printed_elsewhere_is_never_stood_in_for():
    for note in ("pad copper size printed on page 4; page 2 gives only the hole phi0.9 +0.1/0",
                 "pad copper size (pad_table w/h/d): not printed on page 2 - page 4 gives the recommended footprint; "
                 "left null",
                 "pad copper size not printed on page 2; recommended pcb layout on page 4",
                 "pad copper size not printed on page 2; given on page 4", "pad copper size not printed on page 2; only on page 4",
                 "pad diameter not printed; the recommended pcb layout on page 4 gives the pad size",
                 "pad copper size printed on page 4 only the hole on page 2",
                 "pad copper size not printed; recommended pcb layout given"):            # (main built this one)
        assert DR.rule_sized_copper(jst_eh(note)) == [], note
    note = "pad copper size not printed on page 2; page 2 gives only the hole phi0.9"
    assert DR.rule_sized_copper(jst_eh(note)) == [note]


def test_review2_the_notes_hole_is_the_hole_drilled():
    for note, drill, table in (("pad copper size not printed; only the hole 0.9 given", (0.9, 1.3, 1.4), 1.3),
                               ("pad copper size not printed; only the hole 0.9 given", (0.5, 0.9, 1.0), 0.5),
                               ("pad copper size not printed - page 2 gives only the hole phi0.9; page 3 gives only the "
                                "hole phi1.3", (0.9, 1.3, 1.3), 1.3),
                               ("pad copper size not printed - page 2 gives only the hole phi0.9; page 3 gives only the "
                                "hole phi1.3", (0.9, 1.3, 1.3), 0.9),
                               ("pad copper size not printed; only the hole 0.9 / hole 1.1 given", (0.9, 1.1, 1.2), 1.1)):
        assert DR.rule_sized_copper(drilled(note, drill, table)) == [], (note, drill, table)


def test_review2_tolerance_forms_that_say_more():
    for note, drill in (("pad copper size not printed; only the holes 0.9 \u00b10.05 / 1.3 are given", (0.85, 0.9, 0.95)),
                        ("pad copper size not printed; only the hole 0.9 +0.1/+0.05 given", (0.85, 0.9, 1.0))):
        assert DR.rule_sized_copper(drilled(note, drill, 0.9)) == [], note


def test_review2_a_second_size_said_missing_must_name_the_copper():
    for note in ("pad copper size not printed; diameter not printed", "pad copper size not printed (diameter not dimensioned)",
                 "pad copper size not printed; dia not given; only the holes are shown"):
        assert DR.rule_sized_copper(jst_eh(note)) == [], note
    note = "pad diameter not printed; annular ring not given"
    assert DR.rule_sized_copper(jst_eh(note)) == [note]


def test_review2_what_main_built_still_builds():
    for note in ("pad copper size - not printed", "pad (annular ring) diameter - not printed",
                 "pad diameter \u2014 not given on drawing"):
        assert DR.rule_sized_copper(jst_eh(note)) == [note], note
    assert DR.rule_sized_copper(drilled("pad copper size not printed", (0.9, 0.9, 1.0), 1.0)) == [
        "pad copper size not printed"]                                  # (drilled at the printed 0.9 +0.1/0's max)
    no_nom = drilled("pad copper size not printed", (0.9, None, 1.0), 0.95)
    no_nom["drill"] = {"min": 0.9, "max": 1.0}
    assert DR.rule_sized_copper(no_nom) == ["pad copper size not printed"]


def test_review2_a_marked_doubt_holds():
    for note in ("pad copper size not printed; only the hole 0.9? given", "pad copper size not printed (?)",
                 "pad copper size not printed; only the hole 0.9* given"):
        assert DR.rule_sized_copper(jst_eh(note)) == [], note


# ---------------------------------------------------------------- third review 2026-12-08: the note read as a whole
def test_review3_every_shape_the_reads_give_still_builds():
    for note in ("pad (annular ring) diameter not printed", "pad (copper) diameters: only hole sizes are given",
                 "pad (annular ring) diameter: the PC board layout prints only the hole diameter", S13B,
                 "pad copper size (only hole diameter given)", "pad (annular ring) diameter not given on drawing"):
        assert DR.rule_sized_copper(jst_eh(note)) == [note], note
        assert DR.unread_copper(jst_eh(note)) == [], note


def test_review3_copper_printed_elsewhere_holds_whatever_joins_the_clauses():
    for note in ("pad copper size given on the recommended footprint - not printed on page 2",        # (main held it)
                 "pad copper size given on the recommended footprint - not on the drawing",           # (main built it)
                 "pad copper size given on the recommended footprint not on the drawing",
                 "pad copper size printed on the recommended pcb layout -- not on the drawing",
                 "pad copper size given on the recommended footprint\nnot on the drawing",
                 "pad copper size: given on the recommended pcb layout / not on the drawing",
                 "pad copper size and shape (pad_table w/h/d): the recommended pcb layout gives the pad size - not "
                 "printed on page 2",
                 "through-hole pad copper size (pad_table w/h/d): not printed - page 2 gives only the hole phi0.9 "
                 "+0.1/0: pad size on the recommended footprint",
                 "pad size given on the recommended pcb layout only the hole on the drawing",
                 "pad copper size: not printed; recommended pcb layout: pad size",
                 "pad copper size given only on the drawing", "pad copper size not printed; recommended pcb layout given"):
        assert not DR.pad_copper_only(note, {"min": 0.9, "nom": 0.9, "max": 1.0}), note
        assert DR.rule_sized_copper(jst_eh(note)) == [], note


def test_review3_a_second_unknown_or_a_mark_holds():
    for note in ("pad copper size not printed on page 2: the pcb layout is not the recommended footprint",
                 "through-hole pad copper size and shape (pad_table w/h/d) the pcb layout is not the recommended "
                 "footprint",
                 "diameter not printed; pad copper size not printed",                 # (whose diameter, first?)
                 "pad copper size not printed & recommended footprint not given",
                 "pad copper size not printed; only the hole \u03c60.9\uff1f", "pad copper size not printed; only the "
                 "hole \u03c60.9 is given\u2020", "pad copper size not printed; only the hole \u03c60.9~",
                 "pad copper size not printed; only the hole \u03c6\uff10.\uff19",     # (full-width digits)
                 "pad copper size not printed; only the hole approx. 0.9", "pad copper size TBD; only the hole 0.9",
                 "pad copper size not printed; only the hole 0.9 (typ)", "pad copper size not printed; only the hole .035 in",
                 "pad copper size not printed (" + "pad size not printed; " * 20 + ")"):   # (too long: not judged)
        assert DR.rule_sized_copper(jst_eh(note)) == [], note


def test_review3_honest_wordings_build():
    for note in (S13B.replace("; left null", " - left null"), S13B.replace("gives", "shows"),
                 "pad copper size, not on the drawing", "pad (copper) size: not printed; pad (copper) diameter: not given",
                 "pad copper size (pad_table w/h/d): not printed; only the hole diameter \u03c60.9 +0.1/0 is given",
                 "pad copper size (pad_table w/h/d): not printed; only the hole \u22050.9",
                 "pad copper size (pad_table w/h/d): isn't printed - only the hole \u03c60.9 +0.1/\u22120",
                 "no pad size given; only the hole 0.9 mm", "Pad Copper Size: Not Printed."):
        assert DR.rule_sized_copper(jst_eh(note)) == [note], note
        assert DR.unread_copper(jst_eh(note)) == [], note


@lite
def test_review3_a_header_whose_note_says_the_copper_is_printed_elsewhere_is_not_built(tmp_path, monkeypatch):
    pins = [(str(i), str(i)) for i in range(1, 9)]
    row = {"src_description": "CONN HEADER R/A 8POS 2MM", "src_manufacturer": "Acme"}
    note = "pad copper size given on the recommended footprint - not printed on page 2"
    status, fp, holds = _run(tmp_path, monkeypatch, header(note), pins, "", "", "XS8B-PHDSS", row)
    assert status == "held" and not fp, (status, fp, holds)


# ---------------------------------------------------------------- fourth review 2026-12-08: a land the pages read print
def test_review4_a_land_the_pages_read_print_is_never_stood_in_for():
    for note in ("pad (annular ring) diameter not printed", "pad copper size not printed on the drawing", S13B):
        spec = jst_eh(note)
        assert DR.rule_sized_copper(spec) == [note], note
        res = {"spec": spec, "needs_review": [], "sidecar": {"land_pages": [4, 5]}}
        held = DR.hold_reasons(res)
        assert any("page 4, 5" in h and "connector rule" in h for h in held), (note, held)
        assert DR.hold_reasons(dict(res, sidecar={"land_pages": []})) == [], note    # (no land printed: built as before)
        assert DR.hold_reasons(dict(res, sidecar={})) == [], note
        assert DR.hold_reasons(res, False) == [], note                              # (the footprint comes from elsewhere)
    sized = jst_eh("pad (annular ring) diameter not printed")                       # not the rule: as before
    sized["pad_table"]["default_pad"]["d"] = 1.7
    for a in sized["pad_table"]["arrays"]:
        a["d"] = 1.7
    assert not any("connector rule" in h for h in DR.hold_reasons({"spec": sized, "needs_review": [],
                                                                    "sidecar": {"land_pages": [4]}}))


@lite
def test_review4_a_header_whose_pages_print_a_land_is_not_built_by_the_rule(tmp_path, monkeypatch):
    from ecadlib import librarian as L
    put, lands = L.Run.put_datasheet, []

    def with_land(self, st, res, job, *a, **k):                                     # as the reader's sidecar has it
        res["sidecar"]["land_pages"] = list(lands)
        return put(self, st, res, job, *a, **k)
    monkeypatch.setattr(L.Run, "put_datasheet", with_land)
    pins = [(str(i), str(i)) for i in range(1, 9)]
    row = {"src_description": "CONN HEADER R/A 8POS 2MM", "src_manufacturer": "Acme"}
    for pages, built in (([], True), ([4], False)):
        lands[:] = pages
        status, fp, holds = _run(tmp_path, monkeypatch, header("pad (annular ring) diameter not printed"), pins, "", "",
                                 "XS8B-PHDSS", row)
        assert bool(fp) == built and (built or status == "held"), (pages, status, fp, holds)
