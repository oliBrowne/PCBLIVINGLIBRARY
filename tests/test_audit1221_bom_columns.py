"""Code audit 2026-12-21, group bom-columns: which column of a BOM means what, and what counts as a part number.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_bom_columns"""
import contextlib
import io
import json
import time

from ecadlib import bom_triage as BT, librarian as L, release_check as RC
from tests.fixtures_lite import lite

KIBOM = "Row,Description,Part,References,Value,Footprint,Quantity Per PCB,Status,Datasheet\n"


def _read(tmp_path, text, name="bom.csv"):
    p = tmp_path / name
    p.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return BT.read_bom(p)


def _plan(tmp_path, text):
    """The offline librarian's plan for a BOM: {name: (status, part number, value, land, reasons)}."""
    bom = tmp_path / "bom.csv"
    bom.write_text(text, encoding="utf-8")
    L.run(bom, out=tmp_path / "lib", sources=["standard"], offline=True, cache=tmp_path / "cache", log=lambda *a, **k: None)
    out = {}
    for i in json.loads((tmp_path / "lib" / "plan.json").read_text(encoding="utf-8")):
        par = {p["name"]: p["value"] for p in i.get("parameters", [])}
        out[i["name"]] = (i["status"], par.get("Manufacturer Part Number", ""), par.get("Value", ""),
                          str((i.get("source") or {}).get("footprint") or "").split(":")[-1],
                          " | ".join(str(x) for x in i.get("hold_reasons") or []))
    return out


# ------------------------------------------------------------------ BOM-15 / P1: a word or a mark is no part number

def test_what_is_no_part_number():
    none = ["", " ", "C", "R", "LED", "Fuse", "Polyfuse", "C_Polarized", "D_Zener", "D_Schottky", "Q_NPN_BEC", "Device:D_Zener",
            "FerriteBead_Small", "R-RESCUE-LION2CELL01C", "Conn_01x03", "HEADER_2x03_PARALLEL", "USB_C_Receptacle_USB2.0",
            "Res1", "Cap Pol1", "Header 3", ",", ".", "/", "*", "_", "same", "ditto", "std", "unknown", "stock", "Digikey", "LCSC",
            "yes", "OK", "TRUE", "TBD?", "#N/A", "#REF!", "#NAME?", "#DIV/0!", "#VALUE!", "#BEZUG!", "N/A", "TBD", "-", "generic",
            "0603", "1206", "R_0603", "C0402_1005Metric", "1608Metric", "SMD0603", "D_SMA", "CP_Elec_6.3x7.7", "SOT-23", "SOT23",
            "Capacitor_SMD:CP_Elec_6.3x7.7", "L_Bourns-SRN4018", "SOIC-8_3.9x4.9mm_P1.27mm", "TSOT-23-5"]
    assert [c for c in none if not BT.no_part_number(c)] == []
    real = ["LM358", "2N7002", "1N4148", "BC847", "SS34", "M7", "D882", "L96", "L7987", "CAP1206", "CAP1188", "SW-420", "SMA6J48CA",
            "SMBJ5.0A", "LED2001PHR-4A", "BGA2869,115", "TO220-SET", "RAK3172", "ESP32-WROOM-32", "ESP-12E", "TYPE-C-31-M-12",
            "744043100", "0022232021", "5010", "1715721", "RC0603FR-0710KL", "0603B152K500NT", "R1206-10K", "XC7A35T-1CSG324C",
            "B2B-XH-A(LF)(SN)", "DE1205-10", "CR0603-JW-103ELF", "MAX232ESE+", "MT48LC16M16A2TG-7E:D"]
    assert [(c, BT.no_part_number(c)) for c in real if BT.no_part_number(c)] == []


@lite
def test_a_word_or_a_mark_in_the_part_number_cell_is_left_out_and_kept_as_the_library_reference(tmp_path):
    for cell in ["D_Zener", "Polyfuse", "same", "#N/A", "1206", "D_SMA", "Diode_SMD:D_SMA", "TBD?"]:
        lines, _ = _read(tmp_path, f"Designator,Value,Footprint,MPN,Description\nD1,SMBJ5.0A,D_SMA,{cell},Zener diode\n")
        assert lines[0].get("mpn", "") == ("SMBJ5.0A" if cell == "#N/A" else "") and repr(cell) in lines[0]["bom_note"], (cell, lines)
        #                                  (a lookup that broke is an empty cell: the Value names the part)
    lines, _ = _read(tmp_path, "Designator,Value,Footprint,MPN\nD1,SMBJ5.0A,D_SMA,D_Zener\nR1,10k,0603,\"#REF!\"\n")
    assert lines[0]["libref"] == "D_Zener" and not lines[1].get("libref"), lines      # a mark names no symbol either
    lines, _ = _read(tmp_path, "Designator,Value,Footprint,MPN,LibRef\nD1,SMBJ5.0A,D_SMA,D_Zener,Zener5V\n")
    assert lines[0]["libref"] == "Zener5V" and "D_Zener" in lines[0]["bom_note"], lines  # the BOM's own one stays
    # an ordinary number beside it, a DNP mark, a maker's name and Altium's second number read as before
    lines, _ = _read(tmp_path, "Designator,Value,Footprint,MPN\nD1,SS34,D_SMA,SS34\nR1,10k,0603,DNP\nR2,10k,0603,Panasonic\n")
    assert lines[0]["mpn"] == "SS34" and "bom_note" not in lines[0] and lines[1]["dnp"] is True, lines
    assert "a maker's name or a label" in lines[2]["bom_hold"], lines
    lines, _ = _read(tmp_path, "Designator,Value,Footprint,Manufacturer Part Number,Manufacturer Part Number 2,Manufacturer 2\n"
                               "D1,,D_SMA,D_Schottky,SS34,Vishay\n")
    assert (lines[0]["mpn"], lines[0]["manufacturer"], lines[0]["libref"]) == ("SS34", "Vishay", "D_Schottky"), lines


@lite
def test_a_part_with_a_word_as_its_number_is_held_as_with_an_empty_cell(tmp_path):
    # each of these was released with the word, the mark or the land's name as its Manufacturer Part Number
    head = "Designator,Value,Footprint,MPN,Description\n"
    rows = [("F1", "1A", "Fuse_1206_3216Metric", "Fuse"), ("C1", "10uF", "CP_EIA-3216-18_Kemet-A", "Tantalum capacitor")]
    for ref, val, fp, desc in rows:
        for cell in ["", ",", "unknown", "Digikey", "TRUE", "#N/A", "TBD?", "1206", "SMD", fp]:
            got = _plan(tmp_path, head + f"{ref},{val},{fp},{cell},{desc}\n")
            assert [v[:2] for v in got.values()] == [("held", "")], (ref, cell, got)
            said = repr(cell) if ref == "F1" and cell in ("1206", "SMD", fp) else "Manufacturer Part Number is empty"
            assert said in list(got.values())[0][4], (ref, cell, got)      # what was typed is quoted
    # the plain resistor and capacitor beside them are generic parts: released, and with no word as their number
    got = _plan(tmp_path, head + "R1,10k,R_0603_1608Metric,R,Resistor\nC2,100nF,C_0603_1608Metric,SMD,Ceramic capacitor\n")
    assert sorted(v[:3] for v in got.values()) == [("ready", "", "100nF"), ("ready", "", "10k")], got


