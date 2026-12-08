"""Which revision of a family datasheet is taken (110-part benchmark 2026-12-07, ICE40HX8K-BG121).

A web search gave the iCE40 family sheet's current revision first. It names the iCE40 family on its first pages and
the orderable part ICE40HX8K-BG121 only in its ordering table on page 46 of 55, so the store refused it ("doesn't
mention"), and Mouser's and DigiKey's copies of it the same way. A 2013 revision that predates the BG121 package was
taken instead: its page 4 says "The iCE40-1K device", which the range rule read as the part numbers ICE40 to ICE41.

The range rule is fixed. Taking a family sheet that names the part only further in was tried and dropped after a
review: a board guide's bill of materials, a selector guide, a migration guide, an application note and a
cross-reference guide all name a part on an ordering-like page, and each was taken as the part's datasheet with
nothing to say so. Such a sheet is still refused when it is one of several links, and read but flagged when it is
the only file (Reader._not_this_part: "unnamed", which holds the part for a check).
"""
import tempfile

from ecadlib import datasheet as D
from tests import test_datasheet_batch as TB
from tests.test_datasheet_downloads import Scripted
from tests.test_ds_route import pdf_lines

FILLER = " Features: low quiescent current, wide input range, thermal shutdown, small package, RoHS compliant."
PART = "ICE40HX8K-BG121"
FAMILY = "iCE40 LP/HX Family Data Sheet. Ultra low power FPGA family for mobile applications." + FILLER


def test_a_density_or_a_voltage_is_no_part_number_range():
    assert D.mentions_part(["The iCE40-1K device is the smallest member of the family." + FILLER], PART) is False
    assert D.mentions_part(["iCE40-12K and larger devices" + FILLER], PART) is False
    assert D.mentions_part(["LM2596-5.0 fixed output version" + FILLER], "LM2595S-5.0") is False
    # a real range still names the parts in it
    assert D.mentions_part(["MAX22201-MAX22207 36V, 3.5A Brushed DC Motor Drivers" + FILLER], "MAX22203ATC+T") is True
    assert D.mentions_part(["AD5272/74 1024-/256-Position digital rheostats" + FILLER], "AD5274BRM") is True
    assert D.mentions_part(["LT1761 THRU LT1763 regulators" + FILLER], "LT1762EMS8") is True


def test_a_range_is_two_part_numbers_alike_the_second_after_the_first():
    for text, part in (("AD5272/74. 1024-/256-Position digital rheostats", "AD5274BRM"),
                       ("ADM2582E-2587E isolated RS-485 transceivers", "ADM2587EBRWZ"),
                       ("MAX3221E-3223E RS-232 transceivers", "MAX3222ECPN")):
        assert D.mentions_part([text + FILLER], part) is True, text
    for text, part in (("LM2596-3.3, LM2596-5.0, LM2596-12 and LM2596-ADJ versions", "LM2595S-5.0"),
                       ("MAX1724-15 output", "MAX1720EUT")):
        assert D.mentions_part([text + FILLER], part) is False, text


def _refused(pdf, part, url="https://docs.maker.example/doc.pdf"):
    with tempfile.TemporaryDirectory() as d:
        st = D.PdfStore(d, Scripted({url: [pdf]}), sleep=lambda s: None)
        try:
            st.fetch(url, mpn=part)
        except D.DatasheetError as e:
            return str(e)
    return None


def test_a_family_sheet_that_names_the_part_only_in_its_ordering_table_is_refused_not_taken():
    pages = [FAMILY] + ["Architecture overview: logic blocks, RAM, PLL." + FILLER] * 5 + \
            ["Ordering Information. Part Number ICE40HX8K-BG121 Grade Commercial." + FILLER]
    pdf = TB.pdf_with(pages)
    why = _refused(pdf, PART, "https://www.latticesemi.com/view_document?document_id=49312")
    assert why and f"doesn't mention {PART}" in why, why
    assert D.Reader._not_this_part(pdf, PART) == ("unnamed", None)           # the only file: read, but flagged


def test_another_parts_sheet_that_lists_the_part_further_in_is_refused():
    # a regulator's sheet lists the inductor to use: the whole part number is on a later page only
    pages = ["TPS62130 3-V to 17-V 3-A Step-Down Converter" + FILLER] * 6 + \
            ["Recommended inductors: SRP4020-2R2M (Bourns), XAL4020-222ME (Coilcraft)." + FILLER]
    pdf = TB.pdf_with(pages)
    why = _refused(pdf, "SRP4020-2R2M", "https://www.ti.com/lit/ds/symlink/tps62130.pdf")
    assert why and "doesn't mention SRP4020-2R2M" in why, why
    assert D.Reader._not_this_part(pdf, "SRP4020-2R2M") == ("unnamed", None)


FILL = ["Typical connection, power-up sequencing and configuration of the device are described in this section.",
        "Each bank has its own supply; unused inputs are tied low through a resistor; see the tables below."]


def _board_guide():
    """An evaluation board's user guide whose cover is a picture: the FPGA in its bill of materials at the back."""
    pages = [[], ["Introduction", "The iCE40HX-8K Breakout Board lets you evaluate the iCE40 LP/HX family of FPGAs."]
             + FILL]
    pages += [["Board layout and jumpers"] + FILL for _ in range(6)]
    return pages + [["Appendix B. Bill of Materials", "Item Qty Reference Part Number Description",
                     "1 1 U1 iCE40HX8K-CT256 FPGA, 7680 LUTs, 256-ball caBGA", "2 1 U2 FT2232HL USB to serial"]]


def _selector_guide():
    pages = [["Low Power FPGA Product Selector Guide 2026", "iCE40 UltraPlus Family, iCE40 LP/HX Family"] + FILL]
    pages += [["iCE40 LP/HX Family overview", "HX8K 7680 BG121 CB132 CT256"] + FILL for _ in range(5)]
    return pages + [["iCE40 LP/HX Family Ordering Part Numbers", "Part Number Density Package Grade",
                     "iCE40HX8K-BG121 8K BG121 Commercial", "iCE40HX8K-CT256 8K CT256 Commercial"]]


def _migration_guide():
    pages = [["STM32F1 Series to GD32F1 Series Migration Guide", "Revision 1.2"] + FILL]
    pages += [["1 Introduction", "This document helps move a design from the STM32F1 series to the GD32F1 series."]
              + FILL for _ in range(6)]
    return pages + [["Table 3. Part number cross reference", "ST part number GigaDevice part number Package",
                     "STM32F103C8T6 GD32F103C8T6 LQFP48"]]


def _cross_reference():
    pages = [["Logic Cross-Reference Guide 2026", "74LVC1G single gates against the SN74LVC1G series"] + FILL]
    pages += [["How to read the tables"] + FILL for _ in range(6)]
    return pages + [["Single-gate logic", "Function Competitor part number Our part number Package",
                     "Inverter SN74LVC1G04DBVR 74LVC1G04GV SOT753"]]


def test_a_guide_or_cross_reference_that_names_the_part_late_is_no_datasheet():
    for what, pages, part in (("board guide", _board_guide(), "ICE40HX8K-CT256"),
                              ("selector guide", _selector_guide(), PART),
                              ("migration guide", _migration_guide(), "STM32F103C8T6"),
                              ("cross-reference", _cross_reference(), "SN74LVC1G04DBVR")):
        pdf = pdf_lines(pages)
        why = _refused(pdf, part)
        assert why and f"doesn't mention {part}" in why, (what, why)
        assert D.Reader._not_this_part(pdf, part) == ("unnamed", None), what
