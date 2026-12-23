"""Audit 2026-12-21, the checks that compare the land built with the BOM line and the part search: they run whatever the
land came from (SEC-21: a person's own library, a land saved in the workspace; REL-2: a datasheet read, a package spec),
a case text that was refused is never an empty one (P15), KiCad's one SMA land for a whole diode series confirms nothing
(P3), and a package only EasyEDA's own label chose keeps EasyEDA's hold (REL-8).
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_package_checks"""
import re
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


# a run gives a diode's or a transistor's line no kind (passive_kind knows none), so its folder and its land say what it is
def test_a_diodes_or_transistors_own_land_is_compared_whatever_kind_the_run_gives():
    sma, smb, smc = "DO-214AC, SMA", "DO-214AA, SMB", "DO-214AB, SMC"
    wrong = [(own, "Diodes", w, case) for own, w, case in (
        ("SMA", "DIODE SCHOTTKY 60V 5A SMC", smc), ("SMB", "DIODE SCHOTTKY 60V 5A SMC", smc), ("DO-214AC", "DIODE SCHOTTKY 60V 5A DO-214AB", smb),
        ("SOD123", "DIODE GEN PURP 100V 150MA SOD323", "SC-76, SOD-323"), ("SOD-123", "DIODE SOD-323", "SC-76, SOD-323"),
        ("SOD323", "DIODE GEN PURP 100V 150MA SOD523", "SC-79, SOD-523"), ("SOT23", "DIODE SCHOTTKY 30V 200MA SOD123", "SOD-123"),
        ("SOT323", "DIODE ARRAY SCHOTTKY 30V SOT23", "SOD-123"), ("D_SMA", "SCHOTTKY SMC", smc))]
    wrong += [("SMA", "Misc", "Zener SMB", smb), ("SOD123", "Misc", "Zener 5V1 SOD-323", "SC-76, SOD-323"),      # ZD1: no diode's folder
              ("SOT323", "Transistors", "TRANS NPN 40V 0.2A SOT23", "SOT-89"), ("SOT89", "Transistors", "MOSFET N-CH SOT-23", "SOT-323")]
    for own, folder, words, case in wrong:
        for ln, row in ((dict(description=words), {}), ({}, {"src_package": case}), ({}, {"src_description": words})):
            said = _notes(f"local:mylib:{own}", folder, None, "XQ340", "Maker", row=row, footprint=own, **ln)
            assert len(said) == 1 and said[0].startswith("footprint: the land built is "), (own, folder, ln, row, said)
    right = [("SMA", "Diodes", "DIODE SCHOTTKY 40V 1A SMA", sma), ("SMA", "Diodes", "rectifier 1 A", ""), ("DO-214AC", "Diodes", "DIODE SMA", sma),
             ("SOD123", "Diodes", "DIODE ZENER 5.1V SOD123", "SOD-123"), ("SOT23", "Diodes", "Schottky dual SOT23", "TO-236-3, SC-59, SOT-23-3"),
             ("SOT23-6", "Diodes", "ESD protection array SOT-23", "SOT-23-6"), ("SOT-23-6", "Transistors", "MOSFET dual SOT23", "SOT-23-6"),
             ("SMA", "Connectors", "CONN SMA JACK STR 50 OHM EDGE MNT", ""), ("SOT23", "Transistors", "TRANS NPN 40V 0.2A SOT23", "TO-236AB"),
             ("SOT23-5", "ICs", "IC REG LINEAR 3.3V SOT23", "SC-74A, SOT-753")]
    for own, folder, words, case in right:
        for ln, row in ((dict(description=words), {}), ({}, {"src_package": case}), ({}, {"src_description": words})):
            assert _notes(f"local:mylib:{own}", folder, None, "XQ340", "Maker", row=row, footprint=own, **ln) == [], (own, folder, ln, row)
    # a diode's TO-220 is still compared as the three-lead land
    assert _notes("kicad:Package_TO_SOT_THT:TO-247-3_Vertical", "Diodes", None, "XQ340", footprint="TO-220AB")


def test_a_bare_name_of_ones_own_land_says_which_package_it_is():
    # (own land, texts that contradict it, texts that name it)
    for land, wrong, right in (
            ("SOT23", ("SOT-323", "SC-70, SOT-323", "SOT-89", "SOT-223", "SOT-23-5"), ("SOT-23", "SOT-23-3", "TO-236-3, SC-59, SOT-23-3")),
            ("SOT23-3", ("SOT-323", "SOT-89", "SOT-23-5"), ("SOT-23", "SOT23", "SOT-23-3", "TO-236AB")),
            ("SOT-23-3", ("SOT-323", "SOT-23-6"), ("SOT-23", "SOT-23-3")),
            ("SOT223", ("SOT-23", "TO-252-3", "TO-243AA"), ("SOT-223-3", "TO-261-4, TO-261AA")),
            ("DPAK", ("SOT-223", "TO-263-3", "TO-252-5"), ("TO-252-3, DPak (2 Leads + Tab), SC-63", "TO-252-3")),
            ("TO220", ("TO-92-3", "TO-263-3"), ("TO-220-3", "TO-220AB")),
            ("SSOP16", ('16-SOIC (0.154", 3.90mm Width)', "20-SSOP"), ('16-SSOP (0.154", 3.90mm Width)', '16-SSOP (0.209", 5.30mm Width)', "16-QSOP")),
            ("TSSOP8", ("8-SOIC", "14-TSSOP"), ('8-TSSOP, 8-MSOP (0.118", 3.00mm Width)', '8-TSSOP (0.173", 4.40mm Width)', "8-VSSOP"))):
        for t in wrong:
            for ln, row in ((dict(footprint=t), {}), ({}, {"src_package": t})):
                said = _notes(f"local:mylib:{land}", "ICs", None, "XQ340", "Maker", row=row, **ln)
                assert len(said) == 1 and f"the land built is {land} but the" in said[0], (land, t, said)
        for t in right:
            for ln, row in ((dict(footprint=t), {}), (dict(description=t), {}), ({}, {"src_package": t}), ({}, {"src_description": t})):
                assert _notes(f"local:mylib:{land}", "ICs", None, "XQ340", "Maker", row=row, **ln) == [], (land, t, ln, row)
    # one's own 'SOT23' may be a land of the family: its pads say it
    st = {"footprint": {"source": "local:mylib:SOT23", "pads": 5}, "verify": []}
    assert L.line_clashes(st, _item("XQ340", "Maker", "ICs"), {"mpn": "XQ340", "footprint": "SOT-23-5"}, {}, None) == []


def _own_library(folder, *lands, **own):
    """A KiCad library folder of one's own: KiCad lands under their names, or under one's own ({name: KiCad land})."""
    from ecadlib import stdparts as SP
    (Path(folder) / "saved.pretty").mkdir(parents=True, exist_ok=True)
    for n, land in [(n, n) for n in lands] + list(own.items()):
        (Path(folder) / "saved.pretty" / f"{n}.kicad_mod").write_text(SP.build(land)[0], encoding="utf-8")
    return Path(folder)


def _own_run(folder, lib, lines, pins=("1", "2"), listed=None):
    """{part number: plan item}: BOM lines (designator, own land, part number, description) with KiCad's symbols, one's own
    library `lib` and what a part search lists of each part number ({number: triage fields})."""
    from unittest import mock
    from tests import test_librarian as TL
    folder.mkdir()
    (folder / "bom.csv").write_text(HDR + "".join(f"{ref},1,{mpn},{land},Maker,{mpn},{words},\n" for ref, land, mpn, words in lines))
    syms = {f"Lib:{mpn}": TL.ksym(mpn, list(pins), re.sub(r"\d", "", ref), "", "https://example.com/x.pdf", "part") for ref, _, mpn, _ in lines}
    real = L.T.triage
    with mock.patch.object(L.T, "triage", lambda ls, *a, **k: [dict(r, **(listed or {}).get(ln.get("mpn"), {})) for ln, r in zip(ls, real(ls, *a, **k))]):
        items = L.run(folder / "bom.csv", [lib], folder / "out", cache=folder / "cache", http=TL.FakeHTTP({}, syms),
                      sources=["kicad", "standard"], log=lambda *a: None)
    return {next(p["value"] for p in i["parameters"] if p["name"] == "Manufacturer Part Number"): i for i in items}


@lite
def test_a_diode_on_ones_own_land_of_another_case_is_held(tmp_path):
    lib = _own_library(tmp_path / "own", SMA="D_SMA", SOD123="D_SOD-123")
    smc = {"src_package": "DO-214AB, SMC", "src_package_from": "digikey", "src_description": "DIODE SCHOTTKY 60V 5A SMC"}
    got = _own_run(tmp_path / "run", lib, [("D1", "SMA", "XQ101", "DIODE SCHOTTKY 60V 5A SMC"), ("D2", "SMA", "XQ102", "DIODE"),
                                          ("ZD3", "SOD123", "XQ103", "Zener 5V1 SOD-323"), ("D4", "SMA", "XQ104", "DIODE SCHOTTKY 40V 1A SMA"),
                                          ("D5", "SOD123", "XQ105", "rectifier 1 A")], listed={"XQ102": smc})
    for mpn, land, ready in (("XQ101", "SMA", False), ("XQ102", "SMA", False), ("XQ103", "SOD123", False), ("XQ104", "SMA", True), ("XQ105", "SOD123", True)):
        it = got[mpn]
        assert it["source"]["footprint"] == f"local:saved:{land}", it["source"]
        assert (it["status"] == "ready") is ready, (mpn, it["hold_reasons"])
        assert ready or any(f"the land built is {land} but the" in h for h in it["hold_reasons"]), (mpn, it["hold_reasons"])