@lite
def test_a_word_in_the_part_number_cell_holds_and_is_quoted(tmp_path):
    # review 2026-12-22: with a library reference on the line, 'Tantalum' was dropped with a note and the part released
    # as a plain ceramic; a true number with no digit was held as "is empty"
    head = "Designator,Value,Footprint,Manufacturer Part Number,LibRef\n"
    held = {"C": ["Tantalum", "Trimmer", "Polymer", "Cap Pol1", "Array", "any tantalum", "1206", "same", "SOT-23"],
            "R": ["Thermistor", "Potentiometer", "MELF", "Shunt", "Fuse", "ditto", "Capacitor"]}
    plain = {"C": ["", "-", "n/a", "generic", "std", "Capacitor", "CAP", "C", "Device:C", "SMD", "0603", "#N/A", "ANY (within parameters)"],
             "R": ["", "-", "N/A", "Generic", "standard", "RES", "Resistor", "Res1", "R_US", "unknown", "R0603"]}
    lib = {"C": "CAP", "R": "RES"}
    land = {"C": "C_0603_1608Metric", "R": "R_0603_1608Metric"}
    for want, words in (("held", held), ("ready", plain)):
        rows = {f"{k}{i}": (f"{k}{i}", f"{i}{'nF' if k == 'C' else 'k'}", land[k], w, lib[k])
                for k, ws in words.items() for i, w in enumerate(ws, 11)}
        got = {v[2]: v for v in _plan(tmp_path, head + "".join(",".join(r) + "\n" for r in rows.values())).values()}
        for ref, value, _, word, _ in rows.values():
            assert got[value][:2] == (want, ""), (ref, word, got[value])
            assert want == "ready" or repr(word) in got[value][4] and ("any" in word or "is empty" not in got[value][4]), (ref, word, got[value])
    # a second line of the same part says it: the first line's empty cell does not hide it
    got = _plan(tmp_path, head + "C1,10uF,C_1206_3216Metric,,CAP\nC2,10uF,C_1206_3216Metric,Tantalum,CAP\n")
    assert [v[0] for v in got.values()] == ["held"] and "'Tantalum'" in list(got.values())[0][4], got
    # a true number with no digit: held, quoted; one with a digit is read
    got = _plan(tmp_path, head + "J1,SMA,SMA_Edge,CON-SMA-EDGE-S,CONN\nU1,LDO,SOT-23-5,XC6206P332MR,LDO\n")
    said = {v[1] or n: v for n, v in got.items()}
    assert "'CON-SMA-EDGE-S'" in said["SMA"][4] and "Part Number is empty" not in said["SMA"][4], got
    assert "XC6206P332MR" in said, got
    # a fiducial needs no number: whatever is typed there does not hold it
    item = {"name": "FID", "parameters": [], "description": "Fiducial", "symbol": {}, "footprint": {}, "mpn_cell": ["NOTAPART-Fiducial"]}
    held = lambda i: [x for x in RC.check_item(i, tmp_path)[0] if "NOTAPART-Fiducial" in str(x)]
    assert held(item) and not held({**item, "no_bom_part": "fiducial marker: copper only"}), RC.check_item(item, tmp_path)


@lite
def test_kiboms_part_column_is_the_symbols_name(tmp_path):
    # KiBoM writes the schematic symbol's name under 'Part' (bb5f5828f7: symbol AOZ1280CI, the part is an ME3121AM6G)
    text = KIBOM + ("1,Zener diode,D_Zener,D10,SMBJ5.0A,D_SMA,1,,~\n2,Resistor,R,R1 R2,10k,R_0603_1608Metric,2,,~\n"
                    "3,Resistor,R,R3,4k7,R_0603_1608Metric,1,,~\n4,Unpolarized capacitor,C,C1,100nF,C_0603_1608Metric,1,,~\n"
                    "5,Polarized capacitor,C_Polarized,C2,10uF,C_1206_3216Metric,1,,~\n"
                    "6,Buck converter,AOZ1280CI,U1,ME3121AM6G,SOT-23-6,1,,~\n7,ESD diode,USBLC6-2SC6,U2,USBLC6-2SC6,SOT-23-6,1,,~\n"
                    "8,Buck,LMR51430,U3,LMR51430 500kHz,SOT-23-6,1,,~\n")
    lines, mapping = _read(tmp_path, text)
    assert mapping.get("libref") == "Part" and "mpn" not in mapping, mapping
    assert [l.get("mpn") or "" for l in lines] == ["SMBJ5.0A", "", "", "", "", "ME3121AM6G", "USBLC6-2SC6", "LMR51430"], lines
    assert [l["libref"] for l in lines][:6] == ["D_Zener", "R", "R", "C", "C_Polarized", "AOZ1280CI"], lines
    got = _plan(tmp_path, text)
    ready = sorted((v[2], v[1], v[3]) for v in got.values() if v[0] == "ready" and v[3][:2] in ("R_", "C_"))
    assert ready == [("100nF", "", "C_0603_1608Metric"), ("10k", "", "R_0603_1608Metric"), ("4k7", "", "R_0603_1608Metric")], got
    assert not any(v[0] == "ready" and v[2] in ("SMBJ5.0A", "10uF", "ME3121AM6G") for v in got.values()), got


@lite
def test_a_part_column_of_part_numbers_is_still_read_and_loses_to_every_other_number_column(tmp_path):
    lines, mapping = _read(tmp_path, "Designator,Part,Value,Footprint\nU1,LM358DR,,SOIC-8\nQ1,BC847,,SOT-23\nD1,LED,red,0603\n")
    assert mapping["mpn"] == "Part" and [l.get("mpn") or "" for l in lines] == ["LM358DR", "BC847", ""], lines
    for h in ["manf#", "Manf PN", "Mfr_PN", "Part #", "Part No", "Mfg Part Num", "MANUFACTURER #", "MPN", "PartNumber"]:
        lines, mapping = _read(tmp_path, f"Description,Part,References,Value,Footprint,{h}\n"
                                         "Unpolarized capacitor,C_Small,C1,100nF,C_0603_1608Metric,CL10B104KB8NNNC\n")
        assert mapping["mpn"] == h and lines[0]["mpn"] == "CL10B104KB8NNNC", (h, mapping, lines)
    lines, mapping = _read(tmp_path, "Designator,Value,Footprint,Part,Manufacturer Ref,Manufacturer\nC1,10uF,1206,10uF,TAJA106K016RNJ,AVX\n")
    assert (mapping["mpn"], lines[0]["mpn"]) == ("Manufacturer Ref", "TAJA106K016RNJ"), (mapping, lines)


