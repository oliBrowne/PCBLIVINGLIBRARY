"""Offline tests for ecadlib.pdf_fetch and PdfStore's [datasheet] download chain: a datasheet link the maker's site
refuses to ecadlib's own request is tried again with a browser's headers, a Chrome TLS fingerprint (curl_cffi), and
last in the person's own browser (Downloads folder).

Nothing leaves this machine: the chain's logic runs on fakes, and the real ways run against a small web server on
127.0.0.1 that refuses scripts the way maker sites do (a 403 for a script's User-Agent, a cookie only a page script
sets).   python3 -m tests.test_pdf_fetch"""
import http.server, io, os, re, sys, threading, time
from pathlib import Path

from ecadlib import datasheet as D, pdf_fetch as PF, rules as RU
from tests import test_crosscheck as TC, test_datasheet_batch as TB
from tests.fixtures_lite import lite, skip

PDF = TC.pdf3()                                       # SYNTHETIC 3-page text PDF naming TESTPART


# ---------------------------------------------------------------- what counts as refused
def test_refused_moves_on_for_a_refusal_never_for_a_missing_file():
    page = b"<!doctype html><html><body>Access Denied. Reference #18.2f</body></html>"
    product = b"<html><body><a href='/files/testpart.pdf'>Datasheet</a></body></html>"
    link = lambda h: D.pdf_link(h, "https://www.maker.com/p/testpart")
    for status, data, err in ((403, page, None), (401, b"", None), (429, b"", None), (503, page, None),
                              (200, b"", None), (200, b"  \r\n", None),    # an empty 200 (Infineon 2ED21824S06J)
                              (200, page, None), (0, None, "ConnectionError: ('Connection aborted.', RemoteDisconnected())"),
                              (0, None, "ReadTimeout: read timed out"), (0, None, "download too slow (12 KB in 120 s); stopped"),
                              (0, None, "ConnectionError: ('Connection aborted.', ConnectionResetError(10054, 'An "
                                        "existing connection was forcibly closed by the remote host'"),
                              (0, None, "SSLError: (SSLError) HTTPSConnectionPool(host='www.maker.com', port=443): Max "
                                        "retries exceeded (Caused by SSLError(SSLEOFError(8, '[SSL: UNEXPECTED_EOF_WHILE_"
                                        "READING] EOF occurred in violation of protocol')))"),   # a cut TLS handshake
                              (0, None, "SSLError: CERTIFICATE_VERIFY_FAILED")):          # a browser checks it its way
        assert PF.refused(status, data, err, link), (status, err)
    for status, data, err in ((404, page, None), (410, b"", None), (200, PDF, None), (200, product, None),
                              (0, None, "ProxyError: proxy CONNECT refused (403 Forbidden)"),
                              (0, None, "ConnectionError: NameResolutionError: Failed to resolve 'nowhere.example'"),
                              (0, None, "ConnectTimeout: (ConnectTimeoutError) HTTPSConnectionPool(host='www.ixys.com', "
                                        "port=443): Max retries exceeded (Caused by ConnectTimeoutError(<urllib3."
                                        "connection.HTTPSConnection object>, 'Connection to www.ixys.com timed out. "
                                        "(connect timeout=60)'))")):
        assert not PF.refused(status, data, err, link), (status, err)


# ---------------------------------------------------------------- the chain, on fakes
URL = "https://www.analog.com/media/en/technical-documentation/data-sheets/ltm4671.pdf"


def store(d, plain, ways=("headers", "impersonate"), handoff=None, **answers):
    """A PdfStore whose own request answers from `plain` (TB.PdfHTTP) and each way from `answers`."""
    http = TB.PdfHTTP(plain)
    st = D.PdfStore(d, http, download=list(ways), handoff=handoff, sleep=lambda s: None)
    calls = []

    def way(name):
        def get(url, part):
            calls.append((name, url, part))
            a = answers.get(name, (403, b"<html>Access Denied</html>", "text/html", url, None))
            return a(url) if callable(a) else a
        return get
    st.fns = {w: way(w) for w in ("headers", "impersonate", "handoff")}
    st.missing = {}
    return st, http, calls


def test_a_refused_link_moves_on_until_a_way_gets_the_pdf():
    with __import__("tempfile").TemporaryDirectory() as d:
        st, http, calls = store(d, {URL: 403}, impersonate=(200, PDF, "application/pdf", URL, None))
        data, meta = st.fetch(URL, "BOM", part="LTM4671")
        assert data == PDF and meta["via"] == "impersonate" and [c[0] for c in calls] == ["headers", "impersonate"]
        assert calls[0][2] == "LTM4671"                               # the MPN goes along (the hand-off checks it)
        url2 = URL.replace("ltm4671", "lt8610")                       # the same site again: the way that worked first
        st.fns["impersonate"] = lambda url, part: (calls.append(("impersonate", url, part)) or
                                                   (200, PDF, "application/pdf", url, None))
        st.fetch(url2, "BOM")
        assert http.fetched == [URL] and calls[-1][:2] == ("impersonate", url2), (http.fetched, calls)
        assert st.fetch(URL, "BOM")[1]["from_cache"] is True          # cached like any download: no way runs again


