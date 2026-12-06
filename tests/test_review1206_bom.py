"""Findings of the 2026-12-06 full code review, BOM side (r2_bom: B1 / F1, B2 partial, B3 / F3, B4 / F4, B5 / F6, F9).
Plain functions, no pytest needed: python3 -m tests.run_all test_review1206_bom"""
import json
from pathlib import Path

from ecadlib import bom_inputs as BI, bom_triage as BT, librarian as L, mpn_decode as MD, stdparts as SP
from tests.fixtures_lite import lite

BIN = Path(__file__).parent / "fixtures" / "bom_inputs"
PN = "TAJA106K016RNJ"                     # a tantalum: never the ceramic chip its value and footprint would give


def _read(tmp_path, text, name="bom.csv"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    lines, _ = BT.read_bom(p)
    return lines


def _plan(tmp_path, text):
    """The offline librarian's plan for a BOM: [(status, name, failures)]."""
    bom = tmp_path / "bom.csv"
    bom.write_text(text, encoding="utf-8")
    L.run(bom, out=tmp_path / "lib", sources=["standard"], offline=True, cache=tmp_path / "cache", log=lambda *a, **k: None)
    plan = json.loads((tmp_path / "lib" / "plan.json").read_text(encoding="utf-8"))
    return [(i["status"], i.get("name", ""), " | ".join(str(x) for x in (i.get("release_check") or {}).get("failures") or []))
            for i in plan]


def _held(line):
    return "reads like a part number" in str(line.get("bom_hold") or "")


# ------------------------------------------------------------------ B1: a part number in a column no field reads

@lite
def test_b1_any_header_holds_a_part_number_in_an_unread_column(tmp_path):
    # the 11-25 fix asked for a header naming a part number: 48 of the reviewer's 53 headers released the tantalum
    for h in ["Manufacturer Ref", "Mfr Ref", "Manufacturer Reference", "Artikelnummer", "Bestellnummer", "Teilenummer",
              "Référence", "Referencia", "Codice", "Supplier Ref", "Alternate", "Alternative", "Second Source",
              "Substitute", "Equivalent", "Component", "Model", "Series", "Spec", "Typ", "Bezeichnung", "Remarks", "IPN",
              "Farnell", "Mouser", "Digikey", "RS", "料号", "物料编码", "AVL", "Preferred", "Vendor", "Name"]:
        lines = _read(tmp_path, f"Designator,Qty,Value,Footprint,PART,{h},Manufacturer\nC1,1,10uF,1206,10uF,{PN},AVX\n")
        assert len(lines) == 1 and not lines[0].get("mpn") and _held(lines[0]) and PN in lines[0]["bom_hold"], (h, lines)


@lite
def test_b1_any_cell_shape_holds(tmp_path):
    # ... and for a cell that is one bare word: a maker's name beside it, brackets, two numbers, 12 digits, a short one
    for cell in [f"AVX {PN}", f"{PN} (AVX)", f"{PN} or equiv", f"{PN} / T491A106K016AT", f'"{PN}, T491A106K016AT"',
                 f"{PN}*", f"AVX:{PN}", f"P/N {PN}", f"{PN};", PN.lower(), "865080540001", "T491A", "TAJA 106 K016 RNJ"]:
        lines = _read(tmp_path, f"Designator,Qty,Value,Footprint,PART,MAN PART NUMBER,Manufacturer\nC1,1,10uF,1206,10uF,{cell},AVX\n")
        assert _held(lines[0]), (cell, lines)


@lite
def test_b1_an_empty_or_placeholder_mpn_cell_is_looked_at_too(tmp_path):
    # ... and for a value in the MPN cell: an empty one, a placeholder or the designator released the tantalum as well
    for mpn in ["", "N/A", "-", "TBD", "generic", "any", "?", "C1"]:
        lines = _read(tmp_path, f"Designator,Qty,Value,Footprint,PART,MAN PART NUMBER,Manufacturer\nC1,1,10uF,1206,{mpn},{PN},AVX\n")
        assert _held(lines[0]), (mpn, lines)
    for h in ["Artikelnummer", "Alternate", "Order Code"]:               # no MPN column at all
        lines = _read(tmp_path, f"Designator,Qty,Value,Footprint,{h}\nC1,1,10uF,1206,{PN}\n")
        assert _held(lines[0]), (h, lines)


@lite
def test_b1_the_tantalum_is_not_released_as_a_ceramic_chip(tmp_path):
    for head, row in [("Designator,Qty,Value,Footprint,PART,Manufacturer Ref,Manufacturer", f"C1,1,10uF,1206,10uF,{PN},AVX"),
                      ("Designator,Qty,Value,Footprint,PART,MAN PART NUMBER,Manufacturer", f"C1,1,10uF,1206,,{PN},AVX"),
                      ("Designator,Qty,Value,Footprint,Alternate", f"C1,1,10uF,1206,AVX {PN}")]:
        plan = _plan(tmp_path, head + "\n" + row + "\n")
        assert [s for s, _, _ in plan] == ["held"] and "reads like a part number" in plan[0][2], (head, plan)
    plan = _plan(tmp_path, "Designator,Qty,Value,Footprint,PART,Manufacturer Ref,Manufacturer\nC1,1,10uF,1206,10uF,,\n")
    assert [s for s, _, _ in plan] == ["ready"], plan                    # the plain line beside it: still released


@lite
def test_b1_order_codes_and_house_numbers_hold(tmp_path):
    # the rule: a distributor's order code or an opaque house number names one part the tool does not know
    for h, cell in [("Digi-Key Part Number", "311-10.0KHRCT-ND"), ("Supplier Part Number 1", "399-1096-1-ND"),
                    ("Mouser Part Number", "603-RC0603FR-0710KL"), ("Mouser", "581-TAJA106K016R"), ("OC_FARNELL", "1759037"),
                    ("Order Code", "C25804"), ("IPN", "100-00123-01"), ("ERP No", "30012345")]:
        lines = _read(tmp_path, f"Designator,Qty,Value,Footprint,{h}\nR1,1,10k,0603,{cell}\n")
        assert _held(lines[0]), (h, cell, lines)
    # a house number that only says the kind, size and value is no other part
    for h, cell in [("IPN", "RES-0603-10K"), ("Internal PN", "CAP-CER-100nF-50V-X7R-0603"), ("PROD_ID", "RES-00824")]:
        lines = _read(tmp_path, f"Designator,Qty,Value,Footprint,{h}\nR1,1,10k,0603,{cell}\n")
        assert not lines[0].get("bom_hold"), (h, cell, lines)


@lite
def test_b1_a_mapped_lcsc_column_reads_as_before(tmp_path):
    lines = _read(tmp_path, "Comment,Designator,Footprint,LCSC Part #\n10k,R1,R_0603_1608Metric,C25804\n")
    assert lines[0].get("lcsc") == "C25804" and not lines[0].get("bom_hold"), lines
    lines = _read(tmp_path, "Comment,Designator,Footprint,Supplier 1,Supplier Part Number 1\n10k,R1,0603,LCSC,C25804\n")
    assert lines[0].get("lcsc") == "C25804" and not lines[0].get("bom_hold"), lines   # Altium's supplier pair
    lines = _read(tmp_path, f"Comment,Designator,Footprint,LCSC Part #\n10uF,C1,1206,{PN}\n")
    assert _held(lines[0]), lines                                         # no LCSC code: a part number


@lite
def test_b1_ordinary_unread_columns_hold_nothing(tmp_path):
    cols = [("Tolerance", "±1%"), ("Voltage", "50V"), ("Power", "1/10W"), ("Dielectric", "X7R"), ("Temp Coef", "±100ppm/°C"),
            ("Package", "SOT-23"), ("PCB Footprint", "Capacitor_SMD:C_0603_1608Metric"), ("Symbol", "Device:C"),
            ("Supplier", "Digi-Key"), ("Board", "PCB-0012-R2"), ("Rev", "B2"), ("Project", "ESP32-C3-DevKit"),
            ("Sheetname", "power_supply_5V0"), ("Sheetpath", "/5F2A1B3C/60AB12CD"),
            ("UUID", "3f2a1b3c-60ab-42cd-9e11-0123456789ab"), ("Stock ID", "004512"), ("Bin", "A12-B3"),
            ("Remarks", "use X7R only, AEC-Q200 preferred, UL94V-0"), ("Comment2", "decoupling U1 pin 14, see AN4545"),
            ("Characteristics", "Thick Film 1/10W ±1% 100ppm/°C"), ("Specs", "100nF ±10% 50V X7R 0603 MLCC - SMD/SMT ROHS"),
            ("Name", "CAP_100NF_0603_X7R_50V"), ("DesignItemId", "Res1"), ("Link", "https://www.digikey.com/en/products/detail/yageo/RC0603FR-0710KL/726880"),
            ("Order Date", "15-Jan-2024"), ("Unit Price", "$0.0123"), ("Mid X", "12.7000"), ("Rotation", "90.000000"),
            ("Layer", "F.Cu"), ("HTS Code", "8533.21.0030"), ("ECCN", "EAR99"), ("Lead Time", "12 weeks"), ("Height", "0.55mm"),
            ("Series", "E96"), ("Packaging", "7inch reel"), ("Alternate", "Yageo or equiv"), ("Net", "VBUS_5V0"),
            ("Marking Code", "1002"), ("Drawing No", "DWG-00123-A"), ("备注", "精度1%")]
    for h, cell in cols:
        assert BT._unread_part_number(h, cell) is None, (h, cell)
        lines = _read(tmp_path, f'Designator,Qty,Value,Footprint,MPN,"{h}"\nC1,1,100nF,0603,,"{cell}"\n')
        assert not lines[0].get("bom_hold"), (h, cell, lines)
    cols = [x for x in cols if x[0] not in ("Package", "Comment2")]      # (held by older checks: another package, 'pin')
    head = "Designator,Qty,Value,Footprint,Description," + ",".join(f'"{h}"' for h, _ in cols)
    row = "C1,1,100nF,0603,CAP," + ",".join(f'"{c}"' for _, c in cols)
    plan = _plan(tmp_path, head + "\n" + row + "\n")                     # all of them on one line: released
    assert [s for s, _, _ in plan] == ["ready"], plan


@lite
def test_b1_a_cell_shared_by_lines_of_other_values_names_no_part(tmp_path):
    # a project or order number down a whole column is no part number of any one line; one number on lines of one value is
    lines = _read(tmp_path, "Designator,Qty,Value,Footprint,Job\nR1,1,10k,0603,JOB2024A17\nR2,1,1k,0603,JOB2024A17\n"
                            "C1,1,100nF,0603,JOB2024A17\n")
    assert not any(l.get("bom_hold") for l in lines), lines
    lines = _read(tmp_path, f"Designator,Qty,Value,Footprint,Hint\nC1,1,10uF,1206,{PN}\nC2,1,10 uF,1206,{PN}\nC3,1,10u,1206,{PN}\n")
    assert all(_held(l) for l in lines), lines


@lite
def test_b1_a_line_with_its_part_number_is_not_looked_at(tmp_path):
    lines = _read(tmp_path, "Designator,Qty,Value,Footprint,MPN,Digi-Key Part Number\n"
                            "R1,1,10k,0603,RC0603FR-0710KL,311-10.0KHRCT-ND\nU1,1,STM32F103C8T6,LQFP-48,,497-6063-ND\n")
    assert not any(l.get("bom_hold") for l in lines), lines             # the MPN, or a Value that is the part number


# ------------------------------------------------------------------ B2 (partial): the series name carries the package

def _pkg(fp_source, mpn, maker="", fp_cell=""):
    item = {"parameters": [{"name": "Manufacturer Part Number", "value": mpn}], "folder": "", "description": ""}
    return L.package_clash({"footprint": {"source": fp_source}}, item, {"manufacturer": maker, "mpn": mpn, "footprint": fp_cell},
                           {}, "D")


def test_b2_series_package_reads_the_documented_prefixes_only():
    want = {"SMAJ5.0A": "SMA", "SMBJ24CA": "SMB", "SMCJ33A": "SMC", "P4SMA6.8A": "SMA", "P6SMB15CA": "SMB",
            "1.5SMC33A": "SMC", "1SMA5918BT3G": "SMA", "1SMB5.0AT3G": "SMB", "1SMC5.0AT3": "SMC"}
    for mpn, pkg in want.items():
        assert SP.series_package(mpn) == pkg, mpn
    for mpn in ["SS34", "SMA6J5.0A", "SMB1234", "SMAJ", "SMBT3904", "SMD1206", "P6KE6.8A", "SMF5.0A", "SMDJ5.0A", "SM712", ""]:
        assert SP.series_package(mpn) is None, mpn


@lite
def test_b2_a_series_name_against_the_footprint_cell_holds(tmp_path):
    head = "Designator,Qty,Value,Footprint,MPN,Manufacturer,Description\n"
    for mpn, cell in [("SMBJ5.0A", "SMA"), ("SMAJ5.0A", "SMB"), ("SMCJ5.0A", "SMB"), ("1SMB5918BT3G", "SMA"),
                      ("P6SMB15A", "SMA"), ("1.5SMC33A", "SMB")]:
        plan = _plan(tmp_path, head + f"D1,1,{mpn},{cell},{mpn},Littelfuse,TVS diode\n")
        assert plan[0][0] == "held" and "series name" in plan[0][2], (mpn, cell, plan)
    for mpn, cell in [("SMBJ5.0A", "SMB"), ("SMAJ5.0A", "SMA"), ("SMCJ5.0A", "SMC"), ("SMBJ5.0A", "DO-214AA")]:
        plan = _plan(tmp_path, head + f"D1,1,{mpn},{cell},{mpn},Littelfuse,TVS diode\n")
        assert plan[0][0] == "ready", (mpn, cell, plan)                  # the right land: released as before
    plan = _plan(tmp_path, head + "D1,1,SS34,SMA,SS34,,Schottky diode\n")
    assert plan[0][0] == "ready", plan                                   # a number that names no package: as before


# ------------------------------------------------------------------ B3: Excel number formats and dates

def test_b3_format_number_renders_a_simple_prefix_or_suffix():
    f = BI.format_number
    assert f(4.7, '0.0"k"') == "4.7k" and f(10, '0"k"') == "10k" and f(2.2, '0.0"M"') == "2.2M"
    assert f(100, '0" nF"') == "100 nF" and f(0.1, '0.0"uF"') == "0.1uF" and f(4.7, "0.0\\k") == "4.7k"
    assert f(0.01, "0%") == "1%" and f(603, "0000") == "0603" and f(47, 'General"R"') == "47R"
    for v, fmt in [(4.7, "General"), (4.7, "0.00"), (4.7, '"$"#,##0.00'), (4.7, "[$€-407]#,##0.00"), (4.7, "0.0E+00"),
                   (4.7, "# ?/?"), (4.7, "_-* #,##0.00_-;-* #,##0.00_-"), (True, '0"k"'), ("x", '0"k"')]:
        assert f(v, fmt) is None, (v, fmt)                               # the number as stored, as before
    for v, fmt in [(4.75, '0.0"k"'), (4700, '0.0,"k"'), (-4.7, '0.0"k";-0.0"M"'), (3, '[>=1000]0.0,"k";0"R"'), (0.015, "0%")]:
        assert f(v, fmt) == "", (v, fmt)                                 # shows text, not rendered exactly: held


def _formats(lines):
    return {l["designator"]: l for l in lines}


def _check_number_formats(lines):
    by = _formats(lines)
    assert by["R1"]["value"] == "4.7k" and by["R2"]["value"] == "10k" and by["C1"]["value"] == "100 nF", lines
    assert by["R2"]["footprint"] == "0603" and by["R2"]["qty"] == "1", by["R2"]   # 0000 padding; '0" pcs"' Qty as before
    assert by["R7"]["value"] == "4.7" and by["C2"]["value"] == "100n", lines      # 0.00 and General: as before
    assert not any(by[r].get("bom_hold") for r in ("R1", "R2", "C1", "R7", "C2")), lines
    for r, word in [("R3", "number format"), ("R4", "number format"), ("R8", "number format"), ("R5", "a date or a time"),
                    ("R6", "a date or a time"), ("R9", "a date or a time")]:
        assert word in str(by[r].get("bom_hold")), (r, by[r])


def test_b3_xls_number_formats_and_dates():
    lines, _ = BT.read_bom(BIN / "number_formats.xls")                  # written by make_xls_fixtures.py
    _check_number_formats(lines)


@lite
def test_b3_xlsx_number_formats_and_dates(tmp_path):
    import datetime
    import openpyxl
    rows = [["Designator", "Qty", "Value", "Footprint", "MPN", "Price", "Description"],
            ["R1", 1, (4.7, '0.0"k"'), "0603", None, (0.01, '"$"#,##0.00'), "RES"],
            ["R2", (1, '0" pcs"'), (10, '0"k"'), (603, "0000"), None, None, "RES"],
            ["C1", 1, (100, '0" nF"'), "0603", None, None, "CAP"], ["R3", 1, (0.01, "0%"), "0603", None, None, "RES"],
            ["R4", 1, (4.75, '0.0"k"'), "0603", None, None, "RES"], ["R5", 1, datetime.datetime(2025, 1, 2), "0603", None, None, "RES"],
            ["R6", 1, "10k", datetime.date(2025, 6, 3), None, None, "RES"], ["R7", 1, (4.7, "0.00"), "0603", None, None, "RES"],
            ["R8", 1, (3300, '0.0,"k"'), "0603", None, None, "RES"], ["C2", 1, 1e-07, "0603", None, None, "CAP"],
            ["R9", 1, "1k", "0603", datetime.time(10, 0), None, "RES"]]
    for off in ((0, 0), (3, 2)):                                         # the BOM at A1, and under blank rows / columns
        wb = openpyxl.Workbook()
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                v, fmt = cell if isinstance(cell, tuple) else (cell, None)
                if v is not None:
                    x = wb.active.cell(row=r + 1 + off[0], column=c + 1 + off[1], value=v)
                    if fmt:
                        x.number_format = fmt
        wb.save(tmp_path / "bom.xlsx")
        lines, _ = BT.read_bom(tmp_path / "bom.xlsx")
        _check_number_formats(lines)


@lite
def test_b3_a_formatted_resistor_is_built_as_shown_and_a_date_is_held(tmp_path):
    import shutil
    shutil.copy(BIN / "number_formats.xls", tmp_path / "bom.xls")
    L.run(tmp_path / "bom.xls", out=tmp_path / "lib", sources=["standard"], offline=True, cache=tmp_path / "cache",
          log=lambda *a, **k: None)
    plan = {i["name"]: i["status"] for i in json.loads((tmp_path / "lib" / "plan.json").read_text(encoding="utf-8"))}
    assert plan.get("RES-0603-4.7k") == "ready" and plan.get("CAP-0603-100nF") == "ready", plan
    assert plan.get("RES-0603-4.7") == "ready", plan                     # R7: typed 4.7, format 0.00, as before
    assert plan.get("RES-0603-0.01") == "held" and plan.get("RES-0603-2025-01-02") == "held", plan
    assert not [n for n, s in plan.items() if s == "ready" and n in ("RES-0603-10", "CAP-0603-100", "RES-0603-4.75", "RES-0603-3300")], plan


def test_b3_other_readers_get_the_stored_number():
    sheets, _, _ = BI.xls_read(BIN / "number_formats.xls")              # rules_infer, dedupe: as before
    assert sheets["BOM"][1][2] == 4.7 and sheets["BOM"][2][3] == 603, sheets["BOM"][:3]
    df = BT._read_excel(BIN / "number_formats.xls")
    assert "4.7" in df.astype(str).values and "4.7k" not in df.astype(str).values, df


# ------------------------------------------------------------------ B4: a Value written with an exponent

@lite
def test_b4_digits_e_digits_is_held_not_rewritten(tmp_path):
    for des, value in [("R1", "4E7"), ("R1", "2E2"), ("R1", "1E3"), ("R1", "1E0"), ("R1", "4e7"), ("C1", "4E7"), ("C1", "1E3"),
                       ("L1", "4E7"), ("", "4E7")]:
        lines = _read(tmp_path, f"Designator,Qty,Value,Footprint,Description\n{des},1,{value},0603,chip\n")
        assert lines[0]["value"] == value and "reads two ways" in str(lines[0].get("bom_hold")), (des, value, lines)
    plan = _plan(tmp_path, "Designator,Qty,Value,Footprint,MPN,Manufacturer\nR1,1,4E7,0603,RC0603JR-0740ML,Yageo\n")
    assert plan[0][0] == "held", plan                                    # was released as RES-0603-40000000


@lite
def test_b4_a_real_exponent_is_still_converted_and_range_checked(tmp_path):
    for des, value, want in [("C1", "1E-07", "100n"), ("C1", "1e-7", "100n"), ("R1", "4.7E0", "4.7"), ("R1", "1.00E+03", "1000"),
                             ("C1", "2.2E-06", "2.2u"), ("R1", "1.5E+05", "150000")]:
        lines = _read(tmp_path, f"Designator,Qty,Value,Footprint\n{des},1,{value},0603\n")
        assert lines[0]["value"] == want and not lines[0].get("bom_hold"), (des, value, lines)
    for des, value in [("C1", "1.0E+03"), ("R1", "1.5E+10"), ("L1", "1.0E+01")]:   # 1000 F, 15 Gohm, 10 H
        lines = _read(tmp_path, f"Designator,Qty,Value,Footprint\n{des},1,{value},0603\n")
        assert "more than a part" in str(lines[0].get("bom_hold")), (des, value, lines)
    lines = _read(tmp_path, "Designator,Qty,Value,Footprint\nU1,1,5E3,SOT-23\n")   # an IC's name: left as typed
    assert lines[0]["value"] == "5E3" and not lines[0].get("bom_hold"), lines
    plan = _plan(tmp_path, "Designator,Qty,Value,Footprint,Description\nR1,1,4.7E0,0603,RES\nC1,1,1e-7,0603,CAP\n")
    assert sorted(s for s, _, _ in plan) == ["ready", "ready"], plan


# ------------------------------------------------------------------ B5: designators of two kinds, a Value with no unit

@lite
def test_b5_two_kinds_and_a_bare_number_hold(tmp_path):
    for des in ["C1, R1", "R1, C1", "R1, L1", "C1, C2, U3"]:
        lines = _read(tmp_path, f'Designator,Qty,Value,Footprint,Description\n"{des}",2,100,0603,SMD\n')
        assert "kinds" in str(lines[0].get("bom_hold")), (des, lines)
    plan = _plan(tmp_path, 'Designator,Qty,Value,Footprint,Description\n"C1, R1",2,100,0603,SMD\n')
    assert plan[0][0] == "held", plan
    for des, value in [("R1, R2", "100"), ("C1, C2", "100"), ("R1, C1", "10k"), ("C1, R1", "100nF")]:
        lines = _read(tmp_path, f'Designator,Qty,Value,Footprint,Description\n"{des}",2,{value},0603,SMD\n')
        assert "kinds" not in str(lines[0].get("bom_hold")), (des, value, lines)   # one kind, or a unit: as before
    lines = _read(tmp_path, 'Designator,Qty,Value,Footprint,MPN\n"R1, C1",2,100,0603,RC0603FR-07100RL\n')
    assert "kinds" not in str(lines[0].get("bom_hold")), lines           # a part number names the part


# ------------------------------------------------------------------ F9: a DIP's row spacing goes with its lead count

def test_f9_dip_width_by_pin_count():
    assert MD.ic_package("PIC16F877A-I/P", "Microchip", 40) == ('40-DIP (0.600", 15.24mm)', "P")
    assert MD.ic_package("PIC18F4550-I/P", "Microchip Technology", 40)[0] == '40-DIP (0.600", 15.24mm)'
    assert MD.ic_package("PIC12F675-I/P", "Microchip", 8)[0] == '8-DIP (0.300", 7.62mm)'
    assert MD.ic_package("SN74HC595N", "Texas Instruments", 16)[0] == '16-DIP (0.300", 7.62mm)'
    assert MD.ic_package("PIC16F876A-I/P", "Microchip", 28)[0] == "28-DIP"      # made both ways: no width named
    assert MD.ic_package("SN74HC4067N", "Texas Instruments", 24)[0] == "24-DIP"


def test_f9_a_dip_code_holds_another_package_only():
    lib = "kicad:Package_DIP:"                         # (the check compares a DIP by its lead count, not its row width)
    for land, mpn in [("DIP-40_W15.24mm", "PIC16F877A-I/P"), ("DIP-28_W15.24mm", "PIC16F876A-I/P"),
                      ("DIP-28_W7.62mm", "PIC16F876A-I/P"), ("DIP-8_W7.62mm", "PIC12F675-I/P")]:
        assert _pkg(lib + land, mpn, "Microchip") is None, (land, mpn)
    held = _pkg("kicad:Package_SO:SOIC-28W_7.5x17.9mm_P1.27mm", "PIC16F876A-I/P", "Microchip")   # a DIP code, an SOIC land
    assert held and "28-pin DIP" in held, held
    assert _pkg("kicad:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "PIC12F675-I/P", "Microchip")


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)


if __name__ == "__main__":
    main()
