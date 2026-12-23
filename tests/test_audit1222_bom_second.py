"""Audit 2026-12-22, fourth look at the parts list checks: right lines the last round held, and wrong ones beside the closed holes.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1222_bom_second"""
from ecadlib import bom_triage as T, librarian as L
from tests.fixtures_lite import lite
from tests.test_audit1221_bom_values import C, R
from tests.test_audit1221_line_match import _hold
from tests.test_audit1222_cols import _asks, _cells, _part, _read
from tests.test_audit1222_mpn import _cell

R603, C603, C1206 = "Resistor_SMD:R_0603_1608Metric", "Capacitor_SMD:C_0603_1608Metric", "Capacitor_SMD:C_1206_3216Metric"


@lite
def test_1_a_column_whose_title_has_no_latin_letter_is_read(tmp_path):
    for title in ("Type", "\u7c7b\u578b", "\u79cd\u7c7b", "\u0422\u0438\u043f", "\u041e\u043f\u0438\u0441\u0430\u043d\u0438\u0435"):
        status, why, *_ = _part(tmp_path, "C1", "10uF", C1206, **{title: "Tantalum"})
        assert status == "held" and "Tantalum" in why, (title, status, why)
    for title in ("Voltage", "\u8010\u538b", "\u7535\u538b", "\u041d\u0430\u043f\u0440\u044f\u0436\u0435\u043d\u0438\u0435"):
        status, why, *_ = _part(tmp_path, "C1", "100nF", C603, "GRM188R71C104KA01D", **{title: "50V"})
        assert status == "held" and "50 V" in why and "16 V" in why, (title, status, why)
    lines, m = _read(tmp_path, "\u4f4d\u53f7|\u53c2\u6570|\u5c01\u88c5|\u7c7b\u578b|\u8010\u538b", "C1|10uF|C1206|\u94bd\u7535\u5bb9|50V")
    assert "\u94bd\u7535\u5bb9" in lines[0]["other_cells"] and "\u8010\u538b" in T.columns_note(lines, m), (lines, m)
    assert not _read(tmp_path, "Designator|Value|Footprint||#", "R1|10k|0603|x|1")[0][0].get("other_cells")              # no title at all, a count


def test_2_a_lead_time_a_stock_or_the_boards_supply_is_no_rating_of_the_part():
    r, c = "RC0603FR-0710KL", "GRM188R71C104KA01D"
    for title, cell in (("Lead Time", "12W"), ("Leadtime", "8 W"), ("LT", "20W"), ("Stock", "10W"), ("MOQ", "1W"), ("Date code", "2235W"), ("Application", "5W"), ("Product", "12W"),
                        ("Power", "3.3"), ("Power", "5"), ("Power", "12"), ("Power", "100"), ("Power", "63")):
        assert not _asks("R", "10k", r, land=R, **{title: cell}), (title, cell)
    for title in ("Supply", "Application", "Product", "Variant", "Board", "Project", "Used on", "Purpose", "Domain", "Location"):
        assert not _asks("C", "100nF", c, land=C, **{title: "24V"}), title
    for title, cell in (("Power", "1W"), ("Power", "1"), ("Power", "1/4"), ("Power", "0.25"), ("Power", "250"), ("Power (W)", "5"), ("Notes", "must be 1W"), ("Spec", "1W"), ("Remarks", "1W")):
        assert " W " in _asks("R", "10k", r, land=R, **{title: cell}), (title, cell)
    for title in ("Notes", "Remarks", "Spec", "Comments", "Rating", "Parameter 3", "\u8010\u538b"):
        assert "50 V" in _asks("C", "100nF", c, land=C, **{title: "50V"}), title


def test_3_the_network_or_array_a_plain_part_works_in_is_not_the_part():
    for title in ("Function", "Usage", "Purpose", "Used for", "Remarks", "Notes"):
        for cell in ("RC network", "Feedback network", "Snubber network", "termination network", "LED array", "Mic array", "Ethernet network", "WiFi / Network"):
            assert not _cells("R", title, cell) and not _cells("C", title, cell), (title, cell)
    assert not _cells("R", "Function", "Network") and not _cells("R", "Usage", "Array")
    for title in ("Remarks", "Notes", "Product", "Info", "Function"):
        for cell in ("resistor array", "Resistor Network 4x", "4x 10k network", "chip resistor array", "res. network", "NTC", "Widerstandsnetzwerk",
                     "8-pin resistor network", "9-pin SIP network", "termination resistor network", "quad resistor array", "bussed network", "10k x4 array"):
            assert _cells("R", title, cell), (title, cell)
    assert _cells("R", "Remarks", "Array") and _cells("C", "Info", "capacitor array")


