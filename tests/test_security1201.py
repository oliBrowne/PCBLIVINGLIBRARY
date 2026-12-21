"""Security leftovers of the 2026-11-23 and 2026-11-25 reviews (the parts #295 left open): the request log keeping a
link's key when the link spells "key" another way (F6), crash reports keeping short lower-case keys, webhook
addresses of unknown shape and customer names in relative paths (M7). Every key here is made up."""
from pathlib import Path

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
    sess = acc.enter(m.group(1))                     # it lets a browser in, but answers no request for the person:
    assert sess and acc.allowed(sess) and not acc.session(sess)   # a program may have started ui under a terminal


# ------------------------------------------------------------------ I2 the link in the process list (macOS)
def test_on_macos_the_link_goes_to_osascript_on_stdin_never_on_a_command_line():
    """`ps` shows every program's command line to every account on a Mac; the one-time link must not be on one."""
    from ecadlib.ui import access as AC
    link = "http://127.0.0.1:8765/setup?key=TICKET_abc123#libcard"
    assert AC.opener_for(link, platform="darwin") is AC.mac_open
    calls = []

    class R:
        returncode = 0
    assert AC.mac_open(link, run=lambda argv, **kw: calls.append((argv, kw)) or R())
    argv, kw = calls[0]
    assert argv == ["/usr/bin/osascript"] and not any("TICKET" in a for a in argv)
    assert kw["input"] == f'open location "{link}"'
    R.returncode = 1
    assert not AC.mac_open(link, run=lambda argv, **kw: R())
    assert AC.mac_open('http://x/?key=a"b', run=lambda argv, **kw: calls.append(kw["input"]) or R()) is False
    assert calls[-1] == 'open location "http://x/?key=a%22b"'          # no way out of the quoted string


def test_elsewhere_python_opens_the_link():
    from ecadlib.ui import access as AC
    link = "http://127.0.0.1:8765/?key=T"
    assert AC.opener_for(link, platform="linux") is None and AC.opener_for(link, platform="win32") is None
    assert AC.opener_for("http://127.0.0.1:8765/", platform="darwin") is None      # no key: nothing to hide


@lite
def test_open_or_say_and_the_menus_use_it_on_macos(tmp_path, monkeypatch):
    import webbrowser
    from ecadlib import altium_menu as AM
    from ecadlib.ui import access as AC
    monkeypatch.setattr(AC.sys, "platform", "darwin")
    seen = []
    monkeypatch.setattr(AC, "mac_open", lambda u: seen.append(("mac", u)) or True)
    fake = lambda u: seen.append(("py", u)) or True
    monkeypatch.setattr(webbrowser, "open", fake)
    monkeypatch.setattr(AC, "_STDLIB_OPEN", fake)                  # as if it were Python's own
    assert S.open_or_say("http://127.0.0.1:8765/?key=SECRET_T", tty=True, say=seen.append)
    assert AM._open("http://127.0.0.1:8765/?key=SECRET_V")
    assert ("mac", "http://127.0.0.1:8765/?key=SECRET_T") in seen and ("mac", "http://127.0.0.1:8765/?key=SECRET_V") in seen
    assert not [x for x in seen if isinstance(x, tuple) and x[0] == "py"]


# ------------------------------------------------------------------ F7 a policy that isolates sites beats GUARD_ARGS
def _launch(args):
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    try:
        return pw, pw.chromium.launch(headless=True, args=args)
    except Exception as e:
        pw.stop()
        print(f"  (no browser: {str(e).splitlines()[0][:80]}: skipped)")
        return None, None


def test_the_probe_sees_whether_frames_of_other_sites_stay_in_the_page():
    from ecadlib import pdf_fetch as PF
    if not PF.playwright_available():
        print("  (playwright not installed: skipped)")
        return
    for extra, want in (([], True), (["--site-per-process"], False)):   # the flag stands in for the policy
        pw, b = _launch(PF.GUARD_ARGS + extra)
        if b is None:
            return
        try:
            assert PF.frames_stay_in_page(b) is want, extra
        finally:
            b.close()
            pw.stop()


