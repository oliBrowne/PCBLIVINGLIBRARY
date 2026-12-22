"""A read that copies the pin table's name cells as printed ('VOUT, VOUTA') and takes a sister device's column (MCP6001R for MCP6001: supply
pins exchanged) must not be confirmed by the printed lines of a device-per-column table. Runs without pytest."""
from ecadlib import pin_sources as PS


def _pdf(cells):
    c = "".join("BT /F1 9 Tf 1 0 0 1 %g %g Tm (%s) Tj ET\n" % t for t in cells)
    objs = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[5 0 R]/Count 1>>", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
            "<</Length %d>>stream\n%s\nendstream" % (len(c), c),
            "<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 3 0 R>>>>>>"]
    b, off = b"%PDF-1.4\n", []
    for i, x in enumerate(objs, 1):
        off.append(len(b))
        b += ("%d 0 obj%s endobj\n" % (i, x)).encode("latin1")
    s = len(b)
    return b + ("xref\n0 6\n0000000000 65535 f \n" + "".join("%010d 00000 n \n" % q for q in off)
                + "trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % s).encode()


DASH = "-"
ROWS = [("1", "1", "1", "VOUT, VOUTA"), ("4", "4", "2", "VIN-, VINA-"), ("3", "3", "3", "VIN+, VINA+"), ("5", "2", "8", "VDD"),
        (DASH, DASH, "5", "VINB+"), (DASH, DASH, "6", "VINB-"), (DASH, DASH, "7", "VOUTB"), ("2", "5", "4", "VSS")]
NAMED = {"cells": ["VOUT, VOUTA", "VDD", "VIN+, VINA+", "VIN-, VINA-", "VSS"], "plain": ["VOUT", "VDD", "VIN+", "VIN-", "VSS"]}


def _table(heads, plain):
    cols = list(zip(*[r[:3] + (r[2],) + ((r[3].split(",")[0] if plain else r[3]),) for r in ROWS]))
    return _pdf([(60 + 75 * c, 700 - 14 * k, t) for c, col in enumerate(cols) for k, t in enumerate((heads[c],) + col)])   # column by column


def _sister(heads, plain):
    """the SECOND column's pins (VDD on 2, VSS on 5) read for the part of the first column (VSS on 2, VDD on 5)"""
    pins = [(str(k), nm) for k, nm in enumerate(NAMED["plain" if plain else "cells"], 1)]
    return PS.check_pdf(_table(heads, plain), pins, pin_count=5, part="MCP6001T-I/OT", blank=True)


def test_sister_devices_column_names_copied_as_printed():
    v = _sister(("MCP6001", "MCP6001R", "MCP6002", "MCP6004", "Symbol"), False)
    assert v["status"] != "agreed", v


def test_the_printed_lines_alone_confirm_nothing():
    """Also the right column's list: the reader stays off until it ties the column to the part (pin_sources.LINES_CONFIRM)."""
    pins = [("1", "VOUT, VOUTA"), ("2", "VSS"), ("3", "VIN+, VINA+"), ("4", "VIN-, VINA-"), ("5", "VDD")]
    v = PS.check_pdf(_table(("MCP6001", "MCP6001R", "MCP6002", "MCP6004", "Symbol"), False), pins, pin_count=5,
                     part="MCP6001T-I/OT", blank=True)
    assert not PS.LINES_CONFIRM and v["status"] != "agreed", v
