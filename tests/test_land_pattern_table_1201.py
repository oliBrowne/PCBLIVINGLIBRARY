"""A land-pattern table is not a dimension table of the part.

MCP test 2026-12-01: ATECC608A-TNGTLSS-G (SOIC-8) was read right, lead span E 6.00 mm, and rejected anyway. Microchip's
RECOMMENDED LAND PATTERN table on p77 prints "Contact Pitch  E  1.27 BSC" beside C, X1 and Y1; dim_tables read it as
package dimensions, so the check said the lead span disagreed with "the table" (1.27 mm). The tables below are what
pdfplumber returns for p76 and p77."""
from ecadlib import ds_route as DR

PACKAGE = [[None, "MILLIMETERS", None, None], [None, "MIN", "NOM", "MAX"], ["N", "8", None, None],
           ["e", "1.27 BSC", None, None], ["A", "-", "-", "1.75"], ["A1", "0.10", "-", "0.25"],
           ["E", "6.00 BSC", None, None], ["E1", "3.90 BSC", None, None], ["D", "4.90 BSC", None, None],
           ["L", "0.40", "-", "1.27"], ["b", "0.31", "-", "0.51"]]
LAND = [["Units", None, "MILLIMETERS", None, None], ["Dimension Limits", None, "MIN", "NOM", "MAX"],
        ["Contact Pitch", "E", "1.27 BSC", None, None], ["Contact Pad Spacing", "C", "", "5.40", ""],
        ["Contact Pad Width (X8)", "X1", "", "", "0.60"], ["Contact Pad Length (X8)", "Y1", "", "", "1.55"]]
# A Microchip DFN's package table names its rows "Contact Width" and "Exposed Pad Width": still the part's own.
DFN = [["Units", None, "MILLIMETERS", None, None], ["Dimension Limits", None, "MIN", "NOM", "MAX"],
       ["Number of Pins", "N", "8", None, None], ["Pitch", "e", "0.50 BSC", None, None],
       ["Overall Length", "D", "2.00 BSC", None, None], ["Overall Width", "E", "3.00 BSC", None, None],
       ["Exposed Pad Width", "E2", "1.20", "1.30", "1.40"], ["Contact Width", "b", "0.20", "0.25", "0.30"],
       ["Contact Length", "L", "0.30", "0.40", "0.50"], ["Contact-to-Exposed Pad", "K", "0.20", "-", "-"]]


def test_the_land_pattern_table_is_not_read_as_package_dimensions():
    assert DR._dim_table(LAND, "mm") is None


def test_the_package_tables_beside_it_still_are():
    soic = DR._dim_table(PACKAGE, None)
    assert soic and soic["rows"]["E"]["min"] == 6.0 and soic["rows"]["e"]["min"] == 1.27
    dfn = DR._dim_table(DFN, None)
    assert dfn and dfn["rows"]["b"] == {"min": 0.2, "nom": 0.25, "max": 0.3, "span": False}
    assert dfn["rows"]["E"]["min"] == 3.0
