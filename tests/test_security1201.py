"""Security leftovers of the 2026-11-23 and 2026-11-25 reviews (the parts #295 left open): the request log keeping a
link's key when the link spells "key" another way (F6), crash reports keeping short lower-case keys, webhook
addresses of unknown shape and customer names in relative paths (M7). Every key here is made up."""
from ecadlib import bugreport as B
from ecadlib.ui import server as S
from tests.fixtures_lite import lite


# ------------------------------------------------------------------ F6 the request log
def test_request_log_hides_a_key_however_the_name_is_spelled():
    ticket = "_r77kc7hac0cTQjJuyUIb7p0jzxMSjy4"
    for q in (f"key={ticket}", f"%6Bey={ticket}", f"%6b%65%79={ticket}", f"a=1&k%65y={ticket}", f"key={ticket}&a=1"):
        line = S.redact_log(f'"GET /setup?{q} HTTP/1.1" 200 -')
        assert ticket not in line, line
        assert "GET /setup?" in line and "HTTP/1.1" in line


def test_request_log_keeps_other_query_values():
    line = S.redact_log('"GET /api/file?path=uploads/bom.csv&monkey=3 HTTP/1.1" 200 -')
    assert "path=uploads/bom.csv" in line and "monkey=3" in line


# ------------------------------------------------------------------ M7 crash report scrub
def test_scrub_blanks_a_lower_case_key_named_as_one():
    for s in ("mouser key zx81lm20pqrs", "digikey token 9x81lm20pqrs failed", "password hunter2hunter2"):
        got = B.scrub(s)
        assert "[secret]" in got and "zx81lm20pqrs" not in got and "9x81lm20pqrs" not in got \
            and "hunter2hunter2" not in got, got


def test_scrub_keeps_ordinary_words_after_key():
    for s in ("KeyError: 'manufacturer'", "key mpn missing in row 12", "token budget exceeded", "key LM358DR2G"):
        assert B.scrub(s) == s, B.scrub(s)


def test_scrub_blanks_webhook_addresses_of_unknown_shape():
    secret = "Tq7Rk2Lm9Xw4Bv8Nz3Hc5Jd1"            # a Slack-like token on a host ecadlib does not know
    cases = [f"https://hooks.example.com/services/T0A1B2C3/B9Z8Y7X6/{secret}",
             f"https://n8n.example.com/webhook-test/{secret}",
             f"https://hook.eu1.make.com/{secret}",
             f"https://ci.example.org/api/notify/{secret}"]
    for url in cases:
        got = B.scrub(f"POST {url} failed: 500")
        assert secret not in got, got
        assert "POST https://" in got and "failed: 500" in got


def test_scrub_keeps_plain_web_addresses_readable():
    for url in ("https://www.ti.com/lit/ds/symlink/lm358.pdf", "https://api.anthropic.com/v1/messages",
                "https://pcblivinglibrary.vercel.app/api/crash-report"):
        assert B.scrub(f"GET {url} 404") == f"GET {url} 404"


def test_scrub_blanks_customer_names_in_relative_paths():
    for s in (r"FileNotFoundError: customers/AcmeCorp/SecretBoard/bom.csv",
              r"cannot open ..\AcmeCorp\SecretBoard-X1\BOM_rev3.xlsx", "see ./AcmeCorp/board.csv"):
        got = B.scrub(s)
        assert "AcmeCorp" not in got and "SecretBoard" not in got, got


def test_scrub_keeps_ecadlib_frames_and_ordinary_slashes():
    for s in ("ecadlib/ui/server.py:318:log_message", "<python>/json/decoder.py:337:decode", "and/or",
              "N/A", "1/2 W resistor", "uploads/bom.csv"):
        assert B.scrub(s) == s, B.scrub(s)


# ------------------------------------------------------------------ F5 `ecadlib ui --no-browser` prints a one-time link
def test_a_ticket_can_be_made_to_last_longer_and_still_works_once():
    from ecadlib.ui import access as AC
    import time
    a = AC.Access()
    t = a.ticket(life=900)
    assert a.tickets[t][0] - time.monotonic() > 800
    assert a.enter(t) and a.enter(t) is None


@lite
def test_no_browser_at_a_terminal_prints_a_one_time_link_not_the_run_key(tmp_path, monkeypatch):
    import contextlib, io, re
    from ecadlib.ui import access as AC
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    acc = AC.Access()

    class FakeSrv:
        server_address = ("127.0.0.1", 0)
        access = acc

        def serve_forever(self):
            raise KeyboardInterrupt

    monkeypatch.setattr(S, "make_server", lambda *a, **k: FakeSrv())
    out = io.StringIO()
    out.isatty = lambda: True
    with contextlib.redirect_stdout(out):
        S.main(["--no-browser", "--workspace", str(tmp_path / "ws")])
    text = out.getvalue()
    assert acc.key not in text, text
    m = re.search(r"\?key=([A-Za-z0-9_\-]+)", text)
    assert m and m.group(1) in acc.tickets, text
    assert acc.tickets[m.group(1)][0] - __import__("time").monotonic() > 600     # time to type it in over SSH
    assert "once" in text and "ecadlib start" in text