@lite
def test_4_a_stated_second_choice_for_one_place_is_no_second_part(tmp_path):
    for cell in ("MMBT2222A or MMBT3904", "MMBT3904 / MMBT2222A", "MMBT3904 alt: MMBT2222A", "AO3400A / AO3402", "AO3401A or AO3407A", "BC847C / BC848C"):
        mpn, hold, note = _cell(cell, "Q1", tmp_path)
        assert mpn == cell.split()[0] and not hold and "alternates" in note, (cell, hold, note)
    for cell in ("MMBT3904 / MMBT3906", "AO3400A / AO3401A", "BC847 or BC857", "AMS1117-3.3 / AMS1117-5.0", "LM358DR or LM393DR", "BAT54S / BAT54C"):
        hold = _cell(cell, "Q1", tmp_path)[1]
        assert "lists different parts" in hold and "own BOM line" not in hold, (cell, hold)                    # one place: there is no second line to give
    assert "own BOM line" in _cell("MMBT3904, MMBT2222A", "Q1, Q2", tmp_path)[1] and "own BOM line" in _cell("MMBT3904 / MMBT2222A", "Q1, Q2", tmp_path)[1]


def test_5_a_crystals_size_code_is_read_as_it_is_written():
    item = {"folder": "Components/Crystals", "parameters": [{"name": "Manufacturer Part Number", "value": "ABM8-16.000MHZ-B2-T"}]}
    st = {"footprint": {"source": "kicad:Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm"}}
    clash = lambda cell: L.package_clash(st, item, {"designator": "Y1", "value": "16MHz", "other_cells": f"Package: {cell}"}, {}, "Y") or ""
    assert not clash("3225") and not clash("SMD3225-4P") and "2x1.6 mm" in clash("2016") and "1.2x1 mm" in clash("1210"), [clash(x) for x in ("3225", "2016", "1210")]


def test_6_the_power_a_line_asks_for_is_compared_with_a_distributors_number_too():
    for cells in ({"mpn": "RC0603FR-0710KL-ND"}, {"Digikey PN": "RC0603FR-0710KL-ND"}, {"Mouser PN": "603-RC0603FR-0710KL"}):
        mpn = cells.pop("mpn", "")
        assert "0.25 W" in _asks("R", "10k", mpn, land=R, Power="0.25W", **cells) and not _asks("R", "10k", mpn, land=R, Power="0.1W", **cells), (mpn, cells)


def test_7_sot23_in_a_second_package_column_is_the_family_beside_a_land_of_more_leads():
    def clash(land, cell, kind="U"):
        item = {"folder": "Components/Integrated Circuits", "parameters": [{"name": "Manufacturer Part Number", "value": "USBLC6-2SC6"}]}
        return L.package_clash({"footprint": {"source": f"kicad:Package_TO_SOT_SMD:{land}"}}, item, {"designator": "U2", "value": "USBLC6-2SC6", "other_cells": f"Package: {cell}"}, {}, kind) or ""
    assert not clash("SOT-23-6", "SOT-23") and not clash("SOT-23-5", "SOT23") and not clash("SOT-23-6", "SOT-23-6")
    assert clash("SOT-23-6", "SOT-23-5") and clash("SOT-23-6", "SOIC-8") and clash("SOT-23-6", "SOT-223") and clash("SOT-23-6", "SOT-23-3")