@lite
def test_a_transistor_on_ones_own_sot23_of_another_package_is_held(tmp_path):
    lib = _own_library(tmp_path / "own", SOT23="SOT-23")
    got = _own_run(tmp_path / "run", lib, [("Q1", "SOT23", "XQ301", "TRANS NPN 45V 0.1A SOT323"), ("Q2", "SOT23", "XQ302", "TRANS NPN 45V 0.1A SOT23-3"),
                                          ("U3", "SOT23", "XQ303", "IC REG LINEAR 3.3V SOT89"), ("U4", "SOT23", "XQ304", "IC VREF 2.5V SOT23")], pins=("1", "2", "3"))
    for mpn, ready in (("XQ301", False), ("XQ302", True), ("XQ303", False), ("XQ304", True)):
        it = got[mpn]
        assert it["source"]["footprint"] == "local:saved:SOT23" and (it["status"] == "ready") is ready, (mpn, it["source"], it["hold_reasons"])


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


def test_a_picked_land_that_contradicts_the_line_is_held_on_the_next_run_whatever_library_it_is_from():
    # main asked it of a picked KiCad land only; the line put right (or the size left out) takes the hold away again
    item, ln = _item("KT-0603R", "KENTO", "LEDs"), {"value": "RED", "footprint": "LED_0603_1608Metric", "mpn": "KT-0603R"}
    for src in ("kicad:LED_SMD:", "local:mylib:", "spec:"):
        st = {"footprint": {"source": src + "LED_0805_2012Metric", "chosen": True}, "symbol": {"source": "standard:LED"},
              "kind": "LED", "verify": [], "tried": []}
        for desc, held in (("LED red 0603", True), ("LED red 0603", True), ("LED red 0805", False), ("LED red", False)):
            L.line_clashes(st, item, dict(ln, description=desc), {}, "LED", rerun=True)
            assert (len(st["verify"]) == 1 and "says 0603" in st["verify"][0]) if held else st["verify"] == [], (src, desc, st["verify"])


# ------------------------------------------------------------------ REL-2: a land built from the datasheet read

QFN16 = {"name": "VQFN (RGT)", "package_type": "qfn", "pin_count": 16, "pitch": 0.5, "body_length": {"nom": 3.0},
         "body_width": {"nom": 3.0}, "exposed_pad": {"length": {"nom": 1.68}, "width": {"nom": 1.68}}}


def _spec(name, **over):
    from ecadlib import stdparts as SP
    return dict(SP.spec(name), **over)


def _read_notes(spec, folder="ICs", kind=None, mpn="XYZ500", maker="", row=None, order=None, **ln):
    st = {"footprint": {"source": "datasheet:https://maker.example/SOIC-8_C1206.pdf", "read": L.read_package(spec)},
          "symbol": {"source": "datasheet:x"}, "kind": kind, "verify": [], "tried": []}
    if order:
        st["ordering"] = L.ordering_says(order, mpn)
    return L.line_clashes(st, _item(mpn, maker, folder, ln.get("description", "")), dict(ln, manufacturer=maker, mpn=mpn),
                          dict({"status": "found"}, **(row or {})), kind)


def test_a_read_names_its_package_like_a_land():
    assert L.read_package(QFN16)["name"] == "QFN-16_3x3mm"
    assert L.read_package(_spec("TSSOP-16_4.4x5mm_P0.65mm"))["name"] == "TSSOP-16_4.4x5mm_P0.65mm"
    chip = {"name": "LED 0603", "package_type": "chip", "pin_count": 2, "body_length": {"nom": 1.6}, "body_width": {"nom": 0.8}}
    assert L.read_package(chip)["name"] == "0603_1608Metric"
    assert L.read_package({"name": "X", "package_type": "custom", "pin_count": 4})["name"] == ""


def test_a_read_the_bom_the_search_or_the_part_number_contradicts_is_held():
    # the two cases of the finding: the maker's own code (TI's PW is a TSSOP), the BOM's description
    said = _read_notes(QFN16, mpn="TPS62130PWR", maker="Texas Instruments", footprint="QFN-16", value="TPS62130")
    assert any("package code 'PW' names a 16-pin TSSOP" in v and "QFN-16_3x3mm (from the datasheet read)" in v for v in said), said
    said = _read_notes(QFN16, footprint="QFN-16", description="Buck converter TSSOP-16")
    assert any("BOM description names a 16-pin TSSOP" in v for v in said), said
    wrong = {                                          # what the read is -> listings that name another package
        "qfn": ("16-TSSOP (0.173\", 4.40mm Width)", "28-VFQFN Exposed Pad", "10-VFDFN Exposed Pad", "8-SOIC", "SOT-23-8",
                "16-UFBGA, WLCSP", "16-WFQFN (4x4)"),
        "TSSOP-16_4.4x5mm_P0.65mm": ("16-SOIC (0.154\", 3.90mm Width)", "16-SOIC", "14-TSSOP (0.173\", 4.40mm Width)",
                                     "16-SSOP (0.209\", 5.30mm Width)", "16-VFQFN Exposed Pad", "16-DIP (0.300\", 7.62mm)"),
        "SOIC-8_3.9x4.9mm_P1.27mm": ("8-SOIC (0.209\", 5.30mm Width)", "8-TSSOP, 8-MSOP (0.118\", 3.00mm Width)", "8-VSSOP",
                                     "8-TSSOP", "8-WSON (3x3)", "SOT-23-8", "8-SOIC (0.154\", 3.90mm Width) Exposed Pad"),   # (no pad was read)
        "MSOP-8_3x3mm_P0.65mm": ("8-SOIC (0.154\", 3.90mm Width)", "8-TSSOP (0.173\", 4.40mm Width)", "10-MSOP"),
        "SOT-23-5": ("SOT-23-6", "SC-70-5, SOT-353", "5-TSSOP, SC-70-5, SOT-353", "SOT-553", "8-SOIC"),
        "LQFP-48_7x7mm_P0.5mm": ("64-LQFP", "48-VFQFN Exposed Pad"),
    }
    for name, listings in wrong.items():
        spec = QFN16 if name == "qfn" else _spec(name)
        for t in listings:
            said = _read_notes(spec, row={"src_package": t})
            assert any("the part search package names" in v for v in said), (name, t, said)


def test_one_outline_has_many_names_and_a_right_read_is_released():
    right = {
        "qfn": ("16-VFQFN Exposed Pad", "16-WQFN (3x3)", "16-QFN-EP (3x3)", "QFN-16", "16-TQFN", "16-DFN (3x3)", "LFCSP-16",
                "QFN16", "VQFN-16-1EP_3x3mm_P0.5mm", "Nonstandard", "", "16-PowerVQFN", "4-SMD"),
        "TSSOP-16_4.4x5mm_P0.65mm": ("16-TSSOP (0.173\", 4.40mm Width)", "16-TSSOP", "TSSOP16", "16-SSOP (0.173\", 4.40mm Width)",
                                     "16-SSOP", "SOP65P640X120-16N"),
        "SOIC-8_3.9x4.9mm_P1.27mm": ("8-SOIC (0.154\", 3.90mm Width)", "8-SOP", "SO-8", "SOP8_150mil", "8-SO", "SOIC-8-N",
                                     "8-SOIC / 8-TSSOP"),
        "MSOP-8_3x3mm_P0.65mm": ("8-TSSOP, 8-MSOP (0.118\", 3.00mm Width)", "8-VSSOP", "8-MSOP", "TSSOP-8", "uMAX-8"),
        "SOT-23-5": ("SC-74A, SOT-753", "SOT-23-5 Thin, TSOT-23-5", "SOT-25", "TSOT-23-5", "SOT23", "SOT-23", "5-TSOP"),
        "SOT-23": ("TO-236-3, SC-59, SOT-23-3", "SOT-23", "SOT23-3"),
        "LQFP-48_7x7mm_P0.5mm": ("48-LQFP", "48-TQFP", "LQFP-48 (7x7)"),
    }
    for name, listings in right.items():
        spec = QFN16 if name == "qfn" else _spec(name)
        for t in listings:
            for row, ln in (({"src_package": t}, {}), ({}, {"description": t}), ({}, {"footprint": t})):
                said = _read_notes(spec, row=row, **ln)
                assert said == [], (name, t, said)
    assert _read_notes(QFN16, mpn="TPS62130RGTR", maker="Texas Instruments", footprint="QFN-16", value="TPS62130") == []
    # HTSSOP is the same outline with a metal pad under it: right for a read that has the pad, wrong for one without
    bare = _spec("TSSOP-16_4.4x5mm_P0.65mm")
    padded = dict(bare, exposed_pad={"length": {"nom": 3.0}, "width": {"nom": 3.0}})
    for row, ln in (({"src_package": "16-HTSSOP"}, {}), ({}, {"footprint": "16-HTSSOP"})):
        assert _read_notes(padded, row=row, **ln) == [], (row, ln)
        said = _read_notes(bare, row=row, **ln)
        assert len(said) == 1 and "names a thermal pad or tab, which that land has not ('16-HTSSOP')" in said[0], said
    # a three-lead read gives either spacing of its leads (0.95 or 1.9); a pin count may count the exposed pad
    assert _read_notes(dict(_spec("SOT-23"), pitch=1.9), row={"src_description": "TRANS NPN 40V 1A TO-236AB"}, kind="Q") == []
    assert _read_notes(dict(QFN16, pin_count=17), row={"src_package": "16-VFQFN Exposed Pad"}) == []


