"""Audit 2026-12-21, group "line match": the part number against everything else its BOM line says. A line that
contradicts itself is held with both sides named; a line that agrees, or a better part than it asks for, is not.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_line_match"""
import csv
import io
import json

from ecadlib import librarian as L, mpn_decode as MD
from ecadlib.altium_export import description_value
from ecadlib.httpcache import Response
from tests.fixtures_lite import lite

F4, F6, F8, F12 = ("Capacitor_SMD:C_0402_1005Metric", "Capacitor_SMD:C_0603_1608Metric", "Capacitor_SMD:C_0805_2012Metric",
                   "Capacitor_SMD:C_1206_3216Metric")
R4, R6 = "Resistor_SMD:R_0402_1005Metric", "Resistor_SMD:R_0603_1608Metric"


def _run(tmp_path, rows, http=None):
    """BOM rows (dicts) through the whole librarian, offline, with the standard table only -> {part number: plan item}
    (a line with no part number by its Value). http: a stand-in for the web, with JLCPCB's part search asked."""
    cols, text = list(dict.fromkeys(k for r in rows for k in r)), io.StringIO()
    w = csv.DictWriter(text, cols)
    w.writeheader()
    w.writerows(rows)
    (tmp_path / "bom.csv").write_text(text.getvalue(), encoding="utf-8")
    web = dict(http=http, providers=["jlcpcb_search"]) if http else dict(offline=True)
    L.run(tmp_path / "bom.csv", out=tmp_path / "lib", sources=["standard"], cache=tmp_path / "cache", log=lambda *a, **k: None, **web)
    out = {}
    for i in json.loads((tmp_path / "lib" / "plan.json").read_text(encoding="utf-8")):
        par = {p["name"]: p["value"] for p in i["parameters"]}
        out[par.get("Manufacturer Part Number") or par.get("Value")] = i
    return out


def _held(item, *words):
    text = " ".join(str(h) for h in item.get("hold_reasons") or [])
    assert item["status"] == "held", (item["name"], item["status"])
    for w in words:
        assert w in text, (w, text)


def _ready(*items):
    for i in items:
        assert i["status"] == "ready", (i["name"], i["status"], i.get("hold_reasons"))


def _hold(**line):
    """What fill_lines holds one BOM line for ('' = nothing)."""
    MD.fill_lines([line])
    return line.get("bom_hold") or ""


# ------------------------------------------------------- P2: the voltage, tolerance and dielectric a part number states

def test_the_decoder_reads_the_ratings_of_a_code():
    for mpn, volts, tol, diel in (
            ("CL21A106KQCLNNC", 6.3, 10, "X5R"), ("CL10B104KB8NNNC", 50, 10, "X7R"), ("CL05A106MQ5NUNC", 6.3, 20, "X5R"),
            ("GRM31CC71E226ME15L", 25, 20, "X7S"), ("GRM188R71H104KA93D", 50, 10, "X7R"), ("GRM1555C1H100JA01D", 50, 5, "C0G"),
            ("CC0402KRX7R9BB104", 50, 10, "X7R"), ("CC0805KKX5R6BB226", 10, 10, "X5R"), ("CC1206KKX7RABB105", 200, 10, "X7R"),
            ("C0603C104K5RACTU", 50, 10, "X7R"), ("C1206C106K8PACTU", 10, 10, "X5R"), ("C0805C102J1GACTU", 100, 5, "C0G"),
            ("06033C104KAT2A", 25, 10, "X7R"), ("0402YD105KAT2A", 16, 10, "X5R"), ("06035A101JAT2A", 50, 5, "C0G"),
            ("C1608X7R1H104K080AA", 50, 10, "X7R"), ("CGA3E2X7R1H104K080AA", 50, 10, "X7R"),
            ("EMK107BJ105KA-T", 16, 10, "X5R"), ("JMK325B7476MM-PR", 6.3, 20, "X7R"), ("VJ0603A391GXAPW1BC", 50, 2, "C0G"),
            ("T491A106K016AT", 16, 10, None), ("TAJB107K006RNJ", 6.3, 10, None),
            ("RC0603FR-0710KL", None, 1, None), ("RC0402JR-0710KL", None, 5, None), ("ERJ-3EKF1002V", None, 1, None),
            ("ERJ-3GEYJ103V", None, 5, None), ("CRCW060310K0FKEA", None, 1, None), ("RMCF0603JT10K0", None, 5, None),
            ("CR0603-FX-1002ELF", None, 1, None), ("RK73H1JTTD1002F", None, 1, None), ("0603WAF1002T5E", None, 1, None),
            ("MCR03EZPFX2201", None, 1, None), ("RC1608F103CS", None, 1, None)):
        d = MD.decode(mpn)
        assert d and (d["volts"], d["tol"], d["diel"]) == (volts, tol, diel), (mpn, d)


def test_ratings_that_are_no_percent_or_not_in_the_table_say_nothing():
    assert MD.decode("GRM1555C1H1R0CA01D")["tol"] is None                 # C: +-0.25 pF, no percent
    assert MD.decode("GRM1555C1H5R0FA01D")["tol"] is None                 # F below 10 pF: +-1 pF
    assert MD.decode("RC0603JR-070RL")["tol"] is None                     # a jumper has no tolerance
    assert MD.decode("C1608JB0J106K080AB")["diel"] is None                # JIS JB: not an EIA class
    assert MD.decode("CL10Q104KB8NNNC")["diel"] is None                   # Q: not in Samsung's table here


def test_a_part_worse_than_its_line_is_held_and_both_sides_are_named():
    s = _hold(designator="C2", value="10uF 50V", mpn="CL21A106KQCLNNC")
    assert "50 V" in s and "6.3 V" in s and "CL21A106KQCLNNC" in s and "10uF 50V" in s, s
    for line in (dict(value="22uF 10V", mpn="CL21A226MQQNNNE"), dict(value="22uF", description="22uF 10V", mpn="CL21A226MQQNNNE"),
                 dict(value="4.7uF", description="Cap Ceramic 4.7uF 16V X5R 0402", mpn="CL05A475MP5NRNC"),
                 dict(value="22uF", description="CAP CER 22uF 25V X7S 10% 1206", mpn="GRM31CC71E226ME15L"),       # 20 %
                 dict(value="10UF", description="CAP CER 10UF 6.3V X6S 0402", mpn="CL05A106MQ5NUNC"),              # X5R
                 dict(value="100n 50v", mpn="CC0402KRX7R7BB104"), dict(value="100n/6V3 X7R", mpn="CL05A104KQ5NNNC"),
                 dict(value="10uF", other_cells="Voltage: 25V", mpn="CL21A106KQCLNNC"),
                 dict(value="10uF", other_cells="Voltage Rating: 25", mpn="CL21A106KQCLNNC"),
                 dict(value="10uF", other_cells="Tolerance: 5%", mpn="CL21A106KQCLNNC"),
                 dict(value="10uF", other_cells="Dielectric: X7R", mpn="CL21A106KQCLNNC"),
                 dict(value="10uF 25V", mpn="T491A106K016AT")):
        s = _hold(designator="C1", **line)
        assert "worse than the line asks for" in s and line["mpn"] in s, (line, s)
    for line in (dict(value="10k 1%", mpn="RC0603JR-0710KL"), dict(value="10k", description="RES 10K 0.1% 0603", mpn="RC0603FR-0710KL"),
                 dict(value="10k", other_cells="Tol: 1", mpn="ERJ-3GEYJ103V")):
        assert "worse than the line asks for" in _hold(designator="R1", **line), line


def test_a_better_part_or_a_line_that_asks_nothing_is_not_held():
    for line in (dict(value="6.8nF", description="0603, X7R, 25V", mpn="CL10B682JB8NNNC"),                          # 50 V
                 dict(value="220p 50V X5R", mpn="CC0402KRX7R9BB221"), dict(value="2.2u 10V X5R", mpn="GRM155C81E225ME11D"),
                 dict(value="10uF/6.3V", mpn="CL10A106KP8NNNC"), dict(value="1u", description="3.3V rail, 6.3V part", mpn="CL05A105KQ5NNNC"),
                 dict(value="10uF 6V3", mpn="CL05A106MQ5NUNC"), dict(value="100nF 50V NP0/X7R", mpn="CL10B104KB8NNNC"),
                 dict(value="10uF +80%-20%", mpn="CL21A106KQCLNNC"), dict(value="10uF", other_cells="Price: 50", mpn="CL21A106KQCLNNC"),
                 dict(value="10uF", other_cells="Net: 12V", mpn="CL21A106KQCLNNC"), dict(value="10uF 16V", mpn="T491A106K016AT")):
        assert not _hold(designator="C1", **line), (line, line.get("bom_hold"))
    for line in (dict(value="5.23k 1%", mpn="TNPW06035K23BEEA"), dict(value="0R 1%", mpn="RC0603JR-070RL"),
                 dict(value="10k", description="RES 10K 5% 1/10W 0603", mpn="RC0603FR-0710KL"),
                 dict(value="10k 1% 50V", mpn="RC0603FR-0710KL")):
        assert not _hold(designator="R1", **line), (line, line.get("bom_hold"))