@lite
def test_a_number_in_an_unread_column_beside_kiboms_part_holds_the_line(tmp_path):
    # the word under 'Part' counted as the line's part number, so the tantalum under PARTNO was never looked at
    for word in ["C", "C_Small", "Cap", "Capacitor", "C_Polarized"]:
        lines, _ = _read(tmp_path, "Part,References,Value,Footprint,PARTNO\n"
                                   f"{word},C1,100uF,C_1206_3216Metric,TAJA107K006RNJ\n")
        assert not lines[0].get("mpn") and "reads like a part number" in str(lines[0].get("bom_hold")), (word, lines)


@lite
def test_two_columns_for_one_field_that_disagree_hold_the_line(tmp_path):
    # the first of the two was released with nothing said; 28015d7876 (Altium): Value 2.2uF, Comment 0.1uF on one line
    pairs = [("Value", "Value"), ("Old Value", "New Value"), ("Value", "Value 2"), ("Original Value", "Value"), ("Value", "Was"),
             ("Value Rev A", "Value Rev B"), ("Value", "Now"), ("Value", "Comment")]
    for a, b in pairs:
        text = f"Designator,{a},{b},Footprint,Description\nR1,10k,47k,0603,chip resistor\nR2,22k,22k,0603,chip resistor\n"
        got = {v[2]: v for v in _plan(tmp_path, text).values()}
        assert sorted(v[0] for v in got.values()) == ["held", "ready"] and got["22k"][0] == "ready", (a, b, got)
        why = next(v for v in got.values() if v[0] == "held")[4]
        assert "'10k'" in why and "'47k'" in why, (a, b, why)
    for a, b in [("Footprint", "Footprint"), ("Old Footprint", "New Footprint")]:
        got = _plan(tmp_path, f"Designator,Value,{a},{b}\nR1,10k,0402,0805\nR2,22k,0603,R_0603_1608Metric\n")
        assert {v[2]: v[0] for v in got.values()} == {"10k": "held", "22k": "ready"}, (a, b, got)
    # no other value: an empty cell, a count under 'Rev B', a rating or a remark under Comment, one part's two names; and a
    # column the rules name
    text = "Designator,Value,Rev B,Comment,Footprint\nR1,10k,1,1%,0603\nR2,22k,2,pull-up,0603\nC1,100nF,,16V,0402\n"
    assert [v[0] for v in _plan(tmp_path, text).values()] == ["ready"] * 3
    lines, _ = _read(tmp_path, "Designator,Value,Value 2,Footprint\nU1,LM358,LM358DR,SOIC-8\n")
    assert not lines[0].get("bom_hold"), lines
    # real files (246 lines were held for these): the second column says the same another way, or nothing about the land;
    # WEBENCH's attributes are two fields; and two that do clash, from f16847a254 and 358b15c327
    same = [("SOP65P490X110-8N", "VSSOP-8 Texas Instruments"), ("Capacitor_SMD:C_0402_1005Metric", "402"), ("DM3CS-SF", "None"),
            ("USB_C_Receptacle_HRO_TYPE-C-31-M-12", "SMD"), ("QFN50P500X500X100-33N-D", "VQFN-32-EP(5x5)"), ("SOT-23-6", "SOT-23-6L"),
            ("SOT-23", "SMD,2.9x1.3mm"), ("SOIC127P600X175-8N", "SOIC127P600X175-8L"), ("PinHeader_1x02_P2.54mm_Vertical", "-")]
    clash = [("Inductor_SMD:L_0402_1005Metric", "SMD,4.5x4.1mm"), ("D_SOD-123", "SMA(DO-214AC)"), ("201", "0402"), ("SOIC-8", "SOT-23")]
    for a, b in same + clash:
        lines, _ = _read(tmp_path, f"Designator,Value,Package,PACKAGE\nX1,abc,{a},\"{b}\"\n")
        assert bool(lines[0].get("bom_hold")) == ((a, b) in clash), (a, b, lines)
    lines, _ = _read(tmp_path, "Part,Attribute 1 Value,Attribute 2 Value\nGRM188R71H104KA93D,100nF,0.28Ohm\nRC0603FR-0710KL,10k,1%\n")
    assert not any(l.get("bom_hold") for l in lines), lines
    lines, _ = _read(tmp_path, "Qty,Value,Device,Package,Parts,VALUE\n1,AP2112K-3.3V,AP2112K-3.3V,SOT23-5,VREG,3.3V\n"
                               "1,1N4148WS,DIODE,SOD-323,D1,250mA/100V\n1,100R,R,0603,R1,33R\n")
    assert [bool(l.get("bom_hold")) for l in lines] == [False, False, True], lines
    (tmp_path / "b.csv").write_text("Designator,Old Value,New Value,Footprint\nR1,10k,47k,0603\n", encoding="utf-8")
    lines, _ = BT.read_bom(tmp_path / "b.csv", columns={"value": "New Value"})
    assert (lines[0]["value"], lines[0].get("bom_hold")) == ("47k", None), lines


@lite
def test_an_order_number_among_symbol_names_is_kept_or_named(tmp_path):
    # KiBoM's 'Part' holds R and C, and here and there the order number: it was dropped and the part released without it
    base = KIBOM + "1,Resistor,R,R1,1k,R_0603_1608Metric,1,,~\n2,Capacitor,C,C1,1uF,C_0603_1608Metric,1,,~\n"
    good = [("R9", "RC0603FR-0722KL", "22k", "R_0603_1608Metric"), ("C9", "C0805C104K5RACTU", "100nF", "C_0805_2012Metric"),
            ("C8", "GRM188R71C224KA01D", "0.22uF", "C_0603_1608Metric")]
    for ref, number, value, land in good:
        lines, _ = _read(tmp_path, base + f"3,x,{number},{ref},{value},{land},1,,~\n")
        assert lines[2].get("mpn") == number and not lines[2].get("bom_hold"), (number, lines[2])
    named = [("U1", "TPS7A2033PDBVR", "3V3 LDO", "SOT-23-5"), ("R9", "RC0603FR-0747KL", "4k7", "R_0603_1608Metric"),   # another value
             ("R9", "RC0805FR-0722KL", "22k", "R_0603_1608Metric")]                                               # another size
    for ref, number, value, land in named:
        lines, _ = _read(tmp_path, base + f"3,x,{number},{ref},{value},{land},1,,~\n")
        assert not lines[2].get("mpn") and number in str(lines[2].get("bom_hold")), (number, lines[2])
    lines, _ = _read(tmp_path, base + "3,Buck converter,AOZ1280CI,U1,ME3121AM6G,SOT-23-6,1,,~\n")       # a symbol another part uses
    assert lines[2].get("mpn") == "ME3121AM6G" and not lines[2].get("bom_hold"), lines[2]                # drew: the Value's


