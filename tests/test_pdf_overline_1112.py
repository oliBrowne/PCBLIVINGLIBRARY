"""Active-low pin names read from the PDF's own text layer (an overbar font, a line drawn over the letters)."""
import io
from ecadlib import pdf_overline as PO


def test_a_name_printed_with_a_bar_more_often_than_without_is_marked():
    counts = {"SHDN": [18, 0], "FAULT": [16, 2], "EN": [1, 9], "TIMER": [0, 15], "HO": [2, 2], "PG": [1, 0]}
    pins = [{"num": "1", "name": "SHDN"}, {"num": "2", "name": "FAULT"}, {"num": "3", "name": "EN"},
            {"num": "4", "name": "TIMER"}, {"num": "5", "name": "~{RST}"}, {"num": "6", "name": "HO"},
            {"num": "7", "name": "PG"}]
    out, done = PO.mark(pins, counts)
    assert [p["name"] for p in out] == ["~{SHDN}", "~{FAULT}", "EN", "TIMER", "~{RST}", "HO", "PG"]
    assert done == ["SHDN", "FAULT"]


def _pdf(barred):
    """A one-page PDF with 'SHDN' (a line drawn over it when barred) and 'VIN', in a standard font."""
    content = b"BT /F1 12 Tf 100 700 Td (SHDN) Tj ET BT /F1 12 Tf 100 650 Td (VIN) Tj ET"
    if barred:                                        # two bars in one path object, as many PDFs draw them
        content += b" 0.5 w 100 710 m 135 710 l 300 400 m 340 400 l S"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    x = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs))
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x))
    return out.getvalue()


def test_a_line_drawn_over_the_letters_is_a_bar_and_plain_text_is_not():
    assert PO.overlined(_pdf(True)).get("SHDN") == [1, 0]
    assert PO.overlined(_pdf(False)).get("SHDN") == [0, 1]
    assert PO.overlined(_pdf(True)).get("VIN") == [0, 1]


def test_a_bar_drawn_in_pieces_is_one_bar():
    """TI draws AD-EN's bar as three strokes (over AD, the hyphen and EN; bq51051b page 4): no single stroke covers
    the name, so strokes that continue each other on one line are joined. Strokes on other lines stay apart."""
    pieces = [(199.2, 262.0, 209.2, 262.0), (209.2, 262.0, 211.6, 262.0), (211.6, 262.0, 221.6, 262.0),
              (240.0, 262.0, 250.0, 262.0), (199.2, 300.0, 209.2, 300.0)]
    out = PO._joined(pieces)
    assert (199.2, 262.0, 221.6, 262.0) in out
    assert (240.0, 262.0, 250.0, 262.0) in out and (199.2, 300.0, 209.2, 300.0) in out and len(out) == 3


def test_a_line_over_a_pin_number_is_no_bar():
    """NR3015T2R2M: a pin with no printed name is named by its number, and a drawing's line above the digits made it
    "~{1}": a pin with a name of its own, whose place matters, so an unpolarized inductor was held."""
    counts = {"1": [3, 0], "2": [0, 3], "RST": [3, 0], f"1/2{PO.SEG}0": [1, 0]}
    pins = [{"num": "1", "name": "1"}, {"num": "2", "name": "2"}, {"num": "3", "name": "RST"}, {"num": "4", "name": "1/2"}]
    out, done = PO.mark(pins, counts, {"1": True})
    assert [p["name"] for p in out] == ["1", "2", "~{RST}", "1/2"] and done == ["RST"], (out, done)


def test_a_bar_font_over_one_function_of_a_name():
    """DS3231 prints INT/SQW with only INT in its overbar font: the pin kept no bar, and an active-low output went out
    plain. One plain print in a figure among many barred ones takes nothing back; an even split does."""
    pdf = _pdf(False).replace(b"/Resources << /Font << /F1 5 0 R >> >>", b"/Resources << /Font << /F1 5 0 R /F2 << /Type /Font "
                              b"/Subtype /Type1 /BaseFont /ArialRegularOverbar >> >> >>")
    pdf = pdf.replace(b"BT /F1 12 Tf 100 700 Td (SHDN) Tj ET", b"BT /F2 12 Tf 100 700 Td (INT) Tj /F1 12 Tf (/SQW) Tj ET")
    counts = PO.overlined(pdf)
    assert counts.get(f"INT/SQW{PO.SEG}0") == [1, 0] and counts.get(f"INT/SQW{PO.SEG}1") == [0, 1], counts
    pin = [{"num": "3", "name": "INT/SQW"}]
    assert PO.mark(pin, counts)[0][0]["name"] == "~{INT}/SQW"
    for n, name in (([22, 1], "~{INT}/SQW"), ([3, 1], "INT/SQW"), ([5, 5], "INT/SQW")):
        assert PO.mark(pin, {f"INT/SQW{PO.SEG}0": n, f"INT/SQW{PO.SEG}1": [0, 9]})[0][0]["name"] == name, n
