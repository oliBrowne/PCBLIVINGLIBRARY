"""Audit 2026-12-22, the last check: what a parts list says under a title the tool does not know (an LCSC number, a rating,
a power, a second size, another kind of part), a body size or a question mark in the place of a part number or value.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1222_cols"""
import csv
import io

from ecadlib import bom_triage as T, librarian as L, mpn_decode as MD, stdparts as SP
from tests.fixtures_lite import lite
from tests.test_audit1221_bom_values import C, R, _run, _why


def _read(tmp_path, head, *rows):
    buf = io.StringIO()
    csv.writer(buf).writerows([head.split("|"), *(r.split("|") for r in rows)])
    (tmp_path / "bom.csv").write_text(buf.getvalue(), encoding="utf-8")
    return T.read_bom(tmp_path / "bom.csv")


def _part(tmp_path, ref, value, land, mpn="", **cells):
    """(status, why held, the finished part's parameters, the plan item) of a list with this one line."""
    items = _run(tmp_path, ["Designator", "Value", "Footprint", "MPN", *cells], [ref, value, land, mpn, *cells.values()])
    assert len(items) == 1, items
    return items[0]["status"], _why(items[0]), {p["name"]: p["value"] for p in items[0]["parameters"]}, items[0]


# ------------------------------------------------------------------ 1. LCSC numbers under other titles

@lite
def test_an_lcsc_number_is_read_under_the_titles_people_give_it(tmp_path):
    codes = ["C25804", "C1525", "C307331", "C14663"]
    for head, tails in (("Supplier Part|Supplier", ["LCSC"] * 4), ("Supplier Part|Supplier", ["JLCPCB/LCSC", "JLCPCB", "lcsc.com", "LCSC"]),
                        ("Distributor code|Distributor", ["LCSC"] * 4), ("Supplier Part|Price", ["0.01"] * 4), ("JLCPCB #|Note", [""] * 4),
                        ("JLC|Note", [""] * 4), ("jlc_pn|Supplier", ["Digi-Key"] * 4), ("JLCPCB code (stock 0)|Note", [""] * 4),
                        ("Vendor Part|Vendor Name", ["LCSC"] * 4), ("id|JLCPCB Price", ["0.01"] * 4)):
        lines, m = _read(tmp_path, "Designator|Value|Footprint|" + head,
                         *(f"R{k}|{k}k|0603|{c}|{t}" for k, (c, t) in enumerate(zip(codes, tails), 1)))
        assert [x.get("lcsc") for x in lines] == codes, (head, lines)
        assert head.split("|")[0] in m["lcsc"] and all(head.split("|")[0] + ": C" not in x.get("other_cells", "") for x in lines), (m, lines)


@lite
def test_what_only_looks_like_an_lcsc_number_is_not_read_as_one(tmp_path):
    def got(head, *rows):
        return [x.get("lcsc") for x in _read(tmp_path, head, *rows)[0]]
    house = [f"C{n:03}" for n in range(1, 31)]
    assert not any(got("Designator|Value|Footprint|id", *(f"R{k}|{k}k|0603|{c}" for k, c in enumerate(house, 1))))       # 20677a3ce6
    assert not any(got("Designator|Value|Footprint|ID", *(f"R{k}|{k}k|0603|C{1000 + 3 * k}" for k in range(1, 20))))       # a house's own count
    assert not any(got("Designator|Value|Footprint|Supplier Part", *(f"R{k}|{k}k|0603|C{1000 + k}" for k in range(1, 20))))
    for title in ("Supplier Ref", "JLC", "Supplier Part", "id", "Parts", "Reference 2"):                                   # the board's own capacitors
        assert not any(got(f"Designator|Value|Footprint|{title}", *(f"C{k}|{k}uF|0603|C{k}" for k in range(10, 40)))), title
        assert not any(got(f"Designator|Value|Footprint|{title}", *(f"C{k}|{k}uF|0603|C{k + 1}" for k in range(10, 40)))), title
    assert got("Designator|Value|Footprint|Supplier|Supplier Part", "R1|1k|0603|Mouser|C2040", "R2|2k|0603|LCSC|C25804", "R3|3k|0603||C3333") == \
        [None, "C25804", "C3333"]
    assert not any(got("Designator|Value|Footprint|Alternate|Alt Mfr", "R1|1k|0603|C25804|LCSC", "R2|2k|0603|C22548|LCSC"))    # bf668f79c0 J3
    # the list's own LCSC column stays the one that is read, a price is no number
    assert got("Designator|Value|Footprint|LCSC Part|jlc_pn", "R1|1k|0603|C25804|C1", "R2|2k|0603||C22548") == ["C25804", "C22548"]
    lines, m = _read(tmp_path, "Designator|Value|Footprint|JLCPCB Price|Supplier Part|Supplier", "R1|1k|0603|0.01|C25804|LCSC")
    assert lines[0]["lcsc"] == "C25804" and "lcsc_invalid" not in lines[0], (lines, m)
    assert got("Designator|Value|Footprint|Extended part (LCSC)", "R1|1k|0603|C25804") == ["C25804"]      # JLCPCB's word for a kind of part


