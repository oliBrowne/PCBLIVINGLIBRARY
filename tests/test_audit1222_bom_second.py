"""Audit 2026-12-22, fourth look at the parts list checks: right lines the last round held, and wrong ones beside the closed holes.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1222_bom_second"""
from ecadlib import bom_triage as T, librarian as L
from tests.fixtures_lite import lite
from tests.test_audit1221_bom_values import C, R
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
