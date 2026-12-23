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
        assert e["text"].startswith(f"There is no {half} yet: KiCad's library has this part, but its server") and \
            e["fix"].startswith("Run again in a few minutes."), e
    assert "server" in said(FOOTPRINT, NO_FP)["text"] and "server" not in said(SYMBOL, NO_FP)["text"]
    for other in ("kicad: failed (OSError: kicad-symbols/A.kicad_symdir/B.kicad_sym: HTTP 403)",
                  "kicad: failed (OSError: kicad-symbols/A.kicad_symdir/B.kicad_sym: offline: not in cache)",
                  "kicad: failed (ValueError: HTTP 429)", "kicad: no symbol of that name"):
        assert "server" not in said(SYMBOL, other)["text"], other


@lite
def test_a_failed_datasheet_read_does_not_hide_it():
    e = said(SYMBOL, BUSY)
    out = RC.with_reader([e], ["datasheet: failed (DatasheetError: no pad size printed)"])
    assert out[-1]["text"] == e["text"] and "Run again" in out[-1]["fix"], out
