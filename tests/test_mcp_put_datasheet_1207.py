"""put_datasheet over MCP (2026-12-07): a read that says needs_pdf asked the assistant to save the PDF at a path, and
assistant_answer refuses until that file is there, but Claude Desktop and claude.ai cannot save files, so the read
could never be done from them. put_datasheet takes the PDF (a link ecadlib downloads, or the bytes) and saves it where
the read expects it, after checking it is a whole PDF that opens and names the part.
    python3 -m tests.run_all test_mcp_put_datasheet_1207"""
import base64
from unittest import mock

from ecadlib import datasheet as D, ds_assistant as DA, mcp_server as M
from ecadlib.app import Workspace
from tests import test_datasheet_batch as TB, test_ds_assistant as TA
from tests.fixtures_lite import lite
from tests.test_mcp_assistant_reads import _body, _rpc

LCSC = "https://www.lcsc.com/datasheet/C9999.pdf"


def _pdf(name="DSPART1"):
    return TB.pdf_with([f"{name} buck converter", "Pin Functions", "Package outline RGT0016C"])


def _workspace(d):
    """--offline, BOM2, only DSPART2's PDF downloaded before: DSPART1's read waits with needs_pdf."""
    ws = Workspace(d, [], providers=["digikey"], offline=True)
    bom = str(ws.save_upload("bom.csv", TB.BOM2.encode()))
    D.PdfStore(ws.root / "http_cache", TB.PdfHTTP({LCSC: _pdf("DSPART2")}), offline=False).fetch(LCSC)
    return ws, bom


def _reads(ws, bom):
    return {w["part"]: w for w in _body(_rpc(ws, [("assistant_reads", {"bom": bom})])[1])["waiting"]}


def _pdfs(ws, bom):
    return DA.pdf_folder(DA.root(ws._librarian_dir(ws._bom_path(bom))))


