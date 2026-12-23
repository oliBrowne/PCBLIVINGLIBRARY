"""Audit 2026-12-22, group "mpn": what the part number says against the line it stands on. Two parts in one part number cell,
a value code the tool did not read, a part of another kind by its series; the right lines beside them stay as they were.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1222_mpn"""
from ecadlib import bom_triage as T, librarian as L, mpn_decode as MD, stdparts as SP
from tests.fixtures_lite import lite
from tests.test_audit1221_line_match import _held, _hold, _ready, _run
from tests.test_audit1221_package_checks import _notes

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
            ("Inductors", "GZ1608D121TF", ("220R@100MHz", "600R"), ("120R@100MHz", "120R-2A", "120Ω/100MHz", "120 ohm")),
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
    for cat, right in (                                    # packing codes, lead spacings and tape widths are no value
            ("Resistors", "OL1005E-R52 10R|OL1025E-R52 1k|MF1/4DCT52R1002F 10k|CF1/4CT52R103J 10k|HVR2500001004FR500 1M|PR02000201009JR500 10R|CMF5510K000FHEB 10k|MFR-25FBF52-49R9 49.9R|"
             "RN55D1002FB14 10k|PMR100HZPJV2L0 2mR|ERJ-L14KF50MU 50mR|3296W-1-103LF 10k|2-2176089-9 10k|WSC2515R1000FEA 0.1R|RH02510R00FE02 10R|LR2512-R010 0.01R"),
            ("Capacitors", "PHE840MB6100MB05R17 0.1uF|B41851A9108M000 1000uF|EEE-1CA100SR 10uF|16SVPC39MV 39uF|APXE6R3ARA471MHA0G 470uF|KR-5R5H104-R 0.1F|EEF-CX0J101R 100uF|"
             "TAJR105K025RNJ 1uF|C320C104K5R5TA 0.1uF|ECA-1HM010 1uF|ECQ-E2104KB 0.1uF|TCC0603X7R334K500CT 330nF"),
            ("Inductors", "IMC1210ERR10K 0.1uH|ILSB0805ER1R0K 1uH|ETQP3M6R8KVN 6.8uH|0603CS-12NXJLU 12nH|HK100510NJ-T 10nH|MPI4040R4-2R2-R 2.2uH|FP1006R3-R15-R 150nH|"
             "CDRH104RNP-100NC 10uH|TYS4020330M-10 33uH|AOTA-B201610S3R3-101-T 3.3uH|CM322522-100KL 10uH|B82462G4103M000 10uH")):
        for mpn, value in (x.rsplit(" ", 1) for x in right.split("|")):
            assert MD.code_clash(mpn, value, cat) == "", (mpn, value, MD.code_clash(mpn, value, cat))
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


