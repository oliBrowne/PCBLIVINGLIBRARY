"""put_datasheet for a part the librarian found without a datasheet (MCP test 2026-12-16): MMPC0402-1R0MT, a 0402
chip inductor built from a KiCad land by the BOM's "0402", was told "it reads MMPC0402-1R0MT from this PDF and lists
the read it needs", but no read is asked for such a part, so none ever appeared. Now it is said that no read comes,
what holds the part, and that comparing and releasing is the user's.
    python3 -m tests.run_all test_put_no_read_1216"""
import json

from ecadlib.app import Workspace
from tests import test_datasheet_batch as TB
from tests.fixtures_lite import lite

BOM = ("Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,Description\n"
       "L1,1,MMPC0402-1R0MT,,MetalLions,MMPC0402-1R0MT,Inductor 1uH 0402 chip\n"
       "K1,1,RM51-3021,,Relpol,RM51-3021,Relay\n")
HOLD = ("verify: package: only this BOM says which package MMPC0402-1R0MT has (its description 'Inductor 1uH 0402 "
        "chip'; land built: kicad:Inductor_SMD:L_0402_1005Metric) and no part search has confirmed it")


def _plan(ws, bom):
    out = ws._librarian_dir(ws._bom_path(bom))
    out.mkdir(parents=True, exist_ok=True)
    par = lambda m: [{"name": "Manufacturer Part Number", "value": m}]
    (out / "plan.json").write_text(json.dumps([
        {"name": "IND-0402-MMPC0402-1R0MT", "parameters": par("MMPC0402-1R0MT"), "status": "held",
         "source": {"footprint": "kicad:Inductor_SMD:L_0402_1005Metric"}, "hold_reasons": [HOLD],
         "librarian": {"tried": ["kicad: symbol Device:L (generic passive symbol)",
                                 "kicad: footprint Inductor_SMD:L_0402_1005Metric (by package 0402)"]}},
        {"name": "RM51-3021", "parameters": par("RM51-3021"), "status": "held", "source": {},
         "hold_reasons": ["files: no footprint model (.PcbLib)"],
         "librarian": {"tried": ["kicad: no footprint for 'RM51-3021'",
                                 "datasheet: no datasheet URL known"]}}]), encoding="utf-8")


@lite
def test_a_part_found_without_a_datasheet_is_told_no_read_comes(tmp_path):
    ws = Workspace(tmp_path, [], providers=["digikey"], offline=True)
    bom = str(ws.save_upload("bom.csv", BOM.encode()))
    _plan(ws, bom)
    got = ws.put_datasheet(bom, part="MMPC0402-1R0MT",
                           content=TB.pdf_with(["MMPC0402-1R0MT chip inductor", "Dimensions 1.0 x 0.5 mm"]))
    assert got["saved"] == "pdfs/MMPC0402-1R0MT.pdf" and got["reads"] == [] and got["read"] is False, got
    assert "no read is asked" in got["next"] and "L_0402_1005Metric" in got["next"], got["next"]
    assert "It is held: Only the BOM says which package MMPC0402-1R0MT has" in got["next"] and "verify:" not in got["next"], got
    assert "lists the read it needs" not in got["next"], got

    other = ws.put_datasheet(bom, part="RM51-3021", content=TB.pdf_with(["RM51-3021 relay", "Dimensions"]))
    assert "read" not in other and "lists the read it needs" in other["next"], other   # a read does come for this one


if __name__ == "__main__":
    test_a_part_found_without_a_datasheet_is_told_no_read_comes()
    print("ok")
