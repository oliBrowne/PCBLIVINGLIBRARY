"""KiCad's library server says "too many requests" (HTTP 429) or drops the connection in the middle of a long parts list:
the file is asked for again, and a part that still has none says to run again (replay of 998 parts, 2026-12-23: five parts
lost the symbol KiCad has after one such answer)."""
from ecadlib import kicad_import as K, messages as M, release_check as RC
from ecadlib.httpcache import Response
from tests.fixtures_lite import lite

BUSY = "kicad: failed (OSError: kicad-symbols/Analog_ADC.kicad_symdir/ADS1115IDGS.kicad_sym: HTTP 429)"
NO_FP = "kicad: failed (OSError: kicad-footprints/Package_SO.pretty/TSSOP-10_3x3mm_P0.5mm.kicad_mod: ReadTimeout: read timed out)"
SYMBOL, FOOTPRINT = "files: no symbol model (.SchLib)", "files: no footprint model (.PcbLib)"


class Server:
    """Gives the answers of `script` in turn, then the last one for ever."""
    def __init__(self, *script):
        self.script, self.asked = list(script), []

    def get(self, url, **kw):
        self.asked.append(url)
        return self.script.pop(0) if len(self.script) > 1 else self.script[0]


def busy(after=None):
    return Response(429, "", error="HTTP 429", headers={"Retry-After": after} if after else {})


def waits(monkeypatch):
    got = []
    monkeypatch.setattr(K.time, "sleep", got.append)
    return got


@lite
def test_a_busy_server_is_asked_again_after_the_wait_it_names(monkeypatch):
    got, http = waits(monkeypatch), Server(busy("7"), Response(200, "(kicad_sym)"))
    assert K.fetch(http, "kicad-symbols", "a.kicad_sym") == "(kicad_sym)"
    assert got == [7.0] and len(http.asked) == 2


@lite
def test_a_dropped_connection_and_a_server_error_are_asked_again(monkeypatch):
    got = waits(monkeypatch)
    http = Server(Response(0, "", error="ConnectionError: reset"), Response(502, "", error="HTTP 502"), Response(200, "x"))
    assert K.fetch(http, "kicad-symbols", "a") == "x" and got == [2.0, 4.0]


@lite
def test_a_server_that_is_down_does_not_hold_up_every_part(monkeypatch):
    got, http = waits(monkeypatch), Server(busy())
    for _ in range(5):
        try:
            K.fetch(http, "kicad-symbols", "a")
            assert False, "no error"
        except IOError as e:
            assert "HTTP 429" in str(e)
    assert len(got) == 2 and len(http.asked) == 3 + 4                 # the first file three times, the others once
    http.script = [Response(200, "x"), busy(), Response(200, "y")]    # it answers: the next refusal is asked again
    assert K.fetch(http, "kicad-symbols", "a") == "x" and K.fetch(http, "kicad-symbols", "b") == "y"


@lite
def test_a_file_from_the_cache_does_not_say_that_the_server_is_back(monkeypatch):
    got, http = waits(monkeypatch), Server(busy())
    for _ in range(4):
        for script in ([Response(200, "x", from_cache=True)], [busy()]):
            http.script = script
            try:
                K.fetch(http, "kicad-symbols", "a")
            except IOError:
                pass
    assert len(got) == 2, got


@lite
def test_a_timeout_is_tried_once_more(monkeypatch):
    got, http = waits(monkeypatch), Server(Response(0, "", error="ReadTimeout: read timed out"))
    try:
        K.fetch(http, "kicad-symbols", "a")
        assert False, "no error"
    except IOError:
        assert len(http.asked) == 2 and got == [2.0]


@lite
def test_what_will_not_change_is_asked_once(monkeypatch):
    got = waits(monkeypatch)
    http = Server(Response(404, ""))
    assert K.fetch(http, "kicad-symbols", "a") is None and len(http.asked) == 1
    for r in (Response(403, "", error="HTTP 403"), Response(0, "", error="offline: not in cache"),
              Response(0, "", error="ProxyError: proxy CONNECT refused (403 Forbidden)")):
        http = Server(r)
        try:
            K.fetch(http, "kicad-symbols", "a")
            assert False, "no error"
        except IOError:
            pass
        assert len(http.asked) == 1
    assert got == []


def said(raw, *tried):
    return M.explain_all([raw], {"librarian": {"tried": list(tried)}})[0]


