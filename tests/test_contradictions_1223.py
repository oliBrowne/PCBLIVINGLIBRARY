"""A parts list line that contradicts itself is never released (Oliver 2026-12-23: "0 should be wrong"). An independent stress test planted
488 lines whose part number is right and one other cell names something else; 177 came out ready. Four causes: the schematic symbol named another
part, a remark did ('use BSS84'), French and German titles were not read, and 'Zener', 'TVS' or 'NPN' stood beside a part of another kind.
Plain functions, no pytest needed: python3 -m tests.run_all test_contradictions_1223"""
from ecadlib import bom_triage as BT
from tests.fixtures_lite import lite


def _lines(tmp_path, *rows, name="bom.csv"):
    (tmp_path / name).write_text("\n".join(rows) + "\n", encoding="utf-8")
    return BT.read_bom(tmp_path / name)[0]


# ------------------------------------------------------------------ titles in other languages
@lite
def test_a_french_designation_beside_the_values_is_the_description(tmp_path):
    """It was read into no field, and 'Remarque' stood in for the description."""
    line, two = _lines(tmp_path, "Repère;Quantité;Valeur;Boîtier;Désignation;Référence fabricant;Remarque",
                       "Q1;1;2N7002;SOT-23;MOSFET canal N 60V;2N7002;voir plan", "R1,R2;2;10k;0603;Résistance 10k 1%;RC0603FR-0710KL;")
    assert (line["value"], line["description"], line["mpn"]) == ("2N7002", "MOSFET canal N 60V", "2N7002")
    assert BT.other_cells(line) == {"Remarque": "voir plan"} and two["description"] == "Résistance 10k 1%"
    line = _lines(tmp_path, "Ref;Value;Designation;Package", "U1;NE555D;timer 555;SOIC-8", "C1;100nF;condensateur céramique;0603")[0]
    assert line["description"] == "timer 555" and line["value"] == "NE555D"


@lite
def test_kicads_own_designation_stays_the_value_and_a_column_of_references_is_none(tmp_path):
    line = _lines(tmp_path, '"Id";"Designator";"Footprint";"Quantity";"Designation";"Supplier and ref";', '1;"C1,C2";"C_0603_1608Metric";2;"100nF";;;',
                  '2;"U1";"SOIC-8_3.9x4.9mm_P1.27mm";1;"NE555D";;;')[0]
    assert line["value"] == "100nF" and not line.get("description")
    line = _lines(tmp_path, "Part;Value;Description;Designation", "X;10k;resistor 1%;R1", "Y;100nF;ceramic;C1", "Z;22k;resistor;R2")[0]
    assert line["description"] == "resistor 1%"
    lines = _lines(tmp_path, "Reference;Value;Designation", "R1;10k;R1", "C1;100nF;C1", "R2;22k;R2")
    assert not any(x.get("description") for x in lines)


@lite
def test_a_german_bauteil_column_of_references_is_the_designator(tmp_path):
    lines = _lines(tmp_path, "Bauteil;Menge;Wert;Gehäuse;Beschreibung;Bemerkung", "U1;1;AMS1117-3.3;SOT-223;LDO 1.8V;", "R1, R2;2;10k;0603;Widerstand;", "C1;1;100nF;0603;Kondensator;")
    assert [x["designator"] for x in lines] == ["U1", "R1, R2", "C1"]
    for head, cells in (("Composant", ("U1", "R1", "C1")), ("Componente", ("U1", "R1", "C1")), ("Bauelement", ("U1", "R1", "C1"))):
        lines = _lines(tmp_path, f"{head};Qty;Value;Package", *(f"{c};1;{v};{p}" for c, v, p in zip(cells, ("NE555D", "10k", "100nF"), ("SOIC-8", "0603", "0603"))))
        assert [x["designator"] for x in lines] == list(cells), head
    lines = _lines(tmp_path, "Bauteil;Menge;Wert;Gehäuse", "Spannungsregler;1;AMS1117-3.3;SOT-223", "Widerstand;2;10k;0603")          # (the part's name)
    assert not any(x.get("designator") for x in lines)
