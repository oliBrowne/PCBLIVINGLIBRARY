"""Which revision of a family datasheet is taken (110-part benchmark 2026-12-07, ICE40HX8K-BG121).

A web search gave the iCE40 family sheet's current revision first. It names the iCE40 family on its first pages and
the orderable part ICE40HX8K-BG121 only in its ordering table on page 46 of 55, so the store refused it ("doesn't
mention"), and Mouser's and DigiKey's copies of it the same way. A 2013 revision that predates the BG121 package was
taken instead: its page 4 says "The iCE40-1K device", which the range rule read as the part numbers ICE40 to ICE41.
"""
import tempfile

from ecadlib import datasheet as D
from tests import test_datasheet_batch as TB
from tests.test_datasheet_downloads import Scripted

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


def _family_sheet(order_page):
    pages = [FAMILY] + ["Architecture overview: logic blocks, RAM, PLL." + FILLER] * 6
    pages.insert(order_page, "Ordering Information. Part Number ICE40HX8K-BG121 Grade Commercial." + FILLER)
    return pages


def test_a_family_sheet_that_names_the_whole_part_in_its_ordering_table_at_the_back_is_taken():
    texts = _family_sheet(6)
    assert D.mentions_part(texts[:D.MENTION_PAGES], PART) is False             # its first pages name the family only
    assert D.named_further_in(texts, PART) is True
    pdf = TB.pdf_with(texts)
    url = "https://www.latticesemi.com/view_document?document_id=49312"
    with tempfile.TemporaryDirectory() as d:
        st = D.PdfStore(d, Scripted({url: [pdf]}), sleep=lambda s: None)
        data, prov = st.fetch(url, mpn=PART)
        assert data == pdf, prov
    assert D.Reader._not_this_part(pdf, PART) is None                          # a file taken on its name: the same


def test_another_parts_sheet_that_lists_the_part_further_in_is_still_refused():
    # a regulator's sheet lists the inductor to use: the whole part number is on a later page, but its first pages
    # never name the part's own series
    pages = ["TPS62130 3-V to 17-V 3-A Step-Down Converter" + FILLER] * 6 + \
            ["Recommended inductors: SRP4020-2R2M (Bourns), XAL4020-222ME (Coilcraft)." + FILLER]
    assert D.named_further_in(pages, "SRP4020-2R2M") is False
    pdf = TB.pdf_with(pages)
    url = "https://www.ti.com/lit/ds/symlink/tps62130.pdf"
    with tempfile.TemporaryDirectory() as d:
        st = D.PdfStore(d, Scripted({url: [pdf]}), sleep=lambda s: None)
        try:
            st.fetch(url, mpn="SRP4020-2R2M")
            raise AssertionError("taken")
        except D.DatasheetError as e:
            assert "doesn't mention SRP4020-2R2M" in str(e), e
    assert D.Reader._not_this_part(pdf, "SRP4020-2R2M") == ("unnamed", None)


def test_only_the_whole_part_number_counts_further_in():
    # the family's other packages (and a shorter prefix of the part) on the ordering page are not this part
    texts = [FAMILY] * 5 + ["Ordering Information. ICE40HX8K-CB132, ICE40HX8K-CT256, ICE40HX4K-BG121." + FILLER]
    assert D.named_further_in(texts, PART) is False
    assert D.named_further_in(None, PART) is None                             # no text layer: can't tell
    assert D.named_further_in([FAMILY] * 5, "") is None
