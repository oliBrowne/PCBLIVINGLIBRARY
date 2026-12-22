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
