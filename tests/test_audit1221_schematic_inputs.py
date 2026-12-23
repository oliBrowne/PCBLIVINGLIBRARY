"""Audit of 2026-12-21, BOM-13: a KiCad schematic, a KiCad netlist and an Altium schematic get the line checks a CSV
gets. The same parts are written as each of the inputs; what is held as a CSV is held as each of them, and the ordinary
part beside it is still released. Also SEC-23 (a REPEAT count that fills the memory) and SEC-7 (a network path inside a
project file).
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_schematic_inputs"""
import contextlib, csv, io, json, re
from pathlib import Path
from xml.sax.saxutils import quoteattr, escape

from ecadlib import altium_project as AP, bom_inputs as BI, bom_triage as BT, librarian as L
from tests.fixtures_lite import lite
from tests.test_altium_project import comp, write_schdoc

R06, R12 = "Resistor_SMD:R_0603_1608Metric", "Resistor_SMD:R_1206_3216Metric"
C06, C12 = "Capacitor_SMD:C_0603_1608Metric", "Capacitor_SMD:C_1206_3216Metric"
TANTALUM = "T491A106K010AT"               # KEMET, 10 uF 10 V: never the ceramic chip its value and land would give


# ---------------------------------------------------------------- one list of parts as every input
def part(ref, value, land, fields=None, symbol=None, dnp=False):
    return {"ref": ref, "value": value, "land": land, "fields": dict(fields or {}), "dnp": dnp,
            "symbol": symbol or {"R": "Device:R", "C": "Device:C"}.get(ref[0], "Device:R")}


def as_csv(d, parts):
    names = list(dict.fromkeys(n for p in parts for n in p["fields"]))
    p = d / "bom.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        mark = any(x["dnp"] for x in parts)
        w.writerow(["Reference", "Value", "Footprint", "LibPart"] + ["Do not populate"] * mark + names)
        for x in parts:
            w.writerow([x["ref"], x["value"], x["land"], x["symbol"]] + ["x" * x["dnp"]] * mark + [x["fields"].get(n, "") for n in names])
    return p


def as_kicad_sch(d, parts):
    q = lambda s: json.dumps(str(s), ensure_ascii=False)
    out = []
    for i, x in enumerate(parts):
        props = {"Reference": x["ref"], "Value": x["value"], "Footprint": x["land"], "Datasheet": "~", **x["fields"]}
        out.append(f'(symbol (lib_id {q(x["symbol"])}) (at 10 10 0) (unit 1) (in_bom yes) (on_board yes) (dnp {"yes" if x["dnp"] else "no"}) (uuid "0000000{i}")'
                   + "".join(f"(property {q(k)} {q(v)} (at 0 0 0))" for k, v in props.items()) + ")")
    p = d / "board.kicad_sch"
    p.write_text('(kicad_sch (version 20230121) (generator eeschema) (uuid "root") (paper "A4") (lib_symbols) '
                 + " ".join(out) + ")", encoding="utf-8")
    return p


def as_xml(d, parts):
    out = []
    for x in parts:
        lib, _, name = x["symbol"].partition(":")
        fields = "".join(f"<field name={quoteattr(k)}>{escape(v)}</field>" for k, v in x["fields"].items())
        out.append(f'<comp ref="{x["ref"]}"><value>{escape(x["value"])}</value><footprint>{x["land"]}</footprint>'
                   f'<fields>{fields}</fields><libsource lib="{lib}" part="{name}" description=""/>'
                   + '<property name="dnp"/>' * x["dnp"] + "</comp>")
    p = d / "netlist.xml"
    p.write_text('<?xml version="1.0" encoding="UTF-8"?><export version="E"><components>' + "".join(out)
                 + "</components></export>", encoding="utf-8")
    return p


def as_net(d, parts):
    q = lambda s: json.dumps(str(s), ensure_ascii=False)
    out = []
    for x in parts:
        lib, _, name = x["symbol"].partition(":")
        fields = " ".join(f"(field (name {q(k)}) {q(v)})" for k, v in x["fields"].items())
        out.append(f'(comp (ref {q(x["ref"])}) (value {q(x["value"])}) (footprint {q(x["land"])}) (fields {fields}) '
                   f"(libsource (lib {q(lib)}) (part {q(name)}) (description \"\"))" + '(property (name "dnp"))' * x["dnp"] + ")")
    p = d / "board.net"
    p.write_text('(export (version "E") (components ' + " ".join(out) + "))", encoding="utf-8")
    return p


ALTIUM_SYMBOL = {"Device:R": "Res1", "Device:C": "Cap"}


def as_schdoc(d, parts, name="board.SchDoc"):
    return write_schdoc(d / name, [
        comp(x["ref"], ALTIUM_SYMBOL.get(x["symbol"], x["symbol"].split(":")[-1]), f"UID{i:05d}",
             list(x["fields"].items()) + [("DNP", "yes")] * x["dnp"], [x["land"].split(":")[-1]], lib="Miscellaneous Devices.IntLib", comment=x["value"]) for i, x in enumerate(parts)])


SCHEMATICS = (as_kicad_sch, as_xml, as_net, as_schdoc)
EVERY = (as_csv,) + SCHEMATICS


def _read(path, **k):
    with contextlib.redirect_stderr(io.StringIO()):
        return BT.read_bom(path, **k)[0]


def _plan(path):
    """[(status, name, why)] of the offline librarian on a BOM input."""
    out = path.parent / f"lib_{path.name}"
    with contextlib.redirect_stderr(io.StringIO()):
        L.run(path, out=out, sources=["standard"], offline=True, cache=path.parent / "cache", log=lambda *a, **k: None)
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    return [(i["status"], i.get("name", ""), " | ".join(str(x) for x in (i.get("release_check") or {}).get("failures") or []))
            for i in plan]


