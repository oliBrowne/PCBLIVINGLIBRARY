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


def _own(part, extra=()):
    pins = [("1", "VOUT"), ("2", "VSS"), ("3", "VIN+"), ("4", "VIN-"), ("5", "VDD")]
    cols = list(zip(*[(r[0], r[2], r[3].split(",")[0]) for r in ROWS]))
    cells = [(60 + 75 * c, 700 - 14 * k, t) for c, col in enumerate(cols)
             for k, t in enumerate((("MCP6001", "MCP6002", "Symbol")[c],) + col)]
    return PS.check_pdf(_pdf(cells + list(extra)), pins, pin_count=5, part=part, blank=True)


def test_a_variant_letter_the_sheet_never_names_gets_no_other_devices_column():
    """An MCP6001R has its supply pins the other way round; a sheet with an MCP6001 column and no word of an R must not
    confirm the MCP6001's pins for it."""
    assert _own("MCP6001T-I/OT")["status"] == "agreed"                     # T: the reel
    assert _own("MCP6001-I/OT")["status"] == "agreed"
    for part in ("MCP6001RT-I/OT", "MCP6001UT-I/OT", "MCP6001R-I/OT"):
        v = _own(part)
        assert v["status"] == "unchecked" and v["doubt"], (part, v)
    assert _own("MCP6001IDBVR", [(60, 200, "MCP6001IDBVR")])["status"] == "agreed"     # its ordering table prints it


def test_a_test_circuits_pin_numbers_are_no_pin_list():
    names = ("OUT", "GND", "IN+", "IN-", "VDD")
    page = lambda head: _pdf([(60, 700, head)] + [(60, 700 - 14 * k, f"{k}: {n}") for k, n in enumerate(names, 1)])
    pins = [(str(k), n) for k, n in enumerate(names, 1)]
    assert PS.check_pdf(page("Pin Configuration"), pins, pin_count=5, blank=True)["status"] == "agreed"
    assert PS.check_pdf(page("Test circuit pin numbers"), pins, pin_count=5, blank=True)["status"] != "agreed"


def test_a_letter_the_sheet_sells_beside_the_plain_number_is_a_doubt():
    """The ordering list prints MCP6001UT-I/OT and MCP6001T-I/OT, one package: two parts, and the column says only
    MCP6001. The plain part keeps its column, and so does a letter the sheet sells no plain number beside."""
    heads = ("MCP6001", "MCP6002", "MCP6004", "Symbol")
    def ask(part, *orders):
        cols = [[r[0] for r in ROWS], [r[2] for r in ROWS], [r[2] for r in ROWS], [r[3].split(",")[0] for r in ROWS]]
        cells = [(60 + 75 * c, 700 - 14 * k, t) for c, col in enumerate(cols) for k, t in enumerate([heads[c]] + col)]
        cells += [(60, 400 - 14 * k, f"{t}: Tape and Reel, 5LD SOT-23") for k, t in enumerate(orders)]
        pins = [("1", "VOUT"), ("2", "VSS"), ("3", "VIN+"), ("4", "VIN-"), ("5", "VDD")]
        return PS.check_pdf(_pdf(cells), pins, pin_count=5, part=part, blank=True)["status"]
    both = ("MCP6001UT-I/OT", "MCP6001T-I/OT")
    assert ask("MCP6001T-I/OT", *both) == "agreed"
    assert ask("MCP6001UT-I/OT", *both) != "agreed"
    for plain in ("MCP6001T-E/OT", "MCP6001-I/OT", "MCP6001T - I/OT"):      # another grade, a tube, spaces
        assert ask("MCP6001UT-I/OT", "MCP6001UT-I/OT", plain) != "agreed", plain
        assert ask("MCP6001T-I/OT", "MCP6001UT-I/OT", plain) == "agreed", plain
    assert ask("MCP6001UT-I/OT", "MCP6001UT-I/OT") == ask("MCP6001UT-I/OT", "MCP6001UT-I/OT", "MCP6001T-I/LT") == "agreed"
    assert ask("MCP6001R", "MCP6001R") != "agreed"                            # no ending: the heading is the plain number
