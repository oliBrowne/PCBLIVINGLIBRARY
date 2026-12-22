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
                                     "8-TSSOP", "8-WSON (3x3)", "SOT-23-8"),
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
        "TSSOP-16_4.4x5mm_P0.65mm": ("16-TSSOP (0.173\", 4.40mm Width)", "16-HTSSOP", "16-TSSOP", "TSSOP16", "16-SSOP (0.173\", 4.40mm Width)",
                                     "16-SSOP", "SOP65P640X120-16N"),
        "SOIC-8_3.9x4.9mm_P1.27mm": ("8-SOIC (0.154\", 3.90mm Width)", "8-SOP", "SO-8", "SOP8_150mil", "8-SO", "SOIC-8-N",
                                     "8-SOIC (0.154\", 3.90mm Width) Exposed Pad", "8-SOIC / 8-TSSOP"),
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
    # a three-lead read gives either spacing of its leads (0.95 or 1.9); a pin count may count the exposed pad
    assert _read_notes(dict(_spec("SOT-23"), pitch=1.9), row={"src_description": "TRANS NPN 40V 1A TO-236AB"}, kind="Q") == []
    assert _read_notes(dict(QFN16, pin_count=17), row={"src_package": "16-VFQFN Exposed Pad"}) == []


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
    pdf = _pdf([f"{line.split(',')[5]} 3 A buck converter\nAvailable in 16-pin VQFN (RGT) and TSSOP (PW)", pins,
                "RGT0016C VQFN - 1 mm max height package outline\n16 pins 0.5 pitch 3.0 x 3.0 exposed pad 1.68 x 1.68"] +
               ([addendum] if addendum else []))
    http = TB.PdfHTTP({url: pdf})
    api = TC.API(lambda k, m, b: TC.first() if k == "read" else TC.check_answer())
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


@lite
def test_a_read_of_another_packages_page_is_never_released(tmp_path):
    for i, (line, addendum, want) in enumerate((
            ("U1,1,TPS62130,QFN-16,Texas Instruments,TPS62130PWR,Buck converter", "", "package code 'PW'"),
            ("U1,1,XYZ500,QFN-16,ACME,XYZ500X,Buck converter TSSOP-16", "", "BOM description names a 16-pin TSSOP"),
            ("U1,1,TPS99130,QFN-16,ACME,TPS99130PWR,Buck converter", TABLE, "ordering table (page 4)"),
            ("U1,1,TPS99130,QFN-16,ACME,TPS99130RGTR,Buck converter QFN-16", TABLE, ""),
            ("U1,1,TPS62130,QFN-16,Texas Instruments,TPS62130RGTR,Buck converter 16-VQFN", "", ""))):
        d = tmp_path / str(i)
        d.mkdir()
        it = _read_run(d, line, addendum)
        assert str(it["source"]["footprint"]).startswith("datasheet:"), it["source"]
        if want:
            assert it["status"] == "held" and any(want in h for h in it["hold_reasons"]), (line, it["hold_reasons"])
        else:
            assert it["status"] == "ready", (line, it["hold_reasons"])


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1221_package_checks"]))