def _held(tmp_path, parts, says, inputs=EVERY):
    for write in inputs:
        plan = _plan(write(tmp_path, parts))
        assert plan and all(s == "held" for s, _, _ in plan) and any(says in why for _, _, why in plan), \
            (write.__name__, says, plan)


def _ready(tmp_path, parts, names, inputs=EVERY):
    for write in inputs:
        plan = _plan(write(tmp_path, parts))
        assert [(s, n) for s, n, _ in plan] == [("ready", n) for n in names], (write.__name__, plan)


# ---------------------------------------------------------------- BOM-13: the fields no reader knows

@lite
def test_a_part_number_in_a_field_no_reader_knows_holds(tmp_path):
    _held(tmp_path, [part("C1", "10uF", C12, {"House Ref": TANTALUM})], "reads like a part number")
    _held(tmp_path, [part("R1", "10k", R12, {"PartNo.": "YC164-JR-0710KL"})], "", SCHEMATICS)   # read as the number, or
    _ready(tmp_path, [part("C1", "10uF", C12, {"House Ref": ""})], ["CAP-1206-10uF"])           # held for the field


@lite
def test_a_field_that_names_another_kind_of_part_holds(tmp_path):
    _held(tmp_path, [part("C1", "10uF", C12, {"Dielectric": "Tantalum"})], "Tantalum")
    _held(tmp_path, [part("R1", "10k", R06, {"Technology": "NTC thermistor"})], "NTC")
    _ready(tmp_path, [part("C1", "10uF", C12, {"Dielectric": "X7R"})], ["CAP-1206-10uF"])
    _ready(tmp_path, [part("R1", "10k", R06, {"Technology": "Thick Film"})], ["RES-0603-10k"])


@lite
def test_a_note_that_says_the_part_is_a_thermistor_holds(tmp_path):
    lines = lambda texts, name="Note": [part(f"R{i}", f"{i}k", R06, {"Description": "Resistor, chip", name: t})
                                        for i, t in enumerate(texts, 1)]
    # (the notes are real ones where there was one: the part itself ...)
    its = ["NTC", "NTC, 10k at 25C", "NTC thermistor", "thermistor", "varistor", "trimmer", "10k NTC (temperature sense)", "Radial MOV",
           "SMD thermistor", "Mains varistor (valve outputs)", "Contrast trimmer", "Thermistor near U3", "10k @ 25C NTC", "NTC or 10k fixed",
           "Trimpot 10k", "TRIMMER 10K OHM 0.125W SMD", "THERMISTOR NTC 10KOHM 3380K 0603", "10k pot", "NTC resistor for the heatsink"]
    # (... and a plain resistor beside one)
    beside = ["NTC divider resistor", "near the varistor", "NTC pullups", "NTC ADC isolation", "Brew NTC parallel resistor (10kΩ NTC via JP1)",
              "1% thermistor pull-up 0603 Basic", "NTC on the cell, or 10k fixed if the cell has none", "Pull-up NTC", "gate PTC, SPI SCK",
              "TS divider top: **no thermistor**, TS held at 59.5 %", "Adjust to set LED brightness", "in series with the trimmer",
              "Brew NTC pull-up (50k NTC optimized for 93C)", "trimmer range", "instead of an NTC", "pot divider", "NTC_SENSE"]
    for write in (as_csv, as_kicad_sch, as_schdoc):
        for name in ("Note", "Function"):
            plan = _plan(write(tmp_path, lines(its, name)))
            assert [s for s, _, why in plan if "not a plain two-pad chip resistor" in why] == ["held"] * len(its), (
                write.__name__, name, [(n, why) for s, n, why in plan if s != "held"])
            plan = _plan(write(tmp_path, lines(beside, name)))
            assert [s for s, _, _ in plan] == ["ready"] * len(beside), (write.__name__, name, [x for x in plan if x[0] != "ready"])
    _ready(tmp_path, lines(["NTC"], "Net") , ["RES-0603-1k"], (as_schdoc,))           # where it is, not what it is


@lite
def test_a_long_note_is_read_in_no_time(tmp_path):
    import time
    from ecadlib import stdparts as SP
    t = time.process_time()                     # (two blanks before each number: each number doubled the time, 20 took 1 s)
    for text in ("NTC" + "  1" * 23 + " x", "NTC" + " " * 900 + "x", "NTC" + " @@ @1" * 160 + " x", "NTC 1" + "." * 900 + "x",
                 "NTC pull-up; " * 300, "ab " * 1300 + "NTC"):
        SP.note_part(text)
    assert time.process_time() - t < 3
    assert SP.note_part("NTC  10k  @  25C") == "NTC"


@lite
def test_two_ratings_under_one_value_are_two_parts(tmp_path):
    for a, b, x, y in [("C1", "C2", {"Voltage": "16V"}, {"Voltage": "50V"}), ("C1", "C2", {"Rating": "16V"}, {"Rating": "50V"})]:
        _held(tmp_path, [part(a, "100nF", C06, x), part(b, "100nF", C06, y)], "described differently in other columns")
    _held(tmp_path, [part("R1", "10k", R06, {"Tolerance": "0.1%"}), part("R2", "10k", R06, {"Tolerance": "5%"})],
          "described differently in other columns")
    _ready(tmp_path, [part("C1", "100nF", C06, {"Voltage": "50V"}), part("C2", "100nF", C06, {"Voltage": "50V"})],
           ["CAP-0603-100nF"])


