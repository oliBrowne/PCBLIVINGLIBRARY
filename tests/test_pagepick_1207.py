"""Which pages go to the datasheet reader: the misses of the 1000-part read review (2026-12-06/07). Each test is a
general rule, shown on the kind of datasheet that exposed it, with the cases that must not change next to it. The
page texts are SYNTHETIC, laid out like the makers' pages, not copies.
    python3 -m tests.test_pagepick_1207"""
import copy, json, tempfile
from pathlib import Path

from ecadlib import datasheet as D, ds_assistant as DA, ds_route as R
from tests import test_datasheet as TD, test_datasheet_batch as TB, test_ds_route as TR

FILL = "Electrical characteristics VDD supply current typical conditions"
URL, PART, HINT = "https://a/ldo.pdf", "TESTLDO-H33TRG1", "SOT-223-3_TabPin2"
WIDE = {"datasheet": {"page_budget": 60}}             # a page budget over [datasheet] auto_pages (40)


def _pages(n, **at):
    t = [FILL] * n
    for k, v in at.items():
        t[int(k[1:])] = v
    return t


# ---------------------------------------------------------------- pin pages under Microchip's headings
def _mcu():
    """SYNTHETIC 14/20-pin MCU datasheet: the pinout is "Pin Diagrams" (p6) and "Pin Allocation Tables" (p8); a
    chapter on the port registers is titled "Pin Configuration" (p41)."""
    return _pages(80, p0="TESTMCU18446 14/20-Pin Full-Featured Low Pin Count Microcontrollers",
                  p5="Pin Diagrams\n20-pin SSOP\nVDD 1 20 VSS\nRA5 2 19 RA0\nRA4 3 18 RA1\nMCLR/RA3 4 17 RA2",
                  p7="Pin Allocation Tables\nTABLE 3: 20-PIN ALLOCATION TABLE\nI/O 20-Pin SSOP ADC Reference Comparator\n"
                     "RA0 19 ANA0 DAC1OUT1 C1IN0+\nRA1 18 ANA1 VREF+ C1IN0-",
                  p40="15.2 Individual Pin Configuration\nThe IOCAPx and IOCANx registers enable the edge detectors",
                  p70="Package Outline 20-Lead Plastic Shrink Small Outline (SS) 5.30 mm Body [SSOP]\n"
                      "Units MILLIMETERS Dimension Limits MIN NOM MAX\nA1 0.05 - -\nE1 5.00 5.30 5.60\nD 6.90 7.20 7.50")


def test_pin_diagram_and_pin_allocation_table_pages_are_pin_pages():
    # PIC16F18446-I/SS (708 pages): pages 6-9 were never sent; the "pinout" page was the port chapter's p221
    texts = _mcu()
    rows = R.page_scores(texts, "TESTMCU18446-I/SS", "TESTMCU18446-I/SS")[0]
    assert rows[5]["pinout"] > 0 and rows[7]["pinout"] > 0, (rows[5], rows[7])
    pages, why = R.pick_pages(texts, 6, "TESTMCU18446-I/SS", "TESTMCU18446-I/SS")
    assert {6, 8, 71} <= set(pages), (pages, why)
    for words in ("Pin List (Alphabetical)", "TABLE 3-1: 36-QFN PIN LIST", "FIGURE 3-3: PIN DIAGRAM", "Pin Layout"):
        assert R.page_scores(_pages(5, p2=words), "X", None)[0][2]["pinout"] > 0, words     # USB2514B p9-11


def test_the_wider_pin_words_do_not_make_a_revision_or_contents_page_a_pin_page():
    # a revision history or a table of contents that uses the words keeps a noise page's score (a quarter), as with
    # "pin configuration" before: far under the pin pages', and never the page sent as the pinout
    texts = _mcu()
    texts[78] = "Revision History\nRevision B: updated the pin diagram and the pin list of the 20-pin package"
    texts[2] = "Table of Contents\n" + "\n".join(f"{w} .......... {i}" for i, w in enumerate(
        ["Pin Diagrams", "Pin Allocation Tables", "Device Overview", "Memory", "I/O Ports", "Packaging"], 4))
    rows = R.page_scores(texts, "TESTMCU18446-I/SS", "TESTMCU18446-I/SS")[0]
    assert rows[78]["noise"] and rows[2]["toc"] and rows[78]["pinout"] <= 1 and rows[2]["pinout"] <= 1, (rows[78], rows[2])
    assert min(rows[5]["pinout"], rows[7]["pinout"]) >= 3
    pages, why = R.pick_pages(texts, 6, "TESTMCU18446-I/SS", "TESTMCU18446-I/SS")
    assert {6, 8} <= set(pages) and not any("pinout" in why.get(p, []) for p in (3, 79)), (pages, why)
    assert R.page_scores(_pages(5, p2="Each pin has a diode to VDD"), "X", None)[0][2]["pinout"] == 0   # prose


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
