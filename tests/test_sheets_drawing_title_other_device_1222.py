"""The guard that refuses a pin table titled for another device (pin_sources._another_devices) reads the heading that
pin_text.check keeps in 'above', which it keeps for a text table only ("if not drawn"). When the same titled table is
stored column by column, the plain text has no rows, the pinout-drawing reader (figure_lines) joins numbers and names by
position and agrees, and the title is never looked at. Seen end to end: a page headed 'Pin Functions: MP2331' confirmed
MP2359DJ-LF-Z's pins. Plain functions: python3 -m tests.run_all test_sheets_drawing_title_other_device_1222"""
from ecadlib import pin_sources as PS

ROWS = [("1", "BST"), ("2", "GND"), ("3", "FB"), ("4", "EN"), ("5", "SW"), ("6", "IN")]


def page(title, by_column):
    cells = [(60, 700 - 18 * k, n) for k, (n, _) in enumerate(ROWS)] + [(82, 700 - 18 * k, nm) for k, (_, nm) in enumerate(ROWS)]
    if not by_column:
        cells.sort(key=lambda c: (-c[1], c[0]))
    text = [(60, 760, "MP2331 and MP2359 step-down converters")] + [(60, 725, title)] + cells
    c = "\n".join("BT /F1 10 Tf %d %d Td (%s) Tj ET" % t for t in text).encode()
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n" % len(c) + c + b"\nendstream", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    b, off = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        off.append(len(b))
        b += b"%d 0 obj" % i + o + b" endobj\n"
    at = len(b)
    b += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in off)
    return b + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % at


def verdict(title, by_column):
    return PS.check_pdf(page(title, by_column), ROWS, pin_count=6, part="MP2359DJ-LF-Z", package=("TSOT-23-6",), blank=True)


def test_controls():
    assert verdict("Pin Functions: MP2359", True)["status"] == "agreed"       # the page is read, titled for the part
    assert verdict("Pin Functions: MP2331", False)["status"] != "agreed"      # row by row: the guard refuses it


def test_a_table_read_as_a_drawing_keeps_its_title():
    v = verdict("Pin Functions: MP2331", True)
    assert v["status"] != "agreed", f"MP2331's table confirmed an MP2359's pins: {v}"


def test_other_ways_to_title_a_table():
    for title in ("PIN DESCRIPTION OF MP2331", "Pin Functions for the MP2331", "MP2331 Pin Functions"):
        assert verdict(title, True)["status"] != "agreed", title
        assert verdict(title, False)["status"] != "agreed", title
    for title in ("PIN DESCRIPTION OF MP2359", "Pin Functions of the device", "Pin Functions"):
        assert verdict(title, False)["status"] == "agreed", title


def test_a_chinese_title_names_its_device():
    from ecadlib import pin_text as PT
    assert PT._titled_for("ADM3491E \u5f15\u811a\u529f\u80fd") == {"ADM3491E"}
    assert PT._titled_for("\u5f15\u811a\u529f\u80fd: ADM3491E") == {"ADM3491E"}
    assert PT._titled_for("\u5f15\u811a\u529f\u80fd") == set()
