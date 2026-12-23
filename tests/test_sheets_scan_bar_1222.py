"""A scanned datasheet page with the text layer OCR leaves (the page is one picture, the words invisible over it): the bar
over an active-low name is in the picture only. pin_text.bar_rows looks for drawn strokes, finds none, and pin_text._marks
takes a name with no mark on either side as settled, so a read that lost the bar (CS for /CS) "agrees" and is released.
The same page drawn with strokes is refused. Seen end to end with MAX6675ISA+ (Maxim's sheet, page 4) scanned.
Plain functions: python3 -m tests.run_all test_sheets_scan_bar_1222"""
import io, zlib

from ecadlib import pin_sources as PS

ROWS = [("1", "GND", "Ground"), ("2", "SDI", "Serial data input"), ("3", "SCK", "Serial clock input"),
        ("4", "VCC", "Positive supply"), ("5", "CS", "Chip select"), ("6", "SO", "Serial data output")]


def _pdf(content, image=None):
    res = b"/Font<</F1 5 0 R>>" + (b"/XObject<</I 6 0 R>>" if image else b"")
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 300]/Contents 4 0 R/Resources<<" + res + b">>>>",
            b"<</Length %d>>stream\n" % len(content) + content + b"\nendstream",
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    if image:
        w, h, raw = image
        z = zlib.compress(raw)
        objs.append(b"<</Type/XObject/Subtype/Image/Width %d/Height %d/ColorSpace/DeviceGray/BitsPerComponent 8"
                    b"/Filter/FlateDecode/Length %d>>stream\n" % (w, h, len(z)) + z + b"\nendstream")
    b, off = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        off.append(len(b))
        b += b"%d 0 obj" % i + o + b" endobj\n"
    at = len(b)
    b += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in off)
    return b + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, at)


def _words(mode):
    out = [b"BT %d Tr /F1 11 Tf 40 260 Td (PIN DESCRIPTION) Tj ET" % mode]
    for k, (n, nm, say) in enumerate([("PIN", "NAME", "FUNCTION")] + ROWS):
        for x, t in ((40, n), (90, nm), (150, say)):
            out.append(b"BT %d Tr /F1 11 Tf %d %d Td (%s) Tj ET" % (mode, x, 235 - 22 * k, t.encode()))
    return b"\n".join(out)


def drawn():
    y = 235 - 22 * 5                                   # the bar over CS, a drawn stroke
    return _pdf(_words(0) + b"\n0.8 w 90 %d m 105 %d l S" % (y + 10, y + 10))


def scanned():
    import pypdfium2 as P
    bm = P.PdfDocument(io.BytesIO(drawn()))[0].render(scale=2, grayscale=True)
    raw = b"".join(bytes(bm.buffer)[r * bm.stride:r * bm.stride + bm.width] for r in range(bm.height))
    return _pdf(b"q 400 0 0 300 0 0 cm /I Do Q\n" + _words(3), (bm.width, bm.height, raw))


def pins(cs):
    return [(n, cs if nm == "CS" else nm) for n, nm, _ in ROWS]


def verdict(data, cs):
    return PS.check_pdf(data, pins(cs), pin_count=6, part="XY1234", blank=True)


def test_the_drawn_page_refuses_the_name_without_its_bar():
    assert verdict(drawn(), "~{CS}")["status"] == "agreed"            # controls: the rows are read, the bar is seen
    assert verdict(drawn(), "CS")["status"] != "agreed"


def test_a_scanned_page_does_not_confirm_a_name_that_lost_its_bar():
    v = verdict(scanned(), "CS")
    assert v["status"] != "agreed", "the bar over CS is only in the picture, and the read without it was confirmed: %s" % v


def test_a_scans_text_may_object_and_never_confirms():
    """The text OCR laid over a scan is what the reader was given too: a read that follows it is not proved by it."""
    assert verdict(scanned(), "~{CS}")["status"] != "agreed"
    assert PS.scanned(scanned(), [1]) == 1 and PS.scanned(drawn(), [1]) is None
    wrong = [(n, {"SDI": "SCK", "SCK": "SDI"}.get(nm, nm)) for n, nm in pins("CS")]
    assert PS.check_pdf(scanned(), wrong, pin_count=6, part="XY1234", blank=True)["status"] == "disagreed"


def _over(alpha):
    """The drawn page with a white picture laid over all of it: alpha 0-255 is how much of the page it hides."""
    px = lambda v: zlib.compress(bytes([v]) * 16)
    content = _words(0) + b"\nq 400 0 0 300 0 0 cm /I Do Q"
    head = b"<</Type/XObject/Subtype/Image/Width 4/Height 4/ColorSpace/DeviceGray/BitsPerComponent 8/Filter/FlateDecode"
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 400 300]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>/XObject<</I 6 0 R>>>>>>",
            b"<</Length %d>>stream\n" % len(content) + content + b"\nendstream",
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
            head + b"/SMask 7 0 R/Length %d>>stream\n" % len(px(255)) + px(255) + b"\nendstream",
            head + b"/Length %d>>stream\n" % len(px(alpha)) + px(alpha) + b"\nendstream"]
    b, off = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        off.append(len(b))
        b += b"%d 0 obj" % i + o + b" endobj\n"
    at = len(b)
    b += b"xref\n0 8\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in off)
    return b + b"trailer<</Size 8/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % at


def test_a_watermark_over_printed_text_is_no_scan():
    """Everlight's EL357N sheet: its text is printed, and a full-page watermark the page shows through lies over it."""
    assert PS.scanned(_over(26), [1]) is None and verdict(_over(26), "CS")["status"] == "agreed"
    assert PS.scanned(_over(255), [1]) == 1 and verdict(_over(255), "CS")["status"] != "agreed"