def test_a_value_is_compared_and_filled_whatever_the_designator_is_called():
    """On CIN1, RSENSE1, 'C7 to C9' or a C? with no number yet a line was neither compared with its part number nor filled from it: a
    10uF line with a 100 nF number was released (2,037 made-up lines, 2026-12-23)."""
    from ecadlib import mpn_decode as MD
    nf100, k10, link = "CL10B104KB8NNNC", "RC0603FR-0710KL", "RC0603JR-070RL"
    for ref, value, mpn, is_ in (("CIN1", "10uF", nf100, "100nF"), ("COUT1, COUT2", "10uF", "CL21A226MAQNNNE", "22uF"), ("RSENSE1", "10", k10, "10k\u03a9"),
                                 ("C7 to C9", "1u", nf100, "100nF"), ("R?", "1k", k10, "10k\u03a9"), ("C?A, C?B, C70", "1uF", nf100, "100nF"),
                                 ("J5", "10uF", nf100, "100nF"), ("RN1", "4k7", k10, "10k\u03a9"), ("CIN", "10uF", nf100, "100nF"), ("R_SENSE", "10k", link, "0\u03a9")):
        hold = _hold(designator=ref, value=value, mpn=mpn)
        assert value in hold and mpn in hold and is_ in hold and "fix the BOM line" in hold, (ref, value, mpn, hold)
    for ref, value, mpn in (("CIN1", "100nF", nf100), ("CIN1", "0.1uF / >=10V", nf100), ("RSENSE1", "10k", k10), ("C7 to C9", "100n", nf100), ("JP1", "2", link),
                            ("JP1", "solder bridge", link), ("L1", "0R", link), ("RN1", "10k", k10), ("J5", "100nF", nf100), ("RLED1", "RED", "150060RS75000")):
        assert not _hold(designator=ref, value=value, mpn=mpn), (ref, value, mpn, _hold(designator=ref, value=value, mpn=mpn))
    for ref, value, land, other, said in (("RSENSE1", "47R", "R_0603_1608Metric", "Digikey PN: 311-10.0KHRCT-ND", "10k\u03a9"),       # what else R1 and C1 are asked
                                          ("CIN1", "10uF", "C_0603_1608Metric", "Digikey PN: CL10B104KB8NNNC-ND", "100nF"), ("CBULK1", "100uF", "0402", "", "no 0402 capacitor")):
        hold = _hold(designator=ref, value=value, footprint=land, other_cells=other)
        assert value in hold and said in hold and "one of the two is wrong" in hold, (ref, value, hold)
    unread = lambda ref, value: L.value_unchecked({"folder": "Components/Resistors", "parameters": [{"name": "Value", "value": value}, {
        "name": "Manufacturer Part Number", "value": "CRG0603F10K"}]}, {}, {"designator": ref, "value": value}) or ""
    assert "47k" in unread("RFB1", "47k") and "one of the two is wrong" in unread("RFB1", "47k") and "not checked" in unread("RV1", "47k")
    for ref, mpn, value in (("CIN1", nf100, "100nF"), ("RFB1, RFB2", k10, "10k\u03a9"), ("C?A, C?B, C70", nf100, "100nF"), ("C7 to C9, C17", nf100, "100nF"),
                            ("Frame C2 C23", nf100, "100nF"), ("L1", link, ""), ("FB1", link, ""), ("CN1", nf100, ""), ("RV1", k10, ""), ("", nf100, "")):
        line = {"designator": ref, "value": "", "mpn": mpn}
        MD.fill_lines([line])
        assert line["value"] == value and not line.get("bom_hold"), (ref, mpn, line)


# ------------------------------------------------------------------ 3: a series that is never the plain two-pad chip

SPECIAL = (("WSK2512R0100FEA", "R_2512_6332Metric", "R", "four-terminal"), ("LVK12R010DER", "R_1206_3216Metric", "R", "four-terminal"),
           ("LTR18EZPFSR010", "R_1206_3216Metric", "R", "long sides"), ("PRL1632-R010-F-T1", "R_1206_3216Metric", "R", "long sides"),
           ("RCWE0612R100FKEA", "R_1206_3216Metric", "R", "long sides"), ("CAY16-103J4LF", "R_1206_3216Metric", "R", "array"),
           ("CRA06S08310K0FTA", "R_1206_3216Metric", "R", "array"), ("EXB38V103JV", "R_1206_3216Metric", "R", "array"),
           ("TC164-JR-0710KL", "R_1206_3216Metric", "R", "array"), ("742C083103JP", "R_1206_3216Metric", "R", "array"),
           ("NFM18PC104R1C3D", "C_0603_1608Metric", "C", "feed-through"), ("LLL185R71A224MA01L", "C_0603_1608Metric", "C", "long sides"),
           ("DLW21HN900SQ2L", "L_0805_2012Metric", "L", "common-mode"), ("ACM2012-900-2P-T002", "L_0805_2012Metric", "L", "common-mode"),
           ("ERJ-B2CFR01V", "R_1206_3216Metric", "R", "long sides"), ("4D03WGJ0103T5E", "R_0603_1608Metric", "R", "array"),
           ("WA06X103JTL", "R_0603_1608Metric", "R", "array"), ("SRF2012-900YA", "L_0805_2012Metric", "L", "common-mode"))