@lite
def test_a_part_number_field_that_holds_no_part_number_stays_held(tmp_path):
    # a distributor's order number, two numbers in one field: neither was released from a schematic before
    for text, says in (("311-10.0KHRCT-ND", "the part number field holds"), ("RC0603FR-0710KL, RC0603FR-07100RL", "RC0603FR-07100RL")):
        _held(tmp_path, [part("R1", "10k", R06, {"MPN": text})], says, SCHEMATICS)
    _held(tmp_path, [part("C1", "1uF", C12, {"MPN": "10uF"})], "one of the two is wrong")
    for text in ("", "N/A", "TBD", "-"):                                  # no part number yet: the plain chip, as before
        _ready(tmp_path, [part("R1", "10k", R06, {"MPN": text})], ["RES-0603-10k"])


@lite
def test_a_part_that_is_not_fitted_is_held_for_its_part_number_field_too(tmp_path, monkeypatch):
    two = "GRM31CR61A106KA01L, T491A106K010AT"                           # a ceramic and a tantalum in one field
    for text, says in ((two, "T491A106K010AT"), ("399-3685-1-ND", "the part number field holds")):
        _held(tmp_path, [part("C1", "10uF", C12, {"MPN": text}, dnp=True)], says, SCHEMATICS)
    for n, text in enumerate(("", "N/A", "DNP", "(DNP)", "NF", "not fitted", *["RC0603FR-0710KL" + s for s in ("", " (DNP)", " DNP")])):
        (d := tmp_path / f"b{n}").mkdir()                                 # its own library: a changed line asks a person
        _ready(d, [part("R1", "10k", R06, {"MPN": text}, dnp=True)], ["RES-0603-10k"], SCHEMATICS)
        for plan in d.rglob("plan.json"):                                 # (the mark itself was written there: 'NF')
            [i] = json.loads(plan.read_text(encoding="utf-8"))
            number = {x["name"]: x["value"] for x in i["parameters"]}.get("Manufacturer Part Number", "")
            assert number == text.split(" ")[0] * text.startswith("RC"), (text, number)
    as_schdoc(tmp_path, [part("C1", "10uF", C12, {"MPN": two}), part("R1", "10k", R06)], "main.SchDoc")
    p = _project(tmp_path, "main.SchDoc", extra="\n[ProjectVariant1]\nDescription=Lite\nVariationCount=2\n"
                 "Variation1=Designator=C1|UniqueId=\\UID00000|Kind=1\nVariation2=Designator=R1|UniqueId=\\UID00001|Kind=1\n")
    monkeypatch.setenv("ECADLIB_VARIANT", "Lite")                         # Altium's own way to say it
    assert [(ln["designator"], ln["dnp"], "T491A106K010AT" in ln.get("bom_hold", "")) for ln in _read(p)] == [
        ("C1", True, True), ("R1", True, False)]


@lite
def test_ordinary_fields_hold_nothing_and_split_nothing_needlessly(tmp_path):
    fields = {"Tolerance": "1%", "Power": "1/10W", "Temp Coef": "100ppm/C", "Supplier": "Digi-Key", "Note": "pull-up",
              "Sheetname": "power_supply_5V0", "Sim.Device": "R", "ki_keywords": "R res resistor"}
    for write in SCHEMATICS:
        p = write(tmp_path, [part("R1", "10k", R06, fields), part("R2", "10k", R06, fields)])
        lines = _read(p)
        assert len(lines) == 1 and lines[0]["designator"] == "R1, R2" and lines[0]["qty"] == "2", (write.__name__, lines)
        assert not lines[0].get("bom_hold") and "cells" not in lines[0], (write.__name__, lines)
        assert "Tolerance: 1%" in lines[0]["other_cells"], (write.__name__, lines)
        if write is not as_schdoc:                                        # KiCad's own bookkeeping says nothing
            assert "Sim.Device" not in lines[0]["other_cells"] and "ki_" not in lines[0]["other_cells"], lines
    _ready(tmp_path, [part("R1", "10k", R06, {k: v for k, v in fields.items() if k[0] not in "Sk"})], ["RES-0603-10k"], SCHEMATICS)


@lite
def test_a_supply_name_in_a_note_is_no_part_number(tmp_path):
    for rail in ("VDD3P3", "VDD3P3_RTC", "VDD_1V8", "VCC3V3", "VCC3V3A", "VDDIO3P3", "AVDD1V8", "vin5v0", "VREF_3V0"):
        _ready(tmp_path, [part("C1", "100nF", C06, {"Info": f"bypass {rail} pin 4"}), part("R1", "10k", R06, {"Info": rail})],
               ["CAP-0603-100nF", "RES-0603-10k"], (as_csv, as_schdoc))
    _ready(tmp_path, [part("C1", "100nF", C06, {"Info": "bypass VDD3P3 pin 4"})], ["CAP-0603-100nF"])
    for number in ("VCC1-B3B-20M480", "VBUS05A1-SD0", "VREF3025", "V12P10-M3", "VSS10P4", "VDRM3V3AB", "AVE106M16"):
        for text in (number, f"{number} here"):                                                       # parts, or like one
            _held(tmp_path, [part("C1", "100nF", C06, {"Info": text})], "reads like a part number", (as_csv, as_schdoc))


@lite
def test_a_very_long_field_holds_and_is_not_searched(tmp_path):
    for write in SCHEMATICS:
        lines = _read(write(tmp_path, [part("R1", "10k", R06, {"House Ref": "0603" * 10000})]))
        assert "characters long" in lines[0]["bom_hold"], (write.__name__, str(lines)[:300])
        lines = _read(write(tmp_path, [part("R1", "10k", R06, {"House Ref": "word " * 400})]))
        assert "longer than" in lines[0]["bom_hold"], (write.__name__, str(lines)[:300])


