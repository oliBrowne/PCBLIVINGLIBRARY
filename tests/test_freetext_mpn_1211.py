"""A part number typed onto the page as a FreeText note counts as the page's words (MCP test 2026-12-11).

BOOMELE's PJ-307C datasheet (an LCSC copy) prints "PJ-307C/3.5mm" in a FreeText note over a covered "PJ305C". pypdf's
extract_text leaves annotations out, so put_datasheet refused the part's own datasheet as not naming the part. A sticky
note (/Text) or a hidden FreeText note is never part of what the page shows, so neither counts."""
from ecadlib import datasheet as D
from ecadlib import ds_route


def _pdf(annots=()):
    """A one-page PDF whose text layer names only the covered PJ305C, with the given annotations."""
    stream = (b"BT /F1 12 Tf 72 720 Td (Product model PJ305C / 3.5MM audio jack) Tj "
              b"0 -16 Td (Dimensions in millimetres, tolerance 0.2 unless stated, five solder pins) Tj ET")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            None,                                                   # the page, once the annotations are numbered
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"]
    refs = []
    for subtype, text, flags in annots:
        objs.append(b"<< /Type /Annot /Subtype /%s /Rect [70 700 250 730] /Contents (%s) /F %d /DA (/F1 10 Tf 0 g) >>"
                    % (subtype.encode(), text.encode(), flags))
        refs.append(b"%d 0 R" % len(objs))
    objs[2] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> "
               b"/Contents 5 0 R /Annots [" + b" ".join(refs) + b"] >>")
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    return bytes(out)


def test_a_freetext_part_number_names_the_part():
    texts = ds_route.page_texts(_pdf([("FreeText", "PJ-307C/3.5mm", 4)]))
    assert "PJ-307C" in texts[0], texts
    assert D.mentions_part(texts, "PJ-307C") is True


def test_without_the_note_the_page_names_only_the_old_part():
    texts = ds_route.page_texts(_pdf())
    assert "PJ305C" in texts[0], texts
    assert D.mentions_part(texts, "PJ-307C") is False


def test_a_sticky_note_is_not_the_page_s_words():
    texts = ds_route.page_texts(_pdf([("Text", "PJ-307C/3.5mm", 4)]))
    assert "PJ-307C" not in texts[0], texts
    assert D.mentions_part(texts, "PJ-307C") is False


def test_a_hidden_freetext_note_is_not_the_page_s_words():
    texts = ds_route.page_texts(_pdf([("FreeText", "PJ-307C/3.5mm", 2)]))
    assert "PJ-307C" not in texts[0], texts
    assert D.mentions_part(texts, "PJ-307C") is False


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