@lite
def test_8_a_line_whose_own_cells_name_two_values_is_held(tmp_path):
    yageo, murata = "RC0603FR-0710KL", "GRM188R71C104KA01D"
    for mpn in (yageo, ""):
        for title in ("Resistance", "Nominal Value", "Ohm", "Name", "Value 2", "Comment"):
            status, why, *_ = _part(tmp_path, "R1", "10k", R603, mpn, **{title: "100k"})
            assert status == "held" and "names more than one value" in why and "100k" in why, (title, mpn, status, why)
        for title, cell in (("Resistance (Ohms)", "100000"), ("Resistance [k\u03a9]", "100"), ("R / Ohm", "10"), ("Spec", "100k 1%"), ("Parameters", "0603 100k 0.1W")):
            status, why, *_ = _part(tmp_path, "R1", "10k", R603, mpn, **{title: cell})
            assert status == "held" and "names more than one value" in why and cell in why, (title, mpn, status, why)
        for title, cell in (("Resistance", "10k"), ("Resistance", "10000"), ("Resistance", "10.1k"), ("Resistance (kOhm)", "10"), ("Name", "10K"),
                            ("Resistance (Ohms)", "10000"), ("R / Ohm", "10000"), ("Spec", "10k 1% 0603"), ("Spec", "50 ppm/K"), ("ESR (mOhm)", "50"), ("Load (pF)", "12"),
                            ("Max Value", "12k"), ("Calculated", "9.1k"), ("Total resistance", "20k"), ("Old Resistance", "100k"), ("Alternate", "100k"),
                            ("Load", "4k7"), ("Net", "4k7"), ("Function", "4k7"), ("Options", "100k")):      # another value than the part's, and says so
            status, why, *_ = _part(tmp_path, "R1", "10k", R603, mpn, **{title: cell})
            assert status == "ready", (title, cell, mpn, why)
    for mpn in (murata, ""):
        status, why, *_ = _part(tmp_path, "C1", "100nF", C603, mpn, Capacitance="1uF")
        assert status == "held" and "names more than one value" in why, (mpn, status, why)
        assert _part(tmp_path, "C1", "100nF", C603, mpn, Capacitance="0.1uF")[0] == "ready"
        for title, cell, want in (("Capacitance (uF)", "0.1", "ready"), ("Capacitance (pF)", "100000", "ready"), ("C [nF]", "100", "ready"), ("Capacitance (uF)", "1", "held"),
                                  ("C [nF]", "10", "held"), ("ESR (Ohm)", "0.05", "ready")):
            assert _part(tmp_path, "C1", "100nF", C603, mpn, **{title: cell})[0] == want, (title, cell, mpn)
    for title, value, other, cell, want in (("Value (kOhm)", "10", "Resistance", "10k", ""), ("Value (kOhm)", "10", "Resistance", "100k", "names more than one value"),
                                            ("Value (k)", "4.7", "Spec", "4k7 1%", "")):
        lines, _ = _read(tmp_path, f"Designator|{title}|Footprint|MPN|{other}", f"R1|{value}|0603||{cell}")
        assert (want in lines[0].get("bom_hold", "")) if want else "bom_hold" not in lines[0], (title, value, other, cell, lines)
    assert _part(tmp_path, "C1", "100nF", C603, murata, Resistance="10k")[0] == "ready"                  # another kind of value: its ESR column, a filter's R


@lite
def test_9_a_second_part_number_or_size_of_the_line_is_compared(tmp_path):
    yageo = "RC0603FR-0710KL"
    for title in ("Supplier Part Number", "Description", "Order code", "Source", "Supplier Link"):
        status, why, *_ = _part(tmp_path, "R1", "", R603, yageo, **{title: "RC0603FR-07100KL"})        # one number against the other
        assert status == "held" and "100k" in why, (title, status, why)
        assert _part(tmp_path, "R1", "", R603, yageo, **{title: yageo})[0] == "ready", title
        status, why, *_ = _part(tmp_path, "R1", "10k", R603, yageo, **{title: "RC0603FR-07100KL"})      # the Value is the number's: two of three
        assert status == ("held" if title == "Description" else "ready"), (title, why)                   # (the library would call the 10k part so)
    for title, cell in (("Alternate part", "RC0603FR-07100KL"), ("Supplier Part Number", "RMCF0805FT10K0"), ("2nd source", "CRCW0402100KFKED")):    # (its maker's own size)
        assert _part(tmp_path, "R1", "", R603, yageo, **{title: cell})[0] == "ready", (title, cell)
    # 28ecf27aaf: a price list whose 'Source' is where the price of a like part was seen
    assert _part(tmp_path, "R1", "", R603, yageo, Description="Resistor 10k 1 % 0603", Source="DigiKey DE (RC0603FR-07100KL)")[0] == "ready"
    for title in ("Body", "Format", "Form factor", "Obudowa", "\u5c3a\u5bf8", "Housing"):
        status, why, *_ = _part(tmp_path, "R1", "10k", R603, yageo, **{title: "0805"})
        assert status == "held" and "0805" in why, (title, status, why)
        for same in ("0603", "1.6x0.8mm", "SMD"):
            assert _part(tmp_path, "R1", "10k", R603, yageo, **{title: same})[0] == "ready", (title, same)