# what a datasheet read gives for the small and the tab packages (recorded reads), with the names the trade uses for each
SMALL_READS = {
    "SOT-23": (dict(package_type="gullwing", pin_count=3, pitch=0.95, body_width=1.3, body_length=2.9), ("SOT-23", "SOT23-3", "TO-236-3, SC-59, SOT-23-3", "TRANS NPN 40V SOT23")),
    "SOT-323": (dict(package_type="gullwing", pin_count=3, pitch=0.65, body_width=1.25, body_length=2.0), ("SC-70, SOT-323", "SC70", "SC-70-3")),
    "SOT-223": (dict(package_type="gullwing", pin_count=4, pitch=2.3, body_width=3.5, body_length=6.5, tab=True), ("TO-261-4, TO-261AA", "SOT-223", "SOT223-3L", "LDO 3.3V SOT-223-3")),
    "SOT-89": (dict(package_type="custom", pin_count=3, pitch=1.5, body_width=2.5, body_length=4.5, tab=True), ("TO-243AA", "SOT-89", "SOT-89-3")),
    "DPAK": (dict(package_type="gullwing", pin_count=3, pitch=2.286, body_width=6.1, body_length=6.58, tab=True), ("TO-252-3, DPak (2 Leads + Tab), SC-63", "TO-252-3", "TO252-2", "DPAK", "MOSFET N-CH 100V TO-252AA")),
    "D2PAK": (dict(package_type="gullwing", pin_count=3, pitch=2.54, body_width=9.15, body_length=10.2, tab=True), ("TO-263-3, D2Pak (2 Leads + Tab), TO-263AB", "TO-263-3", "D2PAK")),
    "SMA": (dict(package_type="molded", pin_count=2, body_width=2.6, body_length=4.3), ("DO-214AC, SMA", "DO-214AC")),
    "TO-220": (dict(package_type="custom", pin_count=3, pitch=2.54, body_width=4.5, body_length=9.9, tab=True), ("TO-220-3", "TO-220AB")),
}


def test_a_read_of_a_three_lead_a_tab_or_a_diode_package_is_compared_by_its_body():
    # one read's numbers against the names of all the others: main and the first fix compared a SOT-323 read with 'SOT-223' not at all
    for name, (read, own) in SMALL_READS.items():
        read = {k: {"nom": v} if k.startswith("body") else v for k, v in dict(read, name=name).items()}
        for other, (_, names) in SMALL_READS.items():
            for t in names:
                for row, ln in (({"src_package": t}, {}), ({"src_description": t}, {}), ({}, {"description": t}), ({}, {"footprint": t})):
                    said = _read_notes(read, row=row, **ln)
                    assert said == [] if other == name else len(said) == 1 and "(from the datasheet read)" in said[0], (name, t, row, ln, said)


def test_a_name_that_can_mean_two_lands_holds_only_what_is_neither():
    # (KiCad's land, texts that can mean it, texts that cannot)
    for land, fits, wrong in (
            ("SOT-223-3_TabPin2", ("SOT-223", "SOT223-3", "TO-261-4, TO-261AA"), ("SOT-89", "TO-252-3", "SOT-23-3")),
            ("SOT-23", ("SOT-23-3", "TO-236-3, SC-59, SOT-23-3"), ("SOT-223", "SC-70", "TO-252-3", "SC-70, SOT-323")),
            ("SOT-363_SC-70-6", ("SC-70", "SC-88", "SC-70-6"), ("SC-70, SOT-323", "SOT-23-3", "SOT-26")),
            ("TO-252-3_TabPin2", ("TO-252-3, DPak (2 Leads + Tab), SC-63", "DPAK", "TO-252-3"), ("TO-263-3", "TO-252-5, DPAK (4 Leads + Tab), TO-252AD", "SOT-223")),
            ("TO-252-2", ("TO-252-3, DPak (2 Leads + Tab), SC-63", "TO252-3"), ("TO-252-5", "D2PAK", "TO-263-3")),
            ("TO-263-5_TabPin3", ("TO-263-6, D2PAK (5 Leads + Tab), TO-263BA", "DDPAK/TO263-5", "TO-263-5"), ("TO-263-3, D2Pak (2 Leads + Tab), TO-263AB", "TO-252-5"))):
        for t in fits:
            assert _notes(f"kicad:Package_TO_SOT_SMD:{land}", "ICs", None, "XQ1", row={"src_package": t}) == [], (land, t)
            assert _notes(f"kicad:Package_TO_SOT_SMD:{land}", "ICs", None, "XQ1", footprint=t) == [], (land, t)
        for t in wrong:
            assert len(_notes(f"kicad:Package_TO_SOT_SMD:{land}", "ICs", None, "XQ1", row={"src_package": t})) == 1, (land, t)
    # it only ever holds: a name that can mean two lands confirms neither
    for land, t in (("SOT-223-3_TabPin2", "LDO 3.3V SOT-223-3"), ("SOT-23", "TRANS NPN 40V SOT23-3"), ("SOT-23-3", "TRANS NPN 40V SOT23-3"), ("TO-252-3_TabPin2", "LDO 3.3V TO252-3")):
        assert not L._names_built(t, land, False, "Q"), (land, t)
    said = _notes("kicad:Package_TO_SOT_SMD:SOT-89-3", "ICs", None, "XQ1", row={"src_package": "SC-70"})
    assert "names SOT-323/SOT-353/SOT-363 ('SC-70')" in said[0], said


def test_a_read_chip_of_another_size_is_held():
    led = {"name": "LED", "package_type": "chip", "pin_count": 2, "body_length": {"nom": 1.6}, "body_width": {"nom": 0.8}}
    for ln, row in ((dict(description="LED RED 0805"), {}), ({}, {"src_package": "0805 (2012 Metric)"}), (dict(footprint="LED_0805"), {})):
        said = _read_notes(led, folder="LEDs", kind="LED", row=row, **ln)
        assert any("0603" in v and "0805" in v for v in said), (ln, row, said)
    for ln, row in ((dict(description="LED RED 0603"), {}), ({}, {"src_package": "0603 (1608 Metric)"}), (dict(footprint="LED_0603"), {})):
        assert _read_notes(led, folder="LEDs", kind="LED", row=row, **ln) == [], (ln, row)


def test_the_ordering_table_of_the_pdf_reaches_the_release():
    row = {"pins": 16, "package": "TSSOP", "code": "PW", "page": 4, "how": "text line", "part": "TPS99130PWR"}
    for mpn in ("TPS99130PWR", "TPS99130PW"):                          # a tape-and-reel letter apart: the same part
        said = _read_notes(QFN16, mpn=mpn, order=dict(row))
        assert any("ordering table (page 4) names a 16-pin TSSOP" in v for v in said), (mpn, said)
    # another variant's row says nothing of this one's package, only the pin count all rows agree on
    assert _read_notes(QFN16, mpn="TPS99130", order=dict(row)) == []
    said = _read_notes(QFN16, mpn="TPS99130", order=dict(row, pins=14))
    assert any("ordering table (page 4) names 14 pins" in v for v in said), said
    assert _read_notes(QFN16, mpn="TPS99130RGTR", order=dict(row, package="VQFN", code="RGT", part="TPS99130RGTR")) == []
    assert _read_notes(QFN16, mpn="TPS99130PWR", order=None) == []
    # TI's words for one package in its table, as the PDF's cells print them: TLV70033DDCR is a five-lead SOT-23
    ddc = {"pins": 5, "package": "SOT-23- THIN (DDC)", "code": "DDC", "page": 23, "part": "TLV70033DDCR"}
    assert _read_notes(_spec("SOT-23-5"), mpn="TLV70033DDCR", order=ddc) == []
    assert L.ordering_says(ddc, "TLV70033DDCR")["package"] == "SOT-23-5"
    assert L.ordering_says(dict(ddc, package="DSBGA (YFF)", pins=12), "TLV70033DDCR")["package"] == "12-DSBGA"
    st = {"footprint": {"source": "standard:Package_TO_SOT_SMD:SOT-23-5"}, "ordering": L.ordering_says(ddc, "TLV70033DDCR")}
    assert L.line_clashes(st, _item("TLV70033DDCR", "TI", "ICs"), {"mpn": "TLV70033DDCR"}, {}, None) == []
    # and a KiCad land picked by the BOM's words is compared with it too
    st = {"footprint": {"source": "kicad:Package_DFN_QFN:QFN-16-1EP_3x3mm_P0.5mm_EP1.75x1.75mm"}, "verify": [], "tried": [],
          "ordering": L.ordering_says(row, "TPS99130PWR")}
    said = L.line_clashes(st, _item("TPS99130PWR", "ACME", "ICs"), {"mpn": "TPS99130PWR"}, {}, None)
    assert any("ordering table (page 4) names a 16-pin TSSOP" in v for v in said), said