PLAIN = (("WSL2512R0100FEA", "R_2512_6332Metric", "R"), ("WSLP1206R0100FEA", "R_1206_3216Metric", "R"), ("PMR100HZPJV2L0", "R_2512_6332Metric", "R"),
         ("CRA2512-FZ-R020ELF", "R_2512_6332Metric", "R"), ("LVT12R0200FER", "R_1206_3216Metric", "R"), ("RCWE120610L0FKEA", "R_1206_3216Metric", "R"),
         ("KRL1220E-M-R010-F-T5", "R_0805_2012Metric", "R"), ("C1608X7R1H104K080AA", "C_0603_1608Metric", "C"), ("LQW18AN10NG00D", "L_0603_1608Metric", "L"),
         ("WSK2512R0100FEA", "R_Shunt_Vishay_WSK2512_6332Metric_T1.19mm", "R"), ("LTR18EZPFSR010", "R_0612_1632Metric", "R"),
         ("CAY16-103J4LF", "R_Cat16-4", "R"), ("ACM2520-301-2P-T002", "L_CommonModeChoke_TDK_ACM2520-2P", "L"))
FOLDER = {"R": "Resistors", "C": "Capacitors", "L": "Inductors"}


def test_a_series_that_is_no_plain_chip_is_held_on_a_two_pad_land_with_or_without_a_listing():
    for mpn, land, kind, word in SPECIAL:
        size = land.split("_")[1]
        for row in ({}, {"src_mpn": mpn, "src_package": size, "src_description": f"10mR 1% {size}"}):
            said = " ".join(_notes(f"kicad:Lib:{land}", FOLDER[kind], kind, mpn, row=row))
            assert land in said and mpn in said and word in said, (mpn, row, said)
        assert not L._search_confirms({"src_mpn": mpn, "src_package": size}, land, False, kind), mpn     # the size alone confirms no land
    row = {"src_mpn": "CAY16-103J4LF", "src_package": "1206"}                                    # known by its LCSC number only
    assert "CAY16-103J4LF" in " ".join(_notes("kicad:Lib:R_1206_3216Metric", "Resistors", "R", "", row=row))
    for mpn, land, kind in PLAIN:
        said = " ".join(_notes(f"kicad:Lib:{land}", FOLDER[kind], kind, mpn))
        assert "two-pad" not in said, (mpn, land, said)
    for mpn in ("CAT24C32YI-GT3", "LTR-329ALS-01", "TC2185-3.3VCTTR", "SRF1060-BP", "ERJ-3EKF1002V", "BLM18PG121SN1D", "YC1206", "EXB", ""):                        # other parts whose names begin alike
        assert SP.not_two_pad(mpn, "R_1206_3216Metric") == "", mpn


# ------------------------------------------------------------------ 4: thermistors, beads, TVS diodes, a description of another part