def test_10_a_column_that_describes_the_part_is_read_for_ratings():
    yageo, murata = "RC0603FR-0710KL", "GRM188R71C104KA01D"                                                      # 0.1 W, 16 V X7R
    for title in ("Details", "Specification", "Parameters", "Attributes"):
        for cell in ("RES 10K 1W 1%", "SMD resistor 10k 0.5W", "10k \u00bdW"):
            assert "worse than the line asks for" in _asks("R", "10k", yageo, land=R, **{title: cell}), (title, cell)
        assert "50 V" in _asks("C", "100nF", murata, land=C, **{title: "CAP CER 100nF 50V X7R"}), title
        for cell in ("RES 10K 0.1W 1%", "10 kOhm / 1/10W / 0603", "resistor for the 5W LED"):
            assert not _asks("R", "10k", yageo, land=R, **{title: cell}), (title, cell)
        assert not _asks("C", "100nF", murata, land=C, **{title: "100nF / 16V / X7R"}), title
    for title in ("Project details", "Board specification", "Input parameters", "Location details"):
        assert not _asks("C", "100nF", murata, land=C, **{title: "24V"}), title
    assert "0.5 W" in _asks("R", "10k", yageo, land=R, Power="\u00bdW") and not _asks("R", "10k", yageo, land=R, Power="\u2152W")


@lite
def test_11_a_type_or_series_says_what_a_line_without_a_number_is_in_any_language(tmp_path):
    for title, cell in (("Series", "TAJ"), ("Series", "T491"), ("\u7c7b\u578b", "\u94bd\u7535\u5bb9"), ("\u0422\u0438\u043f", "\u0442\u0430\u043d\u0442\u0430\u043b\u043e\u0432\u044b\u0439"), ("\u79cd\u7c7b", "\u30bf\u30f3\u30bf\u30eb")):
        assert _part(tmp_path, "C1", "10uF", C1206, **{title: cell})[0] == "held", (title, cell)
    for title, cell in (("Series", "GRM"), ("Series", "CC"), ("\u7c7b\u578b", "\u9676\u74f7\u7535\u5bb9")):
        assert _part(tmp_path, "C1", "10uF", C1206, **{title: cell})[0] == "ready", (title, cell)
    for title, cell in (("\u7c7b\u578b", "\u70ed\u654f\u7535\u963b"), ("\u0422\u0438\u043f", "NTC")):
        assert _part(tmp_path, "R1", "10k", R603, **{title: cell})[0] == "held", (title, cell)
    assert _part(tmp_path, "R1", "10k", R603, **{"\u7c7b\u578b": "\u8d34\u7247\u7535\u963b"})[0] == "ready"


def _said(ref, value, mpn):
    from ecadlib import mpn_decode as MD
    line = {"designator": ref, "value": value, "mpn": mpn}
    MD.fill_lines([line])
    return line.get("bom_hold", "")


def test_12_a_regulators_or_zeners_voltage_in_the_value_is_its_numbers():
    for ref, value, mpn, volts in (("U1", "3.3V", "AMS1117-5.0", "5V"), ("U1", "LDO 3.3V 1A", "AMS1117-5.0", "5V"), ("U3", "LDO3V3", "AP2112K-1.8TRG1", "1.8V"),
                                   ("D1", "5V1", "BZT52C3V3-7-F", "3.3V"), ("D1", "ZENER5V1", "BZT52C3V3-7-F", "3.3V"), ("VR1", "5V DC", "LM1117MP-3.3/NOPB", "3.3V"),
                                   ("U1", "1117-5.0", "AMS1117-3.3", "3.3V"), ("U1", "AMS1117 5V", "AMS1117-3.3", "3.3V"), ("U1", "12V to 5V", "LM2596S-3.3", "3.3V")):
        assert f"is {volts} by its series code" in _said(ref, value, mpn), (value, mpn, _said(ref, value, mpn))
    for ref, value, mpn in (("U1", "3.3V", "AMS1117-3.3"), ("U1", "3V3 LDO", "AP2112K-3.3TRG1"), ("D1", "5.1V", "BZT52C5V1-7-F"), ("D1", "5V", "PESD5V0S1BA,115"),
                            ("D1", "ZENER5V1", "BZT52C5V1-7-F"), ("U1", "LDO33", "AMS1117-3.3"), ("U1", "12V to 3.3V", "LM2596S-3.3"), ("J1", "12V", "S2B-PH-2.0"),
                            ("U1", "AMS1117", "AMS1117-5.0"), ("D1", "40V", "1N5819HW-7-F"), ("U1", "", "AMS1117-5.0"),
                            ("U1", "1117-3V3", "AMS1117-3.3"), ("U1", "5V 0.5A", "R-78E5.0-0.5"), ("U1", "3.3V", "R-78B3.3-1.5"), ("D1", "ESD 3.3V", "PESD5V0S1BA")):
        assert not _said(ref, value, mpn), (value, mpn, _said(ref, value, mpn))
    assert "is a 12V TVS" in _said("D1", "TVS24", "SMAJ12A") and not _said("D1", "TVS24", "SMAJ24A")