@lite
def test_a_number_read_so_is_said_when_nobody_compared_it(tmp_path):
    for cells in ({"Supplier Part": "C25804", "Supplier": "LCSC"}, {"JLCPCB #": "C25804"}):
        status, _, par, it = _part(tmp_path, "R1", "100k", R, **cells)
        assert status == "ready" and par["Supplier Part Number 1"] == "C25804", par
        assert "LCSC number C25804 not compared with the BOM line" in str(it["librarian"]["notes"]), it["librarian"]["notes"]


# ------------------------------------------------------------------ 2. a body size, a case or an outline as the part number

SIZES = ["D5.0mm", "D3.0mm", "5mm", "\u00d85mm", "12x12mm", "12 x 12 mm", "6.3x7.7", "D6.3xL7.7mm", "10.4x10.4", "10,4x10,4", "6x6mm", "6x6x5mm", "6*6*5",
         "12x12mm_H8mm", "SMD,6x6x3mm", "5x5mm SMD", "LED 5mm", "2.54mm", "3216-18", "EIA-3216-18", "CASE-B-3528-21", "3528-21 (B)", "HC49-U", "HC-49S", "HC49",
         "HC-49/US", "SOIC-8", "QFN-32", "LQFP48", "32-QFN", "TSSOP-20", "DIP-8", "SOT-23", "0805", "SMD0603", "DO-41"]
NUMBERS = ["744043100", "1210L110THYR", "XFL3012-222MEB", "0603WAF1002T5E", "SS34", "2920L300", "HC49US-8.000MABJ-UB", "SRN4018-100M", "TC-3X4X2.5",
           "7343-31A", "3220-10-0300-00", "3557-20", "BGA2869", "BGA416", "DO1608C-103", "GPHA-1X05", "ABM8-16.000MHZ", "CAP1206", "SMBJ5.0A", "4X2-103",
           "T491A106K010AT", "DIP05-1A72-12L", "TO220-SET", "SOP8-ADAPTER", "5X20-FUSE", "MLX90614", "HC4051", "74HC49", "D5V0L1B2T", "L7805"]


def test_a_size_a_case_or_an_outline_is_no_part_number():
    assert [c for c in SIZES if not T.no_part_number(c)] == []
    assert [(c, T.no_part_number(c)) for c in NUMBERS if T.no_part_number(c)] == []