def test_a_missing_file_never_moves_on_and_stays_a_broken_link():
    with __import__("tempfile").TemporaryDirectory() as d:
        st, _, calls = store(d, {URL: 404})
        try:
            st.fetch(URL)
            raise AssertionError("a 404 gave a PDF")
        except D.DatasheetError as e:
            assert calls == [] and re.search(D.BROKEN_LINK, str(e)) and "also tried" not in str(e), e


def test_every_way_refused_says_what_each_got_and_stays_a_refusal():
    with __import__("tempfile").TemporaryDirectory() as d:
        st, _, calls = store(d, {URL: 403}, headers=(429, b"", "text/html", URL, None),
                             impersonate=(0, None, "", URL, "ConnectionError: Connection reset by peer"))
        try:
            st.fetch(URL)
            raise AssertionError
        except D.DatasheetError as e:
            msg = str(e)
        assert [c[0] for c in calls] == ["headers", "impersonate"]
        assert msg.startswith(f"{URL}: HTTP 403") and "also tried a browser's request headers: status 429" in msg, msg
        assert "a Chrome TLS fingerprint (curl_cffi): ConnectionError" in msg, msg
        assert not re.search(D.BROKEN_LINK, msg), msg                 # refused, not broken: the link may still go to the API
        st.missing, calls[:] = {"impersonate": f"not installed ({PF.INSTALL})"}, []
        try:
            st.fetch(URL)
            raise AssertionError
        except D.DatasheetError as e:
            assert "(curl_cffi): not installed (pip install curl_cffi)" in str(e), e
        assert [c[0] for c in calls] == ["headers"]                   # a way that is missing is not called


def test_plain_never_tries_another_way_and_the_hand_off_comes_last():
    with __import__("tempfile").TemporaryDirectory() as d:
        st, _, calls = store(d, {URL: 403}, ways=())
        try:
            st.fetch(URL)
            raise AssertionError
        except D.DatasheetError as e:
            assert calls == [] and "also tried" not in str(e)

    class Hand:
        def get(self, url, part):
            return 200, PDF, "application/pdf", url, None, {"x-ecadlib-file": "ltm4671.pdf"}
    with __import__("tempfile").TemporaryDirectory() as d:
        st, _, calls = store(d, {URL: 403}, handoff=Hand())
        st.fns["handoff"] = lambda url, part: Hand().get(url, part)
        data, meta = st.fetch(URL, part="LTM4671")
        assert [c[0] for c in calls] == ["headers", "impersonate"] and meta["via"] == "handoff"
        assert meta["file"] == "ltm4671.pdf" and os.sep not in meta["file"]


def test_a_page_a_way_gets_is_followed_to_its_pdf():
    page = b"<html><body><a href='https://www.analog.com/files/ltm4671-ds.pdf'>Data sheet</a></body></html>"
    pdf_url = "https://www.analog.com/files/ltm4671-ds.pdf"
    with __import__("tempfile").TemporaryDirectory() as d:
        st, http, calls = store(d, {URL: 403, pdf_url: 403},
                                impersonate=lambda u: (200, page, "text/html", u, None) if u == URL else (200, PDF, "application/pdf", u, None))
        data, meta = st.fetch(URL, part="LTM4671")
        assert data == PDF and meta["page_url"] == URL and meta["page_via"] == "impersonate" and meta["via"] == "impersonate"
        assert http.fetched == [URL], http.fetched                  # the PDF link went straight to the way that got the page


def test_a_later_way_that_finds_the_file_gone_ends_the_chain():
    with __import__("tempfile").TemporaryDirectory() as d:
        st, _, calls = store(d, {URL: 403}, handoff=object(), headers=(404, b"", "text/html", URL, None))
        try:
            st.fetch(URL, part="LTM4671")
            raise AssertionError("a 404 gave a PDF")
        except D.DatasheetError as e:
            assert [c[0] for c in calls] == ["headers"], calls              # no other way, never the person
            assert re.search(D.BROKEN_LINK, str(e)) and st.refusals == [], e


def test_a_later_ways_own_network_error_is_a_note_and_the_site_still_refused():
    """A way that does not trust a TLS-inspecting proxy, a proxy only one way uses: the site's 403 is what the link got,
    so the refusal (and the person's browser after it) still count."""
    for err in ("ProxyError: proxy CONNECT refused (403 Forbidden)",
                "CertificateVerifyError: Failed to perform, curl: (60) SSL certificate problem: unable to get local issuer",
                "DNSError: Failed to perform, curl: (6) Could not resolve host: www.analog.com"):
        with __import__("tempfile").TemporaryDirectory() as d:
            st, _, calls = store(d, {URL: 403}, handoff=object(), impersonate=(0, None, "", URL, err))
            try:
                st.fetch(URL, part="LTM4671", handoff=False)
                raise AssertionError(err)
            except D.DatasheetError as e:
                msg = str(e)
            assert [c[0] for c in calls] == ["headers", "impersonate"], calls
            assert msg.startswith(f"{URL}: HTTP 403") and err[:20] in msg and st.refusals == [(URL, "", None)], msg


