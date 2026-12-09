"""A drawing page a free read can't make out whole: one with no text layer (a scanned drawing, or one drawn as
strokes) or one bigger than legal size is also saved in overlapping parts, each about 1,500 px, as zoom-NN-K.png. A
picture is shrunk to about 1,568 px before a model sees it, so a whole drawing page arrives at 100-140 dpi and its
small print is guesswork (Molex 47553's A3 sales drawing on a letter page, end-to-end MCP test 2026-12-07)."""
import struct
import tempfile
from pathlib import Path

from ecadlib import ds_assistant as DA, pdf_render as PR

WORDS = " ".join(f"Electrical characteristics line {i}: supply 5 V, current 10 uA typical." for i in range(8))


def _pdf(pages):
    """A minimal PDF: each page is (text or "", (width, height) in pt); a page with no text has no text layer."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text, (w, h) in pages:
        lines = "".join(f"BT /F1 9 Tf 30 {h - 40 - 12 * i} Td ({text[k:k + 90]}) Tj ET\n"
                        for i, k in enumerate(range(0, len(text), 90)))
        lines += f"0 0 m {w} {h} l S\n"                   # a line across the page: something to draw
        objs.append(f"<< /Length {len(lines)} >>\nstream\n{lines}endstream")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Resources << /Font << /F1 3 0 R >> >> "
                    f"/Contents {len(objs)} 0 R >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
    return out


LETTER, A3 = (612, 792), (842, 1191)
PDF = _pdf([(WORDS, LETTER), ("", LETTER), (WORDS, A3)])


def _size(png):
    return struct.unpack(">II", png[16:24])


def test_a_page_part_is_cut_out_of_the_page():
    w, h = _size(PR.render_png(PDF, 1, 100))
    cw, ch = _size(PR.render_png(PDF, 1, 100, band=(0.5, 1.0), cols=(0.25, 0.75)))
    assert abs(cw - w / 2) <= 1 and abs(ch - h / 2) <= 1, ((w, h), (cw, ch))


def test_drawing_pages_get_sharp_parts_and_text_pages_none():
    assert DA._tiles(*LETTER) == [] and len(DA._tiles(*LETTER, sparse=True)) == 4 and len(DA._tiles(*A3)) == 4
    assert len(DA._tiles(1191, 842)) == 4 and len(DA._tiles(1684, 2384)) == 9          # A3 landscape, A1 portrait
    with tempfile.TemporaryDirectory() as d:
        files = DA._pages(PDF, Path(d))
        zooms = [f for f in files if f.startswith("zoom-")]
        assert [f for f in files if f.startswith("page-")] == ["page-01.png", "page-02.png", "page-03.png"]
        assert {DA._zoom_page(f) for f in zooms} == {2, 3} and len(zooms) == 8, files   # the text page: no parts
        for f in zooms:
            w, h = _size((Path(d) / f).read_bytes())
            assert 1300 <= max(w, h) <= 1600, (f, w, h)       # about what a model sees in full, never shrunk further
        page_w = _size((Path(d) / "page-02.png").read_bytes())[0]
        assert _size((Path(d) / "zoom-02-1.png").read_bytes())[0] > page_w * 0.8   # a quarter, drawn ~1.6x sharper
        assert sorted(DA._pages(PDF, Path(d), again=False)) == sorted(files)       # the same PDF again: kept, listed


def test_the_read_lists_the_parts_and_sends_those_of_its_pages():
    with tempfile.TemporaryDirectory() as d:
        base = Path(d)
        f = DA.request(base, {"part": "ZOOMTEST", "name": "ZOOMTEST", "package": "ZOOMTEST", "url": "", "key": "k1",
                              "data": PDF})
        req = (f / "request.md").read_text(encoding="utf-8")
        assert "zoom-NN-K.png: pages 2, 3 again in overlapping parts" in req and "- zoom-02-1.png" not in req, req
        info = DA.describe(base, f)
        assert info["pages"] == 3 and info["zooms"] == 8, info
        h = DA.handout(base, f.name, pages="2")
        assert [p[0] for p in h["pictures"]] == ["page-02.png", "zoom-02-1.png", "zoom-02-2.png", "zoom-02-3.png",
                                                 "zoom-02-4.png"], [p[0] for p in h["pictures"]]
        h = DA.handout(base, f.name, pages="1")
        assert [p[0] for p in h["pictures"]] == ["page-01.png"]
        h = DA.handout(base, f.name)
        assert sum(p[0].startswith("zoom-") for p in h["pictures"]) == DA.ZOOM_SEND


def test_a_page_printed_twice_is_cut_up_once():
    """Molex 47553's PDF holds its drawing twice: 4 parts of page 1 rather than the same 4 parts twice."""
    with tempfile.TemporaryDirectory() as d:
        files = DA._pages(_pdf([("", (612, 792)), ("", (612, 792))]), Path(d))
        assert [f for f in files if f.startswith("zoom-")] == [f"zoom-01-{k}.png" for k in range(1, 5)], files