@lite
def test_a_browser_whose_policy_isolates_sites_is_not_used(tmp_path, monkeypatch):
    """Every browser on the computer isolates sites whatever ecadlib asks: no page is fetched, and the reason says so."""
    from ecadlib import pdf_fetch as PF
    if not PF.playwright_available():
        print("  (playwright not installed: skipped)")
        return
    monkeypatch.setattr(PF, "GUARD_ARGS", PF.GUARD_ARGS + ["--site-per-process"])
    b = PF.Browser(timeout=20, settle=0.3, challenge_s=3)
    try:
        why = b._worker.call(lambda: (b._start(b._s), b._s.why)[1], 180)
        if why and PF.ISOLATED not in why:
            print(f"  (no browser: {why}: skipped)")
            return
        assert why and PF.ISOLATED in why and "playwright install chromium" in why, why
        assert b._s.browser is None
    finally:
        b.close()


# ------------------------------------------------------------------ M6 an own-named key to another account's local server
_HEAD = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"


def _proc(tmp_path, rows4=(), rows6=()):
    import tempfile
    d = Path(tempfile.mkdtemp(dir=tmp_path, prefix="net"))
    line = "   0: {addr} 00000000:0000 {st} 00000000:00000000 00:00000000 00000000  {uid}        0 1 1 0 100 0 0 10 0\n"
    (d / "tcp").write_text(_HEAD + "".join(line.format(addr=a, st=st, uid=u) for a, st, u in rows4))
    (d / "tcp6").write_text(_HEAD + "".join(line.format(addr=a, st=st, uid=u) for a, st, u in rows6))
    return str(d)


@lite
def test_an_own_named_key_is_not_sent_to_a_local_port_another_account_listens_on(tmp_path, monkeypatch):
    import os, sys
    from ecadlib import keyhosts as KH
    if not sys.platform.startswith("linux") or not hasattr(os, "getuid"):
        print("  (Linux only: skipped)")
        return
    me, other = os.getuid(), os.getuid() + 1000
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    p1234 = "0100007F:04D2"                                         # 127.0.0.1:1234
    any6 = "00000000000000000000000000000000:04D2"                   # [::]:1234
    cases = [(_proc(tmp_path, [(p1234, "0A", other)]), False),      # another account listens there
             (_proc(tmp_path, rows6=[(any6, "0A", other)]), False),  # on every address, IPv6
             (_proc(tmp_path, [(p1234, "0A", me)]), True),           # this user's own server (LM Studio)
             (_proc(tmp_path, [(p1234, "0A", 0)]), True),            # root (docker-proxy for a container)
             (_proc(tmp_path, [(p1234, "01", other)]), True),        # a connection, not a listener
             (_proc(tmp_path), True)]                                # nothing listens: nothing to protect
    for proc, want in cases:
        monkeypatch.setattr(KH, "PROC_NET", proc)
        for url in ("http://127.0.0.1:1234/v1", "http://localhost:1234/v1"):
            assert KH.ok("MY_LLM_KEY", url) is want, (url, proc, want)
    monkeypatch.setattr(KH, "PROC_NET", _proc(tmp_path, [(p1234, "0A", other)]))
    assert KH.ok("MY_LLM_KEY", "http://127.0.0.1:5678/v1")         # another port: not that account's
    KH.allow("MY_LLM_KEY", "localhost")                              # allowed before: still not to another account
    assert not KH.ok("MY_LLM_KEY", "http://localhost:1234/v1")
    assert "another account" in KH.refusal("MY_LLM_KEY", "http://localhost:1234/v1")


