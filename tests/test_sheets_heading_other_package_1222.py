"""A pin table in the text layer that is headed for ANOTHER package does not confirm this part's read (stress test
2026-12-22): 'Pin Functions: WSON-8 package' over the only table, and a read that fits another package's column of a
table with one column per package. pin_text.check alone does not look at the heading; pin_sources.check_pdf, which the
release gate asks (librarian.read_confirmed), does. The second case's lines are as pypdf gives them from TI's LM1117 sheet
(SNOS412Q page 3). Plain functions: python3 -m tests.run_all test_sheets_heading_other_package_1222"""
from ecadlib import pin_sources as PS, pin_text as PT
from tests.fixtures_lite import lite, no_scan

ROWS = """PIN NAME I/O DESCRIPTION
1 BOOT O Bootstrap capacitor
2 GND I Input supply voltage
3 EN I Enable pin
4 SS I Slow start
5 VSENSE I Inverting node of the error amplifier
6 COMP O Error amplifier output
7 VIN - Ground
8 PH O Source of the internal MOSFET
"""
LM1117 = """Figure 6-5. NGN Package, 8-Pin WSON (Top View)
Table 6-1. Pin Functions
PIN
I/O DESCRIPTION
NAME TO-252 WSON SOT-223 TO-263 TO-220
ADJ/GND 1 1 1 1 1 \u2014 Adjust pin for adjustable output option. Ground pin for fixed
output option.
VIN 3 2, 3, 4 3 3 3 I Input voltage pin for the regulator
VOUT 2 , TAB 5, 6, 7,
TAB 2, 4 2, TAB 2, TAB O Output voltage pin for the regulator
"""


def pins(names):
    return [(str(i), n) for i, n in enumerate(names.split(), 1)]


def asker(monkeypatch):
    monkeypatch.setattr(PT, "page_figures", lambda data, limit=80: [])
    monkeypatch.setattr(PT, "bar_rows", lambda data, pages: {})
    monkeypatch.setattr(PS, "bar_words", lambda data, pages: {p: [] for p in pages})

    def ask(text, names, **kw):
        monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: {3: text})
        return PS.check_pdf(b"%PDF", pins(names), blank=True, **kw)["status"]
    return ask


@lite
@no_scan
def test_a_table_headed_for_another_package_does_not_confirm(monkeypatch):
    ask = asker(monkeypatch)
    say = lambda title, *package: ask(title + "\n" + ROWS, "BOOT GND EN SS VSENSE COMP VIN PH", pin_count=8,
                                      part="TPS54331DR", package=package)
    assert say("Pin Functions: SOIC-8 package", "SOIC-8") == "agreed"           # control: the table is read
    assert say("Pin Functions: WSON-8 package", "WSON-8") == "agreed"
    assert say("Pin Functions: WSON-8 package", "SOIC-8") != "agreed"
    # one body in two makes (_BODIES: an SOIC with a metal pad under it): the same eight leads, not another package
    assert say("Pin Functions: HSOIC-8 (DDA) package", "SOIC-8") == "agreed"
    assert say("Pin Functions for the WSON-8 package", "SOIC-8") != "agreed"


@lite
@no_scan
def test_another_packages_column_does_not_confirm(monkeypatch):
    ask = asker(monkeypatch)
    v = ask(LM1117, "ADJ/GND VIN VIN VIN", pin_count=4, part="LM1117MPX-3.3/NOPB",
            package=("SOT-223", "TO-261-4, TO-261AA", "SOT-223-4"))
    assert v != "agreed", "the WSON column confirmed a SOT-223 part's pins"