@lite
def test_a_part_with_a_body_size_as_its_number_is_held_as_with_an_empty_cell(tmp_path):
    for ref, value, land, desc, cells in (("D1", "RED", "LED_D5.0mm", "LED", ("D5.0mm", "5mm")), ("L1", "10uH", "L_12x12mm_H8mm", "Inductor", ("12x12mm",)),
                                          ("C1", "100uF", "CP_Elec_6.3x7.7", "Polarized capacitor", ("6.3x7.7",)),
                                          ("C1", "10uF", "CP_EIA-3216-18_Kemet-A", "Tantalum capacitor", ("3216-18", "3216-18 (A)"))):
        for cell in cells:
            status, why, par, it = _part(tmp_path, ref, value, land, cell, Description=desc)
            assert status == "held" and "fields: Manufacturer Part Number" in why and not par.get("Manufacturer Part Number"), (cell, why, par)
    status, why, *_ = _part(tmp_path, "C1", "10uF", "C_1206_3216Metric", "3216-18")       # a tantalum's case on a ceramic's line
    assert status == "held" and "3216-18" in why, why
    # a real number stays, and so does a plain chip whose number cell gives its size again
    assert _part(tmp_path, "R1", "10k", R, "0603")[0] == _part(tmp_path, "R1", "10k", R, "1.6x0.8mm")[0] == "ready"
    assert _part(tmp_path, "R1", "10k", R, "RC0603FR-0710KL")[0] == "ready"
    assert _part(tmp_path, "C1", "10uF", "C_0805_2012Metric", "CL21A106KQCLNNC")[2]["Manufacturer Part Number"] == "CL21A106KQCLNNC"


# ------------------------------------------------------------------ 3. a rating or a power, whatever its title

WEAK = "CL21A106KQCLNNC"                                       # 10 uF 6.3 V X5R 0805
C0805 = "C_0805_2012Metric"


def _asks(kind, value, mpn="", desc="", land="", **cells):
    """The hold of one line, by its part number's code (mpn_decode.fill_lines) or by its size (librarian.rating_clash)."""
    ln = {"designator": f"{kind}1", "value": value, "mpn": mpn, "description": desc, "footprint": land,
          "other_cells": " | ".join(f"{k}: {v}" for k, v in cells.items())}
    MD.fill_lines([ln])
    folder = {"R": "Components/Resistors", "C": "Components/Capacitors"}[kind]
    item = {"folder": folder, "parameters": [{"name": "Manufacturer Part Number", "value": mpn}]}
    return ln.get("bom_hold") or L.rating_clash(item, ln, {}, {"footprint": {"source": f"standard:Resistor_SMD:{land}"}}) or ""


def test_a_voltage_or_a_dielectric_is_a_rating_under_any_title():
    for title in ("Vdc", "V", "VDC", "Vmax", "Max V", "V_max", "Vrated", "Umax", "Spannung", "Nennspannung", "Tension", "Tensi\u00f3n", "Voltaje", "WV",
                  "Spec", "Comments", "Parameter 3", "\u8010\u538b"):
        for cell in ("50V", "50 V", "50VDC", "50 WV", "must be 50V", "min. 50 V", "\u226550V", "at least 50V", "50V or higher", "50V X5R 20%",
                     "50 volts minimum", "Vmin=50V", "use 50V"):
            why = _asks("C", "10uF", WEAK, **{title: cell})
            assert "50 V" in why and "6.3 V" in why and title in why, (title, cell, why)
        for cell in ("6.3V", "6V3", "4V", "X5R", "6.3V X5R 20%", "", "-", "n/a", "see note", "3.3V rail"):
            assert not _asks("C", "10uF", WEAK, **{title: cell}), (title, cell)
    for cell in ("VDD_12V", "next to the 50V rail", "replaces the 50V part", "50V tolerant input", "C5 is the 50V one"):       # a note about something else
        assert not _asks("C", "10uF", WEAK, Comments=cell), cell
    for title in ("Vdc", "V", "Vmax", "Umax", "Spannung", "Tension"):                  # a bare number there is volts
        assert "50 V" in _asks("C", "10uF", WEAK, **{title: "50"}) and not _asks("C", "10uF", WEAK, **{title: "6.3"}), title
    for title in ("TC", "Type", "Material", "Spec", "Dielektrikum"):
        assert "X7R" in _asks("C", "10uF", WEAK, **{title: "X7R"}) and not _asks("C", "10uF", WEAK, **{title: "Y5V"}), title
    for value in ("10uF 50WV", "10u 50V", "10u 50", "10uF/50", "10uF 50VDC"):
        assert "50 V" in _asks("C", value, WEAK), value
    for value in ("10uF 6.3WV", "10u 10", "10uF 20", "10u 5", "10uF 0805", "10uF", "10u/6.3"):
        assert not _asks("C", value, WEAK), value
    for title, cell in (("Old Voltage", "50"), ("Alternate", "50V"), ("Qty per 100", "50"), ("Rail", "12V"), ("Net", "12V"), ("Net1", "12V"), ("Hardware V", "50")):
        assert not _asks("C", "10uF", WEAK, **{title: cell}), title                     # another part's, the circuit's, or no rating