def test_a_thermistor_bead_or_tvs_of_another_value_is_held():
    for ref, value, mpn, desc, both in (
            ("TH1", "100k", "NCP18XH103F03RB", "NTC thermistor", ("100k", "10kΩ")), ("RT1", "100k NTC", "NCP18XH103F03RB", "", ("100k", "10kΩ")),
            ("R1", "47k", "NTCG163JF103FT1", "", ("47k", "10kΩ")), ("TH1", "NTC 10k", "NCP15WF104F03RC", "", ("10k", "100kΩ")),
            ("RT1", "NTC", "ERT-J1VG103FA", "THERM NTC 100KOHM 0603", ("100KOHM", "10kΩ")), ("TH2", "10k", "B57560G0104F000", "", ("10k", "100kΩ")),
            ("FB2", "50mΩ 220Ω@100MHz 0603", "BLM18PG121SN1D", "", ("220Ω", "120Ω")), ("FB2", "220R", "BLM18PG121SN1D", "", ("220R", "120Ω")),
            ("FB1", "120R@100MHz", "MPZ2012S102AT000", "", ("120R", "1kΩ")), ("L3", "1k@100MHz", "BK1608HS601-T", "", ("1k", "600Ω")),
            ("FB1", "Ferrite", "BLM18PG121SN1D", "Ferrite bead 600 ohm 0603", ("600 ohm", "120Ω")),
            ("D1", "SMAJ12A", "SMAJ12A", "TVS 24V", ("24V", "12V")), ("D1", "TVS 24V", "SMBJ5.0CA", "", ("24V", "5.0V"))):
        hold = _hold(designator=ref, value=value, mpn=mpn, description=desc)
        assert mpn in hold and all(b in hold for b in both) and "one of the two is wrong" in hold, (value, mpn, hold)
    for ref, value, mpn, desc in (
            ("TH1", "10k", "NCP18XH103F03RB", "NTC thermistor 10k B3380K"), ("TH1", "NTC10K 3950K", "NTCG163JF103FT1", ""), ("RT1", "103", "NCP18XH103F03RB", ""),
            ("RT1", "NTC", "NCP15XH103F03RC", "THERMISTOR NTC 10KOHM 3380K 0402"), ("TH1", "NCP18XH103F03RB", "NCP18XH103F03RB", "Thermistor, 100 mW, -40..125 C"),
            ("TH1", "10K@25C", "103AT-2", ""), ("FB1", "120R@100MHz", "BLM18PG121SN1D", "FERRITE BEAD 120 OHM 0603 50 mOhm 2A"),
            ("FB1", "600Ω", "BLM18AG601SN1D", "0.38 Ohm DCR"), ("L1", "120R-3A", "MPZ1608S121ATA00", ""), ("FB3", "BLM18PG121SN1D", "BLM18PG121SN1D", "Ferrite Bead"),
            ("D1", "SMAJ12A", "SMAJ12A", "TVS DIODE 12VWM 19.9VC SMA"), ("D1", "SMBJ26CA", "SMBJ26CA", "TVS for the 12 V input"), ("D2", "TVS", "SMAJ5.0A", "TVS 5V 9.2V clamp, ESD 30kV"),
            ("U1", "NCP1117ST33T3G", "NCP1117ST33T3G", "LDO 3.3V 1A")):
        assert not _hold(designator=ref, value=value, mpn=mpn, description=desc), (value, mpn, desc, _hold(designator=ref, value=value, mpn=mpn, description=desc))


def test_a_short_description_that_is_another_part_is_held_and_one_that_compares_is_not():
    for value, mpn, desc, other in (
            ("AMS1117-3.3", "AMS1117-3.3", "AMS1117-5.0 regulator", "AMS1117-5.0"), ("MMBT3904", "MMBT3904", "MMBT3906", "MMBT3906"), ("", "MMBT3904", "PNP transistor MMBT3906", "MMBT3906"),
            ("AO3400A", "AO3400A", "AO3401A P-MOSFET", "AO3401A"), ("SS34", "SS34", "SS14 Schottky", "SS14"), ("BC847B", "BC847B", "BC857B SOT-23", "BC857B"),
            ("MMBT3904", "", "MMBT3906", "MMBT3906")):
        hold = _hold(designator="Q1", value=value, mpn=mpn, description=desc)
        assert other in hold and "two different parts" in hold, (mpn, desc, hold)
    for value, mpn, desc in (
            ("AMS1117-3.3", "AMS1117-3.3", "AMS1117 regulator"), ("AMS1117-3.3", "AMS1117-3.3", "replaces LM1117-3.3"), ("MMBT3904", "MMBT3904", "NPN, complement MMBT3906"),
            ("MMBT3904", "MMBT3904LT1G", "MMBT3904-7-F"), ("BC847C", "BC847C,215", "BC847B NPN"), ("AO3400A", "AO3400A", "like AO3401A"), ("LM358", "LM358DR", "LM358DT op amp"),
            ("BQ24073", "BQ24073RGTR", "BQ24074 (4.4 V OUT) sibling with TD instead of ITERM"), ("USB", "USB4105-GF-A", "USB2.0 Type-C"), ("2N7002", "2N7002", "SOT-23 MOSFET"),
            ("TPS54331", "TPS54331DR", "buck TPS54331 3A"), ("10k", "RC0603FR-0710KL", "RC0402 series")):
        assert not _hold(designator="U1", value=value, mpn=mpn, description=desc), (mpn, desc, _hold(designator="U1", value=value, mpn=mpn, description=desc))


# ------------------------------------------------------------------ 5: an order code that says the value in clear

