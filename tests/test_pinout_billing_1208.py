"""The pin-out search's money and memory (second review 2026-12-08 of the pin-out finder).

A search is billed. What it found is kept in <out>/datasheet/web_search.json ("<part> pin-out file") on every way out
(pins, two files that disagree, nothing that reads), with the links that may still give a file (a site that was
down, a web page that may be a bot check, two files that disagree) tried again on later runs for free; the file that
read is read first on every later run, offline too, whoever found it (a search or a product page); a web page is never
kept on disk as a file; a run that sends nothing (an estimate, an eval's --cached-only re-score, a replay, an offline
run) makes no search."""
import datetime
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from ecadlib import datasheet as D
from tests import test_pinout_files_1208 as T
from tests.test_pinout_review_1208 import job, pinout_lines, search_reader

KEY = "EPM240F100C5N pin-out file"
PROV = {"sha256": "ab" * 32}
NOT_FOUND = b"<!DOCTYPE html><html><head><title>Page not found</title></head><body>Sorry.</body></html>"


def _ws(d):
    f = Path(d) / "out" / "datasheet" / "web_search.json"
    return json.loads(f.read_text()) if f.exists() else {}


def test_a_rescore_a_replay_or_an_estimate_makes_no_billed_search():
    from ecadlib import ds_search as WS
    from ecadlib.eval import runner as ER
    from tests import test_datasheet_batch as TB
    calls, was = [], WS.search
    WS.search = lambda *a, **k: calls.append(k.get("kind")) or ([T.TXT], {}, [], None)
    rules = {"datasheet": {"web_search": True, "web_search_pinout": True}}
    try:
        with tempfile.TemporaryDirectory() as d:
            for kw, said in (({"cached_only": True}, "--cached-only sends nothing"),
                             ({"replay": Path(d) / "rec"}, "a replay sends nothing")):
                rd = ER.EvalReader(Path(d) / "lib", Path(d) / "cache", TB.KEY, rules, TB.PdfHTTP({}),
                                   log=lambda *a: None, **kw)
                attempts = []
                assert rd._search_links("EPM240F100C5N", "BGA-100", attempts, kind="pinout") is None
                assert attempts[0]["error"] == f"not searched: {said}", attempts
            live = ER.EvalReader(Path(d) / "lib", Path(d) / "cache", TB.KEY, rules, TB.PdfHTTP({}), log=lambda *a: None)
            assert live._no_search() is None
            est = ER.EvalReader(Path(d) / "lib", Path(d) / "cache", None, rules, TB.PdfHTTP({}), log=lambda *a: None)
            assert est.estimate_only and est._no_search() == "an estimate sends nothing"
    finally:
        WS.search = was
    assert calls == []


def test_two_files_that_disagree_are_paid_for_once_and_read_again_for_free():
    txt2 = "https://www.maker.example/docs/epm240_v1_5.txt"
    rows = T.altera_rows()
    rows[3][2] = "VCCIO1"                                        # one pad named differently in another revision
    with tempfile.TemporaryDirectory() as d:
        s = []
        for _ in range(3):
            rd = search_reader(d, {T.TXT: T.altera_txt(), txt2: T.altera_txt(rows=rows)}, s, found=(T.TXT, txt2))
            ext, lines = pinout_lines(rd, PROV)
            assert ext["pins"] == [] and "give it different pins" in lines[0], lines
        assert s == ["pinout"], s
        assert _ws(d)[KEY]["none"] == PROV["sha256"] and _ws(d)[KEY]["links"] == [T.TXT, txt2], _ws(d)


def test_a_file_whose_site_was_down_is_read_next_run_without_a_search():
    with tempfile.TemporaryDirectory() as d:
        s = []
        ext, lines = pinout_lines(search_reader(d, {T.TXT: 503}, s), PROV)
        assert ext["pins"] == [] and "could not be downloaded (failed)" in lines[0], lines
        assert _ws(d)[KEY]["links"] == [T.TXT], _ws(d)
        ext, lines = pinout_lines(search_reader(d, {T.TXT: T.altera_txt()}, s), PROV)   # the site is back
        assert len(ext["pins"]) == 100 and s == ["pinout"], (lines, s)
        assert _ws(d) == {KEY: T.TXT}


def test_a_file_the_reader_refuses_or_a_dead_link_is_not_tried_again():
    with tempfile.TemporaryDirectory() as d:
        gone = "https://www.maker.example/docs/old.txt"
        s = []
        ext, lines = pinout_lines(search_reader(d, {T.TXT: T.altera_txt("EPM570"), gone: 404}, s, found=(T.TXT, gone)),
                                  PROV)                         # (another density's file: the reader refuses it)
        assert ext["pins"] == [] and _ws(d)[KEY]["none"] == PROV["sha256"] and "links" not in _ws(d)[KEY], _ws(d)