def test_the_hand_off_is_never_remembered_and_a_404_never_reaches_it():
    url2, url3 = URL.replace("ltm4671", "ltm4671ey"), URL.replace("ltm4671", "lt8610")
    with __import__("tempfile").TemporaryDirectory() as d:
        st, http, calls = store(d, {URL: 403, url2: 404, url3: 403}, ways=("headers",), handoff=object())
        st.fns["handoff"] = lambda url, part: (calls.append(("handoff", url, part)) or
                                               (200, PDF, "application/pdf", url, None, {"x-ecadlib-file": "x.pdf"}))
        assert st.fetch(URL, part="LTM4671")[1]["via"] == "handoff" and st.prefer == {}
        try:
            st.fetch(url2, part="LTM4671EY")
            raise AssertionError("a 404 gave a PDF")
        except D.DatasheetError as e:
            assert re.search(D.BROKEN_LINK, str(e)) and calls[-1][1] != url2, (e, calls)
        st.fetch(url3, part="LT8610")
        assert http.fetched == [URL, url2, url3]                    # ecadlib's own request first, every time
        assert [c[0] for c in calls] == ["headers", "handoff", "headers", "handoff"], calls


def test_a_way_that_broke_or_answered_no_pdf_is_a_note_and_the_next_way_runs():
    def boom(url):
        raise RuntimeError("the session died")
    with __import__("tempfile").TemporaryDirectory() as d:
        st, _, calls = store(d, {URL: 403}, headers=(200, b'{"error":"forbidden"}', "application/json", URL, None),
                             impersonate=boom)
        try:
            st.fetch(URL)
            raise AssertionError
        except D.DatasheetError as e:
            msg = str(e)
        assert [c[0] for c in calls] == ["headers", "impersonate"] and st.prefer == {}, calls
        assert "a browser's request headers: no PDF in its answer (application/json, 21 bytes)" in msg, msg
        assert "a Chrome TLS fingerprint (curl_cffi): RuntimeError: the session died" in msg, msg
        assert msg.startswith(f"{URL}: HTTP 403") and not re.search(D.BROKEN_LINK, msg), msg   # still a refusal
        assert st.refusals == [(URL, "", None)]


def test_a_page_that_only_refreshes_to_itself_is_refused():
    wait = f'<html><head><meta http-equiv="refresh" content="0;url={URL}"></head><body>Please wait</body></html>'.encode()
    with __import__("tempfile").TemporaryDirectory() as d:
        st, _, calls = store(d, {URL: wait}, headers=(200, PDF, "application/pdf", URL, None))
        assert st.fetch(URL)[1]["via"] == "headers" and len(calls) == 1


def test_a_refusal_keeps_its_review_line_with_the_other_ways_noted():
    e = (f"{URL}: ReadTimeout: HTTPSConnectionPool: read timed out (3 tries) (also tried a browser's request headers: "
         "status 403; a headless browser: not installed (pip install \"ecadlib[browser]\"))")
    assert D.refusal([{"url": URL, "error": e}]) == (URL, "www.analog.com", "timed out on every try")


@lite
def test_a_name_that_does_not_resolve_never_moves_on_however_long_the_link(monkeypatch):
    import socket, requests
    def nowhere(*a, **k):
        raise socket.gaierror(-2, "Name or service not known")
    monkeypatch.setattr(socket, "getaddrinfo", nowhere)
    s = requests.Session()
    s.trust_env = False                                             # no proxy: the name itself is looked up
    long_url = "https://www.no-such-maker.invalid/" + "media/en/technical-documentation/data-sheets/" * 3 + "ltm4671.pdf"
    for url in ("https://nx.invalid/a.pdf", long_url):
        try:
            s.get(url, timeout=5)
            raise AssertionError(url)
        except requests.RequestException as e:
            err = PF._err(e)
        assert "NameResolutionError" in err and not PF.refused(0, None, err), err


def test_a_closed_port_never_moves_on():
    import socket, requests
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.close()                                                     # nothing listens there: connection refused
    s = requests.Session()
    s.trust_env = False
    try:
        s.get(f"http://127.0.0.1:{port}/" + "data-sheets/" * 12 + "ds.pdf", timeout=5)
        raise AssertionError
    except requests.RequestException as e:
        err = PF._err(e)
    assert not PF.refused(0, None, err), err


