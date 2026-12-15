"""Pads waived for KiCad's bridge land are not released on two agreeing reads by your assistant when the read's own
pads are built after all (review 2026-12-15).

A read that placed its pads one by one (pads_read) needs a check of the pads. For an in-line bridge whose case gets
KiCad's land (bridge_possible) that check is waived, because the read's guessed table is not built, and the record
says so (pads_waived). When the librarian builds the read's own pads after all (no bridge land: the symbol came from
another source), built_from_read turns the agreement into "self-checked" and the part waits for a person. #397's
release on your assistant's two agreeing reads did not carry that waiver: the read's own pads, which no read
compared, were released. With KiCad's land built in their place they are still released, flagged.
python3 -m tests.run_all test_agreeing_reads_waived_pads_1215"""
from ecadlib import crosscheck as CC, librarian as L
from tests.fixtures_lite import lite
from tests.test_crosscheck_pads_read_1120 import AGREED, SIT     # a read's own pad table; the body etc. agreed


class Reader:
    cfg = {"cross_check": "auto"}
    out = "/nonexistent"


def _run(monkeypatch, via):
    second = {"source": "second read", "against": "a second read", "status": "agreed", "compared": list(AGREED),
              "agreed": list(AGREED), "disagreed": [], "not_compared": []}       # the pads themselves not compared
    if via:
        second["via"] = via
    monkeypatch.setattr(CC, "second_read", lambda *a, **k: dict(second))
    monkeypatch.setattr(CC, "standard_matches", lambda *a, **k: [])
    monkeypatch.setattr(CC, "held_anyway", lambda *a, **k: None)
    monkeypatch.setattr(CC, "land_printed", lambda job, res: None)
    monkeypatch.setattr(CC, "_settle_turn", lambda checks: None)
    monkeypatch.setattr(CC, "bridge_possible", lambda *a, **k: True)
    return CC.run(Reader(), {"part": "X", "data": None}, {"spec": SIT, "symbol": {"pins": []}}, "m")


def released(cc):
    return L.read_confirmed({"cross_check": cc, "needs_review": []}, {}, ["footprint"])


@lite
def test_the_reads_own_pads_built_after_all_wait_for_a_person(monkeypatch):
    cc = _run(monkeypatch, "assistant")
    assert cc.get("agreeing_reads") and cc.get("pads_waived") == "bridge", cc
    built = CC.built_from_read(cc)                  # what librarian.put_datasheet does before building them
    assert not built.get("agreeing_reads"), built
    assert released(built) is None


@lite
def test_as_with_an_independent_second_read(monkeypatch):
    cc = _run(monkeypatch, None)
    assert cc["status"] == "agreed" and cc.get("pads_waived") == "bridge", cc
    assert released(CC.built_from_read(cc)) is None


@lite
def test_kicads_bridge_land_in_their_place_is_still_released_flagged(monkeypatch):
    why = released(_run(monkeypatch, "assistant"))  # (no built_from_read: the read's pads are not built)
    assert why and L.AGREEING in why, why


def test_a_release_with_nothing_waived_is_unchanged():
    rec = {"status": "self-checked", "agreeing_reads": CC.AGREEING_READS, "checks": []}
    assert CC.built_from_read(rec) is rec


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
