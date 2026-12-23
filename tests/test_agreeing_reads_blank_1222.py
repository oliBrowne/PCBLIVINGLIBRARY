"""Two agreeing reads by your assistant where the read left a number blank that the pads built do not use (110 benchmark
2026-12-22: GBU4A, KBU4A, BD33FC0FP). A checked KiCad land is built in place of the read's pads, and the "agreed" path has
always allowed that; the path of two agreeing reads refused any blank. The release goes when the read's own pads are built
after all (crosscheck.built_from_read), and it is not given when no second read gave the size the land was picked by.
Plain functions: python3 -m tests.run_all test_agreeing_reads_blank_1222"""
import tempfile

from ecadlib import crosscheck as CC, librarian as L
from tests import test_crosscheck as TC
from tests.test_release_more_1221 import _soic, _soic_check


def _cc(first=None, second=None, note=(), standard=None, rules=None):
    """The cross-check of a SOIC-8 read whose second read is your assistant's. note: what the first read lists as
    unresolved; standard: what standard_possible says (None: asked as it is)."""
    a, b = first or _soic(), second or _soic_check()
    a["package"]["unresolved"] = list(note)
    old = CC._assistant, CC.standard_possible
    CC._assistant = lambda c: c.get("source") == "second read"
    if standard is not None:
        CC.standard_possible = lambda *x, **k: standard
    try:
        with tempfile.TemporaryDirectory() as d:
            return TC.read(d, TC.API(lambda k, m, body: a if k == "read" else b), package=None, rules=rules)["sidecar"]["cross_check"]
    finally:
        CC._assistant, CC.standard_possible = old


def _released(cc):
    return bool(L.read_confirmed({"cross_check": cc, "needs_review": []}, {}, ["footprint"]))


def test_a_blank_the_standard_land_does_not_use_is_released_on_two_agreeing_reads():
    assert _released(_cc())                                              # nothing blank: as before
    cc = _cc(note=["terminal_length"])
    assert cc["status"] == "self-checked" and cc.get("reads_open") == {"unresolved": ["terminal_length"]}, cc
    assert _released(cc), cc


def test_the_reads_own_pads_are_not_released_with_a_blank():
    cc = _cc(note=["terminal_length"])
    own = CC.built_from_read(cc)                                         # what the librarian asks when it builds them
    assert not own.get("agreeing_reads") and own["status"] == "self-checked" and not _released(own), own
    assert own.get("unresolved") == ["terminal_length"], own             # ... and the record says why
    assert "terminal_length" in CC.summary_line(own)
    assert _released(CC.built_from_read(_cc()))                          # nothing open: the two reads stand for them too
    assert not _released(_cc(note=["terminal_length"], standard=False))  # and with no standard land, never


def test_the_size_the_land_is_picked_by_must_have_been_read_twice():
    """A wrong body with the lead span blank picks another standard land, and a second read that gives no body agrees."""
    for k in ("body_width", "body_length", "pitch"):
        second = _soic_check()
        second["package"]["dims"] = [q for q in second["package"]["dims"] if q["name"] != k]     # (as sent: a list of sizes)
        assert len(second["package"]["dims"]) == len(_soic_check()["package"]["dims"]) - 1
        cc = _cc(second=second, note=["terminal_length"], standard=True)
        assert not cc.get("agreeing_reads") and not _released(cc), (k, cc)


def test_hold_and_a_disagreeing_read_still_hold():
    assert not _released(_cc(note=["terminal_length"], rules={"datasheet": {"agreeing_reads": "hold"}}))
    try:
        cc = _cc(second=_soic_check(body=(0.205, 0.209, 0.212)), note=["terminal_length"])
    except CC.Held as e:
        cc = e.record
    assert cc["status"] == "disagreed" and not _released(cc), cc


DOUBTS = ("not sure this drawing is of this part", "which of the two packages this part number has", "pitch: could be 0.65 or 1.27",
          "package: the sheet draws D (SOIC-8) and DGK (VSSOP-8) and does not say which this part number has", "body_length",
          "the drawing may be of the DW package", "body_width: the drawing gives 3.9 and 5.3 mm", "ep_length: not dimensioned",
          "pin_count: the outline has 8 leads but the table lists 10", "lead form: gull-wing or flat, the side view is missing",
          "terminal_length: 0.4 or 0.6", "lead_span", "terminal_width (the drawing may be another part's)", "pad_table: pin 1 not marked")