def test_a_power_the_resistor_does_not_have_is_held():
    small = "RC0603FR-0710KL"
    for value, cells in (("10k 1W", {}), ("10k/1W", {}), ("10k_1W", {}), ("10k", {"P(W)": "1"}), ("10k", {"Rated Power": "1"}), ("10k, 1/2W", {}), ("10k 0,25W", {}), ("10k 500mW", {}), ("10k", {"Power": "1W"}), ("10k", {"Power": "1"}),
                         ("10k", {"Power (mW)": "500"}), ("10k", {"Wattage": "1/4"}), ("10k", {"Watt": "0.25"}), ("10k", {"Leistung": "0,5 W"}), ("10k", {"Spec": "1W"}),
                         ("10k", {"P": "1/2W"}), ("10k", {"Comments": "must be 1W"})):
        why = _asks("R", value, small, land=R, **cells)
        assert " W " in why and "0.1 W" in why and small in why, (value, cells, why)
    for value, cells in (("10k 0.1W", {}), ("10k", {"Power": "0.1W"}), ("10k", {"Power": "1/10W"}), ("10k", {"Power": "100mW"}), ("10k", {"Power": "0.1W, 1/10W"}),
                         ("10k", {"Power (mW)": "63"}), ("10k", {"Power": "0.1"}), ("10k", {"Function": "gate of the 5W LED"}), ("10k", {"Comments": "0.02W used"}),
                         ("10k", {"Power": "yes"}), ("10k", {"Power supply": "12"}), ("10k", {"Low power": "1"}), ("10k", {"W": "1"})):
        assert not _asks("R", value, small, land=R, **cells), (value, cells)
    for mpn, value, power in (("ERJ-PA3J103V", "10k", "1/4W"), ("CRCW080522R0FKEAHP", "22R", "0.5W"), ("RC2512FK-7W100RL", "100R", "2W"), ("ERJ-2RKF1002X", "10k", "0.1W"),
                              ("CRCW2512200RFKEGHP", "200R", "1.5W"), ("ERJ-8CWFR020V", "20mR", "1W"), ("0603WAF1002T5E", "10k", "0.1W"), ("RC0402FR-0710KL", "10k", "0.0625W")):
        assert not _asks("R", value, mpn, Power=power), (mpn, power)
    for value, land, power in (("10k", R, "5W"), ("10k", R, "1W"), ("10k", "R_0402_1005Metric", "1W"), ("0R1", "R_0805_2012Metric", "2W"), ("10R", "R_1206_3216Metric", "2.4W")):
        why = _asks("R", f"{value} {power}", land=land)
        assert power[:-1] + " W" in why and land.split("_")[1] in why, (land, power, why)
        assert _asks("R", value, land=land, Power=power), (land, power)
    assert "5 W" in _asks("R", "10k 5W", "XYZ1234567", land=R) and not _asks("R", "10k 0.6W", "XYZ1234567", land=R)      # a number no code reads
    for value, land, power in (("10k", R, "1/4W"), ("10R", "R_0402_1005Metric", "0.25W"), ("2mR", "R_2512_6332Metric", "3W"), ("1k", "R_2512_6332Metric", "2W"),
                               ("50mR", "R_1206_3216Metric", "1W"), ("10k", "R_0805_2012Metric", "1/2W"), ("10k", "R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal", "5W"),
                               ("10k", "R_0402_1005Metric", "R1/4W")):
        assert not _asks("R", value, land=land, Power=power), (land, power)
    assert not _asks("R", "10k", land=R, desc="Series resistor for the 5W LED") and _asks("R", "10k", land=R, desc="RES 10K 5W 5%")
    for desc in ("5W LED", "3 W white LED", "2W speaker", "10W-LED string"):                 # the watts of what the resistor serves
        assert not _asks("R", "10k", "RC0603FR-0710KL", land=R, desc=desc), desc
    assert _asks("R", "10k", "RC0603FR-0710KL", land=R, desc="1W resistor, LED")


