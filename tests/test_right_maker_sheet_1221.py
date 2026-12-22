"""KiCad draws one symbol for a part several makers sell and links one maker's datasheet: 2N7002-7-F (Diodes) carried
onsemi's, BAV99LT1G (onsemi) Nexperia's, though the part search had given the right maker's link (35 of 998 parts,
2026-12-21). Run:  python -m tests.test_right_maker_sheet_1221"""
import tempfile

from ecadlib import librarian as L
from tests.test_maker_from_part_search import TD, _TiLinkHTTP, _answer, _hit, _par

OWN = "https://www.onsemi.com/pub/Collateral/TPS1234-D.PDF"


def _run(maker, sheet=""):
    hit = dict(_hit("C1", "TPS1234DSGR", maker), dataManualUrl=sheet)
    with tempfile.TemporaryDirectory() as d:
        items, _ = TD.TL.run(d, http=_TiLinkHTTP({"TPS1234DSGR": _answer(hit)}), sources=["kicad"], providers=["jlcpcb_search"],
                             bom=f"Designator,Quantity,MPN,Manufacturer\nU1,1,TPS1234DSGR,{maker}\n")
    it = next(iter(items.values()))
    return _par(it, "ComponentLink2URL"), (it.get("field_sources") or {}).get("ComponentLink2URL", "")


def test_the_part_searchs_link_replaces_another_makers():
    url, src = _run("onsemi", OWN)
    assert url == OWN and "KiCad" not in src, (url, src)


def test_the_symbols_link_stays_for_its_own_maker():
    url, src = _run("Texas Instruments", OWN)
    assert "ti.com" in url and src == "KiCad symbol Regulator_Test:TPS1234DSG", (url, src)


def test_with_no_other_link_it_says_whose_datasheet_it_is():
    url, src = _run("onsemi")
    assert "ti.com" in url and "a datasheet by Texas Instruments, not onsemi" in src, (url, src)


def test_the_mark_does_not_stay_in_the_saved_state():
    st = {"found": {"datasheet": ("https://www.ti.com/a.pdf", "KiCad symbol X: ..."), "datasheet_other_maker": True}}
    L.Run._finish_found(st, {"src_datasheet": OWN, "src_datasheet_from": "digikey"})
    assert st["found"] == {"datasheet": (OWN, "digikey part data")}, st


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            f()
    print("ok")
