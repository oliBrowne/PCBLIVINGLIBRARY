"""Audit 2026-12-21, the checks that compare the land built with the BOM line and the part search: they run whatever the
land came from (SEC-21: a person's own library, a land saved in the workspace; REL-2: a datasheet read, a package spec),
a case text that was refused is never an empty one (P15), KiCad's one SMA land for a whole diode series confirms nothing
(P3), and a package only EasyEDA's own label chose keeps EasyEDA's hold (REL-8).
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_package_checks"""
from pathlib import Path

from ecadlib import librarian as L
from tests.fixtures_lite import lite

HDR = "Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,Description,Datasheet\n"


def _item(mpn, maker, folder, description=""):
    return {"name": "P", "folder": f"Components/{folder}", "description": description,
            "parameters": [{"name": "Manufacturer Part Number", "value": mpn}, {"name": "Manufacturer", "value": maker}]}


def _notes(source, folder, kind, mpn, maker="", row=None, read=None, **ln):
    """The clash holds of one BOM line built on a land of `source`."""
    st = {"footprint": dict({"source": source}, **({"read": read} if read else {})), "symbol": {"source": "kicad:Device:X"},
          "kind": kind, "verify": [], "tried": []}
    return L.line_clashes(st, _item(mpn, maker, folder, ln.get("description", "")), dict(ln, manufacturer=maker, mpn=mpn),
                          dict({"status": "found"}, **(row or {})), kind)


# ------------------------------------------------------------------ SEC-21: a land from the person's own files

# (land name, folder, kind, part number, maker, the BOM line's words): every one is held when KiCad's library built it
OWN_WRONG = [
    ("L_0603_1608Metric", "Inductors", "L", "LBR2012T100K", "Taiyo Yuden", dict(footprint="L0603", value="10UH",
     description="10 uH Unshielded Wirewound Inductor 150 mA 360mOhm 0805 (2012 Metric)"), "0603"),
    ("C_0402_1005Metric", "Resistors", "R", "", "", dict(footprint="C0402", value="1k", description="RES 1k 0402"),
     "another kind's land"),
    ("L_Taiyo-Yuden_NR-60xx_HandSoldering", "Inductors", "L", "MSS7341-502NLD", "Coilcraft",
     dict(footprint="L_Taiyo-Yuden_NR-60xx_HandSoldering", value="5uH", description="Fixed inductor"), "NR"),
    ("SOIC-8_3.9x4.9mm_P1.27mm", "ICs", None, "LM358PWR", "Texas Instruments",
     dict(footprint="SOIC-8", value="LM358PWR", description="IC OPAMP GP 2 CIRCUIT 8TSSOP"), "TSSOP"),
]


def test_a_land_from_the_persons_own_files_is_compared_like_kicads():
    for land, folder, kind, mpn, maker, ln, want in OWN_WRONG:
        for src in (f"kicad:Lib:{land}", f"standard:Lib:{land}", f"local:mylib:{land}", f"local:saved:{land}", f"spec:{land}"):
            said = _notes(src, folder, kind, mpn, maker, **ln)
            assert any(v.startswith("footprint: ") and want in v for v in said), (src, said)


def test_names_people_give_their_own_lands_are_read():
    r = dict(value="10k", description="RES SMD 10K OHM 1% 1/8W 0805")
    for land in ("R0603", "RES_0603", "RESC1608X55N"):
        assert any("0603" in v and "0805" in v for v in _notes(f"local:mylib:{land}", "Resistors", "R", "", **r)), land
    for land in ("R0805", "RES_0805", "RESC2012X60N", "R_0805"):
        assert _notes(f"local:mylib:{land}", "Resistors", "R", "", **r) == [], land
    k = dict(value="1k", description="RES 1k 0402")
    for land in ("C0402", "CAP_0402", "CAPC1005X55N", "L0402"):
        assert any("another kind's land" in v for v in _notes(f"local:mylib:{land}", "Resistors", "R", "", **k)), land
    for land in ("R0402", "RES_0402", "RESC1005X40N", "0402", "CHIP0402"):
        assert _notes(f"local:mylib:{land}", "Resistors", "R", "", **k) == [], land
    ic = dict(value="TLV70033", description="IC REG LINEAR 3.3V 200MA SOT23-5")
    for land in ("SOT23-5", "SOT-23-5", "SOT25"):
        assert _notes(f"local:mylib:{land}", "ICs", None, "TLV70033DBVR", "TI", **ic) == [], land
    for land in ("SC70-5", "SOT353"):
        assert any("SOT-23-5" in v for v in _notes(f"local:mylib:{land}", "ICs", None, "TLV70033DBVR", "TI", **ic)), land
    so = dict(value="LM358", description="IC OPAMP GP 2 CIRCUIT 8SOIC")
    assert _notes("local:mylib:SOIC8", "ICs", None, "LM358DR", "Texas Instruments", **so) == []
    assert any("SO outline" in v for v in _notes("local:mylib:TSSOP8", "ICs", None, "LM358DR", "Texas Instruments", **so))