@lite
def test_an_order_number_in_the_value_cell_is_the_part_number_or_is_named(tmp_path):
    # 613 lines in 42 of 2,802 real files have it there: held as "Manufacturer Part Number is empty", or released without the number
    head = "Designator,Value,Footprint,MPN\n"
    got = _plan(tmp_path, head + "R1,RC0603FR-0722KL,R_0603_1608Metric,\nC1,0.1uF - CC0805KRX7R9BB104,C_0805_2012Metric,TBD\n"
                                 "C2,1uF,C_0603_1608Metric,\nJ1,USB4105-GF-A,USB_C_Receptacle_GCT_USB4105,\n")
    ready = sorted((v[1], v[2], v[3]) for v in got.values() if v[0] == "ready")
    assert ready == [("", "1uF", "C_0603_1608Metric"), ("CC0805KRX7R9BB104", "0.1uF", "C_0805_2012Metric"),
                     ("RC0603FR-0722KL", "22kΩ", "R_0603_1608Metric")], got
    assert "the Value says 'USB4105-GF-A'" in got["USB4105-GF-A"][4], got      # (a connector's Value may be what is plugged in)
    for ref, value, land in [("R1", "RC0603FR-0722KL", "R_0402_1005Metric"), ("R1", "10k RC0603FR-0722KL", "R_0603_1608Metric"),
                             ("C1", "0.1uF tantalum CC0805KRX7R9BB104", "C_0805_2012Metric"), ("C1", "RC0603FR-0722KL", "0603")]:
        lines, _ = _read(tmp_path, head + f"{ref},{value},{land},\nR2,10k,R_0603_1608Metric,\n")
        assert not lines[0].get("mpn") and lines[0]["value"] == value, lines      # another size, value, build or kind
        got = _plan(tmp_path, head + f"{ref},{value},{land},\nR2,10k,R_0603_1608Metric,\n")
        assert [v[2] for v in got.values() if v[0] == "ready"] == ["10k"], got
    lines, _ = _read(tmp_path, head + "R1,RC0603FR-0722KL,R_0603_1608Metric,DNP\nR2,10k,R_0603_1608Metric,\n")
    assert lines[0].get("mpn") != "RC0603FR-0722KL", lines                         # a mark in the cell stays read as one


# ------------------------------------------------------------------ BOM-5 / U7: KiCad's PCB editor writes 'Designation'

KPCB = '"Id";"Designator";"Footprint";"Quantity";"Designation";"Supplier and ref";\n'


@lite
def test_kicads_pcb_editor_bom_has_its_values_under_designation(tmp_path):
    text = KPCB + ('1;"R1,R2";"R_0603_1608Metric";2;"10k";;;\n2;"C1";"C_0402_1005Metric";1;"100nF";;;\n'
                   '3;"J1";"PinHeader_1x04_P2.54mm_Vertical";1;"Conn_01x04";;;\n4;"SW1";"SW_SPST";1;"Right angle Tact button";;;\n')
    lines, mapping = _read(tmp_path, text)
    assert mapping["value"] == "Designation" and [l["value"] for l in lines][:3] == ["10k", "100nF", "Conn_01x04"], (mapping, lines)
    got = _plan(tmp_path, text)
    ready = sorted((v[2], v[1], v[3]) for v in got.values() if v[0] == "ready")
    assert ready == [("100nF", "", "C_0402_1005Metric"), ("10k", "", "R_0603_1608Metric")], got


@lite
def test_designation_is_the_value_only_when_it_holds_values(tmp_path):
    for head, cells in [("On Board Designation", ["R1", "C1,C2", "U1"]),                    # 88ef3fbfe7: the designators
                        ("Désignation", ["Résistance", "Condensateur", "Régulateur"]),      # French: a description
                        ("Designation", ["R1", "C1", "U1"]),
                        ("Designation", ["pull-up of the reset pin", "decoupling of U1, close to it", "the main 3.3 V supply here"])]:
        rows = "".join(f'{r};1;0603;"{c}"\n' for r, c in zip(("R1", "C1", "U1"), cells))
        lines, mapping = _read(tmp_path, f"Designator;Quantity;Footprint;{head}\n{rows}")
        assert "value" not in mapping, (head, cells, mapping)
    rows = "R1;1;0603;10k;4k7\nC1;1;0603;100nF;1uF\n"                                       # a Value column wins
    for h in ("Value", "Val", "Comment"):
        lines, mapping = _read(tmp_path, f"Designator;Quantity;Footprint;Designation;{h}\n{rows}")
        assert mapping["value"] == h and [l["value"] for l in lines] == ["4k7", "1uF"], (mapping, lines)
    lines, mapping = _read(tmp_path, "Reference;Designation;Vmag\nHD 95086;XO-5;7.4\nWASP-166;HR 472;9.4\nPSR B0633+17;WASP-63;8.1\n")
    assert "value" not in mapping, mapping                                                  # a star catalogue


# ------------------------------------------------------------------ U6: a run says which columns it read

@lite
def test_a_run_says_which_columns_it_read(tmp_path):
    bom = tmp_path / "bom.csv"
    bom.write_text("Ref,Comment,Qty,Tolerance,PartNo,Empty,Unit Price\nR1,10k,1,1%,,,0.01\nU1,LM358,1,,A1,,0.30\n", encoding="utf-8")
    said = []
    L.run(bom, out=tmp_path / "lib", sources=["standard"], offline=True, cache=tmp_path / "cache", log=lambda m="", *a, **k: said.append(str(m)))
    said = [m for m in said if "columns" in m]
    assert len(said) == 1 and said[0].startswith("  BOM: ") and len(said[0]) < 300, said      # ("  BOM:": shown on a terminal)
    for t in ("designator from Ref", "value from Comment", "quantity from Qty", "part number from Comment on 1 line", "no footprint column", "used for checks only: Tolerance, PartNo, Unit Price"):
        assert t in said[0], (t, said)
    assert "Empty" not in said[0], said


@lite
def test_a_rescued_symbol_and_a_row_id_do_not_make_two_lines_different(tmp_path):
    # 58c99ac0c4: 'C' beside 'C-RESCUE-..'; 999cdf9909: Id 22 beside 27. The same part, held as "described differently"
    head = "Id,Designator,Value,Footprint,LibPart\n"
    for a, b in [("Device:C", "SOLARMINIBAT01A-rescue:C-RESCUE-SOLARMINIBAT01A"), ("C", "C-SOLARMINIBAT01A-rescue"), ("C_Small", "Device:C")]:
        got = _plan(tmp_path, head + f"22,C1,100nF,0603,{a}\n27,C2,100nF,0603,{b}\n")
        assert [v[0] for v in got.values()] == ["ready"], (a, b, got)
    for a, b in [("C", "CP-RESCUE-BOARD"), ("C", "C_Polarized-board-rescue")]:                  # another symbol, rescued or not
        got = _plan(tmp_path, head + f"22,C1,100nF,0603,{a}\n27,C2,100nF,0603,{b}\n")
        assert [v[0] for v in got.values()] == ["held"], (a, b, got)
    got = _plan(tmp_path, "Id,Designator,Value,Footprint\nSM11,C1,100nF,0603\nSM12,C2,100nF,0603\n")      # a house number is no row number
    assert [v[0] for v in got.values()] == ["held"], got


