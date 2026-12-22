"""A BOM writes the part number without its reel code (TPS26600PWP); the part searches list only the reel
(TPS26600PWPR). The listing was thrown away as "another number", so the line had no package, description or datasheet
from any search. It is the same part, but only when what is added is wholly that maker's packing code: a missing
package or grade letter (AD7606 -> AD7606BSTZ) is never taken. Run:  python -m tests.test_reel_code_1221"""
import json

from ecadlib import bom_triage as T, librarian as LB, part_lookup as S, providers as P
from ecadlib.httpcache import Response
from ecadlib.kicad_index import KiCadIndex
from ecadlib.packing import packing_code
from tests.test_digikey_shared_mpn import HTTP, _ask, _case, _prod
from tests.test_lcsc_search import Http, page, row

TI, ADI, DIODES = "Texas Instruments", "Analog Devices Inc.", "Diodes Incorporated"
HTSSOP = '16-TSSOP (0.173", 4.40mm Width) Exposed Pad'


def test_codes_that_only_say_how_it_is_packed():
    for mpn, listed, maker in (
            ("TPS26600PWP", "TPS26600PWPR", TI), ("TPS26600PWP", "TPS26600PWPT", "TI"), ("TPS628436YKA", "TPS628436YKAR", TI),
            ("SN74HC04D", "SN74HC04DR", TI), ("TMP117AIDRV", "TMP117AIDRVR", TI), ("LP38693MP-1.8", "LP38693MP-1.8/NOPB", TI),
            ("LTC4060EDHC", "LTC4060EDHC#TRPBF", ADI), ("MAX22201ATC", "MAX22201ATC+T", "Analog Devices Inc./Maxim Integrated"),
            ("DS18B20", "DS18B20+T&R", "Maxim Integrated"), ("AH1806-W", "AH1806-W-7", DIODES), ("BCV61", "BCV61,215", "Nexperia USA Inc."), ("MBRS340", "MBRS340T3G", "onsemi"),
            ("B120-E3", "B120-E3/61T", "Vishay General Semiconductor - Diodes Division"), ("BD33FC0FP", "BD33FC0FP-E2", "Rohm Semiconductor"),
            ("C8051F320-GQ", "C8051F320-GQR", "Silicon Labs"), ("S13B-EH", "S13B-EH(LF)(SN)", "JST Sales America Inc."),
            ("BSC026N08NS5", "BSC026N08NS5ATMA1", "Infineon Technologies"), ("STM32F103C8T6", "STM32F103C8T6TR", "STMicroelectronics")):
        assert packing_code(mpn, listed, maker) == listed[len(mpn):], (mpn, listed, maker)


def test_letters_that_can_be_a_package_grade_or_value_are_never_packing():
    for mpn, listed, maker in (
            ("AD7606", "AD7606BSTZ", ADI), ("LT8610", "LT8610EMSE#TRPBF", ADI), ("ADM3202A", "ADM3202AR", ADI),
            ("LM317A", "LM317AT", TI), ("LM1117D", "LM1117DT", TI), ("LM358", "LM358R", TI), ("LM358", "LM358DR", TI),
            ("ENS210", "ENS210-LQFM", "ScioSense"), ("UCC25800", "UCC25800AQDGNRQ1", TI), ("BCV61", "BCV61B,215", "Nexperia"),
            ("BAT54", "BAT54T1G", "onsemi"), ("ST3232C", "ST3232CTR", "STMicroelectronics"), ("ST232B", "ST232BTR", "ST"),
            ("SN65LVDT388ADB", "SN65LVDT388ADBT", TI), ("TMS320F28035PN", "TMS320F28035PNT", TI),
            ("TMS320F28035PAG", "TMS320F28035PAGT", TI), ("TM4C123GH6PM", "TM4C123GH6PMT", TI),
            ("MMBT3904", "MMBT3904LT1G", "onsemi"), ("MMBT3904", "MMBT3904TT1G", "onsemi"), ("B120", "B120B-13-F", DIODES),
            ("HCPL-314J", "HCPL-314J-500E", "Broadcom"), ("NC3FAAV1-0", "NC3FAAV1", "Neutrik"),
            ("TPS26600PWP", "TPS26600PWPR", "Some Clone Co"), ("TPS26600PWP", "TPS26600PWPR", ""), ("LM35", "LM35/NOPB", TI),
            ("BSC026N08NS5", "BSC026N08NS5-VB", "VBsemi"), ("TPS26600PWP", "TPS26600PWP", TI), ("", "R", TI)):
        assert packing_code(mpn, listed, maker) == "", (mpn, listed, maker)


