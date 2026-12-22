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


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1222_mpn"]))