def test_a_crystal_or_connector_land_kept_in_ones_own_library_is_compared_too():
    x = dict(value="16MHz", description="CRYSTAL 16MHZ 8PF SMD 2.0x1.6mm")
    for src in ("kicad:Crystal:", "local:saved:"):
        assert any("which size the crystal is" in v for v in _notes(
            src + "Crystal_SMD_3225-4Pin_3.2x2.5mm", "Crystals", None, "X", "", **x)), src
        assert _notes(src + "Crystal_SMD_2016-4Pin_2.0x1.6mm", "Crystals", None, "X", "", **x) == [], src
    c = dict(value="", description="CONN HEADER VERT 6POS 2.54MM")
    for src in ("kicad:Connector_PinHeader_2.54mm:", "local:saved:"):
        assert any("4 positions" in v for v in _notes(
            src + "PinHeader_1x04_P2.54mm_Vertical", "Connectors", None, "X", "", **c)), src
        assert _notes(src + "PinHeader_1x06_P2.54mm_Vertical", "Connectors", None, "X", "", **c) == [], src
    # a spring terminal has more than one pin to a pole: its rows x cols are no position count, wherever it is kept
    t = dict(value="", description="TERM BLOCK 2POS 2.54MM")
    for src in ("kicad:TerminalBlock_WAGO:", "local:saved:"):
        assert _notes(src + "TerminalBlock_WAGO_233-502_2x02_P2.54mm", "Connectors", None, "X", "", **t) == [], src


def test_right_lands_of_ones_own_and_names_that_say_nothing_stay_silent():
    for src, folder, kind, mpn, maker, ln in (
            ("local:mylib:C_0402_1005Metric", "Capacitors", "C", "GRM155R71C104KA88D", "Murata",
             dict(footprint="C0402", value="100nF", description="CAP CER 0.1UF 16V X7R 0402")),
            ("local:mylib:SOIC-8_3.9x4.9mm_P1.27mm", "ICs", None, "LM358DR", "Texas Instruments",
             dict(footprint="SOIC-8", value="LM358DR", description="IC OPAMP GP 2 CIRCUIT 8SOIC")),
            ("local:mylib:D_SMA", "Diodes", "D", "SS14", "onsemi", dict(footprint="SMA", value="SS14", description="DIODE SCHOTTKY 40V 1A SMA")),
            ("local:mylib:MY_PART_7", "ICs", None, "LM358DR", "Texas Instruments",
             dict(footprint="MY_PART_7", value="LM358DR", description="IC OPAMP GP 2 CIRCUIT 8SOIC")),
            ("easyeda:C1206", "Capacitors", "C", "GRM155R71C104KA88D", "Murata",         # an LCSC number, no size
             dict(footprint="C0402", value="100nF", description="CAP CER 0.1UF 16V X7R 0402")),
            ("store:0123456789abcdef0123456789abcdef@r1", "Capacitors", "C", "GRM155R71C104KA88D", "Murata",
             dict(footprint="C0402", value="100nF", description="CAP CER 0.1UF 16V X7R 0402"))):
        assert _notes(src, folder, kind, mpn, maker, **ln) == [], src


def _own_library(folder, *lands):
    """A KiCad library folder of one's own ({name: KiCad land it is a copy of})."""
    from ecadlib import stdparts as SP
    (Path(folder) / "saved.pretty").mkdir(parents=True, exist_ok=True)
    for n in lands:
        (Path(folder) / "saved.pretty" / f"{n}.kicad_mod").write_text(SP.build(n)[0], encoding="utf-8")
    return Path(folder)


@lite
def test_a_saved_land_of_another_size_than_the_line_holds_the_part(tmp_path):
    from tests import test_librarian as TL
    lib = _own_library(tmp_path / "own", "R_0603_1608Metric", "R_0805_2012Metric")
    bom = HDR + "R1,1,10k,R_0603_1608Metric,Susumu,RG2012P-103-B-T5,RES SMD 10K OHM 0.1% 1/8W 0805,\n" \
                "R2,1,12k,R_0805_2012Metric,Susumu,RG2012P-123-B-T5,RES SMD 12K OHM 0.1% 1/8W 0805,\n"
    (tmp_path / "bom.csv").write_text(bom)
    items = L.run(tmp_path / "bom.csv", [lib], tmp_path / "out", cache=tmp_path / "cache", http=TL.FakeHTTP({}),
                  sources=["standard"], log=lambda *a: None)
    got = {next(p["value"] for p in i["parameters"] if p["name"] == "Manufacturer Part Number"): i for i in items}
    bad, good = got["RG2012P-103-B-T5"], got["RG2012P-123-B-T5"]
    assert bad["source"]["footprint"] == "local:saved:R_0603_1608Metric", bad["source"]
    assert bad["status"] == "held" and any("the BOM description says 0805" in h for h in bad["hold_reasons"]), bad["hold_reasons"]
    assert good["source"]["footprint"] == "local:saved:R_0805_2012Metric", good["source"]
    assert good["status"] == "ready", good["hold_reasons"]


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1221_package_checks"]))