@lite
def test_no_schematic_part_is_taken_for_a_totals_row(tmp_path):
    for write in SCHEMATICS:                    # a symbol called SUM1 with no value is a part, not a sheet's footer
        lines = _read(write(tmp_path, [part("SUM1", "", ""), part("R1", "10k", R06)]))
        assert [ln["designator"] for ln in lines] == ["R1", "SUM1"], (write.__name__, lines)


@lite
def test_the_lcsc_number_of_a_supplier_pair_is_read_as_in_a_csv(tmp_path):
    for write in EVERY:
        lines = _read(write(tmp_path, [part("R1", "10k", R06, {"Supplier 1": "LCSC", "Supplier Part Number 1": "C25804"})]))
        assert lines[0].get("lcsc") == "C25804" and not lines[0].get("bom_hold"), (write.__name__, lines)
        lines = _read(write(tmp_path, [part("R1", "10k", R06, {"Supplier 1": "Digi-Key", "Supplier Part Number 1": "311-10.0KHRCT-ND"})]))
        assert not lines[0].get("lcsc") and not lines[0].get("mpn") and not lines[0].get("bom_hold"), (write.__name__, lines)


# ---------------------------------------------------------------- BOM-13: the symbol's own name

@lite
def test_a_symbol_that_is_no_plain_resistor_or_capacitor_holds(tmp_path):
    for sym in ("Thermistor_NTC", "Thermistor_PTC", "Varistor", "R_Variable", "R_Photo", "R_Potentiometer"):
        _held(tmp_path, [part("R1", "10k", R06, symbol="Device:" + sym)], "")
    for sym in ("C_Polarized", "C_Polarized_US", "C_Trim", "C_Variable"):
        _held(tmp_path, [part("C1", "10uF", C12, symbol="Device:" + sym)], "")


@lite
def test_plain_symbols_are_released_and_drawn_two_ways_are_one_part(tmp_path):
    for sym in ("R", "R_Small", "R_US", "R_Small_US"):
        _ready(tmp_path, [part("R1", "10k", R06, symbol="Device:" + sym)], ["RES-0603-10k"], SCHEMATICS)
    _ready(tmp_path, [part("C1", "100nF", C06), part("C2", "100nF", C06, symbol="Device:C_Small")], ["CAP-0603-100nF"],
           (as_kicad_sch, as_xml, as_net))


@lite
def test_a_symbol_name_is_never_a_part_number(tmp_path):
    for write in (as_kicad_sch, as_xml, as_net):
        ln = _read(write(tmp_path, [part("U1", "Opamp", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
                                         symbol="Amplifier_Operational:LM358")]))[0]
        assert ln["libref"] == "Amplifier_Operational:LM358" and BT.part_numbers(ln) == [], (write.__name__, ln)


# ---------------------------------------------------------------- Altium: parameter names, values, the project CSV

NAMES = ["Manufacturer Part Number", "MPN", "Part Number", "Mfr PN", "Mfr P/N", "Mfr Part #", "Mfr. Part #", "Mfg PN",
         "Mfg Part Number", "MFG P/N", "MFR_PN", "Manufacturer PN", "Manufacturer P/N", "Manufacturer_Part_Number",
         "Manufacturer Part No", "Manufacturer Part No.", "Manufacturer Part", "Manufacturer Number", "Manufacturer No",
         "ManufacturerPN", "Maker Part Number", "Part No", "Part No.", "PartNo", "PARTNO", "P/N", "PN", "Part #", "Mfr No",
         "Vendor Part Number", "MfgNo", "Order Code", "Order Number", "Ordering Code", "Herstellernummer", "Bestellnummer",
         "Component Part Number", "Component P/N", "Device", "Type", "Model"]


@lite
def test_a_part_number_under_any_usual_name_is_read_or_holds(tmp_path):
    for n in NAMES:
        for write in SCHEMATICS:
            ln = _read(write(tmp_path, [part("C1", "10uF", C12, {n: TANTALUM})]))[0]
            assert ln.get("mpn") == TANTALUM or ln.get("bom_hold") or TANTALUM in ln.get("other_cells", ""), (n, write.__name__, ln)
        ln = _read(as_schdoc(tmp_path, [part("C1", "10uF", C12, {n: TANTALUM})]))[0]
        was = _read(as_csv(tmp_path, [part("C1", "10uF", C12, {n: TANTALUM})]))[0]
        assert (ln.get("mpn") == TANTALUM) == (was.get("mpn") == TANTALUM), (n, ln, was)     # as a CSV's header is


@lite
def test_altium_reads_the_names_a_csv_header_is_read_by(tmp_path):
    ln = _read(as_schdoc(tmp_path, [part("C1", "10uF", C12, {"Mfr PN": TANTALUM, "Mfg": "KEMET", "JLCPCB Part #": "C7171"})]))[0]
    assert (ln["mpn"], ln["manufacturer"], ln["lcsc"]) == (TANTALUM, "KEMET", "C7171"), ln
    # the built-in names first, a supplier's number never, and a text that is no part number is left where it stands
    ln = _read(as_schdoc(tmp_path, [part("C1", "10uF", C12, {"Mfr PN": "GRM31CR61A106KA01L", "Manufacturer Part Number": TANTALUM})]))[0]
    assert ln["mpn"] == TANTALUM and "GRM31CR61A106KA01L" in ln["other_cells"], ln
    ln = _read(as_schdoc(tmp_path, [part("R1", "10k", R06, {"Part": "10k 0603"})]))[0]
    assert not ln.get("mpn") and not ln.get("bom_hold") and "Part: 10k 0603" in ln["other_cells"], ln
    ln = _read(as_schdoc(tmp_path, [part("R1", "10k", R06, {"Mfr PN": "CMP-1035-02800-1"})]))[0]      # a vault item id
    assert not ln.get("mpn"), ln