def test_the_new_sentences_have_a_plain_message():
    from ecadlib import messages as M
    for said in (_read_notes(QFN16, description="Buck converter TSSOP-16"),
                 _read_notes(QFN16, mpn="TPS62130PWR", maker="Texas Instruments"),
                 _read_notes(QFN16, mpn="AB1", order={"pins": 14, "package": "TSSOP", "page": 4, "part": "AB1C"})):
        assert len(said) == 1 and M.explain("verify: " + said[0])["code"] == "librarian.source_package_clash", said


def _pdf(pages):
    """A small PDF with a text layer, one string per page."""
    objs, kids = [b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"], []
    top = 2 + 2 * len(pages)
    for t in pages:
        c = "".join(f"BT /F1 10 Tf 1 0 0 1 60 {760 - 14 * i} Tm ({ln}) Tj ET\n" for i, ln in enumerate(
            t.replace("(", r"\(").replace(")", r"\)").split("\n"))).encode()
        objs.append(b"<< /Length %d >>\nstream\n" % len(c) + c + b"\nendstream")
        objs.append(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 1 0 R >> >> "
                    b"/Contents %d 0 R >>" % (top, len(objs)))
        kids.append(b"%d 0 R" % len(objs))
    objs += [b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(kids), b" ".join(kids)), b"<< /Type /Catalog /Pages %d 0 R >>" % top]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    return out + b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % x for x in at) + \
        b"trailer << /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, len(objs), len(out))


def _read_run(tmp_path, line, addendum=""):
    """One BOM line through the librarian with a datasheet read twice as the suite's VQFN-16 (nothing goes to a network)."""
    from ecadlib import datasheet as D
    from tests import test_crosscheck as TC, test_datasheet as TD, test_datasheet_batch as TB, test_librarian as TL
    url = "https://maker.example/ds.pdf"
    pins = "Pin Functions\nPIN NAME DESCRIPTION\n" + "\n".join(f"{p['num']} {p['name']} function" for p in TD.GOOD["pins"])
    pdf = _pdf([f"{line.split(',')[2]} 3 A buck converter\nAvailable in 16-pin VQFN (RGT) and TSSOP (PW)\n"
                "RGT (VQFN, 16) 3.00 mm x 3.00 mm\nPW (TSSOP, 16) 5.00 mm x 4.40 mm", pins,
                "RGT0016C VQFN - 1 mm max height package outline\n16 pins 0.5 pitch 3.0 x 3.0 exposed pad 1.68 x 1.68"] +
               ([addendum] if addendum else []))
    http = TB.PdfHTTP({url: pdf})
    api = TC.API(lambda k, m, b: TC.first() if k == "read" else TC.check_answer(), TC.LEADS)
    rules = {"datasheet": {"reader": "api"}}
    rd = D.Reader(tmp_path / "out", tmp_path / "cache", key=TB.KEY, http=http, batch=False, poll=0, sleep=lambda s: None,
                  log=lambda *a: None, rules=rules)
    with TB.patched(api):
        items, _ = TL.run(tmp_path, http=http, bom=HDR + line + f",{url}\n", reader=rd, rules=rules,
                          sources=["standard", "datasheet"])
    return next(iter(items.values()))


TABLE = ("PACKAGE OPTION ADDENDUM\nOrderable Device Status Package Type Package Drawing Pins Package Qty\n"
         "TPS99130PWR ACTIVE TSSOP PW 16 2000 RoHS & Green NIPDAU Level-1-260C-UNLIM -40 to 125 99130\n"
         "TPS99130RGTR ACTIVE VQFN RGT 16 3000 RoHS & Green NIPDAU Level-2-260C-1 YEAR -40 to 125 9130")
ROW = "\nTPS99130RGTR 16-pin VQFN exposed pad (3 mm x 3 mm)"


@lite
def test_a_read_of_another_packages_page_is_never_released(tmp_path):
    for i, (line, addendum, want) in enumerate((
            ("U1,1,TPS62130,QFN-16,Texas Instruments,TPS62130PWR,Buck converter", "", "package code 'PW'"),
            ("U1,1,XYZ500,QFN-16,ACME,XYZ500X,Buck converter TSSOP-16", "", "BOM description names a 16-pin TSSOP"),
            ("U1,1,XYZ500,TSSOP-16,ACME,XYZ500X,Buck converter", "", "BOM footprint names a 16-pin TSSOP"),
            ("U1,1,TPS99130,QFN-16,ACME,TPS99130PWR,Buck converter", TABLE, "ordering table (page 4)"),
            ("U1,1,TPS99130,QFN-16,ACME,TPS99130RGTR,Buck converter QFN-16", TABLE + ROW, ""),
            ("U1,1,TPS62130,QFN-16,Texas Instruments,TPS62130RGTR,Buck converter 16-VQFN", (TABLE + ROW).replace("TPS99", "TPS62"), ""),
            # (the ordering table's own row says neither the size nor the thermal pad: it cannot tell this land from another VQFN-16's)
            ("U1,1,TPS99130,QFN-16,ACME,TPS99130RGTR,Buck converter QFN-16", TABLE, "only this BOM says which package"),
            # (its sheet names two packages and lists this number under neither: the read is the BOM's word alone)
            ("U1,1,TPS62130,QFN-16,Texas Instruments,TPS62130RGTR,Buck converter 16-VQFN", "", "only this BOM says which package"))):
        d = tmp_path / str(i)
        d.mkdir()
        it = _read_run(d, line, addendum)
        assert str(it["source"]["footprint"]).startswith("datasheet:"), it["source"]
        if want:
            assert it["status"] == "held" and any(want in h for h in it["hold_reasons"]), (line, it["hold_reasons"])
            about = [v for v in it["verify"] if v.startswith(("footprint: ", "package: "))]
            assert len(about) == 1, (line, about)                      # one question about the package, not two
            # (nor the general "compare the read with the PDF" beside it: the second read agreed, and the cross-check's own
            # doubt about the package is that same question)
            assert len(it["hold_reasons"]) == 1, (line, it["hold_reasons"])
        else:
            assert it["status"] == "ready", (line, it["hold_reasons"])


# ------------------------------------------------------------------ P15: a case text that was refused is not an empty one

NOT_PLAIN = ("1206 (3216 Metric), Convex, Long Side Terminals", "1206 (3216 Metric), 4 PC Pad", "0603 (1608 Metric), 3 PC Pad",
             "0804, Concave", "1206 (3216 Metric), 0612", "Wide 0805 (2012 Metric), 0508", "Nonstandard",
             "TO-226-3, TO-92-3 (TO-226AA) (Formed Leads)")
SAYS_NOTHING = ("", "-", "N/A", "SMD", "Surface Mount", "SMB", "MELF", "1206 (3216 Metric)", "0612 (1632 Metric)", "2-SMD, No Lead",
                "DO-214AC, SMA", "DO-204AL, DO-41, Axial", "TO-252-3, DPAK (2 Leads + Tab), SC-63",
                "TO-263-3, D\u00b2Pak (2 Leads + Tab), TO-263AB", '8-SOIC (0.154", 3.90mm Width) Exposed Pad')


def test_a_refused_case_text_is_told_from_an_empty_one():
    from ecadlib import stdparts as SP
    for text in NOT_PLAIN:
        assert SP.case_refused(text) == text and SP.case_text(text) == "", text
    for text in SAYS_NOTHING:
        assert SP.case_refused(text) == "", text
    assert SP.case_refused("1206 (3216 Metric), Concave", "PTC RESET FUSE 30V 500MA 1206") == ""     # one element, two caps
    assert SP.case_refused("1206 (3216 Metric), Concave", "RES ARRAY 4 RES 10K OHM 1206")


def test_a_listing_of_any_length_is_read_at_once():
    # 100,000 characters took the patterns over 20 s each; a case text that long is no case, and never "no case text"
    import time
    from ecadlib import stdparts as SP
    start = time.perf_counter()
    for unit in ("1206 ", "1206 0805 ", "0805 x ", "(2 Leads "):
        long = (unit * 100000)[:100000]
        assert SP.case_text(long) == "" and SP.case_refused(long), unit
    for gap in (" ", "\n"):
        assert SP.case_refused("1206 (3216 Metric)" + gap * 100000 + ", 4 PC Pad") == "1206 (3216 Metric) , 4 PC Pad"
        assert SP.case_text("1206" + gap * 100000 + "(3216 Metric)") == "1206 (3216 Metric)"
    _notes("local:mylib:SOT23", "Transistors", None, "XQ340", row={"src_package": ("TO " * 100000)[:100000]})
    assert time.perf_counter() - start < 30


