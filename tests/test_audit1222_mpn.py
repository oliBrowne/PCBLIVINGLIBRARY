"""Audit 2026-12-22, group "mpn": what the part number says against the line it stands on. Two parts in one part number cell,
a value code the tool did not read, a part of another kind by its series; the right lines beside them stay as they were.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1222_mpn"""
from ecadlib import bom_triage as T, mpn_decode as MD
from tests.fixtures_lite import lite
from tests.test_audit1221_line_match import _held, _hold, _ready, _run

S23, S223 = "Package_TO_SOT_SMD:SOT-23", "Package_TO_SOT_SMD:SOT-223-3_TabPin2"


def _cell(mpn, refs="Q1, Q2", tmp_path=None):
    """(the part number read_bom takes from an MPN cell, what it holds the line for, its notes)."""
    (tmp_path / "bom.csv").write_text(f'Designator,Footprint,MPN\n"{refs}",SOT-23,"{mpn}"\n', encoding="utf-8")
    line = T.read_bom(tmp_path / "bom.csv")[0][0]
    return line.get("mpn"), line.get("bom_hold") or "", line.get("bom_note") or ""


# ----------------------------------------------------- BOM-4: two different transistors, diodes or regulators in one cell

@lite
def test_two_different_parts_in_one_part_number_cell_are_held_and_both_named(tmp_path):
    for a, b in (("MMBT3904", "MMBT3906"), ("BC847", "BC857"), ("BC847BLT1G", "BC857BLT1G"), ("2N7002", "BSS84"), ("BAT54S", "BAT54C"),
                 ("BAT54SLT1G", "BAT54CLT1G"), ("1N4148W", "1N5819W"), ("AMS1117-3.3", "AMS1117-5.0"), ("AMS1117-3.3", "LM1117-5.0"),
                 ("LM358DR", "LM393DR"), ("SMAJ12A", "SMAJ12CA"), ("MCP1700-3302E/TT", "MCP1700-1802E/TT"), ("SRN4018-100M", "SRN4018-4R7M"),
                 ("BZT52C5V1", "BZT52C3V3"), ("AO3400A", "AO3401A"), ("LM358D", "LM358P")):
        for sep in (", ", " / ", "; ", " or "):
            mpn, hold, _ = _cell(f"{a}{sep}{b}", tmp_path=tmp_path)
            assert mpn == a and "the MPN cell lists different parts" in hold and a in hold and b in hold, (a, sep, b, hold)
    for refs, cell in (("Q1, Q2", "DTC114EKA, DTA114EKA"), ("U1,U2", "TPS5430DDAR; LM2596S-5.0"), ("Q1-Q3", "MMBT3904, 2N7002, FDN340P")):
        hold = _cell(cell, refs, tmp_path)[1]                     # as many numbers as places: one for each, or a choice?
        assert "the MPN cell lists different parts" in hold and all(n.strip() in hold for n in cell.replace(";", ",").split(",")[:2]), (cell, hold)


@lite
def test_second_choices_in_one_part_number_cell_stay_as_they_were(tmp_path):
    for cell in ("MMBT3904LT1G / MMBT3904-7-F", "MMBT3904 / 2N3904", "BAV99LT1G, BAV99-7-F", "BC847B or BC847C", "RC0603FR-0710KL, CRCW060310K0FKEA",
                 "GRM188R71C104KA01D or CL10B104KO8NNNC", "C2012X7R1H475K125AC, CL21B475KAFNNNE", "AO3400A / SI2302 / DMG2302UX", "LM7805 / L7805CV",
                 "TPS62130RGTR, TPS62130RGTT", "SRN4018-100M / NR4018T100M", "RC0603FR-0710KL / CRG0603F10K", "KT-1206R / APT3216SURCK",
                 "XT30U-F / 43650-0200", "USB4105-GR-A, USB4105-GF-A", "LM358ADR / LM358DR", "STM32F103C8T6 / STM32F103C8T6TR"):
        for refs in ("Q1", "Q1-Q9"):
            mpn, hold, notes = _cell(cell, refs, tmp_path)
            first = cell.replace(",", " ").split()[0]
            assert mpn == first and not hold and "alternates" in notes, (cell, refs, mpn, hold, notes)
    for name in ("PCA9306DP1,125", "BSS138PS,115", "LM358DR/NOPB", "SS34-E3/57T", "LM1117IMPX-3.3/NOPB", "MMBT3904,215"):
        assert _cell(name, tmp_path=tmp_path)[:2] == (name, ""), name               # one number whose own name holds the sign