@lite
def test_altium_takes_the_bom_columns_of_the_rules(tmp_path):
    p = as_schdoc(tmp_path, [part("C1", "10uF", C12, {"House Ref": TANTALUM, "Rated": "22uF"})])
    assert "'Rated' says '22uF'" in _read(p, columns={"mpn": "House Ref"})[0]["bom_hold"]      # two values on one part
    assert _read(p, columns={"value": "Rated"})[0]["value"] == "22uF"
    p = as_schdoc(tmp_path, [part("C1", "10uF", C12, {"House Ref": TANTALUM, "Rated": "10V"})])
    assert "reads like a part number" in _read(p)[0]["bom_hold"]
    ln = _read(p, columns={"mpn": "House Ref"})[0]                       # what the hold tells the person to do
    assert ln["mpn"] == TANTALUM and not ln.get("bom_hold"), ln
    (tmp_path / "ecadlib.toml").write_text('[bom.columns]\nmpn = "House Ref"\n', encoding="utf-8")
    assert _read(p)[0]["mpn"] == TANTALUM


@lite
def test_altium_two_values_under_one_part_number_hold(tmp_path):
    pn = {"Manufacturer Part Number": "RC0603FR-0710KL", "Manufacturer": "Yageo"}
    _held(tmp_path, [part("R1", "10k", R06, pn), part("R2", "4.7k", R06, pn)], "Value")
    lines = _read(as_schdoc(tmp_path, [part("R1", "10k", R06, pn), part("R2", "4.7k", R06, pn), part("R3", "10k", R06, pn)]))
    assert [(ln["designator"], ln["qty"], ln["value"]) for ln in lines] == [("R1, R3", "2", "10k"), ("R2", "1", "4.7k")], lines
    # one value, written two ways or on one of the two only: one part
    pn = {"Manufacturer Part Number": "GRM188R71H104KA93D", "Manufacturer": "Murata"}
    for a, b in (("100nF", "100nF"), ("100nF", "0.1uF")):
        plan = _plan(as_schdoc(tmp_path, [part("C1", a, C06, pn), part("C2", b, C06, pn)]))
        assert len(plan) == 1 and "but differ" not in plan[0][2], (a, b, plan)


