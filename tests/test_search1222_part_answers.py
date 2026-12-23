"""Right-looking but wrong part-search answers, through the real clients of each service (stress test 2026-12-22, round
two; the answers are in each service's own shape).

  S1  the LCSC number on a BOM line belongs to another part than its part number (a slipped row, a stale number). LCSC's
      answer names its own part number, and nobody compared it: its text gave the released part's value and description
      (SRR1260-220M, 22 uH, released as 10 uH from the SRN4018-100M's listing). EasyEDA's answer for the number said
      "MPN mismatch" in the notes only, and its text and datasheet link were taken all the same.
  S2  one maker lists one number in two cases: DigiKey's keyword route took no case, but Mouser, Nexar and JLCPCB took
      the first listing's, so the land depended on the order of the answer.
  S0  a decimal comma in a description was cut ('0,1UF' read as 1UF).
"""
import json

from tests.fixtures_lite import lite
from tests.sourcing_fixtures import Router, npart, spec

from ecadlib import bom_triage as BT
from ecadlib import providers as P
from ecadlib.kicad_index import KiCadIndex

OTHER = {"componentCode": "C5483903", "componentModelEn": "SRN4018-100M", "componentBrandEn": "Bourns",
         "componentSpecificationEn": "SMD,4x4mm", "describe": "FIXED IND 10UH 1.3A 180 MOHM SMD",
         "dataManualUrl": "https://www.lcsc.com/datasheet/SRN4018.pdf"}


def _row(provs, mpn, maker, **more):
    line = {"designator": "L1", "qty": "1", "mpn": mpn, "manufacturer": maker, "value": "", **more}
    return BT.triage([line], KiCadIndex([]), provs, provs[0].http)[0]


def _jlc(*items):
    return Router(lambda m, u, b: (200, {"code": 200, "data": {"componentPageInfo": {"total": len(items), "list": list(items)}}}))


def test_lcsc_text_of_another_part_number_is_not_this_parts():
    http = _jlc(OTHER)
    r = _row([P.JLCPCBSearch(http)], "SRR1260-220M", "Bourns", lcsc="C5483903")
    assert "10UH" not in r["src_description"], r["src_description"]
    assert "SRN4018-100M" in r["notes"], r["notes"]                   # and the person is told
    r = _row([P.JLCPCBSearch(http)], "SRN4018-100M", "Bourns", lcsc="C5483903")       # control: its own number
    assert "10UH" in r["src_description"], r


def test_lcsc_product_page_of_another_part_number_is_not_this_parts():
    http = Router(lambda m, u, b: (200, {"code": 200, "result": {
        "productCode": "C5483903", "productModel": "SRN4018-100M", "brandNameEn": "Bourns", "encapStandard": "SMD",
        "productIntroEn": "FIXED IND 10UH 1.3A", "pdfUrl": ""}}))
    r = _row([P.LCSCSearch(http)], "SRR1260-220M", "Bourns", lcsc="C5483903")
    assert "10UH" not in r["src_description"], r["src_description"]
    r = _row([P.LCSCSearch(http)], "SRN4018-100M", "Bourns", lcsc="C5483903")
    assert "10UH" in r["src_description"], r


def test_easyeda_text_of_another_part_number_is_not_this_parts():
    http = Router(lambda m, u, b: (200, {"success": True, "result": {
        "title": "SRN4018-100M", "description": "FIXED IND 10UH 1.3A 180 MOHM SMD",
        "dataStr": {"head": {"c_para": {"Manufacturer Part": "SRN4018-100M", "Manufacturer": "Bourns", "package": "IND-SMD"}},
                    "shape": ["P~x"]}, "packageDetail": {"title": "IND-SMD", "dataStr": {"shape": ["PAD~x"]}}}}))
    r = _row([P.EasyEDA(http)], "SRR1260-220M", "Bourns", lcsc="C5483903")
    assert "MPN mismatch" in r["notes"] and "10UH" not in r["src_description"], r


def _two(case, desc):
    return {"ManufacturerPartNumber": "NE555X", "Manufacturer": "HGSEMI", "Description": desc,
            "ProductAttributes": [{"AttributeName": "Package / Case", "AttributeValue": case}]}


@lite
def test_one_maker_with_two_cases_gives_no_case(monkeypatch):
    for k, v in dict(MOUSER_API_KEY="k" * 20, NEXAR_SUPPLY_TOKEN="tok").items():
        monkeypatch.setenv(k, v)
    cases = [("DIP-8", "Timer"), ("SOP-8", "Timer")]
    for order in (cases, cases[::-1]):
        mouser = P.Mouser(Router(lambda m, u, b, o=order: (200, {"Errors": [], "SearchResults": {
            "NumberOfResult": 2, "Parts": [_two(*c) for c in o]}})))
        nexar = P.Nexar(Router(lambda m, u, b, o=order: (200, {"data": {"supSearchMpn": {"hits": 2, "results": [
            {"part": npart("NE555X", "HGSEMI", [spec("Case/Package", c, "case_package")])} for c, _ in o]}}})))
        jlc = P.JLCPCBSearch(_jlc(*[{"componentCode": f"C70{i}", "componentModelEn": "NE555X", "componentBrandEn": "HGSEMI",
                                     "componentSpecificationEn": c, "describe": d} for i, (c, d) in enumerate(order)]))
        for p in (mouser, nexar, jlc):
            r = _row([p], "NE555X", "HGSEMI")
            assert r["src_package"] == "", (p.name, order[0][0], r["src_package"])


def test_a_decimal_comma_in_a_description_is_not_cut_at_the_comma():
    """'CAP CER 0,1UF' was read as 1UF, 'FIXED IND 2,2UH' as 2UH (altium_export.description_values splits at every
    comma), and released. Right: the value with its decimals, or no value."""
    from ecadlib.altium_export import description_value
    assert description_value("CAP CER 0.1UF 25V X7R 0603", "Capacitors") == "0.1UF"          # control
    assert description_value("CAP CER, 0603, 1UF, 25V", "Capacitors") == "1UF"               # a separator comma still works
    for text, cat, wrong in (("CAP CER 0,1UF 25V X7R 0603", "Capacitors", "1UF"), ("FIXED IND 2,2UH 1,3A", "Inductors", "2UH"),
                             ("RES SMD 4,7K OHM 1% 0603", "Resistors", "7K")):
        assert description_value(text, cat) != wrong, text