def test_digikey_answers_for_the_boms_number_and_says_what_it_lists():
    reels = [_prod("TPS26600PWPR", TI, HTSSOP), _prod("TPS26600PWPT", TI, HTSSOP), _prod("TPS26600RHFR", TI, "24-VFQFN")]
    for maker in ("TI", ""):
        r = _ask(HTTP(reels), "TPS26600PWP", maker)
        assert r.found and r.mpn == "TPS26600PWP" and r.listed_as == "TPS26600PWPR" and "TSSOP" in _case(r), (maker, r)


def test_a_doubt_keeps_the_near_number_a_note():
    for exact, mpn, maker in (
            ([_prod("TPS26600PWPR", TI, HTSSOP), _prod("TPS26600PWPT", TI, "16-SOIC")], "TPS26600PWP", "TI"),    # two cases
            ([_prod("TPS26600PWPR", TI, HTSSOP)], "TPS26600PWP", "onsemi"),                                      # another maker
            ([_prod("MBRS340T3G", "onsemi", "SMC"), _prod("MBRS340TR", "Vishay", "SMB")], "MBRS340", ""),        # whose?
            ([_prod("BAT54T1G", "onsemi", "SOD-123"), _prod("BAT54LT1G", "onsemi", "SOT-23")], "BAT54", "onsemi"),
            ([_prod("ST3232CTR", "STMicroelectronics", "16-TSSOP"), _prod("ST3232CDR", "STMicroelectronics", "16-SOIC")], "ST3232C", ""),
            ([_prod("MBRS340T3G", "onsemi", "SMC"), _prod("MBRS340PT3G", "onsemi", "SMB")], "MBRS340", "onsemi"),    # a sibling
            ([_prod("TPS26600PWPR", TI, ""), _prod("TPS26600PWPT", TI, "")], "TPS26600PWP", "TI"),               # no package
            ([_prod("AD7606BSTZ", ADI, "64-LQFP")], "AD7606", "Analog Devices")):
        r = _ask(HTTP(exact), mpn, maker)
        assert not r.found and "check the BOM's part number" in r.note, (mpn, maker, r)


def test_mouser_and_nexar():
    item = {"ManufacturerPartNumber": "TPS26600PWPR", "Manufacturer": "Texas Instruments", "Description": "eFuse TSSOP-16"}
    m = S.MouserSourcing(None)
    m._post = lambda url, body: Response(200, json.dumps({"Errors": [], "SearchResults": {"Parts": [item]}}))
    r = m.part({"mpn": "TPS26600PWP", "manufacturer": "TI"})
    assert r.found and r.mpn == "TPS26600PWP" and r.listed_as == "TPS26600PWPR" and r.makers == [], r
    item["Description"] = "eFuse"                                            # no package named: only a near number
    assert not m.part({"mpn": "TPS26600PWP", "manufacturer": "TI"}).found
    data = {"supSearchMpn": {"results": [{"part": {"mpn": "TPS26600PWPR", "manufacturer": {"name": TI}, "specs": [
        {"attribute": {"name": "Case/Package", "shortname": "case_package"}, "displayValue": "HTSSOP"}]}}]}}
    r = S.parse_nexar_part(data, {"mpn": "TPS26600PWP", "manufacturer": ""}, S.PartInfo("nexar", mpn="TPS26600PWP"))
    assert r.found and r.mpn == "TPS26600PWP" and r.listed_as == "TPS26600PWPR", r


def test_lcsc_search_reads_the_makers_page_before_it_takes_a_reel():
    http = Http({"TPS26600PWP": [row(485870, "TPS26600PWPR", "HTSSOP-16-EP")]}, {"C485870": page("C485870", "TPS26600PWPR", "TI(德州仪器)", "HTSSOP-16-EP")})
    r = P.LCSCSearch(http).lookup({"mpn": "TPS26600PWP"})
    assert r.found and r.lcsc == "C485870" and r.package == "HTSSOP-16-EP" and r.extra["listed_as"] == "TPS26600PWPR", r
    http = Http({"TPS26600PWP": [row(485870, "TPS26600PWPR", "HTSSOP-16-EP")]}, {"C485870": page("C485870", "TPS26600PWPR", "Clone Co")})
    assert not P.LCSCSearch(http).lookup({"mpn": "TPS26600PWP"}).found
    http = Http({"MBRS340": [row(1, "MBRS340T3G", "SMC"), row(2, "MBRS340PT3G", "SMB")]}, {"C1": page("C1", "MBRS340T3G", "onsemi", "SMC")})
    assert not P.LCSCSearch(http).lookup({"mpn": "MBRS340", "manufacturer": "onsemi"}).found                  # a sibling
    http = Http({"TPS26600PWP": [row(485870, "TPS26600PWPR", "HTSSOP-16-EP")]}, refuse=("wmsc",))     # maker not known
    assert not P.LCSCSearch(http).lookup({"mpn": "TPS26600PWP"}).found