# (land with two pads, the part search's description): more than one element or more than two terminals
MANY = [("R_1206_3216Metric", "RES ARRAY 4 RES 10K OHM 1206"), ("R_0603_1608Metric", "Resistor Networks & Arrays 10K 5% 4 resistors 0603"),
        ("R_0603_1608Metric", "10k 4 62.5mW 5% 0603x4 ROHS"), ("R_2512_6332Metric", "RES 0.01 OHM 1% 1W 2512 4-terminal Kelvin"),
        ("R_2512_6332Metric", "Current Sense Resistors - SMD 1watt .01ohms 1% 4-Terminal 2512"),
        ("R_1206_3216Metric", "RES 0.01 OHM 1% 1W 1206 WIDE TERM"), ("R_2512_6332Metric", "RES 0.01 OHM 1% 1W 2512 4 TERM"), ("C_0603_1608Metric", "CAP FEEDTHRU 0.1UF 20% 16V 0603"),
        ("C_0805_2012Metric", "CAP ARRAY 0.1UF 16V X7R 0805"), ("C_1206_3216Metric", "CAP TANT 10UF 16V 10% 1206"),
        ("L_0805_2012Metric", "CMC 330MA 2LN 90 OHM SMD 0805"), ("L_1206_3216Metric", "FERRITE ARRAY 600 OHM 1206 4LN"),
        ("LED_0603_1608Metric", "LED GREEN/RED CLEAR 0603 SMD"), ("LED_0805_2012Metric", "LED RGB DIFFUSED 0805 SMD"),
        ("D_SOD-123", "DIODE ARRAY SCHOTTKY 30V SOD123"), ("D_SMA", "BRIDGE RECT 1PHASE 100V 1A SMA")]
PLAIN = [("R_1206_3216Metric", "RES 10K OHM 1% 1/4W 1206"), ("R_0603_1608Metric", "RES SMD 10R 1% 1/10W 0603"),
         ("R_0603_1608Metric", "1k5 res, 0603, 1%, 1/10W"), ("R_0603_1608Metric", "RES SMD 5 OHM 0.5% 1/10W 0603"),
         ("R_0603_1608Metric", "Res Thick Film 0603 10K Ohm 1% 0.1W Pad SMD T/R"), ("C_0603_1608Metric", "CAP CER 0.1UF 50V X7R 0603"),
         ("L_0603_1608Metric", "FERRITE BEAD 600 OHM 0603 1LN"), ("LED_0603_1608Metric", "LED YELLOW-GREEN CLEAR 0603 SMD"),
         ("L_0603_1608Metric", "EMI Filter Beads, Chips & Arrays 600 OHM 25% 0603"),     # (Mouser's name for the whole group)
         ("LED_0603_1608Metric", "LED WHITE 3000 KELVIN 0603"), ("D_SOD-123", "DIODE SCHOTTKY 30V 500MA SOD123"),
         ("D_SMA", "DIODE GEN PURP 100V 1A DO214AC"), ("SOT-23", "DIODE ARRAY SCHOTTKY 30V SOT23")]


def _confirms(land, **row):
    diode = land.startswith(("D_", "LED_", "SOT-23"))          # (as package_unconfirmed asks it)
    return L._search_confirms(dict({"src_package_from": "digikey"}, **row), land, diode, "D" if diode else land.split("_")[0])


def test_an_array_or_a_four_terminal_part_is_never_confirmed_as_a_plain_chip():
    for land, desc in MANY:
        size = {"R": "1206 (3216 Metric)", "C": "0603 (1608 Metric)"}.get(land[0], "") if land[2:6] in ("1206", "0603") else ""
        assert not _confirms(land, src_description=desc) and not _confirms(land, src_package=size, src_description=desc), desc
    for land, desc in PLAIN:
        assert _confirms(land, src_description=desc), desc
        assert not _confirms(land, src_description=desc, src_package_said="1206 (3216 Metric), 4 PC Pad"), desc
    st, item, ln = {"kind": "R"}, _item("RC1206FR-0710KL", "Yageo", "Resistors"), {"manufacturer": "Yageo"}
    for row, want in (({}, True), ({"src_description": "RES 10K OHM 1% 1/4W 1206"}, True),
                      ({"src_package_said": "1206 (3216 Metric), 4 PC Pad"}, False), ({"src_description": MANY[0][1]}, False)):
        assert L._mpn_names_package(st, item, ln, row, "R_1206_3216Metric", False, "R") is want, row     # its number says 1206


class _Search:
    """A part search that lists one part."""
    def __init__(self, name, description="", **found):
        self.name, self.found = name, dict(found, extra={"description": description})

    def lookup(self, ln):
        from ecadlib import providers as P
        return P.SourceResult(self.name, found=True, **self.found)


def test_the_triage_keeps_a_refused_case_text():
    from ecadlib import bom_triage as BT
    from ecadlib.kicad_index import KiCadIndex
    ln = {"designator": "R1", "qty": "1", "value": "10k", "footprint": "1206", "mpn": "YC164-JR-0710KL", "manufacturer": "Yageo"}
    said = "1206 (3216 Metric), Convex, Long Side Terminals"
    dk = _Search("digikey", mpn=ln["mpn"], manufacturer="Yageo", package=said, description="RES ARRAY 4 RES 10K OHM 1206")
    other = _Search("jlcpcb_search", mpn=ln["mpn"], manufacturer="Yageo", package="1206", description="RES ARRAY 1206")
    for provs in ([dk], [dk, other], [other, dk]):
        row = BT.triage([ln], KiCadIndex([]), provs, None)[0]
        assert row["src_package_said"] == said and not L._search_confirms(row, "R_1206_3216Metric", False, "R"), row
    one = dict(ln, mpn="RC1206FR-0710KL")                      # (YC164 is an array whatever its listing says: stdparts.not_two_pad)
    plain = _Search("digikey", mpn=one["mpn"], manufacturer="Yageo", package="1206 (3216 Metric)", description="RES 10K OHM 1206")
    row = BT.triage([one], KiCadIndex([]), [plain], None)[0]
    assert row["src_package_said"] == "" and L._search_confirms(row, "R_1206_3216Metric", False, "R"), row
    someone = _Search("digikey", mpn="YC164-JR-0710KLX", manufacturer="Yageo", package=said, description="RES ARRAY")
    assert BT.triage([ln], KiCadIndex([]), [someone], None)[0]["src_package_said"] == ""           # another part's text
    assert BT.triage([dict(ln, dnp="yes")], KiCadIndex([]), [dk], None)[0].get("src_package_said") == ""


def _bom_run(folder, line, package, description, maker, more=(), **kw):
    """One BOM line through the librarian (standard packages only) with a DigiKey listing of that very part (more: its
    other parameters)."""
    import os
    from unittest import mock
    from ecadlib import part_lookup as S
    from tests import test_librarian as TL

    def part(self, p, alternates=False):
        r = S.PartInfo("digikey", mpn=p["mpn"], found=True, manufacturer=maker, description=description)
        r.specs, r.makers = S.specs_from_pairs([("Package / Case", package), *more]), [maker]
        return r
    folder.mkdir()
    with mock.patch.dict(os.environ, {"DIGIKEY_CLIENT_ID": "id", "DIGIKEY_CLIENT_SECRET": "s"}), \
            mock.patch.object(S.DigiKeySourcing, "part", part):
        items, _ = TL.run(folder, http=TL.FakeHTTP({}), bom=HDR + line + "\n", sources=["standard"], providers=["digikey"], **kw)
    return next(iter(items.values()))


@lite
def test_a_part_whose_listing_refuses_the_plain_land_is_never_released(tmp_path):
    array = ("YC164-JR-0710KL", "Yageo", "10k", "1206 (3216 Metric), Convex, Long Side Terminals", "RES ARRAY 4 RES 10K OHM 1206")
    kelvin = ("WSK1206R0100FEA", "Vishay Dale", "0.01", "1206 (3216 Metric), 4 PC Pad", "RES 0.01 OHM 1% 1/2W 1206")
    wide = ("LTR18EZPFSR010", "Rohm", "0.01", "1206 (3216 Metric), 0612", "RES 0.01 OHM 1% 1W 1206")
    words = ("CSR1206FK10L0", "Stackpole", "0.01", "1206 (3216 Metric)", "RES 0.01 OHM 1% 1/2W 1206 4-TERM KELVIN")
    good = ("CRCW120610K0FKEA", "Vishay Dale", "10k", "1206 (3216 Metric)", "RES 10K OHM 1% 1/4W 1206")
    odd = ("ZZR1206X10K", "ACME", "10k", "1206 (3216 Metric)", "RES 10K OHM 1% 1/4W 1206")
    for i, (mpn, maker, value, package, desc) in enumerate((array, kelvin, wide, words, good, odd)):
        for cell in ("1206", ""):                     # the BOM names the size, or only the part search does
            it = _bom_run(tmp_path / f"{i}{cell}", f"R1,1,{value},{cell},{maker},{mpn},,", package, desc, maker)
            ready = it["status"] == "ready"
            assert ready is (i > 3), (mpn, cell, it["source"], it["hold_reasons"])


