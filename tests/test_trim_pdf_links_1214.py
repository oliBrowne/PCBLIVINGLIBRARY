"""Cutting a PDF to the picked pages keeps working when one of its links trips pypdf (daily MCP test 2026-12-14:
Espressif's ESP32-H2 datasheet). Its links name a page whose MediaBox is an indirect object, and pypdf's link step
fails on writing ("object of type 'IndirectObject' has no len()"). trim() refused the cut, all 68 pages went whole,
and the free read was shown the cover and contents instead of the package drawing on page 64."""
import io

import pypdf
from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, TextStringObject

from ecadlib import datasheet as D
from tests.fixtures_lite import lite


def _pdf():
    """Three blank pages; page 1 links to a named destination on page 3, whose MediaBox is an indirect object."""
    w = pypdf.PdfWriter()
    for _ in range(3):
        w.add_blank_page(200, 200)
    w.add_named_destination("d3", 2)
    w.pages[2][NameObject("/MediaBox")] = w._add_object(ArrayObject([FloatObject(v) for v in (0, 0, 200, 200)]))
    link = DictionaryObject({NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Link"),
                             NameObject("/Rect"): ArrayObject([FloatObject(v) for v in (0, 0, 10, 10)]),
                             NameObject("/Dest"): TextStringObject("d3")})
    note = DictionaryObject({NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/FreeText"),
                             NameObject("/Rect"): ArrayObject([FloatObject(v) for v in (20, 20, 120, 40)]),
                             NameObject("/Contents"): TextStringObject("PART-123")})
    w.pages[0][NameObject("/Annots")] = ArrayObject([w._add_object(link), w._add_object(note)])
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def test_a_link_pypdf_cannot_carry_does_not_stop_the_cut():
    data = _pdf()
    raw = pypdf.PdfReader(io.BytesIO(data))
    w = pypdf.PdfWriter()
    for i in (0, 2):
        w.add_page(raw.pages[i])
    try:                                              # (the pypdf this was found with fails here; a later one may not)
        w.write(io.BytesIO())
        failed = False
    except Exception:
        failed = True
    cut = D.trim(data, [1, 3])
    rd = pypdf.PdfReader(io.BytesIO(cut))
    assert len(rd.pages) == 2
    subs = [a.get_object().get("/Subtype") for a in rd.pages[0].get("/Annots") or []]
    assert "/FreeText" in subs                        # the page's own words stay
    if failed:
        assert "/Link" not in subs


def _first_write_fails(monkeypatch):
    """Make the first PdfWriter.write raise, as pypdf 7.4's did on ESP32-H2 (the local pypdf may write it fine, and the
    test above then never reaches trim's retry: independent review 2026-12-15) -> the list of write calls."""
    calls, real = [], pypdf.PdfWriter.write

    def write(self, stream):
        calls.append(1)
        if len(calls) == 1:
            raise TypeError("object of type 'IndirectObject' has no len()")
        return real(self, stream)
    monkeypatch.setattr(pypdf.PdfWriter, "write", write)
    return calls


@lite
def test_a_failed_write_is_retried_without_the_links(monkeypatch):
    data = _pdf()
    calls = _first_write_fails(monkeypatch)
    rd = pypdf.PdfReader(io.BytesIO(D.trim(data, [1, 3])))
    assert len(calls) == 2                            # the retry ran
    assert len(rd.pages) == 2
    subs = [a.get_object().get("/Subtype") for a in rd.pages[0].get("/Annots") or []]
    assert "/Link" not in subs and "/FreeText" in subs


@lite
def test_a_failed_write_with_no_links_to_drop_is_still_refused(monkeypatch):
    w = pypdf.PdfWriter()
    for _ in range(3):
        w.add_blank_page(200, 200)
    buf = io.BytesIO()
    w.write(buf)
    calls = _first_write_fails(monkeypatch)
    try:
        D.trim(buf.getvalue(), [1, 3])
    except D.DatasheetError as e:
        assert "can't cut the PDF to pages" in str(e) and "TypeError: object of type 'IndirectObject'" in str(e), e
    else:
        raise AssertionError("trim cut a PDF it could not write")
    assert len(calls) == 1                            # nothing to drop: no second write


def test_a_plain_pdf_keeps_its_links():
    w = pypdf.PdfWriter()
    for _ in range(3):
        w.add_blank_page(200, 200)
    w.add_named_destination("d3", 2)
    link = DictionaryObject({NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Link"),
                             NameObject("/Rect"): ArrayObject([FloatObject(v) for v in (0, 0, 10, 10)]),
                             NameObject("/Dest"): TextStringObject("d3")})
    w.pages[0][NameObject("/Annots")] = ArrayObject([w._add_object(link)])
    buf = io.BytesIO()
    w.write(buf)
    rd = pypdf.PdfReader(io.BytesIO(D.trim(buf.getvalue(), [1, 3])))
    assert [a.get_object().get("/Subtype") for a in rd.pages[0].get("/Annots") or []] == ["/Link"]