@lite
def test_the_held_part_says_that_the_server_did_not_send_it():
    for raw, half in ((SYMBOL, "symbol"), (FOOTPRINT, "footprint")):
        e = said(raw, BUSY)
        assert e["text"].startswith(f"There is no {half} yet: a KiCad library file for this part did not come.") and \
            e["fix"].startswith("Run again in a few minutes."), e
    assert "server" in said(FOOTPRINT, NO_FP)["text"] and "server" not in said(SYMBOL, NO_FP)["text"]
    e = said(SYMBOL, "kicad: library index unavailable (kicad-symbols tree page 1: HTTP 429)")
    assert "the list of KiCad library parts did not come" in e["text"] and e["fix"].startswith("Run again in an hour."), e
    for other in ("kicad: failed (OSError: kicad-symbols/A.kicad_symdir/B.kicad_sym: HTTP 403)",
                  "kicad: failed (OSError: kicad-symbols/A.kicad_symdir/B.kicad_sym: offline: not in cache)",
                  "kicad: failed (ValueError: HTTP 429)", "kicad: no symbol of that name"):
        assert "server" not in said(SYMBOL, other)["text"], other


@lite
def test_a_failed_datasheet_read_does_not_hide_it():
    e = said(SYMBOL, BUSY)
    out = RC.with_reader([e], ["datasheet: failed (DatasheetError: no pad size printed)"])
    assert out[-1]["text"] == e["text"] and "Run again" in out[-1]["fix"], out


@lite
def test_a_run_whose_kicad_file_does_not_come_says_so(tmp_path, monkeypatch):
    """The whole way: a parts list, a server that is busy for ever, the plan's held reason."""
    import contextlib, io, json
    from ecadlib import librarian as L
    waits(monkeypatch)
    monkeypatch.setenv("ECADLIB_KICAD_SNAPSHOT", "1")                 # the name index shipped with ecadlib
    http = Server(busy())
    http.log, http.offline = [], False
    http.post = lambda url, body, **kw: http.get(url)
    monkeypatch.setattr(L, "CachedHTTP", lambda *a, **k: http)
    bom = tmp_path / "bom.csv"
    bom.write_text("Designator,Value,Footprint,MPN,Description\nU1,ADC,VSSOP-10,ADS1115IDGS,ADC 16 bit\n", encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        L.main([str(bom), "-o", str(tmp_path / "out"), "--sources", "kicad", "--cache", str(tmp_path / "c")])
    item, = json.loads((tmp_path / "out" / "plan.json").read_text(encoding="utf-8"))
    assert item["status"] == "held" and any("ADS1115" in u for u in http.asked), item["librarian"]["tried"]
    e = M.explain_all([SYMBOL], item)[0]
    assert "KiCad's server (gitlab.com) was too busy" in e["text"] and e["fix"].startswith("Run again"), (e, item["librarian"]["tried"])
    assert "a KiCad library file for this part did not come" in (tmp_path / "out" / "review.md").read_text(encoding="utf-8")


BOM = ("Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,Description\n"
       "U1,1,TPS1234DSGR,SOIC-8_3.9x4.9mm_P1.27mm,ACME,TPS1234DSGR,Test regulator\n")


def _librarian(d, refused=None):
    """The one part of BOM after a run in folder d; the footprint files of KiCad get the answer `refused`."""
    from tests import test_librarian as TL

    class Http(TL.FakeHTTP):
        def get(self, url, headers=None, **kw):
            if refused and "/raw/" in url and "kicad-footprints" in url:
                self.calls.append(url)
                return refused
            return super().get(url, headers=headers, **kw)
    items, http = TL.run(d, http=Http(), bom=BOM, sources=["kicad", "standard"])
    item, = items.values()
    return item, http


@lite
def test_a_part_with_another_sources_footprint_is_built_again_when_the_server_is_back(tmp_path, monkeypatch):
    """KiCad's symbol came, its footprint file did not, the standard table gave one: both halves are there, and the part
    was held for good (review of #510)."""
    waits(monkeypatch)
    item, _ = _librarian(tmp_path, busy())
    assert item["status"] == "held" and item["source"]["footprint"].startswith("standard:"), item["source"]
    e = next(e for e in M.explain_all(item["hold_reasons"], item) if e["code"] == "librarian.check_error")
    assert e["text"].startswith("The symbol from KiCad could not be checked: a KiCad library file") and \
        e["fix"].startswith("Run again in a few minutes"), e
    item, _ = _librarian(tmp_path, busy())                                         # still busy: still held
    assert item["status"] == "held"
    item, _ = _librarian(tmp_path)
    assert item["status"] == "ready" and item["source"]["footprint"].startswith("kicad:"), (item["source"], item.get("hold_reasons"))
    _, http = _librarian(tmp_path)
    assert not any("/raw/" in u for u in http.calls), http.calls                   # finished: not built again


@lite
def test_an_error_that_stays_is_not_built_again(tmp_path, monkeypatch):
    waits(monkeypatch)
    item, _ = _librarian(tmp_path, Response(403, "", error="HTTP 403"))
    e = next(e for e in M.explain_all(item["hold_reasons"], item) if e["code"] == "librarian.check_error")
    assert item["status"] == "held" and "an error stopped its checks" in e["text"], e
    _, http = _librarian(tmp_path, Response(403, "", error="HTTP 403"))
    assert not any("/raw/" in u for u in http.calls), http.calls