def test_a_listing_that_refuses_the_plain_land_is_compared_with_every_land_of_two_pads():
    # whatever library the land is from, and also when the BOM names no package (its part number gave the size)
    refused = ("2512 (6332 Metric), 4 PC Pad", "RES 0.01 OHM 1% 1W 2512"), ("", "RES ARRAY 4 RES 10K OHM 2512"), \
        ("Wide 2512 (6332 Metric), 1225", "RES 0.01 OHM 1% 1W 2512")
    for case, words in refused:
        row = {"src_package_said": case, "src_description": words}
        for land in ("local:mylib:R2512", "local:mylib:RES_2512", "local:saved:R_2512_6332Metric_Pad1.40x3.35mm_HandSolder", "spec:R_2512_6332Metric",
                     "kicad:Resistor_SMD:R_2512_6332Metric", "standard:Resistor_SMD:R_2512_6332Metric"):
            said = _notes(land, "Resistors", "R", "XQ2512", "Maker", row=row)
            assert len(said) == 1 and "names a part that is not the plain two-pad one" in said[0] and (case or words) in said[0], (land, said)
        # an array's or a sense resistor's own land may be named by its size alone: its pads say it
        item, st = _item("XQ2512", "Maker", "Resistors"), {"footprint": {"source": "local:mylib:RES_2512", "pads": 4}, "kind": "R", "verify": []}
        assert L.line_clashes(st, item, {"mpn": "XQ2512"}, row, "R") == []
    for land, words in (("SMA", "BRIDGE RECT 1PHASE 100V 1A SMA"), ("SOD123", "DIODE ARRAY SCHOTTKY 30V SOD123")):
        for src in (f"local:mylib:{land}", {"SMA": "kicad:Diode_SMD:D_SMA", "SOD123": "standard:Diode_SMD:D_SOD-123"}[land]):
            assert any("not the plain two-pad one" in v for v in _notes(src, "Diodes", None, "XQ1", row={"src_description": words})), src
    for land, folder, kind, row in (
            ("local:mylib:R2512", "Resistors", "R", {"src_package": "2512 (6332 Metric)", "src_description": "RES 0.01 OHM 1% 1W 2512"}),
            ("kicad:Inductor_SMD:L_Wuerth_WE-PD-Typ-LS_1210", "Inductors", "L", {"src_package_said": "Nonstandard", "src_description": "FIXED IND 10UH 1.5A SMD"}),
            ("local:mylib:TO220-2", "Diodes", None, {"src_package_said": "TO-220-2 Full Pack, Isolated Tab", "src_description": "DIODE GEN PURP 600V 8A"}),
            ("local:mylib:SOT23", "Diodes", None, {"src_package": "TO-236-3, SC-59, SOT-23-3", "src_description": "DIODE ARRAY SCHOTTKY 30V SOT23"}),
            ("local:mylib:SMA", "Diodes", None, {"src_package": "DO-214AC, SMA", "src_description": "DIODE SCHOTTKY 40V 1A SMA"})):
        assert _notes(land, folder, kind, "XQ1", row=row) == [], (land, row)


@lite
def test_an_array_or_a_four_terminal_part_on_ones_own_two_pad_land_is_held(tmp_path):
    from ecadlib import messages as M
    lib = _own_library(tmp_path / "own", R2512="R_2512_6332Metric", R1206="R_1206_3216Metric")
    kelvin = {"src_package_said": "2512 (6332 Metric), 4 PC Pad", "src_description": "RES 0.01 OHM 1% 1W 2512"}
    array = {"src_package_said": "1206 (3216 Metric), Convex", "src_description": "RES ARRAY 4 RES 10K OHM 1206"}
    plain = {"src_package": "1206 (3216 Metric)", "src_description": "RES 10K OHM 1% 1/4W 1206"}
    got = _own_run(tmp_path / "run", lib, [("R1", "R2512", "XQ201", "RES 0.01 2512"), ("R2", "R1206", "XQ202", "RES 10K"), ("R3", "R1206", "XQ203", "RES 10K"),
                                          ("R4", "R2512", "XQ204", "RES 0.01 2512")], listed={"XQ201": kelvin, "XQ202": array, "XQ203": plain})
    for mpn, ready in (("XQ201", False), ("XQ202", False), ("XQ203", True), ("XQ204", True)):
        it = got[mpn]
        assert it["source"]["footprint"].startswith("local:saved:"), it["source"]
        assert (it["status"] == "ready") is ready, (mpn, it["hold_reasons"])
        assert ready or [M.explain(h)["code"] for h in it["hold_reasons"]] == ["librarian.not_two_pads"], (mpn, it["hold_reasons"])


@lite
def test_a_part_number_alone_never_releases_a_land_its_listing_refuses(tmp_path):
    # no footprint on the BOM: the part number says 0805, the listing says that its terminals are on the long sides
    for i, (package, ready) in enumerate((("Wide 0805 (2012 Metric), 0508", False), ("1206 (3216 Metric), 0612", False), ("0805 (2012 Metric)", True))):
        it = _bom_run(tmp_path / str(i), "R1,1,10k,,Yageo,RC0805FR-0710KL,RES,", package, "RES 10K OHM 1% 1/8W", "Yageo")
        assert it["source"]["footprint"] == "standard:Resistor_SMD:R_0805_2012Metric", it["source"]
        assert (it["status"] == "ready") is ready, (package, it["hold_reasons"])


def test_a_can_or_box_named_by_its_measurements_stays_confirmed():
    # 'Radial, Can' is where DigiKey files every can: refused as a chip's or an outline's case, no word against the can's own land
    can = 'mounting=Surface Mount | case=Radial, Can - SMD | size=0.248" Dia (6.30mm) | height=0.303" (7.70mm) | land=0.260" L x 0.260" W (6.60mm x 6.60mm)'
    row = {"src_package_said": "Radial, Can - SMD", "src_package_from": "digikey", "src_dims": can, "src_description": "CAP ALUM 100UF 20% 16V SMD"}
    assert L._search_confirms(row, "CP_Elec_6.3x7.7", False, "CP") and not L._search_confirms(row, "CP_Elec_8x10", False, "CP")
    st = {"footprint": {"source": "kicad:Capacitor_SMD:CP_Elec_6.3x7.7"}, "symbol": {"source": "kicad:Device:C_Polarized"}, "kind": "CP", "verify": []}
    ln = {"footprint": "CP_Elec_6.3x7.7", "mpn": "XQ16V100"}
    assert L.package_unconfirmed(st, _item("XQ16V100", "Maker", "Capacitors"), ln, row, "CP") is None
    assert "only this BOM says" in L.package_unconfirmed(st, _item("XQ16V100", "Maker", "Capacitors"), ln, dict(row, src_dims=""), "CP")


@lite
def test_a_four_terminal_resistor_filed_under_a_plain_size_is_held(tmp_path):
    # Vishay's WSK2512, Ohmite's LVK12: case and description are a plain chip's, only 'Number of Terminations' says four
    parts = (("WSK2512R0100FEA", "Vishay Dale", "2512", "RES 0.01 OHM 1% 1W 2512", "4", False), ("LVK12R010DER", "Ohmite", "1206", "RES 0.01 OHM 0.5% 1/2W 1206", "4", False),
             ("WSL2512R0100FEA", "Vishay Dale", "2512", "RES 0.01 OHM 1% 1W 2512", "2", True), ("CRCW120610K0FKEA", "Vishay Dale", "1206", "RES 10K OHM 1% 1/4W 1206", "", True))
    for i, (mpn, maker, size, words, ends, ready) in enumerate(parts):
        case = {"2512": "2512 (6332 Metric)", "1206": "1206 (3216 Metric)"}[size]
        for cell in (size, "") if mpn[0] in "WL" else (size,):
            it = _bom_run(tmp_path / f"{i}{cell}", f"R1,1,{'10k' if '10K' in words else '0.01'},{cell},{maker},{mpn},,", case, words, maker, more=[("Number of Terminations", ends)])
            assert (it["status"] == "ready") is ready, (mpn, cell, it["source"], it["hold_reasons"])
            assert ready or not cell or any("not the plain two-pad one ('Number of Terminations: 4')" in h for h in it["hold_reasons"]), (mpn, it["hold_reasons"])
    lib = _own_library(tmp_path / "own", R2512="R_2512_6332Metric")
    listed = {m: {"src_package": "2512 (6332 Metric)", "src_description": "RES 0.01 OHM 1% 1W 2512", "src_dims": f"terminations={n}"} for m, n in (("XQ205", "4"), ("XQ206", "2"))}
    got = _own_run(tmp_path / "run", lib, [("R1", "R2512", "XQ205", "RES 0.01 2512"), ("R2", "R2512", "XQ206", "RES 0.01 2512")], listed=listed)
    assert [got[m]["status"] == "ready" for m in listed] == [False, True], {m: got[m]["hold_reasons"] for m in listed}
    # a part of more pads than two is no two-pad land's, and an own land drawn with four pads is that part's
    assert L._search_refuses({"src_dims": "terminations=4"}, "SOIC-8_3.9x4.9mm_P1.27mm") == ""
    item, st = _item("XQ205", "Maker", "Resistors"), {"footprint": {"source": "local:mylib:RES_2512", "pads": 4}, "kind": "R", "verify": []}
    assert L.line_clashes(st, item, {"mpn": "XQ205"}, listed["XQ205"], "R") == []


