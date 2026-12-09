"""Pin-out files, fifth review (2026-12-08): a bank written out in words ("I/O Bank 1") gave the generic I/O pins its
words for a number, a workbook part written in UTF-16 with no byte-order mark and a space or a line break first hid its
cells and its raised marks, and a paid search whose answer could not be priced or read (or a datasheet downloaded on
one run and sent as its link on the next) was paid for again on every run."""
import hashlib
import io
import json
import tempfile
import zipfile
from pathlib import Path

from ecadlib import datasheet as D, ds_route as DR, ds_search as WS, pinout_files as P
from tests import test_pinout_files_1208 as T
from tests.fixtures_lite import lite
from tests.test_pinout_review3_1208 import shared_strings_xlsx
from tests.test_pinout_review4_1208 import bare_book
from tests.test_pinout_review_1208 import job, refused, search_reader

KEY = "EPM240F100C5N pin-out file"


def _ws(d):
    f = Path(d) / "out" / "datasheet" / "web_search.json"
    return json.loads(f.read_text()) if f.exists() else {}


def _cost_lines(d):
    f = Path(d) / "out" / "datasheet" / "cost.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []


# ---------------------------------------------------------------- a bank in words
def test_a_bank_written_out_in_words_gives_the_io_names_its_number():
    for style, want in (("Bank {n}", "IO1_A1"), ("I/O Bank {n}", "IO1_A1"), ("IO Bank {n}", "IO1_A1"),
                        ("IO Bank{n}", "IO1_A1"), ("BANK{n}", "IO1_A1"), ("{n}A", "IO1A_A1"), ("{n}", "IO1_A1")):
        rows = T.altera_rows()
        for r in rows:
            r[0] = r[0] and style.format(n=r[0][1:])
        pins = T.by_ball(P.read(T.altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, grid=T.FBGA))
        assert pins["A1"] == want and pins[T.FBGA[14]] == want.replace("_A1", f"_{T.FBGA[14]}") + "/GCLK1", \
            (style, pins["A1"], pins[T.FBGA[14]])
    for cell, says in (("Bank", "general I/O pin"), ("IO", "general I/O pin"), ("I/O Bank", "two words"),
                       ("Bank A", "two words")):                  # a bank cell that names no bank
        rows = T.altera_rows()
        for r in rows:
            r[0] = r[0] and cell
        refused(T.altera_txt(rows=rows), "EPM240F100C5N", ["F100"], 100, T.FBGA, says)
    assert [n for _, n in P.named([("A1", "IO", "", "Bottom"), ("A2", "IO", "", "BL")])] == ["IOBottom_A1", "IOBL_A2"]


# ---------------------------------------------------------------- a UTF-16 part with no byte-order mark
def _undeclared(data, part, lead, enc):
    """The workbook with one part's XML declaration left off and written in enc, lead (a space, a line break) first:
    no byte-order mark, and no "<" as its first character."""
    zin, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in zin.infolist():
            b = zin.read(info.filename)
            if info.filename == part:
                text = b.decode("utf-8")
                b = (lead + (text.split("?>", 1)[1] if text.startswith("<?xml") else text)).encode(enc)
            z.writestr(info.filename, b)
    return out.getvalue()


@lite
def test_a_utf16_part_with_no_byte_order_mark_is_counted_and_its_marks_seen(monkeypatch):
    for head, enc in ((b" \x00<\x00", "utf-16-le"), (b"\x00\n\x00<", "utf-16-be"), (b"\r\x00\x00\x00", "utf-32-le"),
                      (b"\x00\x00\x00\t", "utf-32-be"), (b"<\x00?\x00", "utf-16-le"), (b"<?xm", None),
                      (b"\xef\xbb\xbf<", None), (b"\x89PNG", None)):
        assert P._xml_encoding(head) == enc, (head, enc)
    leads = [(enc, lead) for enc in ("utf-16-le", "utf-16-be") for lead in (" ", "\n", "\r\n", "\t")]
    for enc, lead in leads:                           # a raised footnote 1 after VCC in the strings part: seen
        marked = _undeclared(shared_strings_xlsx("xl/sharedStrings.xml"), "xl/sharedStrings.xml", lead, enc)
        assert P._superscripted(zipfile.ZipFile(io.BytesIO(marked))), (enc, lead)
        refused(marked, "ICE40HX8K-BG121", ["BG121"], 121, T.BG, "no usable name ('VCC1')")
    monkeypatch.setattr(P, "MAX_CELLS", 100)
    cells = lambda data: P._xml_cells(zipfile.ZipFile(io.BytesIO(data)))
    for enc, lead in leads:                           # its cells counted before openpyxl builds them
        assert cells(_undeclared(bare_book(50), "xl/worksheets/sheet1.xml", lead, enc)) == 50, (enc, lead)
        big = _undeclared(bare_book(500), "xl/worksheets/sheet1.xml", lead, enc)
        assert cells(big) > 100 and P.tables(big) == [], (enc, lead)


# ---------------------------------------------------------------- a search paid for whose answer can't be priced
class Answer:
    """The model's web search answer (nothing sent): its links, with a "model" field of the shape given."""
    def __init__(self, model="claude-haiku-5-5", body=None):
        self.sent, self.model, self.body = [], model, body

    def messages(self, body, headers=None):
        self.sent.append(body)
        if self.body is not None:
            return self.body
        return {"model": self.model, "stop_reason": "end_turn",
                "content": [{"type": "text", "text": '{"urls": ["https://www.maker.example/docs/epm240.txt"]}'}],
                "usage": {"input_tokens": 60000, "output_tokens": 400, "server_tool_use": {"web_search_requests": 3}}}


