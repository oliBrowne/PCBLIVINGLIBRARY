"""Audit 2026-12-21, group "line match": the part number against everything else its BOM line says. A line that
contradicts itself is held with both sides named; a line that agrees, or a better part than it asks for, is not.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_line_match"""
import csv
import io
import json

from ecadlib import librarian as L, mpn_decode as MD
from tests.fixtures_lite import lite

F4, F6, F8, F12 = ("Capacitor_SMD:C_0402_1005Metric", "Capacitor_SMD:C_0603_1608Metric", "Capacitor_SMD:C_0805_2012Metric",
                   "Capacitor_SMD:C_1206_3216Metric")
R4, R6 = "Resistor_SMD:R_0402_1005Metric", "Resistor_SMD:R_0603_1608Metric"


def _run(tmp_path, rows):
    """BOM rows (dicts) through the whole librarian, offline, with the standard table only -> {part number: plan item}
    (a line with no part number by its Value)."""
    cols, text = list(dict.fromkeys(k for r in rows for k in r)), io.StringIO()
    w = csv.DictWriter(text, cols)
    w.writeheader()
    w.writerows(rows)
    (tmp_path / "bom.csv").write_text(text.getvalue(), encoding="utf-8")
    L.run(tmp_path / "bom.csv", out=tmp_path / "lib", sources=["standard"], offline=True, cache=tmp_path / "cache",
          log=lambda *a, **k: None)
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