def test_a_bare_sma_smb_or_smc_case_is_compared_but_no_land_is_taken_from_it():
    from ecadlib import bom_triage as BT, stdparts as SP
    from ecadlib.kicad_index import KiCadIndex
    ln = {"designator": "D1", "qty": "1", "value": "", "footprint": "SMA", "mpn": "XQ340", "manufacturer": "Maker"}
    bare = _Search("mouser", mpn="XQ340", manufacturer="Maker", package="SMB", description="Schottky Diodes & Rectifiers 3A 40V")
    full = _Search("digikey", mpn="XQ340", manufacturer="Maker", package="DO-214AA, SMB", description="DIODE SCHOTTKY 40V 3A")
    for provs, said in (([bare], "SMB"), ([bare, full], "DO-214AA, SMB"), ([full, bare], "DO-214AA, SMB")):
        row = BT.triage([ln], KiCadIndex([]), provs, None)[0]
        assert row["src_package"] == said, (said, row["src_package"])
        for land in ("local:mylib:SMA", "local:mylib:DO-214AC", "kicad:Diode_SMD:D_SMA", "standard:Diode_SMD:D_SMA"):
            assert any("part search package names D_SMB" in v for v in _notes(land, "Diodes", None, "XQ340", "Maker", row=row)), (land, said)
        for land in ("local:mylib:SMB", "kicad:Diode_SMD:D_SMB"):
            assert _notes(land, "Diodes", None, "XQ340", "Maker", row=row, footprint="SMB") == [], (land, said)
        assert L._search_confirms(row, "D_SMB", True, "D") and not L._search_confirms(row, "D_SMA", True, "D")
        assert (L.search_case(row) == "") is (said == "SMB")                              # who takes a land from it needs more
    assert SP.case_text("SMB") == "" and _notes("local:mylib:SMA_EDGE", "Connectors", None, "XQ341", row={"src_package": "SMA"}) == []


def test_a_tab_package_is_known_by_the_leads_its_listing_counts():
    # DigiKey counts the tab as a lead in the name ('TO-263-6'), KiCad does not (TO-263-5); 'Tab' makes it no case text
    from ecadlib import bom_triage as BT, part_lookup as S, search_land as SL
    row = lambda case, words="IC REG BUCK ADJ 3A": {"src_package": BT._case_text(case, words), "src_description": words, "src_dims": SL.dims_text(S.specs_from_pairs([("Package / Case", case)])["dims"])}
    five, two, small = "TO-263-6, D2PAK (5 Leads + Tab), TO-263BA", "TO-263-3, D\u00b2Pak (2 Leads + Tab), TO-263AB", "TO-252-3, DPAK (2 Leads + Tab), SC-63"
    for land, cell, right in (("TO-263-5_TabPin3", "TO-263-5", five), ("TO-263-2", "D2PAK", two), ("TO-252-2", "TO-252", small)):
        for case in (five, two, small):
            for src in (f"kicad:Package_TO_SOT_SMD:{land}", f"local:mylib:{land}"):
                st = {"footprint": {"source": src}, "symbol": {"source": "kicad:Device:X"}, "kind": None, "verify": [], "tried": []}
                it, ln = _item("XQ2596", "Maker", "ICs"), {"manufacturer": "Maker", "mpn": "XQ2596", "footprint": cell}
                clash = L.line_clashes(st, it, ln, dict(row(case), status="found"), None)
                assert clash == [] if case == right else any("part search package names TO-2" in v for v in clash), (src, case, clash)
            assert L._search_confirms(row(case), land, False, None) is (case == right), (land, case)
    assert not L._search_confirms(row("TO-252-6, DPAK (5 Leads + Tab)"), "TO-263-5_TabPin3", False, None)
    assert not L._search_confirms(row(five) | {"src_several": "yes"}, "TO-263-5_TabPin3", False, None)


def test_a_sot_land_is_compared_with_a_case_of_another_kind_of_outline():
    """One listing named two packages: its description 'TSOT23-8', which picks the table's land, and its case. A land
    built from the datasheet read was compared with such a case, a SOT's or a TO's own land from the table was not."""
    said = lambda land, case, folder="ICs", kind=None: _notes(f"standard:Lib:{land}", folder, kind, "XQ2143DJ", row={"src_package": case})
    for land, case, name in (("TSOT-23-8", "10-VFDFN Exposed Pad", "10-pin DFN"), ("TSOT-23-8", "28-VFQFN Exposed Pad", "28-pin QFN"),
                             ("TSOT-23-8", "6-UFBGA, WLCSP", "6-UFBGA"), ("SOT-23-5", "10-VFDFN Exposed Pad", "10-pin DFN"),
                             ("LFPAK56", "8-SOIC", "8-pin SO"), ("TO-92_Inline", "8-SOIC", "8-pin SO")):
        got = said(land, case)
        assert len(got) == 1 and f"the land built is {land} but the part search package names" in got[0] and name in got[0], (land, case, got)
    for land, case in (("TSOT-23-8", "SOT-23-8 Thin, TSOT-23-8"), ("SOT-23-5", "SC-74A, SOT-753"), ("SOT-23-5", "5-TSOP"),
                       ("SOT-23-6", '6-TSOP (0.059", 1.50mm Width)'), ("SOT-23-6", "6-TSOP"), ("SOT-363_SC-70-6", "6-TSSOP, SC-88, SOT-363"),
                       ("SOT-353_SC-70-5", "5-TSSOP, SC-70-5, SOT-353"), ("SC-74-6_1.55x2.9mm_P0.95mm", "6-TSOP, SC-74"),
                       ("LFPAK56", "SC-100, SOT-669"), ("SOT-89-3", "TO-243AA"), ("SOT-223", "TO-261-4, TO-261AA")):
        assert said(land, case) == [], (land, case)
    assert said("SOT-883", "3-XFDFN", "Transistors") == said("D_SOD-882", "2-XFDFN", "Diodes", "D") == []


# ------------------------------------------------------------------ P3: KiCad's one SMA land for a whole diode series

SERIES = "KiCad draws Diode:SS34 and its whole series on this one land"


def _pair(mpn, land, maker="", cell="", row=None, sym=None, src="kicad:Diode_SMD:"):
    st = {"footprint": {"source": src + land}, "symbol": {"source": f"kicad:Diode:{sym or mpn}"}, "hint_fp": f"Diode_SMD:{land}",
          "verify": [], "tried": []}
    return L.Run.diode_pair_doubt(L.Run, st, {"manufacturer": maker, "footprint": cell, "mpn": mpn}, dict({"src_mpn": mpn}, **(row or {})), mpn)


def test_kicads_own_pair_says_nothing_of_a_diode_sold_in_three_sizes():
    sma = {"src_package": "DO-214AC, SMA", "src_package_from": "digikey"}
    smc = {"src_package": "DO-214AB, SMC", "src_package_from": "digikey"}
    for maker in ("", "Vishay", "onsemi", "Taiwan Semiconductor"):
        for cell in ("", "D_SMA", "SMA"):
            for src in ("kicad:Diode_SMD:", "standard:Diode_SMD:"):
                assert SERIES in _pair("SS34", "D_SMA", maker, cell, src=src), (maker, cell, src)
                assert _pair("SS34", "D_SMA", maker, cell, sma, src=src) == "", (maker, cell, src)
                assert SERIES in _pair("SS34", "D_SMA", maker, cell, smc, src=src), (maker, cell, src)
                assert SERIES in _pair("SS34", "D_SMA", maker, cell, dict(sma, src_several="yes"), src=src), (maker, cell, src)
    assert "SMA, SMB or SMC" in _pair("SS210", "D_SMA", "onsemi")                    # KiCad's maker (wontop.com) is unknown
    assert _pair("SS34", "D_SMA", "", "SMA", {"src_description": "40V 3A SMA Schottky Diodes ROHS"}) == ""  # LCSC's words
    assert _pair("SS34", "D_SMA", "", "SMA", {"src_mpn": "SS34FA", "src_description": "40V 3A SMA Schottky Diodes ROHS"})   # another
    assert _pair("SMAJ58A", "D_SMA", "", "D_SMA") == "" and _pair("SMAJ12A", "D_SMA") == ""     # the series name says SMA
    assert _pair("SMBJ58A", "D_SMA", "", "D_SMA")                       # (package_clash holds it too: another series)
    assert _pair("BAT54", "D_SOD-123", "", "SOD-123") == ""             # no DO-214 land
    st = {"footprint": {"source": "kicad:Diode_SMD:D_SMC"}, "symbol": {"source": "kicad:Diode:SS34"}, "hint_fp": "Diode_SMD:D_SMA",
          "verify": [], "tried": []}
    assert L.Run.diode_pair_doubt(L.Run, st, {}, {}, "SS34") == ""      # not KiCad's pair: package_unconfirmed's question


def test_the_series_sentence_has_a_plain_message():
    from ecadlib import messages as M
    assert M.explain("verify: " + _pair("SS34", "D_SMA"))["code"] == "librarian.diode_series_land"


def _diode_run(folder, maker, cell, listed=None, mpn="SS34"):
    """SS34 through the librarian with KiCad's own pair (Diode:SS34 on D_SMA, Vishay's sheet) and what a search lists."""
    from unittest import mock
    from ecadlib import stdparts as SP
    from tests import test_librarian as TL
    sym = TL.ksym(mpn, ["1", "2"], "D", "Diode_SMD:D_SMA", "https://www.vishay.com/docs/88751/ss32.pdf", "40V 3A Schottky diode")
    sym = sym.replace('"P1"', '"K"').replace('"P2"', '"A"')
    folder.mkdir()
    with mock.patch.dict(TL.FOOTS, {f"Diode_SMD:{n}": SP.build(n)[0] for n in ("D_SMA", "D_SMC")}):
        http = TL.FakeHTTP({}, {f"Diode:{mpn}": sym})
    with mock.patch.object(L.T, "triage", _with(L.T.triage, listed or {})):
        items, _ = TL.run(folder, http=http, bom=HDR + f"D1,1,{mpn},{cell},{maker},{mpn},40V 3A Schottky diode,\n", sources=["kicad", "standard"])
    return next(iter(items.values()))