@lite
def test_two_values_on_one_designator_are_said_once(tmp_path):
    p = tmp_path / "bom.csv"
    for second, says in (("22k,R_0603_1608Metric", "BOM line R1: designator R1 is on another line too, with the Value '22k'"),
                         ("10k,R_0805_2012Metric", "designator R1 is on the BOM lines of two parts")):    # (one value: a note)
        p.write_text(f"Designator,Value,Footprint\nR1,10k,R_0603_1608Metric\nR1,{second}\n", encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            L.run(p, out=tmp_path / "lib", sources=["standard"], offline=True, cache=tmp_path / "cache", log=lambda *a, **k: None)
        plan = json.loads((tmp_path / "lib" / "plan.json").read_text(encoding="utf-8"))
        ours = next(i for i in plan if i["name"] == "RES-0603-10k")
        said = [x for x in ours["librarian"]["review"] + ours["release_check"]["failures"] if "designator" in x]
        assert len(set(x.removeprefix("verify: ") for x in said)) == 1 and says in said[0], said
        told = {x for x in err.getvalue().splitlines() if "designator R1" in x}
        assert len(told) == 2 and any(says in x for x in told), told                                  # one for each part


@lite
def test_altium_two_lcsc_numbers_under_one_part_number_hold(tmp_path):
    pn = {"Manufacturer Part Number": "RC0603FR-0710KL", "Manufacturer": "Yageo"}
    parts = [part("R1", "10k", R06, {**pn, "LCSC": "C98220"}), part("R2", "10k", R06, {**pn, "LCSC": "C25804"})]
    _held(tmp_path, parts, "Supplier Part Number 1")
    parts[1]["fields"].pop("LCSC")                                        # none says nothing: one line, as before
    lines = _read(as_schdoc(tmp_path, parts))
    assert [(ln["designator"], ln["lcsc"]) for ln in lines] == [("R1, R2", "C98220")], lines


@lite
def test_altium_library_bookkeeping_holds_nothing(tmp_path):
    # the parameters of 'Miscellaneous Devices.IntLib' on its own Res3 and Cap Semi
    own = {"LatestRevisionDate": "17-Jul-2002", "LatestRevisionNote": "Re-released for DXP Platform.", "Published": "8-Jun-2000",
           "Publisher": "Altium Limited", "PackageVersion": "Feb-2003", "ComponentLink1Description": "Manufacturer Link",
           "ComponentLink1URL": "http://www.altium.com/", "PackageReference": "J1-0603",
           "PackageDescription": "Chip Resistor, Body 1.6x0.8mm, IPC Medium Density"}
    r, c = dict(own), {**own, "PackageReference": "C1206", "PackageDescription": "Chip Capacitor, Body 3.2x1.6mm, IPC Medium Density"}
    p = write_schdoc(tmp_path / "misc.SchDoc", [
        comp("R1", "Res3", "UIDR1", [("Value", "1K")] + list(r.items()), ["R_0603_1608Metric"], lib="Miscellaneous Devices.IntLib", comment="Res3"),
        comp("C1", "Cap Semi", "UIDC1", [("Value", "100nF")] + list(c.items()), ["C_1206_3216Metric"], lib="Miscellaneous Devices.IntLib",
             comment="Cap Semi")])
    plan = _plan(p)
    assert sorted((s, n) for s, n, _ in plan) == [("ready", "CAP-1206-100nF"), ("ready", "RES-0603-1K")], plan


@lite
def test_the_projects_own_csv_says_as_much(tmp_path):
    p = as_schdoc(tmp_path, [part("C1", "10uF", C12, {"House Ref": TANTALUM, "Description": "bulk"}), part("R1", "10k", R06, {"Tolerance": "1%"})])
    groups = AP.bom_groups(AP.load_project(p))
    out = AP.write_bom_csv(groups, tmp_path / "project.csv", ["Lite"])
    head, *rows = list(csv.reader(out.read_text(encoding="utf-8-sig").splitlines()))
    assert head[-1] == "Qty [Lite]" and "House Ref" in head and "Description (parameter)" in head and "Tolerance" in head, head
    assert len(head) == len(set(head)), head
    held = {ln["designator"]: ln.get("bom_hold", "") for ln in _read(out)}
    assert "reads like a part number" in held["C1"] and not held["R1"], held


@lite
def test_an_altium_variant_derives_the_unread_parameters_again(tmp_path):
    p = as_schdoc(tmp_path, [part("C1", "10uF", C12, {"House Ref": TANTALUM, "Grade": "auto"})])
    prj = AP.load_project(p)
    var = {"name": "V", "variations": [], "param_variations": [
        {"designator": "C1", "unique_id": "", "name": "House Ref", "value": "none"}]}
    c = AP.apply_variant(prj["components"], var)[0]
    assert c["cells"] == {"House Ref": "none", "Grade": "auto"}, c["cells"]
    var["variations"] = [{"Designator": "C1", "Kind": "2", "AltLibLink_DesignItemID": "Cap Pol1"}]    # another part: nothing
    c = AP.apply_variant(prj["components"], var)[0]                       # of the base part's but what the variant says
    assert c["cells"] == {"House Ref": "none"}, c["cells"]


@lite
def test_altium_reads_a_parameter_that_says_a_part_is_not_fitted(tmp_path):
    r = lambda ref, **f: part(ref, "10k", R06, {k.replace("_", " "): v for k, v in f.items()})
    fitted = lambda **k: {ln["designator"]: not ln["dnp"] for ln in _read(tmp_path / "board.SchDoc", **k)}
    for name, yes, no in (("DNP", "0", "1"), ("DNP", "", "DNP"), ("Do_not_populate", "No", "x"), ("Fitted", "Yes", "No"),
                          ("Fitted", "Fitted", "Not Fitted"), ("Populate", "1", "0"), ("Mount", "Y", "N"), ("Assemble", "", "No")):
        parts = [r("R1", **{name: yes}), r("R2", **{name: no})]
        _ready(tmp_path, parts, ["RES-0603-10k"])                              # equal parts, one of them not fitted
        assert fitted() == {"R1": True, "R2": False}, (name, yes, no, fitted())
    _ready(tmp_path, [r("R1", Mount="SMD"), r("R2", Mount="Surface Mount")], ["RES-0603-10k"], (as_schdoc,))   # how it is
    assert fitted() == {"R1, R2": True}                                                                      # mounted
    _held(tmp_path, [r("R1", Config="BASE"), r("R2", Config="OPT1")], "described differently in other columns")
    as_schdoc(tmp_path, [r("R1", DNP="Yes"), r("R2", DNP="No")], "main.SchDoc")
    p = _project(tmp_path, "main.SchDoc", extra="\n[ProjectVariant1]\nDescription=Full\nVariationCount=0\nParamVariationCount=1\n"
                 "ParamVariation1=ParameterName=DNP|VariantValue=No\nParamDesignator1=R1\n"
                 "[ProjectVariant2]\nDescription=Alt\nVariationCount=1\nVariation1=Designator=R1|UniqueId=\\UID00000|Kind=2|"
                 "AltLibLink_DesignItemID=RC0603FR-0711KL|AltLibLink_LibReference=Res1\n")
    g = lambda v: {x["designator"]: (x["dnp"], x["variants"]) for x in AP.bom_groups(AP.load_project(p), v)}
    assert g(None) == {"R2": (False, {"Full": 1, "Alt": 1}), "R1": (True, {"Full": 1, "Alt": 1})}
    assert {k: v[0] for k, v in g("Full").items()} == {"R1, R2": False}    # the variant changes the parameter
    assert {k: v[0] for k, v in g("Alt").items()} == {"R1": False, "R2": False}   # or fits another part there


@lite
def test_a_symbol_of_no_library_is_no_part_number_either(tmp_path):
    for write in (as_xml, as_net):
        ln = _read(write(tmp_path, [part("U1", "Buck", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", symbol=":TPS54331DR")]))[0]
        assert BT.part_numbers(ln) == [] and "TPS54331DR" in ln["libref"], (write.__name__, ln)
        _ready(tmp_path, [part("R1", "10k", R06, symbol=":R")], ["RES-0603-10k"], (write,))


# ---------------------------------------------------------------- SEC-23: a REPEAT count that fills the memory

def _project(d, *docs, extra=""):
    p = d / "board.PrjPcb"
    p.write_text("[Design]\nVersion=1.0\n" + "".join(f"\n[Document{i}]\nDocumentPath={x}\n" for i, x in enumerate(docs, 1))
                 + extra, encoding="utf-8")
    return p


def _load(p, **k):
    try:
        return AP.load_project(p, **k), ""
    except ValueError as e:
        return None, str(e)


@lite
def test_a_huge_repeat_count_is_refused_at_once(tmp_path):
    as_schdoc(tmp_path, [part("R1", "10k", R06)], "chan.SchDoc")
    write_schdoc(tmp_path / "top.SchDoc", [], symbols=[("REPEAT(CH,1,20000000)", "chan.SchDoc")])
    prj, why = _load(_project(tmp_path, "top.SchDoc", "chan.SchDoc"))
    assert prj is None and "chan.SchDoc" in why and "20,000,000" in why and "REPEAT" in why, why
    # 200 of 200 of 200: no count is large, all of them together are
    write_schdoc(tmp_path / "top.SchDoc", [], symbols=[("REPEAT(A,1,200)", "mid.SchDoc")])
    write_schdoc(tmp_path / "mid.SchDoc", [], symbols=[("REPEAT(B,1,200)", "low.SchDoc")])
    write_schdoc(tmp_path / "low.SchDoc", [], symbols=[("REPEAT(C,1,200)", "chan.SchDoc")])
    prj, why = _load(_project(tmp_path, "top.SchDoc", "mid.SchDoc", "low.SchDoc", "chan.SchDoc"))
    assert prj is None and "REPEAT" in why, why
    # under an empty range it makes no channel, and no list of their names either
    import tracemalloc
    write_schdoc(tmp_path / "top.SchDoc", [], symbols=[("REPEAT(A,2,1)", "mid.SchDoc")])
    write_schdoc(tmp_path / "mid.SchDoc", [], symbols=[("REPEAT(CH,1,1000000)", "chan.SchDoc")])
    p = _project(tmp_path, "top.SchDoc", "mid.SchDoc", "chan.SchDoc")
    tracemalloc.start()
    try:
        prj, why = _load(p)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert prj and why == "" and peak < 20e6, (why, peak)


@lite
def test_many_parts_in_many_channels_are_refused_too(tmp_path):
    as_schdoc(tmp_path, [part(f"R{i}", "10k", R06) for i in range(1, 61)], "chan.SchDoc")
    write_schdoc(tmp_path / "top.SchDoc", [], symbols=[("REPEAT(CH,1,1500)", "chan.SchDoc")])
    prj, why = _load(_project(tmp_path, "top.SchDoc", "chan.SchDoc"))
    assert prj is None and "90,000" in why, why


@lite
def test_ordinary_channels_are_all_counted(tmp_path):
    as_schdoc(tmp_path, [part("R1", "10k", R06), part("C1", "100nF", C06)], "chan.SchDoc")
    for cards, channels, each in ((8, 64, "512"), (16, 128, "2048")):
        write_schdoc(tmp_path / "top.SchDoc", [], symbols=[(f"REPEAT(A,1,{cards})", "mid.SchDoc")])
        write_schdoc(tmp_path / "mid.SchDoc", [], symbols=[(f"REPEAT(B,1,{channels})", "chan.SchDoc")])
        lines = _read(_project(tmp_path, "top.SchDoc", "mid.SchDoc", "chan.SchDoc"))
        assert sorted((ln["value"], ln["qty"]) for ln in lines) == [("100nF", each), ("10k", each)], lines
    write_schdoc(tmp_path / "top.SchDoc", [], symbols=[("REPEAT(CH,4,1)", "chan.SchDoc")])            # an empty range
    assert _load(_project(tmp_path, "top.SchDoc", "chan.SchDoc"))[1] == ""                          # as before


@lite
def test_sheets_used_twice_at_every_level_are_gone_through_once(tmp_path):
    class Sheets(list):
        looks = 0

        def __iter__(self):
            self.looks += 1
            assert self.looks < 1000, "the work doubles at every level"
            return super().__iter__()

    def paths(levels, repeat):               # L0 has two symbols of L1, L1 two of L2 ...
        read = Sheets({"path": f"L{i}.SchDoc", "sheet_symbols": [{"name": f"S{k}", "file": f"L{i + 1}.SchDoc", "repeat": repeat}
                                                                for k in range(2)] if i < levels else []}
                      for i in range(levels + 1))
        return AP._channel_paths(read[-1], read)
    assert paths(60, ("A", 2, 1)) == []      # an empty range: nothing is counted, so no limit ever stopped it
    got = paths(12, None)
    assert len(got) == len(set(got)) == 4096 and got[0] == ("S0",) * 12, (len(got), got[:2])
    try:
        paths(60, None)
        raise AssertionError("2 to the power of 60 channels")
    except ValueError as e:
        assert "channels of one sheet and the sheets above it" in str(e), e


@lite
def test_a_header_is_compared_with_a_column_name_once(tmp_path, monkeypatch):
    import difflib
    real, asked = difflib.SequenceMatcher, []
    monkeypatch.setattr(difflib, "SequenceMatcher", lambda *a, **k: asked.append(a) or real(*a, **k))
    names = [f"Quorl Zeft {i}" for i in range(12)]          # an Altium project scores the names of every set of
    for i in range(10):                                     # parameters its components have
        BT.map_headers(names[i:i + 3])
    assert asked and len(asked) == len(set(asked)), (len(asked), len(set(asked)))


# ---------------------------------------------------------------- SEC-7: a network path inside a project file

NETWORK = [r"\\files.example\share\X.SchDoc", "//files.example/share/X.SchDoc", r"\\?\UNC\files.example\share\X.SchDoc",
           r"\/files.example\share\X.SchDoc"]


def _asked(monkeypatch):
    """Every path a file call is made for (Windows signs in to the server a path names on the first such call)."""
    seen = []
    for name in ("exists", "is_file", "is_dir", "iterdir", "resolve", "open", "stat"):
        old = getattr(Path, name)
        monkeypatch.setattr(Path, name, lambda self, *a, _old=old, **k: (seen.append(str(self)), _old(self, *a, **k))[1])
    return seen


@lite
def test_a_network_path_in_an_altium_project_is_not_opened(tmp_path, monkeypatch):
    as_schdoc(tmp_path, [part("R1", "10k", R06)], "main.SchDoc")
    monkeypatch.setenv(AP.DEVICE_SHEETS_ENV, "")
    seen = _asked(monkeypatch)
    for rel in NETWORK:
        for p in (_project(tmp_path, "main.SchDoc", rel),
                  _project(tmp_path, "main.SchDoc", extra=f"\n[DeviceSheet1]\nDocumentPath={rel}\n")):
            seen.clear()
            prj = AP.load_project(p)
            assert not [x for x in seen if "files.example" in x], (rel, [x for x in seen if "files.example" in x])
            assert [c["designator"] for c in prj["components"]] == ["R1"], prj["components"]
            says = [w for w in prj["warnings"] if rel in w]
            assert len(says) == 1 and "network" in says[0] and "not opened" in says[0], (rel, prj["warnings"])


@lite
def test_a_network_path_in_a_kicad_schematic_is_not_opened(tmp_path, monkeypatch):
    from ecadlib import project_check as PC
    seen = _asked(monkeypatch)
    for rel in ("//files.example/share/x.kicad_sch", r"\\files.example\share\x.kicad_sch"):
        p = tmp_path / "board.kicad_sch"
        p.write_text('(kicad_sch (version 20230121) (uuid "root") (lib_symbols) (sheet (uuid "s1") (property "Sheetname" "x") '
                     f'(property "Sheetfile" {json.dumps(rel)})))', encoding="utf-8")
        for read in (BI.read_kicad_sch, PC.sheet_files):
            seen.clear()
            try:
                read(p)
                raise AssertionError("read")
            except (ValueError, PC.ProjectError) as e:
                assert "network" in str(e) and "files.example" in str(e), e
            assert not [x for x in seen if "files.example" in x], seen


@lite
def test_the_advice_on_a_network_path_works_when_it_is_followed(tmp_path, monkeypatch):
    from ecadlib import project_check as PC
    monkeypatch.setenv(AP.DEVICE_SHEETS_ENV, "")
    away = r"\\files.example\share\Common\X.SchDoc"
    refs = lambda prj: sorted(c["designator"] for c in prj["components"])
    as_schdoc(tmp_path, [part("R1", "10k", R06)], "main.SchDoc")
    says = " ".join(AP.load_project(_project(tmp_path, "main.SchDoc", away))["warnings"])
    entry = re.search(r"copy it next to the project and point its entry at the copy \(DocumentPath=(\S+?)\)", says)
    assert entry, says
    as_schdoc(tmp_path, [part("R9", "22k", R06)], "X.SchDoc")
    prj = AP.load_project(_project(tmp_path, "main.SchDoc", entry.group(1)))
    assert refs(prj) == ["R1", "R9"] and not prj["warnings"], prj["warnings"]
    device = "\n[DeviceSheet1]\nDocumentPath=" + away + "\n"                     # a device sheet is found by its name
    assert refs(AP.load_project(_project(tmp_path, "main.SchDoc", extra=device))) == ["R1", "R9"]
    top = tmp_path / "top.kicad_sch"
    sheet = lambda file: top.write_text('(kicad_sch (version 20230121) (uuid "root") (lib_symbols) (sheet (uuid "s1") (property "Sheetname" "x") '
                                        f'(property "Sheetfile" {json.dumps(file)})))', encoding="utf-8")
    as_kicad_sch(tmp_path, [part("R9", "22k", R06)])
    for read in (_read, PC.sheet_files):
        sheet("//files.example/share/board.kicad_sch")
        try:
            read(top)
            raise AssertionError("read")
        except (ValueError, PC.ProjectError) as e:
            entry = re.search(r"copy it next to top\.kicad_sch and set the sheet's file to '([^']+)'", str(e))
            assert entry, e
        sheet(entry.group(1))
        assert len(read(top)) == (1 if read is _read else 2)


@lite
def test_local_and_own_share_paths_are_still_opened(tmp_path):
    (tmp_path / "sub").mkdir()
    as_schdoc(tmp_path / "sub", [part("R1", "10k", R06)], "main.SchDoc")
    for rel in (r"sub\main.SchDoc", r".\sub\MAIN.schdoc", "sub/main.SchDoc"):
        prj = AP.load_project(_project(tmp_path, rel))
        assert [c["designator"] for c in prj["components"]] == ["R1"] and not prj["warnings"], (rel, prj["warnings"])
    # a project opened from a share may name its own sheets by that share; any other server is refused
    own = r"\\files.example\pcb\board"
    assert not AP.network_path(r"\\FILES.example\pcb\board\X.SchDoc", own) and not AP.network_path(r"sub\X.SchDoc", own)
    assert AP.network_path(r"\\other.example\pcb\X.SchDoc", own) and AP.network_path(r"\\files.example\pcb\X.SchDoc", "/home/me")
    assert not AP.network_path("", own) and not AP.network_path(r"C:\work\X.SchDoc", r"C:\work")
