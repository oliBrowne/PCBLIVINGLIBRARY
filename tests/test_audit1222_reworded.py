"""A released part whose line is only reworded ('TI' -> 'Texas Instruments', 'op amp' -> 'op-amp') on a run that cannot reach
KiCad's library (--offline, no network): the run built nothing, which says nothing of the line, and the part lost its symbol
and footprint, held as 'the old line's part' (review 5, 2026-12-22). Words that contradict the released part still hold it."""
from unittest import mock

from ecadlib import librarian as L, stdparts as SP
from tests import test_librarian as TL
from tests.fixtures_lite import lite

LAND = "SOIC-8_3.9x4.9mm_P1.27mm"


def _bom(maker="TI", desc="Dual op amp"):
    return ("Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,Description\n"
            f"U1,1,ACM7007,,{maker},ACM7007,{desc}\n")


@lite
def test_a_reworded_line_keeps_the_released_part_while_the_library_is_out_of_reach(tmp_path):
    sym = TL.ksym("ACM7007", [str(n) for n in range(1, 9)], "U", f"Package_SO:{LAND}", "~", "Dual op amp")
    with mock.patch.dict(TL.FOOTS, {f"Package_SO:{LAND}": SP.build(LAND)[0]}):
        http = TL.FakeHTTP({}, {"Amplifier_Operational:ACM7007": sym})
    first = next(iter(TL.run(tmp_path, http=http, sources=["kicad", "standard"], bom=_bom())[0].values()))
    assert first["status"] == "ready", first["hold_reasons"]

    def offline(**k):
        (tmp_path / "bom.csv").write_text(_bom(**k), encoding="utf-8")
        it, = L.run(tmp_path / "bom.csv", [], tmp_path / "out", cache=tmp_path / "empty", offline=True, sources=["kicad", "standard"],
                    log=lambda *a, **k: None)
        return it
    for words in ({"maker": "Texas Instruments"}, {"desc": "Dual op-amp"}, {}):
        it = offline(**words)
        assert (it["status"], it["source"]) == ("ready", first["source"]), (words, it["hold_reasons"])
    for words in ({"desc": "Dual op amp SOT-23-5"}, {"desc": "Dual op amp TSSOP-8"}):
        it = offline(**words)
        assert it["status"] == "held" and any("the BOM line changed" in h for h in it["hold_reasons"]), (words, it["hold_reasons"])