@lite
def test_a_part_worse_than_its_line_is_held_whole(tmp_path):
    for args, cells, want in ((("C1", "10uF", C0805, WEAK), {"Vdc": "50V"}, "6.3 V"), (("C1", "10uF 50WV", C0805, WEAK), {}, "6.3 V"), (("C1", "10uF", C0805, WEAK), {"Material": "X7R"}, "X5R"),
                              (("R1", "10k 1W", R, "RC0603FR-0710KL"), {}, "0.1 W"), (("R1", "10k 5W", R, ""), {}, "0603"), (("R1", "10k", R, ""), {"Power": "1W"}, "0603")):
        status, why, *_ = _part(tmp_path, *args, **cells)
        assert status == "held" and want in why, (args, cells, why)
    for args, cells in ((("C1", "10uF", C0805, WEAK), {"Vdc": "6.3V", "TC": "X5R"}), (("R1", "10k 0.1W", R, "RC0603FR-0710KL"), {}), (("R1", "10k", R, ""), {"Power": "1/10W"}),
                        (("R1", "10k 1/4W", "R_1206_3216Metric", ""), {})):
        assert _part(tmp_path, *args, **cells)[0] == "ready", (args, cells)


# ------------------------------------------------------------------ 4. two sizes on one line

IC = "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"


@lite
def test_a_package_column_that_names_another_size_holds(tmp_path):
    for title, cell in (("Package", "0402"), ("Size", "0402"), ("Case", "0402"), ("Case Size", "0805"), ("Package/Case", "0402 (1005 Metric)"), ("Pkg", "R0402"),
                        ("Package", "402"), ("Package", "1005"), ("Case Code (Metric)", "1005"), ("Case (Metric / Imp.)", "2012"), ("Geh\u00e4use", "SMD 0402"),
                        ("PackageSize", "1206"), ("Supplier Package", "0402"), ("Size", "3.2x1.6mm"),
                        ("Baugr\u00f6\u00dfe", "0402"), ("Taille", "0402"), ("Tama\u00f1o", "0402"), ("Dimensions", "1.0x0.5mm"), ("PCB Footprint", "R0402")):
        status, why, *_ = _part(tmp_path, "R1", "10k", R, **{title: cell})
        assert status == "held" and title in why and "0603" in why, (title, cell, status, why)
    for title, cell in (("Package", "0603"), ("Package", "603"), ("Package", "1608"), ("Size", "0603 (1608 Metric)"), ("Package", "SMD"), ("Size", "1.6x0.8mm"), ("Case", "Chip"),
                        ("Case Code (Metric)", "1608"), ("Case (Metric / Imp.)", "0603"), ("Package", ""), ("Package", "n/a"), ("Package Quantity", "1206"), ("Reel Size", "0805"), ("PCB Size", "0402"), ("Lot Size", "0805"),
                        ("Alternate Package", "0402"), ("Package Height", "0.45mm")):
        assert _part(tmp_path, "R1", "10k", R, **{title: cell})[0] == "ready", (title, cell)
    for title, cell in (("Size / Dimension", "1.60mm L x 0.80mm W"), ("Package", "R_0603_1608Metric"), ("Package", "RES-0603")):
        assert _part(tmp_path, "R1", "10k", R, "RC0603FR-0710KL", **{title: cell})[0] == "ready", (title, cell)
    assert _part(tmp_path, "R1", "10k", "R_0201_0603Metric", **{"Case Code (Metric)": "0603", "Case Code (Imperial)": "0201"})[0] == "ready"
    for ref, value, land, cell in (("C1", "100nF", "C_0603_1608Metric", "0805"), ("L1", "10uH", "L_0805_2012Metric", "0603"), ("D1", "Red", "LED_0603_1608Metric", "0805")):
        status, why, *_ = _part(tmp_path, ref, value, land, Package=cell)
        assert status == "held" and "'Package' says " + cell in why, (ref, why)
    for cell in ("0805", "SOT-23", "SOT-23-6"):
        status, why, *_ = _part(tmp_path, "R1", "10k", R, "RC0603FR-0710KL", Package=cell)
        assert status == "held" and "'Package' says" in why and cell in why, why
    status, why, *_ = _part(tmp_path, "U1", "LM358", IC, "LM358DR", Package="TSSOP-8")
    assert "'Package' names" in why, why
    for cell in ("SOIC-8", "SO-8", '8-SOIC (0.154", 3.90mm Width)', "SMD", "D"):
        assert "Package'" not in _part(tmp_path, "U1", "LM358", IC, "LM358DR", Package=cell)[1], cell