# ------------------------------------------------- P10: a part number whose value no rule reads, against the line's Value

L4018, L6060 = "Inductor_SMD:L_Bourns-SRN4018", "Inductor_SMD:L_Coilcraft_XAL6060-XXX"
R6, L6, C6 = "Resistor_SMD:R_0603_1608Metric", "Inductor_SMD:L_0603_1608Metric", "Capacitor_SMD:C_0603_1608Metric"


def test_more_resistor_series_are_read():
    for mpn, ohm, size, tol in (("RNCP0603FTD10K0", 10e3, "0603", 1), ("RNCF0603BTE10K0", 10e3, "0603", .1), ("RNCF0402BTE5K23", 5230, "0402", .1),
                                ("CPF0402B200KE1", 200e3, "0402", .1), ("FRC0603F1002TS", 10e3, "0603", 1), ("FRC0603F27R4TS", 27.4, "0603", 1),
                                ("0805S8F2372T5E", 23.7e3, "0805", 1), ("0805S8F100KT5E", 1, "0805", 1), ("ERA-3VEB3901V", 3900, "0603", .1),
                                ("ERJ-PB6B4702V", 47e3, "0805", .1), ("ERJ-S03F5111V", 5110, "0603", 1), ("WR06X331JTL", 330, "0603", 5)):
        d = MD.decode(mpn)
        assert d and (d["kind"], round(d["value"], 6), d["size"], d["tol"]) == ("R", ohm, size, tol), (mpn, d)
    assert "RNCP0603FTD10K0 is 10kΩ" in _hold(designator="R1", value="1k", mpn="RNCP0603FTD10K0")
    assert not _hold(designator="R1", value="10k", mpn="RNCP0603FTD10K0")