@lite
def test_the_line_about_the_columns_stays_short_and_plain(tmp_path):
    heads = [f"Extra {n}" for n in range(1, 30)]
    lines, mapping = _read(tmp_path, "Designator,Value,Footprint,MPN," + ",".join(heads) + "\nU1,LM358,SOIC-8,LM358DR," + ",".join("x" * 29) + "\n")
    said = BT.columns_note(lines, mapping)
    assert "Extra 8" in said and "Extra 9" not in said and "and 21 more" in said and "\n" not in said, said
    lines, mapping = _read(tmp_path, 'Designator,Value,"Part\x1b[31m\nNumber",Footprint\nU1,LM358,LM358DR,SOIC-8\n')
    assert "\x1b" not in BT.columns_note(lines, mapping), BT.columns_note(lines, mapping)


# ------------------------------------------------------------------ BOM-7: of two columns that fit, the one whose cells do

@lite
def test_the_column_whose_cells_look_like_the_field_is_read(tmp_path):
    # DigiKey's cart export (7 public BOMs): the empty 'Customer Reference' was read, 'Reference Designator' was not
    head = "Index,Quantity,Part Number,Manufacturer Part Number,Description,Customer Reference,Reference Designator,Backorder\n"
    for cust in ("", "My resistor"):
        lines, mapping = _read(tmp_path, head + f'1,2,1276-1188-1-ND,CL21B225KPFNNNE,CAP CER 2.2UF 10V X7R 0805,{cust},"C1, C2",0\n'
                                                f"2,1,311-20.0KCRCT-ND,RC0805FR-0720KL,RES SMD 20K OHM 1% 1/8W 0805,{cust},R1,0\n")
        assert mapping["designator"] == "Reference Designator" and [l["designator"] for l in lines] == ["C1, C2", "R1"], (cust, mapping, lines)
    lines, mapping = _read(tmp_path, "Reference Designator,Description,Manufacturer Part Number,Refdes\nD30 D31,rectifier,1N5408,\nQ1,FET,2N7000,Mosfet2\n")
    assert mapping["designator"] == "Reference Designator" and lines[0]["designator"] == "D30 D31", (mapping, lines)      # 342d1d24a9
    lines, mapping = _read(tmp_path, "Ref,Part Name,Part,Value\nU1,Op amp,LM358DR,\nU2,Microcontroller,STM32F103C8T6,\n")
    assert mapping["mpn"] == "Part" and [l["mpn"] for l in lines] == ["LM358DR", "STM32F103C8T6"], (mapping, lines)
    lines, mapping = _read(tmp_path, "Designator,Value,Footprint,Package\nR1,10k,,0603\nR2,1k,,0402\n")                   # an empty column
    assert mapping["footprint"] == "Package" and [l["footprint"] for l in lines] == ["0603", "0402"], (mapping, lines)


@lite
def test_a_column_that_fits_by_its_header_and_its_cells_stays(tmp_path):
    lines, mapping = _read(tmp_path, "Reference,Value,Refdes\nR1,10k,R9\nTP_5V,x,TP2\n")
    assert mapping["designator"] == "Reference", mapping
    lines, mapping = _read(tmp_path, "Designator,MPN,Part Number\nU1,,100-0001\nU2,,100-0002\n")     # an empty MPN column: the
    assert mapping["mpn"] == "MPN" and not any(l.get("mpn") for l in lines), (mapping, lines)        # maker's number is not known
    lines, mapping = _read(tmp_path, "Designator,MPN,Part Number\nU1,RC0603FR-0710KL,100-0001\nU2,any,100-0002\nU3,any,100-0003\n")
    assert mapping["mpn"] == "MPN", mapping
    lines, mapping = _read(tmp_path, "Designator,Value,Manufacturer,Vendor,Description,Notes\nR1,10k,,Digi-Key,,see U3\n")
    assert not lines[0].get("manufacturer") and not lines[0].get("description"), (mapping, lines)
    lines, mapping = _read(tmp_path, "Designator,Value,Supplier and ref\nTP_5V,x,C1525\nJ_PWR,x,C2286\nR1,10k,C1091\n")
    assert mapping["designator"] == "Designator", mapping
    p = tmp_path / "own.csv"
    p.write_text("Customer Reference,Reference Designator,MPN\nmine,R1,RC0603FR-0710KL\nmine,R2,RC0603FR-071KL\n", encoding="utf-8")
    lines, mapping = BT.read_bom(p, columns={"designator": "Customer Reference"})                    # the user's word wins
    assert mapping["designator"] == "Customer Reference", mapping


@lite
def test_the_designators_of_both_sides_of_the_board_are_read(tmp_path):
    for a, b in (("topDesignator", "bottomDesignator"), ("Top Designator", "Bottom Designator")):    # JLCPCB's BOM tool
        lines, mapping = _read(tmp_path, f'Comment,{a},{b},Footprint\n1uF,"C72,C82","C11,C14",C_0402\n10k,,R5,R_0402\n4k7,R6,,R_0402\n')
        assert [BT.count_refs(l["designator"]) for l in lines] == [4, 1, 1], lines
        assert mapping["designator"] == f"{a} + {b}" and not any(l.get("other_cells") for l in lines), (mapping, lines)


@lite
def test_designators_in_a_column_that_is_not_read_are_said(tmp_path):
    import contextlib, io
    def said(text):
        e = io.StringIO()
        with contextlib.redirect_stderr(e):
            _read(tmp_path, text)
        return e.getvalue()
    two = "Designator,Value,Footprint,,Designator,Value,Footprint\nR1,10k,0603,,R10,100R,0805\nC1,100nF,0603,,C10,1uF,0805\n,,,,C11,10uF,1206\n"
    assert "column 5 (Designator) holds 3 designators that no line of the BOM has (C10, C11, R10 ...)" in said(two), said(two)
    assert "holds" not in said("Designator,Value,Refs\nR1,10k,R1\nC1,100nF,C1\n")                    # a copy of the ones read
    assert "holds" not in said("Designator,Value,Rev\nR1,10k,A1\nC1,100nF,B2\n")


# ------------------------------------------------------------------ BOM-9: a second choice is not the part, money no value