@lite
def test_a_lower_voltage_part_is_held_by_the_whole_run(tmp_path):
    got = _run(tmp_path, [dict(Reference="C2", Value="10uF 50V", Footprint=F8, MPN="CL21A106KQCLNNC"),
                          dict(Reference="C3", Value="10uF 6.3V", Footprint=F8, MPN="CL21A106KOQNNNE"),
                          dict(Reference="C5", Value="100nF 16V", Footprint=F6, MPN="CL10B104KB8NNNC")])
    _held(got["CL21A106KQCLNNC"], "50 V", "6.3 V", "CL21A106KQCLNNC")
    _ready(got["CL21A106KOQNNNE"], got["CL10B104KB8NNNC"])


def _item(folder, value="", mpn=""):
    return {"folder": f"Parts/{folder}", "name": mpn or value, "description": "",
            "parameters": [{"name": "Value", "value": value}, {"name": "Manufacturer Part Number", "value": mpn}]}


def test_ratings_written_without_spaces_are_read():
    weak, right = "CL21A106KQCLNNC", "CL21B105KBFNNNE"                  # 10 uF 6.3 V X5R; 1 uF 50 V X7R 10%
    for text in ("10uF,50V,X5R", "10uF50V", "10u50V", "10uF 0805,50V", "10UF,50V,X5R,10%", "10uF50V10%X5R"):
        for ln in (dict(value=text), dict(value="10uF", description=f"CAP,CER,{text},0805")):
            assert "asks for 50 V" in _hold(designator="C1", mpn=weak, **ln), ln
    for text in ("1uF50V10%X7R", "1uF 50V10% X7R", "1uF 0805,50V", "1uF,50V,X7R", "1uF50VX7R0805", "1uF 25V X7R"):
        assert not _hold(designator="C1", mpn=right, value="1uF", description=f"CAP {text}"), text
    assert not _hold(designator="C1", mpn=weak, value="10uF 6V3") and not _hold(designator="C1", mpn=weak, value="10uF 6,3V")
    for text in ("RESISTOR,4K7,1%,63mW", "4.7k06031%", "4.7k1%0603", "RES 4.7k 0402,1%"):
        assert "asks for 1% tolerance" in _hold(designator="R1", value="4.7k", description=text, mpn="RC0603JR-074K7L"), text
        assert not _hold(designator="R1", value="4.7k", description=text, mpn="RC0603FR-074K7L"), text
    for mpn in ("ERJ-3EKF1002V", "EEU-FR1V471", "C3216X7R1V106M", "GRM188R71H104KA93D", "CC0603KRX7R9BB104"):
        assert MD.ratings_in(mpn)["volts"] is None, mpn
    from ecadlib.change_diff import electrical_facts, same_rating        # change control and the wording check read alike
    assert electrical_facts("1uF50VX7R10%") == electrical_facts("1uF,50V,X7R,10%") == electrical_facts("1 uF 50 V X7R 10 %")
    assert same_rating("50V,X7R", "50V X7R") and not same_rating("10uF,50V", "10uF,16V")


def test_a_tolerance_column_of_stored_fractions_is_a_percent():
    for cell, kind, good, bad in (("0.01", "R", "RC0603FR-0710KL", "RC0603JR-0710KL"), ("1", "R", "RC0603FR-0710KL", "RC0603JR-0710KL"),
                                  ("0.1", "R", None, "RC0603FR-0710KL"), ("0.05", "R", "RC0603JR-0710KL", None),
                                  ("0.1", "C", "GRM188R71H104KA93D", "GCM188R71H104MA57D"), ("10", "C", "GRM188R71H104KA93D", "GCM188R71H104MA57D")):
        line = lambda m: dict(designator=f"{kind}1", value="10k" if kind == "R" else "100nF", mpn=m, other_cells=f"Tolerance: {cell}")
        assert not good or not _hold(**line(good)), (cell, good)
        assert not bad or "tolerance" in _hold(**line(bad)), (cell, bad)
    assert MD.ratings_in("0.5", "Tolerance (%)", "C")["tol"] == 0.5