@lite
def test_a_package_field_of_a_drawing_holds_too(tmp_path):
    from tests.test_audit1221_schematic_inputs import R06, _held, _ready, part
    _held(tmp_path, [part("R1", "10k", R06, {"Package": "0402"})], "'Package' says 0402")
    _ready(tmp_path, [part("R1", "10k", R06, {"Package": "0603"})], ["RES-0603-10k"])             # put right: the next run releases it


# ------------------------------------------------------------------ 5. words that name another kind of part

def _cells(kind, title, cell):
    """Why this one cell holds a no-part-number line of the kind ('' when it does not)."""
    line = {"other_cells": f"{title}: {cell}", "footprint": R if kind == "R" else "C_1206_3216Metric"}
    return SP.generic_passive_hold({"R": "Resistors", "C": "Capacitors"}[kind], "10k" if kind == "R" else "10uF", "", cells=T.line_cells(line)) or ""


def test_a_column_that_names_another_kind_of_part_holds():
    for title in ("Remarks", "Product", "Info", "Bemerkung", "Stock Text", "Buyer Text", "Category", "House Text"):
        for cell in ("resistor array", "Resistor Network 4x", "PTC", "NTC 10k", "Thermistor", "Trimmer potentiometer", "Potenciometro", "Potenziometro 10k", "SMD varistor", "LDR"):
            assert _cells("R", title, cell), (title, cell)
        for cell in ("Tantalum", "Aluminium electrolytic", "Condensateur \u00e9lectrolytique", "Gold cap", "TaCap", "capacitor array", "Condensador de t\u00e1ntalo"):
            assert _cells("C", title, cell), (title, cell)
    for title in ("Remarks", "Notes", "Function", "Bemerkung"):                            # a note about a part beside it
        for cell in ("see resistor array R5", "next to the trimmer", "for the NTC divider", "pull-up of the thermistor", "same as R5", "not a trimmer", "matched to the varistor",
                     "like the PTC", "feedback divider", "Resistencia de potencia", "ok"):
            assert not _cells("R", title, cell), (title, cell)
        for cell in ("ceramic", "X7R", "decoupling", "Condensateur c\u00e9ramique", "see array C5", "bulk"):
            assert not _cells("C", title, cell), (title, cell)
    for title in ("Product", "Info", "Stock Text", "House Text"):
        for cell in ("chip resistor", "1% 0603", "Yageo", "ok", "R\u00e9sistance 10k", "Festwiderstand"):
            assert not _cells("R", title, cell), (title, cell)
    for title in ("Stock Code", "Warehouse Ref", "House No"):
        for cell in ("T491A106K010AT", "TAJA106K016RNJ", "EEEFK1E101P"):
            assert _cells("C", title, cell), (title, cell)
        for cell in ("CL21A106KQCLNNC", "GRM21BR61E106KA73L", "10045-A", "T491", "TAJ-SHELF-4"):
            assert not _cells("C", title, cell), (title, cell)