@lite
def test_an_alternates_column_is_not_the_part_number(tmp_path):
    for alt in ("Alternate Part Number", "Alt MPN", "MPN ALT", "Second Source Part Number", "2nd MPN", "Substitute Part Number", "Replacement MPN"):
        lines, mapping = _read(tmp_path, f"Designator,Value,Footprint,{alt}\nC1,10uF,1206,TAJA106K016RNJ\n")
        assert "mpn" not in mapping and "reads like a part number" in lines[0]["bom_hold"], (alt, mapping, lines)
        lines, mapping = _read(tmp_path, f"Designator,{alt},Manufactuer Primary Part Number\nU1,LM358ADR,LM358DR\n")      # 415afce487
        assert lines[0]["mpn"] == "LM358DR", (alt, mapping, lines)
    lines, mapping = _read(tmp_path, "Designator,MPN,Alternate Manufacturer\nU1,LM358DR,Onsemi\n")
    assert "manufacturer" not in mapping, mapping


@lite
def test_the_makers_number_column_stays_while_it_holds_one_number(tmp_path):
    # review 2026-12-22: '-' or 'Generic' on the resistors above, and 'MMBT3904' of 'Part Name' was released for the
    # MMBT3904LT1G of 'Mfg PN' (BAT54 for a BAT54S, two diodes in one body)
    rows = "R1,10k,0603,{0},RES-10K-0603\nR2,1k,0603,{0},RES-1K-0603\nC1,100nF,0402,{0},CAP-100N-0402\nD1,Schottky,SOT-23,\"BAT54S,215\",BAT54\n"
    for h in ["Mfg PN", "Manf PN", "Manf. Part No", "Maker Part Number", "Manufacturer Ref", "Mfr_PN"]:
        for name in ["Part Name", "Part No", "Article Number", "Part"]:
            for none in ["-", "Generic", "n/a"]:
                lines, m = _read(tmp_path, f"Ref,Value,Footprint,{h},{name}\n" + rows.format(none))
                assert m["mpn"] == h and lines[3]["mpn"] == "BAT54S,215", (h, name, none, m, lines)
    # a column with no number at all still gives way to one with numbers
    lines, m = _read(tmp_path, "Ref,Value,Footprint,Mfg PN,Part Number\nU1,LDO,SOT-23-5,-,XC6206P332MR\nU2,LDO,SOT-23-5,-,AP2112K-3.3TRG1\n")
    assert m["mpn"] == "Part Number" and lines[0]["mpn"] == "XC6206P332MR", (m, lines)


@lite
def test_an_empty_lcsc_column_does_not_take_the_alternates(tmp_path):
    lines, m = _read(tmp_path, "Ref,Value,Footprint,LCSC Part Number,Alternate LCSC Part Number\nR1,10k,0603,,C25804\nR2,1k,0603,,C21190\n")
    assert m.get("lcsc") != "Alternate LCSC Part Number" and not any(x.get("lcsc") for x in lines), (m, lines)
    lines, m = _read(tmp_path, "Ref,Value,Footprint,LCSC,LCSC Part Number\nR1,10k,0603,,C25804\n")     # an ordinary pair
    assert [x.get("lcsc") for x in lines] == ["C25804"], (m, lines)


@lite
def test_an_old_or_another_part_number_is_not_the_part_number(tmp_path):
    for h in ["Old Part Number", "Original Part Number", "Other Part Number", "Previous MPN", "Former Part Number"]:
        lines, m = _read(tmp_path, f"Ref,Value,Footprint,{h},Manf PN\nU1,LDO,SOT-23-5,AP2112K-3.3TRG1,XC6206P332MR\n")
        assert m["mpn"] == "Manf PN" and lines[0]["mpn"] == "XC6206P332MR", (h, m, lines)
        lines, m = _read(tmp_path, f"Ref,Value,Footprint,{h}\nR1,10k,0603,ERA-3AEB103V\n")     # alone: said, and held
        assert "mpn" not in m and "ERA-3AEB103V" in str(lines[0].get("bom_hold")), (h, m, lines)
    lines, m = _read(tmp_path, "Ref,Value,Footprint,Original Manufacturer Part Number\nU1,LDO,SOT-23-5,XC6206P332MR\n")
    assert lines[0]["mpn"] == "XC6206P332MR", (m, lines)                                        # the maker's own


def test_a_column_of_money_is_not_the_value():
    for h in ("Insurance Value (pc)", "Value (USD)", "Total Value", "Customs Value", "Stock Value", "Order value"):       # f340671942
        assert "value" not in BT.map_headers(["Designator", h]), h
    for h in ("Value", "Val", "Component Value", "Part Value", "Value (ohm)", "Nominal Value", "Comment"):
        assert BT.map_headers(["Designator", h]).get("value") == h, h


# ------------------------------------------------------------------ BOM-12: the separator under notes

NOTES = "".join(f"Note {n}: check the {w} before the board goes out\n" for n, w in enumerate(["jumper", "crystal", "USB plug", "fuse", "wiring"] * 5))


@lite
def test_the_separator_is_found_under_a_page_of_notes(tmp_path):
    for sep in ("\t", "|", ";", ","):
        body = "\n".join(sep.join(r) for r in (["Designator", "Value", "Package", "Quantity"], ["R1", "10k", "0603", "1"], ["C1", "100nF", "0402", "1"]))
        for notes in (NOTES, NOTES.replace(":", ",")):                         # (a comma in every note: two "cells" a line)
            lines, mapping = _read(tmp_path, notes + body + "\n", "bom.txt")
            assert set(mapping) == {"designator", "value", "footprint", "qty"} and [l["designator"] for l in lines] == ["R1", "C1"], (sep, mapping, lines)
            assert [l["footprint"] for l in lines] == ["0603", "0402"], (sep, lines)


@lite
def test_a_markdown_table_reads_without_its_rule(tmp_path):
    text = "# Annotated BOM\n\n" + NOTES + "\n| Designator | Quantity | Value | Footprint |\n| ---------- | :------: | ----- |---:|\n" \
           "| C1, C2 | 2 | .1uF | 0603 |\n| R1 | 1 | 10k | 0603 |\n"
    lines, mapping = _read(tmp_path, text, "bom.md")
    assert [(l["designator"], l["value"]) for l in lines] == [("C1, C2", ".1uF"), ("R1", "10k")], (mapping, lines)


def _said(tmp_path, text, name):
    """(lines, mapping, what the terminal says)"""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        lines, mapping = _read(tmp_path, text, name)
    return lines, mapping, err.getvalue()


