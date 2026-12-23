"""KiCad's land for a sister part (998 replay 2026-12-22): PCA9306DP1,125 was built on the symbol PCA9306DP and its land,
"ready", though NXP's ordering table lists PCA9306DP as SOT505-1 (4.9 mm over the leads) and PCA9306DP1 as SOT505-2
(4.0 mm). DigiKey calls both '8-TSSOP'. Rows as the PDF's text layer prints them.
Plain functions: python3 -m tests.run_all test_sister_part_land_1222"""
from ecadlib import librarian as L, messages as M, package_text as PX
from tests.fixtures_lite import lite
from tests.test_datasheet_reading_1019 import _placed_pdf

NXP = """3 Ordering information
Type number Topside Package
mark Name Description Version
XCA9306D XCA9306 SO8 plastic small outline package; 8 leads; body width 3.9 mm SOT96-1
XCA9306DC1[1] P06 VSSOP8 plastic very thin shrink small outline package; 8 leads;
body width 2.3 mm
SOT765-1
XCA9306DP 306P TSSOP8[3] plastic thin shrink small outline package; 8 leads;
body width 3 mm
SOT505-1
XCA9306DP1[4] 306T TSSOP8 plastic thin shrink small outline package; 8 leads;
body width 3 mm; lead length 0.5 mm
SOT505-2
XCA9306GF[5] 06 XSON8 extremely thin small outline package; no leads; 8 terminals;
Table 1. Ordering information
[1] Same footprint and pinout as the Texas Instruments part. SOT999-1
3.1 Ordering options
XCA9306DP XCA9306DP,118 TSSOP8 Reel 13" Q1/T1
XCA9306DP1 XCA9306DP1,125 TSSOP8 Reel 7" Q3/T4"""


def test_two_types_of_one_sheet_with_different_outlines():
    got = PX.sister_outlines([NXP], "XCA9306DP", "XCA9306DP1,125")
    assert got and got["theirs"] == "SOT505-1" and got["ours"] == "SOT505-2" and got["page"] == 1, got
    assert PX.sister_outlines([NXP], "XCA9306DP", "XCA9306DP1")["ours"] == "SOT505-2"
    assert PX.sister_outlines([NXP], "XCA9306D", "XCA9306DP,118")["ours"] == "SOT505-1"


def test_a_suffix_that_only_packs_the_part_or_a_row_not_there_says_nothing():
    for name, mpn in (("XCA9306DP", "XCA9306DP,118"), ("XCA9306DP1", "XCA9306DP1,125"), ("XCA9306DP", "XCA9306DP"),
                      ("XCA9306DP", "XCA9306DPQ"),      # a suffix the table does not print
                      ("XCA9306DP", "XCA9306GF"),       # its row prints no outline (the next line with one is a footnote's)
                      ("XCA9306", "XCA9306DP1")):       # the symbol's name is the family's, no type of its own
        assert PX.sister_outlines([NXP], name, mpn) is None, (name, mpn)
    same = "ABC1234D SO8 plastic small outline package SOT96-1\nABC1234D1 SO8 plastic small outline package SOT96-1\n" + "x" * 200
    assert PX.sister_outlines([same], "ABC1234D", "ABC1234D1") is None
    # one says the outline without its version number: not another outline
    bare = same.replace("ABC1234D SO8 plastic small outline package SOT96-1", "ABC1234D SO8 plastic SOT96")
    assert PX.sister_outlines([bare], "ABC1234D", "ABC1234D1") is None


def test_a_makers_drawing_code_per_part():
    ti = "PACKAGE OPTION ADDENDUM\nOrderable Device Status Package Type Package Drawing Pins Qty\n" \
         "TPX3700DDC ACTIVE SOT-23 DDC 6 3000 RoHS\nTPX3700DDCR ACTIVE SOT-23 DDC 6 3000 RoHS\n" \
         "TPX3700DDCR2 ACTIVE WSON DSE 6 3000 RoHS\n" + "x" * 200
    assert PX.sister_outlines([ti], "TPX3700DDC", "TPX3700DDCR") is None
    got = PX.sister_outlines([ti], "TPX3700DDC", "TPX3700DDCR2")
    assert got and (got["theirs"], got["ours"]) == ("DDC", "DSE"), got


def _finish(tmp_path, monkeypatch, text, name="XCA9306DP", mpn="XCA9306DP1,125", **more):
    folder = tmp_path / "sheets"
    folder.mkdir(exist_ok=True)
    if text:
        (folder / (mpn + ".pdf")).write_bytes(_placed_pdf([(40, 800 - 14 * i, ln) for i, ln in enumerate(text.splitlines())]))
    monkeypatch.setattr(L.Run, "library_symbol_check", lambda self, *a: None)
    run = L.Run.__new__(L.Run)
    run.http, run.reader, run.rules, run.out = None, None, {"datasheet": {"folder": str(folder), "pad_drawing_check": "off"}}, tmp_path / "out"
    run._kicad_args = (None, None)
    land = "Package_SO:TSSOP-8_3x3mm_P0.65mm"
    st = {"symbol": {"source": "kicad:Interface:" + name}, "footprint": {"source": "kicad:" + land}, "hint_fp": land,
          "kicad_pair": land, "tried": [], "verify": [], "review": [], "found": {}, **more}
    run.finish_part(st, {"name": mpn, "footprint": {"ref": "", "kicad": ""}, "symbol": {"ref": ""},
                         "parameters": [{"name": "Manufacturer Part Number", "value": mpn}]}, {"mpn": mpn}, {}, None)
    return st["verify"]


@lite
def test_the_part_is_held_and_the_line_says_both_types(tmp_path, monkeypatch):
    got = _finish(tmp_path, monkeypatch, NXP)
    assert len(got) == 1 and "SOT505-1" in got[0] and "SOT505-2" in got[0], got
    said = M.explain(got[0])
    assert said["code"] == "librarian.sister_land" and "XCA9306DP " in said["text"] and "SOT505-2" in said["text"], said
    assert M.explain("verify: " + got[0])["code"] == "librarian.sister_land"


@lite
def test_no_hold_without_the_sister_or_its_land(tmp_path, monkeypatch):
    assert not _finish(tmp_path, monkeypatch, None)                              # no PDF on hand
    assert not _finish(tmp_path, monkeypatch, NXP, mpn="XCA9306DP,118")          # the same type on a reel
    assert not _finish(tmp_path, monkeypatch, NXP, footprint={"source": "kicad:Package_SO:MSOP-8_3x3mm_P0.65mm"})   # another
    assert not _finish(tmp_path, monkeypatch, NXP, footprint={"source": "datasheet:https://x.example/a.pdf"})     # land
