"""A datasheet PDF the assistant hands over is not trusted like one ecadlib downloaded (MCP test 2026-12-22). A PDF the
assistant wrote itself, sent with put_datasheet, was taken ahead of the BOM's own link; the read, the second read and
the PDF's text then agreed with each other, and the wrong part was released while the plan cited the maker's address.
A PDF ecadlib downloaded itself from the part's own link or its maker's site still releases parts.
    python3 -m tests.run_all test_mcp_handed_pdf_1222"""
import base64, json, tempfile
from pathlib import Path
from unittest import mock

from ecadlib import datasheet as D, ds_assistant as DA, librarian as L, messages as MS
from tests import test_crosscheck as TC, test_datasheet_batch as TB, test_ds_assistant as TA
from tests.fixtures_lite import lite
from tests.test_mcp_assistant_reads import _body, _rpc
from tests.test_mcp_put_datasheet_1207 import _pdf, _pdfs, _workspace

TI = "https://www.ti.com/lit/ds/symlink/testpart.pdf"


def _named():
    return TB.pdf_with(["TESTPART1 buck converter", "Pin Functions", "Package outline RGT0016C"])


def _read_from(d, url):
    """Both reads answered and agreeing, from a PDF handed over as put_datasheet saves it."""
    base = DA.root(Path(d) / "out")
    DA.pdf_folder(base).mkdir(parents=True)
    (DA.pdf_folder(base) / "TESTPART1.pdf").write_bytes(_named())
    if url != "no note":
        DA.note_pdf(base, "TESTPART1", _named(), url)
    api = TA._api()
    for answer in (TC.first(), TC.check_answer()):                    # the first read, then its second read
        try:
            TA._read(d, api, part="TESTPART1")
        except D.AssistantPending:
            pass
        (w,) = DA.waiting(base)
        (base / w / "answer.json").write_text(json.dumps(answer), encoding="utf-8")
    return TA._read(d, api, part="TESTPART1")[1]


def _released(got):
    return L.read_confirmed({"cross_check": got["cross_check"], "needs_review": got["needs_review"]}, {}, ["footprint"])


def test_two_agreeing_reads_of_a_handed_over_pdf_wait_for_a_person():
    for url in (None, "no note", "https://files.example.com/testpart.pdf"):
        with tempfile.TemporaryDirectory() as d:
            got = _read_from(d, url)
            assert not _released(got), (url, got["needs_review"])
            line = next(r for r in got["needs_review"] if "handed over by your assistant" in r)
            assert L.unsure_read(str(line)) and L.not_this_part(str(line)), line      # by its words too, read back
            assert "supplied the datasheet" in MS.explain_all([str(line)])[0]["text"], line


def test_a_pdf_ecadlib_got_from_the_maker_or_the_parts_link_still_releases():
    for url in (TI, TC.URL):
        with tempfile.TemporaryDirectory() as d:
            got = _read_from(d, url)
            assert _released(got), (url, got["needs_review"], got["cross_check"])


def test_where_a_pdf_came_from():
    with tempfile.TemporaryDirectory() as d:
        DA.note_pdf(d, "P/1", b"%PDF-a", TI)
        name = DA.pdf_name("P/1")
        assert DA.unvouched(d, name, b"%PDF-a", "Texas Instruments") is None
        assert DA.unvouched(d, name, b"%PDF-a") is None
        assert TI in DA.unvouched(d, name, b"%PDF-a", "Murata")            # another maker's site
        DA.note_pdf(d, "P/1", b"%PDF-a", "https://cdn.example/x.pdf", "http://www.lcsc.com/p1.pdf")   # its own link,
        assert DA.unvouched(d, name, b"%PDF-a", "", ["https://www.lcsc.com/p1.pdf"]) is None          # redirected
        assert DA.unvouched(d, name, b"%PDF-a", "", ["https://other.example/p1.pdf"])
        DA.note_pdf(d, "P/1", b"%PDF-a", "https://cdn.example/x.pdf", TI)  # a maker's address that leads elsewhere
        assert DA.unvouched(d, name, b"%PDF-a", "Texas Instruments")
        assert DA.unvouched(d, name, b"%PDF-b", "Texas Instruments")       # the file was changed since


@lite
def test_put_datasheet_keeps_where_it_came_from_and_says_it_waits(tmp_path):
    ws, bom = _workspace(tmp_path)
    with TB.patched(TA._api()):
        _rpc(ws, [("assistant_reads", {"bom": bom})])
    sent = _body(_rpc(ws, [("put_datasheet", {"bom": bom, "part": "DSPART1",
                                              "content_base64": base64.b64encode(_pdf()).decode()})])[1])
    assert "waits for a person" in sent["note"] and "url" in sent["note"], sent
    note = _pdfs(ws, bom) / "DSPART1.source.json"
    assert json.loads(note.read_text())["url"] is None
    with mock.patch.object(D.PdfStore, "fetch", lambda *a, **k: (_pdf(), {"url": "https://short.example/x", "final_url": TI})):
        got = _body(_rpc(ws, [("put_datasheet", {"bom": bom, "part": "DSPART1", "url": "https://short.example/x"})])[1])
    assert "note" not in got and json.loads(note.read_text())["url"] == TI, got


def test_a_free_check_against_a_handed_over_pdf_waits_for_a_person():
    """A KiCad part checked against the PDF (Run.datasheet_pdf) rather than read from it."""
    with tempfile.TemporaryDirectory() as d:
        run = L.Run(Path(d) / "out", None, None, [], ["kicad"], rules={"datasheet": {"reader": "assistant"}})
        base = DA.root(run.out)
        DA.pdf_folder(base).mkdir(parents=True)
        (DA.pdf_folder(base) / "TESTPART1.pdf").write_bytes(_named())
        st = {"verify": [], "found": {}, "maker": ""}
        data, _ = run.datasheet_pdf({"name": "TESTPART1"}, {}, {}, st, "TESTPART1")
        assert data == _named() and len(st["verify"]) == 1 and "handed over" in st["verify"][0], st
        DA.note_pdf(base, "TESTPART1", _named(), TI)
        st["verify"] = []
        run.datasheet_pdf({"name": "TESTPART1"}, {}, {}, st, "TESTPART1")
        assert st["verify"] == [], st