def _reader(d, client, **ds):
    from tests.test_datasheet_batch import KEY as API_KEY, PdfHTTP
    return D.Reader(Path(d) / "out", Path(d) / "cache", key=API_KEY, log=None, client=client, http=PdfHTTP({}),
                    rules={"datasheet": dict({"cross_check": "off", "web_search": True, "web_search_pinout": True,
                                              "max_cost_usd": 5}, **ds)})


@lite
def test_a_search_answer_that_cant_be_priced_is_billed_once_at_its_worst_case(monkeypatch):
    assert DR.billed_model("claude-haiku-5-5", {"model": ["claude-opus-5-5"]}) == "claude-haiku-5-5"
    assert DR.billed_model("claude-haiku-5-5", ["claude-opus-5-5"]) == "claude-haiku-5-5"
    for model in (["claude-haiku-5-5"], {"id": "claude-haiku-5-5"}, 5):   # an odd "model" field: priced as asked
        with tempfile.TemporaryDirectory() as d:
            sent = []
            for _ in range(3):
                cl = Answer(model)
                _reader(d, cl)._pinout_pins(job({"sha256": "ab" * 32}), T.bga_ext())
                sent += cl.sent
            assert len(sent) == 1 and len(_cost_lines(d)) == 1, (model, len(sent))
            assert _ws(d)[KEY]["links"] == ["https://www.maker.example/docs/epm240.txt"], _ws(d)
    # anything else that breaks once the answer is back: its worst case held and written down, not asked again
    monkeypatch.setattr(WS, "usd", lambda *a, **kw: (_ for _ in ()).throw(TypeError("a price that can't be read")))
    with tempfile.TemporaryDirectory() as d:
        sent, first = [], None
        for _ in range(3):
            cl = Answer()
            rd = _reader(d, cl)
            ext, lines = rd._pinout_pins(job({"sha256": "ab" * 32}), T.bga_ext())
            sent += cl.sent
            first = first if first is not None else rd.committed_usd
        cost = _cost_lines(d)
        assert len(sent) == 1 and len(cost) == 1 and cost[0]["how"] == "estimate" and first > 0, (len(sent), cost)
        assert ext["pins"] == [] and _ws(d)[KEY].get("none"), _ws(d)


def test_a_datasheet_or_drawing_search_whose_answer_cant_be_read_is_made_once():
    from tests.test_ds_route import pdf_lines
    unread = [{"model": "claude-haiku-5-5", "stop_reason": "end_turn", "content": [], "usage": {}}]   # (no object)
    with tempfile.TemporaryDirectory() as d:
        sent = []
        for run in range(3):
            cl = Answer(body=unread)
            attempts = []
            got = _reader(d, cl)._web_search("XC7A35T-1CSG324C", "BGA-324", attempts, "AMD")
            sent += cl.sent
            assert got == (None, None), got
        assert len(sent) == 1 and len(_cost_lines(d)) == 1 and _ws(d)["XC7A35T-1CSG324C"].get("none"), _ws(d)
        assert "found no PDF of it" in attempts[-1]["error"], attempts
    sheet = pdf_lines([["XC7A35T-1CSG324C Artix-7 FPGA data sheet", "Package: CSG324, see the package user guide"]])
    texts = DR.page_texts(sheet)
    with tempfile.TemporaryDirectory() as d:
        sent, said = [], []
        for run in range(3):
            cl = Answer(body=unread)
            attempts = []
            got = _reader(d, cl)._package_search(sheet, texts, "XC7A35T-1CSG324C", "BGA-324", {"sha256": "cd" * 32},
                                                 attempts, "AMD", ["CSG324"])
            sent += cl.sent
            said.append(" ".join((got or (None, {}))[1].get("outline_missing") or []))
        assert len(sent) == 1 and len(_cost_lines(d)) == 1, len(sent)
        assert _ws(d)["XC7A35T-1CSG324C package drawing"].get("none") and "could not be read" in said[0], (_ws(d), said)


# ---------------------------------------------------------------- one datasheet, downloaded or sent as its link
def test_the_same_datasheet_downloaded_or_sent_as_its_link_is_searched_for_once():
    url = "https://x.example/ds.pdf"
    as_link, downloaded = {"url": url, "sent_as": "url"}, {"url": url, "sha256": "ab" * 32}
    for order in ((as_link, downloaded, as_link), (downloaded, as_link, downloaded)):
        with tempfile.TemporaryDirectory() as d:
            s = []
            for prov in order:
                j = dict(job(prov), url=url)
                if "sha256" not in prov:
                    j["src_hash"] = "url" + hashlib.sha256(url.encode()).hexdigest()   # (as Reader.read keys it)
                search_reader(d, {T.TXT: b"no table here"}, s)._pinout_pins(j, T.bga_ext())
            assert s == ["pinout"], (order[0], s)
    with tempfile.TemporaryDirectory() as d:          # another datasheet (another link, another file): searched for
        s = []
        for prov in (downloaded, {"url": "https://x.example/other.pdf", "sha256": "ef" * 32}):
            search_reader(d, {T.TXT: b"no table here"}, s)._pinout_pins(dict(job(prov), url=prov["url"]), T.bga_ext())
        assert s == ["pinout", "pinout"], s