def test_12_a_zeners_whole_volts_its_jedec_type_and_a_bare_figure_are_read_too():
    """Zeners with whole volts, 1N47xx and MMSZ52xx types and '5.0' with no unit came through with any Value beside them (2,037 made-up
    lines, 2026-12-23)."""
    says = lambda ref, value, mpn, desc="": _hold(designator=ref, value=value, mpn=mpn, description=desc)
    for ref, value, mpn, volts in (("D1", "5.1V", "ZMM18", 18), ("D1", "5V1", "BZX84C12", 12), ("D1", "3.3", "BZT52C12-7-F", 12), ("ZD1", "15V", "MM3Z16VT1G", 16),
                                   ("D1", "10V", "BZV55-C33", 33), ("D1", "12V", "1N4733A", 5.1), ("DZ1", "5.1V", "MMSZ5242BT1G", 12), ("CR1", "15V", "BZT52H-C18,115", 18),
                                   ("D1", "3V3", "SZMM3Z5V1T1G", 5.1), ("D1", "24V", "ZMM55-C12", 12), ("U3", "5.0", "AMS1117-3.3", 3.3), ("LDO1", "5V", "AMS1117-3.3", 3.3)):
        assert f"is {volts:g}V by its series code" in says(ref, value, mpn), (value, mpn, says(ref, value, mpn))
    for value, mpn in (("18V", "ZMM18"), ("BZX84C39", "BZX84C39"), ("10V (BZT52C10S)", "BZT52C10S"), ("MM3Z16V", "MM3Z16VT1G"), ("3.3V", "BZT52C3V3T-7"), ("6.2", "1N4735A"), ("5V", "1N4733ATR"),
                       ("12V", "MMSZ5242B-7-F"), ("D_Zener", "BZX84C15VLYFHT116"), ("15V 0.5W", "MMSZ5245B"), ("ZMM", "ZMM55"), ("9.1V", "MMSZ4702T1G"), ("5.0V", "PESD5V0S1BA,115")):
        assert not says("D1", value, mpn), (value, mpn, says("D1", value, mpn))
    for desc, mpn, volts in (("DIODE ZENER 5.1V 500mW", "ZMM18", 18), ("DIODE ZENER 5.1V 250mW", "BZX84C12", 12), ("Zener diode, 5V1", "1N4742A", 12), ("15V Zener", "BZT52C5V1-7-F", 5.1)):
        assert f"is {volts:g}V by its series code" in says("D1", "", mpn, desc) and desc in says("D1", "", mpn, desc), (desc, mpn, says("D1", "", mpn, desc))
    for desc, mpn in (("MMSZ5254BT1G Zener Diode, 27V 5% 500 mW SMT 2-Pin SOD-123", "MMSZ5254BT1G"), ("19.1v Zener Diode", "BZT52H-C18,115"), ("Zener Diodes 350mW 11.4V~12.7V 100nA@8V SOT-23", "BZX84C12"),
                      ("Clamps Q7 Vgs <= 10V (SOD-323 Preferred)", "BZT52C10S"), ("12 V zener in SOD-123 (Q3 gate clamp)", "BZT52C12-G RHG"), ("MMSZ5245B - Zener voltage 15 V", "MMSZ5245B")):
        assert not says("D1", "", mpn, desc), (desc, mpn, says("D1", "", mpn, desc))
    short = says("U1", "AMS1117-3.3", "AMS1117")
    assert "AMS1117-3.3 names the 3.3V version" in short and "the part number AMS1117 none" in short, short
    assert not says("U1", "AMS1117-ADJ", "AMS1117") and not says("U1", "AMS1117-3.3", "AMS1117-3.3")