def test_common_words_of_four_languages_name_another_kind_of_part():
    hold = lambda cat, value, desc: SP.generic_passive_hold(cat, value, desc) or ""
    for desc in ("Potenciometro", "Potenci\u00f3metro 10k", "Potenziometro", "Potentiom\u00e8tre", "Resistencia ajustable", "R\u00e9sistance ajustable", "Resistencia bobinada", "Drahtwiderstand",
                 "Widerstandsnetzwerk", "R\u00e9seau de r\u00e9sistances", "Arreglo de resistencias", "Fotoresistenza", "Fotorresistencia", "Magnetoresistor", "Sicherungswiderstand", "Hei\u00dfleiter",
                 "Termistore", "Einstellbarer Widerstand", "Resistore regolabile"):
        assert hold("Resistors", "10k", desc), desc
    for desc in ("Resistencia potencia 10k", "R\u00e9sistance 10k 1%", "Resistencia 10k", "Widerstand 10k 1% 0603", "Resistore 10k", "Resistencia pel\u00edcula gruesa", "Dickschichtwiderstand",
                 "R\u00e9sistance couche \u00e9paisse", "Festwiderstand", "Resistencia fija"):
        assert not hold("Resistors", "10k", desc), (desc, hold("Resistors", "10k", desc))
    for desc in ("Condensateur \u00e9lectrolytique", "Condensatore elettrolitico", "Condensador electrol\u00edtico", "Elektrolytkondensator", "Condensateur tantale", "Condensador de t\u00e1ntalo",
                 "Condensatore al tantalio", "GoldCap", "Condensador de pel\u00edcula", "Condensatore variabile", "Kondensator, gepolt"):
        assert hold("Capacitors", "10uF", desc), desc
    for desc in ("Condensateur c\u00e9ramique", "Condensador cer\u00e1mico X7R", "Condensatore ceramico", "Keramikkondensator", "Kondensator 10uF", "Condensador 10uF 0805", "Condensateur multicouche"):
        assert not hold("Capacitors", "10uF", desc), (desc, hold("Capacitors", "10uF", desc))
    for value in ("10k multiturn", "10k 3950K", "10k 3435K 1%", "10k/3950K"):
        assert hold("Resistors", value, ""), value
    for value in ("2200K", "10k 1%", "3300K 5%", "10k 0603", "4700k"):
        assert not hold("Resistors", value, ""), (value, hold("Resistors", value, ""))


@lite
def test_a_line_that_names_another_kind_of_part_is_held_from_every_input(tmp_path):
    from tests.test_audit1221_schematic_inputs import C12, R06, _held, _ready, part
    _held(tmp_path, [part("R1", "10k", R06, {"Remarks": "resistor array"})], "array")
    _held(tmp_path, [part("C1", "10uF", C12, {"Stock Code": "T491A106K010AT"})], "T491A106K010AT")
    for desc in ("Gold cap", "TaCap", "Ta-Cap 10uF", "Condensateur \u00e9lectrolytique"):
        assert _part(tmp_path, "C1", "10uF", "C_1206_3216Metric", Description=desc)[0] == "held", desc
    _ready(tmp_path, [part("R1", "10k", R06, {"Remarks": "see resistor array R5"})], ["RES-0603-10k"])


# ------------------------------------------------------------------ 6. marks and placeholders