def test_a_value_code_that_is_not_the_value_is_found_and_the_usual_readings_agree():
    for cat, mpn, wrong, right in (
            ("Inductors", "SRN4018-100M", ("47uH", "1uH", "100uH", "4.7uH"), ("10uH", "10u", "10UH", "10uH 20%")),
            ("Inductors", "XAL6060-103MEB", ("1uH", "60uH", "100uH"), ("10uH",)), ("Inductors", "XGL1010-801MED", ("8uH", "80uH"), ("0.8uH", "800nH")),
            ("Inductors", "LQW18AN10NG00D", ("47uH", "10uH", "100nH"), ("10nH", "10n")), ("Inductors", "LQG15HS2N7S02D", ("27nH", "2.7uH"), ("2.7nH", "2n7")),
            ("Inductors", "IHLP4040DZERR56M01", ("5.6uH",), ("0.56uH", "560nH")), ("Inductors", "SWPA4020S1R0MT", ("2uH", "10uH", "4uH"), ("1uH",)),
            ("Inductors", "MLZ1608N100LT000", ("16uH", "1uH"), ("10uH",)), ("Inductors", "PA4342.472NLT", ("47uH",), ("4.7uH",)),
            ("Inductors", "BLM18PG121SN1D", ("220R@100MHz", "600R"), ("120R@100MHz", "120R-2A", "120Ω/100MHz", "120 ohm")),
            ("Resistors", "CRG0603F10K", ("1k", "4.7k", "603R"), ("10k", "10K 1%")), ("Resistors", "WSL2512R0100FEA", ("0.1R", "10R"), ("10mR", "0.01R")),
            ("Resistors", "WSLP25125L000FEA", ("5R", "50mR"), ("5mR",)), ("Resistors", "RG1608P-5232-B-T5", ("5.23k", "523R"), ("52.3k",)),
            ("Capacitors", "EEE-FK1V101P", ("10uF", "47uF"), ("100uF", "100uF 35V")), ("Capacitors", "GPC0603104-25", ("1uF", "10nF"), ("0.1uF", "100nF")),
            ("Capacitors", "4TPE470MCL", ("4.7uF", "100uF"), ("470uF",)), ("Capacitors", "293D156X9010A2TE3", ("1.5uF",), ("15uF",))):
        for value in wrong:
            said = MD.code_clash(mpn, value, cat)
            assert value in said and mpn in said and "one of the two is wrong" in said, (mpn, value, said)
        for value in right:
            assert MD.code_clash(mpn, value, cat) == "", (mpn, value)
    assert "10uH" in MD.code_clash("SRN4018-100M", "47uH", "Inductors")                                # both values are named
    for mpn in ("885012206071", "744043100", "C25804", "PE-53112NL", "RC0402", "", "0467001.NR"):
        assert MD.code_clash(mpn, "4.7uF", "Capacitors") == MD.code_clash(mpn, "47k", "Resistors") == "", mpn     # no code: the note stays
    for value in ("", "TBD", "inductor", "0R"):                                                 # no value to compare with
        assert MD.code_clash("SRN4018-100M", value, "Inductors") == MD.code_clash("CRG0603F10K", value, "Resistors") == "", value


def test_a_fuses_or_coils_number_on_a_resistor_or_capacitor_is_held():
    for ref, value, mpn, word in (("R1", "1R", "0467001.NR", "fuse"), ("R1", "10R", "LQW18AN10NG00D", "inductor"), ("C3", "10nF", "LQW18AN10NG00D", "inductor"),
                                  ("R4", "120R", "150060RS75000", "LED")):
        hold = _hold(designator=ref, value=value, mpn=mpn)
        assert ref in hold and mpn in hold and word in hold and "one of the two is wrong" in hold, (ref, mpn, hold)
    for ref, value, mpn in (("F1", "1A", "0467001.NR"), ("L1", "10nH", "LQW18AN10NG00D"), ("FB1", "0R", "0467001.NR"), ("D1", "RED", "150060RS75000"),
                            ("RLED1", "RED", "150060RS75000"), ("R1", "10k", "RC0603FR-0710KL"), ("", "1R", "0467001.NR")):
        assert not _hold(designator=ref, value=value, mpn=mpn), (ref, value, mpn)


@lite
def test_a_number_that_says_another_value_is_held_and_the_right_lines_stay_ready(tmp_path):
    got = _run(tmp_path, [dict(Reference=r, Value=v, Footprint=f, MPN=m) for r, v, f, m in (
        ("L1", "47uH", L6, "LQW18AN10NG00D"), ("L2", "68nH", L6, "LQW18AN68NJ00D"), ("R1", "1k", R6, "RNCP0603FTD10K0"), ("R2", "5.1k", R6, "RC0603FR-075R1kL"),
        ("R3", "51k", R6, "RC0603FR-075R1KL"), ("C1", "4.7uF", C6, "885012206071"), ("R4", "1R", R6, "0467001.NR"))])
    _held(got["LQW18AN10NG00D"], "BOM line L1", "47uH", "LQW18AN10NG00D", "10nH")
    _held(got["RNCP0603FTD10K0"], "1k", "10kΩ")
    _held(got["0467001.NR"], "fuse")
    _ready(got["LQW18AN68NJ00D"], got["885012206071"])
    assert "value not checked against the part number" in " ".join(got["885012206071"]["librarian"]["review"])


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1222_mpn"]))