def test_a_distributors_short_number_of_another_value_is_held():
    for value, head, code, both in (
            ("47R", "Digikey PN", "311-10.0KHRCT-ND", "10kΩ"), ("47R", "Digikey PN", "P10.0KHCT-ND", "10kΩ"), ("47R", "Digikey PN", "541-10.0KHCT-ND", "10kΩ"),
            ("47R", "Digikey PN", "RHM10.0KHCT-ND", "10kΩ"), ("47R", "Mouser", "71-CRCW0402-10K-E3", "10kΩ"), ("47R", "Mouser", "652-CR0603FX-1002ELF", "10kΩ"),
            ("1M", "Digikey PN", "311-100KLRTR-ND", "100kΩ"), ("10k", "Digikey PN", "P0.0JCT-ND", "0Ω"), ("4.7k", "Digikey", "311-47.0KHRDKR-ND", "47kΩ"),
            ("100k", "Digikey", "311-100HRCT-ND", "100Ω")):
        hold = _hold(designator="R1", value=value, footprint="R_0603_1608Metric", other_cells=f"{head}: {code} | Price: 0.10")
        assert value in hold and both in hold and "one of the two is wrong" in hold, (value, code, hold)
    for value, code in (("10k", "311-10.0KHRCT-ND"), ("10K 1%", "P10.0KHCT-ND"), ("0R", "P0.0JCT-ND"), ("0", "311-0.0ERTR-ND"), ("1M", "311-1.00MLRCT-ND"), ("100", "P100LCT-ND"),
                        ("5k6", "P5.60KLCT-ND"), ("0.02R", "P0.02BVCT-ND"), ("10k", "71-CRCW0402-10K-E3"), ("10k", "652-CR0603FX-1002ELF"), ("1k", "71-CRCW0402-1.0K-E3"),
                        ("16.23k", "P16.2KHCT-ND"), ("47R", "311-1088-1-ND"), ("47R", "296-1395-5-ND"), ("", "311-10.0KHRCT-ND"), ("TBD", "311-10.0KHRCT-ND")):
        assert not _hold(designator="R1", value=value, footprint="R_0603_1608Metric", other_cells=f"Digikey PN: {code}"), (value, code)
    assert not _hold(designator="C1", value="100nF", footprint="C_0603_1608Metric", other_cells="Digikey PN: 311-10.0KHRCT-ND")    # (read on R lines only)
    for value, mpn, head, code, said in (                         # beside a part number of the line's own that the codes read
            ("47R", "RC0603FR-0747RL", "Digikey PN", "311-10.0KHRCT-ND", "10kΩ, not 47Ω"), ("10k", "RC0603FR-0710KL", "Mouser", "603-RC0603FR-0747KL", "47kΩ, not 10kΩ"),
            ("", "RC0603FR-0710KL", "Digikey PN", "P47.0KHCT-ND", "47kΩ, not 10kΩ"), ("10k", "RC0603FR-0710KL", "Digikey PN", "RMCF0805FT10K0CT-ND", "an 0805, not the 0603")):
        assert said in _hold(designator="R1", value=value, mpn=mpn, footprint="R_0603_1608Metric", other_cells=f"{head}: {code}"), (value, mpn, code)
    for code in ("311-10.0KHRCT-ND", "RMCF0603FT10K0CT-ND", "YAG3063CT-ND", "603-RC0603FR-0710KL", "71-CRCW0603-10K-E3", "CRCW080510K0FKEA"):    # (a second maker's size is its own)
        assert not _hold(designator="R1", value="10k", mpn="RC0603FR-0710KL", footprint="R_0603_1608Metric", other_cells=f"Digikey PN: {code}"), code


# ------------------------------------------------------------------ 6: 1 mF on a small chip, values written out in words

