"""A scanned page whose OCR text is wrong must not confirm a datasheet read, however the scanner laid its picture and its words (round two, head
3bc0cb87, 2026-12-22). pin_sources.scanned asks for ONE picture over 70 percent of the page and for words in render mode 3 or drawn under it.
Missed: strips and tiles, a picture inside a form whose own space is the unit square (get_bounds gives the form's space, not the page's), a page box
that starts elsewhere, a turned A4 page with a margin, invisible words in other ways (white, clipped), a picture of the table only.
Plain functions: python3 -m tests.run_all test_scan_ways_1222"""
import zlib

from ecadlib import pin_sources as PS

RIGHT, WRONG = ["IN", "GND", "EN", "FB", "OUT"], ["OUT", "GND", "FB", "EN", "IN"]
SAY = ["Input or output of the regulator", "Ground", "Control input", "Control input", "Input or output of the regulator"]


def _words(names, how="3 Tr"):
    out = [f"BT {how} /F1 10 Tf 60 620 Td (Pin Functions) Tj ET"]
    for k, row in enumerate([("PIN", "NAME", "DESCRIPTION")] + [(str(i), n, s) for i, (n, s) in enumerate(zip(names, SAY), 1)]):
        out += [f"BT {how} /F1 9 Tf {x} {590 - 20 * k} Td ({t}) Tj ET" for x, t in zip((60, 120, 200), row)]
    return "\n".join(out)


def _pdf(content, box="0 0 612 792", rot=0, form=0):
    """One page; /I is a grey picture (its pixels don't matter here: the rule never reads them)."""
    px = zlib.compress(b"\xf0" * 64)
    res = b"<</Font<</F1 5 0 R>>/XObject<</I 6 0 R" + (b"/X 7 0 R" if form else b"") + b">>>>"
    c, own = content.encode(), int(form)               # form: the size of the form's own space
    inner = b"q %d 0 0 %d 0 0 cm /I Do Q" % (own, own)
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[%s]/Rotate %d/Contents 4 0 R/Resources%s>>" % (box.encode(), rot, res),
            b"<</Length %d>>stream\n" % len(c) + c + b"\nendstream", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
            b"<</Type/XObject/Subtype/Image/Width 8/Height 8/ColorSpace/DeviceGray/BitsPerComponent 8/Filter/FlateDecode/Length %d>>stream\n"
            % len(px) + px + b"\nendstream",
            b"<</Type/XObject/Subtype/Form/BBox[0 0 %d %d]/Resources<</XObject<</I 6 0 R>>>>/Length %d>>stream\n" % (own, own, len(inner))
            + inner + b"\nendstream"]
    b, off = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        off.append(len(b))
        b += b"%d 0 obj" % i + o + b" endobj\n"
    at = len(b)
    b += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in off)
    return b + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, at)


def _pic(x, y, w, h, name="I"):
    return f"q {w} 0 0 {h} {x} {y} cm /{name} Do Q\n"


def verdict(pdf, names=WRONG):
    return PS.check_pdf(pdf, [(str(i), n) for i, n in enumerate(names, 1)], pin_count=5, part="TPS7D01DBVR", blank=True)["status"]


FULL = _pic(0, 0, 612, 792)


def _holds(pdf, what):
    assert verdict(pdf) != "agreed", f"{what}: the OCR text over a scan confirmed the read that follows it"


def test_controls():
    assert verdict(_pdf(_words(RIGHT, "0 Tr")), RIGHT) == "agreed"                # a printed table confirms
    assert verdict(_pdf(FULL + _words(WRONG))) != "agreed"                        # one full-page picture: a scan


def test_a_scan_in_strips_or_tiles():
    _holds(_pdf("".join(_pic(0, 99 * k, 612, 99) for k in range(8)) + _words(WRONG)), "8 strips")
    _holds(_pdf("".join(_pic(153 * i, 198 * j, 153, 198) for i in range(4) for j in range(4)) + _words(WRONG)), "16 tiles")


def test_a_scan_inside_a_form():
    _holds(_pdf(_pic(0, 0, 612, 792, "X") + _words(WRONG), form=1), "a form in the unit square")


def test_a_page_box_that_starts_elsewhere():
    _holds(_pdf("1 0 0 1 600 800 cm\n" + FULL + _words(WRONG), box="600 800 1212 1592"), "a page box at (600, 800)")


def test_a_turned_page_with_a_margin():
    _holds(_pdf(_pic(10, 14, 575, 814) + _words(WRONG), box="0 0 595 842", rot=90), "A4 turned, 3 percent margin")


def test_words_hidden_in_other_ways():
    _holds(_pdf(FULL + _words(WRONG, "7 Tr")), "clipped words (render mode 7)")
    _holds(_pdf(FULL + "1 g\n" + _words(WRONG, "0 Tr")), "white words")


def test_a_picture_of_the_table_only():
    body = "\n".join(f"BT 0 Tr /F1 9 Tf 60 {380 - 14 * k} Td (The regulator needs a capacitor at its input.) Tj ET" for k in range(24))
    _holds(_pdf(_pic(40, 460, 530, 190) + _words(WRONG) + "\n" + body), "invisible words over a picture of the table")


def test_a_picture_in_a_form_is_measured_on_the_page():
    """The other way round: a form drawn at a tenth of its size (TI's LM2904-N sheet, page 21, a layout picture of 14 percent of the page)."""
    small = "q 0.1 0 0 0.1 300 100 cm /X Do Q\n"        # 90 x 90 pt on the page, 900 in the form's own space
    assert verdict(_pdf(_words(RIGHT, "0 Tr") + "\n" + small, form=900), RIGHT) == "agreed", "a printed table lost its confirmation"


def test_tiny_words_and_words_under_strips():
    tiny = _words(WRONG, "0 Tr").replace("/F1 9 Tf", "/F1 1 Tf")
    _holds(_pdf(FULL + tiny), "words 1 pt tall")
    _holds(_pdf(_words(WRONG, "0 Tr") + "\n" + "".join(_pic(0, 99 * k, 612, 99) for k in range(8))), "printed words under 8 strips")