@lite
def test_every_markdown_table_is_read_by_its_own_header(tmp_path):
    # d8d3c5f9ec: the table of rejected parts was read under the first table's headers, and its MMBT3904 released
    main = ("# JLCPCB BOM\n\n## Locked LCSC (do not substitute without a decision)\n\n| Designator | MPN | LCSC | Notes |\n|---|---|---|---|\n"
            "| U1 | `LM358DR` | C7950 | opamp, dual |\n| Q1 | 2N7002 | C8545 | |\n\n")
    lines, m, said = _said(tmp_path, main + "## Rejected auto-matches (do not re-accept)\n\n| Designator | Bad match | Why |\n|---|---|---|\n"
                           "| Q9 | MMBT3904 | wrong pinout |\n\n## THT\n\n| LCSC | Designator | Part |\n|---|---|---|\n| C2316 | J1 | B2B-XH-A |\n\n"
                           "## Locked decisions\n\n| Decision | Choice |\n|---|---|\n| MCU | RP2040 |\n", "bom.md")
    assert [(x["designator"], x["mpn"], x["lcsc"]) for x in lines] == [
        ("U1", "LM358DR", "C7950"), ("Q1", "2N7002", "C8545"), ("J1", "B2B-XH-A", "C2316")], lines
    assert "Rejected auto-matches" in said and "'Decision | Choice'" in said, said
    for h in ["Do not use", "Not fitted", "Alternatives", "DNP parts", "Not in the BOM, and why", "Old parts (rev A)", "Substitutes",
              "Rejected\n\n### Transistors"]:
        lines, m, said = _said(tmp_path, main + f"## {h}\n\n| Ref | Part |\n|---|---|\n| Q9 | MMBT3904 |\n", "bom.md")
        assert [x["designator"] for x in lines] == ["U1", "Q1"] and "was not read" in said, (h, lines, said)
    for h in ["Connectors", "Power stage", "Passives (no substitution)", "Parts to place by hand"]:                  # the board's own
        lines, m, said = _said(tmp_path, main + f"## {h}\n\n| Ref | Part |\n|---|---|\n| Q9 | MMBT3904 |\n", "bom.md")
        assert [x["designator"] for x in lines] == ["U1", "Q1", "Q9"] and "not read" not in said, (h, lines, said)
    # one table alone is what was given to read, whatever stands above it
    lines, m, said = _said(tmp_path, "## Alternatives\n\n| Ref | Part |\n|---|---|\n| Q9 | MMBT3904 |\n", "bom.md")
    assert [x["mpn"] for x in lines] == ["MMBT3904"], lines


@lite
def test_a_file_of_very_many_tables_is_refused_at_once(tmp_path):
    table = "\n| Ref | Value | Footprint |\n|---|---|---|\n| R{0} | 10k | R_0603 |\n"
    lines, _ = _read(tmp_path, "# Board\n" + "".join(table.format(i) for i in range(1, 13)), "bom.md")
    assert [l["designator"] for l in lines] == [f"R{i}" for i in range(1, 13)], lines
    start = time.process_time()
    try:
        _read(tmp_path, "# Board\n" + "".join(table.format(i) for i in range(1, 6000)), "bom.md")
        raise AssertionError("6000 tables were read, each by its own header")
    except ValueError as e:
        assert "5999 tables in one file" in str(e), e
    assert time.process_time() - start < 20


@lite
def test_a_second_table_on_a_sheet_is_read_by_its_own_header(tmp_path):
    first = "Designator,Qty,Value,Footprint\nR1,1,10k,0603\n"
    lines, _, said = _said(tmp_path, first + "Designator,Value,Qty,Footprint\n\"R9,R10\",33k,2,0805\n", "bom.csv")
    assert [(x["designator"], x["value"], x["qty"], x["footprint"]) for x in lines] == [("R1", "10k", "1", "0603"), ("R9,R10", "33k", "2", "0805")]
    lines, _, said = _said(tmp_path, first + "Connectors,,,\nRef,Manufacturer Part Number,Manufacturer,\nJ1,B2B-XH-A,JST,\n", "bom.csv")
    assert (lines[-1]["mpn"], lines[-1]["manufacturer"]) == ("B2B-XH-A", "JST"), lines
    lines, _, said = _said(tmp_path, first + first + "R2,1,22k,0603\n", "bom.csv")                 # the same header again
    assert [x["value"] for x in lines] == ["10k", "10k", "22k"] and not said, (lines, said)
    lines, _, said = _said(tmp_path, first + "Not fitted:,,,\n" + first.replace("10k", "47k"), "bom.csv")
    assert [x["value"] for x in lines] == ["10k"] and "'Not fitted:'" in said, (lines, said)
    # 212994967d: the blank attributes of a symbol ('RefDes', 'Value') made the row of U1 a header, and U2 and Y1 were lost
    lines, _, said = _said(tmp_path, "Reference,Value,Qty,REFDES,VALUE\nR1,10k,1,,\nU1,TCAN1042DRQ1,1,RefDes,Value\nU2,LM393,1,,\n", "bom.csv")
    assert [(x["designator"], x["value"], x.get("bom_hold")) for x in lines] == [("R1", "10k", None), ("U1", "TCAN1042DRQ1", None),
                                                                                ("U2", "LM393", None)], (lines, said)
    lines, _, said = _said(tmp_path, "Comment,Description,Designator,Footprint,LibRef\nKiCad-Logo,Desc,\"REF**,\",KiCad-Logo_5mm,LibRef\n"
                                     "10k,Desc,\"R2,R1,\",R_0805_2012Metric,LibRef\n", "bom.csv")                  # 93b18f946a
    assert (lines[-1]["value"], lines[-1]["footprint"]) == ("10k", "R_0805_2012Metric"), (lines, said)


@lite
def test_a_markdown_rule_makes_the_bar_the_separator(tmp_path):
    # 9fc2f7e5c0: a cell that quotes 'Comment,Designator,Footprint,...' made the comma the separator of the whole file
    lines, _, said = _said(tmp_path, "| Check | Detail |\n|---|---|\n| Header | Comment,Designator,Footprint,JLCPCB Part # |\n\n"
                           "| Designators | Value on the board | KiCad footprint |\n|:---|---:|---|\n| R1,R2 | **10k** | R_0603_1608Metric |\n", "v.md")
    assert [(x["designator"], x["value"], x["footprint"]) for x in lines] == [("R1,R2", "10k", "R_0603_1608Metric")], (lines, said)
    lines, _, _ = _said(tmp_path, "Designator,Value,Notes\nR1,10k,see | a | b\n---,---,---\nR2,22k,\n", "bom.csv")      # a CSV stays one
    assert [x["value"] for x in lines] == ["10k", "22k"], lines


@lite
def test_an_ordinary_files_separator_stays(tmp_path):
    for text in ("Designator,Value,Description\nR1,10k,RES; 1%; 0603\nR2,1k,RES; 1%; 0603\n",
                 "Designator;Value;Description\nR1;4,7k;RES 1%, 0603\nR2;1,5k;RES 1%, 0603\n",
                 'Designator\tValue\tDescription\n"R1, R2, R3"\t10k\tRES, 1%, 0603\n"R4, R5, R6"\t1k\tRES, 1%, 0603\n',
                 "Comment,Designator,Footprint\n100nF,C1|C2|C3,0402\n1uF,C4|C5|C6,0402\n10k,R1|R2|R3,0402\n"):
        lines, mapping = _read(tmp_path, text)
        assert {"designator", "value"} <= set(mapping) and lines[0]["value"] in ("10k", "4,7k", "100nF"), (text, mapping, lines)


# ------------------------------------------------------------------ small items: headers that say what they are, and what is left out is said