def test_13_a_kind_of_part_with_its_count_is_no_second_part_number():
    for ref, value, mpn in (("J5", "HDR26", "DF11-26DP-2DS(52)"), ("J1", "RJ45", "HR911105A"), ("J1", "DB9", "5747840-4"), ("TH1", "NTC10K", "NCP18XH103F03RB"),
                            ("SW1", "SW4", "B3FS-1000P"), ("J2", "CONN4", "B4B-XH-A"), ("F1", "PTC500", "MF-MSMF050-2")):
        assert not _said(ref, value, mpn), (value, mpn, _said(ref, value, mpn))
    for ref, value, mpn in (("U1", "REG1117", "LM393DR"), ("U1", "REG104", "AMS1117-3.3"), ("U2", "TVS3301", "TPD2E2U06DCKR"), ("Q1", "AO3400A", "SI2318CDS-T1-GE3")):
        assert "two different parts" in _said(ref, value, mpn), (value, mpn)


def test_14_panasonics_erj_12s_is_a_2010():
    from ecadlib import mpn_decode as MD
    assert MD.decode("ERJ-12SF48R7U")["size"] == "2010" and MD.decode("ERJ-12ZYJ103U")["size"] == "2010"
    assert MD.decode("ERJ-12YJ103U")["size"] == "1812"


def test_15_the_short_name_of_a_sister_part_is_another_part():
    for ref, value, mpn in (("U1", "7805", "AMS1117-5.0"), ("Q1", "3906", "MMBT3904LT1G"), ("T1", "857", "BC847B"), ("D1", "4007", "1N4148W"), ("U1", "2803", "ULN2003ADR"),
                            ("D1", "BAT54", "BAT54A"), ("D1", "BAT54", "BAT54SLT1G"), ("D1", "BAT54C", "BAT54LT1G"), ("D1", "BAS40", "BAS40-04"), ("D1", "BAS70", "BAS70-06W"),
                            ("Q1", "2N7002DW", "2N7002"), ("Q1", "2N7002", "2N7002DW-7-F"), ("Q1", "MMBT3904", "MMBT3904DW1T1G"), ("Q1", "BC847", "BC847BS,115"), ("Q1", "BC847BPN", "BC847B")):
        assert "two different parts" in _said(ref, value, mpn), (value, mpn, _said(ref, value, mpn))
    for ref, value, mpn in (("U1", "7805", "L7805CV"), ("U1", "7805", "L78M05CDT-TR"), ("U1", "1117", "AMS1117-3.3"), ("Q1", "3904", "MMBT3904LT1G"), ("Q1", "7002", "2N7002-7-F"),
                            ("D1", "4148", "LL4148-GS08"), ("D1", "4007", "M7"), ("D1", "5050", "WS2812B"), ("U1", "555", "NE555DR"), ("U1", "3231", "DS3231SN#"), ("J1", "3901", "MOLEX2023"),
                            ("D1", "BAT54", "BAT54XV2T1G"), ("D1", "BAT54", "BAT54WS-7-F"), ("D1", "BAT54C", "BAT54CLT1G"), ("D1", "BAS21", "BAS21-03W"), ("D1", "BAS40-04", "BAS4004"),
                            ("Q1", "2N7002", "2N7002K-T1-GE3"), ("Q1", "2N7002DW", "2N7002DW-7-F"), ("Q1", "BC847", "BC847BW,115"), ("Q1", "BC847BS", "BC847BS,115"), ("U1", "SN74HC595", "SN74HC595DW")):
        assert not _said(ref, value, mpn), (value, mpn, _said(ref, value, mpn))


@lite
def test_16_two_part_numbers_of_which_one_is_two_in_a_package(tmp_path):
    for cell in ("2N7002, 2N7002DW", "BC847, BC847S", "BAT54 / BAT54S"):
        assert "are two parts" in _read(tmp_path, "Designator|Footprint|MPN", f"Q1|SOT-23|{cell}")[0][0].get("bom_hold", ""), cell
    for cell in ("2N7002, 2N7002K", "BC847B, BC847C", "BAT54S / BAT54SLT1G"):
        assert not _read(tmp_path, "Designator|Footprint|MPN", f"Q1|SOT-23|{cell}")[0][0].get("bom_hold"), cell