@lite
def test_the_hand_off_waits_until_no_link_of_the_part_worked(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_DOWNLOAD", "headers")
    lcsc, url2 = "https://www.lcsc.com/datasheet/C9999.pdf", URL.replace("ltm4671", "lt8610")
    rd = D.Reader(tmp_path / "out", tmp_path / "cache", key=TB.KEY, http=TB.PdfHTTP({URL: 403, url2: 403, lcsc: PDF}),
                  log=None, sleep=lambda s: None, poll=0, handoff=True, rules={"datasheet": {"downloads_folder": str(tmp_path)}})
    asked = []
    rd.store.fns = {"headers": lambda u, p: (403, b"<html>Access Denied</html>", "text/html", u, None),
                    "handoff": lambda u, p: asked.append((u, p)) or (200, PDF, "application/pdf", u, None,
                                                                     {"x-ecadlib-file": "lt8610.pdf"})}
    rd.store.missing = {}
    assert isinstance(rd.store.handoff, PF.Handoff)
    job = rd.job("LTM4671", [(URL, "BOM"), (lcsc, "LCSC")], "QFN")
    assert asked == [] and job["base_prov"]["url"] == lcsc, (asked, job["base_prov"])   # LCSC's copy, nobody asked
    job = rd.job("LT8610", [(url2, "BOM")], "QFN")
    prov = job["base_prov"]
    assert asked == [(url2, "LT8610")] and prov["via"] == "handoff" and prov["file"] == "lt8610.pdf", (asked, prov)
    assert [a["url"] for a in prov["attempts"]] == [url2]           # the automatic try is kept in the record


@lite
def test_a_handed_off_pdf_from_a_product_page_keeps_its_page_and_where(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_DOWNLOAD", "headers")
    page_url, pdf_url = "https://www.maker.com/products/xyz9876", "https://www.maker.com/files/xyz9876-datasheet.pdf"
    lcsc = "https://www.lcsc.com/datasheet/C1234.pdf"
    page = f"<html><body><a href='{pdf_url}'>Datasheet</a></body></html>".encode()
    rd = D.Reader(tmp_path / "out", tmp_path / "cache", key=TB.KEY, http=TB.PdfHTTP({page_url: page, pdf_url: 403, lcsc: 404}),
                  log=None, sleep=lambda s: None, poll=0, handoff=True, rules={"datasheet": {"downloads_folder": str(tmp_path)}})
    rd.store.fns = {"headers": lambda u, p: (403, b"<html>Access Denied</html>", "text/html", u, None),
                    "handoff": lambda u, p: (200, PDF, "application/pdf", u, None, {"x-ecadlib-file": "xyz9876.pdf"})}
    rd.store.missing = {}
    prov = rd.job("XYZ9876", [(page_url, "BOM"), (lcsc, "LCSC")], "QFN")["base_prov"]
    assert (prov["url"], prov["where"], prov["page_url"], prov["via"]) == (pdf_url, "BOM", page_url, "handoff"), prov


def test_the_hand_off_says_what_to_save_whatever_the_log_drops(tmp_path=None):
    import contextlib
    from ecadlib import librarian as L, term as TM
    with __import__("tempfile").TemporaryDirectory() as d:
        dropped = []
        rd = D.Reader(Path(d) / "out", Path(d) / "cache", key=TB.KEY, http=TB.PdfHTTP({}), log=dropped.append,
                      sleep=lambda s: None, poll=0, handoff=True, rules={"datasheet": {"downloads_folder": d}})
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rd.store.handoff.say("  Save the PDF to X")
        assert "Save the PDF to X" in err.getvalue() and dropped == []        # its own printer, not the run's log
        screen = io.StringIO()
        prog = TM.Progress(TM.Term(screen, styled=True, width=80), 3, "parts")
        prog.t.set_live("[1/3] LTM4671  working")
        L.handoff_says(rd, prog)
        rd.store.handoff.say("  Save the PDF to X")
        out = screen.getvalue()
        assert "Save the PDF to X" in out and out.rstrip().endswith("working"), out   # above the live line, redrawn


@lite
def test_a_single_way_or_none_from_the_environment_or_the_rules(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_DOWNLOAD", "impersonate")
    assert TC.reader(tmp_path, None).store.ways == ["impersonate"]
    monkeypatch.setenv("ECADLIB_DOWNLOAD", " headers , impersonate ")
    assert TC.reader(tmp_path, None).store.ways == ["headers", "impersonate"]
    for bad in ("curl", "headers,handoff", "off"):
        monkeypatch.setenv("ECADLIB_DOWNLOAD", bad)
        try:
            TC.reader(tmp_path, None)
            raise AssertionError(bad)
        except D.DatasheetError as e:
            assert "ECADLIB_DOWNLOAD" in str(e), e
    monkeypatch.setenv("ECADLIB_DOWNLOAD", "")
    assert TC.reader(tmp_path, {"datasheet": {"download": []}}).store.ways == []          # an empty list: no other way
    assert D.PdfStore(tmp_path, download="headers").ways == ["headers"]                  # never split into letters


@lite
def test_the_web_ui_and_servers_never_hand_off(tmp_path, monkeypatch):
    from ecadlib.app import Workspace
    monkeypatch.setattr(PF, "interactive", lambda *a, **k: True)
    ws = Workspace(tmp_path / "ws", offline=True)
    assert ws._datasheet_reader(tmp_path / "out", batch=False).store.handoff is None


def test_interactive_is_false_off_the_main_thread():
    class T:
        def isatty(self):
            return True
    got = []
    t = threading.Thread(target=lambda: got.append(PF.interactive(T(), T(), {}, T())))
    t.start()
    t.join()
    assert got == [False] and PF.interactive(T(), T(), {}, T()) is True


def test_one_session_per_process():
    assert PF.shared() is PF.shared() and isinstance(PF.shared(), PF.Impersonate)


# ---------------------------------------------------------------- settings
def test_settings_and_their_checks():
    assert RU.DEFAULTS["datasheet"]["download"] == D.SETTINGS["download"] == "auto"
    assert RU.DEFAULTS["datasheet"]["handoff"] == D.SETTINGS["handoff"] == "auto"
    RU.validate({"datasheet": {"download": "plain", "handoff": "off", "handoff_wait_s": 60, "downloads_folder": "~/dl"}}, "t")
    RU.validate({"datasheet": {"download": ["headers", "impersonate"]}}, "t")
    for bad in ({"download": "yes"}, {"download": ["headers", "chrome"]}, {"handoff": "always"}, {"handoff_wait_s": 2},
                {"handoff_wait_s": True}, {"downloads_folder": 3}):
        try:
            RU.validate({"datasheet": bad}, "t")
            raise AssertionError(bad)
        except RU.RulesError as e:
            assert "datasheet." in str(e)


@lite
def test_a_settings_file_that_names_the_removed_browser_way_still_loads(tmp_path, monkeypatch):
    """The remote-controlled browser is gone (2026-12-22): its word is ignored with one note, not an error at every run."""
    for i, (said, want) in enumerate((('["headers", "browser"]', ["headers"]), ('["browser"]', "auto"),
                                      ('["headers", "impersonate"]', ["headers", "impersonate"]))):
        f = tmp_path / f"{i}.toml"
        f.write_text(f'[datasheet]\ndownload = {said}\nhandoff = "off"\n', encoding="utf-8")
        err = io.StringIO()
        monkeypatch.setattr(sys, "stderr", err)
        got = [RU.load(f)["datasheet"] for _ in range(2)]
        monkeypatch.undo()
        assert [g["download"] for g in got] == [want, want] and got[0]["handoff"] == "off", (said, got[0]["download"])
        assert err.getvalue().count("no longer drives a browser") == ("browser" in said), (said, err.getvalue())


@lite
def test_the_removed_browser_way_in_the_environment_is_ignored_with_one_note(tmp_path, monkeypatch):
    """docs/bom-and-datasheets.md named ECADLIB_DOWNLOAD=headers,browser as the example until 2026-12-22: with it set, every
    run ended in "internal error ... this looks like a bug in ecadlib" before a part was built."""
    err = io.StringIO()
    monkeypatch.setattr(sys, "stderr", err)
    RU._NOTED.clear()
    got = []
    for said in ("headers,browser", "browser,headers", "browser", "browser, browser"):
        monkeypatch.setenv("ECADLIB_DOWNLOAD", said)
        got.append(TC.reader(tmp_path, None).store.ways)
    monkeypatch.undo()
    assert got == [["headers"], ["headers"], list(PF.TIERS), list(PF.TIERS)], got
    assert err.getvalue().count("ECADLIB_DOWNLOAD: \"browser\" ignored") == 1, err.getvalue()


@lite
def test_reader_uses_the_chain_and_never_hands_off_unwatched(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_DOWNLOAD", "")                      # tests/__init__ sets "plain" for the suite
    monkeypatch.setattr(PF, "interactive", lambda *a, **k: False)
    rd = TC.reader(tmp_path, None)
    assert rd.store.ways == list(PF.TIERS) and rd.store.handoff is None
    monkeypatch.setattr(PF, "interactive", lambda *a, **k: True)
    rd = TC.reader(tmp_path, {"datasheet": {"downloads_folder": str(tmp_path)}})
    assert isinstance(rd.store.handoff, PF.Handoff) and rd.store.handoff.folder == tmp_path
    assert TC.reader(tmp_path, {"datasheet": {"handoff": "off", "download": "plain"}}).store.handoff is None
    assert TC.reader(tmp_path, {"datasheet": {"handoff": "off", "download": "plain"}}).store.ways == []
    monkeypatch.setenv("ECADLIB_DOWNLOAD", "impersonate,headers")
    assert TC.reader(tmp_path, None).store.ways == ["impersonate", "headers"]


def test_interactive_needs_a_terminal_on_every_end_and_no_ci():
    class T:
        def __init__(self, tty):
            self.tty = tty

        def isatty(self):
            return self.tty
    yes, no = T(True), T(False)
    assert PF.interactive(yes, yes, {}, yes) is True
    assert PF.interactive(yes, no, {}, yes) is False
    assert PF.interactive(yes, yes, {}, no) is False                # 2>errors.log: what to save would go unseen
    assert PF.interactive(yes, yes, {"CI": "true"}, yes) is False
    assert PF.interactive(yes, yes, {"ECADLIB_NO_HANDOFF": "1"}, yes) is False


# ---------------------------------------------------------------- the hand-off, on a fake Downloads folder
class Clock:
    def __init__(self):
        self.t, self.then = 0.0, []                                 # then: what happens on the next sleeps, in order

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s
        if self.then:
            self.then.pop(0)()


LTM_PDF = TB.pdf_with(["LTM4671 Quad DC/DC uModule Regulator with Configurable Output Array"])   # names the part


@lite
def test_handoff_takes_the_new_pdf_named_for_the_link(tmp_path):
    (tmp_path / "old.pdf").write_bytes(LTM_PDF)                     # there before: never taken
    clock, said = Clock(), []

    def opened(url):                                                  # the browser writes a partial file, then the PDF
        part = tmp_path / "ltm4671.pdf.crdownload"
        part.write_bytes(b"%PDF-1.4 partial")
        clock.then += [lambda: None, lambda: part.rename(tmp_path / "ltm4671.pdf"),
                       lambda: (tmp_path / "ltm4671.pdf").write_bytes(LTM_PDF)]
    h = PF.Handoff(tmp_path, wait_s=30, say=said.append, open_url=opened, sleep=clock.sleep, clock=clock)
    status, data, ctype, final, err, hdr = h.get(URL, "LTM4671")
    assert (status, data, err, hdr["x-ecadlib-file"]) == (200, LTM_PDF, None, "ltm4671.pdf"), (status, err)
    assert any(URL in m for m in said) and any("Got ltm4671.pdf" in m for m in said)
    assert h.get(URL.replace("https://", "http://"), "LTM4671")[4] == "already opened in your browser this run"


@lite
def test_handoff_leaves_an_unrelated_pdf_alone_and_stops_asking_when_nobody_answers(tmp_path):
    clock, said, opened = Clock(), [], []
    other = TC.TR.pdf_lines([["Invoice 2026-114", "total due"]])

    def open_url(url):
        opened.append(url)
        (tmp_path / "invoice.pdf").write_bytes(other)
    h = PF.Handoff(tmp_path, wait_s=20, say=said.append, open_url=open_url, sleep=clock.sleep, clock=clock)
    r = h.get(URL, "LTM4671")
    assert r[1] is None and "no PDF for it appeared" in r[4] and any("invoice.pdf is not named" in m for m in said)
    r = h.get(URL.replace("ltm4671", "lt8610"), "LT8610")
    assert len(opened) == 1 and "nobody watching" in r[4]


@lite
def test_handoff_takes_a_pdf_whose_text_names_the_part(tmp_path):
    clock = Clock()
    h = PF.Handoff(tmp_path, wait_s=20, say=lambda m: None, sleep=clock.sleep, clock=clock,
                   open_url=lambda url: (tmp_path / "download (3).pdf").write_bytes(PDF))
    assert h.get("https://www.maker.com/getfile?id=99", "TESTPART")[1] == PDF


@lite
def test_handoff_takes_a_firefox_download_saved_over_its_empty_placeholder(tmp_path):
    clock = Clock()

    def opened(url):                                                  # Firefox: an empty file first, the bytes in .part
        (tmp_path / "ltm4671.pdf").write_bytes(b"")
        part = tmp_path / "ltm4671.pdf.part"
        part.write_bytes(LTM_PDF[:100])
        clock.then += [lambda: None, lambda: None, lambda: part.write_bytes(LTM_PDF),
                       lambda: os.replace(part, tmp_path / "ltm4671.pdf")]
        return True
    h = PF.Handoff(tmp_path, wait_s=30, say=lambda m: None, open_url=opened, sleep=clock.sleep, clock=clock)
    r = h.get(URL, "LTM4671")
    assert r[1] == LTM_PDF and r[4] is None, r[4]


@lite
def test_handoff_with_no_browser_here_says_so_at_once(tmp_path):
    clock, said = Clock(), []
    h = PF.Handoff(tmp_path, wait_s=60, say=said.append, open_url=lambda url: False, sleep=clock.sleep, clock=clock)
    r = h.get(URL, "LTM4671")
    assert r[4] == "no browser could be opened here" and clock.t == 0 and not h.gone, r[4]
    assert any(URL in m and "then set folder under [datasheet] in ecadlib.toml to a folder, save it there as LTM4671.pdf "
               "and run again" in m and "ecadlib datasheet FILE.pdf --part LTM4671" in m for m in said), said
    ds, said[:] = tmp_path / "datasheets", []                        # a folder set: where it is (this is your screen)
    h = PF.Handoff(tmp_path, say=said.append, open_url=lambda url: False, datasheet_folder=str(ds))
    h.get(URL, "LTM4671")                                             # ... and when it is not there, that first
    assert f"then fix folder under [datasheet] in ecadlib.toml: your [datasheet] folder (datasheets) does not exist " \
           f"({ds}); save it there as LTM4671.pdf and run again" in said[0], said
    ds.mkdir()
    said[:] = []
    h = PF.Handoff(tmp_path, wait_s=60, say=said.append, open_url=lambda url: False, sleep=clock.sleep, clock=clock,
                   datasheet_folder=str(ds))
    h.get(URL, "LM1117MPX-3.3/NOPB")                                  # no file name holds '/': '-'
    assert f"then save it as LM1117MPX-3.3-NOPB.pdf in your [datasheet] folder ({ds}) and run again (or read it alone " \
           "with `ecadlib datasheet FILE.pdf --part LM1117MPX-3.3/NOPB`)" in said[0], said
    said[:] = []
    PF.Handoff(tmp_path, say=said.append, open_url=lambda url: False, datasheet_folder=str(ds)).get(URL, "DSPART1 REV A")
    assert 'save it as DSPART1 REV A.pdf in your' in said[0] and '--part "DSPART1 REV A"`' in said[0], said


@lite
def test_handoff_with_no_desktop_never_starts_a_console_browser(tmp_path, monkeypatch):
    import webbrowser
    gui, ssh = PF.gui, {"SSH_CONNECTION": "10.0.0.2 51000 10.0.0.9 22"}
    assert gui({}, "linux") is False and gui({"DISPLAY": ":0"}, "linux") and gui({}, "win32")
    assert gui({"WAYLAND_DISPLAY": "wayland-0"}, "linux") and gui({}, "darwin")
    assert gui(ssh, "darwin") is False and gui(ssh, "win32") is False and gui({**ssh, "DISPLAY": "localhost:10.0"}, "linux")
    monkeypatch.setattr(PF, "gui", lambda *a, **k: False)
    no = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a browser was run"))
    monkeypatch.setattr(webbrowser, "open", no)
    monkeypatch.setattr(webbrowser, "get", no)
    clock = Clock()
    h = PF.Handoff(tmp_path, wait_s=60, say=lambda m: None, sleep=clock.sleep, clock=clock)
    assert h.get(URL, "LTM4671")[4] == "no browser could be opened here" and clock.t == 0


def _choices(monkeypatch, browsers):
    """webbrowser as if it found these browsers here, in this order."""
    import webbrowser
    monkeypatch.setattr(webbrowser, "_tryorder", list(browsers))
    monkeypatch.setattr(webbrowser, "get", lambda using=None: browsers[using or next(iter(browsers))])


@lite
def test_handoff_never_runs_a_console_browser_even_with_a_display(tmp_path, monkeypatch):
    import webbrowser
    ran = []

    def recorded(cls, ok=True):
        class B(cls):
            def open(self, url, new=0, autoraise=True):
                ran.append((self.name, url))
                return ok
        return B
    console = {"w3m": recorded(webbrowser.GenericBrowser)("w3m"),   # BROWSER=w3m over ssh -X: in this terminal
               "/usr/bin/lynx": recorded(webbrowser.GenericBrowser)("/usr/bin/lynx"),
               "elinks": recorded(webbrowser.Elinks)("elinks")}
    monkeypatch.setattr(PF, "gui", lambda *a, **k: True)
    _choices(monkeypatch, console)
    clock = Clock()
    h = PF.Handoff(tmp_path, wait_s=60, say=lambda m: None, sleep=clock.sleep, clock=clock)
    assert h.get(URL, "LTM4671")[4] == "no browser could be opened here" and clock.t == 0 and ran == [] and not h.gone
    _choices(monkeypatch, {**console, "gone-browser": recorded(webbrowser.BackgroundBrowser, ok=False)("gone-browser"),
                           "xdg-open": recorded(webbrowser.BackgroundBrowser)("xdg-open")})
    assert PF.desktop_browser()(URL) is True                         # each choice in turn, console ones skipped
    assert ran == [("gone-browser", URL), ("xdg-open", URL)], ran


@lite
def test_a_browser_webbrowser_does_not_know_by_name_still_opens(monkeypatch):
    import webbrowser
    _choices(monkeypatch, {"google-chrome-stable": webbrowser.GenericBrowser("google-chrome-stable"),   # BROWSER=...
                           "firefox": webbrowser.GenericBrowser(["firefox", "%s"]),                   # BROWSER="firefox %s"
                           "w3m": webbrowser.GenericBrowser("w3m")})
    found = PF.window_browsers()
    assert [(type(b).__name__, b.name, b.args) for b in found] == [
        ("BackgroundBrowser", "google-chrome-stable", ["%s"]), ("BackgroundBrowser", "firefox", ["%s"])], found


@lite
def test_handoff_says_when_it_cannot_read_the_downloads_folder(tmp_path, monkeypatch):
    real = os.scandir

    def scandir(path="."):
        if Path(path) == tmp_path:
            raise PermissionError(1, "Operation not permitted")
        return real(path)
    monkeypatch.setattr(os, "scandir", scandir)
    clock, opened = Clock(), []
    h = PF.Handoff(tmp_path, wait_s=60, say=lambda m: None, open_url=opened.append, sleep=clock.sleep, clock=clock)
    r = h.get(URL, "LTM4671")
    assert "cannot read your Downloads folder" in r[4] and opened == [] and clock.t == 0 and not h.gone, r[4]


@lite
def test_handoff_errors_never_name_a_folder_on_this_machine(tmp_path):
    clock = Clock()
    for h in (PF.Handoff(tmp_path, wait_s=5, say=lambda m: None, open_url=lambda u: True, sleep=clock.sleep, clock=clock),
              PF.Handoff(tmp_path / "nowhere", say=lambda m: None)):
        err = h.get(URL, "LTM4671")[4]
        assert err and str(tmp_path) not in err and "Downloads folder" in err, err


@lite
def test_linux_downloads_folder_follows_xdg(tmp_path, monkeypatch):
    if sys.platform in ("win32", "darwin"):
        skip("runs on Linux only")
    (tmp_path / "Téléchargements").mkdir()
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Bureau"\nXDG_DOWNLOAD_DIR="$HOME/Téléchargements"\n',
                                                      encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_DOWNLOAD_DIR", "")
    assert PF.downloads_dir() == tmp_path / "Téléchargements"
    (tmp_path / "cfg" / "user-dirs.dirs").write_text("", encoding="utf-8")
    assert PF.downloads_dir() == tmp_path / "Downloads"


def test_downloads_folder_setting():
    assert PF.downloads_dir("~/dl") == Path.home() / "dl"
    assert PF.downloads_dir("").name


# ---------------------------------------------------------------- the real ways, against a local site that refuses scripts
class Site(http.server.BaseHTTPRequestHandler):
    """/ua/ds.pdf: 403 to a script's User-Agent. /js/ds.pdf: 403 without the cookie the home page's script sets."""
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="text/html"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        ua, cookie = self.headers.get("User-Agent", ""), self.headers.get("Cookie", "")
        if "Chrome/" not in ua or "ecad" in ua.lower() or self.path == "/js/ds.pdf" and "human=1" not in cookie:
            return self._send(403, b"<!doctype html><html><body>Access Denied</body></html>")
        return self._send(200, PDF, "application/pdf") if self.path.endswith("/ds.pdf") else self._send(404, b"<html>Not found</html>")


def site():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_browser_headers_pass_a_user_agent_check_only():
    srv, base = site()
    try:
        assert PF.headers_get(f"{base}/ua/ds.pdf")[:2] == (200, PDF)
        st = PF.headers_get(f"{base}/js/ds.pdf")
        assert st[0] == 403 and PF.refused(st[0], st[1], st[4])
    finally:
        srv.shutdown()


def test_impersonate_passes_a_user_agent_check():
    srv, base = site()
    imp = PF.Impersonate(timeout=20)
    try:
        r = imp.get(f"{base}/ua/ds.pdf")
        assert r[:2] == (200, PDF), r[:5]
        assert imp.get(f"{base}/js/ds.pdf")[0] == 403                # no page script ran: still refused
    finally:
        imp.close()
        srv.shutdown()


@lite
def test_the_whole_chain_against_the_local_site(tmp_path, monkeypatch):
    """PdfStore with the shipped "auto" chain, its local-address guard lifted for the test site only."""
    srv, base = site()
    monkeypatch.setattr(D, "unsafe_download", lambda url, public=False: None)
    try:
        st = D.PdfStore(tmp_path, None, download="auto", sleep=lambda s: None)
        data, meta = st.fetch(f"{base}/ua/ds.pdf", "BOM", part="TESTPART")
        assert data == PDF and meta["via"] == "headers", meta
        try:                                          # only a page's own script opens this one: left to the person's browser
            st.fetch(f"{base}/js/ds.pdf", "BOM", part="TESTPART")
            raise AssertionError("taken")
        except D.DatasheetError as e:
            assert "HTTP 403" in str(e) and "a browser's request headers: status 403" in str(e) and \
                "a Chrome TLS fingerprint (curl_cffi): " in str(e), e
        assert [x[0] for x in st.refusals] == [f"{base}/js/ds.pdf"], st.refusals
    finally:
        srv.shutdown()


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            t = time.time()
            v()
            print(f"ok {k} ({time.time() - t:.1f} s)")