@lite
def test_marks_beside_a_value_or_a_maker_do_not_reach_the_part(tmp_path):
    head = "Designator|Value|Footprint|Manufacturer|Manufacturer Part Number"
    rows = [("44uF*", "Samsung"), ("100n DNP", "Samsung"), ("1k DNF DNF", "Yageo"), ("10k (DNP)", "Yageo"), ("DNP 15k", "Yageo"), ("4k7, not fitted", "Yageo"), ("AO3401A DNP", "AOS"), ("10k", "*Yageo"),
            ("10k/DNP", "YAGEO(??)"), ("10k", "unknown"), ("10k", "Ej identifierad"), ("10k", "Unbekannt"), ("10k", "not identified"), ("10k", "n.a."), ("DNP or 100n", "Acme"), ("0 Ohm (DNP for 4-wire)", "Acme"), ("DNP", "Yageo")]
    lines = _read(tmp_path, head, *(f"{'C' if 'n' in v[:5] or 'F' in v else 'R'}{i}|{v}|{R}|{m}|" for i, (v, m) in enumerate(rows, 1)))[0]
    assert [x.get("value", "") for x in lines] == ["44uF", "100n", "1k", "10k", "15k", "4k7", "AO3401A", "10k", "10k", "10k", "10k", "10k", "10k", "10k", "DNP or 100n",
                                                    "0 Ohm (DNP for 4-wire)", "DNP"]
    assert [x.get("manufacturer", "") for x in lines] == ["Samsung", "Samsung"] + ["Yageo"] * 4 + ["AOS", "Yageo", "YAGEO"] + [""] * 5 + ["Acme", "Acme", "Yageo"]
    assert [bool(x.get("dnp")) for x in lines] == [False] + [True] * 6 + [False, True] + [False] * 5 + [True] * 3


@lite
def test_a_question_mark_is_an_open_value_unless_it_is_a_lost_ohm_sign(tmp_path):
    head = "Designator|Value|Footprint|Manufacturer Part Number"
    one = lambda *cells: [x.get("value") for x in _read(tmp_path, head, *(f"R{i}|{v}|{R}|{m}" for i, (v, m) in enumerate(cells, 1)))[0]]
    assert one(("10k?", ""), ("4k7", ""), ("1k", "")) == ["10k?", "4k7", "1k"]                                       # one of three: not decided
    assert one(("10k?", ""), ("4.7k?", ""), ("33?", ""), ("1.5 m?", "")) == ["10k", "4.7k", "33", "1.5 m"]             # on every one: the sign was lost
    assert one(("10k?", "RC0603FR-0710KL"), ("4k7", ""), ("1k", "")) == ["10k", "4k7", "1k"]                          # its part number says 10k
    assert one(("10k?", "RC0603FR-0747KL"), ("4k7", ""), ("1k", ""))[0] == "10k?"
    lines = _read(tmp_path, head, f"R1|10k?|{R}|", f"R2|22k?|{R}|", f"R3|1k?|{R}|", "U1|3m?|R_2512|", f"C1|10?|{C}|")[0]
    assert [x["value"] for x in lines] == ["10k", "22k", "1k", "3m", "10?"]
    for cat, value in (("Resistors", "10k?"), ("Resistors", "10k ?"), ("Capacitors", "100n?"), ("Capacitors", "10uF? 25V"), ("Inductors", "4.7uH?"), ("Resistors", "?")):
        assert "is not decided" in (SP.value_hold(cat, value) or ""), value
    for cat, value in (("ICs", "LM358?"), ("Resistors", "10k"), ("Capacitors", "100n 50V")):
        assert not SP.value_hold(cat, value), value


@lite
def test_marks_through_every_input(tmp_path):
    from tests.test_audit1221_schematic_inputs import C06, R06, _held, _ready, part
    _held(tmp_path, [part("R1", "10k?", R06), part("R2", "4k7?", R06)], "is not decided")
    _ready(tmp_path, [part("R1", "10k DNP", R06), part("C1", "44uF*", C06)], ["CAP-0603-44uF", "RES-0603-10k"])
    items = _run(tmp_path, ["Designator", "Value", "Footprint", "Cmp name", "Description"], ["C1", "4.7uF DNP", C, "C_Small", "Unpolarized capacitor, small symbol"],
                 ["C2", "4.7uF", C, "C", "Unpolarized capacitor"])
    assert [(i["name"], i["status"]) for i in items] == [("CAP-0603-4.7uF", "ready")], [(i["name"], i["status"], _why(i)) for i in items]
    status, _, par, item = _part(tmp_path, "R1", "10k", R, "RC0603FR-0710KL", Notes="DNP", Manufacturer="unknown")
    assert status == "ready" and "DNP" not in item["description"] and par.get("Manufacturer", "") != "unknown", (par, item["description"])


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1222_cols"]))