# ------------------------------------------------------------------ a6 #6 an idle connection stalls the Nexar sign-in
def test_an_idle_connection_does_not_stall_the_nexar_signin():
    """A program on this computer (or a browser's speculative connection) that opens the sign-in port and sends nothing
    held the one-threaded server: the real redirect was refused and the sign-in ran past its time limit."""
    import socket, threading, time, urllib.request
    from ecadlib import nexar_signin as NS
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    out = {}

    def run():
        t0 = time.monotonic()
        try:
            out["code"] = NS.wait_for_code(f"http://127.0.0.1:{port}/login", "STATE", timeout=8)
        except Exception as e:
            out["err"] = f"{type(e).__name__}: {e}"
        out["s"] = time.monotonic() - t0
    th = threading.Thread(target=run, daemon=True)
    th.start()
    idle = None
    for _ in range(50):
        try:
            idle = socket.create_connection(("127.0.0.1", port), timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    assert idle is not None
    try:
        time.sleep(0.2)
        r = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            f"http://127.0.0.1:{port}/login?code=abc&state=STATE", timeout=6)
        assert r.status == 200
        th.join(6)
        assert not th.is_alive() and out.get("code") == "abc", out
    finally:
        idle.close()


# ------------------------------------------------------------------ independent review of this branch (2026-12-01)
@lite
def test_a_token_on_this_computer_is_checked_with_its_port(tmp_path, monkeypatch):
    """Written for upkeep's GitLab client (ecadlib/forge.py, removed 2026-12-15), whose token check was exactly
    keyhosts.ok on the whole URL; the same check is kept on keyhosts itself."""
    import os, sys
    from ecadlib import keyhosts as KH
    if not sys.platform.startswith("linux") or not hasattr(os, "getuid"):
        print("  (Linux only: skipped)")
        return
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(KH, "PROC_NET", _proc(tmp_path, [("0100007F:1F90", "0A", os.getuid() + 1000)]))   # :8080
    assert not KH.ok("MY_TOKEN", "http://127.0.0.1:8080/api/v4", {})  # another account's program listens there
    assert KH.ok("MY_TOKEN", "http://127.0.0.1:9090/api/v4", {})
    assert not KH.ok("MY_TOKEN", "127.0.0.1")                      # no port to check: not trusted


def test_scrub_keeps_datasheet_file_names_and_short_lower_case_words():
    for s in ("GET https://www.mouser.com/datasheet/2/308/1/NCP1117_D-2310371.pdf 404",
              "GET https://ww1.microchip.com/downloads/en/DeviceDoc/ATmega328P-Data-Sheet-DS40002061B.pdf 404",
              "the key part is lm358dr2g", "token count was 4096tokens"):
        assert B.scrub(s) == s, B.scrub(s)


def test_scrub_more_shapes():
    got = B.scrub("POST https://acme-fn.azurewebsites.net/api/notify?code=zx81lm20pqrs failed")
    assert "zx81lm20pqrs" not in got and "acme-fn.azurewebsites.net" in got
    for s in ("[AcmeCorp/bom.csv]", "<AcmeCorp/bom.csv>"):
        assert "AcmeCorp" not in B.scrub(s), B.scrub(s)
    got = B.scrub("POST https://n8n.example.com/webhook/123e4567-e89b-12d3-a456-426614174000 failed")
    assert "]]" not in got and "426614174000" not in got, got


@lite
def test_a_stand_in_webbrowser_open_is_used_on_macos_too(tmp_path, monkeypatch):
    """macOS CI hung (12-01): a test's stand-in browser (webbrowser.open replaced) was bypassed for osascript, the
    real browser opened instead, and the test's server waited forever for its stand-in."""
    import webbrowser
    from ecadlib.ui import access as AC
    monkeypatch.setattr(AC.sys, "platform", "darwin")
    seen = []
    monkeypatch.setattr(AC, "mac_open", lambda u: seen.append(("mac", u)) or True)
    monkeypatch.setattr(webbrowser, "open", lambda u: seen.append(("py", u)) or True)
    assert S.open_or_say("http://127.0.0.1:8765/?key=T", tty=False, say=seen.append)
    assert seen == [("py", "http://127.0.0.1:8765/?key=T")], seen