@lite
def test_a_percent_an_excel_cell_shows_is_read_as_shown(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.append(["Designator", "Value", "Footprint", "MPN", "Description", "Tolerance"])
    for row in (("R1", "10k", R6, "RC0603FR-0710KL", "RES 10k 0603", 0.01), ("R2", "1k", R6, "RC0603JR-071KL", "RES 1k 0603", 0.1),
                ("R3", "2k", R6, "RC0603JR-072KL", "RES 2k 0603", 0.01)):
        wb.active.append(row)
        wb.active.cell(wb.active.max_row, 6).number_format = "0%"        # what Excel does when a person types 1%
    wb.save(tmp_path / "bom.xlsx")
    from ecadlib.bom_triage import read_bom
    lines = read_bom(tmp_path / "bom.xlsx")[0]
    assert [ln["other_cells"] for ln in lines] == ["Tolerance: 1%", "Tolerance: 10%", "Tolerance: 1%"]
    MD.fill_lines(lines)
    assert [bool(ln.get("bom_hold")) for ln in lines] == [False, False, True]


def test_the_part_searchs_ratings_are_compared_with_the_line():
    line = dict(designator="C1", value="10uF 50V", mpn="ZZC0805A106")                       # a number no code reads
    for row in ({"src_description": "CAP CER 10UF 6.3V X5R 0805"}, {"src_ratings": "6.3V 10.0% X5R"}):
        s = L.rating_clash(_item("Capacitors", "10uF 50V", line["mpn"]), line, row)
        assert s and s.startswith("rating: ") and "50 V" in s and "6.3 V" in s, (row, s)
        assert s in L._clashes({}, _item("Capacitors", "10uF 50V", line["mpn"]), line, row, "C")
    for row in ({"src_description": "CAP CER 10UF 50V X5R 0805"}, {"src_description": "CAP CER 10UF 100V X7R 0805"},
                {"src_description": "CAP CER 10UF 0805"}, {}):
        assert L.rating_clash(_item("Capacitors", "10uF 50V", line["mpn"]), line, row) is None, row
    r = dict(designator="R1", value="10k 0.1%", mpn="ZZR0603")
    assert "0.1% tolerance" in L.rating_clash(_item("Resistors"), r, {"src_ratings": "1.0%"})
    assert L.rating_clash(_item("Resistors"), dict(r, value="0R 1%"), {"src_ratings": "5.0%"}) is None
    assert L.rating_clash(_item("ICs"), dict(r, value="5V 1%"), {"src_description": "IC REG 3.3V 2%"}) is None


def test_the_part_searchs_specs_reach_the_row():
    from ecadlib import bom_triage as T, part_lookup as PL, providers as P
    from ecadlib.kicad_index import KiCadIndex

    class Src:
        name, specs = "digikey", PL.specs_from_pairs([("Voltage - Rated", "6.3V"), ("Tolerance", "±10%"),
                                                      ("Temperature Coefficient", "X5R")])

        def lookup(self, work):
            return P.from_part_info(PL.PartInfo("digikey", found=True, mpn="ZZC0805A106", manufacturer="Samsung", specs=self.specs),
                                    P.SourceResult("digikey"))
    line = dict(designator="C1", value="10uF 50V", mpn="ZZC0805A106")
    row = T.triage([dict(line)], KiCadIndex([]), [Src()], None)[0]
    assert MD.ratings_in(row["src_ratings"]) == {"volts": 6.3, "tol": 10, "diel": "X5R"}, row
    assert "6.3 V" in L.rating_clash(_item("Capacitors", "10uF 50V", line["mpn"]), line, row)
    Src.specs = {}
    assert T.triage([dict(line)], KiCadIndex([]), [Src()], None)[0]["src_ratings"] == ""


# ------------------------------------------------------- P10: the public codes that were missing, and "not read" said

def _dec(mpn):
    d = MD.decode(mpn)
    return d and (d["kind"], d["size"], float(f"{d['value']:.6g}"))


def test_uni_royal_codes_of_every_size():
    for mpn, want in (("0402WGF1002TCE", ("R", "0402", 10e3)), ("0402WGJ0103TCE", ("R", "0402", 10e3)), ("0805W8F1001T5E", ("R", "0805", 1e3)),
                      ("1206W4F2702T5E", ("R", "1206", 27e3)), ("0603WAF220KT5E", ("R", "0603", 2.2)), ("0603WAF100JT5E", ("R", "0603", 10)),
                      ("0402WGF0000TCE", ("R", "0402", 0)), ("0603WAF1002T5E", ("R", "0603", 10e3))):
        assert _dec(mpn) == want, (mpn, _dec(mpn))
    for mpn in ("0402WGF1002", "0402WGF1002TC", "0402WGF10021TCE", "0402WGX1002TCE", "0402WGF100MTCE"):
        assert _dec(mpn) is None, mpn


def test_walsin_and_fenghua_codes():
    for mpn, want, volts, diel in (("0603B152K500NT", ("C", "0603", 1.5e-9), 50, "X7R"), ("0402CG330J500NT", ("C", "0402", 33e-12), 50, "C0G"),
                                   ("1206B104K251NT", ("C", "1206", 100e-9), 250, "X7R"), ("0402B104K160CT", ("C", "0402", 100e-9), 16, "X7R"),
                                   ("0402CG3R3C500NT", ("C", "0402", 3.3e-12), 50, "C0G"), ("0603X475K6R3CT", ("C", "0603", 4.7e-6), 6.3, "X5R")):
        assert _dec(mpn) == want and (MD.decode(mpn)["volts"], MD.decode(mpn)["diel"]) == (volts, diel), (mpn, MD.decode(mpn))
    for mpn in ("0603B152K500", "0603Q152K500NT", "0603B1522K500NT", "0603B152K500NX"):
        assert _dec(mpn) is None, mpn


def test_panasonic_era_and_jumpers():
    for mpn, want in (("ERA-3AEB103V", ("R", "0603", 10e3)), ("ERA-6AEB9533V", ("R", "0805", 953e3)), ("ERA-8AEB1152V", ("R", "1206", 11.5e3)),
                      ("ERA-2ARC102X", ("R", "0402", 1e3)), ("ERJ-2GE0R00X", ("R", "0402", 0)), ("ERJ-3GEY0R00V", ("R", "0603", 0)),
                      ("ERJ-6GEY0R00V", ("R", "0805", 0))):
        assert _dec(mpn) == want, (mpn, _dec(mpn))
    for mpn in ("ERA-3AEB103", "ERA-4AEB103V", "ERA-3AEX103V", "ERJ-3GEY0R00", "ERJ-3GEY0R01V"):
        assert _dec(mpn) is None, mpn


def test_vishay_hp_and_the_makers_jumpers():
    for mpn, want in (("CRCW0402100RFKEDHP", ("R", "0402", 100)), ("CRCW080522R0FKEAHP", ("R", "0805", 22)), ("CRCW2512200RFKEGHP", ("R", "2512", 200)),
                      ("CRCW04020000Z0ED", ("R", "0402", 0)), ("CRCW04020000ZSTD", ("R", "0402", 0)), ("CRCW06030000Z0EA", ("R", "0603", 0)),
                      ("CR0603-J/-000ELF", ("R", "0603", 0)), ("CR0402-J/-000GLF", None), ("RK73Z1ETTP", ("R", "0402", 0)),
                      ("RK73Z1JTTD", ("R", "0603", 0)), ("RK73Z2ATTD", ("R", "0805", 0)), ("RMCF0402ZT0R00", ("R", "0402", 0)),
                      ("RMCF0603ZT0R00", ("R", "0603", 0)), ("RMCF0805ZT0R00", ("R", "0805", 0))):
        assert _dec(mpn) == want, (mpn, _dec(mpn))
    for mpn in ("CRCW0402100RFKEDHQX", "CRCW04020000", "CRCW04020000X0ED", "RK73Z1ETT", "RK73Z9ETTP", "RMCF0402XT0R00"):
        assert _dec(mpn) is None, mpn


def test_the_real_line_with_another_value_is_held_and_the_right_ones_are_not():
    s = _hold(designator="C28,C29", value="4.7uF", footprint="C0603", mpn="0603B152K500NT")
    assert "4.7uF" in s and "1.5nF" in s and "0603B152K500NT" in s, s
    for v, m in (("1k", "0402WGF1002TCE"), ("1k", "ERA-3AEB103V"), ("10k", "CRCW0402100RFKEDHP"), ("10k", "CRCW04020000Z0ED")):
        assert m in _hold(designator="R1", value=v, mpn=m), (v, m)
    for v, m in (("10k", "0402WGF1002TCE"), ("2.2", "0603WAF220KT5E"), ("30.9 kohm", "ERA-3ARB3092V"), ("22", "CRCW080522R0FKEAHP"),
                 ("0R", "CRCW02010000Z0ED"), ("0.0OHM", "ERJ-2GE0R00X"), ("0.0 Ohm", "CR0603-J/-000ELF"), ("0R00", "RK73Z1ETTP")):
        assert not _hold(designator="R1", value=v, mpn=m), (v, m)


def test_a_code_two_makers_share_is_both_makers():
    for maker in ("FH", "FH(??)", "FH (Guangdong Fenghua Advanced Tech)", "Walsin", "Walsin Technology", "Fenghua"):
        assert L.maker_clash({"mpn": "0402CG330J500NT", "manufacturer": maker}, {}) is None, maker
    assert "Yageo" in L.maker_clash({"mpn": "0402CG330J500NT", "manufacturer": "Yageo"}, {})


@lite
def test_a_value_nothing_could_compare_is_said_on_the_part(tmp_path):
    got = _run(tmp_path, [dict(Reference="C1", Value="10uF", Footprint=F4, MPN="885012205018"),
                          dict(Reference="R1", Value="10k", Footprint=R4, MPN="0402WGF1002TCE"),
                          dict(Reference="R2", Value="4k7", Footprint=R4, MPN="")])
    note = lambda i: [r for r in i["librarian"]["review"] if "value not checked" in r]
    assert note(got["885012205018"]) and "885012205018" in note(got["885012205018"])[0], got["885012205018"]["librarian"]
    _ready(*got.values())
    assert not note(got["0402WGF1002TCE"]) and not note(got["4k7"]), got["0402WGF1002TCE"]["librarian"]


def test_a_part_search_that_names_the_value_leaves_no_such_note():
    item, line = _item("Capacitors", "10uF", "885012205018"), dict(value="10uF", mpn="885012205018")
    assert L.value_unchecked(item, {"found": {}}, line)
    assert L.value_unchecked(item, {"found": {"description": ("CAP CER 10UF 10V X7R 0402", "DigiKey part data")}}, line) is None
    assert L.value_unchecked(_item("ICs", "LM358", "LM358DR"), {"found": {}}, line) is None


# --------------------------------------------- P1b / BOM-8: the Value and the part number cell name two different parts

def test_a_value_that_is_another_part_is_held_and_both_are_named():
    for value, mpn in (("SI2318CDS", "AO3400A"), ("AMS1117-5.0", "AMS1117-3.3"), ("BC857", "BC847"), ("SMAJ24A", "SMAJ12A"),
                       ("XC6220B331MR", "AP2112K-3.3"), ("BSS84", "2N7002"), ("AO3401A", "AO3400A"), ("2SC2712", "MMBT3904"),
                       ("NCP18WF104F03RC", "NCP18XH103F03RB"), ("103KT1608T-1P", "NCU18XH103F60RB"), ("FDN340P", "AO3401A"),
                       ("SN74LVC2G241DCUR", "SN74LVC2G241YZPR"), ("LTC6255IDC#TRMPBF", "LTC6255CS6#TRMPBF"), ("SS14", "B140-13-F"),
                       ("STM32F103CBT6", "STM32F103C8T6"), ("BSS138", "2N7002,215"), ("74HC14", "74HCT14D"), ("TSOP343xx", "TSOP4838")):
        s = _hold(designator="Q1", value=value, mpn=mpn)
        assert "two different parts" in s and value in s and mpn in s, (value, mpn, s)


def test_two_numbers_of_one_part_are_not_two_parts():
    for value, mpn in (("2N3904", "MMBT3904"), ("2N2222", "MMBT2222A"), ("1N4148", "LL4148"), ("1N4148", "1N4148W-7-F"), ("R10K", "RC0603JR-0710KL"),
                       ("RC0603FR-0710KL", "RC0603FR-1310KL"), ("GRM188R71H104KA93D", "GRM188R71H104KA93J"), ("SS14", "C2480"),
                       ("SN74LVC1G125DBVT", "SN74LVC1G125DBVR")):
        line = dict(designator="X1", value=value, mpn=mpn)
        assert not _hold(**line) and MD.fill_lines([line]) == 0 and not line.get("bom_note"), (value, mpn, line)
    for value, mpn in (("LM7805", "L7805CV"), ("AMS1117-3.3", "LM1117MPX-3.3"), ("MAX3232", "SP3232EEN"), ("AMS1117-3.3", "NCP1117ST33T3G")):
        line = dict(designator="U1", value=value, mpn=mpn)
        MD.fill_lines([line])
        assert not line.get("bom_hold") and "two makers" in line["bom_note"], line
    for value, mpn in (("BC847B", "BC857B"), ("2N3904", "MMBT3906"), ("LM7805", "L7812CV"), ("AMS1117-3.3", "NCP1117ST50T3G"), ("1N4001", "CD4001BE"),
                       ("R10K", "RC0603JR-0747KL"), ("GRM188R71H104KA93D", "GRM188R71C104KA01D"), ("1N5819", "SS14"),
                       ("SN74LVC2G241DCUR", "SN74LVC2G241YZPR"), ("IRLML6401", "IRLML6402")):
        assert "name two different parts" in _hold(designator="X1", value=value, mpn=mpn), (value, mpn)


@lite
def test_two_makers_numbers_are_said_in_the_review(tmp_path):
    got = _run(tmp_path, [dict(Reference="U1", Value="MAX3232", Footprint="Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", MPN="SP3232EEN", Description="RS-232")])
    assert "Value MAX3232 and the part number SP3232EEN are numbers of two makers for a similar part" in got["SP3232EEN"]["librarian"]["review"]


def test_an_adjustable_regulator_beside_a_fixed_voltage_is_another_part():
    for value, mpn in (("AMS1117-ADJ", "AMS1117-3.3"), ("AMS1117-3.3", "AMS1117-ADJ"), ("LM2596-ADJ", "LM2596S-5.0/NOPB"),
                       ("LM2596S-12", "LM2596S-ADJ"), ("LM2596-ADJ", "LM2596S-12")):
        assert "name two different parts" in _hold(designator="U1", value=value, mpn=mpn), (value, mpn)
    for value, mpn in (("LM2596-ADJ", "LM2596SX-ADJ/NOPB"), ("AMS1117-ADJ", "AMS1117"), ("LD1117-ADJ", "LD1117STR"),
                       ("LM317-ADJ", "LM317DCYR"), ("AP2112-ADJ", "AP2112K-ADJTRG1"), ("LM2596-5.0", "LM2596S-5.0/NOPB")):
        assert not _hold(designator="U1", value=value, mpn=mpn), (value, mpn)


def test_a_short_form_a_symbol_name_or_a_function_is_the_same_part():
    for value, mpn in (("AO3400A", "AO3400A"), ("AO3400", "AO3400A"), ("74HC595", "SN74HC595DR"), ("STM32F407VETx", "STM32F407VET6"),
                       ("ADS131M08xPBS", "ADS131M08IPBSR"), ("LT3042xMSE", "LT3042EMSE#PBF"), ("LTC6957xMS-2", "LTC6957HMS-2#PBF"),
                       ("APS6404L-3SQRx-SN", "APS6404L-3SQR-SN"), ("LM1117-3.3", "LM1117IMPX-3.3/NOPB"), ("AMS1117-3V3", "AMS1117-3.3"),
                       ("MCP2515-I/SO", "MCP2515T-I/SO"), ("SG3225VAN-250Mhz", "SG3225VAN 250.000000M-KEGA3"),
                       ("ESP32-S3-DevKitC-1-N16R8", "ESP32-S3-N16R8"), ("LM2596-SMD", "LM2596S-5.0"), ("XC6203-SOT-89-3", "XC6203P332PR-G"),
                       ("OLED-128O064D", "O128O064DBPP3N0000"), ("IS42S16160J-6BL", "870-42S16160J6BL"), ("max3232", "MAX3232ESE+T"),
                       ("USB_C_Receptacle_USB2.0_14P", "HC-TYPE-C-16P-01A"), ("LCD_MSP4031", "BM14B-GHS-TBT(LF)(SN)"),
                       ("NMOSFET_SOT23-GSD", "AO3400A"), ("C_u47", "EMK107B7474KA-T"), ("4x10k", "4D03WGJ0103T5E"), ("SIL6", "M20-9990645"), ("XT30PB(2+2)-M", "XT30(2+2)PB-M.G.B"),
                       ("BTN1", "BM02B-GHS-TBT(LF)(SN)"), ("CJ125", "1267379259"), ("NTC-10K-3950", "NCP18XH103F03RB"),
                       ("ESD-5V0", "PESD5V0S1BA"), ("LED-RED-0603", "LTST-C191KRKT"), ("16MHz", "ABM8-16.000MHZ-B2-T"), ("10uF25V", "CL21A106KAYNNNE"), ("4R7M-0630", "FXL0630-4R7-M"),
                       ("100nF50V0402X7R", "CC0402KRX7R9BB104"), ("10KJ1206", "RC1206JR-0710KL"), ("32kHz768", "NX2012SA-32.768K-STD-MUB-1"), ("74HC14", "SN74HC14DR"),
                       ("SMBJ5.0A", "D_Zener"), ("SN74AHCT125RGYR", "IC BUS BUFFER TRI-ST QD 14VQFN"), ("TE0720-JB1,TE0720-JB2", "LSHM-150-04.0-L-DV")):
        s = _hold(designator="U1", value=value, mpn=mpn)
        assert "two different parts" not in s, (value, mpn, s)


# ------------------------------------------------------------- BOM-4: several different part numbers in one cell

@lite
def test_a_list_of_different_parts_is_held_and_true_alternates_are_not(tmp_path):
    got = _run(tmp_path, [
        dict(Reference="R1,R2", Value="", Footprint=R6, MPN="RC0603FR-0710KL, RC0603FR-07100RL"),
        dict(Reference="C1,C2", Value="", Footprint=F4, MPN="CL05C100JB5NNNC; GRM155R60J474KE19D"),
        dict(Reference="R3", Value="10k", Footprint=R6, MPN="ERJ-3EKF1002V,RC0402FR-0710KL"),            # the size differs
        dict(Reference="R4", Value="4.7k", Footprint=R6, MPN="RC0603FR-074K7L / 0603WAF4701T5E"),
        dict(Reference="C3", Value="100nF", Footprint=F6, MPN="CL10B104KB8NNNC or CC0603KRX7R9BB104")])
    _held(got["RC0603FR-0710KL"], "RC0603FR-0710KL", "RC0603FR-07100RL", "10kΩ", "100Ω")
    _held(got["CL05C100JB5NNNC"], "GRM155R60J474KE19D", "10pF", "470nF")
    _held(got["ERJ-3EKF1002V"], "0603", "0402")
    _ready(got["RC0603FR-074K7L"], got["CL10B104KB8NNNC"])


def test_listed_numbers_the_codes_cannot_read_are_left_to_the_note():
    assert MD.listed_parts(["LM358DR", "TL072CDR"]) == "" and MD.listed_parts(["RC0603FR-0710KL", "LM358DR"]) == ""
    assert MD.listed_parts(["RC0603FR-0710KL"]) == ""
    assert "tantalum" in MD.listed_parts(["T491A106K016AT", "CL31A106KOHNNNE"])                     # another kind, another land


# ----------------------------------------------- BOM-16 / P7: an order code in an unread column contradicts its line

def test_an_order_code_that_contradicts_the_line_is_held():
    for line, words in ((dict(designator="R36", value="47R", footprint=R6, other_cells="Digikey PN: RMCF0805JT10K0CT-ND"),
                         ("RMCF0805JT10K0CT-ND", "10kΩ", "47R", "0805", "0603")),
                        (dict(designator="R73,R76", value="56.2K", footprint=R6, other_cells="Mouser: 603-RC0402FR-0756K2L"), ("0402", "0603")),
                        (dict(designator="R13", value="4.7k", footprint="0603R-1K", other_cells="Order: RMCF0603FT1K00TR-ND"), ("1kΩ", "4.7k")),
                        (dict(designator="C1-C6", value="100nf", footprint=F8, libref="08055A150JAT2A"), ("08055A150JAT2A", "15pF", "100nf"))):
        s = _hold(**line)
        assert all(w in s for w in words), (line, s)


def test_an_order_code_that_agrees_or_cannot_be_read_is_silent():
    for line in (dict(designator="R1", value="10k", footprint=R6, other_cells="Digikey PN: RMCF0603JT10K0CT-ND | Price: 0.10"),
                 dict(designator="R1", value="10k", footprint=R6, other_cells="Mouser: 603-RC0603FR-0710KL"),
                 dict(designator="R1", value="10k", footprint=R6, other_cells="Digikey PN: 311-10.0KHRCT-ND | Farnell: 9330399"),
                 dict(designator="C1", value="0.1uF", footprint=F6, libref="GRM188R71H104KA93D"),
                 dict(designator="U1", value="LM358", footprint="SOIC-8", other_cells="Pull-up: RC0402FR-071KL"),
                 dict(designator="R1", value="", footprint=R6, other_cells="Digikey PN: RMCF0603JT10K0CT-ND"),
                 dict(designator="C5", value="10uF", footprint=F8, mpn="CL21A106KAYNNNE",                # its own number agrees
                      other_cells="Reference BOM (original): C1206C106J3RACAUTO")):
        assert not _hold(**line), (line, line.get("bom_hold"))


@lite
def test_a_contradicting_order_code_holds_in_the_whole_run(tmp_path):
    got = _run(tmp_path, [{"Reference": "R36", "Value": "47R", "Footprint": R6, "Digikey PN": "RMCF0805JT10K0CT-ND"},
                          {"Reference": "R37", "Value": "4k7", "Footprint": R6, "Digikey PN": "RMCF0603JT4K70CT-ND"}])
    _held(got["47R"], "RMCF0805JT10K0CT-ND")
    _ready(got["4k7"])


def test_an_order_code_in_the_part_number_cell_is_compared_too():
    for ln in (dict(digikey="RMCF0603JT10K0CT-ND"), dict(mpn="603-RC0603JR-0710KL"), dict(other_cells="Mouser Part Number: 603-RC0603JR-0710KL")):
        assert "10kΩ, not 47R" in _hold(designator="R1", value="47R", footprint=R6, **ln), ln
        assert "an 0603, not the 0805" in _hold(designator="R1", value="10k", footprint="Resistor_SMD:R_0805_2012Metric", **ln), ln
        assert "asks for 1% tolerance" in _hold(designator="R1", value="10k 1%", footprint=R6, **ln), ln
        assert not _hold(designator="R1", value="10k", footprint=R6, **ln) and not _hold(designator="R1", value="10k 5%", footprint=R6, **ln), ln
    for ln in (dict(digikey="311-1088-1-ND"), dict(digikey="WM15144-ND"), dict(mpn="302-S101")):       # no maker's code reads it
        assert not _hold(designator="R1", value="47R", footprint=R6, **ln), ln


@lite
def test_a_digikey_number_of_another_value_holds_in_the_whole_run(tmp_path):
    items = _run(tmp_path, [{"Designator": d, "Value": v, "Footprint": R6, "MPN": m, "Description": "Resistor"} for d, v, m in (
        ("R1", "47R", "RMCF0603JT10K0CT-ND"), ("R2", "22k", "RMCF0603JT22K0CT-ND"))])
    _held(items["47R"], "RMCF0603JT10K0CT-ND", "10kΩ, not 47R")
    _ready(items["22k"])


# ------------------------------------------------------------------------------ BOM-11: a bare number on a capacitor

def _clash(folder, value, description="", mpn="", found=""):
    return L.value_clash(_item(folder, value, mpn), dict(value=value, description=description, mpn=mpn), {"src_description": found})


def test_a_bare_capacitor_number_no_usual_reading_of_which_agrees_is_held():
    assert "0.1" in _clash("Capacitors", "0.1", "Ceramic capacitor 10uF")
    assert "10" in _clash("Capacitors", "10", "CAP CER 0.1UF 16V X7R 0402")
    assert "part search" in _clash("Capacitors", "104", found="CAP CER 10UF 6.3V X5R 0402")
    for value, mpn in (("0.1", "GRM155R61A106ME11D"), ("100", "GRM155R61A106ME11D"), ("10", "GRM155R71C104KA88D"), ("103", "GRM155R71C104KA88D")):
        s = _hold(designator="C1", value=value, footprint="0402", mpn=mpn)
        assert mpn in s and "one of the two is wrong" in s, (value, mpn, s)


def test_a_bare_capacitor_number_that_reads_as_its_part_is_not_held():
    for value, mpn in (("0.1", "GRM155R71C104KA88D"), ("10", "GRM155R61A106ME11D"), ("104", "GRM155R71C104KA88D"), ("22", "GRM1555C1H220JA01D"),
                       ("4700", "GRM155R71H472KA01D"), ("0.047", "GRM155R71C473KA01D"), ("1", "CL05A105KQ5NNNC")):
        assert not _hold(designator="C1", value=value, footprint="0402", mpn=mpn), (value, mpn)
    for value, desc in (("0.1", "CAP CER 0.1UF 16V X7R 0402"), ("104", "Ceramic capacitor 100nF"), ("22", "CAP 22pF 50V"), ("104", "Cap SMD"),
                        ("2", "Capacitor_SMD:C_0603_1608Metric")):
        assert _clash("Capacitors", value, desc) is None, (value, desc)


# --------------------------------------------------------------- P12: one value reader for the description's spellings

def test_a_value_the_description_spells_another_way_is_compared():
    for value, desc in (("200K", "RES 0402 22r 63mW 1%"), ("10k", "RES 0.1r 1% 2512"), ("1k", "Resistor 10 k 0603"), ("0.01R", "Shunt 20mR 1W"),
                        ("0.01R", "Shunt 20 mOhm 1W"), ("220R", "RES 22E 5% 0603"), ("100k", "R 4r7 0603")):
        assert "another value" in (_clash("Resistors", value, desc) or ""), (value, desc)
    assert "another value" in _clash("Capacitors", "1uF", "CAP CER 0,1uF 16V 0402")
    for value, desc in (("22R", "RES 0402 22r 63mW 1%"), ("0.1R", "RES 0.1r 1% 2512"), ("10k", "Resistor 10 k 0603"), ("0.02R", "Shunt 20mR 1W"),
                        ("20mR", "Shunt 0.02 Ohm"), ("22R", "RES 22E 5% 0603"), ("4.7R", "R 4r7 0603"), ("10k", "RES 0603,10k,1%"),
                        ("10k", "RES SMD 5% 1/10W 0603 100ppm"), ("10k", "Pull-up, 3.3V, 0603")):
        assert _clash("Resistors", value, desc) is None, (value, desc)
    assert _clash("Capacitors", "0.1uF", "CAP CER 0,1uF 16V 0402") is None and _clash("Capacitors", "10uF", "CAP C1,10uF") is None


def test_a_formula_beside_a_value_its_part_number_confirms_is_no_second_value():
    s = "ICHG = 890/R = 1.0 A (590R -> 1.5 A)"
    assert _clash("Resistors", "887 1%", s, "CRCW0402887RFKED") is None
    assert "another value" in _clash("Resistors", "887 1%", "RES 590R 1% 0402")
    for value, desc in (("1.13k 1%", "IIN_MAX = 1610/R = 1.42 A"), ("8m 3W", "Fit instead of the 7 mOhm R5"), ("75k", "FB bottom (was 100 k)")):
        assert _clash("Resistors", value, desc) is None, (value, desc)


def test_a_decimal_comma_is_read_when_the_description_gives_the_value():
    from ecadlib.altium_export import description_value
    assert description_value("CAP CER 0,1uF 16V 0402", "Capacitors") == "0,1uF"                  # was '1uF'; the BOM's spelling
    assert description_value("RES 4,7k 0603", "Resistors") == "4,7k" and description_value("RES 0603,10k", "Resistors") == "10k"
    assert description_value("CAP CER 0,047uF", "Capacitors") == "0,047uF"
    assert description_value("CAP CER 4,700 pF", "Capacitors") == ""                              # 4.7 or 4700; was '700 pF'
    assert description_value("RES 22r 0603", "Resistors") == "22r"
    assert description_value("RES 10 k 0603", "Resistors") == ""                                  # compared, never filled in


def test_a_decimal_comma_in_a_value_is_not_cut_off():
    for value, mpn in (("47,5", "RC0603FR-0747RL"), ("1,5", "RC0603FR-071RL"), ("47,5 1%", "RC0603FR-0747RL"),
                       ("47,0603", "RC0603FR-07470RL")):
        assert "one of the two is wrong" in _hold(designator="R1", value=value, mpn=mpn), value
    for value, mpn in (("47,5", "RC0603FR-0747R5L"), ("1,5", "RC0603FR-071R5L"), ("47,5%", "RC0603JR-0747RL"),
                       ("100,1%", "RC0603FR-07100RL"), ("100,0603", "RC0603FR-07100RL"), ("22,1/10W", "RC0603FR-0722RL"),
                       ("4,7,5%", "RC0603JR-074R7L")):
        assert not _hold(designator="R1", value=value, mpn=mpn), value


def test_a_number_that_reads_two_ways_clashes_only_when_neither_agrees_and_fills_nothing():
    for value, text in (("100", "RES 4,700 OHM 1% 0603"), ("100R", "RES 10,000 OHM 1% 0603"), ("10k", "RES 100,000 OHMS 1% 0603"),
                        ("100R", "RES 20 MOHM 1% 1W 2512"), ("1", "RES 20MR 1% 2512")):
        assert "names another value" in (_clash("Resistors", value, text) or ""), (value, text)
    for value, text in (("4.7k", "RES 4,700 OHM 1% 0603"), ("100k", "RES 100,000 OHM 1% 0603"), ("1M", "RES 1,000,000 OHM 1% 0603"),
                        ("0.02", "RES 20 MOHM 1% 1W 2512"), ("20mR", "RES 20 MOHM 1% 1W 2512"), ("20M", "RES 20MOHM 1% 1W 2512")):
        assert not _clash("Resistors", value, text), (value, text)
    assert _clash("Capacitors", "100nF", "CAP CER 4,700PF 50V X7R 0603") and not _clash("Capacitors", "4.7nF", "CAP CER 4,700PF 50V X7R 0603")
    for cat, text in (("Resistors", "RES 100,000 OHM 1% 0603"), ("Resistors", "RES 20MOHM 1% 2512"), ("Capacitors", "CAP CER 4,700PF 50V X7R")):
        assert description_value(text, cat) == "", text                          # ('000 OHM', 20 megohm and '700PF' before)
    assert description_value("RES 1,000,000 OHM 1% 0603", "Resistors") == "1000000 OHM"


def test_an_empty_value_is_filled_when_one_reading_of_the_description_is_the_part():
    for text, mpn, value in (("CAP CER 4,700PF 50V X7R 0603", "CL10B472KB8NNNC", "4.7nF"), ("RES 4,700 OHM 1% 0603", "RC0603FR-074K7L", "4.7kΩ")):
        ln = {"designator": f"{text[0]}1", "value": "", "description": text, "mpn": mpn}
        assert MD.fill_lines([ln]) == 1 and ln["value"] == value and not ln.get("bom_hold"), ln
    assert "names another value" in _hold(designator="C1", value="", description="CAP CER 4,700PF 50V X7R 0603", mpn="CL10B471KB8NNNC")
    assert "names another value" in _hold(designator="R1", value="", description="RES 4.7K or 10K", mpn="RC0603FR-074K7L")


@lite
def test_a_value_beside_a_description_of_another_is_held_in_the_whole_run(tmp_path):
    rows = [{"Designator": d, "Value": v, "Footprint": R6, "Manufacturer Part Number": m, "Description": t} for d, v, m, t in (
        ("R1", "47,5", "RC0603FR-0747RL", "RES 47,5 OHM 1% 0603"), ("R2", "100", "RC0603FR-07100RL", "RES 4,700 OHM 1% 0603"),
        ("R3", "100k", "RC0603FR-07100KL", "RES 100,000 OHM 1% 0603"), ("R4", "47,5", "RC0603FR-0747R5L", "RES 47,5 OHM 1% 0603"))]
    items = _run(tmp_path, rows)
    _held(items["RC0603FR-0747RL"], "Value 47,5 but the part number RC0603FR-0747RL is 47Ω")
    _held(items["RC0603FR-07100RL"], "'RES 4,700 OHM 1% 0603' names another value")
    _ready(items["RC0603FR-07100KL"], items["RC0603FR-0747R5L"])


# ----------------------------------------------------------- P4: a ferrite bead's number on another kind of line

def test_a_beads_number_on_an_inductance_or_a_resistor_line_is_held():
    for line, words in ((dict(designator="L301", value="10u", mpn="MPZ1005S300CT000", manufacturer="TDK"), ("10u", "MPZ1005S300CT000")),
                        (dict(designator="L2", value="2.2uH", mpn="BLM21PG221SN1D"), ("2.2uH", "BLM21PG221SN1D")),
                        (dict(designator="L3", value="", mpn="BLM21PG221SN1D", description="IND 2.2UH 20% 0805"), ("2.2UH", "BLM21PG221SN1D")),
                        (dict(designator="R9", value="600R", mpn="BLM18AG601SN1D"), ("R9", "BLM18AG601SN1D")),
                        (dict(designator="R9, R10", value="600R@100MHz", mpn="BLM18AG601SN1D"), ("R9", "BLM18AG601SN1D"))):
        s = _hold(**line)
        assert "ferrite bead" in s and all(w in s for w in words), (line, s)


def test_a_bead_on_a_beads_or_an_inductors_line_is_not_held():
    for line in (dict(designator="FB1", value="600R", mpn="BLM18AG601SN1D"), dict(designator="L1", value="120R", mpn="BLM18PG121SN1D"),
                 dict(designator="L1", value="600R@100MHz", mpn="BLM18AG601SN1D"), dict(designator="FB2", value="", mpn="BLM15AX102SN1D"),
                 dict(designator="L4", value="30 Ohm @ 100 MHz", mpn="MPZ1005S300CT000", description="FERRITE BEAD 30 OHM 0402 1LN"),
                 dict(designator="FB3", value="1k@100MHz", mpn="BLM15AX102SN1D"), dict(designator="", value="600R", mpn="BLM18AG601SN1D"),
                 dict(designator="FB4", value="0R", mpn="RC0603JR-070RL"),                     # a resistor fitted in a bead's place
                 dict(designator="L5", value="10uH", mpn="LQM18PN2R2MFH"), dict(designator="R1", value="10k", mpn="RC0603FR-0710KL")):
        assert not _hold(**line), line


@lite
def test_a_bead_on_an_inductance_is_held_by_the_whole_run(tmp_path):
    got = _run(tmp_path, [{"Reference": "L301", "Value": "10u", "Footprint": "Inductor_SMD:L_0402_1005Metric", "MPN": "MPZ1005S300CT000", "Manufacturer": "TDK"},
                          {"Reference": "FB1", "Value": "120R", "Footprint": "Inductor_SMD:L_0603_1608Metric", "MPN": "BLM18PG121SN1D", "Manufacturer": "Murata",
                           "Description": "FERRITE BEAD 120 OHM 0603 1LN"}])
    _held(got["MPZ1005S300CT000"], "10u", "ferrite bead")
    _ready(got["BLM18PG121SN1D"])


def test_every_line_hold_is_told_in_plain_words():
    from ecadlib import messages as M
    lines = (dict(designator="C1", value="10uF 50V", mpn="CL21A106KQCLNNC"), dict(designator="TR1", value="SI2318CDS", mpn="AO3400A"),
             dict(designator="L1", value="10u", mpn="MPZ1005S300CT000"), dict(designator="R9", value="600R", mpn="BLM18AG601SN1D"),
             dict(designator="R36", value="47R", footprint=R6, other_cells="Digikey PN: RMCF0805JT10K0CT-ND"))
    for hold in [_hold(**ln) for ln in lines] + ["the MPN cell lists different parts (A is a 10k\u03a9 0603 resistor, B a 1k\u03a9 0603 "
                                                 "resistor): give each part its own BOM line"]:
        got = M.explain(f"verify: BOM line X1, X2: {hold}")
        assert hold and got["code"] == "mpn_decode.line_clash" and "contradicts itself" in got["text"], (hold, got)


# ------------------------------------------------------------- P5: what the line's own LCSC number is, always looked up

JLC = {"C25804": ("0603WAF1002T5E", "0603", "-55℃~+155℃ 100mW 10kΩ 75V Thick Film Resistor ±1% ±100ppm/℃ 0603 Chip Resistor - Surface Mount ROHS"),
       "C17888": ("1206W4F0000T5E", "1206", "-55℃~+155℃ 0Ω 200V 250mW Thick Film Resistor ±1% ±800ppm/℃ 1206 Chip Resistor - Surface Mount ROHS"),
       "C1525": ("CL05B104KO5NNNC", "0402", "100nF 16V X7R ±10% 0402 Multilayer Ceramic Capacitors MLCC - SMD/SMT ROHS"),
       "C15525": ("CL05A106MQ5NUNC", "0402", "10uF 6.3V X5R ±20% 0402 Multilayer Ceramic Capacitors MLCC - SMD/SMT ROHS"),
       "C16133": ("TAJB107K006RNJ", "CASE-B-3528-21(mm)", "-55℃~+125℃ 1.7Ω@100kHz 100uF 6.3V ±10% CASE-B-3528-21(mm) Tantalum Capacitors ROHS"),
       "C7171": ("TAJA106K016RNJ", "CASE-A-3216-18(mm)", "-55℃~+125℃ 3Ω@100kHz 10uF 16V ±10% CASE-A-3216-18(mm) Tantalum Capacitors ROHS")}


class _Shop:
    """JLCPCB's part search answering for the LCSC numbers of JLC (parts=None: it refuses every request, as it does
    from the cloud); EasyEDA's record by LCSC number names the part number only."""
    offline = False

    def __init__(self, parts=JLC, easyeda=None):
        self.parts, self.easyeda, self.asked, self.log = parts, easyeda or {}, [], []

    def post(self, url, body, headers=None, **kw):
        code = json.loads(body)["keyword"]
        self.asked.append(code)
        if self.parts is None:
            return Response(403, "", error="HTTP 403")
        rows = [dict(componentCode=code, componentModelEn=m, componentBrandEn="", componentSpecificationEn=p, describe=d)
                for m, p, d in [self.parts[code]]] if code in self.parts else []
        return Response(200, json.dumps({"data": {"componentPageInfo": {"list": rows}}}))

    def get(self, url, headers=None, **kw):
        code = url.split("/products/")[-1].split("/")[0]
        if code not in self.easyeda:
            return Response(404, "", error="HTTP 404")
        return Response(200, json.dumps({"success": True, "result": {"dataStr": {"head": {"c_para": {
            "Manufacturer Part": self.easyeda[code]}}}, "packageDetail": {"title": "R0603"}}}))


def _asked(shop, **line):
    """One BOM line's triage row with JLCPCB's search (and EasyEDA) allowed."""
    from ecadlib import bom_triage as T, providers as P
    from ecadlib.kicad_index import KiCadIndex
    provs = [P.JLCPCBSearch(shop)] + ([P.EasyEDA(shop)] if shop.easyeda else [])
    return T.triage([dict({"designator": "R1", "qty": "1"}, **line)], KiCadIndex([]), provs, shop)[0]


def test_an_lcsc_number_is_looked_up_on_a_line_with_its_own_description():
    shop = _Shop()
    row = _asked(shop, value="100k", description="SMD resistor", lcsc="C25804")
    assert shop.asked == ["C25804"] and "10kΩ" in row["src_lcsc"] and "0603" in row["src_lcsc"], row
    assert row["src_description"] == ""                                       # the BOM's own description stays the part's
    assert _asked(_Shop(), value="100k", description="SMD resistor")["src_lcsc"] == ""                     # no number, no ask
    assert "10kΩ" in _asked(_Shop(None, {"C25804": "0603WAF1002T5E"}), value="100k", description="x", lcsc="C25804")["src_lcsc"]
    assert _asked(_Shop(None, {"C25804": "XYZ-1"}), value="100k", description="x", lcsc="C25804")["src_lcsc"] == ""
    row = _asked(_Shop(None, {"C20917": "AO3400A"}), designator="Q1", mpn="AO3400A", value="AO3400A", description="x", lcsc="C20917")
    assert row["src_lcsc"] == "AO3400A", row                                  # EasyEDA names the line's own part: compared


def test_a_part_the_library_has_is_asked_about_too_and_a_list_of_makers_is_no_listing():
    from types import SimpleNamespace
    from ecadlib import bom_triage as T, providers as P
    from ecadlib.kicad_index import KiCadIndex
    idx, shop = KiCadIndex([]), _Shop(JLC, {"C25804": "0603WAF1002T5E"})
    idx.footprints["Own:R_0603"] = {"path": ""}
    idx.match = lambda *a, **k: (SimpleNamespace(lib="Own", name="R", props={"Footprint": "Own:R_0603"}), "value")
    line = {"designator": "R1", "qty": "1", "value": "100k", "footprint": "R_0603", "lcsc": "C25804"}
    row = T.triage([line], idx, [P.JLCPCBSearch(shop), P.EasyEDA(shop)], shop)[0]
    assert row["status"] == "in_library" and "10k" in row["src_lcsc"] and shop.asked == ["C25804"], row
    assert row["src"] == row["src_description"] == "", row                  # nothing else of the part is looked up or filled
    clones = [dict(componentCode=c, componentModelEn="LM358DR", componentBrandEn=m, componentSpecificationEn="SOIC-8", describe="")
              for c, m in (("C7950", "Texas Instruments"), ("C5423", "HGSEMI"))]
    many = _Shop()
    many.post = lambda *a, **k: Response(200, json.dumps({"data": {"componentPageInfo": {"list": clones}}}))
    row = _asked(many, designator="U1", mpn="LM358DR", value="LM358")
    assert "2 makers" in row["notes"] and row["src_lcsc"] == "", row


@lite
def test_an_lcsc_number_that_is_another_part_is_held_and_named(tmp_path):
    got = _run(tmp_path, [
        dict(Reference="R1", Value="100k", Footprint=R6, Description="SMD resistor", LCSC="C25804"),                 # 10k
        dict(Reference="R2", Value="0R", Footprint=R4, Description="Jumper 0402", LCSC="C17888"),                    # a 1206
        dict(Reference="R3", Value="22R", Footprint=R4, Description="Series resistor", LCSC="C1525"),                # a capacitor
        dict(Reference="C1", Value="10uF 16V", Footprint=F4, Description="Bulk capacitor", LCSC="C15525"),           # 6.3 V
        dict(Reference="C3", Value="100uF 6.3V", Footprint=F12, Description="Bulk capacitor", LCSC="C16133"),        # case B, no 1206
        dict(Reference="C4", Value="10uF", Footprint=F12, Description="Bulk capacitor", LCSC="C7171"),               # case A is 3216
        dict(Reference="R4", Value="10k", Footprint=R6, Description="Pull-up resistor", LCSC="C25804"),
        dict(Reference="C2", Value="100nF", Footprint=F4, Description="Decoupling capacitor", LCSC="C1525")], http=_Shop())
    _held(got["100k"], "Value 100k", "C25804", "10kΩ")
    _held(got["0R"], "0402", "C17888", "1206")
    _held(got["22R"], "Resistors", "C1525", "capacitor")
    _held(got["10uF 16V"], "16 V", "C15525", "6.3 V")
    _held(got["100uF 6.3V"], "1206", "C16133", "tantalum case 3528")
    _ready(got["10k"], got["100nF"], got["10uF"])
    assert not [n for i in got.values() for n in i["librarian"]["review"] if "not compared" in n]


@lite
def test_an_lcsc_number_nobody_answered_for_is_said_on_the_part(tmp_path):
    rows = [dict(Reference="R1", Value="100k", Footprint=R6, Description="SMD resistor", LCSC="C25804"),
            dict(Reference="R2", Value="1k", Footprint=R6, Description="SMD resistor")]
    got = _run(tmp_path, rows, http=_Shop(None))
    _ready(got["100k"], got["1k"])
    # nobody answered for any number: said once for the run, not as a thing to check on every part; the part keeps the fact
    assert not [n for i in got.values() for n in i["librarian"]["review"] if "LCSC" in n]
    assert [n for n in got["100k"]["librarian"]["notes"] if n.startswith("LCSC number C25804 not compared")], got["100k"]["librarian"]
    assert "LCSC numbers were not compared with their lines (1 part)" in (tmp_path / "lib" / "review.md").read_text(encoding="utf-8")
    got = _run(tmp_path, rows, http=_Shop())                          # the next run gets an answer: held, the note is gone
    _held(got["100k"], "C25804", "10kΩ")
    lib = got["100k"]["librarian"]
    assert not [n for n in lib["review"] + lib["notes"] if "not compared" in n], lib
    assert "were not compared" not in (tmp_path / "lib" / "review.md").read_text(encoding="utf-8")


@lite
def test_one_rating_fault_is_said_once(tmp_path):
    cap = "Capacitor_SMD:C_0603_1608Metric"
    shop = _Shop({"C1": ("CL10A106KP8NNNC", "0603", "10V 10uF X5R ±10% 0603 Multilayer Ceramic Capacitors MLCC - SMD/SMT ROHS"),
                  "C2": ("CL10A106KQ8NNNC", "0603", "6.3V 10uF X5R ±10% 0603 Multilayer Ceramic Capacitors MLCC - SMD/SMT ROHS")})
    row = dict(Value="10uF", Footprint=cap, Voltage="25V", Description="ceramic capacitor")
    got = _run(tmp_path, [dict(row, Reference="C5", MPN="CL10A106KP8NNNC", LCSC="C1")], http=shop)["CL10A106KP8NNNC"]
    _held(got, "asks for 25 V but the part number CL10A106KP8NNNC", "is 10 V")
    assert len([h for h in got["hold_reasons"] if "asks for 25 V" in h]) == 1, got["hold_reasons"]
    # a listing that says another rating than the part number's code, or that stands alone, is still said
    got = _run(tmp_path, [dict(row, Reference="C5", MPN="CL10A106KP8NNNC", LCSC="C2"), dict(row, Reference="C6", LCSC="C2", Value="10uF 25V")], http=shop)
    _held(got["CL10A106KP8NNNC"], "is 10 V", "LCSC C2", "is 6.3 V")
    assert all(i["status"] == "held" for i in got.values()) and len(got) == 2, {n: i["status"] for n, i in got.items()}


@lite
def test_the_parts_whose_lcsc_number_nobody_knew_are_named_when_others_were_answered(tmp_path):
    rows = [dict(Reference="R1", Value="10k", Footprint=R6, Description="SMD resistor", LCSC="C25804"),
            dict(Reference="R2", Value="1k", Footprint=R6, Description="SMD resistor", LCSC="C999999")]
    got = _run(tmp_path, rows, http=_Shop())
    _ready(got["10k"], got["1k"])
    assert [n for n in got["1k"]["librarian"]["review"] if n.startswith("LCSC number C999999 not compared")], got["1k"]["librarian"]
    assert not [n for n in got["10k"]["librarian"]["review"] if "LCSC" in n]


@lite
def test_a_site_that_fails_three_times_in_a_row_is_not_asked_again(tmp_path, monkeypatch):
    import requests
    from ecadlib.httpcache import CachedHTTP
    asked, answer = [], {}

    class Said:
        headers = {}

        def __init__(self, status):
            self.status_code, self.text, self.ok = status, '{"n": 1}', status == 200

    def fake(self, method, url, **k):
        asked.append(url)
        if answer.get(url, 0) == 0:
            raise requests.ReadTimeout("Read timed out.")
        return Said(answer[url])
    monkeypatch.setattr(requests.Session, "request", fake)
    http, slow, other = CachedHTTP(tmp_path, min_interval=0), "https://slow.example/api/{}", "https://other.example/{}"
    answer[slow.format(0)] = 200
    assert http.get(slow.format(0)).ok                                     # kept in the cache
    got = [http.get(slow.format(n)) for n in range(1, 6)]
    assert len(asked) == 4 and all(not r.ok and "timed out" in r.error for r in got), (asked, [r.error for r in got])
    # the same words as the last try: a note in plan.json must not change with which request came after it
    assert got[-1].error == got[2].error and [e[2] == "not asked again this run" for e in http.log[-5:]] == [False] * 3 + [True] * 2, http.log
    assert http.get(slow.format(0)).ok                                     # what the cache holds is still read
    answer.update({other.format(n): s for n, s in enumerate((503, 429, 200, 503, 403, 403, 403, 403, 200))})
    assert [http.get(other.format(n)).status for n in range(9)] == [503, 429, 200, 503, 403, 403, 403, 403, 200]
    #                 an answer starts the count again; a document's own 403 says nothing about the next document
    api = "https://api.example/api/{}"
    answer.update({api.format(n): 403 for n in range(5)})
    assert [http.get(api.format(n)).status for n in range(5)] == [403, 403, 403, 0, 0]
    assert CachedHTTP(tmp_path, min_interval=0).get(slow.format(1)).error.endswith("timed out.")       # the next run asks


def test_a_listing_of_another_part_is_told_from_a_similar_one():
    q = "Package_TO_SOT_SMD:SOT-23"
    for mpn, listed in (("2N7002", "LM358DR"), ("1N4148W-7-F", "BZT52C5V1-7-F"), ("KT-0603R", "19-217/GHC-YR1S2/3T"), ("KT-0603R", "KT-0603G"),
                        ("150060RS75000", "150060GS75000"), ("USB4105-GF-A", "TYPE-C-31-M-12"), ("1050170001", "LM358DR"), ("AMS1117-3.3", "AMS1117-5.0"),
                        ("STM32F103C8T6", "STM32F103CBT6"), ("FTSH-105-01-L-DV", "SM04B-SRSS-TB(LF)(SN)")):
        assert MD.listing_differs({"mpn": mpn}, listed) == "other", (mpn, listed)
    for mpn, listed in (("NCP1117ST33T3G", "AMS1117-3.3"), ("MMBT3904-7-F", "MMBT3904LT1G")):
        assert MD.listing_differs({"mpn": mpn}, listed) == "similar", (mpn, listed)
    for mpn, listed in (("2N7002", "T2N7002AK,LM"), ("LM358", "LM358DR"), ("TPS26600PWP", "TPS26600PWPR"), ("LTC4060EDHC", "LTC4060EDHC#TRPBF"),
                        ("B4B-PH-K-S", "B4B-PH-K-S(LF)(SN)"), ("105017-0001", "1050170001"), ("LM358DR", "LM358DT"), ("2N3904", "MMBT3904"),
                        ("USBLC6-2SC6 (ST)", "USBLC6-2SC6"), ("C2480", "SS14"), ("LED red 0603", "KT-0603R"), ("JST-XH4", "B4B-XH-A(LF)(SN)"), ("2N7002", "")):
        assert MD.listing_differs({"mpn": mpn}, listed) == "", (mpn, listed)
    # one type number, another package: not the part the land is for
    assert MD.listing_differs({"mpn": "MMBT3904-7-F", "footprint": q}, "MMBT3904WT1G", "SOT-323") == "other"
    assert MD.listing_differs({"mpn": "MMBT3904-7-F", "footprint": q}, "MMBT3904LT1G", "SOT-23") == "similar"
    # a Value alone is often a loose name
    assert MD.listing_differs({"value": "2N7002"}, "LM358DR") == "other" and MD.listing_differs({"value": "X322512MSB4SI"}, "YSX321SL") == "similar"
    assert MD.listing_differs({"value": "JTD6206-3.3V"}, "XC6206P332MR-G") == "similar" and not MD.listing_differs({"value": "USB_C_Receptacle"}, "TYPE-C-31-M-12")


@lite
def test_an_lcsc_number_of_another_part_holds_any_kind_of_line(tmp_path):
    q, d = "Package_TO_SOT_SMD:SOT-23", "Diode_SMD:D_SOD-123"
    shop = _Shop({"C7950": ("LM358DR", "SOIC-8", ""), "C8545": ("2N7002", "SOT-23", "60V 115mA N-Channel MOSFET SOT-23"),
                  "C81598": ("1N4148W-7-F", "SOD-123", "Switching Diodes SOD-123"), "C173442": ("BZT52C5V1-7-F", "SOD-123", "5.1V Zener Diodes SOD-123"),
                  "C1525": JLC["C1525"], "C25804": JLC["C25804"]})
    got = _run(tmp_path, [
        {"Reference": r, "Value": v, "Footprint": f, "MPN": m, "LCSC": c, "Description": "part"} for r, v, f, m, c in (
            ("Q1", "2N7002", q, "2N7002-7-F", "C7950"), ("Q2", "2N7002", q, "2N7002", "C8545"), ("D1", "1N4148W", d, "1N4148W-7-F", "C173442"),
            ("D2", "1N4148", d, "1N4148W", "C81598"), ("R1", "10k", R6, "RC0603FR-0710KL", "C25804"))], http=shop)
    _held(got["2N7002-7-F"], "LCSC C7950 is LM358DR, not 2N7002-7-F: fix the BOM's LCSC number")
    _held(got["1N4148W-7-F"], "LCSC C173442 is BZT52C5V1-7-F, not 1N4148W-7-F")
    for n in ("2N7002", "1N4148W", "RC0603FR-0710KL"):
        assert not [h for h in (got[n].get("hold_reasons") or []) + got[n]["librarian"]["review"] if "LCSC" in h], got[n]
    _ready(got["RC0603FR-0710KL"])                                           # another maker's 10k is normal there


# ------------------------------------------- stress test 2026-12-22, S1: the listing of another part is not this part's

@lite
def test_the_text_of_another_parts_lcsc_number_gives_no_value_and_the_number_is_named(tmp_path):
    shop = _Shop({"C1": ("RC0402FR-074K7L", "0402", "4.7k ohm 62.5mW 1% 0402 Thick Film Resistor"), "C2": ("ABC-0402-10K", "0402", ""),
                  "C3": ("RC0402FR-0710KL", "0402", "10k ohm 62.5mW 1% 0402 Thick Film Resistor"),
                  "C4": ("CR0402-FX-1002GLF", "0402", "10k ohm 62.5mW 1% 0402 Thick Film Resistor")})
    line = {"Reference": "R1", "MPN": "CR0402-FX-1002GLF", "LCSC": "C1", "Value": ""}               # Bourns 10k: no code read
    one = lambda name, **more: next(iter(_run(tmp_path / name, [dict(line, **more)], http=shop).values()))
    for d in ("slipped", "own", "unknown", "equal"):
        (tmp_path / d).mkdir()
    got = one("slipped")                                               # was released with the Value 4.7k
    _held(got, "LCSC C1 is RC0402FR-074K7L, not CR0402-FX-1002GLF: fix the BOM's LCSC number", "Value is empty")
    assert "4.7k" not in json.dumps(got["parameters"]), got["parameters"]
    got = one("own", LCSC="C4")                                                 # its own number: the listing gives the value
    _ready(got)
    assert {p["name"]: p["value"] for p in got["parameters"]}["Value"] == "10k", got["parameters"]
    got = one("unknown", LCSC="C2", Value="10k")                                # nothing to compare: said, not held
    _ready(got)
    assert "LCSC C2 is ABC-0402-10K, not CR0402-FX-1002GLF: fix the BOM's LCSC number" in got["librarian"]["review"], got["librarian"]
    got = one("equal", LCSC="C3", Value="10k")                                  # another maker's 10k is normal there
    _ready(got)
    assert not [r for r in got["librarian"]["review"] if "LCSC" in r], got["librarian"]


def test_another_makers_equal_code_keeps_its_text_and_a_plugins_other_part_does_not():
    from types import SimpleNamespace
    from ecadlib import bom_triage as T
    r = lambda mpn, package="": SimpleNamespace(mpn=mpn, package=package, extra={})
    for own, listed, other in (("RC0603FR-0710KL", "0603WAF1002T5E", False), ("RC0603FR-0710KL", "0603WAF1001T5E", True),
                               ("LM358", "LM358DR", False), ("SRR1260-220M", "SRN1260-100M", True), ("22-23-2021", "0022232021", False),
                               ("742792651", "LQH32CN1R0M33L", True), ("", "LM358DR", False), ("C25804", "0603WAF1002T5E", False)):
        assert bool(T.listed_for({"mpn": own}, r(listed))) == other, (own, listed)
    assert T.listed_for({"mpn": "", "value": "SI2302"}, r("SI2305CDS-T1-GE3")) and not T.listed_for({"value": "10k"}, r("SI2305CDS-T1-GE3"))


def test_a_decimal_comma_in_a_part_number_is_no_other_part():
    from ecadlib.kicad_index import norm_mpn, same_mpn
    assert same_mpn("SMAJ5,0A", "SMAJ5.0A") and same_mpn("1,5KE6,8A", "1.5KE6.8A") and not same_mpn("SMAJ5,0A", "SMAJ50A")
    for code in ("BAV99,215", "PCA9306DP1,125", "TJA1051TK/3,118"):                       # Nexperia's and NXP's packing codes
        assert "." not in norm_mpn(code) and same_mpn(code, code.replace(",", "")), code


def test_a_decimal_comma_or_a_ligature_does_not_stop_the_kicad_search():
    """'BZV55C-5,6V' and 'MKDS-1,5-2-5.08' of real lists: norm_mpn keeps the comma, and the search counted without it (IndexError)."""
    from ecadlib import librarian as L
    k = L.KiCadLibrary.__new__(L.KiCadLibrary)
    k.symbols, k.footprints, k.error = {"SMAJ5.0A": ["Diode"], "BZV55C5V6": ["Diode"], "LM358": ["Amplifier_Operational"]}, {}, None
    k._build_norm()
    assert k.find_symbol("SMAJ5,0A")[0] == "Diode:SMAJ5.0A"
    assert k.find_symbol("SMAJ5,0A-TR")[0] == k.find_symbol("SMAJ5.0A-TR")[0] == "Diode:SMAJ5.0A"
    for text in ("BZV55C-5,6V", "MKDS-1,5-2-5.08", "Pin 1,2,38,39", "RES-0402-4.7kohm,0402,5%", "LM358\ufb01DR", "BC847\u00df,215"):
        k.find_symbol(text)                                               # (no crash)
    assert L.rest_after_name("SMAJ5,0A-13-F", "SMAJ5.0A") == L.rest_after_name("SMAJ5.0A-13-F", "SMAJ5.0A") and L.rest_after_name("SMAJ5,0AB", "SMAJ5.0A") == "B"
