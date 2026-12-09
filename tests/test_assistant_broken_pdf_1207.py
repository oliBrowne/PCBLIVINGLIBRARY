"""Free datasheet reads over MCP, audit of 2026-12-07. A broken PDF saved for a part (it does not open, or no page of it
can be drawn) gave has_pdf true and pages 0, yet the read said "Read the pictures below" and took an answer written
from nothing. And assistant_read sent up to six 150 dpi pages with no limit on their size, which can pass what a client
takes in one answer.
    python3 -m tests.run_all test_assistant_broken_pdf_1207"""
import base64
import json
import tempfile
from pathlib import Path

from ecadlib import datasheet as D, ds_assistant as DA, mcp_server as M, pdf_render as PR
from ecadlib.app import Workspace
from tests import test_crosscheck as TC, test_datasheet_batch as TB, test_ds_assistant as TA
from tests.fixtures_lite import lite
from tests.test_mcp_assistant_reads import _body, _rpc

GARBAGE = b"%PDF-1.7\n" + b"\x00garbage DSPART1" * 40 + b"\n%%EOF\n"     # a whole file by its markers; no PDF inside


def _text(res):
    return "\n".join(b["text"] for b in res["content"] if b["type"] == "text")


@lite
def test_a_broken_pdf_is_said_and_takes_no_answer(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-SECRET-123")     # never used
    api = TA._api()
    ws = Workspace(tmp_path, [], providers=["digikey"], offline=True)
    bom = str(ws.save_upload("bom.csv", TB.BOM2.encode()))
    for url, pdf in (("https://example.com/ds.pdf", GARBAGE),
                     ("https://www.lcsc.com/datasheet/C9999.pdf", TB.pdf_with(["DSPART2 buck converter", "Pin Functions"]))):
        D.PdfStore(ws.root / "http_cache", TB.PdfHTTP({url: pdf}), offline=False).fetch(url)
    with TB.patched(api):
        wait = {w["part"]: w for w in _body(_rpc(ws, [("assistant_reads", {"bom": bom})])[1])["waiting"]}
        w = wait["DSPART1"]
        assert w["pages"] == 0 and "does not open" in w["broken_pdf"] and w["needs_pdf"], w
        assert "broken_pdf" not in wait["DSPART2"], wait["DSPART2"]                      # a good PDF is not called broken
        res = _rpc(ws, [("assistant_read", {"bom": bom, "id": w["id"]}),
                        ("assistant_answer", {"bom": bom, "id": w["id"], "answer": D.to_wire(TC.first())})])
        text = _text(res[1])
        assert "Read the pictures below" not in text and "broken" in text and "do not answer" in text, text[:900]
        assert "No PDF yet" not in text and "refused its download" not in text, text[:1500]   # only the broken PDF said
        assert w["needs_pdf"] in text and "assistant_reads again" in text and "where needs_pdf says" not in text, text[:1500]
        assert not [b for b in res[1]["content"] if b["type"] == "image"] and "Answer schema" not in text
        refused = res[2]["content"][0]["text"]
        assert res[2]["isError"] and "no datasheet pages" in refused and "does not open" in refused, refused
        base = DA.root(ws._librarian_dir(ws._bom_path(bom)))
        assert not (base / w["id"] / "answer.json").exists()
        assert "(no PDF yet" in (base / DA.README).read_text(encoding="utf-8").split(w["id"])[1].splitlines()[0]
    assert api.calls == []


def test_a_pdf_none_of_whose_pages_was_drawn_is_broken_only_where_a_renderer_is():
    """sent.pdf that opens, with no page picture: where this computer can draw pages, drawing failed (broken); where
    it cannot, sent.pdf alone is the read, as before. The renderer is stubbed: no drawing is needed here."""
    with tempfile.TemporaryDirectory() as t:
        d = Path(t) / "assistant" / "DSPART1-abc"
        d.mkdir(parents=True)
        for f, v in (("request.md", "x"), ("job.json", json.dumps({"part": "DSPART1"})), ("schema.json", "{}")):
            (d / f).write_text(v, encoding="utf-8")
        (d / "sent.pdf").write_bytes(TB.pdf_with(["DSPART1"]))
        was = PR.renderer
        try:
            PR.renderer = lambda: "pypdfium2"
            assert "none of its pages could be drawn" in DA.broken(d) and not DA._has_pages(d)
            assert "none of its pages could be drawn" in DA.describe(d.parent, d)["broken_pdf"]
            PR.renderer = lambda: None
            assert DA.broken(d) is None and DA._has_pages(d) and "broken_pdf" not in DA.describe(d.parent, d)
            PR.renderer = lambda: "pypdfium2"
            (d / "page-01.png").write_bytes(b"\x89PNG")                  # drawn: a read like any other
            assert DA.broken(d) is None and DA._has_pages(d)
        finally:
            PR.renderer = was


def _big_read(t, sizes):
    """A read whose page pictures are these many bytes each (stand-in PNGs: only their size matters here)."""
    d = Path(t) / "assistant" / "BIG-1"
    d.mkdir(parents=True)
    for f, v in (("request.md", "read it"), ("job.json", json.dumps({"part": "BIG"})), ("schema.json", "{}")):
        (d / f).write_text(v, encoding="utf-8")
    (d / "sent.pdf").write_bytes(TB.pdf_with([f"BIG page {i}" for i in range(1, len(sizes) + 1)]))
    for i, n in enumerate(sizes, 1):
        (d / f"page-{i:02d}.png").write_bytes(b"\x89PNG" + b"\x00" * (n - 4))
    return d


def test_the_pictures_one_read_sends_stay_under_about_4_mb():
    with tempfile.TemporaryDirectory() as t:
        d = _big_read(t, [800_000] * 6)
        h = DA.handout(d.parent, "BIG-1")
        assert h["sent_pages"] == [1, 2, 3] and h["left_out"] == [4, 5, 6] and h["more_pages"] == [4, 5, 6], h["sent_pages"]
        assert sum(len(b) for _, _, b in h["pictures"]) <= DA.PICTURE_BYTES
        assert set(h.get("page_text") or {}) <= {1, 2, 3}, h.get("page_text")
        blocks = M._handout(h).blocks
        sent = sum(len(b["data"]) for b in blocks if b["type"] == "image")
        assert sent <= 4.2 * 2 ** 20 and len([b for b in blocks if b["type"] == "image"]) == 3, sent
        head = blocks[0]["text"]
        assert "under about 4 MB" in head and "4, 5, 6 were left out" in head and "4-6" in head, head
        rest = DA.handout(d.parent, "BIG-1", "4-6")                       # asked for: the pages left out come next
        assert rest["sent_pages"] == [4, 5, 6] and not rest.get("left_out"), rest["sent_pages"]

        small = DA.handout(_big_read(Path(t) / "s", [50_000] * 3).parent, "BIG-1")   # most reads: nothing changes
        assert small["sent_pages"] == [1, 2, 3] and "left_out" not in small and "low_dpi" not in small


def test_a_first_page_too_big_alone_is_drawn_again_at_a_lower_dpi():
    with tempfile.TemporaryDirectory() as t:
        d = _big_read(t, [DA.PICTURE_BYTES + 10, 1000])
        asked, was = [], PR.render_png
        try:
            PR.render_png = lambda pdf, page, dpi=110, band=None: asked.append((page, dpi)) or b"\x89PNG" + b"\x00" * (
                DA.PICTURE_BYTES + 1 if dpi > 72 else 5000)
            h = DA.handout(d.parent, "BIG-1")
        finally:
            PR.render_png = was
        assert asked == [(1, 100), (1, 72)] and h["low_dpi"] == {"page": 1, "dpi": 72}, (asked, h.get("low_dpi"))
        assert h["sent_pages"] == [1, 2] and sum(len(b) for _, _, b in h["pictures"]) <= DA.PICTURE_BYTES
        assert "page 1 was drawn at 72 dpi" in M._handout(h).blocks[0]["text"]


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
    print("ok")