def test_the_line_carries_the_facts_and_says_where_they_came_from():
    http = Http({"TPS26600PWP": [row(485870, "TPS26600PWPR", "HTSSOP-16-EP")]}, {"C485870": page("C485870", "TPS26600PWPR", "TI", "HTSSOP-16-EP")})
    line = {"mpn": "TPS26600PWP", "designator": "U1", "manufacturer": "Texas Instruments"}
    r = T.triage([line], KiCadIndex([]), [P.LCSCSearch(http)], http)[0]
    assert r["mpn"] == "TPS26600PWP" and "C485870" in r["lcsc"] and r["src_datasheet"] and r["src_package"], r
    assert "lcsc_search lists TPS26600PWP as TPS26600PWPR" in r["notes"] and "MPN mismatch" not in r["notes"], r["notes"]


class _Says(P.Provider):
    """A part search that answers with one listing."""
    def __init__(self, name, **kw):
        self.name, self.kw = name, kw

    def lookup(self, line):
        return P.SourceResult(self.name, found=True, mpn=line["mpn"], **{**self.kw, "extra": dict(self.kw.get("extra") or {})})


def test_a_reel_beside_another_makers_exact_number_names_no_package():
    reel = _Says("digikey", manufacturer="Diodes Incorporated", package="DO-214AC, SMA", extra={"listed_as": "B360A-13-F"})
    exact = _Says("mouser", manufacturer="Taiwan Semiconductor", extra={"makers": ["Taiwan Semiconductor"]})
    same = _Says("mouser", manufacturer="Diodes Inc.", extra={"makers": ["Diodes Inc."]})
    for provs in ([reel, exact], [exact, reel]):
        r = T.triage([{"mpn": "B360A", "designator": "D1"}], KiCadIndex([]), provs, Http())[0]
        assert r["src_several"] == "yes" and not r["src_manufacturer"] and "no package is taken from either" in r["notes"], r
    r = T.triage([{"mpn": "B360A", "designator": "D1"}], KiCadIndex([]), [reel, same], Http())[0]
    assert not r["src_several"] and r["src_package"] and r["src_manufacturer"], r
    r = T.triage([{"mpn": "B360A", "designator": "D1", "manufacturer": "Diodes"}], KiCadIndex([]), [reel, exact], Http())[0]
    assert not r["src_several"] and "SMA" in r["src_package"], r


def test_the_reels_easyeda_part_is_not_called_a_wrong_lcsc_number():
    class Easy(P.Provider):
        name = "easyeda"
        def lookup(self, line):
            return P.SourceResult("easyeda", found=True, mpn="TPS26600PWPR", manufacturer="TI", lcsc="C485870", has_symbol=True,
                                  has_footprint=True)
    r = T.triage([{"mpn": "TPS26600PWP", "designator": "U1", "lcsc": "C485870"}], KiCadIndex([]), [Easy(None)], Http())[0]
    assert r["src_mpn"] == "TPS26600PWP" and "MPN mismatch" not in r["notes"], r


def test_the_librarian_takes_the_reels_easyeda_answer():
    comp = {"success": True, "result": {"title": "TPS26600PWPR", "dataStr": {"head": {"c_para": {
        "Manufacturer Part": "TPS26600PWPR", "Manufacturer": "TI"}}, "shape": []}}}
    lib = LB.Run.__new__(LB.Run)
    for want, review in (("TPS26600PWP", []), ("TPS26600RHF", ["LCSC C485870 is TPS26600PWPR, not TPS26600RHF: fix the BOM's LCSC number"])):
        lib.http = type("H", (), {"get": lambda self, url, **kw: Response(200, json.dumps(comp))})()
        st = {"found": {}, "review": [], "tried": []}
        try:
            lib.easyeda_facts(st, {"lcsc": "C485870"}, {}, want)
        except (KeyError, AttributeError) as e:            # what comes after the identity check is not under test
            assert want == "TPS26600PWP", e
        assert st["review"] == review, st


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            f()
    print("ok")
