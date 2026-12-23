"""When the look at the maker's pad drawing is asked for, and what the price says of it (code audit 2026-12-22).
Plain functions: python3 -m tests.run_all test_land_looks_1222"""
import json

from ecadlib import ai_cost as AC, datasheet as D, kicad_land_check as KL, librarian as L, pin_text as PT
from tests import test_datasheet_batch as TB, test_librarian as TL, test_review1206_release as RR
from tests.fixtures_lite import lite

NOTHING = {"status": "none", "why": ["the pages show neither the maker's land nor the package's leads"]}


@lite
def test_a_read_approved_in_the_app_or_sent_as_a_batch_needs_the_drawing_too(tmp_path, monkeypatch):
    """fill_plan builds what a person approved the cost of; until this test it released pads no drawing was asked about."""
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "agreed", "pins": 5, "page": 3, "where": "pin table"})
    monkeypatch.setattr(L.Run, "src_datasheet", RR._now)
    monkeypatch.setattr(KL, "from_read", lambda st: bool(st.get("symbol")) and not st.get("verify"))     # (as if the pads were the read's)
    monkeypatch.setattr(L.Run, "maker_drawings", lambda self, *a: dict(NOTHING))
    for check, want in (("auto", "held"), ("off", "ready")):
        d = tmp_path / check
        d.mkdir()
        RR._lib(d, RR.LDO, sources=("standard",))
        it = D.fill_plan(d / "out" / "plan.json", RR._Reader(), rules={"datasheet": {"pad_drawing_check": check}}, log=RR.QUIET)[0]
        assert it["status"] == want, (check, it["status"], it.get("hold_reasons"))
        assert (it["librarian"].get("land_check") or {}).get("result") == (KL.HELD if want == "held" else None)


CHIPS = "Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,LCSC Part Number,Description,Datasheet\n" \
        "U1,1,ACM100,SOIC-8_3.9x4.9mm_P1.27mm,ACME,ACM100,,Op amp SOIC-8,\n" \
        "U3,1,DSPART1,,ACME,DSPART1,,Datasheet-only part,https://example.com/ds.pdf\n"


def _run(d, monkeypatch, look):
    """A KiCad chip first in the list, then a part to read. look(st): what the look at the chip's drawing gives."""
    order, read = [], L.Run.src_datasheet
    monkeypatch.setattr(L.Run, "src_datasheet", lambda self, st, *a: (order.append("read"), read(self, st, *a))[1])
    monkeypatch.setattr(KL, "applies", lambda st: str((st.get("footprint") or {}).get("source") or "").startswith("kicad:"))

    def drawings(self, st, *a):
        order.append("look")
        return look(st)
    monkeypatch.setattr(L.Run, "maker_drawings", drawings)
    http = TB.PdfHTTP({"https://example.com/ds.pdf": TB.PDF}, syms={
        "Lib:ACM100": TL.ksym("ACM100", [str(k) for k in range(1, 9)], "U", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")})
    items, _ = TL.run(d, http=http, bom=CHIPS, sources=["kicad", "standard", "datasheet"])
    return items, order


@lite
def test_kicads_footprints_are_looked_up_after_every_read(tmp_path, monkeypatch):
    items, order = _run(tmp_path, monkeypatch, lambda st: dict(NOTHING))
    assert order == ["read", "look"], order
    assert items["ACM100"]["librarian"]["land_check"]["result"] == KL.NOTED, items["ACM100"]["librarian"]


@lite
def test_a_run_stopped_before_the_look_does_not_count_the_part_as_done(tmp_path, monkeypatch):
    def stop(st):
        raise KeyboardInterrupt
    try:
        _run(tmp_path, monkeypatch, stop)
        raise AssertionError("not stopped")
    except KeyboardInterrupt:
        pass
    state = json.loads((tmp_path / "out" / "librarian_state.json").read_text(encoding="utf-8"))
    assert "DSPART1" in state and "ACM100" not in state, list(state)


def test_the_price_counts_the_look():
    est = {"rows": [{"part": "A", "model": "claude-opus-5-5", "input_tokens": 30000}], "usd": .3, "usd_max": .9}
    q = lambda **k: AC.quote(est, {"datasheet": k})
    both, no_look, neither = q(), q(pad_drawing_check="off"), q(pad_drawing_check="off", cross_check="off")
    assert neither["usd"] == .3 and neither["usd_max"] == .9
    assert .03 < both["usd"] - no_look["usd"] < .3 and .2 < both["usd_max"] - no_look["usd_max"] < 2
    assert "a look at the pad drawing" in both["text"] and "drawing" not in no_look["text"]
    est["rows"][0]["model"] = "claude-unpriced-9"
    assert q(cross_check="off")["usd"] is None


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_land_looks_1222"]))
