"""Security leftovers of the 2026-11-23 and 2026-11-25 reviews (the parts #295 left open): the request log keeping a
link's key when the link spells "key" another way (F6), crash reports keeping short lower-case keys, webhook
addresses of unknown shape and customer names in relative paths (M7). Every key here is made up."""
from ecadlib import bugreport as B
from ecadlib.ui import server as S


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