def test_17_a_coils_plain_code_counts_microhenry():
    from ecadlib.mpn_decode import code_clash
    for value, mpn in (("10nH", "SRN4018-100M"), ("22nH", "NR4018T220M"), ("47nH", "VLS5045EX-470M")):
        assert "one of the two is wrong" in code_clash(mpn, value, "Inductors"), (value, mpn)
    for value, mpn in (("10uH", "SRN4018-100M"), ("10nH", "0805CS-100XJBC"), ("6.8nH", "B82496C3689J"), ("10uH", "XAL6060-103MEB"), ("1uH", "PA4332.102NLT"), ("100nH", "0805CS-101XJBC"),
                       ("10nH", "LQG15HS10NJ02D"), ("6.8uH", "B82464G4682M")):
        assert not code_clash(mpn, value, "Inductors"), (value, mpn, code_clash(mpn, value, "Inductors"))


def test_18_a_hole_a_fiducial_or_a_test_point_has_the_size_its_value_names():
    from ecadlib import mpn_decode as MD
    said = lambda value, land: MD.hole_clash({"value": value, "footprint": land})
    for value, land in (("MountingHole 3.2mm M3", "MountingHole:MountingHole_2.2mm_M2"), ("M2.5", "MountingHole:MountingHole_3.2mm_M3"), ("Fiducial 1mm", "Fiducial:Fiducial_0.5mm_Mask1mm"),
                        ("TestPoint 1.5mm", "TestPoint:TestPoint_Pad_D1.0mm")):
        assert "one of the two is wrong" in said(value, land), (value, land)
    for value, land in (("MountingHole_3.2mm_M3", "MountingHole:MountingHole_3.2mm_M3_DIN965_Pad"), ("MountingHole", "MountingHole:MountingHole_2.2mm_M2"), ("M3", "MountingHole:MountingHole_3.2mm_M3"),
                        ("H 3.2 mm", "MountingHole:MountingHole_3.2mm_M3"), ("Fiducial", "Fiducial:Fiducial_1mm_Mask2mm"), ("TestPoint", "TestPoint:TestPoint_Pad_D1.0mm"),
                        ("M3 screw terminal", "TerminalBlock:TerminalBlock_bornier-2_P5.08mm"), ("", "MountingHole:MountingHole_2.7mm_M2.5")):
        assert not said(value, land), (value, land, said(value, land))


@lite
def test_19_a_list_with_a_column_for_each_kind_of_value(tmp_path):
    from ecadlib import mpn_decode as MD
    lines, m = _read(tmp_path, "Designator|Package|Resistance|Capacitance|Inductance", "R1|0603|10k||", "C1|0603||100nF|", "L1|0603|||2.2uH", "U1|SOIC-8|||")
    assert [x.get("value") or "" for x in lines] == ["10k", "100nF", "2.2uH", ""] and "Capacitance" in T.columns_note(lines, m), (lines, m)
    lines, _ = _read(tmp_path, "Designator|Package|Resistance (kOhm)|Capacitance [\u00b5F]|DCR (Ohm)", "R1|0603|10||", "C1|0603||0.1|", "L1|0603|||0.2")
    assert [x.get("value") or "" for x in lines] == ["10k", "0.1\u00b5F", ""], lines
    lines, _ = _read(tmp_path, "Designator|Package|Capacitance (uF)|MPN", "C1|0603|0.1|CL10B103KB8NNNC", "C2|0603|0.01|CL10B103KB8NNNC", "C3|0603||CL10B103KB8NNNC")
    MD.fill_lines(lines)
    assert "is 10nF" in lines[0].get("bom_hold", "") and not lines[1].get("bom_hold") and lines[2]["value"] == "10nF", lines
    lines, _ = _read(tmp_path, "Designator|Value|Package|Load Capacitance|Insulation Resistance", "Y1|16MHz|3225|10pF|500M", "C1||0603|10pF|500M")
    assert not lines[1].get("value"), lines                          # what a title says about something else fills nothing


@lite
def test_20_not_connected_behind_a_value_is_no_part_of_it(tmp_path):
    lines, _ = _read(tmp_path, "Designator|Value|Package", "C1|10uF / 25V (20%) NC|0805", "C2|0.1uF / 50V (NC)|0603", "R1|10k NC|0603", "K1|5V SPST NC|RELAY", "U1|74LVC1G07 NC|SOT-23-5")
    assert [x["value"] for x in lines] == ["10uF / 25V (20%)", "0.1uF / 50V", "10k", "5V SPST NC", "74LVC1G07 NC"], lines