@lite
def test_eagles_own_partlist_has_its_designators_under_part(tmp_path):
    # f840ed9a93: 'JTAG' and 'SUPPLY9' are EAGLE designators too: the header says what 'Part' is, not four cells of five
    lines, mapping = _read(tmp_path, "Part,Value,Device,Package,Library,Sheet\nJTAG,,20021221-00010C4LF,20021221-00010C4LF,fci,1\n"
                                     "U2,23K256-I/SN,23K256-I/SN,SOIC127P600X175-8N,23K256-I_SN,1\nSUPPLY9,MAIN,AK500/2,AK500/2,con-ptr500,1\n")
    assert mapping["designator"] == "Part" and "mpn" not in mapping and [l["designator"] for l in lines] == ["JTAG", "U2", "SUPPLY9"], (mapping, lines)
    lines, mapping = _read(tmp_path, "Part,Value,Device,Package,MPN\nJTAG,,PINHD-2X5,2X05,\nAUDIO,,MAX98357,TQFN-16,MAX98357AETE+T\n")
    assert (mapping["designator"], mapping["mpn"]) == ("Part", "MPN"), mapping
    lines, mapping = _read(tmp_path, "Part,Description,Device\nLM358DR,op amp,A1\nSTM32F103C8T6,MCU,A2\n")
    assert mapping["mpn"] == "Part", mapping


@lite
def test_part_beside_a_part_number_column_holds_the_designators(tmp_path):
    # a04868de17: 'Part' (C1, C2 ...) beside 'Part#', and one slip in a Value (L3 1uF) threw the whole column out
    rows = "".join(f"C{i},{i}nF,{i},CL10B{i}4KB8NNNC\n" for i in range(1, 9)) + "L1,68uH,1,SLF7045T-680\nL2,10uH,1,SLF7045T-100\nL3,1uF,1,SLF7045T-1R0\n"
    lines, m = _read(tmp_path, "Part,Value,Amount,Part#\n" + rows)
    assert (m.get("designator"), m.get("mpn")) == ("Part", "Part#") and [x["designator"] for x in lines][-3:] == ["L1", "L2", "L3"], (m, lines)
    # shelf labels beside other kinds of values are no designators
    lines, m = _read(tmp_path, "Loc,Value,Amount,Part#\nC3,10k,1,RC0603FR-0710KL\nC4,100nF,2,CL10B104KB8NNNC\nR1,1uF,3,CL10A105KB8NNNC\nR2,1k,1,RC0603FR-071KL\n")
    assert "designator" not in m, m


@lite
def test_loc_holds_designators_only_when_it_does(tmp_path):
    lines, mapping = _read(tmp_path, 'Type,loc,Part Number\nResistor,"R3,R9,R18",RC1206FR-071RL\nResistor,R244,ERJ-M1WSF10MU\n')      # 7bb1c793ac
    assert mapping.get("designator") == "loc" and lines[0]["designator"] == "R3,R9,R18", (mapping, lines)
    lines, mapping = _read(tmp_path, "Type,loc,Part Number\nResistor,A12,RC1206FR-071RL\nResistor,C3,ERJ-M1WSF10MU\n")                # shelves
    assert "designator" not in mapping, mapping


def test_a_country_or_a_pin_count_is_no_quantity():
    for h in ("Country", "Country of Origin", "pin_count", "Pin Count", "Accessory_count", "Pad count"):
        assert "qty" not in BT.map_headers(["Designator", h]), h
    for h in ("Count", "Qty", "Quantity", "Part count", "Amount"):
        assert BT.map_headers(["Designator", h]).get("qty") == h, h


@lite
def test_a_chinese_encoded_csv_is_refused_with_the_encoding_named(tmp_path):
    text = "器件名称,安装位置,元件规格\n电阻器,R1,阻值一百\n电容器,C1,容值一百\n"
    try:
        lines, mapping = _read(tmp_path, text.encode("gb18030"))
        raise AssertionError(f"read: {mapping} {lines}")
    except BT.NotABom as e:
        assert "UTF-8" in str(e) + e.hint, (str(e), e.hint)


@lite
def test_a_row_with_text_only_in_an_unread_column_is_said(tmp_path):
    import contextlib, io
    e = io.StringIO()
    with contextlib.redirect_stderr(e):
        lines, _ = _read(tmp_path, "Designator,Value,Footprint,PARTNO\nR1,10k,0603,\n,,,LM358DR\n")
    assert len(lines) == 1 and "1 row(s) have text only in columns that were not read" in e.getvalue(), (lines, e.getvalue())


@lite
def test_a_linked_cell_is_read_as_its_text(tmp_path):
    """Code audit 2026-12-22: 196 lines of 5 real parts lists give the LCSC number as a Markdown link
    ('[C307331](https://www.lcsc.com/product-detail/C307331.html)'): it was dropped, and a linked part number was
    looked up with its brackets."""
    text = """| Ref | Value | Footprint | MPN | LCSC | Datasheet |
|---|---|---|---|---|---|
| R1 | 10k | 0603 | [RC0603FR-0710KL](https://x.example/a) | [C98220](https://lcsc.com/p/C98220.html) | [sheet](https://x.example/r(1).pdf) |
| C1 | 100nF | [0402](https://x.example/0402) | CL05B104KO5NNNC | [LCSC](https://www.lcsc.com/product-detail/C1525.html) | |
| C2 | 100nF | 0402 | CL05B104KO5NNNC | [shop](https://x.example/C1525) | |
"""
    r1, c1, c2 = _read(tmp_path, text, "bom.md")[0]
    assert (r1["mpn"], r1["lcsc"], r1["datasheet"]) == ("RC0603FR-0710KL", "C98220", "https://x.example/r(1).pdf"), r1
    assert (c1["footprint"], c1["lcsc"]) == ("0402", "C1525"), c1
    assert "lcsc" not in c2 and c2["lcsc_invalid"] == "shop", c2     # not LCSC's shop: that number is no LCSC number


@lite
def test_a_shop_address_gives_its_lcsc_number(tmp_path):
    pages = {"https://www.lcsc.com/product-detail/C49257102.html?s_z=n_C1234": "C49257102",
             "https://www.lcsc.com/product-detail/MLCC_TDK-C4532X7R1C226MT000N_C342632": "C342632",
             "https://jlcpcb.com/partdetail/YAGEO-CC0603KRX7R8BB104/C92490": "C92490",
             "https://datasheet.lcsc.com/lcsc/2110151630_XKB-Connectivity-XKTF-015-N_C381082.pdf": "C381082",
             "https://www.lcsc.com/search?q=C5199872": "C5199872",
             "https://www.lcsc.com/": None, "https://lcsc.com.example/C98220": None}
    for url, code in pages.items():
        ln = _read(tmp_path, f"Designator,Value,Footprint,MPN,LCSC\nR1,10k,0603,RC0603FR-0710KL,{url}\n")[0][0]
        assert ln.get("lcsc") == code, (url, ln)