def test_a_web_page_is_never_kept_as_the_file():
    from tests import test_datasheet_batch as TB
    with tempfile.TemporaryDirectory() as d:
        st = D.PdfStore(Path(d), TB.PdfHTTP({T.TXT: NOT_FOUND}), sleep=lambda s: None)
        assert st.file_bytes(T.TXT)[0] == NOT_FOUND                  # read now ...
        st.keep_file(T.TXT, NOT_FOUND)
        assert not list(st.dir.glob("*.file*"))                     # ... never kept
        st = D.PdfStore(Path(d), TB.PdfHTTP({T.TXT: T.altera_txt()}), sleep=lambda s: None)
        assert st.file_bytes(T.TXT)[0] == T.altera_txt() and not list(st.dir.glob("*.file*"))   # only the file
        st.keep_file(T.TXT, T.altera_txt())                         # that gave the pins is kept
        assert len(list(st.dir.glob("*.file*"))) == 2
        f = next(st.dir.glob("*.file"))                          # a page kept by an older version, its record whole
        f.write_bytes(NOT_FOUND)
        meta = Path(str(f) + ".json")
        meta.write_text(json.dumps(dict(json.loads(meta.read_text()), sha256=hashlib.sha256(NOT_FOUND).hexdigest())))
        st = D.PdfStore(Path(d), TB.PdfHTTP({T.TXT: T.altera_txt()}), sleep=lambda s: None)
        assert st.file_bytes(T.TXT)[0] == T.altera_txt() and st.http.fetched == [T.TXT], st.http.fetched


def test_a_saved_link_that_turns_into_a_web_page_is_kept_to_try_with_no_search_for_now():
    with tempfile.TemporaryDirectory() as d:
        s = []
        ext, _ = pinout_lines(search_reader(d, {T.TXT: T.altera_txt()}, s), PROV)
        assert len(ext["pins"]) == 100 and _ws(d) == {KEY: T.TXT}
        shutil.rmtree(Path(d) / "cache")                         # the download cache cleared
        ext, lines = pinout_lines(search_reader(d, {T.TXT: NOT_FOUND}, s), PROV)   # a soft 404, or a bot check
        assert ext["pins"] == [] and lines == ["no pin-out file: the datasheet names few of the package's balls, and "
                                               f"{T.TXT}: a web page now, not the file that read before"], lines
        assert s == ["pinout"] and _ws(d)[KEY]["links"] == [T.TXT], (s, _ws(d))   # no search paid for it
        ext, lines = pinout_lines(search_reader(d, {T.TXT: T.altera_txt()}, s), PROV)   # the site serves it again
        assert len(ext["pins"]) == 100 and s == ["pinout"] and _ws(d) == {KEY: T.TXT}, (lines, s)
        shutil.rmtree(Path(d) / "cache")
        pinout_lines(search_reader(d, {T.TXT: NOT_FOUND}, s), PROV)
        ws = _ws(d)                                              # the file moved for good: searched for again
        ws[KEY]["at"] = (datetime.date.today() - datetime.timedelta(days=31)).isoformat()   # after the days
        (Path(d) / "out" / "datasheet" / "web_search.json").write_text(json.dumps(ws))
        pinout_lines(search_reader(d, {T.TXT: NOT_FOUND}, s), PROV)
        assert s == ["pinout", "pinout"], s


def test_a_file_a_product_page_gave_is_read_offline_and_with_the_page_down():
    j = dict(job(dict(PROV, url=T.SHEET, page_url=T.PAGE)), url=T.SHEET, links=[T.PAGE])
    with tempfile.TemporaryDirectory() as d:
        s = []
        ext, _ = search_reader(d, {T.PAGE: T.HTML, T.TXT: T.altera_txt()}, s)._pinout_pins(dict(j), T.bga_ext())
        assert len(ext["pins"]) == 100 and _ws(d) == {KEY: T.TXT}
        ext, lines = search_reader(d, {}, s, offline=True)._pinout_pins(dict(j), T.bga_ext())
        assert len(ext["pins"]) == 100, lines
        rd = search_reader(d, {T.PAGE: 503, T.TXT: T.altera_txt()}, s)
        ext, _ = rd._pinout_pins(dict(j), T.bga_ext())
        assert len(ext["pins"]) == 100 and s == [] and rd.store.http.fetched == [], rd.store.http.fetched


def test_a_search_that_found_only_web_pages_says_so():
    page = "https://www.maker.example/support/max-ii-pin-out-files.html"
    html = b"<!DOCTYPE html><html><body><h1>MAX II Pin-Out Files</h1><div id='files'></div></body></html>"
    with tempfile.TemporaryDirectory() as d:
        ext, lines = pinout_lines(search_reader(d, {page: html}, [], found=(page,)), PROV)
    from ecadlib import messages as M
    assert ext["pins"] == [] and lines and "a web page that links no pin-out file" in lines[0], lines
    assert M.explain(lines[0])["code"] == "datasheet.pinout_missing"


def test_no_search_offline_and_it_says_so():
    with tempfile.TemporaryDirectory() as d:
        s = []
        ext, lines = pinout_lines(search_reader(d, {}, s, offline=True), PROV)
        assert s == [] and lines and "no web search for it: offline" in lines[0], lines
        assert _ws(d) == {}


def test_another_link_to_the_datasheet_is_never_downloaded_as_a_product_page():
    from tests import test_datasheet_batch as TB
    ds1 = "https://www.maker.example/view_document?document_id=49312"
    ds2 = "https://www.maker.example/view_document?document_id=49313"
    other = "https://cdn.maker.example/get?id=7"                 # a link a PDF was fetched from before
    pdf = TB.pdf_with(["MAX II Device Handbook EPM240 EPM570"] * 3)
    with tempfile.TemporaryDirectory() as d:
        rd = search_reader(d, {ds1: pdf, ds2: pdf, other: pdf}, [], web_search=False)
        rd.store.fetch(other)
        rd.store.http.fetched.clear()
        j = dict(job(dict(PROV, url=ds1)), url=ds1, links=[ds1, ds2, other])
        rd._pinout_pins(j, T.bga_ext())
        assert rd.store.http.fetched == [], rd.store.http.fetched