def test_a_doubt_is_no_blank_and_holds_whoever_agrees():
    """Review 2026-12-23: every one of these was released with a standard land, on two reads by your assistant and, before
    that branch too, on a second read by another model."""
    for note in DOUBTS:
        cc = _cc(note=[note])
        assert not cc.get("agreeing_reads") and not _released(cc), (note, cc)
        old = CC._assistant
        try:
            with tempfile.TemporaryDirectory() as d:               # the second read is another model's
                a = _soic()
                a["package"]["unresolved"] = [note]
                other = TC.read(d, TC.API(lambda k, m, body: a if k == "read" else _soic_check()), package=None)["sidecar"]["cross_check"]
        finally:
            CC._assistant = old
        assert other["status"] == "self-checked" and other["unresolved"] == [note] and not _released(other), (note, other)


def test_what_counts_as_a_blank():
    from ecadlib import ds_route as DR
    for u in ("terminal_length", "terminal_length (lead foot length L is not given in Table 9)", "drill (no hole size printed)",
              "package.terminal_width", "land_diameter: not printed", "pad_table (no recommended land pattern printed)", "drill (finished hole not given; only lead diameter 1.2-1.3 mm)"):
        assert DR.spare_blank(u), u
    assert DR.spare_blank("pitch", ("pitch",)) and not DR.spare_blank("pitch: 2.54 or 1.27", ("pitch",))
    for u in (*DOUBTS, "pins", "exposed_pad.length", "land pattern (outline is in a separate data sheet)", ""):
        assert not DR.spare_blank(u), u


def test_the_span_over_the_leads_is_never_left_open():
    """MSOP-8 and SOT505-2 differ in nothing but that span (4.9 and 4.0 mm): blank in the first read, another in the second
    or blank in both, the wider land was released (stress test 2026-12-23)."""
    first = _soic()
    first["package"]["lead_span"] = dict(first["package"]["lead_span"], min=None, nom=None, max=None)
    without = _soic_check()
    without["package"]["dims"] = [q for q in without["package"]["dims"] if q["name"] != "lead_span"]
    for note in (["lead_span"], []):
        for second in (_soic_check(), without):
            cc = _cc(first=dict(first, package=dict(first["package"])), second=second, note=note)
            assert not cc.get("agreeing_reads") and not _released(cc), (note, cc)


def test_a_second_read_that_gives_what_the_first_left_blank_must_fit_the_dip_land():
    """A plain DIP-8 whose first read leaves the pitch and the lead span blank: the second read's own values were not
    compared with anything, and leads bent to 10.16 mm were released on the 7.62 mm rows (stress test 2026-12-23)."""
    dim = lambda lo, nom, hi: {"min": lo, "nom": nom, "max": hi, "unit": "mm"}
    spec = {"name": "DIP-8", "package_type": "custom", "pin_count": 8, "body_width": dim(6.1, 6.35, 6.6), "body_length": dim(9.2, 9.81, 10.1)}
    first = CC.critical(spec)

    def fits(name="DIP-8", **k):
        c = dict(CC.compare(first, CC.critical(dict(spec, name=name, **k))), source="second read")
        assert c["status"] == "agreed", c
        return CC.second_fits([c], first, dip=True)
    right = {"pitch": 2.54, "lead_span": dim(7.62, 7.87, 8.25)}
    assert fits() and fits(**right) and fits(pitch=2.54)                 # silent, or what the land has
    for wrong in ({"pitch": 1.778}, {"lead_span": dim(9.9, 10.16, 10.4)}, {"lead_span": dim(9.2, 9.5, 9.8)},
                  {"lead_span": dim(7.62, 7.87, 10.9)}, {"name": "SMDIP-8 gull wing"}):
        assert not fits(**{**right, **wrong}), wrong
    bridge = lambda p: CC.second_fits([{"source": "second read", "status": "agreed", "only_second": {"pitch": [p, p, p]}}], {}, bridge=5.08)
    assert bridge(5.08) and not bridge(3.8)


def test_another_models_read_that_lacks_a_size_the_land_is_picked_by_holds_too():
    """Review 2026-12-23: with another model as the second reader the land was released although only one read gave its span."""
    old = CC._assistant
    CC._assistant = lambda c: False
    try:
        for lacks in (None, "lead_span", "pitch"):
            second = _soic_check()
            second["package"]["dims"] = [q for q in second["package"]["dims"] if q["name"] != lacks]
            with tempfile.TemporaryDirectory() as d:
                cc = TC.read(d, TC.API(lambda k, m, body: _soic() if k == "read" else second), package=None)["sidecar"]["cross_check"]
            assert _released(cc) == (lacks is None), (lacks, cc)
    finally:
        CC._assistant = old