def _with(triage, more):
    return lambda *a, **k: [dict(r, **more) for r in triage(*a, **k)]


@lite
def test_ss34_is_never_released_on_kicads_word(tmp_path):
    one = {"src_mpn": "SS34", "src_package_from": "digikey"}
    several = {"src_makers": "onsemi; Vishay General Semiconductor; MDD", "src_several": "yes"}
    note = {"notes": "digikey: several makers sell SS34 in different cases (MDD: DO-214AC, SMA; onsemi: DO-214AB, SMC)"}
    for i, (maker, cell, listed, ready, filled) in enumerate((
            ("", "", {}, False, "Vishay"), ("", "D_SMA", {}, False, "Vishay"), ("Vishay", "D_SMA", {}, False, "Vishay"),
            ("onsemi", "D_SMA", {}, False, "onsemi"), ("onsemi", "", {}, False, "onsemi"),
            ("", "", several, False, ""), ("", "D_SMA", several, False, ""), ("", "D_SMA", note, False, ""),
            ("MDD", "D_SMA", dict(one, src_package="DO-214AC, SMA", src_manufacturer="MDD"), True, "MDD"))):
        it = _diode_run(tmp_path / str(i), maker, cell, listed)
        assert str(it["source"]["footprint"]) == "kicad:Diode_SMD:D_SMA" and it["source"]["symbol"] == "kicad:Diode:SS34", it["source"]
        assert (it["status"] == "ready") is ready, (maker, cell, listed, it["hold_reasons"])
        about = [h for h in it["hold_reasons"] if "footprint" in h or "package" in h]
        assert len(about) == (0 if ready else 1), (maker, cell, about)                       # held once, not twice
        par = {p["name"]: p["value"] for p in it["parameters"]}
        assert par.get("Manufacturer", "") == filled, (maker, cell, listed, par.get("Manufacturer"))


@lite
def test_what_confirms_kicads_diode_land_releases_the_part_in_a_whole_run(tmp_path):
    # the rule is asked once the sources are done; what lifted it in the KiCad source (#450) lifts it there too
    sma = {"src_mpn": "SS34", "src_package": "DO-214AC, SMA", "src_package_from": "digikey"}
    smc = {"src_mpn": "SS34", "src_package": "DO-214AB, SMC", "src_package_from": "digikey", "src_manufacturer": "onsemi"}
    for i, (mpn, maker, listed, land, ready) in enumerate((
            ("SS34", "", {}, "D_SMA", False), ("SS34", "", sma, "D_SMA", True), ("SS34", "", dict(sma, src_mpn="SS34FA"), "D_SMA", False),
            ("SS34", "onsemi", smc, "D_SMC", True), ("SS34", "", dict(smc, src_manufacturer=""), "D_SMA", False),   # (the listed land)
            ("SMAJ58A", "", {}, "D_SMA", True), ("SMBJ58A", "", {}, "D_SMA", False))):                          # the series name's case
        it = _diode_run(tmp_path / str(i), maker, "", listed, mpn)
        assert it["source"]["footprint"] == f"kicad:Diode_SMD:{land}" and (it["status"] == "ready") is ready, (mpn, maker, listed, it["source"], it["hold_reasons"])


# ------------------------------------------------------------------ REL-8: a package only EasyEDA's own label names

def _label_run(folder, line, label, row=None, sources=("kicad", "standard", "datasheet", "easyeda")):
    """One BOM line whose LCSC number is EasyEDA's recorded SOIC-8 (other pad sizes than the standard land), under `label`."""
    from unittest import mock
    from tests import test_librarian as TL
    mpn = line.split(",")[5] or "LM358"
    e = TL.ee_as(mpn, "C5423", TL.SOIC8)
    pd = e["result"]["packageDetail"]
    pd["title"] = pd["dataStr"]["head"]["c_para"]["package"] = e["result"]["dataStr"]["head"]["c_para"]["package"] = label
    sym = {"Amplifier_Operational:LM358": TL.ksym("LM358", [str(i) for i in range(1, 9)], desc="Dual op amp, DIP-8/SOIC-8")}
    folder.mkdir()
    with mock.patch.object(L.T, "triage", _with(L.T.triage, row or {})):
        items, _ = TL.run(folder, http=TL.FakeHTTP({"C5423": e}, sym), sources=list(sources),
                          bom="Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,LCSC Part Number,Description,Datasheet\n" + line + "\n")
    return next(iter(items.values()))


@lite
def test_a_standard_land_only_easyedas_label_chose_waits_for_a_person(tmp_path):
    from ecadlib import messages as M, release_check as RC
    label = "SOIC-8_L4.9-W3.9-P1.27-LS6.0-BL"
    listed = {"src_mpn": "LM358", "src_package": '8-SOIC (0.154", 3.90mm Width)', "src_package_from": "digikey"}
    for i, (line, row, held) in enumerate((
            ("U1,1,LM358,,,LM358,C5423,,", {}, True), ("U1,1,LM358,,ACME,LM358,C5423,,", {}, True),
            ("U1,1,LM358,,ACME,LM358,C5423,,", {"src_package": label, "src_package_from": "easyeda"}, True),
            ("U1,1,LM358,SOIC-8,ACME,LM358,C5423,,", {"src_mpn": "LM358", "src_description": "IC OPAMP GP 2 CIRCUIT 8SOIC"}, False),
            ("U1,1,LM358,,ACME,LM358,C5423,,", listed, False),
            ("U1,1,LM358DR,,Texas Instruments,LM358DR,C5423,,", {}, False))):
        it = _label_run(tmp_path / str(i), line, label, row)
        assert it["source"]["footprint"].endswith(":Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"), (line, it["source"])
        about = [v for v in it["verify"] if "only this BOM says which package" in v]
        assert bool(about) is held, (line, row, it["verify"])
        if held:
            assert it["status"] == "held" and len(about) == 1 and "EasyEDA's 'SOIC-8_L4.9" in about[0], it["hold_reasons"]
            assert M.explain("verify: " + about[0])["code"] == "librarian.package_unconfirmed"
            again = {"verify": list(about)}
            assert not RC.clear_doubts(again, dict(it["source"], symbol="kicad:Other:LM358"), ["symbol"]) and again["verify"]
            assert RC.clear_doubts(again, dict(it["source"], footprint="kicad:Package_SO:SOIC-8"), ["footprint"]) == about


@lite
def test_a_chip_whose_size_only_easyedas_label_gives_waits_too(tmp_path):
    import json
    from pathlib import Path as _P
    from tests import test_librarian as TL
    e = json.loads((_P(__file__).parent / "fixtures" / "easyeda_live" / "C3018562.json").read_text(encoding="utf-8"))
    pd = e["result"]["packageDetail"]
    para = e["result"]["dataStr"]["head"]["c_para"]
    pd["title"] = pd["dataStr"]["head"]["c_para"]["package"] = para["package"] = "C0805"
    para["Manufacturer Part"] = e["result"]["title"] = "ZZC104K5X"
    para["Manufacturer"] = "ACME"
    head = "Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,LCSC Part Number,Description,Datasheet\n"
    for i, (cell, desc, held) in enumerate((("", "CAP CER 0.1UF 50V X7R", True), ("0805", "CAP CER 0.1UF 50V X7R", False),
                                            ("", "CAP CER 0.1UF 50V X7R 0805", False))):
        (tmp_path / str(i)).mkdir()
        items, _ = TL.run(tmp_path / str(i), TL.FakeHTTP({"C3018562": e}), sources=["easyeda", "standard"],
                          bom=head + f"C1,1,100nF,{cell},ACME,ZZC104K5X,C3018562,{desc},\n")
        it = next(iter(items.values()))
        said = [v for v in it["verify"] if "EasyEDA's 'C0805'" in v]
        assert it["source"]["footprint"] == "standard:Capacitor_SMD:C_0805_2012Metric" and bool(said) is held, (cell, desc, it["verify"])


# ---------------------------------------------------------------- the datasheet's own words (#467) in the app's second step
def test_the_apps_second_step_asks_the_datasheet_it_has_already_downloaded():
    # it looked in a folder of its own, asked the maker's site again, and held a part its sheet confirms: no network here
    from tests import test_audit1221_app_route as A, test_crosscheck as TC
    pins = "Pin Functions\nPIN NAME DESCRIPTION\n" + "\n".join(f"{p['num']} {p['name']} function" for p in A.TD.GOOD["pins"])
    for says, status in (("16-pin VQFN exposed pad (3 mm x 3 mm)", "ready"), ("16-pin TSSOP", "held")):
        pdf = A._pdf("Buck converter\nOrdering information\nXYZ500PW " + says, pins, "Package outline")
        with A.app(A.BUCK, pdf, TC.first(), None, TC.check_answer()) as a:          # no listing: only the sheet can say it
            a.click()
            it = a.read()
            assert it["source"]["footprint"].startswith("datasheet:") and it["status"] == status, (says, A._holds(it))
            assert any(t.startswith("package: ") and "by the datasheet's own text" in t for t in it["librarian"]["tried"]), says


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1221_package_checks"]))