@lite
def test_a_pdf_sent_as_base64_is_saved_and_the_read_then_has_its_pages(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-SECRET-123")    # never used
    api = TA._api()
    ws, bom = _workspace(tmp_path)
    with TB.patched(api):
        w = _reads(ws, bom)["DSPART1"]
        assert w["needs_pdf"] and not w["has_pdf"], w
        text = "\n".join(b["text"] for b in _rpc(ws, [("assistant_read", {"bom": bom, "id": w["id"]})])[1]["content"]
                         if b["type"] == "text")
        assert "put_datasheet" in text and w["needs_pdf"] in text, text[:800]     # the path stays for clients that can

        r = _rpc(ws, [("put_datasheet", {"bom": bom, "id": w["id"],
                                         "content_base64": base64.b64encode(_pdf()).decode()})])[1]
        assert not r["isError"], r
        got = _body(r)
        assert got["saved"] == "pdfs/DSPART1.pdf" and got["part"] == "DSPART1" and got["reads"] == [w["id"]], got
        assert "assistant_reads" in got["next"] and got["pages"] == 3, got
        assert (_pdfs(ws, bom) / "DSPART1.pdf").read_bytes() == _pdf()

        again = _reads(ws, bom)["DSPART1"]                                     # the next run reads the saved PDF
        assert again["has_pdf"] and again["pages"] >= 1 and "needs_pdf" not in again, again
    assert api.calls == []


@lite
def test_what_is_not_this_parts_whole_pdf_is_refused_and_nothing_saved(tmp_path):
    ws, bom = _workspace(tmp_path)
    with TB.patched(TA._api()):
        rid = _reads(ws, bom)["DSPART1"]["id"]
    whole = _pdf()
    for data, said in ((b"<html><body>Access denied</body></html>", "not a PDF"),
                       (whole[:len(whole) // 2], "cut off"),
                       (b"%PDF-1.7\n" + b"\x00garbage" * 40 + b"\n%%EOF\n", "nothing saved"),
                       (_pdf("BAV99"), "not DSPART1's datasheet")):
        r = _rpc(ws, [("put_datasheet", {"bom": bom, "id": rid, "content_base64": base64.b64encode(data).decode()})])[1]
        msg = r["content"][0]["text"]
        assert r["isError"] and said in msg and "nothing saved" in msg, (said, msg)
    r = _rpc(ws, [("put_datasheet", {"bom": bom, "id": rid, "content_base64": "not base64 at all!"})])[1]
    assert r["isError"] and "not valid base64" in r["content"][0]["text"], r
    r = _rpc(ws, [("put_datasheet", {"bom": bom, "part": "NOSUCHPART", "content_base64": base64.b64encode(whole).decode()})])[1]
    assert r["isError"] and "not a part of this BOM" in r["content"][0]["text"], r
    r = _rpc(ws, [("put_datasheet", {"bom": bom, "id": rid})])[1]
    assert r["isError"] and "url" in r["content"][0]["text"], r
    assert not _pdfs(ws, bom).exists() or not any(_pdfs(ws, bom).iterdir())


@lite
def test_an_oversize_pdf_is_refused(tmp_path, monkeypatch):
    ws, bom = _workspace(tmp_path)
    with TB.patched(TA._api()):
        rid = _reads(ws, bom)["DSPART1"]["id"]
    monkeypatch.setattr(Workspace, "PUT_MAX", 1000)
    r = _rpc(ws, [("put_datasheet", {"bom": bom, "id": rid, "content_base64": base64.b64encode(b"%PDF-" + b"x" * 2000).decode()})])[1]
    assert r["isError"] and "more than" in r["content"][0]["text"] and "nothing saved" in r["content"][0]["text"], r
    try:                                                                       # (the bytes too, past the base64 check)
        ws.put_datasheet(bom, None, rid, None, b"%PDF-" + b"x" * 1200)
        raise AssertionError("an oversize PDF was taken")
    except ValueError as e:
        assert "more than" in str(e), e
    assert not (_pdfs(ws, bom) / "DSPART1.pdf").exists()


@lite
def test_a_link_goes_through_ecadlibs_own_downloader(tmp_path):
    ws, bom = _workspace(tmp_path)
    with TB.patched(TA._api()):
        rid = _reads(ws, bom)["DSPART1"]["id"]
    calls = []

    def fetch(store, url, where="", **kw):
        calls.append((url, kw))
        if "dead" in url:
            raise D.DatasheetError(f"{url}: HTTP 404")
        return _pdf(), {"url": url}
    with mock.patch.object(D.PdfStore, "fetch", fetch):
        bad = _rpc(ws, [("put_datasheet", {"bom": bom, "part": "DSPART1", "url": "https://maker.example/dead.pdf"})])[1]
        ok = _rpc(ws, [("put_datasheet", {"bom": bom, "part": "dspart1", "url": " https://maker.example/ds.pdf "})])[1]
    assert bad["isError"] and "HTTP 404" in bad["content"][0]["text"] and "nothing saved" in bad["content"][0]["text"], bad
    assert not ok["isError"] and _body(ok)["reads"] == [rid], ok
    url, kw = calls[-1]
    assert url == "https://maker.example/ds.pdf" and kw.get("mpn") == "DSPART1" and kw.get("public") is True, calls
    assert kw.get("handoff") is False
    assert (_pdfs(ws, bom) / "DSPART1.pdf").read_bytes() == _pdf()

    ws.mcp_options = M.Options(confine=True)                                   # served over HTTP: https links only
    with mock.patch.object(D.PdfStore, "fetch", fetch):
        r = _rpc(ws, [("put_datasheet", {"bom": bom, "id": rid, "url": "http://192.168.1.2/ds.pdf"})])[1]
    assert r["isError"] and "https" in r["content"][0]["text"] and len(calls) == 2, r


@lite
def test_a_scan_with_no_text_is_saved_but_said_unconfirmed_and_its_read_flagged(tmp_path):
    """mentions_part can't tell a PDF with no text layer: it was saved for any part, unsaid (MCP test 2026-12-07). It
    is still saved (a part whose only datasheet is a scan has no other way in over MCP), but the answer says it is
    unconfirmed, and the read of it carries the review line that keeps the part with a person."""
    from tests import test_crosscheck as TC
    from tests.test_review1123_round2_second_read import scan_pdf
    api = TA._api()
    ws, bom = _workspace(tmp_path)
    with TB.patched(api):
        rid = _reads(ws, bom)["DSPART1"]["id"]
        r = _rpc(ws, [("put_datasheet", {"bom": bom, "id": rid, "content_base64": base64.b64encode(scan_pdf()).decode()})])[1]
        assert not r["isError"], r
        got = _body(r)
        assert got["confirmed"] is False and "could not confirm" in got["note"] and "DSPART1" in got["note"], got
        assert "held" in got["note"] and got["next"].startswith(got["note"]) and "assistant_reads" in got["next"], got
        assert (_pdfs(ws, bom) / "DSPART1.pdf").read_bytes() == scan_pdf()
        again = _reads(ws, bom)["DSPART1"]
        assert again["has_pdf"] and "needs_pdf" not in again, again
        a = _rpc(ws, [("assistant_answer", {"bom": bom, "id": again["id"], "answer": D.to_wire(TC.first())})])[1]
        assert not a["isError"], a
        r = _body(_rpc(ws, [("assistant_reads", {"bom": bom})])[1])          # built from the scan: held, and said why
        assert "DSPART1" in r["held_parts"], r
        review = (ws._librarian_dir(ws._bom_path(bom)) / "review.md").read_text(encoding="utf-8")
        assert "no text to tell by that it is DSPART1's" in review, review[-3000:]

        ok = _body(_rpc(ws, [("put_datasheet", {"bom": bom, "part": "DSPART1",
                                                "content_base64": base64.b64encode(_pdf()).decode()})])[1])
        assert ok["confirmed"] is True and "could not confirm" not in ok["note"] and ok["replaced"], ok
    assert api.calls == []


@lite
def test_a_part_with_no_datasheet_link_is_named_with_put_datasheet(tmp_path):
    """No link: no read waits for it, so needs_pdf never named it and nothing pointed to put_datasheet."""
    from tests.test_no_link_assistant_pdf_1120 import NO_LINK
    api = TA._api()
    ws = Workspace(tmp_path, [], providers=["digikey"], offline=True)
    bom = str(ws.save_upload("bom.csv", NO_LINK.encode()))
    with TB.patched(api):
        r = _body(_rpc(ws, [("assistant_reads", {"bom": bom})])[1])
        assert r["no_datasheet"] == ["DSPART1"] and "put_datasheet" in r["next"] and "DSPART1" in r["next"], r
        got = _body(_rpc(ws, [("put_datasheet", {"bom": bom, "part": "DSPART1",
                                                 "content_base64": base64.b64encode(_pdf()).decode()})])[1])
        assert got["saved"] == "pdfs/DSPART1.pdf" and got["confirmed"], got
        r = _body(_rpc(ws, [("assistant_reads", {"bom": bom})])[1])
        assert "no_datasheet" not in r and "DSPART1" in {w["part"] for w in r["waiting"]}, r
    assert api.calls == []

    ws2 = Workspace(tmp_path / "two", [], providers=["digikey"], offline=True)   # every part linked: no such line
    bom2 = str(ws2.save_upload("bom.csv", TB.BOM2.encode()))
    with TB.patched(api):
        r = _body(_rpc(ws2, [("assistant_reads", {"bom": bom2})])[1])
    assert "no_datasheet" not in r and "no datasheet link" not in r["next"], r


def test_put_datasheet_is_listed_with_the_free_reads():
    tool = next(t for t in M.TOOLS if t["name"] == "put_datasheet")
    assert "put_datasheet" in M.CORE and "put_datasheet" in M.OPEN_WORLD and "put_datasheet" not in M.READ_ONLY
    assert tool["annotations"]["openWorldHint"] and "content_base64" in tool["inputSchema"]["properties"]
    assert "put_datasheet" in M.INSTRUCTIONS


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
    print("ok")