def test_a_millifarad_on_a_small_chip_is_held():
    for value, land in (("1mF", "Capacitor_SMD:C_0805_2012Metric"), ("10mF", "Capacitor_SMD:C_0603_1608Metric"), ("1000uF", "C0402"), ("2.2 mF", "0805")):
        hold = _hold(designator="C1, C2", value=value, footprint=land)
        assert value in hold and "uF" in hold and "capacitor" in hold and "one of the two is wrong" in hold, (value, land, hold)
    assert "1000uF" in _hold(designator="C1", value="1mF", description="CAP CER 0603")                # the size is in the description
    for ref, value, land in (("C1", "1mF", "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm"), ("C1", "1mF", "Capacitor_SMD:C_1210_3225Metric"), ("C1", "1uF", "C_0805_2012Metric"),
                             ("C1", "100uF", "C_0805_2012Metric"), ("C1", "1000", "C_0603_1608Metric"), ("C1", "1000pF", "C_0402_1005Metric"), ("C1", "1mF", ""),
                             ("R1", "1m", "R_0805_2012Metric"), ("L1", "1mH", "L_0805_2012Metric"), ("C1", "0.1mF", "C_0805_2012Metric")):
        assert not _hold(designator=ref, value=value, footprint=land), (ref, value, land)


def test_a_value_the_description_writes_out_is_compared():
    clash = lambda cat, value, desc: L.value_clash({"folder": f"Components/{cat}", "parameters": [{"name": "Value", "value": value}]}, {"description": desc}, {}) or ""
    for cat, value, desc in (("Resistors", "200K", "RESISTOR, 10 KILO OHM"), ("Resistors", "200K", "Res 1 Meg"), ("Resistors", "1k", "RES 4.7 megohm 0603"), ("Resistors", "4k7", "10 kilo-ohms resistor"),
                             ("Capacitors", "1uF", "CAP CER 104 50V"), ("Capacitors", "1uF", "0.47 microfarad"), ("Capacitors", "1uF", "Ceramic capacitor 105 pF 0603"),
                             ("Capacitors", "10nF", "MLCC 104 X7R 0402"), ("Capacitors", "10nF", "Capacitor, ceramic, 0603 X7R 50V 104 K"), ("Capacitors", "10uF", "CAP 4.7 MFD 16V"), ("Capacitors", "1nF", "47 picofarads"), ("Inductors", "1uH", "10 microhenry coil")):
        assert value in clash(cat, value, desc) and "another value" in clash(cat, value, desc), (value, desc)
    for cat, value, desc in (("Resistors", "10k", "RESISTOR, 10 KILO OHM"), ("Resistors", "1M", "Res 1 Meg"), ("Resistors", "10k", "Resistor array, 1 Megabit"), ("Capacitors", "0.1uF", "CAP CER 104 50V"),
                             ("Capacitors", "100n", "MLCC 104 X7R 0402"), ("Capacitors", "0.47uF", "0.47 microfarad"), ("Capacitors", "100uF", "CAP ALUM 105 C 25V"), ("Capacitors", "100uF", "CAP ALU 20% 25V 105 °C"),
                             ("Capacitors", "4.7uF", "Capacitor 471 hours tested"), ("Capacitors", "10uF", "CAP 220 V AC"), ("Capacitors", "1uF", "for filter 104"), ("Inductors", "10uH", "10 microhenry coil"),
                             ("Capacitors", "22pF", "capacitor, 220 pieces"), ("Capacitors", "0.1uF", "Ceramic capacitor X7R -55 to 125")):
        assert not clash(cat, value, desc), (value, desc, clash(cat, value, desc))


def test_a_tantalum_number_on_cp1_ends_no_run():
    """CP1, TC1, EC1 and CT1 are places for a capacitor with a + side, as C1 is: its number is compared there and fills an empty Value
    (KeyError 'CP' ended the whole run)."""
    for ref in ("C1", "CP1", "TC1", "EC1", "CT1", "CP1, CP2"):
        assert not _hold(designator=ref, value="100uF", mpn="T491D107K010AT"), ref
        assert "100uF" in _hold(designator=ref, value="10uF", mpn="T491D107K010AT"), ref
        line = {"designator": ref, "value": "", "mpn": "T491D107K010AT"}
        assert MD.fill_lines([line]) == 1 and line["value"] == "100uF", line
    for ref, value in (("R1", "10k"), ("LED1", "BLUE")):
        assert "capacitor" in _hold(designator=ref, value=value, mpn="T491D107K010AT"), ref


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1222_mpn"]))
